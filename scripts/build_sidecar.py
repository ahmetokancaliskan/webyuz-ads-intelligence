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
REPORTS = BACKEND / "src" / "webyuz_backend" / "reports"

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

# google-ads imports enums and services by name at runtime (importlib), so
# PyInstaller cannot see them. Only the API version and services we call are
# collected, to keep the bundle small. Extend when new services are used.
ADS_VERSION = "v26"
COLLECT_SUBMODULES = [
    f"google.ads.googleads.{ADS_VERSION}.enums",
    f"google.ads.googleads.{ADS_VERSION}.services.services.customer_service",
    f"google.ads.googleads.{ADS_VERSION}.services.services.google_ads_service",
    # Phase 5 write access (keyword status, campaign negative keywords).
    f"google.ads.googleads.{ADS_VERSION}.services.services.ad_group_criterion_service",
    f"google.ads.googleads.{ADS_VERSION}.services.services.campaign_criterion_service",
    f"google.ads.googleads.{ADS_VERSION}.services.services.campaign_service",
    "google.ads.googleads.interceptors",
    # reportlab loads font width/encoding tables by name (__import__) at render time.
    "reportlab.pdfbase",
]
COPY_METADATA = ["google-ads", "google-api-core", "grpcio", "anthropic"]


# Windows Smart App Control (and other Application Control policies) refuses to
# load unsigned native modules without reputation. On a real user PC it blocked
# SQLAlchemy's Cython modules (_collections_cy, _row_cy) and mypy's mypyc modules.
# The sidecar therefore ships pure-Python SQLAlchemy and never bundles mypy (a
# dev tool that sqlalchemy.ext.mypy would otherwise pull in).
NEVER_BUNDLE = ["mypy", "mypyc", "sqlalchemy.ext.mypy", "tkinter"]


def compiled_sqlalchemy_modules() -> list[str]:
    """Cython-compiled SQLAlchemy modules in the build environment (should be none on Windows)."""
    import sqlalchemy

    root = Path(sqlalchemy.__file__).parent
    return sorted(
        str(p.relative_to(root)) for p in root.rglob("*_cy*") if p.suffix in (".pyd", ".so")
    )


def rust_triple() -> str:
    out = subprocess.run(  # noqa: S603
        ["rustc", "--print", "host-tuple"], capture_output=True, text=True, check=True  # noqa: S607
    )
    return out.stdout.strip()


def main() -> None:
    compiled = compiled_sqlalchemy_modules()
    if compiled and sys.platform == "win32":
        raise SystemExit(
            "SQLAlchemy is installed with Cython modules, which Smart App Control blocks: "
            + ", ".join(compiled)
            + ". Reinstall it pure-Python first: set DISABLE_SQLALCHEMY_CEXT=1 and run "
            "`uv pip install --reinstall --no-binary-package sqlalchemy sqlalchemy==<version>`."
        )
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
        # Phase 6 reports: DejaVu fonts (+ licence) and the rule titles catalogue.
        "--add-data", f"{REPORTS / 'fonts'}{sep}webyuz_backend/reports/fonts",
        "--add-data", f"{REPORTS / 'rule_titles.json'}{sep}webyuz_backend/reports",
    ]
    for m in NEVER_BUNDLE:
        args += ["--exclude-module", m]
    for h in HIDDEN_IMPORTS:
        args += ["--hidden-import", h]
    for m in COLLECT_SUBMODULES:
        args += ["--collect-submodules", m]
    for d in COPY_METADATA:
        args += ["--copy-metadata", d]
    # Older API versions shipped in the google-ads wheel are never loaded.
    for old in ("v23", "v24", "v25"):
        args += ["--exclude-module", f"google.ads.googleads.{old}"]
    subprocess.run(args, check=True)  # noqa: S603
    exe = ".exe" if sys.platform == "win32" else ""
    built = work / "dist" / f"webyuz-backend{exe}"
    BIN_DIR.mkdir(parents=True, exist_ok=True)
    target = BIN_DIR / f"webyuz-backend-{triple}{exe}"
    shutil.copy2(built, target)
    print(f"sidecar -> {target} ({target.stat().st_size / 1e6:.1f} MB)")
    check = subprocess.run(  # noqa: S603
        [str(target), "--self-check"], capture_output=True, text=True, timeout=120
    )
    if check.returncode != 0 or '"self_check": "ok"' not in check.stdout:
        sys.stderr.write(check.stdout + check.stderr)
        raise SystemExit("sidecar self-check failed")
    print("sidecar self-check ok")


if __name__ == "__main__":
    main()
