"""Build the Python backend into a single-file sidecar for Tauri.

Usage (from repo root):  uv run --project backend python scripts/build_sidecar.py
Output: apps/desktop/src-tauri/binaries/webyuz-backend-<rust-target-triple>[.exe]

Must run on the target OS (PyInstaller does not cross-compile): build the
Windows sidecar on Windows (locally or on the GitHub Actions windows runner).
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
BIN_DIR = ROOT / "apps" / "desktop" / "src-tauri" / "binaries"
MIGRATIONS = BACKEND / "src" / "webyuz_backend" / "db" / "migrations"

HIDDEN_IMPORTS = [
    "uvicorn.lifespan.on",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.loops.asyncio",
    "keyring.backends.Windows",
    "keyring.backends.macOS",
    "keyring.backends.SecretService",
    "keyring.backends.chainer",
    "keyring.backends.fail",
    "sqlalchemy.dialects.sqlite",
]


def rust_triple() -> str:
    out = subprocess.run(  # noqa: S603
        ["rustc", "--print", "host-tuple"], capture_output=True, text=True, check=True  # noqa: S607
    )
    return out.stdout.strip()


def main() -> None:
    triple = rust_triple()
    work = BACKEND / "build" / "pyinstaller"
    sep = ";" if sys.platform == "win32" else ":"
    args = [
        sys.executable, "-m", "PyInstaller", str(BACKEND / "sidecar_entry.py"),
        "--name", "webyuz-backend", "--onefile", "--noconfirm", "--clean",
        "--console",  # stdio is the IPC channel; Tauri hides the window (CREATE_NO_WINDOW)
        "--distpath", str(work / "dist"), "--workpath", str(work / "build"),
        "--specpath", str(work),
        "--paths", str(BACKEND / "src"),
        "--add-data", f"{MIGRATIONS}{sep}webyuz_backend/db/migrations",
        "--exclude-module", "tkinter",
    ]
    for h in HIDDEN_IMPORTS:
        args += ["--hidden-import", h]
    subprocess.run(args, check=True)  # noqa: S603
    exe = ".exe" if sys.platform == "win32" else ""
    built = work / "dist" / f"webyuz-backend{exe}"
    BIN_DIR.mkdir(parents=True, exist_ok=True)
    target = BIN_DIR / f"webyuz-backend-{triple}{exe}"
    shutil.copy2(built, target)
    print(f"sidecar -> {target} ({target.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
