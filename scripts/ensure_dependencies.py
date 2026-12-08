#!/usr/bin/env python3
"""
==============================================================================
TANGO HFT ENGINE — AUTOMATED DEPENDENCY & ENVIRONMENT INSTALLER
==============================================================================
Automatically detects, validates, and installs missing dependencies and
compiles native acceleration modules (.so / .dll / .pyd) across:
- Windows (CMD / PowerShell / MSYS2 / MinGW / WSL)
- Linux (Ubuntu / Debian / RHEL / Arch)
- macOS (Apple Silicon / Intel)
==============================================================================
"""

import sys
import os
import subprocess
import importlib
import platform

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REQUIREMENTS_FILE = os.path.join(ROOT_DIR, "requirements.txt")

REQUIRED_MODULES = [
    ("fastapi", "fastapi"),
    ("uvicorn", "uvicorn"),
    ("websockets", "websockets"),
    ("pydantic", "pydantic"),
    ("numpy", "numpy"),
    ("pytest", "pytest"),
    ("httpx", "httpx"),
]

# uvloop is strictly required on Linux/macOS, but excluded on Windows
if sys.platform != "win32" and platform.system() != "Windows":
    REQUIRED_MODULES.append(("uvloop", "uvloop"))


def check_missing_modules():
    """Returns list of package names that cannot be imported."""
    missing = []
    for mod_name, pkg_name in REQUIRED_MODULES:
        try:
            importlib.import_module(mod_name)
        except ImportError:
            missing.append(pkg_name)
    return missing


def install_dependencies():
    """Installs dependencies via pip in the current Python environment."""
    missing = check_missing_modules()
    if not missing:
        return True

    print(f"\n[AUTO-INSTALL] Detected missing packages: {', '.join(missing)}")
    print(f"[AUTO-INSTALL] Installing dependencies using {sys.executable} ...")

    cmd = [sys.executable, "-m", "pip", "install", "--upgrade", "pip"]
    subprocess.run(cmd, check=False)

    if os.path.exists(REQUIREMENTS_FILE):
        install_cmd = [sys.executable, "-m", "pip", "install", "-r", REQUIREMENTS_FILE]
    else:
        install_cmd = [sys.executable, "-m", "pip", "install"] + missing

    print(f"[AUTO-INSTALL] Running: {' '.join(install_cmd)}")
    res = subprocess.run(install_cmd)
    if res.returncode != 0:
        print("[AUTO-INSTALL ERROR] Failed to automatically install dependencies via pip.")
        return False

    print("[AUTO-INSTALL SUCCESS] All dependencies installed successfully.\n")
    return True


def ensure_native_acceleration():
    """Ensures .so / .dll native acceleration binaries are compiled."""
    cpp_dir = os.path.join(ROOT_DIR, "tango", "cpp")
    core_dir = os.path.join(ROOT_DIR, "tango", "core")

    so_exists = (
        os.path.exists(os.path.join(cpp_dir, "libfast_hft.so")) or
        os.path.exists(os.path.join(cpp_dir, "libfast_hft.dll"))
    )
    c_ext_exists = (
        os.path.exists(os.path.join(core_dir, "fast_hft.so")) or
        os.path.exists(os.path.join(core_dir, "fast_hft.pyd"))
    )

    if not (so_exists and c_ext_exists):
        print("[AUTO-BUILD] Native acceleration modules missing. Compiling now...")
        build_script = os.path.join(ROOT_DIR, "scripts", "build_c_extensions.py")
        if os.path.exists(build_script):
            subprocess.run([sys.executable, build_script])


def ensure_environment():
    """One-stop entrypoint to verify and self-heal dependencies and binaries."""
    installed = install_dependencies()
    ensure_native_acceleration()
    return installed


if __name__ == "__main__":
    ensure_environment()
