"""Trusted procurement records shared by operator forms and CSV imports."""

from contextlib import contextmanager
from datetime import date
from decimal import Decimal
import json
import re

from sqlalchemy import func, or_, select, text

from backend.database import get_db
from backend.financial import has_excess_precision, to_decimal, to_paise
from backend.models import (
    GoodsReceipt, Invoice, InvoiceItem, MasterDataEvent, PurchaseOrder,
    PurchaseOrderItem, Vendor,
)
from backend.po_suggestions import RESERVED_STATUSES
from backend.supplier_email import valid_email


SUPPORTED_CURRENCIES = ("INR", "USD", "EUR", "GBP")
SQLITE_INT_MAX = (1 << 63) - 1


@contextmanager
def master_transaction():
    """Reserve the SQLite writer slot before validating current balances."""
    with get_db() as db:
        db.execute(text("BEGIN IMMEDIATE"))
        yield db


def _text(value, field, limit):
    if not isinstance(value, str) or not value.isprintable():
        raise ValueError(f"{field} must be a single line of text.")
    value = value.strip()
    if not value or len(value) > limit:
        raise ValueError(f"{field} must contain 1–{limit} characters.")
    return value


def _reference(value, field):
    value = _text(value, field, 50).upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9./_-]{0,49}", value):
        raise ValueError(f"{field} contains invalid characters.")
    return value


def _date(value, label):
    try:
        formatted = date.fromisoformat(str(value))
        if formatted.isoformat() != str(value):
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError(f"{label} must be a valid date in YYYY-MM-DD format.") from None
    if formatted > date.today():
        raise ValueError(f"{label} cannot be in the future.")
    return formatted.isoformat()


def _quantity(value):
    if isinstance(value, str) and not re.fullmatch(r"[0-9]+(?:\.0+)?", value.strip()):
        raise ValueError("Quantity must be expressed in whole units.")
    amount = to_decimal(value)
    if amount <= 0 or amount > SQLITE_INT_MAX or amount != amount.to_integral_value():
        raise ValueError("Quantity must be a positive whole number within storage limits.")
    return int(amount)


def _email(value):
    if value is None or value == "":
        return None
    value = _text(value, "Email", 200)
    if not valid_email(value):
        raise ValueError("Enter a valid contact email.")
    return value


def _event(db, entity_type, entity_id, operation, after, before=None):
    db.add(MasterDataEvent(
        entity_type=entity_type, entity_id=entity_id, operation=operation,
        actor="Shared workspace operator", result="SUCCESS",
        before_json=json.dumps(before) if before is not None else None,
        after_json=json.dumps(after),
    ))
    db.flush()


def _vendor_view(vendor):
    return {
        "vendor_code": vendor.vendor_code, "name": vendor.name, "gstin": vendor.gstin,
        "email": vendor.email, "bank_account": "••••" + vendor.bank_account[-4:],
        "ifsc": vendor.ifsc, "status": vendor.status,
    }


def create_vendor(db, data):
    code = _reference(data.get("vendor_code"), "Vendor code")
    gstin = _text(data.get("gstin"), "GSTIN", 15).upper()
    if not re.fullmatch(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]", gstin):
        raise ValueError("GSTIN must match the 15-character registration format.")
    account = _text(data.get("bank_account"), "Bank account", 22).upper()
    if not re.fullmatch(r"(?:[0-9]{9,18}|DEMO[0-9]{6,18})", account):
        raise ValueError("Use a 9–18 digit account or a DEMO account with 6–18 digits.")
    ifsc = _text(data.get("ifsc"), "IFSC", 11).upper()
    if not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", ifsc):
        raise ValueError("IFSC must contain four letters, 0 and six branch characters.")
    if db.scalar(select(Vendor.id).where(or_(
        func.upper(Vendor.vendor_code) == code, func.upper(Vendor.gstin) == gstin,
    )).limit(1)):
        raise ValueError("A vendor with this code or GSTIN already exists.")
    vendor = Vendor(
        vendor_code=code, name=_text(data.get("name"), "Vendor name", 200),
        gstin=gstin, email=_email(data.get("email")),
        bank_account=account, ifsc=ifsc, status="ACTIVE",
    )
    db.add(vendor)
    _event(db, "Vendor", code, "CREATE", _vendor_view(vendor))
    return vendor


def _find_vendor(db, vendor_code):
    code = _reference(vendor_code, "Vendor code")
    vendor = db.scalar(select(Vendor).where(func.upper(Vendor.vendor_code) == code))
    if vendor is None:
        raise ValueError("Vendor code does not exist.")
    return vendor


def update_vendor(db, vendor_code, *, name, email, status, expected=None):
    vendor = _find_vendor(db, vendor_code)
    before = _vendor_view(vendor)
    if expected is not None and expected != before:
        raise ValueError("Vendor details changed. Refresh and review the current record.")
    if status not in ("ACTIVE", "INACTIVE"):
        raise ValueError("Vendor status must be ACTIVE or INACTIVE.")
    name = _text(name, "Vendor name", 200)
    email = _email(email)
    vendor.name, vendor.email, vendor.status = name, email, status
    after = _vendor_view(vendor)
    if before != after:
        _event(db, "Vendor", vendor.vendor_code, "UPDATE", after, before)
    return vendor


def validate_order_line(data):
    if not isinstance(data, dict):
        raise ValueError("Provide a purchase order line.")
    quantity = _quantity(data.get("quantity"))
    raw_price = data.get("unit_price")
    if isinstance(raw_price, str) and ("%" in raw_price or "₹" in raw_price):
        raise ValueError("Unit price must be a monetary amount.")
    unit_price = to_decimal(raw_price)
    raw_rate = data.get("tax_rate")
    if isinstance(raw_rate, str) and "₹" in raw_rate:
        raise ValueError("Tax rate must be a percentage.")
    tax_rate = to_decimal(raw_rate)
    if unit_price <= 0 or unit_price > SQLITE_INT_MAX or has_excess_precision(unit_price):
        raise ValueError("Unit price must be positive and have at most two decimal places.")
    if not 0 <= tax_rate <= 100 or has_excess_precision(tax_rate):
        raise ValueError("Tax rate must be 0–100 with at most two decimal places.")
    price_paise = to_paise(unit_price)
    rate_bps = int(tax_rate * 100)
    net = quantity * price_paise
    # Round half up once per line, the same way as the invoice validator.
    gross = net + (net * rate_bps + 5000) // 10000
    if gross > SQLITE_INT_MAX:
        raise ValueError("Line amount exceeds the supported storage limit.")
    return {
        "item_code": _reference(data.get("item_code"), "Item code"),
        "description": _text(data.get("description"), "Description", 300),
        "quantity": quantity, "unit_price": price_paise, "tax_rate_bps": rate_bps,
        "gross_paise": gross,
    }


def create_purchase_order(db, data, lines):
    number = _reference(data.get("po_number"), "PO number")
    if db.scalar(select(PurchaseOrder.id).where(func.upper(PurchaseOrder.po_number) == number)):
        raise ValueError("Purchase order number already exists.")
    vendor = _find_vendor(db, data.get("vendor_code"))
    if vendor.status != "ACTIVE":
        raise ValueError("Select an active vendor.")
    currency = _text(data.get("currency"), "Currency", 3).upper()
    if currency not in SUPPORTED_CURRENCIES:
        raise ValueError("Choose a supported two-decimal currency.")
    issued = _date(data.get("order_date"), "Order date")
    if not lines:
        raise ValueError("Include at least one purchase order line.")
    items = []
    codes = set()
    total = 0
    for index, raw in enumerate(lines, start=1):
        try:
            item = validate_order_line(raw)
            if item["item_code"] in codes:
                raise ValueError("Duplicate item code on this order.")
            codes.add(item["item_code"])
            total += item.pop("gross_paise")
            if total > SQLITE_INT_MAX:
                raise ValueError("Order total exceeds the supported storage limit.")
        except ValueError as exc:
            raise ValueError(f"Line {index}: {exc}") from None
        items.append(item)
    order = PurchaseOrder(po_number=number, vendor_id=vendor.id, order_date=issued,
                          currency=currency, total_amount=total, status="OPEN")
    db.add(order)
    db.flush()
    db.add_all(PurchaseOrderItem(po_id=order.id, **item) for item in items)
    _event(db, "Purchase order", number, "CREATE", {
        "vendor_code": vendor.vendor_code, "order_date": issued, "currency": currency,
        "total_paise": total, "status": order.status, "line_count": len(items),
    })
    return order


def _find_order(db, po_number):
    number = _reference(po_number, "PO number")
    order = db.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == number))
    if order is None:
        raise ValueError("Purchase order does not exist.")
    return order


def record_receipt(db, data):
    order = _find_order(db, data.get("po_number"))
    if order.status != "OPEN":
        raise ValueError("Receipts require an open purchase order.")
    if db.get(Vendor, order.vendor_id).status != "ACTIVE":
        raise ValueError("Receipts require an active vendor.")
    code = _reference(data.get("item_code"), "Item code")
    item = db.scalar(select(PurchaseOrderItem).where(
        PurchaseOrderItem.po_id == order.id, func.upper(PurchaseOrderItem.item_code) == code,
    ))
    if item is None:
        raise ValueError("Item does not belong to this purchase order.")
    number = _reference(data.get("receipt_number"), "Receipt reference")
    if db.scalar(select(GoodsReceipt.id).where(
        GoodsReceipt.po_item_id == item.id, func.upper(GoodsReceipt.receipt_number) == number,
    )):
        raise ValueError("Receipt reference already exists for this order item.")
    received_on = _date(data.get("receipt_date"), "Receipt date")
    if received_on < order.order_date:
        raise ValueError("Receipt date precedes the purchase order.")
    quantity = _quantity(data.get("received_quantity"))
    received = db.scalar(select(func.coalesce(func.sum(GoodsReceipt.received_quantity), 0))
                         .where(GoodsReceipt.po_item_id == item.id))
    if received + quantity > item.quantity:
        raise ValueError(f"Receipt exceeds the pending delivery of {item.quantity - received} units.")
    receipt = GoodsReceipt(receipt_number=number, po_item_id=item.id,
                           received_quantity=quantity, receipt_date=received_on)
    db.add(receipt)
    _event(db, "Goods receipt", number, "CREATE", {
        "po_number": order.po_number, "item_code": item.item_code, "received_quantity": quantity,
        "receipt_date": received_on, "cumulative_received": received + quantity,
    })
    return receipt


def list_vendors():
    with get_db() as db:
        return [_vendor_view(v) for v in db.scalars(select(Vendor).order_by(Vendor.vendor_code))]


def list_purchase_orders():
    billed = (select(Invoice.po_id, func.sum(Invoice.total_amount).label("amount"))
              .where(Invoice.status.in_(RESERVED_STATUSES)).group_by(Invoice.po_id).subquery())
    with get_db() as db:
        rows = db.execute(select(PurchaseOrder, Vendor.vendor_code, func.coalesce(billed.c.amount, 0))
                          .join(Vendor, PurchaseOrder.vendor_id == Vendor.id)
                          .outerjoin(billed, PurchaseOrder.id == billed.c.po_id)
                          .order_by(PurchaseOrder.id.desc()))
        return [{
            "po_number": po.po_number, "vendor_code": code, "order_date": po.order_date,
            "currency": po.currency, "status": po.status, "total_paise": po.total_amount,
            "billed_paise": amount, "remaining_paise": po.total_amount - amount,
        } for po, code, amount in rows]


def _order_lines(db, order):
    received = (select(GoodsReceipt.po_item_id, func.sum(GoodsReceipt.received_quantity).label("qty"))
                .group_by(GoodsReceipt.po_item_id).subquery())
    billed = (select(InvoiceItem.po_item_id, func.sum(InvoiceItem.quantity).label("qty"))
              .join(Invoice, InvoiceItem.invoice_id == Invoice.id)
              .where(Invoice.status.in_(RESERVED_STATUSES)).group_by(InvoiceItem.po_item_id).subquery())
    rows = db.execute(select(PurchaseOrderItem, func.coalesce(received.c.qty, 0),
                             func.coalesce(billed.c.qty, 0))
                      .outerjoin(received, PurchaseOrderItem.id == received.c.po_item_id)
                      .outerjoin(billed, PurchaseOrderItem.id == billed.c.po_item_id)
                      .where(PurchaseOrderItem.po_id == order.id).order_by(PurchaseOrderItem.id))
    return [{
        "item_code": item.item_code, "description": item.description, "ordered": item.quantity,
        "received": delivered, "billed": invoiced, "pending_delivery": item.quantity - delivered,
        "available_to_bill": delivered - invoiced, "unit_price_paise": item.unit_price,
        "tax_rate": Decimal(item.tax_rate_bps) / 100,
    } for item, delivered, invoiced in rows]


def list_order_lines(po_number):
    with get_db() as db:
        return _order_lines(db, _find_order(db, po_number))


def close_purchase_order(db, po_number):
    order = _find_order(db, po_number)
    if order.status != "OPEN":
        raise ValueError("Purchase order is already closed.")
    if any(line["billed"] != line["received"] for line in _order_lines(db, order)):
        raise ValueError("Reconcile received and billed quantities before closing this order.")
    order.status = "CLOSED"
    _event(db, "Purchase order", order.po_number, "CLOSE", {"status": "CLOSED"}, {"status": "OPEN"})


def list_receipts():
    with get_db() as db:
        rows = db.execute(select(GoodsReceipt, PurchaseOrder.po_number, PurchaseOrderItem.item_code)
                          .join(PurchaseOrderItem, GoodsReceipt.po_item_id == PurchaseOrderItem.id)
                          .join(PurchaseOrder, PurchaseOrderItem.po_id == PurchaseOrder.id)
                          .order_by(GoodsReceipt.id.desc()))
        return [{
            "receipt_number": gr.receipt_number, "po_number": number, "item_code": code,
            "received_quantity": gr.received_quantity, "receipt_date": gr.receipt_date,
        } for gr, number, code in rows]


def list_master_events():
    with get_db() as db:
        rows = db.scalars(select(MasterDataEvent).order_by(MasterDataEvent.id.desc()))
        return [{
            "timestamp": event.created_at.isoformat(sep=" ", timespec="seconds"),
            "entity_type": event.entity_type, "entity_id": event.entity_id,
            "operation": event.operation, "actor": event.actor, "result": event.result,
            "before": json.loads(event.before_json) if event.before_json else None,
            "after": json.loads(event.after_json),
        } for event in rows]
