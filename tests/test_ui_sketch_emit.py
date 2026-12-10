"""Writing a drawn stroke into the .kenforma source — sketch_emit.

The viewport is an editor for the file, so the test of a gesture is
what the file says afterwards. Pure Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.geometry.face_frame import FaceFrame
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_draw import SketchStroke
from kenforma.ui.sketch_emit import (
    SourceEdit, apply_arc, apply_center_rectangle, apply_circle,
    apply_ellipse, apply_line, apply_polygon, apply_rectangle,
    apply_regular_polygon, apply_slot,
    apply_spline, apply_stroke,
)
from kenforma.ui.sketch_on_plane import (
    place_on_identifier, place_on_offset, place_on_standard,
)


PART = '''\
from kenforma.units import inch
from kenforma.part import Part

THICK = 0.25 * inch

part = Part(name='plate')
Boss1 = part.extrude(profile, depth=THICK, name='Boss1')
'''

EMPTY = '''\
from kenforma.part import Part

part = Part(name='bare')
'''


def _xy():
    return place_on_standard('xy')


def _edit(source=PART, placed=None, stroke=None):
    placed = placed if placed is not None else _xy()
    if stroke is None:
        stroke = SketchStroke('line', (0.01, 0.0), (0.03, 0.02))
    got = apply_stroke(source, placed, stroke)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


# ── A line and a circle land in the buffer ────────────────────────────────────

class TestALineAndACircle:

    def test_a_line_lands_in_part_sketch_xy(self):
        got = _edit()
        assert '@part.sketch(part.XY_plane)' in got.text
        assert 'sk.line(' in got.text
        assert 'sk.point(' in got.text
        assert 'return sk' in got.text
        assert 'def sketch(sk):' in got.text

    def test_a_circle_lands_in_the_same_block(self):
        first = _edit()
        second = _edit(
            first.text, stroke=SketchStroke(
                'circle', (0.02, 0.02), (0.03, 0.02), 0.01))
        assert second.text.count('@part.sketch(part.XY_plane)') == 1
        assert 'sk.line(' in second.text
        assert 'sk.circle(' in second.text
        # Both inside the one function.
        start = second.text.index('@part.sketch(part.XY_plane)')
        end = second.text.index('return sk', start)
        block = second.text[start:end]
        assert 'sk.line(' in block and 'sk.circle(' in block

    def test_an_arc_and_a_rectangle_land_next_to_a_line_and_a_circle(self):
        import math

        first = _edit()
        second = _edit(
            first.text, stroke=SketchStroke(
                'circle', (0.02, 0.02), (0.03, 0.02), 0.01))
        third = apply_arc(second.text, _xy(), (0.0, 0.0), 0.01,
                          0.0, math.pi / 2)
        assert isinstance(third, SourceEdit)
        fourth = apply_rectangle(third.text, _xy(), (0.04, 0.0), (0.06, 0.02))
        assert isinstance(fourth, SourceEdit)
        assert fourth.text.count('@part.sketch(part.XY_plane)') == 1
        start = fourth.text.index('@part.sketch(part.XY_plane)')
        end = fourth.text.index('return sk', start)
        block = fourth.text[start:end]
        assert 'sk.line(' in block
        assert 'sk.circle(' in block
        assert 'sk.arc(' in block
        assert block.count('sk.line(') == 5
        assert 'degree' in fourth.text
        assert 'Drew a rectangle' in fourth.summary

    def test_points_are_named_a_then_b_then_c(self):
        first = _edit()
        assert "name='A'" in first.text
        assert "name='B'" in first.text
        second = apply_circle(first.text, _xy(), (0.0, 0.0), 0.005)
        assert isinstance(second, SourceEdit)
        assert "name='C'" in second.text

    def test_the_file_unit_is_kept(self):
        got = _edit()
        assert '* inch' in got.text
        assert '* mm' not in got.text

    def test_mm_is_imported_when_the_file_has_no_length_unit(self):
        got = _edit(EMPTY)
        assert 'from kenforma.units import mm' in got.text
        assert '* mm' in got.text


# ── Offset and the other planes ───────────────────────────────────────────────

class TestThePickedPlane:

    def test_xz_writes_xz_plane(self):
        got = _edit(placed=place_on_standard('xz'))
        assert '@part.sketch(part.XZ_plane)' in got.text

    def test_an_offset_writes_offset_plane(self):
        placed = place_on_offset('xy', 0.00635)
        got = _edit(placed=placed)
        assert 'offset_plane' in got.text
        assert 'part.XY_plane' in got.text
        assert 'offset=' in got.text
        assert 'plane_from_face' not in got.text

    def test_xy_does_not_write_plane_from_face(self):
        got = _edit()
        assert '@part.sketch(part.XY_plane)' in got.text
        assert 'plane_from_face' not in got.text


# ── Named planar faces write plane_from_face ──────────────────────────────────

def _face(monkeypatch, identifier='Boss.top'):
    from kenforma.geometry import face_frame as ff

    top = FaceFrame('plane', (0.0, 0.0, 0.00635), normal=(0.0, 0.0, 1.0))
    monkeypatch.setattr(ff, 'named_face_frame', lambda part, ident: top)
    return place_on_identifier(identifier, object())


class TestANamedFaceWrites:

    def test_a_line_writes_plane_from_face_and_the_handle(self, monkeypatch):
        placed = _face(monkeypatch, 'Boss.top')
        got = apply_line(PART, placed, (0.0, 0.0), (0.01, 0.0))
        assert isinstance(got, SourceEdit), got
        assert "@part.sketch(part.plane_from_face('Boss.top'))" in got.text
        assert 'sk.line(' in got.text
        assert 'sk.point(' in got.text
        assert 'return sk' in got.text
        assert '@part.sketch(part.XY_plane)' not in got.text
        assert 'Drew a line on Boss.top' in got.summary

    def test_a_circle_appends_to_the_same_face_block(self, monkeypatch):
        placed = _face(monkeypatch, 'Boss.top')
        first = apply_line(PART, placed, (0.0, 0.0), (0.01, 0.0))
        assert isinstance(first, SourceEdit)
        second = apply_circle(first.text, placed, (0.02, 0.02), 0.01)
        assert isinstance(second, SourceEdit)
        assert second.text.count("part.plane_from_face('Boss.top')") == 1
        start = second.text.index("part.plane_from_face('Boss.top')")
        end = second.text.index('return sk', start)
        block = second.text[start:end]
        assert 'sk.line(' in block
        assert 'sk.circle(' in block

    def test_an_arc_and_a_rectangle_land_on_the_face(self, monkeypatch):
        import math

        placed = _face(monkeypatch, 'Boss.top')
        first = apply_line(PART, placed, (0.0, 0.0), (0.01, 0.0))
        third = apply_arc(first.text, placed, (0.0, 0.0), 0.01,
                          0.0, math.pi / 2)
        assert isinstance(third, SourceEdit)
        fourth = apply_rectangle(third.text, placed, (0.04, 0.0), (0.06, 0.02))
        assert isinstance(fourth, SourceEdit)
        assert fourth.text.count("part.plane_from_face('Boss.top')") == 1
        start = fourth.text.index("part.plane_from_face('Boss.top')")
        end = fourth.text.index('return sk', start)
        block = fourth.text[start:end]
        assert 'sk.line(' in block
        assert 'sk.arc(' in block
        assert block.count('sk.line(') == 5
        assert 'degree' in fourth.text

    def test_the_handle_is_not_a_guessed_id(self, monkeypatch):
        placed = _face(monkeypatch, 'Boss.top')
        got = apply_line(PART, placed, (0.0, 0.0), (0.01, 0.0))
        assert isinstance(got, SourceEdit)
        assert 'Face_' not in got.text
        assert 'OCC' not in got.text
        assert "plane_from_face('Boss.top')" in got.text


class TestACylinderDoesNotWrite:

    def test_a_cylinder_is_not_a_sketch_plane(self, monkeypatch):
        from kenforma.geometry import face_frame as ff

        wall = FaceFrame('cylinder', (0.0, 0.0, 0.0),
                         axis=(0.0, 0.0, 1.0), radius=0.005)
        monkeypatch.setattr(ff, 'named_face_frame', lambda part, ident: wall)
        placed = place_on_identifier('Cyl.lateral', object())
        assert isinstance(placed, Refusal)
        got = apply_line(PART, placed, (0.0, 0.0), (0.01, 0.0))
        assert isinstance(got, Refusal)
        assert 'sk.line' not in getattr(got, 'text', '')
        assert 'plane_from_face' not in getattr(got, 'text', '')
        assert 'cylinder' in str(got).lower() or 'axis' in str(got).lower() \
            or 'plane' in str(got).lower()


# ── Refusals ──────────────────────────────────────────────────────────────────

class TestRefusals:

    def test_source_that_does_not_parse_is_refused(self):
        got = apply_line('def (:\n', _xy(), (0.0, 0.0), (0.01, 0.0))
        assert isinstance(got, Refusal)
        assert 'parse' in got.fix.lower() or 'parse' in got.message.lower()

    def test_no_part_is_refused(self):
        got = apply_line('x = 1\n', _xy(), (0.0, 0.0), (0.01, 0.0))
        assert isinstance(got, Refusal)
        assert 'Part' in got.message

    def test_a_zero_line_is_refused(self):
        got = apply_line(PART, _xy(), (0.0, 0.0), (0.0, 0.0))
        assert isinstance(got, Refusal)

    def test_a_zero_sweep_arc_is_refused(self):
        got = apply_arc(PART, _xy(), (0.0, 0.0), 0.01, 0.0, 0.0)
        assert isinstance(got, Refusal)

    def test_a_zero_height_rectangle_is_refused(self):
        got = apply_rectangle(PART, _xy(), (0.0, 0.0), (0.01, 0.0))
        assert isinstance(got, Refusal)

    def test_a_two_sided_polygon_is_refused(self):
        got = apply_polygon(PART, _xy(), ((0.0, 0.0), (0.02, 0.0)))
        assert isinstance(got, Refusal)

    def test_a_collinear_polygon_is_refused(self):
        got = apply_polygon(
            PART, _xy(), ((0.0, 0.0), (0.02, 0.0), (0.04, 0.0)))
        assert isinstance(got, Refusal)

    def test_a_zero_width_slot_is_refused(self):
        got = apply_slot(PART, _xy(), (0.0, 0.0), (0.02, 0.0), 0.0)
        assert isinstance(got, Refusal)

    def test_a_zero_length_slot_is_refused(self):
        got = apply_slot(PART, _xy(), (0.0, 0.0), (0.0, 0.0), 0.01)
        assert isinstance(got, Refusal)

    def test_a_one_point_spline_is_refused(self):
        got = apply_spline(PART, _xy(), ((0.0, 0.0),))
        assert isinstance(got, Refusal)

    def test_a_two_point_closed_spline_is_refused(self):
        got = apply_spline(
            PART, _xy(), ((0.0, 0.0), (0.02, 0.0)), closed=True)
        assert isinstance(got, Refusal)

    def test_a_zero_minor_ellipse_is_refused(self):
        got = apply_ellipse(PART, _xy(), (0.0, 0.0), 0.02, 0.0)
        assert isinstance(got, Refusal)


# ── Polygon write shape ───────────────────────────────────────────────────────

TRIANGLE = ((0.0, 0.0), (0.02, 0.0), (0.01, 0.02))
PENTAGON = (
    (0.0, 0.0), (0.02, 0.0), (0.03, 0.015),
    (0.01, 0.03), (-0.01, 0.015),
)


class TestAPolygonWrite:

    def test_a_triangle_is_three_named_points_and_three_lines(self):
        got = apply_polygon(PART, _xy(), TRIANGLE)
        assert isinstance(got, SourceEdit), got
        assert '@part.sketch(part.XY_plane)' in got.text
        assert 'plane_from_face' not in got.text
        start = got.text.index('@part.sketch(part.XY_plane)')
        end = got.text.index('return sk', start)
        block = got.text[start:end]
        assert block.count('sk.point(') == 3
        assert block.count('sk.line(') == 3
        assert "name='A'" in block
        assert "name='B'" in block
        assert "name='C'" in block
        assert 'sk.line(A, B)' in block
        assert 'sk.line(B, C)' in block
        assert 'sk.line(C, A)' in block
        assert 'Drew a polygon on XY' in got.summary

    def test_a_pentagon_is_five_lines_in_walk_order(self):
        got = apply_polygon(EMPTY, _xy(), PENTAGON)
        assert isinstance(got, SourceEdit), got
        start = got.text.index('@part.sketch(part.XY_plane)')
        end = got.text.index('return sk', start)
        block = got.text[start:end]
        assert block.count('sk.point(') == 5
        assert block.count('sk.line(') == 5
        assert 'sk.line(A, B)' in block
        assert 'sk.line(B, C)' in block
        assert 'sk.line(C, D)' in block
        assert 'sk.line(D, E)' in block
        assert 'sk.line(E, A)' in block

    def test_a_polygon_lands_next_to_a_line_and_a_circle(self):
        first = _edit()
        second = _edit(
            first.text, stroke=SketchStroke(
                'circle', (0.02, 0.02), (0.03, 0.02), 0.01))
        third = apply_polygon(second.text, _xy(), TRIANGLE)
        assert isinstance(third, SourceEdit)
        assert third.text.count('@part.sketch(part.XY_plane)') == 1
        start = third.text.index('@part.sketch(part.XY_plane)')
        end = third.text.index('return sk', start)
        block = third.text[start:end]
        assert 'sk.circle(' in block
        assert block.count('sk.line(') == 4  # one drawn line + triangle

    def test_xz_writes_xz_plane(self):
        got = apply_polygon(PART, place_on_standard('xz'), TRIANGLE)
        assert isinstance(got, SourceEdit), got
        assert '@part.sketch(part.XZ_plane)' in got.text
        assert 'plane_from_face' not in got.text

    def test_an_offset_writes_offset_plane(self):
        placed = place_on_offset('xy', 0.00635)
        got = apply_polygon(PART, placed, TRIANGLE)
        assert isinstance(got, SourceEdit), got
        assert 'offset_plane' in got.text
        assert 'part.XY_plane' in got.text
        assert 'offset=' in got.text
        assert 'plane_from_face' not in got.text
        assert got.text.count('sk.line(') == 3

    def test_a_named_face_writes_plane_from_face(self, monkeypatch):
        placed = _face(monkeypatch, 'Boss.top')
        got = apply_polygon(PART, placed, TRIANGLE)
        assert isinstance(got, SourceEdit), got
        assert "@part.sketch(part.plane_from_face('Boss.top'))" in got.text
        assert '@part.sketch(part.XY_plane)' not in got.text
        start = got.text.index("part.plane_from_face('Boss.top')")
        end = got.text.index('return sk', start)
        block = got.text[start:end]
        assert block.count('sk.line(') == 3
        assert 'Drew a polygon on Boss.top' in got.summary

    def test_a_cylinder_does_not_write(self, monkeypatch):
        from kenforma.geometry import face_frame as ff

        wall = FaceFrame('cylinder', (0.0, 0.0, 0.0),
                         axis=(0.0, 0.0, 1.0), radius=0.005)
        monkeypatch.setattr(ff, 'named_face_frame', lambda part, ident: wall)
        placed = place_on_identifier('Cyl.lateral', object())
        assert isinstance(placed, Refusal)
        got = apply_polygon(PART, placed, TRIANGLE)
        assert isinstance(got, Refusal)
        assert 'sk.line' not in getattr(got, 'text', '')
        assert 'plane_from_face' not in getattr(got, 'text', '')


# ── Slot write shape ──────────────────────────────────────────────────────────

class TestASlotWrite:

    def test_a_slot_is_two_centres_two_lines_and_two_arcs(self):
        got = apply_slot(PART, _xy(), (0.0, 0.0), (0.02, 0.0), 0.005)
        assert isinstance(got, SourceEdit), got
        assert '@part.sketch(part.XY_plane)' in got.text
        assert 'plane_from_face' not in got.text
        start = got.text.index('@part.sketch(part.XY_plane)')
        end = got.text.index('return sk', start)
        block = got.text[start:end]
        assert block.count('sk.point(') == 6
        assert block.count('sk.line(') == 2
        assert block.count('sk.arc(') == 2
        assert "name='A'" in block
        assert "name='B'" in block
        assert 'sk.line(F, E)' in block
        assert 'sk.line(D, C)' in block
        assert 'sk.arc(B,' in block
        assert 'sk.arc(A,' in block
        assert '180.0 * degree' in block
        assert 'degree' in got.text
        assert 'Drew a slot on XY' in got.summary

    def test_a_slot_lands_next_to_a_line_and_a_circle(self):
        first = _edit()
        second = _edit(
            first.text, stroke=SketchStroke(
                'circle', (0.02, 0.02), (0.03, 0.02), 0.01))
        third = apply_slot(second.text, _xy(), (0.0, 0.0), (0.02, 0.0), 0.005)
        assert isinstance(third, SourceEdit)
        assert third.text.count('@part.sketch(part.XY_plane)') == 1
        start = third.text.index('@part.sketch(part.XY_plane)')
        end = third.text.index('return sk', start)
        block = third.text[start:end]
        assert 'sk.circle(' in block
        assert 'sk.arc(' in block
        assert block.count('sk.line(') == 3  # drawn line + two slot sides

    def test_xz_writes_xz_plane(self):
        got = apply_slot(PART, place_on_standard('xz'),
                         (0.0, 0.0), (0.02, 0.0), 0.005)
        assert isinstance(got, SourceEdit), got
        assert '@part.sketch(part.XZ_plane)' in got.text
        assert 'plane_from_face' not in got.text

    def test_an_offset_writes_offset_plane(self):
        placed = place_on_offset('xy', 0.00635)
        got = apply_slot(PART, placed, (0.0, 0.0), (0.02, 0.0), 0.005)
        assert isinstance(got, SourceEdit), got
        assert 'offset_plane' in got.text
        assert 'part.XY_plane' in got.text
        assert 'offset=' in got.text
        assert 'plane_from_face' not in got.text
        assert got.text.count('sk.arc(') == 2

    def test_a_named_face_writes_plane_from_face(self, monkeypatch):
        placed = _face(monkeypatch, 'Boss.top')
        got = apply_slot(PART, placed, (0.0, 0.0), (0.02, 0.0), 0.005)
        assert isinstance(got, SourceEdit), got
        assert "@part.sketch(part.plane_from_face('Boss.top'))" in got.text
        assert '@part.sketch(part.XY_plane)' not in got.text
        start = got.text.index("part.plane_from_face('Boss.top')")
        end = got.text.index('return sk', start)
        block = got.text[start:end]
        assert block.count('sk.line(') == 2
        assert block.count('sk.arc(') == 2
        assert 'Drew a slot on Boss.top' in got.summary

    def test_a_cylinder_does_not_write(self, monkeypatch):
        from kenforma.geometry import face_frame as ff

        wall = FaceFrame('cylinder', (0.0, 0.0, 0.0),
                         axis=(0.0, 0.0, 1.0), radius=0.005)
        monkeypatch.setattr(ff, 'named_face_frame', lambda part, ident: wall)
        placed = place_on_identifier('Cyl.lateral', object())
        assert isinstance(placed, Refusal)
        got = apply_slot(PART, placed, (0.0, 0.0), (0.02, 0.0), 0.005)
        assert isinstance(got, Refusal)
        assert 'sk.line' not in getattr(got, 'text', '')
        assert 'sk.arc' not in getattr(got, 'text', '')
        assert 'plane_from_face' not in getattr(got, 'text', '')


# ── Spline write shape ────────────────────────────────────────────────────────

SPLINE = ((0.0, 0.0), (0.02, 0.01), (0.04, 0.0))


class TestASplineWrite:

    def test_an_open_spline_is_one_curve_points_call(self):
        got = apply_spline(PART, _xy(), SPLINE)
        assert isinstance(got, SourceEdit), got
        assert '@part.sketch(part.XY_plane)' in got.text
        assert 'plane_from_face' not in got.text
        start = got.text.index('@part.sketch(part.XY_plane)')
        end = got.text.index('return sk', start)
        block = got.text[start:end]
        assert 'sk.curve_points([' in block
        assert 'closed=True' not in block
        assert block.count('sk.curve_points(') == 1
        assert 'sk.line(' not in block
        assert '* inch' in block
        assert 'Drew a spline on XY' in got.summary

    def test_a_closed_spline_writes_closed_true(self):
        got = apply_spline(PART, _xy(), TRIANGLE, closed=True)
        assert isinstance(got, SourceEdit), got
        start = got.text.index('@part.sketch(part.XY_plane)')
        end = got.text.index('return sk', start)
        block = got.text[start:end]
        assert 'sk.curve_points([' in block
        assert 'closed=True' in block

    def test_a_spline_lands_next_to_a_line_and_a_circle(self):
        first = _edit()
        second = _edit(
            first.text, stroke=SketchStroke(
                'circle', (0.02, 0.02), (0.03, 0.02), 0.01))
        third = apply_spline(second.text, _xy(), SPLINE)
        assert isinstance(third, SourceEdit)
        assert third.text.count('@part.sketch(part.XY_plane)') == 1
        start = third.text.index('@part.sketch(part.XY_plane)')
        end = third.text.index('return sk', start)
        block = third.text[start:end]
        assert 'sk.line(' in block
        assert 'sk.circle(' in block
        assert 'sk.curve_points(' in block

    def test_xz_writes_xz_plane(self):
        got = apply_spline(PART, place_on_standard('xz'), SPLINE)
        assert isinstance(got, SourceEdit), got
        assert '@part.sketch(part.XZ_plane)' in got.text
        assert 'plane_from_face' not in got.text

    def test_an_offset_writes_offset_plane(self):
        placed = place_on_offset('xy', 0.00635)
        got = apply_spline(PART, placed, SPLINE)
        assert isinstance(got, SourceEdit), got
        assert 'offset_plane' in got.text
        assert 'part.XY_plane' in got.text
        assert 'offset=' in got.text
        assert 'plane_from_face' not in got.text
        assert 'sk.curve_points(' in got.text

    def test_a_named_face_writes_plane_from_face(self, monkeypatch):
        placed = _face(monkeypatch, 'Boss.top')
        got = apply_spline(PART, placed, SPLINE)
        assert isinstance(got, SourceEdit), got
        assert "@part.sketch(part.plane_from_face('Boss.top'))" in got.text
        assert '@part.sketch(part.XY_plane)' not in got.text
        start = got.text.index("part.plane_from_face('Boss.top')")
        end = got.text.index('return sk', start)
        block = got.text[start:end]
        assert 'sk.curve_points(' in block
        assert 'Drew a spline on Boss.top' in got.summary

    def test_a_cylinder_does_not_write(self, monkeypatch):
        from kenforma.geometry import face_frame as ff

        wall = FaceFrame('cylinder', (0.0, 0.0, 0.0),
                         axis=(0.0, 0.0, 1.0), radius=0.005)
        monkeypatch.setattr(ff, 'named_face_frame', lambda part, ident: wall)
        placed = place_on_identifier('Cyl.lateral', object())
        assert isinstance(placed, Refusal)
        got = apply_spline(PART, placed, SPLINE)
        assert isinstance(got, Refusal)
        assert 'sk.curve_points' not in getattr(got, 'text', '')
        assert 'plane_from_face' not in getattr(got, 'text', '')


# ── Ellipse write shape ───────────────────────────────────────────────────────

class TestAnEllipseWrite:

    def test_an_ellipse_is_one_named_point_and_sk_ellipse(self):
        got = apply_ellipse(PART, _xy(), (0.0, 0.0), 0.02, 0.01)
        assert isinstance(got, SourceEdit), got
        assert '@part.sketch(part.XY_plane)' in got.text
        assert 'plane_from_face' not in got.text
        start = got.text.index('@part.sketch(part.XY_plane)')
        end = got.text.index('return sk', start)
        block = got.text[start:end]
        assert block.count('sk.point(') == 1
        assert 'sk.ellipse(' in block
        assert "name='A'" in block
        assert 'sk.circle(' not in block
        assert 'degree' in got.text
        assert 'Drew an ellipse on XY' in got.summary

    def test_a_rotated_ellipse_writes_the_angle(self):
        import math

        got = apply_ellipse(
            PART, _xy(), (0.0, 0.0), 0.02, 0.01, math.pi / 2)
        assert isinstance(got, SourceEdit), got
        start = got.text.index('@part.sketch(part.XY_plane)')
        end = got.text.index('return sk', start)
        block = got.text[start:end]
        assert 'sk.ellipse(' in block
        assert '90.0 * degree' in block or '90 * degree' in block

    def test_an_ellipse_lands_next_to_a_line_and_a_circle(self):
        first = _edit()
        second = _edit(
            first.text, stroke=SketchStroke(
                'circle', (0.02, 0.02), (0.03, 0.02), 0.01))
        third = apply_ellipse(second.text, _xy(), (0.0, 0.0), 0.02, 0.01)
        assert isinstance(third, SourceEdit)
        assert third.text.count('@part.sketch(part.XY_plane)') == 1
        start = third.text.index('@part.sketch(part.XY_plane)')
        end = third.text.index('return sk', start)
        block = third.text[start:end]
        assert 'sk.line(' in block
        assert 'sk.circle(' in block
        assert 'sk.ellipse(' in block

    def test_xz_writes_xz_plane(self):
        got = apply_ellipse(PART, place_on_standard('xz'), (0.0, 0.0), 0.02, 0.01)
        assert isinstance(got, SourceEdit), got
        assert '@part.sketch(part.XZ_plane)' in got.text
        assert 'plane_from_face' not in got.text

    def test_yz_writes_yz_plane(self):
        got = apply_ellipse(PART, place_on_standard('yz'), (0.0, 0.0), 0.02, 0.01)
        assert isinstance(got, SourceEdit), got
        assert '@part.sketch(part.YZ_plane)' in got.text
        assert 'plane_from_face' not in got.text

    def test_an_offset_writes_offset_plane(self):
        placed = place_on_offset('xy', 0.00635)
        got = apply_ellipse(PART, placed, (0.0, 0.0), 0.02, 0.01)
        assert isinstance(got, SourceEdit), got
        assert 'offset_plane' in got.text
        assert 'part.XY_plane' in got.text
        assert 'offset=' in got.text
        assert 'plane_from_face' not in got.text
        assert 'sk.ellipse(' in got.text

    def test_a_named_face_writes_plane_from_face(self, monkeypatch):
        placed = _face(monkeypatch, 'Boss.top')
        got = apply_ellipse(PART, placed, (0.0, 0.0), 0.02, 0.01)
        assert isinstance(got, SourceEdit), got
        assert "@part.sketch(part.plane_from_face('Boss.top'))" in got.text
        assert '@part.sketch(part.XY_plane)' not in got.text
        start = got.text.index("part.plane_from_face('Boss.top')")
        end = got.text.index('return sk', start)
        block = got.text[start:end]
        assert 'sk.ellipse(' in block
        assert 'Drew an ellipse on Boss.top' in got.summary

    def test_a_cylinder_does_not_write(self, monkeypatch):
        from kenforma.geometry import face_frame as ff

        wall = FaceFrame('cylinder', (0.0, 0.0, 0.0),
                         axis=(0.0, 0.0, 1.0), radius=0.005)
        monkeypatch.setattr(ff, 'named_face_frame', lambda part, ident: wall)
        placed = place_on_identifier('Cyl.lateral', object())
        assert isinstance(placed, Refusal)
        got = apply_ellipse(PART, placed, (0.0, 0.0), 0.02, 0.01)
        assert isinstance(got, Refusal)
        assert 'sk.ellipse' not in getattr(got, 'text', '')
        assert 'plane_from_face' not in getattr(got, 'text', '')

def _body_lines(text: str) -> tuple:
    start = text.index('def sketch(sk):')
    end = text.index('return sk', start)
    return tuple(
        line for line in text[start:end].splitlines() if line.strip())


MM = '''\
from kenforma.units import mm
from kenforma.part import Part
part = Part(name='plate')
'''


class TestACornerRectangleWrite:

    def test_a_corner_rectangle_writes_hv(self):
        got = apply_rectangle(MM, _xy(), (0.0, 0.0), (0.02, 0.01))
        assert isinstance(got, SourceEdit), got
        start = got.text.index('@part.sketch(part.XY_plane)')
        end = got.text.index('return sk', start)
        block = [line for line in got.text[start:end].splitlines()
                 if line.strip()]
        assert block == [
            '@part.sketch(part.XY_plane)',
            'def sketch(sk):',
            "    A = sk.point(0.0 * mm, 0.0 * mm, name='A')",
            "    B = sk.point(20.0 * mm, 0.0 * mm, name='B')",
            "    C = sk.point(20.0 * mm, 10.0 * mm, name='C')",
            "    D = sk.point(0.0 * mm, 10.0 * mm, name='D')",
            "    L1 = sk.line(A, B)",
            "    L2 = sk.line(B, C)",
            "    L3 = sk.line(C, D)",
            "    L4 = sk.line(D, A)",
            '    sk.constrain(sk.horizontal(L1), sk.horizontal(L3), '
            'sk.vertical(L2), sk.vertical(L4))',
        ]
        assert got.created == ('L1',)
        assert got.summary == 'Drew a rectangle on XY.'

    def test_a_corner_rectangle_solves_without_moving(self):
        import math

        from kenforma.runner import KenformaRunner
        from kenforma.solver import ConstraintSystemStatus
        from kenforma.units import execute_kenforma_source

        got = apply_rectangle(MM, _xy(), (0.0, 0.0), (0.02, 0.01))
        assert isinstance(got, SourceEdit), got
        namespace = execute_kenforma_source(got.text)
        sketch = namespace['sketch']()
        before = {
            name: (pt.x, pt.y)
            for name, pt in sketch._points.items()
            if name != 'origin'
        }
        result = KenformaRunner()._check_sketch(sketch)
        assert result.solved is True
        assert result.residual == 0.0
        assert result.errors == []
        assert result.system_status is not ConstraintSystemStatus.OVERCONSTRAINED
        after = {
            name: (pt.x, pt.y)
            for name, pt in sketch._points.items()
            if name != 'origin'
        }
        assert set(before) == set(after)
        for name, (x0, y0) in before.items():
            x1, y1 = after[name]
            assert math.isclose(x0, x1, abs_tol=1e-9), name
            assert math.isclose(y0, y1, abs_tol=1e-9), name

    def test_a_second_corner_rectangle_mints_fresh_line_names(self):
        first = apply_rectangle(MM, _xy(), (0.0, 0.0), (0.02, 0.01))
        second = apply_rectangle(first.text, _xy(), (0.03, 0.0), (0.05, 0.01))
        assert isinstance(second, SourceEdit), second
        assert second.created == ('L5',)
        assert 'L5 = sk.line(E, F)' in second.text
        assert second.text.count('sk.horizontal(L1)') == 1
        assert 'sk.horizontal(L5)' in second.text


class TestACentreRectangleWrite:

    def test_a_centre_rectangle_writes_midpoint_and_hv(self):
        got = apply_center_rectangle(MM, _xy(), (0.02, 0.01), (0.04, 0.03))
        assert isinstance(got, SourceEdit), got
        start = got.text.index('@part.sketch(part.XY_plane)')
        end = got.text.index('return sk', start)
        block = [line for line in got.text[start:end].splitlines()
                 if line.strip()]
        assert block == [
            '@part.sketch(part.XY_plane)',
            'def sketch(sk):',
            "    A = sk.point(20.0 * mm, 10.0 * mm, name='A')",
            "    B = sk.point(0.0 * mm, -9.999999999999996 * mm, name='B')",
            "    C = sk.point(40.0 * mm, -9.999999999999996 * mm, name='C')",
            "    D = sk.point(40.0 * mm, 30.0 * mm, name='D')",
            "    E = sk.point(0.0 * mm, 30.0 * mm, name='E')",
            "    L1 = sk.line(B, C)",
            "    L2 = sk.line(C, D)",
            "    L3 = sk.line(D, E)",
            "    L4 = sk.line(E, B)",
            "    D1 = sk.line(B, D)",
            "    D2 = sk.line(C, E)",
            "    CL1 = sk.construction(D1)",
            "    CL2 = sk.construction(D2)",
            '    sk.constrain(sk.horizontal(L1), sk.horizontal(L3), '
            'sk.vertical(L2), sk.vertical(L4))',
            '    sk.constrain(sk.midpoint(A, CL1))',
        ]
        assert got.summary == 'Drew a centre rectangle on XY.'

    def test_a_centre_rectangle_solves_without_moving(self):
        import math

        from kenforma.runner import KenformaRunner
        from kenforma.solver import ConstraintSystemStatus
        from kenforma.units import execute_kenforma_source

        got = apply_center_rectangle(MM, _xy(), (0.02, 0.01), (0.04, 0.03))
        assert isinstance(got, SourceEdit), got
        namespace = execute_kenforma_source(got.text)
        sketch = namespace['sketch']()
        before = {
            name: (pt.x, pt.y)
            for name, pt in sketch._points.items()
            if name != 'origin'
        }
        result = KenformaRunner()._check_sketch(sketch)
        assert result.solved is True
        assert result.residual == 0.0
        assert result.errors == []
        assert result.system_status is not ConstraintSystemStatus.OVERCONSTRAINED
        after = {
            name: (pt.x, pt.y)
            for name, pt in sketch._points.items()
            if name != 'origin'
        }
        assert set(before) == set(after)
        for name, (x0, y0) in before.items():
            x1, y1 = after[name]
            assert math.isclose(x0, x1, abs_tol=1e-9), name
            assert math.isclose(y0, y1, abs_tol=1e-9), name
        assert math.isclose(before['B'][0], 0.0, abs_tol=1e-9)
        assert math.isclose(before['B'][1], -0.01, abs_tol=1e-9)
        assert math.isclose(before['D'][0], 0.04, abs_tol=1e-9)
        assert math.isclose(before['D'][1], 0.03, abs_tol=1e-9)

    def test_a_zero_area_centre_rectangle_is_refused(self):
        got = apply_center_rectangle(MM, _xy(), (0.02, 0.01), (0.02, 0.03))
        assert isinstance(got, Refusal)
        assert got.fix == 'Click the centre, then a corner.'


class TestShapeToolWrite:

    def test_a_slot_writes_parallel_tangent_and_equal(self):
        """Existing Slot tool: named L/AR plus parallel, 3 tangents, equal.

        Pre-PR Slot wrote unnamed ``sk.line`` / ``sk.arc`` with no
        constraints. Four tangents plus parallel plus equal overconstrain;
        the fourth tangent is dropped so solve stays under, not over.
        """
        got = apply_slot(MM, _xy(), (0.0, 0.0), (0.02, 0.0), 0.005)
        assert isinstance(got, SourceEdit), got
        assert _body_lines(got.text) == (
            'def sketch(sk):',
            '    A = sk.point(0.0 * mm, 0.0 * mm, name=\'A\')',
            '    B = sk.point(20.0 * mm, 0.0 * mm, name=\'B\')',
            '    C = sk.point(0.0 * mm, 5.0 * mm, name=\'C\')',
            '    D = sk.point(20.0 * mm, 5.0 * mm, name=\'D\')',
            '    E = sk.point(20.0 * mm, -5.0 * mm, name=\'E\')',
            '    F = sk.point(0.0 * mm, -5.0 * mm, name=\'F\')',
            '    L1 = sk.line(F, E)',
            '    AR2 = sk.arc(B, 5.0 * mm, -90.0 * degree, 180.0 * degree)',
            '    L2 = sk.line(D, C)',
            '    AR1 = sk.arc(A, 5.0 * mm, 90.0 * degree, 180.0 * degree)',
            '    sk.constrain(sk.parallel(L1, L2))',
            '    sk.constrain(sk.tangent(L1, AR1))',
            '    sk.constrain(sk.tangent(L1, AR2))',
            '    sk.constrain(sk.tangent(L2, AR1))',
            '    sk.constrain(sk.equal(AR1, AR2))',
        )

    def test_a_regular_polygon_writes_construction_circle_and_equals(self):
        got = apply_regular_polygon(
            MM, _xy(), (0.0, 0.0), (0.02, 0.0), n=6, inscribed=True)
        assert isinstance(got, SourceEdit), got
        assert got.summary == 'Drew a regular polygon on XY.'
        assert _body_lines(got.text) == (
            'def sketch(sk):',
            '    A = sk.point(0.0 * mm, 0.0 * mm, name=\'A\')',
            '    C1 = sk.circle(A, 20.0 * mm)',
            '    CL1 = sk.construction(C1)',
            '    B = sk.point(20.0 * mm, 0.0 * mm, name=\'B\')',
            '    C = sk.point(10.000000000000002 * mm, 17.320508075688775 * mm, name=\'C\')',
            '    D = sk.point(-9.999999999999995 * mm, 17.320508075688775 * mm, name=\'D\')',
            '    E = sk.point(-20.0 * mm, 2.4492935982947065e-15 * mm, name=\'E\')',
            '    F = sk.point(-10.000000000000009 * mm, -17.32050807568877 * mm, name=\'F\')',
            '    G = sk.point(10.000000000000002 * mm, -17.320508075688775 * mm, name=\'G\')',
            '    L1 = sk.line(B, C)',
            '    L2 = sk.line(C, D)',
            '    L3 = sk.line(D, E)',
            '    L4 = sk.line(E, F)',
            '    L5 = sk.line(F, G)',
            '    L6 = sk.line(G, B)',
            '    sk.constrain(sk.equal(L1, L2), sk.equal(L2, L3), sk.equal(L3, L4), sk.equal(L4, L5), sk.equal(L5, L6))',
            '    sk.constrain(sk.on_curve(B, C1), sk.on_curve(C, C1), sk.on_curve(D, C1), sk.on_curve(E, C1), sk.on_curve(F, C1), sk.on_curve(G, C1))',
        )

    def test_a_circumscribed_polygon_writes_tangent_sides(self):
        got = apply_regular_polygon(
            MM, _xy(), (0.0, 0.0), (0.02, 0.0), n=5, inscribed=False)
        assert isinstance(got, SourceEdit), got
        assert _body_lines(got.text) == (
            'def sketch(sk):',
            '    A = sk.point(0.0 * mm, 0.0 * mm, name=\'A\')',
            '    C1 = sk.circle(A, 20.0 * mm)',
            '    CL1 = sk.construction(C1)',
            '    B = sk.point(20.0 * mm, -14.530850560107217 * mm, name=\'B\')',
            '    C = sk.point(20.0 * mm, 14.530850560107217 * mm, name=\'C\')',
            '    D = sk.point(-7.639320225002101 * mm, 23.511410091698927 * mm, name=\'D\')',
            '    E = sk.point(-24.721359549995793 * mm, 3.02749338434732e-15 * mm, name=\'E\')',
            '    F = sk.point(-7.639320225002106 * mm, -23.511410091698924 * mm, name=\'F\')',
            '    L1 = sk.line(B, C)',
            '    L2 = sk.line(C, D)',
            '    L3 = sk.line(D, E)',
            '    L4 = sk.line(E, F)',
            '    L5 = sk.line(F, B)',
            '    sk.constrain(sk.equal(L1, L2), sk.equal(L2, L3), sk.equal(L3, L4), sk.equal(L4, L5))',
            '    sk.constrain(sk.tangent(L1, C1), sk.tangent(L2, C1), sk.tangent(L3, C1), sk.tangent(L4, C1))',
        )

    def test_a_zero_radius_regular_polygon_is_refused(self):
        got = apply_regular_polygon(
            PART, _xy(), (0.0, 0.0), (0.0, 0.0), n=6, inscribed=True)
        assert isinstance(got, Refusal)

    def test_a_zero_length_or_width_slot_is_refused(self):
        assert isinstance(
            apply_slot(PART, _xy(), (0.0, 0.0), (0.0, 0.0), 0.005), Refusal)
        assert isinstance(
            apply_slot(PART, _xy(), (0.0, 0.0), (0.02, 0.0), 0.0), Refusal)

    def _solve_unchanged(self, text: str):
        import math

        from kenforma.runner import KenformaRunner
        from kenforma.solver import ConstraintSystemStatus
        from kenforma.units import execute_kenforma_source

        namespace = execute_kenforma_source(text)
        sketch = namespace['sketch']()
        before = {
            name: (pt.x, pt.y)
            for name, pt in sketch._points.items()
            if name != 'origin'
        }
        result = KenformaRunner()._check_sketch(sketch)
        assert result.system_status is not (
            ConstraintSystemStatus.OVERCONSTRAINED), result.errors
        after = {
            name: (pt.x, pt.y)
            for name, pt in sketch._points.items()
            if name != 'origin'
        }
        assert set(before) == set(after)
        for name, (x0, y0) in before.items():
            x1, y1 = after[name]
            assert math.isclose(x0, x1, abs_tol=1e-9), name
            assert math.isclose(y0, y1, abs_tol=1e-9), name

    def test_emitted_shapes_solve_without_moving(self):
        from kenforma.ui.sketch_draw import center_slot_centres

        cases = []
        for n in (3, 6, 32):
            for inscribed in (True, False):
                cases.append(apply_regular_polygon(
                    MM, _xy(), (0.0, 0.0), (0.02, 0.0),
                    n=n, inscribed=inscribed))
        cases.append(apply_slot(MM, _xy(), (0.0, 0.0), (0.02, 0.0), 0.005))
        c1, c2 = center_slot_centres((0.02, 0.0), (0.04, 0.0))
        cases.append(apply_slot(MM, _xy(), c1, c2, 0.008))
        for got in cases:
            assert isinstance(got, SourceEdit), got
            self._solve_unchanged(got.text)

    def test_hexagon_solves_without_moving(self):
        got = apply_regular_polygon(
            MM, _xy(), (0.0, 0.0), (0.02, 0.0), n=6, inscribed=True)
        assert isinstance(got, SourceEdit), got
        self._solve_unchanged(got.text)

    def test_pentagon_solves_without_moving(self):
        got = apply_regular_polygon(
            MM, _xy(), (0.0, 0.0), (0.02, 0.0), n=5, inscribed=False)
        assert isinstance(got, SourceEdit), got
        self._solve_unchanged(got.text)

    def test_existing_slot_solves_without_moving(self):
        got = apply_slot(MM, _xy(), (0.0, 0.0), (0.02, 0.0), 0.005)
        assert isinstance(got, SourceEdit), got
        self._solve_unchanged(got.text)

    def test_hexagon_area_is_not_the_construction_disk(self):
        import math

        from kenforma.ui.sketch_draw import (
            polygon_signed_area, regular_polygon_vertices,
        )
        from kenforma.units import execute_kenforma_source

        r = 0.02
        pts = regular_polygon_vertices((0.0, 0.0), (r, 0.0), 6, True)
        hex_area = abs(polygon_signed_area(pts))
        assert math.isclose(
            hex_area, (3.0 * math.sqrt(3.0) / 2.0) * r * r, rel_tol=1e-6)
        assert hex_area < math.pi * r * r
        got = apply_regular_polygon(
            MM, _xy(), (0.0, 0.0), (r, 0.0), n=6, inscribed=True)
        assert isinstance(got, SourceEdit), got
        source = got.text + (
            "Pad = part.extrude(sketch, depth=1.0 * mm, name='Pad')\n")
        namespace = execute_kenforma_source(source)
        assert namespace['part'].get_feature('Pad') is not None
        sketch = namespace['part'].get_feature('sketch').params['sketch']
        constructions = getattr(sketch, '_constructions', {}) or {}
        assert constructions


def test_origin_is_reserved_at_authoring():
    from kenforma.ui.sketch_emit import (
        RESERVED_SKETCH_DATUM_NAMES, _next_point_names, reserved_sketch_names,
    )

    assert RESERVED_SKETCH_DATUM_NAMES == frozenset({'origin', 'sk.origin'})
    reserved = reserved_sketch_names(EMPTY)
    assert 'origin' in reserved
    assert 'sk.origin' in reserved
    minted = _next_point_names(set(reserved), 30)
    assert 'origin' not in minted
    assert 'sk.origin' not in minted
    got = _edit(EMPTY)
    assert "name='origin'" not in got.text
    assert "name='A'" in got.text
