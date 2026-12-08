# Production Deployment Guide: Oracle Cloud Infrastructure (OCI) ARM64
## Target Profile: Ampere Altra A1 (aarch64), 4GB RAM, 200GB NVMe Block Storage

---

## 1. Executive Summary & Hardware Topology

Tango HFT is engineered for institutional-grade reliability, ultra-low latency, and microsecond-level execution. This guide details the complete production deployment procedure on **Oracle Cloud Infrastructure (OCI) Always Free Tier** utilizing:
- **Processor**: Ampere Altra ARM64 Neoverse N1 (`VM.Standard.A1.Flex`, 1–4 OCPUs, ARMv8.2-A with Crypto & CRC32 extensions).
- **Physical RAM Budget**: **4.0 GB**.
- **Block Storage**: **200.0 GB NVMe** (high-performance boot volume).
- **Operating System**: Ubuntu 22.04 / 24.04 LTS (ARM64) or Oracle Linux 8 / 9 (`aarch64`).

---

## 2. Resource Allocation & 4GB RAM Budgeting Breakdown

Operating a high-frequency quant engine within a strict 4.0 GB RAM footprint requires disciplined memory segregation. The table below delineates the memory allocation across the subsystem stack:

| Subsystem Component | Memory Budget | Strategy & Enforcement Mechanism |
| :--- | :--- | :--- |
| **Linux Kernel & OS Buffers** | ~400 MB | Clean slab reclamation (`vfs_cache_pressure = 50`), network ring buffer allocations. |
| **Python 3.13 Runtime & Event Loop** | ~140 MB | Asyncio (`uvloop`), minimal garbage collection overhead via generational tuning. |
| **C++23 Native HFT Shared Engine** | ~180 MB | Lock-free SPSC queues, fixed-capacity ring buffers, SoA order books, seqlock snapshots. |
| **SQLite WAL In-Memory Cache** | 64 MB | Strictly capped via `PRAGMA cache_size = -64000;`. |
| **SQLite MMAP Page Cache** | 256 MB | Fast zero-copy memory-mapped reads bounded via `PRAGMA mmap_size = 268435456;`. |
| **Safety & Volatility Buffer** | ~1,400 MB | Working capital for concurrent WebSocket connections, order bursts, and backtesting. |
| **Systemd Hard Enforcement Cap** | **3,200 MB** | `MemoryMax=3200M`, `MemoryHigh=2800M` via Linux cgroups v2. |
| **NVMe High-Speed Swap Cushion** | **8,192 MB** | 8 GB swapfile at `/swapfile` with `vm.swappiness = 10` (safety against Linux OOM killer). |

---

## 3. Storage Architecture & 200GB NVMe Utilization

The 200 GB NVMe block storage volume is partitioned and managed according to institutional retention standards:

```text
/home/user/
├── tango/
│   ├── storage/             # [Target: 20 GB] SQLite WAL database (tango_store.db) + MMAP
│   ├── logs/                # [Target: 30 GB] Structured JSONL event logs + engine logs
│   ├── audit/               # [Target: 10 GB] Cryptographic audit trail & WAL provenance
│   ├── redis/               # [Target:  5 GB] Ephemeral state cache snapshots
│   └── backups/             # [Target: 40 GB] Daily compressed SQLite VACUUM snapshots
├── /swapfile                # [Target:  8 GB] Emergency swap partition
└── Available Free Headroom  # [Target: 87 GB] Dynamic headroom for tick data & market feeds
```

### Automated Maintenance Policies:
1. **SQLite WAL Compaction**: Automatic checkpointing occurs every 1,000 pages (`PRAGMA wal_autocheckpoint = 1000;`). Periodic vacuum and compaction truncate the WAL journal to maintain sub-millisecond query performance.
2. **Log Rotation (`logrotate`)**: Managed by `/etc/logrotate.d/tango`. Logs are rotated daily or upon reaching 200MB, compressed with high-ratio Zstandard (`zstd -19 --rm`), and retained for 90 days.

---

## 4. ARM64 Silicon & Micro-Architectural Tuning

Unlike x86_64, the Ampere Altra Neoverse N1 processor uses the ARMv8.2-A architecture. The Tango engine utilizes native ARM64 optimizations:

1. **Hardware Nanosecond Timekeeping**:
   Direct assembly access to ARM64 Virtual Counter register `cntvct_el0` delivers sub-3-nanosecond serialized reads without system call overhead:
   ```cpp
   uint64_t val;
   asm volatile("isb" ::: "memory");
   asm volatile("mrs %0, cntvct_el0" : "=r"(val));
   ```
2. **NEON Vectorized Data Paths**:
   SIMD operations (such as WebSocket frame masking and price comparisons) utilize 128-bit NEON vector instructions (`vld1q_u8`, `vst1q_u8`, `veorq_u32`).
3. **Denormal Flush-to-Zero (FZ)**:
   The Floating-Point Control Register (FPCR) has bit 24 set to flush denormals to zero, eliminating microcode exception traps during low-spread price math:
   ```cpp
   uint64_t fpcr;
   asm volatile("mrs %0, fpcr" : "=r"(fpcr));
   fpcr |= (1ULL << 24);
   asm volatile("msr fpcr, %0" :: "r"(fpcr));
   ```
4. **Physical Core Isolation**:
   Ampere A1 cores are 100% physical execution cores with zero Simultaneous Multi-Threading (SMT/hyperthreading). There is zero noisy-neighbor cache contention between threads. The engine isolates core 0 for network/telemetry and core 1–3 for trade execution.

---

## 5. Step-by-Step Production Deployment Procedure

### Step 5.1: Provisioning the OCI Instance
1. In the Oracle Cloud Console, navigate to **Compute > Instances > Create Instance**.
2. **Image**: Ubuntu 22.04/24.04 LTS (Canonical) or Oracle Linux 9.
3. **Shape**: Select **Ampere (ARM)** > `VM.Standard.A1.Flex`.
   - **OCPUs**: 2 to 4 cores.
   - **Memory**: Set to **4 GB** (or up to 24 GB if allocating the full Always Free allowance).
4. **Boot Volume**: Specify **200 GB** custom boot volume size and set Performance to **High Performance (30–60 VPU/GB)**.
5. Upload your SSH Public Key and click **Create**.

### Step 5.2: Configuring OCI Security Lists (Firewall)
In the OCI Console, navigate to your instance's **Virtual Cloud Network (VCN)** > **Security Lists**:
- **Ingress Rule 1**: Source: `0.0.0.0/0`, IP Protocol: `TCP`, Destination Port: `8000` (Tango HTTP Dashboard).
- **Ingress Rule 2 (Optional)**: Source: `0.0.0.0/0`, IP Protocol: `TCP`, Destination Port: `8443` (Tango HTTPS Dashboard).
- **Ingress Rule 3**: Destination Port: `22` (SSH Access).
- **Egress Rule**: All Protocols, Destination: `0.0.0.0/0` (Allows outbound WebSocket/REST connections to Binance, OKX, Bybit, Deribit).

---

### Step 5.3: Automated One-Click Installation
SSH into your provisioned ARM64 instance:
```bash
ssh -i /path/to/key.pem ubuntu@<ORACLE_VM_PUBLIC_IP>
```

Clone the repository and execute the master deployment script:
```bash
git clone https://github.com/your-org/tango-hft.git /home/ubuntu/tango
cd /home/ubuntu/tango

# Make deployment scripts executable
chmod +x scripts/*.sh

# Run the master automated deployment script
sudo ./scripts/deploy_oracle_arm.sh
```

---

## 6. What the Deployment Script Automates

When `./scripts/deploy_oracle_arm.sh` executes, it performs the following verified operations:

1. **Hardware Verification**: Checks CPU architecture (`aarch64`), RAM capacity (4GB profile), and disk availability.
2. **Toolchain Installation**: Installs `build-essential`, `g++`, `gcc`, `python3-dev`, `python3-venv`, `libssl-dev`, `zlib1g-dev`, `libnuma-dev`, `zstd`, `curl`, `jq`, and `logrotate`.
3. **Virtual Memory & Swap Configuration**:
   - Provisions an **8 GB high-speed NVMe swapfile** (`/swapfile`).
   - Appends mount entry to `/etc/fstab` for reboot persistence.
   - Sets `vm.swappiness = 10` (RAM-first policy).
4. **Kernel & Network Sysctl Tuning**:
   - Applies `/etc/sysctl.d/99-tango-oracle-arm.conf` with 16MB socket buffers, TCP FastOpen, and overcommit memory rules.
5. **Host OS Firewall Optimization**:
   - Updates `iptables` / `ufw` / `firewalld` to permit incoming traffic on port 8000/8443 while enforcing strict stateful inspection.
6. **Python Environment Setup**:
   - Builds isolated Python `.venv` and installs all dependencies (`fastapi`, `uvicorn`, `websockets`, `orjson`, etc.).
7. **Native ARM64 C++ Compilation**:
   - Compiles `libfast_hft.so` and `fast_hft.so` using `g++ -std=c++23 -O3 -march=armv8.2-a+crypto+crc -mtune=neoverse-n1`.
8. **Institutional Verification Audit**:
   - Runs `test_institutional_hotpath_verification.py` against the freshly compiled ARM binaries.
9. **Systemd Service Registration**:
   - Installs `/etc/systemd/system/tango.service` with strict 3.2 GB RAM bounds and CPU affinity.
   - Enables and starts the service automatically.

---

## 7. Service Management & Operations

### Service Commands
```bash
# Start the engine
sudo systemctl start tango

# Stop the engine
sudo systemctl stop tango

# Restart the engine (clean restart)
sudo systemctl restart tango

# Check engine service status
sudo systemctl status tango
```

### Live Log Streaming
```bash
# Real-time systemd service journal
journalctl -u tango -f

# Real-time application logs
tail -f tango/logs/engine.log

# Real-time structured telemetry (JSONL)
tail -f tango/logs/structured_events.jsonl
```

### Health Check & Verification
Run the integrated diagnostic health check at any time:
```bash
./scripts/health_check.sh
```

Execute the institutional hotpath audit:
```bash
./scripts/audit_institutional_hotpath_verification.sh
```

---

## 8. Reverse Proxy Configuration with HTTPS (Optional)

To secure the dashboard with a custom domain and automated Let's Encrypt TLS certificate, install **Caddy**:

```bash
sudo apt install -y debian-keyring debian-archive-keyring apt-transport-https curl
curl -1sLF 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLF 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt update && sudo apt install -y caddy
```

Configure `/etc/caddy/Caddyfile`:
```caddy
trading.yourdomain.com {
    reverse_proxy localhost:8000 {
        header_up Host {host}
        header_up X-Real-IP {remote}
        header_up X-Forwarded-For {remote}
        header_up X-Forwarded-Proto {scheme}
    }
}
```

Restart Caddy:
```bash
sudo systemctl restart caddy
```
Your Tango HFT dashboard is now accessible at `https://trading.yourdomain.com` with automated TLS encryption.
