"""
tests/test_thread_feature_occ.py
================================
B-rep for ``Part.thread``: ISO 68-1 helical solid, diameter match,
reversed-edge invariance, measured pitch, and a rebuild round-trip.

Requires pythonocc-core.

Run with:
    pytest tests/test_thread_feature_occ.py -v
"""

from __future__ import annotations

import json
import math
import textwrap
from types import SimpleNamespace

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip(
    'OCC.Core', reason='pythonocc-core required for thread B-rep')


from kenforma.export._step import thread as thread_mod
from kenforma.export._step.errors import FeatureBuildError
from kenforma.export.step import FeatureEvaluator
from kenforma.part import Material, Part
from kenforma.part.thread import NOT_CIRCULAR, iso_68_1_minor_si
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, execute_kenforma_source, mm


def _iso_minor_radius_mm(major_mm=6.0, pitch_mm=1.0):
    return iso_68_1_minor_si(major_mm * 1e-3, pitch_mm * 1e-3) * 500.0


def _iso_68_1_volume_mm3(major_mm, pitch_mm, length_mm, *, groove: bool):
    """Independent ISO 68-1 Pappus volume.

    Derived from ISO 68-1:1998, not from the builder helpers:
    H = (√3/2)·P, h = 5H/8, crest P/8, root P/4.
    turns = length/pitch. The far-plane clip of one tooth of
    axial width W is a separate term (half a tooth of width W).
    """
    height = (math.sqrt(3.0) / 2.0) * pitch_mm
    depth = 5.0 * height / 8.0
    crest = pitch_mm / 8.0
    root = pitch_mm / 4.0
    if groove:
        wide = pitch_mm - crest
        narrow = root
        r_wide = major_mm / 2.0
        sign = -1.0
    else:
        wide = pitch_mm - root
        narrow = crest
        r_wide = major_mm / 2.0 - depth
        sign = 1.0
    area = 0.5 * (wide + narrow) * depth
    centroid = depth * (2.0 * narrow + wide) / (3.0 * (wide + narrow))
    r_c = r_wide + sign * centroid
    turns = length_mm / pitch_mm
    v_full = area * 2.0 * math.pi * r_c * turns
    # Flush far-plane cut of one tooth of axial width ``wide``.
    v_flush_trim = 0.5 * area * 2.0 * math.pi * r_c * (wide / pitch_mm)
    return v_full - v_flush_trim


def _volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _is_valid(shape) -> bool:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    return bool(BRepCheck_Analyzer(shape).IsValid())


def _is_closed(shape) -> bool:
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    walk = TopExp_Explorer(shape, TopAbs_SHELL)
    while walk.More():
        if not BRep_Tool.IsClosed(walk.Current()):
            return False
        walk.Next()
    return True


def _solid_count(shape) -> int:
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    seen = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, TopAbs_SOLID)
    while walk.More():
        seen.Add(walk.Current())
        walk.Next()
    return int(seen.Size())


def _bbox(shape):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    return box.Get()


def _evaluate(part):
    shape, _solids = FeatureEvaluator(part).evaluate()
    assert shape is not None
    assert _is_valid(shape)
    return shape


def _shaft(*, radius_mm=None, thread=False, method='extrude',
           length_mm=10.0, depth_mm=20.0, name='M6'):
    if radius_mm is None:
        radius_mm = (
            3.0 if method == 'cut' else _iso_minor_radius_mm())
    part = Part(
        name='shaft',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        c = sk.point(0 * mm, 0 * mm)
        sk.circle(c, radius=radius_mm * mm)
        return sk

    part.extrude(outline, depth=depth_mm * mm, name='Boss')
    if thread:
        part.thread(
            'Boss.top.edge_0', spec='M6x1', length=length_mm * mm,
            method=method, name=name,
        )
    return part


def _box_with_hole():
    part = Part(
        name='block',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='block')
    def block(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 20 * mm), (0 * mm, 20 * mm),
        ])
        return sk

    part.extrude(block, depth=20 * mm, name='Boss')
    minor = _iso_minor_radius_mm()

    @part.sketch(part.offset_plane(part.XY_plane, offset=20 * mm), name='bore')
    def bore(sk):
        c = sk.point(10 * mm, 10 * mm)
        sk.circle(c, radius=minor * mm)
        return sk

    part.cut_extrude(bore, depth=20 * mm, name='Cut')
    return part


def _box_with_major_hole(major_mm, *, size=20.0, depth=20.0, centre=None):
    """Block with a major-diameter bore. Default host is the 20 mm
    corner box that radially inverted M8/M10 under WithCorrection.
    """
    if centre is None:
        centre = (size / 2.0, size / 2.0)
    part = Part(
        name='block',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='block')
    def block(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (size * mm, 0 * mm),
            (size * mm, size * mm), (0 * mm, size * mm),
        ])
        return sk

    part.extrude(block, depth=depth * mm, name='Boss')

    @part.sketch(
        part.offset_plane(part.XY_plane, offset=depth * mm), name='bore')
    def bore(sk):
        c = sk.point(centre[0] * mm, centre[1] * mm)
        sk.circle(c, radius=(major_mm / 2.0) * mm)
        return sk

    part.cut_extrude(bore, depth=depth * mm, name='Cut')
    return part, centre


def _box_with_bore(radius_mm, *, size=20.0, depth=20.0, centre=None):
    """20 mm block with a bore of ``radius_mm`` at the box centre."""
    return _box_with_major_hole(
        2.0 * radius_mm, size=size, depth=depth, centre=centre)


def _iso_depth_mm(pitch_mm):
    return 5.0 * (math.sqrt(3.0) / 2.0) * pitch_mm / 8.0


def _iso_68_1_width_at_depth_mm(pitch_mm, frac_from_major):
    """ISO 68-1 groove width at ``frac`` of 5H/8 in from the major."""
    return _iso_68_1_width_from_wide_mm(
        pitch_mm, frac_from_major, groove=True)


def _iso_68_1_width_from_wide_mm(pitch_mm, frac_from_wide, *, groove):
    """ISO 68-1 width at ``frac`` of 5H/8 in from the wide flat.

    Groove (external cut / internal extrude): wide 7P/8 at the major.
    Tooth (external extrude / internal cut): wide 3P/4 at the minor.
    """
    depth = _iso_depth_mm(pitch_mm)
    wide = (7.0 * pitch_mm / 8.0) if groove else (3.0 * pitch_mm / 4.0)
    return wide - 2.0 * frac_from_wide * depth * math.tan(math.radians(30.0))


def _radius_from_wide_mm(major_mm, pitch_mm, frac_from_wide, *, groove):
    depth = _iso_depth_mm(pitch_mm)
    r_major = major_mm / 2.0
    if groove:
        return r_major - frac_from_wide * depth
    return (r_major - depth) + frac_from_wide * depth


def _axial_segment_widths(shape, radius_mm, centre=(0.0, 0.0),
                          z0=2.0, z1=18.0):
    """Gaps between axial-line section vertices at ``radius_mm``."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCC.Core.TopAbs import TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.gp import gp_Pnt

    start = gp_Pnt(centre[0] + radius_mm, centre[1], z0)
    end = gp_Pnt(centre[0] + radius_mm, centre[1], z1)
    section = BRepAlgoAPI_Section(
        shape, BRepBuilderAPI_MakeEdge(start, end).Edge())
    section.Build()
    if not section.IsDone():
        return []
    zs = []
    walk = TopExp_Explorer(section.Shape(), TopAbs_VERTEX)
    while walk.More():
        zs.append(BRep_Tool.Pnt(walk.Current()).Z())
        walk.Next()
    zs = sorted(set(round(z, 6) for z in zs))
    return [zs[i + 1] - zs[i] for i in range(len(zs) - 1)]


def _first_circular_edge(part, face_id: str) -> str:
    for edge in part.named_face(face_id).edges:
        frame = edge.frame()
        if frame is not None and frame.is_circle:
            return edge.identifier
    raise AssertionError(f'no circular edge on {face_id}')


def _circular_edge_ids(part, face_id: str) -> list[str]:
    ids = []
    for edge in part.named_face(face_id).edges:
        frame = edge.frame()
        if frame is not None and frame.is_circle:
            ids.append(edge.identifier)
    if not ids:
        raise AssertionError(f'no circular edge on {face_id}')
    return ids


def _m6_tap_radius_mm():
    from kenforma.thread import thread_spec
    return thread_spec('M6x1').tap_drill_mm / 2.0


def _plate_tap_from_pad_top(*, depth_mm=10.0, cut_mm=10.0, size_mm=40.0):
    """Official typist hole: sketch on ``Pad.top``, Ø5.0 M6 tap-drill.

    ``plane_from_face('Pad.top')`` origins at the face centroid, so a
    sketch point of (size/2, size/2) lands on a plate corner. The
    cylindrical wall is then a sector, which is the misclassification.
    """
    part = Part(
        name='plate',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )
    size = size_mm * mm

    @part.sketch(part.XY_plane, name='plate')
    def plate(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (size, 0 * mm),
            (size, size), (0 * mm, size),
        ])
        return sk

    part.extrude(plate, depth=depth_mm * mm, name='Pad')
    tap_r = _m6_tap_radius_mm()

    @part.sketch(part.plane_from_face('Pad.top'), name='hole')
    def hole(sk):
        c = sk.point((size_mm / 2.0) * mm, (size_mm / 2.0) * mm)
        sk.circle(c, radius=tap_r * mm)
        return sk

    part.cut_extrude(hole, depth=cut_mm * mm, name='Cut')
    return part


def _offset_plane_tap_host():
    """20 mm block, tap-drill through-cut from ``offset_plane`` at the top."""
    from kenforma.thread import thread_spec

    tap_mm = thread_spec('M6x1').tap_drill_mm
    part = Part(
        name='block',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='block')
    def block(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 20 * mm), (0 * mm, 20 * mm),
        ])
        return sk

    part.extrude(block, depth=20 * mm, name='Boss')

    @part.sketch(part.offset_plane(part.XY_plane, offset=20 * mm), name='bore')
    def bore(sk):
        c = sk.point(10 * mm, 10 * mm)
        sk.circle(c, radius=(tap_mm / 2.0) * mm)
        return sk

    part.cut_extrude(bore, depth=20 * mm, name='Cut')
    return part


def _thin_wall_tap_from_pad_top(*, wall_mm=0.15, size_mm=20.0, depth_mm=10.0):
    """Ø5.0 through-hole from ``Pad.top`` with ``wall_mm`` left to −X.

    ``wall_mm`` 0.15 is thinner than the 0.25 mm classify probe, so the
    UV sample whose radial is −X is inconclusive. Later UV samples
    through the bulk decide INTERNAL.
    """
    from kenforma.geometry.face_frame import named_face_frame

    tap_r = _m6_tap_radius_mm()
    part = Part(
        name='plate',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )
    size = size_mm * mm

    @part.sketch(part.XY_plane, name='plate')
    def plate(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (size, 0 * mm),
            (size, size), (0 * mm, size),
        ])
        return sk

    part.extrude(plate, depth=depth_mm * mm, name='Pad')
    origin = named_face_frame(part, 'Pad.top').point
    lx = (tap_r + wall_mm) - origin[0] * 1000.0
    ly = (size_mm / 2.0) - origin[1] * 1000.0

    @part.sketch(part.plane_from_face('Pad.top'), name='hole')
    def hole(sk):
        c = sk.point(lx * mm, ly * mm)
        sk.circle(c, radius=tap_r * mm)
        return sk

    part.cut_extrude(hole, depth=depth_mm * mm, name='Cut')
    return part


def _probe_args(part, selector, *, along_mm=5.0, pitch_mm=1.0):
    """Host solid and cylinder args for ``_cylinder_is_internal``."""
    from kenforma.geometry.edge import edge_frame_from_occ

    evaluator = FeatureEvaluator(part)
    solid, _solids = evaluator.evaluate()
    frame, occ_edge, cyl = thread_mod._circular_edge(
        evaluator, SimpleNamespace(name='probe'),
        {'edge': selector}, solid)
    reframed = edge_frame_from_occ(occ_edge)
    if reframed is not None:
        frame = reframed
    center_mm = thread_mod._scale3(frame.point, 1000.0)
    axis = thread_mod._axis_into_cylinder(cyl, center_mm)
    assert axis is not None
    return SimpleNamespace(
        solid=solid,
        center_mm=center_mm,
        axis=axis,
        radial=thread_mod._radial(axis),
        radius_mm=float(frame.radius) * 1000.0,
        along_mm=along_mm,
        pitch_mm=pitch_mm,
        cyl=cyl,
    )


def _build_time_internal(part, selector, *, along_mm=5.0, pitch_mm=1.0):
    """``_cylinder_is_internal`` on the host solid, before a thread."""
    args = _probe_args(part, selector, along_mm=along_mm, pitch_mm=pitch_mm)
    return thread_mod._cylinder_is_internal(
        args.solid, args.center_mm, args.axis, args.radial,
        args.radius_mm, args.along_mm, args.pitch_mm, args.cyl)


def _vertex_radii_mm(shape, centre=(0.0, 0.0)):
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer

    radii = []
    walk = TopExp_Explorer(shape, TopAbs_VERTEX)
    while walk.More():
        pnt = BRep_Tool.Pnt(walk.Current())
        radii.append(math.hypot(pnt.X() - centre[0], pnt.Y() - centre[1]))
        walk.Next()
    return radii


def _axial_span_mm(shape):
    _xmin, _ymin, zmin, _xmax, _ymax, zmax = _bbox(shape)
    return zmin, zmax


def _vertex_z_span_mm(shape):
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer

    zs = []
    walk = TopExp_Explorer(shape, TopAbs_VERTEX)
    while walk.More():
        zs.append(BRep_Tool.Pnt(walk.Current()).Z())
        walk.Next()
    if not zs:
        raise AssertionError('shape has no vertices')
    return min(zs), max(zs)


def _volume_below_z(shape, z_max_mm):
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    xmin, ymin, zmin, xmax, ymax, _zmax = _bbox(shape)
    pad = 2.0
    origin = gp_Pnt(xmin - pad, ymin - pad, zmin - pad)
    ax2 = gp_Ax2(origin, gp_Dir(0.0, 0.0, 1.0), gp_Dir(1.0, 0.0, 0.0))
    box = BRepPrimAPI_MakeBox(
        ax2,
        (xmax - xmin) + 2.0 * pad,
        (ymax - ymin) + 2.0 * pad,
        (z_max_mm - zmin) + pad,
    ).Shape()
    common = BRepAlgoAPI_Common(shape, box)
    common.Build()
    assert common.IsDone()
    return _volume(common.Shape())


def _stepped_host(*, radius_mm, length_mm=10.0, shoulder_mm=8.0):
    """Boss of ``length_mm`` on a larger shoulder. Thread span == boss."""
    part = Part(
        name='step',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='shoulder')
    def shoulder(sk):
        sk.polyline([
            (-10 * mm, -10 * mm), (10 * mm, -10 * mm),
            (10 * mm, 10 * mm), (-10 * mm, 10 * mm),
        ])
        return sk

    part.extrude(shoulder, depth=shoulder_mm * mm, name='Shoulder')

    @part.sketch(
        part.offset_plane(part.XY_plane, offset=shoulder_mm * mm),
        name='boss',
    )
    def boss(sk):
        c = sk.point(0 * mm, 0 * mm)
        sk.circle(c, radius=radius_mm * mm)
        return sk

    part.extrude(boss, depth=length_mm * mm, name='Boss')
    return part


def _flat_widths_at_radius(shape, radius_mm, centre=(0.0, 0.0),
                           lo=0.05, hi=0.40):
    """Axial gaps of section vertices near ``radius_mm``."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.TopAbs import TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.gp import gp_Pln, gp_Pnt, gp_Dir

    plane = gp_Pln(
        gp_Pnt(centre[0], centre[1], 0.0), gp_Dir(0.0, 1.0, 0.0))
    face = BRepBuilderAPI_MakeFace(plane).Face()
    section = BRepAlgoAPI_Section(shape, face)
    section.Build()
    if not section.IsDone():
        return []
    zs = []
    walk = TopExp_Explorer(section.Shape(), TopAbs_VERTEX)
    while walk.More():
        pnt = BRep_Tool.Pnt(walk.Current())
        radial = math.hypot(pnt.X() - centre[0], pnt.Y() - centre[1])
        if abs(radial - radius_mm) <= 0.03:
            zs.append(pnt.Z())
        walk.Next()
    zs = sorted(zs)
    widths = []
    used = set()
    for i, z0 in enumerate(zs):
        if i in used:
            continue
        for j in range(i + 1, len(zs)):
            if j in used:
                continue
            gap = abs(zs[j] - z0)
            if lo <= gap <= hi:
                widths.append(gap)
                used.add(i)
                used.add(j)
                break
    return widths


def _has_flat(widths, expected, *, tol=0.03):
    return any(abs(w - expected) <= tol for w in widths)


def _pitch_spacings(shape, radius_mm, centre=(0.0, 0.0)):
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCC.Core.TopAbs import TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.gp import gp_Pnt

    start = gp_Pnt(centre[0] + radius_mm, centre[1], -5.0)
    end = gp_Pnt(centre[0] + radius_mm, centre[1], 25.0)
    line = BRepBuilderAPI_MakeEdge(start, end).Edge()
    section = BRepAlgoAPI_Section(shape, line)
    section.Build()
    if not section.IsDone():
        return []
    zs = []
    walk = TopExp_Explorer(section.Shape(), TopAbs_VERTEX)
    while walk.More():
        zs.append(BRep_Tool.Pnt(walk.Current()).Z())
        walk.Next()
    zs = sorted(set(round(z, 6) for z in zs))
    return [zs[i + 1] - zs[i] for i in range(len(zs) - 1)]


# Independent ISO 68-1: turns = L/P, far-plane trim explicit.
_M6_EXTRUDE = _iso_68_1_volume_mm3(6.0, 1.0, 10.0, groove=False)
_M6_CUT = _iso_68_1_volume_mm3(6.0, 1.0, 10.0, groove=True)
_M6_HOLE = _iso_68_1_volume_mm3(6.0, 1.0, 10.0, groove=False)
_ISO_CREST = 1.0 / 8.0
_ISO_ROOT = 1.0 / 4.0
_ISO_DEPTH = 5.0 * (math.sqrt(3.0) / 2.0) / 8.0


class TestThreadExtrudeGeometry:

    def test_extrude_matches_iso_volume_and_major_diameter(self):
        bare = _evaluate(_shaft())
        threaded = _evaluate(_shaft(thread=True, method='extrude'))
        assert _is_closed(threaded)
        assert _solid_count(threaded) == 1
        delta = _volume(threaded) - _volume(bare)
        assert delta == pytest.approx(_M6_EXTRUDE, rel=0.03)
        assert 33.0 < delta < 39.0
        assert max(_vertex_radii_mm(threaded)) == pytest.approx(3.0, abs=0.02)
        z0, z1 = _axial_span_mm(bare)
        zt0, zt1 = _axial_span_mm(threaded)
        assert zt0 == pytest.approx(z0, abs=0.05)
        assert zt1 == pytest.approx(z1, abs=0.05)
        crest = _flat_widths_at_radius(threaded, 3.0 - 0.01, lo=0.08, hi=0.18)
        root = _flat_widths_at_radius(
            threaded, 3.0 - _ISO_DEPTH + 0.01, lo=0.20, hi=0.30)
        assert _has_flat(crest, _ISO_CREST), f'crest P/8 missing: {crest!r}'
        assert _has_flat(root, _ISO_ROOT), f'root P/4 missing: {root!r}'

    def test_cut_matches_iso_volume_and_keeps_major(self):
        part = _shaft(radius_mm=3.0)
        before = _volume(_evaluate(part))
        part.thread(
            'Boss.top.edge_0', spec='M6x1', length=10 * mm,
            method='cut', name='M6',
        )
        after_shape = _evaluate(part)
        delta = before - _volume(after_shape)
        assert delta == pytest.approx(_M6_CUT, rel=0.03)
        assert max(_vertex_radii_mm(after_shape)) == pytest.approx(3.0, abs=0.02)
        crest = _flat_widths_at_radius(after_shape, 3.0 - 0.01, lo=0.08, hi=0.18)
        root = _flat_widths_at_radius(
            after_shape, 3.0 - _ISO_DEPTH + 0.01, lo=0.20, hi=0.30)
        assert _has_flat(crest, _ISO_CREST), f'crest P/8 missing: {crest!r}'
        assert _has_flat(root, _ISO_ROOT), f'root P/4 missing: {root!r}'


class TestThreadCutGeometry:

    def test_cut_in_a_hole_matches_iso_volume(self):
        part = _box_with_hole()
        before = _volume(_evaluate(part))
        edge = _first_circular_edge(part, 'Cut.wall')
        part.thread(
            edge, spec='M6x1', length=10 * mm, method='cut', name='Tap',
        )
        after_shape = _evaluate(part)
        assert _is_closed(after_shape)
        assert _solid_count(after_shape) == 1
        delta = before - _volume(after_shape)
        assert delta == pytest.approx(_M6_HOLE, rel=0.03)
        assert 33.0 < delta < 39.0
        minor = _iso_minor_radius_mm()
        crest = _flat_widths_at_radius(
            after_shape, 3.0 - 0.01, centre=(10.0, 10.0), lo=0.08, hi=0.18)
        root = _flat_widths_at_radius(
            after_shape, minor + 0.01, centre=(10.0, 10.0), lo=0.20, hi=0.30)
        assert _has_flat(crest, _ISO_CREST), f'crest P/8 missing: {crest!r}'
        assert _has_flat(root, _ISO_ROOT), f'root P/4 missing: {root!r}'


_INTERNAL_EXTRUDE_SPECS = (
    ('M6x1', 6.0, 1.0),
    ('M8x1.25', 8.0, 1.25),
    ('M10x1.5', 10.0, 1.5),
    ('M12x1.75', 12.0, 1.75),
)


class TestThreadInternalExtrudeSizes:
    """Internal ``method='extrude'`` across sizes. No per-size branches."""

    @pytest.mark.parametrize('spec, major_mm, pitch_mm', _INTERNAL_EXTRUDE_SPECS)
    def test_internal_extrude_volume_matches_pappus(self, spec, major_mm,
                                                    pitch_mm):
        part, _centre = _box_with_major_hole(major_mm)
        before = _volume(_evaluate(part))
        edge = _first_circular_edge(part, 'Cut.wall')
        part.thread(
            edge, spec=spec, length=10 * mm, method='extrude', name='T')
        after = _evaluate(part)
        expected = _iso_68_1_volume_mm3(
            major_mm, pitch_mm, 10.0, groove=True)
        delta = _volume(after) - before
        assert delta == pytest.approx(expected, rel=0.03)

    @pytest.mark.parametrize('spec, major_mm, pitch_mm', _INTERNAL_EXTRUDE_SPECS)
    def test_internal_extrude_widths_match_iso(self, spec, major_mm, pitch_mm):
        part, centre = _box_with_major_hole(major_mm)
        edge = _first_circular_edge(part, 'Cut.wall')
        part.thread(
            edge, spec=spec, length=10 * mm, method='extrude', name='T')
        shape = _evaluate(part)
        height = (math.sqrt(3.0) / 2.0) * pitch_mm
        depth = 5.0 * height / 8.0
        for frac in (0.10, 0.50, 0.90):
            radius = major_mm / 2.0 - frac * depth
            expected = _iso_68_1_width_at_depth_mm(pitch_mm, frac)
            widths = _axial_segment_widths(shape, radius, centre)
            assert any(abs(w - expected) <= 0.001 for w in widths), (
                f'{spec} width at {frac:.0%} depth: {expected:.4f} '
                f'not in {widths!r}')


_ORIENT_TOL_MM = 0.005
_ORIENT_FRACS = (0.05, 0.95)
_ORIENT_SPECS = (
    ('M6x1', 6.0, 1.0),
    ('M8x1.25', 8.0, 1.25),
    ('M10x1.5', 10.0, 1.5),
    ('M12x1.75', 12.0, 1.75),
    ('M6x0.75', 6.0, 0.75),
    ('M8x1', 8.0, 1.0),
    ('M10x1.25', 10.0, 1.25),
    ('M12x1.25', 12.0, 1.25),
)
_ORIENT_CASES = (
    ('external', 'extrude'),
    ('external', 'cut'),
    ('internal', 'cut'),
)


def _orientation_host(side, method, major_mm, pitch_mm):
    if side == 'external':
        radius = (
            major_mm / 2.0 if method == 'cut'
            else _iso_minor_radius_mm(major_mm, pitch_mm))
        return _shaft(radius_mm=radius, thread=False), (0.0, 0.0), 'Boss.top.edge_0'
    radius = (
        major_mm / 2.0 if method == 'extrude'
        else _iso_minor_radius_mm(major_mm, pitch_mm))
    part, centre = _box_with_bore(radius)
    return part, centre, _first_circular_edge(part, 'Cut.wall')


class TestThreadCrestRootOrientation:
    """Width-at-depth crest/root orientation for the methods not
    covered by ``TestThreadInternalExtrudeSizes``. 5% / 95% from
    the wide flat: those swap under a radial inversion.
    """

    @pytest.mark.parametrize('spec, major_mm, pitch_mm', _ORIENT_SPECS)
    @pytest.mark.parametrize('side, method', _ORIENT_CASES)
    def test_width_at_depth_matches_crest_and_root(
            self, spec, major_mm, pitch_mm, side, method):
        part, centre, edge = _orientation_host(
            side, method, major_mm, pitch_mm)
        before_shape = _evaluate(part)
        before = _volume(before_shape)
        part.thread(
            edge, spec=spec, length=10 * mm, method=method, name='T')
        after = _evaluate(part)
        assert _is_valid(after)
        groove = (method == 'cut' and side == 'external')
        expected_vol = _iso_68_1_volume_mm3(
            major_mm, pitch_mm, 10.0, groove=groove)
        delta = (
            before - _volume(after) if method == 'cut'
            else _volume(after) - before)
        assert delta == pytest.approx(expected_vol, rel=0.03)
        for frac in _ORIENT_FRACS:
            radius = _radius_from_wide_mm(
                major_mm, pitch_mm, frac, groove=groove)
            expected = _iso_68_1_width_from_wide_mm(
                pitch_mm, frac, groove=groove)
            widths = _axial_segment_widths(after, radius, centre)
            assert any(abs(w - expected) <= _ORIENT_TOL_MM for w in widths), (
                f'{spec} {side} {method} width at {frac:.0%} from wide: '
                f'{expected:.4f} not in {widths!r}')


class TestThreadOccRefusal:

    def test_a_line_edge_is_refused_at_the_call(self):
        part = Part(
            name='block',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (20 * mm, 0 * mm),
                (20 * mm, 20 * mm), (0 * mm, 20 * mm),
            ])
            return sk

        part.extrude(outline, depth=10 * mm, name='Boss')
        with pytest.raises(ValueError) as caught:
            part.thread(
                'Boss.top.edge_0', spec='M6x1', length=10 * mm,
                method='cut', name='Nope',
            )
        assert 'circular' in str(caught.value)
        assert NOT_CIRCULAR.split(';')[0].format(name='Nope') in str(
            caught.value)
        assert part.get_feature('Nope') is None


class TestThreadReversedEdgeAndPitch:

    def test_reversed_edge_matches_volume_bbox_and_hash(self, monkeypatch):
        from kenforma.geometry.edge import edge_frame_from_occ
        from OCC.Core.TopoDS import topods

        part = _shaft(thread=True, method='extrude')
        seen = []
        real_helix = thread_mod._helix_wire

        def capturing(*args, **kwargs):
            seen.append({'axis': args[1], 'start_v': args[7],
                         'radial': args[2]})
            return real_helix(*args, **kwargs)

        monkeypatch.setattr(thread_mod, '_helix_wire', capturing)
        shape_a = _evaluate(part)
        vol_a = _volume(shape_a)
        box_a = _bbox(shape_a)
        hash_a = part.geometry_hash
        first = seen[-1]

        real = thread_mod._circular_edge

        def flipped(evaluator, node, params, solid):
            frame, edge, cyl = real(evaluator, node, params, solid)
            reversed_edge = topods.Edge(edge.Reversed())
            reversed_frame = edge_frame_from_occ(reversed_edge)
            assert reversed_frame is not None
            assert reversed_frame.is_circle
            assert reversed_edge.Orientation() != edge.Orientation()
            return reversed_frame, reversed_edge, cyl

        monkeypatch.setattr(thread_mod, '_circular_edge', flipped)
        shape_b = _evaluate(part)
        assert _volume(shape_b) == pytest.approx(vol_a, abs=1e-4)
        assert _bbox(shape_b) == pytest.approx(box_a, abs=1e-3)
        assert part.geometry_hash == hash_a
        last = seen[-1]
        assert last['axis'] == pytest.approx(first['axis'], abs=1e-9)
        assert last['start_v'] == pytest.approx(first['start_v'], abs=1e-9)
        assert last['radial'] == pytest.approx(first['radial'], abs=1e-9)

    def test_measured_pitch_is_one_millimetre(self):
        shape = _evaluate(_shaft(thread=True, method='cut', radius_mm=3.0))
        mid = 3.0 - 0.5 * _ISO_DEPTH
        raw = _pitch_spacings(shape, mid)
        # A line through both flanks hits twice per turn; adjacent
        # gaps sum to one pitch.
        pairs = [raw[i] + raw[i + 1] for i in range(len(raw) - 1)]
        gaps = [g for g in pairs if abs(g - 1.0) <= 1e-3]
        assert len(gaps) >= 5, f'pitch periods: {pairs!r}'


class TestThreadRebuildRoundTrip:

    def test_save_load_rebuild_matches_volume_bbox_faces_and_hash(self, tmp_path):
        minor = _iso_minor_radius_mm()
        source = textwrap.dedent(f'''\
            from kenforma.part import Material, Part
            from kenforma.units import UnitSystem, mm

            part = Part(
                name='shaft',
                units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(),
            )

            @part.sketch(part.XY_plane)
            def outline(sk):
                c = sk.point(0 * mm, 0 * mm)
                sk.circle(c, radius={minor!r} * mm)
                return sk

            part.extrude(outline, depth=20 * mm, name='Boss')
            part.thread(
                'Boss.top.edge_0', spec='M6x1', length=10 * mm,
                method='extrude', name='M6')
        ''')
        path = tmp_path / 'm6.kenforma'
        path.write_text(source, encoding='utf-8')
        first = execute_kenforma_source(path.read_text(encoding='utf-8'))['part']
        shape_a = _evaluate(first)
        reload_path = tmp_path / 'm6_reload.kenforma'
        reload_path.write_text(path.read_text(encoding='utf-8'), encoding='utf-8')
        loaded = execute_kenforma_source(
            reload_path.read_text(encoding='utf-8'))['part']
        shape_b = _evaluate(loaded)
        assert _volume(shape_a) == pytest.approx(_volume(shape_b), abs=1e-6)
        assert _bbox(shape_a) == pytest.approx(_bbox(shape_b), abs=1e-6)
        assert {face.identifier for face in first.named_faces()} == {
            face.identifier for face in loaded.named_faces()}
        assert first.geometry_hash == loaded.geometry_hash
        assert loaded.get_feature('M6').kind == 'thread'

    def test_to_dict_load_rebuild_matches_volume_bbox_faces_and_hash(self, tmp_path):
        minor = _iso_minor_radius_mm()
        source = textwrap.dedent(f'''\
            from kenforma.part import Material, Part
            from kenforma.units import UnitSystem, mm

            part = Part(
                name='shaft',
                units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(),
            )

            @part.sketch(part.XY_plane)
            def outline(sk):
                c = sk.point(0 * mm, 0 * mm)
                sk.circle(c, radius={minor!r} * mm)
                return sk

            part.extrude(outline, depth=20 * mm, name='Boss')
            part.thread(
                'Boss.top.edge_0', spec='M6x1', length=10 * mm,
                method='extrude', name='M6')
        ''')
        path = tmp_path / 'm6.kenforma'
        path.write_text(source, encoding='utf-8')
        first = KenformaRunner().run(str(path))
        assert first.success and first.part is not None
        dumped = json.loads(json.dumps(first.part.to_dict()))
        assert any(row['kind'] == 'thread' for row in dumped['features'])
        loaded = KenformaRunner().run(str(path))
        assert loaded.success and loaded.part is not None
        shape_a = _evaluate(first.part)
        shape_b = _evaluate(loaded.part)
        assert _volume(shape_a) == pytest.approx(_volume(shape_b), abs=1e-6)
        assert _bbox(shape_a) == pytest.approx(_bbox(shape_b), abs=1e-6)
        assert {face.identifier for face in first.part.named_faces()} == {
            face.identifier for face in loaded.part.named_faces()}
        assert first.part.geometry_hash == loaded.part.geometry_hash
        assert loaded.part.get_feature('M6').kind == 'thread'


class TestThreadTapDrillHost:

    def test_a_tap_drill_hole_builds(self):
        part = _offset_plane_tap_host()
        edge = _first_circular_edge(part, 'Cut.wall')
        part.thread(edge, spec='M6x1', length=10 * mm, method='cut', name='Tap')
        shape = _evaluate(part)
        assert _is_closed(shape)
        assert _solid_count(shape) == 1


class TestThreadCylinderInternalDetect:
    """Build-time internal/external classification of the host cylinder.

    Call-time ``host_internal`` already follows the subtractive owner.
    FeatureEvaluator re-probes the B-rep; a sector wall from
    ``plane_from_face('Pad.top')`` used to come back EXTERNAL.
    """

    def test_through_hole_from_pad_top_is_internal(self):
        part = _plate_tap_from_pad_top()
        rims = _circular_edge_ids(part, 'Cut.wall')
        assert rims == ['Cut.wall.edge_1', 'Cut.wall.edge_2']
        for selector in rims:
            assert _build_time_internal(part, selector) is True
        node = part.thread(
            'Cut.wall.edge_1', spec='M6x1', length=10 * mm,
            method='cut', name='Tap')
        assert node.params['host_internal'] is True
        assert node.params['host_diameter_si'] == pytest.approx(0.005)  # re-pinned for #3920: ISO tap drill D-P
        shape = _evaluate(part)
        assert _is_closed(shape)
        assert _solid_count(shape) == 1

    def test_through_hole_other_rim_builds(self):
        part = _plate_tap_from_pad_top()
        part.thread(
            'Cut.wall.edge_2', spec='M6x1', length=10 * mm,
            method='cut', name='Tap')
        shape = _evaluate(part)
        assert _is_closed(shape)
        assert _solid_count(shape) == 1

    def test_boss_stays_external(self):
        part = _shaft()
        assert _build_time_internal(part, 'Boss.top.edge_0') is False
        part.thread(
            'Boss.top.edge_0', spec='M6x1', length=10 * mm,
            method='extrude', name='M6')
        assert part.get_feature('M6').params['host_internal'] is False
        shape = _evaluate(part)
        assert _is_closed(shape)
        assert _solid_count(shape) == 1

    def test_offset_plane_tap_drill_stays_internal(self):
        part = _offset_plane_tap_host()
        edge = _first_circular_edge(part, 'Cut.wall')
        assert edge == 'Cut.wall.edge_0'
        assert _build_time_internal(part, edge) is True
        node = part.thread(
            edge, spec='M6x1', length=10 * mm, method='cut', name='Tap')
        assert node.params['host_internal'] is True
        shape = _evaluate(part)
        assert _is_closed(shape)
        assert _solid_count(shape) == 1

    def test_blind_hole_from_pad_top_is_internal(self):
        part = _plate_tap_from_pad_top(cut_mm=6.0)
        rims = _circular_edge_ids(part, 'Cut.wall')
        assert 'Cut.wall.edge_1' in rims
        for selector in rims:
            assert _build_time_internal(part, selector, along_mm=3.0) is True
        node = part.thread(
            'Cut.wall.edge_1', spec='M6x1', length=5 * mm,
            method='cut', name='Tap')
        assert node.params['host_internal'] is True
        shape = _evaluate(part)
        assert _is_closed(shape)
        assert _solid_count(shape) == 1

    def test_external_probe_still_refuses_the_tap_drill(self, monkeypatch):
        part = _plate_tap_from_pad_top()
        part.thread(
            'Cut.wall.edge_1', spec='M6x1', length=10 * mm,
            method='cut', name='Tap')
        monkeypatch.setattr(
            thread_mod, '_cylinder_is_internal',
            lambda *args, **kwargs: False)
        with pytest.raises(FeatureBuildError) as caught:
            _evaluate(part)
        assert type(caught.value) is FeatureBuildError
        assert str(caught.value) == (
            "'Tap': thread spec M6 (Ø6.000 mm) does not match "
            "the cylinder edge Cut.wall.edge_1 (Ø5.000 mm).")  # re-pinned for #3920: ISO tap drill D-P

    def test_thin_wall_skips_the_inconclusive_uv_sample(self, monkeypatch):
        part = _thin_wall_tap_from_pad_top()
        args = _probe_args(part, _first_circular_edge(part, 'Cut.wall'))
        assert (args.center_mm[0] - args.radius_mm) == pytest.approx(0.15)
        stations = thread_mod._classify_stations(
            args.cyl, args.center_mm, args.axis, args.radial,
            args.radius_mm, args.along_mm)
        assert stations[0][1] == pytest.approx((-1.0, 0.0, 0.0))
        seen = []
        real = thread_mod._material_is_outside

        def record(solid, mid, radial, radius_mm, probe):
            answer = real(solid, mid, radial, radius_mm, probe)
            seen.append(answer)
            return answer

        monkeypatch.setattr(thread_mod, '_material_is_outside', record)
        result = thread_mod._cylinder_is_internal(
            args.solid, args.center_mm, args.axis, args.radial,
            args.radius_mm, args.along_mm, args.pitch_mm, args.cyl)
        # First UV sample (−X, 0.15 mm wall) is inconclusive; skip is
        # what continues to the bulk sample that decides INTERNAL.
        assert len(seen) == 2
        assert seen[0] is None
        assert seen[1] is True
        assert result is True

    def test_uv_stations_precede_the_axis_fallback(self):
        part = _offset_plane_tap_host()
        args = _probe_args(
            part, _first_circular_edge(part, 'Cut.wall'), along_mm=5.0)
        stations = thread_mod._classify_stations(
            args.cyl, args.center_mm, args.axis, args.radial,
            args.radius_mm, args.along_mm)
        assert len(stations) == 4
        # 20 mm wall: UV V-mid is z=10; along-axis fallback from the
        # z=0 rim at along=5 mm is z=5. Fallback-first swaps these.
        assert stations[0][0][2] == pytest.approx(10.0)
        assert stations[1][0][2] == pytest.approx(10.0)
        assert stations[2][0][2] == pytest.approx(10.0)
        assert stations[-1][0][2] == pytest.approx(5.0)

    def test_all_inconclusive_stations_default_to_external(self, monkeypatch):
        monkeypatch.setattr(
            thread_mod, '_material_is_outside',
            lambda *a, **k: None)
        part = _offset_plane_tap_host()
        result = _build_time_internal(
            part, _first_circular_edge(part, 'Cut.wall'))
        assert result is False


class TestThreadHelixLength:

    def test_the_tool_is_clipped_to_the_span(self):
        host = _shaft()
        part = _shaft(thread=True, method='extrude', length_mm=10.0)
        host_shape, _solids = FeatureEvaluator(host).evaluate()
        evaluator = FeatureEvaluator(part)
        node = part.get_feature('M6')
        tool = thread_mod.build_thread_tool(
            evaluator, node, node.params, host_shape)
        assert _is_valid(tool)
        z0, z1 = _vertex_z_span_mm(tool)
        assert z0 == pytest.approx(10.0, abs=0.02)
        assert z1 == pytest.approx(20.0, abs=0.02)
        assert (z1 - z0) == pytest.approx(10.0, abs=0.03)


class TestThreadFlushSpan:

    def test_full_length_bbox_stays_inside_the_span(self):
        part = _shaft(
            thread=True, method='extrude', length_mm=10.0, depth_mm=10.0)
        shape = _evaluate(part)
        z0, z1 = _vertex_z_span_mm(shape)
        assert z0 == pytest.approx(0.0, abs=0.02)
        assert z1 == pytest.approx(10.0, abs=0.02)

    def test_extrude_at_full_span_does_not_pass_the_end_face(self):
        host = _stepped_host(radius_mm=_iso_minor_radius_mm())
        before = _evaluate(host)
        shoulder_before = _volume_below_z(before, 8.0)
        host.thread(
            'Boss.top.edge_0', spec='M6x1', length=10 * mm,
            method='extrude', name='M6',
        )
        after = _evaluate(host)
        assert _is_closed(after)
        z0, z1 = _vertex_z_span_mm(after)
        assert z0 == pytest.approx(0.0, abs=0.02)
        assert z1 == pytest.approx(18.0, abs=0.02)
        assert _volume_below_z(after, 8.0) == pytest.approx(
            shoulder_before, rel=1e-4)
        assert host.named_face('Shoulder.bottom').identifier == 'Shoulder.bottom'

    def test_cut_at_full_span_does_not_pass_the_end_face(self):
        host = _stepped_host(radius_mm=3.0)
        before = _evaluate(host)
        shoulder_before = _volume_below_z(before, 8.0)
        host.thread(
            'Boss.top.edge_0', spec='M6x1', length=10 * mm,
            method='cut', name='M6',
        )
        after = _evaluate(host)
        assert _is_closed(after)
        z0, z1 = _vertex_z_span_mm(after)
        assert z0 == pytest.approx(0.0, abs=0.02)
        assert z1 == pytest.approx(18.0, abs=0.02)
        assert _volume_below_z(after, 8.0) == pytest.approx(
            shoulder_before, rel=1e-4)
        assert host.named_face('Shoulder.bottom').identifier == 'Shoulder.bottom'
