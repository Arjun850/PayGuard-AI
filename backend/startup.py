from backend.database import init_db
from backend.seed_data import seed_database


def initialize_application(demo_mode: bool):
    if demo_mode is True:
        return seed_database()

    init_db()

    return {
        "status": "INITIALIZED",
        "demo_mode": False,
    }
