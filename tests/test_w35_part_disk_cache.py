"""Tests for Wave 35 PR 1/2: on-disk content-addressed Part snapshot cache."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import pytest

from kenforma.assembly import Assembly
from kenforma.assembly._part_disk_cache import (
    compute_part_disk_cache_key,
    load_part_snapshot,
    save_part_snapshot,
    sha256_file,
    source_has_local_imports,
)
from kenforma.assembly.insert_memo import run_memo_scope
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem

REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class _FakeStepFeat:
    kind: str
    params: dict


@dataclass
class _FakeStepPart:
    features: tuple[_FakeStepFeat, ...]


def _assert_bbox_close(a, b) -> None:
    assert a[0] == pytest.approx(b[0])
    assert a[1] == pytest.approx(b[1])


def _write_counted_part(path: Path, counter: Path, depth_mm: float = 12.0) -> None:
    path.write_text(
        "# Classification: UNCONTROLLED\n"
        "from pathlib import Path\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        f"cp = Path({str(counter)!r})\n"
        "cp.write_text(str((int(cp.read_text(encoding='utf-8')) if cp.is_file() else 0) + 1), encoding='utf-8')\n"
        "part = Part(name='DiskCachedPart', units=UnitSystem('mm', 'degree'), "
        "material=Material.aluminum(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane)\n"
        "def sk(s):\n"
        "    s.polyline([(0*mm, 0*mm), (40*mm, 0*mm), (40*mm, 30*mm), (0*mm, 30*mm)], name='o')\n"
        "    return s\n"
        f"part.extrude(sk, depth={depth_mm!r}*mm, name='Pad')\n",
        encoding='utf-8',
    )


def _count(counter: Path) -> int:
    return int(counter.read_text(encoding='utf-8')) if counter.is_file() else 0


@pytest.mark.parametrize(
    'rel_example',
    ('examples/bracket.kenforma', 'examples/first_hour.kenforma', 'examples/filleted_block.kenforma'),
)
def test_disk_snapshot_roundtrip_parity_on_shipped_examples(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rel_example: str
) -> None:
    monkeypatch.setenv('KENFORMA_PART_CACHE_DIR', str(tmp_path / 'cache'))
    ex_path = REPO_ROOT / rel_example
    res = KenformaRunner().run(str(ex_path))
    assert res.success and res.part is not None

    key = compute_part_disk_cache_key(
        ex_path,
        source_sha256=sha256_file(ex_path),
        parameters=None,
        params=None,
        configuration=None,
        runner_fp=('test',),
    )
    assert save_part_snapshot(key, res.part, ex_path) is True
    snap = load_part_snapshot(key)
    assert snap is not None
    restored = snap['part']
    assert [f.name for f in restored.features] == [f.name for f in res.part.features]
    assert [f.identifier for f in restored.named_faces()] == [f.identifier for f in res.part.named_faces()]
    _assert_bbox_close(restored.bbox_si(), res.part.bbox_si())


def test_warm_assembly_insert_and_nested_runner_skip_child_execution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv('KENFORMA_PART_CACHE_DIR', str(tmp_path / 'cache'))
    part_file = tmp_path / 'child.kenforma'
    counter = tmp_path / 'runs.txt'
    _write_counted_part(part_file, counter, depth_mm=12.0)

    # Cold assembly load executes child once and writes disk snapshot.
    with run_memo_scope():
        asm1 = Assembly('ColdAsm', units=UnitSystem('mm', 'degree'))
        asm1.insert(str(part_file), name='p1')
    assert _count(counter) == 1

    # Fresh Assembly in a new run_memo_scope() (empty in-memory _part_memo) hits disk cache -> 0 child executions!
    with run_memo_scope():
        asm2 = Assembly('WarmAsm', units=UnitSystem('mm', 'degree'))
        asm2.insert(str(part_file), name='p1')
    assert _count(counter) == 1
    _assert_bbox_close(asm2.get_instance('p1').part.bbox_si(), asm1.get_instance('p1').part.bbox_si())

    # Fresh nested KenformaRunner().run() inside a new run_memo_scope() also hits disk cache -> 0 executions!
    with run_memo_scope():
        r_warm = KenformaRunner().run(str(part_file))
    assert r_warm.success and r_warm.part is not None
    assert _count(counter) == 1

    # Editing .kenforma bytes invalidates the disk cache -> re-executes child!
    _write_counted_part(part_file, counter, depth_mm=24.0)
    with run_memo_scope():
        asm3 = Assembly('EditedAsm', units=UnitSystem('mm', 'degree'))
        asm3.insert(str(part_file), name='p1')
    assert _count(counter) == 2
    assert asm3.get_instance('p1').part.bbox_si()[1][2] == pytest.approx(0.024)


def test_step_dependency_invalidation_env_opt_out_and_local_import_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv('KENFORMA_PART_CACHE_DIR', str(tmp_path / 'cache'))
    step_file = tmp_path / 'vendor.step'
    step_file.write_text('ISO-10303-21;v1;', encoding='utf-8')
    part_file = tmp_path / 'step_holder.kenforma'
    part_file.write_text('# Classification: UNCONTROLLED\n', encoding='utf-8')

    fake_part = _FakeStepPart(features=(_FakeStepFeat('import_step', {'path': str(step_file)}),))

    key = compute_part_disk_cache_key(
        part_file,
        source_sha256=sha256_file(part_file),
        parameters=None,
        params=None,
        configuration=None,
        runner_fp=('test',),
    )
    assert save_part_snapshot(key, fake_part, part_file) is True
    assert load_part_snapshot(key) is not None

    # Mutating vendor.step bytes invalidates the cached snapshot!
    step_file.write_text('ISO-10303-21;v2_changed;', encoding='utf-8')
    assert load_part_snapshot(key) is None

    # Env opt-out disables disk cache cleanly.
    step_file.write_text('ISO-10303-21;v1;', encoding='utf-8')
    assert load_part_snapshot(key) is not None
    monkeypatch.setenv('KENFORMA_DISABLE_PART_DISK_CACHE', '1')
    assert load_part_snapshot(key) is None

    # Local relative / sibling imports are skipped safely.
    (tmp_path / 'helper_mod.py').write_text('X = 1\n', encoding='utf-8')
    assert source_has_local_imports('from . import helper_mod\n', part_file) is True
    assert source_has_local_imports('import helper_mod\n', part_file) is True
    assert source_has_local_imports('from kenforma.part import Part\n', part_file) is False
