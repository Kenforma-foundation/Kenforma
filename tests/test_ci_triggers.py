"""
tests/test_ci_triggers.py
=========================
When the self-hosted workflows run, and where pip keeps its cache.

Andrew's two CI cost cuts (2026-09-26):

1. PR runs start only once a PR is ready for review. Both workflows
   take ``pull_request`` types ``opened, reopened, synchronize,
   ready_for_review`` (hardware.yml also takes ``labeled``; see 5),
   and every job carries
   ``github.event_name != 'pull_request' ||
   github.event.pull_request.draft == false`` in its ``if``. A draft
   PR's run skips every job; undrafting fires ``ready_for_review``; a
   push to a ready PR still runs; pushes to main are unaffected.
   hardware.yml keeps its ``paths`` allowlist. The job conditions are
   evaluated here for each event, not string-matched, with GitHub's
   loose ``==`` (a missing ``pull_request`` on push is ``null``).
   A ``ready_for_review`` run must land in the same concurrency group
   as a ``synchronize`` run of that PR, so it cancels the stale one.

2. ``ci/setup_job_venv.sh`` points ``PIP_CACHE_DIR`` at
   ``$HOME/.cache/kf-pip``: one cache per runner user that outlives the
   job, outside ``$RUNNER_TEMP`` and the job venv. The venv stays
   per-job; the cache is never an install target.

3. Which runners each workflow may land on (Lead, 2026-09-26). ci.yml's
   ``secrets``, ``targeted`` and ``skip-tokens`` ask for exactly
   ``[self-hosted, linux, cpu]``, so only the cpu runners (the GCP VM ``kf-runner-cpu-2`` and
   the laptop's second runner ``aduggleby-cpu-2``) take them, and never
   ``gpu``. hardware.yml's ``full`` asks for ``gpu``, which only the
   laptop's main runner ``aduggleby`` carries. ``quick`` asks for
   ``kf-hw-quick`` (the cloud pool: cpu-1, gate-3, gate-4, cpu-2,
   l4-1, gpu2, gpu-1, quick-5) and never ``gpu``. ``fem`` asks for
   ``kf-fem`` (MOOSE+gmsh; cpu-1 only) and never ``gpu`` or ``kf-hw-quick``.
   Neither asks for ``cpu``.
   tests/test_runner_labels.py pins the same labels against its runner
   table, with the install checks.

4. hardware.yml also takes ``workflow_dispatch`` (2026-09-27) and a
   nightly ``schedule`` at 09:00 UTC (2026-10-31). ``full`` runs for
   push, schedule, dispatch and the hw-full label. ``laptop-display``
   and ``quarantine`` are ``workflow_dispatch`` only (Andrew
   2026-11-21: keep real-display windows off the laptop unless a
   proof is truly needed; non-blocking). ``quick`` stays
   pull_request only; ci.yml gets no dispatch trigger.

5. hardware.yml ``pull_request`` types also include ``labeled``
   (Andrew, 2026-10-11). ``full`` runs when the added label is
   ``hw-full``, the head repo is this repo (no forks), and the PR is
   not a draft — same job and ``gpu`` runner as dispatch, checking out
   the PR head sha. ``quick``, ``fem``, ``laptop-display`` and
   ``quarantine`` skip ``labeled`` (laptop jobs are dispatch-only;
   Andrew 2026-11-21). ci.yml does not take ``labeled``.

Owned by the QA seat. Pure Python plus bash; reads the two workflows
and the setup script.
"""

from __future__ import annotations

import copy
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
CI = REPO_ROOT / '.github' / 'workflows' / 'ci.yml'
HARDWARE = REPO_ROOT / '.github' / 'workflows' / 'hardware.yml'
SETUP = REPO_ROOT / 'ci' / 'setup_job_venv.sh'

PR_TYPES = ['opened', 'reopened', 'synchronize', 'ready_for_review']
HARDWARE_PR_TYPES = PR_TYPES + ['labeled']
HW_FULL_LABEL = 'hw-full'
THIS_REPO = 'Kenforma-foundation/kenforma'
GUARD = ("github.event_name != 'pull_request' || "
         "github.event.pull_request.draft == false")
# Which events each job runs for when the PR is not a draft.
# 'hw-full' is the labeled pull_request path, not a regular PR action.
# 'schedule' is the nightly full (2026-10-31). laptop-display and
# quarantine are workflow_dispatch only (Andrew 2026-11-21).
RUNS_FOR = {
    'ci': {'secrets': {'push'}, 'targeted': {'push', 'pr'},
           'skip-tokens': {'pr'}},
    'hardware': {'quick': {'pr'},
                 'quick-shard': {'pr'},
                 'start-t4': {'push', 'dispatch', 'hw-full', 'schedule'},
                 'full': {'push', 'dispatch', 'hw-full', 'schedule'},
                 'laptop-display': {'dispatch'},
                 'fem': {'pr'},
                 'quarantine': {'dispatch'}},
}
CACHE_LINE = 'export PIP_CACHE_DIR="$HOME/.cache/kf-pip"'
CPU_LABELS = ['self-hosted', 'linux', 'cpu']
CI_JOBS = ('secrets', 'targeted', 'skip-tokens')
HARDWARE_JOBS = ('quick', 'full', 'fem', 'quarantine', 'laptop-display')
PIP_LINE = '"$RUNNER_TEMP/kf-venv/bin/python" -m pip install --no-user "$@" -q'


def _load(name: str) -> tuple[str, dict]:
    # Imported here so the module collects without PyYAML. Direct reads
    # of CI and HARDWARE so tests/ci_targeted_subset.py's scan sees them.
    import yaml
    if name == 'ci':
        text = CI.read_text(encoding='utf-8')
    else:
        text = HARDWARE.read_text(encoding='utf-8')
    return text, yaml.safe_load(text)


# ── A GitHub expression subset ──────────────────────────────────────

_TOKEN = re.compile(
    r"\s*(?:(?P<str>'(?:[^']|'')*')|(?P<num>\d+)|(?P<op>==|!=|&&|\|\||[!().,])"
    r"|(?P<name>[A-Za-z_][A-Za-z0-9_-]*))")


def _tokens(expr: str) -> list[str]:
    out: list[str] = []
    pos = 0
    text = expr.rstrip()
    while pos < len(text):
        match = _TOKEN.match(text, pos)
        if not match:
            raise AssertionError(f'unsupported expression: {expr!r}')
        out.append(match.group().strip())
        pos = match.end()
    return out


def _number(value) -> float:
    if value is None:
        return 0.0
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip()) if value.strip() else 0.0
        except ValueError:
            return math.nan
    return math.nan


def loose_equal(left, right) -> bool:
    """GitHub's ``==``: same type compares directly (strings ignore
    case); otherwise both sides become numbers. Objects never match."""
    if isinstance(left, dict) or isinstance(right, dict):
        return left is right
    if type(left) is type(right) or (
            isinstance(left, (int, float)) and isinstance(right, (int, float))
            and not isinstance(left, bool) and not isinstance(right, bool)):
        if isinstance(left, str):
            return left.casefold() == right.casefold()
        return left == right
    a, b = _number(left), _number(right)
    return not (math.isnan(a) or math.isnan(b)) and a == b


def _truthy(value) -> bool:
    if isinstance(value, float) and math.isnan(value):
        return False
    return bool(value) if not isinstance(value, dict) else True


def evaluate(expr: str, ctx: dict):
    toks = _tokens(expr)
    pos = 0

    def peek():
        return toks[pos] if pos < len(toks) else None

    def take(expect=None):
        nonlocal pos
        tok = toks[pos]
        assert expect is None or tok == expect, (expect, tok, expr)
        pos += 1
        return tok

    def or_():
        left = and_()
        while peek() == '||':
            take()
            right = and_()
            left = left if _truthy(left) else right
        return left

    def and_():
        left = eq()
        while peek() == '&&':
            take()
            right = eq()
            left = right if _truthy(left) else left
        return left

    def eq():
        left = unary()
        if peek() in ('==', '!='):
            op = take()
            same = loose_equal(left, unary())
            return same if op == '==' else not same
        return left

    def unary():
        if peek() == '!':
            take()
            return not _truthy(unary())
        return primary()

    def primary():
        tok = take()
        if tok == '(':
            value = or_()
            take(')')
            return value
        if tok.startswith("'"):
            return tok[1:-1].replace("''", "'")
        if tok.isdigit():
            return int(tok)
        if tok in ('true', 'false', 'null'):
            return {'true': True, 'false': False, 'null': None}[tok]
        if tok == 'format':
            take('(')
            args = [or_()]
            while peek() == ',':
                take()
                args.append(or_())
            take(')')
            return re.sub(r'\{(\d+)\}', lambda m: str(args[int(m.group(1)) + 1]), args[0])
        value = ctx.get(tok)
        while peek() == '.':
            take()
            key = take()
            value = value.get(key) if isinstance(value, dict) else None
        return value

    value = or_()
    assert pos == len(toks), f'trailing tokens in {expr!r}'
    return value


def render(template, ctx: dict):
    text = str(template)
    whole = re.fullmatch(r'\s*\$\{\{(.*)\}\}\s*', text, re.S)
    if whole and '${{' not in whole.group(1):
        return evaluate(whole.group(1), ctx)
    if '${{' not in text:
        return text
    return re.sub(r'\$\{\{(.*?)\}\}',
                  lambda m: str(evaluate(m.group(1), ctx)), text)


def job_runs(job: dict, ctx: dict) -> bool:
    cond = job.get('if')
    if cond is None:
        return True
    text = str(cond).strip()
    whole = re.fullmatch(r'\$\{\{(.*)\}\}', text, re.S)
    return _truthy(evaluate(whole.group(1) if whole else text, ctx))


def ctx_for(event: str, action: str | None = None, draft: bool = False,
            run_id: int = 7, number: int = 4242,
            label: str | None = None, head_repo: str = THIS_REPO,
            repository: str = THIS_REPO) -> dict:
    github = {
        'workflow': 'wf', 'event_name': event, 'run_id': run_id,
        'sha': 'a' * 40, 'ref': 'refs/heads/main', 'head_ref': '',
        'repository': repository,
        'event': {},
    }
    if event == 'pull_request':
        github.update(
            ref=f'refs/pull/{number}/merge', head_ref='feature',
            event={'action': action,
                   'label': {'name': label} if label is not None else {},
                   'pull_request': {
                       'number': number, 'draft': draft,
                       'head': {'sha': 'b' * 40,
                                'repo': {'full_name': head_repo}}}})
    return {'github': github}


# ── The pins ────────────────────────────────────────────────────────

def _trigger(doc: dict) -> dict:
    # PyYAML 1.1 reads the bare key ``on`` as True.
    return doc.get('on', doc.get(True))


def assert_triggers(name: str, doc: dict) -> None:
    trigger = _trigger(doc)
    want = {'pull_request', 'push'}
    if name == 'hardware':
        want.update({'workflow_dispatch', 'schedule'})
        assert trigger.get('workflow_dispatch') is None, (
            'hardware workflow_dispatch takes no inputs')
        assert trigger.get('schedule') == [{'cron': '0 9 * * *'}], (
            trigger.get('schedule'))
    assert set(trigger) == want, sorted(trigger)
    pull_request = trigger['pull_request']
    assert isinstance(pull_request, dict), f'{name}: pull_request has no types'
    want_types = HARDWARE_PR_TYPES if name == 'hardware' else PR_TYPES
    assert pull_request.get('types') == want_types, (
        f'{name}: types {pull_request.get("types")!r}')
    assert trigger['push'] == {'branches': ['main']}, trigger['push']
    if name == 'hardware':
        assert pull_request.get('paths'), 'hardware lost its paths allowlist'
    else:
        assert 'paths' not in pull_request and 'paths-ignore' not in pull_request


def assert_job_gates(name: str, doc: dict) -> None:
    jobs = doc['jobs']
    assert set(jobs) == set(RUNS_FOR[name]), sorted(jobs)
    for job_name, job in jobs.items():
        cond = str(job.get('if', ''))
        if name == 'ci' and job_name == 'secrets':
            assert cond == "github.event_name != 'pull_request'", (
                f'{name} {job_name}: expected push-only gate, got {cond!r}')
        elif not (name == 'hardware' and job_name in (
                'quarantine', 'laptop-display')):
            assert GUARD in cond, f'{name} {job_name}: no draft guard in {cond!r}'
        else:
            assert GUARD not in cond, f'{name} {job_name}: dead draft clause'
        want = RUNS_FOR[name][job_name]
        push = job_runs(job, ctx_for('push'))
        assert push == ('push' in want), f'{name} {job_name}: push -> {push}'
        for action in PR_TYPES:
            ready = job_runs(job, ctx_for('pull_request', action, draft=False))
            assert ready == ('pr' in want), (
                f'{name} {job_name}: ready PR {action} -> {ready}')
            draft = job_runs(job, ctx_for('pull_request', action, draft=True))
            assert draft is False, f'{name} {job_name}: draft PR {action} runs'
        for other in ('workflow_dispatch', 'schedule'):
            ran = job_runs(job, ctx_for(other))
            expect = ('push' in want and name == 'ci') or (
                other == 'workflow_dispatch' and 'dispatch' in want) or (
                other == 'schedule' and 'schedule' in want)
            assert ran == expect, f'{name} {job_name}: {other} -> {ran}'
    if name == 'hardware':
        assert_hw_full_label_gate(doc)
        assert_full_checks_out_pr_head(doc)


def assert_hw_full_label_gate(hardware: dict) -> None:
    """full on hw-full from this repo; laptop/quick/fem skip labeled."""
    jobs = hardware['jobs']
    same = ctx_for('pull_request', 'labeled', draft=False, label=HW_FULL_LABEL)
    assert job_runs(jobs['full'], same) is True, 'hw-full same-repo ready skips full'
    assert job_runs(jobs['start-t4'], same) is True, 'hw-full skipped start-t4'
    assert job_runs(jobs['laptop-display'], same) is False, (
        'hw-full ran laptop-display')
    assert job_runs(jobs['quarantine'], same) is False, (
        'hw-full ran quarantine')
    assert job_runs(jobs['quick'], same) is False, 'labeled duplicates quick'
    assert job_runs(jobs['fem'], same) is False, 'labeled duplicates fem'
    other = ctx_for('pull_request', 'labeled', draft=False, label='parked')
    for job_name in hardware['jobs']:
        assert job_runs(jobs[job_name], other) is False, (
            f'parked label runs hardware {job_name}')
    fork = ctx_for('pull_request', 'labeled', draft=False,
                   label=HW_FULL_LABEL, head_repo='other/kenforma')
    assert job_runs(jobs['full'], fork) is False, 'fork hw-full runs full'
    draft = ctx_for('pull_request', 'labeled', draft=True, label=HW_FULL_LABEL)
    assert job_runs(jobs['full'], draft) is False, 'draft hw-full runs full'
    # A label already on the PR must not make synchronize run full.
    sync = ctx_for('pull_request', 'synchronize', draft=False,
                   label=HW_FULL_LABEL)
    assert job_runs(jobs['full'], sync) is False, 'synchronize+hw-full runs full'
    assert job_runs(jobs['quick'], sync) is True, 'synchronize lost quick'


def assert_full_checks_out_pr_head(hardware: dict) -> None:
    """Labeled full checks out the PR head; push/dispatch use github.sha."""
    full = hardware['jobs']['full']['steps'][0]
    assert str(full.get('uses', '')).startswith('actions/checkout@'), full
    ref = str((full.get('with') or {}).get('ref', ''))
    assert 'github.event.pull_request.head.sha' in ref, ref
    assert 'github.sha' in ref, ref
    for job_name in ('full', 'start-t4'):
        step = hardware['jobs'][job_name]['steps'][0]
        assert str(step.get('uses', '')).startswith('actions/checkout@'), (
            job_name, step)
        ref = str((step.get('with') or {}).get('ref', ''))
        assert 'github.event.pull_request.head.sha' in ref, (job_name, ref)
        assert 'github.sha' in ref, (job_name, ref)
    for job_name in ('quick', 'fem'):
        step = hardware['jobs'][job_name]['steps'][0]
        with_ = step.get('with') or {}
        assert 'ref' not in with_, f'{job_name} checkout ref changed'


def _group(doc: dict, ctx: dict) -> tuple[str, bool]:
    block = doc['concurrency']
    group = str(render(block['group'], ctx))
    cancel = render(block.get('cancel-in-progress', False), ctx)
    return group, cancel is True or str(cancel).lower() == 'true'


def assert_ready_shares_the_pr_group(doc: dict) -> None:
    sync = _group(doc, ctx_for('pull_request', 'synchronize', run_id=1))
    ready = _group(doc, ctx_for('pull_request', 'ready_for_review', run_id=2))
    assert sync == ready, (sync, ready)
    assert ready[1] is True, 'ready_for_review does not cancel the stale run'
    push = _group(doc, ctx_for('push', run_id=3))
    assert push[0] != ready[0] and push[1] is False, push


def assert_runner_split(ci: dict, hardware: dict) -> None:
    """ci.yml on the cpu runners only; full on kf-hw-full; quick on
    kf-hw-quick; fem on kf-fem; laptop-display on kf-laptop; start-t4
    on cpu (Spot starter)."""
    for job_name in CI_JOBS:
        runs_on = ci['jobs'][job_name]['runs-on']
        assert isinstance(runs_on, list), f'ci {job_name}: {runs_on!r}'
        assert runs_on == CPU_LABELS, (
            f'ci {job_name}: {runs_on!r}; want exactly {CPU_LABELS!r}')
        assert 'gpu' not in runs_on, f'ci {job_name}: {runs_on!r}'
    start_on = hardware['jobs']['start-t4']['runs-on']
    assert start_on == CPU_LABELS, f"start-t4: {start_on!r}"
    assert hardware['jobs']['start-t4'].get('continue-on-error') is True
    needs = hardware['jobs']['full'].get('needs')
    assert needs == 'start-t4' or needs == ['start-t4'], needs
    assert hardware['jobs']['laptop-display'].get('continue-on-error') is True
    for job_name in HARDWARE_JOBS:
        runs_on = hardware['jobs'][job_name]['runs-on']
        assert isinstance(runs_on, list), f'hardware {job_name}: {runs_on!r}'
        if job_name == 'full':
            assert 'kf-hw-full' in runs_on, f'hardware {job_name}: {runs_on!r}'
            assert 'gpu' not in runs_on, f'hardware {job_name}: {runs_on!r}'
            assert 'kf-fem' not in runs_on, f'hardware {job_name}: {runs_on!r}'
        elif job_name == 'laptop-display':
            assert 'kf-laptop' in runs_on, f'hardware {job_name}: {runs_on!r}'
            assert 'gpu' not in runs_on, f'hardware {job_name}: {runs_on!r}'
            assert 'kf-fem' not in runs_on, f'hardware {job_name}: {runs_on!r}'
        elif job_name == 'quarantine':
            assert 'gpu' in runs_on, f'hardware {job_name}: {runs_on!r}'
            assert 'kf-fem' not in runs_on, f'hardware {job_name}: {runs_on!r}'
        elif job_name == 'fem':
            assert 'kf-fem' in runs_on, f'hardware {job_name}: {runs_on!r}'
            assert 'kf-hw-quick' not in runs_on, f'hardware {job_name}: {runs_on!r}'
            assert 'gpu' not in runs_on, f'hardware {job_name}: {runs_on!r}'
        else:
            assert 'kf-hw-quick' in runs_on, f'hardware {job_name}: {runs_on!r}'
            assert 'kf-fem' not in runs_on, f'hardware {job_name}: {runs_on!r}'
            assert 'gpu' not in runs_on, f'hardware {job_name}: {runs_on!r}'
        assert 'cpu' not in runs_on, f'hardware {job_name}: {runs_on!r}'


def assert_pip_cache(setup: str) -> None:
    lines = [line.strip() for line in setup.splitlines()]
    code = [line for line in lines if line and not line.startswith('#')]
    assert code.count(CACHE_LINE) == 1, 'PIP_CACHE_DIR not $HOME/.cache/kf-pip'
    assert code.count(PIP_LINE) == 1, 'pip install line changed'
    cache_at, pip_at = code.index(CACHE_LINE), code.index(PIP_LINE)
    assert cache_at < pip_at
    assert 'mkdir -p "$PIP_CACHE_DIR"' in code[cache_at:pip_at]
    assigns = [line for line in code if re.search(r'\bPIP_CACHE_DIR=', line)]
    assert assigns == [CACHE_LINE], assigns
    for line in code:
        assert '--no-cache-dir' not in line, line
        if '-m pip' in line:
            for flag in ('--target', '--prefix', '--root', '-t ', 'PIP_CACHE_DIR',
                         '--cache-dir'):
                assert flag not in line, line
    value = CACHE_LINE.split('=', 1)[1].strip('"')
    assert 'RUNNER_TEMP' not in value and 'kf-venv' not in value, value
    assert value.startswith('$HOME/'), value
    home_check = code.index('if [[ -z "${HOME:-}" ]]; then')
    assert home_check < cache_at
    assert code[home_check + 1].startswith('echo "::error::HOME is not set')
    assert code[home_check + 2] == 'exit 1'


def test_both_workflows_take_the_ready_for_review_types():
    for name in ('ci', 'hardware'):
        _, doc = _load(name)
        assert_triggers(name, doc)


def test_every_job_skips_drafts_and_keeps_main_pushes():
    for name in ('ci', 'hardware'):
        _, doc = _load(name)
        assert_job_gates(name, doc)


def test_ready_for_review_cancels_the_stale_pr_run():
    for name in ('ci', 'hardware'):
        _, doc = _load(name)
        assert_ready_shares_the_pr_group(doc)


def test_ci_runs_on_cpu_runners_and_hardware_on_gpu():
    assert_runner_split(_load('ci')[1], _load('hardware')[1])


def test_the_pip_cache_is_stable_and_outside_the_job():
    assert_pip_cache(SETUP.read_text(encoding='utf-8'))


def test_loose_equality_matches_github():
    assert loose_equal(None, False) is True
    assert loose_equal(None, 0) is True
    assert loose_equal('PR', 'pr') is True
    assert loose_equal('', 0) is True
    assert loose_equal('abc', 0) is False
    assert evaluate(GUARD, ctx_for('push')) is True
    assert evaluate(GUARD, ctx_for('pull_request', 'opened', True)) is False


_BOOT_STUB = """#!/bin/bash
if [[ "$1 $2" == "-m venv" ]]; then
  mkdir -p "$3/bin" "$3/lib/site"
  cp "$STUB_VENV_PY" "$3/bin/python"
  chmod +x "$3/bin/python"
  exit 0
fi
exit 3
"""
_VENV_STUB = """#!/bin/bash
if [[ "$1 $2" == "-m pip" ]]; then
  { echo "PIP_CACHE_DIR=${PIP_CACHE_DIR:-}"; printf '%s\\n' "$@"; } > "$STUB_LOG"
  exit 0
fi
if [[ "$1" == "-c" ]]; then
  case "$2" in
    *version_info*) echo 3.12 ;;
    *purelib*) echo "$(dirname "$0")/../lib/site" ;;
  esac
  exit 0
fi
exit 3
"""


@pytest.mark.skipif(sys.platform != 'linux', reason='bash runner script')
def test_the_setup_script_hands_pip_the_stable_cache(tmp_path):
    """Run the real script with stub interpreters; read what pip got."""
    boot = tmp_path / 'boot' / 'python'
    boot.parent.mkdir()
    boot.write_text(_BOOT_STUB, encoding='utf-8')
    boot.chmod(0o755)
    venv_py = tmp_path / 'venv-python'
    venv_py.write_text(_VENV_STUB, encoding='utf-8')
    home, temp = tmp_path / 'home', tmp_path / 'temp'
    home.mkdir()
    temp.mkdir()
    log = tmp_path / 'pip.log'
    result = subprocess.run(
        ['bash', str(SETUP), '-e', '.[dev,ui]', '-c', 'ci/constraints-qt.txt'],
        capture_output=True, text=True, timeout=60, check=False, env={
            'PATH': os.environ.get('PATH', '/usr/bin:/bin'),
            'HOME': str(home), 'RUNNER_TEMP': str(temp),
            'GITHUB_PATH': str(tmp_path / 'github_path'),
            'RUNNER_NAME': 'kf-runner-cpu-1', 'KF_BOOTSTRAP_PYTHON': str(boot),
            'STUB_VENV_PY': str(venv_py), 'STUB_LOG': str(log),
        })
    assert result.returncode == 0, result
    got = log.read_text(encoding='utf-8').splitlines()
    cache = home / '.cache' / 'kf-pip'
    assert got[0] == f'PIP_CACHE_DIR={cache}'
    assert got[1:] == ['-m', 'pip', 'install', '--no-user', '-e', '.[dev,ui]',
                       '-c', 'ci/constraints-qt.txt', '-q']
    assert cache.is_dir() and not any(cache.iterdir())
    assert (temp / 'kf-venv' / 'bin' / 'python').is_file()
    assert not str(cache).startswith(str(temp))


def test_each_mutant_fails_the_pins():
    """One mutant per property. A survivor means the check is decorative."""
    docs = {name: _load(name)[1] for name in ('ci', 'hardware')}
    setup = SETUP.read_text(encoding='utf-8')

    def dies(check, doc, mutate) -> None:
        trial = copy.deepcopy(doc)
        mutate(trial)
        try:
            check(trial)
        except (AssertionError, KeyError, TypeError, AttributeError):
            return
        raise AssertionError('mutant survived')

    def set_types(value):
        return lambda t: _trigger(t)['pull_request'].__setitem__('types', value)

    def set_if(job, value):
        return lambda t: t['jobs'][job].__setitem__('if', value)

    for name, doc in docs.items():
        triggers = lambda t, n=name: assert_triggers(n, t)  # noqa: E731
        gates = lambda t, n=name: assert_job_gates(n, t)  # noqa: E731
        dies(triggers, doc, set_types(PR_TYPES[:3]))
        dies(triggers, doc, set_types(PR_TYPES + ['edited']))
        dies(triggers, doc, set_types(['ready_for_review']))
        dies(triggers, doc, lambda t: _trigger(t)['pull_request'].pop('types'))
        dies(triggers, doc, lambda t: _trigger(t).__setitem__(
            'push', {'branches': ['main', 'dev']}))
        for job in doc['jobs']:
            dies(gates, doc, lambda t, j=job: t['jobs'][j].pop('if'))
            dies(gates, doc, set_if(
                job, 'github.event.pull_request.draft == false'))
            dies(gates, doc, set_if(job, GUARD.replace('== false', '== true')))
            dies(gates, doc, set_if(job, GUARD.replace('||', '&&')))
            dies(gates, doc, set_if(job, GUARD.replace(
                "!= 'pull_request'", "== 'pull_request'")))
            dies(gates, doc, set_if(
                job, "github.event_name == 'push' || !github.event.pull_request.draft"))
        ready = assert_ready_shares_the_pr_group
        dies(ready, doc, lambda t: t['concurrency'].__setitem__(
            'group', '${{ github.workflow }}-${{ github.event.action }}-${{ github.ref }}'))
        dies(ready, doc, lambda t: t['concurrency'].__setitem__(
            'group', '${{ github.workflow }}-${{ github.run_id }}'))
        dies(ready, doc, lambda t: t['concurrency'].__setitem__(
            'cancel-in-progress', "${{ github.event.action == 'synchronize' }}"))
    hw_gates = lambda t: assert_job_gates('hardware', t)  # noqa: E731
    dies(hw_gates, docs['hardware'], set_if('full', GUARD))
    dies(hw_gates, docs['hardware'], set_if('quick', GUARD))
    dies(hw_gates, docs['hardware'], set_if('fem', GUARD))
    # full before 2026-09-27: push only, so no dispatch could prove it.
    dies(hw_gates, docs['hardware'], set_if(
        'full', "github.event_name == 'push' && (" + GUARD + ')'))
    dies(hw_gates, docs['hardware'], set_if(
        'quick', "(github.event_name == 'pull_request' || "
        "github.event_name == 'workflow_dispatch') && (" + GUARD + ')'))
    dies(hw_gates, docs['hardware'], set_if(
        'full', "github.event_name != 'pull_request' && (" + GUARD + ')'))
    dies(hw_gates, docs['hardware'], set_if(
        'fem', "(github.event_name == 'pull_request' || "
        "github.event_name == 'workflow_dispatch') && (" + GUARD + ')'))
    # full on any labeled event, or on a fork, or without checking out head.
    dies(hw_gates, docs['hardware'], set_if(
        'full', "(github.event_name == 'push' || "
        "github.event_name == 'workflow_dispatch' || "
        "(github.event_name == 'pull_request' && "
        "github.event.action == 'labeled')) && (" + GUARD + ')'))
    dies(hw_gates, docs['hardware'], set_if(
        'full', "(github.event_name == 'push' || "
        "github.event_name == 'workflow_dispatch' || "
        "(github.event_name == 'pull_request' && "
        "github.event.action == 'labeled' && "
        "github.event.label.name == 'hw-full')) && (" + GUARD + ')'))
    dies(hw_gates, docs['hardware'], set_if(
        'quick', "github.event_name == 'pull_request' && (" + GUARD + ')'))
    dies(hw_gates, docs['hardware'], set_if(
        'fem', "github.event_name == 'pull_request' && (" + GUARD + ')'))
    dies(hw_gates, docs['hardware'], set_if(
        'quarantine', "github.event_name == 'pull_request' && (" + GUARD + ')'))
    dies(hw_gates, docs['hardware'], set_if(
        'quarantine',
        "github.event_name == 'schedule' && (" + GUARD + ')'))
    dies(hw_gates, docs['hardware'], set_if(
        'quarantine', "github.event_name == 'schedule'"))
    dies(hw_gates, docs['hardware'], set_if(
        'laptop-display', "github.event_name == 'pull_request' && (" + GUARD + ')'))
    dies(hw_gates, docs['hardware'], set_if(
        'laptop-display',
        "github.event_name == 'schedule' && (" + GUARD + ')'))
    dies(hw_gates, docs['hardware'], set_if(
        'laptop-display',
        "github.event_name == 'workflow_dispatch' && (" + GUARD + ')'))
    dies(hw_gates, docs['hardware'], set_if(
        'laptop-display',
        "(github.event_name == 'push' || github.event_name == 'schedule' || "
        "github.event_name == 'workflow_dispatch' || "
        "(github.event_name == 'pull_request' && "
        "github.event.action == 'labeled' && "
        "github.event.label.name == 'hw-full' && "
        "github.event.pull_request.head.repo.full_name == github.repository)) "
        "&& (" + GUARD + ')'))
    dies(hw_gates, docs['hardware'], set_if(
        'full', "(github.event_name == 'push' || "
        "github.event_name == 'workflow_dispatch' || "
        "(github.event_name == 'pull_request' && "
        "github.event.action == 'labeled' && "
        "github.event.label.name == 'hw-full' && "
        "github.event.pull_request.head.repo.full_name == github.repository)) "
        "&& (" + GUARD + ')'))
    dies(hw_gates, docs['hardware'], lambda t: t['jobs']['full']['steps'][0]
         .__setitem__('with', {'ref': '${{ github.sha }}'}))
    dies(hw_gates, docs['hardware'], lambda t: t['jobs']['quick']['steps'][0]
         .__setitem__('with', {
             'ref': '${{ github.event.pull_request.head.sha || github.sha }}'}))
    dies(lambda t: assert_triggers('hardware', t), docs['hardware'],
         lambda t: _trigger(t).pop('workflow_dispatch'))
    dies(lambda t: assert_triggers('hardware', t), docs['hardware'],
         lambda t: _trigger(t).pop('schedule'))
    dies(lambda t: assert_triggers('hardware', t), docs['hardware'],
         lambda t: _trigger(t).__setitem__(
             'schedule', [{'cron': '0 8 * * *'}]))
    dies(lambda t: assert_triggers('hardware', t), docs['hardware'],
         lambda t: _trigger(t).__setitem__(
             'workflow_dispatch', {'inputs': {'ref': {'type': 'string'}}}))
    dies(lambda t: assert_triggers('hardware', t), docs['hardware'],
         set_types(PR_TYPES))
    dies(lambda t: assert_triggers('hardware', t), docs['hardware'],
         set_types(HARDWARE_PR_TYPES + ['unlabeled']))
    dies(lambda t: assert_triggers('ci', t), docs['ci'],
         set_types(PR_TYPES + ['labeled']))
    dies(lambda t: assert_triggers('ci', t), docs['ci'],
         lambda t: _trigger(t).__setitem__('workflow_dispatch', None))
    ci_gates = lambda t: assert_job_gates('ci', t)  # noqa: E731
    dies(ci_gates, docs['ci'], set_if('skip-tokens', GUARD))
    dies(ci_gates, docs['ci'], set_if('targeted', "github.event_name == 'pull_request' && ("
                                      + GUARD + ')'))
    dies(lambda t: assert_triggers('hardware', t), docs['hardware'],
         lambda t: _trigger(t)['pull_request'].pop('paths'))
    dies(lambda t: assert_triggers('ci', t), docs['ci'],
         lambda t: _trigger(t)['pull_request'].__setitem__('paths', ['x/**']))

    def split_dies(workflow, job, value):
        trial = copy.deepcopy(docs)
        trial[workflow]['jobs'][job]['runs-on'] = value
        try:
            assert_runner_split(trial['ci'], trial['hardware'])
        except (AssertionError, KeyError, TypeError):
            return
        raise AssertionError(f'split mutant survived: {workflow} {job} {value!r}')

    for job in CI_JOBS:
        split_dies('ci', job, ['self-hosted', 'linux'])
        split_dies('ci', job, ['self-hosted', 'linux', 'gpu'])
        split_dies('ci', job, ['self-hosted', 'linux', 'cpu', 'gpu'])
        split_dies('ci', job, ['self-hosted', 'cpu'])
        split_dies('ci', job, 'self-hosted, linux, cpu')
    for job in HARDWARE_JOBS:
        split_dies('hardware', job, ['self-hosted', 'linux'])
        split_dies('hardware', job, ['self-hosted', 'linux', 'cpu'])
        split_dies('hardware', job, ['self-hosted', 'linux', 'gpu', 'cpu'])
        split_dies('hardware', job, ['self-hosted', 'linux', 'kf-hw-quick', 'cpu'])
    split_dies('hardware', 'quick', ['self-hosted', 'linux', 'gpu'])
    split_dies('hardware', 'quick', ['self-hosted', 'linux', 'kf-hw-quick', 'gpu'])
    split_dies('hardware', 'full', ['self-hosted', 'linux', 'kf-hw-quick'])
    split_dies('hardware', 'full', ['self-hosted', 'linux', 'gpu'])
    split_dies('hardware', 'laptop-display', ['self-hosted', 'linux', 'gpu'])
    split_dies('hardware', 'start-t4', ['self-hosted', 'linux', 'gpu'])
    split_dies('hardware', 'start-t4', ['self-hosted', 'linux', 'kf-hw-full'])
    split_dies('hardware', 'fem', ['self-hosted', 'linux', 'gpu'])
    split_dies('hardware', 'fem', ['self-hosted', 'linux', 'kf-hw-quick'])
    split_dies('hardware', 'fem', ['self-hosted', 'linux', 'kf-fem', 'gpu'])
    split_dies('hardware', 'quick', ['self-hosted', 'linux', 'kf-fem'])
    split_dies('hardware', 'quarantine', ['self-hosted', 'linux', 'kf-hw-quick'])
    for job in CI_JOBS:
        split_dies('ci', job, ['self-hosted', 'linux', 'kf-hw-quick'])

    def cache_dies(old, new):
        assert old in setup, old
        try:
            assert_pip_cache(setup.replace(old, new, 1))
        except AssertionError:
            return
        raise AssertionError(f'cache mutant survived: {old!r} -> {new!r}')

    cache_dies(CACHE_LINE, 'export PIP_CACHE_DIR="$RUNNER_TEMP/kf-pip"')
    cache_dies(CACHE_LINE, 'export PIP_CACHE_DIR="$RUNNER_TEMP/kf-venv/pip-cache"')
    cache_dies(CACHE_LINE, 'export PIP_CACHE_DIR="${RUNNER_TOOL_CACHE}/kenforma-pip-cache"')
    cache_dies(CACHE_LINE + '\n', '')
    cache_dies('mkdir -p "$PIP_CACHE_DIR"\n', '')
    cache_dies('--no-user "$@" -q', '--no-user --no-cache-dir "$@" -q')
    cache_dies('--no-user "$@" -q', '--no-user --target "$PIP_CACHE_DIR" "$@" -q')
    cache_dies('mkdir -p "$PIP_CACHE_DIR"\n',
               'mkdir -p "$PIP_CACHE_DIR"\nexport PIP_CACHE_DIR="$RUNNER_TEMP/c"\n')
    cache_dies('  exit 1\nfi\nexport PIP_CACHE_DIR', '  true\nfi\nexport PIP_CACHE_DIR')
    moved = setup.replace(CACHE_LINE + '\n', '').replace(
        PIP_LINE + '\n', PIP_LINE + '\n' + CACHE_LINE + '\n')
    try:
        assert_pip_cache(moved)
    except AssertionError:
        pass
    else:
        raise AssertionError('cache set after pip survived')
