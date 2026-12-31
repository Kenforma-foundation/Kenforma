"""Tests for Wave B PR B3/3: route undo/redo, delta patcher, and config copies via fast_deepcopy."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.part import _part_undo_core, configuration, delta_state_patcher
from kenforma.units import UnitSystem, mm


def _deepcopy_call_lines(path: Path) -> list[int]:
    tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    hits: list[int] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn = node.func
            if (
                isinstance(fn, ast.Attribute)
                and fn.attr == 'deepcopy'
                and isinstance(fn.value, ast.Name)
                and fn.value.id == 'copy'
            ):
                hits.append(node.lineno)
            elif isinstance(fn, ast.Name) and fn.id == 'deepcopy':
                hits.append(node.lineno)
    return sorted(hits)


@pytest.mark.parametrize(
    'mod',
    [delta_state_patcher, configuration, _part_undo_core],
    ids=['delta_state_patcher', 'configuration', '_part_undo_core'],
)
def test_zero_stdlib_copy_deepcopy_calls_remain(mod) -> None:
    src_path = Path(mod.__file__)
    assert src_path.is_file()
    assert _deepcopy_call_lines(src_path) == []


def test_delta_state_patcher_strict_isolation_and_invert() -> None:
    initial = {'dims': {'w': 40.0, 'h': 20.0}, 'tags': ['a']}
    stack = delta_state_patcher.IrUndoRedoStack(initial)
    initial['dims']['w'] = 999.0
    initial['tags'].append('mutated')
    assert stack.current_state == {'dims': {'w': 40.0, 'h': 20.0}, 'tags': ['a']}

    snap1 = stack.current_state
    snap1['dims']['w'] = 60.0
    snap1['tags'].append('b')
    patch = stack.commit(snap1)
    assert patch.op_count >= 2
    assert stack.current_state == {'dims': {'w': 60.0, 'h': 20.0}, 'tags': ['a', 'b']}

    stack.undo()
    assert stack.current_state == {'dims': {'w': 40.0, 'h': 20.0}, 'tags': ['a']}
    stack.redo()
    assert stack.current_state == {'dims': {'w': 60.0, 'h': 20.0}, 'tags': ['a', 'b']}


def _make_part() -> Part:
    part = Part(
        name='UndoCfgPart',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        s.polyline(
            [(0.0 * mm, 0.0 * mm), (40.0 * mm, 0.0 * mm),
             (40.0 * mm, 30.0 * mm), (0.0 * mm, 30.0 * mm)],
            name='o',
        )
        return s

    part.extrude(sk, depth=10.0 * mm, name='Pad')
    return part


def test_undo_redo_and_configurations_strict_isolation() -> None:
    part = _make_part()
    assert len(part.features) == 2

    part.fillet(part.named_face('Pad.top'), radius=2.0 * mm, name='TopRound')
    assert len(part.features) == 3

    assert part.undo() is True
    assert len(part.features) == 2
    assert part.redo() is True
    assert len(part.features) == 3

    # Part configurations isolate parameter overrides across switches
    part.add_configuration('LargeFillet')
    part.configure('LargeFillet', overrides={'TopRound': {'radius': 4.0 * mm}})
    part.add_configuration('SmallFillet')
    part.configure('SmallFillet', overrides={'TopRound': {'radius': 1.0 * mm}})
    part.activate_configuration('LargeFillet')
    assert part.get_feature('TopRound').params['radius_si'] == pytest.approx(0.004)
    part.activate_configuration('SmallFillet')
    assert part.get_feature('TopRound').params['radius_si'] == pytest.approx(0.001)
    part.activate_configuration('LargeFillet')
    assert part.get_feature('TopRound').params['radius_si'] == pytest.approx(0.004)
