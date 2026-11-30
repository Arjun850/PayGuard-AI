#!/usr/bin/env bash

set -euo pipefail

cd "$(dirname "$0")/.."

OUTPUT="${1:-PayGuard-AI-$(date +%Y%m%d-%H%M%S).zip}"

python - "$OUTPUT" <<'PY'
import subprocess
import sys
import re
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from dotenv import dotenv_values

output = Path(sys.argv[1])

files = subprocess.check_output([
    "git", "ls-files", "--cached",
    "--others", "--exclude-standard", "-z"
]).decode().split("\0")

secret = dotenv_values(".env").get("GEMINI_API_KEY")
pattern = re.compile(rb"(?:AIza[0-9A-Za-z_-]{35}|A[OQ]\.[0-9A-Za-z_-]{30,})")

blocked_dirs = {
    ".git", ".venv", "__pycache__",
    ".pytest_cache", "__MACOSX",
    "backups", "uploads", "logs", "database", ".aws", ".codex", ".agents"
}

approved = []

for name in sorted(set(files)):
    if not name:
        continue

    path = Path(name)

    if not path.is_file() or path.is_symlink():
        continue

    if blocked_dirs.intersection(path.parts):
        continue

    if path.name.startswith(".env") and path.name != ".env.example":
        continue

    if path.name in {"secrets.toml", ".DS_Store"}:
        continue

    if path.suffix.lower() in {
        ".db", ".sqlite", ".sqlite3", ".zip", ".pyc"
    }:
        continue

    if path.name.endswith(("-wal", "-shm", "-journal")):
        continue

    data = path.read_bytes()

    if (secret and secret.encode() in data) or pattern.search(data):
        raise SystemExit(
            f"EXPORT BLOCKED: Possible credential in {name}"
        )

    approved.append(path)

with ZipFile(output, "x", ZIP_DEFLATED) as archive:
    for path in approved:
        archive.write(path, f"PayGuard-AI/{path}")

with ZipFile(output) as archive:
    if archive.testzip() is not None:
        raise RuntimeError("ZIP integrity check failed")

print("Secure export: PASSED")
print("Files exported:", len(approved))
print("ZIP integrity: PASSED")
print("ZIP location:", output)
PY
