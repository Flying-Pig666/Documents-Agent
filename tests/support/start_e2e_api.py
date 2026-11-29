"""Start an isolated, migrated API process for Playwright tests."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config

ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = ROOT / "backend"
DATA_ROOT = ROOT / "tests" / ".artifacts" / "e2e-data"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

def main() -> None:
    from app.settings import AppSettings

    resolved = DATA_ROOT.resolve()
    resolved.relative_to(ROOT.resolve())
    if resolved.exists():
        shutil.rmtree(resolved)
    resolved.mkdir(parents=True)

    os.environ["DOC_AGENT_DATA_DIR"] = str(resolved)
    settings = AppSettings.from_env(cwd=ROOT)

    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "backend" / "migrations"))
    config.set_main_option(
        "sqlalchemy.url",
        f"sqlite+pysqlite:///{settings.database_path.as_posix()}",
    )
    command.upgrade(config, "head")

    from app.api.main import app

    port = int(os.environ.get("E2E_API_PORT", "18000"))
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        access_log=False,
    )


if __name__ == "__main__":
    main()
