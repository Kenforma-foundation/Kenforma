"""
tests/test_drawing_annotation_datum_symbol.py
=============================================
Phase D5.4 — ``DatumFeatureSymbol`` and ``DatumTarget``.

Pure Python; the OCC half is in
``test_drawing_annotation_datum_symbol_occ.py``.

The rule these exist to protect
-------------------------------
A feature control frame *references* a datum letter. These two
*assert* one — they are how a sheet says "this face is datum A". That
asymmetry is why this module checks itself against the part harder than
``gdt.py`` does, and why two of the classes below are about
disagreement rather than about drawing:

  * A symbol for a letter the part never declared is a drawing claiming
    a datum the model has never heard of.
  * A symbol on a *different face* than the part declares is worse. The
    drawing and the model then disagree about where datum A is, both
    look authoritative, and every tolerance measured from A is measured
    from the wrong place while reading as correct. Y14.5's reference
    frame only means anything if there is exactly one answer to "which
    face is A" — which is the entire reason datums are declared on the
    part rather than on the sheet (design doc D5-3).

Both checks stand down when no part in the drawing can answer, so a
drawing built against a part with no datum table keeps working.

Geometry
--------
``TestSymbolGeometry`` is fussy about the triangle on purpose. Y14.5
puts its **base on the feature** with the apex pointing away; a
triangle drawn the other way up reads as "something near this surface"
rather than "this surface is the datum", and it is the kind of thing
that looks fine in a thumbnail and wrong at a vendor.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import pytest

from kenforma.drawing import (
    Drawing,
    HiddenLineData,
    OrthographicView,
    Sheet,
)
from kenforma.drawing.annotation.datum_symbol import (
    DATUM_BOX_SIZE_MM,
    DATUM_DEFAULT_OFFSET_MM,
    DATUM_TARGET_DIAMETER_MM,
    DATUM_TRIANGLE_HEIGHT_MM,
    DATUM_TRIANGLE_SIDE_MM,
    MOVABLE_DATUM_TARGET_GAP_MM,
    DatumFeatureSymbol,
    DatumTarget,
    compute_datum_symbol_geometry,
    compute_datum_target_geometry,
)
from kenforma.drawing.backend import get_backend
from kenforma.drawing.backend._backend_base import AnchorUnresolved


# ── Fixtures ──────────────────────────────────────────────────────────────────

class _MockPart:
    """A part that cannot answer "which letters are declared"."""
    name = 'mock'


class _DatumPart:
    """A part that can. ``datums`` mirrors D5.1's ``Part.datums``."""

    name = 'datum-mock'

    def __init__(self, mapping):
        self.datums = {
            letter: _StubDatum(letter, face_id)
            for letter, face_id in mapping.items()
        }


@dataclass(frozen=True)
class _StubDatum:
    letter: str
    face_id: str


@dataclass(frozen=True)
class _MockFace:
    identifier: str


@dataclass
class _MockAnchorAnnotation:
    pos: tuple = None


def _view(face_polylines, pos=(100.0, 100.0), part=None):
    v = OrthographicView(part=part or _MockPart(), projection='top', pos=pos)
    data = HiddenLineData()
    for face, polylines in face_polylines.items():
        data.face_to_polylines[face] = list(polylines)
        data.visible_sharp.extend(polylines)
    if not data.visible_sharp:
        data.visible_sharp.append([(0.0, 0.0), (20.0, 20.0)])
    data.recompute_bbox()
    v._hidden_line_data = data
    return v


def _face_view(part=None):
    """A view whose single face's projection is centred on the view pos."""
    face = _MockFace('Boss1.bottom')
    view = _view({face: [[(0, 0), (10, 0), (10, 4), (0, 4), (0, 0)]]},
                 part=part)
    return face, view



#: The mock face above projects to a 10 x 4 rectangle centred on the view
#: position, so its outline on the sheet is these four lines. Used by the
#: attachment tests, which since STATUS §4 item 21 assert that a leader
#: lands *on* the feature rather than in the middle of it.
def _on_the_projected_outline(point, view, tol=1e-6):
    x, y = point
    left, right = view.pos[0] - 5.0, view.pos[0] + 5.0
    bottom, top = view.pos[1] - 2.0, view.pos[1] + 2.0
    on_vertical = (abs(x - left) < tol or abs(x - right) < tol) and \
        bottom - tol <= y <= top + tol
    on_horizontal = (abs(y - bottom) < tol or abs(y - top) < tol) and \
        left - tol <= x <= right + tol
    return on_vertical or on_horizontal


def _drawing(*views) -> Drawing:
    d = Drawing(sheet=Sheet.B())
    d.views.extend(views)
    return d


def _blocks(svg: str, css_class: str) -> list:
    """The inner lines of each group with this class, so the title
    block's own rects and lines are not counted."""
    blocks, current = [], None
    for line in svg.splitlines():
        if f'<g class="{css_class}"' in line:
            current = []
            continue
        if current is None:
            continue
        if line == '    </g>':
            blocks.append('\n'.join(current))
            current = None
            continue
        current.append(line)
    return blocks


def _render(annotations, tmp_path: Path, views=(), **backend_attrs) -> str:
    tmp_path.mkdir(parents=True, exist_ok=True)
    d = Drawing(sheet=Sheet.B())
    d.views.extend(views)
    d.annotations.extend(annotations)
    backend = get_backend('svg')
    for key, value in backend_attrs.items():
        setattr(backend, key, value)
    out = tmp_path / 'symbols.svg'
    backend.render(d, out, strict=True)
    return out.read_text(encoding='utf-8')


# ── DatumFeatureSymbol construction ───────────────────────────────────────────

class TestSymbolConstruction:

    def test_holds_a_letter(self):
        assert DatumFeatureSymbol(datum='A').datum == 'A'

    def test_the_letter_is_normalised_by_the_shared_rule(self):
        # Declaring, referencing and drawing a datum all go through one
        # rule, so a letter legal in one place is legal in all three.
        assert DatumFeatureSymbol(datum=' b ').datum == 'B'

    @pytest.mark.parametrize('letter', ['I', 'O', 'Q'])
    def test_reserved_letters_are_refused(self, letter):
        with pytest.raises(ValueError, match='reserved'):
            DatumFeatureSymbol(datum=letter)

    def test_carries_no_tolerance(self):
        # Part of the Annotation contract — Drawing.export audits every
        # annotation before dispatching.
        assert DatumFeatureSymbol(datum='A').uses_default_tolerance() is False

    def test_text_form(self):
        assert DatumFeatureSymbol(datum='A').as_text() == '[A]'
        assert str(DatumFeatureSymbol(datum='A')) == '[A]'


# ── DatumTarget construction ──────────────────────────────────────────────────

class TestTargetConstruction:

    def test_label_is_letter_then_index(self):
        assert DatumTarget(datum='A', index=2).label == 'A2'

    def test_index_is_one_based(self):
        # A1 is the first target, not A0 — how the standard numbers them
        # and how a fixture drawing reads.
        with pytest.raises(ValueError, match='one-based'):
            DatumTarget(datum='A', index=0)

    def test_index_must_be_an_integer(self):
        with pytest.raises(ValueError, match='integer'):
            DatumTarget(datum='A', index=1.5)

    def test_no_area_means_a_target_point(self):
        t = DatumTarget(datum='A', index=1)
        assert t.is_point is True
        assert t.area_text() == ''

    def test_an_area_is_a_diameter(self):
        t = DatumTarget(datum='A', index=1, area=6.0)
        assert t.is_point is False
        assert t.area_text() == '⌀6.000'
        assert t.area_text(ascii_only=True) == 'D6.000'

    def test_zero_area_is_refused_rather_than_meaning_a_point(self):
        # A point target is expressed by omitting the area, the way
        # Y14.5 expresses RFS by omitting a modifier. Zero would be a
        # second spelling of the same thing.
        with pytest.raises(ValueError, match='Omit it'):
            DatumTarget(datum='A', index=1, area=0.0)

    def test_negative_area_is_refused(self):
        with pytest.raises(ValueError, match='positive'):
            DatumTarget(datum='A', index=1, area=-3.0)

    def test_text_forms(self):
        assert DatumTarget(datum='A', index=1).as_text() == '(A1)'
        assert DatumTarget(datum='A', index=1, area=6.0).as_text() == \
            '(A1 ⌀6.000)'
        assert DatumTarget(datum='A', index=1, area=6.0).as_text(
            ascii_only=True) == '(A1 D6.000)'

    def test_the_ascii_form_is_pure_ascii(self):
        DatumTarget(datum='A', index=3,
                    area=6.0).as_text(ascii_only=True).encode('ascii')

    def test_movable_defaults_off_and_is_not_a_text_form(self):
        # Wave 225 leftover: the triangle is furniture. as_text
        # stays (A1) so a machine reading the desc is not a
        # second spelling of movable.
        t = DatumTarget(datum='A', index=1, movable=True)
        assert t.movable is True
        assert t.as_text() == '(A1)'
        assert DatumTarget(datum='A', index=1).movable is False


# ── Symbol geometry ───────────────────────────────────────────────────────────

class TestSymbolGeometry:

    def _geom(self, pos=(140.0, 130.0), part=None):
        face, view = _face_view(part=part)
        symbol = DatumFeatureSymbol(datum='A', applies_to=view.face(face),
                                    pos=pos)
        return compute_datum_symbol_geometry(symbol, _drawing(view)), view

    def test_the_box_is_square_and_centred_on_pos(self):
        geom, _ = self._geom()
        assert geom.box_size == DATUM_BOX_SIZE_MM
        assert geom.box_centre == pytest.approx((140.0, 130.0))

    def test_the_triangle_base_sits_on_the_feature(self):
        # The point of the symbol: the base is ON the surface — which
        # since STATUS §4 item 21 means on its *outline*, not at its
        # centre. A leader that stops inside a projected face identifies
        # the outline it stopped inside, and on a plate that outline
        # belongs to the top face and the bottom face alike.
        geom, view = self._geom()

        assert _on_the_projected_outline(geom.attach_point, view), (
            f'{geom.attach_point} is not on the face outline')

    def test_the_base_is_on_the_side_the_symbol_is_on(self):
        """Up-and-right of the face, so the leader lands on the top edge
        and never crosses the face to reach the far side."""
        geom, view = self._geom(pos=(140.0, 130.0))

        assert geom.attach_point[1] == pytest.approx(view.pos[1] + 2.0)
        assert view.pos[0] <= geom.attach_point[0] <= view.pos[0] + 5.0

    def test_the_far_side_is_reached_from_the_far_side(self):
        """The mirror of the case above: a symbol below-left lands on
        the bottom edge. Two directions, so the rule cannot be a
        constant that happens to match one of them."""
        geom, view = self._geom(pos=(60.0, 70.0))

        assert geom.attach_point[1] == pytest.approx(view.pos[1] - 2.0)
        assert view.pos[0] - 5.0 <= geom.attach_point[0] <= view.pos[0]

    def test_the_triangle_is_equilateral(self):
        geom, _ = self._geom()
        base_left, base_right, apex = geom.triangle
        base = math.dist(base_left, base_right)
        assert base == pytest.approx(DATUM_TRIANGLE_SIDE_MM)
        assert math.dist(base_left, apex) == pytest.approx(
            DATUM_TRIANGLE_SIDE_MM)
        assert math.dist(base_right, apex) == pytest.approx(
            DATUM_TRIANGLE_SIDE_MM)

    def test_the_apex_points_away_from_the_feature_toward_the_box(self):
        # Drawn the other way up it reads as "something near this
        # surface" rather than "this surface is the datum".
        geom, view = self._geom()
        _, _, apex = geom.triangle
        attach = geom.attach_point
        to_box = (geom.box_centre[0] - attach[0],
                  geom.box_centre[1] - attach[1])
        to_apex = (apex[0] - attach[0], apex[1] - attach[1])
        # Same direction: positive dot product, and the apex is exactly
        # the triangle's height away.
        assert to_box[0] * to_apex[0] + to_box[1] * to_apex[1] > 0
        assert math.dist(attach, apex) == pytest.approx(
            DATUM_TRIANGLE_HEIGHT_MM)

    def test_the_base_is_perpendicular_to_the_leader(self):
        geom, _ = self._geom()
        base_left, base_right, apex = geom.triangle
        attach = geom.attach_point
        base_dir = (base_right[0] - base_left[0], base_right[1] - base_left[1])
        leader_dir = (apex[0] - attach[0], apex[1] - attach[1])
        dot = base_dir[0] * leader_dir[0] + base_dir[1] * leader_dir[1]
        assert dot == pytest.approx(0.0, abs=1e-9)

    def test_the_leader_runs_from_the_box_edge_to_the_apex(self):
        geom, _ = self._geom()
        tail, tip = geom.leader
        assert tip == pytest.approx(geom.triangle[2])
        ox, oy = geom.box_origin
        on_edge = (
            tail[0] in (pytest.approx(ox), pytest.approx(ox + geom.box_size))
            or tail[1] in (pytest.approx(oy),
                           pytest.approx(oy + geom.box_size))
        )
        assert on_edge

    def test_without_a_pos_the_symbol_offsets_from_the_feature(self):
        """From the *attachment*, which is the feature — not from the
        face's centre, which the attachment stopped being at item 21."""
        geom, view = self._geom(pos=None)

        assert geom.box_centre[0] - geom.attach_point[0] == pytest.approx(
            DATUM_DEFAULT_OFFSET_MM[0])
        assert geom.box_centre[1] - geom.attach_point[1] == pytest.approx(
            DATUM_DEFAULT_OFFSET_MM[1])
        assert _on_the_projected_outline(geom.attach_point, view)

    def test_a_box_centred_on_the_feature_is_deterministic(self):
        # Degenerate: no direction to point the triangle. Any answer is
        # arbitrary, so the same answer every time is what matters —
        # otherwise the same drawing exports differently twice.
        geom, _ = self._geom(pos=(100.0, 100.0))
        first = geom.triangle
        geom2, _ = self._geom(pos=(100.0, 100.0))
        assert geom2.triangle == first

    def test_attaching_to_a_dimension_uses_its_pos(self):
        # Y14.5 allows the symbol on the extension line of the
        # dimension controlling the feature of size.
        dim = _MockAnchorAnnotation(pos=(200.0, 150.0))
        symbol = DatumFeatureSymbol(datum='A', applies_to=dim, pos=(220, 170))
        geom = compute_datum_symbol_geometry(symbol, _drawing())
        assert geom.attach_point == pytest.approx((200.0, 150.0))

    def test_a_dimension_with_no_pos_leaves_nothing_to_sit_on(self):
        symbol = DatumFeatureSymbol(datum='A',
                                    applies_to=_MockAnchorAnnotation(pos=None))
        with pytest.raises(AnchorUnresolved, match='nothing to sit on'):
            compute_datum_symbol_geometry(symbol, _drawing())

    def test_no_applies_to_at_all_is_refused(self):
        # Unlike a frame, a datum symbol with only a pos is meaningless:
        # a datum is established by a feature, and a floating triangle
        # establishes nothing.
        with pytest.raises(AnchorUnresolved, match='no applies_to'):
            compute_datum_symbol_geometry(
                DatumFeatureSymbol(datum='A', pos=(100.0, 100.0)), _drawing())


# ── Target geometry ───────────────────────────────────────────────────────────

class TestTargetGeometry:

    def _geom(self, **kwargs):
        face, view = _face_view()
        defaults = dict(datum='A', index=1, applies_to=view.face(face),
                        pos=(160.0, 140.0))
        defaults.update(kwargs)
        target = DatumTarget(**defaults)
        return compute_datum_target_geometry(target, _drawing(view)), view

    def test_circle_is_centred_on_pos(self):
        geom, _ = self._geom()
        assert geom.centre == pytest.approx((160.0, 140.0))
        assert geom.radius == DATUM_TARGET_DIAMETER_MM / 2.0

    def test_the_divider_is_a_horizontal_diameter(self):
        geom, _ = self._geom()
        left, right = geom.divider
        assert left[1] == pytest.approx(right[1])
        assert left[1] == pytest.approx(geom.centre[1])
        assert right[0] - left[0] == pytest.approx(DATUM_TARGET_DIAMETER_MM)

    def test_the_leader_points_at_the_target_on_the_feature(self):
        geom, view = self._geom()
        _, tip = geom.leader

        assert tip == pytest.approx(geom.target)
        assert _on_the_projected_outline(geom.target, view), (
            f'{geom.target} is not on the face outline')

    def test_a_point_target_is_marked_and_has_no_area_text(self):
        geom, _ = self._geom()
        assert geom.is_point is True
        assert geom.area_text == ''

    def test_an_area_target_states_its_area_and_is_not_marked(self):
        geom, _ = self._geom(area=6.0)
        assert geom.is_point is False
        assert geom.area_text == '⌀6.000'

    def test_the_ascii_area_form_is_used_when_asked(self):
        face, view = _face_view()
        target = DatumTarget(datum='A', index=1, area=6.0,
                             applies_to=view.face(face), pos=(160.0, 140.0))
        geom = compute_datum_target_geometry(target, _drawing(view),
                                             ascii_only=True)
        assert geom.area_text == 'D6.000'

    def test_the_label_carries_the_index(self):
        geom, _ = self._geom(index=3)
        assert geom.label == 'A3'

    def test_a_fixed_target_has_no_movable_triangle(self):
        geom, _ = self._geom()
        assert geom.movable_triangle is None
        assert 'movable' not in geom.css_class.split()

    def test_a_movable_triangle_sits_on_the_leader_outside_the_circle(self):
        geom, _ = self._geom(movable=True)
        assert geom.movable_triangle is not None
        base_left, base_right, apex = geom.movable_triangle
        base = ((base_left[0] + base_right[0]) / 2.0,
                (base_left[1] + base_right[1]) / 2.0)
        radius = DATUM_TARGET_DIAMETER_MM / 2.0
        assert math.dist(base, geom.centre) == pytest.approx(
            radius + MOVABLE_DATUM_TARGET_GAP_MM)
        # Apex points at the feature (the leader tip).
        assert math.dist(apex, geom.target) < math.dist(base, geom.target)
        side_a = math.dist(base_left, base_right)
        side_b = math.dist(apex, base_left)
        side_c = math.dist(apex, base_right)
        assert side_a == pytest.approx(DATUM_TRIANGLE_SIDE_MM)
        assert side_b == pytest.approx(DATUM_TRIANGLE_SIDE_MM)
        assert side_c == pytest.approx(DATUM_TRIANGLE_SIDE_MM)
        assert 'movable' in geom.css_class.split()


# ── The drawing may not disagree with the model ───────────────────────────────

class TestSymbolAgreesWithThePart:

    def _view_with(self, mapping, face_id='Boss1.bottom'):
        face = _MockFace(face_id)
        view = _view({face: [[(0, 0), (10, 0), (10, 4), (0, 4), (0, 0)]]},
                     part=_DatumPart(mapping))
        return face, view

    def test_a_declared_letter_on_the_declared_face_passes(self):
        face, view = self._view_with({'A': 'Boss1.bottom'})
        symbol = DatumFeatureSymbol(datum='A', applies_to=view.face(face),
                                    pos=(150.0, 150.0))
        compute_datum_symbol_geometry(symbol, _drawing(view))

    def test_an_undeclared_letter_is_refused(self):
        face, view = self._view_with({'A': 'Boss1.bottom'})
        symbol = DatumFeatureSymbol(datum='B', applies_to=view.face(face),
                                    pos=(150.0, 150.0))
        with pytest.raises(AnchorUnresolved) as exc:
            compute_datum_symbol_geometry(symbol, _drawing(view))
        message = str(exc.value)
        assert 'datum B' in message
        assert 'never heard of' in message
        # Says what IS declared, so a typo reads as a typo.
        assert 'Declared: A' in message

    def test_the_wrong_face_is_refused(self):
        # The check this class exists for. Both statements look
        # authoritative; every tolerance measured from A would be
        # measured from the wrong place while reading as correct.
        face = _MockFace('Boss1.top')
        view = _view({face: [[(0, 0), (10, 0), (10, 4), (0, 4), (0, 0)]]},
                     part=_DatumPart({'A': 'Boss1.bottom'}))
        symbol = DatumFeatureSymbol(datum='A', applies_to=view.face(face),
                                    pos=(150.0, 150.0))
        with pytest.raises(AnchorUnresolved) as exc:
            compute_datum_symbol_geometry(symbol, _drawing(view))
        message = str(exc.value)
        assert 'Boss1.top' in message
        assert 'Boss1.bottom' in message
        assert 'disagree' in message

    def test_both_checks_stand_down_when_no_part_can_answer(self):
        # A drawing built against a part with no datum table keeps the
        # pre-D5.1 behaviour rather than getting a wall of errors.
        face, view = _face_view()
        symbol = DatumFeatureSymbol(datum='Z', applies_to=view.face(face),
                                    pos=(150.0, 150.0))
        compute_datum_symbol_geometry(symbol, _drawing(view))

    def test_the_face_check_does_not_apply_to_a_dimension_anchor(self):
        # Attached to an extension line there is no face to compare, so
        # only the letter check can speak.
        view = _view({}, part=_DatumPart({'A': 'Boss1.bottom'}))
        symbol = DatumFeatureSymbol(
            datum='A', applies_to=_MockAnchorAnnotation(pos=(200.0, 150.0)),
            pos=(220.0, 170.0))
        compute_datum_symbol_geometry(symbol, _drawing(view))

    def test_a_target_is_checked_the_same_way(self):
        face, view = self._view_with({'A': 'Boss1.bottom'})
        target = DatumTarget(datum='C', index=1, applies_to=view.face(face),
                             pos=(150.0, 150.0))
        with pytest.raises(AnchorUnresolved, match='datum C'):
            compute_datum_target_geometry(target, _drawing(view))


# ── SVG rendering ─────────────────────────────────────────────────────────────

class TestSymbolSVG:

    def _symbol_svg(self, tmp_path, **kwargs):
        face, view = _face_view()
        defaults = dict(datum='A', applies_to=view.face(face),
                        pos=(150.0, 140.0))
        defaults.update(kwargs)
        return _render([DatumFeatureSymbol(**defaults)], tmp_path,
                       views=[view])

    def test_draws_a_box_a_triangle_and_a_leader(self, tmp_path):
        svg = self._symbol_svg(tmp_path)
        block, = _blocks(svg, 'datum-feature-symbol')
        assert '<rect' in block
        assert '<polygon points=' in block           # triangle + arrowhead
        assert '<line ' in block

    def test_the_triangle_is_filled(self, tmp_path):
        # Y14.5 draws it filled. An outline reads as a different symbol.
        svg = self._symbol_svg(tmp_path)
        block, = _blocks(svg, 'datum-feature-symbol')
        assert 'fill="black" stroke="none"' in block

    def test_the_letter_is_drawn(self, tmp_path):
        svg = self._symbol_svg(tmp_path)
        assert '>A</text>' in svg

    def test_the_desc_carries_the_text_form(self, tmp_path):
        # A machine reading the file gets the symbol without parsing
        # paths, the same channel the frames use.
        svg = self._symbol_svg(tmp_path)
        assert '<desc>[A]</desc>' in svg

    def test_text_is_locally_unflipped(self, tmp_path):
        svg = self._symbol_svg(tmp_path)
        assert 'scale(1,-1)" stroke="none" fill="black">' in svg

    def test_rendering_is_deterministic(self, tmp_path):
        first = self._symbol_svg(tmp_path / 'a')
        second = self._symbol_svg(tmp_path / 'b')
        assert first == second


class TestTargetSVG:

    def _target_svg(self, tmp_path, **kwargs):
        face, view = _face_view()
        defaults = dict(datum='A', index=1, applies_to=view.face(face),
                        pos=(160.0, 140.0))
        defaults.update(kwargs)
        return _render([DatumTarget(**defaults)], tmp_path, views=[view])

    def test_draws_a_divided_circle(self, tmp_path):
        svg = self._target_svg(tmp_path)
        block, = _blocks(svg, 'datum-target')
        assert '<circle' in block
        assert '<line ' in block

    def test_a_point_target_is_marked_with_an_x(self, tmp_path):
        # Divider + leader + two X arms = four lines.
        svg = self._target_svg(tmp_path)
        block, = _blocks(svg, 'datum-target')
        assert block.count('<line ') == 4

    def test_an_area_target_is_not_marked(self, tmp_path):
        # Its extent is stated in the upper half instead, so there is
        # nothing to mark. Divider + leader only.
        svg = self._target_svg(tmp_path, area=6.0)
        block, = _blocks(svg, 'datum-target')
        assert block.count('<line ') == 2

    def test_the_label_is_drawn(self, tmp_path):
        svg = self._target_svg(tmp_path, index=2)
        assert '>A2</text>' in svg

    def test_the_area_is_drawn_above_the_label(self, tmp_path):
        svg = self._target_svg(tmp_path, area=6.0)
        assert '>⌀6.000</text>' in svg
        assert '>A1</text>' in svg

    def test_a_point_target_leaves_the_upper_half_empty(self, tmp_path):
        # Y14.5 expresses a point target by that emptiness, the way it
        # expresses RFS by omitting a modifier.
        svg = self._target_svg(tmp_path)
        block, = _blocks(svg, 'datum-target')
        assert block.count('<text ') == 1

    def test_the_desc_carries_the_text_form(self, tmp_path):
        assert '<desc>(A1 ⌀6.000)</desc>' in self._target_svg(tmp_path,
                                                              area=6.0)
        assert '<desc>(A1)</desc>' in self._target_svg(tmp_path)

    def test_an_ascii_backend_gets_the_ascii_area(self, tmp_path):
        face, view = _face_view()
        svg = _render([DatumTarget(datum='A', index=1, area=6.0,
                                   applies_to=view.face(face),
                                   pos=(160.0, 140.0))],
                      tmp_path, views=[view], ascii_glyphs=True)
        assert '>D6.000</text>' in svg
        assert '>⌀6.000</text>' not in svg

    def test_a_movable_target_draws_the_filled_triangle(self, tmp_path):
        import re

        svg = self._target_svg(tmp_path, movable=True)
        assert re.search(r'class="datum-target[^"]*\bmovable\b', svg)
        # Leader arrowheads use fill="#000000"; the leftover triangle
        # is fill="black" so a sheet that drops it is not a view.
        assert 'fill="black" stroke="none"' in svg
        # as_text stays (A1) — the triangle is furniture.
        assert '<desc>(A1)</desc>' in svg

    def test_a_fixed_target_svg_has_no_movable_class(self, tmp_path):
        import re

        svg = self._target_svg(tmp_path)
        assert re.search(r'class="datum-target[^"]*\bmovable\b', svg) is None
        assert 'fill="black" stroke="none"' not in svg


class TestSheetDatumTargetConsumeSVG:
    """Wave 224 leftover: authored DeclaredDatumTarget letters on the sheet.

    Overlay divided circle stays #1023. Wave 225 leftover consumes
    ``movable`` on that same sheet. Overlay movable stays #1034.
    """

    def _part_with_target(self, *, area=None, movable=False):
        from kenforma.color import ColorRegistry
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').datum_target(
            1, area=area, movable=movable)
        return part

    def test_of_marks_the_declared_class_and_letters_the_area(self, tmp_path):
        import re
        from kenforma.drawing.document import PartRef

        part = self._part_with_target(area=6.0)
        face = _MockFace('Boss1.top')
        view = _view({face: [[(0, 0), (10, 0), (10, 4), (0, 4), (0, 0)]]},
                     part=part)
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        drawing.views.append(view)
        drawing.annotate(DatumTarget.of(
            part.named_face('Boss1.top'),
            applies_to=view.face(face),
            pos=(160.0, 140.0),
        ))
        svg = drawing.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(r'class="datum-target[^"]*\bdeclared\b', svg)
        assert '>A1</text>' in svg
        assert '>⌀6.000</text>' in svg
        assert '<desc>(A1 ⌀6.000)</desc>' in svg

    def test_a_plain_target_svg_has_no_declared_class(self, tmp_path):
        import re

        svg = TestTargetSVG()._target_svg(tmp_path, area=6.0)
        assert re.search(r'class="datum-target[^"]*\bdeclared\b', svg) is None
        assert '>A1</text>' in svg
        assert '>⌀6.000</text>' in svg

    def test_of_a_movable_target_marks_the_movable_class(self, tmp_path):
        import re
        from kenforma.drawing.document import PartRef

        part = self._part_with_target(area=6.0, movable=True)
        face = _MockFace('Boss1.top')
        view = _view({face: [[(0, 0), (10, 0), (10, 4), (0, 4), (0, 0)]]},
                     part=part)
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        drawing.views.append(view)
        drawing.annotate(DatumTarget.of(
            part.named_face('Boss1.top'),
            applies_to=view.face(face),
            pos=(160.0, 140.0),
        ))
        svg = drawing.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(r'class="datum-target[^"]*\bdeclared\b', svg)
        assert re.search(r'class="datum-target[^"]*\bmovable\b', svg)
        assert '<polygon ' in svg
        assert '>A1</text>' in svg
        assert '>⌀6.000</text>' in svg
        assert '<desc>(A1 ⌀6.000)</desc>' in svg


# ── Skip semantics ────────────────────────────────────────────────────────────

def test_an_unanchored_symbol_is_a_recorded_skip(tmp_path):
    # The PR #29 contract on the new annotation types: it costs itself,
    # says so, and leaves a marker in the file.
    d = Drawing(sheet=Sheet.B())
    d.annotations.append(DatumFeatureSymbol(datum='A'))
    backend = get_backend('svg')
    out = tmp_path / 'x.svg'
    backend.render(d, out)

    assert out.is_file()
    assert len(backend.skipped) == 1
    assert backend.skipped[0].annotation_type == 'DatumFeatureSymbol'
    assert '<!-- skipped DatumFeatureSymbol' in out.read_text(encoding='utf-8')


def test_strict_mode_raises_on_the_same_symbol(tmp_path):
    d = Drawing(sheet=Sheet.B())
    d.annotations.append(DatumTarget(datum='A', index=1))
    backend = get_backend('svg')
    with pytest.raises(AnchorUnresolved):
        backend.render(d, tmp_path / 'x.svg', strict=True)
    assert len(backend.skipped) == 1


def test_pdf_draws_both_symbols(tmp_path):
    # Until D5.5 this asserted both were recorded skips on the PDF
    # backend. D5.5 is that commit, so they draw. A datum letter is an
    # ASCII letter either way, so unlike a frame these lose nothing to
    # the font.
    pytest.importorskip('reportlab')
    face, view = _face_view()
    d = Drawing(sheet=Sheet.B())
    d.views.append(view)
    d.annotations.append(DatumFeatureSymbol(datum='A',
                                            applies_to=view.face(face),
                                            pos=(150.0, 140.0)))
    d.annotations.append(DatumTarget(datum='A', index=1, area=6.0,
                                     applies_to=view.face(face),
                                     pos=(180.0, 140.0)))
    backend = get_backend('pdf')
    out = tmp_path / 'x.pdf'
    backend.render(d, out, strict=True)

    assert backend.skipped == []
    assert out.stat().st_size > 0


def test_an_unresolvable_symbol_is_still_a_pdf_skip(tmp_path):
    # The half that must not change: PDF gaining a renderer does not
    # mean it swallows an anchor it cannot resolve.
    pytest.importorskip('reportlab')
    d = Drawing(sheet=Sheet.B())
    d.annotations.append(DatumFeatureSymbol(datum='A'))
    backend = get_backend('pdf')
    backend.render(d, tmp_path / 'x.pdf')
    assert len(backend.skipped) == 1
    assert backend.skipped[0].annotation_type == 'DatumFeatureSymbol'
