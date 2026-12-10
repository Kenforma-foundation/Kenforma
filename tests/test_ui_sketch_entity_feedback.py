"""
Sketch entity feedback, phase A (#2921).

Hover hit-test for each kind, pick priority when marks overlap,
and the per-entity menu keys / order / hidden / disabled state.
No Qt. The overlay, the viewport hover path, and the window
dispatch all call these functions.
"""

from __future__ import annotations

import math

import pytest

from kenforma.ui.context_menu import (
    KEY_PROPERTIES, KEY_SKETCH_CHAMFER, KEY_SKETCH_DELETE,
    KEY_SKETCH_FILLET, KEY_SKETCH_MIRROR, KEY_SKETCH_OFFSET,
    KEY_SKETCH_RELATION_PREFIX, KEY_SKETCH_SMART_DIMENSION,
    KEY_SKETCH_TOGGLE_CONSTRUCTION, KEY_SKETCH_TRIM,
    TIP_SKETCH_MIRROR_EMPTY, TIP_SKETCH_OFFSET,
    TIP_SKETCH_ORIGIN_CHAMFER, TIP_SKETCH_ORIGIN_FILLET,
    SKETCH_ENTITY, MenuState, Target, entries_for,
    sketch_entity_entries,
)
from kenforma.ui.sketch_constraint import (
    OverlayCircle, OverlayLine, OverlayPoint, overlay_entities,
)
from kenforma.ui.sketch_entity_feedback import (
    CONFLICT_PEN_STYLE, CONSTRUCTION_PEN_STYLE, DOT_CENTRE, DOT_ENDPOINT,
    DOT_MIDPOINT, DOT_POINT, WRITTEN_RELATIONS, entity_cue_uv,
    entity_display_name, entity_hover_at, entity_match_names, feedback_dots,
    hide_trim, hover_lights_curve, hover_lights_mark, menu_label_snapshot,
    menu_leaves, overlay_kind, relation_row_state, write_name_for_kernel_name,
)
from kenforma.ui.sketch_on_plane import place_on_standard


SOURCE = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    O = sk.point(20.0 * mm, 15.0 * mm, name='O')
    C1 = sk.circle(O, 5.0 * mm, name='C1')
    A1 = sk.arc(O, 8.0 * mm, 0.0 * degree, 90.0 * degree, name='A1')
    return sk
'''

# 1 px per mm so 6 px = 6 mm and 4 px = 4 mm.
PX = 1000.0


def _entities():
    placed = place_on_standard('xy')
    got = overlay_entities(SOURCE, placed)
    assert not hasattr(got, 'message')
    return got


def _named(entities, cls, name):
    return next(
        item for item in entities
        if isinstance(item, cls) and item.name == name)


def _kinds(dots):
    return [dot.kind for dot in dots]


def _hover(uv, entities):
    return entity_hover_at(uv, entities, px_per_m=PX)


class TestAlwaysOnMarks:

    def setup_method(self):
        self.entities = _entities()

    def test_a_line_has_two_ends_and_the_segment_mid(self):
        line = _named(self.entities, OverlayLine, 'L1')
        dots = feedback_dots(line)
        assert _kinds(dots) == [DOT_ENDPOINT, DOT_ENDPOINT, DOT_MIDPOINT]
        assert dots[0].uv == line.start_uv
        assert dots[1].uv == line.end_uv
        mid = (
            (line.start_uv[0] + line.end_uv[0]) * 0.5,
            (line.start_uv[1] + line.end_uv[1]) * 0.5,
        )
        assert dots[2].uv == mid

    def test_an_arc_has_two_ends_and_the_centre(self):
        arc = _named(self.entities, OverlayCircle, 'A1')
        dots = feedback_dots(arc)
        assert _kinds(dots) == [DOT_ENDPOINT, DOT_ENDPOINT, DOT_CENTRE]
        assert dots[2].uv == arc.center_uv

    def test_a_circle_has_the_centre_and_no_quadrants(self):
        circle = _named(self.entities, OverlayCircle, 'C1')
        dots = feedback_dots(circle)
        assert _kinds(dots) == [DOT_CENTRE]
        assert dots[0].uv == circle.center_uv

    def test_a_point_is_its_own_mark(self):
        point = _named(self.entities, OverlayPoint, 'A')
        dots = feedback_dots(point)
        assert _kinds(dots) == [DOT_POINT]
        assert dots[0].uv == point.uv


class TestHoverHitTest:

    def setup_method(self):
        self.entities = _entities()
        self.line = _named(self.entities, OverlayLine, 'L1')
        self.arc = _named(self.entities, OverlayCircle, 'A1')
        self.circle = _named(self.entities, OverlayCircle, 'C1')
        self.point = _named(self.entities, OverlayPoint, 'A')

    def test_hover_on_a_line_stroke(self):
        on_stroke = (
            self.line.start_uv[0] + 0.010,
            self.line.start_uv[1],
        )
        hover = _hover(on_stroke, self.entities)
        assert hover is not None
        assert hover.entity.name == 'L1'
        assert hover.badge == 'line'
        assert hover.kind == 'line'
        assert hover.dot is None
        assert hover.status == 'Line L1: 40.0 mm'

    def test_hover_on_an_arc_stroke(self):
        cx, cy = self.arc.center_uv
        r = float(self.arc.radius)
        mid_ang = float(self.arc.start_angle) + 0.5 * float(self.arc.sweep_angle)
        on_arc = (cx + r * math.cos(mid_ang), cy + r * math.sin(mid_ang))
        hover = _hover(on_arc, self.entities)
        assert hover is not None
        assert hover.entity.name == 'A1'
        assert hover.badge == 'arc'
        assert hover.status.startswith('Arc A1: R ')

    def test_hover_on_a_point(self):
        hover = _hover(self.point.uv, (self.point,))
        assert hover is not None
        assert hover.entity.name == 'A'
        assert hover.badge == 'point'
        assert hover.kind == DOT_POINT
        assert hover.status == 'Point A'

    def test_hover_on_a_midpoint(self):
        mid = (
            (self.line.start_uv[0] + self.line.end_uv[0]) * 0.5,
            (self.line.start_uv[1] + self.line.end_uv[1]) * 0.5,
        )
        hover = _hover(mid, (self.line,))
        assert hover is not None
        assert hover.badge == 'midpoint'
        assert hover.kind == DOT_MIDPOINT
        assert hover.status == 'Line L1 midpoint'

    def test_hover_on_a_centre(self):
        hover = _hover(self.circle.center_uv, (self.circle,))
        assert hover is not None
        assert hover.entity.name == 'C1'
        assert hover.badge == 'centre'
        assert hover.kind == DOT_CENTRE

    def test_priority_holds_when_a_point_sits_on_an_endpoint(self):
        hover = _hover(self.line.start_uv, self.entities)
        assert hover is not None
        assert hover.kind in (DOT_POINT, DOT_ENDPOINT)
        assert hover.badge == 'point'
        assert overlay_kind(hover.entity) == 'point'

    def test_priority_holds_when_a_centre_sits_on_a_midpoint(self):
        start = (0.0, 0.0)
        end = (0.020, 0.0)
        line = OverlayLine('L2', 'P', 'Q', start, end)
        circle = OverlayCircle(
            'C2', 'M', radius=0.003, center_uv=(0.010, 0.0), kind='circle')
        hover = _hover((0.010, 0.0), (line, circle))
        assert hover is not None
        assert hover.kind == DOT_CENTRE
        assert hover.entity.name == 'C2'

    def test_hovering_one_endpoint_lights_only_that_mark(self):
        hover = _hover(self.line.start_uv, (self.line,))
        assert hover is not None
        assert hover_lights_mark(hover, name='L1', role='start') is True
        assert hover_lights_mark(hover, name='L1', role='end') is False
        assert hover_lights_mark(hover, name='L1', role='mid') is False
        assert hover_lights_curve(hover, name='L1') is False

    def test_a_miss_clears(self):
        assert _hover((1.0, 1.0), self.entities) is None


class TestEntityMenuKeysOrderAndState:

    def _entries(self, entity, selected=(), hit_kind=''):
        return sketch_entity_entries(
            entity=entity, selected=selected or (entity,),
            hit_kind=hit_kind)

    def setup_method(self):
        self.entities = _entities()
        self.line = _named(self.entities, OverlayLine, 'L1')
        self.arc = _named(self.entities, OverlayCircle, 'A1')
        self.point = _named(self.entities, OverlayPoint, 'A')

    def test_a_line_hides_concentric_and_disables_the_rest(self):
        entries = self._entries(self.line)
        assert menu_label_snapshot(entries) == (
            'Dimension', 'Move Entities', '  Move Entities',
            '  Copy Entities', '  Rotate Entities', '  Scale Entities',
            '  Stretch Entities', 'Modify', '  Mirror Entities',
            '  Offset Entities', '  Sketch Fillet', '  Sketch Chamfer',
            '  Trim here',
            '  Replace Entity',
            'Delete',
            'Construction Geometry',
            'Properties…',
            'Add relation',
            '  Collinear',
            '  Equal',
            '  Fix',
            '  Horizontal',
            '  Midpoint',
            '  Parallel',
            '  Perpendicular',
            '  Symmetric',
            '  Tangent',
            '  Vertical',
        )
        leaves = {item.key: item for item in menu_leaves(entries)}
        assert leaves[KEY_SKETCH_SMART_DIMENSION].enabled is True
        assert leaves[KEY_SKETCH_DELETE].enabled is True
        assert leaves[KEY_PROPERTIES].enabled is True
        assert leaves[KEY_SKETCH_TRIM].enabled is True
        construction = leaves[KEY_SKETCH_TOGGLE_CONSTRUCTION]
        assert construction.enabled is True
        assert construction.checkable is True
        assert construction.checked is False
        assert construction.tooltip == (
            'Toggle construction geometry. Construction draws dashed, '
            'stays in constraints, and is ignored when extruding.')
        assert leaves[KEY_SKETCH_MIRROR].tooltip == TIP_SKETCH_MIRROR_EMPTY
        assert leaves[KEY_SKETCH_OFFSET].tooltip == TIP_SKETCH_OFFSET
        assert KEY_SKETCH_RELATION_PREFIX + 'concentric' not in leaves
        assert KEY_SKETCH_RELATION_PREFIX + 'coincident' not in leaves
        assert leaves[KEY_SKETCH_RELATION_PREFIX + 'horizontal'].enabled is True
        assert leaves[KEY_SKETCH_RELATION_PREFIX + 'vertical'].enabled is True
        equal = leaves[KEY_SKETCH_RELATION_PREFIX + 'equal']
        assert equal.enabled is False
        assert equal.tooltip == 'Also select a second line (Ctrl+click)'
        tangent = leaves[KEY_SKETCH_RELATION_PREFIX + 'tangent']
        assert tangent.enabled is False
        assert tangent.tooltip == 'Also select an arc (Ctrl+click)'
        midpoint = leaves[KEY_SKETCH_RELATION_PREFIX + 'midpoint']
        assert midpoint.enabled is False
        assert midpoint.tooltip == 'Also select a point (Ctrl+click)'
        collinear = leaves[KEY_SKETCH_RELATION_PREFIX + 'collinear']
        assert collinear.enabled is False
        assert collinear.tooltip == 'Also select a second line (Ctrl+click)'
        fix = leaves[KEY_SKETCH_RELATION_PREFIX + 'fix']
        assert fix.enabled is True
        assert fix.tooltip == ''

    def test_an_arc_hides_horizontal_and_shows_concentric(self):
        entries = self._entries(self.arc)
        labels = menu_label_snapshot(entries)
        assert labels[0:15] == (
            'Dimension', 'Move Entities', '  Move Entities',
            '  Copy Entities', '  Rotate Entities', '  Scale Entities',
            '  Stretch Entities', 'Modify', '  Mirror Entities',
            '  Offset Entities', '  Trim here',
            '  Replace Entity',
            'Delete', 'Construction Geometry', 'Properties…',
        )
        assert '  Horizontal' not in labels
        assert '  Vertical' not in labels
        assert '  Parallel' not in labels
        assert '  Concentric' in labels
        assert '  Tangent' in labels
        leaves = {item.key: item for item in menu_leaves(entries)}
        assert KEY_SKETCH_RELATION_PREFIX + 'horizontal' not in leaves
        concentric = leaves[KEY_SKETCH_RELATION_PREFIX + 'concentric']
        assert concentric.enabled is False
        assert concentric.tooltip == 'Also select a second arc (Ctrl+click)'
        tangent = leaves[KEY_SKETCH_RELATION_PREFIX + 'tangent']
        assert tangent.enabled is False
        assert tangent.tooltip == 'Also select a line (Ctrl+click)'
        fix = leaves[KEY_SKETCH_RELATION_PREFIX + 'fix']
        assert fix.enabled is True
        assert fix.tooltip == ''

    def test_a_point_hides_trim_and_line_relations(self):
        entries = self._entries(self.point)
        labels = menu_label_snapshot(entries)
        assert labels[0:15] == (
            'Dimension', 'Move Entities', '  Move Entities',
            '  Copy Entities', '  Rotate Entities', '  Scale Entities',
            '  Stretch Entities', 'Modify', '  Mirror Entities',
            '  Sketch Fillet', '  Sketch Chamfer',
            '  Replace Entity', 'Delete',
            'Construction Geometry', 'Properties…',
        )
        assert 'Trim here' not in labels and '  Trim here' not in labels
        assert hide_trim(entity=self.point) is True
        assert hide_trim(entity=self.line, hit_kind='endpoint') is True
        leaves = {item.key: item for item in menu_leaves(entries)}
        assert KEY_SKETCH_TRIM not in leaves
        assert KEY_SKETCH_RELATION_PREFIX + 'horizontal' not in leaves
        assert KEY_SKETCH_RELATION_PREFIX + 'concentric' not in leaves
        coincident = leaves[KEY_SKETCH_RELATION_PREFIX + 'coincident']
        assert coincident.enabled is False
        assert coincident.tooltip == 'Also select a second point (Ctrl+click)'
        midpoint = leaves[KEY_SKETCH_RELATION_PREFIX + 'midpoint']
        assert midpoint.enabled is False
        assert midpoint.tooltip == 'Also select a line (Ctrl+click)'
        fix = leaves[KEY_SKETCH_RELATION_PREFIX + 'fix']
        assert fix.enabled is True
        assert fix.tooltip == ''

    def test_fix_is_not_offered_for_the_origin_alone(self):
        from kenforma.ui.sketch_constraint import overlay_origin_point

        origin = overlay_origin_point()
        entries = self._entries(origin, selected=(origin,))
        leaves = {item.key: item for item in menu_leaves(entries)}
        assert KEY_SKETCH_RELATION_PREFIX + 'fix' not in leaves
        mixed = self._entries(origin, selected=(origin, self.point))
        mixed_leaves = {item.key: item for item in menu_leaves(mixed)}
        assert mixed_leaves[KEY_SKETCH_RELATION_PREFIX + 'fix'].enabled is True

    def test_fillet_and_chamfer_are_disabled_for_the_origin_alone(self):
        from kenforma.ui.sketch_constraint import overlay_origin_point

        origin = overlay_origin_point()
        leaves = {item.key: item for item in menu_leaves(
            self._entries(origin, selected=(origin,)))}
        assert leaves[KEY_SKETCH_FILLET].enabled is False
        assert leaves[KEY_SKETCH_FILLET].tooltip == TIP_SKETCH_ORIGIN_FILLET
        assert leaves[KEY_SKETCH_CHAMFER].enabled is False
        assert leaves[KEY_SKETCH_CHAMFER].tooltip == TIP_SKETCH_ORIGIN_CHAMFER
        mixed = {item.key: item for item in menu_leaves(
            self._entries(self.line, selected=(origin, self.line)))}
        assert mixed[KEY_SKETCH_FILLET].enabled is True
        assert mixed[KEY_SKETCH_CHAMFER].enabled is True

    def test_two_selected_lines_enable_parallel(self):
        other = OverlayLine(
            'L2', 'C', 'D', (0.0, 0.010), (0.040, 0.010))
        entries = self._entries(self.line, selected=(self.line, other))
        leaves = {item.key: item for item in menu_leaves(entries)}
        assert leaves[KEY_SKETCH_RELATION_PREFIX + 'parallel'].enabled is True
        assert leaves[KEY_SKETCH_RELATION_PREFIX + 'parallel'].tooltip == ''
        assert leaves[KEY_SKETCH_RELATION_PREFIX + 'collinear'].enabled is True
        assert leaves[KEY_SKETCH_RELATION_PREFIX + 'collinear'].tooltip == ''

    def test_unselected_entity_relations_ignore_a_stale_selection(self):
        other = OverlayLine(
            'L2', 'C', 'D', (0.0, 0.010), (0.040, 0.010))
        entries = sketch_entity_entries(
            entity=self.line, selected=(other,), hit_kind='curve')
        leaves = {item.key: item for item in menu_leaves(entries)}
        parallel = leaves[KEY_SKETCH_RELATION_PREFIX + 'parallel']
        assert parallel.enabled is False
        assert parallel.tooltip == 'Also select a second line (Ctrl+click)'

    def test_entries_for_uses_the_menu_state(self):
        entries = entries_for(
            Target(SKETCH_ENTITY, identifier='L1'),
            MenuState(
                sketch_active=True, sketch_entity=self.line,
                sketch_selection=(self.line,), sketch_hit_kind='curve'))
        labels = menu_label_snapshot(entries)
        assert labels[1] == 'Move Entities'
        modify = next(e for e in entries if getattr(e, 'title', None) == 'Modify')
        assert [c.label for c in modify.entries] == [
            'Mirror Entities', 'Offset Entities', 'Sketch Fillet',
            'Sketch Chamfer', 'Trim here', 'Replace Entity']
        titles = [e.title for e in entries if getattr(e, 'title', None)]
        assert titles == ['Move Entities', 'Modify', 'Add relation']
        labels = [e.label for e in entries if getattr(e, 'label', None)]
        assert 'Construction Geometry' in labels
        assert 'Properties…' in labels


class TestWrittenRelationRows:

    def setup_method(self):
        entities = _entities()
        self.line = _named(entities, OverlayLine, 'L1')
        self.arc = _named(entities, OverlayCircle, 'A1')
        self.circle = _named(entities, OverlayCircle, 'C1')
        self.point = _named(entities, OverlayPoint, 'A')
        self.other = OverlayLine(
            'L2', 'C', 'D', (0.0, 0.010), (0.040, 0.010))

    def test_written_relations_pin(self):
        assert WRITTEN_RELATIONS == frozenset({
            'coincident', 'collinear', 'concentric', 'distance', 'equal',
            'fix', 'horizontal', 'midpoint', 'parallel', 'perpendicular',
            'symmetric', 'tangent', 'vertical',
        })

    def test_collinear_needs_a_second_line_then_enables(self):
        assert relation_row_state('collinear', 'line', (self.line,)) == (
            False, 'Also select a second line (Ctrl+click)')
        assert relation_row_state(
            'collinear', 'line', (self.line, self.other)) == (True, '')

    def test_fix_is_enabled_on_point_line_arc_circle(self):
        assert relation_row_state('fix', 'point', (self.point,)) == (True, '')
        assert relation_row_state('fix', 'line', (self.line,)) == (True, '')
        assert relation_row_state('fix', 'arc', (self.arc,)) == (True, '')
        assert relation_row_state('fix', 'circle', (self.circle,)) == (True, '')

    def test_equal_is_offered_for_two_circles(self):
        other = OverlayCircle('C2', 'P')
        other_arc = OverlayCircle('A2', 'Q', kind='arc')
        assert relation_row_state('equal', 'circle', (self.circle,)) == (
            False, 'Also select a second circle (Ctrl+click)')
        assert relation_row_state('equal', 'arc', (self.arc,)) == (
            False, 'Also select a second arc (Ctrl+click)')
        circle_pair = relation_row_state(
            'equal', 'circle', (self.circle, other))
        arc_pair = relation_row_state('equal', 'arc', (self.arc, other_arc))
        assert circle_pair is not None
        assert arc_pair is not None
        assert circle_pair == (True, '')
        assert arc_pair == (True, '')
        entries = sketch_entity_entries(
            entity=self.circle, selected=(self.circle, other),
            hit_kind='curve')
        leaves = {item.key: item for item in menu_leaves(entries)}
        equal = leaves[KEY_SKETCH_RELATION_PREFIX + 'equal']
        assert equal.enabled is True
        assert equal.label == 'Equal'


def _drifted_lines():
    from tests.test_ui_sketch_corner import DRIFTED, _xy

    entities = overlay_entities(DRIFTED, _xy())
    assert not hasattr(entities, 'message')
    lines = [item for item in entities if isinstance(item, OverlayLine)]
    ab = next(item for item in lines if item.write_name == 'L3')
    da = next(item for item in lines if item.write_name == 'L4')
    return entities, lines, ab, da


def _lit_curves(hover, lines):
    return [
        item for item in lines
        if any(hover_lights_curve(hover, name=name)
               for name in entity_match_names(item))
    ]


def _lit_selected(lines, selected):
    names = set(selected)
    return [item for item in lines if entity_match_names(item) & names]


def test_drifted_hover_on_one_wall_does_not_light_another():
    entities, lines, ab, da = _drifted_lines()
    assert ab.kernel_name == 'L0'
    assert da.kernel_name == 'L3'
    hover = entity_hover_at((0.010, 0.0), entities, px_per_m=PX)
    assert hover is not None
    assert hover.dot is None
    lit = _lit_curves(hover, lines)
    assert lit == [ab]
    assert da not in lit


def test_drifted_selected_names_paint_only_the_selected_wall():
    _entities, lines, ab, da = _drifted_lines()
    assert 'L3' in entity_match_names(ab)
    assert 'L3' not in entity_match_names(da)
    assert 'L0' not in entity_match_names(ab)
    lit = _lit_selected(lines, entity_match_names(ab))
    assert lit == [ab]
    assert da not in lit


def test_dof_highlight_kernel_name_lights_exactly_one_overlay_entity():
    entities, lines, ab, da = _drifted_lines()
    write = write_name_for_kernel_name(entities, 'L3')
    assert write == da.write_name == 'L4'
    assert write != ab.write_name
    lit = _lit_selected(lines, {write})
    assert lit == [da]
    assert ab not in lit


def test_dof_highlight_unnamed_kernel_name_does_not_steal_a_variable():
    entities, lines, ab, da = _drifted_lines()
    bd = next(item for item in lines if not item.write_name)
    assert bd.kernel_name == 'L4'
    write = write_name_for_kernel_name(entities, 'L4')
    assert write
    assert write != da.write_name
    assert write in entity_match_names(bd)
    assert write not in entity_match_names(da)
    assert write not in entity_match_names(ab)
    lit = _lit_selected(lines, {write})
    assert lit == [bd]
    assert da not in lit


def test_new_centre_rect_hover_lights_exactly_one_edge():
    from kenforma.ui.sketch_emit import apply_center_rectangle
    from kenforma.ui.sketch_on_plane import place_on_standard

    blank = (
        "from kenforma.units import mm\n"
        "from kenforma.part import Part\n"
        "part = Part(name='plate')\n"
    )
    placed = place_on_standard('xy')
    got = apply_center_rectangle(blank, placed, (0.02, 0.01), (0.04, 0.03))
    assert not hasattr(got, 'message'), got
    entities = overlay_entities(got.text, placed)
    assert not hasattr(entities, 'message')
    edges = [
        item for item in entities
        if isinstance(item, OverlayLine) and item.write_name.startswith('L')
    ]
    assert len(edges) >= 2
    first = edges[0]
    start, end = first.start_uv, first.end_uv
    uv = (
        start[0] * 0.75 + end[0] * 0.25,
        start[1] * 0.75 + end[1] * 0.25,
    )
    hover = entity_hover_at(uv, entities, px_per_m=PX)
    assert hover is not None
    lit = _lit_curves(hover, edges)
    assert len(lit) == 1
    assert lit[0] is first


def test_predicted_names_match_the_live_sketch_after_a_run():
    from kenforma.units import execute_kenforma_source
    from tests.test_ui_sketch_corner import DRIFTED, _xy

    entities = overlay_entities(DRIFTED, _xy())
    assert not hasattr(entities, 'message')
    predicted = {
        item.kernel_name for item in entities if getattr(item, 'kernel_name', '')
    }
    sketch = execute_kenforma_source(DRIFTED)['profile']()
    live = set()
    for store in (
            getattr(sketch, '_lines', {}),
            getattr(sketch, '_points', {}),
            getattr(sketch, '_circles', {}),
            getattr(sketch, '_arcs', {}),
    ):
        live.update(
            getattr(item, 'name', '')
            for item in store.values()
            if getattr(item, 'name', ''))
    live.discard('origin')
    assert predicted == live


def test_drifted_hover_pins_the_kernel_name():
    entities, _lines, ab, _da = _drifted_lines()
    hover = entity_hover_at((0.010, 0.0), entities, px_per_m=PX)
    assert hover is not None
    assert entity_display_name(hover.entity) == ab.kernel_name == 'L0'


def test_drifted_overlay_relation_solves_cleanly():
    from kenforma.runner import KenformaRunner
    from kenforma.solver import (
        ConstraintSystemStatus, diagnose_sketch, redundant_constraints,
    )
    from kenforma.ui.picking import Refusal
    from kenforma.ui.sketch_constraint import KIND_HORIZONTAL, apply_constraint
    from kenforma.ui.sketch_draw import SketchStroke
    from kenforma.ui.sketch_snap import apply_snapped_stroke
    from kenforma.units import execute_kenforma_source
    from tests.test_ui_sketch_corner import DRIFTED, _xy

    drawn = apply_snapped_stroke(
        DRIFTED, _xy(),
        SketchStroke('line', (0.050, 0.010), (0.060, 0.020)))
    assert not isinstance(drawn, Refusal), drawn
    entities = overlay_entities(drawn.text, _xy())
    line = next(
        item for item in entities
        if isinstance(item, OverlayLine) and item.write_name == 'line')
    got = apply_constraint(drawn.text, _xy(), KIND_HORIZONTAL, (line,))
    assert not isinstance(got, Refusal), got
    assert 'sk.horizontal(line)' in got.text
    result = KenformaRunner().run_source(got.text)
    assert result.errors == []
    sketch = execute_kenforma_source(got.text)['profile']()
    assert diagnose_sketch(sketch) is not ConstraintSystemStatus.OVERCONSTRAINED
    assert redundant_constraints(sketch) == ()


def test_hover_cursor_svgs_are_packaged():
    from importlib.resources import files

    root = files('kenforma.ui').joinpath('cursors')
    texts = []
    for kind in ('line', 'arc', 'point', 'midpoint', 'centre'):
        text = root.joinpath(f'hover_{kind}.svg').read_text(encoding='utf-8')
        assert 'width="32"' in text
        assert 'height="32"' in text
        assert 'viewBox="0 0 32 32"' in text
        texts.append(text)
    assert len(set(texts)) == 5


def test_conflict_pen_style_is_dash_not_construction_dashdot():
    """#3417: conflict DashLine; construction keeps DashDot."""
    assert CONFLICT_PEN_STYLE == 'dash'
    assert CONSTRUCTION_PEN_STYLE == 'dashdot'
    assert CONFLICT_PEN_STYLE != CONSTRUCTION_PEN_STYLE


def test_entity_cue_uv_is_the_midpoint_or_rim():
    line = OverlayLine(
        name='L', start_name='A', end_name='B',
        start_uv=(0.0, 0.0), end_uv=(0.010, 0.0))
    assert entity_cue_uv(line) == pytest.approx((0.005, 0.0))
    circle = OverlayCircle(
        name='C', center_name='O', center_uv=(0.0, 0.0), radius=0.005)
    assert entity_cue_uv(circle) == pytest.approx((0.005, 0.0))
    point = OverlayPoint(name='P', uv=(0.002, 0.003))
    assert entity_cue_uv(point) == pytest.approx((0.002, 0.003))
    assert entity_cue_uv(None) is None
