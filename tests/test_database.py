from sqlalchemy import text

from backend.database import get_db, init_db, get_table_names


def test_database_connection():
    with get_db() as session:
        result = session.execute(text("SELECT 1")).scalar()
        assert result == 1


def test_database_initialization():
    init_db()
    assert len(get_table_names()) >= 8


def test_required_tables():
    expected_tables = {
        "vendors",
        "purchase_orders",
        "purchase_order_items",
        "goods_receipts",
        "invoices",
        "invoice_items",
        "processing_runs",
        "audit_logs"
    }

    actual_tables = set(get_table_names())

    assert expected_tables.issubset(actual_tables)


def test_vendor_data():
    with get_db() as session:
        count = session.execute(
            text("SELECT COUNT(*) FROM vendors")
        ).scalar()

        assert count >= 5


def test_purchase_order_data():
    with get_db() as session:
        count = session.execute(
            text("SELECT COUNT(*) FROM purchase_orders")
        ).scalar()

        assert count >= 8


def test_goods_receipt_data():
    with get_db() as session:
        count = session.execute(
            text("SELECT COUNT(*) FROM goods_receipts")
        ).scalar()

        assert count >= 7


# Isolate database tests from local application data.
import pytest

from tests.test_seeding import temporary_db
from backend.seed_data import seed_database


@pytest.fixture(autouse=True)
def isolated_seeded_database(temporary_db):

    result = seed_database()

    assert result["status"] == "SEEDED"

    yield
