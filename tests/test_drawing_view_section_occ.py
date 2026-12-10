"""
tests/test_drawing_view_section_occ.py
=======================================
OCC-gated tests for ``SectionView`` — the full half-space-clip +
HLR-projection roundtrip on real Parts. Skips cleanly when pythonocc
isn't available (matching the pattern in ``test_drawing_view_occ.py``).

Three layers covered here:

  1. ``clip_compound_to_half_space`` — produces a non-degenerate
     TopoDS_Shape with the expected reduction in extent.
  2. ``identify_cut_faces`` — finds the cut surfaces on the clipped
     compound.
  3. End-to-end ``SectionView.hidden_line_data()`` — projects the
     clipped shape and populates ``cut_face_polylines_2d`` with the
     2D outline of each cut face.

All coordinates in this file are in **millimetres**, matching the OCC
compound's internal convention (see ``kenforma/export/step.py`` around
line 739 — "OCC works in mm internally"). A 40 mm block's bbox extends
0→40 in each axis, NOT 0→0.040. Intentionally inconsistent with
``Part.bbox_si()``'s SI-metres convention; see
``kenforma/drawing/view/_section_cut.py`` module docstring for the
rationale.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.drawing.view._hidden_line import _occ_available

pytestmark = [
    pytest.mark.occ,
    pytest.mark.skipif(
        not _occ_available(),
        reason='pythonocc-core not available; SectionView OCC paths skipped.',
    ),
]


# ── Imports gated past the skipif ─────────────────────────────────────────────

from kenforma.drawing.view.section import SectionView
from kenforma.drawing.view._section_cut import (
    clip_compound_to_half_space,
    identify_cut_faces,
    cut_face_outline_3d,
    SectionCutError,
)

from kenforma.part import Part, Material
from kenforma.units import UnitSystem, mm
from kenforma.color import ColorRegistry


# ── Fixtures ──────────────────────────────────────────────────────────────────

def _make_block(width=40.0, depth=40.0, height=20.0):
    """A simple rectangular block: ``width × depth × height`` mm. Sits
    with its base on the XY plane, growing in +Z. Used as a known-shape
    section target."""
    units = UnitSystem('mm', 'degree')
    p = Part(name='block', units=units, material=Material.steel(),
             registry=ColorRegistry())

    @p.sketch(p.XY_plane)
    def base(sk):
        sk.polyline([
            (0*mm,     0*mm),
            (width*mm, 0*mm),
            (width*mm, depth*mm),
            (0*mm,     depth*mm),
        ], name='outline')
        return sk

    p.extrude(base, depth=height*mm, name='Block')
    return p


def _make_counterbore_block():
    """B2a probe: 40×40×20 mm block, Ø20×5 counterbore, Ø10 thru.

    Sectioned face-on in the counterbore (plane at z=17.5 mm, looking
    along −Z). The r=5 floor / thru-hole edge sits 2.5 mm behind the
    plane, inside the Ø20 hole of the cut. Main draws it at 0°, 0.08°
    and 1°; the face-on leftover drop did not.
    """
    part = _make_block(40.0, 40.0, 20.0)
    # offset_plane keeps the XY origin; plane_from_face('Block.top')
    # origins at the face centroid.
    top = part.offset_plane(part.XY_plane, offset=20.0 * mm)
    cx, cy = 20.0 * mm, 20.0 * mm

    @part.sketch(top)
    def cbore(sk):
        c = sk.point(cx, cy, name='cbore_c')
        sk.circle(c, radius=10.0 * mm, name='cbore')
        sk.constrain(sk.fixed_point(c))
        return sk

    part.cut_extrude(cbore, depth=5.0 * mm, name='CBore')

    @part.sketch(top)
    def thru(sk):
        c = sk.point(cx, cy, name='thru_c')
        sk.circle(c, radius=5.0 * mm, name='thru')
        sk.constrain(sk.fixed_point(c))
        return sk

    part.cut_extrude(thru, depth=25.0 * mm, name='Thru')
    return part


def _counterbore_section(tilt_deg=0.0):
    part = _make_counterbore_block()
    kwargs = dict(
        part=part,
        projection='top',
        cutting_plane_point=(20.0, 20.0, 17.5),
        cutting_plane_normal=(0.0, 0.0, 1.0),
    )
    if tilt_deg:
        ang = math.radians(tilt_deg)
        kwargs['look_dir'] = (math.sin(ang), 0.0, -math.cos(ang))
    view = SectionView(**kwargs)
    view.hidden_line_data()
    return part, view


def _r5_floor_hits(view):
    """Visible samples on the r=5 floor/thru-hole edge, in the Ø20 hole."""
    regions = view.cut_face_regions_2d()
    assert regions, 'counterbore section has no cut face'
    holes = [h for _o, hs in regions for h in hs]
    assert holes, 'cut face has no hole (expected the Ø20 counterbore)'

    def _centroid(loop):
        return (sum(p[0] for p in loop) / len(loop),
                sum(p[1] for p in loop) / len(loop))

    def _mean_r(loop):
        cx, cy = _centroid(loop)
        return sum(math.hypot(p[0] - cx, p[1] - cy) for p in loop) / len(loop)

    hole = min(holes, key=lambda loop: abs(_mean_r(loop) - 10.0))
    cx, cy = _centroid(hole)
    hits = []
    for pl in view.hidden_line_data().all_visible():
        for x, y in pl:
            r = math.hypot(x - cx, y - cy)
            if abs(r - 5.0) <= 0.45:
                hits.append((x, y, r))
    return hits


def _eval_compound(part):
    """Run FeatureEvaluator on a part and return its OCC compound."""
    from kenforma.export.step import FeatureEvaluator
    compound, _ = FeatureEvaluator(part).evaluate()
    return compound


# ── clip_compound_to_half_space ───────────────────────────────────────────────

class TestClipCompoundToHalfSpace:

    def test_clip_through_centre_keeps_half(self):
        # 40×40×20 mm block, cut through Y=20.0 mm (the middle of the
        # depth) with normal +Y. The half-space behind +Y keeps the
        # half with Y < 20 — i.e. the front half of the block.
        # (All coordinates in mm — see file docstring.)
        part = _make_block()
        compound = _eval_compound(part)
        clipped = clip_compound_to_half_space(
            compound,
            plane_point=(20.0, 20.0, 10.0),
            plane_normal=(0.0, 1.0, 0.0),
        )
        # The result should be non-null.
        assert clipped is not None
        # And its Y-extent should be roughly half (0 to 20 mm).
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRepBndLib import brepbndlib
        bbox = Bnd_Box()
        brepbndlib.Add(clipped, bbox)
        xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
        # X extent: still 0 to 40 mm
        assert math.isclose(xmin, 0.0, abs_tol=1e-3)
        assert math.isclose(xmax, 40.0, abs_tol=1e-3)
        # Y extent: 0 to ~20 mm (the cut removes the back half)
        assert math.isclose(ymin, 0.0, abs_tol=1e-3)
        assert math.isclose(ymax, 20.0, abs_tol=1e-3)
        # Z extent: still 0 to 20 mm
        assert math.isclose(zmin, 0.0, abs_tol=1e-3)
        assert math.isclose(zmax, 20.0, abs_tol=1e-3)

    def test_clip_with_reversed_normal_keeps_other_half(self):
        # Same plane, but normal -Y. Now the half-space behind -Y keeps
        # the half with Y > 20 — the back half.
        part = _make_block()
        compound = _eval_compound(part)
        clipped = clip_compound_to_half_space(
            compound,
            plane_point=(20.0, 20.0, 10.0),
            plane_normal=(0.0, -1.0, 0.0),
        )
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRepBndLib import brepbndlib
        bbox = Bnd_Box()
        brepbndlib.Add(clipped, bbox)
        _, ymin, _, _, ymax, _ = bbox.Get()
        # Back half: Y from ~20 to 40 mm
        assert math.isclose(ymin, 20.0, abs_tol=1e-3)
        assert math.isclose(ymax, 40.0, abs_tol=1e-3)

    def test_zero_normal_raises(self):
        part = _make_block()
        compound = _eval_compound(part)
        with pytest.raises(SectionCutError):
            clip_compound_to_half_space(
                compound, plane_point=(0, 0, 0), plane_normal=(0, 0, 0),
            )


# ── identify_cut_faces ────────────────────────────────────────────────────────

class TestIdentifyCutFaces:

    def test_block_through_centre_has_one_cut_face(self):
        # Cut the 40×40×20 mm block through Y=20.0 mm. The result has
        # one planar face on that plane — the cut surface (a 40×20 mm
        # rectangle). All coords in mm — see file docstring.
        part = _make_block()
        compound = _eval_compound(part)
        plane_point  = (20.0, 20.0, 10.0)
        plane_normal = (0.0, 1.0, 0.0)
        clipped = clip_compound_to_half_space(compound, plane_point, plane_normal)
        cut_faces = identify_cut_faces(clipped, plane_point, plane_normal)
        assert len(cut_faces) == 1

    def test_no_cut_faces_when_plane_misses_part(self):
        # Plane far outside the part — clipping gives the whole part
        # (or empty, depending on which side); either way no cut surface.
        # 1000 mm = 1 m, well past the 40 mm block.
        part = _make_block()
        compound = _eval_compound(part)
        plane_point = (0.0, 1000.0, 0.0)     # 1000 mm = 1 m away in Y
        plane_normal = (0.0, 1.0, 0.0)
        clipped = clip_compound_to_half_space(compound, plane_point, plane_normal)
        cut_faces = identify_cut_faces(clipped, plane_point, plane_normal)
        assert cut_faces == []


# ── cut_face_outline_3d ───────────────────────────────────────────────────────

class TestCutFaceOutline:

    def test_outline_traces_rectangle(self):
        # The cut face on a sliced block is a 40×20 mm rectangle. Its
        # outer wire's polyline should span those extents in X and Z.
        # All coordinates in mm — see file docstring.
        part = _make_block()
        compound = _eval_compound(part)
        plane_point  = (20.0, 20.0, 10.0)
        plane_normal = (0.0, 1.0, 0.0)
        clipped = clip_compound_to_half_space(compound, plane_point, plane_normal)
        cut_faces = identify_cut_faces(clipped, plane_point, plane_normal)
        outline = cut_face_outline_3d(cut_faces[0])
        xs = [p[0] for p in outline]
        zs = [p[2] for p in outline]
        # Extent in X: 0 to 40 mm
        assert math.isclose(min(xs), 0.0, abs_tol=1e-3)
        assert math.isclose(max(xs), 40.0, abs_tol=1e-3)
        # Extent in Z: 0 to 20 mm
        assert math.isclose(min(zs), 0.0, abs_tol=1e-3)
        assert math.isclose(max(zs), 20.0, abs_tol=1e-3)
        # Y is on the cutting plane: every point should have y ≈ 20.0
        for p in outline:
            assert math.isclose(p[1], 20.0, abs_tol=1e-3)


# ── End-to-end SectionView ────────────────────────────────────────────────────

class TestSectionViewEndToEnd:

    def test_section_view_hidden_line_data_populates_cut_polylines(self):
        # Front-view section through the middle of the block.
        # Cutting plane y=20 mm (centre of the 40mm depth).
        part = _make_block()
        sv = SectionView(
            part=part, projection='front',
            cutting_plane_point=(20.0, 20.0, 10.0),
            cutting_plane_normal=(0.0, 1.0, 0.0),
        )
        # Trigger HLR — this is the full roundtrip.
        data = sv.hidden_line_data()
        # Standard HLR fields populated.
        assert data is not None
        assert data.bbox is not None
        # Cut-face polylines populated by the side-effect.
        polylines = sv.cut_face_polylines_2d()
        assert len(polylines) == 1
        # First polyline should have enough vertices to trace a rectangle's
        # 4 edges with sampling.
        assert len(polylines[0]) >= 4

    def test_section_view_hlr_cache_persists(self):
        part = _make_block()
        sv = SectionView(
            part=part, projection='front',
            cutting_plane_point=(20.0, 20.0, 10.0),
            cutting_plane_normal=(0.0, 1.0, 0.0),
        )
        data_a = sv.hidden_line_data()
        data_b = sv.hidden_line_data()
        assert data_a is data_b      # cached, not re-computed

    def test_section_view_with_no_cut_disabled_hatching(self):
        # Plane misses the part entirely; no cut faces. hatch_enabled
        # is still True, but cut_face_polylines_2d returns []. The SVG
        # backend should handle this without crashing (covered in the
        # non-OCC test file's "empty cut faces emits no hatching" case).
        # Plane at y=1000 mm (= 1 m), block extends y=0..40 mm.
        part = _make_block()
        sv = SectionView(
            part=part, projection='front',
            cutting_plane_point=(0.0, 1000.0, 0.0),
            cutting_plane_normal=(0.0, 1.0, 0.0),
        )
        sv.hidden_line_data()
        assert sv.cut_face_polylines_2d() == []


# ── The outline is a connected traversal of the wire ───────────────────────────

def _load_shipped_mug():
    """The shipped coffee mug — a hollow revolve unioned with a handle.

    A block's cut face is one convex loop, and its edges come back in
    wire order whether or not anything asks for them that way. The mug's
    does not: its cut face is the boolean union of a bore and a slab, and
    it is the smallest shipped part whose outer wire exposes the
    ordering. Loaded rather than rebuilt so the test moves if the example
    does.
    """
    from kenforma.drawing.document import Drawing
    from kenforma.drawing.sheet import Sheet

    example = (Path(__file__).parent.parent / 'examples'
               / 'coffee_mug.kenforma')
    drawing = Drawing(sheet=Sheet.B())
    return drawing.load_part(str(example), str(example))


def _point_in_polygon(polygon, point) -> bool:
    """Even-odd ray cast, the rule the hatching generator fills by."""
    x, y = point
    inside = False
    for i in range(len(polygon) - 1):
        (x0, y0), (x1, y1) = polygon[i], polygon[i + 1]
        if (y0 > y) != (y1 > y):
            crossing = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
            if x < crossing:
                inside = not inside
    return inside


class TestCutFaceOutlineIsConnected:
    """``cut_face_outline_3d`` samples each edge of the outer wire and
    concatenates the runs, so the runs have to arrive in wire order and
    each has to be sampled from the end the wire arrives at.

    ``TopExp_Explorer`` gives neither: it yields a wire's edges in
    topological order, which is wire order only by luck, and it says
    nothing about the orientation each edge carries *within* the wire.
    Both halves are load-bearing — measured on the mug, the longest
    segment in a 384-point outline whose median is 2.13 mm is 118.17 mm
    with ``TopExp_Explorer``, still 94.67 mm with ``BRepTools_WireExplorer``
    alone, and 3.28 mm once reversed edges are sampled backwards.

    The consequence is not a cosmetic one. A disconnected outline closes
    itself across whatever lies between its loose ends, and the hatching
    generator fills what it is given — so a section of a hollow part
    hatches its cavity, which on a drawing means solid material.
    """

    def _mug_section(self):
        return SectionView(
            part=_load_shipped_mug(), projection='front',
            cutting_plane_point=(0.0, 0.0, 0.0),
            cutting_plane_normal=(0.0, 1.0, 0.0),
        )

    def test_no_segment_jumps_across_the_outline(self):
        """A jump is the signature: sampling is even along an edge, so a
        segment tens of times the median is a seam between two runs that
        do not meet."""
        for polyline in self._mug_section().cut_face_polylines_2d():
            lengths = [math.dist(polyline[i], polyline[i + 1])
                       for i in range(len(polyline) - 1)]
            median = sorted(lengths)[len(lengths) // 2]
            assert max(lengths) < 10 * median, (
                f'outline jumps {max(lengths):.3f} mm where the median '
                f'sample step is {median:.3f} mm')

    def test_the_bore_is_not_material(self):
        """The property a reader of the sheet relies on.

        ``(0, 30)`` is on the mug's centre line, 30 mm up — inside the
        bore, which is air. With the wire mis-ordered the outline closes
        diagonally across the cavity and this point falls inside it, so
        the sheet hatches the inside of the mug.
        """
        polylines = self._mug_section().cut_face_polylines_2d()
        assert not any(_point_in_polygon(p, (0.0, 30.0)) for p in polylines), (
            'the middle of the bore is being reported as material')

    def test_the_wall_is_still_material(self):
        """The control. An outline that enclosed nothing would satisfy
        the test above and be just as wrong; ``(41, 50)`` sits between
        the bore wall at u=38.1 and the outer wall at u=44.45."""
        polylines = self._mug_section().cut_face_polylines_2d()
        assert any(_point_in_polygon(p, (41.0, 50.0)) for p in polylines), (
            'the mug wall should be material')


# ── Holes in a cut face ───────────────────────────────────────────────────────

class TestCutFaceHoles:
    """A hole enclosed by a cut face reaches the hatcher as a hole.

    Sectioning the shipped bracket *parallel* to its face, at
    mid-thickness, cuts through all four bolt holes at once: the cut
    face is the plate's rectangle with four circular inner wires. The
    edge-on section the other tests use never exercises this, because
    a plate cut across its thickness has no enclosed hole.
    """

    def _plate_section(self):
        from kenforma.drawing.document import Drawing
        from kenforma.drawing.sheet import Sheet

        example = (Path(__file__).parent.parent / 'examples'
                   / 'bracket.kenforma')
        drawing = Drawing(sheet=Sheet.B(scale='1:1'))
        part = drawing.load_part(str(example), str(example))
        view = SectionView(
            part=part, projection='top',
            cutting_plane_point=(0.0, 0.0, 3.175),
            cutting_plane_normal=(0.0, 0.0, 1.0),
            pos=(216.0, 150.0),
        )
        drawing.view(view)
        return view

    def test_the_bolt_holes_arrive_as_holes(self):
        regions = self._plate_section().cut_face_regions_2d()
        assert len(regions) == 1
        _outer, holes = regions[0]
        assert len(holes) == 4, 'the plate has four bolt holes'

    def test_no_hatching_crosses_a_bolt_hole(self):
        """The property a reader relies on: a hole is not material.

        Each hole's centre is taken from the loop the section produced
        rather than written down, so the test follows the example if its
        hole positions ever move.
        """
        from kenforma.drawing.view._hatching import generate_hatch_segments

        view = self._plate_section()
        (outer, holes), = view.cut_face_regions_2d()
        # Guard, not decoration: the hole centres below come from the
        # same accessor this is testing, so without it a pipeline that
        # returned no holes at all would make the loop iterate zero
        # times and the test pass having checked nothing. Measured —
        # it did, on the first mutation run.
        assert len(holes) == 4, 'no holes to check; the test would be vacuous'
        segments = generate_hatch_segments(
            outer, holes=holes,
            angle_deg=view.hatch_angle_deg,
            spacing_mm=view.hatch_spacing_mm / view.effective_scale)
        assert segments, 'the plate should be hatched'

        for index, hole in enumerate(holes):
            cx = sum(x for x, _ in hole) / len(hole)
            cy = sum(y for _, y in hole) / len(hole)
            radius = min(math.dist((cx, cy), p) for p in hole)
            for (a, b) in segments:
                ax, ay = a
                dx, dy = b[0] - ax, b[1] - ay
                t = max(0.0, min(1.0, ((cx - ax) * dx + (cy - ay) * dy)
                                 / (dx * dx + dy * dy)))
                nearest = (ax + t * dx, ay + t * dy)
                assert math.dist(nearest, (cx, cy)) > radius * 0.5, (
                    f'hatching crosses bolt hole {index} at {nearest}')

    def test_the_outer_boundary_accessor_still_returns_boundaries(self):
        """``cut_face_polylines_2d`` keeps its old contract — one
        polyline per face, the outer wire — so a caller that only wants
        to know where the cut face is does not have to unpack a
        region."""
        view = self._plate_section()
        outlines = view.cut_face_polylines_2d()
        regions = view.cut_face_regions_2d()
        assert len(outlines) == len(regions)
        assert outlines[0] == regions[0][0]


class TestCounterboreFloorEdgeB2a:
    """Face-on leftover drop removed the r=5 floor edge at 0° and 0.08°.

    Main draws it at all three looks. Default-on must too.
    """

    @pytest.mark.parametrize('tilt_deg', (0.0, 0.08, 1.0))
    def test_the_r5_floor_edge_stays(self, tilt_deg):
        _part, view = _counterbore_section(tilt_deg)
        hits = _r5_floor_hits(view)
        assert hits, (
            f'r=5 floor/thru-hole edge missing at tilt {tilt_deg}° '
            f'(B2a leftover-drop mutant)'
        )
