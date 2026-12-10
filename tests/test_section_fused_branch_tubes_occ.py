"""
tests/test_section_fused_branch_tubes_occ.py
===========================================
#4209 — a fused main tube with radial branches, sectioned on a plane
normal to the tube axis through the branch centres.

A full section (ASME Y14.3) shows the cut face *and* visible edges
beyond the plane. The cut-face wires are the fused C-shapes (main
wall joined to branch walls, bores open) and every cut face is
hatched. Face-on HLR also emits the remaining 3D edges that project
into those C-bays: the branch-bore/main-bore intersection at r = 40
and the branch-end line at r = 57.5. A convex hull of the cut treated
those as leftovers; the real cut-face polygons do not.

Hatch of the C-faces was already correct on main via ``Drawing`` +
``SectionView`` export. The ~2.5 mm feature at 39.5–42.0 mm along
each branch is those intersection edges against the opened OD, not
an unhatched or missing cut.
"""

from __future__ import annotations

import math

import pytest

from kenforma.drawing.view._hidden_line import _occ_available

pytestmark = [
    pytest.mark.occ,
    pytest.mark.skipif(
        not _occ_available(),
        reason='pythonocc-core is required for section OCC paths.',
    ),
]

from kenforma.color import ColorRegistry
from kenforma.drawing.view._hatching import (
    HATCH_WALL_CLEARANCE_DEG,
    bind_body_hatch_angle,
    choose_hatch_angle_for_body,
    generate_hatch_segments,
    hatch_parts_for_region,
    hatch_segments_near,
    hatch_wall_clearance_deg,
    polygon_area,
)
from kenforma.drawing.view._section_cut import (
    clip_compound_to_half_space,
    cut_face_hole_outlines_3d,
    cut_face_outline_3d,
    identify_cut_faces,
)
from kenforma.drawing.view.section import (
    SectionView,
    _dist_point_to_wires,
    _point_in_cut_region,
    _ON_CUT_WIRE_TOL_MM,
)
from kenforma.export.step import FeatureEvaluator
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


MAIN_OD = 85.0
MAIN_ID = 80.0
MAIN_LEN = 570.0
BRANCH_OD = 13.0
BRANCH_ID = 11.0
BRANCH_END_R = 57.5
CLOCKS_DEG = (-75.0, -15.0, 45.0)

#: OCC area vs sampled shoelace: 32 samples/edge on a 40 mm arc is a
#: 0.07 mm chord; the fused cut is ~658 mm². 2 % covers that.
_AREA_TOL_FRAC = 0.02

#: Visible-outline length vs OCC cut-wire length. Sampling and a
#: leftover off-plane edge or two need some slack; the pre-fix ID
#: extras were ~10 % long.
_LENGTH_TOL_FRAC = 0.04


def _unit(v):
    mag = math.sqrt(sum(c * c for c in v))
    return tuple(c / mag for c in v)


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _normal_plane(part, origin_mm, tangent, name: str):
    tangent_hat = _unit(tangent)
    hint = (1.0, 0.0, 0.0) if abs(tangent_hat[0]) < 0.9 else (0.0, 1.0, 0.0)
    proj = sum(hint[i] * tangent_hat[i] for i in range(3))
    radial = _unit(tuple(hint[i] - proj * tangent_hat[i] for i in range(3)))
    second = _cross(tangent_hat, radial)
    origin = tuple(float(c) * mm for c in origin_mm)
    along = tuple((origin_mm[i] + radial[i]) * mm for i in range(3))
    up = tuple((origin_mm[i] + second[i]) * mm for i in range(3))
    return part.plane_through_points(origin, along, up, name=name)


def make_branch_manifold():
    """Issue #4209 pin: OD 85 / ID 80 × 570 mm tube, three radial
    branches OD 13 / ID 11 ending at r=57.5 mm, clocks -75/-15/+45."""
    part = Part(
        name='branch_manifold',
        units=UnitSystem('mm', 'degree'),
        material=Material.steel(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane, name='main_od')
    def main_od(sk):
        c = sk.point(0 * mm, 0 * mm, name='main_od_c')
        sk.circle(c, radius=(MAIN_OD / 2) * mm, name='main_od')
        sk.constrain(sk.fixed_point(c))
        return sk

    main = part.extrude(
        main_od, depth=MAIN_LEN * mm, symmetric=True, name='MainOD')

    branch_ods = []
    branch_planes = []
    for i, ang in enumerate(CLOCKS_DEG):
        rad = math.radians(ang)
        tangent = (math.cos(rad), math.sin(rad), 0.0)
        plane = _normal_plane(part, (0.0, 0.0, 0.0), tangent, f'BrPlane{i}')
        branch_planes.append(plane)

        @part.sketch(plane, name=f'br_od_{i}')
        def br_od(sk, _i=i):
            c = sk.point(0 * mm, 0 * mm, name=f'br_od_c_{_i}')
            sk.circle(c, radius=(BRANCH_OD / 2) * mm, name=f'br_od_{_i}')
            sk.constrain(sk.fixed_point(c))
            return sk

        branch_ods.append(part.extrude(
            br_od, depth=BRANCH_END_R * mm, name=f'BranchOD{i}'))

    part.union(main, *branch_ods, name='FusedOD')

    @part.sketch(part.XY_plane, name='main_id')
    def main_id(sk):
        c = sk.point(0 * mm, 0 * mm, name='main_id_c')
        sk.circle(c, radius=(MAIN_ID / 2) * mm, name='main_id')
        sk.constrain(sk.fixed_point(c))
        return sk

    part.cut_extrude(
        main_id, depth=(MAIN_LEN + 2) * mm, symmetric=True, name='MainID')

    for i, _ang in enumerate(CLOCKS_DEG):
        plane = branch_planes[i]

        @part.sketch(plane, name=f'br_id_{i}')
        def br_id(sk, _i=i):
            c = sk.point(0 * mm, 0 * mm, name=f'br_id_c_{_i}')
            sk.circle(c, radius=(BRANCH_ID / 2) * mm, name=f'br_id_{_i}')
            sk.constrain(sk.fixed_point(c))
            return sk

        part.cut_extrude(
            br_id, depth=(BRANCH_END_R + 5) * mm, direction='+Z',
            name=f'BranchID{i}')

    return part


def make_plain_tube():
    """OD 85 / ID 80 × 570 mm tube, no branches. Circles are
    angle-neutral, so a mid-length section stays at 45°."""
    part = Part(
        name='plain_tube',
        units=UnitSystem('mm', 'degree'),
        material=Material.steel(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane, name='main_od')
    def main_od(sk):
        c = sk.point(0 * mm, 0 * mm, name='main_od_c')
        sk.circle(c, radius=(MAIN_OD / 2) * mm, name='main_od')
        sk.constrain(sk.fixed_point(c))
        return sk

    part.extrude(
        main_od, depth=MAIN_LEN * mm, symmetric=True, name='MainOD')

    @part.sketch(part.XY_plane, name='main_id')
    def main_id(sk):
        c = sk.point(0 * mm, 0 * mm, name='main_id_c')
        sk.circle(c, radius=(MAIN_ID / 2) * mm, name='main_id')
        sk.constrain(sk.fixed_point(c))
        return sk

    part.cut_extrude(
        main_id, depth=(MAIN_LEN + 2) * mm, symmetric=True, name='MainID')
    return part


def _make_block(width=40.0, depth=40.0, height=20.0):
    units = UnitSystem('mm', 'degree')
    p = Part(name='block', units=units, material=Material.steel(),
             registry=ColorRegistry())

    @p.sketch(p.XY_plane)
    def base(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (width * mm, 0 * mm),
            (width * mm, depth * mm),
            (0 * mm, depth * mm),
        ], name='outline')
        return sk

    p.extrude(base, depth=height * mm, name='Block')
    return p


def _manifold_section(*, show_beyond_cut=True, look_dir=None):
    part = make_branch_manifold()
    kwargs = dict(
        part=part,
        projection='top',
        cutting_plane_point=(0.0, 0.0, 0.0),
        cutting_plane_normal=(0.0, 0.0, 1.0),
        show_beyond_cut=show_beyond_cut,
    )
    if look_dir is not None:
        kwargs['look_dir'] = look_dir
    view = SectionView(**kwargs)
    view.hidden_line_data()
    return part, view


def _plain_tube_section():
    part = make_plain_tube()
    view = SectionView(
        part=part,
        projection='top',
        cutting_plane_point=(0.0, 0.0, 0.0),
        cutting_plane_normal=(0.0, 0.0, 1.0),
    )
    view.hidden_line_data()
    return part, view


def _hatch_dir_deg(p0, p1) -> float:
    return math.degrees(math.atan2(p1[1] - p0[1], p1[0] - p0[0])) % 180.0


def _line_angle_delta_deg(a, b) -> float:
    d = abs((a - b) % 180.0)
    if d > 90.0:
        d = 180.0 - d
    return d


def _polyline_length(poly) -> float:
    if len(poly) < 2:
        return 0.0
    return sum(math.dist(poly[i], poly[i + 1]) for i in range(len(poly) - 1))


def _point_in_polygon(polygon, point) -> bool:
    x, y = point
    inside = False
    n = len(polygon)
    for i in range(n):
        x0, y0 = polygon[i]
        x1, y1 = polygon[(i + 1) % n]
        if (y0 > y) != (y1 > y):
            crossing = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
            if x < crossing:
                inside = not inside
    return inside


def _in_material(regions, point) -> bool:
    for outer, holes in regions:
        if _point_in_polygon(outer, point) and not any(
                _point_in_polygon(h, point) for h in holes):
            return True
    return False


def _occ_cut_area_and_length(part, point, normal):
    compound, _ = FeatureEvaluator(part, posed=False).evaluate()
    clipped = clip_compound_to_half_space(compound, point, normal)
    faces = identify_cut_faces(clipped, point, normal)
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    area = 0.0
    length = 0.0
    for face in faces:
        props = GProp_GProps()
        brepgprop.SurfaceProperties(face, props)
        area += abs(props.Mass())
        length += _polyline_length(cut_face_outline_3d(face))
        for hole in cut_face_hole_outlines_3d(face):
            length += _polyline_length(hole)
    return area, length, faces


def _branch_xy(ang_deg, r, perp):
    rad = math.radians(ang_deg)
    ux, uy = math.cos(rad), math.sin(rad)
    px, py = -uy, ux
    return (ux * r + px * perp, uy * r + py * perp)


def _mouth_id_hits(polylines, id_r=MAIN_ID / 2.0):
    """Samples on the main ID that sit in a branch-mouth angular slot."""
    half_id = math.degrees(math.atan2(BRANCH_ID / 2.0, id_r))
    hits = []
    for pl in polylines:
        for x, y in pl:
            r = math.hypot(x, y)
            if abs(r - id_r) > 0.4:
                continue
            a = math.degrees(math.atan2(y, x))
            for clock in CLOCKS_DEG:
                da = (a - clock + 180.0) % 360.0 - 180.0
                if abs(da) < half_id - 0.75:
                    hits.append((clock, a, r))
    return hits


def _branch_end_spans(polylines):
    """Visible strokes of the branch-end ID (r = 57.5, ~11 mm)."""
    found = []
    for pl in polylines:
        if len(pl) < 2:
            continue
        rs = [math.hypot(x, y) for x, y in pl]
        if min(rs) < BRANCH_END_R - 0.4 or max(rs) > BRANCH_END_R + 0.4:
            continue
        length = _polyline_length(pl)
        if length >= 8.0:
            found.append(length)
    return found


class TestFusedBranchTubeSectionOutline:
    """Cut C-shapes stay open; Y14.3 remaining edges stay drawn."""

    def test_cut_face_id_is_open_at_each_branch_mouth(self):
        """The cut-face wires themselves do not span a mouth. That is
        the leftover the hull pass used to chase: a chord of the cut
        ID, not a remaining 3D edge."""
        _part, view = _manifold_section()
        regions = view.cut_face_regions_2d()
        cut_wires = [outer for outer, _holes in regions]
        cut_wires.extend(h for _o, holes in regions for h in holes)
        assert _mouth_id_hits(cut_wires) == [], (
            'cut-face wires close the ID across a branch mouth'
        )

    def test_branch_bore_main_bore_intersection_stays_at_r40(self):
        """Y14.3: the Steinmetz intersection (r = 40, z in [-5.5, 0])
        projects onto the ID arc across each mouth. A convex hull of
        the C-cut dropped it at face-on. The polygons keep it."""
        _part, view = _manifold_section()
        hits = _mouth_id_hits(view.hidden_line_data().all_visible())
        clocks = {clock for clock, _a, _r in hits}
        assert clocks == set(CLOCKS_DEG), (
            f'visible intersection edges at r=40 missing at clocks '
            f'{sorted(set(CLOCKS_DEG) - clocks)}; got {len(hits)} samples'
        )

    def test_branch_end_line_stays_at_r575(self):
        """Y14.3: the inner circular edge of each branch end-face,
        seen edge-on at r = 57.5. The hull leftover pass dropped it."""
        _part, view = _manifold_section()
        spans = _branch_end_spans(view.hidden_line_data().all_visible())
        assert len(spans) == 3, (
            f'expected one ~11 mm branch-end line per clock, got {spans}'
        )
        for length in spans:
            assert length == pytest.approx(BRANCH_ID, abs=0.5)

    def test_visible_outline_covers_the_cut_and_keeps_beyond_plane_edges(self):
        """Every cut-face vertex is drawn. Visible samples off the
        wires sit outside the cut polygons (remaining 3D edges), not
        in material."""
        _part, view = _manifold_section()
        regions = view.cut_face_regions_2d()
        cut_wires = [outer for outer, _holes in regions]
        cut_wires.extend(h for _o, holes in regions for h in holes)
        visible = view.hidden_line_data().all_visible()
        assert visible, 'section produced no visible outline'
        in_material = []
        for pl in visible:
            for p in pl:
                if _dist_point_to_wires(p, cut_wires) <= _ON_CUT_WIRE_TOL_MM:
                    continue
                if _point_in_cut_region(p, regions) == 'material':
                    in_material.append(p)
        assert in_material == [], (
            f'{len(in_material)} visible sample(s) sit in cut material '
            f'off the outline; first {in_material[:3]}'
        )
        missing = []
        for wire in cut_wires:
            step = max(1, len(wire) // 12)
            for p in wire[::step]:
                if _dist_point_to_wires(p, visible) > _ON_CUT_WIRE_TOL_MM:
                    missing.append(p)
        assert missing == [], (
            f'cut-face outline is missing from the drawing at {missing[:3]}'
        )

    def test_outline_covers_the_occ_cut_wires(self):
        """Visible length is at least the OCC cut. Y14.3 remaining
        edges make it longer; they must not replace the cut."""
        part, view = _manifold_section()
        occ_area, occ_length, faces = _occ_cut_area_and_length(
            part, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert faces, 'OCC section produced no cut faces'
        vis_length = sum(
            _polyline_length(pl) for pl in view.hidden_line_data().all_visible()
        )
        assert vis_length >= occ_length * (1.0 - _LENGTH_TOL_FRAC), (
            f'visible outline length {vis_length:.1f} mm shorter than OCC '
            f'cut-wire {occ_length:.1f} mm (area {occ_area:.1f} mm²)'
        )

    def test_remaining_edges_stay_at_one_degree(self):
        """1° is not face-on. Remaining r=40 and r=57.5 edges stay,
        same as at 0°. Continuity pin (B2a)."""
        ang = math.radians(1.0)
        look = (math.sin(ang), 0.0, -math.cos(ang))
        _part, view = _manifold_section(look_dir=look)
        vis = view.hidden_line_data().all_visible()
        clocks = {c for c, _a, _r in _mouth_id_hits(vis)}
        assert clocks == set(CLOCKS_DEG), (
            f'1° look dropped the r=40 intersection at clocks '
            f'{sorted(set(CLOCKS_DEG) - clocks)}'
        )
        assert len(_branch_end_spans(vis)) == 3, (
            '1° look dropped the r=57.5 branch-end lines'
        )

    def test_a_ten_degree_tilt_covers_the_cut_wire(self):
        """A 10° look is not face-on. ``_FACE_ON_DOT = 0.95`` still
        treated it as one (cos 10° ≈ 0.985), dropped remaining HLR,
        then ``_wire_covered_by`` skipped a cut wire HLR had only
        partly drawn: 467 mm of outline against a 585 mm cut, 10.9 %
        of the wire more than 0.5 mm from any stroke. The outline must
        cover every cut-wire sample to within that 0.5 mm."""
        part = make_branch_manifold()
        ang = math.radians(10.0)
        look = (math.sin(ang), 0.0, -math.cos(ang))
        view = SectionView(
            part=part,
            projection='top',
            look_dir=look,
            cutting_plane_point=(0.0, 0.0, 0.0),
            cutting_plane_normal=(0.0, 0.0, 1.0),
        )
        view.hidden_line_data()
        regions = view.cut_face_regions_2d()
        assert regions, 'tilted section produced no cut face'
        cut_wires = [outer for outer, _holes in regions]
        cut_wires.extend(h for _o, holes in regions for h in holes)
        visible = view.hidden_line_data().all_visible()
        missing = []
        for wire in cut_wires:
            for p in wire:
                if _dist_point_to_wires(p, visible) > _ON_CUT_WIRE_TOL_MM:
                    missing.append(p)
        assert missing == [], (
            f'{len(missing)} cut-wire sample(s) sit more than '
            f'{_ON_CUT_WIRE_TOL_MM} mm from the outline at 10°; '
            f'first {missing[:3]}'
        )

    def test_outer_wall_meets_each_branch(self):
        """Each branch OD wall joins the main OD at the circle-circle
        intersection — the point the 2.5 mm 'gap' used to skip."""
        _part, view = _manifold_section()
        cut = view.cut_face_polylines_2d()
        vis = list(view.hidden_line_data().all_visible())
        od_r = MAIN_OD / 2.0
        half = math.degrees(math.atan2(BRANCH_OD / 2.0, od_r))
        for clock in CLOCKS_DEG:
            for sign in (-1.0, 1.0):
                ang = math.radians(clock + sign * half)
                target = (od_r * math.cos(ang), od_r * math.sin(ang))
                d_cut = _dist_point_to_wires(target, cut)
                d_vis = _dist_point_to_wires(target, vis)
                assert d_cut < 0.35, (
                    f'cut-face outline misses the OD/branch junction at '
                    f'clock {clock} ({target[0]:.2f}, {target[1]:.2f}); '
                    f'{d_cut:.3f} mm away'
                )
                assert d_vis < 0.35, (
                    f'visible outline misses the OD/branch junction at '
                    f'clock {clock} ({target[0]:.2f}, {target[1]:.2f}); '
                    f'{d_vis:.3f} mm away'
                )


class TestFusedBranchTubeSectionHatch:
    """(b) Every cut face is hatched and the area is the OCC cut."""

    def test_hatched_area_matches_occ_cut_faces(self):
        part, view = _manifold_section()
        occ_area, _length, faces = _occ_cut_area_and_length(
            part, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        regions = view.cut_face_regions_2d()
        assert len(regions) == len(faces)
        hatched = 0.0
        for outer, holes in regions:
            hatched += abs(polygon_area(outer))
            for hole in holes:
                hatched -= abs(polygon_area(hole))
        assert hatched == pytest.approx(occ_area, rel=_AREA_TOL_FRAC, abs=2.0), (
            f'hatched region area {hatched:.3f} mm² vs OCC {occ_area:.3f} mm²'
        )

    def test_every_cut_face_is_hatched(self):
        _part, view = _manifold_section()
        regions = view.cut_face_regions_2d()
        assert len(regions) >= 3, (
            f'expected the annulus to split into three C-faces, got {len(regions)}'
        )
        for i, (outer, holes) in enumerate(regions):
            segs = generate_hatch_segments(
                outer, holes=holes,
                angle_deg=view.hatch_angle_deg,
                spacing_mm=view.hatch_spacing_mm,
            )
            assert segs, f'cut face {i} produced no hatch segments'

    def test_hatch_clears_main_and_branch_walls(self):
        """Andrew 2026-11-19 round 4: one angle per body, at least
        about 20° off long straight walls where that choice exists."""
        _part, view = _manifold_section()
        regions = view.cut_face_regions_2d()
        assert regions
        for i, (outer, holes) in enumerate(regions):
            segs = generate_hatch_segments(
                outer, holes=holes,
                angle_deg=view.hatch_angle_deg,
                spacing_mm=view.hatch_spacing_mm,
            )
            assert segs, f'cut face {i} produced no hatch segments'
            clearance = hatch_wall_clearance_deg(outer, holes, segs)
            assert clearance >= HATCH_WALL_CLEARANCE_DEG - 1.0, (
                f'cut face {i}: hatch-to-wall {clearance:.1f}° is under '
                f'{HATCH_WALL_CLEARANCE_DEG}° (parallel-hatch mutant)'
            )

    def test_one_hatch_angle_per_body(self):
        """Wedge-split mutant: one part must not become many angles."""
        _part, view = _manifold_section()
        regions = view.cut_face_regions_2d()
        body = choose_hatch_angle_for_body(regions, view.hatch_angle_deg)
        dirs = []
        for i, (outer, holes) in enumerate(regions):
            parts = hatch_parts_for_region(
                outer, holes, view.hatch_angle_deg)
            assert len(parts) == 1, (
                f'cut face {i} split into {len(parts)} hatch parts'
            )
            segs = generate_hatch_segments(
                outer, holes=holes,
                angle_deg=view.hatch_angle_deg,
                spacing_mm=view.hatch_spacing_mm,
            )
            assert segs, f'cut face {i} produced no hatch segments'
            for (p0, p1) in segs:
                dirs.append(_hatch_dir_deg(p0, p1))
        assert dirs
        for ang in dirs:
            assert _line_angle_delta_deg(ang, body) < 2.0, (
                f'hatch {ang:.1f}° is not the body angle {body:.1f}°'
            )

    def test_one_mm_branch_walls_are_solid_filled(self):
        """Y14.2 thin-section: 1 mm walls cannot hold two stock lines."""
        _part, view = _manifold_section()
        regions = view.cut_face_regions_2d()
        all_segs = []
        for outer, holes in regions:
            all_segs.extend(generate_hatch_segments(
                outer, holes=holes,
                angle_deg=view.hatch_angle_deg,
                spacing_mm=view.hatch_spacing_mm,
            ))
        for ang in CLOCKS_DEG:
            wall = _branch_xy(ang, 50.0, 6.0)
            near = hatch_segments_near(wall, all_segs, 0.7)
            assert len(near) >= 2, (
                f'1 mm branch wall at clock {ang} has {len(near)} hatch '
                f'line(s); expected a solid fill'
            )


class TestPlainTubeHatchIdentity:
    """Circles are angle-neutral. A plain tube stays at 45°, the
    same segments main would draw."""

    def test_plain_tube_stays_at_45_byte_identical_to_main(self):
        _part, view = _plain_tube_section()
        regions = view.cut_face_regions_2d()
        assert regions
        assert choose_hatch_angle_for_body(
            regions, view.hatch_angle_deg) == 45.0
        bind_body_hatch_angle([], 0.0)
        for i, (outer, holes) in enumerate(regions):
            aligned = generate_hatch_segments(
                outer, holes=holes,
                angle_deg=45.0,
                spacing_mm=view.hatch_spacing_mm,
                align_to_walls=True,
            )
            stock = generate_hatch_segments(
                outer, holes=holes,
                angle_deg=45.0,
                spacing_mm=view.hatch_spacing_mm,
                align_to_walls=False,
            )
            assert aligned == stock, (
                f'plain-tube region {i} is not byte-identical to 45°'
            )
            parts = hatch_parts_for_region(outer, holes, 45.0)
            assert len(parts) == 1
            assert parts[0][2] == 45.0

    def test_branch_walls_are_material_and_bores_are_not(self):
        _part, view = _manifold_section()
        regions = view.cut_face_regions_2d()
        for ang in CLOCKS_DEG:
            wall = _branch_xy(ang, 50.0, 6.0)
            bore = _branch_xy(ang, 50.0, 0.0)
            mouth = _branch_xy(ang, 41.25, 0.0)
            assert _in_material(regions, wall), (
                f'branch wall at clock {ang} is not in a hatched region'
            )
            assert not _in_material(regions, bore), (
                f'branch bore at clock {ang} is being hatched'
            )
            assert not _in_material(regions, mouth), (
                f'main-wall bore mouth at clock {ang} is being hatched'
            )


class TestAndrew4209DrawingExport:
    """Andrew's path: Drawing + SectionView, exported to SVG and PDF.

    Default-on outline equals main on this model: remaining r=40 and
    r=57.5 edges are present (Y14.3). Hatch of the C-faces and the
    OD/branch junctions already hold on main. The pin that genuinely
    differs from main is ``show_beyond_cut=False`` (zero off-wire
    samples). An ImportError of that keyword on main is not that pin.
    """

    def test_drawing_export_svg_and_pdf(self, tmp_path):
        pytest.importorskip(
            'reportlab', reason='reportlab is required for PDF export')
        from kenforma.drawing.document import Drawing, DrawingMetadata
        from kenforma.drawing.sheet import Sheet

        part = make_branch_manifold()
        drawing = Drawing(
            sheet=Sheet.B(scale='1:1'),
            metadata=DrawingMetadata(title='4209 pin'),
        )
        view = drawing.view(SectionView(
            part=part,
            projection='top',
            cutting_plane_point=(0.0, 0.0, 0.0),
            cutting_plane_normal=(0.0, 0.0, 1.0),
            pos=(180.0, 150.0),
        ))
        svg_path = tmp_path / 'branch_manifold.svg'
        pdf_path = tmp_path / 'branch_manifold.pdf'
        drawing.export(str(svg_path), backend='svg')
        drawing.export(str(pdf_path), backend='pdf')
        assert svg_path.is_file() and svg_path.stat().st_size > 0
        assert pdf_path.is_file() and pdf_path.stat().st_size > 0
        svg = svg_path.read_text(encoding='utf-8')
        assert 'class="hatching"' in svg, (
            'SVG export of Andrew\'s section has no hatching group'
        )

        vis = view.hidden_line_data().all_visible()
        clocks = {c for c, _a, _r in _mouth_id_hits(vis)}
        assert clocks == set(CLOCKS_DEG), (
            f'exported section dropped the r=40 intersection at clocks '
            f'{sorted(set(CLOCKS_DEG) - clocks)}'
        )
        assert len(_branch_end_spans(vis)) == 3, (
            'exported section dropped the r=57.5 branch-end lines'
        )
        regions = view.cut_face_regions_2d()
        for ang in CLOCKS_DEG:
            wall = _branch_xy(ang, 50.0, 6.0)
            assert _in_material(regions, wall), (
                f'exported section does not hatch the branch wall at '
                f'clock {ang}'
            )
        od_r = MAIN_OD / 2.0
        half = math.degrees(math.atan2(BRANCH_OD / 2.0, od_r))
        for clock in CLOCKS_DEG:
            ang = math.radians(clock + half)
            target = (od_r * math.cos(ang), od_r * math.sin(ang))
            assert _dist_point_to_wires(target, vis) < 0.35, (
                f'exported section misses the OD/branch junction at '
                f'clock {clock}'
            )


class TestShowBeyondCutOff:
    """Cut-face-only mode. This is the pin that differs from main.

    Main's HLR of Andrew's model has off-wire remaining edges (r=40,
    r=57.5). ``show_beyond_cut=False`` drops them. Default ON keeps
    them — that equals main. A TypeError/ImportError of the new
    keyword on main is not this pin.
    """

    def test_off_has_zero_off_wire_samples_and_the_same_hatch(self):
        _part, on = _manifold_section()
        _part_off, off = _manifold_section(show_beyond_cut=False)
        on_regions = on.cut_face_regions_2d()
        off_regions = off.cut_face_regions_2d()
        assert len(on_regions) == len(off_regions)
        on_area = sum(
            abs(polygon_area(o)) - sum(abs(polygon_area(h)) for h in hs)
            for o, hs in on_regions)
        off_area = sum(
            abs(polygon_area(o)) - sum(abs(polygon_area(h)) for h in hs)
            for o, hs in off_regions)
        assert off_area == pytest.approx(on_area, rel=1e-9, abs=1e-6)

        cut_wires = [outer for outer, _h in off_regions]
        cut_wires.extend(h for _o, hs in off_regions for h in hs)
        off_vis = off.hidden_line_data().all_visible()
        far = [
            p for pl in off_vis for p in pl
            if _dist_point_to_wires(p, cut_wires) > _ON_CUT_WIRE_TOL_MM
        ]
        assert far == [], (
            f'show_beyond_cut=False left {len(far)} off-wire samples; '
            f'first {far[:3]}'
        )
        on_vis = on.hidden_line_data().all_visible()
        on_far = [
            p for pl in on_vis for p in pl
            if _dist_point_to_wires(p, cut_wires) > _ON_CUT_WIRE_TOL_MM
        ]
        assert on_far, (
            'default-on should keep remaining edges, as main does; '
            'got 0 off-wire samples'
        )
        assert _mouth_id_hits(on_vis), (
            'default-on dropped the r=40 edges that main draws'
        )
        assert len(_branch_end_spans(on_vis)) == 3


class TestSingleBodySectionUnchanged:
    """(c) A rectangular block section still draws one hatched cut face."""

    def test_block_section_is_one_hatched_rectangle(self):
        part = _make_block()
        view = SectionView(
            part=part, projection='front',
            cutting_plane_point=(20.0, 20.0, 10.0),
            cutting_plane_normal=(0.0, 1.0, 0.0),
        )
        data = view.hidden_line_data()
        regions = view.cut_face_regions_2d()
        assert len(regions) == 1
        outer, holes = regions[0]
        assert holes == []
        xs = [p[0] for p in outer]
        ys = [p[1] for p in outer]
        assert min(xs) == pytest.approx(0.0, abs=0.05)
        assert max(xs) == pytest.approx(40.0, abs=0.05)
        # Front projection of the Y=20 cut: X along the sheet, Z up.
        assert max(ys) - min(ys) == pytest.approx(20.0, abs=0.05)

        segs = generate_hatch_segments(
            outer, holes=holes,
            angle_deg=view.hatch_angle_deg,
            spacing_mm=view.hatch_spacing_mm,
        )
        assert len(segs) >= 8

        cut_wires = [outer]
        far = [
            p for pl in data.all_visible() for p in pl
            if _dist_point_to_wires(p, cut_wires) > 1.0
        ]
        assert far == [], (
            f'single-body section grew leftover strokes off the cut: {far[:4]}'
        )
