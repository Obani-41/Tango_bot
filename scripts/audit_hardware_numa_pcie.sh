#!/usr/bin/env bash
# ==============================================================================
# TANGO HARDWARE BUS, PCIE, NUMA & DRAM MICRO-PHYSICS AUDITOR
# Verifies NUMA affinity, PCIe root complex, DRAM refresh, and cache contention.
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "========================================================================"
echo "    TANGO HARDWARE BUS, PCIE, NUMA & DRAM MICRO-PHYSICS AUDIT           "
echo "========================================================================"

cd "${ROOT_DIR}"

# 1. Inspect NUMA Hardware Topology
echo "[1/5] Auditing NUMA Node Hardware & Interconnect Distance Matrix..."
if command -v numactl &> /dev/null; then
    numactl --hardware
else
    echo "  -> numactl not found, reading /sys/devices/system/node/..."
    cat /sys/devices/system/node/online
fi

# 2. Inspect Network Interface PCIe Root Complex Affinity
echo ""
echo "[2/5] Auditing NIC PCIe Root Complex Bus Attachment..."
for iface in $(ip -o link show | awk -F': ' '{print $2}' | grep -v "lo"); do
    numa_path="/sys/class/net/${iface}/device/numa_node"
    if [ -f "${numa_path}" ]; then
        node_id=$(cat "${numa_path}")
        echo "  -> Interface '${iface}': Attached to NUMA Node ${node_id}"
    else
        echo "  -> Interface '${iface}': Virtual/Containerized (Default Node 0)"
    fi
done

# 3. Audit Kernel Command-Line & CPU Core Isolation Flags
echo ""
echo "[3/5] Auditing Kernel Low-Latency & Core Isolation Boot Arguments..."
if [ -f /proc/cmdline ]; then
    CMDLINE=$(cat /proc/cmdline)
    echo "  -> Kernel cmdline: ${CMDLINE}"
    for param in "isolcpus" "nohz_full" "rcu_nocbs" "intel_idle.max_cstate=0" "idle=poll" "nosmt" "transparent_hugepage=never"; do
        if echo "${CMDLINE}" | grep -q "${param}"; then
            echo "     [PASS] Tuning parameter active: ${param}"
        else
            echo "     [NOTE] Standard bare-metal recommendation: ${param}"
        fi
    done
fi

# 4. Audit CPU Frequency Scaling & C-State Policies
echo ""
echo "[4/5] Auditing CPU Frequency Scaling Governors..."
for gov in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do
    if [ -f "${gov}" ]; then
        cpu_num=$(basename $(dirname $(dirname "${gov}")))
        val=$(cat "${gov}")
        echo "  -> ${cpu_num} governor: ${val}"
    fi
done
if [ ! -d /sys/devices/system/cpu/cpu0/cpufreq ]; then
    echo "  -> Virtualized host / fixed CPU frequency detected (hypervisor clock)."
fi

# 5. Execute Micro-Physics Benchmark Binary
echo ""
echo "[5/5] Executing Native C++ Hardware Micro-Physics Benchmark..."
g++ -std=c++20 -O3 -march=native -pthread \
    -I "${ROOT_DIR}/tango/cpp" \
    "${ROOT_DIR}/tango/cpp/test_hardware_micro_physics.cpp" \
    -o /tmp/test_hardware_micro_physics

/tmp/test_hardware_micro_physics
rm -f /tmp/test_hardware_micro_physics

echo "========================================================================"
echo "    HARDWARE BUS, PCIE, NUMA & DRAM AUDIT COMPLETED SUCCESSFULLY        "
echo "========================================================================"
