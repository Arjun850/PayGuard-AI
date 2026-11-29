from contextlib import contextmanager
from pathlib import Path

import fcntl

from backend import database


@contextmanager
def processing_guard(exclusive=False, blocking=True):

    with database.get_db() as db:
        engine = db.get_bind()

        if engine.dialect.name != "sqlite":
            raise RuntimeError(
                "Processing locks support SQLite only."
            )

        database_name = engine.url.database

    if not database_name or database_name == ":memory:":
        # In-memory databases have no persistent crash state.
        yield not exclusive
        return

    database_path = Path(database_name).resolve()

    lock_path = database_path.with_name(
        database_path.name + ".processing.lock"
    )

    operation = (
        fcntl.LOCK_EX
        if exclusive
        else fcntl.LOCK_SH
    )

    if not blocking:
        operation |= fcntl.LOCK_NB

    with lock_path.open("a+b") as lock_file:

        try:
            fcntl.flock(
                lock_file.fileno(),
                operation,
            )

        except BlockingIOError:
            yield False
            return

        try:
            yield True

        finally:
            fcntl.flock(
                lock_file.fileno(),
                fcntl.LOCK_UN,
            )
