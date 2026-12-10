"""Tests for kenforma.sheet_metal (BA/BD math, unfold, refusals). No OCC import."""

from __future__ import annotations

import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.sheet_metal import (
    BendLine,
    FlatPattern,
    SheetMetalPart,
    compute_bend_allowance,
    compute_bend_deduction,
    compute_outside_setback,
)
from kenforma.units import degree, mm

REPO = Path(__file__).resolve().parents[1]

FRONT_RELIEF_CONTOUR = [
    (0.0, 3.0),
    (2.0, 3.0),
    (2.0, -0.261947),
    (0.0, -0.261947),
    (0.0, -18.261947),
    (100.0, -18.261947),
    (100.0, -0.261947),
    (98.0, -0.261947),
    (98.0, 3.0),
    (100.0, 3.0),
    (100.0, 50.0),
    (0.0, 50.0),
]


def _segments_axis_aligned(pts: list[tuple[float, float]]) -> None:
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        assert abs(x1 - x2) < 1e-9 or abs(y1 - y2) < 1e-9, (
            f'diagonal segment {(x1, y1)} -> {(x2, y2)}'
        )


def _proper_intersect(a1, a2, b1, b2) -> bool:
    """True if open segments a1-a2 and b1-b2 cross (shared endpoints do not count)."""

    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    def on_seg(p, q, r):
        return (
            min(p[0], r[0]) - 1e-12 <= q[0] <= max(p[0], r[0]) + 1e-12
            and min(p[1], r[1]) - 1e-12 <= q[1] <= max(p[1], r[1]) + 1e-12
        )

    o1 = orient(a1, a2, b1)
    o2 = orient(a1, a2, b2)
    o3 = orient(b1, b2, a1)
    o4 = orient(b1, b2, a2)
    if abs(o1) < 1e-12 and on_seg(a1, b1, a2):
        if b1 not in (a1, a2):
            return True
    if abs(o2) < 1e-12 and on_seg(a1, b2, a2):
        if b2 not in (a1, a2):
            return True
    if abs(o3) < 1e-12 and on_seg(b1, a1, b2):
        if a1 not in (b1, b2):
            return True
    if abs(o4) < 1e-12 and on_seg(b1, a2, b2):
        if a2 not in (b1, b2):
            return True
    return (o1 > 0) != (o2 > 0) and (o3 > 0) != (o4 > 0)


def _polygon_simple(pts: list[tuple[float, float]]) -> None:
    n = len(pts)
    segs = [(pts[i], pts[(i + 1) % n]) for i in range(n)]
    for i, (a1, a2) in enumerate(segs):
        for j, (b1, b2) in enumerate(segs):
            if i >= j:
                continue
            if abs(i - j) % n <= 1 or (i == 0 and j == n - 1) or (j == 0 and i == n - 1):
                continue
            assert not _proper_intersect(a1, a2, b1, b2), (
                f'self-intersection {a1}->{a2} vs {b1}->{b2}'
            )


def test_bend_allowance_and_deduction_math():
    t = 2.0
    r = 3.0
    k = 0.44
    ba_90 = compute_bend_allowance(90.0, r, t, k)
    expected_ba = (math.pi / 2.0) * (3.0 + 0.44 * 2.0)
    assert math.isclose(ba_90, expected_ba, rel_tol=1e-9)

    ossb_90 = compute_outside_setback(90.0, r, t)
    assert math.isclose(ossb_90, 5.0, rel_tol=1e-9)

    bd_90 = compute_bend_deduction(90.0, r, t, k)
    assert math.isclose(bd_90, 2.0 * 5.0 - expected_ba, rel_tol=1e-9)

    ba_45 = compute_bend_allowance(45.0, r, t, k)
    assert math.isclose(ba_45, 0.5 * expected_ba, rel_tol=1e-9)


def test_hand_calc_pins_t1_r1_k044():
    t, r, k = 1.0, 1.0, 0.44
    ba = compute_bend_allowance(90.0, r, t, k)
    ossb = compute_outside_setback(90.0, r, t)
    bd = compute_bend_deduction(90.0, r, t, k)
    assert math.isclose(ba, 2.2619, abs_tol=5e-5)
    assert math.isclose(ossb, 2.0, rel_tol=1e-9)
    assert math.isclose(bd, 1.7381, abs_tol=5e-5)

    sm = SheetMetalPart(thickness=t, bend_radius=r, k_factor=k)
    sm.base_flange(100.0, 50.0).edge_flange('right', 20.0, angle_deg=90.0)
    fp = sm.unfold()
    assert fp.width == 118.261947
    assert math.isclose(fp.width, 118.2619, abs_tol=5e-5)
    bl = fp.bend_lines[0]
    assert math.isclose(bl.start[0], 99.131, abs_tol=5e-4)

    u = SheetMetalPart(thickness=t, bend_radius=r, k_factor=k)
    u.base_flange(100.0, 50.0)
    u.edge_flange('left', 20.0)
    u.edge_flange('right', 20.0)
    assert u.unfold().width == 136.523894
    assert math.isclose(u.unfold().width, 136.5239, abs_tol=5e-5)


def test_pint_quantity_inputs():
    sm = SheetMetalPart(thickness=1.5 * mm, bend_radius=2.0 * mm, k_factor=0.44)
    assert math.isclose(sm.thickness, 1.5, rel_tol=1e-9)
    assert math.isclose(sm.bend_radius, 2.0, rel_tol=1e-9)
    assert math.isclose(
        sm.bend_allowance(90.0 * degree),
        compute_bend_allowance(90.0, 2.0, 1.5, 0.44),
        rel_tol=1e-9,
    )
    sm.base_flange(100.0 * mm, 60.0 * mm)
    sm.edge_flange('right', 25.0 * mm, angle_deg=90.0 * degree)
    fp = sm.unfold()
    assert len(fp.bend_lines) == 1


def test_single_edge_flange_2d_unfold():
    t, r, k = 2.0, 3.0, 0.44
    sm = SheetMetalPart(thickness=t, bend_radius=r, k_factor=k)
    sm.base_flange(100.0, 80.0).edge_flange('right', 30.0, angle_deg=90.0, direction='up')
    fp = sm.unfold()
    assert isinstance(fp, FlatPattern)
    bd = sm.bend_deduction(90.0)
    assert math.isclose(fp.width, 100.0 + 30.0 - bd, abs_tol=1e-4)
    assert math.isclose(fp.height, 80.0, abs_tol=1e-4)
    assert len(fp.bend_lines) == 1
    bl = fp.bend_lines[0]
    assert isinstance(bl, BendLine)
    assert bl.angle_deg == 90.0
    assert bl.direction == 'up'
    assert bl.radius == r
    assert bl.k_factor == k
    assert bl.start[0] == bl.end[0]
    assert math.isclose(bl.end[1] - bl.start[1], 80.0, abs_tol=1e-4)


def test_u_channel_two_flanges_unfold():
    t, r, k = 1.5, 2.5, 0.44
    sm = SheetMetalPart(thickness=t, bend_radius=r, k_factor=k)
    sm.base_flange(120.0, 60.0)
    sm.edge_flange('left', 25.0, angle_deg=90.0, direction='up')
    sm.edge_flange('right', 25.0, angle_deg=90.0, direction='down')
    fp = sm.unfold()
    bd = sm.bend_deduction(90.0)
    assert math.isclose(fp.width, 120.0 + 25.0 + 25.0 - 2.0 * bd, abs_tol=1e-4)
    assert len(fp.bend_lines) == 2
    assert {bl.direction for bl in fp.bend_lines} == {'up', 'down'}


def test_four_sided_box_corner_cutouts_unfold():
    sm = SheetMetalPart(thickness=2.0, bend_radius=2.0, k_factor=0.44)
    sm.base_flange(100.0, 80.0)
    sm.edge_flange('left', 20.0, angle_deg=90.0)
    sm.edge_flange('right', 20.0, angle_deg=90.0)
    sm.edge_flange('front', 20.0, angle_deg=60.0)
    sm.edge_flange('back', 20.0, angle_deg=120.0)
    fp = sm.unfold()
    assert len(fp.bend_lines) == 4
    assert len(fp.outer_contour) == 20
    assert fp.area < fp.width * fp.height
    _segments_axis_aligned(fp.outer_contour)
    _polygon_simple(fp.outer_contour)


def test_meeting_corner_flat_area_100x50():
    t, r, k = 1.0, 1.0, 0.5
    ossb = 2.0
    # ext = flange - BD = 20 - (2*OSSB - BA), BA = (pi/2)*(R + K*t) = 0.75*pi
    #      = 16 + 0.75*pi = 18.356194 (6 dp, matching unfold rounding)
    ext = 18.356194
    sm = SheetMetalPart(thickness=t, bend_radius=r, k_factor=k)
    sm.base_flange(100.0, 50.0)
    sm.edge_flange('right', 20.0, direction='up')
    sm.edge_flange('front', 20.0, direction='up')
    fp = sm.unfold()
    expected = 100.0 * 50.0 + ext * (50.0 - ossb) + ext * (100.0 - ossb)
    assert math.isclose(fp.area, expected, abs_tol=5e-7)
    _segments_axis_aligned(fp.outer_contour)
    _polygon_simple(fp.outer_contour)

    box = SheetMetalPart(thickness=t, bend_radius=r, k_factor=k)
    box.base_flange(100.0, 50.0)
    box.edge_flange('left', 20.0)
    box.edge_flange('right', 20.0)
    box.edge_flange('front', 20.0)
    box.edge_flange('back', 20.0)
    bfp = box.unfold()
    box_area = 100.0 * 50.0 + 2.0 * ext * (50.0 - 2.0 * ossb) + 2.0 * ext * (
        100.0 - 2.0 * ossb
    )
    assert math.isclose(bfp.area, box_area, abs_tol=5e-7)
    assert len(bfp.outer_contour) == 20


@pytest.mark.parametrize('edge', ['left', 'right', 'front', 'back'])
def test_bend_relief_axis_aligned_simple_polygon(edge):
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0, k_factor=0.44)
    sm.base_flange(100.0, 50.0).edge_flange(
        edge, 20.0, angle_deg=90.0, relief=('rectangular', 2.0, 3.0)
    )
    fp = sm.unfold()
    _segments_axis_aligned(fp.outer_contour)
    _polygon_simple(fp.outer_contour)
    assert len(fp.outer_contour) == 12


def test_front_relief_literal_contour():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0, k_factor=0.44)
    sm.base_flange(100.0, 50.0).edge_flange(
        'front', 20.0, angle_deg=90.0, relief=('rectangular', 2.0, 3.0)
    )
    fp = sm.unfold()
    assert fp.outer_contour == FRONT_RELIEF_CONTOUR


def test_relief_depth_refusal_literal():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0)
    sm.base_flange(100.0, 50.0).edge_flange('right', 20.0)
    with pytest.raises(
        ValueError,
        match=r'^Bend relief depth \(1\.0 mm\) must be at least the outside setback \(2\.000 mm\)\.$',
    ):
        sm.bend_relief('right', width=2.0, depth=1.0)


def test_relief_angle_refusal_literal():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0)
    sm.base_flange(100.0, 50.0).edge_flange('right', 20.0, angle_deg=120.0)
    with pytest.raises(ValueError, match=r'^Bend relief needs a bend of 90 degrees or less\.$'):
        sm.bend_relief('right')


def test_hem_closed_open_teardrop_unfold():
    for hem_type, gap, exp_ang in (
        ('closed', 0.0, 180.0),
        ('open', 2.0, 180.0),
        ('teardrop', 0.0, 225.0),
    ):
        sm = SheetMetalPart(thickness=1.5, bend_radius=1.5, k_factor=0.44)
        sm.base_flange(80.0, 50.0).hem(
            'right', 12.0, hem_type=hem_type, gap=gap, direction='up'
        )
        fp = sm.unfold()
        assert len(fp.bend_lines) == 1
        assert math.isclose(fp.bend_lines[0].angle_deg, exp_ang, abs_tol=1e-6)
        assert fp.width > 80.0


def test_teardrop_ossb_and_default_flat_width():
    t, r, k = 1.0, 1.0, 0.44
    sm = SheetMetalPart(thickness=t, bend_radius=r, k_factor=k)
    sm.base_flange(100.0, 50.0).hem('right', 10.0, hem_type='teardrop')
    fl = sm._flanges[0]
    ossb = compute_outside_setback(fl.angle_deg, fl.radius, t)
    assert math.isclose(ossb, fl.radius + t, rel_tol=1e-12)
    fp = sm.unfold()
    # Default teardrop: R = 1, t = 1, K = 0.44, hem = 10, theta = 225 deg.
    #   BA   = theta_rad * (R + K*t)
    #        = (225 * pi / 180) * (1 + 0.44*1)
    #        = (5*pi/4) * 1.44
    #        = 1.8 * pi
    #        = 5.654867 mm (6 dp)
    #   OSSB = R + t = 2          (theta >= 180)
    #   BD   = 2*OSSB - BA = 4 - 1.8*pi = -1.654867 mm
    #   flat = base + hem - BD = 100 + 10 - (4 - 1.8*pi) = 106 + 1.8*pi
    #        = 111.654867 mm
    # A bend past 180 deg with OSSB = R + t is allowed to have BD < 0 and a
    # flat longer than base + hem; that is the unfolded arc, not a bug.
    assert fp.width == 111.654867
    assert math.isclose(fp.width, 106.0 + 1.8 * math.pi, abs_tol=5e-7)


def test_closed_hem_literal_flat_width():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0, k_factor=0.44)
    sm.base_flange(100.0, 50.0).hem('right', 10.0, hem_type='closed')
    fp = sm.unfold()
    fl = sm._flanges[0]
    assert math.isclose(fl.radius, 0.5, rel_tol=1e-12)
    ba = math.pi * (0.5 + 0.44)
    assert math.isclose(ba, 2.9531, abs_tol=5e-5)
    ossb = 0.5 + 1.0
    bd = 2.0 * ossb - ba
    assert math.isclose(bd, 0.0469, abs_tol=5e-5)
    assert fp.width == 109.953097
    assert math.isclose(fp.width, 109.9531, abs_tol=5e-5)


def test_open_hem_literal_flat_width_with_gap():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0, k_factor=0.44)
    sm.base_flange(100.0, 50.0).hem('right', 10.0, hem_type='open', gap=1.0)
    fp = sm.unfold()
    fl = sm._flanges[0]
    assert math.isclose(fl.radius, 0.5, rel_tol=1e-12)
    assert fp.width == 109.953097


def test_same_edge_flange_then_flange_refusal():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0)
    sm.base_flange(100.0, 50.0).edge_flange('right', 20.0)
    n = len(sm._flanges)
    contour = sm.unfold().outer_contour
    with pytest.raises(
        ValueError,
        match=r'^The right edge already has a flange; one flange or hem per edge for now\.$',
    ):
        sm.edge_flange('right', 15.0)
    assert len(sm._flanges) == n
    assert sm.unfold().outer_contour == contour


def test_same_edge_flange_then_hem_refusal():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0)
    sm.base_flange(100.0, 50.0).edge_flange('right', 20.0)
    n = len(sm._flanges)
    contour = sm.unfold().outer_contour
    with pytest.raises(
        ValueError,
        match=r'^The right edge already has a flange; one flange or hem per edge for now\.$',
    ):
        sm.hem('right', 10.0)
    assert len(sm._flanges) == n
    assert sm.unfold().outer_contour == contour


def test_validation_errors():
    sm = SheetMetalPart(thickness=2.0, bend_radius=3.0)
    with pytest.raises(RuntimeError):
        sm.edge_flange('right', 20.0)
    with pytest.raises(RuntimeError):
        sm.unfold()
    sm.base_flange(100.0, 80.0)
    with pytest.raises(ValueError):
        sm.edge_flange('invalid', 20.0)
    with pytest.raises(ValueError):
        sm.edge_flange('right', 4.0)
    with pytest.raises(ValueError):
        sm.hem('right', 12.0, hem_type='open', gap=0.0)


def test_edge_flange_relief_is_atomic():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0)
    sm.base_flange(100.0, 50.0)
    with pytest.raises(
        ValueError,
        match=r'^Bend relief depth \(0\.5 mm\) must be at least the outside setback \(2\.000 mm\)\.$',
    ):
        sm.edge_flange('right', 20.0, relief=('rectangular', 2.0, 0.5))
    assert sm._flanges == []
    assert sm._reliefs == []
    sm.edge_flange('right', 20.0, relief=('rectangular', 2.0, 3.0))
    assert len(sm._flanges) == 1
    assert len(sm._reliefs) == 1


@pytest.mark.parametrize('relief_type', ['obround', 'tear'])
def test_relief_type_not_supported_yet(relief_type):
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0)
    sm.base_flange(100.0, 50.0)
    msg = rf"^relief type '{relief_type}' is not supported yet; use 'rectangular'$"
    with pytest.raises(ValueError, match=msg):
        sm.bend_relief('right', relief_type=relief_type)
    with pytest.raises(ValueError, match=msg):
        sm.edge_flange('right', 20.0, relief=(relief_type, 2.0, 3.0))
    assert sm._flanges == []
    assert sm._reliefs == []


_SHARED_CORNER_RELIEF = (
    r'^bend relief at a corner shared with another flange is not supported; '
    r'the corner is already filled$'
)


def test_shared_corner_relief_refused_flange_then_relief():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0)
    sm.base_flange(100.0, 50.0)
    sm.edge_flange('right', 20.0)
    sm.edge_flange('front', 20.0)
    n_fl, n_rel = len(sm._flanges), len(sm._reliefs)
    contour = sm.unfold().outer_contour
    with pytest.raises(ValueError, match=_SHARED_CORNER_RELIEF):
        sm.bend_relief('right', width=2.0, depth=3.0, position='start')
    assert len(sm._flanges) == n_fl
    assert len(sm._reliefs) == n_rel
    assert sm.unfold().outer_contour == contour


def test_shared_corner_relief_refused_relief_then_flange():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0)
    sm.base_flange(100.0, 50.0)
    sm.edge_flange('right', 20.0)
    sm.bend_relief('right', width=2.0, depth=3.0, position='start')
    n_fl, n_rel = len(sm._flanges), len(sm._reliefs)
    contour = sm.unfold().outer_contour
    with pytest.raises(ValueError, match=_SHARED_CORNER_RELIEF):
        sm.edge_flange('front', 20.0)
    assert len(sm._flanges) == n_fl
    assert len(sm._reliefs) == n_rel
    assert sm.unfold().outer_contour == contour


def test_shared_corner_relief_refused_both():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0)
    sm.base_flange(100.0, 50.0)
    sm.edge_flange('right', 20.0)
    sm.edge_flange('front', 20.0)
    n_fl, n_rel = len(sm._flanges), len(sm._reliefs)
    contour = sm.unfold().outer_contour
    with pytest.raises(ValueError, match=_SHARED_CORNER_RELIEF):
        sm.bend_relief('right', width=2.0, depth=3.0, position='both')
    assert len(sm._flanges) == n_fl
    assert len(sm._reliefs) == n_rel
    with pytest.raises(ValueError, match=_SHARED_CORNER_RELIEF):
        sm.edge_flange('back', 20.0, relief=('rectangular', 2.0, 3.0))
    assert len(sm._flanges) == n_fl
    assert len(sm._reliefs) == n_rel
    assert sm.unfold().outer_contour == contour


def test_free_end_relief_at_meeting_flanges_allowed():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0)
    sm.base_flange(100.0, 50.0)
    sm.edge_flange('right', 20.0)
    sm.edge_flange('front', 20.0)
    sm.bend_relief('right', width=2.0, depth=3.0, position='end')
    assert len(sm._reliefs) == 1
    fp = sm.unfold()
    _segments_axis_aligned(fp.outer_contour)
    _polygon_simple(fp.outer_contour)


def test_relief_width_must_be_less_than_edge():
    sm = SheetMetalPart(thickness=1.0, bend_radius=1.0)
    sm.base_flange(100.0, 50.0)
    with pytest.raises(
        ValueError,
        match=(
            r'^Bend relief width \(60\.0 mm\) on 2 end\(s\) must be '
            r'less than the front edge length \(100\.0 mm\)\.$'
        ),
    ):
        sm.edge_flange('front', 20.0, relief=('rectangular', 60.0, 3.0))
    assert sm._flanges == []
    assert sm._reliefs == []
    sm.edge_flange('front', 20.0)
    with pytest.raises(
        ValueError,
        match=(
            r'^Bend relief width \(60\.0 mm\) on 2 end\(s\) must be '
            r'less than the front edge length \(100\.0 mm\)\.$'
        ),
    ):
        sm.bend_relief('front', width=60.0, depth=3.0)
    assert sm._reliefs == []


def test_sheet_metal_package_imports_no_occ():
    proc = subprocess.run(
        [
            sys.executable,
            '-c',
            'import sys\n'
            'import kenforma.sheet_metal\n'
            'occ = [n for n in sys.modules if n == "OCC" or n.startswith("OCC.")]\n'
            'assert not occ, occ\n',
        ],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


@pytest.mark.skipif(
    os.environ.get('KF_SM_OCC_BLOCK') == '1',
    reason='inner subprocess of the OCC-blocked collection pin',
)
def test_pure_tests_collect_and_pass_with_occ_blocked():
    env = os.environ.copy()
    env['KF_SM_OCC_BLOCK'] = '1'
    env['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
    pythonpath = str(REPO)
    if env.get('PYTHONPATH'):
        pythonpath = pythonpath + os.pathsep + env['PYTHONPATH']
    env['PYTHONPATH'] = pythonpath
    proc = subprocess.run(
        [
            sys.executable,
            '-c',
            'import sys\n'
            'sys.modules["OCC"] = None\n'
            'sys.modules["OCC.Core"] = None\n'
            'import pytest\n'
            'raise SystemExit(pytest.main(['
            '"-q", "-m", "not occ", "--tb=line", "-p", "no:cacheprovider",'
            ' "tests/test_sheet_metal.py"]))\n',
        ],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
