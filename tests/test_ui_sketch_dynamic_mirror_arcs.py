"""Dynamic Mirror writes arcs in a sketch that imports only ``mm``,
and a tangent arc's END snap name never stands in for its centre.

Before the fix the mirror diffed the edit against the original source,
so the ``, degree`` import the arc writer adds made the whole file look
inserted and every arc refused with 'did not mint the expected points'.
"""
from __future__ import annotations

import math

import pytest

from kenforma.solver import ConstraintSolver
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import OverlayLine, overlay_entities
from kenforma.ui.sketch_draw import (
    TOOL_TANGENT_ARC, TOOL_THREE_POINT_ARC, SketchDrawSession, SketchStroke,
)
from kenforma.ui.sketch_dynamic_mirror import (
    DynamicMirrorSession, MirrorAxis, apply_dynamic_mirror_stroke,
    point_on_axis, _source_snap_names, stroke_on_axis, stroke_source_uvs,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.units import execute_kenforma_source

HEAD = (
    "from kenforma.units import mm\n"
    "from kenforma.part import Part\n"
    "\n"
    "part = Part(name='plate')\n"
    "\n"
    "@part.sketch(part.XY_plane)\n"
    "def profile(sk):\n"
    "    O = sk.point(0.0 * mm, 0.0 * mm, name='O')\n"
    "    Y = sk.point(0.0 * mm, 20.0 * mm, name='Y')\n"
    "    AXIS = sk.line(O, Y, name='AXIS')\n"
    "    sk.construction(AXIS, name='CL')\n"
)
MM_ONLY = HEAD + "    return sk\n"
WITH_RAIL = HEAD + (
    "    A = sk.point(10.0 * mm, 0.0 * mm, name='A')\n"
    "    B = sk.point(20.0 * mm, 0.0 * mm, name='B')\n"
    "    P = sk.point(25.0 * mm, 10.0 * mm, name='P')\n"
    "    L1 = sk.line(A, B)\n"
    "    return sk\n"
)


def _xy():
    return place_on_standard('xy')


def _axis():
    session = DynamicMirrorSession()
    got = session.arm(OverlayLine(
        'AXIS', 'O', 'Y', (0.0, 0.0), (0.0, 0.02), construction_name='CL'))
    assert not isinstance(got, Refusal), got
    return session.axis


def _three_point_arc():
    s = SketchDrawSession(tool=TOOL_THREE_POINT_ARC)
    for uv, px in (((0.005, 0.0), (5.0, 0.0)), ((0.015, 0.0), (15.0, 0.0)),
                   ((0.01, -0.004), (10.0, -4.0))):
        s.press(uv, px)
        stroke = s.release(uv, px)
    assert stroke is not None and stroke.kind == 'arc'
    return stroke


def _tangent_arc(end_uv):
    entities = overlay_entities(WITH_RAIL, _xy())
    assert not isinstance(entities, Refusal), entities
    s = SketchDrawSession(tool=TOOL_TANGENT_ARC)
    s.entities = entities
    s.px_per_m = 1000.0
    s.sketch_snap = True
    s.press((0.02, 0.0), (0.0, 0.0))
    assert s.release((0.02, 0.0), (0.0, 0.0)) is None
    s.press(end_uv, (1.0, 1.0))
    stroke = s.release(end_uv, (1.0, 1.0))
    assert stroke is not None and stroke.kind == 'tangent_arc', stroke
    return stroke


def _mirrored(source, stroke):
    got = apply_dynamic_mirror_stroke(source, _xy(), stroke, _axis())
    assert isinstance(got, SourceEdit), got
    assert 'about=AXIS' in got.text
    sk = execute_kenforma_source(got.text)['profile']()
    result = ConstraintSolver().solve(sk)
    assert result.converged, result.errors
    return got, sk


def _arc_ends(arc):
    cx, cy = float(arc.center.x), float(arc.center.y)
    r = float(arc.radius)
    a0 = float(arc.start_angle)
    a1 = a0 + float(arc.sweep_angle)
    return ((cx + r * math.cos(a0), cy + r * math.sin(a0)),
            (cx + r * math.cos(a1), cy + r * math.sin(a1)))


@pytest.mark.parametrize('kind', ['arc', 'three_point_arc'])
def test_arc_mirrors_in_a_sketch_that_imports_only_mm(kind):
    if kind == 'arc':
        stroke = SketchStroke(
            'arc', (0.01, 0.005), (0.013, 0.005), 0.003,
            start_angle=0.0, sweep_angle=math.pi / 2)
    else:
        stroke = _three_point_arc()
    assert 'degree' not in MM_ONLY
    got, sk = _mirrored(MM_ONLY, stroke)
    assert 'from kenforma.units import mm, degree' in got.text
    assert got.text.count('sk.arc(') == 2
    assert got.text.count('sk.symmetric(') == 1
    assert 'sk.equal(' in got.text
    arcs = list(sk._arcs.values())
    assert len(arcs) == 2
    centres = sorted((round(float(a.center.x), 9), round(float(a.center.y), 9))
                     for a in arcs)
    assert centres[0][0] == -centres[1][0] and centres[0][0] < 0.0
    assert centres[0][1] == centres[1][1]


def test_tangent_arc_mirrors_in_a_sketch_that_imports_only_mm():
    stroke = _tangent_arc((0.035, 0.025))
    assert stroke.snap_names == ()
    got, sk = _mirrored(WITH_RAIL, stroke)
    assert got.text.count('sk.arc(') == 2
    assert 'sk.tangent(L1, A1)' in got.text


def test_mirrored_tangent_arc_ending_on_a_named_point():
    """#4625 FU3: a tangent arc that ends on P mirrors; P keeps its pin."""
    stroke = _tangent_arc((0.0252, 0.0098))
    assert stroke.snap_names == ('P',)
    assert stroke_source_uvs(stroke) == [stroke.start]
    got, sk = _mirrored(WITH_RAIL, stroke)
    assert got.text.count('sk.coincident(A1.end, P)') == 1
    assert 'sk.symmetric(C, D, about=AXIS)' in got.text
    drawn = list(sk._arcs.values())
    assert len(drawn) == 2
    ends = [e for a in drawn for e in _arc_ends(a)]
    assert any(math.hypot(x - 0.025, y - 0.01) <= 1e-9 for x, y in ends)
    assert any(math.hypot(x + 0.025, y - 0.01) <= 1e-9 for x, y in ends)


def test_source_snap_names_align_with_minted_points():
    """A tangent arc's END name never lines up with its minted centre."""
    axis = MirrorAxis('AXIS', (0.0, 0.0), (0.0, 0.02), construction=True)
    centre = (0.02, 0.006)
    tan = SketchStroke('tangent_arc', centre, (0.025, 0.01), 0.006,
                       snap_kinds=('endpoint',), snap_names=('AXIS',))
    assert _source_snap_names(tan) == ()
    assert len(stroke_source_uvs(tan)) == 1
    assert point_on_axis(centre, axis, stroke=tan, index=0) is False
    assert stroke_on_axis(tan, axis) is False
    line = SketchStroke('line', (0.0, 0.01), (0.01, 0.01),
                        snap_kinds=('endpoint', ''), snap_names=('AXIS', ''))
    assert _source_snap_names(line) == ('AXIS', '')
    assert point_on_axis((0.0, 0.01), axis, stroke=line, index=0) is True
    assert point_on_axis((0.01, 0.01), axis, stroke=line, index=1) is False
