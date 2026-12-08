#!/usr/bin/env python3
"""
==============================================================================
TANGO HFT NATIVE ACCELERATION ENGINE — CROSS-PLATFORM BUILD SCRIPT
==============================================================================
Compiles C++20 HFT acceleration core and Python C-extension on:
- Linux (GCC / Clang) -> libfast_hft.so & fast_hft.so
- Windows (MSVC / MinGW) -> libfast_hft.dll & fast_hft.pyd
- macOS (Clang) -> libfast_hft.dylib & fast_hft.so

Falls back to high-performance pure Python math if no C++ compiler is installed.
==============================================================================
"""

import sys
import os
import shutil
import platform
import subprocess
import sysconfig

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CPP_DIR = os.path.join(ROOT_DIR, "tango", "cpp")
CORE_DIR = os.path.join(ROOT_DIR, "tango", "core")

IS_WINDOWS = sys.platform == "win32" or platform.system() == "Windows"
IS_MACOS = sys.platform == "darwin" or platform.system() == "Darwin"


def build_via_setuptools():
    """Builds extensions using Python's standard setuptools build_ext command."""
    print("[BUILD] Attempting build via setuptools build_ext --inplace ...")
    cmd = [sys.executable, os.path.join(ROOT_DIR, "setup.py"), "build_ext", "--inplace"]
    res = subprocess.run(cmd, cwd=ROOT_DIR)
    return res.returncode == 0


def build_native_linux_macos():
    """Direct fast compilation using GCC or Clang with ARM64 / x86_64 auto-tuning."""
    print("==========================================================")
    print("Compiling Tango C++20 HFT Native Acceleration Engine...")
    print("==========================================================")
    
    os.makedirs(CPP_DIR, exist_ok=True)
    out_ext = ".dylib" if IS_MACOS else ".so"
    out_lib = os.path.join(CPP_DIR, f"libfast_hft{out_ext}")

    cxx = os.environ.get("CXX", "g++")
    cc = os.environ.get("CC", "gcc")

    arch = platform.machine().lower()
    arch_flags = ["-march=native"]
    if arch in ("aarch64", "arm64"):
        print(f"[INFO] Detected ARM64 architecture ({arch}). Tuning for Ampere/Neoverse ARM.")
    else:
        print(f"[INFO] Detected x86_64 architecture ({arch}). Tuning for x86_64.")

    version_script = os.path.join(CPP_DIR, "export_symbols.map")
    link_flags = ["-lcrypto", "-lz"]
    if os.path.exists(version_script) and not IS_MACOS:
        link_flags.append(f"-Wl,--version-script={version_script}")

    cxx_cmd = [
        cxx, "-std=c++23", "-O3"] + arch_flags + [
        "-funroll-loops", "-fomit-frame-pointer", "-fPIC", "-shared",
        "-Wall", "-Wextra", "-Wno-unused-parameter", "-fno-rtti", "-fno-exceptions",
        os.path.join(CPP_DIR, "fast_hft_core.cpp"),
        "-o", out_lib
    ] + link_flags

    print(f"[CMD] {' '.join(cxx_cmd)}")
    res1 = subprocess.run(cxx_cmd)
    if res1.returncode != 0:
        print("[WARNING] C++ shared library compilation failed. Falling back to setuptools.")
        return build_via_setuptools()

    print(f"[SUCCESS] Compiled shared library at: {out_lib}")

    py_inc = sysconfig.get_path("include")
    out_c_ext = os.path.join(CPP_DIR, f"fast_hft{out_ext}")
    cc_cmd = [
        cc, "-O3"] + arch_flags + [
        "-funroll-loops", "-fomit-frame-pointer", "-fPIC", "-shared",
        f"-I{py_inc}",
        "-Wall", "-Wextra", "-Wno-unused-parameter",
        os.path.join(CPP_DIR, "fast_hft_module.c"),
        "-o", out_c_ext
    ]
    if os.path.exists(version_script) and not IS_MACOS:
        cc_cmd.append(f"-Wl,--version-script={version_script}")

    print(f"[CMD] {' '.join(cc_cmd)}")
    res2 = subprocess.run(cc_cmd)
    if res2.returncode != 0:
        print("[WARNING] Python C-extension compilation failed. Falling back to setuptools.")
        return build_via_setuptools()

    target_so = os.path.join(CORE_DIR, f"fast_hft{out_ext}")
    shutil.copy2(out_c_ext, target_so)
    print(f"[SUCCESS] Compiled native Python C-extension at: {target_so}")

    # For maximum cross-platform interoperability, ensure .so format exists
    cpp_so = os.path.join(CPP_DIR, "libfast_hft.so")
    if not os.path.exists(cpp_so) and os.path.exists(out_lib):
        shutil.copy2(out_lib, cpp_so)
    core_so = os.path.join(CORE_DIR, "fast_hft.so")
    if not os.path.exists(core_so) and os.path.exists(target_so):
        shutil.copy2(target_so, core_so)

    return True


def build_native_windows():
    """Builds Windows DLL, .so, and .pyd extensions using MSVC or MinGW."""
    print("==========================================================")
    print("Compiling Tango C++20 HFT Engine for Windows (MSVC / MinGW)...")
    print("==========================================================")

    # 1. Attempt standard setuptools build_ext
    success = build_via_setuptools()
    if success:
        print("[SUCCESS] Windows extensions built successfully via setuptools.")
        # Ensure .so format is available for Windows tools / ctypes expecting .so
        for fname in os.listdir(CPP_DIR):
            if fname.endswith(".dll") and not fname.endswith(".so"):
                base = fname[:-4]
                src = os.path.join(CPP_DIR, fname)
                dst = os.path.join(CPP_DIR, f"{base}.so")
                shutil.copy2(src, dst)
                print(f"[SUCCESS] Generated Windows-compatible .so binary: {dst}")

        for fname in os.listdir(CORE_DIR):
            if (fname.endswith(".pyd") or fname.endswith(".dll")) and not fname.endswith(".so"):
                base = fname.split(".")[0]
                src = os.path.join(CORE_DIR, fname)
                dst = os.path.join(CORE_DIR, f"{base}.so")
                shutil.copy2(src, dst)
                print(f"[SUCCESS] Generated Windows-compatible C-extension .so: {dst}")
        return True

    # 2. MinGW GCC fallback if installed on Windows
    gcc_path = shutil.which("gcc")
    gxx_path = shutil.which("g++")
    if gcc_path and gxx_path:
        print("[BUILD] Detected MinGW toolchain. Compiling Windows DLL & .so formats...")
        out_dll = os.path.join(CPP_DIR, "libfast_hft.dll")
        out_so = os.path.join(CPP_DIR, "libfast_hft.so")
        cmd_dll = [
            gxx_path, "-std=c++20", "-O3", "-shared",
            os.path.join(CPP_DIR, "fast_hft_core.cpp"),
            "-o", out_dll,
            "-Wl,--out-implib," + os.path.join(CPP_DIR, "libfast_hft.a")
        ]
        res_dll = subprocess.run(cmd_dll)
        if res_dll.returncode == 0:
            shutil.copy2(out_dll, out_so)
            print(f"[SUCCESS] Compiled Windows DLL at: {out_dll}")
            print(f"[SUCCESS] Compiled Windows-compatible .so at: {out_so}")
            return True

    print("[INFO] Windows C/C++ compiler not found or build failed.")
    print("[INFO] Tango will seamlessly use the high-performance pure-Python math fallback.")
    return True


def main():
    if IS_WINDOWS:
        build_native_windows()
    else:
        build_native_linux_macos()


if __name__ == "__main__":
    main()
