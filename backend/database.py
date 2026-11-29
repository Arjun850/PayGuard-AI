from contextlib import contextmanager
from threading import Lock

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import sessionmaker

from backend.config import DATABASE_URL
from backend.models import Base
from backend.migrations import migrate_database


engine_options = {
    "pool_pre_ping": True
}

if DATABASE_URL.startswith("sqlite"):
    engine_options["connect_args"] = {
        "check_same_thread": False,
        "timeout": 30
    }


engine = create_engine(
    DATABASE_URL,
    **engine_options
)


if DATABASE_URL.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def configure_sqlite(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False
)


_initialization_lock = Lock()


def init_db():
    with _initialization_lock:
        if engine.dialect.name != "sqlite":
            raise RuntimeError(
                "Database migration supports SQLite only."
            )

        Base.metadata.create_all(bind=engine)

        return migrate_database(engine)


@contextmanager
def get_db():
    session = SessionLocal()

    try:
        yield session
        session.commit()

    except Exception:
        session.rollback()
        raise

    finally:
        session.close()


def get_table_names():
    return inspect(engine).get_table_names()


if __name__ == "__main__":
    init_db()

    print("PayGuard AI database initialized successfully.")
    print("\nDatabase tables:")

    for table in get_table_names():
        print(f"  - {table}")