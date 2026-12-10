"""Fail unless a PR body's CI table shows terminal ci, hardware and pr-tier runs on the head sha.

Lead's merge step runs this before merging (QA merge-gate check 1):

    python3 ci/check_pr_body_ci.py --pr-number 2645
    python3 ci/check_pr_body_ci.py --body-file body.md --head-sha <sha>
    python3 ci/check_pr_body_ci.py --pr-number 2690 --docs-only

The body passes when its ``## CI`` section (a heading whose text starts
with ``CI`` or ``Tests run``, any level; every such section counts):

* names the head sha as a full 40-character hex sha (a prefix or short
  sha that matches ``--head-sha`` fails and names the offending line);
  every run row's head sha must also be that full sha;
* has a table row for a ``ci`` run, a row for a ``hardware`` run and a
  row for a ``pr-tier`` run on that sha, each with a run id (8 or more digits, or an
  ``/actions/runs/<id>`` link) and a terminal result (success, failure,
  cancelled, skipped, timed out, neutral) in its result cell.

A row is on a sha when the row itself names that sha, or else when the
nearest sha named above the row in the section (prose or heading) is
that sha. A row's workflow is the first cell whose first word is
``ci``, ``hardware`` or ``pr-tier``. Rows on other shas are ignored. Only markdown
table rows count; prose and bullet lists do not.

The result is read from one cell, the row's result cell, and nothing
else in the row. Other cells (labels, notes, a runner list such as
``requested self-hosted,linux,cpu``) never decide it. The result cell
is:

* the column whose header cell is named ``Result``, ``Conclusion``,
  ``Status`` or ``Outcome`` (case-insensitive, the whole cell text; if
  more than one is present, the earlier name in that list wins: Result
  over Conclusion over Status over Outcome). Outcome is last so a
  ``Status`` cell that can still say ``queued`` is never outvoted by an
  ``Outcome`` cell. The header is a table's first row when a ``|---|``
  separator row follows it. The header row is not a data row.
* otherwise (no header, or no header cell by those names) the fallback:
  the first cell after the cell that names the workflow. So
  ``| ci | success | ... |`` reads ``success``.

Any ``ci``, ``hardware`` or ``pr-tier`` row on the head sha whose result cell says
queued, in_progress, pending, waiting, requested or running, or has no
result word, fails the check. A no-result failure names the rule it
read and quotes the cell: ``... in the Result column: 'see above'``,
or that no Result/Conclusion/Status/Outcome header was found and it
read the cell after the workflow name. A non-terminal failure read by
the fallback says the same.

The ``pr-tier`` row is the PR tier of the three-tier plan
(.github/workflows/pr-tier.yml: affected + import-neighbour + smoke
``-m occ`` tests on pythonocc-core 8.0.1.2). It replaced the per-PR occ
gate, which was never a required row (Lead 2, 2026-09-28 20:52 CT).

``--docs-only`` is Lead's override for a docs-only PR, which gets no
hardware or pr-tier run (both workflows share one path allowlist): the
hardware and pr-tier rows are not required. The ci row still is.

Exit 0 on pass, 1 on fail, 2 on a usage or API error. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from dataclasses import dataclass


DEFAULT_REPO = 'Kenforma-foundation/kenforma'
MIN_SHA = 8
TERMINAL = re.compile(
    r'\b(?:success|succeeded|passed|failure|failed|cancelled|canceled|skipped'
    r'|timed[ _]out|neutral|startup_failure)\b', re.I)
NON_TERMINAL = re.compile(
    r'\b(?:queued|in[ _-]progress|pending|waiting|requested|running)\b', re.I)
_HEADING = re.compile(r'^(#{1,6})\s+(.*?)\s*#*\s*$')
_SECTION_TITLE = re.compile(r'(?:ci|tests run)(?![\w-])', re.I)
_HEX = re.compile(r'(?<![0-9A-Za-z])[0-9a-fA-F]{7,40}(?![0-9A-Za-z])')
_RUN_LINK = re.compile(r'/actions/runs/(\d+)')
_RUN_ID = re.compile(r'(?<![\w/.-])(\d{8,})(?!\w)')
_LINK = re.compile(r'\[([^\]]*)\]\([^)]*\)')
_URL = re.compile(r'https?://\S+')
_SEPARATOR_CELL = re.compile(r'^:?-{3,}:?$')
WORKFLOWS = ('ci', 'hardware', 'pr-tier')
#: A workflow cell's first word: ``pr-tier`` keeps its hyphen, so ``pr``
#: alone (or ``pr-2830``) is no workflow.
_WORKFLOW_WORD = re.compile(r'[a-z]+(?:-tier)?')
#: Header names of the result column, in order of preference.
RESULT_HEADERS = ('result', 'conclusion', 'status', 'outcome')


@dataclass
class Row:
    workflow: str
    run_id: str
    sha: str | None
    status: str       # 'terminal', 'non-terminal' or 'none'
    text: str
    result: str = ''  # the result cell's text, which alone decides status
    column: str | None = None  # the header it was read under; None = fallback


def _clean(text: str) -> str:
    text = _LINK.sub(r'\1', text)
    return text.replace('`', '').replace('*', '').strip()


def ci_sections(body: str) -> list[list[str]]:
    """The lines of every CI / Tests run section, each with its heading."""
    sections: list[list[str]] = []
    current: list[str] | None = None
    level = 0
    for line in body.replace('\r\n', '\n').replace('\r', '\n').split('\n'):
        match = _HEADING.match(line.strip())
        if match:
            depth = len(match.group(1))
            if current is not None and depth <= level:
                current = None
            title = _clean(match.group(2))
            if current is None and _SECTION_TITLE.match(title):
                current, level = [line], depth
                sections.append(current)
                continue
        if current is not None:
            current.append(line)
    return sections


def _shas(text: str, head: str) -> list[str]:
    """Sha-like tokens: the full 40-hex head, or other hex with a letter and a digit.

    A prefix of head (8–39 hex chars) is not a match. An all-digit token
    (a run id) is never a sha.
    """
    out = []
    for token in _HEX.findall(text):
        low = token.lower()
        if low == head:
            out.append(head)
        elif MIN_SHA <= len(low) < 40 and head.startswith(low):
            continue
        elif re.search(r'[a-f]', low) and re.search(r'\d', low):
            out.append(low)
    return out


def _head_prefixes(text: str, head: str) -> list[str]:
    """Proper prefixes of head (8–39 hex chars). A match here must fail."""
    return [token.lower() for token in _HEX.findall(text)
            if MIN_SHA <= len(token) < 40 and head.startswith(token.lower())]


def _short_sha_problem(token: str, line: str, head: str) -> str:
    """Fail a prefix / short-sha match and name the offending line."""
    shown = line.strip() or line
    return (f'short sha: {token!r} on {shown!r} is a prefix of head; '
            f'use the full 40-character sha {head}')


def _cells(line: str) -> list[str]:
    return [_clean(cell) for cell in line.strip().strip('|').split('|')]


def _is_separator(line: str) -> bool:
    if not line.strip().startswith('|'):
        return False
    cells = _cells(line)
    return all(_SEPARATOR_CELL.match(cell) or not cell for cell in cells)


def result_column(header: list[str]) -> int | None:
    """Index of the Result / Conclusion / Status / Outcome header cell, or None."""
    names = [cell.strip().lower() for cell in header]
    for wanted in RESULT_HEADERS:
        if wanted in names:
            return names.index(wanted)
    return None


def _row(line: str, head: str, context: str | None,
         result_col: int | None = None, column: str | None = None) -> Row | None:
    cells = _cells(line)
    if all(_SEPARATOR_CELL.match(cell) or not cell for cell in cells):
        return None
    workflow = None
    workflow_col = 0
    for index, cell in enumerate(cells):
        first = _WORKFLOW_WORD.match(cell.lower())
        if first and first.group() in WORKFLOWS:
            workflow, workflow_col = first.group(), index
            break
    if workflow is None:
        return None
    raw = line.strip()
    link = _RUN_LINK.search(raw)
    plain = _URL.sub(' ', _clean(raw))
    ids = [link.group(1)] if link else _RUN_ID.findall(plain)
    if not ids:
        return None
    own = _shas(plain, head)
    sha = head if head in own else (own[0] if own else context)
    # The result cell alone: the header's column, else the cell after
    # the workflow cell. A word elsewhere in the row does not count.
    col = result_col if result_col is not None else workflow_col + 1
    result = cells[col] if col < len(cells) else ''
    words = _RUN_ID.sub(' ', _URL.sub(' ', result))
    if NON_TERMINAL.search(words):
        status = 'non-terminal'
    elif TERMINAL.search(words):
        status = 'terminal'
    else:
        status = 'none'
    return Row(workflow, ids[0], sha, status, raw, result,
               column if result_col is not None else None)


def read_rule(row: Row) -> str:
    """Which cell a row's result came from, for a failure message."""
    if row.column is not None:
        return f"in the {row.column} column: '{row.result}'"
    names = '/'.join(name.capitalize() for name in RESULT_HEADERS)
    return (f'(no {names} header was found, so it read the cell after the '
            f"workflow name: '{row.result}')")


def parse_rows(body: str, head: str
               ) -> tuple[list[Row], list[str], bool, list[tuple[str, str]]]:
    """Rows, named shas, whether a section exists, and (prefix, line) hits."""
    head = head.lower()
    rows: list[Row] = []
    named: list[str] = []
    shorts: list[tuple[str, str]] = []
    sections = ci_sections(body)
    for lines in sections:
        context = None
        in_table = False
        result_col: int | None = None
        column: str | None = None
        for index, line in enumerate(lines):
            scan = _URL.sub(' ', _clean(line) if line.strip().startswith('|') else line)
            shorts.extend((token, line) for token in _head_prefixes(scan, head))
            if line.strip().startswith('|'):
                if not in_table:
                    # A new table. Its first row is the header when a
                    # separator row follows; the header is not data.
                    in_table = True
                    following = lines[index + 1] if index + 1 < len(lines) else ''
                    if _is_separator(following):
                        header = _cells(line)
                        result_col = result_column(header)
                        column = None if result_col is None else header[result_col]
                        continue
                    result_col, column = None, None
                row = _row(line, head, context, result_col, column)
                if row is not None:
                    rows.append(row)
                    if row.sha:
                        named.append(row.sha)
                continue
            in_table = False
            found = _shas(_URL.sub(' ', line), head)
            if found:
                named.extend(found)
                context = head if head in found else found[-1]
    return rows, named, bool(sections), shorts


def check_body(body: str, head_sha: str, docs_only: bool = False) -> list[str]:
    """Problems with the body's CI evidence for head_sha; empty means pass."""
    head = head_sha.strip().lower()
    if not re.fullmatch(r'[0-9a-f]{40}', head):
        raise ValueError(f'head sha must be 40 hex characters: {head_sha!r}')
    short = head[:MIN_SHA]
    rows, named, has_section, shorts = parse_rows(body or '', head)
    if not has_section:
        return ['no CI section: add a "## CI" (or "## Tests run") heading with a '
                f'table of ci, hardware and pr-tier runs on head {short}']
    if shorts:
        return [_short_sha_problem(token, line, head) for token, line in shorts]
    if head not in named:
        others = sorted({sha[:MIN_SHA] for sha in named})
        if others:
            return [f'stale sha: the CI section names {", ".join(others)}, '
                    f'but head is {short}']
        return [f'no head sha: the CI section does not name head {short} '
                f'(full 40-character sha)']
    problems = []
    on_head = [row for row in rows if row.sha == head]
    for row in on_head:
        if row.status == 'non-terminal':
            word = NON_TERMINAL.search(_URL.sub(' ', row.result)).group()
            # A header-read pending row keeps its short message; a
            # fallback read says which cell it took.
            how = '' if row.column is not None else ' ' + read_rule(row)
            problems.append(f'non-terminal result on head {short}: {row.workflow} '
                            f'run {row.run_id} is {word.lower()}{how}')
        elif row.status == 'none':
            problems.append(f'no result on head {short}: {row.workflow} run '
                            f'{row.run_id} has no terminal result word '
                            f'{read_rule(row)}')
    wanted = ('ci',) if docs_only else WORKFLOWS
    for workflow in wanted:
        if not any(row.workflow == workflow for row in on_head):
            problems.append(f'missing {workflow} run: no table row names a '
                            f'{workflow} run id on head {short}')
    return problems


def fetch_pr(repo: str, number: int) -> tuple[str, str]:
    """(body, head sha) from the REST API. GH_TOKEN or GITHUB_TOKEN if set."""
    api = os.environ.get('GITHUB_API_URL', 'https://api.github.com').rstrip('/')
    request = urllib.request.Request(
        f'{api}/repos/{repo}/pulls/{number}',
        headers={'Accept': 'application/vnd.github+json',
                 'User-Agent': 'kenforma-merge-gate'})
    token = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN')
    if token:
        request.add_header('Authorization', f'Bearer {token}')
    with urllib.request.urlopen(request, timeout=30) as response:
        pull = json.load(response)
    return pull.get('body') or '', pull['head']['sha']


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--pr-number', type=int,
                        help='PR number (reads body and head from the API)')
    source.add_argument('--body-file', help='PR body as a file (needs --head-sha)')
    parser.add_argument('--head-sha', help='40-character head sha for --body-file')
    parser.add_argument('--repo', default=os.environ.get('GITHUB_REPOSITORY') or DEFAULT_REPO)
    parser.add_argument('--docs-only', action='store_true',
                        help="Lead's override: a docs-only PR needs no hardware or pr-tier run")
    args = parser.parse_args(argv)
    try:
        if args.pr_number is not None:
            body, head = fetch_pr(args.repo, args.pr_number)
            label = f'#{args.pr_number}'
        else:
            if not args.head_sha:
                parser.error('--body-file needs --head-sha')
            with open(args.body_file, encoding='utf-8') as handle:
                body = handle.read()
            head, label = args.head_sha, args.body_file
        problems = check_body(body, head, docs_only=args.docs_only)
    except (OSError, ValueError, KeyError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2
    if problems:
        for problem in problems:
            print(f'FAIL {label} @ {head[:MIN_SHA]}: {problem}')
        return 1
    waived = ' (docs-only: hardware and pr-tier waived)' if args.docs_only else ''
    print(f'PASS {label} @ {head[:MIN_SHA]}: terminal ci, hardware and pr-tier runs on '
          f'the head sha{waived}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
