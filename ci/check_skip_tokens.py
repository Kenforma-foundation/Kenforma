"""Refuse GitHub skip tokens in a PR title and in its commit headlines.

ci.yml's ``skip-tokens`` job runs this on every ready pull request
(QA merge-gate check 2). GitHub does not start a workflow for a push
whose head commit carries one of these tokens, so a PR can reach
review with no run on its head:

    [skip ci]  [ci skip]  [no ci]  [skip actions]  [actions skip]
    skip-checks: true

Matching is case-insensitive and allows a space, ``-`` or ``_`` (or
nothing) between the words inside the brackets, so ``[Skip-CI]`` and
``[ci_skip]`` are refused too. Only the PR title and the FIRST line of
each commit message are scanned. Commit bodies may carry a token (the
intermediate-push convention). The commits are the PR's own, base..head,
as the REST API lists them.

Commits whose COMMITTER date (``commit.committer.date`` in the REST
commits list) is before ``CUTOFF``, #2704's merge time
2026-09-27T04:09:30Z (merge commit e702a22e), are not scanned: open PRs
still carry headlines from before this check existed, Lead's merge
script strips tokens from the squash body, and the job's value is
catching new tokens. A commit at or after the cutoff, or with no date
(an offline list without ``date``), is scanned. The PR title is always
scanned. Dates must carry a zone (``Z`` or ``+hh:mm``); they are
compared in UTC. A committer date is set by whoever makes the commit,
so this is a gate against habit, not a security boundary.

    # In the workflow: PR_TITLE comes from the event, GH_TOKEN is the
    # read-only GITHUB_TOKEN; the current title and the commits come
    # from the API.
    python3 ci/check_skip_tokens.py --repo OWNER/NAME --pr-number 2645
    # Local run: --repo defaults to $GITHUB_REPOSITORY, else DEFAULT_REPO.
    python3 ci/check_skip_tokens.py --pr-number 2645
    # Offline: a JSON list of {"sha": ..., "message": ...}, each with an
    # optional "date" (the committer date, ISO 8601 with a zone).
    python3 ci/check_skip_tokens.py --title 'ci: x' --commits-file commits.json

Exit 0 when clean, 1 when a token is found, 2 on a usage or API error.
Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from collections.abc import Callable, Iterable
from datetime import datetime, timezone


_SEP = r'[\s_-]*'
SKIP_TOKEN = re.compile(
    r'\[\s*(?:skip' + _SEP + r'(?:ci|actions)|(?:ci|actions)' + _SEP + r'skip'
    r'|no' + _SEP + r'ci)\s*\]'
    r'|\bskip-checks\s*:\s*true\b', re.I)
MAX_COMMITS = 250   # what GET /pulls/{n}/commits lists at most
DEFAULT_REPO = 'Kenforma-foundation/kenforma'
# #2704's merged_at (merge commit e702a22e). Commits committed before this
# are not scanned; the PR title always is.
CUTOFF = datetime(2026, 9, 27, 4, 9, 30, tzinfo=timezone.utc)


def find_token(text: str) -> str | None:
    match = SKIP_TOKEN.search(text or '')
    return match.group() if match else None


def headline(message: str) -> str:
    lines = (message or '').splitlines()
    return lines[0] if lines else ''


def parse_date(text: str | None) -> datetime | None:
    """An ISO 8601 committer date as an aware UTC datetime; None when absent.

    A date without a zone is refused (ValueError): it cannot be placed
    against the cutoff.
    """
    if text is None or text == '':
        return None
    if not isinstance(text, str):
        raise ValueError(f'commit date {text!r} is not a string')
    raw = text.strip()
    if raw[-1:] in ('Z', 'z'):
        raw = raw[:-1] + '+00:00'
    when = datetime.fromisoformat(raw)
    if when.tzinfo is None or when.utcoffset() is None:
        raise ValueError(f'commit date {text!r} has no zone')
    return when.astimezone(timezone.utc)


def split_by_cutoff(commits: Iterable[dict], cutoff: datetime = CUTOFF,
                    ) -> tuple[list[dict], list[dict]]:
    """(commits to scan, commits committed before the cutoff)."""
    scanned: list[dict] = []
    ignored: list[dict] = []
    for commit in commits:
        when = parse_date(commit.get('date'))
        if when is not None and when < cutoff:
            ignored.append(commit)
        else:
            scanned.append(commit)
    return scanned, ignored


def _shown(text: str) -> str:
    # repr() keeps control characters and a leading "::" of untrusted
    # text from reading as a workflow command in the Actions log.
    return repr(text)


def offenders(titles: Iterable[str], commits: Iterable[dict]) -> list[str]:
    """One message per title or commit headline that carries a token."""
    problems = []
    seen = set()
    for title in titles:
        if title is None or title in seen:
            continue
        seen.add(title)
        token = find_token(title)
        if token:
            problems.append(f'PR title has skip token {token!r}: {_shown(title)}')
    for commit in commits:
        first = headline(commit.get('message', ''))
        token = find_token(first)
        if token:
            problems.append(f'commit {commit["sha"][:10]} headline has skip token '
                            f'{token!r}: {_shown(first)}')
    return problems


def _get(url: str, token: str | None):
    request = urllib.request.Request(
        url, headers={'Accept': 'application/vnd.github+json',
                      'User-Agent': 'kenforma-merge-gate'})
    if token:
        request.add_header('Authorization', f'Bearer {token}')
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def fetch_pr(repo: str, number: int,
             get: Callable[[str, str | None], object] | None = None,
             ) -> tuple[str, list[dict]]:
    """(current title, commits as {sha, message, date}) from the REST API.

    ``date`` is the committer date, ``commit.committer.date``.
    """
    get = get or _get
    api = os.environ.get('GITHUB_API_URL', 'https://api.github.com').rstrip('/')
    token = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN')
    base = f'{api}/repos/{repo}/pulls/{number}'
    pull = get(base, token)
    expected = int(pull['commits'])
    if expected > MAX_COMMITS:
        raise ValueError(f'PR #{number} has {expected} commits; the API lists at most '
                         f'{MAX_COMMITS}, so the headlines cannot all be checked')
    commits: list[dict] = []
    page = 1
    while len(commits) < expected:
        batch = get(f'{base}/commits?per_page=100&page={page}', token)
        if not batch:
            break
        commits.extend({'sha': item['sha'], 'message': item['commit']['message'],
                        'date': (item['commit'].get('committer') or {}).get('date')}
                       for item in batch)
        page += 1
    if len(commits) != expected:
        raise ValueError(f'PR #{number}: the API listed {len(commits)} of {expected} commits')
    return pull.get('title') or '', commits


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--pr-number', type=int, help='PR number (title and commits from the API)')
    source.add_argument('--commits-file',
                        help='JSON list of {"sha", "message"[, "date"]}')
    parser.add_argument('--repo', default=os.environ.get('GITHUB_REPOSITORY') or DEFAULT_REPO,
                        help='OWNER/NAME; default: $GITHUB_REPOSITORY, else ' + DEFAULT_REPO)
    parser.add_argument('--title', default=None,
                        help='PR title; default: the PR_TITLE environment variable')
    args = parser.parse_args(argv)
    titles = [args.title if args.title is not None else os.environ.get('PR_TITLE')]
    try:
        if args.pr_number is not None:
            if not args.repo:
                parser.error('--repo is empty')
            title, commits = fetch_pr(args.repo, args.pr_number)
            titles.append(title)
        else:
            with open(args.commits_file, encoding='utf-8') as handle:
                commits = json.load(handle)
        scanned, ignored = split_by_cutoff(commits)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2
    skipped = f'({len(ignored)} pre-cutoff commits ignored)'
    problems = offenders(titles, scanned)
    if problems:
        for problem in problems:
            print(f'::error::{problem}')
        print(f'{len(problems)} skip token(s). Reword the PR title or the listed commit '
              'headlines; a token may go in a commit body. A reworded title is read on '
              'the next push.')
        print(f'skip tokens: {len(scanned)} commit headlines scanned {skipped}; '
              f'commits before {CUTOFF:%Y-%m-%dT%H:%M:%SZ} (#2704) are not scanned')
        return 1
    print(f'skip tokens: none in the PR title or {len(scanned)} commit headlines {skipped}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
