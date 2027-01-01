"""Wave 40 PR 1/3 tests: Copy-on-Write Part shells in Assembly.insert()."""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.assembly import Assembly
from kenforma.assembly.insert_memo import run_memo_scope
from kenforma.geometry.hashing import part_geometry_hash
from kenforma.part import Part
from kenforma.units import UnitSystem, degree, mm

_STACK_PART = """\
# Classification: UNCONTROLLED
from kenforma.part import Part
from kenforma.units import UnitSystem, mm

part = Part(name='stack', units=UnitSystem('mm', 'degree'))

@part.sketch(part.XY_plane)
def base_sk(sk):
    sk.polyline([
        (0.0 * mm, 0.0 * mm),
        (20.0 * mm, 0.0 * mm),
        (20.0 * mm, 20.0 * mm),
        (0.0 * mm, 20.0 * mm),
    ], name='base_outline')
    return sk

part.extrude(base_sk, depth=5.0 * mm, name='Base')

@part.sketch(part.plane_from_face('Base.top'))
def boss_sk(sk):
    sk.polyline([
        (4.0 * mm, 4.0 * mm),
        (16.0 * mm, 4.0 * mm),
        (16.0 * mm, 16.0 * mm),
        (4.0 * mm, 16.0 * mm),
    ], name='boss_outline')
    return sk

part.extrude(boss_sk, depth=8.0 * mm, name='Boss')
"""


def _make_asm(tmp_path: Path) -> Assembly:
    return Assembly(
        name='cow_test',
        units=UnitSystem('mm', 'degree'),
        base_path=tmp_path,
    )


def test_repeated_inserts_use_cow_with_zero_eager_independent_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / 'stack.kenforma').write_text(_STACK_PART, encoding='utf-8')
    monkeypatch.delenv('KENFORMA_COW_PART', raising=False)

    calls = {'n': 0}
    orig = Part.independent_copy

    def counted(self):
        calls['n'] += 1
        return orig(self)

    monkeypatch.setattr(Part, 'independent_copy', counted)

    with run_memo_scope():
        asm = _make_asm(tmp_path)
        instances = [asm.insert('stack.kenforma', name=f's{i}') for i in range(10)]

    assert calls['n'] == 0
    assert len({id(inst.part) for inst in instances}) == 10
    base_hash = part_geometry_hash(instances[0].part)
    for inst in instances:
        assert getattr(inst.part, '_kenforma_share_brep', False) is True
        assert part_geometry_hash(inst.part) == base_hash


def test_cow_part_isolates_suppress_rollback_pose_delete_and_configs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / 'stack.kenforma').write_text(_STACK_PART, encoding='utf-8')
    monkeypatch.delenv('KENFORMA_COW_PART', raising=False)

    with run_memo_scope():
        asm = _make_asm(tmp_path)
        a = asm.insert('stack.kenforma', name='a')
        b = asm.insert('stack.kenforma', name='b')
        c = asm.insert('stack.kenforma', name='c')
        d = asm.insert('stack.kenforma', name='d')
        e = asm.insert('stack.kenforma', name='e')

        base_hash = part_geometry_hash(b.part)

        # 1. Suppress by FeatureNode handle fetched BEFORE CoW materialization.
        boss_node = a.part.get_feature('Boss')
        a.part.suppress(boss_node)
        assert a.part.get_feature('Boss').suppressed is True
        assert b.part.get_feature('Boss').suppressed is False
        assert part_geometry_hash(a.part) != base_hash
        assert part_geometry_hash(b.part) == base_hash

        # 2. Rollback on c does not leak to b or a later insert.
        c.part.rollback_to('Base')
        assert c.part.rollback_index is not None
        assert b.part.rollback_index is None
        assert [f.name for f in c.part.active_features] == ['base_sk', 'Base']
        assert 'Boss' in [f.name for f in b.part.active_features]

        # 3. set_pose on d does not leak to b.
        d.part.set_pose(10.0 * mm, 0.0 * mm, 0.0 * mm, rz=45.0 * degree)
        assert not (d.part.pose == b.part.pose).all()

        # 4. Configuration mutation on e does not leak to b.
        e.part.add_configuration('VariantA')
        assert 'VariantA' in e.part.configurations
        assert 'VariantA' not in b.part.configurations

        # 5. Subsequent insert still gets pristine unmutated geometry.
        f = asm.insert('stack.kenforma', name='f')
        assert f.part.get_feature('Boss').suppressed is False
        assert f.part.rollback_index is None
        assert 'VariantA' not in f.part.configurations
        assert part_geometry_hash(f.part) == base_hash

        # 6. delete_feature on e leaves b untouched.
        e.part.delete_feature('Boss')
        assert e.part.get_feature('Boss') is None
        assert b.part.get_feature('Boss') is not None


def test_kenforma_cow_part_zero_opt_out_uses_independent_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / 'stack.kenforma').write_text(_STACK_PART, encoding='utf-8')
    monkeypatch.setenv('KENFORMA_COW_PART', '0')

    calls = {'n': 0}
    orig = Part.independent_copy

    def counted(self):
        calls['n'] += 1
        return orig(self)

    monkeypatch.setattr(Part, 'independent_copy', counted)

    with run_memo_scope():
        asm = _make_asm(tmp_path)
        asm.insert('stack.kenforma', name='s0')
        asm.insert('stack.kenforma', name='s1')

    # prototype + s0 + s1 = 3 eager independent_copy calls
    assert calls['n'] >= 3
