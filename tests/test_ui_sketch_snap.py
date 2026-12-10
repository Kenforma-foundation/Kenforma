"""
Sketch snap (#2921): phase B plus phase C.

Hit-test, source spans, over-define, and the S / Ctrl contract.
Intersection (line×line, line×arc, line×circle, arc/circle×arc/circle)
and on-curve write ``sk.on_curve``. No Qt. The window half is
``tests/test_ui_sketch_snap_wiring.py``.
"""

from __future__ import annotations

from kenforma.ui.sketch_constraint import (
    OverlayCircle, OverlayLine, OverlayPoint, overlay_entities,
)
from kenforma.ui.sketch_draw import SketchStroke
from kenforma.ui.sketch_emit import SourceEdit, apply_stroke
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_snap import (
    KIND_CENTRE, KIND_ENDPOINT, KIND_INTERSECTION, KIND_MIDPOINT,
    KIND_ON_CURVE, KIND_ORIGIN, KIND_POINT,
    LINK_BUDGET_S, SNAP_HIT_PX, SNAP_OFF_CHIP, SNAP_OFF_STATUS,
    SNAP_OVERDEFINE_STATUS, SNAP_PENDING_CHIP, SNAP_SKIP_MODIFIER,
    SKETCH_SNAP_SETTING, UNBOUND_CURVE_STATUS,
    EndpointDrag, LinkCheck, SnapTarget, apply_endpoint_drag, apply_snapped_stroke,
    apply_spans, check_snap_link, pointer_snap, set_link_check,
    snap_hover, snap_status, snap_target_at,
)
from kenforma.ui.sketch_entity_feedback import (
    DEFAULT_PX_PER_M, entity_hover_at, snap_indicator_kind,
)


ONE_LINE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    return sk
profile()
'''

OVERDEFINED = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    sk.constrain(sk.coincident(A, sk.origin))
    sk.constrain(sk.coincident(A, sk.origin))
    return sk
profile()
'''

SHADOW = '''\
from kenforma.units import mm
from kenforma.part import Part

C = 40.0 * mm
part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    return sk
profile()
'''

SOURCE = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(5.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    O = sk.point(20.0 * mm, 15.0 * mm, name='O')
    C1 = sk.circle(O, 5.0 * mm, name='C1')
    return sk
'''

UNNAMED = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    sk.line(A, B)
    return sk
'''

CROSS = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 10.0 * mm, name='A')
    B = sk.point(40.0 * mm, 10.0 * mm, name='B')
    C = sk.point(15.0 * mm, 0.0 * mm, name='C')
    D = sk.point(15.0 * mm, 35.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(C, D, name='L2')
    O = sk.point(32.0 * mm, 32.0 * mm, name='O')
    C1 = sk.circle(O, 5.0 * mm, name='C1')
    P = sk.point(-10.0 * mm, 20.0 * mm, name='P')
    A1 = sk.arc(P, 8.0 * mm, 0.0 * degree, 90.0 * degree, name='A1')
    return sk
'''

UNNAMED_CROSS = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 10.0 * mm, name='A')
    B = sk.point(40.0 * mm, 10.0 * mm, name='B')
    C = sk.point(15.0 * mm, 0.0 * mm, name='C')
    D = sk.point(15.0 * mm, 35.0 * mm, name='D')
    sk.line(A, B)
    sk.line(C, D)
    return sk
'''

CROSS_WITH_POINT = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 10.0 * mm, name='A')
    B = sk.point(40.0 * mm, 10.0 * mm, name='B')
    C = sk.point(15.0 * mm, 0.0 * mm, name='C')
    D = sk.point(15.0 * mm, 35.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(C, D, name='L2')
    Q = sk.point(15.0 * mm, 10.0 * mm, name='Q')
    return sk
'''

LINE_CIRCLE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 10.0 * mm, name='A')
    B = sk.point(60.0 * mm, 10.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    O = sk.point(30.0 * mm, 10.0 * mm, name='O')
    C1 = sk.circle(O, 12.0 * mm, name='C1')
    P = sk.point(0.0 * mm, 30.0 * mm, name='P')
    Q = sk.point(10.0 * mm, 30.0 * mm, name='Q')
    L2 = sk.line(P, Q, name='L2')
    return sk
'''

LINE_CIRCLE_WITH_POINT = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 10.0 * mm, name='A')
    B = sk.point(60.0 * mm, 10.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    O = sk.point(30.0 * mm, 10.0 * mm, name='O')
    C1 = sk.circle(O, 12.0 * mm, name='C1')
    R = sk.point(18.0 * mm, 10.0 * mm, name='R')
    return sk
'''

UNNAMED_LINE_CIRCLE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 10.0 * mm, name='A')
    B = sk.point(60.0 * mm, 10.0 * mm, name='B')
    sk.line(A, B)
    O = sk.point(30.0 * mm, 10.0 * mm, name='O')
    sk.circle(O, 12.0 * mm)
    return sk
'''

LINE_ARC = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(-30.0 * mm, 14.0 * mm, name='A')
    B = sk.point(40.0 * mm, 14.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    P = sk.point(0.0 * mm, 0.0 * mm, name='P')
    A1 = sk.arc(P, 20.0 * mm, 0.0 * degree, 90.0 * degree, name='A1')
    return sk
'''

LINE_ON_CIRCLE_END = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(10.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    O = sk.point(0.0 * mm, 0.0 * mm, name='O')
    C1 = sk.circle(O, 10.0 * mm, name='C1')
    return sk
'''

CIRCLE_CIRCLE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    O1 = sk.point(10.0 * mm, 20.0 * mm, name='O1')
    C1 = sk.circle(O1, 15.0 * mm, name='C1')
    O2 = sk.point(30.0 * mm, 20.0 * mm, name='O2')
    C2 = sk.circle(O2, 15.0 * mm, name='C2')
    return sk
'''

ARC_CIRCLE = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    O1 = sk.point(10.0 * mm, 20.0 * mm, name='O1')
    C1 = sk.circle(O1, 15.0 * mm, name='C1')
    O2 = sk.point(30.0 * mm, 20.0 * mm, name='O2')
    A2 = sk.arc(O2, 15.0 * mm, 90.0 * degree, 90.0 * degree, name='A2')
    return sk
'''

ARC_ARC = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    O1 = sk.point(10.0 * mm, 20.0 * mm, name='O1')
    A1 = sk.arc(O1, 15.0 * mm, 0.0 * degree, 90.0 * degree, name='A1')
    O2 = sk.point(30.0 * mm, 20.0 * mm, name='O2')
    A2 = sk.arc(O2, 15.0 * mm, 90.0 * degree, 90.0 * degree, name='A2')
    return sk
'''

PX = 1000.0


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


def _line_to(end):
    return SketchStroke('line', (0.010, 0.010), end)


class TestContract:

    def test_radius_is_eight_logical_pixels(self):
        assert SNAP_HIT_PX == 8.0
        assert SNAP_HIT_PX != DEFAULT_PX_PER_M

    def test_status_literals_and_the_skip_modifier(self):
        assert SNAP_OFF_STATUS == 'Snap off (S)'
        assert SNAP_OFF_CHIP == 'Snap off'
        assert SNAP_OVERDEFINE_STATUS == (
            'Snap not linked: it would over-define the sketch')
        assert SNAP_PENDING_CHIP == 'DOF pending'
        assert SNAP_SKIP_MODIFIER == 'Ctrl'
        assert SKETCH_SNAP_SETTING == 'sketchSnap'
        assert LINK_BUDGET_S == 0.200


class TestHitTest:

    def setup_method(self):
        self.entities = _entities()
        self.line = _named(self.entities, OverlayLine, 'L1')
        self.circle = _named(self.entities, OverlayCircle, 'C1')
        self.point = _named(self.entities, OverlayPoint, 'A')

    def test_an_endpoint_within_eight_px(self):
        near = (self.line.end_uv[0] + 0.007, self.line.end_uv[1])
        got = snap_target_at(near, self.entities, px_per_m=PX)
        assert got is not None
        # A named endpoint is a point, so it wins over the line mark.
        assert got.kind == KIND_POINT
        assert got.point_name == 'B'
        assert got.uv == self.line.end_uv

    def test_a_midpoint_click_lands_exactly(self):
        mid = (
            (self.line.start_uv[0] + self.line.end_uv[0]) * 0.5,
            (self.line.start_uv[1] + self.line.end_uv[1]) * 0.5,
        )
        near = (mid[0] + 0.007, mid[1])
        got = snap_target_at(near, self.entities, px_per_m=PX)
        assert got is not None
        assert got.kind == KIND_MIDPOINT
        assert abs(got.uv[0] - mid[0]) < 1e-9
        assert abs(got.uv[1] - mid[1]) < 1e-9

    def test_a_centre_reuses_the_named_point(self):
        got = snap_target_at(
            self.circle.center_uv, self.entities, px_per_m=PX)
        assert got is not None
        # A named centre point is a point, so it wins over the plus.
        assert got.kind == KIND_POINT
        assert got.point_name == 'O'
        assert 'center' not in got.point_name

    def test_the_origin(self):
        got = snap_target_at((0.001, 0.0), self.entities, px_per_m=PX)
        assert got is not None
        assert got.kind == KIND_ORIGIN
        assert got.uv == (0.0, 0.0)

    def test_a_sketch_point(self):
        got = snap_target_at(self.point.uv, (self.point,), px_per_m=PX)
        assert got is not None
        assert got.kind == KIND_POINT
        assert got.point_name == 'A'

    def test_priority_is_endpoint_then_centre_then_mid(self):
        # Mid and an endpoint cannot share a UV on this line. A point
        # on the origin wins over a centre that is not there.
        origin = snap_target_at((0.0, 0.0), self.entities, px_per_m=PX)
        assert origin.kind == KIND_ORIGIN

    def test_a_line_endpoint_without_a_named_point(self):
        got = snap_target_at(self.line.end_uv, (self.line,), px_per_m=PX)
        assert got is not None
        assert got.kind == KIND_ENDPOINT
        assert got.point_name == 'B'

    def test_nine_px_is_a_miss(self):
        miss = (self.line.end_uv[0] + 0.009, self.line.end_uv[1])
        assert snap_target_at(miss, (self.line,), px_per_m=PX) is None

    def test_the_hover_enlarges_the_same_mark(self):
        got = snap_target_at(self.line.end_uv, self.entities, px_per_m=PX)
        hover = snap_hover(got)
        assert hover is not None
        assert hover.badge == 'point'
        assert hover.dot.uv == got.uv


class TestWrites:

    def setup_method(self):
        self.entities = _entities()
        self.line = _named(self.entities, OverlayLine, 'L1')
        self.circle = _named(self.entities, OverlayCircle, 'C1')
        self.point = _named(self.entities, OverlayPoint, 'B')

    def _apply(self, source, start=None, end=None, *, link=True):
        stroke = _line_to(end.uv if end is not None else (0.030, 0.020))
        if start is not None:
            stroke = SketchStroke('line', start.uv, stroke.end)
        got = apply_snapped_stroke(
            source, _xy(), stroke, start, end, link=link)
        assert isinstance(got, SourceEdit), got
        assert got.edits
        assert apply_spans(source, got.edits) == got.text
        return got

    def test_endpoint_reuses_the_point(self):
        target = snap_target_at(self.line.end_uv, self.entities, px_per_m=PX)
        got = self._apply(SOURCE, start=target)
        assert 'sk.line(B, ' in got.text
        tail = got.text.split('sk.line(B, ', 1)[1].split('return sk')[0]
        assert 'sk.constrain' not in tail
        assert got.text.count('sk.constrain') == SOURCE.count('sk.constrain')

    def test_centre_reuses_the_named_centre(self):
        target = snap_target_at(
            self.circle.center_uv, self.entities, px_per_m=PX)
        got = self._apply(SOURCE, end=target)
        assert 'sk.line(C, O)' in got.text
        assert 'arc.center' not in got.text
        assert '.center' not in got.text.split('def profile')[1]

    def test_origin_writes_coincident(self):
        target = snap_target_at((0.0, 0.0), self.entities, px_per_m=PX)
        got = self._apply(SOURCE, end=target)
        assert 'sk.constrain(sk.coincident(' in got.text
        assert 'sk.origin)' in got.text

    def test_midpoint_writes_the_relation(self):
        mid = (
            (self.line.start_uv[0] + self.line.end_uv[0]) * 0.5,
            (self.line.start_uv[1] + self.line.end_uv[1]) * 0.5,
        )
        target = snap_target_at(mid, self.entities, px_per_m=PX)
        got = self._apply(SOURCE, end=target)
        assert 'sk.constrain(sk.midpoint(D, L1))' in got.text

    def test_one_block_before_return(self):
        target = snap_target_at(self.line.end_uv, self.entities, px_per_m=PX)
        got = self._apply(SOURCE, end=target)
        block = got.text.split('def profile(sk):', 1)[1]
        assert block.index('sk.line(') < block.index('return sk')

    def test_unnamed_line_gets_a_non_overlapping_naming_span(self):
        entities = _entities(UNNAMED)
        line = _named(entities, OverlayLine, '')
        mid = (
            (line.start_uv[0] + line.end_uv[0]) * 0.5,
            (line.start_uv[1] + line.end_uv[1]) * 0.5,
        )
        target = snap_target_at(mid, entities, px_per_m=PX)
        got = apply_snapped_stroke(
            UNNAMED, _xy(), _line_to(mid), None, target, link=True)
        assert isinstance(got, SourceEdit), got
        assert len(got.edits) >= 2
        starts = [edit[0] for edit in got.edits]
        assert starts == sorted(starts)
        for i, left in enumerate(got.edits):
            for right in got.edits[i + 1:]:
                assert left[1] <= right[0] or right[1] <= left[0]
        assert 'L0 = sk.line(A, B)' in got.text
        assert 'sk.constrain(sk.midpoint(' in got.text

    def test_unlinked_writes_snapped_coordinates_without_a_relation(self):
        target = snap_target_at(self.line.end_uv, self.entities, px_per_m=PX)
        got = self._apply(SOURCE, end=target, link=False)
        inserted = (
            "    C = sk.point(10.0 * mm, 10.0 * mm, name='C')\n"
            "    D = sk.point(40.0 * mm, 0.0 * mm, name='D')\n"
            "    line = sk.line(C, D)\n"
        )
        assert inserted in got.text
        assert 'line = sk.line(C, D)' in got.text
        assert 'sk.constrain' not in got.text.split('def profile')[1].replace(
            SOURCE.split('def profile')[1], '')
        assert 'sk.line(B,' not in got.text
        assert ', B)' not in got.text.split('def profile')[1]

    def test_new_line_name_skips_names_already_in_the_function(self):
        import ast
        from kenforma.ui.sketch_emit import _auto_names_in
        from kenforma.units import execute_kenforma_source
        source = SOURCE.replace(
            '    return sk',
            '    line = sk.line(A, B)\n'
            '    sk.constrain(sk.horizontal(line))\n'
            '    return sk')
        target = snap_target_at(self.line.end_uv, self.entities, px_per_m=PX)
        got = apply_snapped_stroke(
            source, _xy(), _line_to((0.030, 0.020)), None, target, link=True)
        assert 'line_2 = sk.line(' in got.text
        assert "name='line_2'" not in got.text
        assert 'sk.constrain(sk.horizontal(line))' in got.text
        assert 'sk.horizontal(line_2)' not in got.text
        tree = ast.parse(got.text)
        func = next(
            node for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == 'profile')
        autos = _auto_names_in(func)
        lineno = next(
            int(stmt.value.lineno)
            for stmt in func.body
            if isinstance(stmt, ast.Assign)
            and isinstance(stmt.targets[0], ast.Name)
            and stmt.targets[0].id == 'line_2')
        sketch = execute_kenforma_source(got.text)['profile']()
        live = sketch._lines[autos[lineno]]
        assert live.name == 'L2'

    def test_bare_rectangle_plus_snapped_hv_line_executes(self):
        from kenforma.runner import KenformaRunner
        from kenforma.ui.sketch_constraint import apply_constraint
        from kenforma.units import execute_kenforma_source
        from tests.test_ui_sketch_corner import BARE4, ISSUE_3143

        def _stroke_and_hv(source, name):
            got = apply_snapped_stroke(
                source, _xy(), SketchStroke('line', (0.010, 0.010), (0.030, 0.010)),
                None, None, link=True)
            assert isinstance(got, SourceEdit), got
            execute_kenforma_source(got.text)
            line = next(e for e in overlay_entities(got.text, _xy())
                        if isinstance(e, OverlayLine) and e.name == name)
            hv = apply_constraint(got.text, _xy(), 'horizontal', (line,))
            assert f'sk.horizontal({name})' in hv.text
            assert KenformaRunner()._check_sketch(
                execute_kenforma_source(hv.text)['profile']()).errors == []

        _stroke_and_hv(BARE4, 'line')
        _stroke_and_hv(ISSUE_3143, 'line')

    def test_one_undo_step_is_one_edit_object(self):
        target = snap_target_at(self.line.end_uv, self.entities, px_per_m=PX)
        got = self._apply(SOURCE, end=target)
        assert isinstance(got.edits, tuple)
        assert got.edits

    def test_endpoint_drag_reuses_the_point(self):
        target = snap_target_at(
            self.circle.center_uv, self.entities, px_per_m=PX)
        drag = EndpointDrag(
            line=self.line, role='end', point_name='B',
            from_uv=self.line.end_uv, target=target)
        got = apply_endpoint_drag(SOURCE, _xy(), drag, link=True)
        assert isinstance(got, SourceEdit), got
        assert got.edits
        assert apply_spans(SOURCE, got.edits) == got.text
        # O is assigned after L1; rewriting sk.line(A, O) is a
        # forward reference (UnboundLocalError). Write coincident.
        assert 'sk.constrain(sk.coincident(B, O))' in got.text
        assert "sk.line(A, O, name='L1')" not in got.text

    def test_endpoint_drag_rewrites_a_point_defined_above(self):
        early = SOURCE.replace(
            "    A = sk.point(5.0 * mm, 0.0 * mm, name='A')\n"
            "    B = sk.point(40.0 * mm, 0.0 * mm, name='B')\n",
            "    A = sk.point(5.0 * mm, 0.0 * mm, name='A')\n"
            "    B = sk.point(40.0 * mm, 0.0 * mm, name='B')\n"
            "    P = sk.point(10.0 * mm, 20.0 * mm, name='P')\n",
        )
        entities = _entities(early)
        line = _named(entities, OverlayLine, 'L1')
        point = _named(entities, OverlayPoint, 'P')
        target = snap_target_at(point.uv, entities, px_per_m=PX)
        drag = EndpointDrag(
            line=line, role='end', point_name='B',
            from_uv=line.end_uv, target=target)
        got = apply_endpoint_drag(early, _xy(), drag, link=True)
        assert isinstance(got, SourceEdit), got
        assert apply_spans(early, got.edits) == got.text
        assert "sk.line(A, P, name='L1')" in got.text
        assert 'sk.constrain(sk.coincident(B, P))' not in got.text

    def test_endpoint_drag_origin_writes_coincident(self):
        target = snap_target_at((0.0, 0.0), self.entities, px_per_m=PX)
        drag = EndpointDrag(
            line=self.line, role='end', point_name='B',
            from_uv=self.line.end_uv, target=target)
        got = apply_endpoint_drag(SOURCE, _xy(), drag, link=True)
        assert isinstance(got, SourceEdit), got
        assert got.edits
        assert apply_spans(SOURCE, got.edits) == got.text
        assert len(got.edits) >= 1
        assert 'sk.constrain(sk.coincident(B, sk.origin))' in got.text

    def test_dragging_the_origin_itself_is_refused(self):
        target = snap_target_at(self.line.end_uv, self.entities, px_per_m=PX)
        drag = EndpointDrag(
            line=self.line, role='start', point_name='origin',
            from_uv=(0.0, 0.0), target=target)
        got = apply_endpoint_drag(SOURCE, _xy(), drag, link=True)
        assert isinstance(got, Refusal), got
        assert got.message == 'The sketch origin cannot be moved.'
        assert got.fix == 'Drag a sketched endpoint, not the origin.'

    def test_endpoint_drag_midpoint_writes_the_relation(self):
        mid = (
            (self.line.start_uv[0] + self.line.end_uv[0]) * 0.5,
            (self.line.start_uv[1] + self.line.end_uv[1]) * 0.5,
        )
        target = snap_target_at(mid, self.entities, px_per_m=PX)
        drag = EndpointDrag(
            line=self.line, role='end', point_name='B',
            from_uv=self.line.end_uv, target=target)
        got = apply_endpoint_drag(SOURCE, _xy(), drag, link=True)
        assert isinstance(got, SourceEdit), got
        assert got.edits
        assert apply_spans(SOURCE, got.edits) == got.text
        assert 'sk.constrain(sk.midpoint(B, L1))' in got.text

    def test_zero_length_snap_writes_nothing(self):
        target = snap_target_at(self.line.end_uv, self.entities, px_per_m=PX)
        stroke = SketchStroke('line', target.uv, target.uv)
        got = apply_snapped_stroke(
            SOURCE, _xy(), stroke, target, target, link=True)
        assert isinstance(got, Refusal), got
        assert 'no length' in str(got).lower()

    def test_origin_to_origin_is_zero_length(self):
        origin = snap_target_at((0.0, 0.0), self.entities, px_per_m=PX)
        stroke = SketchStroke('line', (0.0, 0.0), (0.0, 0.0))
        got = apply_snapped_stroke(
            SOURCE, _xy(), stroke, origin, origin, link=True)
        assert isinstance(got, Refusal), got
        assert 'no length' in str(got).lower()

    def test_midpoint_to_the_same_midpoint_is_zero_length(self):
        mid = (
            (self.line.start_uv[0] + self.line.end_uv[0]) * 0.5,
            (self.line.start_uv[1] + self.line.end_uv[1]) * 0.5,
        )
        target = snap_target_at(mid, self.entities, px_per_m=PX)
        stroke = SketchStroke('line', mid, mid)
        got = apply_snapped_stroke(
            SOURCE, _xy(), stroke, target, target, link=True)
        assert isinstance(got, Refusal), got
        assert 'no length' in str(got).lower()

    def test_two_names_at_the_same_spot_are_zero_length(self):
        same = SOURCE.replace(
            "    B = sk.point(40.0 * mm, 0.0 * mm, name='B')\n"
            "    L1 = sk.line(A, B, name='L1')\n",
            "    B = sk.point(40.0 * mm, 0.0 * mm, name='B')\n"
            "    C = sk.point(40.0 * mm, 0.0 * mm, name='C')\n"
            "    L1 = sk.line(A, B, name='L1')\n",
        )
        entities = _entities(same)
        b_pt = _named(entities, OverlayPoint, 'B')
        c_pt = _named(entities, OverlayPoint, 'C')
        b = SnapTarget(
            kind=KIND_POINT, uv=b_pt.uv, point_name='B', entity=b_pt)
        c = SnapTarget(
            kind=KIND_POINT, uv=c_pt.uv, point_name='C', entity=c_pt)
        assert b.point_name != c.point_name
        stroke = SketchStroke('line', b.uv, c.uv)
        got = apply_snapped_stroke(same, _xy(), stroke, b, c, link=True)
        assert isinstance(got, Refusal), got
        assert 'no length' in str(got).lower()
        assert 'sk.line(B, C)' not in getattr(got, 'text', '')

    def test_same_name_at_both_ends_is_refused(self):
        start = SnapTarget(kind=KIND_POINT, uv=(0.0, 0.0), point_name='B')
        end = SnapTarget(kind=KIND_POINT, uv=(0.040, 0.0), point_name='B')
        stroke = SketchStroke('line', start.uv, end.uv)
        got = apply_snapped_stroke(
            ONE_LINE, _xy(), stroke, start, end, link=True)
        assert isinstance(got, Refusal), got
        assert 'no length' in str(got).lower()
        assert 'sk.line(B, B)' not in getattr(got, 'text', '')

    def test_endpoint_drag_start_onto_end_name_is_refused(self):
        target = SnapTarget(
            kind=KIND_POINT, uv=(0.010, 0.020), point_name='B')
        assert target.uv != self.line.end_uv
        drag = EndpointDrag(
            line=self.line, role='start', point_name='A',
            from_uv=self.line.start_uv, target=target)
        got = apply_endpoint_drag(SOURCE, _xy(), drag, link=True)
        assert isinstance(got, Refusal), got
        assert not isinstance(got, SourceEdit)

    def test_drag_that_collapses_a_line_writes_nothing(self):
        on_origin = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    return sk
'''
        entities = _entities(on_origin)
        line = _named(entities, OverlayLine, 'L1')
        origin = snap_target_at((0.0, 0.0), entities, px_per_m=PX)
        drag = EndpointDrag(
            line=line, role='end', point_name='B',
            from_uv=line.end_uv, target=origin)
        got = apply_endpoint_drag(on_origin, _xy(), drag, link=True)
        assert isinstance(got, Refusal), got
        assert 'no length' in str(got).lower()
        assert 'sk.constrain(sk.coincident(B, sk.origin))' not in getattr(
            got, 'text', '')
        unlinked = apply_endpoint_drag(on_origin, _xy(), drag, link=False)
        assert isinstance(unlinked, Refusal), unlinked
        assert 'no length' in str(unlinked).lower()

    def test_module_constant_is_not_shadowed(self):
        entities = _entities(SHADOW)
        line = _named(entities, OverlayLine, 'L1')
        target = snap_target_at(line.end_uv, entities, px_per_m=PX)
        stroke = SketchStroke('line', (0.010, 0.010), target.uv)
        got = apply_snapped_stroke(
            SHADOW, _xy(), stroke, None, target, link=True)
        assert isinstance(got, SourceEdit), got
        assert '    C = sk.point(' not in got.text
        assert "    D = sk.point(10.0 * mm, 10.0 * mm, name='D')" in got.text
        from kenforma.units import execute_kenforma_source
        execute_kenforma_source(got.text)

    def test_endpoint_drag_refuses_a_zero_length_reuse(self):
        target = snap_target_at(self.line.start_uv, self.entities, px_per_m=PX)
        drag = EndpointDrag(
            line=self.line, role='end', point_name='B',
            from_uv=self.line.end_uv, target=target)
        got = apply_endpoint_drag(SOURCE, _xy(), drag, link=True)
        assert isinstance(got, Refusal), got
        assert 'sk.line(A, A' not in getattr(got, 'text', '')

    def test_endpoint_drag_keeps_keywords_on_a_multiline_call(self):
        multiline = SOURCE.replace(
            "    L1 = sk.line(A, B, name='L1')\n",
            "    L1 = sk.line(\n"
            "        A,\n"
            "        B,\n"
            "        name='L1',\n"
            "    )\n",
        )
        # P is assigned above L1, so the rewrite path stays reachable.
        early = multiline.replace(
            "    A = sk.point(5.0 * mm, 0.0 * mm, name='A')\n"
            "    B = sk.point(40.0 * mm, 0.0 * mm, name='B')\n",
            "    A = sk.point(5.0 * mm, 0.0 * mm, name='A')\n"
            "    B = sk.point(40.0 * mm, 0.0 * mm, name='B')\n"
            "    P = sk.point(10.0 * mm, 20.0 * mm, name='P')\n",
        )
        entities = _entities(early)
        line = _named(entities, OverlayLine, 'L1')
        point = _named(entities, OverlayPoint, 'P')
        target = snap_target_at(point.uv, entities, px_per_m=PX)
        drag = EndpointDrag(
            line=line, role='end', point_name='B',
            from_uv=line.end_uv, target=target)
        got = apply_endpoint_drag(early, _xy(), drag, link=True)
        assert isinstance(got, SourceEdit), got
        assert apply_spans(early, got.edits) == got.text
        assert "sk.line(A, P, name='L1')" in got.text
        assert 'sk.line(A, A' not in got.text

    def test_a_point_click_writes_one_named_point(self):
        stroke = SketchStroke('point', (0.010, 0.020), (0.010, 0.020))
        got = apply_snapped_stroke(ONE_LINE, _xy(), stroke, None, None)
        assert isinstance(got, SourceEdit), got
        assert "C = sk.point(10.0 * mm, 20.0 * mm, name='C')" in got.text
        assert got.text.count('sk.point') == ONE_LINE.count('sk.point') + 1

    def test_a_point_snapped_to_an_endpoint_writes_coincident(self):
        target = snap_target_at(self.line.end_uv, self.entities, px_per_m=PX)
        stroke = SketchStroke('point', target.uv, target.uv)
        got = apply_snapped_stroke(
            SOURCE, _xy(), stroke, None, target, link=True)
        assert isinstance(got, SourceEdit), got
        assert 'sk.constrain(sk.coincident(' in got.text
        assert ', B)' in got.text.split('sk.constrain(sk.coincident(')[1]

    def test_a_centerline_writes_a_named_line_and_construction(self):
        stroke = SketchStroke('centerline', (0.0, 0.0), (0.030, 0.0))
        got = apply_snapped_stroke(ONE_LINE, _xy(), stroke, None, None)
        assert isinstance(got, SourceEdit), got
        assert 'line = sk.line(' in got.text
        assert 'cl = sk.construction(line)' in got.text
        assert all(
            'name=' not in ln
            for ln in got.text.splitlines()
            if 'sk.construction(' in ln
        )
        from kenforma.export.sketch_loops import _construction_ids
        from kenforma.units import execute_kenforma_source
        ns = execute_kenforma_source(got.text)
        part = ns.get('part')
        sketch = None
        for feat in getattr(part, 'features', ()) or ():
            if getattr(feat, 'kind', '') == 'sketch':
                sketch = (feat.params or {}).get('sketch')
        assert sketch is not None
        assert sketch._constructions
        assert _construction_ids(sketch)


class TestLinkCheck:

    def teardown_method(self):
        set_link_check(None)

    def test_a_stubbed_overdefine_is_not_linked(self):
        set_link_check(lambda *_a, **_k: LinkCheck(
            linked=False, pending=False, overdefined=True))
        got = check_snap_link(SOURCE, _xy())
        assert got.linked is False
        assert got.overdefined is True

    def test_a_stubbed_slow_check_is_pending(self):
        set_link_check(lambda *_a, **_k: LinkCheck(
            linked=True, pending=True, overdefined=False))
        got = check_snap_link(SOURCE, _xy())
        assert got.pending is True
        assert got.linked is True

    def test_default_link_check_runs_without_a_stub(self):
        set_link_check(None)
        entities = _entities(ONE_LINE)
        line = _named(entities, OverlayLine, 'L1')
        target = snap_target_at(line.end_uv, entities, px_per_m=PX)
        stroke = SketchStroke('line', target.uv, (0.020, 0.020))
        edit = apply_snapped_stroke(
            ONE_LINE, _xy(), stroke, target, None, link=True)
        assert isinstance(edit, SourceEdit), edit
        assert 'sk.line(B, ' in edit.text
        got = check_snap_link(edit.text, _xy(), budget_s=5.0)
        assert got.linked is True
        assert got.overdefined is False

    def test_new_part_sketch_links_without_a_call(self):
        from kenforma.ui.new_document import BLANK_PART_SOURCE

        set_link_check(None)
        first = apply_snapped_stroke(
            BLANK_PART_SOURCE, _xy(),
            SketchStroke('line', (0.0, 0.0), (0.050, 0.020)),
            None, None, link=False)
        assert isinstance(first, SourceEdit), first
        assert 'def sketch(' in first.text
        assert 'sketch()' not in first.text
        entities = overlay_entities(first.text, _xy())
        assert not hasattr(entities, 'message')
        line = next(
            item for item in entities if isinstance(item, OverlayLine))
        target = snap_target_at(line.end_uv, entities, px_per_m=PX)
        stroke = SketchStroke('line', (0.010, 0.010), target.uv)
        candidate = apply_snapped_stroke(
            first.text, _xy(), stroke, None, target, link=True)
        assert isinstance(candidate, SourceEdit), candidate
        assert 'sk.line(' in candidate.text
        assert 'sk.line(C, B)' in candidate.text.split('def sketch')[1]
        assert "D = sk.point(50.0 * mm, 20.0 * mm" not in candidate.text
        got = check_snap_link(candidate.text, _xy(), budget_s=5.0)
        assert got.error == ''
        assert got.linked is True
        assert got.overdefined is False
        assert got.pending is False

    def test_default_link_check_spies_diagnose_once(self):
        import kenforma.solver as solver
        from kenforma.solver import solver as solver_mod

        set_link_check(None)
        entities = _entities(ONE_LINE)
        line = _named(entities, OverlayLine, 'L1')
        target = snap_target_at(line.end_uv, entities, px_per_m=PX)
        stroke = SketchStroke('line', target.uv, (0.020, 0.020))
        edit = apply_snapped_stroke(
            ONE_LINE, _xy(), stroke, target, None, link=True)
        calls = []
        real = solver.diagnose_sketch

        def spy(sketch, *args, **kwargs):
            calls.append(sketch)
            return real(sketch, *args, **kwargs)

        solver.diagnose_sketch = spy
        solver_mod.diagnose_sketch = spy
        before = dict(solver_mod._SKETCH_CACHE._cache)
        try:
            got = check_snap_link(edit.text, _xy(), budget_s=5.0)
        finally:
            solver.diagnose_sketch = real
            solver_mod.diagnose_sketch = real
        assert got.linked is True
        assert len(calls) == 1
        assert dict(solver_mod._SKETCH_CACHE._cache) == before

    def test_default_budget_flags_overdefine(self):
        set_link_check(None)
        got = check_snap_link(OVERDEFINED, _xy())
        assert got.overdefined is True
        assert got.linked is False
        assert got.pending is False

    def test_overdefine_at_zero_budget_is_pending_never_linked(self):
        set_link_check(None)
        got = check_snap_link(OVERDEFINED, _xy(), budget_s=0.0)
        assert got.pending is True
        assert got.linked is False

    def test_over_cap_is_pending_without_diagnose(self):
        set_link_check(None)
        lines = [
            'from kenforma.units import mm',
            'from kenforma.part import Part',
            "part = Part(name='plate')",
            '',
            '@part.sketch(part.XY_plane)',
            'def profile(sk):',
        ]
        for i in range(25):
            lines.append(
                f'    sk.line(sk.point({i}.0 * mm, 0.0 * mm), '
                f'sk.point({i}.0 * mm, 1.0 * mm))')
        lines += ['    return sk', 'profile()']
        source = '\n'.join(lines)

        def boom(*_a, **_k):
            raise AssertionError('diagnose_sketch must not run above the cap')

        import kenforma.solver as solver
        from kenforma.solver import solver as solver_mod
        real = solver.diagnose_sketch
        solver.diagnose_sketch = boom
        solver_mod.diagnose_sketch = boom
        try:
            got = check_snap_link(source, _xy(), budget_s=5.0)
        finally:
            solver.diagnose_sketch = real
            solver_mod.diagnose_sketch = real
        assert got.pending is True
        assert got.linked is True

    def test_script_error_is_error_not_overdefine(self):
        set_link_check(None)
        got = check_snap_link('raise RuntimeError("boom")\n', _xy())
        assert got.error
        assert got.overdefined is False
        assert got.linked is False

    def test_link_check_uses_the_part_name(self):
        set_link_check(None)
        renamed = ONE_LINE.replace('part = Part', 'plate = Part').replace(
            '@part.sketch(part.XY_plane)', '@plate.sketch(plate.XY_plane)')
        got = check_snap_link(renamed, _xy(), budget_s=5.0)
        assert got.error == ''
        assert got.linked is True
        assert got.overdefined is False

    def test_link_check_never_calls_entity_dof(self):
        set_link_check(None)

        def boom(*_a, **_k):
            raise AssertionError('entity_dof must stay off the snap path')

        import kenforma.solver as solver
        from kenforma.solver import solver as solver_mod
        real_pkg = solver.entity_dof
        real_mod = solver_mod.entity_dof
        solver.entity_dof = boom
        solver_mod.entity_dof = boom
        try:
            got = check_snap_link(ONE_LINE, _xy(), budget_s=5.0)
        finally:
            solver.entity_dof = real_pkg
            solver_mod.entity_dof = real_mod
        assert got.overdefined is False

    def test_ordinary_unmatched_sketch_is_not_linked(self):
        """No context_slot: an unmatched sitting sketch stays unlinked.

        The context-form fallbacks must not diagnose the last
        ``@part.sketch`` on a different plane.
        """
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.ui.sketch_on_plane import SketchOnPlane

        set_link_check(None)
        placed = SketchOnPlane(
            identifier='Boss1.top', frame=sketch_plane_frame('XY'),
            kind='face')
        got = check_snap_link(ONE_LINE, placed, budget_s=5.0)
        assert got.error == ''
        assert got.linked is False
        assert got.overdefined is True

    def test_standin_context_error_is_linkcheck_error(self):
        """A raise in the stand-in is a LinkCheck error, not a traceback."""
        set_link_check(None)
        import kenforma.ui.sketch_snap as snap

        real = snap._dof_standin_context

        def boom(_placed):
            raise RuntimeError('stand-in boom')

        snap._dof_standin_context = boom
        try:
            got = check_snap_link(ONE_LINE, _xy(), budget_s=5.0)
        finally:
            snap._dof_standin_context = real
        assert got.error == 'stand-in boom'
        assert got.linked is False
        assert got.overdefined is False


EMPTY_PROFILE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    return sk
'''

HV_FILLET = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 30.0 * mm, name='C')
    D = sk.point(0.0 * mm, 30.0 * mm, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(B, C)
    L3 = sk.line(C, D)
    L4 = sk.line(D, A)
    sk.constrain(
        sk.coincident(A, sk.origin),
        sk.horizontal(L1), sk.horizontal(L3),
        sk.vertical(L2), sk.vertical(L4),
        sk.length(L1) == 40.0 * mm,
        sk.length(L2) == 30.0 * mm,
    )
    sk.fillet(L1, L2, 5 * mm)
    return sk
'''


def _run_profile(text):
    from kenforma.units import execute_kenforma_source
    return execute_kenforma_source(text)['profile']()


def _adjacent_lines(sketch):
    from kenforma.export.sketch_loops import _construction_ids
    hidden = _construction_ids(sketch)
    sides = [
        line for line in sketch._lines.values()
        if id(line) not in hidden
    ]
    for i, left in enumerate(sides):
        ends = {id(left.start), id(left.end)}
        for right in sides[i + 1:]:
            if ends & {id(right.start), id(right.end)}:
                return left, right
    raise AssertionError('no adjacent rectangle sides')


def test_centerline_after_bare_rectangle_runs():
    rect = apply_stroke(
        EMPTY_PROFILE, _xy(),
        SketchStroke('rectangle', (0.0, 0.0), (0.040, 0.030)))
    assert isinstance(rect, SourceEdit), rect
    stroke = SketchStroke('centerline', (0.050, 0.010), (0.080, 0.010))
    written = apply_stroke(rect.text, _xy(), stroke)
    assert isinstance(written, SourceEdit), written
    _run_profile(written.text)
    snapped = apply_snapped_stroke(
        rect.text, _xy(),
        SketchStroke('line', (0.050, 0.020), (0.080, 0.020)),
        None, None, construction=True)
    assert isinstance(snapped, SourceEdit), snapped
    _run_profile(snapped.text)


def test_centerline_then_two_bare_lines_runs():
    first = apply_stroke(
        EMPTY_PROFILE, _xy(),
        SketchStroke('centerline', (0.0, 0.0), (0.030, 0.0)))
    assert isinstance(first, SourceEdit), first
    second = apply_stroke(
        first.text, _xy(),
        SketchStroke('line', (0.0, 0.010), (0.020, 0.010)))
    assert isinstance(second, SourceEdit), second
    third = apply_stroke(
        second.text, _xy(),
        SketchStroke('line', (0.0, 0.020), (0.020, 0.020)))
    assert isinstance(third, SourceEdit), third
    _run_profile(third.text)


def test_centerline_then_fillet_runs():
    from kenforma.units import mm

    rect = apply_stroke(
        EMPTY_PROFILE, _xy(),
        SketchStroke('rectangle', (0.0, 0.0), (0.040, 0.030)))
    assert isinstance(rect, SourceEdit), rect
    cl = apply_stroke(
        rect.text, _xy(),
        SketchStroke('centerline', (0.050, 0.010), (0.080, 0.010)))
    assert isinstance(cl, SourceEdit), cl
    sketch = _run_profile(cl.text)
    a, b = _adjacent_lines(sketch)
    sketch.fillet(a, b, 5 * mm)
    c, d = _adjacent_lines(sketch)
    sketch.chamfer(c, d, 3 * mm)


def test_fillet_then_centerline_runs():
    stroke = SketchStroke('centerline', (0.010, 0.040), (0.030, 0.040))
    written = apply_stroke(HV_FILLET, _xy(), stroke)
    assert isinstance(written, SourceEdit), written
    _run_profile(written.text)
    snapped = apply_snapped_stroke(
        HV_FILLET, _xy(),
        SketchStroke('line', (0.010, 0.045), (0.030, 0.045)),
        None, None, construction=True)
    assert isinstance(snapped, SourceEdit), snapped
    _run_profile(snapped.text)


def test_point_and_centerline_writes_solve_clean():
    from kenforma.export.sketch_loops import _construction_ids
    from kenforma.runner import KenformaRunner
    from kenforma.solver import ConstraintSystemStatus
    from kenforma.units import execute_kenforma_source

    def _check(text):
        ns = execute_kenforma_source(text)
        sketch = None
        part = ns.get('part')
        for feat in getattr(part, 'features', ()) or ():
            if getattr(feat, 'kind', '') == 'sketch':
                sketch = (feat.params or {}).get('sketch')
        if sketch is None:
            sketch = ns['profile']()
        result = KenformaRunner()._check_sketch(sketch)
        assert result.errors == []
        assert result.system_status is not ConstraintSystemStatus.OVERCONSTRAINED
        return sketch

    free = apply_snapped_stroke(
        EMPTY_PROFILE, _xy(),
        SketchStroke('point', (0.010, 0.020), (0.010, 0.020)),
        None, None)
    assert isinstance(free, SourceEdit), free
    _check(free.text)

    entities = _entities(ONE_LINE)
    line = _named(entities, OverlayLine, 'L1')
    end = snap_target_at(line.end_uv, entities, px_per_m=PX)
    coincident = apply_snapped_stroke(
        ONE_LINE, _xy(),
        SketchStroke('point', end.uv, end.uv),
        None, end, link=True)
    assert isinstance(coincident, SourceEdit), coincident
    _check(coincident.text)

    mid = (
        (line.start_uv[0] + line.end_uv[0]) * 0.5,
        (line.start_uv[1] + line.end_uv[1]) * 0.5,
    )
    mid_target = snap_target_at(mid, entities, px_per_m=PX)
    midpoint = apply_snapped_stroke(
        ONE_LINE, _xy(),
        SketchStroke('point', mid_target.uv, mid_target.uv),
        None, mid_target, link=True)
    assert isinstance(midpoint, SourceEdit), midpoint
    _check(midpoint.text)

    origin = SnapTarget(kind=KIND_ORIGIN, uv=(0.0, 0.0))
    at_origin = apply_snapped_stroke(
        EMPTY_PROFILE, _xy(),
        SketchStroke('point', (0.0, 0.0), (0.0, 0.0)),
        None, origin, link=True)
    assert isinstance(at_origin, SourceEdit), at_origin
    _check(at_origin.text)

    first = apply_snapped_stroke(
        EMPTY_PROFILE, _xy(),
        SketchStroke('centerline', (0.0, 0.0), (0.030, 0.0)),
        None, None)
    assert isinstance(first, SourceEdit), first
    second = apply_snapped_stroke(
        first.text, _xy(),
        SketchStroke('centerline', (0.030, 0.0), (0.030, 0.020)),
        None, None)
    assert isinstance(second, SourceEdit), second
    sketch = _check(second.text)
    ids = _construction_ids(sketch)
    assert len(ids) == 2
    assert all(id(line) in ids for line in sketch._lines.values())


CROSS_AT = (0.015, 0.010)


def _cross_entities(source=CROSS):
    return _entities(source)


def _on_curve_kinds(text):
    from kenforma.units import execute_kenforma_source
    sketch = execute_kenforma_source(text)['profile']()
    return [expr.kind for expr in sketch._constraints]


def _spans_do_not_overlap(edits):
    starts = [edit[0] for edit in edits]
    assert starts == sorted(starts)
    for i, left in enumerate(edits):
        for right in edits[i + 1:]:
            assert left[1] <= right[0] or right[1] <= left[0]


class TestIntersectionAndOnCurve:

    def setup_method(self):
        self.entities = _cross_entities()
        self.l1 = _named(self.entities, OverlayLine, 'L1')
        self.l2 = _named(self.entities, OverlayLine, 'L2')
        self.circle = _named(self.entities, OverlayCircle, 'C1')
        self.arc = _named(self.entities, OverlayCircle, 'A1')

    def test_a_crossing_within_eight_px_lands_exactly(self):
        near = (CROSS_AT[0] + 0.007, CROSS_AT[1])
        got = snap_target_at(near, self.entities, px_per_m=PX)
        assert got is not None
        assert got.kind == KIND_INTERSECTION
        assert abs(got.uv[0] - CROSS_AT[0]) <= 1e-9
        assert abs(got.uv[1] - CROSS_AT[1]) <= 1e-9
        assert {got.line_name, got.other_name} == {'L1', 'L2'}
        assert snap_status(got) == 'Intersection L1 × L2'
        hover = snap_hover(got)
        assert hover is not None
        assert hover.badge == 'intersection'
        assert hover.status == 'Intersection L1 × L2'

    def test_intersection_writes_two_on_curve_in_one_block(self):
        target = snap_target_at(CROSS_AT, self.entities, px_per_m=PX)
        stroke = SketchStroke('line', (0.010, 0.005), target.uv)
        got = apply_snapped_stroke(
            CROSS, _xy(), stroke, None, target, link=True)
        assert isinstance(got, SourceEdit), got
        assert got.edits
        assert apply_spans(CROSS, got.edits) == got.text
        block = got.text.split('def profile(sk):', 1)[1]
        assert block.index('sk.line(') < block.index('return sk')
        assert 'sk.constrain(sk.on_curve(' in got.text
        assert 'sk.on_curve(' in got.text
        assert 'sk.on_curve(F, L1)' in got.text or 'sk.on_curve(F, L2)' in got.text
        assert got.text.count('sk.on_curve(') == 2
        assert _on_curve_kinds(got.text).count('on_curve') == 2

    def test_on_curve_onto_a_line(self):
        near = (0.028, 0.017)
        got = snap_target_at(near, self.entities, px_per_m=PX)
        assert got is not None
        assert got.kind == KIND_ON_CURVE
        assert got.line_name == 'L1'
        assert abs(got.uv[1] - 0.010) <= 1e-9
        assert abs(got.uv[0] - 0.028) <= 1e-9
        assert snap_status(got) == 'On L1'
        stroke = SketchStroke('line', (0.010, 0.005), got.uv)
        written = apply_snapped_stroke(
            CROSS, _xy(), stroke, None, got, link=True)
        assert isinstance(written, SourceEdit), written
        assert apply_spans(CROSS, written.edits) == written.text
        assert 'sk.constrain(sk.on_curve(' in written.text
        assert written.text.count('sk.on_curve(') == 1
        assert 'sk.on_curve(' in written.text and ', L1)' in written.text
        assert _on_curve_kinds(written.text).count('on_curve') == 1

    def test_on_curve_onto_a_circle(self):
        rim = (0.037, 0.032)
        near = (0.043, 0.032)
        got = snap_target_at(near, self.entities, px_per_m=PX)
        assert got is not None
        assert got.kind == KIND_ON_CURVE
        assert got.line_name == 'C1'
        assert abs(got.uv[0] - rim[0]) <= 1e-9
        assert abs(got.uv[1] - rim[1]) <= 1e-9
        stroke = SketchStroke('line', (0.010, 0.005), got.uv)
        written = apply_snapped_stroke(
            CROSS, _xy(), stroke, None, got, link=True)
        assert isinstance(written, SourceEdit), written
        assert 'sk.on_curve(' in written.text and ', C1)' in written.text
        assert _on_curve_kinds(written.text).count('on_curve') == 1

    def test_on_curve_onto_an_arc(self):
        # 45° on A1, 6 mm radially out. Quiet corner, away from marks.
        import math
        ang = math.radians(45.0)
        near = (
            -0.010 + 0.014 * math.cos(ang),
            0.020 + 0.014 * math.sin(ang),
        )
        rim = (
            -0.010 + 0.008 * math.cos(ang),
            0.020 + 0.008 * math.sin(ang),
        )
        got = snap_target_at(near, self.entities, px_per_m=PX)
        assert got is not None
        assert got.kind == KIND_ON_CURVE
        assert got.line_name == 'A1'
        assert abs(got.uv[0] - rim[0]) <= 1e-9
        assert abs(got.uv[1] - rim[1]) <= 1e-9
        stroke = SketchStroke('line', (0.010, 0.005), got.uv)
        written = apply_snapped_stroke(
            CROSS, _xy(), stroke, None, got, link=True)
        assert isinstance(written, SourceEdit), written
        assert 'sk.on_curve(' in written.text and ', A1)' in written.text
        assert _on_curve_kinds(written.text).count('on_curve') == 1

    def test_unnamed_crossing_gets_non_overlapping_naming_spans(self):
        entities = _cross_entities(UNNAMED_CROSS)
        target = snap_target_at(CROSS_AT, entities, px_per_m=PX)
        assert target is not None
        assert target.kind == KIND_INTERSECTION
        stroke = SketchStroke('line', (0.010, 0.005), target.uv)
        got = apply_snapped_stroke(
            UNNAMED_CROSS, _xy(), stroke, None, target, link=True)
        assert isinstance(got, SourceEdit), got
        assert len(got.edits) >= 2
        _spans_do_not_overlap(got.edits)
        assert ' = sk.line(A, B)' in got.text
        assert ' = sk.line(C, D)' in got.text
        assert got.text.count('sk.on_curve(') == 2
        assert _on_curve_kinds(got.text).count('on_curve') == 2

    def test_endpoint_beats_intersection_when_they_coincide(self):
        entities = _cross_entities(CROSS_WITH_POINT)
        got = snap_target_at(CROSS_AT, entities, px_per_m=PX)
        assert got is not None
        assert got.kind == KIND_POINT
        assert got.point_name == 'Q'

    def test_intersection_beats_midpoint_and_on_curve(self):
        mid_l1 = (
            (self.l1.start_uv[0] + self.l1.end_uv[0]) * 0.5,
            (self.l1.start_uv[1] + self.l1.end_uv[1]) * 0.5,
        )
        # 5 mm from the crossing toward L1's midpoint — both in range.
        near = ((CROSS_AT[0] + mid_l1[0]) * 0.5, CROSS_AT[1])
        got = snap_target_at(near, self.entities, px_per_m=PX)
        assert got is not None
        assert got.kind == KIND_INTERSECTION

    def test_on_curve_stays_off_when_the_placement_gate_is_closed(self):
        near = (0.028, 0.017)
        assert snap_target_at(near, self.entities, px_per_m=PX).kind == KIND_ON_CURVE
        assert snap_target_at(
            near, self.entities, px_per_m=PX, allow_on_curve=False) is None
        crossing = snap_target_at(
            CROSS_AT, self.entities, px_per_m=PX, allow_on_curve=False)
        assert crossing is not None
        assert crossing.kind == KIND_INTERSECTION

    def test_on_curve_only_when_nothing_point_like_is_in_range(self):
        mid = (
            (self.l1.start_uv[0] + self.l1.end_uv[0]) * 0.5,
            (self.l1.start_uv[1] + self.l1.end_uv[1]) * 0.5,
        )
        got = snap_target_at((mid[0], mid[1] + 0.007), self.entities, px_per_m=PX)
        assert got is not None
        assert got.kind == KIND_MIDPOINT
        end = snap_target_at(
            (self.l1.end_uv[0] + 0.003, self.l1.end_uv[1]),
            self.entities, px_per_m=PX)
        assert end.kind in (KIND_ENDPOINT, KIND_POINT)

    def test_shared_endpoint_is_not_an_intersection(self):
        corner = SOURCE
        entities = _entities(corner)
        line = _named(entities, OverlayLine, 'L1')
        got = snap_target_at(line.end_uv, entities, px_per_m=PX)
        assert got.kind in (KIND_ENDPOINT, KIND_POINT)

    def test_unlinked_writes_snapped_coordinates_without_on_curve(self):
        target = snap_target_at(CROSS_AT, self.entities, px_per_m=PX)
        stroke = SketchStroke('line', (0.010, 0.005), target.uv)
        got = apply_snapped_stroke(
            CROSS, _xy(), stroke, None, target, link=False)
        assert isinstance(got, SourceEdit), got
        inserted = got.text.split('def profile')[1]
        assert 'sk.on_curve' not in inserted
        assert '15.0 * mm, 10.0 * mm' in inserted

    def test_one_undo_object_for_intersection(self):
        target = snap_target_at(CROSS_AT, self.entities, px_per_m=PX)
        stroke = SketchStroke('line', (0.010, 0.005), target.uv)
        got = apply_snapped_stroke(
            CROSS, _xy(), stroke, None, target, link=True)
        assert isinstance(got.edits, tuple)
        assert got.edits
        assert apply_spans(CROSS, got.edits) == got.text

    def test_endpoint_drag_onto_on_curve_writes_the_relation(self):
        near = (0.028, 0.017)
        target = snap_target_at(near, self.entities, px_per_m=PX)
        assert target.kind == KIND_ON_CURVE
        drag = EndpointDrag(
            line=self.l2, role='end', point_name='D',
            from_uv=self.l2.end_uv, target=target)
        got = apply_endpoint_drag(CROSS, _xy(), drag, link=True)
        assert isinstance(got, SourceEdit), got
        assert apply_spans(CROSS, got.edits) == got.text
        assert 'sk.constrain(sk.on_curve(D, L1))' in got.text

    def test_endpoint_drag_onto_intersection_writes_on_curve(self):
        target = snap_target_at(CROSS_AT, self.entities, px_per_m=PX)
        drag = EndpointDrag(
            line=self.l1, role='end', point_name='B',
            from_uv=self.l1.end_uv, target=target)
        got = apply_endpoint_drag(CROSS, _xy(), drag, link=True)
        assert isinstance(got, SourceEdit), got
        assert apply_spans(CROSS, got.edits) == got.text
        assert 'sk.on_curve(B, L2)' in got.text
        assert 'sk.on_curve(B, L1)' not in got.text

    def test_drag_own_interior_of_unnamed_line_moves_point(self):
        entities = _entities(UNNAMED)
        line = next(item for item in entities if isinstance(item, OverlayLine))
        target = SnapTarget(
            kind=KIND_ON_CURVE, uv=(0.010, 0.0),
            entity=line, line_name=line.write_name, lineno=line.lineno)
        drag = EndpointDrag(
            line=line, role='end', point_name='B',
            from_uv=line.end_uv, target=target)
        got = apply_endpoint_drag(UNNAMED, _xy(), drag, link=True)
        assert isinstance(got, SourceEdit), got
        assert apply_spans(UNNAMED, got.edits) == got.text
        assert ' = sk.line(A, B)' not in got.text
        assert "B = sk.point(10.0 * mm, 0.0 * mm, name='B')" in got.text
        assert 'sk.on_curve' not in got.text

    def test_drag_own_interior_of_named_line_moves_point(self):
        entities = _entities(ONE_LINE)
        line = _named(entities, OverlayLine, 'L1')
        target = SnapTarget(
            kind=KIND_ON_CURVE, uv=(0.020, 0.0),
            entity=line, line_name='L1', lineno=line.lineno)
        drag = EndpointDrag(
            line=line, role='end', point_name='B',
            from_uv=line.end_uv, target=target)
        got = apply_endpoint_drag(ONE_LINE, _xy(), drag, link=True)
        assert isinstance(got, SourceEdit), got
        assert apply_spans(ONE_LINE, got.edits) == got.text
        assert "B = sk.point(20.0 * mm, 0.0 * mm, name='B')" in got.text
        assert 'sk.on_curve(B, L1)' not in got.text
        assert "L1 = sk.line(A, B, name='L1')" in got.text

    def test_repeat_drag_onto_same_curve_does_not_duplicate_on_curve(self):
        already = CROSS.replace(
            '    return sk',
            '    sk.constrain(sk.on_curve(D, L1))\n    return sk')
        entities = _entities(already)
        l2 = _named(entities, OverlayLine, 'L2')
        near = (0.028, 0.017)
        target = snap_target_at(near, entities, px_per_m=PX)
        assert target.kind == KIND_ON_CURVE
        drag = EndpointDrag(
            line=l2, role='end', point_name='D',
            from_uv=l2.end_uv, target=target)
        got = apply_endpoint_drag(already, _xy(), drag, link=True)
        assert isinstance(got, SourceEdit), got
        assert got.text.count('sk.on_curve(D, L1)') == 1
        assert "D = sk.point(" in got.text
        assert '28.000000000000004 * mm' in got.text.split(
            "D = sk.point(", 1)[1].split('\n', 1)[0]

    def test_dragged_line_does_not_get_a_point_name(self):
        entities = _entities(ONE_LINE)
        line = _named(entities, OverlayLine, 'L1')
        target = SnapTarget(
            kind=KIND_ON_CURVE, uv=(0.020, 0.0),
            entity=line, line_name='L1', lineno=line.lineno)
        drag = EndpointDrag(
            line=line, role='end', point_name='',
            from_uv=line.end_uv, target=target)
        got = apply_endpoint_drag(ONE_LINE, _xy(), drag, link=True)
        assert isinstance(got, SourceEdit), got
        assert got.text.count('sk.line(A, B') == ONE_LINE.count('sk.line(A, B')
        assert not any(
            stripped.startswith(('C = sk.line', 'E = sk.line', 'P = sk.line'))
            for stripped in (ln.strip() for ln in got.text.splitlines())
        )
        assert "B = sk.point(20.0 * mm, 0.0 * mm, name='B')" in got.text

    def test_a_point_click_on_a_crossing_writes_both_relations(self):
        target = snap_target_at(CROSS_AT, self.entities, px_per_m=PX)
        stroke = SketchStroke('point', target.uv, target.uv)
        got = apply_snapped_stroke(
            CROSS, _xy(), stroke, None, target, link=True)
        assert isinstance(got, SourceEdit), got
        assert got.text.count('sk.on_curve(') == 2
        assert _on_curve_kinds(got.text).count('on_curve') == 2


def test_unbound_curve_status_is_never_silent():
    assert UNBOUND_CURVE_STATUS == 'Snap relation not added — Run again (F5).'
    mid = (0.020, 0.0)
    bare = OverlayLine(
        name='', start_name='A', end_name='B',
        start_uv=(0.0, 0.0), end_uv=(0.040, 0.0), lineno=0)
    target = SnapTarget(
        kind=KIND_MIDPOINT, uv=mid, entity=bare, line_name='')
    stroke = apply_snapped_stroke(
        ONE_LINE, _xy(), SketchStroke('line', (0.0, 0.010), mid),
        None, target, link=True)
    assert isinstance(stroke, SourceEdit), stroke
    assert stroke.summary == UNBOUND_CURVE_STATUS
    assert 'sk.constrain(sk.midpoint(' not in stroke.text
    assert ' = sk.line(' in stroke.text

    point = apply_snapped_stroke(
        ONE_LINE, _xy(), SketchStroke('point', mid, mid),
        None, target, link=True)
    assert isinstance(point, SourceEdit), point
    assert point.summary == UNBOUND_CURVE_STATUS
    assert 'sk.constrain(sk.midpoint(' not in point.text

    line = next(
        item for item in overlay_entities(ONE_LINE, _xy())
        if isinstance(item, OverlayLine) and item.write_name == 'L1')
    drag = apply_endpoint_drag(
        ONE_LINE, _xy(),
        EndpointDrag(
            line=line, role='end', point_name='B',
            from_uv=line.end_uv, target=target),
        link=True)
    assert isinstance(drag, SourceEdit), drag
    assert drag.summary == UNBOUND_CURVE_STATUS
    assert 'sk.constrain(sk.midpoint(' not in drag.text


def _solve_profile(text):
    from kenforma.runner import KenformaRunner
    from kenforma.solver import ConstraintSystemStatus
    from kenforma.units import execute_kenforma_source

    sketch = execute_kenforma_source(text)['profile']()
    result = KenformaRunner()._check_sketch(sketch)
    assert result.errors == []
    assert result.system_status is not ConstraintSystemStatus.OVERCONSTRAINED
    return sketch


def test_near_parallel_micro_segments_still_cross():
    import math

    from kenforma.ui.sketch_snap import _segment_crossing

    theta = math.radians(0.03)
    half = 5e-7
    a0, a1 = (-half, 0.0), (half, 0.0)
    b0 = (-half * math.cos(theta), -half * math.sin(theta))
    b1 = (half * math.cos(theta), half * math.sin(theta))
    got = _segment_crossing(a0, a1, b0, b1)
    assert got is not None
    assert abs(got[0] - 0.0) <= 1e-18
    assert abs(got[1] - 0.0) <= 1e-18


def test_parallel_or_collinear_micro_segments_are_not_a_crossing():
    from kenforma.ui.sketch_snap import _segment_crossing

    half = 5e-7
    assert _segment_crossing(
        (-half, 0.0), (half, 0.0),
        (-half, 1e-7), (half, 1e-7),
    ) is None
    assert _segment_crossing(
        (-half, 0.0), (half, 0.0),
        (0.0, 0.0), (2.0 * half, 0.0),
    ) is None


def test_on_curve_after_fillet_names_from_reserved_set():
    from kenforma.ui.sketch_constraint import OverlayLine, _sitting_function
    from kenforma.ui.sketch_corner import CornerPlan, commit_corner
    from kenforma.ui.sketch_emit import _parse, _part_name, reserved_sketch_names
    from tests.test_ui_sketch_corner import BARE4

    lines = [
        item for item in overlay_entities(BARE4, _xy())
        if isinstance(item, OverlayLine)
    ]
    fillet = commit_corner(
        BARE4, _xy(), (lines[0], lines[1]),
        CornerPlan(kind='fillet', distance_m=0.005))
    assert isinstance(fillet, SourceEdit), fillet
    assert 'sk.fillet(' in fillet.text
    tree = _parse(fillet.text)
    func = _sitting_function(tree, _part_name(tree), _xy())
    reserved = reserved_sketch_names(fillet.text, func)
    assert {'A0', 'L0', 'L4', 'L5', 'P0'} <= reserved

    entities = overlay_entities(fillet.text, _xy())
    target = snap_target_at((0.028, 0.027), entities, px_per_m=PX)
    assert target is not None
    assert target.kind == KIND_ON_CURVE
    stroke = apply_snapped_stroke(
        fillet.text, _xy(),
        SketchStroke('line', (0.010, 0.005), target.uv),
        None, target, link=True)
    assert isinstance(stroke, SourceEdit), stroke
    assert stroke.summary != UNBOUND_CURVE_STATUS
    assert 'L2 = sk.line(C, D)' in stroke.text
    assert 'sk.on_curve(' in stroke.text and ', L2)' in stroke.text
    assert stroke.text.count('L2 = sk.line(C, D)') == 1
    inserted = stroke.text.split('sk.fillet(', 1)[1]
    for stolen in ('A0', 'L4', 'L5', 'P0', 'P1', 'P2', 'P3', 'P4'):
        assert f'{stolen} = ' not in inserted
    _solve_profile(stroke.text)

    point = apply_snapped_stroke(
        fillet.text, _xy(),
        SketchStroke('point', target.uv, target.uv),
        None, target, link=True)
    assert isinstance(point, SourceEdit), point
    assert point.summary != UNBOUND_CURVE_STATUS
    assert 'sk.on_curve(' in point.text and ', L2)' in point.text
    _solve_profile(point.text)

    wall = next(
        item for item in entities
        if isinstance(item, OverlayLine) and item.start_name == 'D')
    drag = apply_endpoint_drag(
        fillet.text, _xy(),
        EndpointDrag(
            line=wall, role='end', point_name='A',
            from_uv=wall.end_uv, target=target),
        link=True)
    assert isinstance(drag, SourceEdit), drag
    assert drag.summary != UNBOUND_CURVE_STATUS
    assert 'sk.on_curve(A, L2)' in drag.text
    _solve_profile(drag.text)


def test_on_curve_onto_chamfer_line_is_skipped_or_bound():
    from kenforma.ui.sketch_constraint import OverlayLine
    from kenforma.ui.sketch_corner import CornerPlan, commit_corner
    from kenforma.units import execute_kenforma_source
    from tests.test_ui_sketch_corner import BARE4

    lines = [
        item for item in overlay_entities(BARE4, _xy())
        if isinstance(item, OverlayLine)
    ]
    chamfer = commit_corner(
        BARE4, _xy(), (lines[0], lines[1]),
        CornerPlan(kind='chamfer', distance_m=0.003))
    assert isinstance(chamfer, SourceEdit), chamfer
    assert 'sk.chamfer(' in chamfer.text
    live = execute_kenforma_source(chamfer.text)['profile']()._lines['L4']
    lineno = next(
        index for index, row in enumerate(chamfer.text.splitlines(), start=1)
        if 'sk.chamfer(' in row)
    remnant = OverlayLine(
        name='', start_name='', end_name='',
        start_uv=(float(live.start.x), float(live.start.y)),
        end_uv=(float(live.end.x), float(live.end.y)),
        lineno=lineno, kernel_name='L4')
    mid = (
        (remnant.start_uv[0] + remnant.end_uv[0]) * 0.5,
        (remnant.start_uv[1] + remnant.end_uv[1]) * 0.5,
    )
    target = SnapTarget(
        kind=KIND_ON_CURVE, uv=mid, entity=remnant,
        line_name='L4', lineno=lineno)

    def _check(got):
        assert isinstance(got, SourceEdit), got
        if got.summary == UNBOUND_CURVE_STATUS:
            assert 'sk.on_curve(' not in got.text.split('sk.chamfer(', 1)[1]
            assert 'L4 = ' not in got.text
        else:
            assert 'sk.on_curve(' in got.text
        _solve_profile(got.text)

    _check(apply_snapped_stroke(
        chamfer.text, _xy(),
        SketchStroke('line', (0.010, 0.005), mid),
        None, target, link=True))
    _check(apply_snapped_stroke(
        chamfer.text, _xy(),
        SketchStroke('point', mid, mid),
        None, target, link=True))
    wall = next(
        item for item in overlay_entities(chamfer.text, _xy())
        if isinstance(item, OverlayLine) and item.start_name == 'C'
        and item.end_name == 'D')
    _check(apply_endpoint_drag(
        chamfer.text, _xy(),
        EndpointDrag(
            line=wall, role='end', point_name='D',
            from_uv=wall.end_uv, target=target),
        link=True))


def test_intersection_after_fillet_executes_and_solves():
    fillet_cross = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 20.0 * mm, name='C')
    D = sk.point(0.0 * mm, 20.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(B, C, name='L2')
    L3 = sk.line(C, D, name='L3')
    L4 = sk.line(D, A, name='L4')
    X = sk.point(10.0 * mm, -10.0 * mm, name='X')
    Y = sk.point(10.0 * mm, 30.0 * mm, name='Y')
    Lx = sk.line(X, Y, name='Lx')
    P = sk.point(25.0 * mm, 15.0 * mm, name='P')
    Q = sk.point(30.0 * mm, 15.0 * mm, name='Q')
    Lq = sk.line(P, Q, name='Lq')
    sk.constrain(
        sk.horizontal(L1), sk.horizontal(L3),
        sk.vertical(L2), sk.vertical(L4),
    )
    sk.fillet(L1, L2, 5.0 * mm)
    return sk
'''
    assert 'sk.fillet(' in fillet_cross
    entities = overlay_entities(fillet_cross, _xy())
    at = (0.010, 0.0)
    target = snap_target_at(at, entities, px_per_m=PX)
    assert target is not None
    assert target.kind == KIND_INTERSECTION
    assert {target.line_name, target.other_name} == {'L1', 'Lx'}

    stroke = apply_snapped_stroke(
        fillet_cross, _xy(),
        SketchStroke('line', (0.025, 0.015), target.uv),
        None, target, link=True)
    assert isinstance(stroke, SourceEdit), stroke
    assert stroke.summary != UNBOUND_CURVE_STATUS
    assert stroke.text.count('sk.on_curve(') == 2
    _solve_profile(stroke.text)

    point = apply_snapped_stroke(
        fillet_cross, _xy(),
        SketchStroke('point', target.uv, target.uv),
        None, target, link=True)
    assert isinstance(point, SourceEdit), point
    assert point.summary != UNBOUND_CURVE_STATUS
    assert point.text.count('sk.on_curve(') == 2
    _solve_profile(point.text)

    lq = next(
        item for item in entities
        if isinstance(item, OverlayLine) and item.write_name == 'Lq')
    drag = apply_endpoint_drag(
        fillet_cross, _xy(),
        EndpointDrag(
            line=lq, role='end', point_name='Q',
            from_uv=lq.end_uv, target=target),
        link=True)
    assert isinstance(drag, SourceEdit), drag
    assert drag.summary != UNBOUND_CURVE_STATUS
    assert 'sk.on_curve(' in drag.text
    _solve_profile(drag.text)


def test_on_curve_onto_construction_line_writes_wrapper_name_and_solves():
    from tests.test_ui_sketch_construction import WRAPPED

    entities = overlay_entities(WRAPPED, _xy())
    alias = next(
        item for item in entities
        if isinstance(item, OverlayLine) and item.construction_name)
    assert alias.write_name == 'CL'
    target = snap_target_at((0.028, 0.007), (alias,), px_per_m=PX)
    assert target is not None
    assert target.kind == KIND_ON_CURVE
    assert target.line_name == 'CL'
    got = apply_snapped_stroke(
        WRAPPED, _xy(),
        SketchStroke('line', (0.010, 0.010), target.uv),
        None, target, link=True)
    assert isinstance(got, SourceEdit), got
    assert got.summary != UNBOUND_CURVE_STATUS
    assert 'sk.constrain(sk.on_curve(' in got.text
    assert ', CL)' in got.text
    _solve_profile(got.text)


def test_on_curve_after_toggling_target_to_construction_solves():
    from kenforma.ui.sketch_construction import toggle_construction
    from tests.test_ui_sketch_construction import NAMED

    line = next(
        item for item in overlay_entities(NAMED, _xy())
        if isinstance(item, OverlayLine) and item.write_name == 'L1')
    wrapped = toggle_construction(NAMED, _xy(), (line,))
    assert isinstance(wrapped, SourceEdit), wrapped
    assert 'sk.construction(' in wrapped.text
    alias = next(
        item for item in overlay_entities(wrapped.text, _xy())
        if isinstance(item, OverlayLine) and item.construction_name)
    target = snap_target_at((0.028, 0.007), (alias,), px_per_m=PX)
    assert target is not None
    assert target.kind == KIND_ON_CURVE
    assert target.line_name == alias.write_name
    got = apply_snapped_stroke(
        wrapped.text, _xy(),
        SketchStroke('line', (0.010, 0.010), target.uv),
        None, target, link=True)
    assert isinstance(got, SourceEdit), got
    assert 'sk.on_curve(' in got.text
    assert f', {alias.write_name})' in got.text
    _solve_profile(got.text)


def test_on_curve_onto_keyword_only_name_binds_and_solves():
    """KR-A S1: ``name='L1'`` with no assignment still gets a naming span."""
    source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    sk.line(A, B, name='L1')
    return sk
'''
    assert 'L1 = ' not in source
    entities = overlay_entities(source, _xy())
    line = next(item for item in entities if isinstance(item, OverlayLine))
    assert line.write_name == 'L1'
    target = snap_target_at((0.028, 0.007), entities, px_per_m=PX)
    assert target is not None
    assert target.kind == KIND_ON_CURVE
    assert target.line_name == 'L1'
    got = apply_snapped_stroke(
        source, _xy(),
        SketchStroke('line', (0.010, 0.010), target.uv),
        None, target, link=True)
    assert isinstance(got, SourceEdit), got
    assert "L1 = sk.line(A, B, name='L1')" in got.text
    assert 'sk.on_curve(' in got.text
    assert ', L1)' in got.text
    _solve_profile(got.text)


def test_both_ends_on_same_unnamed_line_name_it_once():
    entities = _cross_entities(UNNAMED_CROSS)
    start = snap_target_at((0.028, 0.017), entities, px_per_m=PX)
    end = snap_target_at(CROSS_AT, entities, px_per_m=PX)
    assert start is not None and start.kind == KIND_ON_CURVE
    assert end is not None and end.kind == KIND_INTERSECTION
    got = apply_snapped_stroke(
        UNNAMED_CROSS, _xy(),
        SketchStroke('line', start.uv, end.uv),
        start, end, link=True)
    assert isinstance(got, SourceEdit), got
    assert 'L0 = L1 = sk.line(' not in got.text
    assert 'L0 = L0 = sk.line(' not in got.text
    assert got.text.count('L0 = sk.line(A, B)') == 1
    assert got.text.count('L1 = sk.line(C, D)') == 1
    assert '    L0 = sk.line(A, B)\n    L1 = sk.line(C, D)\n' in got.text
    assert 'sk.constrain(sk.on_curve(E, L0))' in got.text
    assert 'sk.constrain(sk.on_curve(F, L0), sk.on_curve(F, L1))' in got.text
    _solve_profile(got.text)


def test_arc_off_span_cursor_is_not_on_curve():
    import math

    entities = _cross_entities()
    # A1: centre (-10 mm, 20 mm), r = 8 mm, sweep 0°..90°.
    centre = (-0.010, 0.020)
    radius = 0.008
    off = math.radians(-12.0)
    near_end = (
        centre[0] + radius * math.cos(off),
        centre[1] + radius * math.sin(off),
    )
    near = snap_target_at(near_end, entities, px_per_m=PX)
    assert near is None or near.kind != KIND_ON_CURVE
    back = math.radians(180.0)
    far = (
        centre[0] + radius * math.cos(back),
        centre[1] + radius * math.sin(back),
    )
    missed = snap_target_at(far, entities, px_per_m=PX)
    assert missed is None or missed.kind != KIND_ON_CURVE


LINE_CIRCLE_AT = (0.018, 0.010)
LINE_ARC_AT = ((0.020 ** 2 - 0.014 ** 2) ** 0.5, 0.014)
_CIRCLE_H = (0.015 ** 2 - 0.010 ** 2) ** 0.5
CIRCLE_CIRCLE_AT = (0.020, 0.020 + _CIRCLE_H)
ARC_ROUND_AT = CIRCLE_CIRCLE_AT


def _assert_crossing(got, names, at):
    assert got is not None
    assert got.kind == KIND_INTERSECTION
    assert abs(got.uv[0] - at[0]) <= 1e-9
    assert abs(got.uv[1] - at[1]) <= 1e-9
    assert {got.line_name, got.other_name} == set(names)
    status = snap_status(got)
    assert status.startswith('Intersection ')
    assert ' × ' in status
    for name in names:
        assert name in status
    hover = snap_hover(got)
    assert hover is not None
    assert hover.badge == 'intersection'
    assert hover.status == status
    assert snap_indicator_kind(got) == 'intersection'
    assert snap_indicator_kind(hover) == 'intersection'


def _write_crossing(source, target, start=(0.005, 0.025)):
    stroke = SketchStroke('line', start, target.uv)
    got = apply_snapped_stroke(
        source, _xy(), stroke, None, target, link=True)
    assert isinstance(got, SourceEdit), got
    assert got.edits
    assert apply_spans(source, got.edits) == got.text
    return got


class TestArcCircleIntersection:
    """#2921 gap 2: line×arc, line×circle, arc/circle×arc/circle."""

    def test_line_circle_within_eight_px_lands_exactly(self):
        entities = _entities(LINE_CIRCLE)
        near = (LINE_CIRCLE_AT[0] - 0.007, LINE_CIRCLE_AT[1])
        got = snap_target_at(near, entities, px_per_m=PX)
        _assert_crossing(got, ('C1', 'L1'), LINE_CIRCLE_AT)

    def test_line_arc_within_eight_px_lands_exactly(self):
        entities = _entities(LINE_ARC)
        near = (LINE_ARC_AT[0], LINE_ARC_AT[1] + 0.007)
        got = snap_target_at(near, entities, px_per_m=PX)
        _assert_crossing(got, ('A1', 'L1'), LINE_ARC_AT)

    def test_circle_circle_within_eight_px_lands_exactly(self):
        entities = _entities(CIRCLE_CIRCLE)
        near = (CIRCLE_CIRCLE_AT[0], CIRCLE_CIRCLE_AT[1] + 0.007)
        got = snap_target_at(near, entities, px_per_m=PX)
        _assert_crossing(got, ('C1', 'C2'), CIRCLE_CIRCLE_AT)

    def test_arc_circle_within_eight_px_lands_exactly(self):
        entities = _entities(ARC_CIRCLE)
        near = (ARC_ROUND_AT[0], ARC_ROUND_AT[1] + 0.007)
        got = snap_target_at(near, entities, px_per_m=PX)
        _assert_crossing(got, ('A2', 'C1'), ARC_ROUND_AT)

    def test_arc_arc_within_eight_px_lands_exactly(self):
        entities = _entities(ARC_ARC)
        near = (ARC_ROUND_AT[0], ARC_ROUND_AT[1] + 0.007)
        got = snap_target_at(near, entities, px_per_m=PX)
        _assert_crossing(got, ('A1', 'A2'), ARC_ROUND_AT)

    def test_line_circle_writes_two_on_curve_in_one_block(self):
        entities = _entities(LINE_CIRCLE)
        target = snap_target_at(LINE_CIRCLE_AT, entities, px_per_m=PX)
        got = _write_crossing(LINE_CIRCLE, target)
        block = got.text.split('def profile(sk):', 1)[1]
        assert block.index('sk.line(') < block.index('return sk')
        assert got.text.count('sk.on_curve(') == 2
        assert 'sk.on_curve(' in got.text and ', L1)' in got.text
        assert ', C1)' in got.text
        assert _on_curve_kinds(got.text).count('on_curve') == 2
        _solve_profile(got.text)

    def test_line_arc_writes_two_on_curve_in_one_block(self):
        entities = _entities(LINE_ARC)
        target = snap_target_at(LINE_ARC_AT, entities, px_per_m=PX)
        got = _write_crossing(LINE_ARC, target, start=(0.010, 0.020))
        assert got.text.count('sk.on_curve(') == 2
        assert ', L1)' in got.text and ', A1)' in got.text
        assert _on_curve_kinds(got.text).count('on_curve') == 2
        _solve_profile(got.text)

    def test_circle_circle_writes_two_on_curve_in_one_block(self):
        entities = _entities(CIRCLE_CIRCLE)
        target = snap_target_at(CIRCLE_CIRCLE_AT, entities, px_per_m=PX)
        got = _write_crossing(CIRCLE_CIRCLE, target)
        assert got.text.count('sk.on_curve(') == 2
        assert ', C1)' in got.text and ', C2)' in got.text
        assert _on_curve_kinds(got.text).count('on_curve') == 2
        _solve_profile(got.text)

    def test_a_point_click_on_a_line_circle_writes_both(self):
        entities = _entities(LINE_CIRCLE)
        target = snap_target_at(LINE_CIRCLE_AT, entities, px_per_m=PX)
        stroke = SketchStroke('point', target.uv, target.uv)
        got = apply_snapped_stroke(
            LINE_CIRCLE, _xy(), stroke, None, target, link=True)
        assert isinstance(got, SourceEdit), got
        assert got.text.count('sk.on_curve(') == 2
        assert _on_curve_kinds(got.text).count('on_curve') == 2
        _solve_profile(got.text)

    def test_unnamed_line_circle_gets_non_overlapping_naming_spans(self):
        entities = _entities(UNNAMED_LINE_CIRCLE)
        target = snap_target_at(LINE_CIRCLE_AT, entities, px_per_m=PX)
        assert target is not None
        assert target.kind == KIND_INTERSECTION
        got = _write_crossing(UNNAMED_LINE_CIRCLE, target)
        assert len(got.edits) >= 2
        _spans_do_not_overlap(got.edits)
        assert ' = sk.line(A, B)' in got.text
        assert ' = sk.circle(O, 12.0 * mm)' in got.text
        assert got.text.count('sk.on_curve(') == 2
        assert _on_curve_kinds(got.text).count('on_curve') == 2
        _solve_profile(got.text)

    def test_named_point_on_the_crossing_still_wins(self):
        entities = _entities(LINE_CIRCLE_WITH_POINT)
        got = snap_target_at(LINE_CIRCLE_AT, entities, px_per_m=PX)
        assert got is not None
        assert got.kind == KIND_POINT
        assert got.point_name == 'R'

    def test_intersection_beats_centre_midpoint_and_on_curve(self):
        entities = _entities(LINE_CIRCLE)
        # 3 mm toward the centre — on-curve is 0, centre is 9 mm out.
        near = (LINE_CIRCLE_AT[0] + 0.003, LINE_CIRCLE_AT[1])
        got = snap_target_at(near, entities, px_per_m=PX)
        assert got is not None
        assert got.kind == KIND_INTERSECTION
        assert {got.line_name, got.other_name} == {'C1', 'L1'}

    def test_placement_gate_keeps_the_crossing(self):
        entities = _entities(LINE_CIRCLE)
        crossing = snap_target_at(
            LINE_CIRCLE_AT, entities, px_per_m=PX, allow_on_curve=False)
        assert crossing is not None
        assert crossing.kind == KIND_INTERSECTION

    def test_idle_hover_on_a_curve_body_is_not_an_intersection(self):
        entities = _entities(LINE_CIRCLE)
        # Top of C1, 12 mm from the centre and from either crossing.
        body = (0.030, 0.022)
        hover = entity_hover_at(body, entities, px_per_m=PX)
        assert hover is not None
        assert hover.entity.name == 'C1'
        assert hover.dot is None
        assert snap_indicator_kind(hover) == ''
        idle = snap_target_at(
            body, entities, px_per_m=PX, allow_on_curve=False)
        assert idle is None or idle.kind != KIND_INTERSECTION

    def test_s_and_ctrl_skip_a_line_circle_crossing(self):
        entities = _entities(LINE_CIRCLE)
        raw = (LINE_CIRCLE_AT[0] - 0.004, LINE_CIRCLE_AT[1])
        uv, target = pointer_snap(raw, entities, px_per_m=PX)
        assert target is not None
        assert target.kind == KIND_INTERSECTION
        skipped, skip_t = pointer_snap(
            raw, entities, px_per_m=PX, skip=True)
        assert skip_t is None
        assert skipped == raw
        off, off_t = pointer_snap(
            raw, entities, px_per_m=PX, snap_on=False)
        assert off_t is None
        assert off == raw

    def test_unlinked_writes_snapped_coordinates_without_on_curve(self):
        entities = _entities(LINE_CIRCLE)
        target = snap_target_at(LINE_CIRCLE_AT, entities, px_per_m=PX)
        stroke = SketchStroke('line', (0.005, 0.025), target.uv)
        got = apply_snapped_stroke(
            LINE_CIRCLE, _xy(), stroke, None, target, link=False)
        assert isinstance(got, SourceEdit), got
        inserted = got.text.split('def profile')[1]
        assert 'sk.on_curve' not in inserted
        assert '18.0 * mm, 10.0 * mm' in inserted

    def test_one_undo_object_for_line_circle(self):
        entities = _entities(LINE_CIRCLE)
        target = snap_target_at(LINE_CIRCLE_AT, entities, px_per_m=PX)
        got = _write_crossing(LINE_CIRCLE, target)
        assert isinstance(got.edits, tuple)
        assert got.edits

    def test_endpoint_drag_onto_line_circle_writes_on_curve(self):
        entities = _entities(LINE_CIRCLE)
        target = snap_target_at(LINE_CIRCLE_AT, entities, px_per_m=PX)
        l2 = _named(entities, OverlayLine, 'L2')
        drag = EndpointDrag(
            line=l2, role='end', point_name='Q',
            from_uv=l2.end_uv, target=target)
        got = apply_endpoint_drag(LINE_CIRCLE, _xy(), drag, link=True)
        assert isinstance(got, SourceEdit), got
        assert apply_spans(LINE_CIRCLE, got.edits) == got.text
        assert got.text.count('sk.on_curve(') == 2
        assert 'sk.on_curve(Q, L1)' in got.text or 'sk.on_curve(Q, C1)' in got.text
        _solve_profile(got.text)

    def test_shared_endpoint_on_a_circle_is_not_an_intersection(self):
        entities = _entities(LINE_ON_CIRCLE_END)
        line = _named(entities, OverlayLine, 'L1')
        got = snap_target_at(line.start_uv, entities, px_per_m=PX)
        assert got.kind in (KIND_ENDPOINT, KIND_POINT)
        assert got.kind != KIND_INTERSECTION

    def test_arc_off_span_crossing_is_not_an_intersection(self):
        # The supporting circle of A1 also meets y = 14 mm at −x, off 0°..90°.
        entities = _entities(LINE_ARC)
        off = (-LINE_ARC_AT[0], LINE_ARC_AT[1])
        got = snap_target_at(off, entities, px_per_m=PX)
        assert got is None or got.kind != KIND_INTERSECTION or (
            {got.line_name, got.other_name} != {'A1', 'L1'})

    def test_link_check_accepts_a_line_circle_write(self):
        set_link_check(None)
        try:
            entities = _entities(LINE_CIRCLE)
            target = snap_target_at(LINE_CIRCLE_AT, entities, px_per_m=PX)
            edit = _write_crossing(LINE_CIRCLE, target)
            got = check_snap_link(edit.text, _xy(), budget_s=5.0)
            assert got.error == ''
            assert got.linked is True
            assert got.overdefined is False
        finally:
            set_link_check(None)


def test_line_circle_micro_secant_still_crosses():
    from kenforma.ui.sketch_snap import _line_circle_points

    half = 5e-7
    got = _line_circle_points(
        (-half, 0.0), (half, 0.0), (0.0, 0.0), half * 0.5)
    assert len(got) == 2
    xs = sorted(p[0] for p in got)
    assert abs(xs[0] + half * 0.5) <= 1e-18
    assert abs(xs[1] - half * 0.5) <= 1e-18


def test_concentric_circles_are_not_a_crossing():
    from kenforma.ui.sketch_snap import _circle_circle_points

    assert _circle_circle_points((0.0, 0.0), 0.010, (0.0, 0.0), 0.008) == []
    assert _circle_circle_points((0.0, 0.0), 0.010, (1e-16, 0.0), 0.010) == []

