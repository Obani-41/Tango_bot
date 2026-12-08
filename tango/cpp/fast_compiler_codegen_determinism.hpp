#pragma once

/**
 * ============================================================================
 * TANGO HFT NATIVE ACCELERATION ENGINE - PACKAGE 28
 * C++20/23 COMPILER CODEGEN, UNDEFINED BEHAVIOR (UB) & RUNTIME DETERMINISM
 * Ultra-Low Latency C++23 Header (Tier-1 Compiler Optimization & Safety).
 *
 * FEATURING:
 * 1. Strict-Aliasing & std::bit_cast Compliance:
 *    - Zero-copy buffer parsing via std::bit_cast and std::memcpy register lowers.
 *    - Guaranteed ZERO undefined behavior under -O3 and -fstrict-aliasing.
 * 2. Signed Integer Overflow & Arithmetic Saturation:
 *    - Fixed-point notional math (price_ticks * qty_lots) with __builtin_mul_overflow.
 *    - Prevents INT64_MAX overflow wrap-around into negative numbers.
 *    - Saturating arithmetic clamping to INT64_MAX / INT64_MIN.
 * 3. Zero-Overhead Exception & RTTI Elimination (-fno-exceptions -fno-rtti):
 *    - Value-or-error monadic error propagation via C++23 std::expected<T, E>.
 *    - Guaranteed zero stack-unwinding tables (.eh_frame) and zero typeinfo.
 * 4. Static Initialization Order Fiasco Elimination (constinit / consteval):
 *    - CRC32 table, hex lookup tables, powers-of-10 multipliers, and symbol hashes
 *      all generated at compile-time via consteval and locked via constinit.
 *    - Placed in .rodata; zero runtime startup latency and zero initialization races.
 * ============================================================================
 */

#include <cstdint>
#include <cstddef>
#include <cstring>
#include <bit>
#include <array>
#include <string_view>
#include <climits>
#include <type_traits>
#include <concepts>
#include <cmath>
#include <cfenv>
#include <expected>

namespace tango::determinism {

#if defined(__cpp_lib_byteswap) && __cpp_lib_byteswap >= 202110L
using std::byteswap;
#else
template<typename T>
constexpr T byteswap(T val) noexcept {
    if constexpr (sizeof(T) == 2) return static_cast<T>(__builtin_bswap16(static_cast<uint16_t>(val)));
    else if constexpr (sizeof(T) == 4) return static_cast<T>(__builtin_bswap32(static_cast<uint32_t>(val)));
    else if constexpr (sizeof(T) == 8) return static_cast<T>(__builtin_bswap64(static_cast<uint64_t>(val)));
    else return val;
}
#endif

// ============================================================================
// 1. STRICT-ALIASING & std::bit_cast / std::memcpy PACKET PARSER
// ============================================================================

#pragma pack(push, 1)
struct MarketDataWireHeader {
    uint16_t msg_type{0};      // 2B (0x01: AddOrder, 0x02: Trade, 0x03: BBO)
    uint16_t body_len{0};      // 2B
    uint32_t sequence_num{0};  // 4B
    uint64_t timestamp_ns{0};  // 8B
    uint64_t channel_id{0};    // 8B (Total: 24B)
};
#pragma pack(pop)
static_assert(sizeof(MarketDataWireHeader) == 24, "MarketDataWireHeader must be 24 bytes packed");
static_assert(std::is_trivially_copyable_v<MarketDataWireHeader>, "Header must be trivially copyable");

class ZeroCopyWireParser {
public:
    // C++20 std::bit_cast for fixed-size arrays: 100% strict-aliasing safe
    template<typename T, size_t N>
    [[nodiscard]] static constexpr T bit_cast_from_array(const uint8_t (&buf)[N]) noexcept {
        static_assert(sizeof(T) == N, "Buffer size must match struct size exactly");
        static_assert(std::is_trivially_copyable_v<T>, "Target must be trivially copyable");
        return std::bit_cast<T>(buf);
    }

    // Unaligned memory read via std::memcpy: lowers to single register load on x86_64
    template<typename T>
    [[nodiscard]] static T read_unaligned(const void* src) noexcept {
        static_assert(std::is_trivially_copyable_v<T>, "Target must be trivially copyable");
        T dest;
        std::memcpy(&dest, src, sizeof(T));
        return dest;
    }

    // Unaligned memory write via std::memcpy: lowers to single register store on x86_64
    template<typename T>
    static void write_unaligned(void* dest, const T& src) noexcept {
        static_assert(std::is_trivially_copyable_v<T>, "Source must be trivially copyable");
        std::memcpy(dest, &src, sizeof(T));
    }

    // Endianness & unaligned memory access: reads little-endian multi-byte integer safely under UBSan
    template<typename T>
    [[nodiscard]] static T read_unaligned_le(const void* src) noexcept {
        static_assert(std::is_trivially_copyable_v<T>, "Target must be trivially copyable");
        T val;
        std::memcpy(&val, src, sizeof(T));
        if constexpr (std::integral<T> && sizeof(T) > 1) {
            if constexpr (std::endian::native == std::endian::big) {
                return byteswap(val);
            }
        }
        return val;
    }

    // Endianness & unaligned memory access: reads big-endian (network byte order) integer safely under UBSan
    template<typename T>
    [[nodiscard]] static T read_unaligned_be(const void* src) noexcept {
        static_assert(std::is_trivially_copyable_v<T>, "Target must be trivially copyable");
        T val;
        std::memcpy(&val, src, sizeof(T));
        if constexpr (std::integral<T> && sizeof(T) > 1) {
            if constexpr (std::endian::native == std::endian::little) {
                return byteswap(val);
            }
        }
        return val;
    }

    // Endianness & unaligned memory access: writes little-endian multi-byte integer safely
    template<typename T>
    static void write_unaligned_le(void* dest, T val) noexcept {
        static_assert(std::is_trivially_copyable_v<T>, "Source must be trivially copyable");
        if constexpr (std::integral<T> && sizeof(T) > 1) {
            if constexpr (std::endian::native == std::endian::big) {
                val = byteswap(val);
            }
        }
        std::memcpy(dest, &val, sizeof(T));
    }

    // Endianness & unaligned memory access: writes big-endian (network byte order) integer safely
    template<typename T>
    static void write_unaligned_be(void* dest, T val) noexcept {
        static_assert(std::is_trivially_copyable_v<T>, "Source must be trivially copyable");
        if constexpr (std::integral<T> && sizeof(T) > 1) {
            if constexpr (std::endian::native == std::endian::little) {
                val = byteswap(val);
            }
        }
        std::memcpy(dest, &val, sizeof(T));
    }
};


// ============================================================================
// 2. SIGNED INTEGER OVERFLOW & ARITHMETIC SATURATION SUITE
// ============================================================================

enum class MathErrorCode : uint8_t {
    OK = 0,
    MULTIPLICATION_OVERFLOW = 1,
    ADDITION_OVERFLOW = 2,
    SUBTRACTION_OVERFLOW = 3,
    NEGATIVE_LOT_SIZE = 4,
    NEGATIVE_PRICE_TICKS = 5,
    NOTIONAL_EXCEEDS_CAP = 6,
    NON_FINITE_FLOAT_VALUE = 7,
    CONVERSION_OVERFLOW = 8
};

class SaturatingArithmeticEngine {
public:
    // Safe multiplication returning std::expected to trap UB before it occurs
    [[nodiscard]] static std::expected<int64_t, MathErrorCode> safe_multiply_ticks(
        int64_t price_ticks,
        int64_t qty_lots
    ) noexcept {
        if (price_ticks < 0) [[unlikely]] {
            return std::unexpected(MathErrorCode::NEGATIVE_PRICE_TICKS);
        }
        if (qty_lots < 0) [[unlikely]] {
            return std::unexpected(MathErrorCode::NEGATIVE_LOT_SIZE);
        }
        int64_t notional = 0;
        if (__builtin_mul_overflow(price_ticks, qty_lots, &notional)) [[unlikely]] {
            return std::unexpected(MathErrorCode::MULTIPLICATION_OVERFLOW);
        }
        return notional;
    }

    // Arithmetic saturation: clamps to INT64_MAX rather than wrapping into negative numbers
    [[nodiscard]] static constexpr int64_t saturating_multiply_ticks(
        int64_t price_ticks,
        int64_t qty_lots
    ) noexcept {
        if (price_ticks == 0 || qty_lots == 0) return 0;
        int64_t notional = 0;
        if (__builtin_mul_overflow(price_ticks, qty_lots, &notional)) [[unlikely]] {
            return ((price_ticks > 0 && qty_lots > 0) || (price_ticks < 0 && qty_lots < 0))
                ? INT64_MAX : INT64_MIN;
        }
        return notional;
    }

    // Safe addition returning std::expected
    [[nodiscard]] static std::expected<int64_t, MathErrorCode> safe_add_ticks(
        int64_t a,
        int64_t b
    ) noexcept {
        int64_t res = 0;
        if (__builtin_add_overflow(a, b, &res)) [[unlikely]] {
            return std::unexpected(MathErrorCode::ADDITION_OVERFLOW);
        }
        return res;
    }

    // Saturating addition clamping to INT64_MAX / INT64_MIN
    [[nodiscard]] static constexpr int64_t saturating_add_ticks(
        int64_t a,
        int64_t b
    ) noexcept {
        int64_t res = 0;
        if (__builtin_add_overflow(a, b, &res)) [[unlikely]] {
            return (a > 0) ? INT64_MAX : INT64_MIN;
        }
        return res;
    }
};


// ============================================================================
// 3. FLOATING-POINT ENVIRONMENT (fenv.h) & NaN / INF PROPAGATION GUARD
// ============================================================================

class SafeFloatingPointConverter {
public:
    // Strictly asserts std::isfinite(val) before casting double indicator output
    // to fixed-point int64_t ticks/lots—preventing NaN or Inf from casting to INT64_MIN
    // (-9223372036854775808) and submitting a catastrophic maximum-size short order.
    [[nodiscard]] static std::expected<int64_t, MathErrorCode> double_to_ticks(
        double val,
        double scale = 100.0 // e.g. 100 ticks per unit
    ) noexcept {
        if (!std::isfinite(val)) [[unlikely]] {
            return std::unexpected(MathErrorCode::NON_FINITE_FLOAT_VALUE);
        }
        if (val < 0.0) [[unlikely]] {
            return std::unexpected(MathErrorCode::NEGATIVE_PRICE_TICKS);
        }
        double scaled = val * scale + 0.5;
        if (scaled >= static_cast<double>(INT64_MAX)) [[unlikely]] {
            return std::unexpected(MathErrorCode::CONVERSION_OVERFLOW);
        }
        return static_cast<int64_t>(scaled);
    }

    [[nodiscard]] static std::expected<int64_t, MathErrorCode> double_to_lots(
        double qty,
        double scale = 1000.0 // e.g. 1000 lots per unit
    ) noexcept {
        if (!std::isfinite(qty)) [[unlikely]] {
            return std::unexpected(MathErrorCode::NON_FINITE_FLOAT_VALUE);
        }
        if (qty < 0.0) [[unlikely]] {
            return std::unexpected(MathErrorCode::NEGATIVE_LOT_SIZE);
        }
        double scaled = qty * scale + 0.5;
        if (scaled >= static_cast<double>(INT64_MAX)) [[unlikely]] {
            return std::unexpected(MathErrorCode::CONVERSION_OVERFLOW);
        }
        return static_cast<int64_t>(scaled);
    }

    // Saturating conversion: guarantees NaN or Inf never yields INT64_MIN
    [[nodiscard]] static int64_t saturating_double_to_ticks(
        double val,
        double scale = 100.0
    ) noexcept {
        if (std::isnan(val)) [[unlikely]] return 0; // Trapped NaN
        if (std::isinf(val)) [[unlikely]] return (val > 0.0) ? INT64_MAX : 0;
        if (val <= 0.0) return 0;
        double scaled = val * scale + 0.5;
        if (scaled >= static_cast<double>(INT64_MAX)) return INT64_MAX;
        return static_cast<int64_t>(scaled);
    }
};


// ============================================================================
// 3. ZERO-OVERHEAD EXCEPTION & RTTI ELIMINATION (-fno-exceptions -fno-rtti)
// ============================================================================

enum class ExecutionErrorCode : uint8_t {
    SUCCESS = 0,
    HEADER_CORRUPTED = 1,
    UNSUPPORTED_MSG_TYPE = 2,
    FAT_FINGER_OVERFLOW = 3,
    MAX_NOTIONAL_BREACH = 4,
    STRICT_ALIASING_MISMATCH = 5
};

struct ExecutionOutcome {
    uint64_t client_order_id{0};
    int64_t  executed_notional_ticks{0};
    uint64_t ack_timestamp_ns{0};
};

class DeterministicExecutionCore {
public:
    static constexpr int64_t MAX_ALLOWED_NOTIONAL_TICKS = 10'000'000'000'000LL; // 10T ticks cap

    // Zero-exception, branch-predicted execution pipeline using std::expected
    [[nodiscard]] static std::expected<ExecutionOutcome, ExecutionErrorCode> execute_inbound_order(
        const uint8_t* wire_buffer,
        size_t buffer_len,
        uint64_t order_id,
        int64_t price_ticks,
        int64_t qty_lots,
        uint64_t now_ns
    ) noexcept {
        if (!wire_buffer || buffer_len < sizeof(MarketDataWireHeader)) [[unlikely]] {
            return std::unexpected(ExecutionErrorCode::HEADER_CORRUPTED);
        }

        // Strict-aliasing safe header decode
        auto header = ZeroCopyWireParser::read_unaligned<MarketDataWireHeader>(wire_buffer);
        if (header.msg_type != 0x01 && header.msg_type != 0x02) [[unlikely]] {
            return std::unexpected(ExecutionErrorCode::UNSUPPORTED_MSG_TYPE);
        }

        // Signed overflow protected notional math
        auto notional_res = SaturatingArithmeticEngine::safe_multiply_ticks(price_ticks, qty_lots);
        if (!notional_res.has_value()) [[unlikely]] {
            return std::unexpected(ExecutionErrorCode::FAT_FINGER_OVERFLOW);
        }

        int64_t notional = *notional_res;
        if (notional > MAX_ALLOWED_NOTIONAL_TICKS) [[unlikely]] {
            return std::unexpected(ExecutionErrorCode::MAX_NOTIONAL_BREACH);
        }

        ExecutionOutcome outcome{};
        outcome.client_order_id = order_id;
        outcome.executed_notional_ticks = notional;
        outcome.ack_timestamp_ns = now_ns;
        return outcome;
    }
};


// ============================================================================
// 4. STATIC INITIALIZATION ORDER FIASCO ELIMINATION (constinit / consteval)
// ============================================================================

namespace tables {

// Consteval Generator 1: CRC32 IEEE 802.3 Lookup Table
consteval std::array<uint32_t, 256> generate_crc32_table() noexcept {
    std::array<uint32_t, 256> table{};
    for (uint32_t i = 0; i < 256; ++i) {
        uint32_t c = i;
        for (int k = 0; k < 8; ++k) {
            c = (c & 1) ? (0xEDB88320U ^ (c >> 1)) : (c >> 1);
        }
        table[i] = c;
    }
    return table;
}

// Consteval Generator 2: Decimal Multipliers (Powers of 10 for Fixed-Point Scaling)
consteval std::array<int64_t, 19> generate_powers_of_10() noexcept {
    std::array<int64_t, 19> table{};
    int64_t p = 1;
    for (size_t i = 0; i < 19; ++i) {
        table[i] = p;
        if (i < 18) {
            p *= 10;
        }
    }
    return table;
}

// Consteval Generator 3: Hexadecimal Lowercase Encode LUT
consteval std::array<char, 16> generate_hex_lut() noexcept {
    std::array<char, 16> lut{};
    const char* chars = "0123456789abcdef";
    for (size_t i = 0; i < 16; ++i) {
        lut[i] = chars[i];
    }
    return lut;
}

// Consteval Generator 4: Hexadecimal Byte Decode LUT
consteval std::array<uint8_t, 256> generate_hex_decode_lut() noexcept {
    std::array<uint8_t, 256> lut{};
    for (size_t i = 0; i < 256; ++i) lut[i] = 0xFF; // Invalid marker
    for (char c = '0'; c <= '9'; ++c) lut[static_cast<uint8_t>(c)] = static_cast<uint8_t>(c - '0');
    for (char c = 'a'; c <= 'f'; ++c) lut[static_cast<uint8_t>(c)] = static_cast<uint8_t>(10 + (c - 'a'));
    for (char c = 'A'; c <= 'F'; ++c) lut[static_cast<uint8_t>(c)] = static_cast<uint8_t>(10 + (c - 'A'));
    return lut;
}

// Consteval Generator 5: FNV-1a 64-bit Symbol Hash
consteval uint64_t fnv1a_hash_64(std::string_view str) noexcept {
    uint64_t hash = 14695981039346656037ULL;
    for (char c : str) {
        hash ^= static_cast<uint8_t>(c);
        hash *= 1099511628211ULL;
    }
    return hash;
}

// Constant-initialized static lookup tables: guaranteed in .rodata with 0 runtime init
constinit const auto CRC32_TABLE = generate_crc32_table();
constinit const auto POWERS_OF_10 = generate_powers_of_10();
constinit const auto HEX_ENCODE = generate_hex_lut();
constinit const auto HEX_DECODE = generate_hex_decode_lut();

// Compile-time canonical symbol hashes
constexpr uint64_t HASH_BTC_USDT = fnv1a_hash_64("BTC/USDT");
constexpr uint64_t HASH_ETH_USDT = fnv1a_hash_64("ETH/USDT");
constexpr uint64_t HASH_SOL_USDT = fnv1a_hash_64("SOL/USDT");
constexpr uint64_t HASH_BTC_USD  = fnv1a_hash_64("BTC/USD");
constexpr uint64_t HASH_ETH_USD  = fnv1a_hash_64("ETH/USD");

} // namespace tables

} // namespace tango::determinism
