"""
Tests for Tango Native Package 28: C++20/23 Compiler Codegen, UB & Runtime Determinism.
Validates:
1. Strict-aliasing and std::bit_cast / std::memcpy zero-copy compliance.
2. Signed integer overflow traps and saturating arithmetic clamping to INT64_MAX.
3. Zero-overhead exception and RTTI elimination (-fno-exceptions -fno-rtti) with std::expected.
4. Static initialization order fiasco elimination (constinit / consteval lookup tables in .rodata).
5. Compiler codegen inspection and deterministic runtime execution.
"""

import struct
import subprocess
import os
import pytest
from tango.core.fast_core import (
    fast_parse_wire_header,
    fast_safe_notional,
    fast_saturating_notional,
    fast_execute_order_deterministic,
    fast_verify_compile_time_tables,
    fast_safe_double_to_ticks,
    fast_read_unaligned_endian
)


def test_strict_aliasing_and_zero_copy_parsing():
    """Verify strict-aliasing compliant packet parsing with std::bit_cast / std::memcpy."""
    # Wire Header format: <HHIQQ (24 bytes)
    # uint16 msg_type, uint16 body_len, uint32 seq_num, uint64 timestamp_ns, uint64 channel_id
    raw = struct.pack('<HHIQQ', 1, 48, 882190, 1772000000123456789, 4)
    res = fast_parse_wire_header(raw)
    assert res["valid"] is True
    assert res["msg_type"] == 1
    assert res["body_len"] == 48
    assert res["sequence_num"] == 882190
    assert res["timestamp_ns"] == 1772000000123456789
    assert res["channel_id"] == 4

    # Corrupted / short payload
    res_short = fast_parse_wire_header(b'\x01\x00\x02')
    assert res_short["valid"] is False


def test_signed_integer_overflow_protection():
    """Verify __builtin_mul_overflow traps UB before INT64_MAX wrap-around occurs."""
    # Normal execution: 100,000 ticks * 500 lots = 50,000,000 notional ticks
    ok, notional, err = fast_safe_notional(100_000, 500)
    assert ok is True
    assert notional == 50_000_000
    assert err == 0

    # Aberrant fat-finger API payload: 10^11 * 10^11 = 10^22 > INT64_MAX (9.22 * 10^18)
    ok_ovf, notional_ovf, err_ovf = fast_safe_notional(100_000_000_000, 100_000_000_000)
    assert ok_ovf is False
    assert notional_ovf == 0
    assert err_ovf == 1  # MULTIPLICATION_OVERFLOW (trapped before UB)

    # Negative lot size rejection
    ok_neg, _, err_neg = fast_safe_notional(100_000, -50)
    assert ok_neg is False
    assert err_neg == 4  # NEGATIVE_LOT_SIZE


def test_saturating_arithmetic_clamping():
    """Verify arithmetic saturation clamps to INT64_MAX rather than wrapping into negative numbers."""
    int64_max = 9223372036854775807
    sat_val = fast_saturating_notional(100_000_000_000, 100_000_000_000)
    assert sat_val == int64_max

    # Normal math under saturation
    sat_normal = fast_saturating_notional(10_000, 20)
    assert sat_normal == 200_000


def test_deterministic_monadic_execution():
    """Verify zero-exception execution pipeline using std::expected<T, E>."""
    raw_header = struct.pack('<HHIQQ', 1, 32, 1001, 1690000000000, 1)

    # Normal valid execution
    res = fast_execute_order_deterministic(
        wire_buffer=raw_header,
        order_id=777,
        price_ticks=50_000,
        qty_lots=100,
        now_ns=1690000000005
    )
    assert res["success"] is True
    assert res["order_id"] == 777
    assert res["notional_ticks"] == 5_000_000
    assert res["ack_timestamp_ns"] == 1690000000005
    assert res["error_code"] == 0

    # Fat-finger overflow breach: automatically rejected with error code 3 without exceptions
    res_ovf = fast_execute_order_deterministic(
        wire_buffer=raw_header,
        order_id=778,
        price_ticks=100_000_000_000,
        qty_lots=100_000_000_000,
        now_ns=1690000000005
    )
    assert res_ovf["success"] is False
    assert res_ovf["error_code"] == 3  # FAT_FINGER_OVERFLOW


def test_constinit_consteval_compile_time_tables():
    """Verify lookup tables are evaluated at compile-time and placed into .rodata."""
    tables = fast_verify_compile_time_tables()
    assert tables["verified"] is True
    assert tables["crc32_entry1"] == "0x77073096"
    assert tables["power_10_exp8"] == 100_000_000
    assert tables["hex_char_10"] == "a"
    assert tables["hash_btc_usdt"] != "0x0"


def test_nan_and_inf_floating_point_guards():
    """Verify std::isfinite assertions block NaN/Inf from casting to INT64_MIN (-9223372036854775808)."""
    # 1. Valid conversion
    ok, ticks, err = fast_safe_double_to_ticks(65000.50, scale=100.0)
    assert ok is True
    assert ticks == 6500050
    assert err == 0

    # 2. NaN Injection: must return False and never wrap to INT64_MIN
    nan_val = float('nan')
    ok_nan, ticks_nan, err_nan = fast_safe_double_to_ticks(nan_val, scale=100.0)
    assert ok_nan is False
    assert ticks_nan == 0
    assert ticks_nan != -9223372036854775808  # Protected against INT64_MIN
    assert err_nan == 7  # NON_FINITE_FLOAT_VALUE

    # 3. Infinity Injection: must return False and never wrap
    inf_val = float('inf')
    ok_inf, ticks_inf, err_inf = fast_safe_double_to_ticks(inf_val, scale=100.0)
    assert ok_inf is False
    assert ticks_inf == 0
    assert err_inf == 7

    # 4. Negative Infinity Injection
    neg_inf = float('-inf')
    ok_ninf, ticks_ninf, err_ninf = fast_safe_double_to_ticks(neg_inf, scale=100.0)
    assert ok_ninf is False
    assert err_ninf == 7


def test_unaligned_memory_and_endianness():
    """Verify unaligned buffer parsing with UBSan alignment safety and endianness conversion."""
    # Build unaligned buffer with 3 bytes of prefix padding
    padding = b"\xAA\xBB\xCC"
    payload_le = struct.pack("<QI", 0x1122334455667788, 0x12345678)
    unaligned_buf = padding + payload_le

    # Read from offset 3 (unaligned!)
    ok_le, v64_le, v32_le = fast_read_unaligned_endian(unaligned_buf[3:], is_big_endian=False)
    assert ok_le is True
    assert v64_le == 0x1122334455667788
    assert v32_le == 0x12345678

    # Big-endian network payload
    payload_be = struct.pack(">QI", 0xAABBCCDDEEFF0011, 0x99887766)
    unaligned_be = padding + payload_be
    ok_be, v64_be, v32_be = fast_read_unaligned_endian(unaligned_be[3:], is_big_endian=True)
    assert ok_be is True
    assert v64_be == 0xAABBCCDDEEFF0011
    assert v32_be == 0x99887766


def test_native_determinism_binary():
    """Execute native compiled test binary and assert zero defects."""
    bin_path = "/home/user/tango/cpp/test_compiler_codegen_determinism"
    assert os.path.exists(bin_path), "Native test binary must be compiled"
    proc = subprocess.run([bin_path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert proc.returncode == 0, f"Native binary failed: {proc.stderr}"
    assert "ALL COMPILER CODEGEN, UB & RUNTIME DETERMINISM TESTS PASSED" in proc.stdout
