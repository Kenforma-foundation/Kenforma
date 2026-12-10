"""#3231: no hand-rolled sketch name counters outside sketch_emit."""

from __future__ import annotations

import ast
import re
from pathlib import Path

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import OverlayLine, overlay_entities
from kenforma.ui.sketch_construction import toggle_construction
from kenforma.ui.sketch_corner import CornerPlan, commit_corner
from kenforma.ui.sketch_draw import SketchStroke
from kenforma.ui.sketch_emit import (
    apply_center_rectangle,
    apply_line,
    apply_regular_polygon,
    apply_slot,
)
from kenforma.ui.sketch_snap import apply_snapped_stroke
from kenforma.units import execute_kenforma_source
from tests.test_ui_sketch_construction import DRIFTED_CONSTRUCTION_STATUS
from tests.test_ui_sketch_corner import BARE4, DRIFTED, HV, _xy

_UI = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui'
_COUNTER_DEF = re.compile(r'^def _next_(?:entity_)?name\b', re.M)
_WHILE_PREFIX = re.compile(r"while f['\"]\{prefix\}\{n\}")
_USED_NAMES_CALL = re.compile(r'_used_names\(')
_NAME_KW_WRITER = re.compile(
    r"name=\{(?:line_name|wrapper|l[1-4]|a[12]|circ|cl[12]?)!r\}"
    r"|name=f['\"].*\{prefix\}"
    r"|f['\"].*name=['\"]L\{"
    r"|f['\"].*name=['\"][A-Za-z]*\{"
)


def _assert_run_clean(source):
    from kenforma.runner import KenformaRunner
    from kenforma.solver import (
        ConstraintSystemStatus, diagnose_sketch, redundant_constraints,
    )

    result = KenformaRunner().run_source(source)
    assert result.errors == []
    sketch = execute_kenforma_source(source)['profile']()
    assert diagnose_sketch(sketch) is not ConstraintSystemStatus.OVERCONSTRAINED
    assert redundant_constraints(sketch) == ()


def test_no_hand_rolled_sketch_name_counters_outside_sketch_emit():
    offenders = []
    scanned = []
    for path in sorted(_UI.rglob('*.py')):
        if path.name == 'sketch_emit.py':
            continue
        scanned.append(path)
        text = path.read_text(encoding='utf-8')
        if _COUNTER_DEF.search(text) or _WHILE_PREFIX.search(text) \
                or _USED_NAMES_CALL.search(text) \
                or _NAME_KW_WRITER.search(text):
            offenders.append(str(path.relative_to(_UI)))
    assert scanned
    assert offenders == [], offenders


def _assigned_names(source: str) -> set[str]:
    tree = ast.parse(source)
    return {
        node.id for node in ast.walk(tree)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
    }


def _corner_args(source: str) -> list[tuple[str, str]]:
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and func.attr in (
                'fillet', 'chamfer')):
            continue
        if not (isinstance(func.value, ast.Name) and func.value.id == 'sk'):
            continue
        args = [a.id for a in node.args[:2] if isinstance(a, ast.Name)]
        if len(args) == 2:
            found.append((args[0], args[1]))
    return found


def test_fillet_and_chamfer_never_emit_an_unbound_name():
    lines = [
        item for item in overlay_entities(BARE4, _xy())
        if isinstance(item, OverlayLine)
    ]
    assert len(lines) == 4
    for kind in ('fillet', 'chamfer'):
        got = commit_corner(
            BARE4, _xy(), (lines[0], lines[1]),
            CornerPlan(kind=kind, distance_m=0.003))
        assert not isinstance(got, Refusal), (kind, got)
        assigned = _assigned_names(got.text)
        args = _corner_args(got.text)
        assert args
        for left, right in args:
            assert left in assigned, (kind, left, got.text)
            assert right in assigned, (kind, right, got.text)
        execute_kenforma_source(got.text)['profile']()
    named = [
        item for item in overlay_entities(HV, _xy())
        if isinstance(item, OverlayLine)
    ]
    got = commit_corner(
        HV, _xy(), (named[0], named[1]),
        CornerPlan(kind='fillet', distance_m=0.005))
    assert not isinstance(got, Refusal), got
    assigned = _assigned_names(got.text)
    for left, right in _corner_args(got.text):
        assert left in assigned and right in assigned


def test_snapped_stroke_on_a_drifted_file_binds_by_variable():
    from kenforma.ui.sketch_emit import SourceEdit
    got = apply_snapped_stroke(
        DRIFTED, _xy(), SketchStroke('line', (0.010, 0.010), (0.030, 0.010)))
    assert isinstance(got, SourceEdit), got
    assert 'line = sk.line(' in got.text
    assert "name='line'" not in got.text
    assert got.summary == 'Drew a line on XY.'
    execute_kenforma_source(got.text)['profile']()
    _assert_run_clean(got.text)


def test_construction_toggle_on_a_drifted_file_binds_by_variable():
    from kenforma.ui.sketch_emit import SourceEdit
    line = next(
        item for item in overlay_entities(DRIFTED, _xy())
        if isinstance(item, OverlayLine) and item.write_name == 'L3')
    got = toggle_construction(DRIFTED, _xy(), (line,))
    assert isinstance(got, SourceEdit), got
    assert 'cl = sk.construction(L3)' in got.text
    assert "name='cl'" not in got.text
    assert got.summary == DRIFTED_CONSTRUCTION_STATUS
    execute_kenforma_source(got.text)['profile']()
    _assert_run_clean(got.text)


def test_slot_on_a_drifted_file_omits_name_keywords():
    from kenforma.ui.sketch_emit import SourceEdit
    got = apply_slot(DRIFTED, _xy(), (0.0, 0.0), (0.02, 0.0), 0.005)
    assert isinstance(got, SourceEdit), got
    block = got.text[got.text.index('def profile'):got.text.index('return sk')]
    assert "name='L" not in block
    assert "name='AR" not in block
    assert got.summary == 'Drew a slot on XY.'
    execute_kenforma_source(got.text)['profile']()
    _assert_run_clean(got.text)


def test_ensure_curve_name_on_a_drifted_bare_line_uses_the_variable():
    from kenforma.ui.sketch_constraint import OverlayLine as Line
    from kenforma.ui.sketch_emit import SourceEdit
    from kenforma.ui.sketch_snap import KIND_MIDPOINT, SnapTarget

    entities = overlay_entities(DRIFTED, _xy())
    bare = next(
        item for item in entities
        if isinstance(item, Line) and not item.write_name)
    mid = (
        (bare.start_uv[0] + bare.end_uv[0]) * 0.5,
        (bare.start_uv[1] + bare.end_uv[1]) * 0.5,
    )
    target = SnapTarget(
        kind=KIND_MIDPOINT, uv=mid, entity=bare, line_name='')
    got = apply_snapped_stroke(
        DRIFTED, _xy(), SketchStroke('line', (0.0, 0.0), mid),
        None, target, link=True)
    assert isinstance(got, SourceEdit), got
    assert 'sk.constrain(sk.midpoint(' in got.text
    assert "name='L" not in got.text.split('def profile', 1)[1]
    execute_kenforma_source(got.text)['profile']()
    _assert_run_clean(got.text)


def test_regular_polygon_on_a_drifted_file_omits_name_keywords():
    from kenforma.ui.sketch_emit import SourceEdit
    got = apply_regular_polygon(
        DRIFTED, _xy(), (0.0, 0.0), (0.02, 0.0), n=6, inscribed=True)
    assert isinstance(got, SourceEdit), got
    block = got.text[got.text.index('def profile'):got.text.index('return sk')]
    assert "name='L" not in block
    assert "name='C1'" not in block
    assert "name='CL" not in block
    assert got.summary == 'Drew a regular polygon on XY.'
    execute_kenforma_source(got.text)['profile']()
    _assert_run_clean(got.text)


def test_centre_rect_on_a_drifted_file_omits_name_keywords():
    from kenforma.ui.sketch_emit import SourceEdit
    got = apply_center_rectangle(DRIFTED, _xy(), (0.02, 0.01), (0.04, 0.03))
    assert isinstance(got, SourceEdit), got
    block = got.text[got.text.index('def profile'):got.text.index('return sk')]
    assert "name='L" not in block
    assert "name='CL" not in block
    assert got.summary == 'Drew a centre rectangle on XY.'
    execute_kenforma_source(got.text)['profile']()
    _assert_run_clean(got.text)


def test_draw_on_a_drifted_file_pins_the_status():
    from kenforma.ui.sketch_emit import SourceEdit
    got = apply_line(DRIFTED, _xy(), (0.010, 0.010), (0.030, 0.010))
    assert isinstance(got, SourceEdit), got
    assert got.summary == 'Drew a line on XY.'
    _assert_run_clean(got.text)


def test_piece_name_uses_the_reservation_helper(monkeypatch):
    from kenforma.ui.sketch_source_fate import piece_name

    used = {'L1'}
    seen = []

    def fake_next_names(names, prefix, count):
        seen.append((set(names), prefix, count))
        return ['L2']

    monkeypatch.setattr(
        'kenforma.ui.sketch_emit._next_names', fake_next_names)
    assert piece_name('L', used) == 'L2'
    assert seen and seen[0][1] == 'L'
    assert used == {'L1', 'L2'}


def test_piece_name_returns_the_next_free_prefix():
    from kenforma.ui.sketch_source_fate import piece_name

    used = {'L1', 'L2'}
    assert piece_name('L', used) == 'L3'
    assert used == {'L1', 'L2', 'L3'}
    reserved_radial = {'L1', 'L2', 'L3'}
    assert piece_name('L', reserved_radial) == 'L4'
    assert 'L3' in reserved_radial
