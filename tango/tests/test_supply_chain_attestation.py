"""
Package 35 Test Suite: Supply-Chain Provenance, Build Reproducibility & Cryptographic Attestation.
Verifies:
1. Bit-for-Bit Reproducible Builds (SOURCE_DATE_EPOCH & Deterministic Flags).
2. Software Bill of Materials (SBOM) & Hash Pinning (CycloneDX).
3. Memory-Safe Secret Injection (memfd_create + F_SEAL_SEAL).
4. Detached Ed25519 Binary Signing & Runtime Integrity Verification.
5. Native C++23 verification binary execution.
"""

import os
import subprocess
import tempfile
import pytest
from tango.core.fast_core import (
    fast_audit_reproducible_build,
    fast_audit_sbom_dependencies,
    MemorySafeSecretVaultWrapper,
    fast_verify_binary_signature,
)


def test_reproducible_build_audit():
    """Verify bit-for-bit identical binary SHA-256 verification and deterministic compiler flags."""
    sha1 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    sha2 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    compliant_flags = "-O3 -Wall -Wdate-time -ffile-prefix-map=/home/user=/build/tango -frandom-seed=0x54414e474f"

    res1 = fast_audit_reproducible_build(sha1, sha2, source_date_epoch=1761000000, compiler_flags=compliant_flags)
    assert res1["is_reproducible"] is True
    assert res1["digests_match"] is True
    assert res1["source_date_epoch_set"] is True
    assert res1["file_prefix_map_active"] is True
    assert res1["random_seed_fixed"] is True
    assert res1["date_time_macro_forbidden"] is True
    assert "PASS" in res1["diagnostic"]

    # Divergent build detection
    sha_bad = "1111111111111111111111111111111111111111111111111111111111111111"
    res2 = fast_audit_reproducible_build(sha1, sha_bad, source_date_epoch=1761000000, compiler_flags=compliant_flags)
    assert res2["is_reproducible"] is False
    assert res2["digests_match"] is False


def test_sbom_dependency_pinning():
    """Verify CycloneDX SBOM parsing and 100% cryptographic SHA-256 hash pinning."""
    compliant_sbom = """{
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "components": [
            { "name": "openssl", "version": "3.5.9", "hash": "sha256:4a8b79e210cd49f1b73e86c029dfa510839e1bb9420cd19a6b5e823f901abcf4" },
            { "name": "fastapi", "version": "0.115.0", "hash": "sha256:bb72e1c8414b9319e7a2b97dc3e1e9057b545f1b1fa963ceeeea81224f11467a" },
            { "name": "uvicorn", "version": "0.32.0", "hash": "sha256:cc93e1a8414b9319e7a2b97dc3e1e9057b545f1b1fa963ceeeea81224f11467b" }
        ]
    }"""
    rep1 = fast_audit_sbom_dependencies(compliant_sbom)
    assert rep1["is_hft_compliant"] is True
    assert rep1["total_components_audited"] == 3
    assert rep1["total_pinned_components"] == 3
    assert rep1["unpinned_components"] == 0
    assert rep1["tampered_components"] == 0

    # Non-compliant SBOM with unpinned/tampered components
    bad_sbom = """{
        "components": [
            { "name": "unpinned_lib", "version": "1.0.0" },
            { "name": "tampered_pkg", "checksum_match": false }
        ]
    }"""
    rep2 = fast_audit_sbom_dependencies(bad_sbom)
    assert rep2["is_hft_compliant"] is False
    assert rep2["tampered_components"] >= 1


def test_memory_safe_secret_vault():
    """Verify secret injection into sealed anonymous RAM (memfd_create) and environment scrubbing."""
    test_env_var = "TANGO_TEST_VAULT_KEY_PY"
    os.environ[test_env_var] = "TOP_SECRET_EXCHANGE_KEY_VALUE"
    assert test_env_var in os.environ

    vault = MemorySafeSecretVaultWrapper()
    secret_bytes = b"ED25519_PRIVATE_SEED_32_BYTES_SEC"
    ok = vault.inject_and_seal(secret_bytes, env_var_to_scrub=test_env_var)
    assert ok is True

    status = vault.get_status()
    assert status["is_sealed"] is True
    assert status["active_seals_mask"] == 15  # SEAL | SHRINK | GROW | WRITE
    assert status["secret_size_bytes"] == len(secret_bytes)
    assert status["environment_scrubbed"] is True
    assert test_env_var not in os.environ

    recovered = vault.read_secret()
    assert recovered == secret_bytes


def test_binary_integrity_verification():
    """Verify detached Ed25519 signature validation and tamper detection."""
    with tempfile.TemporaryDirectory() as tmpdir:
        test_bin = os.path.join(tmpdir, "trading_binary.bin")
        test_sig = os.path.join(tmpdir, "trading_binary.bin.sig")
        test_priv = os.path.join(tmpdir, "ci_release.priv")
        test_pub = os.path.join(tmpdir, "ci_release.pub")

        with open(test_bin, "wb") as f:
            f.write(b"FAST_HFT_EXECUTABLE_BINARY_BYTES_12345")

        # Generate keys and signature using openssl CLI
        subprocess.run(["openssl", "genpkey", "-algorithm", "ed25519", "-out", test_priv], check=True, capture_output=True)
        subprocess.run(["openssl", "pkey", "-in", test_priv, "-pubout", "-out", test_pub], check=True, capture_output=True)
        subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", test_priv, "-in", test_bin, "-out", test_sig], check=True, capture_output=True)

        # Verify signature
        res_valid = fast_verify_binary_signature(test_bin, test_sig, test_pub)
        assert res_valid["is_verified"] is True
        assert len(res_valid["binary_sha256"]) == 64
        assert "PASS" in res_valid["diagnostic"]

        # Tamper binary: Append 1 byte
        with open(test_bin, "ab") as f:
            f.write(b"\x00")

        res_tampered = fast_verify_binary_signature(test_bin, test_sig, test_pub)
        assert res_tampered["is_verified"] is False
        assert "FAIL" in res_tampered["diagnostic"]


def test_native_supply_chain_binary():
    """Verify execution of the native C++23 supply chain attestation test binary."""
    proc = subprocess.run(
        ["./tango/cpp/test_supply_chain_attestation"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.returncode == 0
    assert "ALL SUPPLY-CHAIN PROVENANCE & ATTESTATION CHECKS PASSED" in proc.stdout
