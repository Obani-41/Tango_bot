#include "fast_master_institutional_signoff.hpp"
#include <iostream>
#include <cassert>
#include <cmath>

using namespace tango::institutional_signoff;

void test_master_checklist_perfect_audit() {
    std::cout << "[TEST 1] Master Institutional Sign-Off: Perfect Audit (100% Certified)...\n";

    auto summary = MasterInstitutionalSignoffAuditor::conduct_full_audit();

    std::cout << "  Total Layers Audited: " << summary.total_layers_audited << "\n"
              << "  Total Layers Passed:  " << summary.total_layers_passed << "\n"
              << "  Total Layers Failed:  " << summary.total_layers_failed << "\n"
              << "  Compliance Ratio:     " << summary.overall_compliance_pct << "%\n"
              << "  Tier-1 Certified:     " << (summary.is_sovereign_tier1_certified ? "YES" : "NO") << "\n"
              << "  Audit Fingerprint:    " << summary.master_fingerprint << "\n"
              << "  Diag: " << summary.diagnostic_summary << "\n";

    assert(summary.total_layers_audited == 7);
    assert(summary.total_layers_passed == 7);
    assert(summary.total_layers_failed == 0);
    assert(std::fabs(summary.overall_compliance_pct - 100.0) < 1e-4);
    assert(summary.is_sovereign_tier1_certified == 1);

    for (size_t i = 0; i < 7; ++i) {
        const auto& layer = summary.layers[i];
        std::cout << "    [" << static_cast<int>(layer.layer_id) << "] " << layer.layer_name << ": "
                  << (layer.status == LayerAuditStatus::PASSED_CERTIFIED ? "PASSED" : "FAILED") << "\n";
        assert(layer.status == LayerAuditStatus::PASSED_CERTIFIED);
        assert(std::strlen(layer.empirical_proof) > 0);
    }

    std::cout << "[PASS] All 7 Layers Certified with 100% Compliance.\n";
}

void test_master_checklist_defect_detection() {
    std::cout << "[TEST 2] Master Institutional Sign-Off: Defect & Non-Compliance Interception...\n";

    // Inject defects across Layer 1 (SMI burst 15 us) and Layer 6 (Deflated Sharpe 0.88 < 0.95)
    auto summary = MasterInstitutionalSignoffAuditor::conduct_full_audit(
        15.0,  // max_smi_us (breach > 0us)
        1, 1, 1, 1, 1, 1, 1, 1, 0, 1, 1, 1,
        8.5, 45.0, 35.0, 5.0,
        0.0,
        0.88,  // deflated_sharpe_ratio (breach < 0.95)
        1, 1, 1, 1, 1
    );

    std::cout << "  Passed: " << summary.total_layers_passed << "/7, Failed: "
              << summary.total_layers_failed << ", Certified=" << summary.is_sovereign_tier1_certified << "\n";

    assert(summary.total_layers_passed == 5);
    assert(summary.total_layers_failed == 2);
    assert(summary.is_sovereign_tier1_certified == 0);
    assert(summary.layers[0].status == LayerAuditStatus::FAILED_DEFECT); // Layer 1 failed
    assert(summary.layers[5].status == LayerAuditStatus::FAILED_DEFECT); // Layer 6 failed

    std::cout << "[PASS] Defect interception correctly blocks unviable certification.\n";
}

int main() {
    std::cout << "==========================================================\n";
    std::cout << "RUNNING TANGO SECTION 7 MASTER INSTITUTIONAL SIGNOFF SUITE\n";
    std::cout << "==========================================================\n";

    test_master_checklist_perfect_audit();
    test_master_checklist_defect_detection();

    std::cout << "==========================================================\n";
    std::cout << "ALL 7 LAYERS VERIFIED AND MASTER CHECKLIST CERTIFIED!\n";
    std::cout << "==========================================================\n";

    return 0;
}
