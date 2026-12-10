"""
Toggle construction geometry, and the hover cursor / stroke policy.

No Qt in the writer tests. The kernel already wraps
``sk.construction`` and already drops those entities from extrude
profiles; this file pins the source flip, that exclusion, and the
named hover constants Andrew asked for.
"""

from __future__ import annotations

from kenforma.export.sketch_loops import _construction_ids
from kenforma.sketch._spline_loop import construction_entity_ids
from kenforma.ui.context_menu import (
    KEY_SKETCH_TOGGLE_CONSTRUCTION, sketch_entity_entries,
)
from kenforma.ui.hover import (
    SKETCH_HOVER_BADGES, SKETCH_HOVER_RESTORE, sketch_hover_cursor,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_construction import toggle_construction
from kenforma.ui.properties import sketch_entity_properties
from kenforma.ui.sketch_constraint import (
    OverlayCircle, OverlayLine, OverlayPoint, overlay_entities,
)
from kenforma.ui.sketch_draw import SketchStroke
from kenforma.ui.sketch_emit import (
    apply_arc, apply_circle, apply_line, apply_polygon, apply_rectangle,
    apply_stroke,
)
from kenforma.ui.sketch_entity_feedback import (
    CONSTRUCTION_PEN_STYLE, CONSTRUCTION_STROKE_RGBA,
    CONSTRUCTION_STROKE_WIDTH, HOVER_STROKE_RGBA, HOVER_STROKE_WIDTH,
    NORMAL_STROKE_WIDTH, SELECTED_STROKE_WIDTH, construction_check_state,
    construction_checked, construction_toggle_targets, entity_display_name,
    entity_is_construction, hover_status, menu_label_snapshot, overlay_kind,
)
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.units import execute_kenforma_source
from tests.test_ui_sketch_corner import DRIFTED


CONSTRUCTION_STATUS_CL0 = 'Marked cl as construction.'
DRIFTED_CONSTRUCTION_STATUS = CONSTRUCTION_STATUS_CL0
DRIFTED_KERNEL_NAME = 'CL0'
DRIFTED_DRAW_KERNEL_NAME = 'L5'


def assert_kernel_display_agrees(entity, *, status_name: str):
    """status == overlay label == Properties name == hover name."""
    overlay_label = entity_display_name(entity)
    properties_name = next(
        value for label, value in sketch_entity_properties(entity)
        if label == 'Entity')
    hover_name = entity_display_name(entity)
    assert status_name == overlay_label == properties_name == hover_name
    text = hover_status(entity, overlay_kind(entity))
    assert hover_name in text


NAMED = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 40.0 * mm, name='C')
    D = sk.point(0.0 * mm, 40.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(B, C, name='L2')
    L3 = sk.line(C, D, name='L3')
    L4 = sk.line(D, A, name='L4')
    return sk
'''

WRAPPED = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    CL = sk.construction(L1, name='CL')
    sk.constrain(sk.horizontal(CL))
    return sk
'''

BARE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    sk.line(A, B)
    return sk
'''


def _xy():
    return place_on_standard('xy')


def _line(source, name='L1'):
    entities = overlay_entities(source, _xy())
    assert not isinstance(entities, Refusal), entities
    return next(
        item for item in entities
        if isinstance(item, OverlayLine) and item.name == name)


def _sketch_from(source: str):
    ns = execute_kenforma_source(source)
    profile = ns.get('profile')
    if callable(profile):
        return profile()
    raise AssertionError('no sketch function in executed source')


class TestToggleConstruction:

    def test_a_named_line_gains_a_construction_wrapper(self):
        line = _line(NAMED)
        got = toggle_construction(NAMED, _xy(), (line,))
        assert not isinstance(got, Refusal), got
        assert 'cl = sk.construction(L1)' in got.text
        assert got.summary == CONSTRUCTION_STATUS_CL0
        sketch = _sketch_from(got.text)
        entity = sketch.get_entity('L1')
        assert id(entity) in construction_entity_ids(sketch)
        assert id(entity) in _construction_ids(sketch)

    def test_toggle_again_removes_the_wrapper_and_keeps_constraints(self):
        line = _line(WRAPPED)
        alias = _line(WRAPPED, name='CL')
        assert entity_is_construction(alias) is True
        got = toggle_construction(WRAPPED, _xy(), (line,))
        assert not isinstance(got, Refusal), got
        assert 'sk.construction' not in got.text
        assert 'sk.horizontal(L1)' in got.text
        assert 'Returned L1 to normal geometry.' == got.summary
        sketch = _sketch_from(got.text)
        entity = sketch.get_entity('L1')
        assert id(entity) not in construction_entity_ids(sketch)

    def test_an_alias_unwraps_the_same_call(self):
        alias = _line(WRAPPED, name='CL')
        got = toggle_construction(WRAPPED, _xy(), (alias,))
        assert not isinstance(got, Refusal), got
        assert 'sk.construction' not in got.text

    def test_a_bare_line_is_named_then_wrapped(self):
        entities = overlay_entities(BARE, _xy())
        assert not isinstance(entities, Refusal), entities
        line = next(item for item in entities if isinstance(item, OverlayLine))
        assert line.name == ''
        got = toggle_construction(BARE, _xy(), (line,))
        assert not isinstance(got, Refusal), got
        assert 'L0 = sk.line(A, B)' in got.text
        assert 'cl = sk.construction(L0)' in got.text

    def test_nothing_selected_is_refused(self):
        got = toggle_construction(NAMED, _xy(), ())
        assert isinstance(got, Refusal)
        assert 'line, arc, circle, or point' in got.message

    def test_round_trip_source_executes(self):
        line = _line(NAMED)
        wrapped = toggle_construction(NAMED, _xy(), (line,))
        assert not isinstance(wrapped, Refusal), wrapped
        first = _sketch_from(wrapped.text)
        assert first._constructions
        alias = next(
            item for item in overlay_entities(wrapped.text, _xy())
            if isinstance(item, OverlayLine) and item.construction_name)
        restored = toggle_construction(wrapped.text, _xy(), (alias,))
        assert not isinstance(restored, Refusal), restored
        second = _sketch_from(restored.text)
        assert second._constructions == {}
        assert 'sk.construction' not in restored.text
        assert restored.text == NAMED

    def test_a_mixed_selection_marks_every_entity_construction(self):
        first = toggle_construction(NAMED, _xy(), (_line(NAMED, 'L1'),))
        assert not isinstance(first, Refusal), first
        overlay = overlay_entities(first.text, _xy())
        assert not isinstance(overlay, Refusal), overlay
        l1 = next(
            item for item in overlay
            if isinstance(item, OverlayLine) and item.name == 'L1')
        l2 = next(
            item for item in overlay
            if isinstance(item, OverlayLine) and item.name == 'L2')
        mixed = toggle_construction(first.text, _xy(), (l1, l2))
        assert not isinstance(mixed, Refusal), mixed
        assert "sk.construction(L1" in mixed.text
        assert "sk.construction(L2" in mixed.text
        sketch = _sketch_from(mixed.text)
        assert id(sketch.get_entity('L1')) in construction_entity_ids(sketch)
        assert id(sketch.get_entity('L2')) in construction_entity_ids(sketch)

    def test_all_construction_selection_returns_every_entity(self):
        l1 = _line(NAMED, 'L1')
        l2 = _line(NAMED, 'L2')
        wrapped = toggle_construction(NAMED, _xy(), (l1, l2))
        assert not isinstance(wrapped, Refusal), wrapped
        overlay = overlay_entities(wrapped.text, _xy())
        assert not isinstance(overlay, Refusal), overlay
        aliases = [
            item for item in overlay
            if isinstance(item, OverlayLine) and item.construction_name]
        assert len(aliases) == 2
        restored = toggle_construction(wrapped.text, _xy(), tuple(aliases))
        assert not isinstance(restored, Refusal), restored
        assert 'sk.construction' not in restored.text
        sketch = _sketch_from(restored.text)
        assert sketch._constructions == {}

    def test_multi_wrap_numbers_cl_in_file_order(self):
        l1 = _line(NAMED, 'L1')
        l2 = _line(NAMED, 'L2')
        got = toggle_construction(NAMED, _xy(), (l2, l1))
        assert not isinstance(got, Refusal), got
        assert 'cl = sk.construction(L1)' in got.text
        assert 'cl_2 = sk.construction(L2)' in got.text
        assert got.text.index('cl = sk.construction(L1)') < got.text.index(
            'cl_2 = sk.construction(L2)')
        assert got.summary == 'Marked 2 entities as construction.'

    def test_set_construction_keeps_the_line_chain(self):
        from kenforma.ui.sketch_draw import SketchDrawSession, TOOL_LINE

        s = SketchDrawSession(tool=TOOL_LINE)
        s.press((0.0, 0.0), (0.0, 0.0))
        s.release((0.0, 0.0), (0.0, 0.0))
        s.set_construction(True)
        s.press((0.04, 0.0), (40.0, 0.0))
        assert s.release((0.04, 0.0), (40.0, 0.0)).kind == 'centerline'
        assert s.pending

    def test_construction_clears_on_tool_cancel_and_end_chain(self):
        from kenforma.ui.sketch_draw import (
            SketchDrawSession, TOOL_CENTERLINE, TOOL_CIRCLE, TOOL_LINE,
        )

        s = SketchDrawSession(tool=TOOL_LINE)
        assert s.construction is False
        s.press((0.0, 0.0), (0.0, 0.0))
        s.release((0.0, 0.0), (0.0, 0.0))
        s.set_construction(True)
        s.set_tool(TOOL_CIRCLE)
        s.set_tool(TOOL_LINE)
        assert s.construction is False
        s.press((0.0, 0.0), (0.0, 0.0))
        s.release((0.0, 0.0), (0.0, 0.0))
        s.press((0.04, 0.0), (40.0, 0.0))
        assert s.release((0.04, 0.0), (40.0, 0.0)).kind == 'line'

        s = SketchDrawSession(tool=TOOL_LINE)
        s.press((0.0, 0.0), (0.0, 0.0))
        s.release((0.0, 0.0), (0.0, 0.0))
        s.set_construction(True)
        s.cancel()
        assert s.construction is False

        s = SketchDrawSession(tool=TOOL_LINE)
        s.press((0.0, 0.0), (0.0, 0.0))
        s.release((0.0, 0.0), (0.0, 0.0))
        s.set_construction(True)
        s.end_chain()
        assert s.construction is False
        s.press((0.0, 0.04), (0.0, 40.0))
        s.release((0.0, 0.04), (0.0, 40.0))
        s.press((0.04, 0.04), (40.0, 40.0))
        assert s.release((0.04, 0.04), (40.0, 40.0)).kind == 'line'

        c = SketchDrawSession(tool=TOOL_CENTERLINE)
        assert c.construction is True
        c.press((0.0, 0.0), (0.0, 0.0))
        c.release((0.0, 0.0), (0.0, 0.0))
        c.set_construction(False)
        c.press((0.04, 0.0), (40.0, 0.0))
        assert c.release((0.04, 0.0), (40.0, 0.0)).kind == 'line'
        c.set_construction(False)
        c.cancel()
        assert c.construction is True
        c.set_construction(False)
        c.end_chain()
        assert c.construction is True

    def test_one_edit_undoes_and_redoes_every_toggled_entity(self):
        l1 = _line(NAMED, 'L1')
        l2 = _line(NAMED, 'L2')
        edit = toggle_construction(NAMED, _xy(), (l1, l2))
        assert not isinstance(edit, Refusal), edit
        assert edit.base == NAMED
        assert "sk.construction(L1" in edit.text
        assert "sk.construction(L2" in edit.text
        undone = edit.base
        assert 'sk.construction' not in undone
        redone = toggle_construction(undone, _xy(), (l1, l2))
        assert not isinstance(redone, Refusal), redone
        assert redone.text == edit.text

    def test_a_construction_line_drops_the_closed_profile(self):
        from kenforma.export.sketch_loops import (
            _collect_loops, closed_profile_loops,
        )

        before = _sketch_from(NAMED)
        assert len(closed_profile_loops(before, feature='Pad')) == 1
        edit = toggle_construction(NAMED, _xy(), (_line(NAMED, 'L1'),))
        assert not isinstance(edit, Refusal), edit
        after = _sketch_from(edit.text)
        loops, open_groups, *_rest = _collect_loops(after)
        assert loops == []
        assert open_groups

    def test_save_reload_preserves_the_flag(self, tmp_path):
        from kenforma.runner import KenformaRunner

        edit = toggle_construction(NAMED, _xy(), (_line(NAMED, 'L1'),))
        assert not isinstance(edit, Refusal), edit
        path = tmp_path / 'plate.kenforma'
        path.write_text(edit.text, encoding='utf-8')
        result = KenformaRunner().run(str(path))
        assert result.success, result.errors
        reloaded = _sketch_from(path.read_text(encoding='utf-8'))
        entity = reloaded.get_entity('L1')
        assert id(entity) in construction_entity_ids(reloaded)
        assert reloaded._constructions

    def test_drifted_file_status_names_the_kernel_entity(self):
        line = next(
            item for item in overlay_entities(DRIFTED, _xy())
            if isinstance(item, OverlayLine) and item.write_name == 'L3')
        got = toggle_construction(DRIFTED, _xy(), (line,))
        assert not isinstance(got, Refusal), got
        assert 'cl = sk.construction(L3)' in got.text
        assert "name='cl'" not in got.text
        assert got.summary == DRIFTED_CONSTRUCTION_STATUS
        overlay = overlay_entities(got.text, _xy())
        assert not isinstance(overlay, Refusal), overlay
        original = next(
            item for item in overlay
            if isinstance(item, OverlayLine) and item.write_name == 'L3')
        alias = next(
            item for item in overlay
            if isinstance(item, OverlayLine) and item.write_name == 'cl')
        assert original.write_name == 'L3'
        assert alias.write_name == 'cl'
        assert_kernel_display_agrees(original, status_name=DRIFTED_KERNEL_NAME)
        assert_kernel_display_agrees(alias, status_name=DRIFTED_KERNEL_NAME)

    def test_drifted_file_draw_names_the_kernel_entity(self):
        from kenforma.ui.sketch_draw import SketchStroke
        from kenforma.ui.sketch_snap import apply_snapped_stroke

        got = apply_snapped_stroke(
            DRIFTED, _xy(),
            SketchStroke('line', (0.050, 0.0), (0.060, 0.010)))
        assert not isinstance(got, Refusal), got
        assert got.summary == 'Drew a line on XY.'
        assert 'line = sk.line(' in got.text
        overlay = overlay_entities(got.text, _xy())
        assert not isinstance(overlay, Refusal), overlay
        new_line = next(
            item for item in overlay
            if isinstance(item, OverlayLine) and item.write_name == 'line')
        assert new_line.write_name == 'line'
        assert_kernel_display_agrees(
            new_line, status_name=DRIFTED_DRAW_KERNEL_NAME)

    def test_construction_round_trip_on_a_drifted_file(self):
        line = next(
            item for item in overlay_entities(DRIFTED, _xy())
            if isinstance(item, OverlayLine) and item.write_name == 'L3')
        first = toggle_construction(DRIFTED, _xy(), (line,))
        assert not isinstance(first, Refusal), first
        assert first.summary == DRIFTED_CONSTRUCTION_STATUS
        overlay = overlay_entities(first.text, _xy())
        assert not isinstance(overlay, Refusal), overlay
        alias = next(
            item for item in overlay
            if isinstance(item, OverlayLine) and item.construction_name)
        off = toggle_construction(first.text, _xy(), (alias,))
        assert not isinstance(off, Refusal), off
        assert 'sk.construction' not in off.text
        line_again = next(
            item for item in overlay_entities(off.text, _xy())
            if isinstance(item, OverlayLine) and item.write_name == 'L3')
        second = toggle_construction(off.text, _xy(), (line_again,))
        assert not isinstance(second, Refusal), second
        assert second.text == first.text
        assert second.summary == first.summary
        assert 'cl = sk.construction(L3)' in second.text
        assert second.text.count('cl = sk.construction') == 1


class TestConstructionMenuState:

    def test_targets_dedupe_an_alias_of_the_same_line(self):
        line = _line(WRAPPED)
        alias = _line(WRAPPED, name='CL')
        targets = construction_toggle_targets((line, alias))
        assert len(targets) == 1
        assert construction_checked((alias,)) is True
        assert construction_checked((line, alias)) is True

    def test_a_normal_line_is_not_checked(self):
        line = _line(NAMED)
        assert construction_checked((line,)) is False
        assert construction_toggle_targets((line,)) == [line]


class TestHoverPolicy:

    def test_named_constants_are_visibly_distinct(self):
        from kenforma.ui.theme import current_theme
        theme = current_theme()
        assert HOVER_STROKE_RGBA == theme.rgba8('hover')
        assert HOVER_STROKE_WIDTH == 3.5
        assert HOVER_STROKE_WIDTH > SELECTED_STROKE_WIDTH > NORMAL_STROKE_WIDTH
        assert CONSTRUCTION_STROKE_RGBA != HOVER_STROKE_RGBA
        assert CONSTRUCTION_STROKE_RGBA == theme.rgba8('construction', 255)
        assert CONSTRUCTION_STROKE_WIDTH == NORMAL_STROKE_WIDTH
        assert CONSTRUCTION_PEN_STYLE == 'dashdot'

    def test_a_pickable_entity_asks_for_the_kind_badge(self):
        line = _line(NAMED)
        hover = type('Hover', (), {
            'entity': line, 'kind': 'line', 'badge': 'line',
        })()
        assert sketch_hover_cursor(hover) == 'line'
        assert sketch_hover_cursor(None) == SKETCH_HOVER_RESTORE
        assert SKETCH_HOVER_BADGES == frozenset({
            'line', 'arc', 'point', 'midpoint', 'centre',
        })
        for badge in SKETCH_HOVER_BADGES:
            hit = type('Hover', (), {'badge': badge})()
            assert sketch_hover_cursor(hit) == badge
        circle = type('Hover', (), {'badge': 'circle'})()
        assert sketch_hover_cursor(circle) == 'arc'


BLANK = 'from kenforma.part import Part\n\npart = Part(name=\'bare\')\n'

TWO_SKETCHES = NAMED + (
    '\n@part.sketch(part.XZ_plane)\n'
    'def other(sk):\n'
    "    A = sk.point(0.0 * mm, 0.0 * mm, name='A')\n"
    "    B = sk.point(1.0 * mm, 0.0 * mm, name='B')\n"
    "    L1 = sk.line(A, B, name='L1')\n    return sk\n")

SHADOWED = NAMED.replace(
    "L1 = sk.line(A, B, name='L1')\n    L2 = sk.line(B, C, name='L2')\n"
    "    L3 = sk.line(C, D, name='L3')\n    L4 = sk.line(D, A, name='L4')",
    'L1 = sk.line(A, B)\n    L1 = sk.line(C, D)')


def _overlay_kind(source, cls, placed=None):
    placed = placed or _xy()
    entities = overlay_entities(source, placed)
    assert not isinstance(entities, Refusal), entities
    return [item for item in entities if isinstance(item, cls)]


def _round_trip_drawn(drawn):
    assert not isinstance(drawn, Refusal), drawn
    after = drawn.text
    line = next(
        item for item in overlay_entities(after, _xy())
        if isinstance(item, OverlayLine))
    assert ('For construction', 'no') in sketch_entity_properties(line)
    wrapped = toggle_construction(after, _xy(), (line,))
    alias = next(
        item for item in overlay_entities(wrapped.text, _xy())
        if isinstance(item, OverlayLine) and item.construction_name)
    assert ('For construction', 'yes') in sketch_entity_properties(alias)
    restored = toggle_construction(wrapped.text, _xy(), (alias,))
    assert restored.text == after
    return after, wrapped, restored


def _round_trip_kind(drawn, cls, **want):
    after = drawn.text
    item = next(
        ent for ent in overlay_entities(after, _xy())
        if isinstance(ent, cls)
        and getattr(ent, 'name', '') != 'origin'
        and all(getattr(ent, key) == val for key, val in want.items()))
    wrapped = toggle_construction(after, _xy(), (item,))
    alias = next(
        ent for ent in overlay_entities(wrapped.text, _xy())
        if isinstance(ent, cls) and ent.construction_name)
    assert toggle_construction(wrapped.text, _xy(), (alias,)).text == after


class TestAndrewLineToConstruction:
    """#3358: UI-drawn line → Construction Geometry / For construction."""

    def test_a_ui_drawn_line_wraps_and_unwraps_byte_identically(self):
        drawn = apply_line(BLANK, _xy(), (0.0, 0.0), (0.040, 0.0))
        after, wrapped, restored = _round_trip_drawn(drawn)
        assert ' = sk.line(' not in after.split('def ')[-1]
        assert restored.text == after
        assert 'sk.construction(' in wrapped.text

    def test_construction_geometry_is_a_top_level_row(self):
        line = _line(NAMED)
        entries = sketch_entity_entries(entity=line, selected=(line,))
        labels = menu_label_snapshot(entries)
        assert 'Properties' not in labels
        assert labels.count('Construction Geometry') == 1
        assert labels.index('Construction Geometry') < labels.index(
            'Properties…')
        row = next(
            item for item in entries
            if getattr(item, 'key', '') == KEY_SKETCH_TOGGLE_CONSTRUCTION)
        assert row.checkable is True and row.checked is False

    def test_for_construction_row_is_the_checkbox_source(self):
        line = _line(NAMED)
        assert sketch_entity_properties(line)[-1] == ('For construction', 'no')
        wrapped = toggle_construction(NAMED, _xy(), (line,), want=True)
        alias = next(
            item for item in overlay_entities(wrapped.text, _xy())
            if isinstance(item, OverlayLine) and item.construction_name)
        assert sketch_entity_properties(alias)[-1] == ('For construction', 'yes')


class TestConstructionIdentityAndKinds:

    def test_same_name_and_shadow_resolve_by_lineno(self):
        from kenforma.ui.sketch_on_plane import place_on_standard

        xy = place_on_standard('xy')
        line = next(
            item for item in overlay_entities(TWO_SKETCHES, xy)
            if isinstance(item, OverlayLine) and item.name == 'L1')
        got = toggle_construction(TWO_SKETCHES, xy, (line,))
        assert 'sk.construction(L1)' in got.text[
            got.text.index('def profile'):got.text.index('def other')]
        assert 'sk.construction' not in got.text[got.text.index('def other'):]
        first, second = _overlay_kind(SHADOWED, OverlayLine)
        body = toggle_construction(SHADOWED, _xy(), (first,)).text
        assert body.index('L1 = sk.line(A, B)') < body.index(
            'sk.construction(L1)') < body.index('L1 = sk.line(C, D)')
        overlay = overlay_entities(body, _xy())
        assert any(
            item.construction_name for item in overlay
            if isinstance(item, OverlayLine) and item.lineno == first.lineno)
        assert not any(
            item.construction_name for item in overlay
            if isinstance(item, OverlayLine) and item.lineno == second.lineno)

    def test_rectangle_polygon_arc_circle_and_point_round_trip(self):
        import math

        _round_trip_drawn(
            apply_rectangle(BLANK, _xy(), (0.0, 0.0), (0.040, 0.020)))
        _round_trip_drawn(apply_polygon(
            BLANK, _xy(),
            ((0.0, 0.0), (0.020, 0.0), (0.010, 0.020))))
        _round_trip_kind(
            apply_arc(BLANK, _xy(), (0.0, 0.0), 0.010, 0.0, math.pi / 2),
            OverlayCircle, kind='arc')
        _round_trip_kind(
            apply_circle(BLANK, _xy(), (0.0, 0.0), 0.010),
            OverlayCircle, kind='circle')
        _round_trip_kind(
            apply_stroke(BLANK, _xy(), SketchStroke('point', (0.010, 0.010))),
            OverlayPoint)

    def test_the_sketch_origin_is_refused(self):
        origin = OverlayPoint(name='origin', uv=(0.0, 0.0), lineno=0)
        got = toggle_construction(NAMED, _xy(), (origin,))
        assert isinstance(got, Refusal)
        assert 'line, arc, circle, or point' in got.message

    def test_want_true_on_a_mixed_selection_wraps_every_entity(self):
        first = toggle_construction(NAMED, _xy(), (_line(NAMED, 'L1'),))
        overlay = overlay_entities(first.text, _xy())
        l1 = next(
            item for item in overlay
            if isinstance(item, OverlayLine) and item.name == 'L1')
        alias = next(
            item for item in overlay
            if isinstance(item, OverlayLine) and item.construction_name
            and item.lineno == l1.lineno)
        l2 = next(
            item for item in overlay
            if isinstance(item, OverlayLine) and item.name == 'L2')
        assert construction_check_state((l1, alias, l2)) is None
        assert sketch_entity_properties(l1, selected=(l1, alias, l2))[-1] == (
            'For construction', 'mixed')
        got = toggle_construction(first.text, _xy(), (l1, l2), want=True)
        assert not isinstance(got, Refusal), got
        assert 'sk.construction(L1)' in got.text
        assert 'sk.construction(L2)' in got.text
        assert toggle_construction(
            got.text, _xy(), (l1, l2), want=True).text == got.text


# Mutants: always-tristate; mid-chain wraps L1; sticky construction
# after set_tool/cancel/end_chain; cancel/end_chain force False on
# Centerline; centerline uncheck ignored; partial writes False;
# no _sync_box after write; mixed properties 'no'.
