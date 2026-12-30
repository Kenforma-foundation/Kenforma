"""Plain-tier tests for Wave 32 PR 2/2: fast Part.independent_copy()."""

from __future__ import annotations

import copy
import dataclasses
import enum
import pathlib

import numpy as np
import pytest
import sympy as sp

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.part._part_rollback_copy import _fast_deepcopy
from kenforma.part.feature_names import lookup_face_source, lookup_sketch
from kenforma.units import UnitSystem, mm


class _SampleEnum(enum.Enum):
    ALPHA = 'alpha'


@dataclasses.dataclass(frozen=True)
class _FrozenBox:
    tag: str
    values: tuple[float, ...]


def _build_rich_part() -> Part:
    part = Part(
        name='w32_part',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane, name='BaseSk')
    def base_sk(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        c = sk.point(40.0 * mm, 20.0 * mm, name='C')
        d = sk.point(0.0 * mm, 20.0 * mm, name='D')
        l1, l2 = sk.line(a, b, name='L1'), sk.line(b, c, name='L2')
        l3, l4 = sk.line(c, d, name='L3'), sk.line(d, a, name='L4')
        sk.constrain(
            sk.coincident(a, sk.origin),
            sk.horizontal(l1), sk.horizontal(l3),
            sk.vertical(l2), sk.vertical(l4),
            sk.length(l1) == 40.0 * mm,
            sk.length(l2) == 20.0 * mm,
        )
        return sk

    part.extrude(base_sk, depth=10.0 * mm, name='Base')
    part.fillet(part.named_face('Base.top'), radius=2.0 * mm, name='TopFillet')
    part.set_pose(10.0 * mm, 0.0 * mm, 0.0 * mm)
    return part


def test_independent_copy_drops_caches_and_isolates_all_mutations():
    """independent_copy drops _cached_* and isolates sketch, feature, pose, suppress, rollback."""
    part = _build_rich_part()
    # Populate transient caches on original
    assert lookup_sketch(part, 'BaseSk') is not None
    assert lookup_face_source(part, 'Base') is not None
    assert part.feature_bbox_si(part.get_feature('Base')) is not None
    assert any(k.startswith('_cached_') for k in part.__dict__)

    clone = part.independent_copy()

    # Transient caches must not leak stale id(self._features) into clone
    assert not any(k.startswith('_cached_') for k in clone.__dict__)
    assert lookup_sketch(clone, 'BaseSk') is not lookup_sketch(part, 'BaseSk')
    assert lookup_face_source(clone, 'Base') is not lookup_face_source(part, 'Base')

    # Mutate clone sketch point and constraints -> original unchanged
    orig_sk = lookup_sketch(part, 'BaseSk').params['sketch']
    clone_sk = lookup_sketch(clone, 'BaseSk').params['sketch']
    clone_sk._points['B']._x = 0.099
    clone_sk._constraints.clear()
    assert orig_sk._points['B'].x == pytest.approx(0.040, abs=1e-9)
    assert len(orig_sk._constraints) > 0

    # Mutate clone feature params, pose, suppress, and rollback -> original unchanged
    clone.get_feature('Base').params['depth_si'] = 0.055
    assert part.get_feature('Base').params['depth_si'] == pytest.approx(0.010, abs=1e-9)

    clone.set_pose(99.0 * mm, 0.0 * mm, 0.0 * mm)
    assert part._pose[0, 3] == pytest.approx(0.010, abs=1e-9)
    assert clone._pose[0, 3] == pytest.approx(0.099, abs=1e-9)

    clone.suppress('TopFillet')
    assert clone.get_feature('TopFillet').suppressed is True
    assert part.get_feature('TopFillet').suppressed is False

    clone.rollback_to('Base')
    assert clone.rollback_index is not None
    assert part.rollback_index is None


def test_independent_copy_preserves_undo_and_config_ids():
    """Undo on clone works independently and _config_id values are preserved."""
    part = _build_rich_part()
    clone = part.independent_copy()

    orig_ids = [getattr(f, '_config_id', None) for f in part._features]
    clone_ids = [getattr(f, '_config_id', None) for f in clone._features]
    assert clone_ids == orig_ids

    n_orig = len(part._features)
    assert clone.undo() is True  # undoes set_pose
    assert clone.undo() is True  # undoes TopFillet
    assert len(part._features) == n_orig
    assert len(clone._features) == n_orig - 1


def test_fast_deepcopy_handles_immutables_arrays_cycles_and_frozen_dataclasses():
    """_fast_deepcopy shares scalar immutables, copies arrays, and handles cycles/frozen."""
    qty = 25.0 * mm
    sym = sp.Symbol('x')
    arr = np.array([1.0, 2.0, 3.0])
    p = pathlib.PurePosixPath('/tmp/demo.step')
    frozen = _FrozenBox(tag='ok', values=(1.0, 2.0))
    cyc: dict = {'qty': qty, 'sym': sym, 'arr': arr, 'enum': _SampleEnum.ALPHA,
                 'path': p, 'frozen': frozen, 'tup': (1.0, 2.0)}
    cyc['self'] = cyc

    copied = _fast_deepcopy(cyc, {})
    assert copied is not cyc
    assert copied['self'] is copied
    assert copied['qty'] is qty
    assert copied['sym'] is sym
    assert copied['enum'] is _SampleEnum.ALPHA
    assert copied['path'] is p
    assert copied['tup'] is cyc['tup']
    assert copied['frozen'] == frozen
    assert copied['arr'] is not arr
    copied['arr'][0] = 99.0
    assert arr[0] == pytest.approx(1.0)
    # Standard copy.deepcopy(part) also routes through Part.__deepcopy__ cleanly
    part = _build_rich_part()
    via_stdlib = copy.deepcopy(part)
    assert via_stdlib.get_feature('Base') is not part.get_feature('Base')
