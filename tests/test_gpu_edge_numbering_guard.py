"""C2: a partial gpu-edge shard publish must not look like a pass."""

from __future__ import annotations

import json
import os
from pathlib import Path

from tests.gpu_edge_numbering_support import (
    N_SHARDS,
    NESTED_ENV,
    RUN_ENV,
    STATS_PREFIX,
    drop_inherited_run_env,
    incomplete_kind_bins,
    stats_dir,
    stats_dir_path,
)


def test_incomplete_kind_bins_flags_a_partial_publish(tmp_path):
    (tmp_path / 'start_key.json').write_text(
        json.dumps({'0': {}}), encoding='utf-8')
    (tmp_path / 'circles.json').write_text(
        json.dumps({str(i): {} for i in range(N_SHARDS)}),
        encoding='utf-8')
    assert incomplete_kind_bins(tmp_path) == ['start_key:1']


def test_incomplete_kind_bins_ignores_empty_and_complete(tmp_path):
    (tmp_path / 'start_key.json').write_text('{}', encoding='utf-8')
    (tmp_path / 'circles.json').write_text(
        json.dumps({str(i): {} for i in range(N_SHARDS)}),
        encoding='utf-8')
    assert incomplete_kind_bins(tmp_path) == []


def test_controller_path_matches_worker_publish_without_testrunuid(
        monkeypatch, tmp_path):
    """The controller has no ``PYTEST_XDIST_TESTRUNUID`` (C2).

    Workers inherit ``KENFORMA_GPU_EDGE_RUN`` from the controller.
    Both sides must resolve the same directory, and the path helper
    must not mkdir (N1 / the guard).
    """
    monkeypatch.setenv(RUN_ENV, 'guard-run-key')
    monkeypatch.delenv('PYTEST_XDIST_TESTRUNUID', raising=False)
    monkeypatch.setattr(
        'tests.gpu_edge_numbering_support.tempfile.gettempdir',
        lambda: str(tmp_path))

    assert not stats_dir_path().exists()
    worker_dir = stats_dir()
    (worker_dir / 'start_key.json').write_text(
        json.dumps({'0': {}}), encoding='utf-8')
    controller_dir = stats_dir_path()
    assert controller_dir == worker_dir
    assert incomplete_kind_bins(controller_dir) == ['start_key:1']


def test_run_env_wins_over_worker_only_testrunuid(monkeypatch, tmp_path):
    monkeypatch.setenv(RUN_ENV, 'controller-key')
    monkeypatch.setenv('PYTEST_XDIST_TESTRUNUID', 'worker-only-uid')
    monkeypatch.setattr(
        'tests.gpu_edge_numbering_support.tempfile.gettempdir',
        lambda: str(tmp_path))
    assert stats_dir_path().name.endswith('controller-key')


def test_xdist_controller_fails_a_one_bin_publish(tmp_path):
    """Real ``-n 2``: controller must see the worker publish (C2)."""
    import subprocess
    import sys

    probe = tmp_path / 'probe_partial.py'
    probe.write_text(
        'import json\n'
        'from tests.gpu_edge_numbering_support import stats_dir\n'
        'def test_publish_one_bin():\n'
        '    path = stats_dir() / "start_key.json"\n'
        '    path.write_text(json.dumps({"0": {}}), encoding="utf-8")\n',
        encoding='utf-8',
    )
    (tmp_path / 'conftest.py').write_text(
        'from tests.conftest import pytest_configure, pytest_sessionfinish\n',
        encoding='utf-8',
    )
    env = os.environ.copy()
    env.pop('PYTEST_XDIST_WORKER', None)
    env.pop('PYTEST_XDIST_TESTRUNUID', None)
    env.pop(RUN_ENV, None)
    env['PYTHONPATH'] = os.pathsep.join(
        [str(Path(__file__).resolve().parent.parent),
         env.get('PYTHONPATH', '')])
    result = subprocess.run(
        [sys.executable, '-m', 'pytest', '-n', '2', str(probe),
         '-q', '--tb=line', '-p', 'no:cacheprovider', '-p', 'no:pytest-qt'],
        cwd=str(tmp_path),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    combined = result.stdout + result.stderr
    assert result.returncode != 0, combined
    assert 'partial shard publish' in combined, combined


def test_nested_controller_ignores_inherited_partial_publish(tmp_path):
    """A nested pytest must not fail C2 on the parent's live bins.

    Hardware full 37047806579: the mocked-GL skip child and the
    real_display_focus ``-n 2`` child inherited ``KENFORMA_GPU_EDGE_RUN``,
    saw a 1–3 bin occ publish, exited 1, and rmtree'd the live stats.
    """
    import shutil
    import subprocess
    import sys
    import tempfile

    probe = tmp_path / 'probe_ok.py'
    probe.write_text('def test_ok():\n    assert True\n', encoding='utf-8')
    (tmp_path / 'conftest.py').write_text(
        'from tests.conftest import pytest_configure, pytest_sessionfinish\n',
        encoding='utf-8',
    )
    run_key = f'nested-isolation-{os.getpid()}'
    parent_dir = Path(tempfile.gettempdir()) / f'{STATS_PREFIX}{run_key}'
    parent_dir.mkdir(parents=True, exist_ok=True)
    (parent_dir / 'start_key.json').write_text(
        json.dumps({'0': {}}), encoding='utf-8')
    env = os.environ.copy()
    env.pop('PYTEST_XDIST_WORKER', None)
    env.pop('PYTEST_XDIST_TESTRUNUID', None)
    env[RUN_ENV] = run_key
    env['PYTHONPATH'] = os.pathsep.join(
        [str(Path(__file__).resolve().parent.parent),
         env.get('PYTHONPATH', '')])
    try:
        result = subprocess.run(
            [sys.executable, '-m', 'pytest', str(probe),
             '-q', '--tb=line', '-p', 'no:cacheprovider', '-p', 'no:pytest-qt'],
            cwd=str(tmp_path),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        combined = result.stdout + result.stderr
        assert result.returncode == 0, combined
        assert 'partial shard publish' not in combined, combined
        assert parent_dir.exists(), combined
        assert json.loads(
            (parent_dir / 'start_key.json').read_text(encoding='utf-8')
        ) == {'0': {}}
    finally:
        shutil.rmtree(parent_dir, ignore_errors=True)


def test_drop_inherited_run_env_removes_both_keys():
    env = {RUN_ENV: 'parent', NESTED_ENV: '1', 'KEEP': 'x'}
    assert drop_inherited_run_env(env) == {'KEEP': 'x'}

