"""Tangent Arc released on an existing point writes a coincident (#3590).

No Qt. Two parallel fixed lines; two tangent arcs close the slot.
Each arc released on the far line's endpoint must write
``sk.coincident(<arc>.end, <point>)`` so the profile is closed in the
solver, not only on screen. Snap off, Ctrl (skip), and a release in
open space keep the old free end.
"""

from __future__ import annotations

import math

import pytest

from kenforma.solver import entity_dof
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import OverlayPoint, overlay_entities
from kenforma.ui.sketch_draw import (
    TANGENT_ARC_ON_POINT_TANGENT, TANGENT_ARC_ON_TANGENT,
    TOOL_TANGENT_ARC, SketchDrawSession,
)
from kenforma.ui.sketch_emit import SourceEdit, apply_stroke
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_snap import (
    KIND_CENTRE, KIND_ENDPOINT, KIND_MIDPOINT, KIND_ON_CURVE, KIND_POINT,
    snap_target_at,
)
from kenforma.units import execute_kenforma_source

RAILS = """\
from kenforma.units import mm
from kenforma.part import Part
part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(20.0 * mm, 0.0 * mm, name='B')
    C = sk.point(20.0 * mm, 10.0 * mm, name='C')
    D = sk.point(0.0 * mm, 10.0 * mm, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    sk.constrain(sk.fixed_point(A), sk.fixed_point(B),
                 sk.fixed_point(C), sk.fixed_point(D))
    return sk
"""

PX_PER_M = 1000.0
FINE_PX_PER_M = 10000.0

CORNER_SNAP = """\
from kenforma.units import mm
from kenforma.part import Part
part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(20.0 * mm, 0.0 * mm, name='B')
    C = sk.point(20.0 * mm, 10.0 * mm, name='C')
    P = sk.point(28.0 * mm, -3.0 * mm, name='P')
    L1 = sk.line(A, B)
    L2 = sk.line(B, C)
    return sk
"""

CIRCLE = """\
from kenforma.units import mm
from kenforma.part import Part
part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(20.0 * mm, 0.0 * mm, name='B')
    O = sk.point(10.0 * mm, 30.0 * mm, name='O')
    L1 = sk.line(A, B)
    C1 = sk.circle(O, 5.0 * mm, name='C1')
    return sk
"""

COLLINEAR_NAMED = TANGENT_ARC_ON_POINT_TANGENT.format(name='A')


def _xy():
    return place_on_standard('xy')


def _entities(source, *, drop_points=()):
    got = overlay_entities(source, _xy())
    assert not isinstance(got, Refusal), got
    drop = frozenset(drop_points)
    if drop:
        got = [e for e in got
               if not (isinstance(e, OverlayPoint) and e.name in drop)]
    return got


def _session(source, *, snap=True, skip=False, drop_points=(),
             px_per_m=PX_PER_M):
    s = SketchDrawSession(tool=TOOL_TANGENT_ARC)
    s.entities = _entities(source, drop_points=drop_points)
    s.px_per_m = px_per_m
    s.sketch_snap = snap
    s.snap_skip = skip
    return s


def _lock(s, start):
    s.press(start, (0.0, 0.0))
    assert s.release(start, (0.0, 0.0)) is None
    return s


def _arc(source, start, end, *, snap=True, skip=False, drop_points=(),
         px_per_m=PX_PER_M):
    s = _session(source, snap=snap, skip=skip, drop_points=drop_points,
                 px_per_m=px_per_m)
    _lock(s, start)
    s.press(end, (1.0, 1.0))
    stroke = s.release(end, (1.0, 1.0))
    assert stroke is not None and stroke.kind == TOOL_TANGENT_ARC
    edit = apply_stroke(source, _xy(), stroke)
    assert isinstance(edit, SourceEdit), edit
    return stroke, edit.text


def _slot(**kw):
    # B -> C (right cap), then D -> A (left cap); release 1 mm off the
    # target so only the snap can put the end on the point.
    _s1, text = _arc(RAILS, (0.020, 0.0), (0.0205, 0.0098), **kw)
    _s2, text = _arc(text, (0.0, 0.010), (-0.0004, 0.0002), **kw)
    return text


def test_release_on_endpoint_carries_the_point():
    stroke, text = _arc(RAILS, (0.020, 0.0), (0.0205, 0.0098))
    # A named OverlayPoint at the end wins KIND_POINT over the line mark.
    assert stroke.snap_kinds == (KIND_POINT,)
    assert stroke.snap_names == ('C',)
    arc = [ln for ln in text.splitlines()
           if 'sk.arc(' in ln][0].split('=')[0].strip()
    assert f'sk.constrain(sk.coincident({arc}.end, C))' in text


def test_endpoint_kind_release_carries_the_point():
    # Drop OverlayPoint C so the line-end mark is KIND_ENDPOINT (QA2 r1548).
    near = (0.0205, 0.0098)
    target = snap_target_at(
        near, _entities(RAILS, drop_points=('C',)), px_per_m=PX_PER_M)
    assert target is not None and target.kind == KIND_ENDPOINT
    assert target.point_name == 'C'
    stroke, text = _arc(
        RAILS, (0.020, 0.0), near, drop_points=('C',))
    assert stroke.snap_kinds == (KIND_ENDPOINT,)
    assert stroke.snap_names == ('C',)
    arc = [ln for ln in text.splitlines()
           if 'sk.arc(' in ln][0].split('=')[0].strip()
    assert f'sk.constrain(sk.coincident({arc}.end, C))' in text


def test_end_lands_exactly_on_the_point():
    stroke, text = _arc(RAILS, (0.020, 0.0), (0.0205, 0.0098))
    sketch = execute_kenforma_source(text)['sketch']()
    arc = next(iter(sketch._arcs.values()))
    assert math.hypot(arc.end.x - 0.020, arc.end.y - 0.010) < 1e-9
    assert math.hypot(arc.center.x - 0.020, arc.center.y - 0.005) < 1e-9


def test_closed_slot_is_fully_defined():
    text = _slot()
    assert text.count('.end, C))') == 1
    assert text.count('.end, A))') == 1
    sketch = execute_kenforma_source(text)['sketch']()
    assert entity_dof(sketch).total_dof == 0


@pytest.mark.occ
def test_closed_slot_extrudes_to_the_slot_volume():
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    from kenforma.export.step import FeatureEvaluator

    text = _slot() + (
        "\nfrom kenforma.units import mm as _mm\n"
        "part.extrude(sketch, depth=5 * _mm, name='Slot')\n")
    part = execute_kenforma_source(text)['part']
    solid = FeatureEvaluator(part).evaluate()[1][0]
    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    want = (20.0 * 10.0 + math.pi * 5.0 ** 2) * 5.0  # OCC mm**3
    assert float(props.Mass()) == pytest.approx(want, rel=1e-6)


def test_free_end_slot_is_not_closed_in_the_solver():
    # The pre-#3590 output (no end coincident) leaves 2 DOF per cap.
    text = _slot(snap=False)
    assert '.end, C))' not in text and '.end, A))' not in text
    sketch = execute_kenforma_source(text)['sketch']()
    assert entity_dof(sketch).total_dof > 0


@pytest.mark.parametrize('kw', [dict(snap=False), dict(skip=True)],
                         ids=['snap-off', 'ctrl-skip'])
def test_snap_off_or_skip_keeps_the_free_end(kw):
    stroke, text = _arc(RAILS, (0.020, 0.0), (0.0205, 0.0098), **kw)
    assert stroke.snap_names == ()
    assert '.end, C))' not in text
    assert stroke.end == (0.0205, 0.0098)


def test_open_space_release_is_unchanged():
    stroke, text = _arc(RAILS, (0.020, 0.0), (0.030, 0.012))
    assert stroke.snap_names == ()
    assert text.count('sk.coincident(') == 1


def test_release_back_on_the_start_point_is_not_linked():
    # The start endpoint is never its own end: no snap, the free end
    # stands as on main (an arc that ends where it starts is refused).
    got = overlay_entities(RAILS, _xy())
    s = SketchDrawSession(tool=TOOL_TANGENT_ARC)
    s.entities = got
    s.px_per_m = PX_PER_M
    s.press((0.020, 0.0), (0.0, 0.0))
    assert s.release((0.020, 0.0), (0.0, 0.0)) is None
    end = (0.0203, 0.0002)
    s.press(end, (1.0, 1.0))
    stroke = s.release(end, (1.0, 1.0))
    assert stroke is not None and stroke.snap_names == ()
    assert stroke.end == end


def test_move_and_release_near_a_point_match():
    uv = (0.0205, 0.0098)
    s = _lock(_session(RAILS), (0.020, 0.0))
    draft = s.move(uv, (5.0, 5.0))
    assert draft is not None
    anchor = (s._tan_anchor.source_name, s._tan_anchor.source_role)
    s.press(uv, (1.0, 1.0))
    stroke = s.release(uv, (1.0, 1.0))
    assert stroke is not None
    assert stroke.end == draft.end == (0.020, 0.010)
    assert (stroke.source_name, stroke.source_role) == anchor


def test_move_and_release_near_the_corner_bisector_match():
    # Hover on the L2 side of the bisector; P sits on the L1 side.
    # Snap must pick the same end for the draft and the commit (#3591).
    uv = (0.026, -0.008)
    s = _lock(_session(CORNER_SNAP), (0.020, 0.0))
    draft = s.move(uv, (5.0, 5.0))
    assert draft is not None
    anchor = (s._tan_anchor.source_name, s._tan_anchor.source_role)
    s.press(uv, (1.0, 1.0))
    stroke = s.release(uv, (1.0, 1.0))
    assert stroke is not None
    assert stroke.end == draft.end == (0.028, -0.003)
    assert (stroke.source_name, stroke.source_role) == anchor
    # Snapped heading is P on the L1 side, not the raw pointer on L2 (#4625 FU).
    assert anchor == ('L1', 'end')
    assert stroke.sweep_angle == pytest.approx(-0.718, abs=0.002)
    assert stroke.snap_names == ('P',)


def test_collinear_hover_and_release_name_the_point():
    uv = (0.0004, 0.0002)
    s = _lock(_session(RAILS), (0.020, 0.0))
    draft = s.move(uv, (5.0, 5.0))
    assert draft is not None
    assert draft.end == (0.0, 0.0)
    assert s.status_hint == COLLINEAR_NAMED
    assert s._draw_refusal is not None
    assert s._draw_refusal.error_code == 'tangent_arc_on_tangent'
    s.press(uv, (1.0, 1.0))
    stroke = s.release(uv, (1.0, 1.0))
    assert stroke is None
    assert s.status_hint == COLLINEAR_NAMED
    assert TANGENT_ARC_ON_TANGENT not in s.status_hint


@pytest.mark.parametrize('kw', [dict(snap=False), dict(skip=True)],
                         ids=['snap-off', 'ctrl-skip'])
def test_collinear_snap_off_or_ctrl_keeps_the_free_end(kw):
    # Pointer slightly off A: without the snap, the end is not collinear
    # and the arc is written (Andrew: intended success-to-error is snap-on).
    stroke, text = _arc(RAILS, (0.020, 0.0), (0.0004, 0.0002), **kw)
    assert stroke.snap_names == ()
    assert COLLINEAR_NAMED not in text
    assert stroke.end == (0.0004, 0.0002)


def test_midpoint_snap_leaves_the_end_free():
    uv = (0.0102, 0.0101)
    target = snap_target_at(uv, _entities(RAILS), px_per_m=PX_PER_M)
    assert target is not None and target.kind == KIND_MIDPOINT
    stroke, text = _arc(RAILS, (0.020, 0.0), uv)
    assert stroke.snap_kinds == ()
    assert stroke.snap_names == ()
    assert '.end, ' not in text
    assert stroke.end == uv


def test_centre_snap_leaves_the_end_free():
    # Drop OverlayPoint O so the plus is KIND_CENTRE (QA2 r1548).
    uv = (0.0102, 0.0301)
    target = snap_target_at(
        uv, _entities(CIRCLE, drop_points=('O',)), px_per_m=PX_PER_M)
    assert target is not None and target.kind == KIND_CENTRE
    stroke, text = _arc(
        CIRCLE, (0.020, 0.0), uv, drop_points=('O',))
    assert stroke.snap_kinds == ()
    assert stroke.snap_names == ()
    assert '.end, O))' not in text
    assert stroke.end == uv


def test_on_curve_snap_leaves_the_end_free():
    uv = (0.015, 0.0102)
    target = snap_target_at(
        uv, _entities(RAILS), px_per_m=FINE_PX_PER_M)
    assert target is not None and target.kind == KIND_ON_CURVE
    stroke, text = _arc(
        RAILS, (0.020, 0.0), uv, px_per_m=FINE_PX_PER_M)
    assert stroke.snap_kinds == ()
    assert stroke.snap_names == ()
    assert '.end, ' not in text
    assert stroke.end == uv
