"""Runs the API without Docker, PostgreSQL or Redis installed.

    python scripts/dev.py

Starts an embedded PostgreSQL in .devdb/, applies migrations and serves the API
on http://127.0.0.1:8000 with in-process background jobs. Development only.
Put GEMINI_API_KEY in backend/.env first. Requires requirements-dev.txt.
"""

import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)


def main() -> None:
    import pixeltable_pgserver
    import uvicorn

    server = pixeltable_pgserver.get_server(ROOT / ".devdb")
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    secret_file = ROOT / ".devdb-secret"
    if not secret_file.exists():
        secret_file.write_text(secrets.token_hex(32))
    # Real environment variables win over .env, so local services in .env are ignored.
    os.environ |= {
        "DATABASE_URL": url,
        "TASK_BACKEND": "thread",
        "COOKIE_SECURE": "false",
        "JWT_SECRET": secret_file.read_text(),
    }

    from app import bootstrap

    bootstrap.main()
    uvicorn.run("app.main:app", host="127.0.0.1", port=int(os.environ.get("PORT", "8000")))


if __name__ == "__main__":
    main()
