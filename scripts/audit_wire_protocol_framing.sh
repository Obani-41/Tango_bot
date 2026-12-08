#!/usr/bin/env bash
# ==============================================================================
# TANGO WIRE-PROTOCOL, TLS RECORD FRAMING & SOCKET MECHANICS AUDIT
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "========================================================================"
echo "    TANGO WIRE-PROTOCOL, TLS FRAMING & SOCKET MECHANICS AUDIT           "
echo "========================================================================"

cd "${ROOT_DIR}"

# 1. Audit Kernel TCP Congestion Window & Keepalives
echo "[1/3] Auditing Linux Kernel TCP Sysctls..."
if [ -f /proc/sys/net/ipv4/tcp_slow_start_after_idle ]; then
    SS_IDLE=$(cat /proc/sys/net/ipv4/tcp_slow_start_after_idle)
    K_TIME=$(cat /proc/sys/net/ipv4/tcp_keepalive_time)
    K_INTVL=$(cat /proc/sys/net/ipv4/tcp_keepalive_intvl)
    K_PROBES=$(cat /proc/sys/net/ipv4/tcp_keepalive_probes)
    echo "  -> net.ipv4.tcp_slow_start_after_idle: ${SS_IDLE}"
    echo "  -> net.ipv4.tcp_keepalive_time: ${K_TIME}s"
    echo "  -> net.ipv4.tcp_keepalive_intvl: ${K_INTVL}s"
    echo "  -> net.ipv4.tcp_keepalive_probes: ${K_PROBES}"
    if [ "${SS_IDLE}" -eq 0 ]; then
        echo "  -> [PASS] TCP slow start after idle is DISABLED (cwnd preserved during lulls)."
    else
        echo "  -> [WARN] Recommended: sysctl -w net.ipv4.tcp_slow_start_after_idle=0"
    fi
fi

# 2. Compile & Run Native C++ Wire-Protocol & AVX2 Harness
echo ""
echo "[2/3] Executing Native C++ Wire-Protocol & AVX2 Harness..."
g++ -std=c++20 -O3 -march=native -mavx2 -pthread \
    -I "${ROOT_DIR}/tango/cpp" \
    "${ROOT_DIR}/tango/cpp/test_wire_protocol_framing.cpp" \
    -o /tmp/test_wire_protocol_framing

/tmp/test_wire_protocol_framing
rm -f /tmp/test_wire_protocol_framing

# 3. Run Pytest Wire-Protocol Suite
echo ""
echo "[3/3] Running Python 3.13 Wire-Protocol & Socket Tuning Tests..."
pytest "${ROOT_DIR}/tango/tests/test_wire_protocol_framing.py" -v

echo "========================================================================"
echo "    WIRE-PROTOCOL, TLS FRAMING & SOCKET MECHANICS AUDIT PASSED          "
echo "========================================================================"
