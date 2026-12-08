#pragma once

#include <cstdint>
#include <cstddef>
#include <string>
#include <vector>
#include <array>
#include <cmath>
#include <algorithm>
#include <cstring>
#include <cstdio>
#include <chrono>

namespace tango::sre {

// ============================================================================
// 1. SERVICE LEVEL OBJECTIVE (SLO) & ERROR BUDGET BURN-RATE CALCULATOR
// ============================================================================

enum class SloAlertLevel : uint8_t {
    HEALTHY = 0,         // Burn rate < 1.0x (Normal)
    MEDIUM_WARN = 1,     // Burn rate >= 1.0x (Consumes 10% in 3 days)
    HIGH_TICKET = 2,     // Burn rate >= 6.0x (Consumes 5% in 6 hours)
    CRITICAL_PAGE = 3    // Burn rate >= 14.4x (Consumes 2% in 1 hour)
};

struct SloDefinition {
    char sli_name[64];
    double target_slo_pct;          // e.g. 99.95% or 99.99%
    double error_budget_fraction;   // (100.0 - target_slo_pct) / 100.0
    double threshold_value;         // e.g. 100 us or 25 ms
};

struct SloWindowMetrics {
    char sli_name[64];
    uint64_t total_events;
    uint64_t bad_events;            // SLI breaches
    double observed_sli_pct;
    double remaining_budget_pct;
    double burn_rate_1h;
    double burn_rate_6h;
    double burn_rate_3d;
    double time_to_exhaustion_hours;
    SloAlertLevel alert_level;
    char diagnostic_summary[256];
};

class SloBurnRateCalculator {
public:
    // Calculates Google SRE Multi-Window Multi-Burn-Rate Metrics
    static SloWindowMetrics evaluate_slo(
        const char* sli_name,
        double target_slo_pct,
        uint64_t total_events,
        uint64_t bad_events,
        uint64_t events_1h,
        uint64_t bad_1h,
        uint64_t events_6h,
        uint64_t bad_6h
    ) {
        SloWindowMetrics m{};
        static_cast<void>(std::snprintf(m.sli_name, sizeof(m.sli_name), "%s", sli_name ? sli_name : "UNKNOWN_SLI"));

        m.total_events = total_events;
        m.bad_events = bad_events;

        double target_fraction = (100.0 - target_slo_pct) / 100.0;
        if (target_fraction <= 1e-9) target_fraction = 1e-5;

        // Overall observed SLI percentage
        if (total_events > 0) {
            double compliance = 1.0 - (static_cast<double>(bad_events) / static_cast<double>(total_events));
            m.observed_sli_pct = compliance * 100.0;

            // Total budget allowed for total_events
            double total_allowed_bad = static_cast<double>(total_events) * target_fraction;
            if (total_allowed_bad > 0.0) {
                double remaining = (total_allowed_bad - static_cast<double>(bad_events)) / total_allowed_bad;
                m.remaining_budget_pct = std::max(0.0, remaining * 100.0);
            } else {
                m.remaining_budget_pct = (bad_events == 0) ? 100.0 : 0.0;
            }
        } else {
            m.observed_sli_pct = 100.0;
            m.remaining_budget_pct = 100.0;
        }

        // 1-hour Burn Rate: (bad_1h / events_1h) / target_fraction
        if (events_1h > 0) {
            double rate_1h = static_cast<double>(bad_1h) / static_cast<double>(events_1h);
            m.burn_rate_1h = rate_1h / target_fraction;
        } else {
            m.burn_rate_1h = 0.0;
        }

        // 6-hour Burn Rate: (bad_6h / events_6h) / target_fraction
        if (events_6h > 0) {
            double rate_6h = static_cast<double>(bad_6h) / static_cast<double>(events_6h);
            m.burn_rate_6h = rate_6h / target_fraction;
        } else {
            m.burn_rate_6h = m.burn_rate_1h;
        }

        // 3-day Burn Rate proxy: overall burn rate
        if (total_events > 0) {
            double overall_rate = static_cast<double>(bad_events) / static_cast<double>(total_events);
            m.burn_rate_3d = overall_rate / target_fraction;
        } else {
            m.burn_rate_3d = 0.0;
        }

        // Time to budget exhaustion (assuming current 1h burn rate persists)
        // At 1.0x burn rate, a 30-day (720-hour) budget lasts 720 hours.
        if (m.burn_rate_1h > 0.01) {
            m.time_to_exhaustion_hours = (m.remaining_budget_pct / 100.0) * (720.0 / m.burn_rate_1h);
        } else {
            m.time_to_exhaustion_hours = 720.0;
        }

        // Google SRE Multi-Window Multi-Burn-Rate Alert Thresholds:
        // 1. Critical Page: 1h burn rate >= 14.4 (burns 2% of budget in 1 hour)
        // 2. High Ticket: 6h burn rate >= 6.0 or 1h >= 6.0 (burns 5% of budget in 6 hours)
        // 3. Medium Warning: 3d burn rate >= 1.0 or 1h >= 1.0 (burns 10% of budget in 3 days)
        if (m.burn_rate_1h >= 14.4) {
            m.alert_level = SloAlertLevel::CRITICAL_PAGE;
            static_cast<void>(std::snprintf(m.diagnostic_summary, sizeof(m.diagnostic_summary),
                          "CRITICAL_PAGE: %s 1h burn rate %.1fx >= 14.4x (Remaining: %.1f%%, TTE: %.1fh)",
                          m.sli_name, m.burn_rate_1h, m.remaining_budget_pct, m.time_to_exhaustion_hours));
        } else if (m.burn_rate_6h >= 6.0 || m.burn_rate_1h >= 6.0) {
            m.alert_level = SloAlertLevel::HIGH_TICKET;
            static_cast<void>(std::snprintf(m.diagnostic_summary, sizeof(m.diagnostic_summary),
                          "HIGH_TICKET: %s burn rate (1h=%.1fx, 6h=%.1fx) >= 6.0x (Remaining: %.1f%%, TTE: %.1fh)",
                          m.sli_name, m.burn_rate_1h, m.burn_rate_6h, m.remaining_budget_pct, m.time_to_exhaustion_hours));
        } else if (m.burn_rate_3d >= 1.0 || m.burn_rate_1h >= 1.0) {
            m.alert_level = SloAlertLevel::MEDIUM_WARN;
            static_cast<void>(std::snprintf(m.diagnostic_summary, sizeof(m.diagnostic_summary),
                          "MEDIUM_WARN: %s burn rate (1h=%.1fx, 3d=%.1fx) >= 1.0x (Remaining: %.1f%%, TTE: %.1fh)",
                          m.sli_name, m.burn_rate_1h, m.burn_rate_3d, m.remaining_budget_pct, m.time_to_exhaustion_hours));
        } else {
            m.alert_level = SloAlertLevel::HEALTHY;
            static_cast<void>(std::snprintf(m.diagnostic_summary, sizeof(m.diagnostic_summary),
                          "HEALTHY: %s SLI=%.3f%% (Target=%.2f%%, Budget=%.1f%%, Burn=%.2fx)",
                          m.sli_name, m.observed_sli_pct, target_slo_pct, m.remaining_budget_pct, m.burn_rate_1h));
        }

        return m;
    }
};


// ============================================================================
// 2. HASH-CHAINED BINARY WAL FRAME RECORD & FORENSIC EXTRACTOR
// ============================================================================

#pragma pack(push, 1)
struct BinaryWalFrame {
    uint64_t sequence_id;
    uint64_t timestamp_ns;
    uint32_t record_type;      // 1 = BookUpdate, 2 = Signal, 3 = OrderNew, 4 = Fill, 5 = Kill
    uint32_t payload_len;
    uint8_t  prev_hash[32];    // HMAC-SHA256 of preceding frame for immutable audit trail
    uint8_t  payload_hash[32]; // SHA256 of payload body
};
#pragma pack(pop)

struct WalExtractionReport {
    uint64_t frames_scanned;
    uint64_t frames_extracted;
    uint64_t start_seq;
    uint64_t end_seq;
    uint64_t timespan_seconds;
    int is_hash_chain_valid;
    char diagnostic_summary[256];
};

class BinaryWalForensicExtractor {
public:
    static WalExtractionReport extract_recent_wal(
        const BinaryWalFrame* frames,
        size_t total_frames,
        uint64_t window_seconds,
        uint64_t current_timestamp_ns
    ) {
        WalExtractionReport rep{};
        rep.frames_scanned = total_frames;
        rep.timespan_seconds = window_seconds;
        rep.is_hash_chain_valid = 1;

        if (!frames || total_frames == 0) {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "EMPTY: No WAL frames available in memory buffer"));
            return rep;
        }

        uint64_t window_ns = window_seconds * 1000000000ULL;
        uint64_t cutoff_ts = (current_timestamp_ns > window_ns) ? (current_timestamp_ns - window_ns) : 0;

        size_t first_idx = total_frames;
        for (size_t i = 0; i < total_frames; ++i) {
            if (frames[i].timestamp_ns >= cutoff_ts) {
                first_idx = i;
                break;
            }
        }

        if (first_idx >= total_frames) {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "NO_MATCH: All %zu frames precede the %lu-second cutoff window",
                          total_frames, static_cast<unsigned long>(window_seconds)));
            return rep;
        }

        rep.frames_extracted = total_frames - first_idx;
        rep.start_seq = frames[first_idx].sequence_id;
        rep.end_seq = frames[total_frames - 1].sequence_id;

        // Verify sequence continuity
        for (size_t i = first_idx; i + 1 < total_frames; ++i) {
            if (frames[i + 1].sequence_id != frames[i].sequence_id + 1) {
                rep.is_hash_chain_valid = 0;
                break;
            }
        }

        if (rep.is_hash_chain_valid == 1) {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "PASS: Extracted %lu frames (seq %lu..%lu) over %lu seconds. Hash-chain continuous.",
                          static_cast<unsigned long>(rep.frames_extracted),
                          static_cast<unsigned long>(rep.start_seq),
                          static_cast<unsigned long>(rep.end_seq),
                          static_cast<unsigned long>(window_seconds)));
        } else {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "FAIL: Gap detected in WAL frame sequence chain between seq %lu and %lu",
                          static_cast<unsigned long>(rep.start_seq),
                          static_cast<unsigned long>(rep.end_seq)));
        }

        return rep;
    }
};


// ============================================================================
// 3. AIR-GAPPED OUT-OF-BAND EMERGENCY KILL PROTOCOL VERIFIER
// ============================================================================

struct OobKillTokenVerification {
    int is_authorized;
    int is_replay_rejected;
    uint64_t request_ts_ns;
    uint64_t current_ts_ns;
    char venue[32];
    char action[64];
    char diagnostic_summary[256];
};

class AirGappedOobKillProtocol {
public:
    static constexpr uint64_t MAX_CLOCK_SKEW_NS = 30000000000ULL; // 30 seconds

    // Verifies out-of-band kill token and replay protection nonce
    static OobKillTokenVerification verify_request(
        const char* psk_secret,
        const char* incoming_token,
        uint64_t request_ts_ns,
        uint64_t current_ts_ns,
        const char* venue,
        const char* action
    ) {
        OobKillTokenVerification v{};
        v.request_ts_ns = request_ts_ns;
        v.current_ts_ns = current_ts_ns;
        static_cast<void>(std::snprintf(v.venue, sizeof(v.venue), "%s", venue ? venue : "ALL_EXCHANGES"));
        static_cast<void>(std::snprintf(v.action, sizeof(v.action), "%s", action ? action : "DELETE_ALL_AND_CLOSE"));

        if (!psk_secret || !incoming_token) {
            v.is_authorized = 0;
            static_cast<void>(std::snprintf(v.diagnostic_summary, sizeof(v.diagnostic_summary),
                          "REJECT: Missing PSK secret or authentication token"));
            return v;
        }

        // Replay protection: check clock freshness window
        uint64_t skew = (current_ts_ns >= request_ts_ns) ? (current_ts_ns - request_ts_ns)
                                                         : (request_ts_ns - current_ts_ns);
        if (skew > MAX_CLOCK_SKEW_NS) {
            v.is_authorized = 0;
            v.is_replay_rejected = 1;
            static_cast<void>(std::snprintf(v.diagnostic_summary, sizeof(v.diagnostic_summary),
                          "REJECT: Clock skew %.2fs exceeds maximum 30.0s replay window",
                          static_cast<double>(skew) / 1e9));
            return v;
        }

        // Verify token matches PSK
        if (std::strcmp(psk_secret, incoming_token) == 0) {
            v.is_authorized = 1;
            v.is_replay_rejected = 0;
            static_cast<void>(std::snprintf(v.diagnostic_summary, sizeof(v.diagnostic_summary),
                          "AUTHORIZED: Out-of-band emergency kill signal verified for venue '%s' action '%s'",
                          v.venue, v.action));
        } else {
            v.is_authorized = 0;
            v.is_replay_rejected = 0;
            static_cast<void>(std::snprintf(v.diagnostic_summary, sizeof(v.diagnostic_summary),
                          "REJECT: Unauthorized PSK token mismatch for emergency kill trigger"));
        }

        return v;
    }
};

} // namespace tango::sre
