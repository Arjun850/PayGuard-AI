import json
import pytest
from sqlalchemy import select

from backend.database import get_db, init_db
from backend.models import AuditLog, ProcessingRun
from backend.review import list_cases, record_review
from tests.test_seeding import temporary_db


@pytest.fixture
def case(temporary_db):
    init_db()
    with get_db() as db:
        db.add(ProcessingRun(run_id="review-1", filename="invoice.pdf", status="COMPLETED",
                             result_json=json.dumps({"decision": "BLOCKED", "risk": {
                                 "risk_factors": [{"code": "BANK_MISMATCH"}]}})))
    return "review-1"


def test_review_events_append_and_preserve_decision(case):
    record_review(case, "REQUEST_CORRECTION", "Confirm the registered bank by phone.")
    record_review(case, "REVIEW_NOTE", "Called purchasing.")
    assert list_cases()[0]["state"] == "Awaiting correction"
    record_review(case, "REJECT_SUBMISSION", "Supplier confirmed an incorrect invoice.")
    assert list_cases()[0]["decision"] == "BLOCKED"
    assert list_cases()[0]["state"] == "Rejected"
    with pytest.raises(ValueError):
        record_review(case, "REVIEW_NOTE", "Late note")
    with get_db() as db:
        assert len(db.scalars(select(AuditLog)).all()) == 3


@pytest.mark.parametrize("action,note", [("APPROVE", "override"), ("REVIEW_NOTE", " ")])
def test_review_rejects_invalid_actions(case, action, note):
    with pytest.raises(ValueError):
        record_review(case, action, note)


def test_review_rejects_resolved_or_ineligible_run(case):
    with get_db() as db:
        db.scalar(select(ProcessingRun)).superseded = True
    with pytest.raises(ValueError):
        record_review(case, "REQUEST_CORRECTION", "Another copy")


def test_concurrent_rejections_only_one_persists(case):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    gate = Barrier(2)
    def reject(_):
        gate.wait(timeout=5)
        try:
            record_review(case,"REJECT_SUBMISSION","Duplicate confirmed")
            return True
        except ValueError:
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(reject,range(2))) == [False,True]
    with get_db() as db:
        assert len(db.scalars(select(AuditLog)).all()) == 1
