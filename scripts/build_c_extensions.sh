#!/usr/bin/env bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
CPP_DIR="${ROOT_DIR}/tango/cpp"
OUT_SO="${CPP_DIR}/libfast_hft.so"

echo "=========================================================="
echo "Compiling Tango C++20 HFT Native Acceleration Engine..."
echo "=========================================================="

mkdir -p "${CPP_DIR}"

g++ -std=c++20 -O3 -march=native -ffast-math -funroll-loops -fomit-frame-pointer -fPIC -shared \
    -Wall -Wextra -Wno-unused-parameter \
    -fno-rtti \
    "${CPP_DIR}/fast_hft_core.cpp" \
    -o "${OUT_SO}"

chmod +x "${OUT_SO}"
echo "[SUCCESS] Compiled shared library at: ${OUT_SO}"

echo "Compiling Python native C-extension fast_hft..."
PY_BIN="${ROOT_DIR}/.venv/bin/python"
if [ ! -f "${PY_BIN}" ]; then
    PY_BIN="python3"
fi

PY_INCLUDE="$(${PY_BIN} -c "import sysconfig; print(sysconfig.get_path('include'))")"
gcc -O3 -march=native -ffast-math -funroll-loops -fomit-frame-pointer -fPIC -shared \
    -I"${PY_INCLUDE}" \
    -Wall -Wextra -Wno-unused-parameter \
    "${CPP_DIR}/fast_hft_module.c" \
    -o "${CPP_DIR}/fast_hft.so"

cp "${CPP_DIR}/fast_hft.so" "${ROOT_DIR}/tango/core/fast_hft.so"
echo "[SUCCESS] Compiled native Python C-extension at: ${ROOT_DIR}/tango/core/fast_hft.so"
