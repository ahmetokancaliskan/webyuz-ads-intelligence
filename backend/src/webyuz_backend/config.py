"""Runtime configuration.

The backend is started by the desktop shell (Tauri) with explicit command-line
arguments. Nothing here is read from untrusted sources; the session token is
delivered over stdin so it never appears in the process list.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path


class Environment(StrEnum):
    PRODUCTION = "production"
    DEVELOPMENT = "development"
    TEST = "test"


APP_DIR_NAME = "WebYuzAdsIntelligence"


def default_data_dir() -> Path:
    """Per-user data directory. The desktop shell normally passes --data-dir."""
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / APP_DIR_NAME


@dataclass(frozen=True, slots=True)
class Settings:
    data_dir: Path
    environment: Environment = Environment.PRODUCTION
    host: str = "127.0.0.1"
    # Origins of the desktop webview. Tauri 2 serves the frontend from
    # http://tauri.localhost on Windows and tauri://localhost on macOS/Linux.
    allowed_origins: tuple[str, ...] = field(
        default=("http://tauri.localhost", "https://tauri.localhost", "tauri://localhost")
    )
    keyring_service: str = "WebYuzAdsIntelligence"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "webyuz.db"

    @property
    def backup_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def report_dir(self) -> Path:
        return self.data_dir / "reports"

    @property
    def log_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def is_dev(self) -> bool:
        return self.environment is not Environment.PRODUCTION

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.backup_dir, self.log_dir, self.report_dir):
            d.mkdir(parents=True, exist_ok=True)
