"""
tests/test_hardware_preflight.py
================================
hardware.yml preflight scripts, run for real.

``ci/preflight_fem.sh`` must exit non-zero with ``::error::`` when
MOOSE or gmsh is missing. ``ci/preflight_conda.sh`` provisions or
reuses the micromamba cache at ``~/.cache/kf-occ-envs`` (same key
as the occ-gate tier jobs) and fails only if provisioning fails or
``OCC.VERSION`` is ``< 8``. No named ``kenforma`` conda env.
Substring pins of the workflow blob are not enough: a flipped
``gmsh_ok`` test or a dropped ``exit 1`` would still match.

Owned by the QA seat. Pure Python plus bash.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml


REPO_ROOT = Path(__file__).resolve().parent.parent
HARDWARE = REPO_ROOT / '.github' / 'workflows' / 'hardware.yml'
FEM = REPO_ROOT / 'ci' / 'preflight_fem.sh'
CONDA = REPO_ROOT / 'ci' / 'preflight_conda.sh'
# Stub bin first so a system conda/gmsh cannot hide a missing-tool case.
# awk/grep live in /usr/bin; conda-present tests prepend the stub then this.
_UNIX_PATH = os.pathsep.join(['/usr/bin', '/bin'])


def _hardware() -> dict:
    return yaml.safe_load(HARDWARE.read_text(encoding='utf-8'))


def _named(job: dict, name: str) -> dict:
    for step in job['steps']:
        if step.get('name') == name:
            return step
    raise AssertionError(name)


def _stub_bin(tmp_path: Path, name: str) -> Path:
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir(exist_ok=True)
    path = bin_dir / name
    path.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return bin_dir


def _occ_env_key() -> str:
    return subprocess.check_output(
        [sys.executable, str(REPO_ROOT / 'ci' / 'occ_gate.py'), 'env-key',
         str(REPO_ROOT / 'ci' / 'occ-gate' / 'occ-8.0.1.2.lock')],
        text=True,
    ).strip()


def _seed_occ_env(tmp_path: Path, version: str) -> Path:
    """Finished kf-occ-envs prefix whose ``bin/python -c`` prints *version*."""
    root = tmp_path / 'kf-occ-envs'
    prefix = root / _occ_env_key()
    (prefix / 'bin').mkdir(parents=True)
    (prefix / '.complete').write_text('', encoding='utf-8')
    py = prefix / 'bin' / 'python'
    py.write_text(
        '#!/bin/sh\n'
        'if [ "$1" = "-c" ]; then\n'
        f"  printf '%s\\n' '{version}'\n"
        '  exit 0\n'
        'fi\n'
        'exit 0\n',
        encoding='utf-8',
    )
    py.chmod(py.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return root


def _moose_exe(tmp_path: Path) -> Path:
    exe = (
        tmp_path / 'projects' / 'moose' / 'modules' / 'solid_mechanics'
        / 'solid_mechanics-opt'
    )
    exe.parent.mkdir(parents=True)
    exe.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return exe


def _run(script: Path, tmp_path: Path, **env: str) -> subprocess.CompletedProcess:
    bash = shutil.which('bash')
    assert bash, 'bash not on PATH'
    (tmp_path / 'bin').mkdir(exist_ok=True)
    base = {
        # Stub bin only: a system gmsh or conda on /usr/bin would hide
        # the missing-tool cases. bash is invoked by absolute path.
        'PATH': str(tmp_path / 'bin'),
        'HOME': str(tmp_path),
        'RUNNER_NAME': 'kf-runner-cpu-1',
        'GITHUB_ENV': str(tmp_path / 'github_env'),
        'RUNNER_TEMP': str(tmp_path / 'runner_temp'),
        'RUNNER_WORKSPACE': str(tmp_path / 'workspace'),
    }
    base.update(env)
    return subprocess.run(
        [bash, str(script)],
        env=base,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def test_hardware_yml_calls_the_preflight_scripts():
    jobs = _hardware()['jobs']
    fem = _named(jobs['fem'], 'Preflight MOOSE and gmsh')
    assert str(fem.get('run', '')).strip() == 'bash ci/preflight_fem.sh'
    conda = _named(jobs['quick-shard'], 'Preflight conda')
    assert str(conda.get('run', '')).strip() == 'bash ci/preflight_conda.sh'
    fem_names = [step.get('name') for step in jobs['fem']['steps']]
    quick_names = [step.get('name') for step in jobs['quick-shard']['steps']]
    assert fem_names.index('Preflight MOOSE and gmsh') == (
        fem_names.index('Runner kind') + 1)
    assert fem_names.index('Preflight conda') == (
        fem_names.index('Preflight MOOSE and gmsh') + 1)
    assert fem_names.index('Install kenforma and the test tools') == (
        fem_names.index('Preflight conda') + 1)
    assert str(_named(jobs['fem'], 'Preflight conda').get('run', '')).strip() == (
        'bash ci/preflight_conda.sh')
    assert quick_names.index('Preflight conda') == (
        quick_names.index('Runner kind') + 1)
    assert quick_names.index('Install kenforma and the test tools') == (
        quick_names.index('Preflight conda') + 1)
    full_names = [step.get('name') for step in jobs['full']['steps']]
    assert full_names.index('Preflight conda') == (
        full_names.index('Runner kind') + 1)
    assert full_names.index('Install kenforma and the test tools') == (
        full_names.index('Preflight conda') + 1)
    assert str(_named(jobs['full'], 'Preflight conda').get('run', '')).strip() == (
        'bash ci/preflight_conda.sh')


@pytest.mark.skipif(sys.platform != 'linux', reason='bash runner script')
def test_fem_preflight_fails_without_moose(tmp_path):
    _stub_bin(tmp_path, 'gmsh')
    result = _run(FEM, tmp_path)
    assert result.returncode == 1, result
    assert '::error::' in result.stdout
    assert 'missing MOOSE' in result.stdout
    assert 'kf-runner-cpu-1' in result.stdout
    assert 'does not skip' in result.stdout


@pytest.mark.skipif(sys.platform != 'linux', reason='bash runner script')
def test_fem_preflight_fails_without_gmsh(tmp_path):
    _moose_exe(tmp_path)
    result = _run(FEM, tmp_path)
    assert result.returncode == 1, result
    assert '::error::' in result.stdout
    assert 'missing gmsh' in result.stdout
    assert 'kf-runner-cpu-1' in result.stdout
    assert 'does not skip' in result.stdout


@pytest.mark.skipif(sys.platform != 'linux', reason='bash runner script')
def test_fem_preflight_passes_with_moose_and_gmsh(tmp_path):
    _moose_exe(tmp_path)
    _stub_bin(tmp_path, 'gmsh')
    result = _run(FEM, tmp_path)
    assert result.returncode == 0, result
    env = (tmp_path / 'github_env').read_text(encoding='utf-8')
    assert 'MOOSE_DIR=' in env
    assert 'KENFORMA_MOOSE_EXE=' in env
    assert 'solid_mechanics-opt' in env


def _preflight_path(tmp_path: Path) -> str:
    return os.pathsep.join([str(tmp_path / 'bin'), _UNIX_PATH])


def _preflight_env(tmp_path: Path, root: Path, **extra: str) -> dict[str, str]:
    env = {
        'PATH': _preflight_path(tmp_path),
        'RUNNER_NAME': 'kf-runner-gate-4',
        'KF_OCC_CACHE_ROOT': str(root),
        'RUNNER_TEMP': str(tmp_path / 'runner_temp'),
        'RUNNER_WORKSPACE': str(tmp_path / 'workspace'),
    }
    env.update(extra)
    return env


@pytest.mark.skipif(sys.platform != 'linux', reason='bash runner script')
def test_conda_preflight_fails_without_kenforma_env(tmp_path):
    # Cached env present but OCC < 8: fail early, do not ask for a
    # hand-made kenforma conda env (Andrew, gate-4 job 124732174590).
    root = _seed_occ_env(tmp_path, '7.9.0')
    result = _run(CONDA, tmp_path, **_preflight_env(tmp_path, root))
    assert result.returncode == 1, result
    assert '::error::' in result.stdout
    assert 'kf-runner-gate-4' in result.stdout
    assert '7.9.0' in result.stdout
    assert '< 8' in result.stdout
    assert 'kf-occ-envs' in result.stdout
    assert 'kenforma-801' not in result.stdout
    assert 'conda config --append envs_dirs' not in result.stdout


@pytest.mark.skipif(sys.platform != 'linux', reason='bash runner script')
def test_conda_preflight_fails_when_provisioning_fails(tmp_path):
    root = tmp_path / 'kf-occ-envs'
    root.mkdir()
    result = _run(
        CONDA, tmp_path,
        **_preflight_env(tmp_path, root, KF_OCC_MIN_FREE_GB='99999'),
    )
    assert result.returncode == 1, result
    assert '::error::' in result.stdout
    assert 'kf-runner-gate-4' in result.stdout
    assert 'env-prep failed' in result.stdout
    assert 'kf-occ-envs' in result.stdout


@pytest.mark.skipif(sys.platform != 'linux', reason='bash runner script')
def test_conda_preflight_reuses_cached_env(tmp_path):
    root = _seed_occ_env(tmp_path, '8.0.1.2')
    result = _run(
        CONDA, tmp_path,
        **_preflight_env(tmp_path, root, RUNNER_NAME='kf-runner-gate-3'),
    )
    assert result.returncode == 0, result
    assert 'kf-occ-envs hit' in result.stdout
    assert 'OCC.VERSION=8.0.1.2' in result.stdout
    assert 'kf-runner-gate-3' in result.stdout
    env = (tmp_path / 'github_env').read_text(encoding='utf-8')
    assert 'KF_OCC_PREFIX=' in env
    assert 'OCC_GATE_ROOT=' in env
    assert 'KF_CONDA_ENV=' in env

