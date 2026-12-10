"""
kenforma.gpu.utils
==================
CUDA device detection and memory management helpers.

These utilities are safe to import on CPU-only machines — all CUDA
imports are guarded and fall back gracefully.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class DeviceInfo:
    """
    Information about the available compute device.

    Attributes
    ----------
    available : bool
        True if a CUDA-capable GPU is detected.
    name : str
        GPU name, e.g. 'NVIDIA RTX PRO 2000'.
    cuda_version : str
        CUDA toolkit version, e.g. '12.4'.
    driver_version : str
        NVIDIA driver version.
    total_memory_gb : float
        Total GPU memory in GB.
    compute_capability : tuple[int, int]
        CUDA compute capability, e.g. (8, 9) for Ada Lovelace.
    jax_available : bool
        True if JAX with CUDA support is installed.
    cupy_available : bool
        True if CuPy is installed.
    backend : str
        Active backend: 'cuda', 'cpu'
    warnings : list[str]
        Non-fatal issues detected during device probe.
    """
    available:           bool              = False
    name:                str               = 'CPU (no GPU detected)'
    cuda_version:        str               = ''
    driver_version:      str               = ''
    total_memory_gb:     float             = 0.0
    compute_capability:  tuple[int, int]   = (0, 0)
    jax_available:       bool              = False
    cupy_available:      bool              = False
    backend:             str               = 'cpu'
    warnings:            list[str]         = field(default_factory=list)

    def __str__(self) -> str:
        if not self.available:
            return "Device: CPU (no CUDA GPU)"
        return (
            f"Device: {self.name}  "
            f"CUDA {self.cuda_version}  "
            f"Driver {self.driver_version}  "
            f"{self.total_memory_gb:.1f}GB  "
            f"CC{self.compute_capability[0]}.{self.compute_capability[1]}"
        )


def get_device_info() -> DeviceInfo:
    """
    Probe the available GPU and return a DeviceInfo.

    Safe to call on CPU-only machines — all exceptions are caught.
    """
    warnings: list[str] = []

    # ── Try CUDA via CuPy ─────────────────────────────────────────────────────
    try:
        import cupy as cp
        device = cp.cuda.Device(0)
        attrs  = device.attributes

        name    = cp.cuda.runtime.getDeviceProperties(0)['name'].decode()
        # CuPy 14+: Device.attributes no longer has ComputeCapabilityMajor /
        # Minor (keys are cudaDevAttr*). Device.compute_capability is a
        # string such as '89' or '120'. Older CuPy still has the attributes.
        cc_str  = getattr(device, 'compute_capability', None)
        if cc_str is not None:
            cc = (int(cc_str[:-1]), int(cc_str[-1]))
        else:
            cc = (attrs['ComputeCapabilityMajor'],
                  attrs['ComputeCapabilityMinor'])
        mem_gb  = device.mem_info[1] / (1024 ** 3)
        drv_ver = str(cp.cuda.runtime.driverGetVersion())

        try:
            raw_cuda = cp.cuda.runtime.runtimeGetVersion()
        except AttributeError:
            # AttributeError: runtimeGetVersion missing on this CuPy.
            cuda_ver = 'unknown'
        else:
            if isinstance(raw_cuda, int):
                # CUDA runtime stores the toolkit as an integer: 12090 → '12.9'.
                # '.'.join(str(12090)) was '1.2.0.9.0' (N4a / #3348).
                cuda_ver = f'{raw_cuda // 1000}.{(raw_cuda % 1000) // 10}'
            else:
                try:
                    cuda_ver = str(raw_cuda)
                except TypeError:
                    # TypeError: version is an unexpected type for str().
                    cuda_ver = 'unknown'

        # ── Check JAX ─────────────────────────────────────────────────────────
        jax_ok = False
        try:
            import jax
            jax.devices('gpu')   # raises if no GPU backend
            jax_ok = True
        except (ImportError, RuntimeError, AttributeError):
            # ImportError: JAX not installed. RuntimeError: JAX present but
            # no GPU backend (CUDA mismatch). AttributeError: API drift.
            warnings.append(
                "JAX GPU backend not available. "
                "Install: pip install 'jax[cuda12]'"
            )

        return DeviceInfo(
            available          = True,
            name               = name,
            cuda_version       = cuda_ver,
            driver_version     = drv_ver,
            total_memory_gb    = mem_gb,
            compute_capability = cc,
            jax_available      = jax_ok,
            cupy_available     = True,
            backend            = 'cuda',
            warnings           = warnings,
        )

    except ImportError:
        warnings.append(
            "CuPy not installed. GPU acceleration unavailable. "
            "Install: conda install -c conda-forge cupy"
        )
    except (RuntimeError, OSError, AttributeError, KeyError, ValueError, TypeError) as e:
        # RuntimeError: CuPy installed but CUDA runtime broken (driver mismatch,
        # no device). OSError: CUDA libraries can't load. AttributeError:
        # CuPy API drift between versions. KeyError: CuPy 14 Device.attributes
        # dropped ComputeCapabilityMajor/Minor. ValueError / TypeError:
        # Device.compute_capability is missing digits or is not a string.
        warnings.append(f"GPU probe failed: {e}")

    # ── Try JAX only (no CuPy) ────────────────────────────────────────────────
    try:
        import jax
        gpus = jax.devices('gpu')
        if gpus:
            g = gpus[0]
            return DeviceInfo(
                available     = True,
                name          = str(g),
                jax_available = True,
                cupy_available= False,
                backend       = 'cuda',
                warnings      = warnings,
            )
    except (ImportError, RuntimeError, AttributeError):
        # Same failure classes as the JAX GPU probe above.
        pass

    # ── CPU fallback ──────────────────────────────────────────────────────────
    return DeviceInfo(available=False, warnings=warnings)


def gpu_available() -> bool:
    """True if a CUDA GPU is accessible."""
    return get_device_info().available


def require_gpu() -> DeviceInfo:
    """
    Return DeviceInfo or raise RuntimeError if no GPU is available.

    Use in GPU-only code paths that have no CPU fallback.
    """
    info = get_device_info()
    if not info.available:
        raise RuntimeError(
            "A CUDA GPU is required for this operation.\n"
            "Current device: CPU (no CUDA GPU detected)\n"
            "Install CuPy: conda install -c conda-forge cupy"
        )
    return info
