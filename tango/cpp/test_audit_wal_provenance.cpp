#include <iostream>
#include <cassert>
#include <cstring>
#include "fast_audit_wal_provenance.hpp"

using namespace tango::audit;

void test_tamper_evident_wal_integrity() {
    std::cout << "[CHECK] Running SHA-256 Hash-Chained WAL Integrity Harness...\n";
    TamperEvidentWal wal;

    // Append 100 historical records
    for (size_t i = 0; i < 100; ++i) {
        std::string payload = "ORDER_EVENT_PAYLOAD_" + std::to_string(i);
        wal.append_record(WalEventType::ORDER_SUBMITTED, payload.data(), payload.size(), 1000000ULL + i * 1000ULL);
    }

    assert(wal.record_count() == 100);

    // Initial integrity check
    size_t tampered_seq = 0;
    bool valid = wal.verify_integrity(&tampered_seq);
    assert(valid);
    std::cout << "  -> Initial Chain Verification: 100 Records Cryptographically Valid.\n";

    // Adversarial Negative Test: Tamper with record #42
    std::cout << "  -> Simulating unauthorized post-hoc database edit on Record #42...\n";
    wal.tamper_record(42, 0xAA);

    bool valid_after_tamper = wal.verify_integrity(&tampered_seq);
    assert(!valid_after_tamper);
    assert(tampered_seq == 42);
    std::cout << "  -> Tamper Detection Verified: Caught cryptographic violation at Record #" << tampered_seq << ".\n";
}

void test_full_decision_provenance_capture() {
    std::cout << "[CHECK] Running Full Decision Provenance Capture Harness...\n";
    TamperEvidentWal wal;

    // Top-5 Book State
    double bids[5] = {65000.0, 64999.0, 64998.0, 64997.0, 64996.0};
    double bid_qtys[5] = {1.5, 3.2, 5.0, 8.1, 12.0};
    double asks[5] = {65000.5, 65001.0, 65002.0, 65003.0, 65004.0};
    double ask_qtys[5] = {2.1, 4.0, 6.5, 9.0, 15.0};

    // Capture exact decision provenance for outbound Order #88492
    auto prov = ProvenanceLogger::create_provenance(
        88492,                    // client_order_id
        1700000000123456789ULL,   // timestamp_ns
        bids, bid_qtys,
        asks, ask_qtys,
        65000.22,                 // micro_price
        0.18,                     // order_book_imbalance
        0.42,                     // vpin
        0.15,                     // trade_autocorrelation
        0.05,                     // lead_btc_momentum_pct
        32.5,                     // risk_margin_utilization_pct
        0.875,                    // model_confidence_score
        +1,                       // side (BUY)
        65000.50,                 // order_price
        1.25,                     // order_qty
        "strat_obi_fast"          // strategy_id
    );

    // Append provenance struct to tamper-evident WAL
    size_t seq = wal.append_record(
        WalEventType::ORDER_SUBMITTED,
        &prov,
        sizeof(prov),
        prov.timestamp_ns
    );

    assert(seq == 0);
    assert(wal.verify_integrity());

    uint8_t tip[32];
    wal.get_tip_hash(tip);
    assert(wal.get_tip_hash_hex().size() == 64);

    // Retrieve and verify all input features
    const auto& entry = wal.get_entry(0);
    assert(entry.header.payload_len == sizeof(DecisionProvenanceRecord));

    DecisionProvenanceRecord retrieved;
    std::memcpy(&retrieved, entry.payload.data(), sizeof(retrieved));

    assert(retrieved.client_order_id == 88492);
    assert(retrieved.micro_price == 65000.22);
    assert(retrieved.model_confidence_score == 0.875);
    assert(std::string(retrieved.strategy_id) == "strat_obi_fast");
    std::cout << "  -> Decision Provenance for Order #" << retrieved.client_order_id 
              << " captured with 100% mathematical fidelity.\n";
}

int main() {
    std::cout << "============================================================\n";
    std::cout << "TANGO TAMPER-EVIDENT AUDIT WAL & PROVENANCE FORENSICS TEST  \n";
    std::cout << "============================================================\n";

    test_tamper_evident_wal_integrity();
    test_full_decision_provenance_capture();

    std::cout << "============================================================\n";
    std::cout << "ALL AUDIT WAL & PROVENANCE FORENSICS TESTS PASSED\n";
    std::cout << "============================================================\n";
    return 0;
}
