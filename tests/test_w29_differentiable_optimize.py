"""Plain-tier tests for Wave 29 PR 2/4: kenforma.optimize differentiable SDF & inverse design."""

from __future__ import annotations

import math
import subprocess
import sys

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.optimize import (
    DifferentiablePart,
    OptimizationResult,
    compute_gradient,
    format_cli_params,
    optimize_part,
    sdf_box,
    sdf_cylinder,
    sdf_intersect,
    sdf_smooth_union,
    sdf_sphere,
    sdf_subtract,
    sdf_union,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def test_optimize_module_has_zero_eager_occ_jax_torch_imports():
    """Importing kenforma.optimize must not eagerly import OCC, jax, or torch."""
    code = (
        "import sys; import kenforma.optimize; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'jax', 'torch'))]; "
        "assert not bad, f'Forbidden eager imports: {bad}'"
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_sdf_primitives_and_csg_exact_values():
    """Verify exact SDF signs and values for box, sphere, cylinder, and CSG ops."""
    pts = np.asarray([[0.0, 0.0, 0.0], [0.02, 0.0, 0.0], [0.0, 0.0, 0.03]], dtype=np.float64)
    d_box = sdf_box(pts, (0.01, 0.01, 0.01))
    assert d_box[0] == pytest.approx(-0.01, abs=1e-7)
    assert d_box[1] == pytest.approx(0.01, abs=1e-7)

    d_sph = sdf_sphere(pts, 0.015)
    assert d_sph[0] == pytest.approx(-0.015, abs=1e-7)
    assert d_sph[1] == pytest.approx(0.005, abs=1e-7)

    d_cyl = sdf_cylinder(pts, 0.01, 0.04, axis='z')
    assert d_cyl[0] == pytest.approx(-0.01, abs=1e-7)
    assert d_cyl[2] == pytest.approx(0.01, abs=1e-7)

    # CSG operations
    assert sdf_union(d_box, d_sph)[0] == pytest.approx(-0.015, abs=1e-7)
    assert sdf_intersect(d_box, d_sph)[0] == pytest.approx(-0.01, abs=1e-7)
    assert sdf_subtract(d_sph, d_box)[0] == pytest.approx(0.01, abs=1e-7)
    assert sdf_smooth_union(d_box, d_sph, 0.005)[0] <= sdf_union(d_box, d_sph)[0] + 1e-9


def test_gradient_accuracy_against_analytic_and_finite_diff():
    """Verify compute_gradient agrees with independent finite differences (< 1e-4)."""
    diff = DifferentiablePart(
        lambda pts, p, be: sdf_box(pts, (p['hx'], p['hy'], p['hz']), backend=be),
        bbox=((-0.04, -0.04, -0.04), (0.04, 0.04, 0.04)),
        resolution=18,
        tau=1.5e-3,
    )
    target_vol = 8.0 * 0.02 * 0.015 * 0.010

    def obj(p, be):
        v = diff.volume(p, backend=be)
        return (v - target_vol) ** 2

    params = {'hx': 0.016, 'hy': 0.012, 'hz': 0.010}
    _loss, grad = compute_gradient(obj, params, backend='numpy')
    eps = 1e-6
    for k in params:
        p1, p2 = dict(params), dict(params)
        p1[k] += eps
        p2[k] -= eps
        fd = (obj(p1, 'numpy') - obj(p2, 'numpy')) / (2.0 * eps)
        assert abs(grad[k] - fd) < 1e-4


def test_inverse_design_to_target_volume_and_rebuilds_exact_part():
    """Optimize a parametric block to hit a target volume and rebuild exact Part."""
    diff = DifferentiablePart(
        lambda pts, p, be: sdf_box(
            pts, (0.5 * p['w'], 0.5 * p['d'], 0.5 * p['h']),
            center=(0.5 * p['w'], 0.5 * p['d'], 0.5 * p['h']),
            backend=be,
        ),
        bbox=((-0.005, -0.005, -0.005), (0.065, 0.045, 0.045)),
        resolution=22,
        tau=1.2e-3,
    )
    # Target: 40 mm x 20 mm x 20 mm = 16,000 mm^3 = 1.6e-5 m^3
    target_vol = 0.040 * 0.020 * 0.020

    # Also match target point cloud on the 40 mm face to pin width uniquely
    target_pts = np.asarray([
        [0.040, 0.010, 0.010],
        [0.000, 0.010, 0.010],
        [0.020, 0.020, 0.010],
        [0.020, 0.010, 0.020],
    ], dtype=np.float64)

    def obj(p, be):
        vol_err = (diff.volume(p, backend=be) - target_vol) * 1e5
        fit_err = diff.chamfer_distance(p, target_pts, backend=be) * 1e4
        return vol_err * vol_err + fit_err

    def build_part(p: dict[str, float]) -> Part:
        part = Part(
            name='opt_block',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )
        w_mm, d_mm, h_mm = p['w'] * 1000.0, p['d'] * 1000.0, p['h'] * 1000.0

        @part.sketch(part.XY_plane, name='base')
        def base(sk):
            sk.polyline(
                [(0.0 * mm, 0.0 * mm), (w_mm * mm, 0.0 * mm),
                 (w_mm * mm, d_mm * mm), (0.0 * mm, d_mm * mm)],
                name='rect',
            )
            return sk

        part.extrude(base, depth=h_mm * mm, name='Block')
        return part

    res = optimize_part(
        build_part,
        {'w': 0.025, 'd': 0.020, 'h': 0.020},
        obj,
        bounds={'w': (0.010, 0.060), 'd': (0.015, 0.030), 'h': (0.015, 0.030)},
        backend='numpy',
        max_iter=80,
        lr=0.002,
        units_map={'w': 'mm', 'd': 'mm', 'h': 'mm'},
    )
    assert isinstance(res, OptimizationResult)
    assert res.best_loss < res.initial_loss * 0.05
    assert res.best_params['w'] == pytest.approx(0.040, abs=0.0015)
    assert isinstance(res.part, Part)
    assert res.part.get_feature('Block') is not None
    assert '--param' in res.cli_params
    assert any(tok.startswith('w=') and tok.endswith('mm') for tok in res.cli_params)


def test_clearance_optimization_separates_interfering_solids_to_2mm():
    """Differentiable clearance optimization separates two overlapping spheres to >= 2 mm."""
    # Fixed sphere A at origin (r = 10 mm); movable sphere B at (dx, 0, 0) (r = 10 mm).
    # Initial dx = 14 mm -> 6 mm interference! Target clearance >= 2 mm -> dx >= 22 mm.
    diff_a = DifferentiablePart(
        lambda pts, _p, be: sdf_sphere(pts, 0.010, center=(0.0, 0.0, 0.0), backend=be),
        bbox=((-0.015, -0.015, -0.015), (0.045, 0.015, 0.015)),
        resolution=20,
        tau=1.5e-3,
    )

    def other_b(pts, p, be):
        return sdf_sphere(pts, 0.010, center=(p['dx'], 0.0, 0.0), backend=be)

    init_gap = diff_a.signed_clearance({'dx': 0.014}, other_b)
    assert init_gap < 0.0

    def obj(p, be):
        return diff_a.clearance_loss(
            p, other_b, min_clearance=0.0025, beta=500.0, overlap_weight=100.0, backend=be,
        )

    res = optimize_part(
        None,
        {'dx': 0.014},
        obj,
        bounds={'dx': (0.005, 0.040)},
        backend='numpy',
        max_iter=60,
        lr=0.0015,
    )
    final_gap = diff_a.signed_clearance(res.best_params, other_b)
    assert final_gap >= 0.002
    assert res.best_params['dx'] >= 0.022
    assert format_cli_params({'dx': res.best_params['dx']}, units_map={'dx': 'mm'})[0] == '--param'
