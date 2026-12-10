"""
tests/test_bootstrap_gpu_cloud_runner.py
=======================================
``ci/bootstrap_gpu_cloud_runner.sh``: idempotent kenforma-801 from the
occ-gate lock, plus nvidia-smi and EGL. Pinned.

The script is run by hand on a cloud GPU VM (kf-runner-l4-1), not as a
hardware.yml step. It must not set a loader variable, must rebuild from
``ci/occ-gate/occ-<OCC_VERSION>.lock``, and must fail loudly when
nvidia-smi, EGL, conda or the lock are missing.

Owned by the QA seat. Pure Python plus bash.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.test_runner_labels import LOADER_VARS, _shell


REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / 'ci' / 'bootstrap_gpu_cloud_runner.sh'
TIERS = REPO_ROOT / 'ci' / 'tiers.conf'
LOCK = REPO_ROOT / 'ci' / 'occ-gate' / 'occ-8.0.1.2.lock'


def _pin() -> str:
    for line in TIERS.read_text(encoding='utf-8').splitlines():
        if line.startswith('OCC_VERSION='):
            return line.split('=', 1)[1]
    raise AssertionError('ci/tiers.conf has no OCC_VERSION')


def assert_bootstrap_script(text: str) -> None:
    code = _shell(text)
    pin = _pin()
    assert pin == '8.0.1.2'
    assert text.startswith('#!/usr/bin/env bash\n')
    assert 'set -euo pipefail' in text
    assert 'kenforma-801' in code
    assert 'conda create -y -n kenforma-801 --file' in code
    assert 'occ-${pin}.lock' in code
    assert 'tiers.conf' in code
    assert 'OCC_VERSION' in code
    assert LOCK.is_file()
    assert 'command -v nvidia-smi' in code
    assert "grep -F -q -- 'libEGL.so.1'" in code
    assert '/usr/share/glvnd/egl_vendor.d' in code
    assert 'skipping create' in code
    assert 'kenforma-801 already at pythonocc-core' in code
    assert 'conda env remove -y -n kenforma-801' in code
    for var in LOADER_VARS:
        assert not re.search(rf'(^|[\s;])(export\s+)?{var}=', code, re.M), var
        assert var in code, var
    assert 'jax' in code
    assert '::error::' in code
    # Optional kf-fem check: fail only when KF_BOOTSTRAP_CHECK_FEM=1.
    assert 'KF_BOOTSTRAP_CHECK_FEM' in code
    assert '"${KF_BOOTSTRAP_CHECK_FEM:-}" == "1"' in code
    assert 'solid_mechanics-opt' in code
    assert 'command -v gmsh' in code
    assert 'Add the kf-fem label only after' in code


def test_the_script_is_the_laptop_occ_lock_and_checks_nvidia_and_egl():
    assert SCRIPT.exists() and os.access(SCRIPT, os.X_OK)
    assert_bootstrap_script(SCRIPT.read_text(encoding='utf-8'))


@pytest.mark.skipif(sys.platform != 'linux', reason='bash runner script')
def test_bootstrap_fails_loudly_without_nvidia_smi(tmp_path):
    # Hermetic: PATH holds only the tools the script needs before its
    # nvidia-smi check, so a real /usr/bin/nvidia-smi (laptop runner)
    # cannot leak in.
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    for tool in ('dirname',):
        real = shutil.which(tool)
        assert real, tool
        (bin_dir / tool).symlink_to(real)
    bash = shutil.which('bash')
    assert bash
    result = subprocess.run(
        [bash, str(SCRIPT)], capture_output=True, text=True, timeout=30,
        check=False, env={
            'PATH': str(bin_dir),
            'RUNNER_NAME': 'kf-runner-l4-1',
            'HOME': str(tmp_path),
        })
    assert result.returncode == 1, result
    assert ('::error::nvidia-smi is not on PATH on runner kf-runner-l4-1'
            in result.stdout)


@pytest.mark.skipif(sys.platform != 'linux', reason='bash runner script')
def test_bootstrap_fails_loudly_when_a_loader_var_is_set(tmp_path):
    result = subprocess.run(
        ['bash', str(SCRIPT)], capture_output=True, text=True, timeout=30,
        check=False, env={
            'PATH': '/usr/bin:/bin',
            'RUNNER_NAME': 'kf-runner-l4-1',
            'HOME': str(tmp_path),
            'LD_LIBRARY_PATH': '/opt/x/lib',
        })
    assert result.returncode == 1, result
    assert '::error::LD_LIBRARY_PATH is set on runner kf-runner-l4-1' in result.stdout


def test_each_bootstrap_mutant_fails_the_pin():
    text = SCRIPT.read_text(encoding='utf-8')

    def dies(old: str, new: str) -> None:
        assert old in text, old
        mutant = text.replace(old, new, 1)
        try:
            assert_bootstrap_script(mutant)
        except AssertionError:
            return
        raise AssertionError(f'bootstrap mutant survived: {old!r}')

    dies('command -v nvidia-smi', 'command -v true')
    dies("grep -F -q -- 'libEGL.so.1'", "grep -F -q -- 'libGL.so.1'")
    dies('conda create -y -n kenforma-801 --file', 'conda create -y -n kenforma --file')
    dies('kenforma-801 already at pythonocc-core', 'kenforma already at pythonocc-core')
    dies('skipping create', 'always create')
    dies('set -euo pipefail\n',
         'set -euo pipefail\nexport LD_LIBRARY_PATH="$HOME/miniconda3/lib"\n')
    dies('"${KF_BOOTSTRAP_CHECK_FEM:-}" == "1"',
         '"${KF_BOOTSTRAP_CHECK_FEM:-}" == "0"')
    dies('solid_mechanics-opt', 'solid_mechanics-dbg')
    dies('Add the kf-fem label only after', 'always add kf-fem after')
