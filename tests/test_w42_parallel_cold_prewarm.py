"""Wave 42 PR 1/2 tests: Parallel cold unique-part pre-warm for large assemblies."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.assembly._parallel_prewarm import (
    discover_assembly_part_paths,
    parallel_prewarm_enabled,
    prewarm_assembly_parts,
)
from kenforma.assembly.insert_memo import current_nested_run_cache, run_memo_scope
from kenforma.geometry.hashing import part_geometry_hash
from kenforma.runner import KenformaRunner

REPO_ROOT = Path(__file__).resolve().parent.parent

_PART_TEMPLATE = """\
# Classification: UNCONTROLLED
from kenforma.part import Part
from kenforma.units import UnitSystem, mm

part = Part(name='block_{idx}', units=UnitSystem('mm', 'degree'))

@part.sketch(part.XY_plane)
def profile(sk):
    w = {w:.1f} * mm
    h = {h:.1f} * mm
    sk.polyline([
        (0.0 * mm, 0.0 * mm),
        (w, 0.0 * mm),
        (w, h),
        (0.0 * mm, h),
    ], name='outline')
    return sk

part.extrude(profile, depth={d:.1f} * mm, name='Body')
"""


def _write_multi_part_assembly(tmp_path: Path, n_parts: int = 6) -> tuple[Path, list[Path]]:
    part_paths: list[Path] = []
    for i in range(n_parts):
        p = tmp_path / f'part_{i}.kenforma'
        p.write_text(
            _PART_TEMPLATE.format(idx=i, w=10.0 + i * 2.0, h=8.0 + i, d=5.0 + i),
            encoding='utf-8',
        )
        part_paths.append(p)

    # Also create a direct subassembly referencing part_4 and part_5
    sub = tmp_path / 'sub_pair.kenforma'
    sub.write_text(
        """\
# Classification: UNCONTROLLED
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem

assembly = Assembly(name='sub_pair', units=UnitSystem('mm', 'degree'))
assembly.insert('part_4.kenforma', name='p4_sub')
assembly.insert('part_5.kenforma', name='p5_sub')
""",
        encoding='utf-8',
    )

    asm = tmp_path / 'top_assembly.kenforma'
    lines = [
        '# Classification: UNCONTROLLED',
        'from kenforma.assembly import Assembly',
        'from kenforma.units import UnitSystem, mm',
        "assembly = Assembly(name='top_asm', units=UnitSystem('mm', 'degree'))",
    ]
    for i in range(n_parts):
        lines.append(f"inst_{i} = assembly.insert('part_{i}.kenforma', name='inst_{i}')")
        lines.append(f'inst_{i}.translate({i * 25.0} * mm, 0.0 * mm, 0.0 * mm)')
    # Repeat part_0 to verify deduplication.
    lines.append("inst_dup = assembly.insert('part_0.kenforma', name='inst_dup')")
    lines.append('inst_dup.translate(0.0 * mm, 30.0 * mm, 0.0 * mm)')
    lines.append("assembly.insert_assembly('sub_pair.kenforma', name='sub_0')")
    asm.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return asm, part_paths


def test_zero_eager_occ_qt_sympy_imports() -> None:
    code = (
        'import sys, kenforma.assembly._parallel_prewarm; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL", "sympy"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_discover_assembly_part_paths_deduplicates_and_traverses_subassemblies(
    tmp_path: Path,
) -> None:
    asm, part_paths = _write_multi_part_assembly(tmp_path, n_parts=6)
    # Parameterized insert should be skipped by static discovery.
    param_part = tmp_path / 'param_only.kenforma'
    param_part.write_text(_PART_TEMPLATE.format(idx=99, w=5.0, h=5.0, d=5.0), encoding='utf-8')
    asm.write_text(
        asm.read_text(encoding='utf-8')
        + "assembly.insert('param_only.kenforma', name='p_param', parameters={'w': 12})\n",
        encoding='utf-8',
    )

    found = discover_assembly_part_paths(asm)
    assert set(found) == {p.resolve() for p in part_paths}
    assert len(found) == 6
    assert param_part.resolve() not in found


def test_parallel_prewarm_opt_out_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _asm, part_paths = _write_multi_part_assembly(tmp_path, n_parts=4)
    monkeypatch.setenv('KENFORMA_PARALLEL_PREWARM', '0')
    assert parallel_prewarm_enabled() is False
    assert prewarm_assembly_parts(part_paths) == 0


def test_parallel_prewarm_populates_memo_and_disk_cache_without_races(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _asm, part_paths = _write_multi_part_assembly(tmp_path, n_parts=6)
    cache_dir = tmp_path / 'part_cache'
    monkeypatch.setenv('KENFORMA_PART_DISK_CACHE_DIR', str(cache_dir))
    monkeypatch.delenv('KENFORMA_PARALLEL_PREWARM', raising=False)
    monkeypatch.delenv('KENFORMA_PART_DISK_CACHE', raising=False)

    with run_memo_scope():
        nested = current_nested_run_cache()
        assert nested is not None
        warmed = prewarm_assembly_parts(part_paths, max_workers=4)
        assert warmed == 6
        assert len(nested) == 6

        # Second call inside same scope sees 0 cold parts.
        assert prewarm_assembly_parts(part_paths, max_workers=4) == 0

    # Fresh scope hits the on-disk cache -> 0 cold parts to rebuild!
    with run_memo_scope():
        assert prewarm_assembly_parts(part_paths, max_workers=4) == 0


def test_assembly_runner_parity_between_parallel_prewarm_on_and_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asm, _part_paths = _write_multi_part_assembly(tmp_path, n_parts=6)

    # Cold run with parallel pre-warm enabled.
    monkeypatch.setenv('KENFORMA_PART_DISK_CACHE_DIR', str(tmp_path / 'cache_on'))
    monkeypatch.setenv('KENFORMA_PARALLEL_PREWARM', '1')
    res_on = KenformaRunner().run(str(asm))
    assert res_on.success and res_on.assembly is not None

    # Cold run with parallel pre-warm disabled.
    monkeypatch.setenv('KENFORMA_PART_DISK_CACHE_DIR', str(tmp_path / 'cache_off'))
    monkeypatch.setenv('KENFORMA_PARALLEL_PREWARM', '0')
    res_off = KenformaRunner().run(str(asm))
    assert res_off.success and res_off.assembly is not None

    def _signature(assembly):
        return [
            (inst.name, part_geometry_hash(inst.part))
            for inst in assembly.instances
            if inst.part is not None
        ]

    sig_on = _signature(res_on.assembly)
    sig_off = _signature(res_off.assembly)
    assert len(sig_on) == 7
    assert sig_on == sig_off
