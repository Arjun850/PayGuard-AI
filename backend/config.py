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

DATABASE_DIR = BASE_DIR / "database"
DATABASE_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"sqlite:///{DATABASE_DIR / 'payguard.db'}"
)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "")

DEFAULT_CURRENCY = os.getenv("DEFAULT_CURRENCY", "INR")
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "20"))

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
