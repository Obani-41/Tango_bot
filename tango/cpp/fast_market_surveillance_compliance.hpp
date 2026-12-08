#pragma once

#include <cstdint>
#include <cstddef>
#include <string>
#include <vector>
#include <unordered_map>
#include <cmath>
#include <algorithm>
#include <chrono>
#include <cstring>
#include <cstdio>

namespace tango::surveillance {

// ============================================================================
// 1. ANTI-SPOOFING & LAYERING SELF-SURVEILLANCE
// ============================================================================

struct SpoofingAlert {
    uint64_t order_id;
    uint32_t strategy_id;
    int32_t side;                         // 1 = BUY, -1 = SELL
    double price;
    double quantity;
    double ticks_from_bbo;                // 2.0 to 5.0 ticks from BBO
    uint64_t placed_ts_ns;
    uint64_t canceled_ts_ns;
    uint64_t opposite_fill_ts_ns;
    double cancel_latency_after_fill_ms;  // Cancel latency after opposite fill (< 500 ms)
    char alert_reason[128];
};

struct SpoofingSurveillanceReport {
    uint32_t is_compliant;                // 1 if 0 spoofing alerts and OTR within limits, else 0
    uint64_t total_orders_evaluated;      // Total orders tracked
    uint64_t non_bbo_orders_placed;       // Orders placed 2-5 ticks away from touch
    uint64_t non_bbo_orders_canceled;     // Non-BBO orders canceled
    uint64_t non_bbo_orders_filled;       // Non-BBO orders filled
    double non_bbo_cancel_to_fill_ratio;  // Non-BBO OTR (must be < 25.0)
    uint32_t spoofing_patterns_detected;  // Post-fill rapid cancels (< 500 ms)
    char diagnostic_summary[256];
};

struct TrackedPassiveOrder {
    uint64_t order_id{0};
    uint32_t strategy_id{0};
    int32_t side{0};
    double price{0.0};
    double quantity{0.0};
    double ticks_from_bbo{0.0};
    uint64_t placed_ts_ns{0};
    bool is_non_bbo{false};
};

class AntiSpoofingSurveillance {
private:
    std::unordered_map<uint64_t, TrackedPassiveOrder> active_orders_;
    uint64_t last_opposite_fill_ts_ns_[2]{0, 0}; // [0] = last BUY fill, [1] = last SELL fill
    uint64_t total_orders_{0};
    uint64_t non_bbo_placed_{0};
    uint64_t non_bbo_canceled_{0};
    uint64_t non_bbo_filled_{0};
    uint32_t spoofing_alerts_count_{0};
    std::vector<SpoofingAlert> alerts_;

public:
    AntiSpoofingSurveillance() = default;

    // Registers placement of an order, noting tick distance from BBO
    void record_order_placement(
        uint64_t order_id,
        uint32_t strategy_id,
        int32_t side,
        double price,
        double quantity,
        double best_bid,
        double best_ask,
        double tick_size,
        uint64_t placed_ts_ns
    ) {
        total_orders_++;
        TrackedPassiveOrder ord{};
        ord.order_id = order_id;
        ord.strategy_id = strategy_id;
        ord.side = side;
        ord.price = price;
        ord.quantity = quantity;
        ord.placed_ts_ns = placed_ts_ns;

        // Calculate tick distance from touch
        if (tick_size > 0.0) {
            if (side > 0) { // BUY
                ord.ticks_from_bbo = (best_bid - price) / tick_size;
            } else {        // SELL
                ord.ticks_from_bbo = (price - best_ask) / tick_size;
            }
        }

        // Non-BBO layering candidate: 2.0 to 5.0 ticks from BBO
        if (ord.ticks_from_bbo >= 2.0 && ord.ticks_from_bbo <= 5.0) {
            ord.is_non_bbo = true;
            non_bbo_placed_++;
        } else {
            ord.is_non_bbo = false;
        }

        active_orders_[order_id] = ord;
    }

    // Records execution fill event on an order
    void record_fill(
        uint64_t order_id,
        int32_t side,
        uint64_t fill_ts_ns
    ) {
        int idx = (side > 0) ? 0 : 1;
        last_opposite_fill_ts_ns_[idx] = fill_ts_ns;

        auto it = active_orders_.find(order_id);
        if (it != active_orders_.end()) {
            if (it->second.is_non_bbo) {
                non_bbo_filled_++;
            }
            active_orders_.erase(it);
        }
    }

    // Evaluates order cancellation for anti-spoofing compliance
    bool evaluate_cancel(
        uint64_t order_id,
        uint64_t cancel_ts_ns,
        SpoofingAlert* out_alert = nullptr
    ) {
        auto it = active_orders_.find(order_id);
        if (it == active_orders_.end()) return true;

        const auto& ord = it->second;
        if (ord.is_non_bbo) {
            non_bbo_canceled_++;

            // Opposite fill check: did an opposite side fill execute right before this cancel?
            int opp_idx = (ord.side > 0) ? 1 : 0; // Opposite side fill
            uint64_t opp_fill_ts = last_opposite_fill_ts_ns_[opp_idx];

            if (opp_fill_ts > 0 && cancel_ts_ns >= opp_fill_ts) {
                double delta_ms = static_cast<double>(cancel_ts_ns - opp_fill_ts) / 1000000.0;
                // Severe Spoofing Rule: Passive order 2-5 ticks away canceled < 500 ms after opposite fill
                if (delta_ms < 500.0 && ord.placed_ts_ns < opp_fill_ts) {
                    spoofing_alerts_count_++;
                    SpoofingAlert alert{};
                    alert.order_id = ord.order_id;
                    alert.strategy_id = ord.strategy_id;
                    alert.side = ord.side;
                    alert.price = ord.price;
                    alert.quantity = ord.quantity;
                    alert.ticks_from_bbo = ord.ticks_from_bbo;
                    alert.placed_ts_ns = ord.placed_ts_ns;
                    alert.canceled_ts_ns = cancel_ts_ns;
                    alert.opposite_fill_ts_ns = opp_fill_ts;
                    alert.cancel_latency_after_fill_ms = delta_ms;
                    static_cast<void>(std::snprintf(alert.alert_reason, sizeof(alert.alert_reason),
                                  "SPOOFING_DETECTED: Non-BBO order (%.1f ticks) canceled %.1f ms after opposite fill",
                                  ord.ticks_from_bbo, delta_ms));

                    alerts_.push_back(alert);
                    if (out_alert) *out_alert = alert;
                    active_orders_.erase(it);
                    return false; // Spoofing violation!
                }
            }
        }

        active_orders_.erase(it);
        return true;
    }

    SpoofingSurveillanceReport get_report() const {
        SpoofingSurveillanceReport rep{};
        rep.total_orders_evaluated = total_orders_;
        rep.non_bbo_orders_placed = non_bbo_placed_;
        rep.non_bbo_orders_canceled = non_bbo_canceled_;
        rep.non_bbo_orders_filled = non_bbo_filled_;
        rep.spoofing_patterns_detected = spoofing_alerts_count_;

        if (non_bbo_filled_ > 0) {
            rep.non_bbo_cancel_to_fill_ratio = static_cast<double>(non_bbo_canceled_) / static_cast<double>(non_bbo_filled_);
        } else {
            rep.non_bbo_cancel_to_fill_ratio = static_cast<double>(non_bbo_canceled_);
        }

        // Compliance check: 0 spoofing patterns and non-BBO OTR <= 25.0
        bool pass = (rep.spoofing_patterns_detected == 0) &&
                    (rep.non_bbo_cancel_to_fill_ratio <= 25.0);

        rep.is_compliant = pass ? 1 : 0;

        if (pass) {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "PASS: Zero spoofing patterns detected, Non-BBO OTR=%.2f (<= 25.0 limit) across %llu orders",
                          rep.non_bbo_cancel_to_fill_ratio, static_cast<unsigned long long>(rep.total_orders_evaluated)));
        } else {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "FAIL: Market manipulation alert: %u spoofing patterns, Non-BBO OTR=%.2f (> 25.0 limit)",
                          rep.spoofing_patterns_detected, rep.non_bbo_cancel_to_fill_ratio));
        }

        return rep;
    }
};


// ============================================================================
// 2. MOMENTUM IGNITION & QUOTE-STUFFING BREAKER (min_quote_lifetime_ms)
// ============================================================================

struct QuoteStuffingReport {
    uint32_t is_compliant;                // 1 if 0 quote stuffing violations, else 0
    uint64_t total_cancels_evaluated;     // Total cancel requests processed
    uint64_t compliant_cancels;           // Cancels meeting min resting lifetime
    uint64_t adverse_exempt_cancels;      // Cancels exempt due to adverse price move
    uint64_t emergency_exempt_cancels;    // Cancels exempt due to emergency risk kill-switch
    uint64_t violations_blocked;          // Sub-millisecond quote stuffing cancels blocked
    double min_quote_lifetime_ms;         // Configured minimum lifetime (e.g. 30.0 ms)
    char diagnostic_summary[256];
};

struct QuoteRestingState {
    uint64_t order_id{0};
    uint32_t strategy_id{0};
    int32_t side{0};
    double order_price{0.0};
    uint64_t insert_ts_ns{0};
};

class QuoteStuffingBreaker {
private:
    double min_quote_lifetime_ms_{30.0};  // Default 30 ms (institutional standard 25-50 ms)
    std::unordered_map<uint64_t, QuoteRestingState> resting_quotes_;
    uint64_t total_cancels_{0};
    uint64_t compliant_cancels_{0};
    uint64_t adverse_exempt_{0};
    uint64_t emergency_exempt_{0};
    uint64_t violations_blocked_{0};

public:
    explicit QuoteStuffingBreaker(double min_lifetime_ms = 30.0)
        : min_quote_lifetime_ms_(min_lifetime_ms) {}

    void register_quote(
        uint64_t order_id,
        uint32_t strategy_id,
        int32_t side,
        double price,
        uint64_t insert_ts_ns
    ) {
        QuoteRestingState q{};
        q.order_id = order_id;
        q.strategy_id = strategy_id;
        q.side = side;
        q.order_price = price;
        q.insert_ts_ns = insert_ts_ns;
        resting_quotes_[order_id] = q;
    }

    // Evaluates cancel request.
    // Returns 1 if permitted, 0 if blocked due to quote stuffing
    int evaluate_cancel(
        uint64_t order_id,
        uint64_t cancel_req_ts_ns,
        double current_mid,
        int is_emergency_kill_switch,
        char* out_reason_buf = nullptr,
        size_t max_buf_len = 0
    ) {
        total_cancels_++;
        auto it = resting_quotes_.find(order_id);
        if (it == resting_quotes_.end()) {
            compliant_cancels_++;
            return 1; // Order already removed or unknown
        }

        const auto& q = it->second;
        double elapsed_ms = static_cast<double>(cancel_req_ts_ns - q.insert_ts_ns) / 1000000.0;

        // Rule 1: Emergency risk kill-switch / position panic exemption
        if (is_emergency_kill_switch != 0) {
            emergency_exempt_++;
            resting_quotes_.erase(it);
            if (out_reason_buf && max_buf_len > 0) {
                static_cast<void>(std::snprintf(out_reason_buf, max_buf_len, "EXEMPT_EMERGENCY_KILL_SWITCH"));
            }
            return 1;
        }

        // Rule 2: Adverse price move exemption
        // If BUY and mid dropped below order_price, or SELL and mid rose above order_price
        bool is_adverse = ((q.side > 0 && current_mid <= q.order_price) ||
                           (q.side < 0 && current_mid >= q.order_price));

        if (is_adverse) {
            adverse_exempt_++;
            resting_quotes_.erase(it);
            if (out_reason_buf && max_buf_len > 0) {
                static_cast<void>(std::snprintf(out_reason_buf, max_buf_len, "EXEMPT_ADVERSE_PRICE_MOVE (mid=%.2f)", current_mid));
            }
            return 1;
        }

        // Rule 3: Minimum resting lifetime check
        if (elapsed_ms >= min_quote_lifetime_ms_) {
            compliant_cancels_++;
            resting_quotes_.erase(it);
            if (out_reason_buf && max_buf_len > 0) {
                static_cast<void>(std::snprintf(out_reason_buf, max_buf_len, "COMPLIANT_RESTING_LIFETIME (%.1f ms)", elapsed_ms));
            }
            return 1;
        }

        // VIOLATION: Sub-millisecond quote stuffing attempt blocked!
        violations_blocked_++;
        if (out_reason_buf && max_buf_len > 0) {
            static_cast<void>(std::snprintf(out_reason_buf, max_buf_len,
                          "BLOCKED_QUOTE_STUFFING: Resting time %.2f ms < %.1f ms min lifetime",
                          elapsed_ms, min_quote_lifetime_ms_));
        }
        return 0; // Blocked!
    }

    QuoteStuffingReport get_report() const {
        QuoteStuffingReport rep{};
        rep.min_quote_lifetime_ms = min_quote_lifetime_ms_;
        rep.total_cancels_evaluated = total_cancels_;
        rep.compliant_cancels = compliant_cancels_;
        rep.adverse_exempt_cancels = adverse_exempt_;
        rep.emergency_exempt_cancels = emergency_exempt_;
        rep.violations_blocked = violations_blocked_;

        rep.is_compliant = (rep.violations_blocked == 0) ? 1 : 0;

        if (rep.is_compliant == 1) {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "PASS: Zero quote-stuffing violations across %llu cancels (%.1f ms min lifetime enforced)",
                          static_cast<unsigned long long>(rep.total_cancels_evaluated), rep.min_quote_lifetime_ms));
        } else {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "FAIL: Blocked %llu quote-stuffing attempts under %.1f ms threshold out of %llu cancels",
                          static_cast<unsigned long long>(rep.violations_blocked), rep.min_quote_lifetime_ms,
                          static_cast<unsigned long long>(rep.total_cancels_evaluated)));
        }

        return rep;
    }
};


// ============================================================================
// 3. CROSS-ACCOUNT / MULTI-INSTANCE SELF-TRADE PREVENTION (STP)
// ============================================================================

enum class StpMode : uint8_t {
    EXPIRE_MAKER = 0, // Cancel resting passive order
    EXPIRE_TAKER = 1, // Cancel incoming aggressive order
    EXPIRE_BOTH  = 2  // Cancel both orders
};

struct StpViolationReport {
    uint32_t is_compliant;                // 1 if 0 self-trades occurred on public book, else 0
    uint64_t total_orders_checked;        // Total incoming orders screened
    uint64_t potential_crosses_intercepted;// Self-matches prevented locally
    uint64_t public_wash_trades;          // Public self-trades executed (must be 0)
    char diagnostic_summary[256];
};

struct InternalRestingOrder {
    uint64_t order_id{0};
    std::string sub_account_id;
    uint32_t stp_group_id{0};
    int32_t side{0};                      // 1 = BUY, -1 = SELL
    double price{0.0};
    double quantity{0.0};
};

class SelfTradePreventionGuard {
private:
    uint32_t master_stp_group_id_{1001};
    StpMode default_mode_{StpMode::EXPIRE_MAKER};
    std::vector<InternalRestingOrder> book_;
    uint64_t total_checked_{0};
    uint64_t crosses_prevented_{0};
    uint64_t public_wash_trades_{0};

public:
    explicit SelfTradePreventionGuard(uint32_t master_group_id = 1001, StpMode mode = StpMode::EXPIRE_MAKER)
        : master_stp_group_id_(master_group_id), default_mode_(mode) {}

    void register_resting_order(
        uint64_t order_id,
        const std::string& sub_account_id,
        uint32_t stp_group_id,
        int32_t side,
        double price,
        double quantity
    ) {
        InternalRestingOrder ord{};
        ord.order_id = order_id;
        ord.sub_account_id = sub_account_id;
        ord.stp_group_id = (stp_group_id > 0) ? stp_group_id : master_stp_group_id_;
        ord.side = side;
        ord.price = price;
        ord.quantity = quantity;
        book_.push_back(ord);
    }

    void remove_resting_order(uint64_t order_id) {
        book_.erase(
            std::remove_if(book_.begin(), book_.end(), [order_id](const InternalRestingOrder& o) {
                return o.order_id == order_id;
            }),
            book_.end()
        );
    }

    // Evaluates incoming order against resting internal book
    // Returns 1 if safe to route, 0 if self-match detected and prevented
    int screen_incoming_order(
        uint64_t incoming_order_id,
        const std::string& incoming_sub_account,
        uint32_t stp_group_id,
        int32_t incoming_side,
        double incoming_price,
        double incoming_qty,
        uint64_t* out_conflicting_order_id = nullptr,
        char* out_action_taken = nullptr,
        size_t max_action_len = 0
    ) {
        (void)incoming_order_id;
        (void)incoming_qty;
        total_checked_++;
        uint32_t effective_group = (stp_group_id > 0) ? stp_group_id : master_stp_group_id_;

        for (auto it = book_.begin(); it != book_.end(); ++it) {
            // Check matching STP Group ID (even across different sub-accounts under same master UID)
            if (it->stp_group_id == effective_group && it->side != incoming_side) {
                // Check price crossing condition
                bool crosses = false;
                if (incoming_side > 0) { // BUY crosses if buy_price >= resting_ask
                    crosses = (incoming_price >= it->price);
                } else {                 // SELL crosses if sell_price <= resting_bid
                    crosses = (incoming_price <= it->price);
                }

                if (crosses) {
                    crosses_prevented_++;
                    if (out_conflicting_order_id) *out_conflicting_order_id = it->order_id;

                    if (default_mode_ == StpMode::EXPIRE_MAKER) {
                        if (out_action_taken && max_action_len > 0) {
                            static_cast<void>(std::snprintf(out_action_taken, max_action_len,
                                          "STP_EXPIRE_MAKER: Canceled resting order %llu on %s",
                                          static_cast<unsigned long long>(it->order_id), it->sub_account_id.c_str()));
                        }
                        book_.erase(it);
                        return 1; // Incoming taker can proceed after canceling maker
                    } else if (default_mode_ == StpMode::EXPIRE_TAKER) {
                        if (out_action_taken && max_action_len > 0) {
                            static_cast<void>(std::snprintf(out_action_taken, max_action_len,
                                          "STP_EXPIRE_TAKER: Canceled incoming order on %s to protect resting order %llu",
                                          incoming_sub_account.c_str(), static_cast<unsigned long long>(it->order_id)));
                        }
                        return 0; // Block incoming taker
                    } else { // EXPIRE_BOTH
                        if (out_action_taken && max_action_len > 0) {
                            static_cast<void>(std::snprintf(out_action_taken, max_action_len,
                                          "STP_EXPIRE_BOTH: Canceled both orders (maker %llu and incoming)",
                                          static_cast<unsigned long long>(it->order_id)));
                        }
                        book_.erase(it);
                        return 0; // Block incoming taker and cancel maker
                    }
                }
            }
        }

        if (out_action_taken && max_action_len > 0) {
            static_cast<void>(std::snprintf(out_action_taken, max_action_len, "STP_APPROVED: No internal cross"));
        }
        return 1; // Safe to send
    }

    StpViolationReport get_report() const {
        StpViolationReport rep{};
        rep.total_orders_checked = total_checked_;
        rep.potential_crosses_intercepted = crosses_prevented_;
        rep.public_wash_trades = public_wash_trades_;
        rep.is_compliant = (public_wash_trades_ == 0) ? 1 : 0;

        if (rep.is_compliant == 1) {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "PASS: Zero public wash trades, %llu cross-account self-trades intercepted across %llu orders",
                          static_cast<unsigned long long>(rep.potential_crosses_intercepted),
                          static_cast<unsigned long long>(rep.total_orders_checked)));
        } else {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "FAIL: Detected %llu public wash trades on exchange public order book",
                          static_cast<unsigned long long>(rep.public_wash_trades)));
        }

        return rep;
    }
};


// ============================================================================
// 4. WASH-TRADE & CIRCULAR VOLUME COMPLIANCE AUDIT
// ============================================================================

struct ExecutedFillRecord {
    uint64_t trade_id;
    uint32_t strategy_id;
    int32_t side;                         // 1 = BUY, -1 = SELL
    double price;
    double quantity;
    uint64_t timestamp_ns;
    char symbol[16];
    char sub_account[16];
};

struct CircularVolumeReport {
    uint32_t is_compliant;                // 1 if 0 circular wash round-trips detected, else 0
    uint64_t total_fills_scanned;         // Total fills evaluated
    uint64_t circular_roundtrips_detected;// Round-trips with net pos == 0 within < 10 ms
    double circular_volume_usd;           // Total fictitious volume detected
    char diagnostic_summary[256];
};

class WashTradeCircularVolumeAuditor {
public:
    static CircularVolumeReport audit_trade_log(
        const std::vector<ExecutedFillRecord>& fills,
        uint64_t max_circular_window_ns = 10000000ULL // 10 ms in nanoseconds
    ) {
        CircularVolumeReport rep{};
        rep.total_fills_scanned = fills.size();
        rep.circular_roundtrips_detected = 0;
        rep.circular_volume_usd = 0.0;

        if (fills.size() < 2) {
            rep.is_compliant = 1;
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "PASS: Zero circular round-trips detected (insufficient trade sample)"));
            return rep;
        }

        // Quadratic pairwise or sliding window scan for sub-10ms round-trips
        for (size_t i = 0; i < fills.size(); ++i) {
            for (size_t j = i + 1; j < fills.size(); ++j) {
                // Check time window
                uint64_t dt = (fills[j].timestamp_ns >= fills[i].timestamp_ns)
                    ? (fills[j].timestamp_ns - fills[i].timestamp_ns)
                    : (fills[i].timestamp_ns - fills[j].timestamp_ns);

                if (dt > max_circular_window_ns) break; // Exceeded 10 ms window

                // Same symbol, opposite sides, identical or near-identical quantity
                if (std::strcmp(fills[i].symbol, fills[j].symbol) == 0 &&
                    fills[i].side != fills[j].side) {
                    double qty_diff = std::abs(fills[i].quantity - fills[j].quantity);
                    if (qty_diff < 1e-6) {
                        // Check price variance: identical or minimal variance (pre-arranged/wash characteristics)
                        double price_dev = std::abs(fills[i].price - fills[j].price) / fills[i].price;
                        if (price_dev < 0.0005) { // < 5 bps deviation
                            rep.circular_roundtrips_detected++;
                            rep.circular_volume_usd += (fills[i].price * fills[i].quantity);
                        }
                    }
                }
            }
        }

        rep.is_compliant = (rep.circular_roundtrips_detected == 0) ? 1 : 0;

        if (rep.is_compliant == 1) {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "PASS: Zero circular wash round-trips (< 10 ms window) detected across %llu trade fills",
                          static_cast<unsigned long long>(rep.total_fills_scanned)));
        } else {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "FAIL: Detected %llu circular wash round-trips (Volume: $%.2f USD) within 10 ms window",
                          static_cast<unsigned long long>(rep.circular_roundtrips_detected), rep.circular_volume_usd));
        }

        return rep;
    }
};

} // namespace tango::surveillance
