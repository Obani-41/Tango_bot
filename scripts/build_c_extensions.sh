#!/usr/bin/env bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
CPP_DIR="${ROOT_DIR}/tango/cpp"
OUT_SO="${CPP_DIR}/libfast_hft.so"

echo "=========================================================="
echo "Compiling Tango C++20 HFT Native Acceleration Engine..."
echo "=========================================================="

ARCH="$(uname -m)"
CXX_BIN="${CXX:-g++}"
CC_BIN="${CC:-gcc}"

echo "[INFO] Detected Architecture: ${ARCH} (Compiler: ${CXX_BIN})"
if [[ "${ARCH}" == "aarch64" || "${ARCH}" == "arm64" || "${CXX_BIN}" == *"aarch64"* ]]; then
    ARCH_FLAGS="-march=armv8.2-a+crypto -I/usr/include/aarch64-linux-gnu"
    ${CXX_BIN} -E -x c++ -march=armv8.2-a+crypto /dev/null -o /dev/null 2>/dev/null || ARCH_FLAGS="-march=native"
    echo "[INFO] Configuring ARM64 Neoverse N1 / Ampere Altra build flags: ${ARCH_FLAGS}"
else
    ARCH_FLAGS="-march=native"
    echo "[INFO] Configuring x86_64 build flags: ${ARCH_FLAGS}"
fi

mkdir -p "${CPP_DIR}"

rm -f "${OUT_SO}.tmp"
${CXX_BIN} -std=c++23 -O3 ${ARCH_FLAGS} -funroll-loops -fomit-frame-pointer -fPIC -shared \
    -Wall -Wextra -Wno-unused-parameter \
    -fno-exceptions -fno-rtti -flto=auto \
    -fvisibility=hidden -fvisibility-inlines-hidden \
    -Wstack-usage=4096 -Werror=infinite-recursion \
    -fno-finite-math-only -frounding-math \
    -Wl,--version-script="${CPP_DIR}/export_symbols.map" \
    "${CPP_DIR}/fast_hft_core.cpp" \
    -lcrypto -lz \
    -o "${OUT_SO}.tmp"

mv -f "${OUT_SO}.tmp" "${OUT_SO}"
chmod +x "${OUT_SO}"
echo "[SUCCESS] Compiled shared library at: ${OUT_SO}"

echo "Compiling Python native C-extension fast_hft..."
PY_BIN="${ROOT_DIR}/.venv/bin/python"
if [ ! -f "${PY_BIN}" ]; then
    PY_BIN="python3"
fi

PY_INCLUDE="$(${PY_BIN} -c "import sysconfig; print(sysconfig.get_path('include'))")"
rm -f "${CPP_DIR}/fast_hft.so.tmp"
${CC_BIN} -O3 ${ARCH_FLAGS} -funroll-loops -fomit-frame-pointer -fPIC -shared \
    -I"${PY_INCLUDE}" \
    -Wall -Wextra -Wno-unused-parameter \
    -fvisibility=hidden \
    -Wstack-usage=4096 -Werror=infinite-recursion \
    -Wl,--version-script="${CPP_DIR}/export_symbols.map" \
    "${CPP_DIR}/fast_hft_module.c" \
    -o "${CPP_DIR}/fast_hft.so.tmp"

mv -f "${CPP_DIR}/fast_hft.so.tmp" "${CPP_DIR}/fast_hft.so"
rm -f "${ROOT_DIR}/tango/core/fast_hft.so"
cp "${CPP_DIR}/fast_hft.so" "${ROOT_DIR}/tango/core/fast_hft.so"
echo "[SUCCESS] Compiled native Python C-extension at: ${ROOT_DIR}/tango/core/fast_hft.so"
