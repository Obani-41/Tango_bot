"""
TANGO EXCHANGE PROTOCOL, HTTP/2 & WEBSOCKET EDGE-CASE DEFENSE SUITE
=====================================================================
Validates:
1. WebSocket Frame Defragmentation (FIN=0) & permessage-deflate (RFC 7692).
2. HTTP/2 GOAWAY & Connection Drain Handling with Idempotent Query Retry.
3. Rate-Limit Header Parsing on every response & Proactive 80% Throttling.
4. Numeric Precision Formatting, Trailing-Zero Stripping & Modular Alignment.
5. Server-Side Order Rejection Code Classification (3 Deterministic Actions).
"""

import os
import subprocess
import zlib
import pytest
from tango.core.fast_core import (
    fast_ws_decompress_permessage_deflate,
    fast_http2_process_goaway,
    fast_ratelimit_parse_headers,
    fast_numeric_format_aligned,
    fast_order_reject_classify,
)


def test_ws_permessage_deflate_decompression():
    """Verify RFC 7692 permessage-deflate raw inflate with trailer reassembly."""
    raw_json = b'{"stream":"btcusdt@depth","data":{"b":[["65000.00","1.50"]],"a":[["65001.00","2.00"]]}}'

    # Compress with raw deflate (-15)
    compressor = zlib.compressobj(level=zlib.Z_DEFAULT_COMPRESSION, method=zlib.DEFLATED, wbits=-15)
    compressed = compressor.compress(raw_json) + compressor.flush(zlib.Z_SYNC_FLUSH)

    # In RFC 7692, senders strip the 0x00 0x00 0xFF 0xFF trailer
    assert compressed.endswith(b"\x00\x00\xff\xff")
    stripped_payload = compressed[:-4]

    # Decompress via native C++ engine
    decompressed = fast_ws_decompress_permessage_deflate(stripped_payload)
    assert decompressed == raw_json, "Decompressed payload must match original JSON bit-for-bit"


def test_http2_goaway_and_connection_drain():
    """Verify HTTP/2 GOAWAY frame handling and safe idempotent query retries."""
    # 1. Unprocessed stream query (stream 105 > last_stream_id 100): safe to retry
    r1 = fast_http2_process_goaway(
        last_stream_id=100,
        error_code=0,
        is_conn_close=False,
        query_stream_id=105,
        is_idempotent=False
    )
    assert r1["connection_state"] == 1  # DRAINING
    assert r1["should_open_fresh_tls_conn"] is True
    assert r1["can_retry_idempotent_query"] is True

    # 2. Processed stream query (stream 95 <= last_stream_id 100): retry only if idempotent
    r2_non_idempotent = fast_http2_process_goaway(
        last_stream_id=100,
        error_code=0,
        is_conn_close=False,
        query_stream_id=95,
        is_idempotent=False  # POST /order: unsafe to duplicate!
    )
    assert r2_non_idempotent["can_retry_idempotent_query"] is False

    r2_idempotent = fast_http2_process_goaway(
        last_stream_id=100,
        error_code=0,
        is_conn_close=False,
        query_stream_id=95,
        is_idempotent=True  # GET /order status query: safe to retry
    )
    assert r2_idempotent["can_retry_idempotent_query"] is True

    # 3. Connection: close header
    r3 = fast_http2_process_goaway(
        last_stream_id=0,
        error_code=0,
        is_conn_close=True,
        query_stream_id=1,
        is_idempotent=True
    )
    assert r3["connection_state"] == 2  # CLOSED
    assert r3["should_open_fresh_tls_conn"] is True


def test_ratelimit_header_parsing_and_proactive_throttle():
    """Verify rate-limit header parsing on 200 OK and proactive 80% watermark throttling."""
    # 1. Normal 200 OK with safe weight (500 / 1200 = 41.7%)
    headers_ok = "HTTP/1.1 200 OK\r\nX-MBX-USED-WEIGHT-1M: 500\r\nX-MBX-ORDER-COUNT-10S: 30\r\n"
    r_ok = fast_ratelimit_parse_headers(headers_ok, status_code=200)
    assert r_ok["used_weight_1m"] == 500
    assert r_ok["order_count_10s"] == 30
    assert r_ok["is_throttled"] is False
    assert r_ok["throttle_delay_ms"] == 0.0

    # 2. 200 OK with high weight (1050 / 1200 = 87.5% >= 80% threshold)
    headers_high = "HTTP/1.1 200 OK\r\nX-MBX-USED-WEIGHT-1M: 1050\r\nX-MBX-ORDER-COUNT-10S: 40\r\n"
    r_high = fast_ratelimit_parse_headers(headers_high, status_code=200)
    assert r_high["is_throttled"] is True
    assert r_high["weight_utilization_pct"] == 87.5
    assert r_high["throttle_delay_ms"] > 300.0  # Proactive spacing delay engaged

    # 3. HTTP 429 Too Many Requests with Retry-After: 45
    headers_429 = "HTTP/1.1 429 Too Many Requests\r\nRetry-After: 45\r\nX-MBX-USED-WEIGHT-1M: 1220\r\n"
    r_429 = fast_ratelimit_parse_headers(headers_429, status_code=429)
    assert r_429["is_throttled"] is True
    assert r_429["retry_after_seconds"] == 45
    assert r_429["throttle_delay_ms"] == 45000.0


def test_numeric_precision_and_trailing_zeros():
    """Verify exact tickSize/stepSize alignment and elimination of trailing zeros & scientific notation."""
    # 1. Strip trailing zeros: 0.00120000 -> 0.0012
    s1 = fast_numeric_format_aligned(0.00120000, 0.0001)
    assert s1 == "0.0012"

    # 2. Deep sub-cent precision: 0.00001000 -> 0.00001
    s2 = fast_numeric_format_aligned(0.00001000, 0.00001)
    assert s2 == "0.00001"

    # 3. Modular tick alignment: 65000.27 on 0.50 tick size -> 65000.5
    s3 = fast_numeric_format_aligned(65000.27, 0.50)
    assert s3 == "65000.5"

    # 4. Whole integer amount: 250.0000 on 1.0 step size -> 250
    s4 = fast_numeric_format_aligned(250.0000, 1.0)
    assert s4 == "250"


def test_server_side_order_rejection_classification():
    """Verify 3-way deterministic triage of server errors into OMS actions."""
    # Action 1: FATAL_ACCOUNT_FREEZE (trip HARD_KILL)
    rep_fatal = fast_order_reject_classify(-2015, "Invalid API-key, IP, or permissions")
    assert rep_fatal["action_code"] == 3
    assert rep_fatal["action_name"] == "FATAL_ACCOUNT_FREEZE"
    assert rep_fatal["should_trip_hard_kill"] is True
    assert rep_fatal["should_query_order_by_client_id"] is False

    # Action 2: LOGIC_MICROSTRUCTURE_REJECT (update local state, do not blind retry)
    rep_logic = fast_order_reject_classify(-5022, "Post Only order would immediately match")
    assert rep_logic["action_code"] == 2
    assert rep_logic["action_name"] == "LOGIC_MICROSTRUCTURE_REJECT"
    assert rep_logic["should_trip_hard_kill"] is False
    assert rep_logic["should_update_local_inventory_only"] is True

    # Action 3: TRANSIENT_RETRYABLE (backoff & query order status by clientOrderId)
    rep_trans = fast_order_reject_classify(-1001, "Internal error; unable to process your request")
    assert rep_trans["action_code"] == 1
    assert rep_trans["action_name"] == "TRANSIENT_RETRYABLE"
    assert rep_trans["should_trip_hard_kill"] is False
    assert rep_trans["should_query_order_by_client_id"] is True


def test_native_exchange_protocol_binary():
    """Execute native compiled test binary and assert zero defects."""
    bin_path = "/home/user/tango/cpp/test_exchange_protocol_edge_cases"
    assert os.path.exists(bin_path), "Native test binary must be compiled"
    proc = subprocess.run([bin_path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert proc.returncode == 0, f"Native binary failed: {proc.stderr}"
    assert "ALL EXCHANGE PROTOCOL, HTTP/2 & WS EDGE-CASE CHECKS PASSED" in proc.stdout
