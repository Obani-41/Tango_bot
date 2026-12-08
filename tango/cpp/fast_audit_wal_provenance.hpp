#ifndef TANGO_FAST_AUDIT_WAL_PROVENANCE_HPP
#define TANGO_FAST_AUDIT_WAL_PROVENANCE_HPP

/**
 * ============================================================================
 * TANGO HFT NATIVE ACCELERATION ENGINE - PACKAGE 25
 * TAMPER-EVIDENT AUDIT WAL & DECISION PROVENANCE FORENSICS ENGINE
 * Ultra-Low Latency C++20 Header (Tier-1 Regulatory Compliance & MiFID II).
 *
 * FEATURING:
 * 1. Hash-Chained Binary Write-Ahead Log (Merkle / SHA-256 Event Chain):
 *    - Every record embeds SHA-256 hash of previous record (H_n = SHA256(H_{n-1} || payload_n)).
 *    - Cryptographically proves zero trades, risk overrides, or timestamps were altered post-hoc.
 *    - Linear cryptographic integrity verification (detects exact tampered sequence index).
 * 2. Full Decision Provenance Capture:
 *    - Emits 64-byte aligned DecisionProvenanceRecord for every emitted order.
 *    - Records exact input feature vector: Top-5 bid/ask depth, OBI, micro-price, VPIN,
 *      autocorrelation, lead BTC momentum, risk margin %, and model confidence score.
 *    - Enables mathematical post-trade reconstruction of every trading decision.
 * ============================================================================
 */

#include <cstdint>
#include <cstddef>
#include <cstring>
#include <array>
#include <vector>
#include <string>
#include <algorithm>
#include <openssl/evp.h>

namespace tango::audit {

// Standard Audit Event Types
enum class WalEventType : uint8_t {
    GENESIS = 0,
    ORDER_SUBMITTED = 1,
    ORDER_CANCELED = 2,
    ORDER_FILLED = 3,
    RISK_OVERRIDE = 4,
    MAKER_REBATE = 5,
    TAKER_FEE = 6,
    FUNDING_PAYMENT = 7,
    EMERGENCY_HALT = 8
};

#pragma pack(push, 1)
struct WalRecordHeader {
    uint64_t sequence_id{0};
    uint64_t timestamp_ns{0};
    uint8_t  event_type{0};
    uint8_t  reserved[3]{0, 0, 0};
    uint32_t payload_len{0};
    uint8_t  prev_hash[32]{0};
    uint8_t  record_hash[32]{0};
};
#pragma pack(pop)

static_assert(sizeof(WalRecordHeader) == 88, "WalRecordHeader must be exactly 88 bytes packed");

struct WalEntry {
    WalRecordHeader header;
    std::vector<uint8_t> payload;
};

class TamperEvidentWal {
public:
    TamperEvidentWal() noexcept : current_sequence_(0) {
        // Genesis block: prev_hash is all zeroes
        std::memset(current_prev_hash_.data(), 0, 32);
    }

    /**
     * Appends an event to the hash-chained WAL.
     * Computes H_n = SHA256(H_{n-1} || sequence || timestamp || event_type || payload).
     */
    size_t append_record(
        WalEventType event_type,
        const void* payload_data,
        size_t payload_len,
        uint64_t timestamp_ns
    ) noexcept {
        WalEntry entry;
        entry.header.sequence_id = current_sequence_;
        entry.header.timestamp_ns = timestamp_ns;
        entry.header.event_type = static_cast<uint8_t>(event_type);
        entry.header.payload_len = static_cast<uint32_t>(payload_len);
        std::memcpy(entry.header.prev_hash, current_prev_hash_.data(), 32);

        if (payload_data && payload_len > 0) {
            entry.payload.resize(payload_len);
            std::memcpy(entry.payload.data(), payload_data, payload_len);
        }

        // Calculate SHA-256 hash: H_n = SHA256(prev_hash || sequence || ts || event || payload)
        compute_record_hash(entry.header, entry.payload.data(), entry.payload.size(), entry.header.record_hash);

        // Update current prev_hash
        std::memcpy(current_prev_hash_.data(), entry.header.record_hash, 32);
        current_sequence_++;

        entries_.push_back(std::move(entry));
        return current_sequence_ - 1;
    }

    /**
     * Cryptographically verifies the entire hash chain from Genesis to tip.
     * Returns true if 100% valid.
     * If tampered, returns false and outputs the sequence number of the violated record.
     */
    bool verify_integrity(size_t* out_tampered_seq = nullptr) const noexcept {
        if (entries_.empty()) return true;

        std::array<uint8_t, 32> expected_prev_hash{};
        expected_prev_hash.fill(0);

        for (size_t i = 0; i < entries_.size(); ++i) {
            const auto& entry = entries_[i];

            // 1. Verify sequence order
            if (entry.header.sequence_id != i) {
                if (out_tampered_seq) *out_tampered_seq = i;
                return false;
            }

            // 2. Verify prev_hash link
            if (std::memcmp(entry.header.prev_hash, expected_prev_hash.data(), 32) != 0) {
                if (out_tampered_seq) *out_tampered_seq = i;
                return false;
            }

            // 3. Re-compute record hash and verify
            uint8_t computed_hash[32];
            compute_record_hash(entry.header, entry.payload.data(), entry.payload.size(), computed_hash);

            if (std::memcmp(entry.header.record_hash, computed_hash, 32) != 0) {
                if (out_tampered_seq) *out_tampered_seq = i;
                return false;
            }

            // Advance expected_prev_hash
            std::memcpy(expected_prev_hash.data(), entry.header.record_hash, 32);
        }

        return true;
    }

    /**
     * For adversarial and audit testing: deliberately corrupts a byte in a historical record
     * to verify that the cryptographic verification catches the breach.
     */
    bool tamper_record(size_t sequence_id, uint8_t byte_val) noexcept {
        if (sequence_id >= entries_.size()) return false;
        if (!entries_[sequence_id].payload.empty()) {
            entries_[sequence_id].payload[0] ^= byte_val;
        } else {
            entries_[sequence_id].header.timestamp_ns ^= static_cast<uint64_t>(byte_val);
        }
        return true;
    }

    size_t record_count() const noexcept { return entries_.size(); }
    const WalEntry& get_entry(size_t idx) const { return entries_[idx]; }

    void get_tip_hash(uint8_t out_hash[32]) const noexcept {
        std::memcpy(out_hash, current_prev_hash_.data(), 32);
    }

    std::string get_tip_hash_hex() const {
        static constexpr char hex_chars[] = "0123456789abcdef";
        std::string s;
        s.reserve(64);
        for (size_t i = 0; i < 32; ++i) {
            uint8_t b = current_prev_hash_[i];
            s.push_back(hex_chars[(b >> 4) & 0x0F]);
            s.push_back(hex_chars[b & 0x0F]);
        }
        return s;
    }

private:
    static void compute_record_hash(
        const WalRecordHeader& header,
        const uint8_t* payload,
        size_t payload_len,
        uint8_t out_hash[32]
    ) noexcept {
        EVP_MD_CTX* ctx = EVP_MD_CTX_new();
        if (ctx) {
            EVP_DigestInit_ex(ctx, EVP_sha256(), nullptr);
            EVP_DigestUpdate(ctx, header.prev_hash, 32);
            EVP_DigestUpdate(ctx, &header.sequence_id, sizeof(header.sequence_id));
            EVP_DigestUpdate(ctx, &header.timestamp_ns, sizeof(header.timestamp_ns));
            EVP_DigestUpdate(ctx, &header.event_type, sizeof(header.event_type));
            EVP_DigestUpdate(ctx, &header.payload_len, sizeof(header.payload_len));
            if (payload && payload_len > 0) {
                EVP_DigestUpdate(ctx, payload, payload_len);
            }
            unsigned int md_len = 32;
            EVP_DigestFinal_ex(ctx, out_hash, &md_len);
            EVP_MD_CTX_free(ctx);
        }
    }

    uint64_t current_sequence_;
    std::array<uint8_t, 32> current_prev_hash_;
    std::vector<WalEntry> entries_;
};

// ============================================================================
// 2. Full Decision Provenance Capture
// ============================================================================
struct alignas(64) DecisionProvenanceRecord {
    uint64_t client_order_id{0};
    uint64_t timestamp_ns{0};
    double   top5_bids[5]{0.0};
    double   top5_bid_qtys[5]{0.0};
    double   top5_asks[5]{0.0};
    double   top5_ask_qtys[5]{0.0};
    double   micro_price{0.0};
    double   order_book_imbalance{0.0};
    double   vpin{0.0};
    double   trade_autocorrelation{0.0};
    double   lead_btc_momentum_pct{0.0};
    double   risk_margin_utilization_pct{0.0};
    double   model_confidence_score{0.0};
    int32_t  order_side{0}; // +1 BUY, -1 SELL
    double   order_price{0.0};
    double   order_qty{0.0};
    char     strategy_id[16]{0};
};

static_assert(sizeof(DecisionProvenanceRecord) == 320, "DecisionProvenanceRecord must be 320 bytes aligned to 64 bytes");

class ProvenanceLogger {
public:
    static DecisionProvenanceRecord create_provenance(
        uint64_t order_id,
        uint64_t ts_ns,
        const double bids[5],
        const double bid_qtys[5],
        const double asks[5],
        const double ask_qtys[5],
        double micro_price,
        double obi,
        double vpin,
        double autocorr,
        double btc_mom,
        double margin_pct,
        double model_score,
        int32_t side,
        double price,
        double qty,
        const char* strategy_id
    ) noexcept {
        DecisionProvenanceRecord rec;
        rec.client_order_id = order_id;
        rec.timestamp_ns = ts_ns;
        if (bids) std::memcpy(rec.top5_bids, bids, sizeof(rec.top5_bids));
        if (bid_qtys) std::memcpy(rec.top5_bid_qtys, bid_qtys, sizeof(rec.top5_bid_qtys));
        if (asks) std::memcpy(rec.top5_asks, asks, sizeof(rec.top5_asks));
        if (ask_qtys) std::memcpy(rec.top5_ask_qtys, ask_qtys, sizeof(rec.top5_ask_qtys));
        rec.micro_price = micro_price;
        rec.order_book_imbalance = obi;
        rec.vpin = vpin;
        rec.trade_autocorrelation = autocorr;
        rec.lead_btc_momentum_pct = btc_mom;
        rec.risk_margin_utilization_pct = margin_pct;
        rec.model_confidence_score = model_score;
        rec.order_side = side;
        rec.order_price = price;
        rec.order_qty = qty;
        if (strategy_id) {
            std::strncpy(rec.strategy_id, strategy_id, sizeof(rec.strategy_id) - 1);
        }
        return rec;
    }
};

} // namespace tango::audit

#endif // TANGO_FAST_AUDIT_WAL_PROVENANCE_HPP
