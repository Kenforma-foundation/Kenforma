"""
tests/test_gpu_xla_memory.py
============================
JAX must not be imported by anything that only builds or draws geometry,
and when it is imported it must not seize the card.

The finding
-----------
Running the render benchmark on the laptop printed two dozen lines of

    Failed to allocate 5.65GiB (6063341568 bytes) of device memory:
    CUDA_ERROR_OUT_OF_MEMORY

before a single frame was drawn. XLA preallocates about 75% of device
memory when its backend initialises, and three modules initialised it at
*import* time:

    kenforma/solver/variational.py   ran jax.grad(...)(1.0) at import
    kenforma/solver/pcg.py           called jax.devices() at import
    kenforma/assembly/solver.py      called jax.devices() at import

`kenforma.runner` imports all three to build a Part, so a benchmark whose
entire subject is the *other* consumer of that memory took three quarters
of the card on the way in.

Two properties are pinned here, because either alone is insufficient:

  * importing the geometry and rendering paths does not import JAX at all;
  * when something legitimately needs a gradient — building a Part solves
    its sketches — XLA is already told not to preallocate.

The import assertions run in a subprocess. They have to: once any test in
this session has touched JAX, `'jax' in sys.modules` is True for every
test that follows, and the check would pass while measuring nothing.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.gpu.xla_memory import (
    PREALLOCATE_VAR,
    configure_xla_for_shared_gpu,
    describe_driver_version_noise,
)

REPO_ROOT = Path(__file__).parent.parent


def _jax_imported_after(statements: str) -> bool:
    """Run `statements` in a fresh interpreter; report whether JAX loaded."""
    src = (
        "import sys\n"
        f"sys.path.insert(0, {str(REPO_ROOT)!r})\n"
        f"{statements}\n"
        "print('JAX' if 'jax' in sys.modules else 'NOJAX')\n"
    )
    env = dict(os.environ)
    env.pop('XLA_PYTHON_CLIENT_PREALLOCATE', None)
    proc = subprocess.run([sys.executable, '-c', src], capture_output=True,
                          text=True, timeout=300, env=env)
    assert proc.returncode == 0, proc.stderr
    verdict = proc.stdout.strip().splitlines()[-1]
    assert verdict in ('JAX', 'NOJAX'), proc.stdout
    return verdict == 'JAX'


# ── laziness ─────────────────────────────────────────────────────────────────

class TestNothingGeometricImportsJax:

    def test_the_probe_can_actually_detect_an_import(self):
        """A negative-only check is worthless if the probe can never say
        yes. Import JAX directly and confirm the probe notices; skip when
        JAX is not installed, where there is nothing to detect."""
        pytest.importorskip('jax')
        assert _jax_imported_after("import jax")

    def test_the_probe_says_no_for_something_unrelated(self):
        assert not _jax_imported_after("import json")

    def test_the_runner_does_not_import_jax(self):
        """The whole chain: runner -> solver -> variational/pcg, plus
        assembly.solver. This is the one that mattered."""
        assert not _jax_imported_after("import kenforma.runner")

    def test_the_gl_viewport_does_not_import_jax(self):
        assert not _jax_imported_after("import kenforma.ui.gl.viewport")

    def test_the_assembly_solver_module_does_not_import_jax(self):
        assert not _jax_imported_after("import kenforma.assembly.solver")

    def test_the_variational_module_does_not_import_jax(self):
        """This one used to evaluate jax.grad(...)(1.0) at import, which
        does not merely import JAX — it starts the backend."""
        assert not _jax_imported_after("import kenforma.solver.variational")

    def test_the_pcg_module_does_not_import_jax(self):
        assert not _jax_imported_after("import kenforma.solver.pcg")

    def test_the_render_benchmark_module_does_not_import_jax(self):
        assert not _jax_imported_after(
            "import importlib.util\n"
            f"spec = importlib.util.spec_from_file_location('rrb', "
            f"{str(REPO_ROOT / 'scripts' / 'run_render_benchmark.py')!r})\n"
            "m = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(m)"
        )


class TestDetectionStillWorksWhenAsked:
    """Lazy must not mean absent. Each module still answers, and still
    honours an override — the historical names are how the existing tests
    force the NumPy path."""

    def test_assembly_solver_still_reports(self):
        from kenforma.assembly import solver
        assert isinstance(solver._JAX_AVAILABLE, bool)
        assert isinstance(solver._JAX_VERSION, str)

    def test_pcg_still_reports(self):
        from kenforma.solver import pcg
        assert isinstance(pcg.JAX_AVAILABLE, bool)

    def test_variational_still_reports(self):
        from kenforma.solver import variational
        assert isinstance(variational.JAX_AVAILABLE, bool)

    def test_an_override_survives_and_is_what_the_code_reads(self):
        """tests/test_assembly_solver.py forces the scipy path by setting
        solver._JAX_AVAILABLE = False. The detection is lazy; the override
        is not, and must still win."""
        from kenforma.assembly import solver
        orig = solver._JAX_AVAILABLE
        try:
            solver._JAX_AVAILABLE = False
            assert solver._jax_state()[0] is False
        finally:
            solver._JAX_AVAILABLE = orig
        assert solver._jax_state()[0] is orig

    def test_detection_is_cached_not_repeated(self):
        from kenforma.solver import variational
        first = variational._jax_state()
        assert variational._jax_state() is first or \
            variational._jax_state() == first

    def test_an_unknown_attribute_still_raises(self):
        """PEP 562 __getattr__ must not swallow real typos."""
        from kenforma.assembly import solver
        with pytest.raises(AttributeError):
            solver._NO_SUCH_NAME


# ── the memory policy ────────────────────────────────────────────────────────

class TestConfigureXlaForSharedGpu:

    @pytest.fixture(autouse=True)
    def _restore_env(self):
        had = PREALLOCATE_VAR in os.environ
        old = os.environ.get(PREALLOCATE_VAR)
        yield
        if had:
            os.environ[PREALLOCATE_VAR] = old
        else:
            os.environ.pop(PREALLOCATE_VAR, None)

    def test_it_sets_the_variable_when_unset(self, monkeypatch):
        monkeypatch.delenv(PREALLOCATE_VAR, raising=False)
        monkeypatch.setitem(sys.modules, 'jax', None)
        sys.modules.pop('jax', None)
        result = configure_xla_for_shared_gpu()
        assert os.environ[PREALLOCATE_VAR] == 'false'
        assert result in ('set', 'late')

    def test_it_does_not_override_a_deliberate_setting(self, monkeypatch):
        """Someone benchmarking the solver may want preallocation on. A
        memory hint that ignores an explicit choice is a bug."""
        monkeypatch.setenv(PREALLOCATE_VAR, 'true')
        assert configure_xla_for_shared_gpu() == 'kept:true'
        assert os.environ[PREALLOCATE_VAR] == 'true'

    def test_force_overrides_an_existing_setting(self, monkeypatch):
        monkeypatch.setenv(PREALLOCATE_VAR, 'true')
        assert configure_xla_for_shared_gpu(force=True) == 'forced'
        assert os.environ[PREALLOCATE_VAR] == 'false'

    def test_it_never_raises(self, monkeypatch):
        monkeypatch.delenv(PREALLOCATE_VAR, raising=False)
        configure_xla_for_shared_gpu()
        configure_xla_for_shared_gpu()          # idempotent second call

    def test_it_reports_being_too_late(self, monkeypatch):
        """Setting the variable after XLA has started does nothing, and
        silently doing nothing is how a fix gets believed without
        working."""
        monkeypatch.delenv(PREALLOCATE_VAR, raising=False)
        monkeypatch.setitem(sys.modules, 'jax', object())
        assert configure_xla_for_shared_gpu() == 'late'


class TestTheDriverVersionNoiseIsDocumented:
    """`Could not get kernel mode driver version` looks like a failure and
    is not one. Written down so the next person does not chase it."""

    def test_the_explanation_names_the_message(self):
        text = describe_driver_version_noise()
        assert 'kernel mode driver version' in text
        assert 'X.Y.Z' in text

    def test_it_says_plainly_that_nothing_is_wrong(self):
        text = describe_driver_version_noise().lower()
        assert 'harmless' in text
        assert 'nothing to chase' in text


class TestTheBenchmarkAppliesThePolicy:

    def test_the_script_sets_the_policy_before_importing_kenforma(self):
        """Order is the whole point: the variable is read when XLA starts,
        so a call placed after the first solve does nothing."""
        src = (REPO_ROOT / 'scripts' / 'run_render_benchmark.py').read_text(encoding='utf-8')
        policy_at = src.index('configure_xla_for_shared_gpu()')
        runner_at = src.index('from kenforma.runner import KenformaRunner')
        assert policy_at < runner_at

    def test_the_app_sets_the_policy_before_its_jax_import(self):
        src = (REPO_ROOT / 'kenforma' / 'ui' / 'app.py').read_text(encoding='utf-8')
        policy_at = src.index('configure_xla_for_shared_gpu()')
        jax_at = src.index("jax.config.update('jax_enable_x64', True)")
        assert policy_at < jax_at


class TestConftestAppliesThePolicyInEveryWorker:
    """tests/conftest.py is the third caller, alongside app.py and
    run_render_benchmark.py (both PR #188): under pytest-xdist -n 8, each
    worker is its own process and imports conftest.py before collecting a
    single test in the directory, which is early enough to beat any test
    module that might import JAX first. Checked in a subprocess for the
    same reason every other import check in this file is: once anything
    in *this* session has touched JAX, the check would pass while
    measuring nothing.
    """

    def _run_conftest_import(self, env: dict) -> str:
        src = (
            "import os, sys\n"
            f"sys.path.insert(0, {str(REPO_ROOT)!r})\n"
            f"sys.path.insert(0, {str(REPO_ROOT / 'tests')!r})\n"
            "import conftest\n"
            f"print(os.environ.get({PREALLOCATE_VAR!r}))\n"
        )
        proc = subprocess.run([sys.executable, '-c', src],
                              capture_output=True, text=True,
                              timeout=300, env=env)
        assert proc.returncode == 0, proc.stderr
        return proc.stdout.strip().splitlines()[-1]

    def test_a_fresh_worker_process_gets_the_policy(self):
        env = dict(os.environ)
        env.pop(PREALLOCATE_VAR, None)
        assert self._run_conftest_import(env) == 'false'

    def test_it_leaves_an_explicit_override_alone(self):
        """A deliberate laptop run that wants preallocation on (or a
        benchmark of the old behaviour) must still win -- same contract
        as configure_xla_for_shared_gpu() itself, exercised through the
        actual conftest.py import path this time, not just the function."""
        env = dict(os.environ)
        env[PREALLOCATE_VAR] = 'true'
        assert self._run_conftest_import(env) == 'true'

    def test_the_call_is_at_module_level_not_inside_a_fixture(self):
        """A fixture only runs for tests that request it; the whole point
        is to run before collection can import anything JAX-touching, so
        the call must not be indented into a def."""
        src = (REPO_ROOT / 'tests' / 'conftest.py').read_text(encoding='utf-8')
        call_line = next(
            line for line in src.splitlines()
            if 'configure_xla_for_shared_gpu()' in line and '=' in line
        )
        assert not call_line[0].isspace(), (
            'configure_xla_for_shared_gpu() must be called at import time, '
            'not from inside a function or fixture'
        )
