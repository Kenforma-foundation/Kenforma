"""Named-face stability across assembly loads of the same part file.

A process-global counter in user code shifts feature names on a second
build. The insert warns; the run still succeeds. ``KENFORMA_INSERT_MEMO=0``
does not disable the check. The per-load insert memo still skips a
second check on a hit.

Run with:
    pytest tests/test_assembly_name_stability.py -q
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.assembly import Assembly
from kenforma.assembly import insert_memo
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, mm


def _units():
    return UnitSystem(length=mm, angle=degree)


def _write(tmp_path: Path, name: str, source: str) -> Path:
    path = tmp_path / name
    path.write_text(source, encoding='utf-8')
    return path


def _helper_module_name(tmp_path: Path) -> str:
    return 'kf_nsc_' + ''.join(
        ch if ch.isalnum() else '_' for ch in tmp_path.name
    )


def _write_counter_helper(tmp_path: Path, start: int = 2) -> str:
    """A unique module with a process-global itertools counter."""
    name = _helper_module_name(tmp_path)
    (tmp_path / f'{name}.py').write_text(
        'import itertools\n'
        f'counter = itertools.count({start})\n',
        encoding='utf-8',
    )
    return name


def _unstable_source(mod: str, *, use_parameters: bool = False) -> str:
    radius = 'parameters[\'side\']' if use_parameters else '10.0 * mm'
    return f'''
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import {mod}
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material

units = UnitSystem('mm', 'degree')
part = Part(name='block', units=units, material=Material.aluminum())

@part.sketch(part.XY_plane, name='Disk')
def disk(sk):
    sk.circle(sk.origin, radius={radius}, name='outline')
    return sk

part.extrude(disk, depth=8.0 * mm, name=f'Block{{next({mod}.counter)}}')
'''


STABLE = """
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material

units = UnitSystem('mm', 'degree')
part = Part(name='block', units=units, material=Material.aluminum())

@part.sketch(part.XY_plane, name='Disk')
def disk(sk):
    sk.circle(sk.origin, radius=10.0 * mm, name='outline')
    return sk

part.extrude(disk, depth=8.0 * mm, name='Block')
"""


LITE = """
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material

units = UnitSystem('mm', 'degree')
part = Part(name='block', units=units, material=Material.aluminum())
side = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='PadSketch')
def pad_sk(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='pad_outline',
    )
    return sk

part.extrude(pad_sk, depth=8.0 * mm, name='Pad')

@part.sketch(part.XY_plane, name='BossSketch')
def boss_sk(sk):
    half = 3.0 * mm
    sk.polyline(
        [(-half, -half), (half, -half), (half, half), (-half, half)],
        name='boss_outline',
    )
    return sk

part.extrude(boss_sk, depth=4.0 * mm, name='Boss')
part.add_configuration('Lite')
part.configure('Lite', suppress=['Boss'])
"""


def _stability_warnings(assembly: Assembly) -> list[str]:
    return [
        w for w in assembly.warnings
        if 'gave different face names than its earlier run' in w
    ]


@pytest.fixture(autouse=True)
def _isolate_name_sets():
    insert_memo._name_sets.clear()
    yield
    insert_memo._name_sets.clear()


def test_same_part_file_new_face_names_warns(tmp_path):
    """Two Assembly loads of a globally-counted name warn on the second."""
    mod = _write_counter_helper(tmp_path)
    _write(tmp_path, 'block.kenforma', _unstable_source(mod))

    first = Assembly(name='first', units=_units(), base_path=tmp_path)
    first.insert('block.kenforma', name='a')
    assert first.errors == []
    assert _stability_warnings(first) == []
    first_names = {f.identifier for f in first.instances[0].part.named_faces()}
    assert 'Block2.lateral' in first_names

    second = Assembly(name='second', units=_units(), base_path=tmp_path)
    second.insert('block.kenforma', name='b')
    assert second.errors == []
    warned = _stability_warnings(second)
    assert len(warned) == 1
    text = warned[0]
    assert (
        "Part file 'block.kenforma' gave different face names than its "
        'earlier run in this session'
    ) in text
    assert 'Block3.lateral' in text
    assert 'Block2.lateral' in text
    assert 'new:' in text
    assert 'gone:' in text
    assert 'was )' not in text
    assert (
        'Names built from a global counter change with build order; '
        'give each feature a stable name.'
    ) in text
    second_names = {
        f.identifier for f in second.instances[0].part.named_faces()
    }
    assert 'Block3.lateral' in second_names
    assert second.instances[0].part is not None


def test_stable_file_loaded_twice_does_not_warn(tmp_path):
    _write(tmp_path, 'block.kenforma', STABLE)
    first = Assembly(name='first', units=_units(), base_path=tmp_path)
    first.insert('block.kenforma', name='a')
    second = Assembly(name='second', units=_units(), base_path=tmp_path)
    second.insert('block.kenforma', name='b')
    assert first.errors == []
    assert second.errors == []
    assert _stability_warnings(first) == []
    assert _stability_warnings(second) == []


def test_different_parameters_are_separate_keys(tmp_path):
    """A counter that advances still does not warn across parameter keys."""
    mod = _write_counter_helper(tmp_path)
    _write(
        tmp_path, 'block.kenforma',
        _unstable_source(mod, use_parameters=True),
    )
    first = Assembly(name='first', units=_units(), base_path=tmp_path)
    first.insert(
        'block.kenforma', name='small', parameters={'side': 8 * mm},
    )
    second = Assembly(name='second', units=_units(), base_path=tmp_path)
    second.insert(
        'block.kenforma', name='large', parameters={'side': 14 * mm},
    )
    assert first.errors == []
    assert second.errors == []
    assert _stability_warnings(first) == []
    assert _stability_warnings(second) == []
    first_names = {f.identifier for f in first.instances[0].part.named_faces()}
    second_names = {
        f.identifier for f in second.instances[0].part.named_faces()
    }
    assert 'Block2.lateral' in first_names
    assert 'Block3.lateral' in second_names


def test_memo_hit_within_one_load_does_not_check_again(tmp_path, monkeypatch):
    """One load, two inserts of the same file: check_name_stability once."""
    _write(tmp_path, 'block.kenforma', STABLE)
    calls = []
    real = insert_memo.check_name_stability

    def wrapped(key, part):
        calls.append(key)
        return real(key, part)

    monkeypatch.setattr(insert_memo, 'check_name_stability', wrapped)
    asm = Assembly(name='memo', units=_units(), base_path=tmp_path)
    asm.insert('block.kenforma', name='a')
    asm.insert('block.kenforma', name='b')
    assert asm.errors == []
    assert len(calls) == 1
    assert _stability_warnings(asm) == []
    assert len(asm.instances) == 2
    assert asm.instances[0].part is not asm.instances[1].part


class _Face:
    def __init__(self, identifier):
        self.identifier = identifier


class _NamedPart:
    def __init__(self, names):
        self._names = names

    def named_faces(self):
        return [_Face(name) for name in self._names]


def test_runner_build_then_first_insert_warns(tmp_path, monkeypatch):
    """A runner build records the set, so the first insert warns (#4490 K4)."""
    mod = _write_counter_helper(tmp_path)
    _write(tmp_path, 'block.kenforma', _unstable_source(mod))
    monkeypatch.chdir(tmp_path)

    built = KenformaRunner().run('block.kenforma')
    assert built.success
    assert built.part is not None
    first_names = {f.identifier for f in built.part.named_faces()}
    assert 'Block2.lateral' in first_names
    assert not any(
        'gave different face names than its earlier run' in w
        for w in built.warnings
    )

    asm = Assembly(name='first', units=_units(), base_path=tmp_path)
    inst = asm.insert('block.kenforma', name='a')
    assert asm.errors == []
    assert inst.part is not None
    warned = _stability_warnings(asm)
    assert len(warned) == 1
    assert 'Block3.lateral' in warned[0]
    assert 'Block2.lateral' in warned[0]


def test_runner_build_alone_never_warns(tmp_path):
    """The runner records the set; it never adds a drift warning."""
    mod = _write_counter_helper(tmp_path)
    path = _write(tmp_path, 'block.kenforma', _unstable_source(mod))
    runner = KenformaRunner()
    first = runner.run(str(path))
    second = runner.run(str(path))
    assert first.success
    assert second.success
    assert first.part is not None
    assert second.part is not None
    first_names = {f.identifier for f in first.part.named_faces()}
    second_names = {f.identifier for f in second.part.named_faces()}
    assert first_names != second_names
    drift = 'gave different face names than its earlier run'
    assert not any(drift in w for w in first.warnings)
    assert not any(drift in w for w in second.warnings)


def test_insert_memo_off_still_warns(tmp_path, monkeypatch):
    """KENFORMA_INSERT_MEMO=0 still warns on drifted names (K2)."""
    monkeypatch.setenv(insert_memo.INSERT_MEMO_ENV, '0')
    mod = _write_counter_helper(tmp_path)
    _write(tmp_path, 'block.kenforma', _unstable_source(mod))

    first = Assembly(name='first', units=_units(), base_path=tmp_path)
    first.insert('block.kenforma', name='a')
    assert first.errors == []
    assert _stability_warnings(first) == []

    second = Assembly(name='second', units=_units(), base_path=tmp_path)
    second.insert('block.kenforma', name='b')
    assert second.errors == []
    warned = _stability_warnings(second)
    assert len(warned) == 1


def test_stored_set_is_not_replaced(tmp_path):
    """A later set does not replace the recorded one (K3)."""
    key = (str(tmp_path / 'block.kenforma'), 'digest', None)
    set_a = _NamedPart(['Block2.top', 'Block2.bottom'])
    set_b = _NamedPart(['Block3.top', 'Block3.bottom'])
    assert insert_memo.check_name_stability(key, set_a) is None
    first_b = insert_memo.check_name_stability(key, set_b)
    assert first_b is not None
    assert insert_memo.check_name_stability(key, set_a) is None
    second_b = insert_memo.check_name_stability(key, set_b)
    assert second_b is not None


def test_added_only_drift_wording():
    """Added-only drift names the empty side as none, not 'was )' (K1)."""
    key = ('block.kenforma', 'digest', None)
    first = _NamedPart(['Pad.top'])
    second = _NamedPart(['Pad.top', 'Pad.bottom'])
    assert insert_memo.check_name_stability(key, first) is None
    text = insert_memo.check_name_stability(key, second)
    assert text is not None
    assert 'gone: none' in text
    assert 'new: Pad.bottom' in text
    assert 'was )' not in text
    assert '(e.g.' not in text


def test_removed_only_drift_wording():
    """Removed-only drift names the empty side as none (NIT-2)."""
    key = ('block.kenforma', 'digest', None)
    first = _NamedPart(['Pad.top', 'Pad.bottom'])
    second = _NamedPart(['Pad.top'])
    assert insert_memo.check_name_stability(key, first) is None
    text = insert_memo.check_name_stability(key, second)
    assert text is not None
    assert '(new: none; gone: Pad.bottom)' in text
    assert 'was )' not in text
    assert '(e.g.' not in text


def test_runner_lite_then_default_insert_does_not_warn(tmp_path):
    """A configured runner build must not seed the default insert (MED-1)."""
    path = _write(tmp_path, 'block.kenforma', LITE)
    built = KenformaRunner().run(str(path), configuration='Lite')
    assert built.success
    assert built.part is not None
    lite_names = {f.identifier for f in built.part.named_faces()}
    assert not any(name.startswith('Boss.') for name in lite_names)

    asm = Assembly(name='first', units=_units(), base_path=tmp_path)
    inst = asm.insert('block.kenforma', name='a')
    assert asm.errors == []
    assert inst.part is not None
    assert _stability_warnings(asm) == []
    default_names = {f.identifier for f in inst.part.named_faces()}
    assert any(name.startswith('Boss.') for name in default_names)
    assert default_names != lite_names
