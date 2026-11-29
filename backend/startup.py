from backend.database import init_db
from backend.seed_data import seed_database
from backend.recovery import recover_interrupted_runs


def initialize_application(demo_mode: bool, recover: bool = True):

    if demo_mode is True:
        result = seed_database()

    else:
        init_db()

        result = {
            "status": "INITIALIZED",
            "demo_mode": False,
        }

    if recover:
        result["recovery"] = recover_interrupted_runs()

    return result
