"""
tests/test_drawing_view_auxiliary.py
====================================
Plain-tier tests for the auxiliary view.

The inclined face is the gusset weldment's hypotenuse (run 2.5 in,
rise 3.0 in). The front view shows that face edge-on, as the triangle.
The top view does not. Placement, the camera frame, and the refusals
do not need OCC. The projection itself is in
``test_drawing_view_auxiliary_occ.py``.
"""

from __future__ import annotations

import math
import re
from datetime import date
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.drawing import Drawing, OrthographicView, Sheet
from kenforma.drawing.layout.auto import (
    _bbox_overlap,
    _title_block_keep_out,
)
from kenforma.drawing.view.auxiliary import (
    AUXILIARY_LABEL_FONT_MM,
    AuxiliaryView,
    auxiliary_caption,
)
from kenforma.drawing.view.detail import DETAIL_LABEL_FONT_MM
from kenforma.drawing.view.section import SECTION_LABEL_FONT_MM
from kenforma.drawing.view.orthographic import PROJECTION_DIRECTIONS
from kenforma.drawing.view._hidden_line import VIEW_UP, screen_right
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, execute_kenforma_source, mm


REPO = Path(__file__).parent.parent
INCH_MM = 25.4

#: gusset_weldment.kenforma — the hypotenuse of the gusset triangle.
GUSSET_RUN_IN = 2.5
GUSSET_RISE_IN = 3.0
TRUE_LENGTH_MM = math.hypot(GUSSET_RUN_IN, GUSSET_RISE_IN) * INCH_MM

#: Clear ink gap along the placement direction, perpendicular to the
#: face line, from the parent's extreme outline on the side where the
#: view is placed to VIEW A's outline, in sheet mm. Inside the 25–40 mm
#: band the projected sheet asserts. On third-angle the extreme is the
#: face line.
DISTANCE_MM = 36.0


def _gusset():
    source = (REPO / 'examples' / 'gusset_weldment.kenforma').read_text(encoding='utf-8')
    part = execute_kenforma_source(source)['part']
    assert part is not None
    return part


def _inclined_face(part):
    """The one planar face that is not parallel to a principal view.

    Read from the feature tree, not from ``side_N`` order — that index
    is geometry order and the test must not guess it.
    """
    from kenforma.drawing.binding.expected import expected_attrs

    found = []
    for face in part.named_faces():
        attrs = expected_attrs(face, part)
        if attrs.get('kind') != 'plane' or not attrs.get('normal'):
            continue
        normal = tuple(float(c) for c in attrs['normal'])
        length = math.sqrt(sum(c * c for c in normal))
        normal = tuple(c / length for c in normal)
        aligned = False
        for name in ('front', 'back', 'top', 'bottom', 'right', 'left'):
            direction = PROJECTION_DIRECTIONS[name]
            if abs(sum(a * b for a, b in zip(normal, direction))) > 1.0 - 1e-6:
                aligned = True
                break
        if not aligned:
            found.append((face.identifier, normal))
    assert len(found) == 1, found
    return found[0]


def _block():
    units = UnitSystem('mm', 'degree')
    part = Part(name='pad', units=units, material=Material.steel(),
                registry=ColorRegistry())

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (40 * mm, 0 * mm),
            (40 * mm, 30 * mm),
            (0 * mm, 30 * mm),
        ], name='outline')
        return sk

    part.extrude(profile, depth=20 * mm, name='Pad')
    return part


def _boss():
    units = UnitSystem('mm', 'degree')
    part = Part(name='boss', units=units, material=Material.steel(),
                registry=ColorRegistry())

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.circle(sk.point(0 * mm, 0 * mm), 10 * mm, name='od')
        return sk

    part.extrude(profile, depth=20 * mm, name='Boss')
    return part


def _drawing_with_parent(part, pos=(520.0, 360.0), projection='front',
                         *, angle='third_angle'):
    drawing = Drawing(sheet=Sheet.E(projection=angle))
    parent = drawing.view(OrthographicView(
        part, projection=projection, pos=pos))
    return drawing, parent


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _unit(vector):
    length = math.sqrt(_dot(vector, vector))
    return tuple(c / length for c in vector)


def _fold_direction(parent, normal):
    """The fold line in the parent's sheet frame, computed here.

    Intersection of the face plane with the parent's view plane, then
    the parent's screen axes. Not read off the view, so a placement
    that runs along the fold instead of across it fails this.
    """
    look = tuple(float(c) for c in parent.effective_look_dir)
    fold = _cross(look, normal)
    right = screen_right(look)
    up = VIEW_UP[look]
    fx = _dot(fold, right)
    fy = _dot(fold, up)
    length = math.hypot(fx, fy)
    assert length > 1e-9
    return (fx / length, fy / length)


def _outward_sheet(parent, normal):
    """The outward normal in the parent's sheet frame, computed here."""
    look = tuple(float(c) for c in parent.effective_look_dir)
    right = screen_right(look)
    up = VIEW_UP[look]
    sx = _dot(normal, right)
    sy = _dot(normal, up)
    length = math.hypot(sx, sy)
    assert length > 1e-9
    return (sx / length, sy / length)


def _part_sheet_aabb(view):
    """Sheet box of the part's bounding box in a principal camera.

    The view is centred on ``pos``. Projecting the eight corners gives
    the same box the hidden-line bbox does, without asking for HLR.
    """
    lo, hi = view.part.bbox_si()
    look = tuple(float(c) for c in view.effective_look_dir)
    right = screen_right(look)
    up = VIEW_UP[look]
    xs, ys = [], []
    for x in (lo[0], hi[0]):
        for y in (lo[1], hi[1]):
            for z in (lo[2], hi[2]):
                corner = (x * 1000.0, y * 1000.0, z * 1000.0)
                xs.append(_dot(corner, right))
                ys.append(_dot(corner, up))
    scale = view.effective_scale
    px, py = view.pos
    half_w = scale * (max(xs) - min(xs)) / 2.0
    half_h = scale * (max(ys) - min(ys)) / 2.0
    return (px - half_w, py - half_h, px + half_w, py + half_h)


def _face_sheet_aabb(view):
    """Sheet box of the inclined face, a rectangle on the fold.

    The long edge is the hypotenuse and the short edge is the plate
    thickness. The box follows that rotation. The centreline gap is
    measured on the outlines after projection, along the projection
    direction, not between these boxes.
    """
    fold = view.fold_direction
    perp = (-fold[1], fold[0])
    half_long = TRUE_LENGTH_MM / 2.0
    half_thick = 0.375 * INCH_MM / 2.0
    cx, cy = view.pos
    xs, ys = [], []
    for along in (-1.0, 1.0):
        for across in (-1.0, 1.0):
            xs.append(cx + along * half_long * fold[0]
                      + across * half_thick * perp[0])
            ys.append(cy + along * half_long * fold[1]
                      + across * half_thick * perp[1])
    return (min(xs), min(ys), max(xs), max(ys))


def _view_rect(view):
    if isinstance(view, AuxiliaryView) and view.partial:
        return _face_sheet_aabb(view)
    return _part_sheet_aabb(view)


def _collision_hits(drawing):
    """Title-block overlaps and view-view overlaps on this sheet."""
    sheet = drawing.sheet
    keep_out = _title_block_keep_out(sheet)
    rects = [_view_rect(view) for view in drawing.views]
    hits = []
    for index, rect in enumerate(rects):
        if _bbox_overlap(rect, keep_out):
            hits.append(('title-block', index))
    for i in range(len(rects)):
        for j in range(i + 1, len(rects)):
            if _bbox_overlap(rects[i], rects[j]):
                hits.append(('views', i, j))
    return hits


class TestTheSheetCall:
    def test_the_name_is_auxiliary_view(self):
        drawing, _parent = _drawing_with_parent(_block())
        assert callable(drawing.auxiliary_view)

    def test_a_continuation_sheet_has_it_too(self):
        drawing, _parent = _drawing_with_parent(_block())
        assert callable(drawing.add_sheet().auxiliary_view)

    def test_it_places_view_a_of_the_gusset_from_the_front(self):
        """The tutorial sheet's parent is the triangle view."""
        part = _gusset()
        name, _normal = _inclined_face(part)
        drawing, parent = _drawing_with_parent(part)
        drawing.view(OrthographicView(
            part, projection='top', pos=(520.0, 700.0)))
        aux = drawing.auxiliary_view(
            parent, face=name, distance=DISTANCE_MM, label='A',
            partial=True)
        assert isinstance(aux, AuxiliaryView)
        assert aux in drawing.views
        assert parent.projection == 'front'
        assert aux.caption() == 'VIEW A'
        assert 'ROTATED' not in aux.caption()
        assert auxiliary_caption('A') == 'VIEW A'
        assert auxiliary_caption('A', 'first_angle') == 'A'
        assert aux.parent_view is parent
        assert aux.face_name == name
        assert aux.partial is True
        assert aux.fold_line is False
        assert drawing.annotations
        assert drawing.annotations[-1].labels() == ('A', 'VIEW A')

    def test_the_letter_matches_the_section_and_detail_title(self):
        """4.0 mm, the section and detail constant, not 5 mm."""
        assert AUXILIARY_LABEL_FONT_MM is SECTION_LABEL_FONT_MM
        assert AUXILIARY_LABEL_FONT_MM == DETAIL_LABEL_FONT_MM
        assert AUXILIARY_LABEL_FONT_MM == 4.0

    def test_an_edge_name_selects_the_same_face(self):
        part = _gusset()
        name, _normal = _inclined_face(part)
        drawing, parent = _drawing_with_parent(part, pos=(520.0, 360.0))
        by_face = drawing.auxiliary_view(
            parent, face=name, distance=120.0, label='A', partial=True)
        other = Drawing(sheet=Sheet.E())
        other_parent = other.view(OrthographicView(
            part, projection='front', pos=(520.0, 360.0)))
        by_edge = other.auxiliary_view(
            other_parent, edge=f'{name}.edge_0', distance=120.0, label='A',
            partial=True)
        assert by_edge.face_name == by_face.face_name == name
        assert by_edge.look_dir == pytest.approx(by_face.look_dir, abs=1e-12)
        assert by_edge.pos == pytest.approx(by_face.pos, abs=1e-9)


class TestPlacement:
    def test_third_angle_sits_on_the_outward_side(self):
        """On the outward side of the fold, before projection.

        The centreline gap is pinned in the OCC test, not by this
        centre step. On third-angle the extreme outline is the face
        line.
        """
        part = _gusset()
        name, normal = _inclined_face(part)
        drawing, parent = _drawing_with_parent(
            part, pos=(520.0, 360.0), angle='third_angle')
        aux = drawing.auxiliary_view(
            parent, face=name, distance=DISTANCE_MM, label='A',
            partial=True)
        fold = _fold_direction(parent, normal)
        outward = _outward_sheet(parent, normal)
        delta = (aux.pos[0] - parent.pos[0], aux.pos[1] - parent.pos[1])
        assert _dot(delta, outward) > 0.0
        assert _dot(delta, fold) == pytest.approx(0.0, abs=1e-9)
        assert aux.placement_direction == pytest.approx(outward, abs=1e-9)

    def test_first_angle_sits_on_the_opposite_side(self):
        """Opposite the outward normal. The far-outline gap is the OCC pin."""
        part = _gusset()
        name, normal = _inclined_face(part)
        drawing, parent = _drawing_with_parent(
            part, pos=(280.0, 620.0), angle='first_angle')
        aux = drawing.auxiliary_view(
            parent, face=name, distance=DISTANCE_MM, label='A',
            partial=True)
        fold = _fold_direction(parent, normal)
        outward = _outward_sheet(parent, normal)
        delta = (aux.pos[0] - parent.pos[0], aux.pos[1] - parent.pos[1])
        assert _dot(delta, outward) < 0.0
        assert _dot(delta, fold) == pytest.approx(0.0, abs=1e-9)
        assert aux.caption() == 'A'
        assert drawing.annotations[-1].labels() == ('A', 'A')


class TestTheFoldIsNotTurned:
    def test_the_auxiliary_frame_keeps_the_fold_direction(self):
        """The fold maps to the same sheet direction in both views.

        With the front view as parent the fold is the hypotenuse, so
        the hypotenuse stays parallel to the fold and the thickness,
        which was the depth, comes out perpendicular to it. That is the
        hinge. A 90° turn would be a rotation, and the caption would
        have to say so. It does not.
        """
        part = _gusset()
        name, normal = _inclined_face(part)
        drawing, parent = _drawing_with_parent(part)
        aux = drawing.auxiliary_view(
            parent, face=name, distance=DISTANCE_MM, label='A',
            partial=True)
        fold = _fold_direction(parent, normal)
        assert aux.fold_direction == pytest.approx(fold, abs=1e-9)
        look = aux.look_dir
        right = aux.screen_right
        # Projector Y is (-look) × X. The fold's components in that
        # frame are the parent's fold direction, not a turned one.
        up = _cross((-look[0], -look[1], -look[2]), right)
        fold_3d = _unit(_cross(parent.effective_look_dir, normal))
        components = (_dot(fold_3d, right), _dot(fold_3d, up))
        assert components == pytest.approx(fold, abs=1e-9)
        # Depth of the parent is the thickness. It is perpendicular
        # to the fold in the auxiliary frame.
        depth = parent.effective_look_dir
        depth_2d = (_dot(depth, right), _dot(depth, up))
        assert _dot(depth_2d, fold) == pytest.approx(0.0, abs=1e-9)
        assert math.hypot(*depth_2d) == pytest.approx(1.0, abs=1e-9)
        assert 'ROTATED' not in aux.caption()


class TestRefusals:
    def test_a_non_positive_distance_is_refused(self):
        """``distance <= 0`` raises one sentence. Zero and negative both."""
        drawing, parent = _drawing_with_parent(_block())
        for value in (0, 0.0, -1, -36.0):
            with pytest.raises(ValueError) as caught:
                drawing.auxiliary_view(
                    parent, face='Pad.top', distance=value, label='A')
            message = str(caught.value)
            assert message == (
                f'distance must be a positive length in sheet mm, '
                f'got {value}.')
            # One sentence. A decimal point in the value is not a second one.
            assert message.endswith('.')
            assert '. ' not in message

    def test_a_missing_face_name(self):
        drawing, parent = _drawing_with_parent(_block())
        with pytest.raises(ValueError) as caught:
            drawing.auxiliary_view(
                parent, face='not-a-face', distance=40, label='A')
        assert str(caught.value) == "No face named 'not-a-face'."

    def test_a_non_planar_face(self):
        drawing, parent = _drawing_with_parent(_boss())
        with pytest.raises(ValueError) as caught:
            drawing.auxiliary_view(
                parent, face='Boss.lateral', distance=40, label='A')
        assert str(caught.value) == (
            "Auxiliary view needs a planar face; 'Boss.lateral' is not planar.")

    def test_a_face_parallel_to_a_principal_view(self):
        drawing, parent = _drawing_with_parent(_block())
        with pytest.raises(ValueError) as caught:
            drawing.auxiliary_view(
                parent, face='Pad.top', distance=40, label='A')
        assert str(caught.value) == (
            "Face 'Pad.top' is parallel to the top view; "
            "use the standard projected view.")

    def test_a_parent_that_is_not_edge_on_names_the_front_view(self):
        """The top view is on the sheet, and so is the triangle view."""
        part = _gusset()
        name, _normal = _inclined_face(part)
        drawing, top = _drawing_with_parent(
            part, pos=(520.0, 700.0), projection='top')
        drawing.view(OrthographicView(
            part, projection='front', pos=(520.0, 360.0)))
        with pytest.raises(ValueError) as caught:
            drawing.auxiliary_view(
                top, face=name, distance=DISTANCE_MM, label='A')
        assert str(caught.value) == (
            f"Face {name!r} is not edge-on in this view; "
            f"use the front view as the parent.")

    def test_a_parent_that_is_not_edge_on_when_no_view_is(self):
        """The sheet's only view is the top view. The sentence says so."""
        part = _gusset()
        name, _normal = _inclined_face(part)
        drawing, top = _drawing_with_parent(
            part, pos=(520.0, 700.0), projection='top')
        with pytest.raises(ValueError) as caught:
            drawing.auxiliary_view(
                top, face=name, distance=DISTANCE_MM, label='A')
        assert str(caught.value) == (
            f"Face {name!r} is not edge-on in this view; "
            f"no view on the sheet shows it edge-on.")


class TestSegmentDistance:
    def test_a_mid_segment_crossing_is_zero(self):
        """Endpoint distance stays positive when the segments cross midway."""
        from kenforma.drawing.view.auxiliary import (
            _point_segment_distance,
            _segment_distance,
        )

        horizontal = ((0.0, 0.0), (10.0, 0.0))
        vertical = ((5.0, -4.0), (5.0, 4.0))
        assert _segment_distance(*horizontal, *vertical) == 0.0
        ends = min(
            _point_segment_distance(horizontal[0], *vertical),
            _point_segment_distance(horizontal[1], *vertical),
            _point_segment_distance(vertical[0], *horizontal),
            _point_segment_distance(vertical[1], *horizontal),
        )
        assert ends > 1.0
        parallel = _segment_distance(
            (0.0, 0.0), (10.0, 0.0), (0.0, 2.0), (10.0, 2.0))
        assert parallel == pytest.approx(2.0)


class TestASlideThatCannotClear:
    def test_ink_that_cannot_clear_warns(self):
        """A slide of about 48 mm that still misses 3 mm warns.

        The parent segment runs 200 mm along the placement direction
        and the view segment crosses it. Doubling stops near 48 mm,
        still on that segment, so the clearance stays 0. The warning
        names the view letter and that clearance. The view is not moved.
        """
        from kenforma.drawing.view.auxiliary import _slide_until_clear

        parent = [((0.0, 0.0), (200.0, 0.0), 0.0)]
        view = [((0.0, -1.0), (0.0, 1.0), 0.0)]
        with pytest.warns(
                UserWarning,
                match=(
                    "auxiliary view 'A' slid 48.000 mm and reached "
                    "0.000 mm of clearance, short of 3.000 mm")) as caught:
            shift = _slide_until_clear(
                parent, view, (1.0, 0.0), 3.0, 'A')
        assert shift == 0.0
        assert len(caught) == 1
        assert Path(caught[0].filename).resolve() == Path(__file__).resolve()


class TestSheetCollision:
    def test_the_principal_views_clear_the_title_block(self):
        """Front and top on a blank sheet do not meet the title block.

        The auxiliary view's centreline gap, along the projection
        direction from the parent's extreme outline, is measured in
        the OCC test. Axis-aligned boxes of the unprojected seed are
        not that gap.
        """
        part = _gusset()
        name, _normal = _inclined_face(part)
        blank = Drawing(sheet=Sheet.E())
        baseline = _collision_hits(blank)
        drawing, parent = _drawing_with_parent(part, pos=(520.0, 360.0))
        drawing.view(OrthographicView(
            part, projection='top', pos=(520.0, 700.0)))
        before = _collision_hits(drawing)
        aux = drawing.auxiliary_view(
            parent, face=name, distance=DISTANCE_MM, label='A',
            partial=True)
        assert baseline == []
        assert before == []
        assert aux.distance == DISTANCE_MM

    def test_first_angle_records_the_gap_on_that_sheet(self):
        part = _gusset()
        name, _normal = _inclined_face(part)
        drawing, parent = _drawing_with_parent(
            part, pos=(280.0, 620.0), angle='first_angle')
        before = _collision_hits(drawing)
        aux = drawing.auxiliary_view(
            parent, face=name, distance=DISTANCE_MM, label='A',
            partial=True)
        assert before == []
        assert aux.distance == DISTANCE_MM
        assert aux.sheet_projection == 'first_angle'


class TestLetters:
    def test_an_omitted_label_takes_the_next_unused_letter(self):
        """Two views are A then B. A taken B leaves A for the next one."""
        part = _gusset()
        name, _normal = _inclined_face(part)
        drawing, parent = _drawing_with_parent(part)
        first = drawing.auxiliary_view(
            parent, face=name, distance=DISTANCE_MM, partial=True)
        second = drawing.auxiliary_view(
            parent, face=name, distance=DISTANCE_MM, partial=True)
        assert first.resolved_letter() == 'A'
        assert first.caption() == 'VIEW A'
        assert second.resolved_letter() == 'B'
        assert second.caption() == 'VIEW B'
        other = Drawing(sheet=Sheet.E())
        other_parent = other.view(OrthographicView(
            part, projection='front', pos=(520.0, 360.0)))
        other.auxiliary_view(
            other_parent, face=name, distance=DISTANCE_MM, label='B',
            partial=True)
        nxt = other.auxiliary_view(
            other_parent, face=name, distance=DISTANCE_MM, partial=True)
        assert nxt.resolved_letter() == 'A'
        assert nxt.caption() == 'VIEW A'

    def test_a_duplicate_letter_is_refused(self):
        part = _gusset()
        name, _normal = _inclined_face(part)
        drawing, parent = _drawing_with_parent(part)
        drawing.auxiliary_view(
            parent, face=name, distance=DISTANCE_MM, label='A',
            partial=True)
        with pytest.raises(
                ValueError,
                match="Auxiliary view letter 'A' is already used on this sheet."):
            drawing.auxiliary_view(
                parent, face=name, distance=DISTANCE_MM, label='a',
                partial=True)


class TestNonPrincipalParent:
    def test_an_auxiliary_parent_is_refused(self):
        """A second auxiliary is out of scope. The sentence names the parent."""
        part = _gusset()
        name, _normal = _inclined_face(part)
        drawing, parent = _drawing_with_parent(part)
        primary = drawing.auxiliary_view(
            parent, face=name, distance=DISTANCE_MM, partial=True)
        with pytest.raises(ValueError) as caught:
            drawing.auxiliary_view(
                primary, face=name, distance=DISTANCE_MM, partial=True)
        assert str(caught.value) == (
            f"The view at ({primary.pos[0]:.0f}, {primary.pos[1]:.0f}) "
            f"is not a principal orthographic view."
        )

    def test_an_oblique_look_is_refused(self):
        """``look_dir`` off the six cameras is not a principal parent."""
        part = _gusset()
        name, normal = _inclined_face(part)
        look = _unit(_cross(normal, (1.0, 1.0, 0.0)))
        drawing = Drawing(sheet=Sheet.E())
        parent = drawing.view(OrthographicView(
            part, projection='front', look_dir=look, pos=(400.0, 400.0)))
        with pytest.raises(ValueError) as caught:
            drawing.auxiliary_view(
                parent, face=name, distance=120.0, partial=True)
        assert str(caught.value) == (
            "The view at (400, 400) is not a principal orthographic view."
        )


_R12_MAIN_FIXTURE = REPO / 'tests' / 'fixtures' / 'r12_empty_e_sheet_main.dxf'
_EZDXF_STAMP = re.compile(
    r'\d+\.\d+(?:\.\d+)? @ \d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}'
    r'(?:\.\d+)?(?:\+00:00|Z)?'
)


def _normalize_r12(raw: bytes) -> bytes:
    """Drop the two clocks ezdxf writes, and nothing else.

    ``CREATED_BY_EZDXF`` / ``WRITTEN_BY_EZDXF`` carry the library
    version and an ISO timestamp. ``$TDCREATE`` and ``$TDUPDATE`` are
    julian dates. An empty sheet's remaining bytes are the export.
    """
    text = _EZDXF_STAMP.sub(
        '0 @ 1970-01-01T00:00:00+00:00', raw.decode('latin-1'))
    lines = text.splitlines(keepends=True)
    out = []
    expect_value = False
    saw_code = False
    for line in lines:
        token = line.strip()
        if token in ('$TDCREATE', '$TDUPDATE'):
            expect_value = True
            saw_code = False
            out.append(line)
            continue
        if expect_value and not saw_code and token == '40':
            saw_code = True
            out.append(line)
            continue
        if expect_value and saw_code:
            ending = line[len(line.rstrip('\r\n')):]
            out.append('0' + ending)
            expect_value = False
            saw_code = False
            continue
        out.append(line)
    return ''.join(out).encode('latin-1')


class TestR12Export:
    def test_an_empty_sheet_matches_main_byte_for_byte(self, tmp_path):
        """An R12 export with no fold line is this branch's empty E sheet.

        The fixture is an empty E sheet with ezdxf's two clocks blanked.
        After merging #2606 the bytes include that branch's sheet-format
        ink; they are not origin/main's pre-#2606 file. A header stamp,
        or an LTYPE added on every file, still changes bytes this
        comparison sees.
        The title block writes the drawing date, so the comparison
        pins that day. Left unset, the cell is today's date and the
        bytes move at midnight.
        """
        drawing = Drawing(sheet=Sheet.E())
        drawing.metadata.date = date(2026, 9, 26)
        out = tmp_path / 'plain.dxf'
        drawing.export(str(out), backend='dxf')
        assert _normalize_r12(out.read_bytes()) == _R12_MAIN_FIXTURE.read_bytes()


class TestFoldStandard:
    def test_the_dash_comes_from_the_sheet_standard_and_is_off(self):
        """ASME thin phantom, ISO 128-20 type 05.1 with a 0.5d dot.

        The line defaults off. At d = 0.18 the ISO string is
        ``24d 3d 0.5d 3d 0.5d 3d``.
        """
        from kenforma.drawing.backend._styles import (
            DASH_PHANTOM_ASME,
            FOLD_LINE_WIDTH_MM,
            fold_dasharray,
            fmt,
        )

        assert fold_dasharray('third_angle') == DASH_PHANTOM_ASME
        # acad.lin PHANTOM is in inches. LTSCALE 25.4 writes it in mm.
        # $LTSCALE stays 1 because the hidden-line pattern is already mm.
        raw_acad_lin = (1.25, 0.25, 0.25, 0.25, 0.25, 0.25)
        scaled = ' '.join(fmt(value * 25.4) for value in raw_acad_lin)
        assert DASH_PHANTOM_ASME == scaled == (
            '31.75 6.35 6.35 6.35 6.35 6.35')
        d = FOLD_LINE_WIDTH_MM
        # ISO 128-20: the dot is 0.5d, not d.
        iso = ' '.join(
            fmt(value) for value in (
                24.0 * d, 3.0 * d, 0.5 * d, 3.0 * d, 0.5 * d, 3.0 * d))
        assert fold_dasharray('first_angle') == iso == (
            '4.32 0.54 0.09 0.54 0.09 0.54')
        part = _gusset()
        name, _normal = _inclined_face(part)
        drawing, parent = _drawing_with_parent(part)
        aux = drawing.auxiliary_view(
            parent, face=name, distance=DISTANCE_MM, partial=True)
        assert aux.fold_line is False


def _assert_fresh_import_installs_auxiliary_view(script):
    """Run ``script`` in a new interpreter so this file's imports cannot hide a miss."""
    import subprocess
    import sys

    ran = subprocess.run(
        [sys.executable, '-c', script],
        check=False, capture_output=True, text=True,
    )
    assert ran.returncode == 0, ran.stderr


def test_importing_drawing_installs_auxiliary_view():
    """A fresh interpreter that imports only ``kenforma.drawing`` gets the sheet API.

    The rest of this file imports ``kenforma.drawing.view.auxiliary``
    itself, which installs the methods and hides a miss on the public
    import. Orthographic stays off this path.
    """
    _assert_fresh_import_installs_auxiliary_view(
        'import kenforma.drawing\n'
        'assert hasattr(kenforma.drawing.Drawing, "auxiliary_view"), '
        '"Drawing.auxiliary_view"\n'
        'assert hasattr(kenforma.drawing.DrawingSheet, "auxiliary_view"), '
        '"DrawingSheet.auxiliary_view"\n'
    )


def test_importing_drawing_document_installs_auxiliary_view():
    """``from kenforma.drawing.document import Drawing`` also installs the sheet API."""
    _assert_fresh_import_installs_auxiliary_view(
        'from kenforma.drawing.document import Drawing\n'
        'from kenforma.drawing.document import DrawingSheet\n'
        'assert hasattr(Drawing, "auxiliary_view"), "Drawing.auxiliary_view"\n'
        'assert hasattr(DrawingSheet, "auxiliary_view"), '
        '"DrawingSheet.auxiliary_view"\n'
    )


class TestExistingSheets:
    def test_no_shipped_sheet_grew_an_auxiliary_view(self):
        """Existing sheets stay byte-identical: none of them call this,
        and the backends were not given a new branch to draw one."""
        for path in sorted((REPO / 'drawings').glob('*.kendraw')):
            text = path.read_text(encoding='utf-8')
            assert 'auxiliary_view' not in text, path.name
            assert 'AuxiliaryView' not in text, path.name
        backend = REPO / 'kenforma' / 'drawing' / 'backend'
        for path in sorted(backend.glob('*.py')):
            text = path.read_text(encoding='utf-8')
            assert 'AuxiliaryView' not in text, path.name
            assert 'auxiliary_view' not in text, path.name
