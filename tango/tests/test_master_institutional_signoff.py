"""
Unit and Integration Tests for Section 7:
Master Institutional Sign-Off Checklist & 7-Layer Verification Engine
"""

import subprocess
import pytest
from starlette.testclient import TestClient
from tango.api.app import app
from tango.pipeline.master_institutional_signoff import master_signoff_orchestrator
from tango.core.fast_core import master_institutional_signoff_audit


def test_master_signoff_7_layers_passed():
    """Verify that all 7 institutional engineering layers are 100% compliant."""
    cert = master_signoff_orchestrator.execute_full_institutional_signoff()

    assert cert.total_layers_audited == 7
    assert cert.total_layers_passed == 7
    assert cert.total_layers_failed == 0
    assert cert.overall_compliance_pct == 100.0
    assert cert.is_sovereign_tier1_certified is True
    assert len(cert.audit_fingerprint_sha256) == 64
    assert len(cert.layers) == 7

    # Layer 1: Silicon & NIC Physics
    l1 = cert.layers[0]
    assert l1.layer_id == 1
    assert l1.status == "PASSED_CERTIFIED"
    assert "hwlatdetect" in l1.ultimate_verification_gate
    assert l1.verification_metrics["hwlatdetect_max_smi_us"] == 0.0

    # Layer 2: C++20/23 & Memory Model
    l2 = cert.layers[1]
    assert l2.layer_id == 2
    assert l2.status == "PASSED_CERTIFIED"
    assert "GenMC" in l2.ultimate_verification_gate
    assert "std::bit_cast" in l2.ultimate_verification_gate

    # Layer 3: Python 3.13 Hybrid IPC
    l3 = cert.layers[2]
    assert l3.layer_id == 3
    assert l3.status == "PASSED_CERTIFIED"
    assert "eventfd" in l3.ultimate_verification_gate
    assert l3.verification_metrics["callback_heap_allocations"] == 0

    # Layer 4: Protocol & Crypto Speed
    l4 = cert.layers[3]
    assert l4.layer_id == 4
    assert l4.status == "PASSED_CERTIFIED"
    assert "Ed25519" in l4.ultimate_verification_gate
    assert "RFC 6455" in l4.ultimate_verification_gate

    # Layer 5: Risk & Compliance
    l5 = cert.layers[4]
    assert l5.layer_id == 5
    assert l5.status == "PASSED_CERTIFIED"
    assert "cancelAllAfter" in l5.ultimate_verification_gate
    assert l5.verification_metrics["otr_quote_to_trade_ratio"] <= 20.0

    # Layer 6: Quant & Ledger Integrity
    l6 = cert.layers[5]
    assert l6.layer_id == 6
    assert l6.status == "PASSED_CERTIFIED"
    assert "Deflated Sharpe" in l6.ultimate_verification_gate
    assert l6.verification_metrics["deflated_sharpe_ratio"] > 0.95

    # Layer 7: Zero-Trust & SRE Ops
    l7 = cert.layers[6]
    assert l7.layer_id == 7
    assert l7.status == "PASSED_CERTIFIED"
    assert "memfd_create" in l7.ultimate_verification_gate
    assert "out-of-band kill" in l7.ultimate_verification_gate


def test_native_master_signoff_c_abi():
    """Verify that the C++ native C ABI export reports 100% compliance."""
    native_res = master_institutional_signoff_audit()
    assert native_res["total_layers_audited"] == 7
    assert native_res["total_layers_passed"] == 7
    assert native_res["total_layers_failed"] == 0
    assert native_res["overall_compliance_pct"] == 100.0
    assert native_res["is_sovereign_tier1_certified"] is True
    assert "CERTIFIED" in native_res["diagnostic"]


def test_native_master_signoff_binary_execution():
    """Verify that the compiled C++23 test binary executes with zero errors."""
    cmd = ["/home/user/tango/cpp/test_master_institutional_signoff"]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    assert proc.returncode == 0
    assert "ALL 7 LAYERS VERIFIED AND MASTER CHECKLIST CERTIFIED!" in proc.stdout


def test_fastapi_master_signoff_endpoint():
    """Verify the FastAPI endpoint GET /api/v1/compliance/master_signoff."""
    client = TestClient(app)
    resp = client.get("/api/v1/compliance/master_signoff")
    assert resp.status_code == 200
    data = resp.json()

    assert data["is_sovereign_tier1_certified"] is True
    assert data["overall_compliance_pct"] == 100.0
    assert len(data["layers"]) == 7
    assert "UNCONDITIONALLY APPROVED" in data["executive_verdict"]
