#include <iostream>
#include <vector>
#include <cassert>
#include <cstring>
#include <sys/socket.h>
#include <unistd.h>
#include "fast_wire_protocol_framing.hpp"

using namespace tango::wire;

void test_tls_record_framing() {
    std::cout << "[CHECK] Running TLS 1.3 Record Size & Anti-Fragmentation Audit...\n";
    const auto prof = TlsRecordFramer::get_default_profile();
    std::cout << "  -> TCP MSS (with timestamps): " << prof.tcp_mss << " bytes\n";
    std::cout << "  -> TLS 1.3 Total Overhead: " << prof.tls13_total_overhead << " bytes (5B hdr + 1B type + 16B AEAD tag)\n";
    std::cout << "  -> Max Unfragmented Plaintext Budget: " << prof.max_unfragmented_payload << " bytes\n";
    std::cout << "  -> Configured SSL_CTX_set_max_send_fragment: " << prof.recommended_send_fragment << " bytes\n";

    // Standard Order JSON is ~250 bytes (e.g. {"symbol":"BTCUSDT","side":"BUY","type":"LIMIT",...})
    constexpr size_t STANDARD_ORDER_JSON_LEN = 256;
    assert(TlsRecordFramer::will_fit_single_packet(STANDARD_ORDER_JSON_LEN, prof.recommended_send_fragment));
    assert(TlsRecordFramer::calculate_packet_count(STANDARD_ORDER_JSON_LEN, prof.recommended_send_fragment) == 1);

    // Large Batch Order Frame (3,000 bytes)
    constexpr size_t BATCH_ORDER_FRAME_LEN = 3000;
    assert(!TlsRecordFramer::will_fit_single_packet(BATCH_ORDER_FRAME_LEN, prof.recommended_send_fragment));
    assert(TlsRecordFramer::calculate_packet_count(BATCH_ORDER_FRAME_LEN, prof.recommended_send_fragment) == 3);

    std::cout << "  -> Standard Order (256B): 1 Packet (Zero Nagle / Delayed-ACK Spills).\n";
    std::cout << "  -> Batch Frame (3000B): 3 Packets cleanly segmented at 1400B boundaries.\n";
}

void test_avx2_websocket_masking() {
    std::cout << "[CHECK] Running AVX2 SIMD WebSocket In-Place Frame Masking Harness...\n";
    constexpr size_t TEST_SIZE = 1024;
    std::vector<char> original_data(TEST_SIZE);
    for (size_t i = 0; i < TEST_SIZE; ++i) {
        original_data[i] = static_cast<char>('A' + (i % 26));
    }

    std::vector<char> data_scalar = original_data;
    std::vector<char> data_avx2 = original_data;
    const uint32_t mask_key = 0xA1B2C3D4;

    // Mask with scalar and AVX2
    WebSocketMaskingEngine::mask_inplace_scalar(data_scalar.data(), TEST_SIZE, mask_key);
    WebSocketMaskingEngine::mask_inplace_avx2(data_avx2.data(), TEST_SIZE, mask_key);

    // Verify bit-for-bit equivalence
    assert(std::memcmp(data_scalar.data(), data_avx2.data(), TEST_SIZE) == 0);

    // Verify unmasking involution (x ^ k ^ k == x)
    WebSocketMaskingEngine::mask_inplace_avx2(data_avx2.data(), TEST_SIZE, mask_key);
    assert(std::memcmp(data_avx2.data(), original_data.data(), TEST_SIZE) == 0);

    // Run throughput benchmark
    auto bench = WebSocketMaskingEngine::benchmark(1024, 100'000);
    std::cout << "  -> Scalar Masking Throughput: " << bench.scalar_throughput_gbps << " Gbps\n";
    std::cout << "  -> AVX2 SIMD Masking Throughput: " << bench.avx2_throughput_gbps << " Gbps\n";
    std::cout << "  -> AVX2 SIMD Speedup: " << bench.speedup << "x\n";
    assert(bench.speedup > 1.0);
}

void test_socket_tuning() {
    std::cout << "[CHECK] Running Low-Latency Socket Tuning & Keepalive Harness...\n";
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    assert(fd >= 0);

    auto res = FastSocketTuner::tune_hft_socket(fd);
    std::cout << "  -> TCP_NODELAY: " << (res.tcp_nodelay_set ? "ENABLED (Nagle Disabled)" : "FAILED") << "\n";
    std::cout << "  -> SO_KEEPALIVE: " << (res.keepalive_enabled ? "ENABLED" : "FAILED") << "\n";
    std::cout << "  -> TCP_KEEPIDLE: " << res.keepidle_seconds << "s\n";
    std::cout << "  -> TCP_KEEPINTVL: " << res.keepintvl_seconds << "s\n";
    std::cout << "  -> TCP_KEEPCNT: " << res.keepcnt_probes << " probes\n";
    std::cout << "  -> TCP_USER_TIMEOUT: " << res.user_timeout_ms << " ms (Dead socket aborted in 3s)\n";

    assert(res.tcp_nodelay_set);
    assert(res.keepalive_enabled);
    assert(res.keepidle_seconds == 5);
    assert(res.user_timeout_ms == 3000);

    close(fd);
}

void test_tcp_sysctl_audit() {
    std::cout << "[CHECK] Auditing Linux Kernel TCP Congestion Window & Sysctls...\n";
    auto rep = TcpCongestionAuditor::audit_sysctl();
    std::cout << "  -> net.ipv4.tcp_slow_start_after_idle: " << rep.tcp_slow_start_after_idle << "\n";
    std::cout << "  -> net.ipv4.tcp_keepalive_time: " << rep.tcp_keepalive_time << "s\n";
    std::cout << "  -> net.ipv4.tcp_keepalive_intvl: " << rep.tcp_keepalive_intvl << "s\n";
    std::cout << "  -> net.ipv4.tcp_keepalive_probes: " << rep.tcp_keepalive_probes << "\n";
    std::cout << "  -> HFT Low-Latency Compliant: " << (rep.is_hft_compliant ? "YES" : "NO") << "\n";
}

int main() {
    std::cout << "============================================================\n";
    std::cout << "TANGO WIRE-PROTOCOL, TLS FRAMING & SOCKET MECHANICS HARNESS \n";
    std::cout << "============================================================\n";

    test_tls_record_framing();
    test_avx2_websocket_masking();
    test_socket_tuning();
    test_tcp_sysctl_audit();

    std::cout << "============================================================\n";
    std::cout << "ALL WIRE-PROTOCOL & SOCKET MECHANICS TESTS PASSED\n";
    std::cout << "============================================================\n";
    return 0;
}
