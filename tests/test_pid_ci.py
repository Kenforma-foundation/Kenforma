"""
tests/test_pid_ci.py
====================
``.github/workflows/pid.yml``, the path-gated CPU job for P&ID tests.

pr-tier drops tests/test_pid_*.py (no occ marker). hardware.yml quick
and ci.yml targeted install .[dev] / .[dev,ui] without the [pid]
extra, so those files skip. This job installs '.[dev,pid]', requires
system libcairo2, and runs the P&ID files including the MD5 example
check. It uses the same cpu runners as ci.yml and does not call
ci/runner_kind.sh (aduggleby-cpu-2 is not in that script's map).

Owned by the QA seat. Reads the workflow. Pure Python plus PyYAML.
"""

from __future__ import annotations

import copy
from pathlib import Path

from tests.test_runner_labels import (
    CI_LABELS,
    CPU_RUNNERS,
    GATE_LABEL,
    SETUP_CALL,
    assert_no_loader_env,
    matches,
)


REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = REPO_ROOT / '.github' / 'workflows' / 'pid.yml'
FETCH_CALL = 'bash ci/fetch_python.sh'
BOOTSTRAP_ENV = '${{ steps.python.outputs.python-path }}'
GUARD = ("(github.event_name != 'pull_request' || "
         "github.event.pull_request.draft == false) && "
         "(github.event_name != 'pull_request' || "
         "github.event.pull_request.head.repo.full_name == github.repository)")
PID_PATHS = (
    'kenforma/pid/**',
    'tests/test_pid_*.py',
    'tests/test_routing_pid_placement.py',
    'examples/pid/**',
    'docs/pid-multisheet-ownership.yaml',
    'setup.py',
    'ci/affected_map.txt',
    '.github/workflows/pid.yml',
)
PYTEST_FILES = ('tests/test_pid_*.py', 'tests/test_routing_pid_placement.py')


def _load() -> tuple[str, dict]:
    import yaml
    text = WORKFLOW.read_text(encoding='utf-8')
    return text, yaml.safe_load(text)


def _trigger(doc: dict) -> dict:
    return doc.get('on', doc.get(True))


def _named(job: dict, prefix: str) -> dict:
    return next(s for s in job['steps'] if str(s.get('name', '')).startswith(prefix))


def assert_pid_workflow(doc: dict) -> None:
    trigger = _trigger(doc)
    assert set(trigger) == {'pull_request', 'push'}, sorted(trigger)
    pull = trigger['pull_request']
    assert pull['types'] == ['opened', 'reopened', 'synchronize', 'ready_for_review']
    assert pull['paths'] == list(PID_PATHS), pull['paths']
    assert trigger['push'] == {'branches': ['main'], 'paths': list(PID_PATHS)}
    jobs = doc['jobs']
    assert set(jobs) == {'pid'}, sorted(jobs)
    job = jobs['pid']
    assert job['if'] == GUARD
    assert job['runs-on'] == CI_LABELS
    assert matches(job['runs-on']) == CPU_RUNNERS
    assert job['timeout-minutes'] == 10
    assert GATE_LABEL not in [str(x).lower() for x in job['runs-on']]
    blob = str(job)
    assert 'runner_kind.sh' not in blob
    assert 'kf-occ-gate' not in blob.lower()
    assert 'conda' not in blob.lower()
    assert 'pythonocc' not in blob.lower()
    assert (doc.get('env') or {}).get('PYTHONNOUSERSITE') == '1'
    assert (doc.get('env') or {}).get('PYTHONPATH') == ''
    assert_no_loader_env('pid.yml', doc)

    fetch = _named(job, 'Fetch Python')
    assert fetch['id'] == 'python'
    assert str(fetch.get('run', '')).strip() == FETCH_CALL
    assert 'uses' not in fetch

    cairo = _named(job, 'Require cairo')
    cairo_run = str(cairo.get('run', ''))
    assert 'libcairo.so.2' in cairo_run
    assert 'libcairo2' in cairo_run
    assert '::error::' in cairo_run

    install = _named(job, 'Install kenforma and the test tools')
    assert install.get('id') == 'install'
    assert SETUP_CALL in install['run']
    assert ".[dev,pid]" in install['run']
    assert (install.get('env') or {}).get('KF_BOOTSTRAP_PYTHON') == BOOTSTRAP_ENV

    pytest_step = _named(job, 'P&ID tests')
    run = str(pytest_step.get('run', ''))
    for path in PYTEST_FILES:
        assert path in run, path
    assert '-m pytest' in run
    assert '-p no:pytest-qt' in run
    assert '"${files[@]}"' in run or '${files[@]}' in run

    cleanup = _named(job, 'Remove job-local venv')
    assert cleanup.get('if') == 'always()'
    assert 'rm -rf "$RUNNER_TEMP/kf-venv"' in cleanup['run']
    assert '"$RUNNER_TEMP/kf-python"' in cleanup['run']

    cache = _named(job, 'Cache pinned tool tarballs')
    assert cache.get('if') == "runner.environment == 'github-hosted'"


def test_the_pid_job_is_cpu_only_and_installs_the_pid_extra():
    _text, doc = _load()
    assert_pid_workflow(doc)


def test_each_pid_workflow_mutant_fails_the_pin():
    _text, doc = _load()

    def dies(mutate) -> None:
        trial = copy.deepcopy(doc)
        mutate(trial)
        try:
            assert_pid_workflow(trial)
        except (AssertionError, KeyError, TypeError, StopIteration):
            return
        raise AssertionError('mutant survived')

    def job(trial):
        return trial['jobs']['pid']

    dies(lambda t: t['jobs']['pid'].__setitem__('runs-on', ['self-hosted', 'linux', 'kf-hw-quick']))
    dies(lambda t: t['jobs']['pid'].__setitem__('runs-on', ['self-hosted', 'linux', GATE_LABEL]))
    dies(lambda t: t['jobs']['pid'].__setitem__('runs-on', ['self-hosted', 'linux']))
    dies(lambda t: t['jobs']['pid'].__setitem__('if', 'true'))
    dies(lambda t: _named(job(t), 'Install kenforma').__setitem__(
        'run', "bash ci/setup_job_venv.sh -e '.[dev]'"))
    dies(lambda t: _named(job(t), 'P&ID tests').__setitem__(
        'run', _named(job(t), 'P&ID tests')['run'].replace(
            'tests/test_pid_*.py', 'tests')))
    dies(lambda t: _trigger(t)['pull_request'].pop('paths'))
    dies(lambda t: _trigger(t)['pull_request']['paths'].remove('kenforma/pid/**'))
    dies(lambda t: t['jobs'].__setitem__('extra', copy.deepcopy(t['jobs']['pid'])))
    dies(lambda t: _named(job(t), 'Require cairo').__setitem__('run', 'echo skip'))
    dies(lambda t: job(t).__setitem__(
        'steps', [s for s in job(t)['steps'] if SETUP_CALL not in str(s.get('run', ''))]))
