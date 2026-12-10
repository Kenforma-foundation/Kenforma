"""
tests/test_ci_concurrency.py
============================
The laptop runner's concurrency groups, pinned.

``ci.yml`` and ``hardware.yml`` both run on Andrew's one self-hosted
runner. A PR push must cancel that PR's stale run, or the queue fills
with superseded heads. A push to main must never be cancelled or
replaced. A concurrency group holds one running and one *pending*
run, and a newer pending run replaces the older one even when
``cancel-in-progress`` is false. So every event other than
``pull_request`` needs a group of its own, unique to the run.

The group expression is evaluated here, not string-matched: a small
evaluator for the subset of GitHub expressions these two blocks use
renders ``group`` and ``cancel-in-progress`` for each trigger the
workflow has (plus ``workflow_dispatch`` and ``schedule``).

``github.ref`` for a pull_request run is ``refs/pull/<number>/merge``.
Two PRs from different forks can share a head branch name, so the
head ref alone would put them in one group. The number keeps them
apart.

hardware.yml uses ``hw-pr-<number>`` for a PR synchronize (unique
``hw-<run_id>`` for every other event) so a merge burst cannot
collapse main or nightly. Only the ``hw-full`` label uses
``hw-pr-<number>-full``; any other label is ``hw-<run_id>``.

hardware.yml's ``full`` job also has a job-level group (Lead,
2026-09-27): ``hw-full-main`` for pushes to main, with
``cancel-in-progress: false``. One full job runs, only the newest waits,
and nothing running is cancelled, so a merge burst cannot stack
45-minute full jobs ahead of every PR's quick run. A ``workflow_dispatch``
renders ``hw-full-dispatch-<ref>`` instead, so a proof dispatch is never
replaced by a main push, nor a main push by a dispatch. A hw-full
label renders ``hw-full-label-<ref>``, so it never shares the
dispatch or main-push group. ``quick``, the workflow-level blocks and
ci.yml carry no such group.

Owned by the QA seat. Pure Python; reads the two workflow files.
"""

from __future__ import annotations

import copy
import re
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
CI = REPO_ROOT / '.github' / 'workflows' / 'ci.yml'
HARDWARE = REPO_ROOT / '.github' / 'workflows' / 'hardware.yml'
WORKFLOWS = ('ci', 'hardware')
NON_PR_EVENTS = ('push', 'workflow_dispatch', 'schedule')


def _load(name: str) -> tuple[str, dict]:
    # Imported here so the module collects without PyYAML, like
    # tests/test_hardware_path_filter.py. Direct reads of CI and
    # HARDWARE so tests/ci_targeted_subset.py's scan sees ci.yml.
    import yaml
    if name == 'ci':
        text = CI.read_text(encoding='utf-8')
    else:
        text = HARDWARE.read_text(encoding='utf-8')
    return text, yaml.safe_load(text)


def _triggers(doc: dict) -> tuple[str, ...]:
    # PyYAML reads the bare key ``on`` as True.
    on = doc.get('on', doc.get(True))
    if isinstance(on, str):
        return (on,)
    return tuple(on)


_TOKEN = re.compile(
    r"\s*(?:(?P<str>'(?:[^']|'')*')|(?P<num>\d+)|(?P<op>==|!=|&&|\|\||[!().,])"
    r"|(?P<name>[A-Za-z_][A-Za-z0-9_-]*))")


def _tokens(expr: str) -> list[str]:
    out: list[str] = []
    pos = 0
    while pos < len(expr.rstrip()):
        match = _TOKEN.match(expr, pos)
        if not match:
            raise AssertionError(f'unsupported expression: {expr!r}')
        out.append(match.group().strip())
        pos = match.end()
    return out


def _evaluate(expr: str, ctx: dict):
    """GitHub expression subset: literals, contexts, format, ! == != && ||."""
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
            left = left if left else right
        return left

    def and_():
        left = eq()
        while peek() == '&&':
            take()
            right = eq()
            left = right if left else left
        return left

    def eq():
        left = unary()
        if peek() in ('==', '!='):
            op = take()
            right = unary()
            same = str(left).lower() == str(right).lower()
            return same if op == '==' else not same
        return left

    def unary():
        if peek() == '!':
            take()
            return not unary()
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
        value = ctx[tok]
        while peek() == '.':
            take()
            key = take()
            value = value.get(key) if isinstance(value, dict) else None
        return value

    value = or_()
    assert pos == len(toks), f'trailing tokens in {expr!r}'
    return value


def _render(template, ctx: dict) -> str:
    text = str(template)
    whole = re.fullmatch(r'\s*\$\{\{(.*)\}\}\s*', text, re.S)
    if whole and '${{' not in whole.group(1):
        return _evaluate(whole.group(1), ctx)
    return re.sub(r'\$\{\{(.*?)\}\}', lambda m: str(_evaluate(m.group(1), ctx)), text)


def _ctx(workflow: str, event: str, run_id: int, number: int = 4242,
         head_ref: str = 'feature', action: str | None = None,
         label: str | None = None) -> dict:
    github = {
        'workflow': workflow,
        'event_name': event,
        'run_id': run_id,
        'sha': 'a' * 40,
        'ref': 'refs/heads/main',
        'head_ref': '',
        'event': {},
    }
    if event == 'pull_request':
        ev = {'action': action, 'pull_request': {'number': number}}
        if label is not None:
            ev['label'] = {'name': label}
        github.update(ref=f'refs/pull/{number}/merge', head_ref=head_ref,
                      event=ev)
    return {'github': github}


def _group_and_cancel(doc: dict, ctx: dict) -> tuple[str, bool]:
    block = doc['concurrency']
    group = _render(block['group'], ctx)
    cancel = _render(block.get('cancel-in-progress', False), ctx)
    return str(group), cancel is True or str(cancel).lower() == 'true'


def assert_concurrency(name: str, doc: dict) -> None:
    if name == 'hardware':
        assert_hardware_concurrency(doc)
        return
    block = doc.get('concurrency')
    assert isinstance(block, dict), f'{name}: no top-level concurrency block'
    assert 'github.workflow' in str(block.get('group', '')), name
    events = set(_triggers(doc)) | {'pull_request', *NON_PR_EVENTS}

    pr1 = _group_and_cancel(doc, _ctx(name, 'pull_request', 101))
    pr2 = _group_and_cancel(doc, _ctx(name, 'pull_request', 102))
    assert pr1 == pr2, f'{name}: two runs of one PR must share a group'
    assert pr1[1] is True, f'{name}: a PR push must cancel the stale run'
    assert pr1[0].startswith(f'{name}-'), f'{name}: group lacks the workflow'
    assert '4242' in pr1[0], f'{name}: PR group lacks the PR number'
    fork = _group_and_cancel(doc, _ctx(name, 'pull_request', 103, number=4243))
    assert fork[0] != pr1[0], f'{name}: PRs sharing a head ref share a group'
    other = _group_and_cancel(doc, _ctx('other', 'pull_request', 101))
    assert other[0] != pr1[0], f'{name}: group is not scoped to the workflow'

    for event in sorted(events - {'pull_request'}):
        run1 = _group_and_cancel(doc, _ctx(name, event, 201))
        run2 = _group_and_cancel(doc, _ctx(name, event, 202))
        assert run1[1] is False and run2[1] is False, f'{name}: {event} cancels'
        assert run1[0] != run2[0], f'{name}: {event} runs share a group'
        assert run1[0] != pr1[0], f'{name}: {event} shares the PR group'


def assert_hardware_concurrency(doc: dict) -> None:
    """PR runs share hw-pr-<n>; non-PR runs each get hw-<run_id>.

    Only the hw-full label uses hw-pr-<n>-full so a synchronize does
    not cancel it. Any other label is hw-<run_id> and cannot cancel
    a running hw-full. Main, nightly and dispatch never share a
    group and never cancel.
    """
    block = doc.get('concurrency')
    assert isinstance(block, dict), 'hardware: no top-level concurrency block'
    group = str(block.get('group', ''))
    assert 'github.run_id' in group, group
    assert "format(" in group and 'pr-{0}' in group, group
    assert "github.event.label.name == 'hw-full'" in group, group
    assert group.strip().startswith('hw-'), group

    pr1 = _group_and_cancel(doc, _ctx('hardware', 'pull_request', 101))
    pr2 = _group_and_cancel(doc, _ctx('hardware', 'pull_request', 102))
    assert pr1 == pr2 == ('hw-pr-4242', True), (pr1, pr2)
    fork = _group_and_cancel(doc, _ctx('hardware', 'pull_request', 103,
                                      number=4243))
    assert fork[0] == 'hw-pr-4243', fork

    for event in NON_PR_EVENTS:
        run1 = _group_and_cancel(doc, _ctx('hardware', event, 201))
        run2 = _group_and_cancel(doc, _ctx('hardware', event, 202))
        assert run1[1] is False and run2[1] is False, f'hardware: {event} cancels'
        assert run1[0] == 'hw-201' and run2[0] == 'hw-202', (event, run1, run2)
        assert run1[0] != run2[0], f'hardware: {event} runs share a group'
        assert run1[0] != pr1[0], f'hardware: {event} shares the PR group'

    labeled1 = _group_and_cancel(
        doc, _ctx('hardware', 'pull_request', 104, action='labeled',
                  label='hw-full'))
    labeled2 = _group_and_cancel(
        doc, _ctx('hardware', 'pull_request', 105, action='labeled',
                  label='hw-full'))
    assert labeled1[0] == labeled2[0] == 'hw-pr-4242-full', labeled1
    assert labeled1[0] != pr1[0], 'hardware: labeled shares the PR group'
    assert labeled1[1] is True, labeled1
    other1 = _group_and_cancel(
        doc, _ctx('hardware', 'pull_request', 106, action='labeled',
                  label='parked'))
    other2 = _group_and_cancel(
        doc, _ctx('hardware', 'pull_request', 107, action='labeled',
                  label='docs'))
    assert other1[0] == 'hw-106' and other2[0] == 'hw-107', (other1, other2)
    assert other1[0] != labeled1[0], 'hardware: other label cancels hw-full'
    assert other1[0] != pr1[0], 'hardware: other label cancels the PR group'


def test_hardware_pr_runs_share_a_group_and_non_pr_runs_do_not():
    """A1/N4: one PR group; unique groups for push, nightly, dispatch."""
    _, doc = _load('hardware')
    assert_hardware_concurrency(doc)
    pr_a = _group_and_cancel(doc, _ctx('hardware', 'pull_request', 11, number=7))
    pr_b = _group_and_cancel(doc, _ctx('hardware', 'pull_request', 12, number=7))
    assert pr_a[0] == pr_b[0] == 'hw-pr-7'
    assert pr_a[1] is True
    push_a = _group_and_cancel(doc, _ctx('hardware', 'push', 21))
    push_b = _group_and_cancel(doc, _ctx('hardware', 'push', 22))
    night = _group_and_cancel(doc, _ctx('hardware', 'schedule', 23))
    dispatch = _group_and_cancel(doc, _ctx('hardware', 'workflow_dispatch', 24))
    assert {push_a[0], push_b[0], night[0], dispatch[0]} == {
        'hw-21', 'hw-22', 'hw-23', 'hw-24'}
    labeled = _group_and_cancel(
        doc, _ctx('hardware', 'pull_request', 13, number=7, action='labeled',
                  label='hw-full'))
    assert labeled[0] == 'hw-pr-7-full'
    assert labeled[0] != pr_a[0]
    other = _group_and_cancel(
        doc, _ctx('hardware', 'pull_request', 14, number=7, action='labeled',
                  label='parked'))
    assert other[0] == 'hw-14'
    assert other[0] != labeled[0]
    assert other[0] != pr_a[0]


@pytest.mark.parametrize('name', WORKFLOWS)
def test_the_concurrency_block_cancels_only_stale_pr_runs(name):
    text, doc = _load(name)
    assert doc['name'] == name
    assert re.search(r'^concurrency:$', text, re.M), name
    assert_concurrency(name, doc)


@pytest.mark.parametrize('name', WORKFLOWS)
def test_each_mutant_fails_the_pin(name):
    """One mutant per property. A survivor means the check is decorative."""
    _, doc = _load(name)
    group = doc['concurrency']['group']

    def dies(mutate) -> None:
        trial = copy.deepcopy(doc)
        mutate(trial)
        try:
            assert_concurrency(name, trial)
        except AssertionError:
            return
        raise AssertionError('mutant survived')

    def set_group(value):
        return lambda trial: trial['concurrency'].__setitem__('group', value)

    dies(lambda trial: trial.pop('concurrency'))
    dies(lambda trial: trial['concurrency'].__setitem__('cancel-in-progress', True))
    dies(lambda trial: trial['concurrency'].__setitem__('cancel-in-progress', False))
    if name == 'hardware':
        dies(set_group('${{ github.ref }}'))
        dies(set_group('hw-${{ github.ref }}'))
        dies(set_group('hw-${{ github.run_id }}'))
        dies(set_group(
            'hw-${{ github.event.pull_request.number || github.ref }}'))
        dies(set_group('${{ github.workflow }}-${{ github.ref }}'))
        dies(set_group(
            "hw-${{ github.event.pull_request.number && "
            "format('pr-{0}', github.event.pull_request.number) || "
            "github.run_id }}"))
        # Any labeled event in the -full group: adding parked cancels hw-full.
        dies(set_group(
            "hw-${{ github.event.pull_request.number && "
            "format(github.event.action == 'labeled' && 'pr-{0}-full' "
            "|| 'pr-{0}', github.event.pull_request.number) || "
            "github.run_id }}"))
        # Name-gated -full, but other labels still share the PR group.
        dies(set_group(
            "hw-${{ github.event.pull_request.number && "
            "format(github.event.action == 'labeled' && "
            "github.event.label.name == 'hw-full' && 'pr-{0}-full' "
            "|| 'pr-{0}', github.event.pull_request.number) || "
            "github.run_id }}"))
        return
    dies(set_group(group.replace('github.run_id', 'github.ref')))
    dies(set_group(group.replace('github.run_id', 'github.sha')))
    dies(set_group(group.replace(
        "github.event_name == 'pull_request' && github.event.action != 'labeled' && github.ref",
        "github.event_name == 'pull_request' && github.event.action != 'labeled' && github.head_ref")
        if "github.event.action != 'labeled' && github.ref" in str(group)
        else group.replace("github.event_name == 'pull_request' && github.ref",
                           "github.event_name == 'pull_request' && github.head_ref")))
    dies(set_group(group.replace('${{ github.workflow }}', name)
                   .replace(name + '-', 'x-')))
    dies(set_group('${{ github.workflow }}-${{ github.ref }}'))


def test_the_evaluator_short_circuits_like_github():
    ctx = {'github': {'event_name': 'push', 'run_id': 5, 'ref': 'r'}}
    assert _evaluate("github.event_name == 'pull_request' && github.ref || github.run_id",
                     ctx) == 5
    assert _evaluate("github.event_name == 'PUSH' && format('x-{0}', github.ref)",
                     ctx) == 'x-r'
    assert _evaluate("!(github.event_name != 'push')", ctx) is True


# ── hardware.yml full: one running, newest pending ──────────────────

FULL_MAIN_GROUP = 'hw-full-main'
FULL_DISPATCH_PREFIX = 'hw-full-dispatch-'
FULL_LABEL_PREFIX = 'hw-full-label-'


def _full_group(job: dict, event: str, run_id: int,
                ref: str = 'refs/heads/main',
                action: str | None = None) -> tuple[str, bool]:
    ctx = _ctx('hardware', event, run_id, action=action)
    ctx['github']['ref'] = ref
    block = job['concurrency']
    group = _render(block['group'], ctx)
    cancel = block.get('cancel-in-progress')
    return str(group), cancel


def assert_full_job_concurrency(hardware: dict, ci: dict) -> None:
    jobs = hardware['jobs']
    for name, job in jobs.items():
        if name != 'full':
            assert 'concurrency' not in job, f'hardware {name} has a job group'
    for name, job in ci['jobs'].items():
        assert 'concurrency' not in job, f'ci {name} has a job group'
    # Top-level group may name the hw-full *label*, but must not be
    # any job-level -full group (QA2 N2: not only hw-full-nightly).
    forbidden_top = (
        FULL_MAIN_GROUP, 'hw-full-nightly',
        'hw-full-dispatch', 'hw-full-label',
    )
    for name, doc in (('hardware', hardware), ('ci', ci)):
        top = str((doc.get('concurrency') or {}).get('group', ''))
        for forbidden in forbidden_top:
            assert forbidden not in top, (
                f'{name}: {forbidden} at workflow level')
    block = jobs['full'].get('concurrency')
    assert isinstance(block, dict), 'full has no job-level concurrency'
    assert set(block) == {'group', 'cancel-in-progress'}, sorted(block)
    # A literal false: never an expression that is true for some event.
    assert block['cancel-in-progress'] is False, block['cancel-in-progress']

    push1 = _full_group(jobs['full'], 'push', 301)
    push2 = _full_group(jobs['full'], 'push', 302)
    assert push1[0] == push2[0] == FULL_MAIN_GROUP, (push1, push2)
    nightly = _full_group(jobs['full'], 'schedule', 303)
    nightly2 = _full_group(jobs['full'], 'schedule', 304)
    assert nightly[0] == nightly2[0] == 'hw-full-nightly', (nightly, nightly2)
    assert nightly[0] != FULL_MAIN_GROUP, nightly
    branch = 'refs/heads/qa/hardware-full-jax'
    one = _full_group(jobs['full'], 'workflow_dispatch', 401, ref=branch)
    two = _full_group(jobs['full'], 'workflow_dispatch', 402, ref=branch)
    assert one[0] == two[0] == FULL_DISPATCH_PREFIX + branch, (one, two)
    other = _full_group(jobs['full'], 'workflow_dispatch', 403,
                        ref='refs/heads/qa/other')
    assert other[0] != one[0], 'dispatches on two refs share a group'
    # A dispatch from main still does not share the push group.
    on_main = _full_group(jobs['full'], 'workflow_dispatch', 404)
    assert on_main[0] != FULL_MAIN_GROUP, on_main
    assert on_main[0].startswith(FULL_DISPATCH_PREFIX), on_main
    merge_ref = 'refs/pull/4242/merge'
    labeled = _full_group(jobs['full'], 'pull_request', 501,
                          ref=merge_ref, action='labeled')
    labeled2 = _full_group(jobs['full'], 'pull_request', 502,
                           ref=merge_ref, action='labeled')
    assert labeled[0] == labeled2[0] == FULL_LABEL_PREFIX + merge_ref, labeled
    other_pr = _full_group(jobs['full'], 'pull_request', 503,
                           ref='refs/pull/99/merge', action='labeled')
    assert other_pr[0] != labeled[0], 'two PRs share the label full group'
    dispatch_merge = _full_group(jobs['full'], 'workflow_dispatch', 504,
                                 ref=merge_ref)
    assert dispatch_merge[0] != labeled[0], 'label full shares the dispatch group'
    assert labeled[0] != FULL_MAIN_GROUP, labeled


def test_full_has_one_running_newest_pending_group():
    _, hardware = _load('hardware')
    _, ci = _load('ci')
    assert_full_job_concurrency(hardware, ci)


def test_each_full_group_mutant_fails_the_pin():
    """One mutant per property. A survivor means the check is decorative."""
    _, hardware = _load('hardware')
    _, ci = _load('ci')
    block = hardware['jobs']['full']['concurrency']

    def dies(mutate, which: str = 'hardware') -> None:
        trial = {'hardware': copy.deepcopy(hardware), 'ci': copy.deepcopy(ci)}
        mutate(trial[which])
        try:
            assert_full_job_concurrency(trial['hardware'], trial['ci'])
        except (AssertionError, KeyError):
            return
        raise AssertionError('mutant survived')

    def full(trial):
        return trial['jobs']['full']['concurrency']

    def set_group(value):
        return lambda trial: full(trial).__setitem__('group', value)

    dies(lambda trial: trial['jobs']['full'].pop('concurrency'))
    dies(lambda trial: full(trial).__setitem__('cancel-in-progress', True))
    dies(lambda trial: full(trial).__setitem__('cancel-in-progress', 'true'))
    dies(lambda trial: full(trial).__setitem__(
        'cancel-in-progress', "${{ github.event_name == 'workflow_dispatch' }}"))
    dies(lambda trial: full(trial).pop('cancel-in-progress'))
    # Shared with dispatch: a main push would drop a pending proof run.
    dies(set_group(FULL_MAIN_GROUP))
    # Per run: no dedupe, the burst queues again.
    dies(set_group('${{ github.event_name == \'push\' && \'hw-full-main\' '
                   '|| github.run_id }}'))
    dies(set_group('hw-full-main-${{ github.run_id }}'))
    dies(set_group(block['group'].replace('hw-full-main', 'hw-full')))
    dies(set_group(block['group'].replace('github.ref', 'github.workflow')))
    # Old dispatch fallback: a labeled full would share a dispatch group.
    dies(set_group("${{ github.event_name == 'push' && 'hw-full-main' "
                   "|| format('hw-full-dispatch-{0}', github.ref) }}"))
    # Nightly falling through to the label group, or sharing main.
    dies(set_group(block['group'].replace(
        "github.event_name == 'schedule' && 'hw-full-nightly' || ", '')))
    dies(set_group(block['group'].replace('hw-full-nightly', 'hw-full-main')))
    dies(set_group(block['group'].replace('hw-full-label', 'hw-full-dispatch')))
    # Workflow-level group naming a job-level -full group (not only nightly).
    dies(lambda trial: trial['concurrency'].__setitem__(
        'group', f"{trial['concurrency']['group']}-hw-full-label"))
    dies(lambda trial: trial['concurrency'].__setitem__(
        'group', f"{trial['concurrency']['group']}-hw-full-main"))
    dies(lambda trial: trial['concurrency'].__setitem__(
        'group', f"{trial['concurrency']['group']}-hw-full-dispatch"))
    # On quick too, moved to quick, or at workflow level.
    dies(lambda trial: trial['jobs']['quick'].__setitem__(
        'concurrency', copy.deepcopy(block)))
    dies(lambda trial: trial['jobs']['quick'].__setitem__(
        'concurrency', trial['jobs']['full'].pop('concurrency')))
    dies(lambda trial: trial.__setitem__('concurrency', copy.deepcopy(block)))
    dies(lambda trial: trial['jobs']['secrets'].__setitem__(
        'concurrency', copy.deepcopy(block)), which='ci')
    dies(lambda trial: trial.__setitem__('concurrency', copy.deepcopy(block)),
         which='ci')
