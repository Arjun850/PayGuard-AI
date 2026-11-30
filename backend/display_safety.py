"""Presentation and export boundaries for document-supplied values."""

import re
import unicodedata


def display_text(value, limit=4000):
    text = "".join(
        c for c in str(value) if c == "\n" or not unicodedata.category(c).startswith("C")
    )
    return text if len(text) <= limit else text[:limit - 1] + "…"


def safe_filename(value):
    basename = re.split(r"[/\\]", str(value))[-1]
    stem = basename.rsplit(".", 1)[0]
    stem = re.sub(r"[^\w .-]", "_", display_text(stem, 110)).strip(" .")
    return (stem or "invoice") + ".pdf"


def csv_cell(value):
    if not isinstance(value, str):
        return value
    text = display_text(value)
    if text.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def masked_report(data, bank_account=None):
    """Keep financial evidence intact in storage and redact account digits on output."""
    if isinstance(data, dict):
        if bank_account is None:
            bank_account = (data.get("invoice") or {}).get("bank_account")
        return {k: masked_report(v, bank_account) for k, v in data.items()}
    if isinstance(data, list):
        return [masked_report(v, bank_account) for v in data]
    if isinstance(data, str) and bank_account and str(bank_account) in data:
        digits = str(bank_account)
        return data.replace(digits, "••••" + (digits[-4:] if len(digits) > 4 else ""))
    return data
