"""
==============================================================================
TANGO WIRE-PROTOCOL, TLS RECORD FRAMING & SOCKET MECHANICS TESTS
Part of Checkpoint 3: Wire-Protocol & Networking Verification Gate
==============================================================================
Verifies:
1. TLS 1.3 record size anti-fragmentation (SSL_CTX_set_max_send_fragment=1400).
2. AVX2 SIMD in-place WebSocket frame masking (RFC 6455 §5.3).
3. TCP Congestion Window (cwnd) idle restart prevention (tcp_slow_start_after_idle=0).
4. Aggressive TCP keepalives & half-open socket detection (TCP_USER_TIMEOUT=3000).
==============================================================================
"""

import socket
import pytest
from tango.core.fast_core import (
    check_tls_frame_fit,
    calculate_tls_packet_count,
    mask_websocket_frame_avx2,
    mask_websocket_frame_scalar,
    benchmark_websocket_masking,
    tune_hft_socket,
    audit_tcp_sysctl,
)


class TestWireProtocolAndTlsFraming:
    """Verifies wire protocol, TLS framing, AVX2 masking, and socket tuning."""

    def test_tls_record_size_anti_fragmentation(self):
        # 1. Standard single-order JSON (~250-400 bytes) fits in 1 TCP packet
        assert check_tls_frame_fit(payload_len=256, max_send_fragment=1400) is True
        assert calculate_tls_packet_count(payload_len=256, max_send_fragment=1400) == 1

        assert check_tls_frame_fit(payload_len=512, max_send_fragment=1400) is True
        assert calculate_tls_packet_count(payload_len=512, max_send_fragment=1400) == 1

        assert check_tls_frame_fit(payload_len=1400, max_send_fragment=1400) is True
        assert calculate_tls_packet_count(payload_len=1400, max_send_fragment=1400) == 1

        # 2. Oversized payload (> 1400 bytes) triggers multi-packet segmentation
        assert check_tls_frame_fit(payload_len=1420, max_send_fragment=1400) is False
        assert calculate_tls_packet_count(payload_len=1500, max_send_fragment=1400) == 2
        assert calculate_tls_packet_count(payload_len=3000, max_send_fragment=1400) == 3

    def test_websocket_masking_avx2_vs_scalar_involution(self):
        # Test various payload lengths (odd, aligned, large)
        for size in [16, 32, 64, 127, 256, 1024, 4096]:
            original = bytearray(f"ORDER_PAYLOAD_TEST_{size}_" * (size // 10 + 1), "utf-8")[:size]
            b_scalar = bytearray(original)
            b_avx2 = bytearray(original)
            mask_key = 0x5E2B9A1F

            # Apply scalar masking
            mask_websocket_frame_scalar(b_scalar, mask_key)
            # Apply AVX2 SIMD masking
            mask_websocket_frame_avx2(b_avx2, mask_key)

            # Both outputs must match exactly
            assert b_scalar == b_avx2, f"Masking mismatch for size {size}"

            # Unmasking test (XOR is involution: x ^ k ^ k == x)
            mask_websocket_frame_avx2(b_avx2, mask_key)
            assert b_avx2 == original, f"Unmasked payload mismatch for size {size}"

        # Benchmark AVX2 speedup
        bench = benchmark_websocket_masking(frame_bytes=1024, iterations=10000)
        assert bench["speedup"] >= 1.0
        assert bench["avx2_throughput_gbps"] > 10.0

    def test_tcp_socket_tuning_hft_options(self):
        # Create a loopback TCP socket pair
        server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_sock.bind(("127.0.0.1", 0))
        server_sock.listen(1)
        port = server_sock.getsockname()[1]

        client_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        client_sock.connect(("127.0.0.1", port))
        conn, _ = server_sock.accept()

        try:
            # Tune client socket
            res = tune_hft_socket(client_sock.fileno())
            assert res["is_valid_hft_socket"] is True
            assert res["tcp_nodelay"] is True
            assert res["keepalive_enabled"] is True
            assert res["keepidle_seconds"] == 5
            assert res["keepintvl_seconds"] == 1
            assert res["keepcnt_probes"] == 3
            assert res["user_timeout_ms"] == 3000

            # Verify directly via Python getsockopt
            nodelay_val = client_sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)
            assert nodelay_val != 0

            keepalive_val = client_sock.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE)
            assert keepalive_val != 0

            if hasattr(socket, "TCP_KEEPIDLE"):
                idle_val = client_sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE)
                assert idle_val == 5

            if hasattr(socket, "TCP_USER_TIMEOUT"):
                timeout_val = client_sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_USER_TIMEOUT)
                assert timeout_val == 3000

        finally:
            conn.close()
            client_sock.close()
            server_sock.close()

    def test_tcp_sysctl_compliance(self):
        rep = audit_tcp_sysctl()
        assert rep["tcp_slow_start_after_idle"] == 0
        assert rep["is_hft_compliant"] is True
        assert rep["tcp_keepalive_time"] <= 300
