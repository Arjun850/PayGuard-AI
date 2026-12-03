import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")

APP_NAME = os.getenv("APP_NAME", "PayGuard AI")
APP_ENV = os.getenv("APP_ENV", "development")

DEMO_MODE = (
    os.getenv("DEMO_MODE", "false").strip().lower() == "true"
)

PUBLIC_DEMO_ACCESS = os.getenv("PUBLIC_DEMO_ACCESS", "false").strip().lower() == "true"

DATABASE_DIR = BASE_DIR / "database"
DATABASE_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_DATABASE_NAME = (
    "payguard_demo.db" if DEMO_MODE else "payguard.db"
)

DATABASE_URL = (
    os.getenv("DATABASE_URL")
    or f"sqlite:///{DATABASE_DIR / DEFAULT_DATABASE_NAME}"
)

# Prevent demo mode from using the original local database.
if DEMO_MODE:
    from sqlalchemy.engine import make_url

    parsed_url = make_url(DATABASE_URL)

    if parsed_url.get_backend_name() == "sqlite":
        database_name = parsed_url.database

        if database_name and database_name != ":memory:":
            selected_path = Path(database_name).resolve()
            original_path = (DATABASE_DIR / "payguard.db").resolve()

            if selected_path == original_path:
                raise RuntimeError(
                    "Demo mode requires a separate database."
                )


GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "")

DEFAULT_CURRENCY = os.getenv("DEFAULT_CURRENCY", "INR")
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "5"))

# Financial arithmetic tolerance policy (integer paise)
FINANCIAL_AUTO_PASS_PAISE = 5
FINANCIAL_WARNING_PAISE = 100
FINANCIAL_REVIEW_PAISE = 500


# Secure demo reset configuration
DEMO_RESET_ENABLED = (
    os.getenv("DEMO_RESET_ENABLED", "false").strip().lower()
    == "true"
)

DEMO_RESET_SECRET = os.getenv("DEMO_RESET_SECRET", "")
