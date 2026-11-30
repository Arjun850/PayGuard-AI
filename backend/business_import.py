"""Create trusted procurement records from CSVs as one atomic batch."""
import csv
import hashlib
import io
import re
from collections import defaultdict
from dataclasses import dataclass, field

from backend.display_safety import csv_cell
from backend.master_data import (
    create_purchase_order,
    create_vendor,
    master_transaction,
    record_receipt,
    validate_order_line,
)

CSV_FIELDS = {
    "vendors": ("vendor_code", "name", "gstin", "email", "bank_account", "ifsc"),
    "purchase_orders": ("po_number", "vendor_code", "order_date", "currency"),
    "order_lines": ("po_number", "item_code", "description", "quantity", "unit_price", "tax_rate"),
    "goods_receipts": ("receipt_number", "po_number", "item_code", "received_quantity", "receipt_date"),
}
TITLES = {
    "vendors": "Vendors",
    "purchase_orders": "Purchase orders",
    "order_lines": "Purchase order lines",
    "goods_receipts": "Goods receipts",
}
EXAMPLES = {
    "vendors": [
        ("V-NORTH", "North Works", "27ABCDE1234F1Z5", "ap@north.example", "000123456789", "DEMO0123456"),
    ],
    "purchase_orders": [("PO-NORTH-01", "V-NORTH", "2025-01-10", "INR")],
    "order_lines": [
        ("PO-NORTH-01", "BOLT-01", "Bolts", "20", "10.00", "18"),
        ("PO-NORTH-01", "WASHER-01", "Washers", "10", "4.50", "18"),
    ],
    "goods_receipts": [
        ("GR-NORTH-01", "PO-NORTH-01", "BOLT-01", "12", "2025-01-12"),
        ("GR-NORTH-01", "PO-NORTH-01", "WASHER-01", "10", "2025-01-12"),
    ],
}
MAX_FILE_BYTES = 512 * 1024
MAX_BATCH_ROWS = 1000


def template_bytes(kind):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(CSV_FIELDS[kind])
    writer.writerows(EXAMPLES[kind])
    return stream.getvalue().encode("utf-8")


@dataclass
class CsvRow:
    kind: str
    line: int
    values: dict

    @property
    def ref(self):
        return self.kind, self.line


@dataclass
class ImportBatch:
    rows: dict = field(default_factory=dict)
    file_errors: dict = field(default_factory=dict)
    row_errors: dict = field(default_factory=dict)
    fingerprint: str = ""

    @property
    def count(self):
        return sum(len(rows) for rows in self.rows.values())


def parse_csvs(files):
    batch = ImportBatch()
    digest = hashlib.sha256()
    for kind, columns in CSV_FIELDS.items():
        if kind not in files:
            continue
        data = files[kind]
        digest.update(kind.encode())
        digest.update(hashlib.sha256(data).digest())
        if len(data) > MAX_FILE_BYTES:
            batch.file_errors[kind] = "Each file must be 512 KiB or smaller."
            continue
        rows = batch.rows[kind] = []
        try:
            stream = io.StringIO(data.decode("utf-8-sig"), newline="")
            reader = csv.reader(stream, strict=True)
            header = next(reader, [])
            if sorted(header) != sorted(columns):
                batch.file_errors[kind] = "Use the column names in the template, each exactly once."
                continue
            for cells in reader:
                if not cells or (len(cells) == 1 and not cells[0].strip()):
                    continue
                if batch.count >= MAX_BATCH_ROWS:
                    batch.file_errors[kind] = f"The batch exceeds {MAX_BATCH_ROWS:,} data rows."
                    break
                row = CsvRow(kind, reader.line_num, dict(zip(header, (cell.strip() for cell in cells))))
                rows.append(row)
                if len(cells) != len(columns):
                    batch.row_errors[row.ref] = f"Expected {len(columns)} fields."
            if not rows and kind not in batch.file_errors:
                batch.file_errors[kind] = "Include at least one data row."
        except (UnicodeError, csv.Error):
            batch.file_errors[kind] = "Could not read the file as UTF-8 CSV. Check encoding and quoting."
    batch.fingerprint = digest.hexdigest()
    return batch


def preview_cells(row):
    """Keep sensitive and spreadsheet-active values out of the preview and its export."""
    result = {"CSV row": row.line}
    for name in CSV_FIELDS[row.kind]:
        value = row.values.get(name, "")
        if name == "bank_account":
            value = "••••" + value[-4:] if len(value) > 4 and value.isalnum() else "••••"
        else:
            value = csv_cell(value[:300])
        result[name] = value
    return result


@dataclass
class ImportResult:
    row_errors: dict
    file_errors: dict
    total: int
    committed: bool = False

    @property
    def valid(self):
        return self.total - len(self.row_errors)


def _create_order_groups(db, rows, errors):
    line_groups = defaultdict(list)
    orders = rows.get("purchase_orders", [])
    order_numbers = {order.values.get("po_number", "").upper() for order in orders}
    item_codes = defaultdict(set)
    for line in rows.get("order_lines", []):
        number = line.values.get("po_number", "").upper()
        if not number or number not in order_numbers:
            errors[line.ref] = "Supply the matching new purchase order header in this batch."
        else:
            line_groups[number].append(line)
            if line.ref not in errors:
                try:
                    item = validate_order_line(line.values)
                    code = item["item_code"]
                    if code in item_codes[number]:
                        raise ValueError("Duplicate item code on this order.")
                    item_codes[number].add(code)
                except ValueError as exc:
                    errors[line.ref] = str(exc)

    seen = set()
    for order in orders:
        number = order.values.get("po_number", "").upper()
        lines = line_groups.get(number, [])
        if number in seen:
            errors[order.ref] = "Duplicate purchase order number in the header file."
            continue
        seen.add(number)
        if order.ref in errors:
            continue
        if not lines or any(line.ref in errors for line in lines):
            errors[order.ref] = "A purchase order requires valid line items in the same batch."
            continue
        try:
            with db.begin_nested():
                create_purchase_order(db, order.values, [line.values for line in lines])
        except ValueError as exc:
            message = str(exc)
            idx = re.match(r"(?:Order )?Line (\d+)\b", message, re.IGNORECASE)
            if idx and 0 < int(idx.group(1)) <= len(lines):
                errors[lines[int(idx.group(1)) - 1].ref] = message
            else:
                errors[order.ref] = message


def check_import(batch, *, commit=False):
    """Preview with rollback, or repeat validation under the writer lock and commit."""
    errors = batch.row_errors.copy()
    result = ImportResult(errors, batch.file_errors.copy(), batch.count)
    if not batch.count or result.file_errors:
        return result
    with master_transaction() as db:
        for kind, create in (("vendors", create_vendor), ("purchase_orders", None), ("goods_receipts", record_receipt)):
            if kind == "purchase_orders":
                _create_order_groups(db, batch.rows, errors)
                continue
            for row in batch.rows.get(kind, []):
                if row.ref in errors:
                    continue
                try:
                    with db.begin_nested():
                        create(db, row.values)
                except ValueError as exc:
                    errors[row.ref] = str(exc)
        if errors or not commit:
            db.rollback()
        else:
            result.committed = True
    return result
