"""Tests for Issue #170: Part.bbox_si() includes rotated/translated/mirrored copies."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


def _make_8_lug_hub() -> Part:
    """Exact Issue #170 repro: 100 mm radius hub + 120 mm radial lug patterned 8x around Z."""
    part = Part(
        name='LuggedHub',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane, name='hub_sk')
    def hub_sk(s):
        s.circle(s.point(0.0 * mm, 0.0 * mm), 100.0 * mm, name='od')
        return s

    part.extrude(hub_sk, depth=20.0 * mm, name='Hub')

    @part.sketch(part.XY_plane, name='lug_sk')
    def lug_sk(s):
        s.polyline(
            [
                (90.0 * mm, -10.0 * mm),
                (120.0 * mm, -10.0 * mm),
                (120.0 * mm, 10.0 * mm),
                (90.0 * mm, 10.0 * mm),
            ],
            name='lug',
        )
        return s

    lug = part.extrude(lug_sk, depth=20.0 * mm, name='Lug')
    part.pattern_circular(lug, axis=part.axis.Z, count=8, angle=360.0 * degree, name='Lugs')
    return part


def test_pattern_circular_8_lug_hub_bbox_is_symmetric() -> None:
    """Plain-tier: 8-lug radial pattern around Z expands bbox to (-120,-120,0)..(120,120,20) mm."""
    part = _make_8_lug_hub()
    (xmin, ymin, zmin), (xmax, ymax, zmax) = part.bbox_si()

    assert xmin == pytest.approx(-0.120, abs=1e-6)
    assert ymin == pytest.approx(-0.120, abs=1e-6)
    assert zmin == pytest.approx(0.0, abs=1e-6)
    assert xmax == pytest.approx(0.120, abs=1e-6)
    assert ymax == pytest.approx(0.120, abs=1e-6)
    assert zmax == pytest.approx(0.020, abs=1e-6)


def test_pattern_linear_and_mirror_expand_bbox_si() -> None:
    """Plain-tier: pattern_linear and mirror expand Part.bbox_si() cleanly."""
    p_lin = Part(
        name='LinPat', units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(), registry=ColorRegistry(),
    )

    @p_lin.sketch(p_lin.XY_plane)
    def sk(s):
        s.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm), (10 * mm, 10 * mm), (0 * mm, 10 * mm)], name='p')
        return s

    boss = p_lin.extrude(sk, depth=10 * mm, name='Boss')
    p_lin.pattern_linear(boss, direction='+X', spacing=25 * mm, count=4, name='Row')
    (lx, ly, lz), (hx, hy, hz) = p_lin.bbox_si()
    assert (lx, ly, lz) == pytest.approx((0.0, 0.0, 0.0), abs=1e-6)
    assert (hx, hy, hz) == pytest.approx((0.085, 0.010, 0.010), abs=1e-6)

    # Mirror across YZ_plane (x = 0) reflects [20, 40] -> [-40, -20]
    p_mir = Part(
        name='MirPart', units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(), registry=ColorRegistry(),
    )

    @p_mir.sketch(p_mir.XY_plane)
    def msk(s):
        s.polyline([(20 * mm, 0 * mm), (40 * mm, 0 * mm), (40 * mm, 15 * mm), (20 * mm, 15 * mm)], name='m')
        return s

    rib = p_mir.extrude(msk, depth=12 * mm, name='Rib')
    p_mir.mirror(rib, plane=p_mir.YZ_plane, name='MirRib')
    (mlx, mly, mlz), (mhx, mhy, mhz) = p_mir.bbox_si()
    assert mlx == pytest.approx(-0.040, abs=1e-6)
    assert mhx == pytest.approx(0.040, abs=1e-6)
    assert (mly, mhy, mlz, mhz) == pytest.approx((0.0, 0.015, 0.0, 0.012), abs=1e-6)


def test_subtractive_pattern_circular_does_not_expand_bbox() -> None:
    """Circular pattern of a cut_extrude must not enlarge the part's outer bbox."""
    part = Part(
        name='Plate', units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(), registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def base_sk(s):
        s.circle(s.point(0 * mm, 0 * mm), 50 * mm, name='od')
        return s

    part.extrude(base_sk, depth=10 * mm, name='Base')

    @part.sketch(part.XY_plane)
    def hole_sk(s):
        s.circle(s.point(35 * mm, 0 * mm), 4 * mm, name='h')
        return s

    cut = part.cut_extrude(hole_sk, depth=10 * mm, name='Hole')
    part.pattern_circular(cut, axis=part.axis.Z, count=6, angle=360 * degree, name='Holes')
    lo, hi = part.bbox_si()
    assert lo == pytest.approx((-0.050, -0.050, 0.0), abs=1e-6)
    assert hi == pytest.approx((0.050, 0.050, 0.010), abs=1e-6)


@pytest.mark.occ
def test_pattern_circular_bbox_matches_live_occ_tessellation() -> None:
    """Live OCC: Part.bbox_si() matches tessellate_part_occ_mm extents on 8-lug hub."""
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from kenforma.export.glb_multimaterial import tessellate_part_occ_mm

    part = _make_8_lug_hub()
    lo_si, hi_si = part.bbox_si()

    verts_mm, _tris = tessellate_part_occ_mm(part, linear_deflection_mm=0.25)
    v_m = np.asarray(verts_mm, dtype=np.float64) * 1e-3
    occ_lo = np.min(v_m, axis=0)
    occ_hi = np.max(v_m, axis=0)

    assert np.allclose(lo_si, occ_lo, atol=1e-3), f'lo mismatch: {lo_si} vs {occ_lo}'
    assert np.allclose(hi_si, occ_hi, atol=1e-3), f'hi mismatch: {hi_si} vs {occ_hi}'
