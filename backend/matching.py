from contextlib import nullcontext

import json
from decimal import Decimal, InvalidOperation
from collections import defaultdict

from sqlalchemy import select, func

from backend.database import get_db
from backend.po_suggestions import suggest_purchase_orders
from backend.financial import (
    to_decimal,
    to_paise as money_to_paise,
    has_excess_precision
)
from backend.models import (
    Vendor,
    PurchaseOrder,
    PurchaseOrderItem,
    GoodsReceipt,
    Invoice,
    InvoiceItem,
)


def normalize(value):
    return str(value or "").strip().upper()


def to_paise(value):

    if has_excess_precision(value):
        raise ValueError("Invalid monetary precision.")

    return money_to_paise(value)


def match_invoice(invoice, session=None):
    checks = []
    matched_items = []
    three_way_lines = []
    po_suggestions = []

    vendor_id = None
    po_id = None

    def add_check(name, status, message, evidence=None, code=None):
        checks.append({
            "check": name,
            "code": code,
            "status": status,
            "message": message,
            "evidence": evidence or {}
        })

    def build_result():
        failed = sum(
            c["status"] == "FAILED" for c in checks
        )

        warnings = sum(
            c["status"] == "WARNING" for c in checks
        )

        passed = sum(
            c["status"] == "PASSED" for c in checks
        )

        return {
            "status": (
                "FAILED" if failed else
                "REVIEW" if warnings else
                "MATCHED"
            ),
            "is_matched": bool(checks) and not failed and not warnings,
            "vendor_id": vendor_id,
            "po_id": po_id,
            "passed_checks": passed,
            "failed_checks": failed,
            "warning_checks": warnings,
            "checks": checks,
            "matched_items": matched_items,
            "three_way_lines": three_way_lines,
            "po_suggestions": po_suggestions
        }

    with (
        get_db() if session is None
        else nullcontext(session)
    ) as db:

        # 1. Vendor verification

        gstin = normalize(invoice.get("vendor_gstin"))

        vendor = None

        if gstin:
            vendor = db.scalar(
                select(Vendor).where(
                    func.upper(Vendor.gstin) == gstin
                )
            )

        if vendor is None:
            add_check(
                "Vendor verification",
                "WARNING",
                "Vendor could not be verified.",
                {"invoice_gstin": gstin},
                code='UNKNOWN_VENDOR'
            )

            return build_result()

        vendor_id = vendor.id

        add_check(
            "Vendor verification",
            "PASSED",
            "Vendor found in registered vendor master.",
            {"vendor_code": vendor.vendor_code},
                code='CHECK_PASSED'
        )

        if normalize(vendor.name) != normalize(
            invoice.get("vendor_name")
        ):
            add_check(
                "Vendor name verification",
                "WARNING",
                "Invoice vendor name differs from vendor master.",
                code='VENDOR_NAME_MISMATCH'
            )

        # 2. Vendor status

        if vendor.status != "ACTIVE":
            add_check(
                "Vendor status",
                "FAILED",
                "Vendor is not active.",
                code='INACTIVE_VENDOR'
            )
        else:
            add_check(
                "Vendor status",
                "PASSED",
                "Vendor is active.",
                code='CHECK_PASSED'
            )

        # 3. Bank account verification

        bank_account = normalize(invoice.get("bank_account"))
        ifsc = normalize(invoice.get("ifsc_code"))

        if not bank_account or not ifsc:
            add_check(
                "Bank verification",
                "WARNING",
                "Bank account or IFSC is missing.",
                code='MISSING_BANK'
            )

        elif (
            bank_account != normalize(vendor.bank_account)
            or ifsc != normalize(vendor.ifsc)
        ):
            add_check(
                "Bank verification",
                "FAILED",
                "Bank details differ from registered vendor records.",
                {"account_matches": bank_account == normalize(vendor.bank_account),
                 "ifsc_matches": ifsc == normalize(vendor.ifsc)},
                code='BANK_MISMATCH'
            )

        else:
            add_check(
                "Bank verification",
                "PASSED",
                "Bank details match vendor master.",
                code='CHECK_PASSED'
            )

        # 4. Purchase order verification

        po_number = normalize(invoice.get("po_number"))

        if not po_number or po_number in {
            "NOT PROVIDED", "N/A", "NONE", "NULL"
        }:
            add_check(
                "Purchase order verification",
                "WARNING",
                "Purchase order number is missing.",
                code='MISSING_PO'
            )

            po_suggestions = suggest_purchase_orders(
                invoice,
                vendor_id,
                db,
            )

            return build_result()

        po = db.scalar(
            select(PurchaseOrder).where(
                PurchaseOrder.po_number == po_number
            )
        )

        if po is None:
            add_check(
                "Purchase order verification",
                "WARNING",
                "Purchase order not found.",
                {"po_number": po_number},
                code='PO_NOT_FOUND'
            )

            po_suggestions = suggest_purchase_orders(
                invoice,
                vendor_id,
                db,
            )

            return build_result()

        po_id = po.id

        add_check(
            "Purchase order verification",
            "PASSED",
            "Purchase order found.",
            {"po_number": po.po_number},
                code='CHECK_PASSED'
        )

        # 5. PO ownership

        if po.vendor_id != vendor.id:
            add_check(
                "PO ownership",
                "FAILED",
                "Purchase order belongs to a different vendor.",
                code='PO_VENDOR_MISMATCH'
            )

            return build_result()

        add_check(
            "PO ownership",
            "PASSED",
            "Purchase order belongs to the verified vendor.",
                code='CHECK_PASSED'
        )

        # 6. PO status

        if po.status != "OPEN":
            add_check(
                "PO status",
                "FAILED",
                "Purchase order is not open.",
                code='PO_NOT_OPEN'
            )
        else:
            add_check(
                "PO status",
                "PASSED",
                "Purchase order is open.",
                code='CHECK_PASSED'
            )

        # 7. Currency verification

        if normalize(invoice.get("currency")) != normalize(po.currency):
            add_check(
                "Currency verification",
                "FAILED",
                "Invoice and purchase order currencies differ.",
                code='CURRENCY_MISMATCH'
            )
        else:
            add_check(
                "Currency verification",
                "PASSED",
                "Invoice currency matches purchase order.",
                code='CHECK_PASSED'
            )

        # Cumulative PO monetary verification

        try:
            invoice_total = to_paise(
                invoice.get("total_amount")
            )

            if invoice_total < 0:
                raise ValueError("Negative invoice total.")

        except (ValueError, TypeError, InvalidOperation, OverflowError):

            add_check(
                "PO monetary limit",
                "FAILED",
                "Invoice total is missing or invalid.",
                code='INVALID_INVOICE_TOTAL'
            )

        else:

            previously_billed_amount = db.scalar(
                select(
                    func.coalesce(
                        func.sum(Invoice.total_amount), 0
                    )
                ).where(
                    Invoice.po_id == po.id,
                    Invoice.status.in_([
                        "PAYMENT_READY",
                        "APPROVED",
                        "PAID",
                        "RECOVERY_HOLD"
                    ])
                )
            )

            remaining_amount = max(
                0, po.total_amount - previously_billed_amount
            )

            exceeds_limit = (
                previously_billed_amount + invoice_total
                > po.total_amount
            )

            add_check(
                "PO monetary limit",
                "FAILED" if exceeds_limit else "PASSED",
                (
                    "Invoice exceeds remaining PO monetary balance."
                    if exceeds_limit else
                    "Invoice is within remaining PO monetary balance."
                ),
                {
                    "currency": po.currency,
                    "po_total_paise": po.total_amount,
                    "previously_billed_paise": previously_billed_amount,
                    "remaining_balance_paise": remaining_amount,
                    "invoice_total_paise": invoice_total,
                    "projected_billed_paise": (
                        previously_billed_amount + invoice_total
                    ),
                    "excess_amount_paise": max(
                        0,
                        previously_billed_amount
                        + invoice_total
                        - po.total_amount
                    ),
                    "tax_inclusive": True
                },
                code="PO_MONETARY_LIMIT_EXCEEDED" if exceeds_limit else "CHECK_PASSED"
            )

        # 8. Retrieve purchase order items

        po_items = db.scalars(
            select(PurchaseOrderItem).where(
                PurchaseOrderItem.po_id == po.id
            )
        ).all()

        item_map = {
            normalize(item.item_code): item
            for item in po_items
        }

        requested_quantities = defaultdict(int)

        invoice_items = invoice.get("items")

        if not isinstance(invoice_items, list) or not invoice_items:
            add_check(
                "Line items",
                "FAILED",
                "Invoice contains no valid line items.",
                code='INVALID_LINE_ITEMS'
            )

            return build_result()

        # 9. Line item matching

        for index, item in enumerate(invoice_items, start=1):

            if not isinstance(item, dict):
                add_check(
                    f"Item {index}",
                    "FAILED",
                    "Invalid line item structure.",
                code='INVALID_ITEM_STRUCTURE'
                )
                continue

            item_code = normalize(item.get("item_code"))

            po_item = item_map.get(item_code)

            if po_item is None:
                add_check(
                    f"Item {index} identification",
                    "WARNING",
                    "Invoice item not found in purchase order.",
                    {"item_code": item_code},
                code='UNKNOWN_ITEM'
                )
                continue

            try:
                quantity = to_decimal(item.get("quantity"))
                unit_price = to_paise(item.get("unit_price"))
                tax_rate = to_decimal(item.get("tax_rate"))

                if quantity <= 0 or quantity != quantity.to_integral_value():
                    raise ValueError("Invalid quantity.")

                if unit_price < 0 or not 0 <= tax_rate <= 100:
                    raise ValueError("Invalid price or tax rate.")

                quantity = int(quantity)

            except (ValueError, TypeError, InvalidOperation):
                add_check(
                    f"Item {index} numeric validation",
                    "FAILED",
                    "Invalid quantity, price or tax rate.",
                code='INVALID_ITEM_NUMERIC'
                )
                continue

            requested_quantities[po_item.id] += quantity

            add_check(
                f"Item {index} identification",
                "PASSED",
                "Invoice item found in purchase order.",
                {"item_code": item_code},
                code='CHECK_PASSED'
            )

            # Unit price comparison

            if unit_price != po_item.unit_price:
                add_check(
                    f"Item {index} price",
                    "FAILED",
                    "Invoice unit price differs from PO price.",
                    {
                        "invoice_price": unit_price / 100,
                        "po_price": po_item.unit_price / 100
                    },
                code='UNIT_PRICE_MISMATCH'
                )
            else:
                add_check(
                    f"Item {index} price",
                    "PASSED",
                    "Unit price matches purchase order.",
                code='CHECK_PASSED'
                )

            # Tax rate comparison

            if tax_rate * 100 != po_item.tax_rate_bps:
                add_check(
                    f"Item {index} tax rate",
                    "FAILED",
                    "Invoice tax rate differs from PO tax rate.",
                code='TAX_RATE_MISMATCH'
                )
            else:
                add_check(
                    f"Item {index} tax rate",
                    "PASSED",
                    "Tax rate matches purchase order.",
                code='CHECK_PASSED'
                )

            matched_items.append({
                "po_item_id": po_item.id,
                "item_code": item_code,
                "quantity": quantity,
                "unit_price_paise": unit_price
            })

        # 10. Quantity and goods receipt matching

        for po_item in po_items:

            requested = requested_quantities.get(po_item.id, 0)

            if requested == 0:
                continue

            received = db.scalar(
                select(
                    func.coalesce(
                        func.sum(GoodsReceipt.received_quantity), 0
                    )
                ).where(
                    GoodsReceipt.po_item_id == po_item.id
                )
            )

            previously_billed = db.scalar(
                select(
                    func.coalesce(
                        func.sum(InvoiceItem.quantity), 0
                    )
                )
                .join(
                    Invoice,
                    Invoice.id == InvoiceItem.invoice_id
                )
                .where(
                    InvoiceItem.po_item_id == po_item.id,
                    Invoice.status.in_([
                        "PAYMENT_READY",
                        "APPROVED",
                        "PAID",
                        "RECOVERY_HOLD"
                    ])
                )
            )

            remaining_ordered = max(
                0, po_item.quantity - previously_billed
            )

            remaining_received = max(
                0, received - previously_billed
            )

            evidence = {
                "item_code": po_item.item_code,
                "ordered_quantity": po_item.quantity,
                "received_quantity": received,
                "previously_billed": previously_billed,
                "invoice_quantity": requested,
                "remaining_ordered": remaining_ordered,
                "remaining_received": remaining_received
            }

            invoice_prices = sorted({
                item["unit_price_paise"]
                for item in matched_items
                if item["po_item_id"] == po_item.id
            })

            shortage = max(
                0, requested - remaining_received
            )

            three_way_lines.append({
                "item_code": po_item.item_code,
                "description": getattr(
                    po_item, "description", None
                ) or po_item.item_code,
                "currency": po.currency,
                "ordered_quantity": po_item.quantity,
                "received_quantity": received,
                "previously_billed": previously_billed,
                "invoice_quantity": requested,
                "remaining_ordered": remaining_ordered,
                "remaining_received": remaining_received,
                "projected_billed": previously_billed + requested,
                "shortage_quantity": shortage,
                "excess_order_quantity": max(
                    0, requested - remaining_ordered
                ),
                "shortage_value_paise": (
                    shortage * po_item.unit_price
                ),
                "po_unit_price_paise": po_item.unit_price,
                "invoice_unit_prices_paise": invoice_prices,
                "price_matches": all(
                    price == po_item.unit_price
                    for price in invoice_prices
                ),
                "quantity_status": (
                    "ORDER_LIMIT_EXCEEDED"
                    if requested > remaining_ordered
                    else "NO_GOODS_RECEIVED"
                    if remaining_received == 0
                    else "PARTIAL_DELIVERY"
                    if shortage > 0
                    else "MATCHED"
                ),
            })

            if requested > remaining_ordered:
                add_check(
                    f"{po_item.item_code} ordered quantity",
                    "FAILED",
                    "Invoice exceeds remaining ordered quantity.",
                    evidence,
                code='ORDER_QUANTITY_EXCEEDED'
                )
            else:
                add_check(
                    f"{po_item.item_code} ordered quantity",
                    "PASSED",
                    "Invoice is within remaining ordered quantity.",
                    evidence,
                code='CHECK_PASSED'
                )

            if remaining_received == 0:
                add_check(
                    f"{po_item.item_code} goods receipt",
                    "FAILED",
                    "No unbilled received goods are available.",
                    evidence,
                code='NO_GOODS_RECEIVED'
                )

            elif requested > remaining_received:

                shortage = requested - remaining_received

                add_check(
                    f"{po_item.item_code} goods receipt",
                    "WARNING",
                    "Invoice quantity exceeds available received goods.",
                    {
                        **evidence,
                        "shortage_quantity": shortage,
                        "shortage_value_before_tax": (
                            shortage * po_item.unit_price / 100
                        )
                    },
                code='PARTIAL_DELIVERY'
                )

            else:
                add_check(
                    f"{po_item.item_code} goods receipt",
                    "PASSED",
                    "Sufficient received goods are available.",
                    evidence,
                code='CHECK_PASSED'
                )

    return build_result()


if __name__ == "__main__":
    from backend.extraction import extract_invoice

    invoice = extract_invoice(
        "sample_invoices/01_genuine_invoice.pdf"
    )

    result = match_invoice(invoice)

    print("PayGuard AI - Three-way Matching")
    print("=" * 50)
    print(json.dumps(result, indent=4))
    print("=" * 50)
