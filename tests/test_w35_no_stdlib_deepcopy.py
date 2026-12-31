"""Plain-tier tests for Wave 35 PR 2/2: zero stdlib copy.deepcopy fallbacks."""

from __future__ import annotations

import copy
from typing import NamedTuple

import pytest

from kenforma.assembly.configuration import AssemblyConfiguration, resolved_mate_param
from kenforma.part import _part_rollback_copy as rollback_copy
from kenforma.part._part_rollback_copy import _fast_deepcopy
from kenforma.runner import KenformaRunner


class _SlottedBox:
    __slots__ = ('label', 'coords')

    def __init__(self, label: str, coords: list[float]):
        self.label = label
        self.coords = coords


class _FrameNT(NamedTuple):
    origin: tuple[float, float, float]
    tags: list[str]


class _TaggedDict(dict):
    def __init__(self, owner: str, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner


class _MethodHolder:
    def __init__(self, value: int):
        self.value = value
        self.cb = self.get_value

    def get_value(self) -> int:
        return self.value


@pytest.mark.parametrize('example_path', [
    'examples/bracket.kenforma',
    'examples/first_hour.kenforma',
    'examples/filleted_block.kenforma',
])
def test_independent_copy_makes_zero_stdlib_deepcopy_calls(example_path, monkeypatch):
    """Part.independent_copy() makes 0 stdlib copy.deepcopy calls and stays isolated."""
    res = KenformaRunner().run(example_path)
    assert res.success and res.part is not None
    part = res.part

    fallback_calls: list[str] = []
    orig_deepcopy = copy.deepcopy

    def _spy(obj, memo=None, _nil=[]):
        fallback_calls.append(f'{type(obj).__module__}.{type(obj).__qualname__}')
        return orig_deepcopy(obj, memo, _nil)

    monkeypatch.setattr(rollback_copy.copy, 'deepcopy', _spy)
    clone = part.independent_copy()

    assert fallback_calls == []
    assert clone is not part
    assert len(clone.features) == len(part.features)

    # Verify strict isolation on first non-sketch feature
    first_solid = next(f for f in clone.features if f.kind != 'sketch')
    orig_solid = part.get_feature(first_solid.name)
    clone.suppress(first_solid.name)
    assert clone.get_feature(first_solid.name).suppressed is True
    assert orig_solid.suppressed is False


def test_fast_deepcopy_handles_slots_namedtuple_dict_subclass_and_methods(monkeypatch):
    """_fast_deepcopy handles __slots__, NamedTuple, dict subclasses, and bound methods."""
    def _forbid(*_args, **_kwargs):
        raise AssertionError('stdlib copy.deepcopy must not be called')

    monkeypatch.setattr(rollback_copy.copy, 'deepcopy', _forbid)

    slot_obj = _SlottedBox('s1', [1.0, 2.0])
    nt_atom = _FrameNT((0.0, 0.0, 0.0), ['a'])
    td = _TaggedDict('orig', {'k': [10, 20]})
    mh = _MethodHolder(7)

    bundle = {'slot': slot_obj, 'nt': nt_atom, 'td': td, 'mh': mh}
    copied = _fast_deepcopy(bundle, {})

    copied['slot'].coords.append(3.0)
    assert slot_obj.coords == [1.0, 2.0]

    copied['nt'].tags.append('b')
    assert nt_atom.tags == ['a']

    copied['td']['k'].append(30)
    copied['td'].owner = 'mutated'
    assert td['k'] == [10, 20]
    assert td.owner == 'orig'

    copied['mh'].value = 42
    assert copied['mh'].cb() == 42
    assert mh.cb() == 7


def test_assembly_configuration_copy_uses_fast_deepcopy(monkeypatch):
    """AssemblyConfiguration.copy() & resolved_mate_param() isolate nested values fast."""
    def _forbid(*_args, **_kwargs):
        raise AssertionError('stdlib copy.deepcopy must not be called')

    monkeypatch.setattr(rollback_copy.copy, 'deepcopy', _forbid)

    cfg = AssemblyConfiguration(
        name='Alt',
        mate_overrides={'$1': {'offset_si': 0.02, 'extra': [1, 2]}},
    )
    cloned = cfg.copy()
    cloned.mate_overrides['$1']['extra'].append(3)
    assert cfg.mate_overrides['$1']['extra'] == [1, 2]

    val = resolved_mate_param({}, cfg, '$1', 'extra')
    val.append(99)
    assert cfg.mate_overrides['$1']['extra'] == [1, 2]
