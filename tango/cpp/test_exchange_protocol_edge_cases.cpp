#include <iostream>
#include <cassert>
#include <cstring>
#include <vector>
#include <zlib.h>
#include "fast_exchange_protocol_edge_cases.hpp"

using namespace tango::protocol_defense;

void test_ws_defragmentation_and_deflate() {
    std::cout << "[CHECK 1] Auditing WebSocket Frame Defragmentation & permessage-deflate...\n";

    WebSocketFrameDefragmenter defrag;

    // 1. Ingest fragmented message: Part 1 (FIN=0, opcode=TEXT 0x1)
    const char* part1 = "{\"e\":\"depthUpdate\",\"s\":\"BTCUSDT\",";
    auto r1 = defrag.ingest_frame(false, static_cast<uint8_t>(WsOpcode::TEXT),
                                  reinterpret_cast<const uint8_t*>(part1), std::strlen(part1));
    assert(!r1.is_complete);
    assert(r1.total_payload_bytes == std::strlen(part1));

    // Part 2 (Continuation, FIN=0, opcode=0x0)
    const char* part2 = "\"b\":[[\"65000.00\",\"1.25\"]],";
    auto r2 = defrag.ingest_frame(false, static_cast<uint8_t>(WsOpcode::CONTINUATION),
                                  reinterpret_cast<const uint8_t*>(part2), std::strlen(part2));
    assert(!r2.is_complete);

    // Part 3 (Final continuation, FIN=1, opcode=0x0)
    const char* part3 = "\"a\":[[\"65001.00\",\"2.50\"]]}";
    auto r3 = defrag.ingest_frame(true, static_cast<uint8_t>(WsOpcode::CONTINUATION),
                                  reinterpret_cast<const uint8_t*>(part3), std::strlen(part3));
    assert(r3.is_complete);
    assert(r3.final_opcode == WsOpcode::TEXT);

    std::string assembled(reinterpret_cast<const char*>(defrag.get_assembled_payload()), defrag.get_assembled_size());
    std::string expected = "{\"e\":\"depthUpdate\",\"s\":\"BTCUSDT\",\"b\":[[\"65000.00\",\"1.25\"]],\"a\":[[\"65001.00\",\"2.50\"]]}";
    assert(assembled == expected);
    std::cout << "  -> Defragmented 3 frames into " << assembled.size() << " bytes clean JSON payload.\n";

    // 2. permessage-deflate decompression (RFC 7692)
    // Compress test JSON using raw deflate (window -15) and strip 0x00 0x00 0xFF 0xFF trailer
    z_stream def_stream{};
    deflateInit2(&def_stream, Z_DEFAULT_COMPRESSION, Z_DEFLATED, -15, 8, Z_DEFAULT_STRATEGY);
    std::vector<uint8_t> compressed(1024);
    def_stream.avail_in = static_cast<uInt>(expected.size());
    def_stream.next_in = reinterpret_cast<Bytef*>(const_cast<char*>(expected.data()));
    def_stream.avail_out = static_cast<uInt>(compressed.size());
    def_stream.next_out = compressed.data();
    deflate(&def_stream, Z_SYNC_FLUSH);
    size_t comp_len = def_stream.total_out;
    deflateEnd(&def_stream);

    // Strip 4-byte 0x00 0x00 0xFF 0xFF trailer as senders do per RFC 7692 §7.2.2
    assert(comp_len > 4);
    assert(compressed[comp_len - 4] == 0x00);
    assert(compressed[comp_len - 3] == 0x00);
    assert(compressed[comp_len - 2] == 0xFF);
    assert(compressed[comp_len - 1] == 0xFF);
    size_t stripped_len = comp_len - 4;

    uint8_t decompressed_buf[2048]{};
    size_t out_written = 0;
    bool decomp_ok = PermessageDeflateDecompressor::decompress(
        compressed.data(), stripped_len, decompressed_buf, sizeof(decompressed_buf), &out_written
    );
    assert(decomp_ok);
    std::string decomp_str(reinterpret_cast<char*>(decompressed_buf), out_written);
    assert(decomp_str == expected);
    std::cout << "  -> RFC 7692 permessage-deflate decompressed " << stripped_len << "B -> " << out_written << "B without trailer corruption.\n";
}

void test_http2_goaway_and_connection_drain() {
    std::cout << "[CHECK 2] Auditing HTTP/2 GOAWAY & Connection Drain Handling...\n";

    // 1. Normal GOAWAY: Server graceful shutdown (last_stream_id = 100)
    // In-flight query on stream 104 (higher than last_stream_id) -> MUST be retried safely
    auto rep1 = Http2ConnectionDrainManager::process_goaway_or_close(100, 0, false, 104, true);
    assert(rep1.connection_state == HttpConnectionState::DRAINING);
    assert(rep1.should_open_fresh_tls_conn);
    assert(rep1.can_retry_idempotent_query);

    // 2. GOAWAY on processed stream (stream 90 <= 100): only retry if idempotent
    auto rep2 = Http2ConnectionDrainManager::process_goaway_or_close(100, 0, false, 90, false); // non-idempotent order
    assert(!rep2.can_retry_idempotent_query);

    // 3. Connection: close header received from ALB
    auto rep3 = Http2ConnectionDrainManager::process_goaway_or_close(0, 0, true, 5, true);
    assert(rep3.connection_state == HttpConnectionState::CLOSED);
    assert(rep3.should_open_fresh_tls_conn);
    assert(rep3.can_retry_idempotent_query);

    std::cout << "  -> HTTP/2 GOAWAY & Connection: close triggers transparent pre-warmed TLS pool rotation.\n";
}

void test_rate_limit_headers_and_proactive_throttling() {
    std::cout << "[CHECK 3] Auditing Rate-Limit Header Parsing & Proactive 80% Throttling...\n";

    // 1. Normal 200 OK with low weight (450 / 1200 = 37.5%)
    const char* h_normal = "HTTP/1.1 200 OK\r\nX-MBX-USED-WEIGHT-1M: 450\r\nX-MBX-ORDER-COUNT-10S: 25\r\n";
    auto r_norm = RateLimitHeaderParser::parse_and_evaluate(h_normal, 200);
    assert(!r_norm.is_throttled);
    assert(r_norm.used_weight_1m == 450);
    assert(r_norm.order_count_10s == 25);
    assert(r_norm.throttle_delay_ms == 0.0);

    // 2. High weight on 200 OK (1020 / 1200 = 85.0% >= 80% threshold)
    const char* h_high = "HTTP/1.1 200 OK\r\nX-MBX-USED-WEIGHT-1M: 1020\r\nX-MBX-ORDER-COUNT-10S: 50\r\n";
    auto r_high = RateLimitHeaderParser::parse_and_evaluate(h_high, 200);
    assert(r_high.is_throttled);
    assert(r_high.weight_utilization_pct == 85.0);
    assert(r_high.throttle_delay_ms > 200.0); // Dynamic backoff engaged
    std::cout << "  -> Usage at 85.0% dynamically throttled with " << r_high.throttle_delay_ms << "ms outbound delay.\n";

    // 3. HTTP 429 Too Many Requests with Retry-After: 30
    const char* h_429 = "HTTP/1.1 429 Too Many Requests\r\nRetry-After: 30\r\nX-MBX-USED-WEIGHT-1M: 1205\r\n";
    auto r_429 = RateLimitHeaderParser::parse_and_evaluate(h_429, 429);
    assert(r_429.is_throttled);
    assert(r_429.retry_after_seconds == 30);
    assert(r_429.throttle_delay_ms == 30000.0);
    std::cout << "  -> HTTP 429 correctly enforced hard backoff for 30s.\n";
}

void test_numeric_precision_and_trailing_zeros() {
    std::cout << "[CHECK 4] Auditing Numeric Precision & Trailing-Zero Normalization...\n";

    char buf[64]{};

    // 1. Strip trailing zeros: 0.00120000 -> "0.0012"
    bool ok1 = NumericPrecisionFormatter::format_aligned_decimal(0.00120000, 0.0001, buf, sizeof(buf));
    assert(ok1);
    assert(std::strcmp(buf, "0.0012") == 0);

    // 2. Tiny satoshi decimal: 0.00001000 -> "0.00001"
    bool ok2 = NumericPrecisionFormatter::format_aligned_decimal(0.00001000, 0.00001, buf, sizeof(buf));
    assert(ok2);
    assert(std::strcmp(buf, "0.00001") == 0);

    // 3. Exact modular tick alignment: 65000.27 with tick_size 0.50 -> 65000.5
    bool ok3 = NumericPrecisionFormatter::format_aligned_decimal(65000.27, 0.50, buf, sizeof(buf));
    assert(ok3);
    assert(std::strcmp(buf, "65000.5") == 0);

    // 4. Integer amount: 100.0000 with step_size 1.0 -> "100"
    bool ok4 = NumericPrecisionFormatter::format_aligned_decimal(100.0000, 1.0, buf, sizeof(buf));
    assert(ok4);
    assert(std::strcmp(buf, "100") == 0);

    // 5. Tick step alignment verification
    static_assert(NumericPrecisionFormatter::verify_tick_step_alignment(6500050, 50)); // $65000.50 on 0.50 step
    static_assert(!NumericPrecisionFormatter::verify_tick_step_alignment(6500027, 50)); // $65000.27 fails alignment!

    std::cout << "  -> Decimal precision formatted cleanly without scientific notation or trailing zeros.\n";
}

void test_order_rejection_code_classification() {
    std::cout << "[CHECK 5] Auditing Server-Side Order Rejection Code Classification...\n";

    // 1. FATAL / ACCOUNT FREEZE (-2015, -1022)
    auto rep_fatal = ExchangeOrderRejectClassifier::classify(-2015, "Invalid API-key, IP, or permissions for action");
    assert(rep_fatal.classification == OrderRejectClassification::ACTION_FATAL_ACCOUNT_FREEZE);
    assert(rep_fatal.should_trip_hard_kill);
    assert(!rep_fatal.should_query_order_by_client_id);

    // 2. LOGIC / MICROSTRUCTURE REJECT (-5022 Post-Only, -2019 Margin Insufficient)
    auto rep_logic = ExchangeOrderRejectClassifier::classify(-5022, "Post Only order would immediately match and take liquidity");
    assert(rep_logic.classification == OrderRejectClassification::ACTION_LOGIC_MICROSTRUCTURE_REJECT);
    assert(!rep_logic.should_trip_hard_kill);
    assert(rep_logic.should_update_local_inventory_only);

    // 3. TRANSIENT / RETRYABLE (-1001 Disconnected, 503 Service Unavailable)
    auto rep_trans = ExchangeOrderRejectClassifier::classify(-1001, "Internal error; unable to process your request. Please try again.");
    assert(rep_trans.classification == OrderRejectClassification::ACTION_TRANSIENT_RETRYABLE);
    assert(!rep_trans.should_trip_hard_kill);
    assert(rep_trans.should_query_order_by_client_id);

    std::cout << "  -> Error code triage strictly maps to 3 deterministic OMS actions.\n";
}

int main() noexcept {
    std::cout << "============================================================\n";
    std::cout << "TANGO EXCHANGE PROTOCOL, HTTP/2 & WS EDGE-CASE DEFENSE TEST \n";
    std::cout << "============================================================\n";

    test_ws_defragmentation_and_deflate();
    test_http2_goaway_and_connection_drain();
    test_rate_limit_headers_and_proactive_throttling();
    test_numeric_precision_and_trailing_zeros();
    test_order_rejection_code_classification();

    std::cout << "============================================================\n";
    std::cout << "ALL EXCHANGE PROTOCOL, HTTP/2 & WS EDGE-CASE CHECKS PASSED  \n";
    std::cout << "============================================================\n";
    return 0;
}
