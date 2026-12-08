/**
 * TANGO HFT: Sub-Microsecond Shadow Matching Engine & Queue Position Tracker.
 * Inspired by enewhuis/liquibook (depth_order_book.h and order_tracker.h).
 *
 * Implements deterministic FIFO price-time priority queue tracking for resting maker
 * limit orders during Stage 3 (LIVE_PARITY_DEMO) without risking real capital.
 */

#ifndef TANGO_FAST_SHADOW_MATCHER_HPP
#define TANGO_FAST_SHADOW_MATCHER_HPP

#include "fast_hft_core.h"
#include <cstdint>
#include <cmath>
#include <vector>
#include <unordered_map>
#include <algorithm>

struct ShadowOrder {
    uint64_t order_id;
    int side;              // +1 for BUY (Bid), -1 for SELL (Ask)
    double price;
    double quantity;
    double filled_quantity;
    double volume_ahead;   // Queue volume ahead of our order at this price
    int orders_ahead;
    bool is_filled;
    bool is_cancelled;
    bool adverse_selection_flagged;
};

class FastShadowMatcher {
public:
    FastShadowMatcher() = default;

    void add_order(uint64_t order_id, int side, double price, double quantity, double current_queue_volume) {
        ShadowOrder ord;
        ord.order_id = order_id;
        ord.side = side;
        ord.price = price;
        ord.quantity = quantity;
        ord.filled_quantity = 0.0;
        ord.volume_ahead = std::max(0.0, current_queue_volume);
        ord.orders_ahead = static_cast<int>(std::max(1.0, current_queue_volume / std::max(0.001, quantity)));
        ord.is_filled = false;
        ord.is_cancelled = false;
        ord.adverse_selection_flagged = false;

        orders_[order_id] = ord;
    }

    void cancel_order(uint64_t order_id) {
        auto it = orders_.find(order_id);
        if (it != orders_.end()) {
            it->second.is_cancelled = true;
        }
    }

    // Process real trade print from exchange WebSocket feed
    void on_trade(double trade_price, double trade_qty, int trade_side) {
        if (trade_qty <= 0.0) return;

        for (auto& pair : orders_) {
            ShadowOrder& ord = pair.second;
            if (ord.is_filled || ord.is_cancelled) continue;

            // Matching logic:
            // For a resting BUY order at price P: filled when a TAKER SELL trades at <= P
            // For a resting SELL order at price P: filled when a TAKER BUY trades at >= P
            bool price_matches = false;
            if (ord.side == 1 && trade_side == -1 && trade_price <= (ord.price + 1e-8)) {
                price_matches = true;
            } else if (ord.side == -1 && trade_side == 1 && trade_price >= (ord.price - 1e-8)) {
                price_matches = true;
            }

            if (price_matches) {
                // If there is volume ahead in the queue, trades consume it first
                if (ord.volume_ahead > 0.0) {
                    if (trade_qty >= ord.volume_ahead) {
                        double remaining_trade = trade_qty - ord.volume_ahead;
                        ord.volume_ahead = 0.0;
                        ord.orders_ahead = 0;
                        // Excess trade volume fills our order
                        double fill_now = std::min(ord.quantity - ord.filled_quantity, remaining_trade);
                        ord.filled_quantity += fill_now;
                    } else {
                        ord.volume_ahead -= trade_qty;
                    }
                } else {
                    // We are at the head of the queue!
                    double fill_now = std::min(ord.quantity - ord.filled_quantity, trade_qty);
                    ord.filled_quantity += fill_now;
                }

                if (ord.filled_quantity >= (ord.quantity - 1e-8)) {
                    ord.is_filled = true;
                    ord.filled_quantity = ord.quantity;
                }
            }
        }
    }

    // Update with latest order book depth to evaluate adverse selection
    void on_depth(double best_bid, double best_ask, double bid_depth, double ask_depth) {
        for (auto& pair : orders_) {
            ShadowOrder& ord = pair.second;
            if (ord.is_filled || ord.is_cancelled) continue;

            // Adverse selection check: if book thins drastically behind our order or moves through us
            if (ord.side == 1 && best_bid < (ord.price - 0.0001)) {
                ord.adverse_selection_flagged = true;
            } else if (ord.side == -1 && best_ask > (ord.price + 0.0001)) {
                ord.adverse_selection_flagged = true;
            }
        }
    }

    bool get_order_status(
        uint64_t order_id,
        double* out_filled_qty,
        double* out_remaining_qty,
        double* out_vol_ahead,
        int* out_is_filled,
        int* out_adverse_flag
    ) const {
        auto it = orders_.find(order_id);
        if (it == orders_.end()) return false;

        const ShadowOrder& ord = it->second;
        if (out_filled_qty) *out_filled_qty = ord.filled_quantity;
        if (out_remaining_qty) *out_remaining_qty = std::max(0.0, ord.quantity - ord.filled_quantity);
        if (out_vol_ahead) *out_vol_ahead = ord.volume_ahead;
        if (out_is_filled) *out_is_filled = ord.is_filled ? 1 : 0;
        if (out_adverse_flag) *out_adverse_flag = ord.adverse_selection_flagged ? 1 : 0;

        return true;
    }

    void clear() {
        orders_.clear();
    }

private:
    std::unordered_map<uint64_t, ShadowOrder> orders_;
};

#endif // TANGO_FAST_SHADOW_MATCHER_HPP
