"""
Setup and build configuration for Tango HFT Native Acceleration Engine.
Cross-platform compatible: Windows (MSVC / MinGW), Linux (GCC / Clang), macOS.
"""

import sys
import os
import platform
from setuptools import setup, Extension, find_packages
from setuptools.command.build_ext import build_ext

# Determine OS and compiler flags
is_windows = sys.platform == "win32" or platform.system() == "Windows"

if is_windows:
    extra_compile_args_c = ["/O2", "/fp:fast", "/utf-8"]
    extra_compile_args_cpp = ["/O2", "/std:c++20", "/fp:fast", "/utf-8", "/EHsc"]
    extra_link_args = []
else:
    extra_compile_args_c = ["-O3", "-march=native", "-fPIC", "-Wall", "-Wextra"]
    extra_compile_args_cpp = ["-O3", "-std=c++20", "-march=native", "-fPIC", "-Wall", "-Wextra", "-fno-rtti"]
    extra_link_args = []

ext_modules = [
    Extension(
        name="tango.core.fast_hft",
        sources=["tango/cpp/fast_hft_module.c"],
        extra_compile_args=extra_compile_args_c,
        extra_link_args=extra_link_args,
    ),
    Extension(
        name="tango.cpp.fast_hft_core",
        sources=["tango/cpp/fast_hft_core.cpp"],
        language="c++",
        extra_compile_args=extra_compile_args_cpp,
        extra_link_args=extra_link_args,
    ),
]


class OptionalBuildExt(build_ext):
    """Allows package installation to succeed even if C/C++ compiler is unavailable (pure-Python fallback)."""
    def build_extension(self, ext):
        try:
            super().build_extension(ext)
        except Exception as e:
            print(f"[WARNING] Native acceleration extension '{ext.name}' compilation skipped: {e}")
            print(f"[INFO] Tango will seamlessly use the high-performance pure-Python math fallback.")


setup(
    name="tango-hft",
    version="1.0.0",
    description="Tango Institutional HFT Scalping Engine with Native Acceleration",
    packages=find_packages(),
    ext_modules=ext_modules,
    cmdclass={"build_ext": OptionalBuildExt},
    python_requires=">=3.10",
    install_requires=[
        "fastapi>=0.110.0",
        "uvicorn>=0.28.0",
        "websockets>=12.0",
        "pydantic>=2.6.0",
        "numpy>=1.26.0",
        "pytest>=8.0.0",
        "httpx>=0.27.0",
        "uvloop>=0.19.0; sys_platform != 'win32'",
    ],
)
