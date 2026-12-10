"""
tests/test_render_benchmark_workflow.py
=======================================
``.github/workflows/render-benchmark.yml``, the dispatch-only 1M fps
card on kf-runner-gpu2, pinned.

What is pinned, and why:

* Trigger: ``workflow_dispatch`` only. A ``push``, ``pull_request``,
  ``schedule`` or ``workflow_run`` key would start the card on every
  PR and sit on gpu2 next to the occ gate.
* Runner: ``[self-hosted, linux, kf-occ-gate, t4]``. That set matches
  ``kf-runner-gpu2`` alone (tests/test_runner_labels.py ``RUNNERS`` /
  ``GATE_RUNNERS``). Dropping ``t4`` (or ``cloud-gpu`` if that were
  the extra) lands on ``kf-runner-cpu-1``, which has no card.
* Timeout 15 minutes. First step is the idle check: ``gh api`` on
  ``pr-tier.yml``, ``checkpoint.yml`` and ``release.yml`` (the gpu2
  tier workflows that replaced ``occ-gate.yml``) for ``queued``,
  ``in_progress``, ``pending``, ``waiting`` and ``requested``, then
  ``::notice::`` and ``exit 0`` when any count is > 0. Later steps
  skip via the exact ``if: steps.idle.outputs.idle == 'true'``.
* The idle ``run:`` is executed against a stub ``gh`` (QA 5341938548):
  keyword pins left six busy-gate mutants green. The stub rejects
  any workflow URL other than those three, so a stale name
  (``occ-gate.yml``, ``ci.yml``) fails instead of passing vacuously.
* ``RUNNER_NAME`` must be ``kf-runner-gpu2``; ``gh`` must be on PATH.
  Wrong-runner cases include ``kf-runner-cpu-1``, ``kf-runner-gpu-1``,
  ``aduggleby`` and ``kf-runner-gpu2x`` (QA 5342162841 N1). A stub
  ``gh`` that exits 1 must not write ``idle=true`` (N2 / ``set -euo
  pipefail``).
* Permissions are exactly ``contents: read``, ``actions: read`` at
  both workflow and job level.
* Its own ``render-benchmark`` concurrency group,
  ``cancel-in-progress: false``. Not the gate's per-PR group.

Owned by the GPU seat. Reads the workflow. Reuses the runner table.
"""

from __future__ import annotations

import copy
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from tests.test_runner_labels import (
    BENCHMARK_LABELS,
    CI_LABELS,
    FULL_LABELS,
    GATE_RUNNER,
    GATE_RUNNERS,
    QUICK_LABELS,
    RUNNERS,
    assert_benchmark_labels,
    matches,
)


REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = REPO_ROOT / '.github' / 'workflows' / 'render-benchmark.yml'

HW_CI_RUNNERS = frozenset(RUNNERS) - GATE_RUNNERS
IDLE_IF = "steps.idle.outputs.idle == 'true'"
GPU2 = 'kf-runner-gpu2'
TEST_REPO = 'Kenforma-foundation/kenforma'
STATUSES = ('queued', 'in_progress', 'pending', 'waiting', 'requested')
TIER_WORKFLOWS = ('pr-tier.yml', 'checkpoint.yml', 'release.yml')
WRONG_RUNNERS = (
    'kf-runner-cpu-1', 'kf-runner-gpu-1', 'aduggleby', 'kf-runner-gpu2x')
WANT_PERMS = {'contents': 'read', 'actions': 'read'}
GH_MISSING = '::error::gh is not on PATH on runner'
GPU2_ONLY = '::error::render-benchmark runs only on kf-runner-gpu2'


def _api_path(status: str, workflow: str, repo: str = TEST_REPO) -> str:
    return (
        f'repos/{repo}/actions/workflows/{workflow}/runs'
        f'?status={status}&per_page=1'
    )


def _want_urls(repo: str = TEST_REPO) -> list[str]:
    return [
        _api_path(status, workflow, repo)
        for workflow in TIER_WORKFLOWS
        for status in STATUSES
    ]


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


def _idle_run(doc: dict) -> str:
    first = _job(doc)['steps'][0]
    run = first.get('run')
    assert isinstance(run, str) and run.strip(), first
    return run


def assert_triggers(doc: dict) -> None:
    on = _trigger(doc)
    assert on is not None, 'missing on:'
    if isinstance(on, str):
        assert on == 'workflow_dispatch', on
        keys = {'workflow_dispatch'}
    else:
        keys = set(on)
        assert keys == {'workflow_dispatch'}, sorted(keys)
        value = on['workflow_dispatch']
        assert value in (None, {}), value
    for banned in ('push', 'pull_request', 'schedule', 'workflow_run'):
        assert banned not in keys, banned


def assert_routing(doc: dict) -> None:
    assert_benchmark_labels(doc)
    job = _job(doc)
    labels = [str(label) for label in job['runs-on']]
    got = matches(labels)
    assert got == {GATE_RUNNER}, sorted(got)
    assert 'kf-runner-cpu-1' not in got
    assert not (got & HW_CI_RUNNERS), sorted(got & HW_CI_RUNNERS)
    assert [label.lower() for label in labels] == BENCHMARK_LABELS
    # The extra label is t4 (or cloud-gpu): without it, cpu-1 matches.
    without_gpu = [label for label in labels
                   if str(label).lower() not in {'t4', 'cloud-gpu'}]
    leaked = matches(without_gpu)
    assert 'kf-runner-cpu-1' in leaked, leaked


def assert_timeout(doc: dict) -> None:
    assert _job(doc)['timeout-minutes'] == 15


def assert_later_step_ifs(doc: dict) -> None:
    """Every step after the idle check skips on the exact idle output."""
    steps = _job(doc)['steps']
    assert len(steps) > 1, 'no later steps'
    for step in steps[1:]:
        expr = str(step.get('if', '')).strip()
        assert expr == IDLE_IF, (
            f"later step {step.get('name') or step.get('uses')!r} "
            f'if={expr!r}; want {IDLE_IF!r}')


def _write_gh_stub(bin_dir: Path) -> Path:
    """Logs argv and returns canned JSON counts (or --jq total_count)."""
    stub = bin_dir / 'gh'
    stub.write_text(
        '#!/bin/bash\n'
        'set -euo pipefail\n'
        'printf "%s\\n" "$@" >> "$GH_ARGV"\n'
        'printf "\\n" >> "$GH_ARGV"\n'
        'url=""\n'
        'for arg in "$@"; do\n'
        '  case "$arg" in\n'
        '    repos/*) url="$arg" ;;\n'
        '  esac\n'
        'done\n'
        'printf "%s\\n" "$url" >> "$GH_URLS"\n'
        'if [[ "${GH_FAIL:-}" == 1 ]]; then\n'
        '  echo "stub gh instructed to fail" >&2\n'
        '  exit 1\n'
        'fi\n'
        'case "$url" in\n'
        '  repos/*/actions/workflows/pr-tier.yml/runs*|\\\n'
        '  repos/*/actions/workflows/checkpoint.yml/runs*|\\\n'
        '  repos/*/actions/workflows/release.yml/runs*) ;;\n'
        '  *)\n'
        '    echo "unknown workflow url: $url" >&2\n'
        '    exit 1\n'
        '    ;;\n'
        'esac\n'
        'status="${url#*status=}"\n'
        'status="${status%%&*}"\n'
        'case "$status" in\n'
        '  queued) count="${GH_COUNT_QUEUED:-0}" ;;\n'
        '  in_progress) count="${GH_COUNT_IN_PROGRESS:-0}" ;;\n'
        '  pending) count="${GH_COUNT_PENDING:-0}" ;;\n'
        '  waiting) count="${GH_COUNT_WAITING:-0}" ;;\n'
        '  requested) count="${GH_COUNT_REQUESTED:-0}" ;;\n'
        '  *) count=0 ;;\n'
        'esac\n'
        'if [[ " $* " == *" --jq "* ]]; then\n'
        '  printf "%s\\n" "$count"\n'
        'else\n'
        '  printf \'{"total_count":%s}\\n\' "$count"\n'
        'fi\n',
        encoding='utf-8')
    stub.chmod(0o755)
    return stub


def _run_idle(doc: dict, tmp: Path, *, runner: str = GPU2,
              counts: dict[str, int] | None = None,
              with_gh: bool = True,
              gh_fail: bool = False) -> tuple[int, str, str, list[str]]:
    script = tmp / 'idle.sh'
    script.write_text(_idle_run(doc), encoding='utf-8')
    out_file = tmp / 'github_output'
    out_file.write_text('', encoding='utf-8')
    argv_log = tmp / 'gh_argv'
    url_log = tmp / 'gh_urls'
    argv_log.write_text('', encoding='utf-8')
    url_log.write_text('', encoding='utf-8')
    bin_dir = tmp / 'bin'
    bin_dir.mkdir(exist_ok=True)
    env = {
        'PATH': str(bin_dir) if with_gh else str(tmp / 'empty-bin'),
        'RUNNER_NAME': runner,
        'GITHUB_REPOSITORY': TEST_REPO,
        'GITHUB_OUTPUT': str(out_file),
        'GH_ARGV': str(argv_log),
        'GH_URLS': str(url_log),
        'GH_COUNT_QUEUED': '0',
        'GH_COUNT_IN_PROGRESS': '0',
        'GH_COUNT_PENDING': '0',
        'GH_COUNT_WAITING': '0',
        'GH_COUNT_REQUESTED': '0',
        'HOME': str(tmp),
    }
    if gh_fail:
        env['GH_FAIL'] = '1'
    if with_gh:
        _write_gh_stub(bin_dir)
    else:
        (tmp / 'empty-bin').mkdir(exist_ok=True)
    for status, value in (counts or {}).items():
        env[f'GH_COUNT_{status.upper()}'] = str(value)
    # in_progress has an underscore; the env key is GH_COUNT_IN_PROGRESS.
    if counts and 'in_progress' in counts:
        env['GH_COUNT_IN_PROGRESS'] = str(counts['in_progress'])
    bash = shutil.which('bash')
    assert bash, 'bash unavailable'
    result = subprocess.run(
        [bash, str(script)], env=env, capture_output=True,
        text=True, timeout=30, check=False)
    urls = [line for line in url_log.read_text(encoding='utf-8').splitlines()
            if line]
    return (result.returncode, result.stdout + result.stderr,
            out_file.read_text(encoding='utf-8'), urls)


def assert_idle_behaviour(doc: dict) -> None:
    """Execute the idle ``run:`` against a stub gh. Skip only without bash."""
    if shutil.which('bash') is None:
        pytest.skip('bash unavailable')
    first = _job(doc)['steps'][0]
    assert first.get('id') == 'idle', first
    run = _idle_run(doc)
    assert 'command -v gh' in run
    assert GPU2_ONLY.split(';', 1)[0] in run
    want_urls = _want_urls()
    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)

        code, out, written, urls = _run_idle(doc, tmp)
        assert code == 0, out
        assert written == 'idle=true\n', written
        assert '::notice::' not in out
        assert urls == want_urls, urls

        for status in STATUSES:
            work = tmp / status
            work.mkdir()
            code, out, written, urls = _run_idle(
                doc, work, counts={status: 1})
            assert code == 0, (status, out)
            assert written == 'idle=false\n', (status, written)
            assert '::notice::' in out, (status, out)
            assert urls == want_urls, (status, urls)
            for workflow in TIER_WORKFLOWS:
                assert any(
                    workflow in url and f'status={status}' in url
                    for url in urls), (status, workflow, urls)

        missing = tmp / 'no-gh'
        missing.mkdir()
        code, out, written, urls = _run_idle(
            doc, missing, with_gh=False)
        assert code == 1, out
        assert GH_MISSING in out, out
        assert written == '', written

        boom = tmp / 'gh-fail'
        boom.mkdir()
        code, out, written, urls = _run_idle(
            doc, boom, gh_fail=True)
        assert code != 0, out
        assert 'idle=true' not in written, written

        for runner in WRONG_RUNNERS:
            wrong = tmp / runner
            wrong.mkdir()
            code, out, written, urls = _run_idle(
                doc, wrong, runner=runner)
            assert code == 1, (runner, out)
            assert GPU2_ONLY in out, (runner, out)
            assert runner in out, (runner, out)
            assert written == '', (runner, written)
            assert urls == [], (runner, urls)


def assert_idle_check(doc: dict) -> None:
    assert_later_step_ifs(doc)
    assert_idle_behaviour(doc)


def assert_concurrency(doc: dict) -> None:
    conc = doc.get('concurrency') or _job(doc).get('concurrency') or {}
    group = str(conc.get('group', ''))
    assert group == 'render-benchmark', conc
    assert conc.get('cancel-in-progress') is False, conc
    assert 'occ-gate-pr-' not in group


def assert_permissions(doc: dict) -> None:
    assert doc.get('permissions') == WANT_PERMS, doc.get('permissions')
    assert _job(doc).get('permissions') == WANT_PERMS, (
        _job(doc).get('permissions'))


def assert_artifact(doc: dict) -> None:
    job = _job(doc)
    uploads = [step for step in job['steps']
               if str(step.get('uses', '')).startswith(
                   'actions/upload-artifact@')]
    assert uploads, 'no upload-artifact step'
    path = str(uploads[0].get('with', {}).get('path', ''))
    assert path.endswith('.json'), path


def check_all(doc: dict) -> None:
    assert_triggers(doc)
    assert_routing(doc)
    assert_timeout(doc)
    assert_idle_check(doc)
    assert_concurrency(doc)
    assert_permissions(doc)
    assert_artifact(doc)


def test_dispatch_only_no_push_or_pull_request():
    assert_triggers(_load()[1])


def test_runs_on_is_gpu2_only():
    assert_routing(_load()[1])


def test_timeout_is_fifteen_minutes():
    assert_timeout(_load()[1])


def test_idle_check_is_the_first_step():
    assert_later_step_ifs(_load()[1])


def test_idle_step_behaviour_against_a_stub_gh():
    assert_idle_behaviour(_load()[1])


def test_own_concurrency_group_does_not_cancel():
    assert_concurrency(_load()[1])


def test_permissions_are_contents_and_actions_read():
    assert_permissions(_load()[1])


def test_the_card_json_is_an_artifact():
    assert_artifact(_load()[1])


@pytest.mark.skipif(shutil.which('bash') is None, reason='bash unavailable')
def test_each_mutant_is_killed():
    """One mutant per property. A survivor means the check is decorative."""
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
            trial[key] = {'workflow_dispatch': None}
            return trial[key]
        return value

    def idle_run(trial) -> str:
        return job(trial)['steps'][0]['run']

    def edit_idle(old: str, new: str, count: int | None = 1):
        def mutate(trial):
            run = idle_run(trial)
            assert old in run, old
            job(trial)['steps'][0]['run'] = (
                run.replace(old, new) if count is None
                else run.replace(old, new, count))
        return mutate

    # (1) a trigger mutant adding pull_request or push.
    dies(lambda t: on(t).__setitem__('pull_request', {'types': ['opened']}))
    dies(lambda t: on(t).__setitem__('push', {'branches': ['main']}))
    dies(lambda t: on(t).__setitem__('schedule', [{'cron': '0 0 * * *'}]))
    dies(lambda t: on(t).__setitem__(
        'workflow_run', {'workflows': ['occ-gate'], 'types': ['completed']}))

    # (2) a label mutant dropping t4/cloud-gpu so it could land on cpu-1.
    dies(lambda t: job(t).__setitem__(
        'runs-on', ['self-hosted', 'linux', 'kf-occ-gate']))
    dies(lambda t: job(t).__setitem__('runs-on', QUICK_LABELS))
    dies(lambda t: job(t).__setitem__('runs-on', FULL_LABELS))
    dies(lambda t: job(t).__setitem__('runs-on', CI_LABELS))

    # (3) cancel-in-progress true.
    dies(lambda t: t['concurrency'].__setitem__('cancel-in-progress', True))
    dies(lambda t: t['concurrency'].__setitem__(
        'group', 'occ-gate-pr-${{ github.event.pull_request.number }}'))

    # (4) the idle-check step removed.
    dies(lambda t: job(t)['steps'].pop(0))
    dies(lambda t: job(t)['steps'][1].pop('if', None))

    # QA 5341938548: six busy-gate mutants that keyword pins let through.
    # (1) threshold 0 raised to 999999.
    dies(edit_idle('-gt 0', '-gt 999999', count=None))
    # (2) if false && ... wrapped around the count check.
    dies(edit_idle(
        'if [[ "${count}" -gt 0 ]]; then',
        'if false && [[ "${count}" -gt 0 ]]; then'))
    # (3) the in_progress query dropped from the status loop.
    dies(edit_idle(
        'queued in_progress pending waiting requested',
        'queued pending waiting requested'))
    # (4) queries pointed at ci.yml or the retired occ-gate.yml.
    dies(edit_idle('pr-tier.yml', 'ci.yml', count=None))
    dies(edit_idle('checkpoint.yml', 'ci.yml', count=None))
    dies(edit_idle('release.yml', 'ci.yml', count=None))
    dies(edit_idle('pr-tier.yml', 'occ-gate.yml', count=None))
    # (5) a later step if: changed to != 'true'.
    dies(lambda t: job(t)['steps'][1].__setitem__(
        'if', "steps.idle.outputs.idle != 'true'"))
    # (6) a later step if: changed to always() || ...
    dies(lambda t: job(t)['steps'][1].__setitem__(
        'if', "always() || steps.idle.outputs.idle == 'true'"))
    # (7) job- or workflow-level permissions widened to write.
    dies(lambda t: job(t)['permissions'].__setitem__('actions', 'write'))
    dies(lambda t: job(t)['permissions'].__setitem__('contents', 'write'))
    dies(lambda t: t['permissions'].__setitem__('actions', 'write'))
    dies(lambda t: t['permissions'].__setitem__('contents', 'write'))
    # RUNNER_NAME guard removed (N5).
    dies(edit_idle(
        'if [[ "$runner" != kf-runner-gpu2 ]]; then',
        'if false; then'))
    # N1: loosened guards that still reject cpu-1.
    dies(edit_idle(
        'if [[ "$runner" != kf-runner-gpu2 ]]; then',
        'if [[ "$runner" != kf-runner-gpu* ]]; then'))
    dies(edit_idle(
        'if [[ "$runner" != kf-runner-gpu2 ]]; then',
        'if [[ "$runner" != *gpu2* ]]; then'))
    dies(edit_idle(
        'if [[ "$runner" != kf-runner-gpu2 ]]; then',
        'if [[ "$runner" != kf-runner-gpu2 && "$runner" != kf-runner-gpu-1 ]]; then'))
    # N2: set -euo pipefail removed; a gh API error then fails open.
    dies(edit_idle('set -euo pipefail\n', ''))
    # M4j: busy branch writes idle=true, idle=false kept in a comment.
    dies(edit_idle(
        'echo "idle=false" >> "$GITHUB_OUTPUT"',
        'echo "idle=true" >> "$GITHUB_OUTPUT"  # idle=false'))
