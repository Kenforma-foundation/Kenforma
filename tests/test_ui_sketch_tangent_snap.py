"""
Tangent inference on top of phase-B point snap and H/V (#2921).

No Qt for the maths and write path. A line that starts at an arc
or circle endpoint and stays within :data:`HV_SNAP_ANGLE_DEG` of
the continuation tangent snaps onto that ray and writes
``sk.tangent``. Point snap still wins; Ctrl or snap-off writes no
constraint. The viewport ``_snap_uv`` path is exercised through
the #3543 AST-host extract.
"""

from __future__ import annotations

import ast
import inspect
import math
import textwrap
from pathlib import Path

import pytest

from kenforma.ui.sketch_constraint import OverlayCircle, OverlayLine, overlay_entities
from kenforma.ui.sketch_draw import SketchStroke
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_snap import (
    HV_SNAP_ANGLE_DEG, KIND_POINT, KIND_TANGENT, KIND_VERTICAL,
    SNAP_HIT_PX, TANGENT_ANGLE_ONLY_PX,
    _point_name_for, _start_curve, apply_snapped_stroke, apply_spans,
    link_not_added_status, pointer_snap, snap_status, snap_target_at,
    snap_target_from_dot, tangent_kind, tangent_snap,
)
from kenforma.ui.sketch_entity_feedback import feedback_dots


SOURCE = '''\
from kenforma.units import degree, mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    O = sk.point(0.0 * mm, 0.0 * mm, name='O')
    A1 = sk.arc(O, 20.0 * mm, 0.0 * degree, 90.0 * degree, name='A1')
    P = sk.point(20.0 * mm, 30.0 * mm, name='P')
    return sk
'''

CIRCLE_SOURCE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    O = sk.point(0.0 * mm, 0.0 * mm, name='O')
    C1 = sk.circle(O, 20.0 * mm, name='C1')
    return sk
'''

PX = 1000.0
# G1-smooth at the START of the 0→90° SOURCE arc (east): −Y, away from
# the arc. +Y is the 0° cusp (the direction the arc itself leaves).
CONTINUATION = (0.0, -1.0)
CUSP = (0.0, 1.0)


def _xy():
    return place_on_standard('xy')


def _entities(source=SOURCE):
    got = overlay_entities(source, _xy())
    assert not hasattr(got, 'message')
    return got


def _named(entities, cls, name):
    return next(
        item for item in entities
        if isinstance(item, cls) and item.name == name)


def _arc_end(arc, role: str):
    for dot in feedback_dots(arc):
        if dot.role == role:
            return tuple(dot.uv)
    raise AssertionError(f'arc has no {role} mark')


def _along_tangent(start, angle_from_tangent_deg, length=0.040, *,
                   tangent=CONTINUATION):
    """``start`` plus ``length`` at ``angle_from_tangent_deg`` from ``tangent``."""
    tx, ty = tangent
    rad = math.radians(angle_from_tangent_deg)
    ux = tx * math.cos(rad) - ty * math.sin(rad)
    uy = tx * math.sin(rad) + ty * math.cos(rad)
    return (start[0] + length * ux, start[1] + length * uy)


def _assert_run_clean(source):
    from kenforma.runner import KenformaRunner
    from kenforma.solver import (
        ConstraintSystemStatus, diagnose_sketch, redundant_constraints,
    )
    from kenforma.units import execute_kenforma_source

    result = KenformaRunner().run_source(source)
    assert result.success
    assert result.errors == []
    sketch = execute_kenforma_source(source)['profile']()
    assert diagnose_sketch(sketch) is not ConstraintSystemStatus.OVERCONSTRAINED
    assert redundant_constraints(sketch) == ()
    return sketch


def _viewport_snap_uv():
    """The real ``KenformaViewport._snap_uv``, without importing Qt."""
    path = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui' / 'viewport.py'
    source = path.read_text(encoding='utf-8')
    tree = ast.parse(source)
    for node in tree.body:
        if not isinstance(node, ast.ClassDef) or node.name != 'KenformaViewport':
            continue
        for item in node.body:
            if isinstance(item, ast.FunctionDef) and item.name == '_snap_uv':
                text = ast.get_source_segment(source, item)
                assert text is not None
                ns = {}
                exec(textwrap.dedent(text), ns)
                return ns['_snap_uv']
    raise AssertionError('KenformaViewport._snap_uv not found')


class _SnapViewport:
    """Host for the extracted viewport snap — same attributes, no Qt."""

    _snap_uv = None

    def __init__(self, entities, start_target=None, px_per_m=PX):
        self._overlay_entities = tuple(entities)
        self._snap_start_target = start_target
        self.sketch_snap = True
        self._draw_session = None
        self._entity_hover = None
        self._px = px_per_m
        self.lock = None
        self.hover = None
        self.hv = None

    @property
    def overlay_entities(self):
        return self._overlay_entities

    def _sketch_px_per_m(self, uv):
        return self._px

    def _allow_on_curve_snap(self, start_uv=None):
        return start_uv is not None

    def _set_snap_lock(self, target):
        self.lock = target

    def _set_entity_hover(self, hover):
        self.hover = hover

    def _entity_hover_select_state(self):
        return False

    def _apply_entity_hover_cursor(self, hover):
        return None

    def _set_hv_inference(self, kind):
        self.hv = kind


class TestTangentMaths:

    def setup_method(self):
        self.entities = _entities()
        self.arc = _named(self.entities, OverlayCircle, 'A1')
        self.start_uv = _arc_end(self.arc, 'start')
        self.start = snap_target_at(
            self.start_uv, self.entities, px_per_m=PX)

    def test_start_target_carries_the_source_arc(self):
        assert self.start is not None
        assert self.start.kind in ('endpoint', KIND_POINT)
        assert isinstance(self.start.entity, OverlayCircle)
        assert self.start.entity.name == 'A1'
        assert self.start.uv == self.start_uv
        assert self.start.point_name == 'A1.start'

    def test_pointer_snap_takes_start_target_as_a_defaulted_keyword(self):
        params = inspect.signature(pointer_snap).parameters
        assert 'start_target' in params
        param = params['start_target']
        assert param.default is None
        assert param.kind is inspect.Parameter.KEYWORD_ONLY

    def test_tolerance_matches_hv(self):
        assert HV_SNAP_ANGLE_DEG == 3.0
        assert SNAP_HIT_PX == 8.0
        assert TANGENT_ANGLE_ONLY_PX == pytest_approx_153()

    def test_exactly_tangent_snaps(self):
        end = (self.start_uv[0], self.start_uv[1] - 0.040)
        got = tangent_snap(self.start, self.start_uv, end, PX)
        assert got is not None
        assert got.kind == KIND_TANGENT
        assert tangent_kind(got) == KIND_TANGENT
        assert got.badge == 'T'
        assert got.entity is self.arc or got.entity.name == 'A1'
        assert got.uv[0] == self.start_uv[0]
        assert abs(got.uv[1] - end[1]) <= 1e-12
        assert got.uv[1] < self.start_uv[1]

    def test_inside_tolerance_projects_onto_the_tangent_ray(self):
        end = _along_tangent(self.start_uv, 2.0)
        got = tangent_snap(self.start, self.start_uv, end, PX)
        assert got is not None
        assert got.kind == KIND_TANGENT
        assert abs(got.uv[0] - self.start_uv[0]) <= 1e-12
        assert got.uv[1] < self.start_uv[1]

    def test_on_tolerance_snaps(self):
        end = _along_tangent(self.start_uv, HV_SNAP_ANGLE_DEG)
        got = tangent_snap(self.start, self.start_uv, end, PX)
        assert got is not None
        assert got.kind == KIND_TANGENT

    def test_outside_tolerance_does_not_snap(self):
        end = _along_tangent(self.start_uv, HV_SNAP_ANGLE_DEG + 1.0)
        assert tangent_snap(self.start, self.start_uv, end, PX) is None

    def test_no_start_target_does_not_snap(self):
        end = (self.start_uv[0], self.start_uv[1] + 0.040)
        assert tangent_snap(None, self.start_uv, end, PX) is None

    def test_zero_length_does_not_snap(self):
        assert tangent_snap(
            self.start, self.start_uv, self.start_uv, PX) is None

    def test_backwards_along_the_tangent_does_not_snap(self):
        # +Y at the start is the 0° cusp (the arc's own leave).
        reverse = (self.start_uv[0], self.start_uv[1] + 0.040)
        assert tangent_snap(self.start, self.start_uv, reverse, PX) is None
        off = _along_tangent(
            self.start_uv, 1.0, length=0.040, tangent=CUSP)
        assert tangent_snap(self.start, self.start_uv, off, PX) is None


@pytest.mark.parametrize('role,sweep_deg', [
    ('start', 90.0),
    ('end', 90.0),
    ('start', -90.0),
    ('end', -90.0),
])
def test_smooth_direction_snaps_and_cusp_does_not(role, sweep_deg):
    """Fails on 0d30e56d: that tip used CCW at both ends."""
    sweep = math.radians(sweep_deg)
    arc = OverlayCircle(
        name='A1', center_name='O', radius=0.020,
        center_uv=(0.0, 0.0), kind='arc',
        start_angle=0.0, sweep_angle=sweep,
    )
    contact = _arc_end(arc, role)
    start = None
    for dot in feedback_dots(arc):
        if dot.role == role:
            start = snap_target_from_dot(dot, arc)
            break
    assert start is not None
    ux = contact[0] / 0.020
    uy = contact[1] / 0.020
    smooth, cusp = _smooth_and_cusp(role, sweep, ux, uy)
    along_smooth = _along_tangent(contact, 0.0, length=0.040, tangent=smooth)
    along_cusp = _along_tangent(contact, 0.0, length=0.040, tangent=cusp)
    got = tangent_snap(start, contact, along_smooth, PX)
    assert got is not None
    assert got.kind == KIND_TANGENT
    assert tangent_snap(start, contact, along_cusp, PX) is None


def pytest_approx_153():
    expected = SNAP_HIT_PX / math.tan(math.radians(HV_SNAP_ANGLE_DEG))
    assert abs(expected - 153.0) < 1.0
    return expected


def _grounded_solve(source):
    """Fix O and R=20 mm at θ=0, poke the free end 2 mm in x, and solve.

    The contact is held at the authored start so the system is
    well-posed. ``sk.tangent`` is then the residual that restores
    a vertical line; without it the poke stays.

    The start position is read through StartPin. The solver does
    not register a coordinate under the derived arc-end name
    (``A1.start``), so that key KeyErrors on a clean run.
    """
    from kenforma.solver import ConstraintSolver, SolveMethod, SolverConfig
    from kenforma.units import execute_kenforma_source, mm

    sketch = execute_kenforma_source(source)['profile']()
    arc = sketch._arcs['A1']
    pin = sketch.point(20.0 * mm, 0.0 * mm, name='StartPin')
    sketch.constrain(
        sketch.fixed_point(sketch._points['O']),
        sketch.fixed_point(pin),
        sketch.radius(arc) == 20.0 * mm,
        sketch.coincident(arc.start, pin),
    )
    line = next(
        ln for ln in sketch._lines.values()
        if ln.start is arc.start or ln.end is arc.start)
    free = line.end if line.start is arc.start else line.start
    free._x_si += 0.002
    result = ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS, tol=1e-6, max_iter=3000,
        verbose=False, sympy_simplify=True,
    )).solve(sketch)
    assert result.converged, result.summary()
    return result, pin.name, free.name


def _line_is_vertical(result, start_name, free_name, *, tol=1e-6) -> bool:
    sx, sy = result.positions[start_name]
    fx, fy = result.positions[free_name]
    dx, dy = fx - sx, fy - sy
    length = math.hypot(dx, dy)
    if length <= 1e-15:
        return False
    return abs(dx / length) <= tol and abs(abs(dy / length) - 1.0) <= tol


def _assert_start_and_vertical_tangent(result, start_name, free_name) -> None:
    # SOURCE: O at the origin, R = 20 mm, start angle 0.
    expected = (
        0.0 + 0.020 * math.cos(0.0),
        0.0 + 0.020 * math.sin(0.0),
    )
    sx, sy = result.positions[start_name]
    assert abs(sx - expected[0]) <= 1e-6
    assert abs(sy - expected[1]) <= 1e-6
    assert _line_is_vertical(result, start_name, free_name)


def _smooth_and_cusp(role: str, sweep: float, ux: float, uy: float):
    """G1-smooth unit tangent and the 0° cusp, matching the product rule."""
    ccw = (-uy, ux)
    sign = 1.0 if sweep > 0.0 else -1.0
    end_t = (sign * ccw[0], sign * ccw[1])
    smooth = (-end_t[0], -end_t[1]) if role == 'start' else end_t
    cusp = (-smooth[0], -smooth[1])
    return smooth, cusp


class TestWindow:

    def setup_method(self):
        self.entities = _entities()
        self.arc = _named(self.entities, OverlayCircle, 'A1')
        self.start_uv = _arc_end(self.arc, 'start')
        self.start = snap_target_at(
            self.start_uv, self.entities, px_per_m=PX)

    def test_short_line_at_1000_px_still_uses_the_eight_px_band(self):
        # 40 mm × 1000 px/m = 40 px < 153. 8.5 px off is ~12°, no snap.
        end = (self.start_uv[0] + 8.5 / 1000.0, self.start_uv[1] - 0.040)
        assert tangent_snap(self.start, self.start_uv, end, 1000.0) is None
        inside = _along_tangent(self.start_uv, 2.9, length=0.040)
        got = tangent_snap(self.start, self.start_uv, inside, 1000.0)
        assert got is not None

    def test_forty_mm_at_4000_px_uses_the_angle_alone(self):
        # 40 mm × 4000 px/m = 160 px > 153. 2.9° is ~8.1 px, old 8 px reject.
        end = _along_tangent(self.start_uv, 2.9, length=0.040)
        offset_px = abs(end[0] - self.start_uv[0]) * 4000.0
        assert offset_px > SNAP_HIT_PX
        got = tangent_snap(self.start, self.start_uv, end, 4000.0)
        assert got is not None
        assert got.kind == KIND_TANGENT

    def test_two_hundred_mm_at_1000_px_uses_the_angle_alone(self):
        # 200 mm × 1000 px/m = 200 px > 153. 2.9° is ~10 px.
        end = _along_tangent(self.start_uv, 2.9, length=0.200)
        offset_px = abs(end[0] - self.start_uv[0]) * 1000.0
        assert offset_px > SNAP_HIT_PX
        got = tangent_snap(self.start, self.start_uv, end, 1000.0)
        assert got is not None
        assert got.kind == KIND_TANGENT

    def test_two_hundred_mm_at_4000_px_uses_the_angle_alone(self):
        end = _along_tangent(self.start_uv, 2.9, length=0.200)
        got = tangent_snap(self.start, self.start_uv, end, 4000.0)
        assert got is not None
        assert got.kind == KIND_TANGENT
        miss = _along_tangent(self.start_uv, 4.0, length=0.200)
        assert tangent_snap(self.start, self.start_uv, miss, 4000.0) is None


class TestPointerPrecedence:

    def setup_method(self):
        self.entities = _entities()
        self.arc = _named(self.entities, OverlayCircle, 'A1')
        self.start_uv = _arc_end(self.arc, 'start')
        self.start = snap_target_at(
            self.start_uv, self.entities, px_per_m=PX)

    def test_point_snap_wins_over_tangent(self):
        cursor = (0.020, 0.030)
        snapped, target = pointer_snap(
            cursor, self.entities, start_uv=self.start_uv,
            start_target=self.start, px_per_m=PX)
        assert target is not None
        assert target.kind == KIND_POINT
        assert target.point_name == 'P'
        assert snapped == (0.020, 0.030)

    def test_tangent_wins_over_hv(self):
        cursor = _along_tangent(self.start_uv, 2.0, length=0.040)
        snapped, target = pointer_snap(
            cursor, self.entities, start_uv=self.start_uv,
            start_target=self.start, px_per_m=PX)
        assert target is not None
        assert target.kind == KIND_TANGENT
        assert target.kind != KIND_VERTICAL
        assert tangent_kind(target) == KIND_TANGENT
        without, plain = pointer_snap(
            cursor, self.entities, start_uv=self.start_uv,
            start_target=None, px_per_m=PX)
        assert plain is not None
        assert plain.kind == KIND_VERTICAL

    def test_ctrl_skips_point_and_tangent(self):
        cursor = _along_tangent(self.start_uv, 1.0)
        snapped, target = pointer_snap(
            cursor, self.entities, start_uv=self.start_uv,
            start_target=self.start, skip=True, px_per_m=PX)
        assert target is None
        assert snapped == cursor

    def test_snap_off_skips_point_and_tangent(self):
        cursor = _along_tangent(self.start_uv, 1.0)
        snapped, target = pointer_snap(
            cursor, self.entities, start_uv=self.start_uv,
            start_target=self.start, snap_on=False, px_per_m=PX)
        assert target is None
        assert snapped == cursor

    def test_tangent_when_no_point_is_near(self):
        cursor = _along_tangent(self.start_uv, 2.0, length=0.040)
        snapped, target = pointer_snap(
            cursor, self.entities, start_uv=self.start_uv,
            start_target=self.start, px_per_m=PX)
        assert target is not None
        assert target.kind == KIND_TANGENT
        assert abs(snapped[0] - self.start_uv[0]) <= 1e-12

    def test_no_start_target_means_no_tangent(self):
        cursor = _along_tangent(self.start_uv, 2.0, length=0.015)
        snapped, target = pointer_snap(
            cursor, self.entities, start_uv=self.start_uv,
            start_target=None, px_per_m=PX)
        assert tangent_kind(target) is None

    def test_backwards_pointer_does_not_snap_tangent(self):
        cursor = (self.start_uv[0], self.start_uv[1] + 0.040)
        snapped, target = pointer_snap(
            cursor, self.entities, start_uv=self.start_uv,
            start_target=self.start, px_per_m=PX)
        assert tangent_kind(target) is None


class TestStatus:

    def setup_method(self):
        self.entities = _entities()
        self.arc = _named(self.entities, OverlayCircle, 'A1')
        self.start_uv = _arc_end(self.arc, 'start')
        self.start = snap_target_at(
            self.start_uv, self.entities, px_per_m=PX)

    def test_live_status_is_tangent_to_the_arc(self):
        end = _along_tangent(self.start_uv, 2.0)
        target = tangent_snap(self.start, self.start_uv, end, PX)
        assert snap_status(target) == 'Tangent to A1'

    def test_commit_summary_names_the_arc(self):
        end = _along_tangent(self.start_uv, 2.0)
        target = tangent_snap(self.start, self.start_uv, end, PX)
        stroke = SketchStroke('line', self.start_uv, target.uv)
        got = apply_snapped_stroke(
            SOURCE, _xy(), stroke, self.start, target, link=True)
        assert isinstance(got, SourceEdit), got
        assert got.summary == 'Drew a line on XY — tangent to A1.'

    def test_failed_write_says_t_not_added(self):
        end = _along_tangent(self.start_uv, 2.0)
        target = tangent_snap(self.start, self.start_uv, end, PX)
        assert link_not_added_status(
            'Drew a line on XY.', 'over-defined', target
            ) == 'Drew a line on XY — T not added: over-defined'


class TestWrites:

    def setup_method(self):
        self.entities = _entities()
        self.arc = _named(self.entities, OverlayCircle, 'A1')
        self.start_uv = _arc_end(self.arc, 'start')
        self.start = snap_target_at(
            self.start_uv, self.entities, px_per_m=PX)

    def test_near_tangent_commit_writes_sk_tangent(self):
        end = _along_tangent(self.start_uv, 2.0)
        snapped, target = pointer_snap(
            end, self.entities, start_uv=self.start_uv,
            start_target=self.start, px_per_m=PX)
        assert target is not None
        assert target.kind == KIND_TANGENT
        stroke = SketchStroke('line', self.start_uv, snapped)
        got = apply_snapped_stroke(
            SOURCE, _xy(), stroke, self.start, target, link=True)
        assert isinstance(got, SourceEdit), got
        assert apply_spans(SOURCE, got.edits) == got.text
        assert 'line = sk.line(' in got.text
        assert 'sk.line(A1.start,' in got.text
        assert 'sk.constrain(sk.tangent(line, A1))' in got.text
        assert "name='line'" not in got.text
        assert 'sk.line(O,' not in got.text
        _assert_run_clean(got.text)

    def test_start_stays_on_the_arc_end_after_a_solve(self):
        end = _along_tangent(self.start_uv, 1.0, length=0.040)
        target = tangent_snap(self.start, self.start_uv, end, PX)
        stroke = SketchStroke('line', self.start_uv, target.uv)
        got = apply_snapped_stroke(
            SOURCE, _xy(), stroke, self.start, target, link=True)
        assert isinstance(got, SourceEdit), got
        assert 'sk.constrain(sk.tangent(line, A1))' in got.text
        result, start_name, free_name = _grounded_solve(got.text)
        _assert_start_and_vertical_tangent(result, start_name, free_name)
        # Same object as the arc end is not enough: without
        # sk.tangent the poked free end stays off-axis and this
        # ±(0, 1) check fails.
        stripped = got.text.replace(
            '    sk.constrain(sk.tangent(line, A1))\n', '')
        assert 'sk.tangent' not in stripped
        bare, _, bare_free = _grounded_solve(stripped)
        assert not _line_is_vertical(
            bare, start_name, bare_free), (
            'without sk.tangent the poked line must not be ±(0, 1)')

    def test_off_tangent_writes_no_constraint(self):
        end = _along_tangent(self.start_uv, HV_SNAP_ANGLE_DEG + 1.0)
        snapped, target = pointer_snap(
            end, self.entities, start_uv=self.start_uv,
            start_target=self.start, px_per_m=PX)
        assert tangent_kind(target) is None
        stroke = SketchStroke('line', self.start_uv, snapped)
        got = apply_snapped_stroke(
            SOURCE, _xy(), stroke, self.start, target, link=True)
        assert isinstance(got, SourceEdit), got
        body = got.text.split('def profile')[1]
        assert 'sk.constrain(sk.tangent' not in body

    def test_ctrl_writes_no_constraint(self):
        end = _along_tangent(self.start_uv, 2.0)
        target = tangent_snap(self.start, self.start_uv, end, PX)
        assert target is not None
        stroke = SketchStroke('line', self.start_uv, target.uv)
        got = apply_snapped_stroke(
            SOURCE, _xy(), stroke, self.start, target, link=False)
        assert isinstance(got, SourceEdit), got
        body = got.text.split('def profile')[1]
        assert 'sk.constrain(sk.tangent' not in body
        assert 'sk.constrain(sk.horizontal' not in body
        assert 'sk.constrain(sk.vertical' not in body

    def test_point_snap_does_not_write_tangent(self):
        target = snap_target_at((0.020, 0.030), self.entities, px_per_m=PX)
        assert target is not None
        assert target.kind == KIND_POINT
        assert target.point_name == 'P'
        stroke = SketchStroke('line', self.start_uv, target.uv)
        got = apply_snapped_stroke(
            SOURCE, _xy(), stroke, self.start, target, link=True)
        assert isinstance(got, SourceEdit), got
        assert 'sk.constrain(sk.tangent' not in got.text
        assert 'sk.line(A1.start, P)' in got.text

    def test_dedupes_curve_line_order(self):
        from kenforma.ui.sketch_emit import _parse
        from kenforma.ui.sketch_snap import _has_tangent_constraint

        end = _along_tangent(self.start_uv, 1.0)
        target = tangent_snap(self.start, self.start_uv, end, PX)
        stroke = SketchStroke('line', self.start_uv, target.uv)
        first = apply_snapped_stroke(
            SOURCE, _xy(), stroke, self.start, target, link=True)
        assert isinstance(first, SourceEdit), first
        flipped = first.text.replace(
            'sk.constrain(sk.tangent(line, A1))',
            'sk.constrain(sk.tangent(A1, line))',
        )
        assert 'sk.tangent(A1, line)' in flipped
        tree = _parse(flipped)
        func = next(
            node for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == 'profile')
        assert _has_tangent_constraint(func, 'line', 'A1') is True
        assert _has_tangent_constraint(func, 'A1', 'line') is True

    def test_chained_start_from_a_tangent_joined_end_offers_tangent(self):
        end = _along_tangent(self.start_uv, 1.0, length=0.040)
        target = tangent_snap(self.start, self.start_uv, end, PX)
        stroke = SketchStroke('line', self.start_uv, target.uv)
        first = apply_snapped_stroke(
            SOURCE, _xy(), stroke, self.start, target, link=True)
        entities = _entities(first.text)
        start = snap_target_at(self.start_uv, entities, px_per_m=PX)
        assert start is not None
        cursor = _along_tangent(self.start_uv, 2.0, length=0.080)
        snapped, again = pointer_snap(
            cursor, entities, start_uv=self.start_uv,
            start_target=start, px_per_m=PX)
        assert again is not None
        assert again.kind == KIND_TANGENT

    def test_chained_second_tangent_goes_through_start_curve(self):
        end = _along_tangent(self.start_uv, 1.0, length=0.040)
        target = tangent_snap(self.start, self.start_uv, end, PX)
        stroke = SketchStroke('line', self.start_uv, target.uv)
        first = apply_snapped_stroke(
            SOURCE, _xy(), stroke, self.start, target, link=True)
        entities = _entities(first.text)
        from kenforma.ui.sketch_snap import SnapTarget
        line = next(item for item in entities if isinstance(item, OverlayLine))
        start = SnapTarget(
            kind='endpoint', uv=self.start_uv, role='start',
            entity=line, point_name=getattr(line, 'start_name', ''))
        assert not isinstance(start.entity, OverlayCircle)
        curve = _start_curve(start, entities, px_per_m=PX)
        assert curve is not None
        assert curve.name == 'A1'
        cursor = _along_tangent(self.start_uv, 2.0, length=0.080)
        got = tangent_snap(
            start, self.start_uv, cursor, PX, entities=entities)
        assert got is not None
        assert got.kind == KIND_TANGENT


class TestCircle:

    def test_a_near_tangent_from_a_circle_snaps_and_writes(self):
        entities = _entities(CIRCLE_SOURCE)
        circle = _named(entities, OverlayCircle, 'C1')
        start_uv = (0.020, 0.0)
        start = snap_target_at(
            start_uv, entities, px_per_m=PX, allow_on_curve=True)
        assert start is not None
        assert start.entity is circle or start.entity.name == 'C1'
        end = _along_tangent(start_uv, 2.0, length=0.040)
        snapped, target = pointer_snap(
            end, entities, start_uv=start_uv, start_target=start,
            px_per_m=PX, allow_on_curve=True)
        assert target is not None
        assert target.kind == KIND_TANGENT
        assert snap_status(target) == 'Tangent to C1'
        stroke = SketchStroke('line', start_uv, snapped)
        got = apply_snapped_stroke(
            CIRCLE_SOURCE, _xy(), stroke, None, target, link=True)
        assert isinstance(got, SourceEdit), got
        assert 'sk.constrain(sk.tangent(line, C1))' in got.text
        assert got.summary == 'Drew a line on XY — tangent to C1.'
        _assert_run_clean(got.text)
        # Both directions on a circle.
        other = _along_tangent(
            start_uv, 2.0, length=0.040, tangent=CUSP)
        snapped_b, both = pointer_snap(
            other, entities, start_uv=start_uv, start_target=start,
            px_per_m=PX, allow_on_curve=True)
        assert both is not None
        assert both.kind == KIND_TANGENT


class TestNits:

    def test_circle_start_end_role_name_is_empty(self):
        circle = OverlayCircle(
            name='C1', center_name='O', radius=0.020, kind='circle')
        assert _point_name_for(circle, 'start') == ''
        assert _point_name_for(circle, 'end') == ''
        assert _point_name_for(circle, 'centre') == 'O'

    def test_on_circle_uses_snap_tolerance_not_a_metre_eps(self):
        entities = _entities(CIRCLE_SOURCE)
        circle = _named(entities, OverlayCircle, 'C1')
        line = OverlayLine(
            'L1', 'A', 'B',
            start_uv=(0.020 + 4e-3, 0.0),
            end_uv=(0.040, 0.0),
        )
        start = snap_target_from_dot(
            feedback_dots(line)[0], line)
        # 4 mm = 4 px at 1000 px/m, inside the 8 px snap hit.
        got = _start_curve(start, (circle, line), px_per_m=1000.0)
        assert got is circle
        far = OverlayLine(
            'L2', 'C', 'D',
            start_uv=(0.020 + 20e-3, 0.0),
            end_uv=(0.060, 0.0),
        )
        missed = _start_curve(
            snap_target_from_dot(feedback_dots(far)[0], far),
            (circle, far), px_per_m=1000.0)
        assert missed is None

    def test_ctrl_skip_drag_clears_snap_start_target(self):
        src = Path(__file__).resolve().parents[1].joinpath(
            'kenforma', 'ui', 'viewport.py').read_text(encoding='utf-8')
        assert 'if skip:\n                self._snap_start_target = None' in src


class TestViewportPath:

    def test_viewport_snap_uv_passes_start_target(self):
        src = Path(__file__).resolve().parents[1].joinpath(
            'kenforma', 'ui', 'viewport.py').read_text(encoding='utf-8')
        assert 'start_target=self._snap_start_target' in src

    def test_a_drag_from_an_arc_end_shows_t_and_writes_sk_tangent(self):
        _SnapViewport._snap_uv = _viewport_snap_uv()
        entities = _entities()
        arc = _named(entities, OverlayCircle, 'A1')
        start_uv = _arc_end(arc, 'start')
        start = snap_target_at(start_uv, entities, px_per_m=PX)
        host = _SnapViewport(entities, start_target=start)
        cursor = _along_tangent(start_uv, 2.0, length=0.040)
        snapped, target = host._snap_uv(cursor, start_uv=start_uv)
        assert target is not None
        assert target.kind == KIND_TANGENT
        assert target.badge == 'T'
        assert host.lock is target
        assert getattr(host.hover, 'status', '') == 'Tangent to A1'
        stroke = SketchStroke('line', start_uv, snapped)
        got = apply_snapped_stroke(
            SOURCE, _xy(), stroke, start, target, link=True)
        assert isinstance(got, SourceEdit), got
        assert 'sk.constrain(sk.tangent(line, A1))' in got.text
        assert got.summary == 'Drew a line on XY — tangent to A1.'
