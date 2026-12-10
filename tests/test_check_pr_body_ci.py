"""
tests/test_check_pr_body_ci.py
==============================
QA merge-gate check 1: ``ci/check_pr_body_ci.py``.

Lead's merge step runs the script on a PR. It passes only when the
body's ``## CI`` (or ``## Tests run``) table names the head sha as a
full 40-character hex sha (a prefix or short sha fails and names the
line) with a ``ci`` run, a ``hardware`` run and a ``pr-tier``
run on it, each terminal (the pr-tier row since the three-tier plan,
Lead 2, 2026-09-28 20:52 CT; bodies from before it get one added). The fixtures are small synthetic bodies (good, stale sha,
queued, missing hardware, ...) plus #2645's real body at two states,
from the PR's edit history: head ``9144e738`` with both runs
``queued`` (the case that fired the rule-of-3; must fail) and head
``b5f677f1`` with both runs ``success`` (must pass).

The result is read from the result cell only: the column headed
Result, Conclusion, Status or Outcome, else the cell after the workflow
cell. A no-result failure names the rule it read and quotes the cell.
A ``requested`` in a labels or notes cell does not make a row pending.
Each of those properties has a source mutant that must fail.

Owned by the QA seat. Pure Python; no network (the ``--pr-number`` path is
exercised with a stub).
"""

from __future__ import annotations

import importlib.util
import io
import json
import subprocess
import sys
import types
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / 'ci' / 'check_pr_body_ci.py'
FIXTURES = REPO_ROOT / 'tests' / 'fixtures' / 'merge_gate'
BODY_9144 = FIXTURES / 'pr2645_body_9144e738.md'
BODY_B5F6 = FIXTURES / 'pr2645_body_b5f677f1.md'

HEAD = '0123456789abcdef0123456789abcdef01234567'
OLD = 'fedcba9876543210fedcba9876543210fedcba98'
PR2645_9144 = '9144e7389b51574fe78874ae29e938c53c5de57e'
PR2645_B5F6 = 'b5f677f1b3c513e4dd44fcfa75c57cac761dd727'
PR2645_3452 = '3452539a7ebb52f7e1d552da0ce226737202f23b'


def _load():
    spec = importlib.util.spec_from_file_location('check_pr_body_ci', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


mod = _load()


def _body(sha: str, ci: str = 'success', hardware: str | None = 'success',
          heading: str = '## CI', pr_tier: str | None = 'success') -> str:
    rows = [f'| 36270113784 | ci | {ci} |']
    if hardware is not None:
        rows.append(f'| 36270113875 | hardware | {hardware} |')
    if pr_tier is not None:
        rows.append(f'| 36270113999 | pr-tier | {pr_tier} |')
    return '\n'.join([
        'Moves: none', '', heading, '', f'Head `{sha}`. Runs on that sha:', '',
        '| Run | Workflow | Result |', '|---|---|---|', *rows, '',
        '## Travel-mode hold (yes/no)', '', 'no', ''])


# ── Synthetic bodies ────────────────────────────────────────────────

def test_good_body_passes():
    assert mod.check_body(_body(HEAD), HEAD) == []


def test_a_prefix_of_the_head_sha_is_rejected():
    prefix = HEAD[:12]
    problems = mod.check_body(_body(prefix), HEAD)
    assert problems
    assert all('prefix of head' in p for p in problems)
    assert any(prefix in p and f'Head `{prefix}`' in p for p in problems)
    row = '\n'.join([
        '## CI', '', f'Head `{HEAD}`.', '',
        '| Workflow | Run | Head | Result |', '|---|---|---|---|',
        f'| ci | 36270113784 | `{HEAD[:8]}` | success |',
        f'| hardware | 36270113875 | `{HEAD}` | success |',
        f'| pr-tier | 36270113999 | `{HEAD}` | success |', ''])
    row_problems = mod.check_body(row, HEAD)
    assert row_problems and HEAD[:8] in row_problems[0]
    assert '36270113784' in row_problems[0]


def test_a_full_head_sha_is_accepted():
    assert mod.check_body(_body(HEAD), HEAD) == []


def test_a_mismatched_full_sha_is_rejected():
    problems = mod.check_body(_body(OLD), HEAD)
    assert problems == [f'stale sha: the CI section names {OLD[:8]}, but head is {HEAD[:8]}']


def test_a_seven_character_token_is_not_a_head_sha():
    problems = mod.check_body(_body(HEAD[:7]), HEAD)
    assert problems and 'no head sha' in problems[0]


def test_stale_sha_fails_and_names_both_shas():
    problems = mod.check_body(_body(OLD), HEAD)
    assert problems == [f'stale sha: the CI section names {OLD[:8]}, but head is {HEAD[:8]}']


@pytest.mark.parametrize('word', ['queued', 'in_progress', 'in progress', 'pending',
                                  'Queued', '**pending**', 'waiting', 'requested'])
def test_a_non_terminal_hardware_result_fails(word):
    problems = mod.check_body(_body(HEAD, hardware=word), HEAD)
    assert len(problems) == 1, problems
    assert problems[0].startswith(f'non-terminal result on head {HEAD[:8]}: hardware')


def test_a_non_terminal_ci_result_fails():
    problems = mod.check_body(_body(HEAD, ci='queued'), HEAD)
    assert problems == [f'non-terminal result on head {HEAD[:8]}: ci run 36270113784 is queued']


@pytest.mark.parametrize('word', ['success', 'failure', 'cancelled', 'skipped', 'timed_out',
                                  '**failure**', 'success (quick; full is skipped)'])
def test_any_terminal_result_passes(word):
    assert mod.check_body(_body(HEAD, ci=word, hardware=word), HEAD) == []


def test_missing_hardware_fails_unless_docs_only():
    body = _body(HEAD, hardware=None)
    assert mod.check_body(body, HEAD) == [
        f'missing hardware run: no table row names a hardware run id on head {HEAD[:8]}']
    assert mod.check_body(body, HEAD, docs_only=True) == []


def test_docs_only_still_needs_the_ci_run():
    body = _body(HEAD).replace('| 36270113784 | ci | success |\n', '')
    problems = mod.check_body(body, HEAD, docs_only=True)
    assert problems == [f'missing ci run: no table row names a ci run id on head {HEAD[:8]}']


# ── The PR tier row (three-tier plan; Lead 2, 2026-09-28 20:52 CT) ───

def assert_pr_tier_rules(m) -> None:
    """The pr-tier row is required, read like the others, waived with
    hardware on a docs-only PR, and ``pr`` alone is no workflow."""
    assert m.check_body(_body(HEAD), HEAD) == []
    assert m.check_body(_body(HEAD, pr_tier=None), HEAD) == [
        f'missing pr-tier run: no table row names a pr-tier run id on head {HEAD[:8]}']
    assert m.check_body(_body(HEAD, pr_tier='queued'), HEAD) == [
        f'non-terminal result on head {HEAD[:8]}: pr-tier run 36270113999 is queued']
    assert m.check_body(_body(HEAD, pr_tier='failure'), HEAD) == []
    assert m.check_body(_body(HEAD, hardware=None, pr_tier=None), HEAD, docs_only=True) == []
    bare = _body(HEAD, pr_tier=None).replace(
        '| 36270113875 | hardware |', '| 36270113999 | pr | success |\n| 36270113875 | hardware |')
    assert m.check_body(bare, HEAD) == [
        f'missing pr-tier run: no table row names a pr-tier run id on head {HEAD[:8]}']
    # The retired per-PR gate's name is no substitute.
    gate = _body(HEAD, pr_tier=None).replace(
        '| 36270113875 | hardware |', '| 36270113999 | occ-gate | success |\n| 36270113875 | hardware |')
    assert m.check_body(gate, HEAD) == [
        f'missing pr-tier run: no table row names a pr-tier run id on head {HEAD[:8]}']


def test_the_pr_tier_row_is_required_and_read_like_the_others():
    assert_pr_tier_rules(mod)


def test_each_pr_tier_mutant_fails_the_pin():
    def dies(old: str, new: str) -> None:
        mutant = _mutant(old, new)
        try:
            assert_pr_tier_rules(mutant)
        except AssertionError:
            return
        raise AssertionError(f'mutant survived: {new!r}')

    # The old required set: ci and hardware only.
    dies("WORKFLOWS = ('ci', 'hardware', 'pr-tier')", "WORKFLOWS = ('ci', 'hardware')")
    # The old first-word rule: 'pr-tier' reads as 'pr' and never matches.
    dies("_WORKFLOW_WORD = re.compile(r'[a-z]+(?:-tier)?')", "_WORKFLOW_WORD = re.compile(r'[a-z]+')")
    # Any hyphenated word: 'occ-gate' would be read (and 'pr' alone too).
    dies("WORKFLOWS = ('ci', 'hardware', 'pr-tier')", "WORKFLOWS = ('ci', 'hardware', 'pr-tier', 'pr')")
    # docs-only waives the PR tier too; a mutant that requires it there dies.
    dies("wanted = ('ci',) if docs_only else WORKFLOWS",
         "wanted = ('ci', 'pr-tier') if docs_only else WORKFLOWS")


def test_a_row_with_no_result_word_fails():
    problems = mod.check_body(_body(HEAD, hardware='see above'), HEAD)
    assert problems == [f'no result on head {HEAD[:8]}: hardware run 36270113875 has no '
                        "terminal result word in the Result column: 'see above'"]


def test_no_ci_section_fails():
    body = _body(HEAD, heading='## Summary')
    problems = mod.check_body(body, HEAD)
    assert len(problems) == 1 and problems[0].startswith('no CI section')


def test_tests_run_heading_counts():
    assert mod.check_body(_body(HEAD, heading='## Tests run'), HEAD) == []
    assert mod.check_body(_body(HEAD, heading='### CI (head)'), HEAD) == []


def test_a_ci_word_heading_that_is_not_the_section_does_not_count():
    problems = mod.check_body(_body(HEAD, heading='## CI-health notes'), HEAD)
    assert problems[0].startswith('no CI section')


def test_a_table_outside_the_ci_section_does_not_count():
    body = _body(HEAD).replace('## CI', '## Evidence') + f'\n## CI\n\nHead `{HEAD}`.\n'
    problems = mod.check_body(body, HEAD)
    assert any(p.startswith('missing ci run') for p in problems), problems


def test_rows_under_an_older_sha_are_ignored():
    body = _body(HEAD) .replace('## Travel', '\n'.join([
        f'### Previous head {OLD}', '', '| 36000000001 | ci | queued |', '',
        '## Travel']))
    assert mod.check_body(body, HEAD) == []


def test_per_row_sha_column_wins_over_the_prose():
    body = '\n'.join([
        '## CI', '', f'Head `{HEAD}`.', '', '| Run | Id | Head | Conclusion |', '|---|---|---|---|',
        f'| ci | [36272532400](https://github.com/o/r/actions/runs/36272532400) | `{OLD}` '
        '| queued |',
        f'| ci | [36272532401](https://github.com/o/r/actions/runs/36272532401) | `{HEAD}` '
        '| success |',
        f'| hardware | [36272532462](https://github.com/o/r/actions/runs/36272532462) | '
        f'`{HEAD}` | **failure** |',
        f'| pr-tier | [36272532499](https://github.com/o/r/actions/runs/36272532499) | '
        f'`{OLD}` | queued |',
        f'| pr-tier | [36272532500](https://github.com/o/r/actions/runs/36272532500) | '
        f'`{HEAD}` | success |', ''])
    assert mod.check_body(body, HEAD) == []


def test_bullets_do_not_count_only_table_rows_do():
    body = f'## CI\n\nHead `{HEAD}`.\n\n- ci run 36270113784: success\n' \
           '- hardware run 36270113875: success\n- pr-tier run 36270113999: success\n'
    problems = mod.check_body(body, HEAD)
    assert [p.split(':')[0] for p in problems] == ['missing ci run', 'missing hardware run',
                                                   'missing pr-tier run']


def test_a_short_head_is_refused():
    with pytest.raises(ValueError):
        mod.check_body(_body(HEAD), HEAD[:12])


# ── The result cell, and only the result cell ─────────────────────

def _table(header: str | None, *rows: str, sha: str = HEAD) -> str:
    """One CI table of ``rows``, then a second table with a passing
    pr-tier row, so each case reads only the rows it is about."""
    lines = ['## CI', '', f'Head `{sha}`.', '']
    if header is not None:
        cells = [cell for cell in header.strip('|').split('|')]
        lines += [header, '|' + '|'.join('---' for _ in cells) + '|']
    return '\n'.join([*lines, *rows, '', *PR_TIER_TABLE, '',
                      '## Travel-mode hold (yes/no)', '', 'no', ''])


#: The PR tier's row (pr-tier.yml), its own table after each case's.
PR_TIER_TABLE = ('| Workflow | Run | Result |', '|---|---|---|',
                 '| pr-tier | 36270113999 | success |')


def _expand_head(body: str, sha: str) -> str:
    """Historical fixtures name an 8-char prefix; expand it to the full sha."""
    return body.replace(sha[:8], sha)


def with_pr_tier(body: str, sha: str) -> str:
    """A real body from before the PR tier, with a passing pr-tier row
    that names ``sha`` itself, inserted under its first CI heading."""
    lines = body.split('\n')
    at = next(i for i, line in enumerate(lines)
              if mod._HEADING.match(line.strip())
              and mod._SECTION_TITLE.match(mod._clean(mod._HEADING.match(line.strip()).group(2))))
    table = ['', '| Workflow | Run | Head | Result |', '|---|---|---|---|',
             f'| pr-tier | 36270113999 | {sha} | success |', '']
    return '\n'.join([*lines[:at + 1], *table, *lines[at + 1:]])


LABELED = '| Workflow | Run | Labels | Result |'
FALLBACK = '(no Result/Conclusion/Status/Outcome header was found, so it read the cell after the workflow name: '


@pytest.mark.parametrize('word', ['requested', 'queued', 'pending', 'in_progress',
                                  'waiting', 'running'])
def test_a_pending_word_in_a_labels_or_notes_cell_does_not_fail(word):
    """The false red: ``requested self-hosted,linux,cpu`` in a labels cell."""
    body = _table(
        '| Workflow | Run | Labels | Result | Notes |',
        f'| ci | 36270113784 | {word} `self-hosted,linux,cpu` | success | was {word} |',
        f'| hardware | 36270113875 | {word} `self-hosted,linux,gpu` | failure | {word} |')
    assert mod.check_body(body, HEAD) == []


def test_a_non_terminal_word_in_the_result_cell_still_fails():
    body = _table(
        '| Workflow | Run | Result | Notes |',
        '| ci | 36270113784 | queued | success on the previous head |',
        '| hardware | 36270113875 | **in progress** | failure last time |')
    assert mod.check_body(body, HEAD) == [
        f'non-terminal result on head {HEAD[:8]}: ci run 36270113784 is queued',
        f'non-terminal result on head {HEAD[:8]}: hardware run 36270113875 is in progress',
    ]


def test_the_failure_names_the_result_cell_word_not_a_label():
    body = _table(LABELED, '| ci | 36270113784 | requested `cpu` | queued |',
                  '| hardware | 36270113875 | gpu | success |')
    assert mod.check_body(body, HEAD) == [
        f'non-terminal result on head {HEAD[:8]}: ci run 36270113784 is queued']


def test_a_result_word_only_outside_the_result_cell_is_no_result():
    body = _table(LABELED, '| ci | 36270113784 | success | see run |',
                  '| hardware | 36270113875 | gpu | success |')
    assert mod.check_body(body, HEAD) == [
        f'no result on head {HEAD[:8]}: ci run 36270113784 has no terminal result word '
        "in the Result column: 'see run'"]


@pytest.mark.parametrize('name', ['Result', 'result', 'RESULT', 'Conclusion', 'Status',
                                  '**Result**', '`status`'])
def test_the_header_names_the_result_column(name):
    assert mod.result_column(['Run', 'Workflow', 'Labels', mod._clean(name)]) == 3
    body = _table(f'| Workflow | Run | Labels | {name} |',
                  '| ci | 36270113784 | requested | success |',
                  '| hardware | 36270113875 | queued | skipped |')
    assert mod.check_body(body, HEAD) == []


def test_result_wins_over_conclusion_wins_over_status():
    assert mod.result_column(['Status', 'Conclusion', 'Result']) == 2
    assert mod.result_column(['Status', 'Conclusion']) == 1
    assert mod.result_column(['Results', 'Outcomes', 'State', 'Verdict']) is None
    body = _table('| Workflow | Run | Status | Conclusion |',
                  '| ci | 36270113784 | completed | success |',
                  '| hardware | 36270113875 | completed | failure |')
    assert mod.check_body(body, HEAD) == []


def test_an_outcome_table_reads_the_outcome_cell():
    assert mod.result_column(['Workflow', 'Run', 'Outcome']) == 2
    body = _table('| Workflow | Run | Labels | Outcome |',
                  '| ci | 36270113784 | requested `cpu` | success |',
                  '| hardware | 36270113875 | queued `gpu` | failure |')
    assert mod.check_body(body, HEAD) == []
    pending = _table('| Workflow | Run | Outcome |', '| ci | 36270113784 | queued |',
                     '| hardware | 36270113875 | see run |')
    assert mod.check_body(pending, HEAD) == [
        f'non-terminal result on head {HEAD[:8]}: ci run 36270113784 is queued',
        f'no result on head {HEAD[:8]}: hardware run 36270113875 has no terminal result '
        "word in the Outcome column: 'see run'",
    ]


@pytest.mark.parametrize('winner', ['Result', 'Conclusion', 'Status'])
def test_outcome_loses_to_the_other_three(winner):
    """Outcome is last: a winner that still says queued is not outvoted."""
    assert mod.result_column(['Outcome', winner]) == 1
    assert mod.result_column([winner, 'Outcome']) == 0
    body = _table(f'| Workflow | Run | Outcome | {winner} |',
                  '| ci | 36270113784 | success | queued |',
                  '| hardware | 36270113875 | success | success |')
    assert mod.check_body(body, HEAD) == [
        f'non-terminal result on head {HEAD[:8]}: ci run 36270113784 is queued']


def test_the_pr2645_tables_have_a_named_result_column():
    """Same answers as before this change: Status on 9144e738, Result on b5f677f1."""
    assert mod.result_column(['Run', 'Workflow', 'Status']) == 2
    assert mod.result_column(['Run', 'Workflow', 'Result']) == 2
    assert '| Run | Workflow | Status |' in BODY_9144.read_text(encoding='utf-8')
    assert '| Run | Workflow | Result |' in BODY_B5F6.read_text(encoding='utf-8')


def test_without_a_header_the_cell_after_the_workflow_is_the_result():
    good = _table(None, '| 36270113784 | ci | success | requested `cpu` |',
                  '| hardware | cancelled | 36270113875 | queued behind gpu |')
    assert mod.check_body(good, HEAD) == []
    bad = _table(None, '| 36270113784 | ci | queued | success last time |',
                 '| hardware | 36270113875 | success |')
    problems = mod.check_body(bad, HEAD)
    assert problems[0] == (f'non-terminal result on head {HEAD[:8]}: ci run 36270113784 is '
                           f"queued {FALLBACK}'queued')")
    # The run id sits after the workflow here, so the fallback reads it,
    # and the message says so.
    assert problems[1] == (f'no result on head {HEAD[:8]}: hardware run 36270113875 has no '
                           f"terminal result word {FALLBACK}'36270113875')")


def test_a_header_less_no_result_message_names_the_rule():
    body = _table(None, '| ci | 36270113784 | success |',
                  '| hardware | see run | 36270113875 |')
    assert mod.check_body(body, HEAD) == [
        f'no result on head {HEAD[:8]}: ci run 36270113784 has no terminal result word '
        f"{FALLBACK}'36270113784')",
        f'no result on head {HEAD[:8]}: hardware run 36270113875 has no terminal result '
        f"word {FALLBACK}'see run')",
    ]


def test_a_header_with_no_result_name_uses_the_fallback():
    body = _table('| Run | Workflow | Verdict | Labels |',
                  '| 36270113784 | ci | success | requested |',
                  '| 36270113875 | hardware | failure | queued |')
    assert mod.check_body(body, HEAD) == []


def test_each_table_reads_its_own_header():
    """A header-less table, prose, then a table with a Labels column."""
    body = '\n'.join([
        '## CI', '', f'Head `{HEAD}`.', '',
        '| 36270113784 | ci | success |', '',
        'Hardware:', '',
        LABELED, '|---|---|---|---|',
        '| hardware | 36270113875 | requested `gpu` | success |', '', *PR_TIER_TABLE, ''])
    assert mod.check_body(body, HEAD) == []


def _result_cell_battery(m) -> None:
    """Every result-cell property at once; the real script must pass it."""
    outside = _table(LABELED, '| ci | 36270113784 | success | see run |',
                     '| hardware | 36270113875 | gpu | success |')
    assert m.check_body(outside, HEAD) == [
        f'no result on head {HEAD[:8]}: ci run 36270113784 has no terminal result word '
        "in the Result column: 'see run'"]
    outcome = _table('| Workflow | Run | Labels | Outcome |',
                     '| ci | 36270113784 | requested `cpu` | success |',
                     '| hardware | 36270113875 | gpu | failure |')
    assert m.check_body(outcome, HEAD) == []
    status_first = _table('| Workflow | Run | Outcome | Status |',
                          '| ci | 36270113784 | success | queued |',
                          '| hardware | 36270113875 | success | success |')
    assert m.check_body(status_first, HEAD) == [
        f'non-terminal result on head {HEAD[:8]}: ci run 36270113784 is queued']
    no_word = _table(None, '| 36270113784 | ci | see run |',
                     '| 36270113875 | hardware | success |')
    assert m.check_body(no_word, HEAD) == [
        f'no result on head {HEAD[:8]}: ci run 36270113784 has no terminal result word '
        f"{FALLBACK}'see run')"]
    labeled = _table(LABELED, '| ci | 36270113784 | requested `cpu` | success |',
                     '| hardware | 36270113875 | queued gpu | failure |')
    assert m.check_body(labeled, HEAD) == []
    named = _table(LABELED, '| ci | 36270113784 | requested `cpu` | queued |',
                   '| hardware | 36270113875 | gpu | success |')
    assert m.check_body(named, HEAD) == [
        f'non-terminal result on head {HEAD[:8]}: ci run 36270113784 is queued']
    both = _table('| Workflow | Run | Status | Result |',
                  '| ci | 36270113784 | completed | success |',
                  '| hardware | 36270113875 | completed | success |')
    assert m.check_body(both, HEAD) == []
    fallback = _table(None, '| 36270113784 | ci | queued | success |',
                      '| 36270113875 | hardware | success | queued |')
    assert m.check_body(fallback, HEAD) == [
        f"non-terminal result on head {HEAD[:8]}: ci run 36270113784 is queued {FALLBACK}'queued')"]
    two = '\n'.join([
        '## CI', '', f'Head `{HEAD}`.', '', '| 36270113784 | ci | success |', '',
        'Hardware:', '', LABELED, '|---|---|---|---|',
        '| hardware | 36270113875 | requested `gpu` | success |', '', *PR_TIER_TABLE, ''])
    assert m.check_body(two, HEAD) == []


def _mutant(old: str, new: str):
    source = SCRIPT.read_text(encoding='utf-8')
    assert source.count(old) == 1, old
    name = 'check_pr_body_ci_mutant'
    module = types.ModuleType(name)
    module.__file__ = str(SCRIPT)
    sys.modules[name] = module
    try:
        exec(compile(source.replace(old, new), str(SCRIPT), 'exec'), module.__dict__)
    finally:
        del sys.modules[name]
    return module


def test_each_mutant_fails_the_result_cell_pins():
    """One mutant per property. A survivor means the check is decorative."""
    _result_cell_battery(mod)

    def dies(old: str, new: str) -> None:
        # Built outside the try: a mutant whose ``old`` text is gone from
        # the script must fail loudly, not count as killed.
        mutant = _mutant(old, new)
        try:
            _result_cell_battery(mutant)
        except AssertionError:
            return
        raise AssertionError(f'mutant survived: {new!r}')

    # The old rule: result words anywhere in the row.
    dies("words = _RUN_ID.sub(' ', _URL.sub(' ', result))",
         "words = _RUN_ID.sub(' ', plain)")
    # No header lookup: every table falls back.
    dies('result_col = result_column(header)', 'result_col = None')
    # The fallback reads the wrong neighbour.
    dies('else workflow_col + 1', 'else workflow_col + 2')
    # Status preferred over Result.
    dies("RESULT_HEADERS = ('result', 'conclusion', 'status', 'outcome')",
         "RESULT_HEADERS = ('status', 'conclusion', 'result', 'outcome')")
    # Outcome dropped: an Outcome table falls back to the run id cell.
    dies("RESULT_HEADERS = ('result', 'conclusion', 'status', 'outcome')",
         "RESULT_HEADERS = ('result', 'conclusion', 'status')")
    # Outcome preferred over Status: a queued Status is outvoted.
    dies("RESULT_HEADERS = ('result', 'conclusion', 'status', 'outcome')",
         "RESULT_HEADERS = ('outcome', 'result', 'conclusion', 'status')")
    # A no-result message that names neither the column nor the rule.
    dies("f'{row.run_id} has no terminal result word '\n                            f'{read_rule(row)}')",
         "f'{row.run_id} has no terminal result word')")
    # The fallback quotes the cell but not the rule it followed.
    dies("return (f'(no {names} header was found, so it read the cell after the '\n"
         "            f\"workflow name: '{row.result}')\")",
         "return f\"'{row.result}'\"")
    # The header rule quotes the cell but not the column.
    dies('return f"in the {row.column} column: \'{row.result}\'"',
         'return f": \'{row.result}\'"')
    # A pending row read by the fallback does not say so.
    dies("how = '' if row.column is not None else ' ' + read_rule(row)", "how = ''")
    # A table's header leaks into the next table after prose.
    dies('            in_table = False\n            found =', '            found =')
    # The failure message quotes a label instead of the result cell.
    dies("NON_TERMINAL.search(_URL.sub(' ', row.result))",
         "NON_TERMINAL.search(_URL.sub(' ', _clean(row.text)))")


# ── #2645, real bodies from the PR's edit history ───────────────────

def test_pr2645_body_at_9144e738_fails_on_queued():
    body = with_pr_tier(_expand_head(BODY_9144.read_text(encoding='utf-8'), PR2645_9144),
                        PR2645_9144)
    problems = mod.check_body(body, PR2645_9144)
    assert problems == [
        'non-terminal result on head 9144e738: ci run 36266166170 is queued',
        'non-terminal result on head 9144e738: hardware run 36266166168 is queued',
    ]


def test_pr2645_final_body_passes_at_b5f677f1():
    body = _expand_head(BODY_B5F6.read_text(encoding='utf-8'), PR2645_B5F6)
    assert mod.check_body(with_pr_tier(body, PR2645_B5F6), PR2645_B5F6) == []
    # From before the PR tier: its ci and hardware rows alone no longer pass.
    assert mod.check_body(body, PR2645_B5F6) == [
        'missing pr-tier run: no table row names a pr-tier run id on head b5f677f1']


def test_pr2645_final_body_is_stale_for_another_head():
    problems = mod.check_body(BODY_B5F6.read_text(encoding='utf-8'), PR2645_3452)
    assert problems == ['stale sha: the CI section names 9144e738, b5f677f1, but head is '
                        '3452539a']


# ── Command line ────────────────────────────────────────────────────

def _cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True,
                          text=True, timeout=60, check=False)


def test_cli_exit_codes_on_the_pr2645_fixtures(tmp_path):
    bad_body = tmp_path / 'bad.md'
    bad_body.write_text(with_pr_tier(_expand_head(BODY_9144.read_text(encoding='utf-8'),
                                                 PR2645_9144), PR2645_9144),
                        encoding='utf-8')
    good_body = tmp_path / 'good.md'
    good_body.write_text(with_pr_tier(_expand_head(BODY_B5F6.read_text(encoding='utf-8'),
                                                  PR2645_B5F6), PR2645_B5F6),
                         encoding='utf-8')
    bad = _cli('--body-file', str(bad_body),
               '--head-sha', PR2645_9144)
    assert bad.returncode == 1, bad
    assert 'FAIL' in bad.stdout and 'ci run 36266166170 is queued' in bad.stdout
    good = _cli('--body-file', str(good_body),
                '--head-sha', PR2645_B5F6)
    assert good.returncode == 0, good
    assert good.stdout.startswith('PASS')


def test_cli_docs_only_flag(tmp_path):
    body = tmp_path / 'body.md'
    body.write_text(_body(HEAD, hardware=None, pr_tier=None), encoding='utf-8')
    assert _cli('--body-file', str(body), '--head-sha', HEAD).returncode == 1
    waived = _cli('--body-file', str(body), '--head-sha', HEAD, '--docs-only')
    assert waived.returncode == 0 and 'hardware and pr-tier waived' in waived.stdout


def test_cli_usage_errors_exit_2(tmp_path):
    body = tmp_path / 'body.md'
    body.write_text(_body(HEAD), encoding='utf-8')
    assert _cli('--body-file', str(body)).returncode == 2
    assert _cli('--body-file', str(body), '--head-sha', 'abc').returncode == 2


def test_pr_mode_reads_body_and_head_from_the_api(monkeypatch, capsys):
    seen = {}

    def fake_urlopen(request, timeout):
        seen['url'] = request.full_url
        seen['auth'] = request.get_header('Authorization')
        pull = {'body': _expand_head(BODY_9144.read_text(encoding='utf-8'), PR2645_9144),
                'head': {'sha': PR2645_9144}}
        return io.BytesIO(json.dumps(pull).encode())

    monkeypatch.setenv('GH_TOKEN', 'test-token')
    monkeypatch.delenv('GITHUB_API_URL', raising=False)
    monkeypatch.setattr(mod.urllib.request, 'urlopen', fake_urlopen)
    assert mod.main(['--pr-number', '2645', '--repo', 'Kenforma-foundation/kenforma']) == 1
    assert seen == {'url': 'https://api.github.com/repos/Kenforma-foundation/kenforma/pulls/2645',
                    'auth': 'Bearer test-token'}
    assert 'FAIL #2645 @ 9144e738' in capsys.readouterr().out
