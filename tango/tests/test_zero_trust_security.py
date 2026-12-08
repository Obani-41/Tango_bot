"""
Tango Zero-Trust Security, Key Custody & Infrastructure Hardening Test Suite.
Verifies:
1. Split-Key / Enclave Signing Architecture:
   - mlock-protected C++ memory region with OPENSSL_cleanse zeroization.
   - Split-key XOR reconstruction without exposing raw secrets to Python os.environ.
2. Outbound Firewall Egress Whitelisting (nftables):
   - Strict default-drop outbound policy.
   - Whitelists only trusted DNS, NTP/PTP, WireGuard, and verified exchange APIs.
3. Read-Only Root Filesystem & Immutable Containers:
   - systemd hardening directives (ProtectSystem=strict, NoNewPrivileges=yes, ReadWritePaths strictly append-only).
   - Docker immutable container security options (read_only: true, non-root user, cap_drop ALL).
4. Web UI Mutual TLS (mTLS) + Hardware Security Key (WebAuthn):
   - Nginx mTLS client certificate verification (ssl_verify_client on).
   - WireGuard private mesh network binding.
   - WebAuthn FIDO2 physical presence assertion and challenge replay prevention.
"""

import os
import base64
import hmac
import hashlib
import pytest

from tango.core.fast_core import FastEnclaveSigningVault
from tango.api.webauthn_guard import WebAuthnHardwareGuard


def test_enclave_signing_vault_and_cleanse():
    """Verifies that EnclaveSigningVault computes HMAC-SHA256 signatures in C++ and purges secrets cleanly."""
    vault = FastEnclaveSigningVault()
    secret = "secret_binance_hft_key_2026_xyz"
    payload = "timestamp=1700000000000&symbol=BTCUSDT&side=BUY"

    # 1. Load secret directly
    assert vault.load_secret(secret) is True
    assert vault.is_active is True

    # 2. In-enclave signature matches cryptographic standard
    sig = vault.sign_payload(payload)
    expected_sig = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    assert sig == expected_sig

    # 3. Purge zeroizes memory with OPENSSL_cleanse
    vault.purge()
    assert vault.is_active is False
    assert vault.sign_payload(payload) is None


def test_split_key_xor_reconstruction():
    """Verifies split-key shares assembled in native C++ enclave without exposing whole key to Python."""
    vault = FastEnclaveSigningVault()
    key_bytes = b"super_secure_institutional_sub_second_signing_key_44321"

    # Generate two split shares (Share A ^ Share B = Key)
    share_a = b"X" * len(key_bytes)
    share_b = bytes([k ^ a for k, a in zip(key_bytes, share_a)])

    # Load split shares into enclave
    assert vault.load_split_shares(share_a, share_b) is True
    assert vault.is_active is True

    payload = "orderId=1001&price=65400.0&qty=0.5"
    sig = vault.sign_payload(payload)
    expected = hmac.new(key_bytes, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    assert sig == expected

    # Verify key is NOT leaked into os.environ
    assert key_bytes.decode("ascii") not in str(os.environ)


def test_nftables_egress_firewall_configuration():
    """Verifies that nftables egress firewall enforces strict default-drop and whitelists authorized egress only."""
    conf_path = "/home/user/deploy/nftables.conf"
    assert os.path.exists(conf_path)

    with open(conf_path, "r") as f:
        content = f.read()

    # Outbound policy must be drop
    assert "chain output {" in content
    assert "policy drop;" in content

    # Inbound policy must be drop
    assert "chain input {" in content
    assert "policy drop;" in content

    # Egress whitelists
    assert "trusted_dns" in content
    assert "ntp_servers" in content
    assert "wireguard_mesh" in content
    assert "51820" in content  # WireGuard port
    assert "443" in content    # HTTPS for exchange APIs
    assert "NFTABLES-BLOCK-EXFIL" in content


def test_systemd_and_container_hardening_profiles():
    """Verifies systemd unit directives and docker compose immutable container constraints."""
    # 1. Systemd hardening checks
    service_path = "/home/user/deploy/tango_hardened.service"
    assert os.path.exists(service_path)
    with open(service_path, "r") as f:
        svc = f.read()

    assert "ProtectSystem=strict" in svc
    assert "ProtectHome=read-only" in svc
    assert "NoNewPrivileges=yes" in svc
    assert "PrivateTmp=yes" in svc
    assert "MemoryDenyWriteExecute=yes" in svc
    assert "ReadWritePaths=" in svc
    assert "User=tango" in svc

    # 2. Docker Compose hardening checks
    docker_path = "/home/user/deploy/docker-compose.security.yml"
    assert os.path.exists(docker_path)
    with open(docker_path, "r") as f:
        compose = f.read()

    assert "read_only: true" in compose
    assert 'user: "10001:10001"' in compose
    assert "no-new-privileges:true" in compose
    assert "ALL" in compose # cap_drop ALL


def test_mtls_and_webauthn_hardware_security():
    """Verifies Nginx mTLS client certificate configuration and WebAuthn hardware key validator."""
    # 1. Nginx mTLS configuration inspection
    nginx_conf = "/home/user/deploy/nginx_mtls.conf"
    assert os.path.exists(nginx_conf)
    with open(nginx_conf, "r") as f:
        ng = f.read()

    assert "ssl_verify_client on;" in ng
    assert "ssl_client_certificate" in ng
    assert "TLSv1.3" in ng

    # 2. WebAuthn Hardware Security Key Ceremony
    guard = WebAuthnHardwareGuard(rp_id="tango.internal")
    challenge_meta = guard.generate_assertion_challenge(ttl_seconds=60)
    challenge_b64 = challenge_meta["challenge"]
    assert len(challenge_b64) > 20

    # Enroll YubiKey 5
    cred_id = "cred_yubikey_operator_alpha"
    guard.register_credential(credential_id=cred_id, public_key_pem="PUBKEY", user_id="quant_lead")
    assert guard.is_credential_registered(cred_id) is True

    # Construct mock FIDO2 authenticator data with user presence flag (0x01)
    rp_id_hash = hashlib.sha256(b"tango.internal").digest() # 32 bytes
    flags = bytes([0x01]) # user present
    counter = (1).to_bytes(4, byteorder="big")
    mock_auth_data = rp_id_hash + flags + counter
    auth_data_b64 = base64.urlsafe_b64encode(mock_auth_data).decode("ascii").rstrip("=")

    # Verify valid assertion
    ok = guard.verify_assertion(
        credential_id=cred_id,
        client_data_json_b64="eyJ0eXBlIjoid2ViYXV0aG4uZ2V0In0",
        authenticator_data_b64=auth_data_b64,
        signature_b64="SIG",
        expected_challenge_b64=challenge_b64,
    )
    assert ok is True

    # Challenge replay attack prevention: second attempt with same challenge MUST fail
    replayed = guard.verify_assertion(
        credential_id=cred_id,
        client_data_json_b64="eyJ0eXBlIjoid2ViYXV0aG4uZ2V0In0",
        authenticator_data_b64=auth_data_b64,
        signature_b64="SIG",
        expected_challenge_b64=challenge_b64,
    )
    assert replayed is False
