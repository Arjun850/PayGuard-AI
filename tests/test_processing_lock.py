import pytest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend import database
from backend.processing_lock import processing_guard


@pytest.fixture
def lock_db(tmp_path, monkeypatch):

    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}"
    )

    monkeypatch.setattr(
        database,
        "SessionLocal",
        sessionmaker(bind=engine),
    )

    yield engine

    engine.dispose()


def test_shared_processing_locks_allowed(lock_db):

    with processing_guard() as first:

        assert first is True

        with processing_guard(
            blocking=False
        ) as second:

            assert second is True


def test_active_processing_blocks_recovery(lock_db):

    with processing_guard() as active:

        assert active is True

        with processing_guard(
            exclusive=True,
            blocking=False,
        ) as recovery:

            assert recovery is False


def test_recovery_blocks_new_processing(lock_db):

    with processing_guard(
        exclusive=True
    ) as recovery:

        assert recovery is True

        with processing_guard(
            blocking=False
        ) as active:

            assert active is False


def test_lock_released_after_completion(lock_db):

    with processing_guard() as active:
        assert active is True

    with processing_guard(
        exclusive=True,
        blocking=False,
    ) as recovery:

        assert recovery is True


def test_lock_released_after_exception(lock_db):

    with pytest.raises(RuntimeError):

        with processing_guard() as active:

            assert active is True

            raise RuntimeError(
                "Simulated processing failure"
            )

    with processing_guard(
        exclusive=True,
        blocking=False,
    ) as recovery:

        assert recovery is True
