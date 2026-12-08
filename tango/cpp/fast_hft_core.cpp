/**
 * TANGO HFT NATIVE ACCELERATION ENGINE
 * Ultra-Low Latency C++20 Implementation.
 */

#include "fast_hft_core.h"
#include "fast_shadow_matcher.hpp"
#include "fast_async_logger.hpp"
#include "fast_feed_arbitrator.hpp"
#include "fast_shm_market_snapshot.hpp"
#include "fast_institutional_risk.hpp"
#include "fast_transport.hpp"
#include "fast_precision_time.hpp"
#include "fast_ipc_watchdog.hpp"
#include "fast_tca.hpp"
#include "fast_formal_dst.hpp"
#include "fast_microarchitecture.hpp"
#include "fast_concurrency_hygiene.hpp"
#include "fast_adversarial_forensics.hpp"
#include "fast_enclave_signer.hpp"
#include "fast_governance_drift.hpp"
#include "fast_chaos_resilience.hpp"
#include "fast_formal_verification.hpp"
#include "fast_numa_hardware_physics.hpp"
#include "fast_wire_protocol_framing.hpp"
#include "fast_microstructure_toxicity.hpp"
#include "fast_audit_wal_provenance.hpp"
#include "fast_game_day_readiness.hpp"
#include "fast_submicro_silicon_physics.hpp"
#include "fast_compiler_codegen_determinism.hpp"
#include "fast_python_hybrid_boundary.hpp"
#include "fast_multivenue_clearing_collateral.hpp"
#include "fast_signal_integrity_robustness.hpp"
#include "fast_kernel_bypass_wire_physics.hpp"
#include "fast_baremetal_silicon_determinism.hpp"
#include "fast_supply_chain_attestation.hpp"
#include "fast_market_surveillance_compliance.hpp"
#include "fast_quant_attribution_stress.hpp"
#include "fast_oob_sre.hpp"
#include "fast_master_institutional_signoff.hpp"
#include "fast_exchange_protocol_edge_cases.hpp"
#include "fast_portfolio_margin_accounting.hpp"
#include <chrono>
#include <cmath>
#include <vector>
#include <array>
#include <atomic>
#include <algorithm>
#include <mutex>
#include <cstdio>
#include <cstring>
#include <csignal>
#include <openssl/evp.h>

#if defined(__x86_64__) || defined(_M_X64)
#include <xmmintrin.h>
#include <pmmintrin.h>
#elif defined(__aarch64__)
#include <arm_neon.h>
#endif

// Micro-Architectural & Signal Initialization:
// 1. Explicitly ignore SIGPIPE at library load time so broken sockets never terminate process.
// 2. Enable SSE/AVX Flush-to-Zero (FTZ) and Denormals-Are-Zero (DAZ) to eliminate 100-cycle microcode assists.
namespace {
    struct FastMicroArchInitializer {
        FastMicroArchInitializer() {
#ifdef SIGPIPE
            std::signal(SIGPIPE, SIG_IGN);
#endif
#if defined(__x86_64__) || defined(_M_X64)
            _MM_SET_FLUSH_ZERO_MODE(_MM_FLUSH_ZERO_ON);
            _MM_SET_DENORMALS_ZERO_MODE(_MM_DENORMALS_ZERO_ON);
#elif defined(__aarch64__)
            uint64_t fpcr;
            asm volatile("mrs %0, fpcr" : "=r"(fpcr));
            fpcr |= (1ULL << 24); // FZ bit: flush denormals to zero
            asm volatile("msr fpcr, %0" :: "r"(fpcr));
#endif
        }
    };
    static FastMicroArchInitializer s_arch_init;
}

// Nanosecond clock alias
using Clock = std::chrono::steady_clock;

HFT_EXPORT double fast_micro_price(
    double best_bid_price,
    double best_bid_qty,
    double best_ask_price,
    double best_ask_qty
) {
    const double total_qty = best_bid_qty + best_ask_qty;
    if (HFT_UNLIKELY(total_qty <= 0.0)) {
        return (best_bid_price + best_ask_price) * 0.5;
    }
    // (Q_bid * P_ask + Q_ask * P_bid) / (Q_bid + Q_ask)
    return ((best_bid_qty * best_ask_price) + (best_ask_qty * best_bid_price)) / total_qty;
}

HFT_EXPORT double fast_order_book_imbalance(
    const double* bid_quantities,
    const double* ask_quantities,
    int depth
) {
    if (HFT_UNLIKELY(!bid_quantities || !ask_quantities || depth <= 0)) {
        return 0.0;
    }

    double bid_sum = 0.0;
    double ask_sum = 0.0;

    // Unroll loops for high ILP (Instruction Level Parallelism)
    int i = 0;
    for (; i <= depth - 4; i += 4) {
        bid_sum += bid_quantities[i] + bid_quantities[i + 1] + bid_quantities[i + 2] + bid_quantities[i + 3];
        ask_sum += ask_quantities[i] + ask_quantities[i + 1] + ask_quantities[i + 2] + ask_quantities[i + 3];
    }
    for (; i < depth; ++i) {
        bid_sum += bid_quantities[i];
        ask_sum += ask_quantities[i];
    }

    const double total_sum = bid_sum + ask_sum;
    if (HFT_UNLIKELY(total_sum <= 0.0)) {
        return 0.0;
    }

    return (bid_sum - ask_sum) / total_sum;
}

HFT_EXPORT void fast_avellaneda_stoikov(
    double mid_price,
    double inventory,
    double gamma,
    double sigma_sq,
    double half_spread,
    double* out_bid,
    double* out_ask,
    double* out_reservation
) {
    // Reservation price: r = mid - inventory * gamma * sigma_sq
    const double reservation = mid_price - (inventory * gamma * sigma_sq);
    if (out_reservation) *out_reservation = reservation;
    if (out_bid) *out_bid = reservation - half_spread;
    if (out_ask) *out_ask = reservation + half_spread;
}

HFT_EXPORT double fast_ewma_volatility(
    double prev_variance,
    double return_sq,
    double decay_lambda
) {
    if (HFT_UNLIKELY(decay_lambda <= 0.0 || decay_lambda >= 1.0)) {
        decay_lambda = 0.94;
    }
    return (decay_lambda * prev_variance) + ((1.0 - decay_lambda) * return_sq);
}

HFT_EXPORT int fast_adverse_selection_check(
    double micro_price,
    double mid_price,
    double threshold_bps
) {
    if (HFT_UNLIKELY(mid_price <= 0.0)) {
        return 0;
    }
    const double diff_bps = (std::abs(micro_price - mid_price) / mid_price) * 10000.0;
    return diff_bps >= threshold_bps ? 1 : 0;
}

HFT_EXPORT double fast_cross_arbitrage_spread(
    double bid_b,
    double ask_a,
    double fee_a_bps,
    double fee_b_bps
) {
    if (HFT_UNLIKELY(ask_a <= 0.0)) {
        return -9999.0;
    }
    const double gross_spread_bps = ((bid_b - ask_a) / ask_a) * 10000.0;
    return gross_spread_bps - (fee_a_bps + fee_b_bps);
}

HFT_EXPORT void fast_tick_momentum(
    const double* prices,
    int count,
    double* out_momentum_bps,
    int* out_streak
) {
    if (HFT_UNLIKELY(!prices || count < 2)) {
        if (out_momentum_bps) *out_momentum_bps = 0.0;
        if (out_streak) *out_streak = 0;
        return;
    }

    const double p_first = prices[0];
    const double p_last = prices[count - 1];
    double momentum_bps = 0.0;
    if (HFT_LIKELY(p_first > 0.0)) {
        momentum_bps = ((p_last - p_first) / p_first) * 10000.0;
    }

    int streak = 0;
    if (momentum_bps > 0.0) {
        for (int i = count - 1; i > 0; --i) {
            if (prices[i] >= prices[i - 1]) streak++;
            else break;
        }
    } else if (momentum_bps < 0.0) {
        for (int i = count - 1; i > 0; --i) {
            if (prices[i] <= prices[i - 1]) streak++;
            else break;
        }
    }

    if (out_momentum_bps) *out_momentum_bps = momentum_bps;
    if (out_streak) *out_streak = streak;
}

// Token Bucket State Structure (aligned to cache line)
struct alignas(64) FastTokenBucket {
    std::mutex mtx;
    double tokens{0.0};
    Clock::time_point last_refill;
    bool initialized{false};
};

static constexpr int MAX_FAST_BUCKETS = 16;
static std::array<FastTokenBucket, MAX_FAST_BUCKETS> g_buckets{};

HFT_EXPORT int fast_token_bucket_acquire(
    int bucket_id,
    double tokens_requested,
    double max_capacity,
    double refill_rate_per_sec,
    double* out_remaining_tokens
) {
    if (HFT_UNLIKELY(bucket_id < 0 || bucket_id >= MAX_FAST_BUCKETS)) {
        return 0;
    }

    auto& b = g_buckets[bucket_id];
    std::lock_guard<std::mutex> lock(b.mtx);
    const auto now = Clock::now();

    if (HFT_UNLIKELY(!b.initialized)) {
        b.tokens = max_capacity;
        b.last_refill = now;
        b.initialized = true;
    } else {
        const std::chrono::duration<double> elapsed = now - b.last_refill;
        const double added_tokens = elapsed.count() * refill_rate_per_sec;
        b.tokens = std::min(max_capacity, b.tokens + added_tokens);
        b.last_refill = now;
    }

    if (b.tokens >= tokens_requested) {
        b.tokens -= tokens_requested;
        if (out_remaining_tokens) *out_remaining_tokens = b.tokens;
        return 1;
    }

    if (out_remaining_tokens) *out_remaining_tokens = b.tokens;
    return 0;
}

static std::atomic<uint64_t> g_order_sequence{1};

HFT_EXPORT int fast_generate_client_order_id(
    const char* prefix,
    uint32_t session_id,
    char* out_buf,
    size_t buf_len
) {
    if (HFT_UNLIKELY(!out_buf || buf_len < 20)) {
        return 0;
    }
    const uint64_t seq = g_order_sequence.fetch_add(1, std::memory_order_relaxed);
    const uint64_t nanos = fast_monotonic_nanos();
    const char* pfx = (prefix && prefix[0] != '\0') ? prefix : "TNG";

    // Format: TNG_0001_A1B2C3D4_000001 (e.g. 26 characters, strictly within 36 chars Binance limit)
    int written = std::snprintf(
        out_buf,
        buf_len,
        "%s_%04X_%08llX_%06llX",
        pfx,
        session_id & 0xFFFF,
        static_cast<unsigned long long>((nanos / 1000000ULL) & 0xFFFFFFFFULL),
        static_cast<unsigned long long>(seq & 0xFFFFFFULL)
    );
    return (written > 0 && static_cast<size_t>(written) < buf_len) ? 1 : 0;
}

// Lock-Free Single-Producer Single-Consumer Circular Ring Buffer for Tick VWAP
class FastRingBuffer {
private:
    const int m_capacity;
    std::vector<double> m_prices;
    std::vector<double> m_volumes;
    int m_head{0};
    int m_size{0};

public:
    explicit FastRingBuffer(int capacity)
        : m_capacity(capacity > 0 ? capacity : 60),
          m_prices(capacity > 0 ? capacity : 60, 0.0),
          m_volumes(capacity > 0 ? capacity : 60, 0.0) {}

    void push(double price, double volume) {
        m_prices[m_head] = price;
        m_volumes[m_head] = volume;
        m_head = (m_head + 1) % m_capacity;
        if (m_size < m_capacity) {
            m_size++;
        }
    }

    void compute_vwap(double* out_vwap, double* out_stdev) const {
        if (HFT_UNLIKELY(m_size == 0)) {
            if (out_vwap) *out_vwap = 0.0;
            if (out_stdev) *out_stdev = 0.0;
            return;
        }

        double sum_pv = 0.0;
        double sum_v = 0.0;
        double sum_p = 0.0;
        double sum_p_sq = 0.0;

        for (int i = 0; i < m_size; ++i) {
            const double p = m_prices[i];
            const double v = m_volumes[i];
            sum_pv += p * v;
            sum_v += v;
            sum_p += p;
            sum_p_sq += p * p;
        }

        const double vwap = (sum_v > 0.0) ? (sum_pv / sum_v) : 0.0;
        const double mean_p = sum_p / m_size;
        const double variance = (sum_p_sq / m_size) - (mean_p * mean_p);
        const double stdev = (variance > 0.0) ? std::sqrt(variance) : 0.0;

        if (out_vwap) *out_vwap = vwap;
        if (out_stdev) *out_stdev = stdev;
    }
};

HFT_EXPORT void* fast_ring_buffer_create(int capacity) {
    return new FastRingBuffer(capacity);
}

HFT_EXPORT void fast_ring_buffer_free(void* handle) {
    if (handle) {
        delete static_cast<FastRingBuffer*>(handle);
    }
}

HFT_EXPORT void fast_ring_buffer_push(void* handle, double price, double volume) {
    if (HFT_LIKELY(handle)) {
        static_cast<FastRingBuffer*>(handle)->push(price, volume);
    }
}

HFT_EXPORT void fast_ring_buffer_compute_vwap(void* handle, double* out_vwap, double* out_stdev) {
    if (HFT_LIKELY(handle)) {
        static_cast<FastRingBuffer*>(handle)->compute_vwap(out_vwap, out_stdev);
    }
}

/**
 * =========================================================================
 * C++ HIGH-FREQUENCY SYSTEM MONITORING & TELEMETRY IMPLEMENTATION
 * =========================================================================
 */
#include <fstream>
#include <sstream>
#include <string>
#include <cstring>
#include <unistd.h>
#include <sys/statvfs.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <dirent.h>
#if defined(__GLIBC__) || defined(__linux__)
#include <malloc.h>
#endif

HFT_EXPORT uint64_t fast_monotonic_nanos() {
    return static_cast<uint64_t>(
        std::chrono::duration_cast<std::chrono::nanoseconds>(
            std::chrono::steady_clock::now().time_since_epoch()
        ).count()
    );
}

HFT_EXPORT int fast_get_process_memory_kb(int pid, uint64_t* out_rss_kb, uint64_t* out_vsz_kb) {
    char path[64];
    if (pid <= 0) {
        std::snprintf(path, sizeof(path), "/proc/self/statm");
    } else {
        std::snprintf(path, sizeof(path), "/proc/%d/statm", pid);
    }
    std::ifstream file(path);
    if (!file.is_open()) return 0;

    uint64_t size_pages = 0, resident_pages = 0;
    if (file >> size_pages >> resident_pages) {
        long page_size_kb = sysconf(_SC_PAGESIZE) / 1024;
        if (page_size_kb <= 0) page_size_kb = 4;
        if (out_vsz_kb) *out_vsz_kb = size_pages * page_size_kb;
        if (out_rss_kb) *out_rss_kb = resident_pages * page_size_kb;
        return 1;
    }
    return 0;
}

HFT_EXPORT int fast_get_system_memory_kb(
    uint64_t* out_total_kb,
    uint64_t* out_available_kb,
    uint64_t* out_cached_kb
) {
    std::ifstream file("/proc/meminfo");
    if (!file.is_open()) return 0;

    std::string key;
    uint64_t val = 0;
    std::string unit;

    uint64_t total = 0, avail = 0, cached = 0, buffers = 0;
    int found = 0;

    while (file >> key >> val) {
        if (file >> unit) {}
        if (key == "MemTotal:") { total = val; found++; }
        else if (key == "MemAvailable:") { avail = val; found++; }
        else if (key == "Cached:") { cached = val; found++; }
        else if (key == "Buffers:") { buffers = val; found++; }
        if (found >= 4) break;
    }

    if (out_total_kb) *out_total_kb = total;
    if (out_available_kb) *out_available_kb = avail;
    if (out_cached_kb) *out_cached_kb = cached + buffers;
    return (total > 0) ? 1 : 0;
}

HFT_EXPORT int fast_get_network_bandwidth(
    const char* interface_name,
    uint64_t* out_rx_bytes,
    uint64_t* out_tx_bytes
) {
    std::ifstream file("/proc/net/dev");
    if (!file.is_open()) return 0;

    std::string line;
    std::getline(file, line);
    std::getline(file, line);

    std::string iface_target = (interface_name && std::strlen(interface_name) > 0) ? interface_name : "all";

    uint64_t total_rx = 0;
    uint64_t total_tx = 0;
    bool found_any = false;

    while (std::getline(file, line)) {
        auto colon_pos = line.find(':');
        if (colon_pos == std::string::npos) continue;

        std::string iface = line.substr(0, colon_pos);
        while (!iface.empty() && std::isspace(iface.front())) iface.erase(iface.begin());
        while (!iface.empty() && std::isspace(iface.back())) iface.pop_back();

        if (iface == "lo") continue;

        bool match = (iface_target == "all" || iface_target == "any" || iface == iface_target);

        if (match) {
            std::stringstream ss(line.substr(colon_pos + 1));
            uint64_t rx_b = 0, rx_p = 0, rx_e = 0, rx_d = 0, rx_f = 0, rx_fr = 0, rx_c = 0, rx_m = 0;
            uint64_t tx_b = 0;
            if (ss >> rx_b >> rx_p >> rx_e >> rx_d >> rx_f >> rx_fr >> rx_c >> rx_m >> tx_b) {
                total_rx += rx_b;
                total_tx += tx_b;
                found_any = true;
                if (iface == iface_target) break;
            }
        }
    }

    if (out_rx_bytes) *out_rx_bytes = total_rx;
    if (out_tx_bytes) *out_tx_bytes = total_tx;
    return found_any ? 1 : 0;
}

HFT_EXPORT int fast_trim_process_heap() {
#if defined(__GLIBC__) || defined(__linux__)
    return malloc_trim(0);
#else
    return 0;
#endif
}

HFT_EXPORT int fast_scan_tcp_sockets(
    uint32_t* out_listen,
    uint32_t* out_established,
    uint32_t* out_time_wait,
    uint32_t* out_close_wait,
    uint32_t* out_total
) {
    uint32_t listen_c = 0;
    uint32_t estab_c = 0;
    uint32_t tw_c = 0;
    uint32_t cw_c = 0;
    uint32_t total_c = 0;

    const char* paths[] = {"/proc/net/tcp", "/proc/net/tcp6", nullptr};
    char buffer[512];

    for (int i = 0; paths[i] != nullptr; ++i) {
        FILE* fp = std::fopen(paths[i], "r");
        if (!fp) continue;

        // Skip header line
        if (!std::fgets(buffer, sizeof(buffer), fp)) {
            std::fclose(fp);
            continue;
        }

        while (std::fgets(buffer, sizeof(buffer), fp)) {
            char* ptr = buffer;
            while (*ptr == ' ') ptr++;
            while (*ptr && *ptr != ' ') ptr++;
            while (*ptr == ' ') ptr++;
            while (*ptr && *ptr != ' ') ptr++;
            while (*ptr == ' ') ptr++;
            while (*ptr && *ptr != ' ') ptr++;
            while (*ptr == ' ') ptr++;

            if (*ptr && *(ptr + 1)) {
                char s0 = *ptr;
                char s1 = *(ptr + 1);
                if (s0 == '0' && s1 == '1') {
                    estab_c++;
                } else if (s0 == '0' && (s1 == 'A' || s1 == 'a')) {
                    listen_c++;
                } else if (s0 == '0' && s1 == '6') {
                    tw_c++;
                } else if (s0 == '0' && s1 == '8') {
                    cw_c++;
                }
                total_c++;
            }
        }
        std::fclose(fp);
    }

    if (out_listen) *out_listen = listen_c;
    if (out_established) *out_established = estab_c;
    if (out_time_wait) *out_time_wait = tw_c;
    if (out_close_wait) *out_close_wait = cw_c;
    if (out_total) *out_total = total_c;

    return 1;
}

HFT_EXPORT int fast_get_storage_and_inodes(
    const char* path,
    uint64_t* out_total_mb,
    uint64_t* out_used_mb,
    uint64_t* out_free_mb,
    double* out_used_pct,
    uint64_t* out_total_inodes,
    uint64_t* out_free_inodes,
    double* out_inode_used_pct
) {
    struct statvfs st;
    const char* target_path = (path && path[0] != '\0') ? path : "/";
    if (statvfs(target_path, &st) != 0) {
        return 0;
    }

    uint64_t total_bytes = static_cast<uint64_t>(st.f_blocks) * st.f_frsize;
    uint64_t free_bytes = static_cast<uint64_t>(st.f_bavail) * st.f_frsize;
    uint64_t used_bytes = (total_bytes >= free_bytes) ? (total_bytes - free_bytes) : 0;

    uint64_t total_mb = total_bytes / (1024 * 1024);
    uint64_t free_mb = free_bytes / (1024 * 1024);
    uint64_t used_mb = used_bytes / (1024 * 1024);
    double used_pct = (total_bytes > 0) ? (static_cast<double>(used_bytes) / total_bytes * 100.0) : 0.0;

    uint64_t total_inodes = st.f_files;
    uint64_t free_inodes = st.f_ffree;
    uint64_t used_inodes = (total_inodes >= free_inodes) ? (total_inodes - free_inodes) : 0;
    double inode_used_pct = (total_inodes > 0) ? (static_cast<double>(used_inodes) / total_inodes * 100.0) : 0.0;

    if (out_total_mb) *out_total_mb = total_mb;
    if (out_used_mb) *out_used_mb = used_mb;
    if (out_free_mb) *out_free_mb = free_mb;
    if (out_used_pct) *out_used_pct = used_pct;
    if (out_total_inodes) *out_total_inodes = total_inodes;
    if (out_free_inodes) *out_free_inodes = free_inodes;
    if (out_inode_used_pct) *out_inode_used_pct = inode_used_pct;

    return 1;
}

HFT_EXPORT int fast_scan_process_procfs(
    int pid,
    int* out_threads,
    uint64_t* out_rss_kb,
    uint64_t* out_vsz_kb,
    int* out_open_fds,
    int* out_is_zombie,
    char* out_state,
    int state_buf_len
) {
    if (pid <= 0) return 0;
    char status_path[64];
    std::snprintf(status_path, sizeof(status_path), "/proc/%d/status", pid);
    FILE* fp = std::fopen(status_path, "r");
    if (!fp) return 0;
    char line[256];
    int threads = 1;
    uint64_t vm_rss = 0;
    uint64_t vm_vsz = 0;
    int is_zombie = 0;
    char state_str[64] = "unknown";

    while (std::fgets(line, sizeof(line), fp)) {
        if (std::strncmp(line, "State:", 6) == 0) {
            char* val = line + 6;
            while (*val == ' ' || *val == '\t') val++;
            size_t len = std::strlen(val);
            while (len > 0 && (val[len - 1] == '\n' || val[len - 1] == '\r')) {
                val[len - 1] = '\0';
                len--;
            }
            std::snprintf(state_str, sizeof(state_str), "%s", val);
            if (std::strchr(val, 'Z') != nullptr) is_zombie = 1;
        } else if (std::strncmp(line, "Threads:", 8) == 0) {
            threads = std::atoi(line + 8);
        } else if (std::strncmp(line, "VmRSS:", 6) == 0) {
            vm_rss = std::strtoull(line + 6, nullptr, 10);
        } else if (std::strncmp(line, "VmSize:", 7) == 0) {
            vm_vsz = std::strtoull(line + 7, nullptr, 10);
        }
    }
    std::fclose(fp);

    int fd_count = 0;
    char fd_path[64];
    std::snprintf(fd_path, sizeof(fd_path), "/proc/%d/fd", pid);
    DIR* dir = opendir(fd_path);
    if (dir) {
        struct dirent* entry;
        while ((entry = readdir(dir)) != nullptr) {
            if (entry->d_name[0] != '.') fd_count++;
        }
        closedir(dir);
    }

    if (out_threads) *out_threads = threads;
    if (out_rss_kb) *out_rss_kb = vm_rss;
    if (out_vsz_kb) *out_vsz_kb = vm_vsz;
    if (out_open_fds) *out_open_fds = fd_count;
    if (out_is_zombie) *out_is_zombie = is_zombie;
    if (out_state && state_buf_len > 0) {
        std::strncpy(out_state, state_str, state_buf_len - 1);
        out_state[state_buf_len - 1] = '\0';
    }
    return 1;
}

HFT_EXPORT int64_t fast_get_file_size_kb(const char* filepath) {
    if (!filepath || filepath[0] == '\0') return 0;
    struct stat st;
    if (stat(filepath, &st) == 0) {
        return static_cast<int64_t>(st.st_size / 1024);
    }
    return 0;
}

HFT_EXPORT int fast_renice_process(int pid, int nice_level) {
    if (pid <= 0) return 0;
    int res = setpriority(PRIO_PROCESS, static_cast<id_t>(pid), nice_level);
    return (res == 0) ? 1 : 0;
}

class FastLatencyTracker {
private:
    std::vector<double> m_samples;
    size_t m_capacity;
    size_t m_count;

public:
    explicit FastLatencyTracker(size_t capacity)
        : m_capacity(capacity > 0 ? capacity : 1000), m_count(0) {
        m_samples.reserve(m_capacity);
    }

    void record(double val) {
        if (m_samples.size() < m_capacity) {
            m_samples.push_back(val);
        } else {
            m_samples[m_count % m_capacity] = val;
        }
        m_count++;
    }

    void stats(double* out_min, double* out_max, double* out_mean, double* out_p99) {
        if (m_samples.empty()) {
            if (out_min) *out_min = 0.0;
            if (out_max) *out_max = 0.0;
            if (out_mean) *out_mean = 0.0;
            if (out_p99) *out_p99 = 0.0;
            return;
        }

        std::vector<double> sorted = m_samples;
        std::sort(sorted.begin(), sorted.end());

        double min_v = sorted.front();
        double max_v = sorted.back();
        double sum = 0.0;
        for (double v : sorted) sum += v;
        double mean_v = sum / sorted.size();

        size_t p99_idx = static_cast<size_t>(sorted.size() * 0.99);
        if (p99_idx >= sorted.size()) p99_idx = sorted.size() - 1;
        double p99_v = sorted[p99_idx];

        if (out_min) *out_min = min_v;
        if (out_max) *out_max = max_v;
        if (out_mean) *out_mean = mean_v;
        if (out_p99) *out_p99 = p99_v;
    }
};

HFT_EXPORT void* fast_latency_tracker_create(int capacity) {
    return new FastLatencyTracker(capacity);
}

HFT_EXPORT void fast_latency_tracker_free(void* handle) {
    if (handle) delete static_cast<FastLatencyTracker*>(handle);
}

HFT_EXPORT void fast_latency_tracker_record(void* handle, double latency_micros) {
    if (HFT_LIKELY(handle)) static_cast<FastLatencyTracker*>(handle)->record(latency_micros);
}

HFT_EXPORT void fast_latency_tracker_stats(
    void* handle,
    double* out_min,
    double* out_max,
    double* out_mean,
    double* out_p99
) {
    if (HFT_LIKELY(handle)) static_cast<FastLatencyTracker*>(handle)->stats(out_min, out_max, out_mean, out_p99);
}

/**
 * =========================================================================
 * C++ MARKET DATA SENTIMENT & PORTFOLIO SECURITY GATES IMPLEMENTATION
 * =========================================================================
 */

HFT_EXPORT double fast_compute_sentiment_score(
    double cvd_velocity,
    double order_book_imbalance,
    double funding_rate_bias,
    int news_blackout_active
) {
    // If high-impact news blackout (e.g. CPI/NFP) is active, freeze trading immediately (-1.0)
    if (HFT_UNLIKELY(news_blackout_active == 1)) {
        return -1.0;
    }

    // Weightings: 40% CVD volume delta, 35% Order book imbalance, 25% Funding rate sentiment
    const double cvd_component = std::tanh(cvd_velocity);
    const double obi_component = std::max(-1.0, std::min(1.0, order_book_imbalance));
    const double funding_component = std::max(-1.0, std::min(1.0, funding_rate_bias));

    const double score = (0.40 * cvd_component) + (0.35 * obi_component) + (0.25 * funding_component);
    return std::max(-1.0, std::min(1.0, score));
}

HFT_EXPORT int fast_portfolio_security_gate(
    double account_equity,
    double order_notional,
    double proposed_price,
    double stop_loss_price,
    int strategy_stage,
    double* out_allowed_notional
) {
    if (out_allowed_notional) *out_allowed_notional = 0.0;

    // 1. Stage gate: If strategy is not approved for LIVE account (stage 4), block real capital
    if (HFT_UNLIKELY(strategy_stage < 4)) {
        return 0; // Rejected: Strategy must complete Backtest, Demo, and Live-Parity Demo
    }

    // 2. Binance Min Notional rule: Must be >= 5.00 USD
    if (HFT_UNLIKELY(order_notional < 5.0)) {
        return 0; // Rejected: Violates $5.00 minimum notional
    }

    // 3. Micro-Capital Protection: Maximum position cannot exceed 90% of account equity
    const double max_allowed_notional = account_equity * 0.90;
    if (HFT_UNLIKELY(order_notional > max_allowed_notional)) {
        return 0; // Rejected: Overleveraged for micro-capital account
    }

    // 4. Maximum Risk-per-Trade Cap: Stop loss cannot risk > 2.0% of account equity
    if (proposed_price > 0.0 && stop_loss_price > 0.0) {
        const double price_risk_pct = std::abs(proposed_price - stop_loss_price) / proposed_price;
        const double dollar_risk = order_notional * price_risk_pct;
        const double max_dollar_risk = account_equity * 0.02; // 2% risk limit ($0.60 on $30)
        if (HFT_UNLIKELY(dollar_risk > max_dollar_risk)) {
            return 0; // Rejected: Dollar risk exceeds 2% account equity ceiling
        }
    }

    if (out_allowed_notional) *out_allowed_notional = order_notional;
    return 1; // Approved
}

HFT_EXPORT int fast_pre_trade_risk_check(
    const struct FastPreTradeParams* params,
    double order_price,
    double order_qty,
    int is_buy,
    char* out_reject_reason,
    size_t reason_buf_len
) {
    auto set_reject = [&](const char* code) {
        if (out_reject_reason && reason_buf_len > 0) {
            std::snprintf(out_reject_reason, reason_buf_len, "%s", code);
        }
        return 0;
    };

    if (HFT_UNLIKELY(!params)) {
        return set_reject("NULL_PARAMETERS");
    }

    // 1. Invariant: Valid Quantity (> 0)
    if (HFT_UNLIKELY(order_qty <= 0.0)) {
        return set_reject("INVALID_QUANTITY");
    }

    // 2. Invariant: Valid Price (if limit order, price must be > 0)
    if (HFT_UNLIKELY(order_price < 0.0)) {
        return set_reject("INVALID_PRICE");
    }

    // 3. Stage Gate: Strategy must be approved for Live (Stage 4)
    if (HFT_UNLIKELY(params->strategy_stage < 4)) {
        return set_reject("STAGE_GATE_LOCKED");
    }

    // Effective execution price for notional calculation
    const double effective_price = (order_price > 0.0) ? order_price : params->mid_price;
    const double notional = effective_price * order_qty;

    // 4. Exchange Minimum Notional (Binance $5.00 min)
    if (HFT_UNLIKELY(notional < 5.0)) {
        return set_reject("MIN_NOTIONAL_BREACH");
    }

    // 5. Maximum Single-Order Notional (e.g. max 25% of equity)
    const double max_allowed_order_notional = params->account_equity * params->max_order_notional_pct;
    if (HFT_UNLIKELY(notional > max_allowed_order_notional)) {
        return set_reject("EXCEEDS_MAX_NOTIONAL");
    }

    // 6. Maximum Position Notional (e.g. max 90% of equity)
    if (HFT_UNLIKELY(notional > params->max_position_notional)) {
        return set_reject("EXCEEDS_MAX_POSITION");
    }

    // 7. Daily Drawdown Circuit Breaker
    const double max_allowed_daily_loss = params->account_equity * params->max_daily_loss_pct;
    if (HFT_UNLIKELY(params->daily_realized_loss >= max_allowed_daily_loss)) {
        return set_reject("DAILY_DRAWDOWN_LIMIT_BREACH");
    }

    // 8. Fat-Finger Price Deviation Check
    if (order_price > 0.0 && params->mid_price > 0.0) {
        const double dev_bps = (std::abs(order_price - params->mid_price) / params->mid_price) * 10000.0;
        if (HFT_UNLIKELY(dev_bps > params->max_price_deviation_bps)) {
            return set_reject("FAT_FINGER_PRICE_DEVIATION");
        }
    }

    // 9. Atomic Order Velocity Rate Limiting (Bucket 0: Orders/sec)
    const double refill_rate = static_cast<double>(params->max_orders_per_sec > 0 ? params->max_orders_per_sec : 10);
    const int acquired = fast_token_bucket_acquire(0, 1.0, refill_rate, refill_rate, nullptr);
    if (HFT_UNLIKELY(!acquired)) {
        return set_reject("RATE_LIMIT_VELOCITY_BREACH");
    }

    if (out_reject_reason && reason_buf_len > 0) {
        std::snprintf(out_reject_reason, reason_buf_len, "APPROVED");
    }
    return 1; // Approved
}

HFT_EXPORT void fast_compute_micro_alphas(
    const double* mids,
    const double* volumes,
    int count,
    double* out_alpha_006,
    double* out_alpha_012,
    double* out_alpha_041,
    double* out_gtja_019,
    double* out_amihud_illiq
) {
    if (HFT_UNLIKELY(!mids || !volumes || count < 3)) {
        if (out_alpha_006) *out_alpha_006 = 0.0;
        if (out_alpha_012) *out_alpha_012 = 0.0;
        if (out_alpha_041) *out_alpha_041 = 0.0;
        if (out_gtja_019) *out_gtja_019 = 0.0;
        if (out_amihud_illiq) *out_amihud_illiq = 0.0;
        return;
    }

    // 1. Alpha#012: Sign(Delta(mid)) * Delta(volume)
    const double delta_mid = mids[count - 1] - mids[count - 2];
    const double delta_vol = volumes[count - 1] - volumes[count - 2];
    const double sign_mid = (delta_mid > 0.0) ? 1.0 : ((delta_mid < 0.0) ? -1.0 : 0.0);
    const double norm_vol = std::max(1e-4, volumes[count - 1] + volumes[count - 2]);
    if (out_alpha_012) {
        *out_alpha_012 = std::max(-1.0, std::min(1.0, (sign_mid * delta_vol) / norm_vol));
    }

    // 2. Alpha#006: -Corr(Returns, Volume) over recent count
    double sum_ret = 0.0, sum_vol = 0.0;
    const int n = count - 1;
    std::vector<double> rets(n);
    for (int i = 0; i < n; ++i) {
        rets[i] = (mids[i + 1] - mids[i]) / (mids[i] + 1e-12);
        sum_ret += rets[i];
        sum_vol += volumes[i + 1];
    }
    const double mean_ret = sum_ret / n;
    const double mean_vol = sum_vol / n;

    double cov = 0.0, var_r = 0.0, var_v = 0.0;
    for (int i = 0; i < n; ++i) {
        const double dr = rets[i] - mean_ret;
        const double dv = volumes[i + 1] - mean_vol;
        cov += dr * dv;
        var_r += dr * dr;
        var_v += dv * dv;
    }
    const double denom = std::sqrt(var_r * var_v);
    if (out_alpha_006) {
        *out_alpha_006 = (denom > 1e-12) ? std::max(-1.0, std::min(1.0, -cov / denom)) : 0.0;
    }

    // 3. Alpha#041: VWAP Deviation
    double total_vol = 0.0, dollar_vol = 0.0;
    for (int i = 0; i < count; ++i) {
        total_vol += volumes[i];
        dollar_vol += mids[i] * volumes[i];
    }
    const double vwap = (total_vol > 1e-6) ? (dollar_vol / total_vol) : mids[count - 1];
    const double diff = mids[count - 1] - vwap;
    if (out_alpha_041) {
        *out_alpha_041 = std::tanh(diff / (mids[count - 1] * 0.001 + 1e-9));
    }

    // 4. GTJA#019 Wick & Momentum Skew
    const double range_span = std::max(1e-8, mids[count - 1] - mids[0]);
    if (out_gtja_019) {
        *out_gtja_019 = std::tanh(delta_mid / range_span);
    }

    // 5. Amihud Micro-Illiquidity: |Ret| / DollarVolume
    double illiq_sum = 0.0;
    for (int i = 0; i < n; ++i) {
        const double dvol = volumes[i + 1] * mids[i + 1];
        if (dvol > 1e-4) {
            illiq_sum += std::abs(rets[i]) / dvol;
        }
    }
    const double avg_illiq = (illiq_sum / n) * 1e6;
    if (out_amihud_illiq) {
        *out_amihud_illiq = 1.0 / (1.0 + std::exp(-0.1 * avg_illiq));
    }
}

/**
 * =========================================================================
 * QUANTLIB-INSPIRED MATHEMATICAL & DERIVATIVE ENGINES IMPLEMENTATION
 * =========================================================================
 */

// High-speed Standard Normal Distribution constants
static constexpr double INV_SQRT_2PI = 0.398942280401432677939946059934; // 1 / sqrt(2*pi)
static constexpr double SQRT_2 = 1.414213562373095048801688724209;        // sqrt(2)

static inline double normal_pdf_fast(double x) {
    return INV_SQRT_2PI * std::exp(-0.5 * x * x);
}

static inline double normal_cdf_fast(double x) {
    return 0.5 * (1.0 + std::erf(x / SQRT_2));
}

HFT_EXPORT double fast_garman_klass_volatility(
    const double* opens,
    const double* highs,
    const double* lows,
    const double* closes,
    int count
) {
    if (HFT_UNLIKELY(!opens || !highs || !lows || !closes || count <= 0)) {
        return 0.0;
    }

    // 2 * ln(2) - 1 ≈ 0.3862943611198906
    static constexpr double GK_CONST = 0.3862943611198906;

    double sum_gk = 0.0;
    int valid = 0;

    for (int i = 0; i < count; ++i) {
        const double o = opens[i];
        const double h = highs[i];
        const double l = lows[i];
        const double c = closes[i];

        if (HFT_LIKELY(o > 0.0 && h > 0.0 && l > 0.0 && c > 0.0 && h >= l)) {
            const double log_hl = std::log(h / l);
            const double log_co = std::log(c / o);
            sum_gk += 0.5 * (log_hl * log_hl) - GK_CONST * (log_co * log_co);
            valid++;
        }
    }

    if (HFT_UNLIKELY(valid == 0)) {
        return 0.0;
    }

    const double variance = sum_gk / valid;
    return (variance > 0.0) ? std::sqrt(variance) : 0.0;
}

HFT_EXPORT void fast_double_barrier_hit_probability(
    double spot,
    double take_profit,
    double stop_loss,
    double drift,
    double volatility,
    double* out_tp_prob,
    double* out_sl_prob
) {
    if (HFT_UNLIKELY(spot <= 0.0 || take_profit <= stop_loss)) {
        if (out_tp_prob) *out_tp_prob = 0.5;
        if (out_sl_prob) *out_sl_prob = 0.5;
        return;
    }

    // Boundary conditions
    if (spot >= take_profit) {
        if (out_tp_prob) *out_tp_prob = 1.0;
        if (out_sl_prob) *out_sl_prob = 0.0;
        return;
    }
    if (spot <= stop_loss) {
        if (out_tp_prob) *out_tp_prob = 0.0;
        if (out_sl_prob) *out_sl_prob = 1.0;
        return;
    }

    const double vol = std::max(1e-5, volatility);
    const double vol_sq = vol * vol;
    const double lambda = (2.0 * drift) / vol_sq;

    double p_tp = 0.5;

    // If drift is near zero (martingale / Brownian motion)
    if (std::abs(lambda) < 1e-5) {
        const double log_sl = std::log(spot / stop_loss);
        const double log_tp = std::log(take_profit / stop_loss);
        p_tp = (log_tp > 1e-12) ? (log_sl / log_tp) : 0.5;
    } else {
        // Continuous diffusion with drift
        const double term_spot = std::pow(spot, -lambda);
        const double term_sl = std::pow(stop_loss, -lambda);
        const double term_tp = std::pow(take_profit, -lambda);
        const double denom = term_tp - term_sl;

        if (std::abs(denom) > 1e-12) {
            p_tp = (term_spot - term_sl) / denom;
        }
    }

    p_tp = std::max(0.0, std::min(1.0, p_tp));
    if (out_tp_prob) *out_tp_prob = p_tp;
    if (out_sl_prob) *out_sl_prob = 1.0 - p_tp;
}

HFT_EXPORT void fast_black_scholes_greeks(
    double spot,
    double strike,
    double rate,
    double dividend_yield,
    double volatility,
    double time_years,
    int is_call,
    double* out_price,
    double* out_delta,
    double* out_gamma,
    double* out_vega,
    double* out_theta,
    double* out_vanna
) {
    if (HFT_UNLIKELY(spot <= 0.0 || strike <= 0.0 || time_years <= 0.0 || volatility <= 0.0)) {
        if (out_price) *out_price = 0.0;
        if (out_delta) *out_delta = 0.0;
        if (out_gamma) *out_gamma = 0.0;
        if (out_vega) *out_vega = 0.0;
        if (out_theta) *out_theta = 0.0;
        if (out_vanna) *out_vanna = 0.0;
        return;
    }

    const double sqrt_t = std::sqrt(time_years);
    const double vol = std::max(1e-4, volatility);
    const double vol_sqrt_t = vol * sqrt_t;

    const double df_r = std::exp(-rate * time_years);
    const double df_q = std::exp(-dividend_yield * time_years);

    const double d1 = (std::log(spot / strike) + (rate - dividend_yield + 0.5 * vol * vol) * time_years) / vol_sqrt_t;
    const double d2 = d1 - vol_sqrt_t;

    const double n_d1 = normal_cdf_fast(d1);
    const double n_d2 = normal_cdf_fast(d2);
    const double pdf_d1 = normal_pdf_fast(d1);

    // Common Greeks across Call and Put
    const double gamma = (df_q * pdf_d1) / (spot * vol_sqrt_t);
    const double vega = spot * df_q * pdf_d1 * sqrt_t; // Per 100% vol
    const double vanna = -(df_q * pdf_d1 * d2) / vol;

    double price = 0.0;
    double delta = 0.0;
    double theta = 0.0;

    if (is_call == 1) {
        price = spot * df_q * n_d1 - strike * df_r * n_d2;
        delta = df_q * n_d1;
        theta = -(spot * df_q * pdf_d1 * vol) / (2.0 * sqrt_t)
                - rate * strike * df_r * n_d2
                + dividend_yield * spot * df_q * n_d1;
    } else {
        const double n_minus_d1 = normal_cdf_fast(-d1);
        const double n_minus_d2 = normal_cdf_fast(-d2);
        price = strike * df_r * n_minus_d2 - spot * df_q * n_minus_d1;
        delta = -df_q * n_minus_d1;
        theta = -(spot * df_q * pdf_d1 * vol) / (2.0 * sqrt_t)
                + rate * strike * df_r * n_minus_d2
                - dividend_yield * spot * df_q * n_minus_d1;
    }

    if (out_price) *out_price = std::max(0.0, price);
    if (out_delta) *out_delta = delta;
    if (out_gamma) *out_gamma = gamma;
    if (out_vega) *out_vega = vega;
    if (out_theta) *out_theta = theta / 365.0; // Theta per calendar day
    if (out_vanna) *out_vanna = vanna;
}

HFT_EXPORT double fast_garch11_update(
    double last_variance,
    double latest_return_sq,
    double omega,
    double alpha,
    double beta
) {
    // sigma_{t+1}^2 = omega + alpha * r_t^2 + beta * sigma_t^2
    const double next_var = omega + (alpha * latest_return_sq) + (beta * last_variance);
    return std::max(1e-10, next_var);
}

HFT_EXPORT double fast_implied_volatility_solver(
    double target_price,
    double spot,
    double strike,
    double rate,
    double time_years,
    int is_call
) {
    if (HFT_UNLIKELY(target_price <= 0.0 || spot <= 0.0 || strike <= 0.0 || time_years <= 0.0)) {
        return 0.20; // Default fallback 20% vol
    }

    // Brenner-Subrahmanyam initial guess: sigma_0 ≈ sqrt(2*pi / T) * (V / S)
    double vol = std::sqrt(6.283185307179586 / time_years) * (target_price / spot);
    vol = std::max(0.05, std::min(2.0, vol));

    // Newton-Raphson iteration (QuantLib standard: max 15 iterations, 1e-6 tolerance)
    for (int iter = 0; iter < 15; ++iter) {
        double p = 0.0, d = 0.0, g = 0.0, vega = 0.0, th = 0.0, va = 0.0;
        fast_black_scholes_greeks(
            spot, strike, rate, 0.0, vol, time_years, is_call,
            &p, &d, &g, &vega, &th, &va
        );

        const double diff = p - target_price;
        if (std::abs(diff) < 1e-6) {
            break;
        }

        if (HFT_UNLIKELY(vega < 1e-8)) {
            // If vega is near zero, perturb volatility
            vol += (diff > 0.0) ? -0.05 : 0.05;
        } else {
            vol -= diff / vega;
        }

        vol = std::max(0.001, std::min(10.0, vol));
    }

    return vol;
}

/**
 * =========================================================================
 * 6 C++ / HFT REPOSITORIES UPGRADE PACKAGES IMPLEMENTATION
 * =========================================================================
 */

// Package 1: Sub-Microsecond Shadow Matching Engine (enewhuis/liquibook)
HFT_EXPORT void* fast_shadow_matcher_create() {
    return new FastShadowMatcher();
}

HFT_EXPORT void fast_shadow_matcher_free(void* handle) {
    if (handle) delete static_cast<FastShadowMatcher*>(handle);
}

HFT_EXPORT void fast_shadow_matcher_add_order(
    void* handle,
    uint64_t order_id,
    int side,
    double price,
    double quantity,
    double current_queue_volume
) {
    if (HFT_LIKELY(handle)) {
        static_cast<FastShadowMatcher*>(handle)->add_order(order_id, side, price, quantity, current_queue_volume);
    }
}

HFT_EXPORT void fast_shadow_matcher_on_trade(
    void* handle,
    double trade_price,
    double trade_qty,
    int trade_side
) {
    if (HFT_LIKELY(handle)) {
        static_cast<FastShadowMatcher*>(handle)->on_trade(trade_price, trade_qty, trade_side);
    }
}

HFT_EXPORT void fast_shadow_matcher_on_depth(
    void* handle,
    double best_bid,
    double best_ask,
    double bid_depth,
    double ask_depth
) {
    if (HFT_LIKELY(handle)) {
        static_cast<FastShadowMatcher*>(handle)->on_depth(best_bid, best_ask, bid_depth, ask_depth);
    }
}

HFT_EXPORT int fast_shadow_matcher_get_order_status(
    void* handle,
    uint64_t order_id,
    double* out_filled_qty,
    double* out_remaining_qty,
    double* out_vol_ahead,
    int* out_is_filled,
    int* out_adverse_flag
) {
    if (HFT_UNLIKELY(!handle)) return 0;
    return static_cast<FastShadowMatcher*>(handle)->get_order_status(
        order_id, out_filled_qty, out_remaining_qty, out_vol_ahead, out_is_filled, out_adverse_flag
    ) ? 1 : 0;
}

// Package 2: Asynchronous Lock-Free Ring Buffer Logger (gabime/spdlog & priyanshscpp/Cpp-HFT)
HFT_EXPORT void* fast_async_logger_create(int capacity) {
    return new FastAsyncFlightRecorder(static_cast<size_t>(capacity > 0 ? capacity : 8192));
}

HFT_EXPORT void fast_async_logger_free(void* handle) {
    if (handle) delete static_cast<FastAsyncFlightRecorder*>(handle);
}

HFT_EXPORT int fast_async_logger_push(
    void* handle,
    uint64_t timestamp_ns,
    int event_type,
    int side,
    double price,
    double quantity,
    double notional,
    const char* symbol,
    const char* text
) {
    if (HFT_UNLIKELY(!handle)) return 0;
    return static_cast<FastAsyncFlightRecorder*>(handle)->push(
        timestamp_ns, event_type, side, price, quantity, notional, symbol, text
    ) ? 1 : 0;
}

HFT_EXPORT size_t fast_async_logger_size(void* handle) {
    if (HFT_UNLIKELY(!handle)) return 0;
    return static_cast<FastAsyncFlightRecorder*>(handle)->size();
}

HFT_EXPORT uint64_t fast_async_logger_dropped(void* handle) {
    if (HFT_UNLIKELY(!handle)) return 0;
    return static_cast<FastAsyncFlightRecorder*>(handle)->dropped_count();
}

// Package 3: Fixed-Size SIMD Covariance & Dynamic Beta Engine (PX4/eigen & armadillo)
HFT_EXPORT void fast_simd_covariance_matrix(
    const double* returns_flat,
    int num_assets,
    int num_observations,
    double* out_cov_flat
) {
    if (HFT_UNLIKELY(!returns_flat || !out_cov_flat || num_assets <= 0 || num_observations < 2)) {
        return;
    }

    // Compute means for each asset
    std::vector<double> means(num_assets, 0.0);
    for (int a = 0; a < num_assets; ++a) {
        double sum = 0.0;
        const int offset = a * num_observations;
        for (int t = 0; t < num_observations; ++t) {
            sum += returns_flat[offset + t];
        }
        means[a] = sum / num_observations;
    }

    const double inv_n = 1.0 / (num_observations - 1);

    // Compute symmetric covariance matrix
    for (int i = 0; i < num_assets; ++i) {
        const int off_i = i * num_observations;
        const double mean_i = means[i];

        for (int j = i; j < num_assets; ++j) {
            const int off_j = j * num_observations;
            const double mean_j = means[j];

            double cov = 0.0;
            // Unroll loop for SIMD vectorization
            int t = 0;
            for (; t <= num_observations - 4; t += 4) {
                cov += (returns_flat[off_i + t] - mean_i) * (returns_flat[off_j + t] - mean_j)
                     + (returns_flat[off_i + t + 1] - mean_i) * (returns_flat[off_j + t + 1] - mean_j)
                     + (returns_flat[off_i + t + 2] - mean_i) * (returns_flat[off_j + t + 2] - mean_j)
                     + (returns_flat[off_i + t + 3] - mean_i) * (returns_flat[off_j + t + 3] - mean_j);
            }
            for (; t < num_observations; ++t) {
                cov += (returns_flat[off_i + t] - mean_i) * (returns_flat[off_j + t] - mean_j);
            }

            const double cov_val = cov * inv_n;
            out_cov_flat[i * num_assets + j] = cov_val;
            out_cov_flat[j * num_assets + i] = cov_val;
        }
    }
}

HFT_EXPORT double fast_dynamic_beta(
    const double* asset_returns,
    const double* benchmark_returns,
    int count
) {
    if (HFT_UNLIKELY(!asset_returns || !benchmark_returns || count < 2)) {
        return 1.0;
    }

    double sum_a = 0.0, sum_b = 0.0;
    for (int i = 0; i < count; ++i) {
        sum_a += asset_returns[i];
        sum_b += benchmark_returns[i];
    }
    const double mean_a = sum_a / count;
    const double mean_b = sum_b / count;

    double cov = 0.0, var_b = 0.0;
    for (int i = 0; i < count; ++i) {
        const double da = asset_returns[i] - mean_a;
        const double db = benchmark_returns[i] - mean_b;
        cov += da * db;
        var_b += db * db;
    }

    if (HFT_UNLIKELY(var_b < 1e-12)) {
        return 1.0;
    }

    return cov / var_b;
}

// Package 4: Native C++ TA-Lib Core Indicators (TA-Lib/ta-lib)
HFT_EXPORT double fast_atr(
    const double* highs,
    const double* lows,
    const double* closes,
    int count,
    int period
) {
    if (HFT_UNLIKELY(!highs || !lows || !closes || count < 2 || period <= 0)) {
        return 0.0;
    }

    const int p = std::min(period, count - 1);
    double tr_sum = 0.0;

    // First True Range
    for (int i = 1; i <= p; ++i) {
        const double hl = highs[i] - lows[i];
        const double hc = std::abs(highs[i] - closes[i - 1]);
        const double lc = std::abs(lows[i] - closes[i - 1]);
        tr_sum += std::max(hl, std::max(hc, lc));
    }

    double atr = tr_sum / p;

    // Wilder's smoothing for subsequent bars
    for (int i = p + 1; i < count; ++i) {
        const double hl = highs[i] - lows[i];
        const double hc = std::abs(highs[i] - closes[i - 1]);
        const double lc = std::abs(lows[i] - closes[i - 1]);
        const double tr = std::max(hl, std::max(hc, lc));
        atr = (atr * (p - 1) + tr) / p;
    }

    return atr;
}

HFT_EXPORT double fast_rsi(
    const double* closes,
    int count,
    int period
) {
    if (HFT_UNLIKELY(!closes || count <= period || period <= 0)) {
        return 50.0;
    }

    double gain_sum = 0.0, loss_sum = 0.0;
    for (int i = 1; i <= period; ++i) {
        const double diff = closes[i] - closes[i - 1];
        if (diff > 0.0) gain_sum += diff;
        else loss_sum += -diff;
    }

    double avg_gain = gain_sum / period;
    double avg_loss = loss_sum / period;

    for (int i = period + 1; i < count; ++i) {
        const double diff = closes[i] - closes[i - 1];
        if (diff > 0.0) {
            avg_gain = (avg_gain * (period - 1) + diff) / period;
            avg_loss = (avg_loss * (period - 1)) / period;
        } else {
            avg_gain = (avg_gain * (period - 1)) / period;
            avg_loss = (avg_loss * (period - 1) - diff) / period;
        }
    }

    if (HFT_UNLIKELY(avg_loss < 1e-12)) {
        return 100.0;
    }

    const double rs = avg_gain / avg_loss;
    return 100.0 - (100.0 / (1.0 + rs));
}

HFT_EXPORT void fast_bollinger_bands(
    const double* closes,
    int count,
    int period,
    double num_std,
    double* out_upper,
    double* out_mid,
    double* out_lower,
    double* out_pct_b
) {
    if (HFT_UNLIKELY(!closes || count < period || period <= 0)) {
        if (out_upper) *out_upper = 0.0;
        if (out_mid) *out_mid = 0.0;
        if (out_lower) *out_lower = 0.0;
        if (out_pct_b) *out_pct_b = 0.5;
        return;
    }

    const int start = count - period;
    double sum = 0.0;
    for (int i = start; i < count; ++i) {
        sum += closes[i];
    }
    const double sma = sum / period;

    double var = 0.0;
    for (int i = start; i < count; ++i) {
        const double d = closes[i] - sma;
        var += d * d;
    }
    const double stdev = std::sqrt(var / period);

    const double upper = sma + num_std * stdev;
    const double lower = sma - num_std * stdev;
    const double bandwidth = std::max(1e-8, upper - lower);
    const double pct_b = (closes[count - 1] - lower) / bandwidth;

    if (out_upper) *out_upper = upper;
    if (out_mid) *out_mid = sma;
    if (out_lower) *out_lower = lower;
    if (out_pct_b) *out_pct_b = pct_b;
}

HFT_EXPORT int fast_candlestick_reversal(
    double open,
    double high,
    double low,
    double close
) {
    const double range_span = high - low;
    if (HFT_UNLIKELY(range_span <= 1e-8)) {
        return 0; // Neutral Doji
    }

    const double body = std::abs(close - open);
    const double upper_wick = high - std::max(open, close);
    const double lower_wick = std::min(open, close) - low;

    // Hammer: Small body at top, lower wick >= 2x body, tiny upper wick
    if (lower_wick >= (2.0 * body) && upper_wick <= (0.2 * range_span)) {
        return +1; // Bullish Hammer
    }
    // Shooting Star: Small body at bottom, upper wick >= 2x body
    if (upper_wick >= (2.0 * body) && lower_wick <= (0.2 * range_span)) {
        return -1; // Bearish Shooting Star
    }
    // Strong Bullish Engulfing
    if (close > open && (body / range_span) > 0.70) {
        return +2; // Strong Bullish Momentum
    }
    // Strong Bearish Engulfing
    if (close < open && (body / range_span) > 0.70) {
        return -2; // Strong Bearish Breakdown
    }

    return 0; // Inconclusive
}

// Package 5: Custom Zero-Copy Micro-JSON Tick Stream Decapsulator (priyanshscpp/Cpp-HFT)
static inline double parse_fast_float(const char* p, const char* end, const char** out_end) {
    // Skip spaces and quotes
    while (p < end && (*p == ' ' || *p == '\"' || *p == ':')) ++p;

    double val = 0.0;
    double sign = 1.0;
    if (p < end && *p == '-') {
        sign = -1.0;
        ++p;
    }

    // Integer part
    while (p < end && *p >= '0' && *p <= '9') {
        val = val * 10.0 + (*p - '0');
        ++p;
    }

    // Fractional part
    if (p < end && *p == '.') {
        ++p;
        double factor = 0.1;
        while (p < end && *p >= '0' && *p <= '9') {
            val += (*p - '0') * factor;
            factor *= 0.1;
            ++p;
        }
    }

    if (out_end) *out_end = p;
    return sign * val;
}

HFT_EXPORT int fast_parse_book_ticker(
    const char* json_str,
    int len,
    double* out_bid,
    double* out_ask,
    double* out_bid_qty,
    double* out_ask_qty
) {
    if (HFT_UNLIKELY(!json_str || len < 15)) return 0;

    const char* p = json_str;
    const char* end = json_str + len;

    bool has_bid = false, has_ask = false;

    // Scan for "b", "B", "a", "A" keys (Binance bookTicker protocol)
    while (p < end - 4) {
        if (*p == '\"') {
            const char key = *(p + 1);
            if (*(p + 2) == '\"') {
                const char* val_start = p + 3;
                if (key == 'b' && out_bid) {
                    *out_bid = parse_fast_float(val_start, end, &p);
                    has_bid = true;
                } else if (key == 'a' && out_ask) {
                    *out_ask = parse_fast_float(val_start, end, &p);
                    has_ask = true;
                } else if (key == 'B' && out_bid_qty) {
                    *out_bid_qty = parse_fast_float(val_start, end, &p);
                } else if (key == 'A' && out_ask_qty) {
                    *out_ask_qty = parse_fast_float(val_start, end, &p);
                }
            }
        }
        ++p;
    }

    return (has_bid && has_ask) ? 1 : 0;
}

HFT_EXPORT void* fast_feed_arbitrator_create() {
    return new FastFeedArbitrator();
}

HFT_EXPORT void fast_feed_arbitrator_free(void* handle) {
    if (handle) delete static_cast<FastFeedArbitrator*>(handle);
}

HFT_EXPORT int fast_feed_arbitrator_ingest(
    void* handle,
    char feed_id,
    uint64_t sequence_id,
    uint64_t arrival_ns,
    double bid,
    double ask,
    double bid_qty,
    double ask_qty
) {
    if (!handle) return 0;
    auto* arb = static_cast<FastFeedArbitrator*>(handle);
    ArbitratedPacket pkt{};
    bool fresh = arb->ingest_packet(feed_id, sequence_id, arrival_ns, bid, ask, bid_qty, ask_qty, &pkt);
    return fresh ? 1 : 0;
}

HFT_EXPORT void fast_feed_arbitrator_stats(
    void* handle,
    uint64_t* out_a_wins,
    uint64_t* out_b_wins,
    uint64_t* out_dropped
) {
    if (!handle) return;
    auto* arb = static_cast<FastFeedArbitrator*>(handle);
    if (out_a_wins) *out_a_wins = arb->feed_a_wins();
    if (out_b_wins) *out_b_wins = arb->feed_b_wins();
    if (out_dropped) *out_dropped = arb->dropped_duplicates();
}

HFT_EXPORT int fast_serialize_order_json(
    char* out_buf,
    size_t buf_len,
    const char* symbol,
    const char* side,
    const char* order_type,
    double price,
    double qty,
    const char* client_order_id,
    const char* time_in_force
) {
    if (!out_buf || buf_len < 64) return 0;
    int written = std::snprintf(
        out_buf, buf_len,
        "{\"symbol\":\"%s\",\"side\":\"%s\",\"type\":\"%s\",\"price\":\"%.2f\",\"quantity\":\"%.4f\",\"newClientOrderId\":\"%s\",\"timeInForce\":\"%s\"}",
        symbol ? symbol : "",
        side ? side : "BUY",
        order_type ? order_type : "LIMIT",
        price,
        qty,
        client_order_id ? client_order_id : "",
        time_in_force ? time_in_force : "GTC"
    );
    return (written > 0 && static_cast<size_t>(written) < buf_len) ? written : 0;
}

HFT_EXPORT int fast_hmac_sha256_hex(
    const char* key,
    int key_len,
    const char* data,
    int data_len,
    char* out_hex_sig,
    size_t out_hex_len
) {
    if (!key || key_len <= 0 || !data || data_len <= 0 || !out_hex_sig || out_hex_len < 65) {
        return 0;
    }

    unsigned char md[32];
    size_t md_len = 0;

    EVP_Q_mac(
        nullptr, "HMAC", nullptr, "SHA256", nullptr,
        key, key_len,
        reinterpret_cast<const unsigned char*>(data), data_len,
        md, sizeof(md), &md_len
    );

    if (md_len != 32) return 0;

    static const char hex_digits[] = "0123456789abcdef";
    for (size_t i = 0; i < 32; ++i) {
        out_hex_sig[i * 2]     = hex_digits[(md[i] >> 4) & 0x0F];
        out_hex_sig[i * 2 + 1] = hex_digits[md[i] & 0x0F];
    }
    out_hex_sig[64] = '\0';
    return 1;
}

// Package 8: POSIX Shared Memory Seqlock Snapshot Implementation
HFT_EXPORT void* fast_seqlock_create() {
    return new FastSeqlockSnapshot();
}

HFT_EXPORT void fast_seqlock_free(void* handle) {
    if (handle) {
        delete static_cast<FastSeqlockSnapshot*>(handle);
    }
}

HFT_EXPORT void fast_seqlock_write(
    void* handle,
    uint64_t sequence_id,
    uint64_t timestamp_ns,
    double best_bid_price,
    double best_bid_qty,
    double best_ask_price,
    double best_ask_qty,
    double micro_price,
    double imbalance,
    const char* symbol,
    uint32_t flags
) {
    if (!handle) return;
    auto* seq = static_cast<FastSeqlockSnapshot*>(handle);
    FastMarketSnapshot snap{};
    snap.sequence_id = sequence_id;
    snap.timestamp_ns = timestamp_ns;
    snap.best_bid_price = best_bid_price;
    snap.best_bid_qty = best_bid_qty;
    snap.best_ask_price = best_ask_price;
    snap.best_ask_qty = best_ask_qty;
    snap.micro_price = micro_price;
    snap.imbalance = imbalance;
    if (symbol) {
        std::strncpy(snap.symbol, symbol, sizeof(snap.symbol) - 1);
        snap.symbol[sizeof(snap.symbol) - 1] = '\0';
    }
    snap.flags = flags;
    snap.reserved = 0;

    seq->write(snap);
}

HFT_EXPORT int fast_seqlock_read(
    void* handle,
    uint64_t* out_sequence_id,
    uint64_t* out_timestamp_ns,
    double* out_best_bid_price,
    double* out_best_bid_qty,
    double* out_best_ask_price,
    double* out_best_ask_qty,
    double* out_micro_price,
    double* out_imbalance,
    char* out_symbol,
    uint32_t* out_flags
) {
    if (!handle) return 0;
    auto* seq = static_cast<FastSeqlockSnapshot*>(handle);
    FastMarketSnapshot snap{};
    if (!seq->read(&snap)) {
        return 0; // Torn read detected
    }

    if (out_sequence_id) *out_sequence_id = snap.sequence_id;
    if (out_timestamp_ns) *out_timestamp_ns = snap.timestamp_ns;
    if (out_best_bid_price) *out_best_bid_price = snap.best_bid_price;
    if (out_best_bid_qty) *out_best_bid_qty = snap.best_bid_qty;
    if (out_best_ask_price) *out_best_ask_price = snap.best_ask_price;
    if (out_best_ask_qty) *out_best_ask_qty = snap.best_ask_qty;
    if (out_micro_price) *out_micro_price = snap.micro_price;
    if (out_imbalance) *out_imbalance = snap.imbalance;
    if (out_symbol) {
        std::memcpy(out_symbol, snap.symbol, sizeof(snap.symbol));
    }
    if (out_flags) *out_flags = snap.flags;
    return 1;
}

// Package 9: Institutional Pre-Trade Risk Engine Implementation
HFT_EXPORT void* fast_institutional_risk_create() {
    return new FastInstitutionalRiskGuard();
}

HFT_EXPORT void fast_institutional_risk_free(void* handle) {
    if (handle) {
        delete static_cast<FastInstitutionalRiskGuard*>(handle);
    }
}

HFT_EXPORT void fast_institutional_risk_set_limits(
    void* handle,
    double max_otr_count,
    double max_otr_volume,
    double max_burn_loss_10s,
    double max_burn_loss_60s,
    uint32_t max_duplicate_orders,
    double luld_sigma_k,
    double max_order_notional
) {
    if (!handle) return;
    auto* guard = static_cast<FastInstitutionalRiskGuard*>(handle);
    guard->max_otr_count = max_otr_count;
    guard->max_otr_volume = max_otr_volume;
    guard->max_burn_loss_10s = max_burn_loss_10s;
    guard->max_burn_loss_60s = max_burn_loss_60s;
    guard->max_duplicate_orders = max_duplicate_orders;
    guard->luld_sigma_k = luld_sigma_k;
    guard->max_order_notional = max_order_notional;
}

HFT_EXPORT void fast_institutional_risk_update_market(void* handle, double mid_price) {
    if (!handle) return;
    static_cast<FastInstitutionalRiskGuard*>(handle)->update_reference_market(mid_price);
}

HFT_EXPORT void fast_institutional_risk_on_fill(void* handle, uint64_t now_ns, double trade_qty, double cumulative_pnl) {
    if (!handle) return;
    static_cast<FastInstitutionalRiskGuard*>(handle)->on_trade_executed(now_ns, trade_qty, cumulative_pnl);
}

HFT_EXPORT int fast_institutional_risk_evaluate(
    void* handle,
    uint64_t now_ns,
    uint32_t symbol_id,
    int32_t side,
    double price,
    double quantity,
    int is_reduce_only
) {
    if (!handle) return static_cast<int>(InstitutionalRiskRejectCode::APPROVED);
    auto* guard = static_cast<FastInstitutionalRiskGuard*>(handle);
    auto code = guard->evaluate_order(now_ns, symbol_id, side, price, quantity, is_reduce_only != 0);
    return static_cast<int>(code);
}

HFT_EXPORT void fast_institutional_risk_trigger_hard_kill(void* handle) {
    if (handle) static_cast<FastInstitutionalRiskGuard*>(handle)->trigger_hard_kill();
}

HFT_EXPORT void fast_institutional_risk_trigger_soft_kill(void* handle) {
    if (handle) static_cast<FastInstitutionalRiskGuard*>(handle)->trigger_soft_kill();
}

HFT_EXPORT void fast_institutional_risk_reset_hard_kill(void* handle) {
    if (handle) static_cast<FastInstitutionalRiskGuard*>(handle)->reset_hard_kill_totp();
}

HFT_EXPORT void fast_institutional_risk_reset_soft_kill(void* handle) {
    if (handle) static_cast<FastInstitutionalRiskGuard*>(handle)->reset_soft_kill();
}

HFT_EXPORT void fast_institutional_risk_get_otr_stats(
    void* handle,
    double* out_count_otr,
    double* out_vol_otr,
    uint32_t* out_msgs,
    uint32_t* out_trades
) {
    if (!handle) return;
    static_cast<FastInstitutionalRiskGuard*>(handle)->get_otr_stats(out_count_otr, out_vol_otr, out_msgs, out_trades);
}

// Package 10: Micro-Architectural & Bare-Metal Hardware Abstraction
HFT_EXPORT void* fast_hugepage_alloc(size_t bytes) {
    return HugePageAllocator::allocate_2mb_hugepages(bytes);
}

HFT_EXPORT void fast_hugepage_free(void* ptr, size_t bytes) {
    HugePageAllocator::free_hugepages(ptr, bytes);
}

HFT_EXPORT const char* fast_test_transport_policy(int transport_type) {
    static FastDecoupledOrderGateway<PosixSocketPolicy> s_posix{PosixSocketPolicy(0)};
    static FastDecoupledOrderGateway<IoUringPolicy> s_uring{IoUringPolicy(true)};
    static FastDecoupledOrderGateway<OpenOnloadPolicy> s_onload{OpenOnloadPolicy(true)};
    static FastDecoupledOrderGateway<DpdkPolicy> s_dpdk{DpdkPolicy(true)};

    switch (transport_type) {
        case 1: return s_posix.get_active_transport_name();
        case 2: return s_uring.get_active_transport_name();
        case 3: return s_onload.get_active_transport_name();
        case 4: return s_dpdk.get_active_transport_name();
        default: return "UNKNOWN_TRANSPORT";
    }
}

// Package 11: Precision Timekeeping & Nanosecond Telemetry Implementation
HFT_EXPORT void* fast_precision_time_create() {
    return new PrecisionTimeManager();
}

HFT_EXPORT void fast_precision_time_free(void* handle) {
    if (handle) {
        delete static_cast<PrecisionTimeManager*>(handle);
    }
}

HFT_EXPORT uint64_t fast_precision_time_get_tsc(void* handle) {
    if (!handle) return 0;
    return static_cast<PrecisionTimeManager*>(handle)->get_tsc_now();
}

HFT_EXPORT uint64_t fast_precision_time_cycles_to_ns(void* handle, uint64_t cycles) {
    if (!handle) return 0;
    return static_cast<PrecisionTimeManager*>(handle)->tsc_cycles_to_ns(cycles);
}

HFT_EXPORT double fast_precision_time_get_tsc_ghz(void* handle) {
    if (!handle) return 0.0;
    return static_cast<PrecisionTimeManager*>(handle)->get_tsc_freq_ghz();
}

HFT_EXPORT uint64_t fast_precision_time_next_trace_id(void* handle) {
    if (!handle) return 0;
    return static_cast<PrecisionTimeManager*>(handle)->next_trace_id();
}

HFT_EXPORT void fast_precision_time_get_clock_status(
    void* handle,
    double* out_offset_us,
    double* out_dispersion_us,
    int* out_is_ptp,
    int* out_healthy,
    char* out_source
) {
    if (!handle) return;
    auto status = static_cast<PrecisionTimeManager*>(handle)->get_clock_status();
    if (out_offset_us) *out_offset_us = status.offset_us;
    if (out_dispersion_us) *out_dispersion_us = status.root_dispersion_us;
    if (out_is_ptp) *out_is_ptp = status.is_ptp_active ? 1 : 0;
    if (out_healthy) *out_healthy = status.offset_healthy ? 1 : 0;
    if (out_source) {
        std::strncpy(out_source, status.sync_source, 31);
        out_source[31] = '\0';
    }
}

HFT_EXPORT void fast_precision_time_set_clock_status(
    void* handle,
    double offset_us,
    double dispersion_us,
    int is_ptp,
    const char* source
) {
    if (!handle) return;
    static_cast<PrecisionTimeManager*>(handle)->update_clock_discipline(
        offset_us, dispersion_us, is_ptp != 0, source
    );
}

// Package 12: C++ & Python Watchdog Heartbeat & Zero-Copy SBE Serialization
HFT_EXPORT void* fast_ipc_watchdog_create(uint64_t timeout_ns) {
    return new CppPythonHeartbeatWatchdog(timeout_ns);
}

HFT_EXPORT void fast_ipc_watchdog_free(void* handle) {
    if (handle) {
        delete static_cast<CppPythonHeartbeatWatchdog*>(handle);
    }
}

HFT_EXPORT void fast_ipc_watchdog_pulse(void* handle, uint64_t now_ns) {
    if (handle) static_cast<CppPythonHeartbeatWatchdog*>(handle)->pulse(now_ns);
}

HFT_EXPORT int fast_ipc_watchdog_evaluate(void* handle, uint64_t now_ns) {
    if (!handle) return 1;
    return static_cast<CppPythonHeartbeatWatchdog*>(handle)->evaluate_liveness(now_ns) ? 1 : 0;
}

HFT_EXPORT int fast_ipc_watchdog_is_frozen(void* handle) {
    if (!handle) return 0;
    return static_cast<CppPythonHeartbeatWatchdog*>(handle)->is_frozen() ? 1 : 0;
}

HFT_EXPORT uint32_t fast_ipc_watchdog_cancellation_trips(void* handle) {
    if (!handle) return 0;
    return static_cast<CppPythonHeartbeatWatchdog*>(handle)->cancellation_trips();
}

HFT_EXPORT int fast_sbe_encode_order(
    char* out_buf,
    size_t buf_len,
    uint64_t trace_id,
    uint64_t timestamp_ns,
    uint32_t symbol_id,
    int32_t side,
    double price,
    double quantity,
    uint32_t flags
) {
    return SbeSerializer::encode_order_intent(
        out_buf, buf_len, trace_id, timestamp_ns, symbol_id, side, price, quantity, flags
    );
}

HFT_EXPORT int fast_sbe_decode_order(
    const char* in_buf,
    size_t len,
    uint64_t* out_trace_id,
    uint64_t* out_timestamp_ns,
    uint32_t* out_symbol_id,
    int32_t* out_side,
    double* out_price,
    double* out_quantity,
    uint32_t* out_flags
) {
    const auto* frame = SbeSerializer::decode_order_intent(in_buf, len);
    if (!frame) return 0;

    if (out_trace_id) *out_trace_id = frame->trace_id;
    if (out_timestamp_ns) *out_timestamp_ns = frame->timestamp_ns;
    if (out_symbol_id) *out_symbol_id = frame->symbol_id;
    if (out_side) *out_side = frame->side;
    if (out_price) *out_price = frame->price;
    if (out_quantity) *out_quantity = frame->quantity;
    if (out_flags) *out_flags = frame->flags;

    return 1;
}

// Package 13: Institutional Post-Trade Transaction Cost Analysis (TCA) & Markout Engine
HFT_EXPORT void fast_tca_calc_implementation_shortfall(
    double execution_price,
    double arrival_mid_price,
    double exchange_recv_mid_price,
    int32_t side,
    double* out_total_bps,
    double* out_delay_bps,
    double* out_impact_bps,
    int* out_is_price_improved
) {
    auto res = tango::hft::ImplementationShortfall::calculate(
        execution_price, arrival_mid_price, exchange_recv_mid_price, side
    );
    if (out_total_bps) *out_total_bps = res.total_shortfall_bps;
    if (out_delay_bps) *out_delay_bps = res.delay_drift_bps;
    if (out_impact_bps) *out_impact_bps = res.execution_impact_bps;
    if (out_is_price_improved) *out_is_price_improved = res.is_price_improved ? 1 : 0;
}

HFT_EXPORT void* fast_tca_engine_create() {
    return new (std::nothrow) tango::hft::InstitutionalTcaEngine();
}

HFT_EXPORT void fast_tca_engine_free(void* handle) {
    if (handle) {
        delete static_cast<tango::hft::InstitutionalTcaEngine*>(handle);
    }
}

HFT_EXPORT void fast_tca_record_fill(
    void* handle,
    uint64_t fill_id,
    uint64_t trace_id,
    uint32_t symbol_id,
    int32_t side,
    int is_maker,
    double fill_price,
    double fill_qty,
    uint64_t fill_timestamp_ns,
    uint64_t tick_to_trade_latency_ns,
    int vol_regime,
    double arrival_mid_price,
    double exchange_recv_mid_price
) {
    if (!handle) return;
    auto* engine = static_cast<tango::hft::InstitutionalTcaEngine*>(handle);
    engine->record_fill(
        fill_id, trace_id, symbol_id, side, is_maker != 0,
        fill_price, fill_qty, fill_timestamp_ns, tick_to_trade_latency_ns,
        static_cast<uint8_t>(vol_regime), arrival_mid_price, exchange_recv_mid_price
    );
}

HFT_EXPORT void fast_tca_record_passive_order_lifecycle(
    void* handle,
    uint64_t order_id,
    uint64_t placement_ns,
    uint64_t terminal_ns,
    double queue_depth_ahead_btc,
    int is_filled
) {
    if (!handle) return;
    auto* engine = static_cast<tango::hft::InstitutionalTcaEngine*>(handle);
    engine->record_passive_order_lifecycle(
        order_id, placement_ns, terminal_ns, queue_depth_ahead_btc, is_filled != 0
    );
}

HFT_EXPORT void fast_tca_update_mid_price(
    void* handle,
    uint32_t symbol_id,
    double current_mid,
    uint64_t current_timestamp_ns
) {
    if (!handle) return;
    auto* engine = static_cast<tango::hft::InstitutionalTcaEngine*>(handle);
    engine->update_mid_price(symbol_id, current_mid, current_timestamp_ns);
}

HFT_EXPORT int fast_tca_get_markout_summary(
    void* handle,
    int filter_maker_only,
    int filter_vol_regime,
    int latency_decile_filter,
    uint64_t* out_horizons_ms,
    double* out_avg_bps,
    double* out_toxic_ratio,
    uint32_t* out_counts,
    int max_horizons
) {
    if (!handle || max_horizons <= 0) return 0;
    auto* engine = static_cast<tango::hft::InstitutionalTcaEngine*>(handle);
    auto summaries = engine->get_markout_curve_segmented(
        filter_maker_only, filter_vol_regime, latency_decile_filter
    );

    int count_to_copy = std::min(max_horizons, static_cast<int>(tango::hft::NUM_MARKOUT_HORIZONS));
    for (int i = 0; i < count_to_copy; ++i) {
        if (out_horizons_ms) out_horizons_ms[i] = summaries[i].horizon_ms;
        if (out_avg_bps) out_avg_bps[i] = summaries[i].avg_markout_bps;
        if (out_toxic_ratio) out_toxic_ratio[i] = summaries[i].toxic_adverse_ratio;
        if (out_counts) out_counts[i] = summaries[i].sample_count;
    }
    return count_to_copy;
}

HFT_EXPORT int fast_tca_get_queue_depth_summary(
    void* handle,
    uint32_t* out_total_orders,
    uint32_t* out_filled_orders,
    uint32_t* out_cancelled_orders,
    double* out_fill_rates,
    double* out_avg_time_ms,
    double* out_p50_time_ms,
    double* out_p95_time_ms,
    int num_buckets
) {
    if (!handle || num_buckets <= 0) return 0;
    auto* engine = static_cast<tango::hft::InstitutionalTcaEngine*>(handle);
    auto stats = engine->get_queue_depth_statistics();

    int count_to_copy = std::min(num_buckets, static_cast<int>(tango::hft::QueueDepthBucket::COUNT));
    for (int i = 0; i < count_to_copy; ++i) {
        if (out_total_orders) out_total_orders[i] = stats[i].total_orders;
        if (out_filled_orders) out_filled_orders[i] = stats[i].filled_orders;
        if (out_cancelled_orders) out_cancelled_orders[i] = stats[i].cancelled_orders;
        if (out_fill_rates) out_fill_rates[i] = stats[i].fill_rate;
        if (out_avg_time_ms) out_avg_time_ms[i] = stats[i].avg_time_in_book_ms;
        if (out_p50_time_ms) out_p50_time_ms[i] = stats[i].p50_time_to_fill_ms;
        if (out_p95_time_ms) out_p95_time_ms[i] = stats[i].p95_time_to_fill_ms;
    }
    return count_to_copy;
}

// Inventory Aging & Progressive Time-Decay Exit
HFT_EXPORT void* fast_inventory_aging_create(
    double intended_sec,
    double decay_start_sec,
    double emergency_sec,
    double half_life
) {
    return new (std::nothrow) tango::hft::InventoryAgingEngine(
        intended_sec, decay_start_sec, emergency_sec, half_life
    );
}

HFT_EXPORT void fast_inventory_aging_free(void* handle) {
    if (handle) {
        delete static_cast<tango::hft::InventoryAgingEngine*>(handle);
    }
}

HFT_EXPORT void fast_inventory_aging_record_closed(void* handle, double holding_duration_sec) {
    if (!handle) return;
    static_cast<tango::hft::InventoryAgingEngine*>(handle)->record_closed_position(holding_duration_sec);
}

HFT_EXPORT void fast_inventory_aging_get_distribution(
    void* handle,
    double* out_p50_sec,
    double* out_p95_sec,
    double* out_mean_sec
) {
    if (!handle) return;
    static_cast<tango::hft::InventoryAgingEngine*>(handle)->get_holding_duration_distribution(
        out_p50_sec, out_p95_sec, out_mean_sec
    );
}

HFT_EXPORT void fast_inventory_aging_evaluate_exit(
    void* handle,
    int32_t position_side,
    double entry_price,
    double initial_target_price,
    double current_mid,
    double holding_time_sec,
    double* out_adjusted_exit_price,
    int* out_emergency_market_exit
) {
    if (!handle) return;
    static_cast<tango::hft::InventoryAgingEngine*>(handle)->evaluate_time_decay_exit(
        position_side, entry_price, initial_target_price, current_mid, holding_time_sec,
        out_adjusted_exit_price, out_emergency_market_exit
    );
}

// Package 14: Tier-1 Deterministic Simulation Testing (DST), OMS Model Checking & Double-Entry Ledger
HFT_EXPORT void* fast_dst_prng_create(uint64_t seed) {
    return new (std::nothrow) tango::formal::SplitMix64(seed);
}

HFT_EXPORT void fast_dst_prng_free(void* handle) {
    if (handle) {
        delete static_cast<tango::formal::SplitMix64*>(handle);
    }
}

HFT_EXPORT uint64_t fast_dst_prng_next_u64(void* handle) {
    if (!handle) return 0;
    return static_cast<tango::formal::SplitMix64*>(handle)->next_u64();
}

HFT_EXPORT double fast_dst_prng_next_double(void* handle) {
    if (!handle) return 0.0;
    return static_cast<tango::formal::SplitMix64*>(handle)->next_double();
}

HFT_EXPORT int fast_dst_fuzz_validate_payload(
    double price,
    double quantity,
    uint64_t sequence_id,
    uint64_t expected_seq,
    char* out_reason,
    int max_reason_len
) {
    auto res = tango::formal::validate_market_payload(price, quantity, sequence_id, expected_seq);
    if (out_reason && max_reason_len > 0) {
        std::strncpy(out_reason, res.rejection_reason, max_reason_len - 1);
        out_reason[max_reason_len - 1] = '\0';
    }
    return res.is_safe ? 1 : 0;
}

HFT_EXPORT int fast_oms_model_check_transition(
    int current_state,
    int event,
    int* out_next_state,
    int* out_is_terminal
) {
    if (current_state < 0 || current_state >= static_cast<int>(tango::formal::OmsState::STATE_COUNT) ||
        event < 0 || event >= static_cast<int>(tango::formal::OmsEvent::EVENT_COUNT)) {
        if (out_next_state) *out_next_state = current_state;
        if (out_is_terminal) *out_is_terminal = 0;
        return 0;
    }

    tango::formal::OmsState curr = static_cast<tango::formal::OmsState>(current_state);
    tango::formal::OmsEvent evt = static_cast<tango::formal::OmsEvent>(event);
    tango::formal::OmsState nxt = curr;
    std::string diag;

    bool ok = tango::formal::ExhaustiveOmsModelChecker::transition(curr, evt, nxt, diag);
    if (out_next_state) *out_next_state = static_cast<int>(nxt);
    if (out_is_terminal) *out_is_terminal = tango::formal::ExhaustiveOmsModelChecker::is_terminal(nxt) ? 1 : 0;

    return ok ? 1 : 0;
}

HFT_EXPORT void* fast_double_entry_create(double initial_equity_usd) {
    return new (std::nothrow) tango::formal::DoubleEntryLedger(initial_equity_usd);
}

HFT_EXPORT void fast_double_entry_free(void* handle) {
    if (handle) {
        delete static_cast<tango::formal::DoubleEntryLedger*>(handle);
    }
}

HFT_EXPORT void fast_double_entry_record_trade(
    void* handle,
    double fill_price,
    double fill_qty,
    double fee_usd,
    double realized_pnl_usd
) {
    if (!handle) return;
    static_cast<tango::formal::DoubleEntryLedger*>(handle)->record_trade_fill(
        fill_price, fill_qty, fee_usd, realized_pnl_usd
    );
}

HFT_EXPORT void fast_double_entry_record_funding(void* handle, double funding_usd) {
    if (!handle) return;
    static_cast<tango::formal::DoubleEntryLedger*>(handle)->record_funding_payment(funding_usd);
}

HFT_EXPORT void fast_double_entry_update_unrealized(void* handle, double unrealized_usd) {
    if (!handle) return;
    static_cast<tango::formal::DoubleEntryLedger*>(handle)->update_unrealized_pnl(unrealized_usd);
}

HFT_EXPORT int fast_double_entry_is_halted(void* handle) {
    if (!handle) return 0;
    return static_cast<tango::formal::DoubleEntryLedger*>(handle)->is_halted() ? 1 : 0;
}

HFT_EXPORT void fast_double_entry_get_balances(
    void* handle,
    double* out_equity,
    double* out_realized,
    double* out_fees,
    double* out_funding,
    double* out_unrealized
) {
    if (!handle) return;
    auto* ledger = static_cast<tango::formal::DoubleEntryLedger*>(handle);
    if (out_equity) *out_equity = ledger->current_equity_usd();
    if (out_realized) *out_realized = ledger->realized_pnl_usd();
    if (out_fees) *out_fees = ledger->fees_paid_usd();
    if (out_funding) *out_funding = ledger->funding_usd();
    if (out_unrealized) *out_unrealized = ledger->unrealized_pnl_usd();
}

// Package 15: Micro-Architectural Silicon & Memory-Bus Optimization Engine
HFT_EXPORT void* fast_soa_book_create() {
    return new (std::nothrow) tango::microarch::SoAL2OrderBook();
}

HFT_EXPORT void fast_soa_book_free(void* handle) {
    if (handle) {
        delete static_cast<tango::microarch::SoAL2OrderBook*>(handle);
    }
}

HFT_EXPORT void fast_soa_book_update_bid(void* handle, double price, double qty, uint32_t order_cnt) {
    if (!handle) return;
    static_cast<tango::microarch::SoAL2OrderBook*>(handle)->update_bid(price, qty, order_cnt);
}

HFT_EXPORT void fast_soa_book_update_ask(void* handle, double price, double qty, uint32_t order_cnt) {
    if (!handle) return;
    static_cast<tango::microarch::SoAL2OrderBook*>(handle)->update_ask(price, qty, order_cnt);
}

HFT_EXPORT void fast_soa_book_get_bbo(void* handle, double* out_bid, double* out_ask, double* out_mid) {
    if (!handle) return;
    auto* book = static_cast<tango::microarch::SoAL2OrderBook*>(handle);
    if (out_bid) *out_bid = book->best_bid();
    if (out_ask) *out_ask = book->best_ask();
    if (out_mid) *out_mid = book->mid_price();
}

HFT_EXPORT int fast_mlockall_lock_memory() {
    return tango::microarch::MemoryPageLocker::lock_all_memory() ? 1 : 0;
}

HFT_EXPORT void fast_pretouch_pages(void* ptr, size_t size_bytes) {
    tango::microarch::MemoryPageLocker::pretouch_memory_pages(ptr, size_bytes);
}

HFT_EXPORT void* fast_batched_transceiver_create() {
    return new (std::nothrow) tango::microarch::BatchedSyscallTransceiver();
}

HFT_EXPORT void fast_batched_transceiver_free(void* handle) {
    if (handle) {
        delete static_cast<tango::microarch::BatchedSyscallTransceiver*>(handle);
    }
}

HFT_EXPORT int fast_batched_transceiver_stage(void* handle, const char* data, size_t len) {
    if (!handle) return 0;
    return static_cast<tango::microarch::BatchedSyscallTransceiver*>(handle)->stage_frame(data, len) ? 1 : 0;
}

HFT_EXPORT size_t fast_batched_transceiver_flush(void* handle, int fd) {
    if (!handle) return 0;
    return static_cast<tango::microarch::BatchedSyscallTransceiver*>(handle)->flush_batched(fd);
}

HFT_EXPORT void fast_get_microarch_stats(
    double* out_l1_hit,
    double* out_branch_hit,
    int* out_lto,
    int* out_pgo,
    int* out_mlockall,
    int* out_avx2
) {
    auto tel = tango::microarch::get_microarch_telemetry();
    if (out_l1_hit) *out_l1_hit = tel.l1_dcache_hit_rate_pct;
    if (out_branch_hit) *out_branch_hit = tel.branch_hit_rate_pct;
    if (out_lto) *out_lto = tel.lto_enabled ? 1 : 0;
    if (out_pgo) *out_pgo = tel.pgo_enabled ? 1 : 0;
    if (out_mlockall) *out_mlockall = tel.mlockall_active ? 1 : 0;
    if (out_avx2) *out_avx2 = tel.avx2_available ? 1 : 0;
}

// Package 16: Concurrency Hygiene, CPU Affinity Isolation & Thread-Local PRNG
HFT_EXPORT int fast_set_thread_affinity(const int* cpu_ids, size_t count) {
    return tango::concurrency::ThreadAffinityController::set_thread_affinity(pthread_self(), cpu_ids, count) ? 1 : 0;
}

HFT_EXPORT int fast_is_thread_isolated_from_trading() {
    return tango::concurrency::ThreadAffinityController::is_thread_isolated_from_trading_cores(pthread_self()) ? 1 : 0;
}

HFT_EXPORT uint64_t fast_get_thread_affinity_mask() {
    return tango::concurrency::ThreadAffinityController::get_affinity_mask(pthread_self());
}

HFT_EXPORT void* fast_immortal_symbols_create() {
    return new (std::nothrow) tango::concurrency::ImmortalConstantsRegistry();
}

HFT_EXPORT void fast_immortal_symbols_free(void* handle) {
    if (handle) {
        delete static_cast<tango::concurrency::ImmortalConstantsRegistry*>(handle);
    }
}

HFT_EXPORT int fast_immortal_symbols_lookup(
    void* handle,
    uint32_t symbol_id,
    char* out_name,
    int max_name_len,
    double* out_tick_size,
    double* out_lot_size,
    double* out_min_notional
) {
    if (!handle) return 0;
    auto* reg = static_cast<tango::concurrency::ImmortalConstantsRegistry*>(handle);
    const auto* meta = reg->lookup(symbol_id);
    if (!meta) return 0;

    if (out_name && max_name_len > 0) {
        std::strncpy(out_name, meta->symbol_name, max_name_len - 1);
        out_name[max_name_len - 1] = '\0';
    }
    if (out_tick_size) *out_tick_size = meta->tick_size;
    if (out_lot_size) *out_lot_size = meta->lot_size;
    if (out_min_notional) *out_min_notional = meta->min_notional;

    return 1;
}

HFT_EXPORT void* fast_strategy_prng_create(uint64_t seed) {
    return new (std::nothrow) tango::concurrency::ThreadLocalStrategyPrng(seed);
}

HFT_EXPORT void fast_strategy_prng_free(void* handle) {
    if (handle) {
        delete static_cast<tango::concurrency::ThreadLocalStrategyPrng*>(handle);
    }
}

HFT_EXPORT uint32_t fast_strategy_prng_dither_us(void* handle, uint32_t min_us, uint32_t max_us) {
    if (!handle) return min_us;
    return static_cast<tango::concurrency::ThreadLocalStrategyPrng*>(handle)->generate_dither_us(min_us, max_us);
}

// ============================================================================
// Package 17: Adversarial Microstructure & Smart Order Routing (SOR) Forensics
// ============================================================================
HFT_EXPORT void* fast_flicker_filter_create(double min_persist_ms) {
    return new (std::nothrow) tango::adversarial::AntiSpoofFlickerFilter(min_persist_ms);
}

HFT_EXPORT void fast_flicker_filter_free(void* handle) {
    if (handle) {
        delete static_cast<tango::adversarial::AntiSpoofFlickerFilter*>(handle);
    }
}

HFT_EXPORT void fast_flicker_filter_update(void* handle, int is_bid, double price, double qty, uint64_t timestamp_ns, int is_cancel) {
    if (handle) {
        static_cast<tango::adversarial::AntiSpoofFlickerFilter*>(handle)->on_depth_update(is_bid, price, qty, timestamp_ns, is_cancel);
    }
}

HFT_EXPORT void fast_flicker_filter_trade(void* handle, int is_bid, double price, double qty) {
    if (handle) {
        static_cast<tango::adversarial::AntiSpoofFlickerFilter*>(handle)->on_trade(is_bid, price, qty);
    }
}

HFT_EXPORT void fast_flicker_filter_compute(void* handle, uint64_t current_time_ns, double* out_filtered_obi, double* out_filtered_micro_price, int* out_spoofs_filtered) {
    if (handle) {
        static_cast<tango::adversarial::AntiSpoofFlickerFilter*>(handle)->compute_filtered_book(
            current_time_ns, out_filtered_obi, out_filtered_micro_price, out_spoofs_filtered
        );
    }
}

HFT_EXPORT double fast_randomize_child_order(double base_qty, double min_pct, double max_pct, double lot_size, uint64_t seed) {
    return tango::adversarial::OrderRandomizer::randomize_size(base_qty, min_pct, max_pct, lot_size, seed);
}

HFT_EXPORT double fast_randomize_interval_ms(double base_ms, double jitter_range_ms, uint64_t seed) {
    return tango::adversarial::OrderRandomizer::randomize_interval(base_ms, jitter_range_ms, seed);
}

HFT_EXPORT void* fast_basis_guard_create(double max_basis_bps, double max_zscore, size_t window_size) {
    return new (std::nothrow) tango::adversarial::CrossVenueBasisGuard(max_basis_bps, max_zscore, window_size);
}

HFT_EXPORT void fast_basis_guard_free(void* handle) {
    if (handle) {
        delete static_cast<tango::adversarial::CrossVenueBasisGuard*>(handle);
    }
}

HFT_EXPORT void fast_basis_guard_update(void* handle, double perp_price, double spot_price, uint64_t timestamp_ns) {
    if (handle) {
        static_cast<tango::adversarial::CrossVenueBasisGuard*>(handle)->update(perp_price, spot_price, timestamp_ns);
    }
}

HFT_EXPORT void fast_basis_guard_check(void* handle, int* out_is_halted, double* out_basis_bps, double* out_zscore, double* out_mean_basis) {
    if (handle) {
        auto* guard = static_cast<tango::adversarial::CrossVenueBasisGuard*>(handle);
        if (out_is_halted) *out_is_halted = guard->is_halted() ? 1 : 0;
        if (out_basis_bps) *out_basis_bps = guard->get_current_basis_bps();
        if (out_zscore) *out_zscore = guard->get_current_zscore();
        if (out_mean_basis) *out_mean_basis = guard->get_mean_basis_bps();
    }
}

HFT_EXPORT void* fast_iceberg_detector_create(double threshold_multiplier) {
    return new (std::nothrow) tango::adversarial::IcebergDetector(threshold_multiplier);
}

HFT_EXPORT void fast_iceberg_detector_free(void* handle) {
    if (handle) {
        delete static_cast<tango::adversarial::IcebergDetector*>(handle);
    }
}

HFT_EXPORT void fast_iceberg_detector_on_book(void* handle, int is_bid, double price, double visible_qty) {
    if (handle) {
        static_cast<tango::adversarial::IcebergDetector*>(handle)->on_book_update(is_bid, price, visible_qty);
    }
}

HFT_EXPORT void fast_iceberg_detector_on_trade(void* handle, int is_bid, double price, double executed_qty) {
    if (handle) {
        static_cast<tango::adversarial::IcebergDetector*>(handle)->on_trade(is_bid, price, executed_qty);
    }
}

HFT_EXPORT int fast_iceberg_detector_check(void* handle, double price, int* out_has_iceberg, double* out_est_hidden_qty) {
    if (handle) {
        return static_cast<tango::adversarial::IcebergDetector*>(handle)->check_level(price, out_has_iceberg, out_est_hidden_qty) ? 1 : 0;
    }
    return 0;
}

HFT_EXPORT void* fast_fee_tier_tracker_create(double warning_buffer_pct) {
    return new (std::nothrow) tango::adversarial::FeeTierCliffTracker(warning_buffer_pct);
}

HFT_EXPORT void fast_fee_tier_tracker_free(void* handle) {
    if (handle) {
        delete static_cast<tango::adversarial::FeeTierCliffTracker*>(handle);
    }
}

HFT_EXPORT void fast_fee_tier_tracker_record(void* handle, double trade_usd, uint64_t timestamp_ns) {
    if (handle) {
        static_cast<tango::adversarial::FeeTierCliffTracker*>(handle)->record_trade(trade_usd, timestamp_ns);
    }
}

HFT_EXPORT void fast_fee_tier_tracker_set_volume(void* handle, double volume_usd) {
    if (handle) {
        static_cast<tango::adversarial::FeeTierCliffTracker*>(handle)->set_rolling_volume(volume_usd);
    }
}

HFT_EXPORT void fast_fee_tier_tracker_status(
    void* handle,
    uint64_t current_time_ns,
    int* out_tier,
    double* out_rolling_vol,
    double* out_dist_cliff_pct,
    int* out_is_warning,
    double* out_maker_fee_bps,
    double* out_taker_fee_bps
) {
    if (handle) {
        static_cast<tango::adversarial::FeeTierCliffTracker*>(handle)->evaluate_status(
            current_time_ns, out_tier, out_rolling_vol, out_dist_cliff_pct, out_is_warning, out_maker_fee_bps, out_taker_fee_bps
        );
    }
}

// ============================================================================
// Package 18: Zero-Trust Enclave Signing & Memory-Protected Key Custody Vault
// ============================================================================
HFT_EXPORT void* fast_enclave_vault_create() {
    return new (std::nothrow) tango::security::EnclaveSigningVault();
}

HFT_EXPORT void fast_enclave_vault_free(void* handle) {
    if (handle) {
        delete static_cast<tango::security::EnclaveSigningVault*>(handle);
    }
}

HFT_EXPORT int fast_enclave_vault_load_direct(void* handle, const char* secret, size_t len) {
    if (handle && secret && len > 0) {
        return static_cast<tango::security::EnclaveSigningVault*>(handle)->load_secret(secret, len) ? 1 : 0;
    }
    return 0;
}

HFT_EXPORT int fast_enclave_vault_load_split_shares(void* handle, const char* share_a, const char* share_b, size_t len) {
    if (handle && share_a && share_b && len > 0) {
        return static_cast<tango::security::EnclaveSigningVault*>(handle)->load_split_shares(share_a, share_b, len) ? 1 : 0;
    }
    return 0;
}

HFT_EXPORT int fast_enclave_vault_sign(void* handle, const char* payload, size_t payload_len, char* out_hex_sig, size_t max_out_len) {
    if (handle && payload && out_hex_sig) {
        return static_cast<tango::security::EnclaveSigningVault*>(handle)->sign_payload(payload, payload_len, out_hex_sig, max_out_len) ? 1 : 0;
    }
    return 0;
}

HFT_EXPORT void fast_enclave_vault_purge(void* handle) {
    if (handle) {
        static_cast<tango::security::EnclaveSigningVault*>(handle)->purge();
    }
}

HFT_EXPORT int fast_enclave_vault_is_active(void* handle) {
    if (handle) {
        return static_cast<tango::security::EnclaveSigningVault*>(handle)->is_active() ? 1 : 0;
    }
    return 0;
}

HFT_EXPORT int fast_enclave_vault_is_mlocked(void* handle) {
    if (handle) {
        return static_cast<tango::security::EnclaveSigningVault*>(handle)->is_mlocked() ? 1 : 0;
    }
    return 0;
}

// ============================================================================
// Package 19: Automated Quantitative Governance, CUSUM Drift & Capacity Engine
// ============================================================================
HFT_EXPORT void* fast_cusum_drift_create(double target_mean_bps, double min_shift_bps, double warn_thresh, double halt_thresh) {
    return new (std::nothrow) tango::governance::CusumDriftDetector(target_mean_bps, min_shift_bps, warn_thresh, halt_thresh);
}

HFT_EXPORT void fast_cusum_drift_free(void* handle) {
    if (handle) {
        delete static_cast<tango::governance::CusumDriftDetector*>(handle);
    }
}

HFT_EXPORT int fast_cusum_drift_update(void* handle, double net_bps_per_trade) {
    if (handle) {
        return static_cast<int>(static_cast<tango::governance::CusumDriftDetector*>(handle)->update(net_bps_per_trade));
    }
    return 0;
}

HFT_EXPORT void fast_cusum_drift_get_status(void* handle, double* out_stat, double* out_multiplier, int* out_state, uint64_t* out_trades, double* out_realized_mean) {
    if (handle) {
        auto* det = static_cast<tango::governance::CusumDriftDetector*>(handle);
        if (out_stat) *out_stat = det->get_cusum_stat();
        if (out_multiplier) *out_multiplier = det->get_size_multiplier();
        if (out_state) *out_state = det->get_state_int();
        if (out_trades) *out_trades = det->get_trade_count();
        if (out_realized_mean) *out_realized_mean = det->get_realized_mean_bps();
    }
}

HFT_EXPORT double fast_market_impact_bps(double order_qty, double adv_qty, double daily_vol_bps, double eta_constant) {
    return tango::governance::MarketImpactCapacityEngine::calculate_impact_bps(order_qty, adv_qty, daily_vol_bps, eta_constant);
}

HFT_EXPORT double fast_solve_capacity_ceiling(double gross_alpha_bps, double fee_bps, double min_hurdle_bps, double adv_qty, double daily_vol_bps, double eta_constant) {
    return tango::governance::MarketImpactCapacityEngine::solve_capacity_ceiling(
        gross_alpha_bps, fee_bps, min_hurdle_bps, adv_qty, daily_vol_bps, eta_constant
    );
}

// ============================================================================
// Package 20: Institutional Disaster Recovery (DR) & Chaos Resilience Engine
// ============================================================================
HFT_EXPORT void* fast_oms_freeze_guard_create(uint64_t max_unacked_ns) {
    return new (std::nothrow) tango::resilience::OmsFreezeGuard(max_unacked_ns);
}

HFT_EXPORT void fast_oms_freeze_guard_free(void* handle) {
    if (handle) {
        delete static_cast<tango::resilience::OmsFreezeGuard*>(handle);
    }
}

HFT_EXPORT void fast_oms_freeze_guard_submit(void* handle, uint64_t timestamp_ns) {
    if (handle) {
        static_cast<tango::resilience::OmsFreezeGuard*>(handle)->on_order_submitted(timestamp_ns);
    }
}

HFT_EXPORT void fast_oms_freeze_guard_ack(void* handle, uint64_t timestamp_ns) {
    if (handle) {
        static_cast<tango::resilience::OmsFreezeGuard*>(handle)->on_order_acked(timestamp_ns);
    }
}

HFT_EXPORT int fast_oms_freeze_guard_check(void* handle, uint64_t current_ts_ns) {
    if (handle) {
        return static_cast<tango::resilience::OmsFreezeGuard*>(handle)->check_health(current_ts_ns) ? 1 : 0;
    }
    return 0;
}

HFT_EXPORT void fast_oms_freeze_guard_reset(void* handle) {
    if (handle) {
        static_cast<tango::resilience::OmsFreezeGuard*>(handle)->manual_reset();
    }
}

HFT_EXPORT void* fast_dead_mans_switch_create(uint64_t timeout_ns) {
    return new (std::nothrow) tango::resilience::DeadMansSwitchGuard(timeout_ns);
}

HFT_EXPORT void fast_dead_mans_switch_free(void* handle) {
    if (handle) {
        delete static_cast<tango::resilience::DeadMansSwitchGuard*>(handle);
    }
}

HFT_EXPORT void fast_dead_mans_switch_heartbeat(void* handle, uint64_t timestamp_ns) {
    if (handle) {
        static_cast<tango::resilience::DeadMansSwitchGuard*>(handle)->on_heartbeat(timestamp_ns);
    }
}

HFT_EXPORT int fast_dead_mans_switch_check(void* handle, uint64_t current_ts_ns) {
    if (handle) {
        return static_cast<tango::resilience::DeadMansSwitchGuard*>(handle)->check_connection(current_ts_ns) ? 1 : 0;
    }
    return 0;
}

HFT_EXPORT void* fast_flash_crash_collar_create(double max_move_pct, double max_spread_bps) {
    return new (std::nothrow) tango::resilience::FlashCrashCollarGuard(max_move_pct, max_spread_bps);
}

HFT_EXPORT void fast_flash_crash_collar_free(void* handle) {
    if (handle) {
        delete static_cast<tango::resilience::FlashCrashCollarGuard*>(handle);
    }
}

HFT_EXPORT int fast_flash_crash_collar_tick(void* handle, double price, double spread_bps, uint64_t timestamp_ns) {
    if (handle) {
        return static_cast<tango::resilience::FlashCrashCollarGuard*>(handle)->on_tick(price, spread_bps, timestamp_ns) ? 1 : 0;
    }
    return 0;
}

HFT_EXPORT void fast_flash_crash_collar_reset(void* handle) {
    if (handle) {
        static_cast<tango::resilience::FlashCrashCollarGuard*>(handle)->reset();
    }
}

// ============================================================================
// Package 21: Formal Concurrency, Memory Model & Memory Arena Exhaustion Engine
// ============================================================================
using FastFormalRing = tango::formal::FormalSpscRingBuffer<uint64_t, 1024>;

HFT_EXPORT void* fast_formal_spsc_create() {
    return new (std::nothrow) FastFormalRing();
}

HFT_EXPORT void fast_formal_spsc_free(void* handle) {
    if (handle) {
        delete static_cast<FastFormalRing*>(handle);
    }
}

HFT_EXPORT int fast_formal_spsc_push(void* handle, uint64_t val) {
    if (handle) {
        return static_cast<FastFormalRing*>(handle)->push(val) ? 1 : 0;
    }
    return 0;
}

HFT_EXPORT int fast_formal_spsc_pop(void* handle, uint64_t* out_val) {
    if (handle && out_val) {
        return static_cast<FastFormalRing*>(handle)->pop(*out_val) ? 1 : 0;
    }
    return 0;
}

HFT_EXPORT size_t fast_formal_spsc_size(void* handle) {
    if (handle) {
        return static_cast<FastFormalRing*>(handle)->size();
    }
    return 0;
}

struct SeqlockQuotePayload {
    double bid;
    double ask;
    double q_bid;
    double q_ask;
};

using FastFormalQuoteSeqlock = tango::formal::FormalSeqlock<SeqlockQuotePayload>;

HFT_EXPORT void* fast_formal_seqlock_create() {
    return new (std::nothrow) FastFormalQuoteSeqlock();
}

HFT_EXPORT void fast_formal_seqlock_free(void* handle) {
    if (handle) {
        delete static_cast<FastFormalQuoteSeqlock*>(handle);
    }
}

HFT_EXPORT void fast_formal_seqlock_write(void* handle, double p_bid, double p_ask, double q_bid, double q_ask) {
    if (handle) {
        SeqlockQuotePayload q{p_bid, p_ask, q_bid, q_ask};
        static_cast<FastFormalQuoteSeqlock*>(handle)->write(q);
    }
}

HFT_EXPORT int fast_formal_seqlock_read(void* handle, double* out_bid, double* out_ask, double* out_q_bid, double* out_q_ask) {
    if (handle) {
        SeqlockQuotePayload q{};
        if (static_cast<FastFormalQuoteSeqlock*>(handle)->read(q)) {
            if (out_bid) *out_bid = q.bid;
            if (out_ask) *out_ask = q.ask;
            if (out_q_bid) *out_q_bid = q.q_bid;
            if (out_q_ask) *out_q_ask = q.q_ask;
            return 1;
        }
    }
    return 0;
}

HFT_EXPORT void* fast_order_arena_create(int policy) {
    auto pol = (policy == 0) ? tango::formal::ArenaExhaustionPolicy::SAFE_HALT : tango::formal::ArenaExhaustionPolicy::BOUNDED_LRU_EVICT;
    return new (std::nothrow) tango::formal::ActiveOrderArena(pol);
}

HFT_EXPORT void fast_order_arena_free(void* handle) {
    if (handle) {
        delete static_cast<tango::formal::ActiveOrderArena*>(handle);
    }
}

HFT_EXPORT int fast_order_arena_allocate(void* handle, uint64_t order_id, double price, double qty, size_t* out_slot) {
    if (handle) {
        auto* arena = static_cast<tango::formal::ActiveOrderArena*>(handle);
        size_t slot = 0;
        auto* rec = arena->allocate(&slot);
        if (rec) {
            rec->order_id = order_id;
            rec->price = price;
            rec->qty = qty;
            if (out_slot) *out_slot = slot;
            return 1;
        }
    }
    return 0;
}

HFT_EXPORT void fast_order_arena_deallocate(void* handle, size_t slot) {
    if (handle) {
        static_cast<tango::formal::ActiveOrderArena*>(handle)->deallocate(slot);
    }
}

HFT_EXPORT void fast_order_arena_stats(void* handle, size_t* out_alloc, size_t* out_cap, uint64_t* out_evict, uint64_t* out_reject, int* out_exhausted) {
    if (handle) {
        auto* arena = static_cast<tango::formal::ActiveOrderArena*>(handle);
        if (out_alloc) *out_alloc = arena->allocated_count();
        if (out_cap) *out_cap = arena->capacity();
        if (out_evict) *out_evict = arena->eviction_count();
        if (out_reject) *out_reject = arena->rejection_count();
        if (out_exhausted) *out_exhausted = arena->is_exhausted() ? 1 : 0;
    }
}

// ============================================================================
// Package 22: Hardware Bus, PCIe, NUMA & DRAM Micro-Physics
// ============================================================================
using FastNtWriter = tango::hardware::NonTemporalStreamWriter;

HFT_EXPORT void* fast_nt_stream_create() {
    return new (std::nothrow) FastNtWriter();
}

HFT_EXPORT void fast_nt_stream_free(void* handle) {
    if (handle) {
        delete static_cast<FastNtWriter*>(handle);
    }
}

HFT_EXPORT void fast_nt_stream_write(void* handle, uint64_t ts_ns, uint64_t order_id, double price, double qty, uint32_t flags, uint32_t symbol_id) {
    if (handle) {
        tango::hardware::TelemetryLogRecord rec;
        rec.timestamp_ns = ts_ns;
        rec.order_id = order_id;
        rec.price = price;
        rec.qty = qty;
        rec.flags = flags;
        rec.symbol_id = symbol_id;
        static_cast<FastNtWriter*>(handle)->write_telemetry_nt(rec);
    }
}

HFT_EXPORT void fast_nt_stream_flush(void* handle) {
    if (handle) {
        static_cast<FastNtWriter*>(handle)->flush();
    }
}

HFT_EXPORT size_t fast_nt_stream_count(void* handle) {
    if (handle) {
        return static_cast<FastNtWriter*>(handle)->write_count();
    }
    return 0;
}

HFT_EXPORT void fast_numa_audit(const char* iface, int cpu_id, int* out_nic_node, int* out_cpu_node, int* out_colocated, int* out_hop_penalty) {
    std::string if_str = (iface && iface[0] != '\0') ? iface : "eth0";
    auto info = tango::hardware::NumaTopologyAuditor::audit_topology(if_str, cpu_id);
    if (out_nic_node) *out_nic_node = info.nic_numa_node;
    if (out_cpu_node) *out_cpu_node = info.current_numa_node;
    if (out_colocated) *out_colocated = info.is_colocated ? 1 : 0;
    if (out_hop_penalty) *out_hop_penalty = info.cross_socket_hop_penalty_ns;
}

HFT_EXPORT void fast_hardware_jitter_benchmark(size_t samples, uint64_t* out_p50_ns, uint64_t* out_p99_ns, uint64_t* out_p99999_ns, uint64_t* out_max_ns, uint64_t* out_spikes_gt_1us) {
    auto res = tango::hardware::JitterAndMicroPhysicsProfiler::benchmark_jitter(samples);
    if (out_p50_ns) *out_p50_ns = res.p50_delta_ns;
    if (out_p99_ns) *out_p99_ns = res.p99_delta_ns;
    if (out_p99999_ns) *out_p99999_ns = res.p99999_delta_ns;
    if (out_max_ns) *out_max_ns = res.max_delta_ns;
    if (out_spikes_gt_1us) *out_spikes_gt_1us = res.spikes_gt_1us;
}

HFT_EXPORT void fast_cache_separation_audit(size_t offset_a, size_t offset_b, int* out_zero_false_sharing, size_t* out_dist) {
    const size_t dist = (offset_a >= offset_b) ? (offset_a - offset_b) : (offset_b - offset_a);
    if (out_dist) *out_dist = dist;
    const size_t line_a = offset_a / 64;
    const size_t line_b = offset_b / 64;
    if (out_zero_false_sharing) *out_zero_false_sharing = (line_a != line_b) ? 1 : 0;
}

// ============================================================================
// Package 23: Wire-Protocol, TLS Record Framing & Socket Mechanics
// ============================================================================
HFT_EXPORT int fast_tls_check_frame_fit(size_t payload_len, uint32_t max_send_fragment) {
    return tango::wire::TlsRecordFramer::will_fit_single_packet(payload_len, max_send_fragment) ? 1 : 0;
}

HFT_EXPORT size_t fast_tls_packet_count(size_t payload_len, uint32_t max_send_fragment) {
    return tango::wire::TlsRecordFramer::calculate_packet_count(payload_len, max_send_fragment);
}

HFT_EXPORT void fast_ws_mask_avx2(char* payload, size_t len, uint32_t mask_key) {
    tango::wire::WebSocketMaskingEngine::mask_inplace_avx2(payload, len, mask_key);
}

HFT_EXPORT void fast_ws_mask_scalar(char* payload, size_t len, uint32_t mask_key) {
    tango::wire::WebSocketMaskingEngine::mask_inplace_scalar(payload, len, mask_key);
}

HFT_EXPORT void fast_ws_mask_benchmark(size_t frame_bytes, size_t iterations, double* out_scalar_gbps, double* out_avx2_gbps, double* out_speedup) {
    auto res = tango::wire::WebSocketMaskingEngine::benchmark(frame_bytes, iterations);
    if (out_scalar_gbps) *out_scalar_gbps = res.scalar_throughput_gbps;
    if (out_avx2_gbps) *out_avx2_gbps = res.avx2_throughput_gbps;
    if (out_speedup) *out_speedup = res.speedup;
}

HFT_EXPORT int fast_socket_tune_hft(int fd, int* out_nodelay, int* out_keepalive, int* out_idle, int* out_intvl, int* out_cnt, int* out_user_timeout, int* out_busy_poll) {
    auto res = tango::wire::FastSocketTuner::tune_hft_socket(fd);
    if (out_nodelay) *out_nodelay = res.tcp_nodelay_set ? 1 : 0;
    if (out_keepalive) *out_keepalive = res.keepalive_enabled ? 1 : 0;
    if (out_idle) *out_idle = res.keepidle_seconds;
    if (out_intvl) *out_intvl = res.keepintvl_seconds;
    if (out_cnt) *out_cnt = res.keepcnt_probes;
    if (out_user_timeout) *out_user_timeout = res.user_timeout_ms;
    if (out_busy_poll) *out_busy_poll = res.busy_poll_us;
    return res.is_valid_hft_socket ? 1 : 0;
}

HFT_EXPORT void fast_tcp_sysctl_audit(int* out_slow_start_idle, int* out_keep_time, int* out_keep_intvl, int* out_keep_probes, int* out_compliant) {
    auto rep = tango::wire::TcpCongestionAuditor::audit_sysctl();
    if (out_slow_start_idle) *out_slow_start_idle = rep.tcp_slow_start_after_idle;
    if (out_keep_time) *out_keep_time = rep.tcp_keepalive_time;
    if (out_keep_intvl) *out_keep_intvl = rep.tcp_keepalive_intvl;
    if (out_keep_probes) *out_keep_probes = rep.tcp_keepalive_probes;
    if (out_compliant) *out_compliant = rep.is_hft_compliant ? 1 : 0;
}

// ============================================================================
// Package 24: Quantitative Microstructure & Toxicity Physics
// ============================================================================
using FastVpinEngine = tango::microstructure::VpinToxicityEngine;
using FastPennyDetector = tango::microstructure::PennyingAndQueueJumpDetector;
using FastContagionFilter = tango::microstructure::CrossAssetContagionFilter;
using FastTcaRealization = tango::microstructure::SpreadRealizationTcaEngine;

HFT_EXPORT void* fast_vpin_create(double bucket_vol, double thresh) {
    return new (std::nothrow) FastVpinEngine(bucket_vol, thresh);
}

HFT_EXPORT void fast_vpin_free(void* handle) {
    if (handle) {
        delete static_cast<FastVpinEngine*>(handle);
    }
}

HFT_EXPORT void fast_vpin_trade(void* handle, double price, double qty, int side, uint64_t ts_ns) {
    if (handle) {
        static_cast<FastVpinEngine*>(handle)->on_trade(price, qty, side, ts_ns);
    }
}

HFT_EXPORT void fast_vpin_get(void* handle, double* out_vpin, double* out_autocorr, double* out_widen_factor, int* out_is_toxic) {
    if (handle) {
        auto* engine = static_cast<FastVpinEngine*>(handle);
        if (out_vpin) *out_vpin = engine->vpin();
        if (out_autocorr) *out_autocorr = engine->trade_autocorrelation();
        if (out_widen_factor) *out_widen_factor = engine->quote_widening_factor();
        if (out_is_toxic) *out_is_toxic = engine->is_toxic_flow() ? 1 : 0;
    }
}

HFT_EXPORT void* fast_penny_detector_create(double tick_size, double micro_size_thresh) {
    return new (std::nothrow) FastPennyDetector(tick_size, micro_size_thresh);
}

HFT_EXPORT void fast_penny_detector_free(void* handle) {
    if (handle) {
        delete static_cast<FastPennyDetector*>(handle);
    }
}

HFT_EXPORT void fast_penny_detector_set_quote(void* handle, double price, int side) {
    if (handle) {
        static_cast<FastPennyDetector*>(handle)->set_active_quote(price, side);
    }
}

HFT_EXPORT void fast_penny_detector_depth(void* handle, double best_price, double best_qty, int side, uint64_t ts_ns, int* out_action, uint32_t* out_count) {
    if (handle) {
        auto* det = static_cast<FastPennyDetector*>(handle);
        det->on_depth_update(best_price, best_qty, side, ts_ns);
        if (out_action) *out_action = static_cast<int>(det->evaluate_action());
        if (out_count) *out_count = det->pennying_count();
    }
}

HFT_EXPORT void* fast_contagion_filter_create(double max_move_pct) {
    return new (std::nothrow) FastContagionFilter(max_move_pct);
}

HFT_EXPORT void fast_contagion_filter_free(void* handle) {
    if (handle) {
        delete static_cast<FastContagionFilter*>(handle);
    }
}

HFT_EXPORT void fast_contagion_filter_tick(void* handle, double price, uint64_t ts_ns, int* out_pause_alt, double* out_momentum_pct) {
    if (handle) {
        auto* filter = static_cast<FastContagionFilter*>(handle);
        filter->on_lead_asset_tick(price, ts_ns);
        if (out_pause_alt) *out_pause_alt = filter->should_pause_altcoin() ? 1 : 0;
        if (out_momentum_pct) *out_momentum_pct = filter->lead_momentum_pct();
    }
}

HFT_EXPORT void* fast_spread_realization_create(double thresh_ratio) {
    return new (std::nothrow) FastTcaRealization(thresh_ratio);
}

HFT_EXPORT void fast_spread_realization_free(void* handle) {
    if (handle) {
        delete static_cast<FastTcaRealization*>(handle);
    }
}

HFT_EXPORT void fast_spread_realization_record(void* handle, double fill_p, double mid_send, double bid_send, double ask_send, int side, double* out_eff_spread, double* out_quoted_spread, double* out_ratio, int* out_excessive) {
    if (handle) {
        auto* engine = static_cast<FastTcaRealization*>(handle);
        auto rec = engine->record_taker_fill(fill_p, mid_send, bid_send, ask_send, side);
        if (out_eff_spread) *out_eff_spread = rec.effective_spread;
        if (out_quoted_spread) *out_quoted_spread = rec.quoted_spread;
        if (out_ratio) *out_ratio = rec.realization_ratio;
        if (out_excessive) *out_excessive = rec.is_excessive_slippage ? 1 : 0;
    }
}

HFT_EXPORT void fast_spread_realization_stats(void* handle, double* out_rolling_ratio, uint64_t* out_excessive_cnt, int* out_structural_slippage) {
    if (handle) {
        auto* engine = static_cast<FastTcaRealization*>(handle);
        if (out_rolling_ratio) *out_rolling_ratio = engine->rolling_ratio();
        if (out_excessive_cnt) *out_excessive_cnt = engine->excessive_count();
        if (out_structural_slippage) *out_structural_slippage = engine->has_structural_slippage() ? 1 : 0;
    }
}

// ============================================================================
// Package 25: Tamper-Evident Audit Storage & Forensics
// ============================================================================
using FastTamperWal = tango::audit::TamperEvidentWal;

HFT_EXPORT void* fast_tamper_wal_create() {
    return new (std::nothrow) FastTamperWal();
}

HFT_EXPORT void fast_tamper_wal_free(void* handle) {
    if (handle) {
        delete static_cast<FastTamperWal*>(handle);
    }
}

HFT_EXPORT size_t fast_tamper_wal_append(void* handle, uint32_t event_type, const void* payload, size_t len, uint64_t ts_ns) {
    if (handle) {
        auto type = static_cast<tango::audit::WalEventType>(event_type);
        return static_cast<FastTamperWal*>(handle)->append_record(type, payload, len, ts_ns);
    }
    return 0;
}

HFT_EXPORT int fast_tamper_wal_verify(void* handle, size_t* out_tampered_seq) {
    if (handle) {
        return static_cast<FastTamperWal*>(handle)->verify_integrity(out_tampered_seq) ? 1 : 0;
    }
    return 0;
}

HFT_EXPORT int fast_tamper_wal_tamper(void* handle, size_t seq_id, uint8_t byte_val) {
    if (handle) {
        return static_cast<FastTamperWal*>(handle)->tamper_record(seq_id, byte_val) ? 1 : 0;
    }
    return 0;
}

HFT_EXPORT size_t fast_tamper_wal_count(void* handle) {
    if (handle) {
        return static_cast<FastTamperWal*>(handle)->record_count();
    }
    return 0;
}

HFT_EXPORT void fast_tamper_wal_tip_hash(void* handle, uint8_t out_hash[32]) {
    if (handle && out_hash) {
        static_cast<FastTamperWal*>(handle)->get_tip_hash(out_hash);
    }
}

// ==============================================================================
// PACKAGE 26: LIVE PRODUCTION GAME-DAY DRILLS
// ==============================================================================

HFT_EXPORT int fast_gameday_cold_start_bootstrap(
    double wallet_usd,
    double btc_qty,
    double btc_upnl,
    size_t orders_cnt,
    int64_t ptp_offset_ns,
    double* out_equity,
    uint64_t* out_duration_us
) {
    tango::gameday::ColdStartReconciliationEngine engine;
    tango::gameday::ExternalPositionSnapshot pos;
    std::strncpy(pos.symbol, "BTC/USDT", sizeof(pos.symbol) - 1);
    pos.position_qty = btc_qty;
    pos.unrealized_pnl = btc_upnl;

    auto res = engine.execute_cold_start_bootstrap(
        wallet_usd,
        &pos,
        (btc_qty != 0.0) ? 1 : 0,
        nullptr,
        orders_cnt,
        ptp_offset_ns
    );

    if (out_equity) *out_equity = res.reconciled_equity_usd;
    if (out_duration_us) *out_duration_us = res.bootstrap_duration_us;
    return res.is_successful ? 1 : 0;
}

HFT_EXPORT int fast_gameday_killswitch_latency(
    size_t resting_orders_count,
    double simulated_rtt_ms,
    double* out_latency_ms,
    int* out_colocated_pass,
    int* out_cloud_pass
) {
    tango::gameday::LiveKillSwitchProfiler profiler;
    profiler.register_resting_orders(resting_orders_count);
    auto m = profiler.trigger_hard_kill(simulated_rtt_ms);

    if (out_latency_ms) *out_latency_ms = m.latency_ms;
    if (out_colocated_pass) *out_colocated_pass = m.meets_colocated_sla ? 1 : 0;
    if (out_cloud_pass) *out_cloud_pass = m.meets_cloud_sla ? 1 : 0;
    return 1;
}

HFT_EXPORT void* fast_gameday_network_drill_create() {
    return new (std::nothrow) tango::gameday::DegradedNetworkDrillEngine();
}

HFT_EXPORT void fast_gameday_network_drill_free(void* handle) {
    if (handle) {
        delete static_cast<tango::gameday::DegradedNetworkDrillEngine*>(handle);
    }
}

HFT_EXPORT int fast_gameday_network_drill_record(
    void* handle,
    double rtt_ms,
    int is_dropped,
    double* out_rtt,
    double* out_jitter,
    double* out_loss,
    int* out_safety_mode
) {
    if (!handle) return 0;
    auto* engine = static_cast<tango::gameday::DegradedNetworkDrillEngine*>(handle);
    auto m = engine->record_packet_sample(rtt_ms, is_dropped != 0);

    if (out_rtt) *out_rtt = m.rolling_rtt_ms;
    if (out_jitter) *out_jitter = m.rolling_jitter_std_ms;
    if (out_loss) *out_loss = m.packet_loss_pct;
    if (out_safety_mode) *out_safety_mode = static_cast<int>(m.active_mode);
    return m.is_degraded ? 1 : 0;
}

HFT_EXPORT void* fast_gameday_hot_reload_create(const char* secret_key) {
    std::string key = secret_key ? secret_key : "tango_config_signing_key_2026";
    return new (std::nothrow) tango::gameday::AtomicConfigHotReloadGovernor(key);
}

HFT_EXPORT void fast_gameday_hot_reload_free(void* handle) {
    if (handle) {
        delete static_cast<tango::gameday::AtomicConfigHotReloadGovernor*>(handle);
    }
}

HFT_EXPORT int fast_gameday_hot_reload_publish(
    void* handle,
    double spread_thresh_bps,
    double max_lot,
    double vpin_thresh,
    double min_profit_bps,
    uint64_t new_version
) {
    if (!handle) return 0;
    auto* gov = static_cast<tango::gameday::AtomicConfigHotReloadGovernor*>(handle);
    return gov->publish_signed_config(spread_thresh_bps, max_lot, vpin_thresh, min_profit_bps, new_version) ? 1 : 0;
}

HFT_EXPORT int fast_gameday_hot_reload_evaluate(
    void* handle,
    double spread_bps,
    double proposed_lot
) {
    if (!handle) return 0;
    auto* gov = static_cast<tango::gameday::AtomicConfigHotReloadGovernor*>(handle);
    return gov->should_place_quote(spread_bps, proposed_lot) ? 1 : 0;
}

// ==============================================================================
// PACKAGE 27: SUB-MICROSECOND HARDWARE, PCIE & SILICON MEMORY PHYSICS
// ==============================================================================

HFT_EXPORT int fast_silicon_verify_struct_alignment(
    size_t* out_book_level_size,
    size_t* out_active_order_size,
    size_t* out_risk_state_size
) {
    if (out_book_level_size) *out_book_level_size = sizeof(tango::silicon::OrderBookLevel);
    if (out_active_order_size) *out_active_order_size = sizeof(tango::silicon::ActiveOrder);
    if (out_risk_state_size) *out_risk_state_size = sizeof(tango::silicon::RiskState);

    bool ok = (alignof(tango::silicon::OrderBookLevel) == 64) &&
              (sizeof(tango::silicon::OrderBookLevel) % 64 == 0) &&
              (alignof(tango::silicon::ActiveOrder) == 64) &&
              (sizeof(tango::silicon::ActiveOrder) % 64 == 0) &&
              (alignof(tango::silicon::RiskState) == 64) &&
              (sizeof(tango::silicon::RiskState) % 64 == 0);
    return ok ? 1 : 0;
}

HFT_EXPORT int fast_silicon_audit_pcie_nic(
    const char* iface,
    uint32_t rx_usecs,
    uint32_t tx_usecs,
    int adaptive_rx,
    int adaptive_tx,
    uint32_t rx_ring,
    uint32_t tx_ring,
    int* out_coalesce_compliant,
    int* out_ring_optimal,
    double* out_dispatch_delay_us
) {
    tango::silicon::PcieNicRingAuditor auditor;
    auto res = auditor.audit_interface_parameters(
        iface,
        rx_usecs,
        tx_usecs,
        adaptive_rx != 0,
        adaptive_tx != 0,
        rx_ring,
        tx_ring
    );

    if (out_coalesce_compliant) *out_coalesce_compliant = res.is_zero_coalesce_compliant ? 1 : 0;
    if (out_ring_optimal) *out_ring_optimal = res.is_ring_size_optimal ? 1 : 0;
    if (out_dispatch_delay_us) *out_dispatch_delay_us = res.measured_pcie_dispatch_delay_us;
    return (res.is_zero_coalesce_compliant && res.is_ring_size_optimal) ? 1 : 0;
}

HFT_EXPORT int fast_silicon_profile_ddio_residency(
    uint32_t rx_descriptors,
    uint32_t buffer_packet_size,
    double ddio_budget_mb,
    double* out_footprint_mb,
    int* out_overflows,
    double* out_hit_rate_pct,
    double* out_dram_penalty_ns
) {
    tango::silicon::DdioL3CacheProfiler profiler;
    auto m = profiler.evaluate_ddio_residency(rx_descriptors, buffer_packet_size, ddio_budget_mb);

    if (out_footprint_mb) *out_footprint_mb = m.total_ring_footprint_mb;
    if (out_overflows) *out_overflows = m.overflows_ddio_ways ? 1 : 0;
    if (out_hit_rate_pct) *out_hit_rate_pct = m.l3_cache_hit_rate_pct;
    if (out_dram_penalty_ns) *out_dram_penalty_ns = m.estimated_ingress_penalty_ns;
    return m.overflows_ddio_ways ? 0 : 1;
}

HFT_EXPORT int fast_silicon_audit_smt_contention(
    uint32_t target_core,
    int* out_smt_active,
    int* out_sibling_id,
    int* out_contention_detected,
    char* out_remediation_buf,
    size_t buf_len
) {
    tango::silicon::SmtContentionAuditor auditor;
    auto audit = auditor.audit_core_affinity(target_core);

    if (out_smt_active) *out_smt_active = audit.smt_active ? 1 : 0;
    if (out_sibling_id) *out_sibling_id = audit.sibling_thread_id;
    if (out_contention_detected) *out_contention_detected = audit.speculative_contention_detected ? 1 : 0;
    if (out_remediation_buf && buf_len > 0) {
        std::strncpy(out_remediation_buf, audit.remediation_action, buf_len - 1);
        out_remediation_buf[buf_len - 1] = '\0';
    }
    return audit.speculative_contention_detected ? 0 : 1;
}

// ==============================================================================
// PACKAGE 28: C++20/23 COMPILER CODEGEN, UB & RUNTIME DETERMINISM
// ==============================================================================

HFT_EXPORT int fast_determinism_parse_wire_header(
    const uint8_t* raw_bytes,
    size_t len,
    uint16_t* out_msg_type,
    uint16_t* out_body_len,
    uint32_t* out_seq_num,
    uint64_t* out_timestamp_ns,
    uint64_t* out_channel_id
) {
    if (!raw_bytes || len < sizeof(tango::determinism::MarketDataWireHeader)) {
        return 0;
    }
    auto hdr = tango::determinism::ZeroCopyWireParser::read_unaligned<tango::determinism::MarketDataWireHeader>(raw_bytes);
    if (out_msg_type) *out_msg_type = hdr.msg_type;
    if (out_body_len) *out_body_len = hdr.body_len;
    if (out_seq_num) *out_seq_num = hdr.sequence_num;
    if (out_timestamp_ns) *out_timestamp_ns = hdr.timestamp_ns;
    if (out_channel_id) *out_channel_id = hdr.channel_id;
    return 1;
}

HFT_EXPORT int fast_determinism_safe_notional(
    int64_t price_ticks,
    int64_t qty_lots,
    int64_t* out_notional,
    uint32_t* out_error_code
) {
    auto res = tango::determinism::SaturatingArithmeticEngine::safe_multiply_ticks(price_ticks, qty_lots);
    if (!res.has_value()) {
        if (out_error_code) *out_error_code = static_cast<uint32_t>(res.error());
        if (out_notional) *out_notional = 0;
        return 0;
    }
    if (out_error_code) *out_error_code = 0;
    if (out_notional) *out_notional = *res;
    return 1;
}

HFT_EXPORT int64_t fast_determinism_saturating_notional(
    int64_t price_ticks,
    int64_t qty_lots
) {
    return tango::determinism::SaturatingArithmeticEngine::saturating_multiply_ticks(price_ticks, qty_lots);
}

HFT_EXPORT int fast_determinism_execute_order(
    const uint8_t* wire_buffer,
    size_t len,
    uint64_t order_id,
    int64_t price_ticks,
    int64_t qty_lots,
    uint64_t now_ns,
    uint64_t* out_ack_order_id,
    int64_t* out_executed_notional,
    uint64_t* out_ack_timestamp_ns,
    uint32_t* out_error_code
) {
    auto res = tango::determinism::DeterministicExecutionCore::execute_inbound_order(
        wire_buffer, len, order_id, price_ticks, qty_lots, now_ns
    );
    if (!res.has_value()) {
        if (out_error_code) *out_error_code = static_cast<uint32_t>(res.error());
        return 0;
    }
    const auto& outcome = *res;
    if (out_ack_order_id) *out_ack_order_id = outcome.client_order_id;
    if (out_executed_notional) *out_executed_notional = outcome.executed_notional_ticks;
    if (out_ack_timestamp_ns) *out_ack_timestamp_ns = outcome.ack_timestamp_ns;
    if (out_error_code) *out_error_code = 0;
    return 1;
}

HFT_EXPORT int fast_determinism_verify_compile_time_tables(
    uint32_t* out_crc32_entry1,
    int64_t* out_power_10_exp8,
    char* out_hex_char_10,
    uint64_t* out_hash_btc_usdt
) {
    if (out_crc32_entry1) *out_crc32_entry1 = tango::determinism::tables::CRC32_TABLE[1];
    if (out_power_10_exp8) *out_power_10_exp8 = tango::determinism::tables::POWERS_OF_10[8];
    if (out_hex_char_10) *out_hex_char_10 = tango::determinism::tables::HEX_ENCODE[10];
    if (out_hash_btc_usdt) *out_hash_btc_usdt = tango::determinism::tables::HASH_BTC_USDT;
    return 1;
}

HFT_EXPORT int fast_determinism_safe_double_to_ticks(
    double val,
    double scale,
    int64_t* out_ticks,
    uint32_t* out_error_code
) {
    auto res = tango::determinism::SafeFloatingPointConverter::double_to_ticks(val, scale);
    if (!res.has_value()) {
        if (out_error_code) *out_error_code = static_cast<uint32_t>(res.error());
        if (out_ticks) *out_ticks = 0;
        return 0;
    }
    if (out_error_code) *out_error_code = 0;
    if (out_ticks) *out_ticks = *res;
    return 1;
}

HFT_EXPORT int fast_determinism_read_unaligned_endian(
    const uint8_t* buf,
    int is_big_endian,
    uint64_t* out_val64,
    uint32_t* out_val32
) {
    if (!buf) return 0;
    if (is_big_endian) {
        if (out_val64) *out_val64 = tango::determinism::ZeroCopyWireParser::read_unaligned_be<uint64_t>(buf);
        if (out_val32) *out_val32 = tango::determinism::ZeroCopyWireParser::read_unaligned_be<uint32_t>(buf + sizeof(uint64_t));
    } else {
        if (out_val64) *out_val64 = tango::determinism::ZeroCopyWireParser::read_unaligned_le<uint64_t>(buf);
        if (out_val32) *out_val32 = tango::determinism::ZeroCopyWireParser::read_unaligned_le<uint32_t>(buf + sizeof(uint64_t));
    }
    return 1;
}

// ==============================================================================
// PACKAGE 29: PYTHON 3.13 HYBRID BOUNDARY, GIL & MEMORY FORENSICS
// ==============================================================================

HFT_EXPORT void* fast_hybrid_shm_ring_create() {
    return new (std::nothrow) tango::hybrid::ShmEventFdRingBuffer();
}

HFT_EXPORT void fast_hybrid_shm_ring_free(void* handle) {
    if (handle) {
        delete static_cast<tango::hybrid::ShmEventFdRingBuffer*>(handle);
    }
}

HFT_EXPORT int fast_hybrid_shm_ring_get_eventfd(void* handle) {
    if (!handle) return -1;
    return static_cast<tango::hybrid::ShmEventFdRingBuffer*>(handle)->get_event_fd();
}

HFT_EXPORT int fast_hybrid_shm_ring_push(
    void* handle,
    uint64_t seq,
    uint64_t ts_ns,
    uint32_t strat_id,
    int32_t action,
    double price,
    double qty,
    const char* symbol
) {
    if (!handle) return 0;
    auto* ring = static_cast<tango::hybrid::ShmEventFdRingBuffer*>(handle);
    tango::hybrid::ShmSignalPayload p{};
    p.sequence_num = seq;
    p.timestamp_ns = ts_ns;
    p.strategy_id = strat_id;
    p.signal_action = action;
    p.limit_price = price;
    p.quantity = qty;
    if (symbol) {
        std::strncpy(p.symbol, symbol, sizeof(p.symbol) - 1);
    }
    return ring->push_signal(p) ? 1 : 0;
}

HFT_EXPORT int fast_hybrid_shm_ring_pop(
    void* handle,
    uint64_t* out_seq,
    uint64_t* out_ts_ns,
    uint32_t* out_strat_id,
    int32_t* out_action,
    double* out_price,
    double* out_qty,
    char* out_symbol,
    size_t sym_len
) {
    if (!handle) return 0;
    auto* ring = static_cast<tango::hybrid::ShmEventFdRingBuffer*>(handle);
    tango::hybrid::ShmSignalPayload p{};
    if (!ring->pop_signal(&p)) return 0;

    if (out_seq) *out_seq = p.sequence_num;
    if (out_ts_ns) *out_ts_ns = p.timestamp_ns;
    if (out_strat_id) *out_strat_id = p.strategy_id;
    if (out_action) *out_action = p.signal_action;
    if (out_price) *out_price = p.limit_price;
    if (out_qty) *out_qty = p.quantity;
    if (out_symbol && sym_len > 0) {
        std::strncpy(out_symbol, p.symbol, sym_len - 1);
        out_symbol[sym_len - 1] = '\0';
    }
    return 1;
}

HFT_EXPORT uint64_t fast_hybrid_shm_ring_available(void* handle) {
    if (!handle) return 0;
    return static_cast<tango::hybrid::ShmEventFdRingBuffer*>(handle)->available();
}

HFT_EXPORT void* fast_hybrid_quarantine_create() {
    return new (std::nothrow) tango::hybrid::StrategyQuarantineIsolator();
}

HFT_EXPORT void fast_hybrid_quarantine_free(void* handle) {
    if (handle) {
        delete static_cast<tango::hybrid::StrategyQuarantineIsolator*>(handle);
    }
}

HFT_EXPORT int fast_hybrid_quarantine_register_order(
    void* handle,
    uint32_t strategy_id,
    uint64_t order_id,
    double price,
    double qty
) {
    if (!handle) return 0;
    auto* q = static_cast<tango::hybrid::StrategyQuarantineIsolator*>(handle);
    return q->register_order(strategy_id, order_id, price, qty) ? 1 : 0;
}

HFT_EXPORT uint64_t fast_hybrid_quarantine_handle_fault(
    void* handle,
    uint32_t strategy_id,
    const char* reason
) {
    if (!handle) return 0;
    auto* q = static_cast<tango::hybrid::StrategyQuarantineIsolator*>(handle);
    return q->handle_strategy_fault(strategy_id, reason);
}

HFT_EXPORT int fast_hybrid_quarantine_is_active(void* handle, uint32_t strategy_id) {
    if (!handle) return 0;
    auto* q = static_cast<tango::hybrid::StrategyQuarantineIsolator*>(handle);
    return q->is_strategy_active(strategy_id) ? 1 : 0;
}

HFT_EXPORT uint32_t fast_hybrid_quarantine_get_fault_count(void* handle, uint32_t strategy_id) {
    if (!handle) return 0;
    auto* q = static_cast<tango::hybrid::StrategyQuarantineIsolator*>(handle);
    return q->get_fault_count(strategy_id);
}

HFT_EXPORT uint64_t fast_hybrid_quarantine_get_canceled_count(void* handle, uint32_t strategy_id) {
    if (!handle) return 0;
    auto* q = static_cast<tango::hybrid::StrategyQuarantineIsolator*>(handle);
    return q->get_canceled_on_fault(strategy_id);
}

HFT_EXPORT int fast_hybrid_quarantine_reset(void* handle, uint32_t strategy_id) {
    if (!handle) return 0;
    auto* q = static_cast<tango::hybrid::StrategyQuarantineIsolator*>(handle);
    return q->reset_quarantine(strategy_id) ? 1 : 0;
}

HFT_EXPORT int fast_hybrid_memory_forensics(
    int* out_mimalloc,
    int* out_jemalloc,
    uint64_t* out_rss_bytes,
    uint64_t* out_vms_bytes,
    double* out_fragmentation_ratio,
    char* out_allocator_name,
    size_t name_len
) {
    auto rep = tango::hybrid::MemoryForensicsAuditor::audit_current_process();
    if (out_mimalloc) *out_mimalloc = rep.is_mimalloc_active ? 1 : 0;
    if (out_jemalloc) *out_jemalloc = rep.is_jemalloc_active ? 1 : 0;
    if (out_rss_bytes) *out_rss_bytes = rep.rss_bytes;
    if (out_vms_bytes) *out_vms_bytes = rep.vms_bytes;
    if (out_fragmentation_ratio) *out_fragmentation_ratio = rep.fragmentation_ratio;
    if (out_allocator_name && name_len > 0) {
        std::strncpy(out_allocator_name, rep.active_allocator_name, name_len - 1);
        out_allocator_name[name_len - 1] = '\0';
    }
    return 1;
}

// ==============================================================================
// PACKAGE 30: MULTI-VENUE CLEARING, SETTLEMENT & COLLATERAL ATOMICITY
// ==============================================================================

HFT_EXPORT int fast_collateral_legging_guard_eval(
    uint64_t intent_id,
    uint32_t strategy_id,
    int32_t leg_a_side,
    double target_qty,
    double leg_a_filled_qty,
    double leg_a_fill_price,
    uint64_t leg_a_fill_ts_ns,
    int leg_b_rejected,
    double leg_b_filled_qty,
    double scratch_market_price,
    uint64_t now_ns,
    int* out_scratch_triggered,
    double* out_scratched_qty,
    double* out_scratch_price,
    uint64_t* out_scratch_latency_us
) {
    tango::collateral::CrossVenueLeggingGuard guard;
    auto intent = guard.create_intent(intent_id, strategy_id, 1, 2, leg_a_side, target_qty);
    guard.record_leg_a_fill(intent, leg_a_filled_qty, leg_a_fill_price, leg_a_fill_ts_ns);

    bool scratched = guard.evaluate_and_trigger_scratch(
        intent, leg_b_rejected != 0, leg_b_filled_qty, scratch_market_price, now_ns
    );

    if (out_scratch_triggered) *out_scratch_triggered = scratched ? 1 : 0;
    if (out_scratched_qty) *out_scratched_qty = intent.scratched_qty;
    if (out_scratch_price) *out_scratch_price = intent.scratch_fill_price;
    if (out_scratch_latency_us) *out_scratch_latency_us = intent.scratch_duration_us;
    return scratched ? 1 : 0;
}

HFT_EXPORT int fast_collateral_evaluate_margin(
    int32_t position_side,
    double entry_price,
    double position_qty,
    double mark_price,
    double wallet_balance,
    double mmr,
    double* out_est_liq_price,
    double* out_distance_pct,
    double* out_margin_ratio,
    int* out_safety_breached,
    double* out_derisk_qty,
    int32_t* out_reduce_action
) {
    tango::collateral::DynamicLiquidationBuffer buf;
    auto assess = buf.evaluate_position_safety(
        position_side, entry_price, position_qty, mark_price, wallet_balance, mmr
    );

    if (out_est_liq_price) *out_est_liq_price = assess.estimated_liq_price;
    if (out_distance_pct) *out_distance_pct = assess.distance_to_liq_pct;
    if (out_margin_ratio) *out_margin_ratio = assess.margin_ratio;
    if (out_safety_breached) *out_safety_breached = assess.safety_floor_breached ? 1 : 0;
    if (out_derisk_qty) *out_derisk_qty = assess.required_derisk_qty;
    if (out_reduce_action) *out_reduce_action = assess.reduce_only_action;
    return assess.safety_floor_breached ? 1 : 0;
}

HFT_EXPORT void* fast_collateral_carry_engine_create() {
    return new (std::nothrow) tango::collateral::FundingAndBorrowCarryEngine();
}

HFT_EXPORT void fast_collateral_carry_engine_free(void* handle) {
    if (handle) {
        delete static_cast<tango::collateral::FundingAndBorrowCarryEngine*>(handle);
    }
}

HFT_EXPORT void fast_collateral_carry_engine_accrue_funding(
    void* handle,
    double qty,
    double mark_price,
    double funding_rate
) {
    if (handle) {
        static_cast<tango::collateral::FundingAndBorrowCarryEngine*>(handle)->accrue_funding_payment(qty, mark_price, funding_rate);
    }
}

HFT_EXPORT void fast_collateral_carry_engine_accrue_borrow(
    void* handle,
    double borrowed_usd,
    double hourly_rate,
    double elapsed_hours
) {
    if (handle) {
        static_cast<tango::collateral::FundingAndBorrowCarryEngine*>(handle)->accrue_borrow_interest(borrowed_usd, hourly_rate, elapsed_hours);
    }
}

HFT_EXPORT void fast_collateral_carry_engine_record_fees(void* handle, double fee_usd) {
    if (handle) {
        static_cast<tango::collateral::FundingAndBorrowCarryEngine*>(handle)->record_trading_fees(fee_usd);
    }
}

HFT_EXPORT void fast_collateral_carry_engine_get_pnl(
    void* handle,
    double gross_pnl,
    double* out_fees,
    double* out_funding,
    double* out_borrow,
    double* out_total_carry,
    double* out_net_pnl
) {
    if (!handle) return;
    auto rep = static_cast<tango::collateral::FundingAndBorrowCarryEngine*>(handle)->compute_net_economic_pnl(gross_pnl);
    if (out_fees) *out_fees = rep.cumulative_fees;
    if (out_funding) *out_funding = rep.cumulative_funding_paid;
    if (out_borrow) *out_borrow = rep.cumulative_borrow_interest;
    if (out_total_carry) *out_total_carry = rep.total_carry_costs;
    if (out_net_pnl) *out_net_pnl = rep.net_economic_pnl;
}

HFT_EXPORT void* fast_collateral_wallet_guard_create(double initial_capital) {
    return new (std::nothrow) tango::collateral::WalletTransferGuard(initial_capital);
}

HFT_EXPORT void fast_collateral_wallet_guard_free(void* handle) {
    if (handle) {
        delete static_cast<tango::collateral::WalletTransferGuard*>(handle);
    }
}

HFT_EXPORT void fast_collateral_wallet_guard_transfer(void* handle, double amount, int is_deposit) {
    if (handle) {
        static_cast<tango::collateral::WalletTransferGuard*>(handle)->process_capital_transfer(amount, is_deposit != 0);
    }
}

HFT_EXPORT void fast_collateral_wallet_guard_record_pnl(void* handle, double realized_delta, double unrealized_delta) {
    if (handle) {
        static_cast<tango::collateral::WalletTransferGuard*>(handle)->record_trading_pnl_delta(realized_delta, unrealized_delta);
    }
}

HFT_EXPORT void fast_collateral_wallet_guard_get_audit(
    void* handle,
    double* out_balance,
    double* out_deposits,
    double* out_withdrawals,
    double* out_adj_peak,
    double* out_pure_pnl,
    double* out_drawdown_pct
) {
    if (!handle) return;
    auto rep = static_cast<tango::collateral::WalletTransferGuard*>(handle)->evaluate_drawdown();
    if (out_balance) *out_balance = rep.current_wallet_balance;
    if (out_deposits) *out_deposits = rep.cumulative_deposits;
    if (out_withdrawals) *out_withdrawals = rep.cumulative_withdrawals;
    if (out_adj_peak) *out_adj_peak = rep.adjusted_peak_equity;
    if (out_pure_pnl) *out_pure_pnl = rep.pure_trading_pnl;
    if (out_drawdown_pct) *out_drawdown_pct = rep.true_trading_drawdown_pct;
}

// ============================================================================
// PACKAGE 31: QUANTITATIVE SIGNAL INTEGRITY & ADVERSARIAL ROBUSTNESS
// ============================================================================

HFT_EXPORT void* fast_signal_pipeline_create(uint64_t window_ns) {
    return new (std::nothrow) tango::signals::SignalTimestampPipeline(window_ns);
}

HFT_EXPORT void fast_signal_pipeline_free(void* handle) {
    if (handle) {
        delete static_cast<tango::signals::SignalTimestampPipeline*>(handle);
    }
}

HFT_EXPORT int fast_signal_pipeline_ingest(
    void* handle,
    uint64_t exchange_ts_ns,
    uint64_t recv_tsc_ns,
    double price,
    double qty,
    int32_t side
) {
    if (!handle) return -1;
    static_cast<tango::signals::SignalTimestampPipeline*>(handle)->ingest_event(
        exchange_ts_ns, recv_tsc_ns, price, qty, side
    );
    return 0;
}

HFT_EXPORT int fast_signal_pipeline_audit_event(
    void* handle,
    uint64_t event_exchange_ts_ns,
    uint64_t event_recv_tsc_ns,
    uint64_t query_local_recv_ns,
    int* out_status
) {
    if (!handle) return -1;
    auto status = static_cast<tango::signals::SignalTimestampPipeline*>(handle)->audit_event_visibility(
        event_exchange_ts_ns, event_recv_tsc_ns, query_local_recv_ns
    );
    if (out_status) {
        *out_status = static_cast<int>(status);
    }
    return 0;
}

HFT_EXPORT int fast_signal_pipeline_compute(
    void* handle,
    uint64_t query_local_recv_ns,
    double* out_vwap,
    double* out_cvd,
    double* out_total_volume,
    size_t* out_sample_count
) {
    if (!handle) return -1;
    static_cast<tango::signals::SignalTimestampPipeline*>(handle)->compute_rolling_indicators(
        query_local_recv_ns, out_vwap, out_cvd, out_total_volume, out_sample_count
    );
    return 0;
}

HFT_EXPORT void* fast_regime_engine_create(double initial_tick_size, double initial_step_size, double ewma_alpha) {
    return new (std::nothrow) tango::signals::RegimeAdaptiveMicrostructureEngine(initial_tick_size, initial_step_size, ewma_alpha);
}

HFT_EXPORT void fast_regime_engine_free(void* handle) {
    if (handle) {
        delete static_cast<tango::signals::RegimeAdaptiveMicrostructureEngine*>(handle);
    }
}

HFT_EXPORT int fast_regime_engine_update_tick_size(void* handle, double new_tick_size, double new_step_size) {
    if (!handle) return -1;
    static_cast<tango::signals::RegimeAdaptiveMicrostructureEngine*>(handle)->on_tick_size_regime_change(new_tick_size, new_step_size);
    return 0;
}

HFT_EXPORT int fast_regime_engine_record_trade(void* handle, double fill_qty) {
    if (!handle) return -1;
    static_cast<tango::signals::RegimeAdaptiveMicrostructureEngine*>(handle)->record_trade_fill(fill_qty);
    return 0;
}

HFT_EXPORT int fast_regime_engine_evaluate(
    void* handle,
    double best_bid,
    double best_ask,
    double bid_qty,
    double ask_qty,
    double* out_spread_bps,
    double* out_rel_tick_bps,
    double* out_depth_ratio,
    double* out_eff_spread_cost,
    uint32_t* out_version
) {
    if (!handle) return -1;
    auto m = static_cast<tango::signals::RegimeAdaptiveMicrostructureEngine*>(handle)->evaluate(best_bid, best_ask, bid_qty, ask_qty);
    if (out_spread_bps) *out_spread_bps = m.spread_bps;
    if (out_rel_tick_bps) *out_rel_tick_bps = m.relative_tick_bps;
    if (out_depth_ratio) *out_depth_ratio = m.normalized_depth_ratio;
    if (out_eff_spread_cost) *out_eff_spread_cost = m.effective_spread_cost;
    if (out_version) *out_version = m.regime_version;
    return 0;
}

HFT_EXPORT void* fast_adversarial_filter_create(double outlier_band_bps, uint64_t wash_window_ns) {
    return new (std::nothrow) tango::signals::AdversarialTradeTapeFilter(outlier_band_bps, wash_window_ns);
}

HFT_EXPORT void fast_adversarial_filter_free(void* handle) {
    if (handle) {
        delete static_cast<tango::signals::AdversarialTradeTapeFilter*>(handle);
    }
}

HFT_EXPORT int fast_adversarial_filter_update_bbo(void* handle, double best_bid, double best_ask) {
    if (!handle) return -1;
    static_cast<tango::signals::AdversarialTradeTapeFilter*>(handle)->update_bbo(best_bid, best_ask);
    return 0;
}

HFT_EXPORT int fast_adversarial_filter_ingest_trade(
    void* handle,
    uint64_t trade_id,
    double price,
    double qty,
    int32_t side,
    uint64_t ts_ns,
    int* out_result
) {
    if (!handle) return -1;
    auto res = static_cast<tango::signals::AdversarialTradeTapeFilter*>(handle)->filter_and_ingest_trade(
        trade_id, price, qty, side, ts_ns
    );
    if (out_result) {
        *out_result = static_cast<int>(res);
    }
    return 0;
}

HFT_EXPORT int fast_adversarial_filter_eval_cancel(
    void* handle,
    uint64_t insert_ts_ns,
    uint64_t cancel_ts_ns,
    double fill_qty,
    int* out_result
) {
    if (!handle) return -1;
    auto res = static_cast<tango::signals::AdversarialTradeTapeFilter*>(handle)->evaluate_cancel_intent(
        insert_ts_ns, cancel_ts_ns, fill_qty
    );
    if (out_result) {
        *out_result = static_cast<int>(res);
    }
    return 0;
}

HFT_EXPORT int fast_adversarial_filter_get_metrics(
    void* handle,
    double* out_clean_vol_bps,
    size_t* out_clean_trades,
    size_t* out_filtered_outliers,
    size_t* out_filtered_washes,
    size_t* out_filtered_spoofs
) {
    if (!handle) return -1;
    auto* f = static_cast<tango::signals::AdversarialTradeTapeFilter*>(handle);
    if (out_clean_vol_bps) *out_clean_vol_bps = f->get_clean_volatility_bps();
    if (out_clean_trades) *out_clean_trades = f->get_clean_trades();
    if (out_filtered_outliers) *out_filtered_outliers = f->get_filtered_outliers();
    if (out_filtered_washes) *out_filtered_washes = f->get_filtered_washes();
    if (out_filtered_spoofs) *out_filtered_spoofs = f->get_filtered_spoofs();
    return 0;
}

HFT_EXPORT int fast_perturbation_audit(
    double entry_z_score,
    double hold_timeout_sec,
    double obi_threshold,
    double perturbation_range,
    double baseline_sharpe,
    double* out_min_sharpe,
    double* out_max_sharpe,
    double* out_mean_sharpe,
    double* out_degradation_pct,
    int* out_is_robust,
    size_t* out_scenarios_tested
) {
    tango::signals::StrategyParams p{entry_z_score, hold_timeout_sec, obi_threshold};
    auto res = tango::signals::ParameterPerturbationAuditor::audit_plateau_robustness(
        p, perturbation_range, baseline_sharpe
    );
    if (out_min_sharpe) *out_min_sharpe = res.min_perturbed_sharpe;
    if (out_max_sharpe) *out_max_sharpe = res.max_perturbed_sharpe;
    if (out_mean_sharpe) *out_mean_sharpe = res.mean_perturbed_sharpe;
    if (out_degradation_pct) *out_degradation_pct = res.max_degradation_pct;
    if (out_is_robust) *out_is_robust = res.is_robust_plateau;
    if (out_scenarios_tested) *out_scenarios_tested = res.total_scenarios_tested;
    return 0;
}

// ============================================================================
// PACKAGE 33: KERNEL-BYPASS NETWORKING, NIC FIRMWARE & WIRE-LEVEL PHYSICS
// ============================================================================

HFT_EXPORT void* fast_dma_pool_create() {
    return new (std::nothrow) tango::wire::DmaBufferPool();
}

HFT_EXPORT void fast_dma_pool_free(void* handle) {
    if (handle) {
        delete static_cast<tango::wire::DmaBufferPool*>(handle);
    }
}

HFT_EXPORT int fast_dma_pool_verify_alignment(void* handle, size_t* out_misaligned_idx) {
    if (!handle) return -1;
    bool ok = static_cast<tango::wire::DmaBufferPool*>(handle)->verify_alignment(out_misaligned_idx);
    return ok ? 1 : 0;
}

HFT_EXPORT int fast_dma_pool_ingest_rx(
    void* handle,
    const uint8_t* wire_data,
    size_t len,
    uint64_t hw_ts_ns,
    uint32_t* out_buf_id
) {
    if (!handle) return -1;
    bool ok = static_cast<tango::wire::DmaBufferPool*>(handle)->ingest_rx_packet(wire_data, len, hw_ts_ns, out_buf_id);
    return ok ? 0 : -1;
}

HFT_EXPORT int fast_ethtool_audit(
    const char* ethtool_text,
    int* out_lro_disabled,
    int* out_gro_disabled,
    int* out_rx_csum,
    int* out_tx_csum,
    int* out_tso_disabled,
    int* out_gso_disabled,
    int* out_is_compliant,
    double* out_jitter_us
) {
    if (!ethtool_text) return -1;
    auto rep = tango::wire::NicOffloadAuditor::audit_ethtool_features(ethtool_text);
    if (out_lro_disabled) *out_lro_disabled = rep.lro_disabled;
    if (out_gro_disabled) *out_gro_disabled = rep.gro_disabled;
    if (out_rx_csum) *out_rx_csum = rep.rx_checksum_offload;
    if (out_tx_csum) *out_tx_csum = rep.tx_checksum_offload;
    if (out_tso_disabled) *out_tso_disabled = rep.tso_disabled;
    if (out_gso_disabled) *out_gso_disabled = rep.gso_disabled;
    if (out_is_compliant) *out_is_compliant = rep.is_hft_compliant;
    if (out_jitter_us) *out_jitter_us = rep.estimated_packet_coalesce_jitter_us;
    return 0;
}

HFT_EXPORT int fast_optical_budget_calculate(
    double fiber_meters,
    int is_cut_through,
    uint32_t switch_hops,
    uint32_t transceiver_pairs,
    double* out_fiber_delay_ns,
    double* out_switch_delay_ns,
    double* out_phy_delay_ns,
    double* out_total_wire_ns,
    double* out_total_wire_us,
    double* out_sf_penalty_ns
) {
    auto b = tango::wire::OpticalWirePhysicsModel::calculate_budget(
        fiber_meters, is_cut_through != 0, switch_hops, transceiver_pairs
    );
    if (out_fiber_delay_ns) *out_fiber_delay_ns = b.fiber_delay_ns;
    if (out_switch_delay_ns) *out_switch_delay_ns = b.switch_forwarding_delay_ns;
    if (out_phy_delay_ns) *out_phy_delay_ns = b.transceiver_phy_delay_ns;
    if (out_total_wire_ns) *out_total_wire_ns = b.total_one_way_wire_ns;
    if (out_total_wire_us) *out_total_wire_us = b.total_one_way_wire_us;
    if (out_sf_penalty_ns) *out_sf_penalty_ns = b.store_and_forward_penalty_ns;
    return 0;
}

HFT_EXPORT int fast_pcie_aspm_audit(
    const char* lspci_text,
    int* out_aspm_disabled,
    int* out_l0s_active,
    int* out_l1_active,
    int* out_l1_substates_active,
    double* out_wakeup_penalty_us,
    int* out_is_compliant
) {
    if (!lspci_text) return -1;
    auto rep = tango::wire::PcieAspmAuditor::audit_lspci_aspm(lspci_text);
    if (out_aspm_disabled) *out_aspm_disabled = rep.aspm_disabled;
    if (out_l0s_active) *out_l0s_active = rep.l0s_active;
    if (out_l1_active) *out_l1_active = rep.l1_active;
    if (out_l1_substates_active) *out_l1_substates_active = rep.l1_substates_active;
    if (out_wakeup_penalty_us) *out_wakeup_penalty_us = rep.max_link_wakeup_penalty_us;
    if (out_is_compliant) *out_is_compliant = rep.is_hft_compliant;
    return 0;
}

// Package 34: Bare-Metal Firmware, BIOS & Silicon Determinism
HFT_EXPORT int fast_smi_audit(
    const char* hwlat_log,
    uint64_t msr_smi_delta,
    double duration_hours,
    double latency_threshold_us,
    int* out_is_compliant,
    uint64_t* out_total_smi,
    uint64_t* out_spikes_detected,
    double* out_max_latency_us,
    int* out_usb_legacy_disabled,
    int* out_thermal_smi_disabled,
    int* out_c_states_disabled,
    char* out_diagnostic,
    size_t max_diag_len
) {
    if (!hwlat_log) return -1;
    auto rep = tango::baremetal::SmiDetector::audit_hwlat_and_msr(
        hwlat_log, msr_smi_delta, duration_hours, latency_threshold_us
    );
    if (out_is_compliant) *out_is_compliant = rep.is_hft_compliant;
    if (out_total_smi) *out_total_smi = rep.total_smi_count;
    if (out_spikes_detected) *out_spikes_detected = rep.latency_spikes_detected;
    if (out_max_latency_us) *out_max_latency_us = rep.max_detected_latency_us;
    if (out_usb_legacy_disabled) *out_usb_legacy_disabled = rep.usb_legacy_disabled;
    if (out_thermal_smi_disabled) *out_thermal_smi_disabled = rep.thermal_smi_disabled;
    if (out_c_states_disabled) *out_c_states_disabled = rep.c_states_disabled;
    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, rep.diagnostic_summary, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

HFT_EXPORT int fast_dram_interleaving_audit(
    const char* dmidecode_output,
    uint32_t expected_channels,
    int* out_is_compliant,
    uint32_t* out_channels_populated,
    uint32_t* out_dimms_installed,
    int* out_cap_uniform,
    int* out_speed_uniform,
    int* out_rank_uniform,
    uint32_t* out_configured_speed,
    double* out_peak_bw_gb_s,
    double* out_asymmetric_penalty_ns,
    char* out_diagnostic,
    size_t max_diag_len
) {
    if (!dmidecode_output) return -1;
    auto rep = tango::baremetal::DramInterleavingAuditor::audit_dmidecode_memory(
        dmidecode_output, expected_channels
    );
    if (out_is_compliant) *out_is_compliant = rep.is_hft_compliant;
    if (out_channels_populated) *out_channels_populated = rep.channels_populated;
    if (out_dimms_installed) *out_dimms_installed = rep.total_dimms_installed;
    if (out_cap_uniform) *out_cap_uniform = rep.dimm_capacity_uniform;
    if (out_speed_uniform) *out_speed_uniform = rep.dimm_speed_uniform;
    if (out_rank_uniform) *out_rank_uniform = rep.dimm_rank_uniform;
    if (out_configured_speed) *out_configured_speed = rep.configured_speed_mts;
    if (out_peak_bw_gb_s) *out_peak_bw_gb_s = rep.peak_theoretical_bandwidth_gb_s;
    if (out_asymmetric_penalty_ns) *out_asymmetric_penalty_ns = rep.estimated_asymmetric_penalty_ns;
    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, rep.diagnostic_summary, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

HFT_EXPORT int fast_cpu_barriers_benchmark(
    size_t iterations,
    double* out_rdtsc_cycles,
    double* out_pause_cycles,
    double* out_lfence_cycles,
    double* out_mfence_cycles,
    double* out_spin_watts_no_pause,
    double* out_spin_watts_with_pause,
    int* out_is_compliant,
    char* out_diagnostic,
    size_t max_diag_len
) {
    auto res = tango::baremetal::CpuMicrocodeBarrierBenchmark::run_benchmark(iterations);
    if (out_rdtsc_cycles) *out_rdtsc_cycles = res.rdtsc_overhead_cycles;
    if (out_pause_cycles) *out_pause_cycles = res.pause_instruction_cycles;
    if (out_lfence_cycles) *out_lfence_cycles = res.lfence_instruction_cycles;
    if (out_mfence_cycles) *out_mfence_cycles = res.mfence_instruction_cycles;
    if (out_spin_watts_no_pause) *out_spin_watts_no_pause = res.spin_without_pause_watts_est;
    if (out_spin_watts_with_pause) *out_spin_watts_with_pause = res.spin_with_pause_watts_est;
    if (out_is_compliant) *out_is_compliant = res.is_hft_compliant;
    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, res.diagnostic_summary, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

HFT_EXPORT void* fast_watchdog_create(uint32_t timeout_sec, double cod_latency_ms) {
    return new tango::baremetal::HardwareWatchdogController(timeout_sec, cod_latency_ms);
}

HFT_EXPORT void fast_watchdog_free(void* handle) {
    delete static_cast<tango::baremetal::HardwareWatchdogController*>(handle);
}

HFT_EXPORT void fast_watchdog_arm(void* handle) {
    if (!handle) return;
    static_cast<tango::baremetal::HardwareWatchdogController*>(handle)->arm();
}

HFT_EXPORT void fast_watchdog_disarm(void* handle) {
    if (!handle) return;
    static_cast<tango::baremetal::HardwareWatchdogController*>(handle)->disarm();
}

HFT_EXPORT int fast_watchdog_ping(void* handle) {
    if (!handle) return 0;
    return static_cast<tango::baremetal::HardwareWatchdogController*>(handle)->keepalive_ping() ? 1 : 0;
}

HFT_EXPORT void fast_watchdog_advance(void* handle, uint32_t elapsed_sec) {
    if (!handle) return;
    static_cast<tango::baremetal::HardwareWatchdogController*>(handle)->advance_time_seconds(elapsed_sec);
}

HFT_EXPORT void fast_watchdog_freeze(void* handle) {
    if (!handle) return;
    static_cast<tango::baremetal::HardwareWatchdogController*>(handle)->inject_engine_freeze();
}

HFT_EXPORT int fast_watchdog_get_status(
    void* handle,
    int* out_is_armed,
    uint32_t* out_timeout_sec,
    uint32_t* out_remaining_sec,
    int* out_bmc_alert_enabled,
    int* out_dead_man_swept,
    double* out_cod_latency_ms,
    char* out_last_status,
    size_t max_status_len,
    char* out_diagnostic,
    size_t max_diag_len
) {
    if (!handle) return -1;
    auto rep = static_cast<tango::baremetal::HardwareWatchdogController*>(handle)->get_status_report();
    if (out_is_armed) *out_is_armed = rep.is_armed;
    if (out_timeout_sec) *out_timeout_sec = rep.configured_timeout_sec;
    if (out_remaining_sec) *out_remaining_sec = rep.seconds_until_trigger;
    if (out_bmc_alert_enabled) *out_bmc_alert_enabled = rep.bmc_ipmi_alert_enabled;
    if (out_dead_man_swept) *out_dead_man_swept = rep.dead_man_switch_swept;
    if (out_cod_latency_ms) *out_cod_latency_ms = rep.exchange_cod_latency_ms;
    if (out_last_status && max_status_len > 0) {
        std::strncpy(out_last_status, rep.last_heartbeat_status, max_status_len - 1);
        out_last_status[max_status_len - 1] = '\0';
    }
    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, rep.diagnostic_summary, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

// Package 35: Supply-Chain Provenance, Build Reproducibility & Cryptographic Attestation
HFT_EXPORT int fast_audit_reproducible_build(
    const char* build1_sha256,
    const char* build2_sha256,
    uint64_t source_date_epoch,
    const char* compiler_flags,
    int* out_is_reproducible,
    int* out_digests_match,
    int* out_epoch_set,
    int* out_pfx_map,
    int* out_rnd_seed,
    int* out_date_time,
    char* out_diagnostic,
    size_t max_diag_len
) {
    if (!build1_sha256 || !build2_sha256 || !compiler_flags) return -1;
    auto rep = tango::security::ReproducibleBuildAuditor::audit_reproducibility(
        build1_sha256, build2_sha256, source_date_epoch, compiler_flags
    );
    if (out_is_reproducible) *out_is_reproducible = rep.is_reproducible;
    if (out_digests_match) *out_digests_match = rep.digests_match;
    if (out_epoch_set) *out_epoch_set = rep.source_date_epoch_set;
    if (out_pfx_map) *out_pfx_map = rep.file_prefix_map_active;
    if (out_rnd_seed) *out_rnd_seed = rep.random_seed_fixed;
    if (out_date_time) *out_date_time = rep.date_time_macro_forbidden;
    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, rep.diagnostic_summary, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

HFT_EXPORT int fast_audit_sbom(
    const char* manifest_json,
    int* out_is_compliant,
    uint32_t* out_total_audited,
    uint32_t* out_pinned,
    uint32_t* out_unpinned,
    uint32_t* out_tampered,
    char* out_diagnostic,
    size_t max_diag_len
) {
    if (!manifest_json) return -1;
    auto rep = tango::security::SbomDependencyAuditor::audit_sbom_manifest(manifest_json);
    if (out_is_compliant) *out_is_compliant = rep.is_hft_compliant;
    if (out_total_audited) *out_total_audited = rep.total_components_audited;
    if (out_pinned) *out_pinned = rep.total_pinned_components;
    if (out_unpinned) *out_unpinned = rep.unpinned_components;
    if (out_tampered) *out_tampered = rep.tampered_components;
    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, rep.diagnostic_summary, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

HFT_EXPORT void* fast_secret_vault_create() {
    return new tango::security::MemorySafeSecretVault();
}

HFT_EXPORT void fast_secret_vault_free(void* handle) {
    delete static_cast<tango::security::MemorySafeSecretVault*>(handle);
}

HFT_EXPORT int fast_secret_vault_inject(
    void* handle,
    const char* secret_data,
    size_t secret_len,
    const char* env_var_to_scrub
) {
    if (!handle || !secret_data) return 0;
    std::string sec(secret_data, secret_len);
    std::string env_name = env_var_to_scrub ? env_var_to_scrub : "";
    return static_cast<tango::security::MemorySafeSecretVault*>(handle)->inject_and_seal_secret(sec, env_name) ? 1 : 0;
}

HFT_EXPORT size_t fast_secret_vault_read(void* handle, char* out_buf, size_t max_buf_len) {
    if (!handle || !out_buf || max_buf_len == 0) return 0;
    std::string secret;
    if (!static_cast<tango::security::MemorySafeSecretVault*>(handle)->read_sealed_secret(&secret)) {
        return 0;
    }
    size_t copy_len = std::min(secret.size(), max_buf_len);
    std::memcpy(out_buf, secret.data(), copy_len);
    return copy_len;
}

HFT_EXPORT int fast_secret_vault_get_status(
    void* handle,
    int* out_memfd,
    int* out_is_sealed,
    uint32_t* out_seals_mask,
    size_t* out_size_bytes,
    int* out_env_scrubbed,
    char* out_diagnostic,
    size_t max_diag_len
) {
    if (!handle) return -1;
    auto s = static_cast<tango::security::MemorySafeSecretVault*>(handle)->get_status();
    if (out_memfd) *out_memfd = s.memfd_descriptor;
    if (out_is_sealed) *out_is_sealed = s.is_sealed;
    if (out_seals_mask) *out_seals_mask = s.active_seals_mask;
    if (out_size_bytes) *out_size_bytes = s.secret_size_bytes;
    if (out_env_scrubbed) *out_env_scrubbed = s.environment_scrubbed;
    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, s.diagnostic_summary, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

HFT_EXPORT int fast_binary_integrity_verify(
    const char* binary_path,
    const char* signature_path,
    const char* pubkey_pem_path,
    int* out_is_verified,
    uint32_t* out_size_bytes,
    char* out_binary_sha256,
    size_t max_sha_len,
    char* out_sig_hex,
    size_t max_sig_len,
    char* out_diagnostic,
    size_t max_diag_len
) {
    if (!binary_path || !signature_path || !pubkey_pem_path) return -1;
    auto rep = tango::security::BinaryIntegrityAuditor::verify_ed25519_signature(
        binary_path, signature_path, pubkey_pem_path
    );
    if (out_is_verified) *out_is_verified = rep.is_verified;
    if (out_size_bytes) *out_size_bytes = rep.binary_size_bytes;
    if (out_binary_sha256 && max_sha_len > 0) {
        std::strncpy(out_binary_sha256, rep.binary_sha256, max_sha_len - 1);
        out_binary_sha256[max_sha_len - 1] = '\0';
    }
    if (out_sig_hex && max_sig_len > 0) {
        std::strncpy(out_sig_hex, rep.signature_hex, max_sig_len - 1);
        out_sig_hex[max_sig_len - 1] = '\0';
    }
    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, rep.diagnostic_summary, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

// Package 36: Market-Manipulation Surveillance & Exchange Compliance Guards
HFT_EXPORT void* fast_anti_spoofing_create() {
    return new tango::surveillance::AntiSpoofingSurveillance();
}

HFT_EXPORT void fast_anti_spoofing_free(void* handle) {
    delete static_cast<tango::surveillance::AntiSpoofingSurveillance*>(handle);
}

HFT_EXPORT void fast_anti_spoofing_record_placement(
    void* handle, uint64_t order_id, uint32_t strategy_id, int32_t side,
    double price, double quantity, double best_bid, double best_ask, double tick_size, uint64_t placed_ts_ns
) {
    if (!handle) return;
    static_cast<tango::surveillance::AntiSpoofingSurveillance*>(handle)->record_order_placement(
        order_id, strategy_id, side, price, quantity, best_bid, best_ask, tick_size, placed_ts_ns
    );
}

HFT_EXPORT void fast_anti_spoofing_record_fill(void* handle, uint64_t order_id, int32_t side, uint64_t fill_ts_ns) {
    if (!handle) return;
    static_cast<tango::surveillance::AntiSpoofingSurveillance*>(handle)->record_fill(order_id, side, fill_ts_ns);
}

HFT_EXPORT int fast_anti_spoofing_evaluate_cancel(
    void* handle, uint64_t order_id, uint64_t cancel_ts_ns,
    int* out_is_violation, double* out_latency_after_fill_ms, char* out_reason, size_t max_reason_len
) {
    if (!handle) return 1;
    tango::surveillance::SpoofingAlert alert{};
    bool ok = static_cast<tango::surveillance::AntiSpoofingSurveillance*>(handle)->evaluate_cancel(
        order_id, cancel_ts_ns, &alert
    );
    if (out_is_violation) *out_is_violation = ok ? 0 : 1;
    if (!ok) {
        if (out_latency_after_fill_ms) *out_latency_after_fill_ms = alert.cancel_latency_after_fill_ms;
        if (out_reason && max_reason_len > 0) {
            std::strncpy(out_reason, alert.alert_reason, max_reason_len - 1);
            out_reason[max_reason_len - 1] = '\0';
        }
    }
    return ok ? 1 : 0;
}

HFT_EXPORT int fast_anti_spoofing_get_report(
    void* handle, int* out_is_compliant, uint64_t* out_total_orders,
    uint64_t* out_non_bbo_placed, uint64_t* out_non_bbo_canceled, uint64_t* out_non_bbo_filled,
    double* out_otr, uint32_t* out_spoofing_count, char* out_diagnostic, size_t max_diag_len
) {
    if (!handle) return -1;
    auto rep = static_cast<tango::surveillance::AntiSpoofingSurveillance*>(handle)->get_report();
    if (out_is_compliant) *out_is_compliant = rep.is_compliant;
    if (out_total_orders) *out_total_orders = rep.total_orders_evaluated;
    if (out_non_bbo_placed) *out_non_bbo_placed = rep.non_bbo_orders_placed;
    if (out_non_bbo_canceled) *out_non_bbo_canceled = rep.non_bbo_orders_canceled;
    if (out_non_bbo_filled) *out_non_bbo_filled = rep.non_bbo_orders_filled;
    if (out_otr) *out_otr = rep.non_bbo_cancel_to_fill_ratio;
    if (out_spoofing_count) *out_spoofing_count = rep.spoofing_patterns_detected;
    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, rep.diagnostic_summary, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

HFT_EXPORT void* fast_quote_stuffing_create(double min_lifetime_ms) {
    return new tango::surveillance::QuoteStuffingBreaker(min_lifetime_ms);
}

HFT_EXPORT void fast_quote_stuffing_free(void* handle) {
    delete static_cast<tango::surveillance::QuoteStuffingBreaker*>(handle);
}

HFT_EXPORT void fast_quote_stuffing_register_quote(
    void* handle, uint64_t order_id, uint32_t strategy_id, int32_t side, double price, uint64_t insert_ts_ns
) {
    if (!handle) return;
    static_cast<tango::surveillance::QuoteStuffingBreaker*>(handle)->register_quote(
        order_id, strategy_id, side, price, insert_ts_ns
    );
}

HFT_EXPORT int fast_quote_stuffing_evaluate_cancel(
    void* handle, uint64_t order_id, uint64_t cancel_req_ts_ns, double current_mid,
    int is_emergency_kill_switch, int* out_permitted, char* out_reason, size_t max_reason_len
) {
    if (!handle) return 1;
    char reason[128];
    reason[0] = '\0';
    int res = static_cast<tango::surveillance::QuoteStuffingBreaker*>(handle)->evaluate_cancel(
        order_id, cancel_req_ts_ns, current_mid, is_emergency_kill_switch, reason, sizeof(reason)
    );
    if (out_permitted) *out_permitted = res;
    if (out_reason && max_reason_len > 0) {
        std::strncpy(out_reason, reason, max_reason_len - 1);
        out_reason[max_reason_len - 1] = '\0';
    }
    return res;
}

HFT_EXPORT int fast_quote_stuffing_get_report(
    void* handle, int* out_is_compliant, uint64_t* out_total_cancels,
    uint64_t* out_compliant, uint64_t* out_adverse_exempt, uint64_t* out_emergency_exempt,
    uint64_t* out_blocked, double* out_min_lifetime, char* out_diagnostic, size_t max_diag_len
) {
    if (!handle) return -1;
    auto rep = static_cast<tango::surveillance::QuoteStuffingBreaker*>(handle)->get_report();
    if (out_is_compliant) *out_is_compliant = rep.is_compliant;
    if (out_total_cancels) *out_total_cancels = rep.total_cancels_evaluated;
    if (out_compliant) *out_compliant = rep.compliant_cancels;
    if (out_adverse_exempt) *out_adverse_exempt = rep.adverse_exempt_cancels;
    if (out_emergency_exempt) *out_emergency_exempt = rep.emergency_exempt_cancels;
    if (out_blocked) *out_blocked = rep.violations_blocked;
    if (out_min_lifetime) *out_min_lifetime = rep.min_quote_lifetime_ms;
    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, rep.diagnostic_summary, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

HFT_EXPORT void* fast_stp_guard_create(uint32_t master_group_id, uint32_t mode) {
    auto m = static_cast<tango::surveillance::StpMode>(mode);
    return new tango::surveillance::SelfTradePreventionGuard(master_group_id, m);
}

HFT_EXPORT void fast_stp_guard_free(void* handle) {
    delete static_cast<tango::surveillance::SelfTradePreventionGuard*>(handle);
}

HFT_EXPORT void fast_stp_guard_register_resting(
    void* handle, uint64_t order_id, const char* sub_account, uint32_t stp_group_id, int32_t side, double price, double quantity
) {
    if (!handle) return;
    std::string sa = sub_account ? sub_account : "";
    static_cast<tango::surveillance::SelfTradePreventionGuard*>(handle)->register_resting_order(
        order_id, sa, stp_group_id, side, price, quantity
    );
}

HFT_EXPORT void fast_stp_guard_remove_resting(void* handle, uint64_t order_id) {
    if (!handle) return;
    static_cast<tango::surveillance::SelfTradePreventionGuard*>(handle)->remove_resting_order(order_id);
}

HFT_EXPORT int fast_stp_guard_screen_order(
    void* handle, uint64_t incoming_order_id, const char* incoming_sub_account, uint32_t stp_group_id,
    int32_t incoming_side, double incoming_price, double incoming_qty, int* out_safe_to_route,
    uint64_t* out_conflicting_order_id, char* out_action, size_t max_action_len
) {
    if (!handle) return 1;
    std::string sa = incoming_sub_account ? incoming_sub_account : "";
    char action_buf[128];
    action_buf[0] = '\0';
    uint64_t conflict_id = 0;

    int res = static_cast<tango::surveillance::SelfTradePreventionGuard*>(handle)->screen_incoming_order(
        incoming_order_id, sa, stp_group_id, incoming_side, incoming_price, incoming_qty,
        &conflict_id, action_buf, sizeof(action_buf)
    );

    if (out_safe_to_route) *out_safe_to_route = res;
    if (out_conflicting_order_id) *out_conflicting_order_id = conflict_id;
    if (out_action && max_action_len > 0) {
        std::strncpy(out_action, action_buf, max_action_len - 1);
        out_action[max_action_len - 1] = '\0';
    }
    return res;
}

HFT_EXPORT int fast_stp_guard_get_report(
    void* handle, int* out_is_compliant, uint64_t* out_total_checked,
    uint64_t* out_intercepted, uint64_t* out_public_wash, char* out_diagnostic, size_t max_diag_len
) {
    if (!handle) return -1;
    auto rep = static_cast<tango::surveillance::SelfTradePreventionGuard*>(handle)->get_report();
    if (out_is_compliant) *out_is_compliant = rep.is_compliant;
    if (out_total_checked) *out_total_checked = rep.total_orders_checked;
    if (out_intercepted) *out_intercepted = rep.potential_crosses_intercepted;
    if (out_public_wash) *out_public_wash = rep.public_wash_trades;
    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, rep.diagnostic_summary, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

HFT_EXPORT int fast_wash_trade_audit(
    const uint64_t* trade_ids, const uint32_t* strat_ids, const int32_t* sides,
    const double* prices, const double* qtys, const uint64_t* timestamps_ns,
    const char** symbols, size_t count, uint64_t window_ns,
    int* out_is_compliant, uint64_t* out_roundtrips, double* out_wash_vol_usd,
    char* out_diagnostic, size_t max_diag_len
) {
    if (!trade_ids || !sides || !prices || !qtys || !timestamps_ns || !symbols) return -1;
    std::vector<tango::surveillance::ExecutedFillRecord> fills;
    fills.reserve(count);

    for (size_t i = 0; i < count; ++i) {
        tango::surveillance::ExecutedFillRecord r{};
        r.trade_id = trade_ids[i];
        r.strategy_id = strat_ids ? strat_ids[i] : 0;
        r.side = sides[i];
        r.price = prices[i];
        r.quantity = qtys[i];
        r.timestamp_ns = timestamps_ns[i];
        if (symbols[i]) {
            std::strncpy(r.symbol, symbols[i], sizeof(r.symbol) - 1);
        }
        fills.push_back(r);
    }

    auto rep = tango::surveillance::WashTradeCircularVolumeAuditor::audit_trade_log(fills, window_ns);
    if (out_is_compliant) *out_is_compliant = rep.is_compliant;
    if (out_roundtrips) *out_roundtrips = rep.circular_roundtrips_detected;
    if (out_wash_vol_usd) *out_wash_vol_usd = rep.circular_volume_usd;
    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, rep.diagnostic_summary, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

// ============================================================================
// PACKAGE 37: ADVANCED QUANTITATIVE ATTRIBUTION & STOCHASTIC STRESS TESTING
// ============================================================================

HFT_EXPORT int fast_pnl_waterfall_decompose(
    const uint64_t* trade_ids, const int32_t* sides, const int32_t* is_makers,
    const double* prices, const double* qtys, const double* arrival_mids,
    const double* exit_mids, const double* fees, size_t count, double total_funding_usd,
    double* out_alpha, double* out_spread_capture, double* out_slippage,
    double* out_fees, double* out_funding, double* out_net_pnl, double* out_discrepancy,
    char* out_diagnostic, size_t max_diag_len
) {
    if (!trade_ids || !sides || !is_makers || !prices || !qtys || !arrival_mids || !exit_mids || !fees) {
        return -1;
    }
    std::vector<tango::attribution::TradeAttributionRecord> records;
    records.reserve(count);

    for (size_t i = 0; i < count; ++i) {
        tango::attribution::TradeAttributionRecord rec{};
        rec.trade_id = trade_ids[i];
        rec.side = sides[i];
        rec.is_maker = is_makers[i];
        rec.price = prices[i];
        rec.quantity = qtys[i];
        rec.arrival_mid = arrival_mids[i];
        rec.exit_mid = exit_mids[i];
        rec.fee_usd = fees[i];
        records.push_back(rec);
    }

    auto rep = tango::attribution::PnlWaterfallAttributionEngine::decompose(records, total_funding_usd);

    if (out_alpha) *out_alpha = rep.gross_signal_alpha_usd;
    if (out_spread_capture) *out_spread_capture = rep.bid_ask_spread_capture_usd;
    if (out_slippage) *out_slippage = rep.market_impact_slippage_usd;
    if (out_fees) *out_fees = rep.net_exchange_fees_usd;
    if (out_funding) *out_funding = rep.funding_carry_usd;
    if (out_net_pnl) *out_net_pnl = rep.net_realized_pnl_usd;
    if (out_discrepancy) *out_discrepancy = rep.reconciliation_discrepancy_usd;

    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, rep.diagnostic_summary, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

HFT_EXPORT void* fast_counterfactual_logger_create() {
    return new (std::nothrow) tango::attribution::CounterfactualOpportunityLogger();
}

HFT_EXPORT void fast_counterfactual_logger_free(void* handle) {
    delete static_cast<tango::attribution::CounterfactualOpportunityLogger*>(handle);
}

HFT_EXPORT void fast_counterfactual_record_event(
    void* handle, uint64_t event_id, uint32_t strategy_id, int32_t side,
    double rejected_price, double quantity, uint64_t rejection_ts_ns,
    double mid_5s_later, const char* reason
) {
    if (!handle) return;
    auto* logger = static_cast<tango::attribution::CounterfactualOpportunityLogger*>(handle);
    logger->record_missed_event(
        event_id, strategy_id, side, rejected_price, quantity,
        rejection_ts_ns, mid_5s_later, reason ? reason : "UNKNOWN"
    );
}

HFT_EXPORT int fast_counterfactual_get_summary(
    void* handle, uint64_t* out_total, uint64_t* out_toxic_avoided,
    uint64_t* out_profitable_choked, double* out_losses_avoided,
    double* out_profits_choked, double* out_net_benefit,
    char* out_diagnostic, size_t max_diag_len
) {
    if (!handle) return -1;
    auto* logger = static_cast<tango::attribution::CounterfactualOpportunityLogger*>(handle);
    auto rep = logger->get_summary();

    if (out_total) *out_total = rep.total_missed_events;
    if (out_toxic_avoided) *out_toxic_avoided = rep.toxic_flow_avoided_count;
    if (out_profitable_choked) *out_profitable_choked = rep.profitable_flow_choked_count;
    if (out_losses_avoided) *out_losses_avoided = rep.total_losses_avoided_usd;
    if (out_profits_choked) *out_profits_choked = rep.total_profits_choked_usd;
    if (out_net_benefit) *out_net_benefit = rep.net_filter_benefit_usd;

    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, rep.diagnostic_summary, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

HFT_EXPORT int fast_copula_tail_stress_simulate(
    const double* returns_flat, size_t num_assets, size_t num_obs,
    double gross_notional_usd, double lower_quantile,
    double* out_pearson_avg, double* out_lambda_l, double* out_crash_rho,
    double* out_normal_var, double* out_tail_cvar, double* out_haircut_mult,
    char* out_diagnostic, size_t max_diag_len
) {
    auto rep = tango::attribution::CopulaTailStressEngine::simulate_tail_crash(
        returns_flat, num_assets, num_obs, gross_notional_usd, lower_quantile
    );

    if (out_pearson_avg) *out_pearson_avg = rep.pearson_correlation_avg;
    if (out_lambda_l) *out_lambda_l = rep.lower_tail_dependence_lambda;
    if (out_crash_rho) *out_crash_rho = rep.crash_correlation_stressed;
    if (out_normal_var) *out_normal_var = rep.normal_portfolio_var_usd;
    if (out_tail_cvar) *out_tail_cvar = rep.tail_stress_portfolio_cvar_usd;
    if (out_haircut_mult) *out_haircut_mult = rep.notional_haircut_multiplier;

    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, rep.diagnostic_summary, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

HFT_EXPORT int fast_deflated_sharpe_compute(
    double observed_sharpe, uint32_t num_trials, uint32_t num_obs,
    double skewness, double kurtosis,
    double* out_expected_max_null, double* out_se, double* out_dsr,
    int* out_is_significant, char* out_diagnostic, size_t max_diag_len
) {
    auto rep = tango::attribution::DeflatedSharpeEngine::compute_dsr(
        observed_sharpe, num_trials, num_obs, skewness, kurtosis
    );

    if (out_expected_max_null) *out_expected_max_null = rep.expected_max_sharpe_null;
    if (out_se) *out_se = rep.sharpe_standard_error;
    if (out_dsr) *out_dsr = rep.deflated_sharpe_ratio;
    if (out_is_significant) *out_is_significant = rep.is_statistically_significant ? 1 : 0;

    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, rep.diagnostic_summary, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

// ============================================================================
// PACKAGE 38: ENTERPRISE SRE COMMAND CENTER & OUT-OF-BAND KILL
// ============================================================================

HFT_EXPORT int fast_slo_evaluate(
    const char* sli_name, double target_slo_pct,
    uint64_t total_events, uint64_t bad_events,
    uint64_t events_1h, uint64_t bad_1h,
    uint64_t events_6h, uint64_t bad_6h,
    double* out_observed_pct, double* out_remaining_budget_pct,
    double* out_burn_1h, double* out_burn_6h, double* out_burn_3d,
    double* out_tte_hours, int* out_alert_level,
    char* out_diagnostic, size_t max_diag_len
) {
    auto m = tango::sre::SloBurnRateCalculator::evaluate_slo(
        sli_name, target_slo_pct, total_events, bad_events,
        events_1h, bad_1h, events_6h, bad_6h
    );

    if (out_observed_pct) *out_observed_pct = m.observed_sli_pct;
    if (out_remaining_budget_pct) *out_remaining_budget_pct = m.remaining_budget_pct;
    if (out_burn_1h) *out_burn_1h = m.burn_rate_1h;
    if (out_burn_6h) *out_burn_6h = m.burn_rate_6h;
    if (out_burn_3d) *out_burn_3d = m.burn_rate_3d;
    if (out_tte_hours) *out_tte_hours = m.time_to_exhaustion_hours;
    if (out_alert_level) *out_alert_level = static_cast<int>(m.alert_level);

    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, m.diagnostic_summary, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

HFT_EXPORT int fast_oob_verify_token(
    const char* psk_secret, const char* incoming_token,
    uint64_t request_ts_ns, uint64_t current_ts_ns,
    const char* venue, const char* action,
    int* out_is_auth, int* out_is_replay,
    char* out_diagnostic, size_t max_diag_len
) {
    auto v = tango::sre::AirGappedOobKillProtocol::verify_request(
        psk_secret, incoming_token, request_ts_ns, current_ts_ns, venue, action
    );

    if (out_is_auth) *out_is_auth = v.is_authorized;
    if (out_is_replay) *out_is_replay = v.is_replay_rejected;

    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, v.diagnostic_summary, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

// ============================================================================
// SECTION 7: MASTER INSTITUTIONAL SIGN-OFF CHECKLIST AUDITOR
// ============================================================================

HFT_EXPORT int fast_master_institutional_signoff_audit(
    int* out_total_layers, int* out_passed_layers, int* out_failed_layers,
    double* out_compliance_pct, int* out_is_certified,
    char* out_diagnostic, size_t max_diag_len
) {
    auto summary = std::make_unique<tango::institutional_signoff::MasterChecklistSummary>();
    tango::institutional_signoff::MasterInstitutionalSignoffAuditor::audit_into(summary.get());

    if (out_total_layers) *out_total_layers = static_cast<int>(summary->total_layers_audited);
    if (out_passed_layers) *out_passed_layers = static_cast<int>(summary->total_layers_passed);
    if (out_failed_layers) *out_failed_layers = static_cast<int>(summary->total_layers_failed);
    if (out_compliance_pct) *out_compliance_pct = summary->overall_compliance_pct;
    if (out_is_certified) *out_is_certified = summary->is_sovereign_tier1_certified;

    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, summary->diagnostic_summary, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

// ==============================================================================
// PACKAGE 31: EXCHANGE PROTOCOL, HTTP/2 & WEBSOCKET EDGE-CASE DEFENSE ENGINE
// ==============================================================================

HFT_EXPORT void* fast_ws_defragmenter_create() {
    return new (std::nothrow) tango::protocol_defense::WebSocketFrameDefragmenter();
}

HFT_EXPORT void fast_ws_defragmenter_free(void* handle) {
    if (handle) {
        delete static_cast<tango::protocol_defense::WebSocketFrameDefragmenter*>(handle);
    }
}

HFT_EXPORT int fast_ws_defragment_ingest(
    void* handle, int fin, uint8_t opcode, const uint8_t* payload, size_t len, int rsv1_deflate,
    int* out_complete, uint8_t* out_opcode, size_t* out_total_bytes, int* out_deflate,
    const uint8_t** out_payload_ptr
) {
    if (!handle) return -1;
    auto* defrag = static_cast<tango::protocol_defense::WebSocketFrameDefragmenter*>(handle);
    auto res = defrag->ingest_frame(fin != 0, opcode, payload, len, rsv1_deflate != 0);

    if (out_complete) *out_complete = res.is_complete ? 1 : 0;
    if (out_opcode) *out_opcode = static_cast<uint8_t>(res.final_opcode);
    if (out_total_bytes) *out_total_bytes = res.total_payload_bytes;
    if (out_deflate) *out_deflate = res.has_deflate_compression ? 1 : 0;
    if (out_payload_ptr) *out_payload_ptr = defrag->get_assembled_payload();
    return 0;
}

HFT_EXPORT int fast_ws_decompress_deflate(
    const uint8_t* compressed, size_t len, uint8_t* out_buf, size_t max_len, size_t* out_written
) {
    bool ok = tango::protocol_defense::PermessageDeflateDecompressor::decompress(
        compressed, len, out_buf, max_len, out_written
    );
    return ok ? 0 : -1;
}

HFT_EXPORT int fast_http2_process_goaway(
    uint32_t last_stream_id, uint32_t error_code, int is_conn_close, uint32_t query_stream_id, int is_idempotent,
    int* out_state, int* out_open_fresh, int* out_can_retry, char* out_diag, size_t max_diag_len
) {
    auto rep = tango::protocol_defense::Http2ConnectionDrainManager::process_goaway_or_close(
        last_stream_id, error_code, is_conn_close != 0, query_stream_id, is_idempotent != 0
    );
    if (out_state) *out_state = static_cast<int>(rep.connection_state);
    if (out_open_fresh) *out_open_fresh = rep.should_open_fresh_tls_conn ? 1 : 0;
    if (out_can_retry) *out_can_retry = rep.can_retry_idempotent_query ? 1 : 0;
    if (out_diag && max_diag_len > 0) {
        std::strncpy(out_diag, rep.diagnostic_summary, max_diag_len - 1);
        out_diag[max_diag_len - 1] = '\0';
    }
    return 0;
}

HFT_EXPORT int fast_ratelimit_parse_headers(
    const char* headers, int status_code, uint32_t limit_weight, uint32_t limit_orders_10s,
    uint32_t* out_used_weight, double* out_weight_pct, uint32_t* out_orders_10s, double* out_orders_pct,
    uint32_t* out_retry_after, int* out_is_throttled, double* out_delay_ms, char* out_diag, size_t max_diag_len
) {
    auto res = tango::protocol_defense::RateLimitHeaderParser::parse_and_evaluate(
        headers, status_code, limit_weight, limit_orders_10s
    );
    if (out_used_weight) *out_used_weight = res.used_weight_1m;
    if (out_weight_pct) *out_weight_pct = res.weight_utilization_pct;
    if (out_orders_10s) *out_orders_10s = res.order_count_10s;
    if (out_orders_pct) *out_orders_pct = res.order_10s_utilization_pct;
    if (out_retry_after) *out_retry_after = res.retry_after_seconds;
    if (out_is_throttled) *out_is_throttled = res.is_throttled ? 1 : 0;
    if (out_delay_ms) *out_delay_ms = res.throttle_delay_ms;
    if (out_diag && max_diag_len > 0) {
        std::strncpy(out_diag, res.diagnostic_summary, max_diag_len - 1);
        out_diag[max_diag_len - 1] = '\0';
    }
    return 0;
}

HFT_EXPORT int fast_numeric_format_aligned(
    double value, double step_size, char* out_buf, size_t max_buf_len, int* out_success
) {
    bool ok = tango::protocol_defense::NumericPrecisionFormatter::format_aligned_decimal(
        value, step_size, out_buf, max_buf_len
    );
    if (out_success) *out_success = ok ? 1 : 0;
    return ok ? 0 : -1;
}

HFT_EXPORT int fast_order_reject_classify(
    int32_t error_code, const char* error_msg,
    int* out_action, int* out_trip_hard_kill, int* out_query_by_id, int* out_update_inv_only,
    char* out_action_name, size_t max_name_len, char* out_diag, size_t max_diag_len
) {
    auto rep = tango::protocol_defense::ExchangeOrderRejectClassifier::classify(error_code, error_msg);
    if (out_action) *out_action = static_cast<int>(rep.classification);
    if (out_trip_hard_kill) *out_trip_hard_kill = rep.should_trip_hard_kill ? 1 : 0;
    if (out_query_by_id) *out_query_by_id = rep.should_query_order_by_client_id ? 1 : 0;
    if (out_update_inv_only) *out_update_inv_only = rep.should_update_local_inventory_only ? 1 : 0;
    if (out_action_name && max_name_len > 0) {
        std::strncpy(out_action_name, rep.action_name, max_name_len - 1);
        out_action_name[max_name_len - 1] = '\0';
    }
    if (out_diag && max_diag_len > 0) {
        std::strncpy(out_diag, rep.diagnostic_summary, max_diag_len - 1);
        out_diag[max_diag_len - 1] = '\0';
    }
    return 0;
}

// ============================================================================
// PACKAGE 39: MULTI-SYMBOL PORTFOLIO, MARGIN & PNL ACCOUNTING ENGINE
// ============================================================================

HFT_EXPORT void* fast_portfolio_gate_create(double account_equity, double max_portfolio_leverage) {
    auto* gate = new (std::nothrow) tango::portfolio_accounting::MultiSymbolPortfolioRiskGate();
    if (gate) {
        gate->configure_limits(account_equity, max_portfolio_leverage);
    }
    return static_cast<void*>(gate);
}

HFT_EXPORT void fast_portfolio_gate_free(void* handle) {
    if (handle) {
        delete static_cast<tango::portfolio_accounting::MultiSymbolPortfolioRiskGate*>(handle);
    }
}

HFT_EXPORT void fast_portfolio_gate_set_bucket_cap(void* handle, uint32_t bucket_id, double max_bucket_leverage) {
    if (handle) {
        static_cast<tango::portfolio_accounting::MultiSymbolPortfolioRiskGate*>(handle)->set_bucket_leverage_cap(
            bucket_id, max_bucket_leverage
        );
    }
}

HFT_EXPORT int fast_portfolio_gate_register_symbol(
    void* handle, const char* symbol, uint32_t bucket_id, double position_qty, double mark_price
) {
    if (!handle) return -1;
    bool ok = static_cast<tango::portfolio_accounting::MultiSymbolPortfolioRiskGate*>(handle)->register_or_update_symbol(
        symbol, bucket_id, position_qty, mark_price
    );
    return ok ? 0 : -1;
}

HFT_EXPORT int fast_portfolio_gate_evaluate_order(
    void* handle, const char* symbol, int32_t side, double order_qty, double order_price,
    int* out_is_approved, int* out_reject_code,
    double* out_proposed_total_notional, double* out_max_total_notional,
    double* out_proposed_bucket_notional, double* out_max_bucket_notional,
    double* out_max_allowed_qty, char* out_diagnostic, size_t max_diag_len
) {
    if (!handle) return -1;
    auto res = static_cast<tango::portfolio_accounting::MultiSymbolPortfolioRiskGate*>(handle)->evaluate_order(
        symbol, side, order_qty, order_price
    );
    if (out_is_approved) *out_is_approved = res.is_approved ? 1 : 0;
    if (out_reject_code) *out_reject_code = static_cast<int>(res.code);
    if (out_proposed_total_notional) *out_proposed_total_notional = res.proposed_total_gross_notional;
    if (out_max_total_notional) *out_max_total_notional = res.max_total_gross_notional;
    if (out_proposed_bucket_notional) *out_proposed_bucket_notional = res.proposed_bucket_gross_notional;
    if (out_max_bucket_notional) *out_max_bucket_notional = res.max_bucket_gross_notional;
    if (out_max_allowed_qty) *out_max_allowed_qty = res.max_allowed_order_qty;
    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, res.diagnostic, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

HFT_EXPORT int fast_perpetual_mark_risk_evaluate(
    int32_t position_side, double entry_price, double position_qty,
    double mark_price, double last_price, double wallet_balance,
    double mmr, double max_divergence_threshold_bps,
    int* out_action, double* out_p_liq, double* out_dist_mark_pct, double* out_dist_ltp_pct,
    double* out_upnl_mark, double* out_upnl_ltp, double* out_margin_ratio_mark, double* out_margin_ratio_ltp,
    int* out_outlier_detected, int* out_panic_suppressed, char* out_diagnostic, size_t max_diag_len
) {
    auto metrics = tango::portfolio_accounting::PerpetualMarkPriceRiskEngine::evaluate_perpetual_risk(
        position_side, entry_price, position_qty, mark_price, last_price, wallet_balance, mmr, max_divergence_threshold_bps
    );
    if (out_action) *out_action = static_cast<int>(metrics.action);
    if (out_p_liq) *out_p_liq = metrics.p_liq;
    if (out_dist_mark_pct) *out_dist_mark_pct = metrics.distance_to_liq_mark_pct;
    if (out_dist_ltp_pct) *out_dist_ltp_pct = metrics.distance_to_liq_ltp_pct;
    if (out_upnl_mark) *out_upnl_mark = metrics.unrealized_pnl_mark;
    if (out_upnl_ltp) *out_upnl_ltp = metrics.unrealized_pnl_ltp;
    if (out_margin_ratio_mark) *out_margin_ratio_mark = metrics.margin_ratio_mark;
    if (out_margin_ratio_ltp) *out_margin_ratio_ltp = metrics.margin_ratio_ltp;
    if (out_outlier_detected) *out_outlier_detected = metrics.is_outlier_wick_detected ? 1 : 0;
    if (out_panic_suppressed) *out_panic_suppressed = metrics.panic_liquidation_suppressed ? 1 : 0;
    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, metrics.diagnostic, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

HFT_EXPORT void* fast_position_vwap_ledger_create(double lot_size) {
    auto* ledger = new (std::nothrow) tango::portfolio_accounting::PositionVwapLedger(lot_size);
    return static_cast<void*>(ledger);
}

HFT_EXPORT void fast_position_vwap_ledger_free(void* handle) {
    if (handle) {
        delete static_cast<tango::portfolio_accounting::PositionVwapLedger*>(handle);
    }
}

HFT_EXPORT void fast_position_vwap_ledger_reset(void* handle) {
    if (handle) {
        static_cast<tango::portfolio_accounting::PositionVwapLedger*>(handle)->reset();
    }
}

HFT_EXPORT int fast_position_vwap_ledger_record_fill(
    void* handle, int32_t fill_side, double fill_qty, double fill_price,
    double fee_rate, int is_maker, uint64_t timestamp_ns, int* out_success
) {
    if (!handle) return -1;
    bool ok = static_cast<tango::portfolio_accounting::PositionVwapLedger*>(handle)->record_fill(
        fill_side, fill_qty, fill_price, fee_rate, is_maker != 0, timestamp_ns
    );
    if (out_success) *out_success = ok ? 1 : 0;
    return ok ? 0 : -1;
}

HFT_EXPORT int fast_position_vwap_ledger_get_state(
    void* handle, double* out_net_qty, int64_t* out_net_lots, double* out_avg_entry_price,
    double* out_gross_notional, double* out_realized_pnl, double* out_total_fees,
    double* out_net_realized_pnl, uint32_t* out_fill_count, uint64_t* out_open_ts_ns,
    uint64_t* out_hold_duration_ns, int* out_is_flat, char* out_diagnostic, size_t max_diag_len
) {
    if (!handle) return -1;
    const auto& st = static_cast<tango::portfolio_accounting::PositionVwapLedger*>(handle)->state();
    if (out_net_qty) *out_net_qty = st.net_qty;
    if (out_net_lots) *out_net_lots = st.net_lots;
    if (out_avg_entry_price) *out_avg_entry_price = st.avg_entry_price;
    if (out_gross_notional) *out_gross_notional = st.gross_notional;
    if (out_realized_pnl) *out_realized_pnl = st.cumulative_realized_pnl;
    if (out_total_fees) *out_total_fees = st.cumulative_fees;
    if (out_net_realized_pnl) *out_net_realized_pnl = st.net_realized_pnl;
    if (out_fill_count) *out_fill_count = st.fill_count;
    if (out_open_ts_ns) *out_open_ts_ns = st.open_timestamp_ns;
    if (out_hold_duration_ns) *out_hold_duration_ns = st.hold_duration_ns;
    if (out_is_flat) *out_is_flat = st.is_flat ? 1 : 0;
    if (out_diagnostic && max_diag_len > 0) {
        std::strncpy(out_diagnostic, st.diagnostic, max_diag_len - 1);
        out_diagnostic[max_diag_len - 1] = '\0';
    }
    return 0;
}

HFT_EXPORT void fast_position_vwap_ledger_reset_if_flat(void* handle) {
    if (handle) {
        static_cast<tango::portfolio_accounting::PositionVwapLedger*>(handle)->reset_if_flat();
    }
}









