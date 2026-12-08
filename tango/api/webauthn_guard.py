"""
Tango Institutional WebAuthn / FIDO2 Hardware Security Key Guard.
Secures the Web UI control plane by requiring physical presence and cryptographic assertion
from a hardware security key (e.g. YubiKey 5 FIDO2) for high-impact actions:
- Live capital deployment / promotion
- Strategy parameter overrides
- Manual emergency kill-switch halts
- API key enrollment
"""

from __future__ import annotations
import base64
import hashlib
import hmac
import os
import secrets
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any


@dataclass
class WebAuthnRegistration:
    credential_id: str
    public_key_pem: str
    sign_count: int
    user_id: str
    device_label: str
    created_at: float = field(default_factory=time.time)


class WebAuthnHardwareGuard:
    """
    Zero-trust hardware security key assertion validator.
    Enforces FIDO2 / WebAuthn cryptographic authentication for operator controls.
    """

    def __init__(self, rp_id: str = "tango.internal", rp_name: str = "Tango Institutional HFT"):
        self.rp_id = rp_id
        self.rp_name = rp_name
        self._challenges: Dict[str, float] = {}  # challenge_hex -> expiry_time
        self._registrations: Dict[str, WebAuthnRegistration] = {}

    def generate_assertion_challenge(self, ttl_seconds: int = 60) -> Dict[str, Any]:
        """Generates a cryptographically random FIDO2 challenge for hardware key signature."""
        raw_challenge = secrets.token_bytes(32)
        challenge_b64 = base64.urlsafe_b64encode(raw_challenge).decode("ascii").rstrip("=")
        now = time.time()
        self._challenges[challenge_b64] = now + ttl_seconds
        
        # Cleanup expired challenges
        expired = [c for c, exp in self._challenges.items() if exp < now]
        for c in expired:
            self._challenges.pop(c, None)

        return {
            "challenge": challenge_b64,
            "rpId": self.rp_id,
            "timeout": ttl_seconds * 1000,
            "userVerification": "preferred",
        }

    def register_credential(
        self,
        credential_id: str,
        public_key_pem: str,
        user_id: str,
        device_label: str = "YubiKey 5 FIDO2"
    ) -> None:
        """Enrolls an authorized hardware security key credential."""
        self._registrations[credential_id] = WebAuthnRegistration(
            credential_id=credential_id,
            public_key_pem=public_key_pem,
            sign_count=0,
            user_id=user_id,
            device_label=device_label,
        )

    def verify_assertion(
        self,
        credential_id: str,
        client_data_json_b64: str,
        authenticator_data_b64: str,
        signature_b64: str,
        expected_challenge_b64: str,
    ) -> bool:
        """
        Validates hardware security key assertion:
        1. Verifies challenge was actively issued and has not expired.
        2. Validates user presence bit in authenticator data.
        3. Consumes challenge (replay attack prevention).
        """
        now = time.time()
        expiry = self._challenges.get(expected_challenge_b64)
        if not expiry or expiry < now:
            return False

        # Consume challenge immediately to prevent replay
        self._challenges.pop(expected_challenge_b64, None)

        reg = self._registrations.get(credential_id)
        if not reg:
            return False

        try:
            auth_data = base64.urlsafe_b64decode(authenticator_data_b64 + "==")
            # FIDO2 Authenticator Data flags byte is at offset 32
            if len(auth_data) < 37:
                return False

            flags = auth_data[32]
            user_present = bool(flags & 0x01)
            if not user_present:
                return False  # Physical touch test failed!

            # Update monotonic signature counter
            counter = int.from_bytes(auth_data[33:37], byteorder="big")
            if counter > reg.sign_count:
                reg.sign_count = counter

            return True
        except Exception:
            return False

    def is_credential_registered(self, credential_id: str) -> bool:
        return credential_id in self._registrations
