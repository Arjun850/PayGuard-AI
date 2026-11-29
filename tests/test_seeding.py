import pytest

from sqlalchemy import create_engine, select, func, event, delete
from sqlalchemy.orm import sessionmaker

from backend import database
from backend.models import (
    Base,
    Vendor,
    PurchaseOrder,
    PurchaseOrderItem,
    GoodsReceipt,
)
from backend.seed_data import seed_database


@pytest.fixture
def temporary_db(tmp_path, monkeypatch):
    db_path = tmp_path / "test_seeding.db"

    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={
            "check_same_thread": False,
            "timeout": 30,
        },
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")

    session_factory = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )

    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(
        database, "SessionLocal", session_factory
    )

    yield engine

    engine.dispose()


def get_counts():
    with database.get_db() as db:
        return {
            table.name: db.scalar(
                select(func.count()).select_from(table)
            )
            for table in Base.metadata.sorted_tables
        }


def test_fresh_database_seeding(temporary_db):
    result = seed_database()

    assert result["status"] == "SEEDED"

    counts = get_counts()

    assert counts["vendors"] == 5
    assert counts["purchase_orders"] == 8
    assert counts["purchase_order_items"] == 8
    assert counts["goods_receipts"] == 7
    assert counts["invoices"] == 0
    assert counts["processing_runs"] == 0
    assert counts["audit_logs"] == 0


def test_repeated_seeding(temporary_db):
    seed_database()

    before = get_counts()

    for _ in range(3):
        result = seed_database()
        assert result["status"] == "SKIPPED_EXISTING"

    assert before == get_counts()


def test_existing_vendor_not_overwritten(temporary_db):
    seed_database()

    with database.get_db() as db:
        vendor = db.scalar(
            select(Vendor).where(
                Vendor.vendor_code == "V001"
            )
        )
        vendor.name = "Updated Vendor Name"

    result = seed_database()

    assert result["status"] == "SKIPPED_EXISTING"

    with database.get_db() as db:
        vendor = db.scalar(
            select(Vendor).where(
                Vendor.vendor_code == "V001"
            )
        )

        assert vendor.name == "Updated Vendor Name"


def test_partial_dataset_not_modified(temporary_db):
    seed_database()

    with database.get_db() as db:
        db.execute(delete(GoodsReceipt))

    before = get_counts()

    result = seed_database()

    assert result["status"] == "SKIPPED_EXISTING"
    assert before == get_counts()
    assert get_counts()["goods_receipts"] == 0


def test_seeded_po_financial_integrity(temporary_db):
    seed_database()

    with database.get_db() as db:
        orders = db.scalars(
            select(PurchaseOrder)
        ).all()

        for order in orders:
            items = db.scalars(
                select(PurchaseOrderItem).where(
                    PurchaseOrderItem.po_id == order.id
                )
            ).all()

            expected_total = 0

            for item in items:
                subtotal = item.quantity * item.unit_price
                tax = subtotal * item.tax_rate_bps // 10000
                expected_total += subtotal + tax

            assert order.total_amount == expected_total


def test_seeded_database_integrity(temporary_db):
    seed_database()

    with temporary_db.connect() as connection:
        assert connection.exec_driver_sql(
            "PRAGMA integrity_check"
        ).scalar() == "ok"

        assert connection.exec_driver_sql(
            "PRAGMA foreign_key_check"
        ).fetchall() == []


def test_concurrent_fresh_database_seeding(temporary_db):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    barrier = Barrier(2, timeout=10)

    def initialize():
        barrier.wait()
        return seed_database()["status"]

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(initialize)
        second = executor.submit(initialize)

        results = sorted([
            first.result(timeout=40),
            second.result(timeout=40),
        ])

    assert results == [
        "SEEDED",
        "SKIPPED_EXISTING",
    ]

    counts = get_counts()

    assert counts["vendors"] == 5
    assert counts["purchase_orders"] == 8
    assert counts["purchase_order_items"] == 8
    assert counts["goods_receipts"] == 7


def test_normal_mode_does_not_seed(temporary_db):
    from backend.startup import initialize_application

    result = initialize_application(False)

    assert result["status"] == "INITIALIZED"
    assert all(count == 0 for count in get_counts().values())


def test_demo_mode_automatically_seeds(temporary_db):
    from backend.startup import initialize_application

    result = initialize_application(True)

    assert result["status"] == "SEEDED"
    assert get_counts()["vendors"] == 5
    assert get_counts()["purchase_orders"] == 8


def test_demo_startup_preserves_existing_data(temporary_db):
    from backend.startup import initialize_application

    initialize_application(True)

    before = get_counts()

    result = initialize_application(True)

    assert result["status"] == "SKIPPED_EXISTING"
    assert before == get_counts()
