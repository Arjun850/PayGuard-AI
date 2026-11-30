"""Backward-compatible SQLite database migrations."""

from sqlalchemy import inspect
from backend.models import Base, MasterDataEvent


SCHEMA_VERSION = 3


def migrate_database(engine, initialize=False):

    if engine.dialect.name != "sqlite":
        raise RuntimeError(
            "Automatic migration currently supports SQLite only."
        )

    added_columns = []

    with engine.connect() as connection:

        connection.exec_driver_sql("BEGIN IMMEDIATE")

        try:

            current_version = connection.exec_driver_sql(
                "PRAGMA user_version"
            ).scalar()

            if current_version > SCHEMA_VERSION:
                raise RuntimeError(
                    "Database schema is newer than application."
                )

            if initialize:
                Base.metadata.create_all(bind=connection)

            inspector = inspect(connection)
            if not inspector.has_table("processing_runs"):
                raise RuntimeError("Processing runs table does not exist.")

            existing_columns = {
                column["name"]
                for column in inspector.get_columns(
                    "processing_runs"
                )
            }

            required_columns = {
                "invoice_key": "VARCHAR(255)",

                "submission_type": (
                    "VARCHAR(30) NOT NULL "
                    "DEFAULT 'UNCLASSIFIED'"
                ),

                "supersedes_run_id": (
                    "VARCHAR(100) "
                    "REFERENCES processing_runs(run_id)"
                ),

                "superseded": (
                    "BOOLEAN NOT NULL DEFAULT 0"
                )
            }

            for name, definition in required_columns.items():

                if name not in existing_columns:

                    connection.exec_driver_sql(
                        f"ALTER TABLE processing_runs "
                        f"ADD COLUMN {name} {definition}"
                    )

                    added_columns.append(name)

            connection.exec_driver_sql(
                "CREATE INDEX IF NOT EXISTS "
                "ix_processing_runs_invoice_key "
                "ON processing_runs (invoice_key)"
            )

            MasterDataEvent.__table__.create(connection, checkfirst=True)

            violations = connection.exec_driver_sql(
                "PRAGMA foreign_key_check"
            ).fetchall()

            if violations:
                raise RuntimeError(
                    "Foreign key integrity check failed."
                )

            connection.exec_driver_sql(
                f"PRAGMA user_version = {SCHEMA_VERSION}"
            )

            connection.commit()

        except Exception:
            connection.rollback()
            raise

    return {
        "schema_version": SCHEMA_VERSION,
        "added_columns": added_columns,
        "status": "SUCCESS"
    }
