"""
tests/test_ui_sketch_relations.py
=================================
Sketch relation glyphs — Qt-free pins, plus offscreen icon recipes.

Toggle defaults, sitting-sketch only, two-entity pairing, tooltip,
collapse, K6 warning marker, the token pin (no hex colours), and the
#2924 glyph recipes / dangling-over-warning markers.
"""

from __future__ import annotations

import re
from pathlib import Path

from kenforma.color import ColorRegistry
from kenforma.sketch import ConstraintOrigin, Sketch, SketchPlane
from kenforma.solver.config import EntityDofFinding
from kenforma.units import UnitSystem, degree, mm
from kenforma.ui.icon_ink import SUBTEXT0, SURFACE
from kenforma.ui.primary_chrome import PALETTE_COMMANDS
from kenforma.ui.sketch_dimension import WARNING_BADGE
from kenforma.ui.sketch_relations import (
    INK_TOKEN, KIND_DANGLING, KIND_OVER_DEFINING, PANEL_TOKEN,
    RELATION_ICONS, RELATION_LETTERS, RELATION_TITLES, RelationRow,
    SCOPE_ALL, SCOPE_SELECTED, SPEC_RELATION_KINDS,
    SKETCH_RELATIONS_MENU_LABEL, SKETCH_RELATIONS_PALETTE_TITLE,
    SKETCH_RELATIONS_VISIBLE_KEY, STATUS_DANGLING, STATUS_OVER_DEFINING,
    STATUS_SATISFIED, TYPE_ALL,
    collect_relations, coerce_visible, filter_relations, glyph_caption,
    list_relations, live_findings, place_glyphs, relation_entities,
    relation_icon_key, spec_relation_kind, tooltip_text, type_filter_kinds,
)


def _sketch():
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
    )


def _stamp(expr, tag, line=10):
    expr.origin = ConstraintOrigin(
        file=f'{tag}.py',
        line=line,
        column=0,
        call_index=0,
        end_line=line,
        end_column=20,
        span_digest=tag,
    )
    return expr


def _horizontal_pair():
    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    line = sk.line(a, b, name='L1')
    sk.constrain(_stamp(sk.horizontal(line), 'h1', line=12))
    return sk


def _parallel_pair():
    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    c = sk.point(0.0 * mm, 4.0 * mm, name='C')
    d = sk.point(10.0 * mm, 4.0 * mm, name='D')
    l1 = sk.line(a, b, name='L1')
    l3 = sk.line(c, d, name='L3')
    sk.constrain(_stamp(sk.parallel(l1, l3), 'par', line=18))
    return sk


def test_toggle_defaults_on_and_menu_caption():
    assert SKETCH_RELATIONS_MENU_LABEL == 'Sketch &Relations'
    assert SKETCH_RELATIONS_PALETTE_TITLE == 'Show sketch relations'
    assert SKETCH_RELATIONS_VISIBLE_KEY == 'sketchRelationsVisible'
    assert coerce_visible(None) is True
    assert coerce_visible('false') is False
    assert coerce_visible('true') is True
    row = next(cmd for cmd in PALETTE_COMMANDS if cmd.key == 'sketch_relations')
    assert row.title == SKETCH_RELATIONS_PALETTE_TITLE
    assert row.action_attr == '_sketch_relations_action'
    assert 'drawing' not in row.contexts


def test_spec_relation_kinds_are_the_sixteen():
    assert len(SPEC_RELATION_KINDS) == 16
    assert 'collinear' in SPEC_RELATION_KINDS
    assert {'merge', 'equal_curve_length', 'curvature'} <= SPEC_RELATION_KINDS
    assert SPEC_RELATION_KINDS == frozenset(RELATION_LETTERS)


def test_fix_alias_maps_to_fixed_point():
    """Add relation › Fix writes ``sk.fixed_point``; the menu key is ``fix``."""
    assert spec_relation_kind('fix') == 'fixed_point'
    assert spec_relation_kind('fixed_point') == 'fixed_point'
    assert spec_relation_kind('distance') == ''
    assert relation_icon_key('fixed_point') == 'lock'


def test_add_relation_and_snap_kinds_collect_glyphs():
    """Every Add-relation / snap kind except Distance gets a chip."""
    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    c = sk.point(0.0 * mm, 4.0 * mm, name='C')
    d = sk.point(10.0 * mm, 4.0 * mm, name='D')
    e = sk.point(5.0 * mm, 8.0 * mm, name='E')
    f = sk.point(5.0 * mm, 12.0 * mm, name='F')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(c, d, name='L2')
    axis = sk.line(e, f, name='AX')
    o1 = sk.point(20.0 * mm, 0.0 * mm, name='O1')
    o2 = sk.point(28.0 * mm, 0.0 * mm, name='O2')
    c1 = sk.circle(o1, 3.0 * mm, name='C1')
    c2 = sk.circle(o2, 2.0 * mm, name='C2')
    p = sk.point(2.0 * mm, 6.0 * mm, name='P')
    curve = sk.curve_explicit(lambda x: 0.0, (0.0, 10.0), n=8, name='E1')
    sk.constrain(_stamp(sk.horizontal(l1), 'h', line=20))
    sk.constrain(_stamp(sk.vertical(axis), 'v', line=21))
    sk.constrain(_stamp(sk.coincident(a, sk.origin), 'co', line=22))
    sk.constrain(_stamp(sk.midpoint(p, l2), 'mid', line=23))
    sk.constrain(_stamp(sk.parallel(l1, l2), 'par', line=24))
    sk.constrain(_stamp(sk.perpendicular(l1, axis), 'perp', line=25))
    sk.constrain(_stamp(sk.equal(l1, l2), 'eq', line=26))
    sk.constrain(_stamp(sk.collinear(l1, l2), 'col', line=27))
    sk.constrain(_stamp(sk.tangent(l1, c1), 'tan', line=28))
    sk.constrain(_stamp(sk.concentric(c1, c2), 'con', line=29))
    sk.constrain(_stamp(sk.fixed_point(b), 'fix', line=30))
    sk.constrain(_stamp(sk.symmetric(c, d, about=axis), 'sym', line=31))
    sk.constrain(_stamp(sk.on_curve(p, curve), 'oc', line=32))
    glyphs = collect_relations(sk)
    kinds = {item.kind for item in glyphs}
    assert kinds == {
        'horizontal', 'vertical', 'coincident', 'midpoint', 'parallel',
        'perpendicular', 'equal', 'collinear', 'tangent', 'concentric',
        'fixed_point', 'symmetric', 'on_curve',
    }
    by_kind = {}
    for item in glyphs:
        by_kind.setdefault(item.kind, set()).update(item.entity_names)
    assert 'L1' in by_kind['horizontal']
    assert {'A', 'origin'} <= by_kind['coincident']
    assert {'P', 'L2'} <= by_kind['midpoint']
    assert 'B' in by_kind['fixed_point']
    assert {'P', 'E1'} <= by_kind['on_curve']
    assert tooltip_text(next(
        item for item in glyphs if item.kind == 'coincident'
    )).startswith('Coincident:')
    from kenforma.ui.context_menu import SKETCH_RELATION_LABELS
    from kenforma.ui.sketch_relations import _KIND_ALIASES
    menu_kinds = {key for key, _title in SKETCH_RELATION_LABELS}
    assert menu_kinds - {'distance'} <= set(_KIND_ALIASES) | SPEC_RELATION_KINDS
    for key in menu_kinds:
        if key == 'distance':
            assert spec_relation_kind(key) == ''
            continue
        assert spec_relation_kind(key) in SPEC_RELATION_KINDS


def test_two_entity_relation_yields_two_glyphs():
    glyphs = collect_relations(_parallel_pair())
    assert len(glyphs) == 2
    assert {item.entity_name for item in glyphs} == {'L1', 'L3'}
    assert glyphs[0].relation_id == glyphs[1].relation_id
    assert glyphs[0].entity_names == ('L1', 'L3')
    assert tooltip_text(glyphs[0]) == 'Parallel: L1, L3'
    assert glyphs[0].lineno == 18


def test_tooltip_for_a_single_entity_relation():
    glyphs = collect_relations(_horizontal_pair())
    assert tooltip_text(glyphs[0]) == 'Horizontal: L1'


def test_tangent_arc_uses_centre_anchor():
    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    l1 = sk.line(a, b, name='L1')
    c = sk.point(5.0 * mm, 5.0 * mm, name='C')
    ar1 = sk.arc(c, 5.0 * mm, 0.0 * degree, 180.0 * degree, name='AR1')
    sk.constrain(_stamp(sk.tangent(l1, ar1), 'tan', line=20))
    glyphs = collect_relations(sk)
    by_name = {item.entity_name: item for item in glyphs}
    assert set(by_name) == {'L1', 'AR1'}
    assert by_name['L1'].role == 'line'
    assert by_name['AR1'].role == 'arc'
    assert by_name['AR1'].anchor_uv == (float(c.x), float(c.y))
    assert by_name['AR1'].offset_uv == (1.0, 1.0)
    placed = place_glyphs((by_name['AR1'],), lambda uv: (uv[0], uv[1]))
    assert len(placed) == 1
    assert placed[0].x > by_name['AR1'].anchor_uv[0]
    assert placed[0].y < by_name['AR1'].anchor_uv[1]


def test_collapse_to_plus_n_when_slots_overlap():
    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    line = sk.line(a, b, name='L1')
    sk.constrain(_stamp(sk.horizontal(line), 'h1', line=4))
    sk.constrain(_stamp(sk.horizontal(line), 'h2', line=5))
    sk.constrain(_stamp(sk.horizontal(line), 'h3', line=6))
    glyphs = collect_relations(sk)
    assert len(glyphs) == 3

    def project(uv):
        return (100.0, 80.0)

    occupied = [(90.0, 70.0, 80.0, 20.0)]
    placed = place_glyphs(glyphs, project, occupied)
    assert len(placed) == 1
    assert placed[0].collapsed == 2
    assert '+2' in glyph_caption(placed[0])

    expanded = place_glyphs(glyphs, project, (), expand_ids={glyphs[0].relation_id})
    assert len(expanded) >= 1


def test_a_line_with_three_relations_shows_three_chips():
    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    line = sk.line(a, b, name='L1')
    sk.constrain(_stamp(sk.horizontal(line), 'h1', line=4))
    sk.constrain(_stamp(sk.horizontal(line), 'h2', line=5))
    sk.constrain(_stamp(sk.horizontal(line), 'h3', line=6))
    glyphs = collect_relations(sk)
    assert len(glyphs) == 3

    def project(uv):
        return (100.0 + float(uv[0]) * 10000.0, 80.0 + float(uv[1]) * 10000.0)

    start = project((float(a.x), float(a.y)))
    end = project((float(b.x), float(b.y)))
    occupied = [('seg', start[0], start[1], end[0], end[1])]
    placed = place_glyphs(glyphs, project, occupied)
    assert len(placed) == 3
    assert all(item.collapsed == 0 for item in placed)


def test_non_spec_kind_draws_no_chip():
    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(0.0 * mm, 4.0 * mm, name='B')
    sk.constrain(_stamp(sk.above(a, b), 'ab', line=8))
    assert collect_relations(sk) == []
    from kenforma.ui.sketch_relations import is_relation_kind, spec_relation_kind
    assert is_relation_kind('horizontal') is True
    assert is_relation_kind('above') is False
    assert is_relation_kind('left_of') is False
    for kind in ('taller', 'inside', 'centered', 'length_ratio'):
        assert is_relation_kind(kind) is False
    assert spec_relation_kind('equal_angle') == 'equal'
    assert spec_relation_kind('horizontally_symmetric') == 'symmetric'
    assert spec_relation_kind('vertically_symmetric') == 'symmetric'


def test_redundant_extra_gets_a_warning_marker():
    sk = _horizontal_pair()
    extra = sk.constraints[0]
    findings = (
        EntityDofFinding(
            code='redundant',
            label='horizontal(L1)',
            origin=extra.origin,
        ),
        EntityDofFinding(
            code='conflicting',
            label='vertical(L1)',
            origin=None,
        ),
    )
    glyphs = collect_relations(sk, findings)
    assert glyphs[0].warning is True
    assert WARNING_BADGE in glyph_caption(glyphs[0])
    clean = collect_relations(sk, findings[1:])
    assert clean[0].warning is False
    assert WARNING_BADGE not in glyph_caption(clean[0])


def _four_arg_overdefined():
    """One ``sk.constrain(...)``: H(L1), H(L3), ∥(L1,L3), V(L4)."""
    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(40.0 * mm, 0.0 * mm, name='B')
    c = sk.point(0.0 * mm, 10.0 * mm, name='C')
    d = sk.point(40.0 * mm, 10.0 * mm, name='D')
    l1 = sk.line(a, b, name='L1')
    l3 = sk.line(c, d, name='L3')
    l4 = sk.line(a, c, name='L4')
    origin = ConstraintOrigin(
        file='four_arg.py',
        line=20,
        column=4,
        call_index=0,
        end_line=20,
        end_column=80,
        span_digest='four',
    )
    exprs = (
        sk.horizontal(l1),
        sk.horizontal(l3),
        sk.parallel(l1, l3),
        sk.vertical(l4),
    )
    for expr in exprs:
        expr.origin = origin
    sk.constrain(*exprs)
    return sk, origin


def test_multi_arg_constrain_glyphs_flag_only_the_redundant_extra():
    """#3464 B1: canvas chips follow the same per-argument attribution."""
    sk, origin = _four_arg_overdefined()
    finding = EntityDofFinding(
        code='redundant',
        label='parallel(L1,L3)',
        origin=origin,
    )
    glyphs = collect_relations(sk, (finding,))
    by_kind = {}
    for glyph in glyphs:
        by_kind.setdefault(glyph.kind, []).append(glyph)
    assert {glyph.warning for glyph in by_kind['horizontal']} == {False}
    assert {glyph.warning for glyph in by_kind['vertical']} == {False}
    assert {glyph.warning for glyph in by_kind['parallel']} == {True}
    assert all(WARNING_BADGE in glyph_caption(g) for g in by_kind['parallel'])
    origin_only = EntityDofFinding(
        code='redundant', label='extra', origin=origin)
    clean = collect_relations(sk, (origin_only,))
    assert all(glyph.warning is False for glyph in clean)


def test_stale_report_does_not_mark_a_warning():
    sitting = _horizontal_pair()
    other = _parallel_pair()
    findings = (
        EntityDofFinding(
            code='redundant',
            label='horizontal(L1)',
            origin=sitting.constraints[0].origin,
        ),
    )

    class _Session:
        def __init__(self, sketch):
            self.sketch = sketch

    class _Report:
        def __init__(self, items):
            self.findings = items

    report = _Report(findings)
    live = live_findings(_Session(sitting), report, sitting)
    stale = live_findings(_Session(other), report, sitting)
    missing = live_findings(None, report, sitting)
    assert collect_relations(sitting, live)[0].warning is True
    assert stale is None
    assert missing is None
    assert collect_relations(sitting, stale)[0].warning is False
    assert collect_relations(sitting, missing)[0].warning is False
    overlay = (Path(__file__).resolve().parents[1]
               / 'kenforma' / 'ui' / 'sketch_overlay.py').read_text(
                   encoding='utf-8')
    assert 'live_findings(session, report, sketch)' in overlay
    assert 'session.sketch is not sketch' in (
        Path(__file__).resolve().parents[1]
        / 'kenforma' / 'ui' / 'sketch_relations.py').read_text(
            encoding='utf-8')


def test_token_pin_has_no_hex_colours():
    root = Path(__file__).resolve().parents[1]
    source = (root / 'kenforma' / 'ui' / 'sketch_relations.py').read_text(
        encoding='utf-8')
    panel = (root / 'kenforma' / 'ui' / 'sketch_relation_panel.py').read_text(
        encoding='utf-8')
    overlay = (root / 'kenforma' / 'ui' / 'sketch_overlay.py').read_text(
        encoding='utf-8')
    assert re.search(r'#[0-9A-Fa-f]{3,8}', source) is None
    assert re.search(r'#[0-9A-Fa-f]{3,8}', panel) is None
    paint = overlay[
        overlay.index('def _draw_relation_glyphs'):
        overlay.index('def _relation_occupied_rects')]
    wrapper = overlay[overlay.index('def _draw_relation_icon'):]
    wrapper = wrapper[:wrapper.index('def _sketch_is_sitting')]
    assert re.search(r'#[0-9A-Fa-f]{3,8}', paint) is None
    assert re.search(r'#[0-9A-Fa-f]{3,8}', wrapper) is None
    assert PANEL_TOKEN == SURFACE
    assert INK_TOKEN == SUBTEXT0
    assert 'PANEL_TOKEN = SURFACE' in source
    assert 'INK_TOKEN = SUBTEXT0' in source
    assert HOVER_TOKEN_PIN in source
    assert SELECTED_TOKEN_PIN in source


HOVER_TOKEN_PIN = "HOVER_TOKEN = 'hover'"
SELECTED_TOKEN_PIN = "SELECTED_TOKEN = 'selected'"


def test_factory_kinds_are_labelled_or_explicitly_no_chip():
    """N4: a new kernel factory cannot slip in unlabelled."""
    import ast
    from kenforma.sketch import _sketch as sketch_mod

    dimension_kinds = frozenset({
        'length', 'distance', 'angle', 'radius',
        'start_angle', 'sweep_angle',
        'path_length', 'arc_length',
    })
    no_chip_kinds = frozenset({
        'above', 'left_of', 'taller', 'inside', 'centered',
        'length_ratio', 'length_difference', 'equal_point_line_distance',
        'pierce',
    })
    tree = ast.parse(Path(sketch_mod.__file__).read_text(encoding='utf-8'))
    kinds = []
    for node in tree.body:
        if not isinstance(node, ast.ClassDef) or node.name != 'Sketch':
            continue
        for item in node.body:
            if not isinstance(item, ast.FunctionDef):
                continue
            for child in ast.walk(item):
                if not isinstance(child, ast.Call):
                    continue
                func = child.func
                if not isinstance(func, ast.Name) or func.id != 'ConstraintExpr':
                    continue
                for kw in child.keywords:
                    if kw.arg == 'kind' and isinstance(kw.value, ast.Constant):
                        kinds.append(kw.value.value)
    assert kinds
    for kind in kinds:
        mapped = spec_relation_kind(kind)
        if mapped:
            assert mapped in SPEC_RELATION_KINDS
            assert mapped in RELATION_LETTERS
            continue
        assert kind in dimension_kinds or kind in no_chip_kinds, kind


def test_equal_angle_yields_four_chips():
    sk = _sketch()
    pts = [
        sk.point(0.0 * mm, 0.0 * mm, name='A'),
        sk.point(10.0 * mm, 0.0 * mm, name='B'),
        sk.point(0.0 * mm, 4.0 * mm, name='C'),
        sk.point(10.0 * mm, 4.0 * mm, name='D'),
        sk.point(0.0 * mm, 8.0 * mm, name='E'),
        sk.point(10.0 * mm, 8.0 * mm, name='F'),
        sk.point(0.0 * mm, 12.0 * mm, name='G'),
        sk.point(10.0 * mm, 12.0 * mm, name='H'),
    ]
    l1 = sk.line(pts[0], pts[1], name='L1')
    l2 = sk.line(pts[2], pts[3], name='L2')
    l3 = sk.line(pts[4], pts[5], name='L3')
    l4 = sk.line(pts[6], pts[7], name='L4')
    sk.constrain(_stamp(sk.equal_angle(l1, l2, l3, l4), 'ea', line=22))
    entities = relation_entities(sk.constraints[0])
    assert [_named_entity(item) for item in entities] == ['L1', 'L2', 'L3', 'L4']
    glyphs = collect_relations(sk)
    assert len(glyphs) == 4
    assert {item.entity_name for item in glyphs} == {'L1', 'L2', 'L3', 'L4'}
    assert glyphs[0].entity_names == ('L1', 'L2', 'L3', 'L4')
    assert tooltip_text(glyphs[0]) == 'Equal: L1, L2, L3, L4'


def test_construction_centerline_about_gets_a_chip():
    sk = _sketch()
    a = sk.point(0.0 * mm, 4.0 * mm, name='A')
    b = sk.point(10.0 * mm, 4.0 * mm, name='B')
    c = sk.point(5.0 * mm, 0.0 * mm, name='C')
    d = sk.point(5.0 * mm, 10.0 * mm, name='D')
    axis = sk.line(c, d, name='axis')
    cl1 = sk.construction(axis, name='CL1')
    sk.constrain(_stamp(sk.symmetric(a, b, about=cl1), 'sym', line=24))
    glyphs = collect_relations(sk)
    by_name = {item.entity_name: item for item in glyphs}
    assert set(by_name) == {'A', 'B', 'CL1'}
    assert by_name['CL1'].role == 'line'
    assert by_name['CL1'].anchor_uv == (
        (float(c.x) + float(d.x)) * 0.5,
        (float(c.y) + float(d.y)) * 0.5,
    )
    assert tooltip_text(by_name['CL1']) == 'Symmetric: A, B, CL1'


def test_coincident_to_origin_collects_glyphs_without_raising():
    """#3422: origin identity, not get_entity('origin')."""
    sk = _sketch()
    p1 = sk.point(10.0 * mm, 4.0 * mm, name='P1')
    sk.constrain(_stamp(sk.coincident(p1, sk.origin), 'co', line=14))
    glyphs = collect_relations(sk)
    assert glyphs
    names = {item.entity_name for item in glyphs}
    assert 'P1' in names
    assert any(item.kind == 'coincident' for item in glyphs)


def test_stale_operand_is_skipped():
    sk = _horizontal_pair()
    assert collect_relations(sk)
    del sk._lines['L1']
    assert sk.get_entity('L1') is None
    assert collect_relations(sk) == []


def test_type_filter_kinds_are_seventeen():
    items = type_filter_kinds()
    assert items[0] == (TYPE_ALL, '')
    assert len(items) == 17
    assert [kind for _title, kind in items[1:]] == list(RELATION_TITLES)
    assert KIND_OVER_DEFINING not in [kind for _title, kind in items]


def test_three_statuses_on_one_sketch():
    """Satisfied, Over-defining, and Dangling all appear as row.status."""
    from kenforma.solver.config import EntityDofFinding

    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    c = sk.point(0.0 * mm, 4.0 * mm, name='C')
    d = sk.point(10.0 * mm, 4.0 * mm, name='D')
    e = sk.point(0.0 * mm, 8.0 * mm, name='E')
    f = sk.point(0.0 * mm, 18.0 * mm, name='F')
    l1 = sk.line(a, b, name='L1')
    l3 = sk.line(c, d, name='L3')
    l4 = sk.line(e, f, name='L4')
    sk.constrain(_stamp(sk.horizontal(l1), 'h1', line=12))
    sk.constrain(_stamp(sk.parallel(l1, l3), 'par', line=13))
    sk.constrain(_stamp(sk.vertical(l4), 'v1', line=14))
    finding = EntityDofFinding(
        code='redundant',
        label='parallel(L1, L3)',
        origin=sk.constraints[1].origin,
    )
    del sk._lines['L4']
    rows = list_relations(sk, (finding,))
    by_kind = {row.kind: row for row in rows}
    assert by_kind['horizontal'].status == STATUS_SATISFIED
    assert by_kind['parallel'].status == STATUS_OVER_DEFINING
    assert by_kind['vertical'].status == STATUS_DANGLING
    assert by_kind['vertical'].entity_names == ('L4',)
    assert by_kind['vertical'].entities[0].missing is True
    assert by_kind['vertical'].entities[0].role == 'line'
    glyphs = collect_relations(sk, (finding,))
    assert {item.kind for item in glyphs} == {'horizontal', 'parallel'}
    assert all(item.kind != 'vertical' for item in glyphs)


def test_zero_live_operand_dangling_row_has_no_glyph():
    sk = _parallel_pair()
    assert collect_relations(sk)
    del sk._lines['L1']
    del sk._lines['L3']
    assert collect_relations(sk) == []
    rows = list_relations(sk)
    assert len(rows) == 1
    assert rows[0].status == STATUS_DANGLING
    assert rows[0].entity_names == ('L1', 'L3')
    assert [item.name for item in rows[0].entities] == ['L1', 'L3']
    assert all(item.missing for item in rows[0].entities)
    assert rows[0].caption == 'Parallel: L1, L3'


def test_dangling_overrides_over_defining_when_both_apply():
    """T2: a K6-redundant dangling row is Dangling, not Over-defining."""
    from kenforma.solver.config import EntityDofFinding

    sk = _parallel_pair()
    finding = EntityDofFinding(
        code='redundant',
        label='parallel(L1, L3)',
        origin=sk.constraints[0].origin,
    )
    rows = list_relations(sk, (finding,))
    assert [row.status for row in rows] == [STATUS_OVER_DEFINING]
    del sk._lines['L3']
    rows = list_relations(sk, (finding,))
    assert len(rows) == 1
    assert rows[0].status == STATUS_DANGLING
    assert rows[0].warning is False
    assert filter_relations(rows, status=KIND_OVER_DEFINING) == []
    dangling = filter_relations(rows, status=KIND_DANGLING)
    assert dangling == rows
    assert dangling[0].status == 'Dangling'


def test_dangling_live_operand_keeps_a_chip():
    sk = _parallel_pair()
    del sk._lines['L3']
    glyphs = collect_relations(sk)
    assert len(glyphs) == 1
    assert glyphs[0].entity_name == 'L1'
    assert glyphs[0].entity_names == ('L1', 'L3')
    assert glyphs[0].dangling is True
    rows = list_relations(sk)
    assert rows[0].status == STATUS_DANGLING
    assert rows[0].entities[1].name == 'L3'
    assert rows[0].entities[1].missing is True


def test_status_type_and_scope_filters_combine_with_and():
    from kenforma.solver.config import EntityDofFinding

    sk = _parallel_pair()
    a = sk.point(0.0 * mm, 8.0 * mm, name='E')
    b = sk.point(10.0 * mm, 8.0 * mm, name='F')
    l2 = sk.line(a, b, name='L2')
    sk.constrain(_stamp(sk.horizontal(l2), 'h2', line=19))
    finding = EntityDofFinding(
        code='redundant',
        label='parallel(L1, L3)',
        origin=sk.constraints[0].origin,
    )
    del sk._lines['L2']
    rows = list_relations(sk, (finding,))
    assert {row.status for row in rows} == {
        STATUS_OVER_DEFINING, STATUS_DANGLING}
    over = filter_relations(rows, status=KIND_OVER_DEFINING)
    assert [row.kind for row in over] == ['parallel']
    dangling = filter_relations(rows, status=KIND_DANGLING)
    assert [row.kind for row in dangling] == ['horizontal']
    typed = filter_relations(
        rows, kind='parallel', status=KIND_OVER_DEFINING, scope=SCOPE_ALL)
    assert [row.kind for row in typed] == ['parallel']
    miss = filter_relations(
        rows, kind='horizontal', status=KIND_OVER_DEFINING)
    assert miss == []
    selected = filter_relations(
        rows, scope=SCOPE_SELECTED, selected_names=('L2',),
        status=KIND_DANGLING)
    assert [row.kind for row in selected] == ['horizontal']


def test_curve_operand_anchors_at_start_point():
    sk = _sketch()
    pt = sk.point(0.0 * mm, 0.0 * mm, name='P1')
    curve = sk.curve_explicit(lambda x: 0.0, (0.0, 10.0), n=8, name='E1')
    sk.constrain(_stamp(sk.on_curve(pt, curve), 'oc', line=16))
    glyphs = collect_relations(sk)
    by_name = {item.entity_name: item for item in glyphs}
    assert set(by_name) >= {'P1', 'E1'}
    start = curve.start_point()
    assert by_name['E1'].anchor_uv == (float(start.x), float(start.y))


def test_fillet_sketch_has_tangent_and_coincident_chips_on_the_arc():
    sk = _sketch()
    o = sk.point(0.0 * mm, 0.0 * mm, name='O')
    a = sk.point(20.0 * mm, 0.0 * mm, name='A')
    b = sk.point(0.0 * mm, 20.0 * mm, name='B')
    l1 = sk.line(o, a, name='L1')
    l2 = sk.line(o, b, name='L2')
    arc = sk.fillet(l1, l2, 5.0 * mm, name='AR1')
    glyphs = collect_relations(sk)
    on_arc = [item for item in glyphs if arc.name in item.entity_names]
    assert any(item.kind == 'tangent' and item.role == 'arc' for item in on_arc)
    assert any(item.kind == 'coincident' for item in glyphs)


def test_paint_relation_chip_accepts_suppressed():
    import inspect
    from kenforma.ui.sketch_relations import paint_relation_chip

    params = inspect.signature(paint_relation_chip).parameters
    assert 'suppressed' in params
    assert params['suppressed'].default is False


def test_relations_on_overlay_is_gone():
    source = (Path(__file__).resolve().parents[1]
              / 'kenforma' / 'ui' / 'sketch_relations.py').read_text(
                  encoding='utf-8')
    assert 'def relations_on_overlay' not in source
    assert 'slots = group if first.relation_id in expand else group' not in source


def test_every_spec_kind_has_a_stroke_icon():
    assert set(RELATION_ICONS) == set(SPEC_RELATION_KINDS)
    for kind in SPEC_RELATION_KINDS:
        assert relation_icon_key(kind)


def test_dangling_glyph_caption_has_no_warning_badge():
    """T1: glyph_caption drops ⚠ when dangling, keeps it when warning-only."""
    from types import SimpleNamespace

    both = SimpleNamespace(
        letter='∥', warning=True, dangling=True, collapsed=0)
    assert glyph_caption(both) == '∥'
    warn = SimpleNamespace(
        letter='∥', warning=True, dangling=False, collapsed=0)
    assert glyph_caption(warn) == f'∥{WARNING_BADGE}'


def test_dangling_row_caption_has_no_warning_badge():
    both = RelationRow(
        relation_id=0,
        kind='parallel',
        title='Parallel',
        entity_names=('L1', 'L3'),
        lineno=13,
        warning=True,
        letter='∥',
        dangling=True,
    )
    assert both.status == STATUS_DANGLING
    assert WARNING_BADGE not in both.caption
    assert both.caption == 'Parallel: L1, L3'
    warn = RelationRow(
        relation_id=1,
        kind='parallel',
        title='Parallel',
        entity_names=('L1', 'L3'),
        lineno=13,
        warning=True,
        letter='∥',
    )
    assert warn.status == STATUS_OVER_DEFINING
    assert warn.caption == f'Parallel: L1, L3 {WARNING_BADGE}'


def test_hover_select_filter_do_not_write_source():
    """Hover, select, and filter are display-only: the row list is not rewritten."""
    sk = _parallel_pair()
    rows = list_relations(sk)
    snapshot = tuple(
        (row.kind, row.entity_names, row.warning, row.dangling, row.caption)
        for row in rows
    )
    filtered = filter_relations(rows, kind='parallel', scope=SCOPE_ALL)
    assert tuple(
        (row.kind, row.entity_names, row.warning, row.dangling, row.caption)
        for row in rows
    ) == snapshot
    assert [row.kind for row in filtered] == ['parallel']
    source = (Path(__file__).resolve().parents[1]
              / 'kenforma' / 'ui' / 'sketch_relations.py').read_text(
                  encoding='utf-8')
    overlay = (Path(__file__).resolve().parents[1]
               / 'kenforma' / 'ui' / 'sketch_overlay.py').read_text(
                   encoding='utf-8')
    start = overlay.index('def _draw_relation_glyphs')
    end = overlay.index('def _relation_occupied_rects')
    paint = overlay[start:end]
    assert 'setText' not in paint
    assert 'setPlainText' not in paint
    assert "HOVER_TOKEN = 'hover'" in source
    assert "SELECTED_TOKEN = 'selected'" in source
    assert re.search(r'#[0-9A-Fa-f]{3,8}', source) is None


def _named_entity(obj) -> str:
    return str(getattr(obj, 'name', '') or '')


_QAPP = None


def _ensure_qapp():
    """Keep one QApplication alive; a discarded constructor is collected."""
    global _QAPP
    from PyQt6.QtWidgets import QApplication

    _QAPP = QApplication.instance() or _QAPP
    if _QAPP is None:
        _QAPP = QApplication([])
    return _QAPP


def _icon_pixels(icon, letter=''):
    from PyQt6.QtGui import QColor, QPainter, QPixmap

    from kenforma.ui.icon_ink import SUBTEXT0, SURFACE
    from kenforma.ui.sketch_relations import draw_relation_icon

    _ensure_qapp()
    pm = QPixmap(16, 16)
    pm.fill(QColor(SURFACE))
    painter = QPainter(pm)
    draw_relation_icon(
        painter, pm.rect(), icon, QColor(SUBTEXT0), letter=letter)
    painter.end()
    image = pm.toImage()
    return tuple(
        image.pixel(x, y)
        for y in range(image.height())
        for x in range(image.width())
    )


def _letter_pixels(letter):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QColor, QPainter, QPixmap

    from kenforma.ui.icon_ink import SUBTEXT0, SURFACE

    _ensure_qapp()
    pm = QPixmap(16, 16)
    pm.fill(QColor(SURFACE))
    painter = QPainter(pm)
    painter.setPen(QColor(SUBTEXT0))
    painter.drawText(pm.rect(), int(Qt.AlignmentFlag.AlignCenter), letter)
    painter.end()
    image = pm.toImage()
    return tuple(
        image.pixel(x, y)
        for y in range(image.height())
        for x in range(image.width())
    )


def _row_pixels(kind, letter=''):
    from kenforma.ui.sketch_relation_panel import relation_row_pixmap

    _ensure_qapp()
    row = relation_row_pixmap(kind, letter, size=16).toImage()
    return tuple(
        row.pixel(x, y)
        for y in range(row.height())
        for x in range(row.width())
    )


def _chip_image(*, kind, letter='', warning=False, dangling=False, collapsed=0):
    from PyQt6.QtCore import QRectF
    from PyQt6.QtGui import QColor, QPainter, QPixmap

    from kenforma.ui.icon_ink import SURFACE
    from kenforma.ui.sketch_relations import paint_relation_chip

    _ensure_qapp()
    pm = QPixmap(32, 32)
    pm.fill(QColor(SURFACE))
    painter = QPainter(pm)
    paint_relation_chip(
        painter, QRectF(8, 8, 15, 15),
        kind=kind, letter=letter, warning=warning, dangling=dangling,
        collapsed=collapsed)
    painter.end()
    return pm.toImage()


def _region(image, box):
    x0, y0, x1, y1 = box
    return tuple(
        image.pixel(x, y)
        for y in range(y0, y1)
        for x in range(x0, x1)
    )


def test_new_icons_paint_distinct_pixels():
    from kenforma.ui.icon_ink import SURFACE
    from kenforma.ui.sketch_relations import draw_relation_icon

    from ._qt import require_qt

    require_qt(allow_module_level=False)
    from PyQt6.QtGui import QColor

    fill = QColor(SURFACE).rgb()
    painted = {}
    for kind in SPEC_RELATION_KINDS:
        key = relation_icon_key(kind)
        pixels = _icon_pixels(key)
        inked = sum(1 for pixel in pixels if (pixel & 0xFFFFFF) != fill)
        assert inked > 0, kind
        painted[kind] = pixels
    kinds = list(painted)
    for index, left in enumerate(kinds):
        for right in kinds[index + 1:]:
            assert painted[left] != painted[right], f'{left} == {right}'
    source = draw_relation_icon.__code__.co_consts
    assert 'symmetric' in source
    assert 'on_curve' in source
    assert 'midpoint' in source
    assert 'concentric' in source
    assert 'collinear' in source
    assert 'merge' in source
    assert 'equal_curve_length' in source
    assert 'curvature' in source


def test_unknown_icon_key_uses_neutral_fallback():
    from kenforma.ui.sketch_relations import relation_letter

    from ._qt import require_qt

    require_qt(allow_module_level=False)
    box = _icon_pixels('')
    lettered = _icon_pixels('nope', letter='X')
    auto = _icon_pixels('nope')
    assert relation_letter('nope') == 'N'
    assert lettered == box
    assert auto == box
    assert _icon_pixels('nope', letter='N') == box
    assert _icon_pixels('', letter='?') == box
    assert _icon_pixels('zzz', letter='Z') == box
    assert box != _letter_pixels('N')
    assert box != _letter_pixels('X')
    assert box != _letter_pixels('?')
    assert box != _letter_pixels('F')


def test_f_prefixed_unknown_key_does_not_match_fixed():
    from ._qt import require_qt

    require_qt(allow_module_level=False)
    foo = _icon_pixels('foo', letter='F')
    fudge = _icon_pixels('fudge', letter='F')
    fixed = _icon_pixels(relation_icon_key('fixed_point'))
    letter_f = _letter_pixels('F')
    assert relation_icon_key('fixed_point') == 'lock'
    assert foo != fixed
    assert fudge != fixed
    assert foo != letter_f
    assert fudge != letter_f
    assert foo == fudge
    assert foo == _icon_pixels('')


def test_unknown_kind_paints_the_box_on_panel_and_chip():
    from kenforma.ui.sketch_relations import relation_letter

    from ._qt import require_qt

    require_qt(allow_module_level=False)
    kind = 'not_a_kind'
    letter = relation_letter(kind)
    box = _icon_pixels('')
    assert letter == 'N'
    assert _row_pixels(kind, letter) == box
    assert _row_pixels(kind, 'X') == box
    assert _row_pixels('also_unknown', 'A') == box
    assert _row_pixels(kind, letter) != _letter_pixels(letter)
    chip_n = _chip_image(kind=kind, letter=letter)
    chip_x = _chip_image(kind=kind, letter='X')
    chip_other = _chip_image(kind='zzz', letter='Z')
    assert chip_n == chip_x
    assert chip_n == chip_other
    assert chip_n != _chip_image(kind='horizontal', letter='H')
    assert _row_pixels('lock', 'L') == box
    assert _row_pixels('lock', 'L') != _icon_pixels('lock')
    assert _chip_image(kind='lock', letter='L') == _chip_image(
        kind='not_a_kind', letter='N')


def test_panel_and_overlay_use_shared_icon_fallback():
    root = Path(__file__).resolve().parents[1]
    relations = (root / 'kenforma' / 'ui' / 'sketch_relations.py').read_text(
        encoding='utf-8')
    panel = (root / 'kenforma' / 'ui' / 'sketch_relation_panel.py').read_text(
        encoding='utf-8')
    overlay = (root / 'kenforma' / 'ui' / 'sketch_overlay.py').read_text(
        encoding='utf-8')
    row_fn = panel[panel.index('def relation_row_pixmap'):panel.index('__all__')]
    assert 'draw_relation_icon' in row_fn
    assert 'relation_icon_key' in row_fn
    assert 'get(kind, kind)' not in row_fn
    assert "letter or '?'" not in row_fn
    chip = relations[
        relations.index('def paint_relation_chip'):
        relations.index('def glyph_caption')]
    assert 'relation_icon_key(kind)' in chip
    assert 'icon or kind' not in chip
    assert 'get(kind, kind)' not in chip
    paint = overlay[
        overlay.index('def _draw_relation_glyphs'):
        overlay.index('def _relation_occupied_rects')]
    assert "or '?'" not in paint
    wrapper = overlay[overlay.index('def _draw_relation_icon'):]
    wrapper = wrapper[:wrapper.index('def _sketch_is_sitting')]
    assert 'letter=' in wrapper


def test_dangling_marker_wins_over_warning_on_chip():
    from ._qt import require_qt

    require_qt(allow_module_level=False)
    both = _chip_image(
        kind='horizontal', letter='H', warning=True, dangling=True, collapsed=2)
    dangling = _chip_image(kind='horizontal', letter='H', dangling=True)
    warning = _chip_image(kind='horizontal', letter='H', warning=True)
    corner = (20, 8, 24, 13)
    assert _region(both, corner) == _region(dangling, corner)
    assert _region(both, corner) != _region(warning, corner)


def test_warning_only_chip_keeps_triangle():
    from ._qt import require_qt

    require_qt(allow_module_level=False)
    warning = _chip_image(kind='horizontal', letter='H', warning=True)
    satisfied = _chip_image(kind='horizontal', letter='H')
    corner = (20, 8, 24, 13)
    icon_box = (10, 14, 18, 18)
    assert _region(warning, corner) != _region(satisfied, corner)
    assert _region(warning, icon_box) == _region(satisfied, icon_box)


def test_panel_row_icon_matches_canvas_icon_for_new_kinds():
    from kenforma.ui.icon_ink import SURFACE

    from ._qt import require_qt

    require_qt(allow_module_level=False)
    from PyQt6.QtGui import QColor

    from kenforma.ui.sketch_relation_panel import relation_row_pixmap

    fill = QColor(SURFACE).rgb()
    for kind in SPEC_RELATION_KINDS:
        key = relation_icon_key(kind)
        canvas = _icon_pixels(key, letter=RELATION_LETTERS[kind])
        row = relation_row_pixmap(
            kind, RELATION_LETTERS[kind], size=16).toImage()
        row_pixels = tuple(
            row.pixel(x, y)
            for y in range(row.height())
            for x in range(row.width())
        )
        assert canvas == row_pixels, kind
        assert any((pixel & 0xFFFFFF) != fill for pixel in canvas)


def test_parallel_stroke_stays_inside_the_box():
    from kenforma.ui.icon_ink import SURFACE
    from kenforma.ui.sketch_relations import draw_relation_icon

    from ._qt import require_qt

    require_qt(allow_module_level=False)
    from PyQt6.QtGui import QColor

    fill = QColor(SURFACE).rgb()
    pixels = _icon_pixels('parallel')
    # 16×16; pad=3 so the recipe box is [3, 13] × [3, 13].
    pad = 3
    size = 16
    for y in range(size):
        for x in range(size):
            if pad <= x <= size - pad and pad <= y <= size - pad:
                continue
            assert pixels[y * size + x] == fill, (x, y)
    source = (Path(__file__).resolve().parents[1]
              / 'kenforma' / 'ui' / 'sketch_relations.py').read_text(
                  encoding='utf-8')
    start = source.index("if icon == 'parallel':")
    chunk = source[start:source.index("elif icon == 'perp'")]
    assert 'right + 2' not in chunk
    assert 'right - 1' in chunk
    assert 'parallel' in draw_relation_icon.__code__.co_consts


def test_midpoint_centre_mark_differs_from_horizontal():
    from ._qt import require_qt

    require_qt(allow_module_level=False)
    mid = _icon_pixels('midpoint')
    horizontal = _icon_pixels('h')
    assert mid != horizontal
    mid_centre = tuple(
        mid[y * 16 + x] for y in range(6, 10) for x in range(6, 10))
    hor_centre = tuple(
        horizontal[y * 16 + x] for y in range(6, 10) for x in range(6, 10))
    assert mid_centre != hor_centre
