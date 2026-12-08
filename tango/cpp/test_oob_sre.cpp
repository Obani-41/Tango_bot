#include "fast_oob_sre.hpp"
#include <iostream>
#include <cassert>
#include <cmath>
#include <vector>

using namespace tango::sre;

void test_slo_burn_rate_evaluation() {
    std::cout << "[TEST 1] Google SRE Multi-Window Multi-Burn-Rate Evaluator...\n";

    // 1. Tick latency SLO: 99.95% of ticks < 100 us. Total 1,000,000 ticks, 100 breaches (99.99% compliance)
    // 1h: 50,000 ticks, 2 breaches -> burn rate = (2/50,000) / 0.0005 = 0.08x (HEALTHY)
    auto m1 = SloBurnRateCalculator::evaluate_slo(
        "tick_latency_under_100us", 99.95,
        1000000, 100,
        50000, 2,
        200000, 15
    );

    std::cout << "  [Healthy] SLI=" << m1.observed_sli_pct << "%, Remaining=" << m1.remaining_budget_pct
              << "%, Burn1h=" << m1.burn_rate_1h << "x, Alert=" << static_cast<int>(m1.alert_level) << "\n";
    assert(m1.alert_level == SloAlertLevel::HEALTHY);
    assert(m1.remaining_budget_pct > 70.0);
    assert(m1.burn_rate_1h < 1.0);

    // 2. Critical Burn Rate: 1h burn rate >= 14.4x (e.g. 50,000 ticks, 400 breaches -> (400/50,000)/0.0005 = 16.0x)
    auto m2 = SloBurnRateCalculator::evaluate_slo(
        "order_ack_latency_under_25ms", 99.99,
        100000, 50,
        10000, 20, // (20 / 10,000) / 0.0001 = 20.0x burn rate
        30000, 40
    );

    std::cout << "  [Critical] SLI=" << m2.observed_sli_pct << "%, Remaining=" << m2.remaining_budget_pct
              << "%, Burn1h=" << m2.burn_rate_1h << "x, Alert=" << static_cast<int>(m2.alert_level) << "\n";
    assert(m2.alert_level == SloAlertLevel::CRITICAL_PAGE);
    assert(m2.burn_rate_1h >= 14.4);

    // 3. High Ticket Burn Rate: 6h burn rate >= 6.0x (e.g. 60,000 ticks, 180 breaches on 99.95% SLO -> (180/60000)/0.0005 = 6.0x)
    auto m3 = SloBurnRateCalculator::evaluate_slo(
        "feed_integrity_gapless", 99.95,
        200000, 250,
        10000, 10,  // 1h burn: (10/10000)/0.0005 = 2.0x (< 14.4x)
        60000, 210  // 6h burn: (210/60000)/0.0005 = 7.0x (>= 6.0x)
    );

    std::cout << "  [High Ticket] SLI=" << m3.observed_sli_pct << "%, Remaining=" << m3.remaining_budget_pct
              << "%, Burn6h=" << m3.burn_rate_6h << "x, Alert=" << static_cast<int>(m3.alert_level) << "\n";
    assert(m3.alert_level == SloAlertLevel::HIGH_TICKET);

    std::cout << "[PASS] Google SRE Multi-Window Multi-Burn-Rate Evaluator verified.\n";
}

void test_binary_wal_extraction() {
    std::cout << "[TEST 2] Binary WAL Forensic Extractor (Last 5 Minutes)...\n";

    const size_t total_frames = 1000;
    std::vector<BinaryWalFrame> frames(total_frames);
    uint64_t base_ts = 1000000000000ULL; // 1000 seconds in ns

    for (size_t i = 0; i < total_frames; ++i) {
        frames[i].sequence_id = 5000 + i;
        frames[i].timestamp_ns = base_ts + (i * 1000000000ULL); // 1 frame per second
        frames[i].record_type = (i % 4) + 1;
        frames[i].payload_len = 64;
    }

    uint64_t current_ts = base_ts + (total_frames * 1000000000ULL);
    uint64_t window_5min = 300; // 300 seconds

    auto rep = BinaryWalForensicExtractor::extract_recent_wal(
        frames.data(), total_frames, window_5min, current_ts
    );

    std::cout << "  Scanned: " << rep.frames_scanned << ", Extracted: " << rep.frames_extracted
              << " (seq " << rep.start_seq << ".." << rep.end_seq << "), Continuous=" << rep.is_hash_chain_valid << "\n";

    assert(rep.frames_extracted == 300);
    assert(rep.is_hash_chain_valid == 1);
    assert(rep.start_seq == 5000 + (total_frames - 300));
    assert(rep.end_seq == 5000 + total_frames - 1);

    std::cout << "[PASS] Binary WAL Forensic Extractor verified.\n";
}

void test_air_gapped_oob_kill_protocol() {
    std::cout << "[TEST 3] Air-Gapped Out-of-Band Emergency Kill Protocol...\n";

    const char* psk = "TANGO_SOVEREIGN_OOB_KILL_PSK_SECURE_999";
    uint64_t now_ns = 1700000000000000000ULL;

    // Case 1: Valid authorized request within 5 seconds skew
    auto v1 = AirGappedOobKillProtocol::verify_request(
        psk, psk, now_ns - 5000000000ULL, now_ns, "BINANCE_FUTURES", "DELETE_ALL_ORDERS_CLOSE_POSITIONS"
    );
    std::cout << "  Case 1 (Fresh PSK): Auth=" << v1.is_authorized << ", Replay=" << v1.is_replay_rejected << "\n";
    assert(v1.is_authorized == 1);
    assert(v1.is_replay_rejected == 0);

    // Case 2: Replay attack (request timestamp 45 seconds old > 30s limit)
    auto v2 = AirGappedOobKillProtocol::verify_request(
        psk, psk, now_ns - 45000000000ULL, now_ns, "BINANCE_FUTURES", "DELETE_ALL_ORDERS_CLOSE_POSITIONS"
    );
    std::cout << "  Case 2 (45s Stale Nonce): Auth=" << v2.is_authorized << ", Replay=" << v2.is_replay_rejected << "\n";
    assert(v2.is_authorized == 0);
    assert(v2.is_replay_rejected == 1);

    // Case 3: Invalid token
    auto v3 = AirGappedOobKillProtocol::verify_request(
        psk, "MALICIOUS_FORGED_TOKEN", now_ns - 1000000000ULL, now_ns, "BYBIT", "DELETE_ALL"
    );
    std::cout << "  Case 3 (Forged Token): Auth=" << v3.is_authorized << ", Replay=" << v3.is_replay_rejected << "\n";
    assert(v3.is_authorized == 0);
    assert(v3.is_replay_rejected == 0);

    std::cout << "[PASS] Air-Gapped Out-of-Band Emergency Kill Protocol verified.\n";
}

int main() {
    std::cout << "==========================================================\n";
    std::cout << "RUNNING TANGO PACKAGE 38 NATIVE SRE & OOB KILL SUITE\n";
    std::cout << "==========================================================\n";

    test_slo_burn_rate_evaluation();
    test_binary_wal_extraction();
    test_air_gapped_oob_kill_protocol();

    std::cout << "==========================================================\n";
    std::cout << "ALL PACKAGE 38 NATIVE TESTS PASSED WITH 100% INTEGRITY!\n";
    std::cout << "==========================================================\n";

    return 0;
}
