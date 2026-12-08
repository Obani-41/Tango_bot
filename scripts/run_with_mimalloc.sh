#!/usr/bin/env bash
# ==============================================================================
# TANGO PYTHON 3.13 LAUNCHER WITH MIMALLOC / JEMALLOC HEAP PRELOAD
# Eliminates long-running multi-week heap fragmentation and page cache bloat.
# ==============================================================================
set -euo pipefail

# 1. Locate allocator shared library
MIMALLOC_LIB=""
for path in \
    "/usr/lib/x86_64-linux-gnu/libmimalloc.so" \
    "/usr/lib/x86_64-linux-gnu/libmimalloc.so.3" \
    "/usr/local/lib/libmimalloc.so" \
    "/usr/lib/x86_64-linux-gnu/libjemalloc.so.2" \
    "/usr/lib/x86_64-linux-gnu/libjemalloc.so"; do
    if [ -f "${path}" ]; then
        MIMALLOC_LIB="${path}"
        break
    fi
done

if [ -n "${MIMALLOC_LIB}" ]; then
    echo "[TANGO ALLOCATOR] Preloading high-density concurrent allocator: ${MIMALLOC_LIB}"
    export LD_PRELOAD="${MIMALLOC_LIB}"
    # Configure mimalloc low-latency & non-fragmenting options
    export MIMALLOC_VERBOSE=0
    export MIMALLOC_SHOW_ERRORS=0
    export MIMALLOC_PURGE_DELAY=10 # Aggressively release unused pages back to OS
else
    echo "[TANGO ALLOCATOR WARN] mimalloc / jemalloc not found; falling back to default libc."
fi

# 2. Execute target command or default to Python interactive / passed args
if [ $# -gt 0 ]; then
    exec "$@"
else
    exec python3
fi
