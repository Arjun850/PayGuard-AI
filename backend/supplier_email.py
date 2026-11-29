"""Evidence-based supplier email drafts. No email sending."""

import re

from backend.database import get_db
from backend.models import Vendor, PurchaseOrder


REQUESTS = {
    "MISSING_PO": (
        "Please provide the correct purchase order reference."
    ),
    "PO_NOT_FOUND": (
        "Please confirm the purchase order reference "
        "and provide the corresponding purchase order."
    ),
    "PARTIAL_DELIVERY": (
        "Please confirm the delivered quantities and provide "
        "the relevant delivery documentation."
    ),
    "NO_GOODS_RECEIVED": (
        "Please provide proof of delivery for the invoiced goods."
    ),
    "ORDER_QUANTITY_EXCEEDED": (
        "Please reconcile the invoiced quantity against "
        "the agreed purchase order."
    ),
    "PO_MONETARY_LIMIT_EXCEEDED": (
        "Please reconcile the invoice amount against "
        "the agreed purchase order value."
    ),
    "UNIT_PRICE_MISMATCH": (
        "Please verify the unit prices against the purchase order "
        "and provide a revised invoice if necessary."
    ),
    "TAX_RATE_MISMATCH": (
        "Please verify the applicable tax rate and provide "
        "a corrected tax breakdown."
    ),
    "BANK_MISMATCH": (
        "The payment information requires verification. "
        "Please contact our accounts payable team through "
        "the established secure verification channel."
    ),
    "MISSING_BANK": (
        "Please contact our accounts payable team through "
        "the established secure channel to verify payment information."
    ),
    "UNKNOWN_ITEM": (
        "Please confirm the item codes and descriptions "
        "against the purchase order."
    ),
    "CURRENCY_MISMATCH": (
        "Please confirm the agreed invoice currency."
    ),
    "PO_VENDOR_MISMATCH": (
        "Please confirm the purchase order associated "
        "with this invoice."
    ),
    "PO_NOT_OPEN": (
        "Please confirm the applicable purchase order "
        "with our procurement team."
    ),
}


def normalize(value):
    return str(value or "").strip().upper()


def safe_reference(value):

    value = str(value or "").strip()

    if re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._/-]{0,79}",
        value,
    ):
        return value

    return None


def safe_supplier_name(value):
    value = str(value or "").strip()

    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .,&'()-]{0,99}", value):
        return value

    return None


def valid_email(value):

    return isinstance(value, str) and bool(
        re.fullmatch(
            r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
            value,
        )
    )


def build_supplier_draft(result):

    if result.get("status") != "COMPLETED":
        return None

    if result.get("decision") not in (
        "MANUAL_REVIEW", "ON_HOLD", "BLOCKED"
    ):
        return None

    invoice = result.get("invoice") or {}
    matching = result.get("matching") or {}
    validation = result.get("validation") or {}
    duplicate = result.get("duplicate") or {}

    vendor_id = matching.get("vendor_id")

    if vendor_id is None:
        return None

    with get_db() as db:

        vendor = db.get(Vendor, vendor_id)

        if vendor is None or vendor.status != "ACTIVE":
            return None

        if normalize(vendor.gstin) != normalize(
            invoice.get("vendor_gstin")
        ):
            return None

        if normalize(vendor.name) != normalize(
            invoice.get("vendor_name")
        ):
            return None

        recipient = vendor.email

        if not valid_email(recipient):
            return None

        supplier_name = safe_supplier_name(vendor.name)
        verified_po = None
        po_id = matching.get("po_id")

        unsafe_codes = {
            "MISSING_PO",
            "PO_NOT_FOUND",
            "PO_VENDOR_MISMATCH",
        }

        conflict = any(
            check.get("code") in unsafe_codes
            and check.get("status") != "PASSED"
            for check in matching.get("checks", [])
        )

        if po_id is not None and not conflict:
            po = db.get(PurchaseOrder, po_id)

            if (
                po is not None
                and po.vendor_id == vendor.id
                and normalize(po.po_number)
                == normalize(invoice.get("po_number"))
            ):
                verified_po = safe_reference(po.po_number)

    requests = []

    def add_request(message):

        if message not in requests:
            requests.append(message)

    for check in matching.get("checks", []):

        if check.get("status") == "PASSED":
            continue

        message = REQUESTS.get(check.get("code"))

        if message:
            add_request(message)

    if duplicate.get("status") in (
        "DUPLICATE", "POTENTIAL_DUPLICATE"
    ):

        add_request(
            "Please confirm whether this invoice replaces "
            "or relates to a previously submitted invoice."
        )

    if validation.get("is_valid") is False:

        add_request(
            "Please review the invoice details, line items, "
            "subtotal, tax breakdown and final payable amount "
            "and provide a corrected copy where necessary."
        )

    grounding = invoice.get("grounding") or {}

    if grounding.get("status") in (
        "UNVERIFIED", "VISION_UNVERIFIED"
    ):

        add_request(
            "Please provide a clear, complete invoice copy "
            "with all relevant supporting information."
        )

    for line in matching.get("three_way_lines", []):

        quantity = line.get("shortage_quantity")
        item = safe_reference(line.get("item_code"))

        if (
            type(quantity) is int
            and 0 < quantity <= 1000000000
            and item
        ):

            add_request(
                f"For item {item}, our records indicate "
                f"{quantity} units require delivery reconciliation."
            )

    if not requests:

        add_request(
            "Please confirm the invoice details and provide "
            "the supporting documentation for reconciliation."
        )

    reference = safe_reference(
        invoice.get("invoice_number")
    )

    subject = (
        f"Invoice clarification required - {reference}"
        if reference
        else "Invoice clarification required"
    )

    opening = (
        f"We are reviewing invoice {reference}."
        if reference
        else "We are reviewing your submitted invoice."
    )

    greeting = (
        f"Dear {supplier_name},"
        if supplier_name
        else "Dear Supplier,"
    )

    po_context = (
        f"\n\nPurchase Order: {verified_po}"
        if verified_po
        else ""
    )

    payment_status = (
        "\n\nPayment status: This invoice submission "
        "has not been cleared for payment processing."
    )

    body = (
        greeting + "\n\n"
        + opening
        + po_context
        + payment_status
        + "\n\nBefore proceeding, we would appreciate "
        "your assistance with the following:\n\n"
        + "\n".join(
            f"{index}. {request}"
            for index, request in enumerate(
                requests, start=1
            )
        )
        + "\n\nPlease provide the requested clarification "
        "and supporting documents so that our accounts "
        "payable team can continue the review.\n\n"
        "Thank you for your cooperation.\n\n"
        "Regards,\nAccounts Payable Team"
    )

    return {
        "recipient": recipient,
        "subject": subject,
        "body": body,
        "recipient_source": "REGISTERED_VENDOR_MASTER",
        "requires_human_review": True,
        "sent": False,
    }
