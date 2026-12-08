#pragma once

/**
 * ============================================================================
 * TANGO HFT NATIVE ACCELERATION ENGINE - PACKAGE 31
 * EXCHANGE PROTOCOL, HTTP/2 & WEBSOCKET EDGE-CASE DEFENSE ENGINE
 * Ultra-Low Latency C++23 Header (Tier-1 Connectivity & OMS Mechanics).
 *
 * FEATURING:
 * 1. WebSocket Frame Defragmentation & permessage-deflate (RFC 6455 & RFC 7692):
 *    - Reassembles multi-frame fragmented messages (FIN=0 continuation frames).
 *    - RFC 7692 permessage-deflate raw inflate (-15 window, 0x00 0x00 0xFF 0xFF trailer).
 * 2. HTTP/2 GOAWAY & Connection Drain Handling:
 *    - Detects HTTP/2 GOAWAY (last_stream_id) and Connection: close headers.
 *    - Proactively opens pre-warmed TLS connections and retries idempotent queries.
 * 3. Rate-Limit Header Parser & Proactive 80% Throttling:
 *    - Parses X-MBX-USED-WEIGHT-1M, X-MBX-ORDER-COUNT-10S, and Retry-After on 200 OK.
 *    - Automatically calculates backoff delay when usage crosses 80% threshold.
 * 4. Numeric Precision & Trailing-Zero Normalization:
 *    - Enforces modular tickSize and stepSize alignment (ticks % step == 0).
 *    - Strips invalid trailing zeros without scientific notation (0.00120000 -> 0.0012).
 * 5. Server-Side Order Rejection Code Classification:
 *    - Triages errors into TRANSIENT_RETRYABLE, LOGIC_MICROSTRUCTURE, FATAL_ACCOUNT_FREEZE.
 * ============================================================================
 */

#include <cstdint>
#include <cstddef>
#include <cstring>
#include <string>
#include <string_view>
#include <vector>
#include <array>
#include <cmath>
#include <algorithm>
#include <expected>
#include <zlib.h>

namespace tango::protocol_defense {

// ============================================================================
// 1. WEBSOCKET FRAME DEFRAGMENTATION & permessage-deflate (RFC 6455 & RFC 7692)
// ============================================================================

enum class WsOpcode : uint8_t {
    CONTINUATION = 0x0,
    TEXT = 0x1,
    BINARY = 0x2,
    CLOSE = 0x8,
    PING = 0x9,
    PONG = 0xA
};

struct DefragmentationResult {
    bool is_complete{false};
    WsOpcode final_opcode{WsOpcode::TEXT};
    size_t total_payload_bytes{0};
    bool has_deflate_compression{false};
};

class WebSocketFrameDefragmenter {
private:
    std::vector<uint8_t> buffer_;
    WsOpcode initial_opcode_{WsOpcode::TEXT};
    bool in_fragmented_stream_{false};
    bool is_deflated_{false};

public:
    WebSocketFrameDefragmenter() {
        buffer_.reserve(65536); // Pre-allocate 64KB to prevent reallocations
    }

    void reset() noexcept {
        buffer_.clear();
        in_fragmented_stream_ = false;
        is_deflated_ = false;
    }

    // Ingests a WebSocket frame according to RFC 6455 §5.4
    DefragmentationResult ingest_frame(
        bool fin,
        uint8_t opcode_raw,
        const uint8_t* payload,
        size_t payload_len,
        bool rsv1_deflate = false
    ) {
        DefragmentationResult res{};
        auto opcode = static_cast<WsOpcode>(opcode_raw);

        // Control frames (Ping, Pong, Close) must not be fragmented (RFC 6455 §5.5)
        if (opcode_raw >= 0x8) {
            res.is_complete = true;
            res.final_opcode = opcode;
            res.total_payload_bytes = payload_len;
            return res;
        }

        if (!in_fragmented_stream_) {
            // First frame in message
            initial_opcode_ = opcode;
            is_deflated_ = rsv1_deflate;
            buffer_.clear();
            buffer_.insert(buffer_.end(), payload, payload + payload_len);

            if (fin) {
                // Single unfragmented frame
                res.is_complete = true;
                res.final_opcode = initial_opcode_;
                res.total_payload_bytes = buffer_.size();
                res.has_deflate_compression = is_deflated_;
                return res;
            } else {
                // Start of fragmented stream
                in_fragmented_stream_ = true;
                res.is_complete = false;
                res.final_opcode = initial_opcode_;
                res.total_payload_bytes = buffer_.size();
                res.has_deflate_compression = is_deflated_;
                return res;
            }
        } else {
            // Continuation frame (opcode must be CONTINUATION 0x0)
            buffer_.insert(buffer_.end(), payload, payload + payload_len);

            if (fin) {
                // Final frame in fragmented stream
                in_fragmented_stream_ = false;
                res.is_complete = true;
                res.final_opcode = initial_opcode_;
                res.total_payload_bytes = buffer_.size();
                res.has_deflate_compression = is_deflated_;
                return res;
            } else {
                res.is_complete = false;
                res.final_opcode = initial_opcode_;
                res.total_payload_bytes = buffer_.size();
                res.has_deflate_compression = is_deflated_;
                return res;
            }
        }
    }

    [[nodiscard]] const uint8_t* get_assembled_payload() const noexcept {
        return buffer_.data();
    }

    [[nodiscard]] size_t get_assembled_size() const noexcept {
        return buffer_.size();
    }
};

class PermessageDeflateDecompressor {
public:
    // RFC 7692: WebSocket permessage-deflate decompressor
    // Appends required 0x00 0x00 0xFF 0xFF sync marker and inflates raw deflate stream (-15 window)
    static bool decompress(
        const uint8_t* compressed_data,
        size_t compressed_len,
        uint8_t* out_decompressed,
        size_t max_out_len,
        size_t* out_written
    ) noexcept {
        if (!compressed_data || compressed_len == 0 || !out_decompressed || max_out_len == 0) {
            return false;
        }

        // RFC 7692 §7.2.2: Senders strip 0x00 0x00 0xFF 0xFF trailer. We re-append it.
        std::vector<uint8_t> input_with_trailer;
        input_with_trailer.reserve(compressed_len + 4);
        input_with_trailer.insert(input_with_trailer.end(), compressed_data, compressed_data + compressed_len);
        input_with_trailer.push_back(0x00);
        input_with_trailer.push_back(0x00);
        input_with_trailer.push_back(0xFF);
        input_with_trailer.push_back(0xFF);

        z_stream stream{};
        stream.zalloc = Z_NULL;
        stream.zfree = Z_NULL;
        stream.opaque = Z_NULL;
        stream.avail_in = static_cast<uInt>(input_with_trailer.size());
        stream.next_in = input_with_trailer.data();
        stream.avail_out = static_cast<uInt>(max_out_len);
        stream.next_out = out_decompressed;

        // Raw deflate without zlib/gzip headers requires negative windowBits (-15)
        if (inflateInit2(&stream, -15) != Z_OK) {
            return false;
        }

        int ret = inflate(&stream, Z_SYNC_FLUSH);
        if (ret != Z_OK && ret != Z_STREAM_END) {
            inflateEnd(&stream);
            return false;
        }

        if (out_written) {
            *out_written = stream.total_out;
        }

        inflateEnd(&stream);
        return true;
    }
};


// ============================================================================
// 2. HTTP/2 GOAWAY & CONNECTION DRAIN HANDLING
// ============================================================================

enum class HttpConnectionState : uint8_t {
    ACTIVE = 0,
    DRAINING = 1,
    CLOSED = 2
};

struct Http2GoAwayReport {
    HttpConnectionState connection_state;
    uint32_t last_stream_id;
    uint32_t error_code;
    bool should_open_fresh_tls_conn;
    bool can_retry_idempotent_query;
    char diagnostic_summary[256];
};

class Http2ConnectionDrainManager {
public:
    static Http2GoAwayReport process_goaway_or_close(
        uint32_t last_stream_id,
        uint32_t error_code,
        bool is_connection_close_header,
        uint32_t current_query_stream_id,
        bool is_idempotent_query // e.g. GET /order, GET /openOrders, DELETE /order
    ) noexcept {
        Http2GoAwayReport report{};
        report.last_stream_id = last_stream_id;
        report.error_code = error_code;
        report.connection_state = HttpConnectionState::DRAINING;
        report.should_open_fresh_tls_conn = true;

        if (is_connection_close_header) {
            report.connection_state = HttpConnectionState::CLOSED;
            report.can_retry_idempotent_query = is_idempotent_query;
            static_cast<void>(std::snprintf(report.diagnostic_summary, sizeof(report.diagnostic_summary),
                          "DRAIN: Received Connection: close header; rotating to standby TLS pool."));
            return report;
        }

        // RFC 7540 §6.8: GOAWAY frame
        // Streams with ID <= last_stream_id were processed by the server.
        // Streams with ID > last_stream_id were NOT processed and can be retried safely.
        if (current_query_stream_id > last_stream_id) {
            report.can_retry_idempotent_query = true;
            static_cast<void>(std::snprintf(report.diagnostic_summary, sizeof(report.diagnostic_summary),
                          "GOAWAY: Stream %u > last_stream %u. Safe transparent retry on fresh connection.",
                          current_query_stream_id, last_stream_id));
        } else {
            // Already processed or in doubt: retry only if strictly idempotent
            report.can_retry_idempotent_query = is_idempotent_query;
            static_cast<void>(std::snprintf(report.diagnostic_summary, sizeof(report.diagnostic_summary),
                          "GOAWAY: Stream %u <= last_stream %u. Retry allowed only if idempotent (%d).",
                          current_query_stream_id, last_stream_id, is_idempotent_query ? 1 : 0));
        }

        return report;
    }
};


// ============================================================================
// 3. RATE-LIMIT HEADER PARSER & PROACTIVE 80% THROTTLING
// ============================================================================

struct RateLimitAuditResult {
    uint32_t used_weight_1m{0};
    uint32_t limit_weight_1m{1200};
    double weight_utilization_pct{0.0};
    uint32_t order_count_10s{0};
    uint32_t limit_order_10s{100};
    double order_10s_utilization_pct{0.0};
    uint32_t retry_after_seconds{0};
    bool is_throttled{false};
    double throttle_delay_ms{0.0};
    char diagnostic_summary[256];
};

class RateLimitHeaderParser {
public:
    static RateLimitAuditResult parse_and_evaluate(
        const char* headers_text,
        int http_status_code,
        uint32_t custom_limit_weight = 1200,
        uint32_t custom_limit_orders_10s = 100
    ) noexcept {
        RateLimitAuditResult res{};
        res.limit_weight_1m = custom_limit_weight;
        res.limit_order_10s = custom_limit_orders_10s;

        if (!headers_text) return res;

        std::string_view text(headers_text);
        
        // Parse X-MBX-USED-WEIGHT-1M
        auto pos = text.find("X-MBX-USED-WEIGHT-1M:");
        if (pos == std::string_view::npos) pos = text.find("x-mbx-used-weight-1m:");
        if (pos != std::string_view::npos) {
            pos += 21;
            while (pos < text.size() && (text[pos] == ' ' || text[pos] == '\t')) pos++;
            uint32_t val = 0;
            while (pos < text.size() && text[pos] >= '0' && text[pos] <= '9') {
                val = val * 10 + (text[pos] - '0');
                pos++;
            }
            res.used_weight_1m = val;
        }

        // Parse X-MBX-ORDER-COUNT-10S
        pos = text.find("X-MBX-ORDER-COUNT-10S:");
        if (pos == std::string_view::npos) pos = text.find("x-mbx-order-count-10s:");
        if (pos != std::string_view::npos) {
            pos += 22;
            while (pos < text.size() && (text[pos] == ' ' || text[pos] == '\t')) pos++;
            uint32_t val = 0;
            while (pos < text.size() && text[pos] >= '0' && text[pos] <= '9') {
                val = val * 10 + (text[pos] - '0');
                pos++;
            }
            res.order_count_10s = val;
        }

        // Parse Retry-After
        pos = text.find("Retry-After:");
        if (pos == std::string_view::npos) pos = text.find("retry-after:");
        if (pos != std::string_view::npos) {
            pos += 12;
            while (pos < text.size() && (text[pos] == ' ' || text[pos] == '\t')) pos++;
            uint32_t val = 0;
            while (pos < text.size() && text[pos] >= '0' && text[pos] <= '9') {
                val = val * 10 + (text[pos] - '0');
                pos++;
            }
            res.retry_after_seconds = val;
        }

        // Calculate utilization percentages
        res.weight_utilization_pct = (static_cast<double>(res.used_weight_1m) / res.limit_weight_1m) * 100.0;
        res.order_10s_utilization_pct = (static_cast<double>(res.order_count_10s) / res.limit_order_10s) * 100.0;

        double max_utilization = std::max(res.weight_utilization_pct, res.order_10s_utilization_pct);

        if (http_status_code == 429 || http_status_code == 418 || res.retry_after_seconds > 0) {
            res.is_throttled = true;
            res.throttle_delay_ms = std::max(1000.0, static_cast<double>(res.retry_after_seconds) * 1000.0);
            static_cast<void>(std::snprintf(res.diagnostic_summary, sizeof(res.diagnostic_summary),
                          "HARD THROTTLE: HTTP %d (Retry-After=%us, Weight=%u/%u)",
                          http_status_code, res.retry_after_seconds, res.used_weight_1m, res.limit_weight_1m));
        } else if (max_utilization >= 80.0) {
            // Proactive dynamic throttle: scale delay as usage rises from 80% to 100%
            res.is_throttled = true;
            double excess_ratio = (max_utilization - 80.0) / 20.0; // 0.0 to 1.0
            res.throttle_delay_ms = 50.0 + (excess_ratio * 950.0); // 50ms to 1000ms backoff
            static_cast<void>(std::snprintf(res.diagnostic_summary, sizeof(res.diagnostic_summary),
                          "PROACTIVE THROTTLE: Usage=%.1f%% >= 80%%. Adding %.1fms outbound spacing.",
                          max_utilization, res.throttle_delay_ms));
        } else {
            res.is_throttled = false;
            res.throttle_delay_ms = 0.0;
            static_cast<void>(std::snprintf(res.diagnostic_summary, sizeof(res.diagnostic_summary),
                          "OK: Usage=%.1f%% (<80%% threshold). Normal wire dispatch.", max_utilization));
        }

        return res;
    }
};


// ============================================================================
// 4. NUMERIC PRECISION & TRAILING-ZERO NORMALIZATION
// ============================================================================

class NumericPrecisionFormatter {
public:
    // Modular tick/step alignment and trailing-zero stripping
    // Formats into out_buf without scientific notation (e.g. 0.00120000 -> 0.0012)
    static bool format_aligned_decimal(
        double value,
        double step_size,
        char* out_buf,
        size_t max_buf_len
    ) noexcept {
        if (!out_buf || max_buf_len < 32 || !std::isfinite(value) || !std::isfinite(step_size) || step_size <= 0.0) {
            return false;
        }

        // Modular step alignment: aligned = round(value / step_size) * step_size
        double steps = std::round(value / step_size);
        double aligned_value = steps * step_size;

        // Calculate precision (decimal places) of step_size
        int precision = 0;
        double s = step_size;
        while (s < 0.9999999 && precision < 10) {
            s *= 10.0;
            precision++;
        }

        // Format with fixed precision (avoids %g scientific notation like 1.2e-4)
        int written = std::snprintf(out_buf, max_buf_len, "%.*f", precision, aligned_value);
        if (written <= 0 || static_cast<size_t>(written) >= max_buf_len) {
            return false;
        }

        // Strip invalid trailing zeros after decimal point
        char* dot = std::strchr(out_buf, '.');
        if (dot) {
            char* p = out_buf + written - 1;
            while (p > dot && *p == '0') {
                *p-- = '\0';
            }
            // If ended on dot, strip dot as well
            if (p == dot) {
                *p = '\0';
            }
        }

        return true;
    }

    // Integer tick alignment verification: returns true if price_ticks is an exact multiple of tick_step
    [[nodiscard]] static constexpr bool verify_tick_step_alignment(
        int64_t price_ticks,
        int64_t tick_step
    ) noexcept {
        if (tick_step <= 0) return false;
        return (price_ticks % tick_step) == 0;
    }
};


// ============================================================================
// 5. SERVER-SIDE ORDER REJECTION CODE CLASSIFICATION (3 ACTIONS)
// ============================================================================

enum class OrderRejectClassification : uint8_t {
    UNKNOWN = 0,
    ACTION_TRANSIENT_RETRYABLE = 1,
    ACTION_LOGIC_MICROSTRUCTURE_REJECT = 2,
    ACTION_FATAL_ACCOUNT_FREEZE = 3
};

struct OrderRejectAuditReport {
    int32_t raw_error_code;
    OrderRejectClassification classification;
    bool should_trip_hard_kill;
    bool should_query_order_by_client_id;
    bool should_update_local_inventory_only;
    char action_name[32];
    char diagnostic_summary[256];
};

class ExchangeOrderRejectClassifier {
public:
    static OrderRejectAuditReport classify(int32_t error_code, const char* error_msg = nullptr) noexcept {
        OrderRejectAuditReport rep{};
        rep.raw_error_code = error_code;

        // 1. FATAL / ACCOUNT FREEZE
        // Invalid API keys, bad signature, IP whitelisting rejection, liquidation order
        if (error_code == -2015 || // Invalid API-key, IP, or permissions
            error_code == -1022 || // Signature for this request is not valid
            error_code == -2014 || // Bad API key format
            error_code == -1002 || // Unauthorized
            error_code == -2021)   // Order would immediately trigger liquidation
        {
            rep.classification = OrderRejectClassification::ACTION_FATAL_ACCOUNT_FREEZE;
            rep.should_trip_hard_kill = true;
            rep.should_query_order_by_client_id = false;
            rep.should_update_local_inventory_only = false;
            static_cast<void>(std::snprintf(rep.action_name, sizeof(rep.action_name), "FATAL_ACCOUNT_FREEZE"));
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "CRITICAL: Exchange security error %d (%s). Tripped HARD_KILL immediately.",
                          error_code, error_msg ? error_msg : "Account/Security Freeze"));
            return rep;
        }

        // 2. LOGIC / MICROSTRUCTURE REJECT
        // Post-Only would execute (liquidity taker), margin/balance insufficient, price filter breach
        if (error_code == -5022 || // Post Only order would immediately match and take liquidity
            error_code == -2010 || // Account has insufficient balance for requested action
            error_code == -2019 || // Margin is insufficient
            error_code == -1111 || // Precision is over the maximum defined for this asset
            error_code == -1013 || // Filter failure: MIN_NOTIONAL / PRICE_FILTER / LOT_SIZE
            error_code == -2011)   // Unknown order sent (cancel rejected)
        {
            rep.classification = OrderRejectClassification::ACTION_LOGIC_MICROSTRUCTURE_REJECT;
            rep.should_trip_hard_kill = false;
            rep.should_query_order_by_client_id = false;
            rep.should_update_local_inventory_only = true;
            static_cast<void>(std::snprintf(rep.action_name, sizeof(rep.action_name), "LOGIC_MICROSTRUCTURE_REJECT"));
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "REJECT: Microstructure reject %d (%s). Updating local inventory, no blind retry.",
                          error_code, error_msg ? error_msg : "Logic Filter Rejection"));
            return rep;
        }

        // 3. TRANSIENT / RETRYABLE
        // Disconnected, rate-limited, timeout, internal server error
        if (error_code == -1001 || // Internal error; unable to process your request. Please try again.
            error_code == -1003 || // Too many requests; rate limit reached.
            error_code == -1007 || // Timeout waiting for response from backend server.
            error_code == -1021 || // Timestamp for this request is outside of the recvWindow.
            error_code == 500   || // Internal Server Error
            error_code == 502   || // Bad Gateway
            error_code == 503   || // Service Unavailable
            error_code == 504)     // Gateway Timeout
        {
            rep.classification = OrderRejectClassification::ACTION_TRANSIENT_RETRYABLE;
            rep.should_trip_hard_kill = false;
            rep.should_query_order_by_client_id = true;
            rep.should_update_local_inventory_only = false;
            static_cast<void>(std::snprintf(rep.action_name, sizeof(rep.action_name), "TRANSIENT_RETRYABLE"));
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "TRANSIENT: Network/Server glitch %d (%s). Backing off, querying status by clientOrderId.",
                          error_code, error_msg ? error_msg : "Temporary Gateway Disconnect"));
            return rep;
        }

        // Default: Unknown error
        rep.classification = OrderRejectClassification::UNKNOWN;
        rep.should_trip_hard_kill = false;
        rep.should_query_order_by_client_id = true;
        rep.should_update_local_inventory_only = false;
        static_cast<void>(std::snprintf(rep.action_name, sizeof(rep.action_name), "UNKNOWN_FALLBACK"));
        static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                      "UNKNOWN: Unclassified code %d (%s). Querying order by clientOrderId.",
                      error_code, error_msg ? error_msg : "Unrecognized Code"));
        return rep;
    }
};

} // namespace tango::protocol_defense
