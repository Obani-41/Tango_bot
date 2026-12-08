#!/usr/bin/env bash
# ==============================================================================
# TANGO HFT — ORACLE CLOUD FREE TIER (ARM64 / AMPERE A1) MASTER DEPLOYMENT SCRIPT
# Target: Ampere Altra / Neoverse N1 (aarch64), 4GB RAM, 200GB NVMe Block Volume
# Supported OS: Ubuntu 22.04/24.04 LTS (ARM64), Oracle Linux 8/9 (aarch64)
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "================================================================================"
echo "      TANGO HFT: ORACLE CLOUD (OCI) FREE TIER ARM64 PRODUCTION DEPLOYMENT       "
echo "================================================================================"

# 1. System Requirements & Architecture Audit
echo "[STEP 1/8] Verifying OCI Host Architecture & Hardware Resources..."
ARCH="$(uname -m)"
echo "  -> Architecture: ${ARCH}"
TOTAL_RAM_KB=$(grep MemTotal /proc/meminfo | awk '{print $2}')
TOTAL_RAM_MB=$((TOTAL_RAM_KB / 1024))
echo "  -> Detected RAM: ${TOTAL_RAM_MB} MB"
DISK_AVAIL_GB=$(df -BG "${ROOT_DIR}" | awk 'NR==2 {print $4}' | tr -d 'G')
echo "  -> Available Storage: ${DISK_AVAIL_GB} GB"

if [[ "${ARCH}" != "aarch64" && "${ARCH}" != "arm64" ]]; then
    echo "  [NOTICE] System is ${ARCH}. ARM64 cross-validation flags will be adapted for host."
else
    echo "  [PASS] Target Ampere A1 (aarch64) verified."
fi

# 2. Package Manager & Dependencies Installation
echo "[STEP 2/8] Installing Required System Toolchains & Build Packages..."
if command -v apt-get > /dev/null 2>&1; then
    sudo apt-get update -y
    sudo apt-get install -y \
        build-essential gcc g++ make git curl jq \
        python3 python3-dev python3-venv python3-pip \
        libssl-dev zlib1g-dev libnuma-dev zstd logrotate
elif command -v dnf > /dev/null 2>&1; then
    sudo dnf groupinstall -y "Development Tools"
    sudo dnf install -y \
        gcc-c++ python3-devel python3-pip git curl jq \
        openssl-devel zlib-devel numactl-devel zstd logrotate
fi
echo "  [PASS] Toolchains installed."

# 3. Kernel, Memory & Storage Sysctl Optimization
echo "[STEP 3/8] Executing OCI Low-Latency Kernel, 8GB Swap & NVMe Tuner..."
if [ -f "${SCRIPT_DIR}/tune_oracle_arm_vm.sh" ]; then
    sudo "${SCRIPT_DIR}/tune_oracle_arm_vm.sh"
else
    echo "  [WARN] tune_oracle_arm_vm.sh not found, skipping."
fi

# 4. Storage & Directory Hierarchy Creation
echo "[STEP 4/8] Initializing High-Performance Storage & Directory Structure..."
mkdir -p "${ROOT_DIR}/tango/logs"
mkdir -p "${ROOT_DIR}/tango/storage"
mkdir -p "${ROOT_DIR}/tango/audit"
mkdir -p "${ROOT_DIR}/tango/redis"
chmod 750 "${ROOT_DIR}/tango/logs" "${ROOT_DIR}/tango/storage" "${ROOT_DIR}/tango/audit"
echo "  [PASS] Directory hierarchy initialized."

# 5. Virtual Environment Setup & Python Dependencies
echo "[STEP 5/8] Setting Up Python 3 Virtual Environment & Quant Dependencies..."
VENV_DIR="${ROOT_DIR}/.venv"
if [ ! -d "${VENV_DIR}" ]; then
    python3 -m venv "${VENV_DIR}"
fi
"${VENV_DIR}/bin/pip" install --upgrade pip setuptools wheel
"${VENV_DIR}/bin/pip" install -r "${ROOT_DIR}/requirements.txt"
echo "  [PASS] Python environment provisioned."

# 6. Compiling ARM64 Native C++23 HFT Engine
echo "[STEP 6/8] Compiling Tango C++23 HFT Engine (Ampere Neoverse N1 Optimized)..."
export CXX="g++"
export CC="gcc"
"${SCRIPT_DIR}/build_c_extensions.sh"
echo "  [PASS] Native ARM64 C++ acceleration libraries compiled successfully."

# 7. Pre-Flight Verification & Institutional Sign-Off Tests
echo "[STEP 7/8] Running Pre-Flight Hot-Path & Boundary Verification Suite..."
export PYTHONPATH="${ROOT_DIR}"
export TANGO_VPS_BUDGET=20
export TANGO_PROFILE=oracle_arm_4gb
"${VENV_DIR}/bin/pytest" "${ROOT_DIR}/tango/tests/test_institutional_hotpath_verification.py" -q
echo "  [PASS] Hot-path C++ binary & boundary verification tests passed 100%."

# 8. Systemd Service Installation & Auto-Start Configuration
echo "[STEP 8/8] Installing Systemd Service for Unattended Auto-Restart..."
CURRENT_USER="$(id -un)"
CURRENT_GROUP="$(id -gn)"
SERVICE_SRC="${SCRIPT_DIR}/tango-oracle-arm.service"
SERVICE_DEST="/etc/systemd/system/tango.service"

if [ -f "${SERVICE_SRC}" ]; then
    sudo sed -e "s|User=user|User=${CURRENT_USER}|g" \
             -e "s|Group=user|Group=${CURRENT_GROUP}|g" \
             -e "s|WorkingDirectory=/home/user|WorkingDirectory=${ROOT_DIR}|g" \
             -e "s|Environment=\"PYTHONPATH=/home/user\"|Environment=\"PYTHONPATH=${ROOT_DIR}\"|g" \
             -e "s|/usr/local/bin/python3|${VENV_DIR}/bin/python|g" \
             -e "s|/home/user|${ROOT_DIR}|g" \
             "${SERVICE_SRC}" | sudo tee "${SERVICE_DEST}" > /dev/null

    # Setup logrotate
    if [ -f "${SCRIPT_DIR}/tango_logrotate.conf" ]; then
        sudo sed -e "s|/home/user|${ROOT_DIR}|g" \
                 -e "s|user user|${CURRENT_USER} ${CURRENT_GROUP}|g" \
                 "${SCRIPT_DIR}/tango_logrotate.conf" | sudo tee /etc/logrotate.d/tango > /dev/null
    fi

    sudo systemctl daemon-reload
    sudo systemctl enable tango.service
    echo "  [PASS] Systemd service 'tango.service' installed and enabled on boot."
fi

echo "================================================================================"
echo "          ORACLE CLOUD ARM64 PRODUCTION DEPLOYMENT SUCCESSFUL!                  "
echo "================================================================================"
echo "To start the Tango engine service now:"
echo "    sudo systemctl start tango"
echo ""
echo "To monitor live logs in real time:"
echo "    journalctl -u tango -f"
echo "    tail -f ${ROOT_DIR}/tango/logs/engine.log"
echo ""
echo "To access the institutional dashboard:"
echo "    http://<ORACLE_VM_PUBLIC_IP>:8000"
echo "================================================================================"
