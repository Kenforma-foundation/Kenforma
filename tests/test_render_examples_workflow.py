"""
tests/test_render_examples_workflow.py
======================================
``.github/workflows/render-examples.yml``, the dispatch-only hero PNG
job on kf-runner-gpu2, pinned.

Same routing and idle-skip as ``render-benchmark.yml``: gpu2 only,
never steal the runner from pr-tier / checkpoint / release, job venv
via ``ci/setup_job_venv.sh`` with ``.[dev,ui]`` and
``ci/constraints-qt.txt``. Inputs are ``examples`` and ``resolution``.
The artifact is ``example-renders`` (PNGs), not a JSON card.
"""

from __future__ import annotations

import copy
import shutil
from pathlib import Path

import pytest

from tests.test_render_benchmark_workflow import (
    BENCHMARK_LABELS,
    CI_LABELS,
    FULL_LABELS,
    GATE_RUNNER,
    HW_CI_RUNNERS,
    QUICK_LABELS,
    WANT_PERMS,
    WRONG_RUNNERS,
    assert_idle_behaviour,
    assert_later_step_ifs,
    matches,
)
from tests.test_runner_labels import GATE_LABEL, GATE_RUNNERS

EXAMPLES_GPU2_ONLY = '::error::render-examples runs only on kf-runner-gpu2'


REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = REPO_ROOT / '.github' / 'workflows' / 'render-examples.yml'
SCRIPT = REPO_ROOT / 'scripts' / 'render_examples.py'


def _load() -> tuple[str, dict]:
    import yaml
    text = WORKFLOW.read_text(encoding='utf-8')
    return text, yaml.safe_load(text)


def _trigger(doc: dict) -> dict | str | None:
    return doc.get('on', doc.get(True))


def _job(doc: dict) -> dict:
    jobs = doc['jobs']
    assert len(jobs) == 1, sorted(jobs)
    return next(iter(jobs.values()))


def assert_triggers(doc: dict) -> None:
    on = _trigger(doc)
    assert on is not None, 'missing on:'
    assert isinstance(on, dict), on
    keys = set(on)
    assert keys == {'workflow_dispatch'}, sorted(keys)
    value = on['workflow_dispatch'] or {}
    inputs = value.get('inputs') or {}
    assert 'examples' in inputs, inputs
    assert 'resolution' in inputs, inputs
    assert str(inputs['resolution'].get('default', '')) == '1920x1080'
    for banned in ('push', 'pull_request', 'schedule', 'workflow_run'):
        assert banned not in keys, banned


def assert_routing(doc: dict) -> None:
    job = _job(doc)
    labels = [str(label) for label in job['runs-on']]
    got = matches(labels)
    assert got == {GATE_RUNNER}, sorted(got)
    assert 'kf-runner-cpu-1' not in got
    assert not (got & HW_CI_RUNNERS), sorted(got & HW_CI_RUNNERS)
    assert [label.lower() for label in labels] == BENCHMARK_LABELS
    without_gpu = [label for label in labels
                   if str(label).lower() not in {'t4', 'cloud-gpu'}]
    leaked = matches(without_gpu)
    assert 'kf-runner-cpu-1' in leaked, leaked
    assert leaked == GATE_RUNNERS


def assert_timeout(doc: dict) -> None:
    assert _job(doc)['timeout-minutes'] == 30


def assert_concurrency(doc: dict) -> None:
    conc = doc.get('concurrency') or _job(doc).get('concurrency') or {}
    group = str(conc.get('group', ''))
    assert group == 'render-examples', conc
    assert conc.get('cancel-in-progress') is False, conc
    assert 'occ-gate-pr-' not in group


def assert_permissions(doc: dict) -> None:
    assert doc.get('permissions') == WANT_PERMS, doc.get('permissions')
    assert _job(doc).get('permissions') == WANT_PERMS, (
        _job(doc).get('permissions'))


def assert_setup(doc: dict) -> None:
    text = WORKFLOW.read_text(encoding='utf-8')
    assert "bash ci/runner_kind.sh occ-gate" in text
    assert "bash ci/setup_job_venv.sh -e '.[dev,ui]'" in text
    assert 'ci/constraints-qt.txt' in text
    assert 'scripts/render_examples.py' in text
    assert 'unset QT_QPA_PLATFORM' in text
    assert SCRIPT.is_file()
    assert_dispatch_inputs_via_env(doc)


def assert_dispatch_inputs_via_env(doc: dict) -> None:
    """Inputs reach bash through env:, not ``${{ }}`` interpolation in the script."""
    render = next(step for step in _job(doc)['steps'] if step.get('id') == 'render')
    run = str(render.get('run') or '')
    assert '${{ github.event.inputs' not in run, run
    env = render.get('env') or {}
    assert env.get('RENDER_RESOLUTION') == '${{ github.event.inputs.resolution }}', env
    assert env.get('RENDER_EXAMPLES') == '${{ github.event.inputs.examples }}', env
    assert '${RENDER_RESOLUTION}' in run
    assert '${RENDER_EXAMPLES}' in run


def assert_artifact(doc: dict) -> None:
    job = _job(doc)
    uploads = [step for step in job['steps']
               if str(step.get('uses', '')).startswith(
                   'actions/upload-artifact@')]
    assert uploads, 'no upload-artifact step'
    spec = uploads[0].get('with', {})
    assert spec.get('name') == 'example-renders', spec
    path = str(spec.get('path', ''))
    assert path.endswith('.png'), path
    assert spec.get('if-no-files-found') == 'error'


def assert_idle_message(doc: dict) -> None:
    run = _job(doc)['steps'][0].get('run', '')
    assert '::error::render-examples runs only on kf-runner-gpu2' in run
    assert 'pr-tier.yml' in run and 'checkpoint.yml' in run
    assert 'release.yml' in run


def check_all(doc: dict) -> None:
    assert_triggers(doc)
    assert_routing(doc)
    assert_timeout(doc)
    assert_later_step_ifs(doc)
    assert_idle_message(doc)
    assert_concurrency(doc)
    assert_permissions(doc)
    assert_setup(doc)
    assert_artifact(doc)


def test_dispatch_only_with_examples_and_resolution_inputs():
    assert_triggers(_load()[1])


def test_runs_on_is_gpu2_only():
    assert_routing(_load()[1])


def test_timeout_is_thirty_minutes():
    assert_timeout(_load()[1])


def test_idle_check_is_the_first_step():
    assert_later_step_ifs(_load()[1])


def test_idle_step_behaviour_against_a_stub_gh(monkeypatch):
    import tests.test_render_benchmark_workflow as bench
    monkeypatch.setattr(bench, 'GPU2_ONLY', EXAMPLES_GPU2_ONLY)
    _, doc = _load()
    assert_idle_behaviour(doc)
    run = _job(doc)['steps'][0]['run']
    assert EXAMPLES_GPU2_ONLY in run


def test_own_concurrency_group_does_not_cancel():
    assert_concurrency(_load()[1])


def test_permissions_are_contents_and_actions_read():
    assert_permissions(_load()[1])


def test_the_pngs_are_the_example_renders_artifact():
    assert_artifact(_load()[1])


def test_setup_matches_the_benchmark_job_venv():
    assert_setup(_load()[1])


def test_dispatch_inputs_pass_through_env():
    assert_dispatch_inputs_via_env(_load()[1])


@pytest.mark.skipif(shutil.which('bash') is None, reason='bash unavailable')
def test_each_mutant_is_killed():
    _, doc = _load()
    check_all(doc)

    def dies(mutate) -> None:
        trial = copy.deepcopy(doc)
        mutate(trial)
        try:
            check_all(trial)
        except (AssertionError, KeyError, TypeError, AttributeError,
                ValueError, IndexError):
            return
        raise AssertionError('mutant survived')

    def job(trial):
        return _job(trial)

    def on(trial):
        key = 'on' if 'on' in trial else True
        value = trial[key]
        if isinstance(value, str):
            trial[key] = {'workflow_dispatch': {'inputs': {}}}
            return trial[key]
        return value

    dies(lambda t: on(t).__setitem__('pull_request', {'types': ['opened']}))
    dies(lambda t: on(t).__setitem__('push', {'branches': ['main']}))
    dies(lambda t: job(t).__setitem__(
        'runs-on', ['self-hosted', 'linux', GATE_LABEL]))
    dies(lambda t: job(t).__setitem__('runs-on', QUICK_LABELS))
    dies(lambda t: job(t).__setitem__('runs-on', FULL_LABELS))
    dies(lambda t: job(t).__setitem__('runs-on', CI_LABELS))
    dies(lambda t: t['concurrency'].__setitem__('cancel-in-progress', True))
    dies(lambda t: job(t)['steps'].pop(0))
    dies(lambda t: job(t)['steps'][1].pop('if', None))
    dies(lambda t: job(t)['permissions'].__setitem__('actions', 'write'))
    dies(lambda t: next(
        s for s in job(t)['steps'] if s.get('id') == 'render').pop('env'))
    for runner in WRONG_RUNNERS:
        assert runner != GATE_RUNNER
