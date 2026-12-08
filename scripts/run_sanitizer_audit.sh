#!/usr/bin/env bash
# ==============================================================================
# TANGO INSTITUTIONAL CROSS-LANGUAGE ABI & SANITIZER AUDIT GATE
# Runs AddressSanitizer, UndefinedBehaviorSanitizer, and ThreadSanitizer
# with raw glibc malloc (PYTHONMALLOC=malloc) across C++/Python boundary.
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "========================================================================"
echo "    TANGO CROSS-LANGUAGE ABI, ASAN/UBSAN & TSAN SANITIZER AUDIT        "
echo "========================================================================"

cd "${ROOT_DIR}"

ASAN_LIB="/usr/lib/gcc/x86_64-linux-gnu/14/libasan.so"
if [ ! -f "${ASAN_LIB}" ]; then
    ASAN_LIB=$(gcc -print-file-name=libasan.so)
fi

echo "[1/3] Building Native C++ Engine with AddressSanitizer & UndefinedBehaviorSanitizer..."
g++ -O2 -std=c++23 -shared -fPIC -pthread \
    -fsanitize=address,undefined -fno-omit-frame-pointer \
    -I "${ROOT_DIR}/tango/cpp" \
    "${ROOT_DIR}/tango/cpp/fast_hft_core.cpp" \
    -o "${ROOT_DIR}/tango/cpp/libfast_hft_asan.so" \
    -lcrypto

echo "  -> ASan/UBSan shared library compiled: tango/cpp/libfast_hft_asan.so"

echo "[2/3] Building & Running Multi-Threaded Model Checker under ThreadSanitizer (TSan)..."
g++ -std=c++23 -O2 -pthread \
    -fsanitize=thread \
    -I "${ROOT_DIR}/tango/cpp" \
    "${ROOT_DIR}/tango/cpp/test_formal_model_checking.cpp" \
    -o /tmp/test_formal_model_checking_tsan

/tmp/test_formal_model_checking_tsan
rm -f /tmp/test_formal_model_checking_tsan
echo "  -> ThreadSanitizer (TSan): PASSED with 0 data races."

echo "[3/3] Running Python 3.13 ctypes Boundary Audit with PYTHONMALLOC=malloc..."
ASAN_OPTIONS="detect_leaks=0" \
LD_PRELOAD="${ASAN_LIB}" \
PYTHONMALLOC=malloc \
python3 -c "
import ctypes

lib = ctypes.CDLL('${ROOT_DIR}/tango/cpp/libfast_hft_asan.so')

# 1. SPSC Buffer Overrun & Underflow Guard Verification
lib.fast_formal_spsc_create.restype = ctypes.c_void_p
handle = lib.fast_formal_spsc_create()
assert handle is not None

lib.fast_formal_spsc_push.argtypes = [ctypes.c_void_p, ctypes.c_uint64]
lib.fast_formal_spsc_push.restype = ctypes.c_int
lib.fast_formal_spsc_pop.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint64)]
lib.fast_formal_spsc_pop.restype = ctypes.c_int

for i in range(1024):
    assert lib.fast_formal_spsc_push(handle, i) == 1

# Overrun push attempt on full queue
assert lib.fast_formal_spsc_push(handle, 99999) == 0

out_val = ctypes.c_uint64(0)
for i in range(1024):
    assert lib.fast_formal_spsc_pop(handle, ctypes.byref(out_val)) == 1
    assert out_val.value == i

# Underflow pop attempt on empty queue
assert lib.fast_formal_spsc_pop(handle, ctypes.byref(out_val)) == 0

lib.fast_formal_spsc_free.argtypes = [ctypes.c_void_p]
lib.fast_formal_spsc_free(handle)
print('    * SPSC Lock-free Queue: Boundary & Buffer Safe.')

# 2. Seqlock Stress Under ASan
lib.fast_formal_seqlock_create.restype = ctypes.c_void_p
s_handle = lib.fast_formal_seqlock_create()
assert s_handle is not None

lib.fast_formal_seqlock_write.argtypes = [ctypes.c_void_p, ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double]
lib.fast_formal_seqlock_read.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_double)]
lib.fast_formal_seqlock_read.restype = ctypes.c_int

for step in range(5000):
    lib.fast_formal_seqlock_write(s_handle, 100.0 + step, 100.5 + step, 1.0, 2.0)
    b, a, qb, qa = ctypes.c_double(0), ctypes.c_double(0), ctypes.c_double(0), ctypes.c_double(0)
    ok = lib.fast_formal_seqlock_read(s_handle, ctypes.byref(b), ctypes.byref(a), ctypes.byref(qb), ctypes.byref(qa))
    assert ok == 1

lib.fast_formal_seqlock_free.argtypes = [ctypes.c_void_p]
lib.fast_formal_seqlock_free(s_handle)
print('    * Seqlock: 5000 Writes/Reads Clean.')

# 3. Memory Arena 100% Saturation Stress Under ASan
lib.fast_order_arena_create.argtypes = [ctypes.c_int]
lib.fast_order_arena_create.restype = ctypes.c_void_p
arena = lib.fast_order_arena_create(0) # SAFE_HALT
assert arena is not None

lib.fast_order_arena_allocate.argtypes = [ctypes.c_void_p, ctypes.c_uint64, ctypes.c_double, ctypes.c_double, ctypes.POINTER(ctypes.c_size_t)]
lib.fast_order_arena_allocate.restype = ctypes.c_int

slot = ctypes.c_size_t(0)
for i in range(4096):
    assert lib.fast_order_arena_allocate(arena, i, 50000.0 + i, 1.0, ctypes.byref(slot)) == 1

# Saturation rejection under ASan
assert lib.fast_order_arena_allocate(arena, 99999, 50000.0, 1.0, ctypes.byref(slot)) == 0

lib.fast_order_arena_free.argtypes = [ctypes.c_void_p]
lib.fast_order_arena_free(arena)
print('    * Fixed Arena: 4096 Allocations & Saturation Halting Clean.')
"

echo "========================================================================"
echo "    ALL SANITIZER AUDITS (ASAN, UBSAN, TSAN) PASSED SUCCESSFULLY        "
echo "========================================================================"
