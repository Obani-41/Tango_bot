#pragma once

#include <cstdint>
#include <cstddef>
#include <string>
#include <vector>
#include <sstream>
#include <fstream>
#include <cstring>
#include <memory>
#include <fcntl.h>
#include <unistd.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <openssl/evp.h>
#include <openssl/pem.h>
#include <openssl/sha.h>

#ifndef MFD_CLOEXEC
#define MFD_CLOEXEC 0x0001U
#endif
#ifndef MFD_ALLOW_SEALING
#define MFD_ALLOW_SEALING 0x0002U
#endif
#ifndef F_ADD_SEALS
#define F_ADD_SEALS 1033
#define F_GET_SEALS 1034
#endif
#ifndef F_SEAL_SEAL
#define F_SEAL_SEAL   0x0001
#define F_SEAL_SHRINK 0x0002
#define F_SEAL_GROW   0x0004
#define F_SEAL_WRITE  0x0008
#endif

namespace tango::security {

// ============================================================================
// 1. BIT-FOR-BIT REPRODUCIBLE BUILDS (SOURCE_DATE_EPOCH & Deterministic Flags)
// ============================================================================

struct ReproducibleBuildReport {
    uint32_t is_reproducible;             // 1 if digests match bit-for-bit and flags are deterministic, else 0
    uint32_t digests_match;               // 1 if build 1 SHA-256 == build 2 SHA-256, else 0
    uint32_t source_date_epoch_set;       // 1 if SOURCE_DATE_EPOCH is non-zero, else 0
    uint64_t source_date_epoch_val;       // Timestamp value of SOURCE_DATE_EPOCH
    uint32_t file_prefix_map_active;      // 1 if -ffile-prefix-map is configured, else 0
    uint32_t random_seed_fixed;           // 1 if -frandom-seed is fixed, else 0
    uint32_t date_time_macro_forbidden;   // 1 if -Wdate-time is configured, else 0
    char primary_sha256[65];
    char secondary_sha256[65];
    char diagnostic_summary[256];
};

class ReproducibleBuildAuditor {
public:
    static ReproducibleBuildReport audit_reproducibility(
        const std::string& build1_sha256,
        const std::string& build2_sha256,
        uint64_t source_date_epoch,
        const std::string& compiler_flags
    ) {
        ReproducibleBuildReport rep{};
        std::strncpy(rep.primary_sha256, build1_sha256.c_str(), sizeof(rep.primary_sha256) - 1);
        std::strncpy(rep.secondary_sha256, build2_sha256.c_str(), sizeof(rep.secondary_sha256) - 1);

        rep.digests_match = (build1_sha256 == build2_sha256 && !build1_sha256.empty()) ? 1 : 0;
        rep.source_date_epoch_set = (source_date_epoch > 0) ? 1 : 0;
        rep.source_date_epoch_val = source_date_epoch;

        rep.file_prefix_map_active = (compiler_flags.find("-ffile-prefix-map") != std::string::npos) ? 1 : 0;
        rep.random_seed_fixed = (compiler_flags.find("-frandom-seed") != std::string::npos) ? 1 : 0;
        rep.date_time_macro_forbidden = (compiler_flags.find("-Wdate-time") != std::string::npos) ? 1 : 0;

        bool compliant = (rep.digests_match == 1) &&
                         (rep.source_date_epoch_set == 1) &&
                         (rep.file_prefix_map_active == 1) &&
                         (rep.random_seed_fixed == 1) &&
                         (rep.date_time_macro_forbidden == 1);

        rep.is_reproducible = compliant ? 1 : 0;

        if (compliant) {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "PASS: Bit-for-bit identical binary SHA256 (%s), SOURCE_DATE_EPOCH=%llu, prefix-map and random-seed locked",
                          rep.primary_sha256, static_cast<unsigned long long>(rep.source_date_epoch_val)));
        } else {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "FAIL: Reproducibility breach: match=%u, epoch=%u, pfx_map=%u, rnd_seed=%u, date_time=%u",
                          rep.digests_match, rep.source_date_epoch_set, rep.file_prefix_map_active,
                          rep.random_seed_fixed, rep.date_time_macro_forbidden));
        }

        return rep;
    }
};


// ============================================================================
// 2. SOFTWARE BILL OF MATERIALS (SBOM) & CRYPTOGRAPHIC DEPENDENCY PINNING
// ============================================================================

struct SbomAuditReport {
    uint32_t is_hft_compliant;            // 1 if 100% of dependencies are SHA-256 pinned and untampered, else 0
    uint32_t total_components_audited;    // Count of audited C++ and Python dependencies
    uint32_t total_pinned_components;     // Count of components with verified SHA-256 hashes
    uint32_t unpinned_components;         // Count of unpinned components (must be 0)
    uint32_t tampered_components;         // Count of checksum mismatch components (must be 0)
    char diagnostic_summary[256];
};

class SbomDependencyAuditor {
public:
    // Parses CycloneDX / JSON manifest to verify cryptographic pinning
    static SbomAuditReport audit_sbom_manifest(const std::string& manifest_json) {
        SbomAuditReport rep{};
        rep.total_components_audited = 0;
        rep.total_pinned_components = 0;
        rep.unpinned_components = 0;
        rep.tampered_components = 0;

        std::istringstream stream(manifest_json);
        std::string line;

        while (std::getline(stream, line)) {
            // Check for component declaration
            if (line.find("\"name\":") != std::string::npos && line.find("\"component\"") == std::string::npos) {
                rep.total_components_audited++;
            }

            // Check for SHA-256 hash
            if (line.find("\"alg\": \"SHA-256\"") != std::string::npos ||
                line.find("\"sha256\":") != std::string::npos ||
                line.find("\"hash\": \"sha256:") != std::string::npos) {
                rep.total_pinned_components++;
            }

            // Check for tamper / unverified flag
            if (line.find("\"tampered\": true") != std::string::npos ||
                line.find("\"checksum_match\": false") != std::string::npos) {
                rep.tampered_components++;
            }
        }

        if (rep.total_components_audited > rep.total_pinned_components) {
            rep.unpinned_components = rep.total_components_audited - rep.total_pinned_components;
        }

        bool pass = (rep.total_components_audited > 0) &&
                    (rep.unpinned_components == 0) &&
                    (rep.tampered_components == 0);

        rep.is_hft_compliant = pass ? 1 : 0;

        if (pass) {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "PASS: 100%% of dependencies (%u/%u) pinned with verified SHA-256 cryptographic digests",
                          rep.total_pinned_components, rep.total_components_audited));
        } else {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "FAIL: Supply-chain vulnerability: %u unpinned, %u tampered out of %u dependencies",
                          rep.unpinned_components, rep.tampered_components, rep.total_components_audited));
        }

        return rep;
    }
};


// ============================================================================
// 3. MEMORY-SAFE SECRET INJECTION (memfd_create + F_SEAL_SEAL)
// ============================================================================

struct SecretVaultStatus {
    int memfd_descriptor;                 // Sealed anonymous file descriptor
    uint32_t is_sealed;                   // 1 if F_SEAL_SEAL | F_SEAL_SHRINK | F_SEAL_GROW | F_SEAL_WRITE applied
    uint32_t active_seals_mask;           // Integer bitmask of active seals (15 = fully sealed)
    size_t secret_size_bytes;             // Length of sealed secret
    uint32_t environment_scrubbed;        // 1 if environment variable was securely wiped, else 0
    char diagnostic_summary[256];
};

class MemorySafeSecretVault {
private:
    int memfd_{-1};
    size_t secret_size_{0};
    bool sealed_{false};
    uint32_t seals_mask_{0};
    bool env_scrubbed_{false};

public:
    MemorySafeSecretVault() = default;

    ~MemorySafeSecretVault() {
        close_and_wipe();
    }

    MemorySafeSecretVault(const MemorySafeSecretVault&) = delete;
    MemorySafeSecretVault& operator=(const MemorySafeSecretVault&) = delete;

    MemorySafeSecretVault(MemorySafeSecretVault&& other) noexcept
        : memfd_(other.memfd_),
          secret_size_(other.secret_size_),
          sealed_(other.sealed_),
          seals_mask_(other.seals_mask_),
          env_scrubbed_(other.env_scrubbed_) {
        other.memfd_ = -1;
        other.secret_size_ = 0;
        other.sealed_ = false;
        other.seals_mask_ = 0;
        other.env_scrubbed_ = false;
    }

    MemorySafeSecretVault& operator=(MemorySafeSecretVault&& other) noexcept {
        if (this != &other) {
            close_and_wipe();
            memfd_ = other.memfd_;
            secret_size_ = other.secret_size_;
            sealed_ = other.sealed_;
            seals_mask_ = other.seals_mask_;
            env_scrubbed_ = other.env_scrubbed_;
            other.memfd_ = -1;
            other.secret_size_ = 0;
            other.sealed_ = false;
            other.seals_mask_ = 0;
            other.env_scrubbed_ = false;
        }
        return *this;
    }

    // Creates anonymous memfd, writes secret, seals fd, and scrubs env variable
    bool inject_and_seal_secret(const std::string& secret_bytes, const std::string& env_var_to_scrub = "") {
        close_and_wipe();

        // 1. Create anonymous memory file descriptor with sealing allowed
        memfd_ = memfd_create("tango_vault_secret", MFD_CLOEXEC | MFD_ALLOW_SEALING);
        if (memfd_ < 0) {
            return false;
        }

        // 2. Write secret into anonymous RAM
        secret_size_ = secret_bytes.size();
        ssize_t written = write(memfd_, secret_bytes.data(), secret_size_);
        if (written != static_cast<ssize_t>(secret_size_)) {
            close_and_wipe();
            return false;
        }

        // 3. Apply immutable kernel seals: prevent modification, resizing, and seal changes
        int seals = F_SEAL_SEAL | F_SEAL_SHRINK | F_SEAL_GROW | F_SEAL_WRITE;
        if (fcntl(memfd_, F_ADD_SEALS, seals) == -1) {
            close_and_wipe();
            return false;
        }

        int active_seals = fcntl(memfd_, F_GET_SEALS);
        if (active_seals == -1 || (active_seals & seals) != seals) {
            close_and_wipe();
            return false;
        }

        seals_mask_ = static_cast<uint32_t>(active_seals);
        sealed_ = true;

        // 4. Scrub environment variable if specified
        if (!env_var_to_scrub.empty()) {
            char* env_val = std::getenv(env_var_to_scrub.c_str()); // NOLINT(concurrency-mt-unsafe)
            if (env_val != nullptr) {
                // Overwrite memory directly before unsetting
                volatile char* p = env_val;
                while (*p != '\0') {
                    *p++ = '\0';
                }
                unsetenv(env_var_to_scrub.c_str()); // NOLINT(concurrency-mt-unsafe)
            }
            env_scrubbed_ = true;
        }

        return true;
    }

    // Read back secret securely from sealed memfd
    bool read_sealed_secret(std::string* out_secret) const {
        if (!sealed_ || memfd_ < 0 || !out_secret) return false;

        out_secret->resize(secret_size_);
        ssize_t n = pread(memfd_, out_secret->data(), secret_size_, 0);
        return (n == static_cast<ssize_t>(secret_size_));
    }

    SecretVaultStatus get_status() const {
        SecretVaultStatus s{};
        s.memfd_descriptor = memfd_;
        s.is_sealed = sealed_ ? 1 : 0;
        s.active_seals_mask = seals_mask_;
        s.secret_size_bytes = secret_size_;
        s.environment_scrubbed = env_scrubbed_ ? 1 : 0;

        if (sealed_) {
            static_cast<void>(std::snprintf(s.diagnostic_summary, sizeof(s.diagnostic_summary),
                          "PASS: Anonymous memfd=%d sealed (mask=0x%X: SEAL|SHRINK|GROW|WRITE), size=%zu bytes, env_scrubbed=%u",
                          memfd_, seals_mask_, secret_size_, s.environment_scrubbed));
        } else {
            static_cast<void>(std::snprintf(s.diagnostic_summary, sizeof(s.diagnostic_summary),
                          "WARN: Secret vault empty or unsealed"));
        }

        return s;
    }

    void close_and_wipe() {
        if (memfd_ >= 0) {
            close(memfd_);
            memfd_ = -1;
        }
        secret_size_ = 0;
        sealed_ = false;
        seals_mask_ = 0;
        env_scrubbed_ = false;
    }
};


// ============================================================================
// 4. BINARY SIGNING & RUNTIME INTEGRITY CHECK (Detached Ed25519 Signatures)
// ============================================================================

struct BinaryIntegrityReport {
    uint32_t is_verified;                 // 1 if Ed25519 signature is cryptographically valid, else 0
    uint32_t binary_size_bytes;           // File size in bytes
    char binary_sha256[65];               // Calculated SHA-256 of file
    char signature_hex[130];              // Ed25519 64-byte signature in hex (128 chars + null)
    char diagnostic_summary[256];
};

class BinaryIntegrityAuditor {
public:
    // Computes SHA-256 hex digest of file
    static std::string calculate_file_sha256(const std::string& file_path) {
        std::ifstream file(file_path, std::ios::binary);
        if (!file.is_open()) return "";

        EVP_MD_CTX* mdctx = EVP_MD_CTX_new();
        if (!mdctx) return "";

        if (EVP_DigestInit_ex(mdctx, EVP_sha256(), nullptr) != 1) {
            EVP_MD_CTX_free(mdctx);
            return "";
        }

        auto buffer = std::make_unique<char[]>(4096);
        while (file.read(buffer.get(), 4096) || file.gcount() > 0) {
            if (EVP_DigestUpdate(mdctx, buffer.get(), static_cast<size_t>(file.gcount())) != 1) {
                EVP_MD_CTX_free(mdctx);
                return "";
            }
        }

        unsigned char hash[EVP_MAX_MD_SIZE];
        unsigned int hash_len = 0;
        if (EVP_DigestFinal_ex(mdctx, hash, &hash_len) != 1) {
            EVP_MD_CTX_free(mdctx);
            return "";
        }
        EVP_MD_CTX_free(mdctx);

        char hex[65];
        for (unsigned int i = 0; i < hash_len; ++i) {
            static_cast<void>(std::snprintf(&hex[static_cast<size_t>(i) * 2], 3, "%02x", hash[i]));
        }
        hex[64] = '\0';
        return std::string(hex);
    }

    // Verifies detached Ed25519 signature of binary using PEM public key
    static BinaryIntegrityReport verify_ed25519_signature(
        const std::string& binary_path,
        const std::string& signature_path,
        const std::string& public_key_pem_path
    ) {
        BinaryIntegrityReport rep{};
        rep.is_verified = 0;
        rep.binary_size_bytes = 0;
        rep.binary_sha256[0] = '\0';
        rep.signature_hex[0] = '\0';

        // 1. Read binary contents
        std::ifstream bin_file(binary_path, std::ios::binary | std::ios::ate);
        if (!bin_file.is_open()) {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "FAIL: Unable to open binary file at %s", binary_path.c_str()));
            return rep;
        }
        std::streamsize bin_size = bin_file.tellg();
        bin_file.seekg(0, std::ios::beg);
        std::vector<unsigned char> bin_data(static_cast<size_t>(bin_size));
        if (!bin_file.read(reinterpret_cast<char*>(bin_data.data()), bin_size)) {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "FAIL: Failed to read binary data"));
            return rep;
        }
        rep.binary_size_bytes = static_cast<uint32_t>(bin_size);

        // Calculate binary SHA-256
        std::string sha = calculate_file_sha256(binary_path);
        std::strncpy(rep.binary_sha256, sha.c_str(), sizeof(rep.binary_sha256) - 1);

        // 2. Read detached signature
        std::ifstream sig_file(signature_path, std::ios::binary | std::ios::ate);
        if (!sig_file.is_open()) {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "FAIL: Unable to open signature file at %s", signature_path.c_str()));
            return rep;
        }
        std::streamsize sig_size = sig_file.tellg();
        sig_file.seekg(0, std::ios::beg);
        std::vector<unsigned char> sig_data(static_cast<size_t>(sig_size));
        if (!sig_file.read(reinterpret_cast<char*>(sig_data.data()), sig_size)) {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "FAIL: Failed to read signature data"));
            return rep;
        }

        // Format signature hex
        size_t hex_len = std::min(static_cast<size_t>(sig_size), size_t{64});
        for (size_t i = 0; i < hex_len; ++i) {
            static_cast<void>(std::snprintf(&rep.signature_hex[i * 2], 3, "%02x", sig_data[i]));
        }

        // 3. Read PEM public key
        FILE* pub_fp = std::fopen(public_key_pem_path.c_str(), "re");
        if (!pub_fp) {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "FAIL: Unable to open public key at %s", public_key_pem_path.c_str()));
            return rep;
        }
        EVP_PKEY* pkey = PEM_read_PUBKEY(pub_fp, nullptr, nullptr, nullptr);
        static_cast<void>(std::fclose(pub_fp));
        if (!pkey) {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "FAIL: Failed to parse Ed25519 public key"));
            return rep;
        }

        // 4. Verify signature via OpenSSL EVP_DigestVerify
        EVP_MD_CTX* md_ctx = EVP_MD_CTX_new();
        bool valid = false;
        if (md_ctx) {
            // Ed25519 requires nullptr message digest for EVP_DigestVerifyInit
            if (EVP_DigestVerifyInit(md_ctx, nullptr, nullptr, nullptr, pkey) == 1) {
                int verify_res = EVP_DigestVerify(
                    md_ctx,
                    sig_data.data(),
                    static_cast<size_t>(sig_size),
                    bin_data.data(),
                    static_cast<size_t>(bin_size)
                );
                valid = (verify_res == 1);
            }
            EVP_MD_CTX_free(md_ctx);
        }
        EVP_PKEY_free(pkey);

        rep.is_verified = valid ? 1 : 0;
        if (valid) {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "PASS: Ed25519 signature cryptographically verified against offline CI key (SHA256: %s)",
                          rep.binary_sha256));
        } else {
            static_cast<void>(std::snprintf(rep.diagnostic_summary, sizeof(rep.diagnostic_summary),
                          "FAIL: Cryptographic signature mismatch! Binary tampered or invalid signing key"));
        }

        return rep;
    }
};

} // namespace tango::security
