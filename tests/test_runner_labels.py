"""
tests/test_runner_labels.py
===========================
Which self-hosted runner may take which job, pinned.

Runners (:data:`RUNNERS`; docs/self-hosted-runner.md has the table):
Andrew's laptop ``aduggleby`` (``gpu`` and ``kf-laptop``;
laptop-display and quarantine, both ``workflow_dispatch`` only
since Andrew 2026-11-21). The GCP
cloud GPU VMs ``kf-runner-gpu-1`` (always-on T4, Andrew 2026-11-28;
``cloud-gpu``, ``t4``, ``kf-hw-quick``, ``kf-hw-full`` and ``cpu``), ``kf-runner-gpu2`` (L4; ``cloud-gpu``,
``t4``, ``kf-occ-gate`` and ``kf-hw-quick``, never ``gpu``) and
``kf-runner-l4-1`` (new GCP L4; ``cloud-gpu``, ``l4``, ``gpu-cloud``,
``kf-hw-quick``, never ``gpu``), the laptop's second runner
``aduggleby-cpu-2`` (``cpu``) and the GCP CPU VM ``kf-runner-cpu-2``
(``cpu`` and ``kf-hw-quick``), and the GCE e2-standard-8
``kf-runner-cpu-1`` (8 vCPU, 32 GB, no GPU; ``kf-occ-gate``,
``kf-hw-quick`` and ``kf-fem``). ``kf-runner-gpu2`` and
``kf-runner-cpu-1`` are two of the gate runners (:data:`GATE_RUNNERS`):
they carry ``kf-occ-gate`` for the OCC tier jobs (pr-tier.yml, checkpoint.yml, release.yml). gpu2 is
dual-role since Lead 2 GO 2026-09-29 10:46 CT: ``kf-occ-gate`` and ``kf-hw-quick``, one runner
service, one job at a time, never full or ci (it was gate-only from
2026-09-28, when Andrew removed ``kf-hw-quick``). cpu-1
was added the same day, first under the temporary label
``kf-occ-gate-staging``; it is dual-role since Lead 2's order of
2026-09-28 14:08 CT: the base labels, ``kf-occ-gate`` and
``kf-hw-quick``, so hardware.yml quick can reach it but full and the
ci.yml jobs cannot (:data:`GATE_RUNNER_JOB_LABELS` records each gate
runner's allowed job labels). It is the only runner with ``kf-fem``
(2026-11-01). No ci.yml or hardware.yml job may ask for
``kf-occ-gate`` (GPU seat 4's condition; cpu-1 runs one job at a
time, gate or quick, on its one registration). ``kf-runner-gate-3`` and
``kf-runner-gate-4`` (GCE, Lead 2 GO 2026-09-29 06:43 CT) are dual-role
since 2026-11-01: the base labels, ``kf-occ-gate`` and ``kf-hw-quick``
(:data:`GATE_POOL_LABELS`), so quick and the gate can reach them; full,
fem and ci.yml cannot. Andrew re-added ``kf-hw-quick`` after conda PATH
and display libs landed. ``render-benchmark.yml`` is the
dispatch-only 1M fps card: it asks for ``[self-hosted, linux,
kf-occ-gate, t4]``, which matches ``kf-runner-gpu2`` alone (cpu-1
has no ``t4``). ``render-examples.yml`` is the same routing for
hero PNGs of shipped examples. ``probe.yml`` is the dispatch-only
serial DPI/font probe: it asks for ``[self-hosted, linux, kf-hw-quick]``
so the Google pool takes it and the laptop (``aduggleby``,
``aduggleby-cpu-2``, ``kf-laptop``) cannot. ``hardware.yml`` full asks for ``kf-hw-full``, which only the T4
carries. ``hardware.yml`` laptop-display asks for ``kf-laptop``
(laptop only). ``hardware.yml`` quick asks for ``kf-hw-quick``; the
cloud pool takes it (cpu-1, gate-3, gate-4, cpu-2, l4-1, gpu2,
gpu-1, quick-5), not the laptop. ``hardware.yml`` fem asks for
``kf-fem`` (MOOSE+gmsh): ``kf-runner-cpu-1`` only. Not the laptop,
l4-1, gpu2, gpu-1, quick-5, cpu-2 or gate-3/gate-4. The
``ci.yml`` jobs ask for exactly ``[self-hosted, linux, cpu]`` so the
cpu runners (cpu-2, aduggleby-cpu-2, gpu-1) take them and
``aduggleby`` stays free for laptop-display and quarantine
jobs (dispatch-only; tests/test_ci_triggers.py pins that split
too). The runner
table is checked against the runs-on lists as label sets: GitHub
routes a job to any runner that carries all of its labels, compared
case-insensitively. That only works if a ci.yml job installs what it
uses or fails early and loudly when the runner lacks it:

``kf-runner-quick-5`` (GCE, Lead 2 GO 2026-09-29 10:46 CT) is quick-only: the base labels
and ``kf-hw-quick``, nothing else (:data:`QUICK_ONLY_LABELS`), so the
gate, full and the ci.yml jobs never reach it.

* Python 3.12 comes from ``ci/fetch_python.sh``: a pinned,
  sha256-checked python-build-standalone CPython that runs without
  ``LD_LIBRARY_PATH``. It reaches ``ci/setup_job_venv.sh`` as
  ``KF_BOOTSTRAP_PYTHON``. No conda on either runner.
* No workflow step, job or file env sets a loader variable, and
  neither workflow uses ``actions/setup-python``. On a self-hosted
  runner that action exports ``LD_LIBRARY_PATH`` (its CPython has
  RUNPATH ``/opt/hostedtoolcache/...`` and needs it), and
  ``ci/record_qt_pins.py`` fails the job on any loader variable
  (ci run 36273470951). ``update-environment: false`` does not help:
  the interpreter it names then cannot find libpython.
* gitleaks is fetched at a pinned version and sha256.
* git and the Qt system libraries are checked with ``::error::``
  messages naming ``$RUNNER_NAME``.

Owned by the QA seat. Pure Python plus bash; reads the workflows and
the two ci/ scripts.
"""

from __future__ import annotations

import copy
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
CI = REPO_ROOT / '.github' / 'workflows' / 'ci.yml'
HARDWARE = REPO_ROOT / '.github' / 'workflows' / 'hardware.yml'
BENCHMARK = REPO_ROOT / '.github' / 'workflows' / 'render-benchmark.yml'
EXAMPLES_WF = REPO_ROOT / '.github' / 'workflows' / 'render-examples.yml'
PROBE = REPO_ROOT / '.github' / 'workflows' / 'probe.yml'
SETUP = REPO_ROOT / 'ci' / 'setup_job_venv.sh'
FETCH = REPO_ROOT / 'ci' / 'fetch_python.sh'
ACTIONLINT = REPO_ROOT / '.github' / 'actionlint.yaml'

QUICK_LABELS = ['self-hosted', 'linux', 'kf-hw-quick']
FULL_LABELS = ['self-hosted', 'linux', 'kf-hw-full']
LAPTOP_DISPLAY_LABELS = ['self-hosted', 'linux', 'kf-laptop']
QUARANTINE_LABELS = ['self-hosted', 'linux', 'gpu']
FEM_LABELS = ['self-hosted', 'linux', 'kf-fem']
CI_LABELS = ['self-hosted', 'linux', 'cpu']
#: gpu2-only: kf-occ-gate plus t4 (cpu-1 has the gate and no t4;
#: gpu-1 has t4 and no gate). cloud-gpu would also isolate gpu2.
BENCHMARK_LABELS = ['self-hosted', 'linux', 'kf-occ-gate', 't4']
#: probe.yml: the same Google pool as hardware.yml quick. Never the laptop.
PROBE_LABELS = ['self-hosted', 'linux', 'kf-hw-quick']
#: Every self-hosted runner and its labels, lower-cased. The labels
#: are set by hand in Settings > Actions > Runners; the runners API is
#: not readable from CI, so this table is the pinned intent and
#: docs/self-hosted-runner.md is Andrew's copy of it.
RUNNERS = {
    # Laptop: laptop-display and quarantine. kf-hw-quick came off on
    # 2026-10-31 so quick prefers the cloud pool (the laptop runner is
    # often offline). kf-fem is on cpu-1 only (2026-11-01). Never
    # kf-hw-full (T4 only).
    'aduggleby': frozenset(
        {'self-hosted', 'linux', 'x64', 'gpu', 'kf-laptop'}),
    # Always-on T4 (Andrew 2026-11-28). Also carries cpu so idle
    # capacity takes ci.yml / checkpoint jobs. Never gpu or kf-fem.
    'kf-runner-gpu-1': frozenset(
        {'self-hosted', 'linux', 'x64', 'cloud-gpu', 't4', 'kf-hw-quick',
         'kf-hw-full', 'cpu'}),
    # Dual-role since Lead 2 GO 2026-09-29 10:46 CT: the gate and quick.
    'kf-runner-gpu2': frozenset(
        {'self-hosted', 'linux', 'x64', 'cloud-gpu', 't4', 'kf-occ-gate',
         'kf-hw-quick'}),
    # GCP L4 (Lead 2 2026-10-31): quick only. Never gpu (that is full).
    # No kf-fem until MOOSE is installed.
    'kf-runner-l4-1': frozenset(
        {'self-hosted', 'linux', 'x64', 'cloud-gpu', 'l4', 'gpu-cloud',
         'kf-hw-quick'}),
    'aduggleby-cpu-2': frozenset({'self-hosted', 'linux', 'x64', 'cpu'}),
    'kf-runner-cpu-2': frozenset(
        {'self-hosted', 'linux', 'x64', 'cpu', 'kf-hw-quick'}),
    # GCE e2-standard-8, no GPU (2026-09-28): the second gate runner,
    # a quick runner (Lead 2, 2026-09-28 14:08 CT), and the only
    # kf-fem runner (2026-11-01).
    'kf-runner-cpu-1': frozenset(
        {'self-hosted', 'linux', 'x64', 'kf-occ-gate', 'kf-hw-quick',
         'kf-fem'}),
    # GCE dual-role since 2026-11-01: gate + quick. Never full, fem or ci.
    # Andrew re-added kf-hw-quick after conda PATH + display libs.
    'kf-runner-gate-3': frozenset(
        {'self-hosted', 'linux', 'x64', 'kf-occ-gate', 'kf-hw-quick'}),
    'kf-runner-gate-4': frozenset(
        {'self-hosted', 'linux', 'x64', 'kf-occ-gate', 'kf-hw-quick'}),
    # GCE quick-only runner (Lead 2 GO 2026-09-29 10:46 CT): quick and nothing else
    # (ci/runner_kind.sh refuses every other kind on it).
    'kf-runner-quick-5': frozenset({'self-hosted', 'linux', 'x64', 'kf-hw-quick'}),
}
#: The quick-only GCE runners (Lead 2 GO 2026-09-29 10:46 CT) and their whole label set.
QUICK_ONLY_RUNNERS = frozenset({'kf-runner-quick-5'})
QUICK_ONLY_LABELS = frozenset({'self-hosted', 'linux', 'x64', 'kf-hw-quick'})
#: The laptop's second runner must not carry kf-hw-quick (that would
#: share the laptop with full). Cloud cpu-2 may.
LAPTOP_CPU_RUNNERS = frozenset({'aduggleby-cpu-2'})
#: ci.yml's [self-hosted, linux, cpu] pool. gpu-1 (always-on T4) also
#: carries cpu so idle capacity takes ci.yml / checkpoint jobs.
#: gate-3/gate-4 do not carry cpu.
CPU_RUNNERS = frozenset(
    {'aduggleby-cpu-2', 'kf-runner-cpu-2', 'kf-runner-gpu-1'})
#: The OCC tier jobs' gate label, on kf-runner-gpu2, kf-runner-cpu-1,
#: kf-runner-gate-3 and kf-runner-gate-4 only. ci/runner_kind.sh's
#: occ-gate allow-list is pinned to this set (tests/test_runner_kind.py).
GATE_LABEL = 'kf-occ-gate'
GATE_RUNNER = 'kf-runner-gpu2'
#: The GCE gate runners added 2026-09-29 (Lead 2 GO 06:43 CT); dual-role
#: (gate + quick) since 2026-11-01.
GATE_POOL_RUNNERS = frozenset({'kf-runner-gate-3', 'kf-runner-gate-4'})
GATE_ONLY_RUNNERS = GATE_POOL_RUNNERS  # alias; no longer gate-only
GATE_RUNNERS = frozenset({GATE_RUNNER, 'kf-runner-cpu-1'}) | GATE_POOL_RUNNERS
#: gate-3 / gate-4 whole label set: base, gate and quick.
GATE_POOL_LABELS = frozenset(
    {'self-hosted', 'linux', 'x64', GATE_LABEL, 'kf-hw-quick'})
GATE_ONLY_LABELS = GATE_POOL_LABELS  # alias
#: kf-runner-cpu-1's whole label set: the base labels, the gate,
#: quick and fem (Lead 2, 2026-09-28 14:08 CT; kf-fem 2026-11-01).
CPU_GATE_LABELS = frozenset(
    {'self-hosted', 'linux', 'x64', GATE_LABEL, 'kf-hw-quick', 'kf-fem'})
#: kf-runner-cpu-2's whole label set: ci and quick. No kf-fem.
CPU2_LABELS = frozenset(
    {'self-hosted', 'linux', 'x64', 'cpu', 'kf-hw-quick'})
#: kf-runner-gpu-1's whole label set (always-on T4; cpu added Andrew
#: 2026-11-28). Never gpu, kf-fem or the gate.
GPU1_LABELS = frozenset(
    {'self-hosted', 'linux', 'x64', 'cloud-gpu', 't4', 'kf-hw-quick',
     'kf-hw-full', 'cpu'})
#: kf-runner-l4-1's whole label set (Lead 2 2026-10-31). No kf-fem.
L4_RUNNER = 'kf-runner-l4-1'
L4_LABELS = frozenset(
    {'self-hosted', 'linux', 'x64', 'cloud-gpu', 'l4', 'gpu-cloud',
     'kf-hw-quick'})
#: Cloud runners that take hardware.yml quick.
QUICK_CLOUD_RUNNERS = frozenset({
    'kf-runner-gpu-1', 'kf-runner-gpu2', 'kf-runner-cpu-1',
    'kf-runner-gate-3', 'kf-runner-gate-4', 'kf-runner-cpu-2',
    'kf-runner-l4-1',
})
#: Runners that take hardware.yml fem: MOOSE+gmsh (kf-fem). cpu-1
#: only (2026-11-01). Not the laptop, l4-1, gpu2, gpu-1 or quick-5.
FEM_RUNNERS = frozenset({'kf-runner-cpu-1'})
#: The labels a quick, full, fem or ci.yml job routes on.
JOB_LABELS = frozenset(
    {'kf-hw-quick', 'gpu', 'cpu', 'kf-fem', 'kf-hw-full', 'kf-laptop'})
#: Which of those each gate runner carries: gpu2 and gate-3/gate-4
#: quick only, cpu-1 quick and fem, so full never lands on a gate
#: runner.
GATE_RUNNER_JOB_LABELS = {
    GATE_RUNNER: frozenset({'kf-hw-quick'}),
    'kf-runner-cpu-1': frozenset({'kf-hw-quick', 'kf-fem'}),
    'kf-runner-gate-3': frozenset({'kf-hw-quick'}),
    'kf-runner-gate-4': frozenset({'kf-hw-quick'}),
}
SETUP_CALL = 'ci/setup_job_venv.sh'
# Jobs that run a stdlib script with the fetched python3 only: no venv,
# no pip (tests/test_check_skip_tokens.py).
STDLIB_JOBS = ('skip-tokens',)
FETCH_CALL = 'bash ci/fetch_python.sh'
# ci/record_qt_pins.py fails on the Qt ones; LD_PRELOAD is worse.
LOADER_VARS = (
    'LD_LIBRARY_PATH', 'LD_PRELOAD', 'QT_PLUGIN_PATH',
    'QT_QPA_PLATFORM_PLUGIN_PATH',
)
BOOTSTRAP_ENV = '${{ steps.python.outputs.python-path }}'
# Things only the laptop has. None may appear in ci.yml's shell code.
# Joined from pieces so public_export_check does not match this guard literal.
LAPTOP_HOME = '/home/' + 'aduggleby'
LAPTOP_ONLY = ('conda', 'mamba', LAPTOP_HOME, 'nvidia-smi', 'xvfb')


def _load(name: str) -> tuple[str, dict]:
    # Imported here so the module collects without PyYAML, like
    # tests/test_hardware_path_filter.py. Direct reads of CI,
    # HARDWARE, BENCHMARK, EXAMPLES_WF and PROBE so
    # tests/ci_targeted_subset.py's scan sees those workflow files.
    import yaml
    path = {
        'ci': CI, 'hardware': HARDWARE, 'benchmark': BENCHMARK,
        'examples': EXAMPLES_WF, 'probe': PROBE,
    }[name]
    text = path.read_text(encoding='utf-8')
    return text, yaml.safe_load(text)


def _labels(job_name: str, job: dict) -> list[str]:
    """The list form only. A group, a string or an expression is refused."""
    assert 'uses' not in job, (
        f'{job_name}: reusable workflow job; its runner cannot be pinned here')
    runs_on = job.get('runs-on')
    assert isinstance(runs_on, list), f'{job_name}: runs-on {runs_on!r}'
    labels = [str(label) for label in runs_on]
    assert not any('${{' in label for label in labels), (
        f'{job_name}: runs-on uses an expression {labels!r}')
    return labels


def _shell(run: str) -> str:
    """Drop whole-line ``#`` comments."""
    return '\n'.join(
        line for line in run.splitlines() if not line.lstrip().startswith('#'))


def _index(job: dict, predicate) -> int:
    for index, step in enumerate(job['steps']):
        if predicate(step):
            return index
    raise AssertionError('step not found')


def _named(job: dict, name: str) -> tuple[int, dict]:
    index = _index(job, lambda step: step.get('name') == name)
    return index, job['steps'][index]


def matches(labels, runners=None) -> set[str]:
    """Runners that carry every label; GitHub compares case-insensitively."""
    table = RUNNERS if runners is None else runners
    wanted = {str(label).lower() for label in labels}
    return {name for name, have in table.items() if wanted <= have}


def assert_runner_table(runners=None) -> None:
    """``gpu`` is the laptop's alone; ``kf-hw-quick`` never on the laptop."""
    table = RUNNERS if runners is None else runners
    for name in ('kf-runner-gpu-1', 'kf-runner-gpu2', L4_RUNNER):
        assert 'gpu' not in table[name], (
            f'{name} carries gpu: it would take hardware quarantine')
    holders = {name for name, have in table.items() if 'gpu' in have}
    assert holders == {'aduggleby'}, f'gpu on {sorted(holders)}'
    full_hosts = {name for name, have in table.items() if 'kf-hw-full' in have}
    assert full_hosts == {'kf-runner-gpu-1'}, (
        f'kf-hw-full on {sorted(full_hosts)}')
    assert set(table['kf-runner-gpu-1']) == GPU1_LABELS, (
        f"kf-runner-gpu-1 carries {sorted(table['kf-runner-gpu-1'])}; "
        f'want only {sorted(GPU1_LABELS)}')
    assert GATE_LABEL not in table['kf-runner-gpu-1']
    laptop_hosts = {name for name, have in table.items() if 'kf-laptop' in have}
    assert laptop_hosts == {'aduggleby'}, f'kf-laptop on {sorted(laptop_hosts)}'
    # The laptop (full) and its second runner (ci) must not take quick.
    assert 'kf-hw-quick' not in table['aduggleby'], (
        'aduggleby carries kf-hw-quick: quick would land on the laptop')
    for name in LAPTOP_CPU_RUNNERS:
        assert 'kf-hw-quick' not in table[name], (
            f'{name} carries kf-hw-quick: quick would share the laptop with full')
    gate = {name for name, have in table.items() if GATE_LABEL in have}
    assert gate == GATE_RUNNERS, f'{GATE_LABEL} on {sorted(gate)}'
    assert set(GATE_RUNNER_JOB_LABELS) == GATE_RUNNERS
    for name in sorted(GATE_RUNNERS):
        shared = table[name] & JOB_LABELS
        assert shared == GATE_RUNNER_JOB_LABELS[name], (
            f'{name} carries {sorted(shared)}; want '
            f'{sorted(GATE_RUNNER_JOB_LABELS[name])}')
    # cpu-1 carries the gate, quick and fem: no cloud-gpu or t4 either.
    assert set(table['kf-runner-cpu-1']) == CPU_GATE_LABELS, (
        f"kf-runner-cpu-1 carries {sorted(table['kf-runner-cpu-1'])}; "
        f'want only {sorted(CPU_GATE_LABELS)}')
    # gate-3 / gate-4: gate + quick (no cloud-gpu, t4, gpu, cpu, kf-fem).
    for name in sorted(GATE_POOL_RUNNERS):
        assert set(table[name]) == GATE_POOL_LABELS, (
            f'{name} carries {sorted(table[name])}; want only {sorted(GATE_POOL_LABELS)}')
    assert set(table[L4_RUNNER]) == L4_LABELS, (
        f'{L4_RUNNER} carries {sorted(table[L4_RUNNER])}; want only {sorted(L4_LABELS)}')
    assert set(table['kf-runner-cpu-2']) == CPU2_LABELS, (
        f"kf-runner-cpu-2 carries {sorted(table['kf-runner-cpu-2'])}; "
        f'want only {sorted(CPU2_LABELS)}')
    # kf-fem on cpu-1 only (2026-11-01).
    holders = {name for name, have in table.items() if 'kf-fem' in have}
    assert holders == FEM_RUNNERS, f'kf-fem on {sorted(holders)}'
    for name in (L4_RUNNER, 'kf-runner-gpu2', 'kf-runner-gpu-1',
                 'kf-runner-quick-5', 'aduggleby', 'kf-runner-cpu-2',
                 'kf-runner-gate-3', 'kf-runner-gate-4'):
        assert 'kf-fem' not in table[name], (
            f'{name} carries kf-fem: add it only after MOOSE is installed')
    # quick-5 carries quick's label and nothing else (no gate, gpu, cpu, ...).
    for name in sorted(QUICK_ONLY_RUNNERS):
        assert set(table[name]) == QUICK_ONLY_LABELS, (
            f'{name} carries {sorted(table[name])}; want only {sorted(QUICK_ONLY_LABELS)}')


def assert_no_gate_label(name: str, doc: dict) -> None:
    """The reverse direction: no ci.yml or hardware.yml job asks for
    ``kf-occ-gate`` (any case), whatever form its runs-on takes."""
    for job_name, job in doc['jobs'].items():
        runs_on = job.get('runs-on')
        if isinstance(runs_on, dict):
            runs_on = [runs_on.get('group', '')] + list(runs_on.get('labels') or [])
        elif not isinstance(runs_on, list):
            runs_on = [runs_on]
        text = ' '.join(str(label) for label in runs_on).lower()
        assert GATE_LABEL not in text, (
            f'{name} {job_name}: runs-on {runs_on!r} asks for {GATE_LABEL}; '
            'only the OCC tier jobs, render-benchmark.yml and '
            'render-examples.yml may')


def assert_hardware_labels(doc: dict, runners=None) -> None:
    table = RUNNERS if runners is None else runners
    assert_runner_table(table)
    jobs = doc['jobs']
    assert set(jobs) == {
        'quick', 'quick-shard', 'start-t4', 'full', 'laptop-display', 'fem', 'quarantine',
    }, sorted(jobs)
    cloud = QUICK_CLOUD_RUNNERS | QUICK_ONLY_RUNNERS
    want = {
        'quick': (QUICK_LABELS, cloud),
        'quick-shard': (QUICK_LABELS, cloud),
        'start-t4': (CI_LABELS, CPU_RUNNERS),
        'full': (FULL_LABELS, {'kf-runner-gpu-1'}),
        'laptop-display': (LAPTOP_DISPLAY_LABELS, {'aduggleby'}),
        'fem': (FEM_LABELS, FEM_RUNNERS),
        'quarantine': (QUARANTINE_LABELS, {'aduggleby'}),
    }
    for job_name, job in jobs.items():
        labels = _labels(job_name, job)
        exact, runners_wanted = want[job_name]
        got = matches(labels, table)
        assert got == runners_wanted, (
            f'hardware.yml {job_name}: {labels!r} routes to {sorted(got)}; '
            f'want {sorted(runners_wanted)}')
        assert [label.lower() for label in labels] == exact, (
            f'hardware.yml {job_name}: {labels!r}; want {exact!r}')


def assert_ci_labels(doc: dict, runners=None) -> None:
    table = RUNNERS if runners is None else runners
    jobs = doc['jobs']
    assert set(jobs) == {'secrets', 'targeted', 'skip-tokens'}, sorted(jobs)
    for job_name, job in jobs.items():
        labels = _labels(job_name, job)
        assert labels == CI_LABELS, (
            f'ci.yml {job_name}: {labels!r}; want exactly {CI_LABELS!r}')
        got = matches(labels, table)
        assert got == CPU_RUNNERS, (
            f'ci.yml {job_name}: routes to {sorted(got)}')


def assert_actionlint_labels(config: dict) -> None:
    labels = config['self-hosted-runner']['labels']
    for label in ('gpu', 'kf-hw-full', 'kf-laptop', 'kf-hw-quick', 'kf-fem',
                  'cpu', GATE_LABEL, 't4', 'l4', 'gpu-cloud'):
        assert label in labels, (label, labels)


def assert_probe_labels(doc: dict, runners=None) -> None:
    """probe.yml routes to the Google kf-hw-quick pool, never the laptop."""
    table = RUNNERS if runners is None else runners
    assert_runner_table(table)
    jobs = doc['jobs']
    assert set(jobs) == {'probe'}, sorted(jobs)
    cloud = QUICK_CLOUD_RUNNERS | QUICK_ONLY_RUNNERS
    for job_name, job in jobs.items():
        labels = _labels(job_name, job)
        got = matches(labels, table)
        assert got == cloud, (
            f'probe.yml {job_name}: {labels!r} routes to {sorted(got)}; '
            f'want {sorted(cloud)}')
        assert [label.lower() for label in labels] == PROBE_LABELS, (
            f'probe.yml {job_name}: {labels!r}; want {PROBE_LABELS!r}')
        for laptop in ('aduggleby', 'aduggleby-cpu-2'):
            assert laptop not in got, laptop
        assert 'kf-laptop' not in {label.lower() for label in labels}


def assert_benchmark_labels(doc: dict, runners=None) -> None:
    """render-benchmark.yml routes to kf-runner-gpu2 only."""
    table = RUNNERS if runners is None else runners
    assert_runner_table(table)
    jobs = doc['jobs']
    assert len(jobs) == 1, sorted(jobs)
    for job_name, job in jobs.items():
        labels = _labels(job_name, job)
        got = matches(labels, table)
        assert got == {GATE_RUNNER}, (
            f'render-benchmark.yml {job_name}: {labels!r} routes to '
            f'{sorted(got)}; want [{GATE_RUNNER!r}]')
        assert [label.lower() for label in labels] == BENCHMARK_LABELS, (
            f'render-benchmark.yml {job_name}: {labels!r}; '
            f'want {BENCHMARK_LABELS!r}')
        assert 'kf-runner-cpu-1' not in got
        for name in ('aduggleby', 'kf-runner-gpu-1',
                     'aduggleby-cpu-2', 'kf-runner-cpu-2'):
            assert name not in got, name


def _assert_fetch_python(job_name: str, job: dict) -> None:
    py_at = _index(
        job, lambda step: str(step.get('run', '')).strip() == FETCH_CALL)
    step = job['steps'][py_at]
    assert step.get('id') == 'python', job_name
    assert 'uses' not in step and 'env' not in step, job_name
    if job_name in STDLIB_JOBS:
        for other in job['steps']:
            code = _shell(str(other.get('run', '')))
            assert SETUP_CALL not in code and '-m pip' not in code, (
                f'{job_name}: stdlib job installs something')
        use_at = _index(
            job, lambda step: '/kf-python/bin/python3' in str(step.get('run', '')))
        assert py_at < use_at, job_name
        return
    setup_at = _index(
        job, lambda step: SETUP_CALL in str(step.get('run', '')))
    assert py_at < setup_at, job_name
    env = job['steps'][setup_at].get('env') or {}
    assert env.get('KF_BOOTSTRAP_PYTHON') == BOOTSTRAP_ENV, job_name


def assert_no_loader_env(name: str, doc: dict) -> None:
    """Nothing in the workflow sets a loader variable or runs setup-python."""
    envs = [('workflow env', doc.get('env'))]
    for job_name, job in doc['jobs'].items():
        envs.append((f'{job_name} env', job.get('env')))
        for step in job.get('steps') or []:
            where = f'{job_name} step {step.get("name") or step.get("uses")}'
            assert not str(step.get('uses', '')).startswith(
                'actions/setup-python@'), (
                f'{name} {where}: setup-python exports LD_LIBRARY_PATH on '
                'self-hosted runners; use ci/fetch_python.sh')
            envs.append((where, step.get('env')))
            code = _shell(str(step.get('run', '')))
            for var in LOADER_VARS:
                assert var not in code, f'{name} {where}: {var} in run'
    for where, env in envs:
        for var in LOADER_VARS:
            assert var not in (env or {}), f'{name} {where}: sets {var}'


def assert_fetch_script(text: str) -> None:
    """Pinned, verified, relocatable; loud on a missing tool."""
    code = _shell(text)
    assert re.search(r"^PY_VERSION='3\.12\.\d+'$", code, re.M), 'PY_VERSION'
    assert re.search(r"^PBS_RELEASE='\d{8}'$", code, re.M), 'PBS_RELEASE'
    assert re.search(r"^PBS_SHA256='[0-9a-f]{64}'$", code, re.M), 'PBS_SHA256'
    for needle in (
        'x86_64-unknown-linux-gnu-install_only',
        'https://github.com/astral-sh/python-build-standalone/releases/download/',
        'curl -fsSLo "$archive" "$url"',
        'echo "${PBS_SHA256}  ${archive}" | sha256sum -c -',
        'echo "python-path=$python_path" >> "$GITHUB_OUTPUT"',
        'dest="$RUNNER_TEMP/kf-python"',
        'KF_TOOL_CACHE',
        'python-${PBS_SHA256}.tar.gz',
        'mv -f "$tmp" "$cached"',
    ):
        assert needle in code, needle
    # Every run of the fetched interpreter is with LD_LIBRARY_PATH removed.
    runs = code.count('"$python_path" -c')
    clean = code.count('env -u LD_LIBRARY_PATH "$python_path" -c')
    assert runs >= 1 and runs == clean, (runs, clean)
    for var in LOADER_VARS:
        assert not re.search(rf'(^|[\s;])(export\s+)?{var}=', code, re.M), var
    _assert_loud('fetch_python.sh', text, 'command -v "$tool"',
                 runner='$runner')


def _assert_loud(job_name: str, run: str, *needles: str,
                 runner: str = '$RUNNER_NAME') -> None:
    """Every ``if`` branch prints ``::error::`` naming the runner, then exits 1."""
    code = _shell(run)
    for needle in needles:
        assert needle in code, f'{job_name}: {needle!r} missing'
    for soft in ('|| true', '|| :', '::warning::'):
        assert soft not in code, f'{job_name}: {soft!r}'
    lines = [line.strip() for line in code.splitlines() if line.strip()]
    branches = [i for i, line in enumerate(lines) if line.endswith('; then')]
    assert branches, f'{job_name}: no check'
    for i in branches:
        error, leave = lines[i + 1:i + 3]
        assert error.startswith('echo "::error::'), f'{job_name}: {error!r}'
        assert runner in error, f'{job_name}: {error!r}'
        assert leave == 'exit 1', f'{job_name}: {leave!r}'


def _python_sha() -> str:
    match = re.search(
        r"^PBS_SHA256='([0-9a-f]{64})'$", FETCH.read_text(encoding='utf-8'), re.M)
    assert match, 'PBS_SHA256'
    return match.group(1)


def _assert_hosted_tool_cache(job_name: str, job: dict, *, gitleaks: bool = False) -> None:
    cache_at, cache = _named(job, 'Cache pinned tool tarballs')
    py_at = _index(
        job, lambda step: str(step.get('run', '')).strip() == FETCH_CALL)
    assert cache_at < py_at, job_name
    assert cache.get('if') == "runner.environment == 'github-hosted'", job_name
    assert str(cache.get('uses', '')).startswith('actions/cache@'), job_name
    with_ = cache.get('with') or {}
    assert with_.get('path') == '${{ runner.tool_cache }}/kenforma', job_name
    key = str(with_.get('key', ''))
    assert _python_sha() in key, (job_name, key)
    if gitleaks:
        assert '${{ env.GITLEAKS_SHA256 }}' in key, key
    else:
        assert 'GITLEAKS' not in key, key


def assert_ci_installs(doc: dict, setup: str) -> None:
    """Each dependency is installed in the job or checked loudly."""
    assert_no_loader_env('ci.yml', doc)
    for job_name, job in doc['jobs'].items():
        _assert_fetch_python(job_name, job)
        _assert_hosted_tool_cache(job_name, job, gitleaks=(job_name == 'secrets'))
        for step in job['steps']:
            code = _shell(str(step.get('run', '')))
            for needle in LAPTOP_ONLY:
                assert needle not in code, (
                    f'ci.yml {job_name} step {step.get("name")}: {needle}')

    secrets = doc['jobs']['secrets']
    env = secrets.get('env') or {}
    assert re.fullmatch(r'\d+\.\d+\.\d+', str(env.get('GITLEAKS_VERSION'))), env
    assert re.fullmatch(r'[0-9a-f]{64}', str(env.get('GITLEAKS_SHA256'))), env
    git_at, git = _named(secrets, 'Require git history')
    install_at, install = _named(secrets, 'Install gitleaks')
    assert str(install.get('run', '')).strip() == 'bash ci/install_gitleaks.sh'
    gitleaks = (REPO_ROOT / 'ci' / 'install_gitleaks.sh').read_text(encoding='utf-8')
    assert 'sha256sum -c' in gitleaks
    assert 'GITLEAKS_SHA256' in gitleaks
    assert 'deleted partial file, retrying once' in gitleaks
    assert 'mv -f "$tmp" "$cached"' in gitleaks
    scan_at, _scan = _named(secrets, 'Scan the full history')
    assert git_at < install_at < scan_at
    _assert_loud('secrets', git['run'], 'command -v git',
                 'is-shallow-repository')

    targeted = doc['jobs']['targeted']
    install_at, _install = _named(
        targeted, 'Install kenforma and the test tools')
    libs_at, libs = _named(targeted, 'Require Qt system libraries')
    require_at, _require = _named(targeted, 'Require PyQt6.QtWidgets')
    subset_at, subset = _named(targeted, 'Targeted subset')
    assert install_at < libs_at < require_at < subset_at
    _assert_loud('targeted', libs['run'], 'ldd', '=> not found',
                 'libqoffscreen.so')
    assert (subset.get('env') or {}).get('QT_QPA_PLATFORM') == 'offscreen'
    assert 'DISPLAY' not in (subset.get('env') or {})

    code = _shell(setup)
    assert 'if [[ -n "${KF_BOOTSTRAP_PYTHON:-}" ]]; then' in code
    assert 'is not executable on runner ${RUNNER_NAME:-unknown}' in code
    assert 'conda not on PATH on runner ${RUNNER_NAME:-unknown}' in code
    assert 'if [[ -z "${KF_BOOTSTRAP_PYTHON:-}" && -d "$conda_site" ]]' in code


def test_full_asks_for_the_laptop_and_quick_for_the_kf_hw_quick_runners():
    text, doc = _load('hardware')
    assert text.count('runs-on:') == len(doc['jobs'])
    assert_hardware_labels(doc)


def test_ci_jobs_ask_for_the_cpu_label():
    text, doc = _load('ci')
    assert text.count('runs-on:') == len(doc['jobs'])
    assert_ci_labels(doc)


def test_ci_installs_or_checks_what_the_laptop_used_to_provide():
    _, doc = _load('ci')
    assert_ci_installs(doc, SETUP.read_text(encoding='utf-8'))


def test_no_workflow_sets_a_loader_variable():
    for name in ('ci', 'hardware', 'probe'):
        _, doc = _load(name)
        assert_no_loader_env(f'{name}.yml', doc)


def test_the_python_fetch_is_pinned_and_relocatable():
    assert_fetch_script(FETCH.read_text(encoding='utf-8'))


@pytest.mark.skipif(sys.platform != 'linux', reason='bash runner script')
def test_fetch_script_fails_loudly_without_curl(tmp_path):
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    uname = subprocess.run(
        ['bash', '-c', 'command -v uname'], capture_output=True, text=True,
        check=True).stdout.strip()
    (bin_dir / 'uname').symlink_to(uname)
    bash = subprocess.run(
        ['bash', '-c', 'command -v bash'], capture_output=True, text=True,
        check=True).stdout.strip()
    result = subprocess.run(
        [bash, str(FETCH)], capture_output=True, text=True, timeout=60,
        check=False, env={
            'PATH': str(bin_dir), 'RUNNER_TEMP': str(tmp_path),
            'GITHUB_OUTPUT': str(tmp_path / 'out'),
            'RUNNER_NAME': 'kf-runner-cpu-1',
        })
    if 'x86_64' not in subprocess.run(
            [uname, '-m'], capture_output=True, text=True).stdout:
        pytest.skip('not an x86_64 machine')
    assert result.returncode == 1, result
    assert ('::error::curl is not on PATH on runner kf-runner-cpu-1'
            in result.stdout)
    assert not (tmp_path / 'out').exists()
    assert not (tmp_path / 'kf-python').exists()


def test_actionlint_knows_the_custom_labels():
    import yaml
    config = yaml.safe_load(ACTIONLINT.read_text(encoding='utf-8'))
    assert_actionlint_labels(config)


def test_no_ci_or_hardware_job_asks_for_the_gate_label():
    for name in ('ci', 'hardware', 'probe'):
        text, doc = _load(name)
        assert_no_gate_label(f'{name}.yml', doc)
        assert GATE_LABEL not in text.lower(), f'{name}.yml names {GATE_LABEL}'


def test_labels_are_matched_case_insensitively():
    # The exact quick set is pinned in assert_hardware_labels.
    assert matches(['self-hosted', 'Linux', 'KF-HW-QUICK']) == matches(QUICK_LABELS)
    assert len(matches(QUICK_LABELS)) >= 3
    assert matches(['Self-Hosted', 'linux', 'GPU']) == {'aduggleby'}
    assert matches(['self-hosted', 'Linux', 'KF-FEM']) == matches(FEM_LABELS)
    assert matches(FEM_LABELS) == FEM_RUNNERS


def test_the_runner_table_names_each_runner_exactly():
    assert set(RUNNERS) == {
        'aduggleby', 'kf-runner-gpu-1', 'kf-runner-gpu2', 'kf-runner-l4-1',
        'aduggleby-cpu-2', 'kf-runner-cpu-2', 'kf-runner-cpu-1',
        'kf-runner-gate-3', 'kf-runner-gate-4', 'kf-runner-quick-5'}
    assert_runner_table()


def test_ci_labels_reach_gpu_1_and_the_cpu_runners():
    assert matches(CI_LABELS) == CPU_RUNNERS
    assert CPU_RUNNERS == {
        'aduggleby-cpu-2', 'kf-runner-cpu-2', 'kf-runner-gpu-1'}
    assert 'kf-runner-gpu-1' in matches(CI_LABELS)
    assert 'gpu' not in RUNNERS['kf-runner-gpu-1']
    assert 'kf-fem' not in RUNNERS['kf-runner-gpu-1']
    assert GATE_LABEL not in RUNNERS['kf-runner-gpu-1']
    assert set(RUNNERS['kf-runner-gpu-1']) == GPU1_LABELS


def test_only_quick_and_the_gate_reach_kf_runner_cpu_1():
    for labels in (FULL_LABELS, CI_LABELS):
        assert 'kf-runner-cpu-1' not in matches(labels), labels
    assert 'kf-runner-cpu-1' in matches(QUICK_LABELS)
    assert 'kf-runner-cpu-1' in matches(FEM_LABELS)
    # gpu2 is dual-role (Lead 2 GO 2026-09-29 10:46 CT): quick reaches it too.
    assert 'kf-runner-gpu2' in matches(QUICK_LABELS)
    assert 'kf-runner-gpu2' not in matches(FEM_LABELS)
    assert matches(['self-hosted', 'linux', GATE_LABEL]) == GATE_RUNNERS


def test_render_benchmark_routes_only_to_gpu2():
    text, doc = _load('benchmark')
    assert text.count('runs-on:') == len(doc['jobs'])
    assert_benchmark_labels(doc)
    assert matches(BENCHMARK_LABELS) == {GATE_RUNNER}


def test_render_examples_routes_only_to_gpu2():
    text, doc = _load('examples')
    assert text.count('runs-on:') == len(doc['jobs'])
    assert_benchmark_labels(doc)
    assert matches(BENCHMARK_LABELS) == {GATE_RUNNER}


def test_probe_routes_to_the_google_quick_pool_not_the_laptop():
    text, doc = _load('probe')
    assert text.count('runs-on:') == len(doc['jobs'])
    assert_probe_labels(doc)
    assert matches(PROBE_LABELS) == QUICK_CLOUD_RUNNERS | QUICK_ONLY_RUNNERS
    assert not LAPTOP_CPU_RUNNERS & matches(PROBE_LABELS)
    assert 'aduggleby' not in matches(PROBE_LABELS)


def test_only_quick_reaches_kf_runner_quick_5():
    assert QUICK_ONLY_RUNNERS == {'kf-runner-quick-5'}
    for labels in (FULL_LABELS, CI_LABELS, FEM_LABELS,
                   ['self-hosted', 'linux', GATE_LABEL]):
        assert not QUICK_ONLY_RUNNERS & matches(labels), labels
    assert QUICK_ONLY_RUNNERS <= matches(QUICK_LABELS)
    assert QUICK_ONLY_RUNNERS <= matches(['self-hosted', 'Linux', 'KF-HW-QUICK'])


def test_only_the_gate_reaches_kf_runner_gate_3_and_4():
    assert GATE_POOL_RUNNERS == {'kf-runner-gate-3', 'kf-runner-gate-4'}
    # Dual-role 2026-11-01: gate + quick; never full, fem or ci.
    assert GATE_POOL_RUNNERS <= matches(QUICK_LABELS)
    assert not GATE_POOL_RUNNERS & matches(FULL_LABELS)
    assert not GATE_POOL_RUNNERS & matches(CI_LABELS)
    assert not GATE_POOL_RUNNERS & matches(FEM_LABELS)
    assert GATE_POOL_RUNNERS <= matches(['self-hosted', 'linux', GATE_LABEL])
    assert matches(['self-hosted', 'linux', GATE_LABEL]) == {
        'kf-runner-gpu2', 'kf-runner-cpu-1', 'kf-runner-gate-3', 'kf-runner-gate-4'}


def test_l4_1_takes_quick_not_fem_full_or_the_gate():
    assert L4_RUNNER in matches(QUICK_LABELS)
    assert L4_RUNNER not in matches(FEM_LABELS)
    assert L4_RUNNER not in matches(FULL_LABELS)
    assert L4_RUNNER not in matches(CI_LABELS)
    assert L4_RUNNER not in matches(['self-hosted', 'linux', GATE_LABEL])
    assert 'gpu' not in RUNNERS[L4_RUNNER]
    assert 'kf-fem' not in RUNNERS[L4_RUNNER]
    assert set(RUNNERS[L4_RUNNER]) == L4_LABELS


def test_fem_reaches_only_moose_runners():
    assert matches(FEM_LABELS) == FEM_RUNNERS
    assert FEM_RUNNERS == {'kf-runner-cpu-1'}
    for name in (L4_RUNNER, 'kf-runner-gpu2', 'kf-runner-gpu-1',
                 'kf-runner-quick-5', 'aduggleby', 'aduggleby-cpu-2',
                 'kf-runner-cpu-2', 'kf-runner-gate-3', 'kf-runner-gate-4'):
        assert name not in FEM_RUNNERS, name
        assert name not in matches(FEM_LABELS), name


def _run_setup(tmp_path: Path, **env: str) -> subprocess.CompletedProcess:
    base = {
        'PATH': '/usr/bin:/bin',
        'HOME': str(tmp_path),
        'RUNNER_TEMP': str(tmp_path),
        'GITHUB_PATH': str(tmp_path / 'github_path'),
        'RUNNER_NAME': 'kf-runner-cpu-1',
    }
    base.update(env)
    return subprocess.run(
        ['bash', str(SETUP), 'pytest'], env=base, capture_output=True,
        text=True, timeout=60, check=False)


@pytest.mark.skipif(sys.platform != 'linux', reason='bash runner script')
def test_setup_script_fails_loudly_without_its_interpreter(tmp_path):
    missing = str(tmp_path / 'no-such-python')
    result = _run_setup(tmp_path, KF_BOOTSTRAP_PYTHON=missing)
    assert result.returncode == 1, result
    assert (f'::error::KF_BOOTSTRAP_PYTHON={missing} is not executable '
            'on runner kf-runner-cpu-1') in result.stdout
    assert not (tmp_path / 'kf-venv').exists()


@pytest.mark.skipif(sys.platform != 'linux', reason='bash runner script')
def test_setup_script_fails_loudly_without_conda(tmp_path):
    empty = tmp_path / 'bin'
    empty.mkdir()
    bash_dir = os.path.dirname(subprocess.run(
        ['bash', '-c', 'command -v dirname'], capture_output=True,
        text=True, check=True).stdout.strip())
    path = f'{empty}:{bash_dir}'
    if os.access(os.path.join(bash_dir, 'conda'), os.X_OK):
        pytest.skip('conda sits beside dirname on this machine')
    result = _run_setup(tmp_path, PATH=path)
    assert result.returncode == 1, result
    assert ('::error::conda not on PATH on runner kf-runner-cpu-1'
            in result.stdout)
    assert not (tmp_path / 'kf-venv').exists()


def test_each_mutant_fails_the_pins():
    """One mutant per property. A survivor means the check is decorative."""
    _, hardware = _load('hardware')
    _, ci = _load('ci')
    setup = SETUP.read_text(encoding='utf-8')

    def dies(check, doc, mutate) -> None:
        trial = copy.deepcopy(doc)
        mutate(trial)
        try:
            check(trial)
        except (AssertionError, KeyError, TypeError):
            return
        raise AssertionError('mutant survived')

    def job(name):
        def get(trial):
            return trial['jobs'][name]
        return get

    def runs_on(name, value):
        return lambda trial: job(name)(trial).__setitem__('runs-on', value)

    def step(job_name, predicate):
        def get(trial):
            steps = job(job_name)(trial)['steps']
            return steps[_index({'steps': steps}, predicate)]
        return get

    def named(job_name, name):
        return step(job_name, lambda s: s.get('name') == name)

    def drop(job_name, name):
        def mutate(trial):
            steps = job(job_name)(trial)['steps']
            steps.pop(_index({'steps': steps}, lambda s: s.get('name') == name))
        return mutate

    def fetch_python(job_name):
        return step(
            job_name, lambda s: str(s.get('run', '')).strip() == FETCH_CALL)

    def edit_run(get, old, new):
        def mutate(trial):
            target = get(trial)
            assert old in target['run'], old
            target['run'] = target['run'].replace(old, new)
        return mutate

    hw = assert_hardware_labels
    # Design section 5.1, mutants 1-3: full could leave the laptop.
    for labels in (
        QUICK_LABELS,
        ['self-hosted', 'linux'],
        ['self-hosted', 'linux', 'X64'],
        ['self-hosted'],
        ['self-hosted', 'linux', 'cloud-gpu'],
        ['self-hosted', 'linux', 't4'],
        ['self-hosted', 'linux', 'gpu'],
        QUARANTINE_LABELS,
    ):
        dies(hw, hardware, runs_on('full', labels))
    # 5-8: quick loses the T4 or the laptop, or gains the cpu runners.
    for labels in (
        FULL_LABELS,
        FEM_LABELS,
        ['self-hosted', 'linux', 'cloud-gpu'],
        ['self-hosted', 'linux', 't4'],
        ['self-hosted', 'linux', 'kf-hw-quick', 'gpu'],
        ['self-hosted', 'linux'],
    ):
        dies(hw, hardware, runs_on('quick', labels))
    # fem asks for kf-fem, not kf-hw-quick or gpu.
    for labels in (
        QUICK_LABELS,
        FULL_LABELS,
        CI_LABELS,
        ['self-hosted', 'linux'],
        ['self-hosted', 'linux', 'kf-fem', 'gpu'],
        ['self-hosted', 'linux', 'kf-hw-quick', 'kf-fem'],
    ):
        dies(hw, hardware, runs_on('fem', labels))

    # 4, 9, 10: the runner table drifts (4 is the live state on 2026-09-27).
    def table_dies(name, change):
        table = {k: set(v) for k, v in RUNNERS.items()}
        change(table[name])
        try:
            assert_hardware_labels(hardware, table)
        except AssertionError:
            return
        raise AssertionError(f'runner table mutant survived: {name}')
    table_dies('kf-runner-gpu-1', lambda labels: labels.add('gpu'))
    table_dies('kf-runner-gpu-1', lambda labels: labels.discard('kf-hw-full'))
    table_dies('kf-runner-gpu-1', lambda labels: labels.discard('cpu'))
    table_dies('aduggleby', lambda labels: labels.add('kf-hw-full'))
    table_dies('aduggleby', lambda labels: labels.discard('kf-laptop'))
    table_dies('kf-runner-gpu2', lambda labels: labels.add('kf-hw-full'))
    table_dies('kf-runner-gpu2', lambda labels: labels.add('gpu'))
    table_dies(L4_RUNNER, lambda labels: labels.add('gpu'))
    table_dies('aduggleby', lambda labels: labels.add('kf-hw-quick'))
    table_dies('aduggleby', lambda labels: labels.add('kf-fem'))
    table_dies('aduggleby-cpu-2', lambda labels: labels.add('kf-hw-quick'))
    table_dies('kf-runner-cpu-2', lambda labels: labels.discard('kf-hw-quick'))
    table_dies('kf-runner-cpu-2', lambda labels: labels.add('kf-fem'))
    table_dies('aduggleby', lambda labels: labels.discard('gpu'))
    table_dies(L4_RUNNER, lambda labels: labels.add('kf-fem'))
    table_dies('kf-runner-gpu-1', lambda labels: labels.add('kf-fem'))
    table_dies('kf-runner-gpu2', lambda labels: labels.add('kf-fem'))
    table_dies(L4_RUNNER, lambda labels: labels.discard('kf-hw-quick'))
    table_dies(L4_RUNNER, lambda labels: labels.discard('l4'))
    table_dies(L4_RUNNER, lambda labels: labels.discard('gpu-cloud'))
    # GPU seat 4: kf-occ-gate on gpu2 and cpu-1 only.
    table_dies('kf-runner-gpu-1', lambda labels: labels.add(GATE_LABEL))
    table_dies('aduggleby', lambda labels: labels.add(GATE_LABEL))
    table_dies('kf-runner-cpu-2', lambda labels: labels.add(GATE_LABEL))
    table_dies('kf-runner-gpu2', lambda labels: labels.discard(GATE_LABEL))
    # gpu2 dual-role (Lead 2 GO 2026-09-29 10:46 CT): it loses quick's label, or either
    # label, or both.
    table_dies('kf-runner-gpu2', lambda labels: labels.discard('kf-hw-quick'))
    table_dies('kf-runner-gpu2', lambda labels: labels.difference_update(
        {GATE_LABEL, 'kf-hw-quick'}))
    table_dies('kf-runner-cpu-1', lambda labels: labels.discard(GATE_LABEL))
    # A job label a gate runner may not carry (gpu2: none; cpu-1: all
    # but quick's), or cpu-1 losing quick's label (Lead 2, 14:08 CT).
    for name in sorted(GATE_RUNNERS):
        for label in sorted(JOB_LABELS - GATE_RUNNER_JOB_LABELS[name]):
            table_dies(name, lambda labels, label=label: labels.add(label))
    table_dies('kf-runner-cpu-1', lambda labels: labels.discard('kf-hw-quick'))
    table_dies('kf-runner-cpu-1', lambda labels: labels.discard('kf-fem'))
    table_dies('kf-runner-gpu-1', lambda labels: labels.discard('kf-hw-quick'))
    # cpu-1 carries only the gate and quick: a cloud-gpu or t4 label on it.
    for label in ('cloud-gpu', 't4'):
        table_dies('kf-runner-cpu-1', lambda labels, label=label: labels.add(label))
    # gate-3 / gate-4 (dual-role 2026-11-01): each loses the gate or
    # quick label, gains a forbidden label, or drops out of the table.
    for name in sorted(GATE_POOL_RUNNERS):
        table_dies(name, lambda labels: labels.discard(GATE_LABEL))
        table_dies(name, lambda labels: labels.discard('kf-hw-quick'))
        for label in ('cloud-gpu', 't4', 'gpu', 'cpu', 'kf-occ-gate-staging',
                      'l4', 'kf-fem'):
            table_dies(name, lambda labels, label=label: labels.add(label))
        table = {k: set(v) for k, v in RUNNERS.items() if k != name}
        try:
            assert_hardware_labels(hardware, table)
        except (AssertionError, KeyError):
            pass
        else:
            raise AssertionError(f'runner table mutant survived: {name} removed')
    # l4-1 drops out of the table.
    table = {k: set(v) for k, v in RUNNERS.items() if k != L4_RUNNER}
    try:
        assert_hardware_labels(hardware, table)
    except (AssertionError, KeyError):
        pass
    else:
        raise AssertionError(f'runner table mutant survived: {L4_RUNNER} removed')
    # quick-5 (Lead 2 GO 2026-09-29 10:46 CT): loses quick's label, gains the gate or any
    # other label, or drops out of the table.
    for name in sorted(QUICK_ONLY_RUNNERS):
        table_dies(name, lambda labels: labels.discard('kf-hw-quick'))
        for label in (GATE_LABEL, 'gpu', 'cpu', 'cloud-gpu', 't4', 'kf-hwq-staging',
                      'kf-fem'):
            table_dies(name, lambda labels, label=label: labels.add(label))
        table = {k: set(v) for k, v in RUNNERS.items() if k != name}
        try:
            assert_hardware_labels(hardware, table)
        except (AssertionError, KeyError):
            pass
        else:
            raise AssertionError(f'runner table mutant survived: {name} removed')

    # The reverse direction: a ci.yml or hardware.yml job asks for the gate.
    for wf_name, wf in (('hardware.yml', hardware), ('ci.yml', ci)):
        def gate_check(trial, n=wf_name):
            assert_no_gate_label(n, trial)
        for name in wf['jobs']:
            for value in (
                ['self-hosted', 'linux', GATE_LABEL],
                ['self-hosted', 'linux', 'KF-OCC-GATE'],
                ['self-hosted', 'linux', 'kf-hw-quick', GATE_LABEL],
                f'self-hosted, {GATE_LABEL}',
                {'group': 'gpu', 'labels': ['self-hosted', GATE_LABEL]},
            ):
                dies(gate_check, wf, runs_on(name, value))

    # 11: a third hardware job. 12: forms that cannot be pinned.
    dies(hw, hardware, lambda t: t['jobs'].__setitem__(
        'extra', copy.deepcopy(t['jobs']['quick'])))
    for name in hardware['jobs']:
        if name != 'start-t4':
            dies(hw, hardware, runs_on(name, ['self-hosted', 'linux', 'cpu']))
        else:
            dies(hw, hardware, runs_on(name, FULL_LABELS))
            dies(hw, hardware, runs_on(name, QUICK_LABELS))
        dies(hw, hardware, runs_on(name, 'self-hosted, linux, gpu'))
        dies(hw, hardware, runs_on(
            name, {'group': 'laptop', 'labels': FULL_LABELS}))
        dies(hw, hardware, runs_on(name, ['self-hosted', '${{ matrix.os }}']))
    dies(hw, hardware, lambda t: t['jobs'].__setitem__(
        'reuse', {'uses': './.github/workflows/other.yml'}))

    # Positive control: labels are case-insensitive, so this passes.
    upper = copy.deepcopy(hardware)
    upper['jobs']['quick']['runs-on'] = ['self-hosted', 'Linux', 'KF-HW-QUICK']
    upper['jobs']['fem']['runs-on'] = ['self-hosted', 'Linux', 'KF-FEM']
    assert_hardware_labels(upper)

    # 13: actionlint forgets the new label.
    import yaml
    config = yaml.safe_load(ACTIONLINT.read_text(encoding='utf-8'))
    dies(assert_actionlint_labels, config, lambda c: c[
        'self-hosted-runner']['labels'].remove('kf-hw-quick'))
    dies(assert_actionlint_labels, config, lambda c: c[
        'self-hosted-runner']['labels'].remove(GATE_LABEL))
    dies(assert_actionlint_labels, config, lambda c: c[
        'self-hosted-runner']['labels'].remove('t4'))
    dies(assert_actionlint_labels, config, lambda c: c[
        'self-hosted-runner']['labels'].remove('l4'))
    dies(assert_actionlint_labels, config, lambda c: c[
        'self-hosted-runner']['labels'].remove('gpu-cloud'))
    dies(assert_actionlint_labels, config, lambda c: c[
        'self-hosted-runner']['labels'].remove('kf-fem'))
    dies(assert_actionlint_labels, config, lambda c: c[
        'self-hosted-runner']['labels'].remove('kf-hw-full'))
    dies(assert_actionlint_labels, config, lambda c: c[
        'self-hosted-runner']['labels'].remove('kf-laptop'))

    # render-benchmark.yml / render-examples.yml: drop t4 and it can land on cpu-1.
    for wf_key in ('benchmark', 'examples'):
        _, gpu2_wf = _load(wf_key)
        bench = assert_benchmark_labels
        for labels in (
            ['self-hosted', 'linux', GATE_LABEL],
            ['self-hosted', 'linux', 'cloud-gpu', GATE_LABEL],
            QUICK_LABELS,
            FULL_LABELS,
            CI_LABELS,
            ['self-hosted', 'linux', 't4'],
        ):
            dies(bench, gpu2_wf, runs_on(next(iter(gpu2_wf['jobs'])), labels))

    _, probe = _load('probe')
    probe_pin = assert_probe_labels
    for labels in (
        CI_LABELS,
        FULL_LABELS,
        LAPTOP_DISPLAY_LABELS,
        QUARANTINE_LABELS,
        FEM_LABELS,
        ['self-hosted', 'linux', GATE_LABEL],
        ['self-hosted', 'linux'],
        ['self-hosted', 'linux', 'cpu', 'gpu'],
    ):
        dies(probe_pin, probe, runs_on('probe', labels))
    dies(probe_pin, probe, lambda t: t['jobs'].__setitem__(
        'extra', copy.deepcopy(t['jobs']['probe'])))

    ci_labels = assert_ci_labels
    for name in ci['jobs']:
        dies(ci_labels, ci, runs_on(name, FULL_LABELS))
        dies(ci_labels, ci, runs_on(name, QUICK_LABELS))
        dies(ci_labels, ci, runs_on(name, FEM_LABELS))
        dies(ci_labels, ci, runs_on(name, ['self-hosted', 'linux']))
        dies(ci_labels, ci, runs_on(name, ['self-hosted', 'linux', 'cpu', 'gpu']))
        dies(ci_labels, ci, runs_on(name, ['self-hosted', 'linux', 'X64']))
        dies(ci_labels, ci, runs_on(name, ['self-hosted']))
        dies(ci_labels, ci, runs_on(name, 'self-hosted'))
    dies(ci_labels, ci, lambda t: t['jobs'].__setitem__(
        'extra', {'runs-on': ['self-hosted', 'linux', 'gpu'], 'steps': []}))

    def installs(trial):
        assert_ci_installs(trial, setup)

    setup_python = {
        'name': 'Set up Python', 'id': 'python',
        'uses': 'actions/setup-python@v6',
        'with': {'python-version': '3.12.14', 'update-environment': False},
    }
    for name in STDLIB_JOBS:
        dies(installs, ci, lambda t, n=name: job(n)(t)['steps'].insert(
            2, {'name': 'venv', 'shell': 'bash', 'run': 'bash ci/setup_job_venv.sh pytest',
                'env': {'KF_BOOTSTRAP_PYTHON': BOOTSTRAP_ENV}}))
        dies(installs, ci, lambda t, n=name: job(n)(t)['steps'].insert(
            2, {'name': 'pip', 'run': '"$RUNNER_TEMP/kf-python/bin/python3" -m pip install x'}))
    for name in ci['jobs']:
        dies(installs, ci, lambda t, n=name: job(n)(t)['steps'].remove(
            fetch_python(n)(t)))
        dies(installs, ci, lambda t, n=name: fetch_python(n)(t).pop('id'))
        if name not in STDLIB_JOBS:
            dies(installs, ci, lambda t, n=name: step(
                n, lambda s: SETUP_CALL in str(s.get('run', '')))(t).pop('env'))

        def swap_in_setup_python(trial, n=name):
            steps = job(n)(trial)['steps']
            at = _index({'steps': steps},
                        lambda s: str(s.get('run', '')).strip() == FETCH_CALL)
            steps[at] = copy.deepcopy(setup_python)
        dies(installs, ci, swap_in_setup_python)

        def move_python_last(trial, n=name):
            steps = job(n)(trial)['steps']
            steps.append(steps.pop(_index(
                {'steps': steps},
                lambda s: str(s.get('run', '')).strip() == FETCH_CALL)))
        dies(installs, ci, move_python_last)

        def step_env(trial, n=name):
            needle = '/kf-python/bin/python3' if n in STDLIB_JOBS else SETUP_CALL
            target = step(n, lambda s: needle in str(s.get('run', '')))(trial)
            target['env']['LD_LIBRARY_PATH'] = '/opt/x/lib'
        dies(installs, ci, step_env)
        dies(installs, ci, lambda t, n=name: job(n)(t)['env'].__setitem__(
            'LD_LIBRARY_PATH', '/opt/x/lib'))
        dies(installs, ci, lambda t, n=name: job(n)(t)['env'].__setitem__(
            'LD_PRELOAD', '/opt/x/lib/libfoo.so'))

    dies(installs, ci, lambda t: t['env'].__setitem__(
        'LD_LIBRARY_PATH', '/opt/x/lib'))
    dies(installs, ci, edit_run(
        named('targeted', 'Targeted subset'), 'list_status=0',
        'export LD_LIBRARY_PATH=/opt/x/lib\nlist_status=0'))
    dies(installs, ci, edit_run(
        named('secrets', 'Require git history'), 'if ! command',
        'echo "LD_LIBRARY_PATH=/opt/x/lib" >> "$GITHUB_ENV"\nif ! command'))

    def loaders(trial):
        assert_no_loader_env('hardware.yml', trial)
    for name in hardware['jobs']:
        dies(loaders, hardware, lambda t, n=name: job(n)(t)['steps'].insert(
            1, copy.deepcopy(setup_python)))
        dies(loaders, hardware, lambda t, n=name: job(n)(t)['env'].__setitem__(
            'LD_LIBRARY_PATH', '/opt/x/lib'))

    fetch = FETCH.read_text(encoding='utf-8')

    def fetch_dies(old, new):
        assert old in fetch, old
        mutant = fetch.replace(old, new, 1)
        try:
            assert_fetch_script(mutant)
        except AssertionError:
            return
        raise AssertionError(f'fetch mutant survived: {old!r}')

    fetch_dies("PY_VERSION='3.12.14'", "PY_VERSION='3.12'")
    fetch_dies("PBS_SHA256='", "PBS_SHA256='x")
    fetch_dies('| sha256sum -c -', '| cat')
    fetch_dies('curl -fsSLo', 'curl -sSLo')
    fetch_dies('env -u LD_LIBRARY_PATH "$python_path" -c',
               '"$python_path" -c')
    fetch_dies('set -euo pipefail\n',
               'set -euo pipefail\nexport LD_LIBRARY_PATH="$RUNNER_TEMP/kf-python/lib"\n')
    fetch_dies('    exit 1\n', '    true\n')
    fetch_dies('echo "::error::$tool', 'echo "$tool')
    fetch_dies('>> "$GITHUB_OUTPUT"', '> /dev/null')
    fetch_dies('tool_cache="${KF_TOOL_CACHE:-}"', 'tool_cache="${KF_TOOL_CASH:-}"')
    fetch_dies('python-${PBS_SHA256}.tar.gz', 'python-latest.tar.gz')
    fetch_dies('mv -f "$tmp" "$cached"', 'cp -f "$tmp" "$cached"')

    record = named('targeted', 'Record Qt and PyOpenGL versions')
    dies(installs, ci, edit_run(
        record, '"$RUNNER_TEMP',
        'eval "$(conda shell.bash hook)"\nconda activate kenforma\n"$RUNNER_TEMP'))
    dies(installs, ci, edit_run(
        named('targeted', 'Targeted subset'), '"$RUNNER_TEMP/kf-venv/bin/python" -m',
        'cd ' + LAPTOP_HOME + ' && "$RUNNER_TEMP/kf-venv/bin/python" -m'))
    dies(installs, ci, lambda t: named('targeted', 'Targeted subset')(t)[
        'env'].__setitem__('QT_QPA_PLATFORM', 'xcb'))
    dies(installs, ci, lambda t: named('targeted', 'Targeted subset')(t)[
        'env'].__setitem__('DISPLAY', ':99'))

    dies(installs, ci, drop('secrets', 'Require git history'))
    git = named('secrets', 'Require git history')
    dies(installs, ci, edit_run(git, 'exit 1', 'true'))
    dies(installs, ci, lambda t: named('secrets', 'Require git history')(t)
         .__setitem__('run', named('secrets', 'Require git history')(t)[
             'run'][::-1].replace('1 tixe', 'eurt', 1)[::-1]))
    dies(installs, ci, lambda t: named('secrets', 'Require git history')(t)
         .__setitem__('run', named('secrets', 'Require git history')(t)[
             'run'][::-1].replace('::rorre::', '', 1)[::-1]))
    dies(installs, ci, edit_run(git, '::error::', 'warning: '))
    dies(installs, ci, edit_run(git, '$RUNNER_NAME', 'this runner'))
    dies(installs, ci, edit_run(git, 'is-shallow-repository', 'is-bare-repository'))
    dies(installs, ci, edit_run(git, 'command -v git', 'true'))
    dies(installs, ci, lambda t: job('secrets')(t)['env'].__setitem__(
        'GITLEAKS_VERSION', 'latest'))
    dies(installs, ci, lambda t: job('secrets')(t)['env'].pop('GITLEAKS_SHA256'))
    dies(installs, ci, edit_run(
        named('secrets', 'Install gitleaks'), 'ci/install_gitleaks.sh', 'true'))
    dies(installs, ci, drop('secrets', 'Cache pinned tool tarballs'))
    dies(installs, ci, drop('targeted', 'Cache pinned tool tarballs'))

    def move_git_after_scan(trial):
        steps = job('secrets')(trial)['steps']
        moved = steps.pop(_index(
            {'steps': steps}, lambda s: s.get('name') == 'Require git history'))
        steps.append(moved)
    dies(installs, ci, move_git_after_scan)

    dies(installs, ci, drop('targeted', 'Require Qt system libraries'))
    libs = named('targeted', 'Require Qt system libraries')
    dies(installs, ci, edit_run(libs, 'exit 1', 'true'))
    dies(installs, ci, edit_run(libs, '=> not found', '=> missing'))
    dies(installs, ci, edit_run(libs, 'ldd ', 'true '))
    dies(installs, ci, edit_run(libs, '$RUNNER_NAME', 'the runner'))
    dies(installs, ci, edit_run(libs, 'fi\n', 'fi || true\n'))

    def move_libs_after_subset(trial):
        steps = job('targeted')(trial)['steps']
        moved = steps.pop(_index(
            {'steps': steps},
            lambda s: s.get('name') == 'Require Qt system libraries'))
        steps.append(moved)
    dies(installs, ci, move_libs_after_subset)

    def setup_dies(old, new):
        assert old in setup, old
        mutant = setup.replace(old, new)
        try:
            assert_ci_installs(ci, mutant)
        except AssertionError:
            return
        raise AssertionError(f'setup mutant survived: {old!r}')

    setup_dies('if [[ -n "${KF_BOOTSTRAP_PYTHON:-}" ]]; then',
               'if false; then')
    setup_dies('is not executable on runner', 'is not executable')
    setup_dies('conda not on PATH on runner', 'conda not found on')
    setup_dies('if [[ -z "${KF_BOOTSTRAP_PYTHON:-}" && -d "$conda_site" ]]',
               'if [[ -d "$conda_site" ]]')
