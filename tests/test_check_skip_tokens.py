"""
tests/test_check_skip_tokens.py
===============================
QA merge-gate check 2: ``ci/check_skip_tokens.py`` and ci.yml's
``skip-tokens`` job.

The script refuses GitHub's skip tokens (``[skip ci]``, ``[ci skip]``,
``[no ci]``, ``[skip actions]``, ``[actions skip]``,
``skip-checks: true``), case-insensitive, in the PR title and in the
first line of every commit. Commit bodies may carry them. The real
case is #2645: nine of its eleven commit headlines carried
``[skip ci]``, among them ``3452539a``; its fixture is the PR's commit
list as the API returned it.

The workflow pins: the job runs on ready pull requests only (the draft
guard, evaluated with tests/test_ci_triggers.py's evaluator), with
read-only ``contents`` and ``pull-requests``, and the untrusted title
reaches the script through env, never through ``${{ }}`` inside a
``run``. It asks for exactly ``[self-hosted, linux, cpu]``, the cpu
runners (#2702), never ``gpu``. Each pin has a mutant that must fail
it. The same labels and the fetched-Python rule are pinned in
tests/test_runner_labels.py and tests/test_ci_triggers.py.

With ``--pr-number`` and no ``--repo``, the script reads
``$GITHUB_REPOSITORY``, else ``Kenforma-foundation/kenforma``, so a
local run needs no flag; an explicit ``--repo`` wins over both. Each
rule has a source mutant that must fail it.

Commits whose committer date is before ``CUTOFF`` (#2704's merged_at,
2026-09-27T04:09:30Z) are not scanned and are counted as ignored; a
commit at or after it, or with no date, is; the title always is. Dates
with a ``Z`` or a numeric offset compare in UTC; a zoneless one is exit
2. The cutoff, the comparison, the zone handling, the committer (not
author) date and the title check each have a source mutant that must
fail.

Owned by the QA seat. Pure Python; no network (the API path runs
against a stub).
"""

from __future__ import annotations

import copy
import importlib.util
import json
import os
import subprocess
import sys
import types
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tests.test_ci_triggers import ctx_for, job_runs


REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / 'ci' / 'check_skip_tokens.py'
CI = REPO_ROOT / '.github' / 'workflows' / 'ci.yml'
FIXTURES = REPO_ROOT / 'tests' / 'fixtures' / 'merge_gate'
JOB = 'skip-tokens'
PERMISSIONS = {'contents': 'read', 'pull-requests': 'read'}
# Same as tests/test_runner_labels.py CI_LABELS: the cpu runners only (#2702).
CPU_LABELS = ['self-hosted', 'linux', 'cpu']
PYTHON = '"$RUNNER_TEMP/kf-python/bin/python3"'
STEP_ENV = {
    'GH_TOKEN': '${{ github.token }}',
    'PR_TITLE': '${{ github.event.pull_request.title }}',
    'PR_NUMBER': '${{ github.event.pull_request.number }}',
    'REPO': '${{ github.repository }}',
}


def _load():
    spec = importlib.util.spec_from_file_location('check_skip_tokens', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


mod = _load()


def _commits_2645() -> list[dict]:
    return json.loads((FIXTURES / 'pr2645_commits.json').read_text(encoding='utf-8'))


# ── Tokens ──────────────────────────────────────────────────────────

TOKENS = ['[skip ci]', '[ci skip]', '[no ci]', '[skip actions]', '[actions skip]',
          'skip-checks: true', 'skip-checks:true']
VARIANTS = ['[SKIP CI]', '[Skip Ci]', '[ci-skip]', '[skip_ci]', '[skipci]', '[ skip ci ]',
            '[No CI]', '[Skip-Actions]', '[ACTIONS SKIP]', 'Skip-Checks: TRUE']
CLEAN = ['ci: skip the flaky test', 'docs: why we never skip CI', '[skip]', '[ci]',
         'skip-checks: false', 'ci: skip actions cache', '[skip docs]', 'no ci change',
         'test: [skip] marker on ci']


@pytest.mark.parametrize('token', TOKENS + VARIANTS)
def test_every_token_is_refused_in_a_title(token):
    assert mod.find_token(f'ci: tidy {token}')
    problems = mod.offenders([f'ci: tidy {token}'], [])
    assert len(problems) == 1 and problems[0].startswith('PR title has skip token')


@pytest.mark.parametrize('text', CLEAN)
def test_ordinary_words_are_not_tokens(text):
    assert mod.find_token(text) is None


@pytest.mark.parametrize('token', TOKENS)
def test_a_token_in_a_commit_headline_is_refused_and_named(token):
    sha = 'abcdef0123456789abcdef0123456789abcdef01'
    problems = mod.offenders([], [{'sha': sha, 'message': f'fix: thing {token}\n\nbody'}])
    assert problems == [f'commit abcdef0123 headline has skip token {mod.find_token(token)!r}: '
                        f"'fix: thing {token}'"]


@pytest.mark.parametrize('token', TOKENS)
def test_a_token_in_a_commit_body_is_allowed(token):
    commit = {'sha': 'a' * 40, 'message': f'fix: thing\n\nIntermediate push {token}\n'}
    assert mod.offenders(['fix: thing'], [commit]) == []


def test_the_title_is_checked_once_when_event_and_api_agree():
    title = 'ci: x [skip ci]'
    assert len(mod.offenders([title, title], [])) == 1
    assert len(mod.offenders([title, 'ci: x'], [])) == 1
    assert mod.offenders([None, 'ci: x'], []) == []


def test_untrusted_text_is_quoted_so_it_cannot_start_a_workflow_command():
    problems = mod.offenders(['x [skip ci]\n::add-mask::y'], [])
    assert len(problems) == 1 and '\n' not in problems[0]
    assert "'x [skip ci]\\n::add-mask::y'" in problems[0]


# ── #2645, the real history ─────────────────────────────────────────

def test_pr2645_commit_3452539a_headline_is_refused():
    problems = mod.offenders(['TJ-T7 step 1: drop the second Build in fuse and cut'],
                             _commits_2645())
    hit = [p for p in problems if p.startswith('commit 3452539a7e ')]
    assert hit == ["commit 3452539a7e headline has skip token '[skip ci]': "
                   "'test: fall back compressor pin and refuse a second Build [skip ci]'"]
    assert len(problems) == 9
    assert not any(p.startswith(('commit 9144e7389b', 'commit b5f677f1b3')) for p in problems)


def test_pr2645_3452539a_body_alone_would_pass():
    commit = next(c for c in _commits_2645() if c['sha'].startswith('3452539a'))
    headline, _, body = commit['message'].partition('\n')
    assert mod.find_token(headline) == '[skip ci]'
    reworded = {'sha': commit['sha'],
                'message': headline.replace(' [skip ci]', '') + '\n' + body + '\n[skip ci]\n'}
    assert mod.offenders([], [reworded]) == []


# ── Command line and the API path ───────────────────────────────────

def _cli(*args: str, **env: str) -> subprocess.CompletedProcess:
    base = {key: value for key, value in os.environ.items()
            if key not in ('PR_TITLE', 'GH_TOKEN', 'GITHUB_TOKEN')}
    base.update(env)
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True,
                          text=True, timeout=60, check=False, env=base)


def test_cli_refuses_pr2645_and_accepts_a_clean_list(tmp_path):
    bad = _cli('--commits-file', str(FIXTURES / 'pr2645_commits.json'),
               PR_TITLE='TJ-T7 step 1: drop the second Build in fuse and cut')
    assert bad.returncode == 1, bad
    assert '::error::commit 3452539a7e headline has skip token' in bad.stdout
    clean = tmp_path / 'clean.json'
    clean.write_text(json.dumps([{'sha': 'b' * 40, 'message': 'ci: ok\n\n[skip ci]'}]), encoding='utf-8')
    good = _cli('--commits-file', str(clean), '--title', 'ci: merge-gate checks')
    assert good.returncode == 0, good
    assert 'none in the PR title or 1 commit headlines' in good.stdout


def test_cli_reads_the_title_from_env(tmp_path):
    clean = tmp_path / 'clean.json'
    clean.write_text('[]', encoding='utf-8')
    result = _cli('--commits-file', str(clean), PR_TITLE='ci: x [no ci]')
    assert result.returncode == 1
    assert "::error::PR title has skip token '[no ci]'" in result.stdout


def test_cli_bad_input_exits_2(tmp_path):
    assert _cli('--commits-file', str(tmp_path / 'missing.json')).returncode == 2
    empty = _cli('--pr-number', '1', '--repo', '')
    assert empty.returncode == 2 and '--repo is empty' in empty.stderr, empty
    # An API error (nothing listens on port 9) is exit 2 too, not a pass.
    down = _cli('--pr-number', '1', GITHUB_API_URL='http://127.0.0.1:9')
    assert down.returncode == 2 and down.stderr.startswith('error: '), down


def _fake_api(title: str, commits: list[dict], count: int | None = None):
    calls = []

    def get(url, token):
        calls.append((url, token))
        if url.endswith('/pulls/7'):
            return {'title': title, 'commits': len(commits) if count is None else count}
        page = int(url.rsplit('page=', 1)[1])
        batch = commits[(page - 1) * 100:page * 100]
        return [_api_item(c) for c in batch]
    return get, calls


def _api_item(commit: dict) -> dict:
    """One entry of GET /pulls/{n}/commits for a {sha, message[, date, author_date]}."""
    body = {'message': commit['message']}
    if 'date' in commit:
        body['committer'] = {'name': 'GitHub', 'date': commit['date']}
    if 'author_date' in commit:
        body['author'] = {'name': 'Someone', 'date': commit['author_date']}
    return {'sha': commit['sha'], 'commit': body}


def test_fetch_pr_pages_through_the_commits(monkeypatch):
    commits = [{'sha': f'{i:040x}', 'message': f'c{i}', 'date': f'2026-09-27T05:{i // 60:02d}:'
                f'{i % 60:02d}Z'} for i in range(150)]
    get, calls = _fake_api('ci: x', commits)
    monkeypatch.setenv('GH_TOKEN', 'read-only')
    monkeypatch.delenv('GITHUB_API_URL', raising=False)
    title, got = mod.fetch_pr('o/r', 7, get=get)
    assert title == 'ci: x' and got == commits
    assert [url for url, _ in calls] == [
        'https://api.github.com/repos/o/r/pulls/7',
        'https://api.github.com/repos/o/r/pulls/7/commits?per_page=100&page=1',
        'https://api.github.com/repos/o/r/pulls/7/commits?per_page=100&page=2']
    assert {token for _, token in calls} == {'read-only'}


def test_fetch_pr_refuses_a_short_or_oversized_list():
    commits = [{'sha': 'c' * 40, 'message': 'm'}]
    with pytest.raises(ValueError, match='listed 1 of 2'):
        mod.fetch_pr('o/r', 7, get=_fake_api('t', commits, count=2)[0])
    with pytest.raises(ValueError, match='at most 250'):
        mod.fetch_pr('o/r', 7, get=_fake_api('t', commits, count=251)[0])


def test_main_checks_the_event_title_and_the_api_title(monkeypatch, capsys):
    get, _ = _fake_api('ci: renamed [ci skip]', _commits_2645()[-2:])
    monkeypatch.setattr(mod, '_get', get)
    monkeypatch.setenv('PR_TITLE', 'ci: original')
    assert mod.main(['--repo', 'o/r', '--pr-number', '7']) == 1
    out = capsys.readouterr().out
    assert "PR title has skip token '[ci skip]'" in out
    assert 'commit 3452539a7e' in out and 'commit b5f677f1b3' not in out


# ── --repo for local runs ───────────────────────────────────────────
#
# --pr-number without --repo reads $GITHUB_REPOSITORY, else DEFAULT_REPO,
# so a local run needs no flag. An explicit --repo wins over both. The
# ci.yml job still passes --repo "$REPO" (pinned below).

def _repo_read(module, monkeypatch, argv: list[str], env_repo: str | None) -> str:
    """The pulls URL main() fetched for argv, with GITHUB_REPOSITORY set or not."""
    get, calls = _fake_api('ci: x', [{'sha': 'd' * 40, 'message': 'ci: x'}])
    monkeypatch.setattr(module, '_get', get)
    monkeypatch.delenv('PR_TITLE', raising=False)
    monkeypatch.delenv('GITHUB_API_URL', raising=False)
    if env_repo is None:
        monkeypatch.delenv('GITHUB_REPOSITORY', raising=False)
    else:
        monkeypatch.setenv('GITHUB_REPOSITORY', env_repo)
    assert module.main([*argv, '--pr-number', '7']) == 0
    return calls[0][0]


def assert_repo_default(module, monkeypatch) -> None:
    api = 'https://api.github.com/repos/'
    assert module.DEFAULT_REPO == 'Kenforma-foundation/kenforma'
    # Neither --repo nor GITHUB_REPOSITORY (nor an empty one): the fallback.
    assert _repo_read(module, monkeypatch, [], None) == api + 'Kenforma-foundation/kenforma/pulls/7'
    assert _repo_read(module, monkeypatch, [], '') == api + 'Kenforma-foundation/kenforma/pulls/7'
    # GITHUB_REPOSITORY wins over the fallback.
    assert _repo_read(module, monkeypatch, [], 'o/env') == api + 'o/env/pulls/7'
    # An explicit --repo wins over both.
    assert _repo_read(module, monkeypatch, ['--repo', 'o/cli'], 'o/env') == api + 'o/cli/pulls/7'
    assert _repo_read(module, monkeypatch, ['--repo', 'o/cli'], None) == api + 'o/cli/pulls/7'


def test_pr_number_defaults_the_repo(monkeypatch):
    assert_repo_default(mod, monkeypatch)


def test_cli_pr_number_without_repo_is_not_a_usage_error():
    # Before: exit 2, '--pr-number needs --repo or GITHUB_REPOSITORY'. Now
    # the default repo is used; nothing listens on port 9, so it stops at
    # the API with its URL in the error, not at the argument check.
    result = _cli('--pr-number', '7', GITHUB_REPOSITORY='', GITHUB_API_URL='http://127.0.0.1:9')
    assert 'needs --repo' not in result.stderr and 'usage:' not in result.stderr, result
    assert result.returncode == 2 and result.stderr.startswith('error: '), result


def _load_source(source: str) -> types.ModuleType:
    module = types.ModuleType('check_skip_tokens_mutant')
    exec(compile(source, str(SCRIPT), 'exec'), module.__dict__)
    return module


def test_each_mutant_fails_the_repo_default(monkeypatch):
    """One mutant per rule. A survivor means the default is untested."""
    source = SCRIPT.read_text(encoding='utf-8')
    default = "default=os.environ.get('GITHUB_REPOSITORY') or DEFAULT_REPO,"
    fetch = 'fetch_pr(args.repo, args.pr_number)'

    def dies(old: str, new: str) -> None:
        assert source.count(old) == 1, old
        trial = _load_source(source.replace(old, new))
        try:
            assert_repo_default(trial, monkeypatch)
        except (AssertionError, SystemExit):
            return
        raise AssertionError('mutant survived')

    # No default: --pr-number without --repo is a usage error again.
    dies(default, "default=os.environ.get('GITHUB_REPOSITORY'),")
    # No GITHUB_REPOSITORY: the fallback always.
    dies(default, 'default=DEFAULT_REPO,')
    # Wrong precedence: the fallback over GITHUB_REPOSITORY.
    dies(default, "default=DEFAULT_REPO or os.environ.get('GITHUB_REPOSITORY'),")
    # Wrong precedence: GITHUB_REPOSITORY over an explicit --repo.
    dies(fetch, "fetch_pr(os.environ.get('GITHUB_REPOSITORY') or args.repo, args.pr_number)")
    # A different fallback.
    dies("DEFAULT_REPO = 'Kenforma-foundation/kenforma'", "DEFAULT_REPO = 'kenforma/kenforma'")


# ── The #2704 cutoff ────────────────────────────────────────────────
#
# Lead 2 ruling: commits whose committer date (commit.committer.date in
# the REST commits list) is before #2704's merged_at are not scanned. A
# date cutoff, not a SHA allowlist; the title is always scanned.

PRE = '2026-09-27T04:09:29Z'    # one second before; e702a22e's committer date
AT = '2026-09-27T04:09:30Z'     # #2704 merged_at, the cutoff itself
POST = '2026-09-27T20:36:07Z'   # #2729's 54a88864


def _c(n: int, message: str, date: str | None, **extra: str) -> dict:
    commit = {'sha': f'{n:02x}' * 20, 'message': message, **extra}
    if date is not None:
        commit['date'] = date
    return commit


def _run(module, monkeypatch, capsys, title: str, commits: list[dict]) -> tuple[int, str]:
    get, _ = _fake_api(title, commits)
    monkeypatch.setattr(module, '_get', get)
    monkeypatch.delenv('PR_TITLE', raising=False)
    monkeypatch.delenv('GITHUB_API_URL', raising=False)
    capsys.readouterr()
    code = module.main(['--repo', 'o/r', '--pr-number', '7'])
    return code, capsys.readouterr().out


def assert_cutoff_rules(module, monkeypatch, capsys) -> None:
    def run(title, commits):
        return _run(module, monkeypatch, capsys, title, commits)

    assert module.CUTOFF == datetime(2026, 9, 27, 4, 9, 30, tzinfo=timezone.utc)
    # A pre-cutoff commit with a token passes, and is counted.
    code, out = run('ci: x', [_c(1, 'docs: spec [skip ci]', PRE)])
    assert code == 0, out
    assert 'skip tokens: none in the PR title or 0 commit headlines ' \
           '(1 pre-cutoff commits ignored)' in out, out
    # A post-cutoff commit with a token fails.
    code, out = run('ci: x', [_c(2, 'docs: rules [skip ci]', POST)])
    assert code == 1 and '::error::commit 0202020202 headline has skip token' in out, out
    assert '(0 pre-cutoff commits ignored)' in out, out
    # Exactly at the cutoff is scanned.
    code, out = run('ci: x', [_c(3, 'fix: y [ci skip]', AT)])
    assert code == 1 and 'commit 0303030303' in out, out
    # The title fails whatever the commit dates: all pre, none, all post.
    for commits in ([_c(4, 'fix: clean', PRE)], [], [_c(5, 'fix: clean', POST)]):
        code, out = run('ci: x [no ci]', commits)
        assert code == 1 and "::error::PR title has skip token '[no ci]'" in out, (commits, out)
    # Pre and post mixed, the token only in pre: passes, two ignored.
    code, out = run('ci: x', [_c(6, 'docs: a [skip ci]', PRE),
                              _c(7, 'docs: b [skip ci]', '2026-09-26T15:13:01Z'),
                              _c(8, 'fix: c', AT), _c(9, 'fix: d', POST)])
    assert code == 0, out
    assert 'none in the PR title or 2 commit headlines (2 pre-cutoff commits ignored)' in out, out
    # The same mix with a token in post too: only the post one is named.
    code, out = run('ci: x', [_c(6, 'docs: a [skip ci]', PRE), _c(9, 'fix: d [skip ci]', POST)])
    assert code == 1 and 'commit 0909090909' in out and 'commit 0606060606' not in out, out
    assert '1 commit headlines scanned (1 pre-cutoff commits ignored)' in out, out
    # Offsets compare in UTC: each pre pair is 04:09:29Z, each at pair 04:09:30Z.
    for pre, at in (('2026-09-26T23:09:29-05:00', '2026-09-26T23:09:30-05:00'),
                    ('2026-09-27T09:39:29+05:30', '2026-09-27T09:39:30+05:30'),
                    ('2026-09-27T04:09:29+00:00', '2026-09-27T04:09:30+00:00'),
                    ('2026-09-27T04:09:29.900Z', '2026-09-27T04:09:30.000Z')):
        code, out = run('ci: x', [_c(10, 'docs: e [skip ci]', pre)])
        assert code == 0 and '(1 pre-cutoff commits ignored)' in out, (pre, out)
        code, out = run('ci: x', [_c(11, 'docs: f [skip ci]', at)])
        assert code == 1 and 'commit 0b0b0b0b0b' in out, (at, out)
    # A later-looking local time that is pre-cutoff in UTC, and the reverse.
    code, out = run('ci: x', [_c(12, 'docs: g [skip ci]', '2026-09-27T06:09:29+02:00')])
    assert code == 0, out
    code, out = run('ci: x', [_c(13, 'docs: h [skip ci]', '2026-09-27T00:00:00-05:00')])
    assert code == 1, out
    # The committer date decides, not the author date (a rebase keeps the author date).
    code, out = run('ci: x', [_c(14, 'fix: i [skip ci]', POST, author_date=PRE)])
    assert code == 1 and 'commit 0e0e0e0e0e' in out, out
    code, out = run('ci: x', [_c(15, 'fix: j [skip ci]', PRE, author_date=POST)])
    assert code == 0, out
    # No date (an offline list): scanned. A zoneless date: exit 2, not a pass.
    code, out = run('ci: x', [_c(16, 'fix: k [skip ci]', None)])
    assert code == 1, out
    code, out = run('ci: x', [_c(17, 'fix: l [skip ci]', '2026-09-27T04:09:29')])
    assert code == 2, out


def test_cutoff_rules(monkeypatch, capsys):
    assert_cutoff_rules(mod, monkeypatch, capsys)


def test_cutoff_holds_across_pages(monkeypatch, capsys):
    # 150 commits, two pages: pre-cutoff tokens on both, a post one on page 2.
    commits = [_c(i % 250, f'docs: {i} [skip ci]', PRE) for i in range(149)]
    commits.append({'sha': 'f' * 40, 'message': 'fix: late [skip ci]', 'date': POST})
    code, out = _run(mod, monkeypatch, capsys, 'ci: x', commits)
    assert code == 1 and 'commit ffffffffff' in out, out
    assert '1 commit headlines scanned (149 pre-cutoff commits ignored)' in out, out
    code, out = _run(mod, monkeypatch, capsys, 'ci: x', commits[:-1] + [_c(1, 'fix: ok', POST)])
    assert code == 0, out
    assert 'none in the PR title or 1 commit headlines (149 pre-cutoff commits ignored)' in out


def test_parse_date_is_utc_and_refuses_a_zoneless_date():
    utc = timezone.utc
    assert mod.parse_date(AT) == mod.CUTOFF
    assert mod.parse_date('2026-09-26T23:09:30-05:00') == mod.CUTOFF
    assert mod.parse_date('2026-09-26T23:09:30-05:00').tzinfo == utc
    assert mod.parse_date(None) is None and mod.parse_date('') is None
    for bad in ('2026-09-27T04:09:30', 'yesterday', 1790000000):
        with pytest.raises(ValueError):
            mod.parse_date(bad)


def test_cli_commits_file_dates(tmp_path):
    listed = tmp_path / 'commits.json'
    listed.write_text(json.dumps([_c(1, 'docs: a [skip ci]', PRE), _c(2, 'fix: b', POST)]), encoding='utf-8')
    good = _cli('--commits-file', str(listed), '--title', 'ci: x')
    assert good.returncode == 0, good
    assert good.stdout == ('skip tokens: none in the PR title or 1 commit headlines '
                           '(1 pre-cutoff commits ignored)\n'), good
    listed.write_text(json.dumps([_c(1, 'docs: a [skip ci]', AT)]), encoding='utf-8')
    bad = _cli('--commits-file', str(listed), '--title', 'ci: x')
    assert bad.returncode == 1 and '::error::commit 0101010101' in bad.stdout, bad


def test_each_mutant_fails_the_cutoff_rules(monkeypatch, capsys):
    """Cutoff removed, comparison flipped, title skipped, and friends: none survive."""
    source = SCRIPT.read_text(encoding='utf-8')

    def dies(old: str, new: str) -> None:
        assert source.count(old) == 1, old
        trial = _load_source(source.replace(old, new))
        try:
            assert_cutoff_rules(trial, monkeypatch, capsys)
        except AssertionError:
            return
        raise AssertionError(f'mutant survived: {old!r} -> {new!r}')

    split = 'scanned, ignored = split_by_cutoff(commits)'
    compare = 'if when is not None and when < cutoff:'
    # Cutoff removed: every headline scanned again.
    dies(split, 'scanned, ignored = commits, []')
    dies(compare, 'if False:')
    # Comparison flipped, or the boundary moved.
    dies(compare, 'if when is not None and when > cutoff:')
    dies(compare, 'if when is not None and when >= cutoff:')
    dies(compare, 'if when is not None and when <= cutoff:')
    # No date read as pre-cutoff.
    dies(compare, 'if when is None or when < cutoff:')
    # Title check skipped.
    dies('problems = offenders(titles, scanned)', 'problems = offenders([], scanned)')
    dies('problems = offenders(titles, scanned)', 'problems = offenders(titles[:0] if ignored '
         'else titles, scanned)')
    # A different cutoff.
    dies('CUTOFF = datetime(2026, 9, 27, 4, 9, 30, tzinfo=timezone.utc)',
         'CUTOFF = datetime(2026, 9, 27, 4, 9, 31, tzinfo=timezone.utc)')
    # The offset dropped, not converted.
    dies('return when.astimezone(timezone.utc)', 'return when.replace(tzinfo=timezone.utc)')
    # A zoneless date taken as UTC instead of refused.
    dies("        raise ValueError(f'commit date {text!r} has no zone')",
         '        when = when.replace(tzinfo=timezone.utc)')
    # The author date instead of the committer date.
    dies("'date': (item['commit'].get('committer') or {}).get('date')}",
         "'date': (item['commit'].get('author') or {}).get('date')}")
    # The ignored count not reported.
    dies("skipped = f'({len(ignored)} pre-cutoff commits ignored)'", "skipped = ''")


# ── The ci.yml job ──────────────────────────────────────────────────

def _load_ci() -> dict:
    import yaml
    return yaml.safe_load(CI.read_text(encoding='utf-8'))


def _trigger(doc: dict) -> dict:
    return doc.get('on', doc.get(True))


def _check_step(job: dict) -> dict:
    found = [s for s in job['steps'] if 'ci/check_skip_tokens.py' in str(s.get('run', ''))]
    assert len(found) == 1, 'no single step runs ci/check_skip_tokens.py'
    return found[0]


def assert_skip_job(doc: dict) -> None:
    assert 'pull_request_target' not in _trigger(doc), 'pull_request_target runs with write'
    assert doc.get('permissions') == {'contents': 'read'}, doc.get('permissions')
    job = doc['jobs'][JOB]
    runs_on = job.get('runs-on')
    assert runs_on == CPU_LABELS, f'{JOB}: {runs_on!r}; want exactly {CPU_LABELS!r}'
    assert 'gpu' not in runs_on, runs_on
    assert job.get('permissions') == PERMISSIONS, job.get('permissions')
    assert 'continue-on-error' not in job
    assert job_runs(job, ctx_for('pull_request', 'synchronize', draft=False)) is True
    assert job_runs(job, ctx_for('pull_request', 'ready_for_review', draft=False)) is True
    assert job_runs(job, ctx_for('pull_request', 'opened', draft=True)) is False
    assert job_runs(job, ctx_for('push')) is False
    steps = job['steps']
    assert str(steps[0].get('uses', '')).startswith('actions/checkout@'), steps[0]
    fetch_at = next(i for i, s in enumerate(steps)
                    if str(s.get('run', '')).strip() == 'bash ci/fetch_python.sh')
    step = _check_step(job)
    assert fetch_at < steps.index(step)
    assert 'continue-on-error' not in step and 'if' not in step, step
    run = str(step['run']).strip()
    assert run == (PYTHON + ' ci/check_skip_tokens.py --repo "$REPO" --pr-number "$PR_NUMBER"'), run
    assert step.get('env') == STEP_ENV, step.get('env')
    # Untrusted text never reaches a shell through an expression.
    for name, other in doc['jobs'].items():
        for each in other.get('steps') or []:
            assert '${{' not in str(each.get('run', '')), (name, each.get('name'))


def test_the_skip_token_job_is_pinned():
    assert_skip_job(_load_ci())


def test_each_mutant_fails_the_job_pin():
    """One mutant per property. A survivor means the check is decorative."""
    doc = _load_ci()

    def dies(mutate) -> None:
        trial = copy.deepcopy(doc)
        mutate(trial)
        try:
            assert_skip_job(trial)
        except (AssertionError, KeyError, StopIteration, TypeError):
            return
        raise AssertionError('mutant survived')

    def job(trial):
        return trial['jobs'][JOB]

    def step(trial):
        return _check_step(job(trial))

    dies(lambda t: t['jobs'].pop(JOB))
    for labels in (['self-hosted', 'linux'], ['self-hosted', 'linux', 'gpu'],
                   ['self-hosted', 'linux', 'cpu', 'gpu'], ['self-hosted', 'cpu'],
                   'self-hosted, linux, cpu'):
        dies(lambda t, labels=labels: job(t).__setitem__('runs-on', labels))
    dies(lambda t: step(t).__setitem__(
        'run', PYTHON + ' ci/check_skip_tokens.py --title "${{ github.event.pull_request.title }}"'
        ' --repo "$REPO" --pr-number "$PR_NUMBER"'))
    dies(lambda t: job(t)['steps'][0].__setitem__('run', 'echo "${{ github.head_ref }}"'))
    dies(lambda t: step(t)['env'].pop('PR_TITLE'))
    dies(lambda t: step(t)['env'].__setitem__('PR_TITLE', '${{ github.event.pull_request.body }}'))
    dies(lambda t: step(t)['env'].__setitem__('GH_TOKEN', '${{ secrets.ADMIN_TOKEN }}'))
    dies(lambda t: step(t).__setitem__('run', 'python3 ci/check_skip_tokens.py --repo "$REPO" '
                                              '--pr-number "$PR_NUMBER"'))
    dies(lambda t: step(t).__setitem__('run', PYTHON + ' ci/check_skip_tokens.py --repo "$REPO" '
                                              '--pr-number "$PR_NUMBER" || true'))
    dies(lambda t: step(t).__setitem__('continue-on-error', True))
    dies(lambda t: step(t).__setitem__('if', 'false'))
    dies(lambda t: job(t).__setitem__('continue-on-error', True))
    dies(lambda t: job(t)['steps'].remove(step(t)))
    dies(lambda t: job(t)['permissions'].__setitem__('pull-requests', 'write'))
    dies(lambda t: job(t)['permissions'].__setitem__('contents', 'write'))
    dies(lambda t: job(t).pop('permissions'))
    dies(lambda t: job(t).__setitem__('permissions', 'write-all'))
    dies(lambda t: t.__setitem__('permissions', 'write-all'))
    dies(lambda t: _trigger(t).__setitem__('pull_request_target', {'types': ['opened']}))
    dies(lambda t: job(t).__setitem__('if', 'github.event.pull_request.draft == false'))
    dies(lambda t: job(t).__setitem__('if', "github.event_name == 'pull_request'"))
    dies(lambda t: job(t).pop('if'))
    dies(lambda t: job(t)['steps'].pop(0))

    def move_fetch(trial):
        steps = job(trial)['steps']
        at = next(i for i, s in enumerate(steps)
                  if str(s.get('run', '')).strip() == 'bash ci/fetch_python.sh')
        steps.append(steps.pop(at))
    dies(move_fetch)
