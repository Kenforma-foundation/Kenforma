"""Wave 40 PR 3/3 tests: unified scripts/build_native.py + .gitignore native binary rules."""

from __future__ import annotations

from pathlib import Path
import subprocess

import pytest

from scripts.build_native import (
    VALID_TARGETS,
    build_occ_library,
    detect_cxx_compiler,
    main,
    native_library_filename,
    parse_targets,
    solver_library_filename,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_gitignore_ignores_native_compiled_artifacts() -> None:
    sample_paths = [
        'kenforma/_native/libkenforma_native.so',
        'kenforma/_native/kenforma_native.dll',
        'kenforma/_native/libkenforma_solver_native.dylib',
        'kenforma/_native/kenforma_native.lib',
        'kenforma/_native/kenforma_native.exp',
        'kenforma/_native/kenforma_native.pdb',
        'kenforma/_native/bvh_broadphase.obj',
        'kenforma/_native/build/CMakeCache.txt',
    ]
    proc = subprocess.run(
        ['git', '-C', str(REPO_ROOT), 'check-ignore', *sample_paths],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    ignored = {line.strip() for line in proc.stdout.splitlines() if line.strip()}
    for path in sample_paths:
        assert path in ignored, f'{path} is not ignored by .gitignore'


def test_parse_targets_cli_validation() -> None:
    assert parse_targets('all') == VALID_TARGETS
    assert parse_targets('core,solver') == ('core', 'solver')
    assert parse_targets('solver,core,solver') == ('solver', 'core')
    assert parse_targets('occ') == ('occ',)
    with pytest.raises(ValueError, match='Unknown native build target'):
        parse_targets('core,bogus')


def test_build_occ_library_skips_cleanly_when_headers_absent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import kenforma._native.occ_bridge as occ_bridge

    def _missing(*_args, **_kwargs):
        raise FileNotFoundError('mock OCCT headers missing')

    monkeypatch.setattr(occ_bridge, 'build_occ_native', _missing)
    assert build_occ_library(out_dir=tmp_path, require_occ=False) is None
    with pytest.raises(FileNotFoundError):
        build_occ_library(out_dir=tmp_path, require_occ=True)


def test_unified_cli_builds_core_and_solver_into_tmp_path(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    if detect_cxx_compiler() is None:
        pytest.skip('No C++20 compiler available on PATH')

    rc = main(['--targets', 'core,solver', '--out-dir', str(tmp_path)])
    assert rc == 0
    core_lib = tmp_path / native_library_filename()
    solver_lib = tmp_path / solver_library_filename()
    assert core_lib.is_file(), f'Missing compiled core library: {core_lib}'
    assert solver_lib.is_file(), f'Missing compiled solver library: {solver_lib}'
    out = capsys.readouterr().out
    assert 'Built [core]' in out
    assert 'Built [solver]' in out
