"""
tests/test_sketch_convert_entities.py
=====================================
Convert Entities: project model edges into the sitting sketch.

No Qt. The writer emits ``sk.line`` / ``sk.arc`` / ``sk.circle`` with
``sk.fixed_point``. A live link is a format change and is not this
slice. OCC-gated resolution of a built solid lives in the marked
tests; the 20×10 box loop, a hole circle, a non-planar refusal, and
undo run on synthetic :class:`ModelCurve`s so the plain tier pins the
source edit.
"""

from __future__ import annotations

import ast
import math
from dataclasses import replace
from types import SimpleNamespace

import pytest

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import OverlayLine, overlay_entities
from kenforma.ui.sketch_convert import (
    ACTION_TEXT, HINT_EMPTY_SELECTION, HINT_NEEDS_PART, HINT_NO_OUTER_LOOP,
    HINT_NO_PART, HINT_NO_SKETCH_PLANE, HINT_OCC, HINT_REFUSED_EDGE,
    HINT_SITTING_GONE, MSG_EMPTY_SELECTION, MSG_NEEDS_PART, MSG_NO_OUTER_LOOP,
    MSG_NO_PART, MSG_NO_SKETCH_PLANE, ModelCurve, STATUS_CONVERT,
    STATUS_CONVERTED, WINDOW_TITLE, commit_convert, convert_selectors,
    model_curves_from_part, pick_convert_at, project_curve, project_curves,
    window_convert_selectors,
)
from kenforma.ui.sketch_draw import (
    TOOL_CONVERT_ENTITIES, TOOL_LINE, SKETCH_TOOLS, SketchDrawSession,
)
from kenforma.sketch import SketchArc, SketchCircle, SketchLine
from kenforma.solver import ConstraintSolver, ConstraintSystemStatus, entity_dof
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_status import report_chip_text
from kenforma.units import execute_kenforma_source


BOX = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='box')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(20.0 * mm, 0.0 * mm, name='B')
    C = sk.point(20.0 * mm, 10.0 * mm, name='C')
    D = sk.point(0.0 * mm, 10.0 * mm, name='D')
    sk.line(A, B)
    sk.line(B, C)
    sk.line(C, D)
    sk.line(D, A)
    return sk

part.extrude(profile, depth=5.0 * mm, name='Box')

@part.sketch(part.XY_plane)
def converted(sk):
    return sk
'''

HOLE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(20.0 * mm, 0.0 * mm, name='B')
    C = sk.point(20.0 * mm, 10.0 * mm, name='C')
    D = sk.point(0.0 * mm, 10.0 * mm, name='D')
    sk.line(A, B)
    sk.line(B, C)
    sk.line(C, D)
    sk.line(D, A)
    hole = sk.point(10.0 * mm, 5.0 * mm, name='hole')
    sk.circle(hole, 2.5 * mm)
    return sk

part.extrude(profile, depth=5.0 * mm, name='Pad')

@part.sketch(part.XY_plane)
def converted(sk):
    return sk
'''


def _xy(source=None, fn='converted'):
    placed = place_on_standard('xy')
    if source is None:
        return placed
    tree = ast.parse(source)
    for node in tree.body:
        if getattr(node, 'name', '') != fn:
            continue
        lineno = node.decorator_list[0].lineno if node.decorator_list else (
            node.lineno)
        return replace(
            placed, sketch_function=fn, sketch_lineno=lineno)
    raise AssertionError(f'no sketch function {fn!r}')


def _box_top_curves():
    z = 0.005
    return (
        ModelCurve('Box.top.edge_0', 'line', (0.0, 0.0, z), (0.02, 0.0, z)),
        ModelCurve('Box.top.edge_1', 'line', (0.02, 0.0, z), (0.02, 0.01, z)),
        ModelCurve('Box.top.edge_2', 'line', (0.02, 0.01, z), (0.0, 0.01, z)),
        ModelCurve('Box.top.edge_3', 'line', (0.0, 0.01, z), (0.0, 0.0, z)),
    )


def _hole_curve():
    z = 0.005
    return ModelCurve(
        'Pad.top.edge_4', 'circle',
        (0.0125, 0.005, z), (0.0125, 0.005, z),
        midpoint=(0.0075, 0.005, z),
        center=(0.010, 0.005, z),
        axis=(0.0, 0.0, 1.0),
        radius=0.0025,
        closed=True,
    )


def _converted_body(source, fn='converted'):
    marker = f'def {fn}(sk):'
    assert marker in source, source
    return source.split(marker, 1)[1]


def _line_uvs(source, fn='converted'):
    ns = execute_kenforma_source(source)
    sk = ns[fn]()
    return [
        ((float(line.start.x), float(line.start.y)),
         (float(line.end.x), float(line.end.y)))
        for line in sk.entities if isinstance(line, SketchLine)
    ]


class TestLiterals:
    """Decision 5: every user-visible string is pinned exactly."""

    def test_menu_and_status_strings(self):
        assert ACTION_TEXT == '&Convert Entities'
        assert WINDOW_TITLE == 'Convert Entities'
        assert STATUS_CONVERT == (
            'Convert Entities: select model edges or a face, then '
            'Enter. Esc leaves the tool.')
        assert STATUS_CONVERTED == 'Converted entities.'

    def test_refusal_strings(self):
        assert MSG_EMPTY_SELECTION == (
            'Select a model edge, a face (its outer loop), or a loop first.')
        assert HINT_EMPTY_SELECTION == (
            'Click the edges or a face, then Convert Entities.')
        assert MSG_NO_SKETCH_PLANE == (
            'Convert Entities needs an open sketch on a planar face or '
            'reference plane.')
        assert HINT_NO_SKETCH_PLANE == (
            'Sit the sketch on XY, XZ, YZ, an offset of those, or a '
            'named planar face, then convert.')
        assert HINT_REFUSED_EDGE == (
            'Select a line or a circular edge that projects to a line, '
            'an arc, or a circle. Splines are a follow-up.')
        assert HINT_OCC == (
            'Convert Entities reads the built solid. The same part will '
            'name edges on a tier that has OpenCASCADE.')
        assert HINT_SITTING_GONE == 'Run again (F5) and convert once more.'
        assert MSG_NEEDS_PART == 'Convert Entities needs the built part.'
        assert HINT_NEEDS_PART == (
            'Run again (F5) so the solid is in memory, then convert.')
        assert MSG_NO_PART == 'This file has no Part to convert into.'
        assert HINT_NO_PART == (
            'Open the part file — the one with part = Part(...) — '
            'and convert there.')
        assert MSG_NO_OUTER_LOOP == (
            "Cannot convert '{ident}': the outer loop is not available.")
        assert HINT_NO_OUTER_LOOP == (
            'Convert the outer edges one by one, or run on a tier '
            'that can name the face outer wire.')


class TestToolRegistration:
    def test_convert_entities_is_a_sketch_tool(self):
        assert TOOL_CONVERT_ENTITIES == 'convert_entities'
        assert TOOL_CONVERT_ENTITIES in SKETCH_TOOLS
        assert ACTION_TEXT == '&Convert Entities'
        assert WINDOW_TITLE == 'Convert Entities'
        assert 'convert' in ACTION_TEXT.lower()
        assert 'convert' in WINDOW_TITLE.lower()

    def test_the_session_does_not_draw_on_convert(self):
        session = SketchDrawSession(tool=TOOL_CONVERT_ENTITIES)
        assert session.press((0.0, 0.0), (10.0, 10.0)) is None
        assert session.move((0.01, 0.0), (40.0, 10.0)) is None
        assert session.release((0.01, 0.0), (40.0, 10.0)) is None
        assert session.pending is False


class TestPickAndSelectors:
    def test_pick_uses_snap_target_at(self):
        entities = overlay_entities(BOX, _xy(BOX, 'profile'))
        assert not isinstance(entities, Refusal), entities
        lines = [item for item in entities if isinstance(item, OverlayLine)]
        assert lines
        hit = pick_convert_at(lines[0].start_uv, entities)
        assert hit is not None
        assert hit.uv == lines[0].start_uv

    def test_selectors_keep_face_and_edge_identifiers(self):
        assert convert_selectors([
            'Box.top',
            'Box.top.edge_0',
            {'identifier': 'Box.top'},
        ]) == ('Box.top', 'Box.top.edge_0')


class TestProject:
    def test_box_top_is_a_closed_20_by_10_loop(self):
        placed = _xy()
        got = project_curves(_box_top_curves(), placed)
        assert not isinstance(got, Refusal), got
        assert [item.kind for item in got] == ['line', 'line', 'line', 'line']
        ends = []
        for item in got:
            ends.append(item.points[0])
            ends.append(item.points[1])
        xs = sorted({round(pt[0], 9) for pt in ends})
        ys = sorted({round(pt[1], 9) for pt in ends})
        assert xs == [0.0, 0.02]
        assert ys == [0.0, 0.01]

    def test_a_hole_edge_is_a_circle_of_the_right_radius(self):
        got = project_curve(_hole_curve(), _xy())
        assert not isinstance(got, Refusal), got
        assert got.kind == 'circle'
        assert got.radius == pytest.approx(0.0025)
        assert got.points[0][0] == pytest.approx(0.010)
        assert got.points[0][1] == pytest.approx(0.005)

    def test_a_non_planar_edge_is_refused_by_name(self):
        helix = ModelCurve(
            'Helix.edge_0', 'helix',
            (0.01, 0.0, 0.0), (0.0, 0.01, 0.01),
            planar=False)
        got = project_curve(helix, _xy())
        assert isinstance(got, Refusal)
        assert 'Helix.edge_0' in got.message
        assert 'planar' in got.message.lower()
        assert got.message == (
            "Cannot convert 'Helix.edge_0': the edge is not planar.")
        assert got.fix == HINT_REFUSED_EDGE

    def test_a_spline_is_refused_by_name(self):
        spline = ModelCurve(
            'Pad.top.edge_9', 'spline',
            (0.0, 0.0, 0.0), (0.01, 0.01, 0.0))
        got = project_curve(spline, _xy())
        assert isinstance(got, Refusal)
        assert 'Pad.top.edge_9' in got.message
        assert 'line' in got.message.lower() or 'arc' in got.message.lower()
        assert got.message == (
            "Cannot convert 'Pad.top.edge_9': "
            'the edge is not a line or circular arc.')
        assert got.fix == HINT_REFUSED_EDGE

    def test_empty_selection_is_refused(self):
        got = commit_convert(BOX, _xy(BOX), ())
        assert isinstance(got, Refusal)
        assert 'select' in got.message.lower()
        assert got.message == MSG_EMPTY_SELECTION
        assert got.fix == HINT_EMPTY_SELECTION

    def test_no_sketch_plane_is_refused(self):
        got = commit_convert(BOX, None, curves=_box_top_curves())
        assert isinstance(got, Refusal)
        assert got.message == MSG_NO_SKETCH_PLANE
        assert got.fix == HINT_NO_SKETCH_PLANE

    def test_needs_the_built_part(self):
        got = model_curves_from_part(None, ('Box.top',))
        assert isinstance(got, Refusal)
        assert got.message == MSG_NEEDS_PART
        assert got.fix == HINT_NEEDS_PART

    def test_no_part_in_the_file_is_refused(self):
        got = commit_convert(
            'from kenforma.units import mm\n', _xy(),
            curves=_box_top_curves())
        assert isinstance(got, Refusal)
        assert got.message == MSG_NO_PART
        assert got.fix == HINT_NO_PART


class TestCommit:
    def test_box_top_writes_a_closed_loop_that_extrudes(self):
        placed = _xy(BOX)
        edit = commit_convert(
            BOX, placed, ('Box.top',), curves=_box_top_curves())
        assert not isinstance(edit, Refusal), edit
        assert edit.base == BOX
        assert 'sk.line(' in edit.text
        assert 'sk.fixed_point(' in edit.text
        assert 'sk.constrain(' in edit.text
        text = edit.text + "\npart.extrude(converted, depth=2.0 * mm, name='Boss')\n"
        ns = execute_kenforma_source(text)
        part = ns['part']
        assert part.get_feature('Boss') is not None
        segs = _line_uvs(edit.text)
        assert len(segs) == 4
        corners = set()
        for start, end in segs:
            corners.add((round(start[0], 9), round(start[1], 9)))
            corners.add((round(end[0], 9), round(end[1], 9)))
        assert corners == {
            (0.0, 0.0), (0.02, 0.0), (0.02, 0.01), (0.0, 0.01),
        }
        # Shared vertices: four new points, not eight.
        body = _converted_body(edit.text)
        assert body.count('sk.point(') == 4

    def test_a_hole_edge_writes_a_circle_of_the_right_radius(self):
        placed = _xy(HOLE)
        edit = commit_convert(
            HOLE, placed, ('Pad.top.edge_4',), curves=(_hole_curve(),))
        assert not isinstance(edit, Refusal), edit
        assert 'sk.circle(' in edit.text
        assert '2.5 * mm' in edit.text
        ns = execute_kenforma_source(edit.text)
        sk = ns['converted']()
        circles = [e for e in sk.entities if isinstance(e, SketchCircle)]
        assert len(circles) == 1
        assert circles[0].radius == pytest.approx(0.0025)
        assert circles[0].center.x == pytest.approx(0.010)
        assert circles[0].center.y == pytest.approx(0.005)
        assert 'sk.radius(' in edit.text
        assert 'sk.radius(' in edit.text

    def test_undo_restores_the_source(self):
        placed = _xy(BOX)
        edit = commit_convert(
            BOX, placed, ('Box.top',), curves=_box_top_curves())
        assert not isinstance(edit, Refusal), edit
        assert edit.base == BOX
        assert edit.text != BOX
        undone = edit.base
        assert 'sk.fixed_point' not in undone
        ns = execute_kenforma_source(undone)
        sk = ns['converted']()
        assert [e for e in sk.entities if isinstance(e, SketchLine)] == []

    def test_one_source_edit(self):
        placed = _xy(BOX)
        edit = commit_convert(
            BOX, placed, ('Box.top',), curves=_box_top_curves())
        assert not isinstance(edit, Refusal), edit
        assert edit.text.count('sk.constrain(') == 1
        assert 'Convert' in edit.summary
        assert edit.summary == 'Convert 4 edges on XY.'


def _edge_on_arc_crossing_plus_r(radius=0.01):
    """Arc in XZ, seen edge-on from XY. Sweep −170° → +100° CCW.

    ``along = axis × normal`` is +X. Start / mid / end sit at about
    −0.98 r, +0.82 r and −0.17 r; the true maximum is +r at θ=0,
    which is in the sweep. π is not.
    """
    axis = (0.0, 1.0, 0.0)
    along = (1.0, 0.0, 0.0)
    up = (0.0, 0.0, -1.0)
    center = (0.0, 0.0, 0.0)

    def at(deg):
        theta = math.radians(deg)
        return (
            center[0] + radius * (
                math.cos(theta) * along[0] + math.sin(theta) * up[0]),
            center[1] + radius * (
                math.cos(theta) * along[1] + math.sin(theta) * up[1]),
            center[2] + radius * (
                math.cos(theta) * along[2] + math.sin(theta) * up[2]),
        )

    return ModelCurve(
        'Side.edge_0', 'circle',
        at(-170.0), at(100.0),
        midpoint=at(-35.0),
        center=center,
        axis=axis,
        radius=radius,
        closed=False,
    )


class TestEdgeOnExtremes:
    def test_an_edge_on_arc_includes_the_projected_extreme(self):
        radius = 0.01
        curve = _edge_on_arc_crossing_plus_r(radius)
        got = project_curve(curve, _xy())
        assert not isinstance(got, Refusal), got
        assert got.kind == 'line'
        xs = sorted((float(got.points[0][0]), float(got.points[1][0])))
        sample_only_hi = radius * math.cos(math.radians(-35.0))
        assert xs[0] == pytest.approx(
            radius * math.cos(math.radians(-170.0)), abs=1e-9)
        assert xs[1] == pytest.approx(radius, abs=1e-9)
        assert xs[1] > sample_only_hi + 1e-6

    def test_a_closed_edge_on_circle_spans_the_diameter(self):
        radius = 0.01
        curve = replace(
            _edge_on_arc_crossing_plus_r(radius),
            closed=True,
            start=(radius, 0.0, 0.0),
            end=(radius, 0.0, 0.0),
            midpoint=(-radius, 0.0, 0.0),
        )
        got = project_curve(curve, _xy())
        assert not isinstance(got, Refusal), got
        assert got.kind == 'line'
        xs = sorted((float(got.points[0][0]), float(got.points[1][0])))
        assert xs[0] == pytest.approx(-radius, abs=1e-9)
        assert xs[1] == pytest.approx(radius, abs=1e-9)


class TestOuterLoop:
    def test_a_face_without_an_outer_wire_is_refused(self):
        class _Face:
            identifier = 'Pad.top'
            edges = (object(), object(), object())

            def occ_face(self):
                return None

        class _Part:
            def named_face(self, ident):
                assert ident == 'Pad.top'
                return _Face()

        got = model_curves_from_part(_Part(), ('Pad.top',))
        assert isinstance(got, Refusal)
        assert 'Pad.top' in got.message
        assert 'outer' in got.message.lower()
        assert got.message == MSG_NO_OUTER_LOOP.format(ident='Pad.top')
        assert got.fix == HINT_NO_OUTER_LOOP


def _xy_arc(ident='Pad.edge_a', radius=0.01, start_deg=0.0, sweep_deg=90.0,
            center=(0.01, 0.01, 0.0), midpoint=True):
    def at(deg):
        theta = math.radians(deg)
        return (
            center[0] + radius * math.cos(theta),
            center[1] + radius * math.sin(theta),
            center[2],
        )

    mid = at(start_deg + 0.5 * sweep_deg) if midpoint else None
    return ModelCurve(
        ident, 'circle',
        at(start_deg), at(start_deg + sweep_deg),
        midpoint=mid,
        center=center,
        axis=(0.0, 0.0, 1.0),
        radius=radius,
        closed=False,
    )


class TestZeroDof:
    def test_converted_line_arc_and_circle_each_report_0_dof(self):
        """The previous pin only read ``entity_dof`` per-entity ``dof``.

        Diagnosis injects implicit ``arc_end_angle`` rays and
        ``_angles_unmodelled`` keeps the arc UNKNOWN, so
        ``report[arc].dof`` was 0 while the numeric leftover was
        still the start and sweep, and the chip was
        ``0 DOF left · 1 unknown``. This test reads the solver's
        leftover and the chip (``Fully constrained``; the brief
        name is Fully defined).
        """
        line = ModelCurve(
            'Box.top.edge_0', 'line',
            (0.0, 0.0, 0.0), (0.02, 0.0, 0.0))
        arc = _xy_arc('Pad.edge_a', sweep_deg=90.0)
        circle = _hole_curve()
        edit = commit_convert(
            BOX, _xy(BOX), curves=(line, arc, circle))
        assert not isinstance(edit, Refusal), edit
        assert 'sk.radius(' in edit.text
        assert 'sk.start_angle(' in edit.text
        assert 'sk.sweep_angle(' in edit.text
        assert 'sk.fixed_point(' in edit.text
        ns = execute_kenforma_source(edit.text)
        sk = ns['converted']()
        kinds = [expr.kind for expr in sk.constraints]
        assert kinds.count('start_angle') == 1
        assert kinds.count('sweep_angle') == 1
        assert kinds.count('radius') == 2
        solved = ConstraintSolver().solve(sk)
        assert solved.dof_after == 0
        assert solved.fully_defined is True
        report = entity_dof(sk)
        lines = [e for e in sk.entities if isinstance(e, SketchLine)]
        arcs = [e for e in sk.entities if isinstance(e, SketchArc)]
        circles = [e for e in sk.entities if isinstance(e, SketchCircle)]
        assert len(lines) == 1
        assert len(arcs) == 1
        assert len(circles) == 1
        well = ConstraintSystemStatus.WELL_CONSTRAINED
        assert report[lines[0]].dof == 0
        assert report[arcs[0]].dof == 0
        assert report[circles[0]].dof == 0
        assert report[lines[0]].state is well
        assert report[arcs[0]].state is well
        assert report[circles[0]].state is well
        assert report.total_dof == 0
        assert report.status is well
        assert report.fully_defined is True
        assert report_chip_text(report) == 'Fully constrained'
        from kenforma.solver.solver import _unknown_arcs
        assert _unknown_arcs(sk, leftover=True) == []


class TestObliqueAndSweep:
    def test_a_2_6_deg_tilt_is_refused_as_an_ellipse(self):
        tilt = math.radians(2.6)
        axis = (math.sin(tilt), 0.0, math.cos(tilt))
        curve = replace(_xy_arc(), axis=axis)
        got = project_curve(curve, _xy())
        assert isinstance(got, Refusal)
        assert curve.identifier in got.message
        assert 'ellipse' in got.message.lower()
        assert got.fix == HINT_REFUSED_EDGE

    def test_a_near_edge_on_tilt_is_refused_as_an_ellipse(self):
        off = 1e-4
        axis = (math.cos(off), 0.0, math.sin(off))
        curve = replace(_xy_arc('Pad.edge_oblique'), axis=axis)
        got = project_curve(curve, _xy())
        assert isinstance(got, Refusal)
        assert 'Pad.edge_oblique' in got.message
        assert 'ellipse' in got.message.lower()
        assert got.fix == HINT_REFUSED_EDGE

    def test_an_arc_over_180_uses_the_midpoint_sweep(self):
        curve = _xy_arc('Pad.edge_long', sweep_deg=270.0)
        got = project_curve(curve, _xy())
        assert not isinstance(got, Refusal), got
        assert got.kind == 'arc'
        assert got.sweep_angle == pytest.approx(math.radians(270.0), abs=1e-9)

    def test_an_arc_without_a_midpoint_is_refused(self):
        curve = _xy_arc('Pad.edge_bare', sweep_deg=270.0, midpoint=False)
        got = project_curve(curve, _xy())
        assert isinstance(got, Refusal)
        assert 'Pad.edge_bare' in got.message
        assert got.fix == HINT_REFUSED_EDGE


class TestRoundTripAndChain:
    def test_save_reload_keeps_constraints_and_positions(self, tmp_path):
        line = ModelCurve(
            'Box.top.edge_0', 'line',
            (0.0, 0.0, 0.0), (0.02, 0.0, 0.0))
        arc = _xy_arc('Pad.edge_a', sweep_deg=270.0)
        circle = _hole_curve()
        projected = project_curves((line, arc, circle), _xy())
        assert not isinstance(projected, Refusal), projected
        edit = commit_convert(
            BOX, _xy(BOX), curves=(line, arc, circle))
        assert not isinstance(edit, Refusal), edit
        path = tmp_path / 'converted.kenforma'
        path.write_text(edit.text, encoding='utf-8')
        loaded = path.read_text(encoding='utf-8')
        assert 'sk.start_angle(' in loaded
        assert 'sk.sweep_angle(' in loaded
        assert 'sk.radius(' in loaded
        ns = execute_kenforma_source(loaded)
        sk = ns['converted']()
        kinds = [expr.kind for expr in sk.constraints]
        assert 'fixed_point' in kinds
        assert 'radius' in kinds
        assert 'start_angle' in kinds
        assert 'sweep_angle' in kinds
        lines = [e for e in sk.entities if isinstance(e, SketchLine)]
        arcs = [e for e in sk.entities if isinstance(e, SketchArc)]
        circles = [e for e in sk.entities if isinstance(e, SketchCircle)]
        assert len(lines) == 1 and len(arcs) == 1 and len(circles) == 1
        by_kind = {item.kind: item for item in projected}
        assert lines[0].start.x == pytest.approx(by_kind['line'].points[0][0], abs=1e-9)
        assert lines[0].start.y == pytest.approx(by_kind['line'].points[0][1], abs=1e-9)
        assert lines[0].end.x == pytest.approx(by_kind['line'].points[1][0], abs=1e-9)
        assert lines[0].end.y == pytest.approx(by_kind['line'].points[1][1], abs=1e-9)
        assert arcs[0].center.x == pytest.approx(by_kind['arc'].points[0][0], abs=1e-9)
        assert arcs[0].center.y == pytest.approx(by_kind['arc'].points[0][1], abs=1e-9)
        assert arcs[0].radius == pytest.approx(by_kind['arc'].radius, abs=1e-9)
        assert arcs[0].start_angle == pytest.approx(
            by_kind['arc'].start_angle, abs=1e-9)
        assert arcs[0].sweep_angle == pytest.approx(
            by_kind['arc'].sweep_angle, abs=1e-9)
        assert circles[0].center.x == pytest.approx(
            by_kind['circle'].points[0][0], abs=1e-9)
        assert circles[0].center.y == pytest.approx(
            by_kind['circle'].points[0][1], abs=1e-9)
        assert circles[0].radius == pytest.approx(
            by_kind['circle'].radius, abs=1e-9)
        assert ConstraintSolver().solve(sk).dof_after == 0

    def test_chained_arcs_meet_after_solve(self):
        first = _xy_arc(
            'Pad.edge_a', radius=0.01, start_deg=0.0, sweep_deg=90.0,
            center=(0.0, 0.0, 0.0))
        second = _xy_arc(
            'Pad.edge_b', radius=0.01, start_deg=-90.0, sweep_deg=90.0,
            center=(0.0, 0.02, 0.0))
        edit = commit_convert(BOX, _xy(BOX), curves=(first, second))
        assert not isinstance(edit, Refusal), edit
        ns = execute_kenforma_source(edit.text)
        sk = ns['converted']()
        arcs = [e for e in sk.entities if isinstance(e, SketchArc)]
        assert len(arcs) == 2
        assert ConstraintSolver().solve(sk).dof_after == 0
        ends = []
        for arc in arcs:
            ends.append((float(arc.start.x), float(arc.start.y)))
            ends.append((float(arc.end.x), float(arc.end.y)))
        junction = (0.0, 0.01)
        assert any(
            math.hypot(x - junction[0], y - junction[1]) < 1e-9
            for x, y in ends)
        a, b = arcs
        meet = min(
            math.hypot(a.end.x - b.start.x, a.end.y - b.start.y),
            math.hypot(a.start.x - b.end.x, a.start.y - b.end.y),
            math.hypot(a.end.x - b.end.x, a.end.y - b.end.y),
            math.hypot(a.start.x - b.start.x, a.start.y - b.start.y),
        )
        assert meet < 1e-9
        report = entity_dof(sk)
        well = ConstraintSystemStatus.WELL_CONSTRAINED
        assert report[a].dof == 0 and report[a].state is well
        assert report[b].dof == 0 and report[b].state is well
        assert report.total_dof == 0
        assert report_chip_text(report) == 'Fully constrained'

    def test_a_line_uses_the_arc_end_it_meets(self):
        arc = _xy_arc(
            'Pad.edge_a', radius=0.01, start_deg=0.0, sweep_deg=90.0,
            center=(0.0, 0.0, 0.0))
        gap = 1.5e-7  # 1.5e-4 mm
        line = ModelCurve(
            'Box.top.edge_0', 'line',
            (0.01 + gap, 0.0, 0.0), (0.02, 0.0, 0.0))
        edit = commit_convert(BOX, _xy(BOX), curves=(line, arc))
        assert not isinstance(edit, Refusal), edit
        body = _converted_body(edit.text)
        assert 'sk.line(A1.start,' in body or 'sk.line(A1.end,' in body
        ns = execute_kenforma_source(edit.text)
        sk = ns['converted']()
        lines = [e for e in sk.entities if isinstance(e, SketchLine)]
        arcs = [e for e in sk.entities if isinstance(e, SketchArc)]
        assert lines[0].start is arcs[0].start or lines[0].end is arcs[0].start
        assert ConstraintSolver().solve(sk).dof_after == 0

    def test_a_1_5e_4_mm_gap_shares_the_endpoint(self):
        gap = 1.5e-7  # 1.5e-4 mm
        first = ModelCurve(
            'Box.top.edge_0', 'line',
            (0.0, 0.0, 0.0), (0.02, 0.0, 0.0))
        second = ModelCurve(
            'Box.top.edge_1', 'line',
            (0.02 + gap, 0.0, 0.0), (0.02, 0.01, 0.0))
        edit = commit_convert(BOX, _xy(BOX), curves=(first, second))
        assert not isinstance(edit, Refusal), edit
        body = _converted_body(edit.text)
        assert body.count('sk.point(') == 3
        ns = execute_kenforma_source(edit.text)
        sk = ns['converted']()
        lines = [e for e in sk.entities if isinstance(e, SketchLine)]
        assert len(lines) == 2
        assert lines[0].end is lines[1].start or lines[0].start is lines[1].end
        assert ConstraintSolver().solve(sk).dof_after == 0


class TestWindowSelectors:
    def test_every_selected_edge_is_passed(self):
        window = SimpleNamespace(
            _selected_edge_identifiers=(
                'Box.top.edge_0', 'Box.top.edge_2'),
            _selected_edge_identifier='',
            _selected_face_identifier='Box.top',
            selection=(('0', 'Box.top'),),
        )
        assert window_convert_selectors(window) == (
            'Box.top.edge_0', 'Box.top.edge_2')

    def test_every_selected_face_is_passed_when_no_edge(self):
        window = SimpleNamespace(
            _selected_edge_identifiers=(),
            _selected_edge_identifier='',
            _selected_face_identifier='Box.side_0',
            selection=(('0', 'Box.top'), ('0', 'Box.bottom')),
        )
        assert window_convert_selectors(window) == (
            'Box.top', 'Box.bottom', 'Box.side_0')

    def test_a_lone_edge_handle_wins_over_the_parent_face(self):
        window = SimpleNamespace(
            _selected_edge_identifiers=(),
            _selected_edge_identifier='Box.top.edge_0',
            _selected_face_identifier='Box.top',
            selection=(('0', 'Box.top'),),
        )
        assert window_convert_selectors(window) == ('Box.top.edge_0',)


class TestMainwindowCommand:
    """Enter / sit on the unbound window methods. Needs the widget stack."""

    def _require_window(self):
        from ._qt import require_qt

        require_qt(allow_module_level=False)
        from kenforma.ui.mainwindow import KenformaMainWindow
        return KenformaMainWindow

    def _host(self, Window, *, placed, edges=(), face=''):
        status = SimpleNamespace(errors=[], messages=[])
        status.show_error = lambda msg: status.errors.append(str(msg))
        status.show_message = lambda msg: status.messages.append(str(msg))
        status.hold_message = lambda: None
        host = SimpleNamespace(
            _viewport=SimpleNamespace(
                sketch_plane=placed,
                sketch_tool=TOOL_CONVERT_ENTITIES,
                smart_dimension=False,
            ),
            _editor=SimpleNamespace(text=lambda: BOX),
            _last_part=None,
            _selected_edge_identifiers=tuple(edges),
            _selected_edge_identifier=edges[0] if len(edges) == 1 else '',
            _selected_face_identifier=face,
            selection=None,
            _dirty=False,
            _statusbar=status,
            writes=[],
            runs=0,
            refreshes=0,
        )
        host._gl = lambda: None
        host._sketch_in_progress = lambda: False
        host._write_sketch_source_edit = (
            lambda edit, label='': host.writes.append((edit, label)) or True)
        host._update_title = lambda: None
        host._refresh_overlay_lines = lambda: host.__dict__.__setitem__(
            'refreshes', host.refreshes + 1)
        host._run_now_after_sketch_edit = lambda: host.__dict__.__setitem__(
            'runs', host.runs + 1)
        host._consume_enter_for_sketch_tool = (
            Window._consume_enter_for_sketch_tool.__get__(host, Window))
        host._start_sketch_convert = (
            Window._start_sketch_convert.__get__(host, Window))
        return host

    def test_enter_converts_the_sitting_selection(self, monkeypatch):
        Window = self._require_window()
        calls = []

        def fake_commit(source, placed, selectors, part=None):
            calls.append((source, placed, selectors, part))
            return SimpleNamespace(summary='Converted the loop.', text='ok')

        monkeypatch.setattr(
            'kenforma.ui.sketch_convert.commit_convert', fake_commit)
        host = self._host(
            Window, placed=_xy(BOX),
            edges=('Box.top.edge_0', 'Box.top.edge_1'))
        assert host._consume_enter_for_sketch_tool() is True
        assert calls
        assert calls[0][2] == ('Box.top.edge_0', 'Box.top.edge_1')
        assert host.writes
        assert host.runs == 1
        assert host._statusbar.errors == []
        assert host._selected_edge_identifiers == ()
        assert host._selected_edge_identifier == ''
        assert host._consume_enter_for_sketch_tool() is True
        assert len(calls) == 1
        assert host._statusbar.errors == [MSG_EMPTY_SELECTION]

    def test_enter_without_a_sitting_sketch_does_not_convert(
            self, monkeypatch):
        Window = self._require_window()
        calls = []
        monkeypatch.setattr(
            'kenforma.ui.sketch_convert.commit_convert',
            lambda *a, **k: calls.append((a, k)) or SimpleNamespace(
                summary='no', text='no'))
        host = self._host(
            Window, placed=None, edges=('Box.top.edge_0',))
        assert host._consume_enter_for_sketch_tool() is True
        assert calls == []
        assert host.writes == []
        assert host._statusbar.errors
        assert host._statusbar.errors == [MSG_NO_SKETCH_PLANE]

    def test_convert_is_disabled_when_the_sketch_is_not_sitting(
            self, monkeypatch):
        Window = self._require_window()

        class _Action:
            def __init__(self):
                self.enabled = True
                self.checked = False

            def setEnabled(self, on):
                self.enabled = bool(on)

            def setChecked(self, on):
                self.checked = bool(on)

        monkeypatch.setattr(
            'kenforma.ui.sketch_flyouts.sync_sketch_toolbar', lambda w: None)
        monkeypatch.setattr(
            'kenforma.ui.drawing_context.sync_part_enabled',
            lambda w, actions: None)
        convert = _Action()
        rectangle = _Action()
        host = SimpleNamespace(
            _sketch_clear_action=_Action(),
            _last_part=object(),
            _mate_result=SimpleNamespace(assembly=None),
            _viewport=SimpleNamespace(
                sketch_plane=None,
                sketch_tool='auto',
                constraint_kind=None,
                corner_kind=None,
                trim_kind=None,
                smart_dimension=False,
            ),
            _sketch_on_plane=SimpleNamespace(active=False),
            _sketch_on_plane_action=_Action(),
            _sketch_plane_actions=[],
            _sketch_face_action=_Action(),
            _sketch_tool_actions=(
                ('convert_entities', convert),
                ('rectangle', rectangle),
            ),
            _selected_face_identifier='',
            _palette_s_shortcut=_Action(),
        )
        host._close_relations_panel = lambda: None
        host._refresh_relations_panel = lambda **k: None
        Window._refresh_sketch_on_plane_actions(host)
        assert convert.enabled is False
        assert rectangle.enabled is True
        host._viewport.sketch_plane = _xy()
        Window._refresh_sketch_on_plane_actions(host)
        assert convert.enabled is True
        assert rectangle.enabled is True

    def _bind_face_selected(self, host, Window):
        host._mate = SimpleNamespace(active=False)
        host._new_part_picking = False
        host._named_face_row = None
        host._maybe_refuse_unnamed = lambda _report: False
        host._show_faces_of = lambda _name: None
        host._select_picked_face = lambda *_a: None
        host._selection_suffix = lambda: ''
        host._sketch_plane_pick_active = lambda: True
        host._sketch_on_plane = SimpleNamespace(active=True)
        host.plane_picks = []
        host._click_sketch_plane = (
            lambda payload: host.plane_picks.append(('plane', payload)))
        host._sketch_on_plane_pick = (
            lambda payload: host.plane_picks.append(('on_plane', payload)))
        host._resolve_face_payload = (
            Window._resolve_face_payload.__get__(host, Window))
        host._report_face_identifier = (
            Window._report_face_identifier.__get__(host, Window))
        host._record_convert_pick = (
            Window._record_convert_pick.__get__(host, Window))
        host._on_face_selected = (
            Window._on_face_selected.__get__(host, Window))
        return host

    def test_convert_pick_records_the_edge_while_the_sketch_is_open(self):
        """HIGH-1: Convert records the named pick; other tools still return."""
        Window = self._require_window()
        host = self._bind_face_selected(
            self._host(Window, placed=_xy(BOX)), Window)
        host._viewport.sketch_draw_mode = True
        host._viewport.sketch_tool = TOOL_CONVERT_ENTITIES

        class _Payload:
            instance_name = 'box'
            face_identifier = 'Box.top'
            edge = 'Box.top.edge_0'

        host._on_face_selected(_Payload())
        assert host._selected_edge_identifiers == ('Box.top.edge_0',)
        assert host.plane_picks == []

    def test_convert_pick_records_the_edge_when_inspect_refuses(self):
        """A part run has no assembly row. Convert still keeps the edge."""
        Window = self._require_window()
        host = self._bind_face_selected(
            self._host(Window, placed=_xy(BOX)), Window)
        host._viewport.sketch_draw_mode = True
        host._viewport.sketch_tool = TOOL_CONVERT_ENTITIES
        host._named_face_row = lambda *_a: None

        class _Payload:
            instance_name = 'box'
            face_identifier = 'Box.top'
            edge = 'Box.top.edge_0'

        host._on_face_selected(_Payload())
        assert host._selected_edge_identifiers == ('Box.top.edge_0',)
        assert host.plane_picks == []

    def test_a_line_pick_is_ignored_while_the_sketch_is_open(self):
        Window = self._require_window()
        host = self._bind_face_selected(
            self._host(Window, placed=_xy(BOX)), Window)
        host._viewport.sketch_draw_mode = True
        host._viewport.sketch_tool = TOOL_LINE

        class _Payload:
            instance_name = 'box'
            face_identifier = 'Box.top'
            edge = 'Box.top.edge_0'

        host._on_face_selected(_Payload())
        assert host._selected_edge_identifiers == ()
        assert host.plane_picks == []


@pytest.mark.occ
class TestOccSolid:
    """Live NamedEdge path. Needs pythonocc-core."""

    def test_box_top_face_converts_and_extrudes(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for named edges')
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, mm

        part = Part(
            name='box', units=UnitSystem('mm', 'degree'),
            material=Material.aluminum())

        @part.sketch(part.XY_plane)
        def profile(sk):
            a = sk.point(0.0 * mm, 0.0 * mm, name='A')
            b = sk.point(20.0 * mm, 0.0 * mm, name='B')
            c = sk.point(20.0 * mm, 10.0 * mm, name='C')
            d = sk.point(0.0 * mm, 10.0 * mm, name='D')
            sk.line(a, b)
            sk.line(b, c)
            sk.line(c, d)
            sk.line(d, a)
            return sk

        part.extrude(profile, depth=5.0 * mm, name='Box')
        placed = _xy(BOX)
        edit = commit_convert(BOX, placed, ('Box.top',), part=part)
        assert not isinstance(edit, Refusal), edit
        body = _converted_body(edit.text)
        assert body.count('sk.line(') == 4
        assert edit.created == ('L1', 'L2', 'L3', 'L4')
        text = edit.text + "\npart.extrude(converted, depth=2.0 * mm, name='Boss')\n"
        ns = execute_kenforma_source(text)
        assert ns['part'].get_feature('Boss') is not None

    def test_a_hole_edge_converts_to_a_circle(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for named edges')
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(
            name='plate', units=UnitSystem('mm', 'degree'),
            material=Material.aluminum())

        @part.sketch(part.XY_plane)
        def profile(sk):
            a = sk.point(0.0 * mm, 0.0 * mm, name='A')
            b = sk.point(20.0 * mm, 0.0 * mm, name='B')
            c = sk.point(20.0 * mm, 10.0 * mm, name='C')
            d = sk.point(0.0 * mm, 10.0 * mm, name='D')
            sk.line(a, b)
            sk.line(b, c)
            sk.line(c, d)
            sk.line(d, a)
            hole = sk.point(10.0 * mm, 5.0 * mm, name='hole')
            sk.circle(hole, 2.5 * mm)
            return sk

        part.extrude(profile, depth=5.0 * mm, name='Pad')
        face = part.named_face('Pad.top')
        circle_id = ''
        for edge in face.edges:
            frame = edge.frame()
            if frame is not None and frame.is_circle:
                circle_id = edge.identifier
                break
        assert circle_id
        placed = _xy(HOLE)
        edit = commit_convert(HOLE, placed, (circle_id,), part=part)
        assert not isinstance(edit, Refusal), edit
        assert 'sk.circle(' in edit.text
        ns = execute_kenforma_source(edit.text)
        circles = [
            e for e in ns['converted']().entities
            if isinstance(e, SketchCircle)
        ]
        assert len(circles) == 1
        assert circles[0].radius == pytest.approx(0.0025, abs=1e-6)

    def test_a_face_with_a_hole_converts_only_the_outer_loop(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for named edges')
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(
            name='plate', units=UnitSystem('mm', 'degree'),
            material=Material.aluminum())

        @part.sketch(part.XY_plane)
        def profile(sk):
            a = sk.point(0.0 * mm, 0.0 * mm, name='A')
            b = sk.point(20.0 * mm, 0.0 * mm, name='B')
            c = sk.point(20.0 * mm, 10.0 * mm, name='C')
            d = sk.point(0.0 * mm, 10.0 * mm, name='D')
            sk.line(a, b)
            sk.line(b, c)
            sk.line(c, d)
            sk.line(d, a)
            hole = sk.point(10.0 * mm, 5.0 * mm, name='hole')
            sk.circle(hole, 2.5 * mm)
            return sk

        part.extrude(profile, depth=5.0 * mm, name='Pad')
        face = part.named_face('Pad.top')
        assert len(list(face.edges)) > 4
        placed = _xy(HOLE)
        edit = commit_convert(HOLE, placed, ('Pad.top',), part=part)
        assert not isinstance(edit, Refusal), edit
        body = _converted_body(edit.text)
        assert body.count('sk.line(') == 4
        assert 'sk.circle(' not in body
        assert edit.created == ('L1', 'L2', 'L3', 'L4')
