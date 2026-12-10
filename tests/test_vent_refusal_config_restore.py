"""
tests/test_vent_refusal_config_restore.py
=========================================
#4203 Kernel review K1 (MEDIUM): a refused ``Part.vent`` whose lazy
sketch ran took a configuration id and a factory record and kept them.
Inside ``undo_group`` the group then saw a change and committed an
entry that changed nothing; outside one, a stale factory record for
the dropped sketch stayed. The refusal now puts both back.
"""

from __future__ import annotations

import pytest

from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


def _plate():
    part = Part(
        name='plate',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='pad')
    def pad(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (40 * mm, 0 * mm),
            (40 * mm, 40 * mm), (0 * mm, 40 * mm),
        ], name='pad_outline')
        return sk

    part.extrude(pad, depth=8 * mm, name='Pad')
    return part


def _outline(part, name, x0, y0, size=20.0):
    plane = part.offset_plane(part.XY_plane, offset=8 * mm)

    @part.sketch(plane, name=name)
    def outline(sk):
        sk.polyline([
            (x0 * mm, y0 * mm), ((x0 + size) * mm, y0 * mm),
            ((x0 + size) * mm, (y0 + size) * mm), (x0 * mm, (y0 + size) * mm),
        ], name=f'{name}_outline')
        return sk
    return outline


def _off_face(part):
    return _outline(part, 'late', 50.0, 50.0)


def test_refusal_inside_an_undo_group_commits_no_entry():
    part = _plate()
    undo_before = part.undo_history
    redo_before = part.redo_history
    hash_before = part.geometry_hash
    with part.undo_group('vent try'):
        with pytest.raises(ValueError):
            part.vent(_off_face(part), 2 * mm, 1, 1, 8 * mm, name='Nope')
    assert part.undo_history == undo_before
    assert part.redo_history == redo_before
    assert part.geometry_hash == hash_before
    assert [f.name for f in part.features] == ['pad', 'Pad']


def test_refusal_puts_back_the_configuration_factory_and_next_id():
    part = _plate()
    before = part._snapshot_configurations()
    with pytest.raises(ValueError):
        part.vent(_off_face(part), 2 * mm, 1, 1, 8 * mm, name='Nope')
    assert part._snapshot_configurations() == before


def test_next_feature_after_a_refusal_takes_the_unused_id():
    part = _plate()
    next_id = part._next_config_id
    with pytest.raises(ValueError):
        part.vent(_off_face(part), 2 * mm, 1, 1, 8 * mm, name='Nope')
    assert part._next_config_id == next_id
    outline = _outline(part, 'grille', 10.0, 10.0)
    node = part.vent(outline, 2 * mm, 0, 0, 8 * mm, name='Grill')
    sketch = next(f for f in part.features if f.name == 'grille')
    assert sketch._config_id == next_id
    assert node._config_id == next_id + 1


def test_accepted_vent_keeps_its_factory_records():
    part = _plate()
    keys_before = set(part._snapshot_configurations()['config_factory'])
    outline = _outline(part, 'grille', 10.0, 10.0)
    part.vent(outline, 2 * mm, 0, 0, 8 * mm, name='Grill')
    keys_after = set(part._snapshot_configurations()['config_factory'])
    assert len(keys_after - keys_before) == 2
