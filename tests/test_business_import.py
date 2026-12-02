import pytest

from backend import database
from backend.business_import import (
    CSV_FIELDS, MAX_FILE_BYTES, check_import, parse_csvs, preview_cells, template_bytes,
)
from backend.master_data import (
    list_master_events, list_order_lines, list_purchase_orders, list_receipts, list_vendors,
)
from tests.test_seeding import get_counts, temporary_db


@pytest.fixture
def workspace(temporary_db):
    database.init_db()
    return {kind: template_bytes(kind) for kind in CSV_FIELDS}


def test_preview_uses_real_validations_with_full_rollback(workspace):
    batch = parse_csvs(workspace)
    counts = get_counts()
    report = check_import(batch)
    assert report.total == report.valid == 6
    assert not report.row_errors and not report.file_errors and not report.committed
    assert get_counts() == counts

    assert check_import(batch, commit=True).committed
    assert list_vendors()[0]["bank_account"] == "••••6789"
    assert list_purchase_orders()[0]["total_paise"] == 28910
    assert len(list_receipts()) == 2
    assert len(list_master_events()) == 4
    assert list_order_lines("PO-NORTH-01")[0]["pending_delivery"] == 8


def test_revalidates_changed_database_after_successful_preview(workspace):
    batch = parse_csvs(workspace)
    assert check_import(batch).valid == 6
    assert check_import(parse_csvs({"vendors": workspace["vendors"]}), commit=True).committed
    before = get_counts()
    duplicate = check_import(batch, commit=True)
    assert not duplicate.committed
    assert ("vendors", 2) in duplicate.row_errors
    assert get_counts() == before


def test_one_invalid_receipt_rolls_back_entire_batch(workspace):
    workspace["goods_receipts"] += b"GR-NORTH-02,PO-NORTH-01,BOLT-01,9,2025-01-15\r\n"
    before = get_counts()
    result = check_import(parse_csvs(workspace), commit=True)
    assert not result.committed
    assert result.row_errors.keys() == {("goods_receipts", 4)}
    assert "pending delivery" in result.row_errors["goods_receipts", 4]
    assert get_counts() == before


def test_orphan_lines_and_empty_orders_fail_atomically(workspace):
    workspace["order_lines"] = workspace["order_lines"].replace(b"PO-NORTH-01", b"PO-MISSING")
    result = check_import(parse_csvs(workspace), commit=True)
    assert not result.committed and not list_purchase_orders()
    assert {("order_lines", 2), ("order_lines", 3), ("purchase_orders", 2)} <= result.row_errors.keys()


def test_all_invalid_order_line_numbers_reported(workspace):
    workspace["order_lines"] = workspace["order_lines"].replace(b"10.00", b"0.00").replace(b"4.50", b"-3.50")
    result = check_import(parse_csvs(workspace), commit=True)
    assert {("order_lines", 2), ("order_lines", 3)} <= result.row_errors.keys()
    assert not result.committed and not list_vendors()


def test_second_header_and_duplicate_item_report_exact_csv_rows(workspace):
    for kind in ("order_lines", "purchase_orders"):
        workspace[kind] += workspace[kind].splitlines(keepends=True)[1]
    result = check_import(parse_csvs(workspace), commit=True)
    assert "Duplicate" in result.row_errors["purchase_orders", 3]
    assert "Duplicate" in result.row_errors["order_lines", 4]
    assert not list_vendors()


def test_rows_for_existing_records_can_be_imported_separately(workspace):
    for kinds in (("vendors",), ("purchase_orders", "order_lines"), ("goods_receipts",)):
        result = check_import(parse_csvs({key: workspace[key] for key in kinds}), commit=True)
        assert result.committed and not result.row_errors


def test_utf8_bom_reordered_headers_and_quoted_commas(workspace):
    vendors = ('\ufeffname,ifsc,gstin,bank_account,vendor_code,email\r\n'
               '"North, Inc.",DEMO0123456,27ABCDE1234F1Z5,000123456789,V-NORTH,ap@north.example\r\n')
    result = check_import(parse_csvs({"vendors": vendors.encode("utf-8")}), commit=True)
    assert result.committed and list_vendors()[0]["name"] == "North, Inc."


@pytest.mark.parametrize("bad", [
    b"", b"x,y\n", b"vendor_code,name,gstin,email,bank_account,ifsc\r\n",
    b"vendor_code,name,gstin,email,bank_account,ifsc\r\n\"unterminated",
    b"\xff\xfeinvalid", b"a" * (MAX_FILE_BYTES + 1),
])
def test_malformed_file_prevents_related_files_from_writing(workspace, bad):
    workspace["vendors"] = bad
    result = check_import(parse_csvs(workspace), commit=True)
    assert "vendors" in result.file_errors and not result.committed
    assert not list_master_events()


def test_batch_row_limit_and_wrong_field_counts(workspace):
    workspace["vendors"] += b"V-ONLY\n"
    result = check_import(parse_csvs(workspace), commit=True)
    assert ("vendors", 3) in result.row_errors and not list_vendors()
    header, row = template_bytes("vendors").splitlines(keepends=True)
    limited = parse_csvs({"vendors": header + row * 1001})
    assert limited.count == 1000 and limited.file_errors


def test_preview_masks_bank_details_and_neutralizes_spreadsheet_formulas(workspace):
    workspace["vendors"] = workspace["vendors"].replace(b"North Works", b"=2+2")
    row = parse_csvs(workspace).rows["vendors"][0]
    preview = preview_cells(row)
    assert preview["bank_account"] == "••••6789"
    assert preview["name"] == "'=2+2"
    assert "000123456789" not in str(preview)


def test_overlapping_imports_and_repeated_commit(workspace):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    barrier = Barrier(2)
    def worker(_):
        batch = parse_csvs(workspace)
        barrier.wait(timeout=10)
        return check_import(batch, commit=True).committed
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(worker, range(2))) == [False, True]
    counts = get_counts()
    assert counts["vendors"] == counts["purchase_orders"] == 1
    assert counts["goods_receipts"] == 2
    assert not check_import(parse_csvs(workspace), commit=True).committed
    assert get_counts() == counts


@pytest.mark.parametrize("kind,column", [("order_lines","quantity"), ("goods_receipts","received_quantity")])
@pytest.mark.parametrize("invalid", ["20%", "₹2", "1.25"])
def test_invalid_quantity_units_roll_back_csv(workspace, kind, column, invalid):
    import csv
    import io
    rows = list(csv.reader(io.StringIO(workspace[kind].decode("utf-8-sig"))))
    rows[1][rows[0].index(column)] = invalid
    buffer = io.StringIO()
    csv.writer(buffer).writerows(rows)
    workspace[kind] = buffer.getvalue().encode()
    before = get_counts()
    result = check_import(parse_csvs(workspace), commit=True)
    assert (kind, 2) in result.row_errors
    assert not result.committed and get_counts() == before
