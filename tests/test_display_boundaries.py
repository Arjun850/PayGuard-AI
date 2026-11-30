from concurrent.futures import ThreadPoolExecutor

from backend.access_control import AccessGate
from backend.display_safety import csv_cell, display_text, masked_report, safe_filename


def test_untrusted_labels_and_download_names():
    assert safe_filename("../folder/invoice.pdf") == "invoice.pdf"
    assert display_text("abcd", 3) == "ab…"
    assert csv_cell("\u200b  =123") == "'  =123"
    data = {"invoice": {"bank_account": "123456789"}, "note": "Confirm 123456789"}
    assert masked_report(data)["note"] == "Confirm ••••6789"
    assert data["invoice"]["bank_account"] == "123456789"


def test_concurrent_attempts_share_lockout():
    gate = AccessGate()
    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(lambda _: gate.authenticate("incorrect", "synthetic-password-123"), range(8)))
    assert outcomes.count("DENIED") == 4
    assert outcomes.count("LOCKED") == 4
