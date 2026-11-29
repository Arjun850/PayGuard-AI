"""Deduplicated reported invoice exposure analytics."""

import re

from decimal import DecimalException

from backend.financial import (
    to_paise,
    has_excess_precision,
)


DECISIONS = (
    "PAYMENT_READY",
    "BLOCKED",
    "MANUAL_REVIEW",
    "ON_HOLD",
)


def normalize(value):
    return str(value or "").strip().upper()


def valid_amount(value):

    try:

        if has_excess_precision(value):
            return None

        amount = to_paise(value)

        return amount if amount >= 0 else None

    except (
        ValueError, TypeError,
        DecimalException, OverflowError
    ):
        return None


def invoice_identity(record):

    result = record.get("result") or {}
    invoice = result.get("invoice") or {}
    matching = result.get("matching") or {}

    vendor_id = matching.get("vendor_id")
    number = normalize(invoice.get("invoice_number"))

    if vendor_id is not None and number:
        return f"VENDOR:{vendor_id}:{number}"

    if record.get("invoice_key"):
        return record["invoice_key"]

    if record.get("invoice_id") is not None:
        return f"REGISTERED:{record['invoice_id']}"

    if invoice.get("file_hash"):
        return f"FILE:{invoice['file_hash']}"

    return None


def empty_currency_summary():

    return {
        "decision_amounts_paise": {
            decision: 0 for decision in DECISIONS
        },
        "decision_counts": {
            decision: 0 for decision in DECISIONS
        },
        "confirmed_duplicate_exposure_paise": 0,
        "potential_duplicate_exposure_paise": 0,
        "unreceived_goods_value_paise": 0,
    }


def shortage_value(result, currency):

    matching = result.get("matching") or {}

    total = 0

    for line in matching.get("three_way_lines", []):

        if normalize(line.get("currency")) != currency:
            continue

        value = line.get("shortage_value_paise")

        if type(value) is int and value >= 0:
            total += value

    return total


def calculate_exposure(history):

    # Input history is newest-first, as returned by the pipeline.

    currencies = {}
    selected = {}
    duplicates_seen = set()

    excluded = {
        "superseded": 0,
        "repeated_identity": 0,
        "confirmed_duplicates": 0,
        "incomplete_runs": 0,
        "unidentified": 0,
        "invalid_amount_or_currency": 0,
    }

    eligible = []

    for record in history:

        if record.get("superseded"):
            excluded["superseded"] += 1
            continue

        result = record.get("result") or {}

        registered = record.get("invoice_id") is not None

        if (
            record.get("status") != "COMPLETED"
            and not (
                registered
                and record.get("status") == "FAILED"
            )
        ):
            excluded["incomplete_runs"] += 1
            continue

        if not result.get("invoice"):
            excluded["incomplete_runs"] += 1
            continue

        eligible.append(record)

    # Registered invoices take priority over later duplicate
    # or unregistered submissions of the same invoice identity.

    registered_keys = {
        invoice_identity(record)
        for record in eligible
        if record.get("invoice_id") is not None
    }

    for record in eligible:

        result = record["result"]
        invoice = result["invoice"]

        duplicate = result.get("duplicate") or {}

        key = invoice_identity(record)

        amount = valid_amount(invoice.get("total_amount"))

        currency = normalize(invoice.get("currency"))

        amount_valid = (
            amount is not None
            and re.fullmatch(r"[A-Z]{3}", currency)
            is not None
        )

        confirmed = (
            duplicate.get("is_duplicate") is True
            or duplicate.get("status") == "DUPLICATE"
            or (
                record.get("submission_type") == "DUPLICATE"
                and record.get("invoice_id") is None
            )
        )

        if confirmed:

            excluded["confirmed_duplicates"] += 1

            existing_ids = sorted({
                match["existing_invoice_id"]
                for match in duplicate.get("matches", [])
                if match.get("existing_invoice_id") is not None
                and match.get("severity") == "HIGH"
            })

            duplicate_key = (
                f"REGISTERED:{existing_ids[0]}"
                if existing_ids else key
            )

            if duplicate_key is None:
                excluded["unidentified"] += 1
                continue

            if duplicate_key in duplicates_seen:
                continue

            duplicates_seen.add(duplicate_key)

            if not amount_valid:
                excluded["invalid_amount_or_currency"] += 1
                continue

            summary = currencies.setdefault(
                currency,
                empty_currency_summary(),
            )

            summary[
                "confirmed_duplicate_exposure_paise"
            ] += amount

            continue

        if key is None:

            excluded["unidentified"] += 1
            continue

        if (
            key in registered_keys
            and record.get("invoice_id") is None
        ):
            excluded["repeated_identity"] += 1
            continue

        if key in selected:

            excluded["repeated_identity"] += 1
            continue

        selected[key] = record

    for record in selected.values():

        result = record["result"]
        invoice = result["invoice"]

        amount = valid_amount(invoice.get("total_amount"))
        currency = normalize(invoice.get("currency"))

        if (
            amount is None
            or re.fullmatch(r"[A-Z]{3}", currency) is None
        ):
            excluded["invalid_amount_or_currency"] += 1
            continue

        decision = result.get("decision")

        if record.get("status") == "FAILED":
            decision = "ON_HOLD"

        if (
            decision == "PAYMENT_READY"
            and record.get("invoice_id") is None
        ):
            decision = "ON_HOLD"

        if decision not in DECISIONS:
            decision = "ON_HOLD"

        summary = currencies.setdefault(
            currency,
            empty_currency_summary(),
        )

        summary["decision_amounts_paise"][decision] += amount
        summary["decision_counts"][decision] += 1

        if decision != "PAYMENT_READY":

            summary[
                "unreceived_goods_value_paise"
            ] += shortage_value(result, currency)

        duplicate = result.get("duplicate") or {}

        if duplicate.get("status") == "POTENTIAL_DUPLICATE":

            summary[
                "potential_duplicate_exposure_paise"
            ] += amount

    return {
        "currencies": currencies,
        "excluded": excluded,
        "selected_invoice_identities": len(selected),
        "history_records": len(history),
    }
