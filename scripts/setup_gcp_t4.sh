#!/bin/bash
# =============================================================================
# setup_gcp_t4.sh — Kenforma GPU dev environment for GCP L4
# (g2-standard-16, NVIDIA L4, 16 vCPU / 62 GiB). Filename is historical.
#
# 1. Create the instance:
#   gcloud compute instances create kenforma-gpu \
#     --zone=us-central1-a \
#     --machine-type=g2-standard-16 \
#     --accelerator=type=nvidia-l4,count=1 \
#     --image-family=ubuntu-2204-lts \
#     --image-project=ubuntu-os-cloud \
#     --boot-disk-size=100GB \
#     --maintenance-policy=TERMINATE
#
# 2. SSH in and run this script:
#   gcloud compute ssh kenforma-gpu --zone=us-central1-a
#   chmod +x setup_gcp_t4.sh && ./setup_gcp_t4.sh
# =============================================================================

set -e
echo "==> Kenforma GPU environment setup"

# ── System packages ───────────────────────────────────────────────────────────
sudo apt-get update -qq
sudo apt-get install -y -qq python3-pip python3-venv python3-dev git curl

# ── NVIDIA driver + CUDA (if not already installed) ──────────────────────────
if ! command -v nvidia-smi &>/dev/null; then
    echo "==> Installing NVIDIA driver..."
    sudo apt-get install -y -qq linux-headers-$(uname -r)
    curl -fsSL https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2204/x86_64/cuda-keyring_1.1-1_all.deb \
        -o /tmp/cuda-keyring.deb
    sudo dpkg -i /tmp/cuda-keyring.deb
    sudo apt-get update -qq
    sudo apt-get install -y -qq cuda-toolkit-12-3
    echo "==> NVIDIA driver installed — you may need to reboot"
fi

echo "==> GPU status:"
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader 2>/dev/null \
    || echo "WARNING: nvidia-smi not available"

# ── Clone / update repo ───────────────────────────────────────────────────────
cd ~
if [ ! -d "kenforma" ]; then
    echo "==> Cloning kenforma..."
    git clone https://github.com/Kenforma-foundation/kenforma.git
else
    echo "==> Updating kenforma..."
    cd kenforma && git pull && cd ~
fi
cd kenforma

# ── Virtualenv ────────────────────────────────────────────────────────────────
echo "==> Setting up Python environment..."
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip -q

# ── CPU deps ──────────────────────────────────────────────────────────────────
echo "==> Installing CPU dependencies..."
pip install -e ".[dev]" -q

# ── JAX (CUDA 12) ─────────────────────────────────────────────────────────────
echo "==> Installing JAX with CUDA 12..."
pip install -q \
    "jax[cuda12_pip]" \
    -f https://storage.googleapis.com/jax-releases/jax_cuda_releases.html

# ── CuPy (CUDA 12) ────────────────────────────────────────────────────────────
echo "==> Installing CuPy for CUDA 12..."
pip install cupy-cuda12x -q

# ── Verify ────────────────────────────────────────────────────────────────────
echo "==> Verifying GPU stack..."
python3 - << 'PYEOF'
print("JAX:")
try:
    import jax
    devices = jax.devices()
    gpu = [d for d in devices if d.platform == 'gpu']
    print(f"  version={jax.__version__}  gpu_devices={gpu}")
except Exception as e:
    print(f"  ERROR: {e}")

print("CuPy:")
try:
    import cupy as cp
    a = cp.array([1.0, 2.0, 3.0])
    print(f"  version={cp.__version__}  test_sum={float(a.sum())}")
except Exception as e:
    print(f"  ERROR: {e}")
PYEOF

# ── Test suite ────────────────────────────────────────────────────────────────
echo "==> Running test suite..."
python -m pytest tests/ -q --tb=short 2>&1 | tail -5

# ── GPU benchmark ─────────────────────────────────────────────────────────────
echo "==> GPU benchmark..."
python3 - << 'PYEOF'
from kenforma.gpu.solver import benchmark_solver, gpu_solver_info
info = gpu_solver_info()
print(f"Device: {info.backend} / {info.device_str}  JAX: {info.jax_version}")
result = benchmark_solver(n_points=8)
print(result.summary())

from kenforma.gpu.sdf_cupy import benchmark_sdf
sdf = benchmark_sdf(resolution=64)
if sdf['cupy_available']:
    print(f"\nSDF 64^3: numpy={sdf['numpy_ms']:.1f}ms  "
          f"cupy={sdf['cupy_ms']:.1f}ms  speedup={sdf['speedup']:.1f}x")
else:
    print(f"\nSDF 64^3 (numpy only): {sdf['numpy_ms']:.1f}ms")
PYEOF

echo ""
echo "==================================================================="
echo " Kenforma GPU environment ready."
echo " Activate:   source ~/kenforma/.venv/bin/activate"
echo " Tests:      pytest tests/ -q"
echo " Benchmark:  python scripts/run_benchmark.py"
echo "==================================================================="
