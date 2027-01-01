"""Plain-tier tests for Wave 49 PR 1/3: HMAC-signed binary mesh disk cache & fast startup."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import importlib.util
import subprocess
import sys
from pathlib import Path

import numpy as np

from kenforma.geometry._mesh_disk_cache import (
    MESH_CACHE_DIR_ENV,
    MESH_CACHE_ENV,
    clear_mesh_cache_key_memo,
    load_mesh_from_disk,
    load_tessellation_mesh,
    load_viewport_occ_mesh,
    mesh_cache_enabled,
    mesh_cache_key,
    save_mesh_to_disk,
    save_tessellation_mesh,
)
from kenforma.geometry.step_tessellate import TessellationMesh
from kenforma.ui.gl._occ_mesh_fallback import ViewportOccMesh

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_mesh_disk_cache_zero_eager_occ_qt_gl_sympy_imports():
    """_mesh_disk_cache.py imports cleanly without OCC, PyQt6, OpenGL, or SymPy."""
    mod_path = REPO_ROOT / 'kenforma' / 'geometry' / '_mesh_disk_cache.py'
    saved = {k: sys.modules.get(k) for k in ('OCC', 'PyQt6', 'OpenGL', 'sympy')}
    try:
        for k in saved:
            sys.modules[k] = None  # type: ignore[assignment]
        spec = importlib.util.spec_from_file_location('_w49_mesh_cache_probe', mod_path)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        sys.modules['_w49_mesh_cache_probe'] = mod
        spec.loader.exec_module(mod)
        assert mod.MESH_CACHE_ENV == 'KENFORMA_MESH_CACHE'
    finally:
        sys.modules.pop('_w49_mesh_cache_probe', None)
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


def _sample_arrays():
    pos = np.array(
        [[0.0, 0.0, 0.0], [0.02, 0.0, 0.0], [0.02, 0.01, 0.0], [0.0, 0.01, 0.0]],
        dtype=np.float32,
    )
    nrm = np.array([[0.0, 0.0, 1.0], [0.0, 0.0, 1.0]], dtype=np.float32)
    idx = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.uint32)
    bbox = ((0.0, 0.0, 0.0), (0.02, 0.01, 0.0))
    return pos, nrm, idx, bbox


def test_mesh_disk_cache_byte_identical_roundtrip_and_hmac_tamper_rejection(tmp_path, monkeypatch):
    """Round-trips TessellationMesh & ViewportOccMesh byte-identically and rejects tampering."""
    monkeypatch.setenv(MESH_CACHE_DIR_ENV, str(tmp_path / 'meshes'))
    monkeypatch.delenv(MESH_CACHE_ENV, raising=False)
    clear_mesh_cache_key_memo()

    pos, nrm, idx, bbox = _sample_arrays()
    tmesh = TessellationMesh(
        feature_name='Bracket',
        positions=pos,
        indices=idx.astype(np.int32),
        normals=nrm,
        bbox_si=bbox,
        albedo=(0.7, 0.72, 0.75),
        prototype_key='proto_bracket_01',
    )
    written = save_tessellation_mesh(tmesh, 0.5, n_roots=3)
    assert written is not None and written.is_file()

    # Reload as TessellationMesh
    loaded_tm = load_tessellation_mesh('proto_bracket_01', 0.5, feature_name='Bracket')
    assert loaded_tm is not None
    assert np.array_equal(loaded_tm.positions, pos)
    assert np.array_equal(loaded_tm.normals, nrm)
    assert np.array_equal(loaded_tm.indices, idx.astype(np.int32))
    assert loaded_tm.bbox_si == bbox
    assert loaded_tm.albedo == (0.7, 0.72, 0.75)

    # Reload as ViewportOccMesh & raw dict (checking n_roots)
    loaded_vm = load_viewport_occ_mesh('proto_bracket_01', 0.5, mesh_cls=ViewportOccMesh)
    assert loaded_vm is not None
    assert np.array_equal(loaded_vm.vertices_m, pos)
    assert np.array_equal(loaded_vm.indices, idx.astype(np.int32))
    raw_rec = load_mesh_from_disk('proto_bracket_01', 0.5)
    assert raw_rec is not None and raw_rec['n_roots'] == 3
    assert raw_rec['indices'].dtype == np.uint32

    # Different deflection -> distinct cache key (miss)
    assert mesh_cache_key('proto_bracket_01', 0.5) != mesh_cache_key('proto_bracket_01', 1.0)
    assert load_mesh_from_disk('proto_bracket_01', 1.0) is None

    # Tampering with payload byte fails HMAC verification
    data = bytearray(written.read_bytes())
    data[-1] ^= 0xFF
    written.write_bytes(bytes(data))
    assert load_mesh_from_disk('proto_bracket_01', 0.5) is None


def test_mesh_disk_cache_disable_env_and_concurrent_atomic_writes(tmp_path, monkeypatch):
    """KENFORMA_MESH_CACHE=0 disables cache; concurrent writers never corrupt entries."""
    monkeypatch.setenv(MESH_CACHE_DIR_ENV, str(tmp_path / 'meshes'))
    monkeypatch.setenv(MESH_CACHE_ENV, '0')
    clear_mesh_cache_key_memo()
    pos, nrm, idx, bbox = _sample_arrays()

    assert mesh_cache_enabled() is False
    assert save_mesh_to_disk('disabled_key', 0.5, positions=pos, normals=nrm, indices=idx, bbox_si=bbox) is None
    assert load_mesh_from_disk('disabled_key', 0.5) is None

    # Re-enable and hammer concurrently from 8 threads
    monkeypatch.setenv(MESH_CACHE_ENV, '1')
    clear_mesh_cache_key_memo()

    def _worker(i: int):
        p = save_mesh_to_disk(
            'concurrent_proto', 0.5,
            positions=pos, normals=nrm, indices=idx, bbox_si=bbox, n_roots=2,
            part_name=f'Part_{i % 2}',
        )
        assert p is not None
        rec = load_mesh_from_disk('concurrent_proto', 0.5)
        assert rec is not None
        assert np.array_equal(rec['positions'], pos)
        assert np.array_equal(rec['indices'], idx)
        return True

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert all(pool.map(_worker, range(16)))


def test_primary_chrome_import_does_not_eagerly_load_sketch_or_pint():
    """Importing primary_chrome / sketch_flyouts skips kenforma.sketch and pint for fast GUI startup."""
    code = (
        "import sys; "
        "import kenforma.ui.primary_chrome; "
        "assert 'kenforma.sketch' not in sys.modules, 'kenforma.sketch eagerly imported'; "
        "assert 'pint' not in sys.modules, 'pint eagerly imported'; "
        "print('FAST_STARTUP_OK')"
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert 'FAST_STARTUP_OK' in proc.stdout
