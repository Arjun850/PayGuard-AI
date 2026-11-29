import secrets
from pathlib import Path

from sqlalchemy import select, delete, text, or_

from backend import config
from backend.database import get_db
from backend.processing_lock import processing_guard
from backend.models import (
    Invoice,
    InvoiceItem,
    ProcessingRun,
    AuditLog,
)


class DemoResetError(RuntimeError):
    pass


def reset_demo_data(secret, confirmation):

    if not config.DEMO_MODE:
        raise DemoResetError(
            "Reset is available only in demo mode."
        )

    if not config.DEMO_RESET_ENABLED:
        raise DemoResetError(
            "Demo reset is disabled."
        )

    configured_secret = config.DEMO_RESET_SECRET

    if len(configured_secret) < 16:
        raise DemoResetError(
            "Demo reset secret is not configured securely."
        )

    if not isinstance(secret, str) or not secrets.compare_digest(
        secret.encode("utf-8"),
        configured_secret.encode("utf-8"),
    ):
        raise DemoResetError(
            "Invalid reset credentials."
        )

    if confirmation != "RESET DEMO":
        raise DemoResetError(
            "Explicit reset confirmation is required."
        )

    with processing_guard(
        exclusive=True,
        blocking=False,
    ) as acquired:

        if not acquired:
            raise DemoResetError(
                "Reset refused: invoice processing "
                "or recovery is active."
            )

        return _reset_authorized_demo_data()


def _reset_authorized_demo_data():

    with get_db() as db:

        engine = db.get_bind()

        if engine.dialect.name != "sqlite":
            raise DemoResetError(
                "Demo reset supports SQLite only."
            )

        database_name = engine.url.database

        if not database_name or database_name == ":memory:":
            raise DemoResetError(
                "Dedicated demo database required."
            )

        expected_path = (
            config.DATABASE_DIR.resolve()
            / "payguard_demo.db"
        )

        actual_path = Path(database_name).resolve()

        if actual_path != expected_path:
            raise DemoResetError(
                "Reset refused: database is not the dedicated demo database."
            )

        if not actual_path.is_file():
            raise DemoResetError(
                "Demo database does not exist."
            )

        if actual_path.stat().st_nlink != 1:
            raise DemoResetError(
                "Linked database files cannot be reset."
            )

        db.execute(text("BEGIN IMMEDIATE"))

        active_run = db.scalar(
            select(ProcessingRun.id)
            .where(
                or_(
                    ProcessingRun.status.is_(None),
                    ProcessingRun.status.not_in(
                        ["COMPLETED", "FAILED"]
                    ),
                )
            )
            .limit(1)
        )

        if active_run is not None:
            raise DemoResetError(
                "Reset refused: invoice processing is active "
                "or an unfinished run requires recovery."
            )

        deleted_records = {}

        for model in (
            AuditLog,
            ProcessingRun,
            InvoiceItem,
            Invoice,
        ):
            result = db.execute(delete(model))

            deleted_records[
                model.__tablename__
            ] = result.rowcount

        db.flush()

        return {
            "status": "RESET_COMPLETED",
            "deleted_records": deleted_records,
            "master_data_preserved": True,
        }
