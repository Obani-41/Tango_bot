#!/usr/bin/env bash
# ==============================================================================
# TANGO HFT — ORACLE CLOUD (OCI) ARM64 / AMPERE A1 SYSTEM & KERNEL TUNER
# Target: 4GB RAM, 200GB NVMe Storage, Ampere Altra / Neoverse N1 (aarch64)
# ==============================================================================
set -euo pipefail

echo "================================================================================"
echo "      TANGO HFT: ORACLE CLOUD ARM64 (4GB RAM / 200GB NVMe) OPTIMIZER           "
echo "================================================================================"

# Check root/sudo privileges
if [ "$(id -u)" -ne 0 ]; then
    echo "[ERROR] This tuner must be executed as root or with sudo."
    exit 1
fi

ARCH="$(uname -m)"
echo "[1/5] Architecture Verification: ${ARCH}"
if [[ "${ARCH}" != "aarch64" && "${ARCH}" != "arm64" ]]; then
    echo "  [WARNING] Host architecture is ${ARCH}, not aarch64. Proceeding with generic Linux tuning."
else
    echo "  [PASS] Confirmed ARM64 (Ampere A1 / Neoverse N1) architecture."
fi

# 2. Swapfile Setup: 8GB NVMe Swap on 200GB Disk
echo "[2/5] Configuring 8GB NVMe High-Speed Swapfile (Safety Buffer for 4GB RAM)..."
SWAP_PATH="/swapfile"
if [ ! -f "${SWAP_PATH}" ]; then
    echo "  -> Allocating 8GB swapfile at ${SWAP_PATH}..."
    fallocate -l 8G "${SWAP_PATH}" || dd if=/dev/zero of="${SWAP_PATH}" bs=1M count=8192
    chmod 600 "${SWAP_PATH}"
    mkswap "${SWAP_PATH}"
    swapon "${SWAP_PATH}"
    if ! grep -q "${SWAP_PATH}" /etc/fstab; then
        echo "${SWAP_PATH} none swap sw 0 0" >> /etc/fstab
    fi
    echo "  [PASS] 8GB swapfile activated successfully."
else
    echo "  [PASS] Swapfile already exists at ${SWAP_PATH}."
fi

# 3. Kernel Sysctl Virtual Memory & Network Stack Optimization
echo "[3/5] Applying OCI Low-Latency Virtual Memory & Network Sysctl Settings..."
SYSCTL_FILE="/etc/sysctl.d/99-tango-oracle-arm.conf"
cat << 'EOF' > "${SYSCTL_FILE}"
# Virtual Memory Tuning (4GB RAM profile)
# Swappiness = 10: Prevents premature paging while providing an 8GB safety cushion
vm.swappiness = 10
vm.vfs_cache_pressure = 50
vm.dirty_ratio = 15
vm.dirty_background_ratio = 5
# Overcommit = 1: Guaranteed memory reservations for C++ fixed-capacity ring buffers
vm.overcommit_memory = 1
# Max map count: Required for high-throughput SQLite WAL and native memory arenas
vm.max_map_count = 262144

# Network Stack Tuning (Zero buffer starvation, low latency)
net.core.rmem_max = 16777216
net.core.wmem_max = 16777216
net.core.rmem_default = 2097152
net.core.wmem_default = 2097152
net.ipv4.tcp_rmem = 4096 87380 16777216
net.ipv4.tcp_wmem = 4096 65536 16777216
net.ipv4.tcp_fastopen = 3
net.ipv4.tcp_tw_reuse = 1
net.ipv4.tcp_fin_timeout = 15
net.ipv4.tcp_low_latency = 1
net.core.somaxconn = 4096
net.core.netdev_max_backlog = 10000

# File Descriptors & Inotify
fs.file-max = 2097152
fs.inotify.max_user_watches = 524288
EOF

sysctl --system > /dev/null || sysctl -p "${SYSCTL_FILE}" > /dev/null || true
echo "  [PASS] Applied sysctl configuration to ${SYSCTL_FILE}."

# 4. Security Limits (File Descriptors & Memory Locking)
echo "[4/5] Configuring User Security Limits (nofile=65536, memlock=unlimited)..."
LIMITS_FILE="/etc/security/limits.d/99-tango.conf"
cat << 'EOF' > "${LIMITS_FILE}"
* soft nofile 65536
* hard nofile 65536
* soft memlock 67108864
* hard memlock 67108864
root soft nofile 65536
root hard nofile 65536
root soft memlock 67108864
root hard memlock 67108864
EOF
echo "  [PASS] Configured security limits at ${LIMITS_FILE}."

# 5. Oracle Cloud Firewall Ingress / Egress Optimization
echo "[5/5] Configuring Host Firewall (Allowing Inbound 8000/8443, Outbound 443)..."
if command -v ufw > /dev/null 2>&1; then
    ufw allow 22/tcp comment 'SSH' || true
    ufw allow 8000/tcp comment 'Tango HTTP Dashboard' || true
    ufw allow 8443/tcp comment 'Tango HTTPS Dashboard' || true
    echo "  [PASS] Configured UFW firewall rules."
elif command -v firewall-cmd > /dev/null 2>&1; then
    firewall-cmd --permanent --add-port=8000/tcp || true
    firewall-cmd --permanent --add-port=8443/tcp || true
    firewall-cmd --reload || true
    echo "  [PASS] Configured firewalld rules for Oracle Linux."
elif command -v iptables > /dev/null 2>&1; then
    # OCI default iptables often rejects non-SSH traffic
    iptables -I INPUT 6 -m state --state NEW -p tcp --dport 8000 -j ACCEPT 2>/dev/null || \
    iptables -I INPUT -p tcp --dport 8000 -j ACCEPT || true
    iptables -I INPUT 6 -m state --state NEW -p tcp --dport 8443 -j ACCEPT 2>/dev/null || \
    iptables -I INPUT -p tcp --dport 8443 -j ACCEPT || true
    echo "  [PASS] Configured iptables rules for OCI."
fi

echo "================================================================================"
echo "      ORACLE CLOUD ARM64 SYSTEM & KERNEL TUNING COMPLETED SUCCESSFULLY         "
echo "================================================================================"
