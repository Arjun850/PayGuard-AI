"""Advisory purchase order matching and ranking."""

from collections import defaultdict
from decimal import DecimalException

from rapidfuzz import fuzz
from sqlalchemy import select, func

from backend.financial import (
    to_decimal,
    to_paise,
    has_excess_precision,
)

from backend.models import (
    Vendor,
    PurchaseOrder,
    PurchaseOrderItem,
    GoodsReceipt,
    Invoice,
    InvoiceItem,
)


RESERVED_STATUSES = (
    "PAYMENT_READY",
    "APPROVED",
    "PAID",
    "RECOVERY_HOLD",
)


def normalize(value):
    return str(value or "").strip().upper()


def safe_price(value):

    try:
        if has_excess_precision(value):
            return None

        result = to_paise(value)

        return result if result >= 0 else None

    except (
        ValueError, TypeError,
        DecimalException, OverflowError
    ):
        return None


def safe_quantity(value):

    try:
        quantity = to_decimal(value)

        if quantity <= 0:
            return None

        if quantity != quantity.to_integral_value():
            return None

        return int(quantity)

    except (
        ValueError, TypeError,
        DecimalException, OverflowError
    ):
        return None


def find_item(line, po_items):

    code = normalize(line.get("item_code"))

    if code:

        for item in po_items:

            if normalize(item.item_code) == code:
                return item, 100, "EXACT_ITEM_CODE"

    description = normalize(line.get("description"))

    if not description:
        return None, 0, "NO_MATCH"

    ranked = sorted(
        [
            (
                int(fuzz.token_sort_ratio(
                    description,
                    normalize(item.description),
                )),
                item.id,
                item,
            )
            for item in po_items
        ],
        key=lambda row: (-row[0], row[1]),
    )

    if not ranked or ranked[0][0] < 85:
        return None, 0, "NO_MATCH"

    if (
        len(ranked) > 1
        and ranked[0][0] == ranked[1][0]
    ):
        return None, 0, "AMBIGUOUS_DESCRIPTION"

    score, _, item = ranked[0]

    return item, score, "DESCRIPTION_SIMILARITY"


def suggest_purchase_orders(invoice, vendor_id, session):

    vendor = session.get(Vendor, vendor_id)

    if vendor is None or vendor.status != "ACTIVE":
        return []

    if normalize(vendor.gstin) != normalize(
        invoice.get("vendor_gstin")
    ):
        return []

    if normalize(vendor.name) != normalize(
        invoice.get("vendor_name")
    ):
        return []

    currency = normalize(invoice.get("currency"))

    lines = invoice.get("items")

    if (
        not currency
        or not isinstance(lines, list)
        or not lines
        or not all(isinstance(line, dict) for line in lines)
    ):
        return []

    invoice_total = safe_price(
        invoice.get("total_amount")
    )

    orders = session.scalars(
        select(PurchaseOrder).where(
            PurchaseOrder.vendor_id == vendor_id,
            PurchaseOrder.status == "OPEN",
            func.upper(PurchaseOrder.currency) == currency,
        )
    ).all()

    suggestions = []

    for po in orders:

        billed_amount = session.scalar(
            select(
                func.coalesce(
                    func.sum(Invoice.total_amount), 0
                )
            ).where(
                Invoice.po_id == po.id,
                Invoice.status.in_(RESERVED_STATUSES),
            )
        )

        remaining_amount = max(
            0, po.total_amount - billed_amount
        )

        if remaining_amount == 0:
            continue

        po_items = session.scalars(
            select(PurchaseOrderItem).where(
                PurchaseOrderItem.po_id == po.id
            )
        ).all()

        identity_points = 0
        price_matches = 0
        matched_count = 0

        requested = defaultdict(int)
        selected_items = {}
        line_evidence = []

        quantity_valid = True

        for line in lines:

            item, similarity, method = find_item(
                line, po_items
            )

            if item is None:

                quantity_valid = False

                line_evidence.append({
                    "invoice_item": line.get("description"),
                    "match_method": method,
                })

                continue

            matched_count += 1
            identity_points += similarity

            price = safe_price(line.get("unit_price"))
            quantity = safe_quantity(line.get("quantity"))

            price_match = price == item.unit_price

            if price_match:
                price_matches += 1

            if quantity is None:
                quantity_valid = False
            else:
                requested[item.id] += quantity
                selected_items[item.id] = item

            line_evidence.append({
                "invoice_item": line.get("description"),
                "po_item_code": item.item_code,
                "match_method": method,
                "similarity": similarity,
                "price_matches": price_match,
                "invoice_price_paise": price,
                "po_price_paise": item.unit_price,
            })

        if not matched_count:
            continue

        quantity_evidence = []

        ordered_ok = quantity_valid
        received_ok = quantity_valid

        for item_id, quantity in requested.items():

            item = selected_items[item_id]

            received = session.scalar(
                select(
                    func.coalesce(
                        func.sum(GoodsReceipt.received_quantity), 0
                    )
                ).where(
                    GoodsReceipt.po_item_id == item_id
                )
            )

            billed = session.scalar(
                select(
                    func.coalesce(
                        func.sum(InvoiceItem.quantity), 0
                    )
                ).join(
                    Invoice,
                    Invoice.id == InvoiceItem.invoice_id,
                ).where(
                    InvoiceItem.po_item_id == item_id,
                    Invoice.status.in_(RESERVED_STATUSES),
                )
            )

            remaining_ordered = max(
                0, item.quantity - billed
            )

            remaining_received = max(
                0, received - billed
            )

            ordered_ok &= quantity <= remaining_ordered
            received_ok &= quantity <= remaining_received

            quantity_evidence.append({
                "item_code": item.item_code,
                "ordered_quantity": item.quantity,
                "received_quantity": received,
                "previously_billed": billed,
                "requested_quantity": quantity,
                "remaining_ordered": remaining_ordered,
                "remaining_received": remaining_received,
            })

        balance_ok = (
            invoice_total is not None
            and invoice_total <= remaining_amount
        )

        breakdown = {
            "item_identity": (
                45 * identity_points // (100 * len(lines))
            ),
            "unit_price": (
                20 * price_matches // len(lines)
            ),
            "ordered_quantity": 15 if ordered_ok else 0,
            "received_quantity": 10 if received_ok else 0,
            "monetary_balance": 10 if balance_ok else 0,
        }

        suggestions.append({
            "po_id": po.id,
            "po_number": po.po_number,
            "currency": po.currency,
            "status": po.status,
            "match_score": sum(breakdown.values()),
            "score_breakdown": breakdown,
            "matched_lines": matched_count,
            "total_lines": len(lines),
            "remaining_balance_paise": remaining_amount,
            "invoice_total_paise": invoice_total,
            "balance_sufficient": balance_ok,
            "ordered_quantity_sufficient": bool(ordered_ok),
            "received_quantity_sufficient": bool(received_ok),
            "line_evidence": line_evidence,
            "quantity_evidence": quantity_evidence,
            "advisory_only": True,
        })

    suggestions.sort(
        key=lambda row: (
            -row["match_score"],
            row["po_number"],
        )
    )

    return suggestions[:3]
