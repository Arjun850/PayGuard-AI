import pytest

from sqlalchemy import create_engine, event, select, func, text
from sqlalchemy.orm import sessionmaker

from backend import config, database
from backend.seed_data import seed_database
from backend.demo_reset import reset_demo_data, DemoResetError
from backend.models import (
    Base,
    Vendor,
    PurchaseOrder,
    PurchaseOrderItem,
    Invoice,
    InvoiceItem,
    ProcessingRun,
    AuditLog,
)


TEST_SECRET = "synthetic-test-reset-secret"


@pytest.fixture
def demo_db(tmp_path, monkeypatch, request):

    filename = getattr(
        request, "param", "payguard_demo.db"
    )

    db_path = tmp_path / filename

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

    monkeypatch.setattr(database, "engine", engine)

    monkeypatch.setattr(
        database,
        "SessionLocal",
        sessionmaker(
            bind=engine,
            autoflush=False,
            expire_on_commit=False,
        ),
    )

    monkeypatch.setattr(config, "DATABASE_DIR", tmp_path)
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setattr(config, "DEMO_RESET_ENABLED", True)
    monkeypatch.setattr(
        config, "DEMO_RESET_SECRET", TEST_SECRET
    )

    seed_database()

    with database.get_db() as db:

        vendor = db.scalar(
            select(Vendor).where(
                Vendor.vendor_code == "V001"
            )
        )

        po = db.scalar(
            select(PurchaseOrder).where(
                PurchaseOrder.po_number == "PO-2026-001"
            )
        )

        item = db.scalar(
            select(PurchaseOrderItem).where(
                PurchaseOrderItem.po_id == po.id
            )
        )

        invoice = Invoice(
            invoice_number="RESET-TEST-001",
            vendor_id=vendor.id,
            po_id=po.id,
            invoice_date="2026-11-25",
            currency="INR",
            subtotal=200000,
            tax_amount=36000,
            total_amount=236000,
            file_hash="a" * 64,
            status="PAYMENT_READY",
        )

        db.add(invoice)
        db.flush()

        db.add(InvoiceItem(
            invoice_id=invoice.id,
            po_item_id=item.id,
            description=item.description,
            quantity=1,
            unit_price=200000,
            tax_amount=36000,
        ))

        db.add(ProcessingRun(
            run_id="RESET-RUN-001",
            filename="test.pdf",
            status="COMPLETED",
            current_stage="COMPLETED",
            invoice_id=invoice.id,
        ))

        db.flush()

        db.add(ProcessingRun(
            run_id="RESET-RUN-002",
            filename="corrected.pdf",
            status="FAILED",
            supersedes_run_id="RESET-RUN-001",
        ))

        db.add(AuditLog(
            run_id="RESET-RUN-001",
            stage="FINAL_DECISION",
            action="TEST",
            status="SUCCESS",
            message="Synthetic reset test",
        ))

    yield engine
    engine.dispose()


def counts():
    with database.get_db() as db:
        return {
            table.name: db.scalar(
                select(func.count()).select_from(table)
            )
            for table in Base.metadata.sorted_tables
        }


def test_successful_demo_reset(demo_db):

    before = counts()

    result = reset_demo_data(
        TEST_SECRET, "RESET DEMO"
    )

    assert result["status"] == "RESET_COMPLETED"

    after = counts()

    for table in (
        "invoices",
        "invoice_items",
        "processing_runs",
        "audit_logs",
    ):
        assert before[table] > 0
        assert after[table] == 0

    for table in (
        "vendors",
        "purchase_orders",
        "purchase_order_items",
        "goods_receipts",
    ):
        assert before[table] == after[table]

    with demo_db.connect() as connection:
        assert connection.exec_driver_sql(
            "PRAGMA integrity_check"
        ).scalar() == "ok"

        assert connection.exec_driver_sql(
            "PRAGMA foreign_key_check"
        ).fetchall() == []


@pytest.mark.parametrize(
    "setting,value",
    [
        ("DEMO_MODE", False),
        ("DEMO_RESET_ENABLED", False),
        ("DEMO_RESET_SECRET", ""),
        ("DEMO_RESET_SECRET", "short"),
    ],
)
def test_reset_configuration_protection(
    demo_db, monkeypatch, setting, value
):
    before = counts()

    monkeypatch.setattr(config, setting, value)

    with pytest.raises(DemoResetError):
        reset_demo_data(TEST_SECRET, "RESET DEMO")

    assert counts() == before


def test_wrong_password(demo_db):
    before = counts()

    with pytest.raises(DemoResetError):
        reset_demo_data(
            "incorrect-password", "RESET DEMO"
        )

    assert counts() == before


def test_missing_confirmation(demo_db):
    before = counts()

    with pytest.raises(DemoResetError):
        reset_demo_data(TEST_SECRET, "")

    assert counts() == before


@pytest.mark.parametrize(
    "status", ["PROCESSING", "UNKNOWN", None]
)
def test_unfinished_run_blocks_reset(demo_db, status):

    with database.get_db() as db:
        db.execute(
            text(
                "UPDATE processing_runs "
                "SET status = :status "
                "WHERE run_id = :run_id"
            ),
            {
                "status": status,
                "run_id": "RESET-RUN-001",
            },
        )

    before = counts()

    with pytest.raises(DemoResetError):
        reset_demo_data(TEST_SECRET, "RESET DEMO")

    assert counts() == before


@pytest.mark.parametrize(
    "demo_db", ["payguard.db"], indirect=True
)
def test_original_database_protected(demo_db):

    before = counts()

    with pytest.raises(DemoResetError):
        reset_demo_data(TEST_SECRET, "RESET DEMO")

    assert counts() == before


def test_reset_rolls_back_on_failure(demo_db):

    before = counts()

    @event.listens_for(
        demo_db, "before_cursor_execute"
    )
    def simulate_failure(
        conn, cursor, statement,
        parameters, context, executemany
    ):
        if statement.strip().upper().startswith(
            "DELETE FROM INVOICES"
        ):
            raise RuntimeError(
                "Simulated database failure"
            )

    try:
        with pytest.raises(RuntimeError):
            reset_demo_data(
                TEST_SECRET, "RESET DEMO"
            )
    finally:
        event.remove(
            demo_db,
            "before_cursor_execute",
            simulate_failure,
        )

    assert counts() == before


def test_processing_lock_blocks_demo_reset(demo_db):
    from backend.processing_lock import processing_guard

    before = counts()

    with processing_guard() as acquired:

        assert acquired is True

        with pytest.raises(DemoResetError):
            reset_demo_data(
                TEST_SECRET,
                "RESET DEMO",
            )

    assert counts() == before
