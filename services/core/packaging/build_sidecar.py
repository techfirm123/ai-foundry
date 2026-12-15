"""Build and stage the Foundry Core macOS Apple Silicon sidecar."""

from __future__ import annotations

import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENTRYPOINT = ROOT / "src" / "foundry_core" / "__main__.py"

DIST_DIR = ROOT / "dist" / "sidecar"
WORK_DIR = ROOT / "build" / "pyinstaller"
SPEC_DIR = WORK_DIR / "spec"

REPOSITORY_ROOT = ROOT.parents[1]
TAURI_BIN_DIR = REPOSITORY_ROOT / "apps" / "desktop" / "src-tauri" / "binaries"


def get_rust_target() -> str:
    """Return the active Rust host target triple."""

    result = subprocess.run(
        ["rustc", "--print", "host-tuple"],
        check=True,
        capture_output=True,
        text=True,
    )

    return result.stdout.strip()


def main() -> None:
    """Build and stage the standalone Foundry Core executable."""

    if sys.version_info[:2] != (3, 13):
        raise SystemExit(
            f"Foundry Core packaging requires Python 3.13. Detected {platform.python_version()}."
        )

    if sys.platform != "darwin":
        raise SystemExit("This packaging slice currently targets macOS Apple Silicon only.")

    if platform.machine().lower() not in {"arm64", "aarch64"}:
        raise SystemExit(
            "This packaging slice requires a native Apple Silicon build. "
            f"Detected architecture: {platform.machine()}."
        )

    target = get_rust_target()

    if target != "aarch64-apple-darwin":
        raise SystemExit(f"Expected Rust target aarch64-apple-darwin. Detected: {target}.")

    if not ENTRYPOINT.is_file():
        raise SystemExit(f"Foundry Core entry point not found: {ENTRYPOINT}")

    DIST_DIR.mkdir(parents=True, exist_ok=True)
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    SPEC_DIR.mkdir(parents=True, exist_ok=True)

    from PyInstaller.__main__ import run as pyinstaller_run

    arguments = [
        str(ENTRYPOINT),
        "--name",
        "foundry-core",
        "--onefile",
        "--console",
        "--noconfirm",
        "--clean",
        "--log-level",
        "WARN",
        "--target-arch",
        "arm64",
        "--distpath",
        str(DIST_DIR),
        "--workpath",
        str(WORK_DIR),
        "--specpath",
        str(SPEC_DIR),
        "--paths",
        str(ROOT / "src"),
        "--hidden-import",
        "foundry_core.main",
        "--hidden-import",
        "dotenv",
        "--collect-submodules",
        "uvicorn",
    ]

    print("[Foundry Build] Building macOS Apple Silicon Core sidecar.")

    pyinstaller_run(arguments)

    executable = DIST_DIR / "foundry-core"

    if not executable.is_file():
        raise SystemExit(
            f"PyInstaller completed without producing the expected executable: {executable}"
        )

    executable.chmod(executable.stat().st_mode | 0o111)

    # Stage the executable using Tauri's target-specific naming convention.
    TAURI_BIN_DIR.mkdir(parents=True, exist_ok=True)

    staged_executable = TAURI_BIN_DIR / f"foundry-core-{target}"

    shutil.copy2(executable, staged_executable)
    staged_executable.chmod(staged_executable.stat().st_mode | 0o111)

    print("[Foundry Build] Sidecar created successfully.")
    print(f"[Foundry Build] Build artifact: {executable}")
    print(f"[Foundry Build] Tauri sidecar: {staged_executable}")
    print(f"[Foundry Build] Rust target: {target}")


if __name__ == "__main__":
    main()
