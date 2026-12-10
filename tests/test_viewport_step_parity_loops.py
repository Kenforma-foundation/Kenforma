"""Viewport SDF versus the STEP solid for one mixed extrude.

The viewport extrude emitter (``GlslSdfCompiler``, ``f.kind == 'extrude'``)
does not read these loops. It draws a mixed profile as a bounding-box
``sdf_box``, always XY-oriented, or it uses only the first polyline.
Each case in ``_cases()`` is a strict xfail
(``raises=AssertionError``) until the GPU loops unit draws that case
and drops its marker. A compile error is a failure, not an expected
failure. The STEP solid is the profile and must pass now, on the
same ids without those marks.

``compile_part_field`` is headless. ``FeatureBuildError`` or
``GlslFieldError`` from that compile is a test failure, not a skip.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from kenforma.export.step import export_step
from kenforma.geometry.sketch_frame import sketch_plane_frame
from kenforma.gpu.glsl_eval import compile_part_field
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


# (40·40 − π·5² − π·3² − 8·8) · 10 = 15360 − 340π mm³.
ANALYTIC_MM3 = 15360.0 - 340.0 * math.pi
DEPTH_MM = 10.0
_H_MM = 0.5
_GRID_SHIFT_MM = 0.25 + 0.0371
_MARGIN_MM = 1.0
_FIELD_TOL_M = 5e-5
_VOL_REL = 0.005

_XFAIL = pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason=('viewport extrude reads mixed loops as a bounding box; '
            'GPU loops unit'),
)


def _case_rows():
    """``(plane, spelling, offset_mm, id)`` shared by the STEP and SDF tests."""
    rows = []
    for plane in ('XY', 'XZ', 'YZ'):
        for spelling in ('lines', 'polyline'):
            rows.append((plane, spelling, 0.0, f'{plane}-{spelling}'))
    rows.append(('XZ', 'lines', 7.0, 'XZ-lines-offset7'))
    return rows


def _cases():
    """One strict xfail per case, so a loops unit can drop one marker."""
    return [
        pytest.param(
            plane, spelling, offset_mm, marks=_XFAIL, id=case_id)
        for plane, spelling, offset_mm, case_id in _case_rows()
    ]


def _solid_cases():
    """The same seven ids as ``_cases``, without the viewport xfail.

    ``test_step_solid_matches_analytic`` already passes. The marks on
    ``_cases()`` would turn those passes into strict XPASS.
    """
    return [
        pytest.param(plane, spelling, offset_mm, id=case_id)
        for plane, spelling, offset_mm, case_id in _case_rows()
    ]


def _part(name):
    return Part(units=UnitSystem(length=mm, angle=degree),
                name=name, material=Material.aluminum())


def _square(sk, x0, y0, size, prefix):
    a = sk.point(x0 * mm, y0 * mm, name=prefix + 'A')
    b = sk.point((x0 + size) * mm, y0 * mm, name=prefix + 'B')
    c = sk.point((x0 + size) * mm, (y0 + size) * mm, name=prefix + 'C')
    d = sk.point(x0 * mm, (y0 + size) * mm, name=prefix + 'D')
    sk.line(a, b, name=prefix + '1')
    sk.line(b, c, name=prefix + '2')
    sk.line(c, d, name=prefix + '3')
    sk.line(d, a, name=prefix + '4')


def _circle(sk, x, y, radius, name):
    center = sk.point(x * mm, y * mm, name=name + '_c')
    sk.circle(center, radius * mm, name=name)


def _build(plane, spelling, offset_mm):
    """40×40 plate, two round holes, one square hole, depth 10 mm."""
    part = _part(f'{plane}_{spelling}_{offset_mm:g}')
    base = getattr(part, f'{plane}_plane')
    sketch_plane = (base if offset_mm == 0.0
                    else part.offset_plane(base, offset_mm * mm))

    @part.sketch(sketch_plane, name='sk')
    def sk_(sk):
        if spelling == 'lines':
            _square(sk, 0, 0, 40, 'S')
        else:
            sk.polyline([
                (0 * mm, 0 * mm), (40 * mm, 0 * mm),
                (40 * mm, 40 * mm), (0 * mm, 40 * mm),
            ], name='Outline')
        _circle(sk, 12, 12, 5, 'H1')
        _circle(sk, 28, 12, 3, 'H2')
        # 8×8 hole spanning x and y from 24 to 32.
        _square(sk, 24, 24, 8, 'H3')
        return sk

    part.extrude(sk_, depth=DEPTH_MM * mm, name='Pad')
    return part, sketch_plane


def _world_m(frame, u_mm, v_mm, axial_mm):
    """Sketch millimetres and axial millimetres from the plane, in metres.

    ``axial_mm`` is along ``frame.normal``, added to the plane origin.
    XY at off is ``(u, v, off)``, XZ is ``(u, off, v)``, YZ is
    ``(off, u, v)``.
    """
    u = u_mm * 1e-3
    v = v_mm * 1e-3
    axial = axial_mm * 1e-3
    origin, ax, ay, normal = (
        frame.origin, frame.ax_x, frame.ax_y, frame.normal)
    return (
        origin[0] + u * ax[0] + v * ay[0] + axial * normal[0],
        origin[1] + u * ax[1] + v * ay[1] + axial * normal[1],
        origin[2] + u * ax[2] + v * ay[2] + axial * normal[2],
    )


def _inplane_samples():
    """``(u_mm, v_mm, label, expected_mm or None)``.

    ``expected_mm`` is the signed distance, positive outside the
    material. ``None`` is a sign check only. Every point is at least
    0.25 mm from a wall; the rims sit 0.25 mm off one.
    """
    samples = [
        (12.0, 12.0, 'H1 centre', 5.0),
        (28.0, 12.0, 'H2 centre', 3.0),
        (28.0, 28.0, 'H3 centre', 4.0),
    ]
    for u, v, label in (
        (20.0, 20.0, 'web centre'),
        (4.0, 20.0, 'web left'),
        (20.0, 4.0, 'web bottom'),
        (36.0, 20.0, 'web right'),
        (20.0, 36.0, 'web top'),
    ):
        samples.append((u, v, label, None))
    for u, v, label in (
        (-2.0, 20.0, 'outside left'),
        (42.0, 20.0, 'outside right'),
        (20.0, -2.0, 'outside bottom'),
        (20.0, 42.0, 'outside top'),
    ):
        samples.append((u, v, label, None))
    samples.extend(_rim_samples())
    return samples


def _rim_samples():
    """Four directions on each hole, 0.25 mm either side of the wall."""
    samples = []
    for name, cx, cy, radius in (('H1', 12.0, 12.0, 5.0),
                                 ('H2', 28.0, 12.0, 3.0)):
        for du, dv, side in ((1, 0, '+u'), (-1, 0, '-u'),
                             (0, 1, '+v'), (0, -1, '-v')):
            samples.append((
                cx + du * (radius - 0.25), cy + dv * (radius - 0.25),
                f'{name} {side} hole', 0.25,
            ))
            samples.append((
                cx + du * (radius + 0.25), cy + dv * (radius + 0.25),
                f'{name} {side} web', -0.25,
            ))
    # Square hole walls x = 24 and 32, y = 24 and 32. Centre (28, 28).
    for u, v, label, expected in (
        (31.75, 28.0, 'H3 +u hole', 0.25),
        (32.25, 28.0, 'H3 +u web', -0.25),
        (24.25, 28.0, 'H3 -u hole', 0.25),
        (23.75, 28.0, 'H3 -u web', -0.25),
        (28.0, 31.75, 'H3 +v hole', 0.25),
        (28.0, 32.25, 'H3 +v web', -0.25),
        (28.0, 24.25, 'H3 -v hole', 0.25),
        (28.0, 23.75, 'H3 -v web', -0.25),
    ):
        samples.append((u, v, label, expected))
    return samples


def _sign_of(expected_mm, label):
    """+1 outside the material, −1 inside."""
    if expected_mm is not None:
        return 1.0 if expected_mm > 0.0 else -1.0
    if label.startswith('web'):
        return -1.0
    return 1.0


def _points_m(frame, axial_mm, extra=()):
    rows = []
    meta = []
    for u, v, label, expected in _inplane_samples():
        rows.append(_world_m(frame, u, v, axial_mm))
        meta.append((label, expected))
    for u, v, label, expected, axial in extra:
        rows.append(_world_m(frame, u, v, axial))
        meta.append((label, expected))
    return np.asarray(rows, dtype=np.float64), meta


def _analytic_caps():
    """Outside the near cap and past the far cap, along +normal."""
    return (
        (20.0, 20.0, 'cap before', None, -2.0),
        (20.0, 20.0, 'cap after', None, DEPTH_MM + 2.0),
    )


def _aabb_mm(frame):
    """World AABB of the analytic solid, in millimetres."""
    corners = [
        _world_m(frame, u, v, t)
        for u in (0.0, 40.0)
        for v in (0.0, 40.0)
        for t in (0.0, DEPTH_MM)
    ]
    arr = np.asarray(corners) * 1e3
    lo = arr.min(axis=0)
    hi = arr.max(axis=0)
    return (*lo, *hi)


def _cell_centers_m(bounds_mm):
    """Centres of a 0.5 mm grid over ``bounds_mm``, origin shifted.

    ``bounds_mm`` is ``(xmin, ymin, zmin, xmax, ymax, zmax)`` already
    expanded by the caller. The first centre on each axis is
    ``lo + (0.25 + 0.0371)`` mm.
    """
    axes = []
    for lo, hi in zip(bounds_mm[:3], bounds_mm[3:]):
        start = lo + _GRID_SHIFT_MM
        count = int(math.floor((hi - start) / _H_MM + 1e-9)) + 1
        if count <= 0:
            return np.zeros((0, 3))
        cols = start + np.arange(count) * _H_MM
        cols = cols[cols <= hi + 1e-6]
        axes.append(cols)
    xx, yy, zz = np.meshgrid(axes[0], axes[1], axes[2], indexing='ij')
    return np.stack(
        [xx.ravel(), yy.ravel(), zz.ravel()], axis=1) * 1e-3


def _expand_mm(bounds_mm, margin=_MARGIN_MM):
    xmin, ymin, zmin, xmax, ymax, zmax = bounds_mm
    return (xmin - margin, ymin - margin, zmin - margin,
            xmax + margin, ymax + margin, zmax + margin)


def _grid_volume_mm3(field, bounds_mm):
    centers = _cell_centers_m(_expand_mm(bounds_mm))
    values = field(centers)
    inside = int(np.count_nonzero(values < 0.0))
    return inside * (_H_MM * 1e-3) ** 3 * 1e9


def _assert_field(field, points, meta):
    values = field(points)
    for value, (label, expected) in zip(values, meta):
        sign = _sign_of(expected, label)
        if sign < 0.0:
            assert value < 0.0, f'{label} should be inside, field={value}'
        else:
            assert value > 0.0, f'{label} should be outside, field={value}'
        if expected is not None:
            assert abs(value - expected * 1e-3) <= _FIELD_TOL_M, (
                f'{label}: field {value} m, expected {expected * 1e-3} m')


@pytest.mark.parametrize('plane,spelling,offset_mm', _cases())
def test_viewport_field_matches_analytic_mixed_profile(
        plane, spelling, offset_mm):
    part, sketch_plane = _build(plane, spelling, offset_mm)
    frame = sketch_plane_frame(sketch_plane)
    assert frame is not None
    field = compile_part_field(part)
    points, meta = _points_m(frame, DEPTH_MM / 2.0, _analytic_caps())
    _assert_field(field, points, meta)
    volume = _grid_volume_mm3(field, _aabb_mm(frame))
    assert abs(volume - ANALYTIC_MM3) / ANALYTIC_MM3 <= _VOL_REL, (
        f'grid volume {volume:.2f} mm³, analytic {ANALYTIC_MM3:.2f} mm³')


def _read_solid(path):
    """The one solid a STEP reader transfers, and its volume in mm³."""
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_Reader
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    reader = STEPControl_Reader()
    assert reader.ReadFile(str(path)) == IFSelect_RetDone
    reader.TransferRoots()
    shape = reader.OneShape()
    solids = []
    explorer = TopExp_Explorer(shape, TopAbs_SOLID)
    while explorer.More():
        solids.append(topods.Solid(explorer.Current()))
        explorer.Next()
    assert len(solids) == 1
    solid = solids[0]
    assert BRepCheck_Analyzer(solid).IsValid()
    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    box = Bnd_Box()
    brepbndlib.Add(solid, box)
    return solid, float(props.Mass()), box.Get()


def _axial_samples_from_box(frame, box_mm):
    """Mid-depth and the two cap outsides, from the solid's extent.

    The extrude sign is whatever the box says along the plane normal,
    not a hard-coded ``+``.
    """
    xmin, ymin, zmin, xmax, ymax, zmax = box_mm
    normal = np.asarray(frame.normal, dtype=np.float64)
    corners = np.array([
        [x, y, z]
        for x in (xmin, xmax)
        for y in (ymin, ymax)
        for z in (zmin, zmax)
    ])
    projected = corners @ normal
    t_min = float(projected.min())
    t_max = float(projected.max())
    plane_t = float(np.dot(frame.origin, normal) * 1e3)
    mid = (t_min + t_max) / 2.0 - plane_t
    before = t_min - 2.0 - plane_t
    after = t_max + 2.0 - plane_t
    return mid, (
        (20.0, 20.0, 'cap before', None, before),
        (20.0, 20.0, 'cap after', None, after),
    )


def _classify(solid, points_m):
    from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
    from OCC.Core.TopAbs import TopAbs_IN, TopAbs_ON, TopAbs_OUT
    from OCC.Core.gp import gp_Pnt

    states = []
    for x_m, y_m, z_m in points_m:
        probe = BRepClass3d_SolidClassifier(
            solid, gp_Pnt(x_m * 1e3, y_m * 1e3, z_m * 1e3), 1e-6)
        state = probe.State()
        assert state in (TopAbs_IN, TopAbs_OUT), (
            f'classifier returned ON or unknown at '
            f'{(x_m * 1e3, y_m * 1e3, z_m * 1e3)}')
        states.append(state)
    return states


@pytest.mark.occ
@pytest.mark.parametrize('plane,spelling,offset_mm', _solid_cases())
def test_step_solid_matches_analytic(plane, spelling, offset_mm, tmp_path):
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from OCC.Core.TopAbs import TopAbs_IN

    part, sketch_plane = _build(plane, spelling, offset_mm)
    path = tmp_path / 'part.step'
    result = export_step(part, path)
    assert result.success, result.errors
    solid, volume, box = _read_solid(path)
    assert volume == pytest.approx(ANALYTIC_MM3, abs=0.001)
    frame = sketch_plane_frame(sketch_plane)
    mid, caps = _axial_samples_from_box(frame, box)
    points, meta = _points_m(frame, mid, caps)
    states = _classify(solid, points)
    for state, (label, expected) in zip(states, meta):
        inside = state == TopAbs_IN
        want_inside = _sign_of(expected, label) < 0.0
        assert inside is want_inside, (
            f'{label}: solid is {"IN" if inside else "OUT"}, '
            f'analytic is {"inside" if want_inside else "outside"}')


@pytest.mark.occ
@pytest.mark.parametrize('plane,spelling,offset_mm', _cases())
def test_viewport_field_matches_step_solid(
        plane, spelling, offset_mm, tmp_path):
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from OCC.Core.TopAbs import TopAbs_IN

    part, sketch_plane = _build(plane, spelling, offset_mm)
    path = tmp_path / 'part.step'
    result = export_step(part, path)
    assert result.success, result.errors
    solid, volume, box = _read_solid(path)
    frame = sketch_plane_frame(sketch_plane)
    mid, caps = _axial_samples_from_box(frame, box)
    points, meta = _points_m(frame, mid, caps)
    states = _classify(solid, points)
    field = compile_part_field(part)
    values = field(points)
    for state, value, (label, _expected) in zip(states, values, meta):
        inside = state == TopAbs_IN
        assert (value < 0.0) is inside, (
            f'{label}: field {value} m, solid is '
            f'{"IN" if inside else "OUT"}')
    grid = _grid_volume_mm3(field, box)
    assert abs(grid - volume) / volume <= _VOL_REL, (
        f'grid volume {grid:.2f} mm³, STEP {volume:.2f} mm³')
