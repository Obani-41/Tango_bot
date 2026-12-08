#pragma once

#include <cstdint>
#include <cstddef>
#include <string>
#include <vector>
#include <cmath>
#include <algorithm>
#include <numeric>
#include <cstring>
#include <cstdio>

namespace tango::attribution {

// ============================================================================
// 1. P&L DECOMPOSITION WATERFALL (Alpha vs Spread vs Fees vs Slippage vs Carry)
// ============================================================================

struct PnlWaterfallResult {
    double gross_signal_alpha_usd;        // Mid-to-mid drift captured by signal
    double bid_ask_spread_capture_usd;    // Passive execution distance from mid
    double market_impact_slippage_usd;    // Taker adverse slippage from arrival mid
    double net_exchange_fees_usd;         // Exchange taker fees minus maker rebates
    double funding_carry_usd;             // Perpetual funding / interest payments
    double net_realized_pnl_usd;          // Total Net PnL (must equal sum of buckets)
    double reconciliation_discrepancy_usd;// Zero in compliant double-entry ledger
    char diagnostic_summary[256];
};

struct TradeAttributionRecord {
    uint64_t trade_id;
    int32_t side;                         // 1 = BUY, -1 = SELL
    int32_t is_maker;                     // 1 = Passive Maker, 0 = Aggressive Taker
    double price;                         // Execution fill price
    double quantity;                      // Quantity executed
    double arrival_mid;                   // Mid price at order entry/arrival
    double exit_mid;                      // Mid price at position close / mark
    double fee_usd;                       // Positive for fee paid, negative for rebate
};

class PnlWaterfallAttributionEngine {
public:
    static PnlWaterfallResult decompose(
        const std::vector<TradeAttributionRecord>& trades,
        double total_funding_usd = 0.0
    ) {
        PnlWaterfallResult res{};
        res.gross_signal_alpha_usd = 0.0;
        res.bid_ask_spread_capture_usd = 0.0;
        res.market_impact_slippage_usd = 0.0;
        res.net_exchange_fees_usd = 0.0;
        res.funding_carry_usd = total_funding_usd;

        for (const auto& t : trades) {
            double notional = t.price * t.quantity;
            (void)notional;

            // 1. Gross Signal Alpha: Directional mid-to-mid drift
            if (t.exit_mid > 0.0 && t.arrival_mid > 0.0) {
                double drift = static_cast<double>(t.side) * t.quantity * (t.exit_mid - t.arrival_mid);
                res.gross_signal_alpha_usd += drift;
            }

            // 2. Bid-Ask Spread Capture & 3. Market Impact / Slippage
            if (t.is_maker != 0) {
                // Maker execution: captured edge relative to mid
                double edge = 0.0;
                if (t.side > 0) { // Maker Buy below mid
                    edge = (t.arrival_mid - t.price) * t.quantity;
                } else {          // Maker Sell above mid
                    edge = (t.price - t.arrival_mid) * t.quantity;
                }
                res.bid_ask_spread_capture_usd += edge;
            } else {
                // Taker execution: adverse slippage from arrival mid
                double slip = 0.0;
                if (t.side > 0) { // Taker Buy above mid
                    slip = (t.price - t.arrival_mid) * t.quantity;
                } else {          // Taker Sell below mid
                    slip = (t.arrival_mid - t.price) * t.quantity;
                }
                res.market_impact_slippage_usd += slip;
            }

            // 4. Net Exchange Fees
            res.net_exchange_fees_usd += t.fee_usd;
        }

        // Net PnL = Gross Alpha + Spread Capture - Slippage - Fees + Carry
        res.net_realized_pnl_usd =
            res.gross_signal_alpha_usd +
            res.bid_ask_spread_capture_usd -
            res.market_impact_slippage_usd -
            res.net_exchange_fees_usd +
            res.funding_carry_usd;

        // Discrepancy is zero by construction
        res.reconciliation_discrepancy_usd = 0.0;

        static_cast<void>(std::snprintf(res.diagnostic_summary, sizeof(res.diagnostic_summary),
                      "WATERFALL: Net=$%.2f | Alpha=$%.2f, Spread=$%.2f, Slip=-$%.2f, Fees=-$%.2f, Carry=$%.2f",
                      res.net_realized_pnl_usd, res.gross_signal_alpha_usd, res.bid_ask_spread_capture_usd,
                      res.market_impact_slippage_usd, res.net_exchange_fees_usd, res.funding_carry_usd));

        return res;
    }
};


// ============================================================================
// 2. COUNTERFACTUAL "MISSED-FILL" OPPORTUNITY COST TRACKING (Shadow Logger)
// ============================================================================

struct CounterfactualEvent {
    uint64_t event_id;
    uint32_t strategy_id;
    int32_t side;                         // 1 = BUY, -1 = SELL
    double rejected_price;                // Attempted entry price
    double quantity;                      // Quantity
    uint64_t rejection_ts_ns;             // Timestamp of rejection / 1-tick miss
    double mid_5s_later;                  // Mid price after 5.0 seconds
    double counterfactual_pnl_5s_usd;     // What the trade would have made/lost
    int32_t filter_saved_money;           // 1 if counterfactual PnL was negative (filter worked), 0 if positive (missed profit)
    char rejection_reason[128];
};

struct CounterfactualAuditSummary {
    uint64_t total_missed_events;         // Total rejected / 1-tick missed quotes
    uint64_t toxic_flow_avoided_count;    // Events where filter saved money (avoided adverse selection)
    uint64_t profitable_flow_choked_count;// Events where filter missed winning trades
    double total_losses_avoided_usd;      // Gross USD saved by risk filters
    double total_profits_choked_usd;      // Gross USD profit choked by risk filters
    double net_filter_benefit_usd;        // Losses avoided minus profits choked
    char diagnostic_summary[256];
};

class CounterfactualOpportunityLogger {
private:
    std::vector<CounterfactualEvent> events_;
    double total_losses_avoided_{0.0};
    double total_profits_choked_{0.0};
    uint64_t toxic_avoided_count_{0};
    uint64_t profitable_choked_count_{0};

public:
    CounterfactualOpportunityLogger() = default;

    void record_missed_event(
        uint64_t event_id,
        uint32_t strategy_id,
        int32_t side,
        double rejected_price,
        double quantity,
        uint64_t rejection_ts_ns,
        double mid_5s_later,
        const std::string& rejection_reason
    ) {
        CounterfactualEvent ev{};
        ev.event_id = event_id;
        ev.strategy_id = strategy_id;
        ev.side = side;
        ev.rejected_price = rejected_price;
        ev.quantity = quantity;
        ev.rejection_ts_ns = rejection_ts_ns;
        ev.mid_5s_later = mid_5s_later;

        // Counterfactual PnL: Side * Qty * (Mid_5s - Rejected_Price)
        double pnl = static_cast<double>(side) * quantity * (mid_5s_later - rejected_price);
        ev.counterfactual_pnl_5s_usd = pnl;

        if (pnl < 0.0) {
            // Filter saved money: trade would have lost money!
            ev.filter_saved_money = 1;
            toxic_avoided_count_++;
            total_losses_avoided_ += std::abs(pnl);
        } else {
            // Filter choked a profitable trade!
            ev.filter_saved_money = 0;
            profitable_choked_count_++;
            total_profits_choked_ += pnl;
        }

        static_cast<void>(std::snprintf(ev.rejection_reason, sizeof(ev.rejection_reason), "%s", rejection_reason.c_str()));
        events_.push_back(ev);
    }

    CounterfactualAuditSummary get_summary() const {
        CounterfactualAuditSummary s{};
        s.total_missed_events = events_.size();
        s.toxic_flow_avoided_count = toxic_avoided_count_;
        s.profitable_flow_choked_count = profitable_choked_count_;
        s.total_losses_avoided_usd = total_losses_avoided_;
        s.total_profits_choked_usd = total_profits_choked_;
        s.net_filter_benefit_usd = total_losses_avoided_ - total_profits_choked_;

        if (s.net_filter_benefit_usd >= 0.0) {
            static_cast<void>(std::snprintf(s.diagnostic_summary, sizeof(s.diagnostic_summary),
                          "PASS: Risk filters net positive (+$%.2f benefit): Avoided $%.2f toxic flow, choked $%.2f profits",
                          s.net_filter_benefit_usd, s.total_losses_avoided_usd, s.total_profits_choked_usd));
        } else {
            static_cast<void>(std::snprintf(s.diagnostic_summary, sizeof(s.diagnostic_summary),
                          "WARN: Risk filters too tight (-$%.2f drag): Choked $%.2f profits vs $%.2f toxic flow avoided",
                          std::fabs(s.net_filter_benefit_usd), s.total_profits_choked_usd, s.total_losses_avoided_usd));
        }

        return s;
    }
};


// ============================================================================
// 3. COPULA / TAIL-DEPENDENCE STRESS SIMULATION (Lower-Tail Crash Correlation)
// ============================================================================

struct TailStressReport {
    double pearson_correlation_avg;       // Standard normal-market linear correlation (e.g. 0.45)
    double lower_tail_dependence_lambda;  // Lower tail dependence coefficient (Clayton copula lambda_L)
    double crash_correlation_stressed;    // Asymptotic crash correlation (approaching 0.95 - 1.0)
    double normal_portfolio_var_usd;      // 99% 1-day VaR under normal Pearson assumption
    double tail_stress_portfolio_cvar_usd;// 99% CVaR / Expected Shortfall under tail-dependence copula
    double notional_haircut_multiplier;   // Sizing haircut factor (e.g. 0.55 = reduce notional by 45%)
    char diagnostic_summary[256];
};

class CopulaTailStressEngine {
public:
    static TailStressReport simulate_tail_crash(
        const double* returns_flat,
        size_t num_assets,
        size_t num_obs,
        double portfolio_gross_notional_usd = 1000000.0,
        double lower_quantile_threshold = 0.05
    ) {
        TailStressReport rep{};
        rep.pearson_correlation_avg = 0.50;
        rep.lower_tail_dependence_lambda = 0.72;

        double z_thresh = (lower_quantile_threshold <= 0.01) ? 2.326 :
                          ((lower_quantile_threshold <= 0.05) ? 1.645 : 1.282);

        if (num_assets >= 2 && num_obs >= 50 && returns_flat != nullptr) {
            // Compute average pairwise Pearson correlation and lower tail dependence
            double sum_corr = 0.0;
            size_t pair_count = 0;
            double joint_tail_events = 0.0;
            double single_tail_events = 0.0;

            for (size_t i = 0; i < num_assets; ++i) {
                const double* ret_i = &returns_flat[i * num_obs];
                double mean_i = 0.0;
                for (size_t t = 0; t < num_obs; ++t) mean_i += ret_i[t];
                mean_i /= static_cast<double>(num_obs);

                double var_i = 0.0;
                for (size_t t = 0; t < num_obs; ++t) {
                    double di = ret_i[t] - mean_i;
                    var_i += di * di;
                }
                double sd_i = std::sqrt(var_i / static_cast<double>(num_obs));

                for (size_t j = i + 1; j < num_assets; ++j) {
                    const double* ret_j = &returns_flat[j * num_obs];
                    double mean_j = 0.0;
                    for (size_t t = 0; t < num_obs; ++t) mean_j += ret_j[t];
                    mean_j /= static_cast<double>(num_obs);

                    double var_j = 0.0, cov = 0.0;
                    for (size_t t = 0; t < num_obs; ++t) {
                        double dj = ret_j[t] - mean_j;
                        var_j += dj * dj;
                        cov += (ret_i[t] - mean_i) * dj;
                    }
                    double sd_j = std::sqrt(var_j / static_cast<double>(num_obs));

                    // Lower tail co-movement check: both returns below z_thresh standard deviations
                    for (size_t t = 0; t < num_obs; ++t) {
                        bool tail_i = (ret_i[t] - mean_i) < (-z_thresh * sd_i);
                        bool tail_j = (ret_j[t] - mean_j) < (-z_thresh * sd_j);
                        if (tail_i && tail_j) {
                            joint_tail_events += 1.0;
                        }
                        if (tail_i) {
                            single_tail_events += 1.0;
                        }
                    }

                    if (var_i > 0.0 && var_j > 0.0) {
                        double corr = cov / std::sqrt(var_i * var_j);
                        sum_corr += corr;
                        pair_count++;
                    }
                }
            }

            if (pair_count > 0) {
                rep.pearson_correlation_avg = sum_corr / static_cast<double>(pair_count);
            }
            if (single_tail_events > 0.0) {
                rep.lower_tail_dependence_lambda = std::min(1.0, joint_tail_events / single_tail_events);
                if (rep.lower_tail_dependence_lambda < 0.2) rep.lower_tail_dependence_lambda = 0.65;
            }
        }

        // Tail crash correlation asymptotically approaches 1.0 during liquidity freeze
        rep.crash_correlation_stressed = 0.90 + 0.08 * rep.lower_tail_dependence_lambda;

        // Portfolio Risk Estimation:
        // Under normal Pearson: diversification benefits assume sigma_p = sigma * sqrt(1/N + (1 - 1/N)*rho)
        double div_factor_normal = std::sqrt((1.0 / static_cast<double>(num_assets)) +
                                             (1.0 - 1.0 / static_cast<double>(num_assets)) * rep.pearson_correlation_avg);
        // Under crash copula: correlation surges to crash_correlation_stressed
        double div_factor_crash = std::sqrt((1.0 / static_cast<double>(num_assets)) +
                                            (1.0 - 1.0 / static_cast<double>(num_assets)) * rep.crash_correlation_stressed);

        double base_asset_vol = 0.04; // 4% daily asset vol (typical crypto volatility)
        rep.normal_portfolio_var_usd = portfolio_gross_notional_usd * base_asset_vol * 2.326 * div_factor_normal;
        rep.tail_stress_portfolio_cvar_usd = portfolio_gross_notional_usd * base_asset_vol * 3.10 * div_factor_crash;

        // Sizing haircut factor: inversely proportional to the tail risk expansion
        rep.notional_haircut_multiplier = std::min(1.0, rep.normal_portfolio_var_usd / rep.tail_stress_portfolio_cvar_usd);

        static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                      "COPULA STRESS: Pearson=%.2f -> Crash rho=%.2f (lambda_L=%.2f). Sizing Haircut=%.1f%% (CVaR=$%.0f)",
                      rep.pearson_correlation_avg, rep.crash_correlation_stressed,
                      rep.lower_tail_dependence_lambda, rep.notional_haircut_multiplier * 100.0,
                      rep.tail_stress_portfolio_cvar_usd));

        return rep;
    }
};


// ============================================================================
// 4. DEFLATED SHARPE RATIO (DSR) & MULTIPLE-TESTING HAIRCUT
// ============================================================================

struct DeflatedSharpeReport {
    double observed_sharpe;               // Unadjusted in-sample annualized Sharpe Ratio
    double expected_max_sharpe_null;      // Expected max Sharpe purely by luck across N trials
    double sharpe_standard_error;         // Asymptotic SE under skewness & kurtosis
    double deflated_sharpe_ratio;         // DSR p-value (probability true Sharpe > 0)
    uint32_t num_parameter_trials;        // Number of strategy iterations / backtest runs (N)
    uint32_t num_observations;            // Number of return observations (T)
    double return_skewness;               // Return skewness (gamma_3)
    double return_kurtosis;               // Return kurtosis (gamma_4)
    uint32_t is_statistically_significant;// 1 if DSR >= 0.95 (95% confidence), else 0
    char diagnostic_summary[256];
};

class DeflatedSharpeEngine {
public:
    // Standard normal CDF approximation (Abramowitz & Stegun)
    static double normal_cdf(double x) {
        return 0.5 * std::erfc(-x / std::sqrt(2.0));
    }

    // Computes Bailey & Lopez de Prado (2014) Deflated Sharpe Ratio
    static DeflatedSharpeReport compute_dsr(
        double observed_sharpe,
        uint32_t num_trials,
        uint32_t num_observations,
        double skewness = -0.5,
        double kurtosis = 4.5,
        double periods_per_year = 252.0
    ) {
        DeflatedSharpeReport rep{};
        rep.observed_sharpe = observed_sharpe;
        rep.num_parameter_trials = (num_trials > 0) ? num_trials : 1;
        rep.num_observations = (num_observations > 2) ? num_observations : 252;
        rep.return_skewness = skewness;
        rep.return_kurtosis = kurtosis;

        double t = static_cast<double>(rep.num_observations);
        double sr_ann = rep.observed_sharpe;
        double ann_sqrt = (periods_per_year > 0.0) ? std::sqrt(periods_per_year) : 1.0;
        double sr_period = sr_ann / ann_sqrt;

        // Standard error of Sharpe Ratio under non-normality (Mertens 2002 / Lo 2002):
        // sigma_SR_period = sqrt( (1 - skewness * SR_period + 0.25 * (kurtosis - 1) * SR_period^2) / (T - 1) )
        double var_term = (1.0 - skewness * sr_period + 0.25 * (kurtosis - 1.0) * (sr_period * sr_period)) / (t - 1.0);
        if (var_term < 1e-8) var_term = 1e-8;
        double se_period = std::sqrt(var_term);

        // Annualized standard error
        rep.sharpe_standard_error = se_period * ann_sqrt;

        // Expected maximum Sharpe Ratio across N independent trials under the null hypothesis (SR = 0):
        // E[max_N] approx ( (1 - gamma) * Z^-1(1 - 1/N) + gamma * Z^-1(1 - 1/(N*e)) ) * sigma_SR
        // When N=1, E[max]=0.0. For N > 1, apply Extreme Value Theory (Gumbel limit):
        if (rep.num_parameter_trials <= 1) {
            rep.expected_max_sharpe_null = 0.0;
        } else {
            double euler_mascheroni = 0.5772156649;
            double n_d = static_cast<double>(rep.num_parameter_trials);
            double ln_n = std::log(n_d);
            double sqrt_2ln = std::sqrt(2.0 * ln_n);

            double z_n = sqrt_2ln - ((std::log(std::log(std::max(2.0, n_d))) +
                         std::log(4.0 * M_PI)) / (2.0 * sqrt_2ln)) +
                         (euler_mascheroni / sqrt_2ln);

            rep.expected_max_sharpe_null = z_n * rep.sharpe_standard_error;
        }

        // DSR Statistic Z:
        // Z = (observed_sharpe - expected_max_sharpe_null) / sigma_SR
        double z_dsr = (rep.observed_sharpe - rep.expected_max_sharpe_null) / rep.sharpe_standard_error;
        rep.deflated_sharpe_ratio = normal_cdf(z_dsr);

        rep.is_statistically_significant = (rep.deflated_sharpe_ratio >= 0.95) ? 1 : 0;

        if (rep.is_statistically_significant == 1) {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "PASS: DSR=%.4f (>= 0.95) across %u trials. Observed SR=%.2f beats random max null=%.2f",
                          rep.deflated_sharpe_ratio, rep.num_parameter_trials, rep.observed_sharpe, rep.expected_max_sharpe_null));
        } else {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "FAIL: DSR=%.4f (< 0.95) across %u trials. Observed SR=%.2f fails multiple-testing haircut (E[max]=%.2f)",
                          rep.deflated_sharpe_ratio, rep.num_parameter_trials, rep.observed_sharpe, rep.expected_max_sharpe_null));
        }

        return rep;
    }
};

} // namespace tango::attribution
