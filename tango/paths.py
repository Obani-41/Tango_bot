"""Portable repository and runtime paths. Never hardcode /home/user."""

from __future__ import annotations

import os
import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parent

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def env_path(name: str, default: Path) -> Path:
    raw = os.environ.get(name)
    return Path(raw) if raw else default


UI_INDEX = PACKAGE_DIR / "ui" / "index.html"
UI_DEV_MONITORING = PACKAGE_DIR / "ui" / "dev_monitoring.html"
DEFAULT_DB_PATH = env_path("TANGO_DB_PATH", PACKAGE_DIR / "tango_store.db")
WATCHDOG_STATE = PACKAGE_DIR / "watchdog_state.json"
WATCHDOG_PID = PACKAGE_DIR / "watchdog.pid"
WATCHDOG_LOG = PACKAGE_DIR / "watchdog.log"
SCRIPTS_DIR = REPO_ROOT / "scripts"
LOG_DIR = PACKAGE_DIR / "logs"
REDIS_DIR = PACKAGE_DIR / "redis"


def ensure_runtime_dirs() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    DEFAULT_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
