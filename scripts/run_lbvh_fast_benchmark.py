#!/usr/bin/env python3
"""
Standalone fast LBVH TLAS build-and-pack benchmark helper.

Calls ``kenforma.gpu.live_tlas.build_and_pack_live_tlas_fast`` (Tier-2 C++17
OpenMP fast path with transparent Tier-1 NumPy fallback) without growing the
size-ratcheted ``scripts/run_render_benchmark.py``.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Any

import numpy as np

from kenforma.gpu.live_tlas import build_and_pack_live_tlas_fast


def benchmark_lbvh_fast(
    n_instances: int = 10_000,
    *,
    prefer_native: bool = True,
    force_array: bool = False,
    seed: int = 42,
) -> dict[str, Any]:
    """Build and pack a synthetic N-instance TLAS via the fast LBVH path."""
    if isinstance(n_instances, bool) or not isinstance(n_instances, int) or n_instances < 1:
        raise ValueError(f'n_instances must be an int >= 1, got {n_instances!r}.')
    rng = np.random.default_rng(seed)
    centers = rng.uniform(-50.0, 50.0, size=(n_instances, 3)).astype(np.float32)
    half = rng.uniform(0.05, 0.5, size=(n_instances, 3)).astype(np.float32)
    inst_mins = centers - half
    inst_maxs = centers + half
    part_idx = (np.arange(n_instances, dtype=np.int32) % 8)

    t0 = time.perf_counter()
    soa, packed, backend = build_and_pack_live_tlas_fast(
        inst_mins,
        inst_maxs,
        part_idx,
        prefer_native=prefer_native,
        force_array=force_array,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    n_nodes = int(getattr(soa, 'n_nodes', 0))
    n_texels = int(packed.texels.size // 4) if hasattr(packed, 'texels') else 0
    return {
        'n_instances': n_instances,
        'n_nodes': n_nodes,
        'n_texels': n_texels,
        'backend': str(backend),
        'elapsed_ms': round(elapsed_ms, 3),
        'instances_per_sec': round(n_instances / max(elapsed_ms / 1000.0, 1e-9), 1),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Kenforma fast LBVH TLAS pack benchmark')
    parser.add_argument('--instances', type=int, default=10_000, help='Instance count')
    parser.add_argument('--lbvh-fast', action='store_true', default=True, help='Use fast LBVH path')
    parser.add_argument('--numpy-only', action='store_true', help='Force Tier-1 NumPy fallback')
    parser.add_argument('--json', action='store_true', help='Emit JSON summary')
    args = parser.parse_args(argv)
    res = benchmark_lbvh_fast(args.instances, prefer_native=not args.numpy_only)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(
            f"LBVH fast pack: {res['n_instances']} instances -> {res['n_nodes']} nodes "
            f"({res['backend']}) in {res['elapsed_ms']:.2f} ms"
        )
    return 0


if __name__ == '__main__':
    sys.exit(main())
