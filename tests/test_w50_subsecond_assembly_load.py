"""Plain-tier tests for Wave 50 PR 1/3: Stat-cached STEP hashing, memoized part keys, and HMAC assembly cache."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from kenforma.assembly import Assembly
from kenforma.assembly._assembly_disk_cache import (
    ASSEMBLY_CACHE_DIR_ENV,
    ASSEMBLY_CACHE_DISABLE_ENV,
    assembly_disk_cache_enabled,
    clear_assembly_cache_key_memo,
    load_assembly_snapshot,
)
from kenforma.color import ColorRegistry
from kenforma.geometry.step_import import clear_step_hash_cache, hash_step_file
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.ui.gl._occ_mesh_fallback import _content_key_for_part, clear_viewport_occ_cache
from kenforma.units import UnitSystem, mm

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_assembly_disk_cache_zero_eager_occ_qt_gl_sympy_imports():
    """_assembly_disk_cache.py imports cleanly without OCC, PyQt6, OpenGL, or SymPy."""
    mod_path = REPO_ROOT / 'kenforma' / 'assembly' / '_assembly_disk_cache.py'
    saved = {k: sys.modules.get(k) for k in ('OCC', 'PyQt6', 'OpenGL', 'sympy')}
    try:
        for k in saved:
            sys.modules[k] = None  # type: ignore[assignment]
        spec = importlib.util.spec_from_file_location('_w50_asm_cache_probe', mod_path)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        sys.modules['_w50_asm_cache_probe'] = mod
        spec.loader.exec_module(mod)
        assert mod.ASSEMBLY_CACHE_DISABLE_ENV == 'KENFORMA_DISABLE_ASSEMBLY_CACHE'
    finally:
        sys.modules.pop('_w50_asm_cache_probe', None)
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


def test_hash_step_file_stat_cache_and_invalidation(tmp_path, monkeypatch):
    """hash_step_file() uses (path, mtime_ns, size) cache and invalidates on edit."""
    import kenforma.geometry.step_import as si

    monkeypatch.setenv('KENFORMA_STEP_META_CACHE_DIR', str(tmp_path / 'step_meta'))
    clear_step_hash_cache()

    step_f = tmp_path / 'sample.step'
    body = '/* padding */\n' * 5000
    step_f.write_text(f'ISO-10303-21;\nDATA;\n{body}ENDSEC;\nEND-ISO-10303-21;\n', encoding='utf-8')

    h1 = hash_step_file(step_f)
    assert h1.startswith('sha256:') and len(h1) == 71

    # In-memory cache hit must not invoke hash_step_bytes
    calls = {'n': 0}
    orig = si.hash_step_bytes

    def _counting_hash(data: bytes) -> str:
        calls['n'] += 1
        return orig(data)

    monkeypatch.setattr(si, 'hash_step_bytes', _counting_hash)
    assert hash_step_file(step_f) == h1
    assert calls['n'] == 0

    # Disk stat-cache hit after clearing in-memory dict still avoids re-hashing
    clear_step_hash_cache()
    assert hash_step_file(step_f) == h1
    assert calls['n'] == 0

    # Editing file content/size immediately invalidates and recomputes
    step_f.write_text(f'ISO-10303-21;\nDATA;\n/* modified */\n{body}ENDSEC;\nEND-ISO-10303-21;\n', encoding='utf-8')
    h2 = hash_step_file(step_f)
    assert h2 != h1
    assert calls['n'] == 1


def test_content_key_for_part_memoizes_cow_clones(monkeypatch):
    """_content_key_for_part computes part_content_key once across CoW clones sharing _features."""
    import kenforma.assembly._part_eval_cache as pec

    clear_viewport_occ_cache()
    part = Part(
        name='memo_box',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane, name='Sk')
    def sk_fn(sk):
        sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm), (20 * mm, 10 * mm), (0 * mm, 10 * mm)], name='p')
        return sk

    part.extrude(sk_fn, depth=5.0 * mm, name='Pad')
    clones = [part.cow_copy() for _ in range(5)]

    calls = {'n': 0}
    orig = pec.part_content_key

    def _counting_key(p):
        calls['n'] += 1
        return orig(p)

    monkeypatch.setattr(pec, 'part_content_key', _counting_key)
    keys = [_content_key_for_part(c) for c in clones]
    assert len(set(keys)) == 1
    assert calls['n'] == 1


def test_subassembly_hmac_snapshot_cache_hit_invalidation_tamper_and_opt_out(tmp_path, monkeypatch):
    """Subassembly cache hits on unchanged tree, invalidates on child edit, rejects tamper, and honors opt-out."""
    monkeypatch.setenv(ASSEMBLY_CACHE_DIR_ENV, str(tmp_path / 'asm_cache'))
    monkeypatch.delenv(ASSEMBLY_CACHE_DISABLE_ENV, raising=False)
    clear_assembly_cache_key_memo()

    counter = tmp_path / 'sub_runs.txt'
    counter.write_text('0', encoding='utf-8')

    part_f = tmp_path / 'block.kenforma'
    part_f.write_text(
        '# Classification: UNCONTROLLED\n'
        'from kenforma.color import ColorRegistry\n'
        'from kenforma.part import Material, Part\n'
        'from kenforma.units import UnitSystem, mm\n'
        'part = Part(name="blk", units=UnitSystem("mm", "degree"), '
        'material=Material.aluminum(), registry=ColorRegistry())\n'
        '@part.sketch(part.XY_plane, name="Sk")\n'
        'def sk_fn(sk):\n'
        '    sk.polyline([(0*mm,0*mm),(20*mm,0*mm),(20*mm,10*mm),(0*mm,10*mm)], name="p")\n'
        '    return sk\n'
        'part.extrude(sk_fn, depth=5.0*mm, name="Pad")\n',
        encoding='utf-8',
    )
    sub_f = tmp_path / 'sub.kenforma'
    sub_f.write_text(
        '# Classification: UNCONTROLLED\n'
        'from pathlib import Path\n'
        'from kenforma.assembly import Assembly\n'
        'from kenforma.units import UnitSystem, mm\n'
        f'c = Path({str(counter)!r})\n'
        'c.write_text(str(int(c.read_text(encoding="utf-8")) + 1), encoding="utf-8")\n'
        'assembly = Assembly(name="Sub", units=UnitSystem("mm", "degree"))\n'
        f'assembly.insert({str(part_f)!r}, name="b0").set_pose(tx=0*mm, ty=0*mm, tz=0*mm)\n'
        f'assembly.insert({str(part_f)!r}, name="b1").set_pose(tx=40*mm, ty=0*mm, tz=0*mm)\n',
        encoding='utf-8',
    )
    master_f = tmp_path / 'master.kenforma'
    master_f.write_text(
        '# Classification: UNCONTROLLED\n'
        'from kenforma.assembly import Assembly\n'
        'from kenforma.units import UnitSystem, mm\n'
        'assembly = Assembly(name="Master", units=UnitSystem("mm", "degree"))\n'
        f'assembly.insert_assembly({str(sub_f)!r}, name="s0").set_pose(tx=0*mm, ty=0*mm, tz=0*mm)\n',
        encoding='utf-8',
    )

    # 1. Cold run executes subassembly once and writes .kfasm
    r1 = KenformaRunner().run(str(master_f))
    assert r1.success and r1.assembly is not None
    assert int(counter.read_text(encoding='utf-8')) == 1
    kfasm_files = list((tmp_path / 'asm_cache').glob('*.kfasm'))
    assert len(kfasm_files) == 1

    # 2. Second run hits subassembly cache without re-executing sub.kenforma
    r2 = KenformaRunner().run(str(master_f))
    assert r2.success and r2.assembly is not None
    assert int(counter.read_text(encoding='utf-8')) == 1
    assert len(r2.assembly.subassemblies[0].assembly.instances) == 2

    # 3. Tampering with .kfasm fails HMAC verification
    raw = bytearray(kfasm_files[0].read_bytes())
    raw[-1] ^= 0xFF
    kfasm_files[0].write_bytes(bytes(raw))
    assert load_assembly_snapshot(sub_f) is None

    # 4. Re-running rebuilds valid snapshot; then editing child part invalidates manifest
    r3 = KenformaRunner().run(str(master_f))
    assert r3.success and int(counter.read_text(encoding='utf-8')) == 2
    part_f.write_text(
        part_f.read_text(encoding='utf-8').replace('depth=5.0*mm', 'depth=12.0*mm'),
        encoding='utf-8',
    )
    assert load_assembly_snapshot(sub_f) is None
    r4 = KenformaRunner().run(str(master_f))
    assert r4.success and int(counter.read_text(encoding='utf-8')) == 3

    # 5. Env opt-out disables cache
    monkeypatch.setenv(ASSEMBLY_CACHE_DISABLE_ENV, '1')
    assert assembly_disk_cache_enabled() is False
    r5 = KenformaRunner().run(str(master_f))
    assert r5.success and int(counter.read_text(encoding='utf-8')) == 4
