import pytest

from sqlalchemy import create_engine, inspect

from backend.models import Base
from backend.migrations import migrate_database


@pytest.fixture
def legacy_engine(tmp_path):

    engine = create_engine(
        f"sqlite:///{tmp_path / 'legacy.db'}"
    )

    with engine.begin() as connection:

        connection.exec_driver_sql("""
            CREATE TABLE processing_runs (
                id INTEGER PRIMARY KEY,
                run_id VARCHAR(100) UNIQUE NOT NULL,
                filename VARCHAR(255) NOT NULL
            )
        """)

        connection.exec_driver_sql("""
            INSERT INTO processing_runs
                (run_id, filename)
            VALUES
                ('legacy-run-001', 'invoice.pdf')
        """)

    yield engine

    engine.dispose()


def test_migration_adds_columns(legacy_engine):

    result = migrate_database(legacy_engine)

    assert result["status"] == "SUCCESS"
    assert result["schema_version"] == 3
    assert len(result["added_columns"]) == 4


def test_existing_records_preserved(legacy_engine):

    migrate_database(legacy_engine)

    with legacy_engine.connect() as connection:

        row = connection.exec_driver_sql("""
            SELECT run_id, filename
            FROM processing_runs
        """).fetchone()

    assert tuple(row) == (
        "legacy-run-001",
        "invoice.pdf"
    )


def test_legacy_record_defaults(legacy_engine):

    migrate_database(legacy_engine)

    with legacy_engine.connect() as connection:

        row = connection.exec_driver_sql("""
            SELECT invoice_key,
                   submission_type,
                   supersedes_run_id,
                   superseded
            FROM processing_runs
        """).fetchone()

    assert tuple(row) == (
        None,
        "UNCLASSIFIED",
        None,
        0
    )


def test_repeat_migration_is_safe(legacy_engine):

    first = migrate_database(legacy_engine)
    second = migrate_database(legacy_engine)

    assert len(first["added_columns"]) == 4
    assert second["added_columns"] == []


def test_schema_version_updated(legacy_engine):

    migrate_database(legacy_engine)

    with legacy_engine.connect() as connection:

        version = connection.exec_driver_sql(
            "PRAGMA user_version"
        ).scalar()

    assert version == 3


def test_invoice_key_index_created(legacy_engine):

    migrate_database(legacy_engine)

    indexes = inspect(legacy_engine).get_indexes(
        "processing_runs"
    )

    assert any(
        index["name"] == "ix_processing_runs_invoice_key"
        for index in indexes
    )


def test_future_schema_rejected(legacy_engine):

    with legacy_engine.begin() as connection:

        connection.exec_driver_sql(
            "PRAGMA user_version = 99"
        )

    with pytest.raises(RuntimeError):

        migrate_database(legacy_engine)

    columns = {
        column["name"]
        for column in inspect(
            legacy_engine
        ).get_columns("processing_runs")
    }

    assert "invoice_key" not in columns


def test_fresh_database_compatible(tmp_path):

    engine = create_engine(
        f"sqlite:///{tmp_path / 'fresh.db'}"
    )

    try:

        Base.metadata.create_all(bind=engine)

        result = migrate_database(engine)

        assert result["status"] == "SUCCESS"
        assert result["added_columns"] == []
        assert set(inspect(engine).get_table_names()) == {
            "vendors", "purchase_orders", "purchase_order_items", "goods_receipts",
            "invoices", "invoice_items", "processing_runs", "audit_logs",
            "master_data_events",
        }

    finally:

        engine.dispose()


def test_supersedes_foreign_key(legacy_engine):

    migrate_database(legacy_engine)

    foreign_keys = inspect(
        legacy_engine
    ).get_foreign_keys("processing_runs")

    assert any(
        fk["constrained_columns"] == ["supersedes_run_id"]
        and fk["referred_table"] == "processing_runs"
        and fk["referred_columns"] == ["run_id"]
        for fk in foreign_keys
    )


def test_database_integrity(legacy_engine):

    migrate_database(legacy_engine)

    with legacy_engine.connect() as connection:

        integrity = connection.exec_driver_sql(
            "PRAGMA integrity_check"
        ).scalar()

    assert integrity == "ok"
