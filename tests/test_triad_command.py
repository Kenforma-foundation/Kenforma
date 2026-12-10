"""Move is a palette command and an assembly-component menu row."""

from __future__ import annotations

from kenforma.ui.assembly_actions import ACTION_MOVE, context_menu_entries
from kenforma.ui.context_menu import (
    EMPTY,
    FACE_IN_ASSEMBLY,
    FACE_IN_PART,
    INSTANCE,
    KEY_MOVE_TRIAD,
    MenuState,
    Target,
    entries_for,
)


def _keys(entries):
    out = []
    for item in entries:
        nested = getattr(item, 'entries', None)
        if getattr(item, 'title', None) is not None and nested is not None:
            out.extend(e.key for e in nested)
        else:
            out.append(item.key)
    return out
from kenforma.ui.drawing_buckets import drawing_palette_titles
from kenforma.ui.primary_chrome import (
    PALETTE_COMMANDS,
    PRIMARY_TOOLBAR_LIMIT,
    primary_keys,
)
from kenforma.ui.viewport_ring import RING_ORDER


class _Instance:
    def __init__(self):
        self.name = 'bracket'
        self.transparency = 1.0
        self.source_path = None


def test_palette_move_has_no_chord_and_is_not_on_the_toolbar():
    move = next(cmd for cmd in PALETTE_COMMANDS if cmd.key == 'move')
    assert move.title == 'Move'
    assert move.shortcut == ''
    assert 'drawing' not in move.contexts
    assert 'Move' not in drawing_palette_titles(PALETTE_COMMANDS)
    assert 'move' not in primary_keys()
    assert len(primary_keys()) <= PRIMARY_TOOLBAR_LIMIT


def test_menu_row_only_on_an_assembly_component():
    state = MenuState(in_assembly=True, has_part=True)
    assembly = _keys(entries_for(
        Target(FACE_IN_ASSEMBLY, 'bracket', 'Boss.top'), state))
    instance = _keys(entries_for(
        Target(INSTANCE, 'bracket'), state))
    assert KEY_MOVE_TRIAD in assembly
    assert KEY_MOVE_TRIAD in instance
    part = _keys(entries_for(
        Target(FACE_IN_PART, None, 'Boss.top'), MenuState(has_part=True)))
    empty_part = _keys(entries_for(
        Target(EMPTY), MenuState(has_part=True)))
    empty_assembly = _keys(entries_for(
        Target(EMPTY), MenuState(in_assembly=True)))
    sketch = _keys(entries_for(
        Target(FACE_IN_PART, None, 'Boss.top'),
        MenuState(has_part=True, sketch_active=True)))
    empty_sketch = _keys(entries_for(
        Target(EMPTY), MenuState(has_part=True, sketch_active=True)))
    rollback = _keys(entries_for(
        Target(FACE_IN_PART, None, 'Boss.top'),
        MenuState(has_part=True, rollback_active=True)))
    empty_rollback = _keys(entries_for(
        Target(EMPTY), MenuState(has_part=True, rollback_active=True)))
    drawing = _keys(entries_for(
        Target(EMPTY), MenuState(drawing_doc=True, has_part=True)))
    assert KEY_MOVE_TRIAD in part
    assert KEY_MOVE_TRIAD in empty_part
    assert KEY_MOVE_TRIAD not in empty_assembly
    assert KEY_MOVE_TRIAD not in sketch
    assert KEY_MOVE_TRIAD not in empty_sketch
    assert KEY_MOVE_TRIAD not in rollback
    assert KEY_MOVE_TRIAD not in empty_rollback
    assert KEY_MOVE_TRIAD not in drawing
    assert KEY_MOVE_TRIAD not in RING_ORDER
    assert len(RING_ORDER) == 6


def test_assembly_tree_offers_move():
    keys = [entry.key for entry in context_menu_entries(_Instance())]
    assert ACTION_MOVE in keys
    assert keys[0] == ACTION_MOVE
    move = next(entry for entry in context_menu_entries(_Instance())
                if entry.key == ACTION_MOVE)
    assert move.label == 'Move'
