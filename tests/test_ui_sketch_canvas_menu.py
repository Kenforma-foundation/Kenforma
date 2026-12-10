"""
Sketch tools from the canvas right-click, and the fixed sketch ring.

No Qt. The menu and the ring are decided here; the window only
dispatches the key onto the starter that already exists.
"""

from __future__ import annotations

from dataclasses import replace

from kenforma.ui.context_menu import (
    EMPTY, EDGE_IN_PART, FACE_IN_PART, SKETCH_DIMENSION, SKETCH_ENTITY,
    MenuState, Target, entries_for, toolbar_entries,
)
from kenforma.ui.radial_menu_model import (
    RADIAL_GAP, RadialItem, angle_of, chosen, hit_test, layout, layout_slots,
    polar,
)
from kenforma.ui.sketch_constraint import (
    OverlayLine, OverlayPoint, overlay_entities,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_delete import delete_entities, delete_entity
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.viewport_ring import RING_ORDER, ring_entries


def _leaves(entries):
    out = []
    for entry in entries:
        nested = getattr(entry, 'entries', None)
        if getattr(entry, 'title', None) is not None and nested is not None:
            out.extend(nested)
        else:
            out.append(entry)
    return out


def _keys(entries):
    return [entry.key for entry in _leaves(entries)]


def _labels(entries):
    return [entry.label for entry in _leaves(entries)]


PART = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    CL = sk.construction(L1, name='CL')
    sk.constrain(sk.horizontal(L1))
    return sk
'''


class TestSketchCanvasMenu:

    def setup_method(self):
        self.entries = entries_for(
            Target(EMPTY), MenuState(has_part=True, sketch_active=True))

    def test_the_order_and_which_rows_are_live(self):
        assert [(e.key, e.label, e.enabled) for e in self.entries] == [
            ('sketch_line', 'Line', True),
            ('sketch_rectangle', 'Rectangle', True),
            ('sketch_circle', 'Circle', True),
            ('sketch_arc', 'Arc', True),
            ('sketch_centerline', 'Centerline', True),
            ('sketch_point', 'Point', True),
            ('sketch_smart_dimension', 'Smart Dimension', True),
            ('sketch_trim', 'Trim', True),
            ('sketch_import_dxf', 'Import DXF…', True),
            ('sketch_exit', 'Exit Sketch', True),
        ]

    def test_disabled_rows_say_what_to_do(self):
        by_label = {e.label: e for e in self.entries}
        assert by_label['Centerline'].tooltip == (
            'Centerline: draw a construction line (features ignore it)')
        assert by_label['Point'].tooltip == 'Point: place a sketch point'
        assert 'S4' not in by_label['Centerline'].tooltip
        assert 'S4' not in by_label['Point'].tooltip
        for entry in self.entries:
            if entry.enabled and entry.key not in (
                    'sketch_centerline', 'sketch_point'):
                assert entry.tooltip == ''

    def test_a_face_click_while_sketching_offers_the_tools(self):
        """The host face is the canvas. #3038: FACE_IN_PART hid Line."""
        got = entries_for(
            Target(FACE_IN_PART, None, 'Plate.top'),
            MenuState(has_part=True, sketch_active=True))
        labels = _labels(got)
        assert labels[:3] == ['Line', 'Rectangle', 'Circle']
        by_label = {entry.label: entry for entry in _leaves(got)}
        assert by_label['Line'].enabled is True
        assert by_label['Rectangle'].enabled is True
        assert by_label['Circle'].enabled is True
        assert 'Copy face id' not in labels
        assert 'End chain' not in _labels(self.entries)

    def test_an_edge_click_while_sketching_offers_the_tools(self):
        """A host-edge hit is canvas too. #3038 sitting-sketch menu."""
        got = entries_for(
            Target(EDGE_IN_PART, None, 'Plate.top.edge_0'),
            MenuState(has_part=True, sketch_active=True))
        labels = _labels(got)
        assert labels[:4] == ['Line', 'Rectangle', 'Circle', 'Arc']
        by_label = {entry.label: entry for entry in _leaves(got)}
        assert by_label['Line'].enabled is True
        assert by_label['Rectangle'].enabled is True
        assert by_label['Circle'].enabled is True
        assert by_label['Arc'].enabled is True

    def test_end_chain_is_first_only_while_chaining(self):
        chained = entries_for(
            Target(EMPTY),
            MenuState(has_part=True, sketch_active=True, sketch_chaining=True))
        assert chained[0].label == 'End chain'
        assert chained[0].key == 'sketch_end_chain'
        assert chained[0].enabled is True
        assert [entry.label for entry in chained[1:]] == [
            'Line', 'Rectangle', 'Circle', 'Arc', 'Centerline',
            'Point', 'Smart Dimension', 'Trim', 'Import DXF…',
            'Exit Sketch',
        ]
        idle = entries_for(
            Target(EMPTY), MenuState(has_part=True, sketch_active=True))
        assert 'End chain' not in _labels(idle)

    def test_the_separators(self):
        from kenforma.ui.context_menu import menu_groups, sketch_canvas_entries

        assert menu_groups(sketch_canvas_entries(chaining=False)) == [
            ['Line', 'Rectangle', 'Circle', 'Arc',
             'Centerline', 'Point'],
            ['Smart Dimension', 'Trim'],
            ['Import DXF…'],
            ['Exit Sketch'],
        ]
        assert menu_groups(sketch_canvas_entries(chaining=True)) == [
            ['End chain'],
            ['Line', 'Rectangle', 'Circle', 'Arc',
             'Centerline', 'Point'],
            ['Smart Dimension', 'Trim'],
            ['Import DXF…'],
            ['Exit Sketch'],
        ]

    def test_the_shortcuts_and_glyphs(self):
        by_label = {entry.label: entry for entry in self.entries}
        assert by_label['Line'].shortcut == 'L'
        assert by_label['Rectangle'].shortcut == 'R'
        assert by_label['Circle'].shortcut == 'C'
        assert by_label['Arc'].shortcut == 'A'
        assert by_label['Smart Dimension'].shortcut == 'D'
        assert by_label['Trim'].shortcut == 'T'
        assert by_label['Line'].glyph == 'sketch_line'
        assert by_label['Trim'].glyph == 'sketch_trim'
        assert by_label['Exit Sketch'].glyph == 'sketch_exit'
        assert by_label['Line'].short == 'Line'
        assert by_label['Rectangle'].short == 'Rect'
        assert by_label['Smart Dimension'].short == 'Dim'
        assert by_label['Exit Sketch'].short == 'Exit'

    def test_point_and_centerline_are_absent_outside_a_sketch(self):
        got = entries_for(
            Target(EMPTY), MenuState(has_part=True, sketch_active=False))
        labels = _labels(got)
        assert 'Point' not in labels
        assert 'Centerline' not in labels

    def test_a_sitting_sketch_has_no_toolbar_strip(self):
        idle = MenuState(has_part=True, sketch_active=True)
        assert toolbar_entries(Target(EMPTY), idle) == []
        assert toolbar_entries(
            Target(SKETCH_ENTITY, identifier='L1'), idle) == []
        assert toolbar_entries(
            Target(SKETCH_DIMENSION, identifier='dim@3'), idle) == []


class TestSketchEntityMenu:

    def setup_method(self):
        self.entries = entries_for(
            Target('sketch_entity', identifier='L1'),
            MenuState(sketch_active=True))

    def test_the_first_level_and_the_relation_submenu(self):
        from kenforma.ui.sketch_entity_feedback import (
            menu_label_snapshot, menu_leaves,
        )

        assert menu_label_snapshot(self.entries)[0:18] == (
            'Dimension', 'Move Entities', '  Move Entities',
            '  Copy Entities', '  Rotate Entities', '  Scale Entities',
            '  Stretch Entities', 'Modify', '  Mirror Entities',
            '  Offset Entities', '  Sketch Fillet', '  Sketch Chamfer',
            '  Trim here', '  Replace Entity', 'Delete',
            'Construction Geometry', 'Properties…', 'Add relation',
        )
        first = [e for e in self.entries if getattr(e, 'label', None)]
        assert [(e.key, e.label, e.enabled) for e in first] == [
            ('sketch_smart_dimension', 'Dimension', True),
            ('sketch_delete', 'Delete', True),
            ('sketch_toggle_construction', 'Construction Geometry', True),
            ('properties', 'Properties…', True),
        ]
        titles = [e.title for e in self.entries if getattr(e, 'title', None)]
        assert titles == ['Move Entities', 'Modify', 'Add relation']
        construction = next(
            e for e in first if e.key == 'sketch_toggle_construction')
        assert construction.checkable is True
        assert construction.checked is False
        modify = next(g for g in self.entries if getattr(g, 'title', None) == 'Modify')
        assert [(e.key, e.label, e.enabled) for e in modify.entries] == [
            ('sketch_mirror', 'Mirror Entities', False),
            ('sketch_offset', 'Offset Entities', True),
            ('sketch_fillet', 'Sketch Fillet', True),
            ('sketch_chamfer', 'Sketch Chamfer', True),
            ('sketch_trim', 'Trim here', True),
            ('sketch_replace', 'Replace Entity', False)]
        group = self.entries[-1]
        assert group.title == 'Add relation'
        assert [child.label for child in group.entries] == sorted(
            child.label for child in group.entries)
        leaves = menu_leaves(self.entries)
        assert [e.key for e in leaves if e.key.startswith('sketch_relation_')] == [
            'sketch_relation_collinear',
            'sketch_relation_equal',
            'sketch_relation_fix',
            'sketch_relation_horizontal',
            'sketch_relation_midpoint',
            'sketch_relation_parallel',
            'sketch_relation_perpendicular',
            'sketch_relation_symmetric',
            'sketch_relation_tangent',
            'sketch_relation_vertical',
        ]

    def test_the_disabled_reasons(self):
        from kenforma.ui.sketch_entity_feedback import menu_leaves

        construction = next(
            e for e in menu_leaves(self.entries)
            if getattr(e, 'label', '') == 'Construction Geometry')
        assert construction.enabled is True
        assert construction.checkable is True
        assert construction.checked is False
        assert construction.tooltip == (
            'Toggle construction geometry. Construction draws dashed, '
            'stays in constraints, and is ignored when extruding.')
        assert 'S3' not in construction.tooltip
        delete = next(
            e for e in self.entries if getattr(e, 'label', '') == 'Delete')
        assert delete.enabled is True
        assert delete.tooltip == ''


class TestOutsideSketchTheMenuIsUnchanged:

    def test_empty_space_in_a_part_run(self):
        got = entries_for(
            Target(EMPTY), MenuState(has_part=True, can_fit=True, can_home=True))
        assert [(e.label, e.enabled, e.tooltip) for e in got] == [
            ('Fit to view', True, ''),
            ('Home view', True, ''),
            ('Mate two faces', False, 'Run an assembly first (F5)'),
            ('Named faces', True, ''),
            ('Move', True, 'Drag this solid with the triad'),
            ('Sketch on plane', True,
             'Pick a plane or a flat face; Esc cancels'),
            ('Drag dimension', False,
             'Open a sketch tab whose profile carries a length '
             'or radius constraint'),
            ('Drag depth', False,
             'Select a feature with a length — an extrude, a cut, a '
             'fillet, a chamfer or a linear pattern'),
        ]
        assert 'Line' not in _labels(got)
        assert 'Exit Sketch' not in _labels(got)

    def test_nothing_loaded_is_the_view_menu(self):
        got = entries_for(Target(EMPTY), MenuState())
        assert _labels(got) == [
            'Fit to view', 'Home view', 'Mate two faces', 'Named faces',
        ]
        assert got[0].tooltip == 'Run a part or an assembly first (F5)'
        assert got[2].tooltip == 'Run an assembly first (F5)'


class TestSketchRing:

    def setup_method(self):
        self.slots = ring_entries(MenuState(sketch_active=True, has_part=True))
        self.segments = layout_slots(self.slots)

    def test_the_compass_and_the_northwest_gap(self):
        assert [slot.key if slot is not RADIAL_GAP else None
                for slot in self.slots] == [
            'sketch_line',
            'sketch_rectangle',
            'sketch_circle',
            'sketch_arc',
            'sketch_smart_dimension',
            'sketch_trim',
            'sketch_exit',
            None,
        ]
        live = [segment for segment in self.segments if not segment.dead]
        assert [(s.item.key, s.mid_deg) for s in live] == [
            ('sketch_line', 0.0),
            ('sketch_rectangle', 45.0),
            ('sketch_circle', 90.0),
            ('sketch_arc', 135.0),
            ('sketch_smart_dimension', 180.0),
            ('sketch_trim', 225.0),
            ('sketch_exit', 270.0),
        ]
        dead = [segment for segment in self.segments if segment.dead]
        assert len(dead) == 1
        assert dead[0].mid_deg == 315.0
        assert dead[0].item.label == ''
        assert dead[0].item.enabled is False
        dx, dy = polar(315.0, 90.0)
        assert abs(angle_of(dx, dy) - 315.0) < 1e-6
        assert hit_test(self.segments, dx, dy) is None
        assert chosen(self.segments, dx, dy) is None

    def test_each_live_direction_is_its_compass_point(self):
        expect = {
            'sketch_line': 0.0,
            'sketch_rectangle': 45.0,
            'sketch_circle': 90.0,
            'sketch_arc': 135.0,
            'sketch_smart_dimension': 180.0,
            'sketch_trim': 225.0,
            'sketch_exit': 270.0,
        }
        for segment in self.segments:
            if segment.dead:
                continue
            dx, dy = polar(segment.mid_deg, 90.0)
            assert hit_test(self.segments, dx, dy) == segment.index
            chosen_item = chosen(self.segments, dx, dy)
            assert chosen_item is not None
            assert chosen_item.key == segment.item.key
            assert segment.mid_deg == expect[segment.item.key]
            assert segment.item.label == {
                'sketch_line': 'Line',
                'sketch_rectangle': 'Rectangle',
                'sketch_circle': 'Circle',
                'sketch_arc': 'Arc',
                'sketch_smart_dimension': 'Smart Dimension',
                'sketch_trim': 'Trim',
                'sketch_exit': 'Exit Sketch',
            }[segment.item.key]
            assert segment.item.tooltip == ''

    def test_a_disabled_tool_keeps_its_segment(self):
        slots = list(self.slots)
        slots[1] = replace(
            slots[1], enabled=False,
            tooltip='Sit the sketch on a plane first.')
        again = layout_slots(slots)
        live = [segment for segment in again if not segment.dead]
        assert [s.mid_deg for s in live] == [
            0.0, 45.0, 90.0, 135.0, 180.0, 225.0, 270.0]
        assert [segment.mid_deg for segment in again if segment.dead] == [
            315.0]
        assert again[1].item.enabled is False
        assert again[1].item.tooltip == 'Sit the sketch on a plane first.'
        dx, dy = polar(45.0, 90.0)
        assert hit_test(again, dx, dy) == 1
        assert chosen(again, dx, dy) is None

    def test_seven_even_items_are_not_the_compass(self):
        """``layout`` spaces by count. Seven items would leave north
        and then miss every other compass point."""
        even = layout([RadialItem(f'k{i}', f'I{i}') for i in range(7)])
        assert [s.mid_deg for s in even] != [
            0.0, 45.0, 90.0, 135.0, 180.0, 225.0, 270.0]


class TestOutsideSketchTheRingIsUnchanged:

    def test_the_six_directions(self):
        got = ring_entries(MenuState())
        assert _keys(got) == list(RING_ORDER)
        assert _labels(got) == [
            'Mate two faces',
            'Named faces',
            'Drag dimension',
            'Drag depth',
            'Transparent',
            'Open this part',
        ]
        assert got[0].tooltip == 'Run an assembly first (F5)'
        assert got[2].tooltip == (
            'Open a sketch tab whose profile carries a length '
            'or radius constraint')
        assert got[3].tooltip == (
            'Select a feature with a length — an extrude, a cut, a '
            'fillet, a chamfer or a linear pattern')
        assert got[4].tooltip == 'Click a part first'
        assert got[5].tooltip == 'Click a part first'
        assert got[1].tooltip == ''
        assert len(got) == 6
        assert 'Line' not in _labels(got)

    def test_layout_of_those_six_still_starts_at_north(self):
        ring = layout([RadialItem(key, key) for key in (
            'mate_mode', 'named_faces', 'drag_sketch_dimension',
            'drag_feature', 'toggle_transparency', 'open')])
        assert [s.mid_deg for s in ring] == [
            0.0, 60.0, 120.0, 180.0, 240.0, 300.0]

    def test_a_part_run_is_still_those_six(self):
        got = ring_entries(MenuState(has_part=True, can_fit=True))
        assert _labels(got) == [
            'Mate two faces',
            'Named faces',
            'Drag dimension',
            'Drag depth',
            'Transparent',
            'Open this part',
        ]

    def test_a_drawing_has_no_ring_even_if_a_sketch_flag_is_set(self):
        assert ring_entries(MenuState(drawing_doc=True, sketch_active=True)) == []


def _line(source, name='L1'):
    placed = place_on_standard('xy')
    entities = overlay_entities(source, placed)
    line = next(e for e in entities
                if isinstance(e, OverlayLine) and e.name == name)
    return placed, line


def _point(source, name):
    placed = place_on_standard('xy')
    entities = overlay_entities(source, placed)
    point = next(e for e in entities
                 if isinstance(e, OverlayPoint) and e.name == name)
    return placed, point


def _runs(text, placed):
    import ast
    ast.parse(text)
    got = overlay_entities(text, placed)
    assert not isinstance(got, Refusal)
    namespace = {'__name__': 'deleted_sketch'}
    exec(compile(text, '<deleted>', 'exec'), namespace)
    namespace['profile']()


def test_sketch_state_menu_and_ring_order():
    """The acceptance pin named in the sketch-canvas spec."""
    from kenforma.ui.context_menu import menu_groups

    idle_state = MenuState(has_part=True, sketch_active=True)
    idle = entries_for(Target(EMPTY), idle_state)
    assert [entry.label for entry in idle] == [
        'Line', 'Rectangle', 'Circle', 'Arc', 'Centerline',
        'Point', 'Smart Dimension', 'Trim', 'Import DXF…',
        'Exit Sketch',
    ]
    assert 'End chain' not in [entry.label for entry in idle]
    armed = entries_for(
        Target(EMPTY), replace(idle_state, sketch_chaining=True))
    assert armed[0].label == 'End chain'
    assert menu_groups(idle) == [
        ['Line', 'Rectangle', 'Circle', 'Arc',
         'Centerline', 'Point'],
        ['Smart Dimension', 'Trim'],
        ['Import DXF…'],
        ['Exit Sketch'],
    ]
    assert menu_groups(armed) == [
        ['End chain'],
        ['Line', 'Rectangle', 'Circle', 'Arc',
         'Centerline', 'Point'],
        ['Smart Dimension', 'Trim'],
        ['Import DXF…'],
        ['Exit Sketch'],
    ]
    segments = layout_slots(ring_entries(idle_state))
    assert [None if segment.dead else segment.item.key
            for segment in segments] == [
        'sketch_line', 'sketch_rectangle', 'sketch_circle', 'sketch_arc',
        'sketch_smart_dimension', 'sketch_trim', 'sketch_exit', None,
    ]
    assert [segment.mid_deg for segment in segments] == [
        0.0, 45.0, 90.0, 135.0, 180.0, 225.0, 270.0, 315.0]
    assert segments[-1].dead is True


class TestDeleteIsOneSpanBatch:

    def test_the_line_and_its_construction_wrapper_go(self):
        placed, line = _line(PART)
        edit = delete_entity(PART, placed, line)
        assert 'L1 = sk.line' not in edit.text
        assert 'sk.construction' not in edit.text
        assert 'sk.point' in edit.text
        assert 'sk.horizontal' not in edit.text
        assert edit.summary == 'Deleted L1 and 1 constraint on it.'
        text = PART
        for start, end, expected, replacement in sorted(
                edit.edits, key=lambda item: item[0], reverse=True):
            assert PART[start:end] == expected
            text = text[:start] + replacement + text[end:]
        assert text == edit.text
        assert len(edit.edits) == 3
        _runs(edit.text, placed)

    def test_nothing_dependent_has_no_suffix(self):
        source = PART.replace(
            '    CL = sk.construction(L1, name=\'CL\')\n'
            '    sk.constrain(sk.horizontal(L1))\n', '')
        placed, line = _line(source)
        edit = delete_entities(source, placed, (line,))
        assert edit.summary == 'Deleted L1.'
        assert 'L1 = sk.line' not in edit.text
        assert 'sk.point' in edit.text
        _runs(edit.text, placed)

    def test_two_constraints_use_the_plural(self):
        source = PART.replace(
            '    sk.constrain(sk.horizontal(L1))\n',
            '    sk.constrain(sk.horizontal(L1))\n'
            '    sk.constrain(sk.length(L1) == 10.0 * mm)\n')
        placed, line = _line(source)
        edit = delete_entities(source, placed, (line,))
        assert edit.summary == 'Deleted L1 and 2 constraints on it.'
        assert 'sk.horizontal' not in edit.text
        assert 'sk.length' not in edit.text
        assert 'sk.point' in edit.text
        _runs(edit.text, placed)

    def test_a_point_takes_the_line_built_on_it(self):
        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    return sk
'''
        placed, point = _point(source, 'A')
        edit = delete_entity(source, placed, point)
        assert edit.summary == 'Deleted point A and line L1.'
        assert "name='A'" not in edit.text
        assert 'L1 = sk.line' not in edit.text
        assert "name='B'" in edit.text
        _runs(edit.text, placed)

    def test_a_point_names_the_line_and_its_constraint(self):
        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    sk.constrain(sk.horizontal(L1))
    return sk
'''
        placed, point = _point(source, 'A')
        edit = delete_entities(source, placed, (point,))
        assert edit.summary == (
            'Deleted point A and line L1, and 1 constraint on them.')
        assert 'sk.horizontal' not in edit.text
        assert 'L1 = sk.line' not in edit.text
        assert "name='B'" in edit.text
        _runs(edit.text, placed)

    def test_an_unattributable_use_refuses(self):
        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    keep = L1
    return sk
'''
        placed, line = _line(source)
        before = source
        edit = delete_entity(source, placed, line)
        assert isinstance(edit, Refusal)
        assert edit.message == (
            "L1 is used in a way this edit can't follow. "
            "Nothing was deleted.")
        assert source == before

    def test_a_neighbour_on_the_same_line_stays(self):
        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    C = sk.point(10.0 * mm, 10.0 * mm, name='C')
    L1 = sk.line(A, B, name='L1'); L2 = sk.line(B, C, name='L2')
    return sk
'''
        placed, line = _line(source, 'L1')
        edit = delete_entity(source, placed, line)
        assert 'L1 = sk.line' not in edit.text
        assert "L2 = sk.line(B, C, name='L2')" in edit.text
        import ast
        ast.parse(edit.text)
        _runs(edit.text, placed)

    def test_a_multi_select_refusal_names_the_cascade_count(self):
        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    C = sk.point(10.0 * mm, 10.0 * mm, name='C')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(B, C, name='L2')
    sk.constrain(sk.horizontal(L1))
    keep = L1
    return sk
'''
        placed, first = _line(source, 'L1')
        second = _line(source, 'L2')[1]
        before = source
        edit = delete_entities(source, placed, (first, second))
        assert isinstance(edit, Refusal)
        assert edit.message == (
            "L1 is used in a way this edit can't follow. "
            "1 would go with it. Nothing was deleted.")
        assert source == before

    def test_a_dimension_uses_its_label_not_the_key(self):
        from kenforma.ui.sketch_click import OverlayDimension

        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    sk.constrain(sk.length(L1) == 10.0 * mm)
    return sk
'''
        placed = _line(source)[0]
        lineno = next(
            index for index, text in enumerate(source.splitlines(), 1)
            if 'sk.length' in text)
        dim = OverlayDimension(
            index=3, lineno=lineno, label='10 mm', key='dim@3')
        edit = delete_entity(source, placed, dim)
        assert edit.summary == 'Deleted 10 mm.'
        assert 'dim@3' not in edit.summary
        assert 'sk.length' not in edit.text
        assert 'L1 = sk.line' in edit.text
        _runs(edit.text, placed)

    def test_the_origin_cannot_be_deleted(self):
        from kenforma.ui.context_menu import (
            KEY_SKETCH_DELETE, TIP_SKETCH_ORIGIN_DELETE, sketch_entity_entries,
        )
        from kenforma.ui.sketch_constraint import overlay_origin_point
        from kenforma.ui.sketch_entity_feedback import menu_leaves

        origin = overlay_origin_point()
        got = delete_entity(PART, place_on_standard('xy'), origin)
        assert isinstance(got, Refusal)
        assert got.message == TIP_SKETCH_ORIGIN_DELETE
        mixed = delete_entities(PART, place_on_standard('xy'), (origin,))
        assert isinstance(mixed, Refusal)
        assert mixed.message == TIP_SKETCH_ORIGIN_DELETE
        row = next(
            item for item in menu_leaves(sketch_entity_entries(
                entity=origin, selected=(origin,)))
            if getattr(item, 'key', '') == KEY_SKETCH_DELETE)
        assert row.enabled is False
        assert row.tooltip == TIP_SKETCH_ORIGIN_DELETE

    def test_delete_decides_origin_by_identity_not_name(self):
        from kenforma.ui.context_menu import (
            KEY_SKETCH_DELETE, sketch_entity_entries,
        )
        from kenforma.ui.sketch_entity_feedback import menu_leaves

        named = OverlayPoint(name='origin', uv=(0.01, 0.02), lineno=12)
        row = next(
            item for item in menu_leaves(sketch_entity_entries(
                entity=named, selected=(named,)))
            if getattr(item, 'key', '') == KEY_SKETCH_DELETE)
        assert row.enabled is True
        assert row.tooltip == ''

    def test_mixed_delete_says_it_skipped_the_origin(self):
        from kenforma.ui.sketch_constraint import overlay_origin_point

        placed, line = _line(PART)
        origin = overlay_origin_point()
        edit = delete_entities(PART, placed, (origin, line))
        assert not isinstance(edit, Refusal)
        assert edit.summary == (
            'Deleted L1 and 1 constraint on it. Skipped the origin.')
        assert 'L1 = sk.line' not in edit.text
        _runs(edit.text, placed)


class TestSketchDimensionMenu:

    def test_s2c_driving_reference_stays_disabled_without_a_slice_code(self):
        from kenforma.ui.context_menu import sketch_dimension_entries

        entries = sketch_dimension_entries()
        assert [(e.label, e.enabled) for e in entries] == [
            ('Edit value', True),
            ('Delete', True),
            ('Driving/Reference', False),
        ]
        assert 'Toggle construction' not in _labels(entries)
        assert 'Add relation' not in _labels(entries)
        by_label = {entry.label: entry for entry in entries}
        assert by_label['Driving/Reference'].tooltip == (
            "Driving and reference aren't in this build yet")
        assert 'S2c' not in by_label['Driving/Reference'].tooltip
        assert by_label['Edit value'].tooltip == ''
        crowded = sketch_dimension_entries(can_edit=False)
        assert crowded[0].enabled is False
        assert crowded[0].tooltip == 'Edit value: select one dimension'


class TestClickSelection:

    def test_a_click_inside_the_selection_keeps_it(self):
        from kenforma.ui.sketch_click import clicked_selection

        line = OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.01, 0.0))
        other = OverlayLine('L2', 'B', 'C', (0.01, 0.0), (0.02, 0.0))
        assert clicked_selection((line, other), line) == (line, other)
        assert clicked_selection((other,), line) == (line,)

    def test_left_click_replaces_ctrl_toggles_and_shift_adds(self):
        from kenforma.ui.sketch_click import left_click_selection

        line = OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.01, 0.0))
        other = OverlayLine('L2', 'B', 'C', (0.01, 0.0), (0.02, 0.0))
        assert left_click_selection((), line) == (line,)
        assert left_click_selection((line,), other) == (other,)
        assert left_click_selection((line,), other, shift=True) == (line, other)
        assert left_click_selection((line, other), line, shift=True) == (
            line, other)
        assert left_click_selection((line,), line, ctrl=True) == ()
        assert left_click_selection((line,), other, ctrl=True) == (line, other)
        assert left_click_selection((line,), None) == ()
        assert left_click_selection((line,), None, ctrl=True) == (line,)
        assert left_click_selection((line,), None, shift=True) == (line,)

    def test_mirror_needs_entities_plus_one_centerline(self):
        from kenforma.ui.sketch_click import mirror_ready

        line = OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.01, 0.0))
        other = OverlayLine('L2', 'B', 'C', (0.01, 0.0), (0.02, 0.0))
        axis = OverlayLine(
            'L3', 'E', 'F', (0.005, -0.005), (0.005, 0.015),
            construction_name='CL')
        assert mirror_ready(()) is False
        assert mirror_ready((line,)) is False
        assert mirror_ready((line, other)) is False
        assert mirror_ready((axis,)) is False
        assert mirror_ready((line, axis)) is True
        assert mirror_ready((line, other, axis)) is True
        axis2 = OverlayLine(
            'L4', 'G', 'H', (0.015, -0.005), (0.015, 0.015),
            construction_name='CL2')
        assert mirror_ready((line, axis, axis2)) is False
        from kenforma.ui.sketch_click import construction_alias

        assert construction_alias(axis, (line, axis)) is axis
        assert construction_alias(line, (line, axis)) is line
        underlying = OverlayLine(
            'L3', 'E', 'F', (0.005, -0.005), (0.005, 0.015), lineno=12)
        alias = OverlayLine(
            'CL', 'E', 'F', (0.005, -0.005), (0.005, 0.015),
            lineno=12, construction_name='CL')
        assert construction_alias(underlying, (underlying, alias)) is alias

    def test_construction_alias_matches_geometry_not_shared_lineno(self):
        from kenforma.ui.sketch_click import construction_alias

        # L1 = sk.line(A, C); L2 = sk.line(B, C)  — one lineno, one wrap.
        l1 = OverlayLine(
            'L1', 'A', 'C', (0.0, 0.0), (0.0, 0.01), lineno=8)
        l2 = OverlayLine(
            'L2', 'B', 'C', (0.01, 0.0), (0.0, 0.01), lineno=8)
        cl = OverlayLine(
            'CL', 'A', 'C', (0.0, 0.0), (0.0, 0.01),
            lineno=8, construction_name='CL')
        assert construction_alias(l2, (l1, l2, cl)) is l2
        assert construction_alias(l1, (l1, l2, cl)) is cl
        p1 = OverlayPoint('A', (0.0, 0.0), lineno=3)
        p2 = OverlayPoint('B', (0.01, 0.0), lineno=3)
        ca = OverlayPoint(
            'CA', (0.0, 0.0), lineno=3, construction_name='CA')
        assert construction_alias(p2, (p1, p2, ca)) is p2
        assert construction_alias(p1, (p1, p2, ca)) is ca


class TestEscLadder:

    def test_armed_and_idle_plus_one_esc_gives_select(self):
        from kenforma.ui.sketch_esc import sketch_escape

        progress, tool, selected, open_ = sketch_escape(
            in_progress=False, tool='rectangle', sketch_open=True,
            selected=True)
        assert progress is False
        assert tool == 'select'
        assert selected is True
        assert open_ is True

    def test_first_keeps_the_tool_and_second_selects(self):
        from kenforma.ui.sketch_esc import sketch_escape

        progress, tool, selected, open_ = sketch_escape(
            in_progress=True, tool='rectangle', sketch_open=True)
        assert progress is False
        assert tool == 'rectangle'
        assert selected is False
        assert open_ is True
        progress, tool, selected, open_ = sketch_escape(
            in_progress=False, tool='rectangle', sketch_open=True)
        assert progress is False
        assert tool == 'select'
        assert selected is False
        assert open_ is True
        progress, tool, selected, open_ = sketch_escape(
            in_progress=False, tool='select', selected=True, sketch_open=True)
        assert progress is False
        assert tool == 'select'
        assert selected is False
        assert open_ is True
        progress, tool, selected, open_ = sketch_escape(
            in_progress=False, tool='select', selected=False, sketch_open=True)
        assert progress is False
        assert tool == 'select'
        assert selected is False
        assert open_ is True


class TestRightButtonThresholds:

    def test_a_sketch_drag_past_the_dead_zone_pans(self):
        from kenforma.ui.viewport import (
            RIGHT_DEAD_ZONE_PX, RIGHT_HOLD_MS, right_move_phase,
        )

        assert RIGHT_DEAD_ZONE_PX == 4
        assert RIGHT_HOLD_MS == 250
        past = RIGHT_DEAD_ZONE_PX + 1
        assert right_move_phase(
            'pending', past, 0, sketch_active=True) == 'panning'
        assert right_move_phase(
            'pending', 0, past, sketch_active=True) == 'panning'
        assert right_move_phase(
            'pending', RIGHT_DEAD_ZONE_PX, RIGHT_DEAD_ZONE_PX,
            sketch_active=True) == 'pending'
        assert right_move_phase(
            'pending', past, 0, sketch_active=False) == 'panning'
        from kenforma.ui.viewport import sketch_right_drag_pans
        assert sketch_right_drag_pans(True) is True
        assert sketch_right_drag_pans(False) is True


class TestRingCommit:

    def test_a_disabled_slot_refuses_and_the_northwest_is_silent(self):
        from dataclasses import replace

        from kenforma.ui.icon_ink import (
            DISABLED_ICON_INK, DISABLED_FILL, SURFACE, contrast_ratio,
        )
        from kenforma.ui.radial_menu_model import (
            INNER_RADIUS_PX, REASON_HOLD_MS, polar, ring_commit,
        )

        slots = list(ring_entries(MenuState(sketch_active=True, has_part=True)))
        slots[1] = replace(
            slots[1], enabled=False, tooltip="Trim isn't in this build yet")
        segments = layout_slots(slots)
        dx, dy = polar(45.0, 90.0)
        action, item, reason = ring_commit(segments, dx, dy)
        assert action == 'refuse'
        assert item.key == 'sketch_rectangle'
        assert reason == "Trim isn't in this build yet"
        assert REASON_HOLD_MS == 1500
        neighbour = ring_commit(segments, *polar(0.0, 90.0))
        assert neighbour[0] == 'take'
        assert neighbour[1].key == 'sketch_line'
        silent = ring_commit(segments, *polar(315.0, 90.0))
        assert silent == ('silent', None, '')
        assert ring_commit(segments, 0.0, 0.0)[0] == 'cancel'
        assert ring_commit(
            segments, *polar(0.0, INNER_RADIUS_PX))[0] == 'cancel'
        taken = ring_commit(
            segments, *polar(0.0, INNER_RADIUS_PX + 1.0))
        assert taken[0] == 'take'
        assert taken[1].key == 'sketch_line'
        assert contrast_ratio(DISABLED_ICON_INK, SURFACE) >= 3.0
        assert contrast_ratio(DISABLED_ICON_INK, DISABLED_FILL) >= 3.0


class TestDeadWedgeInk:

    def test_the_dead_wedge_is_no_brighter_than_a_slot(self):
        from kenforma.ui.icon_ink import (
            DEAD_FILL, DISABLED_FILL, SURFACE, luminance,
        )

        assert luminance(DEAD_FILL) <= luminance(SURFACE)
        assert DEAD_FILL != DISABLED_FILL
