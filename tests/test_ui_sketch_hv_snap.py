"""
H/V inference on top of phase-B point snap (#2921 item A).

No Qt. Angle tolerance, point-snap precedence, Ctrl skip, and the
horizontal / vertical write. The toolbar half is
``tests/test_ui_sketch_hv_snap_display.py``.
"""

from __future__ import annotations

import math

from kenforma.ui.sketch_constraint import OverlayLine, overlay_entities
from kenforma.ui.sketch_draw import SketchStroke
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_snap import (
    HV_SNAP_ANGLE_DEG, KIND_HORIZONTAL, KIND_POINT, KIND_VERTICAL,
    SNAP_HIT_PX, SNAP_OFF_CHIP, EndpointDrag, SnapTarget,
    apply_endpoint_drag, apply_snapped_stroke, apply_spans, check_snap_link,
    hv_snap, pointer_snap, set_link_check, snap_target_at,
)
from kenforma.ui.sketch_entity_feedback import DEFAULT_PX_PER_M


SOURCE = '''\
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

PX = 1000.0


def _xy():
    return place_on_standard('xy')


def _entities():
    got = overlay_entities(SOURCE, _xy())
    assert not hasattr(got, 'message')
    return got


def _named(entities, cls, name):
    return next(
        item for item in entities
        if isinstance(item, cls) and item.name == name)


def _end_at(start, angle_deg, length=0.040):
    rad = math.radians(angle_deg)
    return (start[0] + length * math.cos(rad),
            start[1] + length * math.sin(rad))


class TestHvMaths:

    def test_tolerance_is_three_degrees(self):
        assert HV_SNAP_ANGLE_DEG == 3.0
        assert SNAP_HIT_PX == 8.0
        assert SNAP_OFF_CHIP == 'Snap off'

    def test_exactly_horizontal(self):
        start = (0.0, 0.010)
        got = hv_snap(start, (0.040, 0.010))
        assert got is not None
        assert got.kind == KIND_HORIZONTAL
        assert got.uv == (0.040, 0.010)
        assert got.badge == 'H'

    def test_exactly_vertical(self):
        start = (0.010, 0.0)
        got = hv_snap(start, (0.010, 0.040))
        assert got is not None
        assert got.kind == KIND_VERTICAL
        assert got.uv == (0.010, 0.040)
        assert got.badge == 'V'

    def test_inside_tolerance_snaps_horizontal(self):
        start = (0.0, 0.0)
        inside = _end_at(start, 2.0)
        got = hv_snap(start, inside)
        assert got is not None
        assert got.kind == KIND_HORIZONTAL
        assert got.uv == (inside[0], start[1])

    def test_on_tolerance_snaps_horizontal(self):
        start = (0.0, 0.0)
        run = 0.040
        rise = run * math.tan(math.radians(HV_SNAP_ANGLE_DEG))
        got = hv_snap(start, (run, rise))
        assert got is not None
        assert got.kind == KIND_HORIZONTAL

    def test_outside_tolerance_does_not_snap(self):
        start = (0.0, 0.0)
        miss = _end_at(start, HV_SNAP_ANGLE_DEG + 1.0)
        assert hv_snap(start, miss) is None

    def test_inside_tolerance_snaps_vertical(self):
        start = (0.0, 0.0)
        inside = _end_at(start, 88.0)
        got = hv_snap(start, inside)
        assert got is not None
        assert got.kind == KIND_VERTICAL
        assert got.uv == (start[0], inside[1])

    def test_outside_vertical_does_not_snap(self):
        start = (0.0, 0.0)
        miss = _end_at(start, 86.0)
        assert hv_snap(start, miss) is None

    def test_forty_five_degrees_is_neither(self):
        start = (0.0, 0.0)
        assert hv_snap(start, _end_at(start, 45.0)) is None

    def test_zero_length_does_not_snap(self):
        assert hv_snap((0.0, 0.0), (0.0, 0.0)) is None

    def test_negative_quadrant_is_still_horizontal(self):
        start = (0.0, 0.0)
        got = hv_snap(start, _end_at(start, -2.0))
        assert got is not None
        assert got.kind == KIND_HORIZONTAL

    def test_long_line_high_zoom_uses_eight_px_band(self):
        """100 mm at 6000 px/m: 2.9° is ~30 px, the old cone's grab."""
        start = (0.0, 0.0)
        length = 0.100
        px = 6000.0
        end = _end_at(start, 2.9, length)
        assert abs(end[1]) * px > SNAP_HIT_PX
        assert hv_snap(start, end, px_per_m=px) is None
        hit = (length, SNAP_HIT_PX / px)
        got = hv_snap(start, hit, px_per_m=px)
        assert got is not None
        assert got.kind == KIND_HORIZONTAL
        miss = (length, (SNAP_HIT_PX + 1.0) / px)
        assert hv_snap(start, miss, px_per_m=px) is None

    def test_long_line_low_zoom_still_snaps_inside_three_deg(self):
        start = (0.0, 0.0)
        length = 0.100
        px = 1000.0
        end = _end_at(start, 2.9, length)
        assert abs(end[1]) * px < SNAP_HIT_PX
        got = hv_snap(start, end, px_per_m=px)
        assert got is not None
        assert got.kind == KIND_HORIZONTAL

    def test_short_line_high_zoom_hits_inside_eight_px(self):
        start = (0.0, 0.0)
        length = 0.010
        px = 6000.0
        end = _end_at(start, 2.9, length)
        assert abs(end[1]) * px < SNAP_HIT_PX
        got = hv_snap(start, end, px_per_m=px)
        assert got is not None
        assert got.kind == KIND_HORIZONTAL

    def test_short_line_low_zoom_three_deg_is_the_ceiling(self):
        start = (0.0, 0.0)
        length = 0.010
        px = 1000.0
        wide = (length, SNAP_HIT_PX / px)
        assert math.degrees(math.atan2(wide[1], wide[0])) > HV_SNAP_ANGLE_DEG
        assert hv_snap(start, wide, px_per_m=px) is None
        inside = _end_at(start, 2.9, length)
        got = hv_snap(start, inside, px_per_m=px)
        assert got is not None
        assert got.kind == KIND_HORIZONTAL

    def test_vertical_long_line_high_zoom_uses_eight_px_band(self):
        start = (0.0, 0.0)
        length = 0.100
        px = 6000.0
        hit = (SNAP_HIT_PX / px, length)
        got = hv_snap(start, hit, px_per_m=px)
        assert got is not None
        assert got.kind == KIND_VERTICAL
        miss = ((SNAP_HIT_PX + 1.0) / px, length)
        assert hv_snap(start, miss, px_per_m=px) is None


class TestPointerPrecedence:

    def setup_method(self):
        self.entities = _entities()
        self.line = _named(self.entities, OverlayLine, 'L1')
        self.start = (0.0, 0.0)

    def test_point_snap_wins_over_hv(self):
        # 1 mm above B: within 8 px and about 1.4° from horizontal.
        cursor = (self.line.end_uv[0], self.line.end_uv[1] + 0.001)
        snapped, target = pointer_snap(
            cursor, self.entities, start_uv=self.start, px_per_m=PX)
        assert target is not None
        assert target.kind == KIND_POINT
        assert target.point_name == 'B'
        assert snapped == self.line.end_uv

    def test_ctrl_skips_point_and_hv(self):
        cursor = (self.line.end_uv[0], self.line.end_uv[1] + 0.001)
        snapped, target = pointer_snap(
            cursor, self.entities, start_uv=self.start, skip=True, px_per_m=PX)
        assert target is None
        assert snapped == cursor

    def test_snap_off_skips_point_and_hv(self):
        cursor = _end_at(self.start, 1.0)
        snapped, target = pointer_snap(
            cursor, self.entities, start_uv=self.start, snap_on=False,
            px_per_m=PX)
        assert target is None
        assert snapped == cursor

    def test_hv_when_no_point_is_near(self):
        cursor = _end_at((0.0, 0.020), 2.0, length=0.020)
        snapped, target = pointer_snap(
            cursor, self.entities, start_uv=(0.0, 0.020), px_per_m=PX)
        assert target is not None
        assert target.kind == KIND_HORIZONTAL
        assert snapped == (cursor[0], 0.020)

    def test_no_start_means_no_hv(self):
        cursor = _end_at((0.0, 0.020), 2.0, length=0.020)
        snapped, target = pointer_snap(
            cursor, self.entities, start_uv=None, px_per_m=PX)
        assert target is None
        assert snapped == cursor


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


class TestWrites:

    def test_horizontal_commit_writes_the_constraint(self):
        start = (0.010, 0.010)
        end = (0.030, 0.010)
        target = hv_snap(start, end)
        stroke = SketchStroke('line', start, target.uv)
        got = apply_snapped_stroke(
            SOURCE, _xy(), stroke, None, target, link=True)
        assert isinstance(got, SourceEdit), got
        assert apply_spans(SOURCE, got.edits) == got.text
        assert 'line = sk.line(' in got.text
        assert 'sk.constrain(sk.horizontal(line))' in got.text
        assert "name='line'" not in got.text
        _assert_run_clean(got.text)

    def test_default_link_check_links_a_horizontal_snap(self):
        set_link_check(None)
        start = (0.010, 0.010)
        end = (0.030, 0.010)
        target = hv_snap(start, end)
        stroke = SketchStroke('line', start, target.uv)
        edit = apply_snapped_stroke(
            SOURCE, _xy(), stroke, None, target, link=True)
        assert isinstance(edit, SourceEdit), edit
        assert 'sk.constrain(sk.horizontal(line))' in edit.text
        got = check_snap_link(edit.text, _xy(), budget_s=5.0)
        assert got.linked is True
        assert got.overdefined is False

    def test_vertical_commit_writes_the_constraint(self):
        start = (0.010, 0.010)
        end = (0.010, 0.030)
        target = hv_snap(start, end)
        stroke = SketchStroke('line', start, target.uv)
        got = apply_snapped_stroke(
            SOURCE, _xy(), stroke, None, target, link=True)
        assert isinstance(got, SourceEdit), got
        assert 'sk.constrain(sk.vertical(line))' in got.text
        _assert_run_clean(got.text)

    def test_unlinked_hv_snaps_geometry_without_a_relation(self):
        start = (0.010, 0.010)
        end = (0.030, 0.011)
        target = hv_snap(start, end)
        stroke = SketchStroke('line', start, target.uv)
        got = apply_snapped_stroke(
            SOURCE, _xy(), stroke, None, target, link=False)
        assert isinstance(got, SourceEdit), got
        body = got.text.split('def profile')[1]
        assert 'sk.constrain(sk.horizontal' not in body
        assert '10.0 * mm' in body
        assert "30.0 * mm, 10.0 * mm" in body or '0.030' not in body

    def test_point_snap_does_not_write_hv(self):
        entities = _entities()
        line = _named(entities, OverlayLine, 'L1')
        target = snap_target_at(line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        stroke = SketchStroke('line', (0.010, 0.010), target.uv)
        got = apply_snapped_stroke(
            SOURCE, _xy(), stroke, None, target, link=True)
        assert isinstance(got, SourceEdit), got
        assert 'sk.constrain(sk.horizontal' not in got.text
        assert 'sk.constrain(sk.vertical' not in got.text

    def test_endpoint_drag_on_a_horizontal_line_writes_no_second_relation(self):
        source = SOURCE.replace(
            "    L1 = sk.line(A, B, name='L1')\n    return sk",
            "    L1 = sk.line(A, B, name='L1')\n"
            "    sk.constrain(sk.horizontal(L1))\n    return sk",
        )
        placed = _xy()
        entities = overlay_entities(source, placed)
        assert not hasattr(entities, 'message')
        line = _named(entities, OverlayLine, 'L1')
        target = hv_snap(line.start_uv, (0.035, 0.001))
        assert target is not None
        drag = EndpointDrag(
            line=line, role='end', point_name='B',
            from_uv=line.end_uv, target=target)
        got = apply_endpoint_drag(source, placed, drag, link=True)
        assert isinstance(got, SourceEdit), got
        assert got.text.count('sk.horizontal(L1)') == 1
        assert "B = sk.point(35.0 * mm, 0.0 * mm" in got.text

    def test_endpoint_drag_writes_horizontal(self):
        entities = _entities()
        line = _named(entities, OverlayLine, 'L1')
        target = hv_snap(line.start_uv, (0.035, 0.001))
        assert target is not None
        assert target.uv == (0.035, 0.0)
        drag = EndpointDrag(
            line=line, role='end', point_name='B',
            from_uv=line.end_uv, target=target)
        got = apply_endpoint_drag(SOURCE, _xy(), drag, link=True)
        assert isinstance(got, SourceEdit), got
        assert apply_spans(SOURCE, got.edits) == got.text
        assert 'sk.constrain(sk.horizontal(L1))' in got.text
        assert "B = sk.point(35.0 * mm, 0.0 * mm" in got.text

    def test_endpoint_drag_unlinked_moves_the_point(self):
        entities = _entities()
        line = _named(entities, OverlayLine, 'L1')
        target = SnapTarget(kind=KIND_VERTICAL, uv=(line.start_uv[0], 0.025))
        drag = EndpointDrag(
            line=line, role='end', point_name='B',
            from_uv=line.end_uv, target=target)
        got = apply_endpoint_drag(SOURCE, _xy(), drag, link=False)
        assert isinstance(got, SourceEdit), got
        assert 'sk.constrain(sk.vertical' not in got.text
        assert "B = sk.point(0.0 * mm, 25.0 * mm" in got.text

    def test_zero_length_hv_drag_is_refused(self):
        entities = _entities()
        line = _named(entities, OverlayLine, 'L1')
        target = SnapTarget(kind=KIND_HORIZONTAL, uv=line.start_uv)
        drag = EndpointDrag(
            line=line, role='end', point_name='B',
            from_uv=line.end_uv, target=target)
        got = apply_endpoint_drag(SOURCE, _xy(), drag, link=True)
        assert isinstance(got, Refusal), got
        assert 'no length' in str(got).lower()


EXPLICIT_L1_UNNAMED = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    E = sk.point(10.0 * mm, 10.0 * mm, name='E')
    F = sk.point(20.0 * mm, 12.0 * mm, name='F')
    sk.line(E, F)
    return sk
'''

UNNAMED_DIAGONAL = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 5.0 * mm, name='B')
    sk.line(A, B)
    return sk
'''


def _assert_ui_line_names_match(source, func_name='profile', *,
                                form_a_name=None):
    """Form B: matching ``name=``. Form A: variable binds one live line."""
    import ast
    from kenforma.ui.sketch_emit import _auto_names_in
    from kenforma.units import execute_kenforma_source

    tree = ast.parse(source)
    func = next(
        node for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == func_name)
    sketch = execute_kenforma_source(source)[func_name]()
    autos = _auto_names_in(func)
    found = False
    form_a = []
    for stmt in func.body:
        if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1:
            continue
        target = stmt.targets[0]
        call = stmt.value
        if not (isinstance(target, ast.Name)
                and isinstance(call, ast.Call)
                and isinstance(call.func, ast.Attribute)
                and call.func.attr == 'line'):
            continue
        found = True
        name_kw = next(
            (kw.value.value for kw in call.keywords
             if kw.arg == 'name' and isinstance(kw.value, ast.Constant)
             and isinstance(kw.value.value, str)),
            None)
        if name_kw is not None:
            assert name_kw == target.id
            assert target.id in sketch._lines
            assert sketch._lines[target.id].name == target.id
        else:
            lineno = int(getattr(call, 'lineno', 0) or stmt.lineno or 0)
            form_a.append((target.id, autos[lineno]))
    if form_a_name is not None:
        assert len(form_a) == 1
        var, kernel = form_a[0]
        live = sketch._lines[kernel]
        assert live is sketch._lines[kernel]
        assert live.name == form_a_name
        assert kernel == form_a_name
        assert var  # bound; may differ from the kernel name
    assert found


def _vertical_var(source):
    import ast
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and func.attr == 'vertical'):
            continue
        if node.args and isinstance(node.args[0], ast.Name):
            return node.args[0].id
    return None


class TestIssue3143Naming:

    def test_explicit_L1_then_unnamed_line_then_vertical_stroke_writes_the_relation(
            self):
        start = (0.010, 0.010)
        end = _end_at(start, 88.0)
        target = hv_snap(start, end)
        assert target is not None
        assert target.kind == KIND_VERTICAL
        stroke = SketchStroke('line', start, target.uv)
        got = apply_snapped_stroke(
            EXPLICIT_L1_UNNAMED, _xy(), stroke, None, target, link=True)
        assert isinstance(got, SourceEdit), got
        var = _vertical_var(got.text)
        assert var is not None
        assert f'sk.constrain(sk.vertical({var}))' in got.text
        from kenforma.units import execute_kenforma_source
        sketch = execute_kenforma_source(got.text)['profile']()
        assert sketch._lines
        assert var == 'line'
        _assert_run_clean(got.text)
        _assert_ui_line_names_match(got.text, form_a_name='L2')

    def test_endpoint_drag_hv_on_unnamed_line_writes_the_relation(self):
        placed = _xy()
        entities = overlay_entities(UNNAMED_DIAGONAL, placed)
        assert not hasattr(entities, 'message')
        line = next(item for item in entities if isinstance(item, OverlayLine))
        assert not line.write_name
        target = hv_snap(line.start_uv, (line.start_uv[0], 0.030))
        assert target is not None
        assert target.kind == KIND_VERTICAL
        drag = EndpointDrag(
            line=line, role='end', point_name='B',
            from_uv=line.end_uv, target=target)
        got = apply_endpoint_drag(UNNAMED_DIAGONAL, placed, drag, link=True)
        assert isinstance(got, SourceEdit), got
        var = _vertical_var(got.text)
        assert var is not None
        assert f'sk.constrain(sk.vertical({var}))' in got.text
        from kenforma.units import execute_kenforma_source
        sketch = execute_kenforma_source(got.text)['profile']()
        live = sketch._lines
        assert live
        _assert_run_clean(got.text)
        _assert_ui_line_names_match(got.text, form_a_name='L0')

    def test_apply_hv_endpoint_binds_by_variable_with_no_name_keyword(self):
        entities = overlay_entities(UNNAMED_DIAGONAL, _xy())
        line = next(item for item in entities if isinstance(item, OverlayLine))
        target = hv_snap(line.start_uv, (line.start_uv[0], 0.030))
        drag = EndpointDrag(
            line=line, role='end', point_name='B',
            from_uv=line.end_uv, target=target)
        got = apply_endpoint_drag(UNNAMED_DIAGONAL, _xy(), drag, link=True)
        assert isinstance(got, SourceEdit), got
        var = _vertical_var(got.text)
        assert var is not None
        assert f'{var} = sk.line(' in got.text
        assert f"name='{var}'" not in got.text
        _assert_run_clean(got.text)


def test_hv_stroke_binds_the_new_line_by_variable_with_no_name_keyword():
    start = (0.010, 0.010)
    end = (0.030, 0.010)
    target = hv_snap(start, end)
    stroke = SketchStroke('line', start, target.uv)
    got = apply_snapped_stroke(SOURCE, _xy(), stroke, None, target, link=True)
    assert isinstance(got, SourceEdit), got
    assert 'line = sk.line(' in got.text
    assert 'sk.constrain(sk.horizontal(line))' in got.text
    assert "name='line'" not in got.text
    assert "name='L2'" not in got.text
    _assert_run_clean(got.text)


def test_hv_stroke_line_survives_an_earlier_chamfer_becoming_a_fillet():
    source = '''\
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
    sk.chamfer(L1, L2, 3.0 * mm)
    return sk
'''
    start = (0.010, 0.010)
    end = (0.010, 0.030)
    target = hv_snap(start, end)
    assert target is not None
    stroke = SketchStroke('line', start, target.uv)
    got = apply_snapped_stroke(source, _xy(), stroke, None, target, link=True)
    assert isinstance(got, SourceEdit), got
    swapped = got.text.replace('sk.chamfer(', 'sk.fillet(', 1)
    assert 'sk.fillet(' in swapped
    assert "already exists" not in swapped
    _assert_run_clean(swapped)
