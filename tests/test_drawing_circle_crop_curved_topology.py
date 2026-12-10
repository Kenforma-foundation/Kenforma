"""
tests/test_drawing_circle_crop_curved_topology.py
================================================
kernel_gaps 30 — circular freehand crop of real curved-edge sections.

#3782's committed primary junction fixture is a 200×20 rectangular
bar. This file covers round, annular, and mixed (capsule) PART
topology. A circular crop on a rectangle is not this coverage.

Topology safety only: simple rings, no non-adjacent proper crossings,
no duplicate / zero-length edges, material stays inside the authored
exterior and outside authored curved holes, and no hatch segment
properly crosses the live drawn crop outline. Hatch vs wave uses the
established 0.01 mm sheet-space endpoint budget (view-local = sheet
/ scale). Region vs wave adds the 32-gon sagitta of the authored
curve, matching ``cut_face_outline_3d``. Completeness / conservative
underfill is q_3, not this suite.

Tessellated hole/cap edges are clipped to the live freehand wave in
``break_crop.py``, so they stay within the sagitta + 0.01 mm sheet
budget.

Oracle is local orientation, ray, and analytic fixture geometry —
never production ``_open_segments_cross``. Sampled-curve fixtures are
a documented 32-sample HLR stand-in matching ``cut_face_outline_3d``.
OCC tests use the public SectionView path on real parts when
pythonocc-core is present; they skip with that reason when it is not.

No API, save-format, or user-string change.
"""

from __future__ import annotations

import copy
import math

import pytest

from kenforma.drawing import HiddenLineData, SectionView
from kenforma.drawing.view._hatching import generate_hatch_segments
from kenforma.drawing.view._hidden_line import _occ_available


# ── Authored model (view-local millimetres) ───────────────────────────────────

ORIGIN = (0.0, 0.0)
DISK_R = 20.0
HOLE_R = 8.0
CAP_HALF = 20.0
CAP_R = 10.0
#: OCC ``cut_face_outline_3d`` default samples per circular edge.
_SAMPLES = 32
_SCALES = (0.5, 1.0, 2.0)
#: Sheet-millimetre endpoint budget (#3764 N2 / live-outline suite).
_SHEET_ENDPOINT_TOL_MM = 0.01
_ZERO_EDGE = 1e-12
_ORIENT_EPS = 1e-12

_CROP_BOUNDARY = ((16.0, 0.0), 8.0)
_CROP_HOLE = ((8.0, 0.0), 6.0)
_CROP_CAPSULE = ((28.0, 0.0), 8.0)
#: Off-centre inward lobe on the top stadium chord (#3803 B1).
#: At scale 0.5 the chord (20, 10)→(15.06, 10) has inside ends and
#: an inside whole-chord midpoint, but two wave hits bound an
#: outside interval that a single midpoint test would keep.
_CROP_CAPSULE_LOBE = ((18.7, 9.55), 4.0)

_OCC_SKIP = pytest.mark.skipif(
    not _occ_available(),
    reason='pythonocc-core not available; curved-topology OCC paths skipped.',
)


class _MockPart:
    name = 'pad'


# ── Independent geometry oracle ───────────────────────────────────────────────

def _endpoint_tol(scale) -> float:
    """View-local millimetres for the 0.01 mm sheet endpoint budget."""
    return _SHEET_ENDPOINT_TOL_MM / (float(scale) if scale else 1.0)


def _sagitta(radius, n=_SAMPLES) -> float:
    """Inward chord error of an ``n``-gon inscribed in a circle of ``radius``."""
    return float(radius) * (1.0 - math.cos(math.pi / n))


def _tess_tol(radius, scale) -> float:
    """Authored-membership slack: tessellation sagitta plus sheet/scale budget."""
    return _sagitta(radius) + _endpoint_tol(scale)


def _open_loop(points):
    pts = list(points)
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    return pts


def _orient(p, q, r) -> float:
    return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])


def _hit_point(a1, a2, b1, b2):
    ax, ay = a2[0] - a1[0], a2[1] - a1[1]
    bx, by = b2[0] - b1[0], b2[1] - b1[1]
    den = ax * by - ay * bx
    if abs(den) <= 1e-18:
        return None
    t = ((b1[0] - a1[0]) * by - (b1[1] - a1[1]) * bx) / den
    return (a1[0] + t * ax, a1[1] + t * ay)


def _nearest_endpoint(hit, a1, a2, b1, b2) -> float:
    return min(
        math.hypot(hit[0] - a1[0], hit[1] - a1[1]),
        math.hypot(hit[0] - a2[0], hit[1] - a2[1]),
        math.hypot(hit[0] - b1[0], hit[1] - b1[1]),
        math.hypot(hit[0] - b2[0], hit[1] - b2[1]),
    )


def _segments_proper_cross(a1, a2, b1, b2) -> bool:
    """Strict proper intersection. Touch or collinear overlap is not."""
    o1 = _orient(a1, a2, b1)
    o2 = _orient(a1, a2, b2)
    o3 = _orient(b1, b2, a1)
    o4 = _orient(b1, b2, a2)
    return (
        ((o1 > _ORIENT_EPS and o2 < -_ORIENT_EPS)
         or (o1 < -_ORIENT_EPS and o2 > _ORIENT_EPS))
        and ((o3 > _ORIENT_EPS and o4 < -_ORIENT_EPS)
             or (o3 < -_ORIENT_EPS and o4 > _ORIENT_EPS))
    )


def _segments_interior_cross(a1, a2, b1, b2, *, endpoint_tol) -> bool:
    if not _segments_proper_cross(a1, a2, b1, b2):
        return False
    hit = _hit_point(a1, a2, b1, b2)
    if hit is None:
        return False
    return _nearest_endpoint(hit, a1, a2, b1, b2) > endpoint_tol


def _self_crossings(ring):
    pts = _open_loop(ring)
    n = len(pts)
    if n < 4:
        return []
    hits = []
    for i in range(n):
        a1, a2 = pts[i], pts[(i + 1) % n]
        for j in range(i + 1, n):
            if min(j - i, n - (j - i)) <= 1:
                continue
            b1, b2 = pts[j], pts[(j + 1) % n]
            if _segments_proper_cross(a1, a2, b1, b2):
                hits.append(((a1, a2), (b1, b2)))
    return hits


def _ring_edges(ring):
    pts = _open_loop(ring)
    if len(pts) < 2:
        return []
    return list(zip(pts, pts[1:] + pts[:1]))


def _polyline_edges(poly):
    pts = _open_loop(poly)
    if len(pts) < 2:
        return []
    edges = list(zip(pts, pts[1:]))
    if len(pts) < 3:
        return edges
    chords = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in edges]
    median = sorted(chords)[len(chords) // 2]
    gap = math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1])
    if median > 0.0 and gap <= 2.0 * median:
        edges.append((pts[-1], pts[0]))
    return edges


def _duplicate_or_zero_edges(ring):
    bad = []
    for a, b in _ring_edges(ring):
        if math.hypot(b[0] - a[0], b[1] - a[1]) <= _ZERO_EDGE:
            bad.append((a, b))
    return bad


def _in_disk(point, center, radius) -> bool:
    return math.hypot(point[0] - center[0], point[1] - center[1]) <= radius


def _in_stadium(point, half, radius) -> bool:
    x, y = point
    if abs(x) <= half:
        return abs(y) <= radius
    cap = half if x > 0.0 else -half
    return math.hypot(x - cap, y) <= radius


def _authored_in_exterior(point, kind, *, slack=0.0) -> bool:
    if kind in ('disk', 'annulus'):
        return _in_disk(point, ORIGIN, DISK_R + slack)
    return _in_stadium(point, CAP_HALF, CAP_R + slack)


def _authored_in_hole(point, kind, *, slack=0.0) -> bool:
    if kind != 'annulus':
        return False
    return math.hypot(point[0], point[1]) < HOLE_R - slack


def _assert_clean_ring(ring, *, label):
    opened = _open_loop(ring)
    assert len(opened) >= 3, f'{label}: ring has {len(opened)} vertices'
    zeros = _duplicate_or_zero_edges(ring)
    assert not zeros, f'{label}: zero-length edge {zeros[0]!r}'
    hits = _self_crossings(ring)
    assert not hits, (
        f'{label}: {len(hits)} non-adjacent self-crossing(s); '
        f'first {hits[0]!r}'
    )


def _assert_not_the_bar(ring, *, label):
    opened = _open_loop(ring)
    xs = sorted({round(p[0], 9) for p in opened})
    ys = sorted({round(p[1], 9) for p in opened})
    is_bar = (
        len(opened) == 4
        and xs == [0.0, 200.0]
        and ys == [0.0, 20.0]
    )
    assert not is_bar, f'{label}: fixture is the #3782 200×20 bar'


def _sampled_circle(center, radius, n=_SAMPLES):
    cx, cy = center
    pts = [
        (cx + radius * math.cos(2.0 * math.pi * i / n),
         cy + radius * math.sin(2.0 * math.pi * i / n))
        for i in range(n)
    ]
    pts.append(pts[0])
    return pts


def _sampled_stadium(half, radius, n=_SAMPLES):
    """Two straight sides and two sampled semicaps — mixed-edge section."""
    right = [
        (half + radius * math.cos(-math.pi / 2.0 + math.pi * i / n),
         radius * math.sin(-math.pi / 2.0 + math.pi * i / n))
        for i in range(n + 1)
    ]
    left = [
        (-half + radius * math.cos(math.pi / 2.0 + math.pi * i / n),
         radius * math.sin(math.pi / 2.0 + math.pi * i / n))
        for i in range(n + 1)
    ]
    pts = right + left
    pts.append(pts[0])
    return pts


def _reverse_poly(poly):
    return list(reversed(list(poly)))


def _fixture_rings(kind, *, reverse):
    if kind == 'disk':
        outer = _sampled_circle(ORIGIN, DISK_R)
        holes = []
    elif kind == 'annulus':
        outer = _sampled_circle(ORIGIN, DISK_R)
        holes = [_sampled_circle(ORIGIN, HOLE_R)]
    else:
        outer = _sampled_stadium(CAP_HALF, CAP_R)
        holes = []
    if reverse:
        outer = _reverse_poly(outer)
        holes = [_reverse_poly(h) for h in holes]
    return outer, holes


def _point_in_ring(point, ring) -> bool:
    x, y = point
    pts = _open_loop(ring)
    if len(pts) < 3:
        return False
    inside = False
    j = len(pts) - 1
    for i, (xi, yi) in enumerate(pts):
        xj, yj = pts[j]
        if (yi > y) != (yj > y):
            at = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < at:
                inside = not inside
        j = i
    return inside


def _is_material(point, regions) -> bool:
    for outer, holes in regions:
        if not _point_in_ring(point, outer):
            continue
        if any(_point_in_ring(point, hole) for hole in holes):
            continue
        return True
    return False


def _assert_sampled_curvature(kind, outer, holes):
    """The stand-in is a sampled curve, not a four-vertex rectangle."""
    _assert_not_the_bar(outer, label=kind)
    opened = _open_loop(outer)
    assert len(opened) > 4, f'{kind}: sampled outer must have more than 4 vertices'
    if kind in ('disk', 'annulus'):
        for p in opened:
            assert math.hypot(p[0], p[1]) == pytest.approx(DISK_R, abs=1e-9)
        if kind == 'annulus':
            assert holes, 'annulus must carry a curved hole'
            for p in _open_loop(holes[0]):
                assert math.hypot(p[0], p[1]) == pytest.approx(HOLE_R, abs=1e-9)
        return
    tangents = [
        p for p in opened
        if abs(abs(p[0]) - CAP_HALF) <= 1e-6
        and abs(abs(p[1]) - CAP_R) <= 1e-6
    ]
    on_cap = [p for p in opened if abs(p[0]) > CAP_HALF + 1e-6]
    straights = [
        (a, b) for a, b in _ring_edges(outer)
        if abs(a[1] - b[1]) <= 1e-6
        and abs(abs(a[1]) - CAP_R) <= 1e-6
        and abs(a[0] - b[0]) > CAP_HALF
    ]
    assert tangents and on_cap and straights, (
        f'capsule is not mixed-edge: {len(opened)} pts '
        f'tangents={len(tangents)} cap={len(on_cap)} straight={len(straights)}'
    )
    for p in on_cap:
        cap = CAP_HALF if p[0] > 0.0 else -CAP_HALF
        assert math.hypot(p[0] - cap, p[1]) == pytest.approx(CAP_R, abs=1e-9)


def _make_view(outer, holes, scale, *, missing_hlr):
    view = SectionView(part=_MockPart(), projection='top', pos=(160.0, 120.0))
    view.scale = scale
    view._normalise_scale()
    view._source_cut_face_polylines_2d = [list(outer)]
    view._source_cut_face_regions_2d = [(list(outer), [list(h) for h in holes])]
    if missing_hlr:
        assert view._hidden_line_data is None
    else:
        visible = [list(outer)] + [list(h) for h in holes]
        data = HiddenLineData(visible_sharp=visible)
        data.recompute_bbox()
        view._hidden_line_data = data
        view._source_hlr = None
    return view


def _wave_marks(view):
    data = view._hidden_line_data
    if data is not None:
        marks = (
            [list(p) for p in data.crop_outline]
            + [list(p) for p in data.break_marks]
            + [list(p) for p in data.break_marks_short]
        )
        if marks:
            return marks
    return [list(m) for m in view._hatch_cut_marks(view.effective_scale)]


def _hatch_and_subjects(view):
    scale = view.effective_scale
    spacing = view.hatch_spacing_mm / (scale if scale else 1.0)
    regions = view.cut_face_regions_2d()
    subjects = []
    hatch = []
    for outer, holes in regions:
        for a, b in _ring_edges(outer):
            subjects.append((a, b, 'region'))
        for hole in holes:
            for a, b in _ring_edges(hole):
                subjects.append((a, b, 'region'))
        segs = generate_hatch_segments(
            outer, holes=holes, angle_deg=view.hatch_angle_deg,
            spacing_mm=spacing,
        )
        hatch.extend(segs)
        for a, b in segs:
            if math.hypot(b[0] - a[0], b[1] - a[1]) <= _ZERO_EDGE:
                continue
            subjects.append((a, b, 'hatch'))
    return regions, hatch, subjects


def _assert_topology(view, kind, scale, *, label):
    regions, hatch, subjects = _hatch_and_subjects(view)
    assert regions, f'{label}: expected a cropped cut-face region'
    ext_r = DISK_R if kind != 'capsule' else CAP_R
    ext_tol = _tess_tol(ext_r, scale)
    # Region edges include tessellated part curves. A 32-gon chord sits
    # up to one sagitta inside the authored circle, so a live wave that
    # meets the true curve can appear to cross the chord. Hatch vs wave
    # keeps the 0.01 mm sheet budget; region vs wave adds sagitta.
    region_tol = _sagitta(ext_r) + _endpoint_tol(scale)
    hatch_tol = _endpoint_tol(scale)
    for outer, holes in regions:
        _assert_clean_ring(outer, label=f'{label} outer')
        _assert_not_the_bar(outer, label=label)
        for hole in holes:
            _assert_clean_ring(hole, label=f'{label} hole')
        for ring in (outer, *holes):
            for p in _open_loop(ring):
                assert _authored_in_exterior(p, kind, slack=ext_tol), (
                    f'{label}: vertex {p!r} is outside authored material '
                    f'(tess+sheet budget {ext_tol:.6f} view-mm)'
                )
    for p in _forbidden_material_points(kind):
        assert not _is_material(p, regions), (
            f'{label}: authored non-material point {p!r} is filled'
        )
    marks = _wave_marks(view)
    assert marks, f'{label}: expected drawn crop marks'
    outline_edges = []
    for mark in marks:
        outline_edges.extend(_polyline_edges(mark))
    assert outline_edges, f'{label}: expected live crop-outline edges'
    crossings = []
    for s1, s2, sub_kind in subjects:
        tol = hatch_tol if sub_kind == 'hatch' else region_tol
        for o1, o2 in outline_edges:
            if _segments_interior_cross(s1, s2, o1, o2, endpoint_tol=tol):
                hit = _hit_point(s1, s2, o1, o2)
                crossings.append((sub_kind, (s1, s2), (o1, o2), hit, tol))
    assert not crossings, (
        f'{label}: {len(crossings)} live crossing(s) of the drawn crop '
        f'outline (sheet budget {_SHEET_ENDPOINT_TOL_MM} mm); '
        f'first {crossings[0]!r}'
    )


def _crops_for(kind):
    if kind == 'annulus':
        return (('boundary', _CROP_BOUNDARY), ('hole', _CROP_HOLE))
    if kind == 'capsule':
        return (
            ('boundary', _CROP_CAPSULE),
            ('lobe', _CROP_CAPSULE_LOBE),
        )
    return (('boundary', _CROP_BOUNDARY),)


def _forbidden_material_points(kind):
    """Authored non-material probes. Completeness of kept material is q_3."""
    if kind == 'capsule':
        return [(0.0, CAP_R + 5.0), (CAP_HALF + CAP_R + 5.0, 0.0)]
    pts = [(DISK_R + 5.0, 0.0)]
    if kind == 'annulus':
        pts.extend([(0.0, 0.0), (4.0, 0.0)])
    return pts


def _case_params():
    params = []
    for kind in ('disk', 'annulus', 'capsule'):
        for crop_name, crop in _crops_for(kind):
            for scale in _SCALES:
                params.append(pytest.param(
                    kind, crop_name, crop, scale,
                    id=f'{kind}-{crop_name}-s{scale:g}',
                ))
    return params


# ── Oracle controls (always run) ──────────────────────────────────────────────

def test_orientation_oracle_reports_a_bow_tie():
    bow = [(0.0, 0.0), (1.0, 1.0), (0.0, 1.0), (1.0, 0.0)]
    hits = _self_crossings(bow)
    assert hits, 'bow-tie must be a non-adjacent self-crossing'
    assert _duplicate_or_zero_edges(bow) == []


@pytest.mark.parametrize('reverse', (False, True), ids=('ccw', 'cw'))
def test_oracle_rejects_an_authored_hole_intrusion(reverse):
    """A ring that walks into the authored Ø16 hole must fail membership."""
    ring = [
        (0.0, 0.0), (DISK_R, 0.0), (DISK_R, DISK_R), (0.0, DISK_R),
    ]
    if reverse:
        ring = list(reversed(ring))
    ring.append(ring[0])
    _assert_clean_ring(ring, label='intrusion-control')
    hole_tol = _tess_tol(HOLE_R, 1.0)
    intrusions = [
        p for p in _open_loop(ring)
        if _authored_in_hole(p, 'annulus', slack=hole_tol)
    ]
    assert intrusions, (
        'hole-intrusion control must be rejected by the authored-hole oracle'
    )


def test_oracle_detects_a_corrupted_cropped_region():
    """Mutation check: a swapped pair must trip the local crossing oracle."""
    clean = _sampled_circle(ORIGIN, DISK_R)
    assert not _self_crossings(clean)
    opened = _open_loop(clean)
    corrupted = [opened[0], opened[8], opened[2], opened[10]]
    assert _self_crossings(corrupted), (
        'deliberately corrupted region must not look simple'
    )


def test_sampled_fixtures_are_curved_not_the_bar():
    for kind in ('disk', 'annulus', 'capsule'):
        outer, holes = _fixture_rings(kind, reverse=False)
        _assert_sampled_curvature(kind, outer, holes)
        outer_cw, holes_cw = _fixture_rings(kind, reverse=True)
        _assert_sampled_curvature(kind, outer_cw, holes_cw)


# ── Sampled curved HLR boundary through public SectionView ────────────────────

@pytest.mark.parametrize(
    'kind,crop_name,crop,scale', _case_params(),
)
@pytest.mark.parametrize('missing_hlr', (False, True), ids=('hlr', 'missing_hlr'))
@pytest.mark.parametrize('reverse', (False, True), ids=('ccw', 'cw'))
def test_sampled_curved_section_crop_is_topology_safe(
        kind, crop_name, crop, scale, missing_hlr, reverse):
    outer, holes = _fixture_rings(kind, reverse=reverse)
    _assert_sampled_curvature(kind, outer, holes)
    view = _make_view(outer, holes, scale, missing_hlr=missing_hlr)
    view.crop(circle=crop, style='freehand')
    _assert_topology(
        view, kind, view.effective_scale,
        label=(
            f'{kind} {crop_name} scale={scale} '
            f'missing_hlr={missing_hlr} reverse={reverse}'
        ),
    )


# ── Real OCC parts ────────────────────────────────────────────────────────────

def _occ_disk():
    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, mm

    part = Part(
        name='disk',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='O'), DISK_R * mm, name='od')
        return sk

    part.extrude(profile, depth=8 * mm, name='Disk')
    return part


def _occ_annulus():
    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, mm

    part = Part(
        name='annulus',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='O'), DISK_R * mm, name='od')
        return sk

    part.extrude(profile, depth=8 * mm, name='Disk')
    part.hole(
        plane=part.offset_plane(part.XY_plane, offset=8 * mm),
        center=(0 * mm, 0 * mm),
        kind='simple',
        size=(2.0 * HOLE_R) * mm,
        through=True,
        name='Bore',
    )
    return part


def _occ_capsule():
    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, degree, mm

    part = Part(
        name='capsule',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def profile(sk):
        half, r = CAP_HALF, CAP_R
        bl = sk.point(-half * mm, -r * mm)
        br = sk.point(half * mm, -r * mm)
        tr = sk.point(half * mm, r * mm)
        tl = sk.point(-half * mm, r * mm)
        sk.line(bl, br)
        sk.arc(sk.point(half * mm, 0 * mm), r * mm,
               start_angle=-90 * degree, sweep_angle=180 * degree)
        sk.line(tr, tl)
        sk.arc(sk.point(-half * mm, 0 * mm), r * mm,
               start_angle=90 * degree, sweep_angle=180 * degree)
        return sk

    part.extrude(profile, depth=8 * mm, name='Capsule')
    return part


def _section_kwargs():
    return dict(
        projection='top',
        cutting_plane_point=(0.0, 0.0, 4.0),
        cutting_plane_normal=(0.0, 0.0, 1.0),
        pos=(160.0, 120.0),
    )


def _occ_section(part, scale):
    view = SectionView(part=part, **_section_kwargs())
    view.scale = scale
    view._normalise_scale()
    return view


def _cut_wire_types(part):
    """OCC curve kinds on the mid-Z cut face; independent of crop regions."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.BRepTools import breptools
    from OCC.Core.GeomAbs import GeomAbs_Circle, GeomAbs_Line
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_WIRE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from kenforma.drawing.view._section_cut import (
        clip_compound_to_half_space,
        identify_cut_faces,
    )
    from kenforma.export.step import FeatureEvaluator

    compound, _ = FeatureEvaluator(part, posed=False).evaluate()
    plane_point = (0.0, 0.0, 4.0)
    plane_normal = (0.0, 0.0, 1.0)
    clipped = clip_compound_to_half_space(compound, plane_point, plane_normal)
    faces = identify_cut_faces(clipped, plane_point, plane_normal)
    assert faces, 'expected a cut face on the mid-thickness plane'
    outer_kinds = []
    hole_kinds = []
    for face in faces:
        outer = breptools.OuterWire(face)
        exp = TopExp_Explorer(outer, TopAbs_EDGE)
        while exp.More():
            outer_kinds.append(BRepAdaptor_Curve(topods.Edge(exp.Current())).GetType())
            exp.Next()
        wires = TopExp_Explorer(face, TopAbs_WIRE)
        while wires.More():
            wire = topods.Wire(wires.Current())
            wires.Next()
            if wire.IsSame(outer):
                continue
            hexp = TopExp_Explorer(wire, TopAbs_EDGE)
            while hexp.More():
                hole_kinds.append(
                    BRepAdaptor_Curve(topods.Edge(hexp.Current())).GetType())
                hexp.Next()
    return outer_kinds, hole_kinds, GeomAbs_Circle, GeomAbs_Line


def _project_authored(view, x, y, z):
    from OCC.Core.gp import gp_Pnt
    from kenforma.drawing.view._hidden_line import _project_point, projector_for

    return _project_point(projector_for(view.effective_look_dir), gp_Pnt(x, y, z))


def _missing_hlr_from_occ(live, scale):
    """OCC-built source regions on a view whose HLR cache is absent."""
    view = SectionView(part=_MockPart(), **_section_kwargs())
    view.scale = scale
    view._normalise_scale()
    view._source_cut_face_polylines_2d = copy.deepcopy(
        live._source_cut_face_polylines_2d)
    view._source_cut_face_regions_2d = copy.deepcopy(
        live._source_cut_face_regions_2d)
    assert view._hidden_line_data is None
    assert view._source_cut_face_regions_2d, 'OCC source regions missing'
    return view


@pytest.mark.occ
@_OCC_SKIP
class TestOccCurvedSectionHasCircleEdges:
    def test_disk_cut_face_is_a_circle(self):
        outer, holes, circle, _line = _cut_wire_types(_occ_disk())
        assert circle in outer, f'disk outer edges {outer!r} have no GeomAbs_Circle'
        assert not holes

    def test_annulus_has_circle_outer_and_circle_hole(self):
        outer, holes, circle, _line = _cut_wire_types(_occ_annulus())
        assert circle in outer, f'annulus outer {outer!r} has no GeomAbs_Circle'
        assert circle in holes, f'annulus hole {holes!r} has no GeomAbs_Circle'

    def test_capsule_has_line_and_circle_edges(self):
        outer, _holes, circle, line = _cut_wire_types(_occ_capsule())
        assert circle in outer, f'capsule outer {outer!r} has no GeomAbs_Circle'
        assert line in outer, f'capsule outer {outer!r} has no GeomAbs_Line'


@pytest.mark.occ
@_OCC_SKIP
@pytest.mark.parametrize(
    'kind,crop_name,crop,scale', _case_params(),
)
@pytest.mark.parametrize('missing_hlr', (False, True), ids=('hlr', 'missing_hlr'))
def test_occ_curved_section_crop_is_topology_safe(
        kind, crop_name, crop, scale, missing_hlr):
    builders = {
        'disk': _occ_disk, 'annulus': _occ_annulus, 'capsule': _occ_capsule,
    }
    part = builders[kind]()
    live = _occ_section(part, scale)
    live.hidden_line_data()
    source = live._source_cut_face_regions_2d
    assert source, f'{kind}: OCC section produced no cut-face regions'
    _assert_not_the_bar(source[0][0], label=f'occ {kind} source')
    if kind == 'annulus':
        assert source[0][1], f'{kind}: expected a curved hole in the OCC section'
    cx, cy = _project_authored(live, 0.0, 0.0, 4.0)
    assert math.hypot(cx, cy) < 1.0, (
        f'authored origin projected far from view origin: {(cx, cy)!r}'
    )
    if missing_hlr:
        view = _missing_hlr_from_occ(live, scale)
    else:
        view = _occ_section(part, scale)
        view.hidden_line_data()
    view.crop(circle=crop, style='freehand')
    _assert_topology(
        view, kind, view.effective_scale,
        label=f'occ {kind} {crop_name} scale={scale} missing_hlr={missing_hlr}',
    )
