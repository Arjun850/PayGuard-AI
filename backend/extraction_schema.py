"""Structured invoice extraction contract."""

from decimal import Decimal

TEXT_FIELDS = (
    "invoice_number",
    "invoice_date",
    "vendor_name",
    "vendor_gstin",
    "vendor_email",
    "po_number",
    "currency",
    "bank_account",
    "ifsc_code",
    "payment_terms",
)

MONEY_FIELDS = (
    "subtotal",
    "tax_amount",
    "total_amount",
)

ITEM_TEXT_FIELDS = (
    "item_code",
    "description",
)

ITEM_NUMBER_FIELDS = (
    "quantity",
    "unit_price",
    "tax_rate",
    "amount",
)


def nullable_field(field_type):
    return {
        "type": field_type,
        "nullable": True,
    }


INVOICE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        **{
            key: nullable_field("STRING")
            for key in TEXT_FIELDS
        },
        **{
            key: nullable_field("NUMBER")
            for key in MONEY_FIELDS
        },
        "items": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    **{
                        key: nullable_field("STRING")
                        for key in ITEM_TEXT_FIELDS
                    },
                    **{
                        key: nullable_field("NUMBER")
                        for key in ITEM_NUMBER_FIELDS
                    },
                },
                "required": list(
                    ITEM_TEXT_FIELDS + ITEM_NUMBER_FIELDS
                ),
            },
        },
    },
    "required": list(
        TEXT_FIELDS + MONEY_FIELDS + ("items",)
    ),
}


def normalize_text(value):

    if value is None:
        return None

    if not isinstance(value, str):
        raise ValueError("Invalid extracted text field.")

    if len(value) > 4000 or any(ord(c) < 32 and c not in "\n\t" for c in value):
        raise ValueError("Extracted field exceeds the supported text format.")
    return value


def normalize_number(value):

    if value is None:
        return None

    if isinstance(value, bool):
        raise ValueError("Boolean is not a financial number.")

    if isinstance(value, int):
        if abs(value) > (1 << 63) - 1:
            raise ValueError("Extracted number exceeds supported storage limits.")
        return value

    if isinstance(value, (Decimal, float)):

        decimal_value = (
            value if isinstance(value, Decimal)
            else Decimal(str(value))
        )

        if not decimal_value.is_finite():
            raise ValueError("Non-finite financial number.")

        if decimal_value.copy_abs() > (1 << 63) - 1 or decimal_value.as_tuple().exponent < -100:
            raise ValueError("Extracted number exceeds supported storage or precision limits.")

        # Preserve exact precision in JSON and database reports.
        # Financial validation converts this back to Decimal.
        return str(decimal_value)

    raise ValueError("Invalid extracted numeric field.")


def normalize_invoice(data):

    if not isinstance(data, dict):
        raise ValueError("Invalid invoice response structure.")

    result = {
        key: normalize_text(data.get(key))
        for key in TEXT_FIELDS
    }

    result.update({
        key: normalize_number(data.get(key))
        for key in MONEY_FIELDS
    })

    items = data.get("items", [])

    if not isinstance(items, list):
        raise ValueError("Invalid invoice line-item structure.")

    result["items"] = []

    for item in items:

        if not isinstance(item, dict):
            raise ValueError(
                "Invalid extracted invoice line item."
            )

        normalized = {
            key: normalize_text(item.get(key))
            for key in ITEM_TEXT_FIELDS
        }

        normalized.update({
            key: normalize_number(item.get(key))
            for key in ITEM_NUMBER_FIELDS
        })

        result["items"].append(normalized)

    return result
