#!/usr/bin/env python3
"""
scripts/classify_worker_crash.py
=================================
Tells a known `pytest-xdist` worker crash apart from a real regression,
mechanically, from a `pytest -rfE` log — Tier 1 of the proposal in
`docs/flake-register.md` §3.

Why this exists: once `--max-worker-restart=0` lands
(`docs/draft-workflows/hardware.yml`), any dead worker turns the whole
integration run red, the same red as a genuine test failure. Today
telling them apart means reading the crash location and comparing it
against the flake register by eye. This script makes that comparison
a `diff`-able verdict instead.

How it reads a log: `pytest-xdist` itself already distinguishes the two
shapes of red in its own output (`xdist/dsession.py`):

  * a worker that dies *while a specific test is running* is reported as
    that test **FAILED**, with a reason of the literal form
    ``worker 'gwN' crashed while running '<nodeid>'`` — so it shows up in
    the `-rfE` short summary exactly like a real assertion failure would,
    just with a recognisable reason string;
  * a worker that dies *between* tests (no test attributable) has no
    matching FAILED line at all — only a bare ``[gwN] node down: <why>``
    line, which is why one of the register's own crash sites shows "no
    test body on the stack."

FAILED/ERROR short-summary lines are still anchored at the start of a
line. ``[gwN] node down`` and ``Fatal Python error`` are not: pytest
``-q`` progress dots can prefix both (hardware full 39289784814). A
dotted ``[gwN] node down`` with zero FAILED/ERROR lines is
**KNOWN_CRASH**, the same family as a bare node-down (the register's
"no test body on the stack" case). That is a widening of the match:
the pattern no longer requires the token at column 0. A log downloaded
from GitHub Actions (the job's "Download log archive", or
`GET /repos/{owner}/{repo}/actions/jobs/{id}/logs`) prefixes every
line with a timestamp such as ``2026-09-27T23:16:23.5741309Z `` (and
sometimes a UTF-8 BOM), so until that prefix was handled such a log
matched neither and came out **CLEAN**, even with a known crash or a
real failure in it. The prefix is now stripped from every line before
classifying (``strip_github_timestamps``); a log without it is
unchanged.

Two more shapes, since a serial tier crashed on main (hardware full
36377867529 and 36379113946) and both job logs still came out CLEAN:

  * a tier run in one pytest process dies with the process. There is no
    FAILED line and no `node down`, only faulthandler's
    ``Fatal Python error: Segmentation fault`` block. Its
    ``Current thread`` stack names the test file that was running: the
    innermost frame in a ``tests/test_*.py`` file (a fixture such as
    ``window`` or ``qapp`` counts; the test function need not be on the
    stack). The path is cut at its last ``/tests/``, so a runner's
    checkout path does not matter.
  * a run without ``-rfE`` (or with a narrow terminal) has no whole
    FAILED line for a crash, but xdist still writes its own line,
    ``worker 'gwN' crashed while running '<nodeid>'``, in the FAILURES
    section. That line is read wherever it stands, and a FAILED line
    whose reason was cut off after ``worker 'gwN' crashed`` counts as a
    crash of its own nodeid.
  * pytest -v can print the nodeid on the same line as
    ``Fatal Python error: Segmentation fault`` (hardware full
    37033852285 @ 25ea8f48 and 37026530985 @ 58cb63a6). The phrase is
    matched wherever it stands on the line, not only at column 0, so
    ``fatal_errors`` still sees the block and the #3034 rerun is not
    skipped as a timeout or OOM.

The same logs had a real failure too, visible only in pytest's closing
count (``1 failed, 25095 passed, ...``) because that tier ran without
``-rfE``. So the closing counts are read as well, with or without the
``=`` padding.

Verdict rules:

  1. No FAILED/ERROR line, no `node down` line, no crash line, no
     ``Fatal Python error`` block and no failed or error count in any
     closing summary → **CLEAN**.
  2. Otherwise **REGRESSION** if any of these holds:

     a. a FAILED/ERROR line whose reason is not an xdist crash (a real
        failure, unrelated to a worker crash);
     b. a crash (FAILED reason or xdist's own line) of a test whose file
        matches none of the registered patterns below (a new site);
     c. a ``Fatal Python error`` other than ``Segmentation fault`` (the
        register's family is a segfault; an abort is something else);
     d. a ``Fatal Python error`` whose current thread runs a test file no
        pattern covers, or no test file at all when no worker went down
        and no xdist crash was attributed (a single-process crash
        outside any test is not the family). A registered-file FAILED
        reason ``worker 'gwN' crashed while running`` already names the
        node, so a Fatal glued onto progress dots — or a current thread
        of only pytest/xdist frames — is still this family;
     e. more failures and errors in the closing summaries, taken
        together, than distinct crashed tests: something failed besides
        the crashes.

  3. Otherwise → **KNOWN_CRASH**: every piece of red is a registered
     crash, or a bare or dotted `node down` (the register's "no test
     body on the stack" case; pytest ``-q`` may glue the token onto
     progress dots).

A serial crash still ends its tier early. The classifier names the
crash; the hardware workflow's own step now keeps the tier going after
one (``--max-worker-restart``), so fewer tests go unrun.

The registered patterns are read from `docs/flake-register.md` itself
(the ``<!-- known-crash-file-pattern: ... -->`` markers in its "Heap
corruption" entry), not hardcoded here, so the register stays the
single source. Each marker line holds one `fnmatch` glob; a crashed
file is covered if it matches any of them. The main one is a glob, not
an enumerated file list, on purpose:
the register's own finding 9 (#416) established that this crash needs
*history* — windows an earlier test file built and let go — not a
fixed identity, so the detector can be any file in the family, not
only the two or three sites caught so far. Widening the file list by
hand every time a new detector turns up chases the wrong thing; adding
a newly observed file as an *example* in the register's prose is still
worth doing for a human reader, but the pattern itself should already
cover it.

A further marker line is for the exception: a detector outside that
glob, registered as one exact file on purpose, by the lead's ruling.
`tests/test_drawing_menu.py` is the first (it builds a real
`KenformaMainWindow` but is not a `tests/test_ui_*.py` file; Lead 2,
2026-09-27, narrow add). `fnmatch` has no alternation, so one glob
cannot name both without widening to unrelated files.

Usage
-----
    python scripts/classify_worker_crash.py path/to/run.log
    pytest tests -rfE ... 2>&1 | python scripts/classify_worker_crash.py

Prints exactly one word — ``CLEAN``, ``KNOWN_CRASH``, or ``REGRESSION``
— to stdout, and exits 0 for CLEAN/KNOWN_CRASH, 1 for REGRESSION, so it
can gate a shell pipeline directly.
"""

from __future__ import annotations

import argparse
import fnmatch
import re
import sys
from collections.abc import Iterable
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
FLAKE_REGISTER = REPO_ROOT / 'docs' / 'flake-register.md'

CLEAN = 'CLEAN'
KNOWN_CRASH = 'KNOWN_CRASH'
REGRESSION = 'REGRESSION'

# pytest's short test summary info, e.g.:
#   FAILED tests/test_ui_shortcuts.py::test_foo[bar] - worker 'gw1' crashed while running '...'
#   ERROR tests/test_baz.py::test_setup - Exception: boom
_FAILED_RE = re.compile(
    r'^(?:FAILED|ERROR)\s+(?P<nodeid>\S+)(?:\s+-\s+(?P<reason>.*))?$',
    re.MULTILINE,
)

# xdist/dsession.py DSession.pytest_testnodedown:
#   self.write_line(f"[{node.gateway.id}] node down: {error}")
# Not ^-anchored: pytest -q progress dots can prefix the line
# (hardware full 39289784814 job 118187114651, gw7 drawing_menu).
# A dotted match with zero FAILED lines is the same KNOWN_CRASH as a
# bare node-down.
_NODE_DOWN_RE = re.compile(r'\[(?P<worker>gw\d+)\] node down: (?P<reason>.*)$', re.MULTILINE)

# xdist/dsession.py DSession.handle_crashitem:
#   msg = f"worker {worker.gateway.id!r} crashed while running {nodeid!r}"
_CRASHED_WHILE_RE = re.compile(r"worker '[^']*' crashed while running '(?P<nodeid>[^']+)'")

# xdist's own line, where it stands alone (the FAILURES section, or a
# log without -rfE):
#   worker 'gw2' crashed while running 'tests/test_x.py::test_y'
_CRASH_LINE_RE = re.compile(
    r"^worker '[^']*' crashed while running '(?P<nodeid>[^']+)'\s*$",
    re.MULTILINE,
)

# A FAILED reason cut short by the terminal width still starts like this.
_CRASH_REASON_START_RE = re.compile(r"^worker '[^']*' crashed\b")

# faulthandler: "Fatal Python error: Segmentation fault", then a blank
# line, other threads' blocks, and "Current thread 0x... (most recent
# call first):" with one "  File ..." line per frame.
# Not ^-anchored: pytest -v prints the nodeid on the same line
# (hardware full 37033852285, 37026530985). $ still ends the line.
_FATAL_RE = re.compile(r'Fatal Python error: (?P<kind>.+?)\s*$', re.MULTILINE)
_CURRENT_THREAD_RE = re.compile(r'^Current thread 0x[0-9a-fA-F]+ ', re.MULTILINE)
_FRAME_RE = re.compile(r'^  File "(?P<path>[^"]+)", line \d+ in (?P<func>\S+)')
SEGFAULT = 'Segmentation fault'

# pytest's closing count, padded or not:
#   ==== 1 failed, 9759 passed, 63 skipped in 340.12s (0:05:40) ====
#   1 failed, 25095 passed, 91 skipped, 20 xfailed, 151 warnings in 763.85s (0:12:43)
_SUMMARY_RE = re.compile(
    r'^(?:=+ )?(?P<counts>\d+ [a-z]+(?:, \d+ [a-z]+)*) in \d+(?:\.\d+)?s\b',
    re.MULTILINE,
)
_RED_COUNT_RE = re.compile(r'(?P<n>\d+) (?:failed|errors?)\b')

# GitHub Actions job-log line prefix, e.g. "2026-09-27T23:16:23.5741309Z ".
# Downloaded logs also carry a UTF-8 BOM at the start of some lines.
_GITHUB_TIMESTAMP_RE = re.compile(
    r'^\ufeff?\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z ?',
    re.MULTILINE,
)


def strip_github_timestamps(log_text: str) -> str:
    """`log_text` with GitHub's per-line timestamp prefix removed from
    every line that has one. Other lines are left as they are."""
    return _GITHUB_TIMESTAMP_RE.sub('', log_text)


_KNOWN_PATTERN_RE = re.compile(
    r'<!--\s*known-crash-file-pattern:\s*(?P<pattern>\S+)\s*-->',
)


def load_known_crash_patterns(register_path: Path = FLAKE_REGISTER) -> tuple[str, ...]:
    """The globs this register's tracked crash family matches on, read
    from its `known-crash-file-pattern` markers, in register order."""
    text = register_path.read_text(encoding='utf-8')
    patterns = tuple(m.group('pattern') for m in _KNOWN_PATTERN_RE.finditer(text))
    if not patterns:
        raise ValueError(
            f'{register_path}: no <!-- known-crash-file-pattern: ... --> '
            "marker found. The register is the single source for this "
            'script\'s pattern; without the marker there is nothing to '
            'classify against.'
        )
    return patterns


def _test_file(path: str) -> str | None:
    """``tests/...`` for a ``test_*.py`` file under a ``tests`` directory,
    cut at the last ``/tests/`` so the checkout's own path cannot count."""
    path = '/' + path.replace('\\', '/')
    if '/tests/' not in path:
        return None
    rel = path.rsplit('/tests/', 1)[1]
    name = rel.rsplit('/', 1)[-1]
    if name.startswith('test_') and name.endswith('.py'):
        return 'tests/' + rel
    return None


def fatal_errors(log_text: str) -> list[tuple[str, str | None]]:
    """Each ``Fatal Python error`` block as (kind, test file), the file as
    ``tests/...`` from the innermost ``tests/test_*.py`` frame of the
    current thread, or None when no test file is on that stack."""
    found = []
    starts = list(_FATAL_RE.finditer(log_text))
    for i, m in enumerate(starts):
        end = starts[i + 1].start() if i + 1 < len(starts) else len(log_text)
        block = log_text[m.end():end]
        test_file = None
        current = _CURRENT_THREAD_RE.search(block)
        if current is not None:
            for line in block[current.end():].splitlines()[1:]:
                frame = _FRAME_RE.match(line)
                if frame is None:
                    break
                test_file = _test_file(frame.group('path'))
                if test_file is not None:
                    break
        found.append((m.group('kind'), test_file))
    return found


def summary_red_count(log_text: str) -> int:
    """Failures plus errors over every closing pytest summary in the log."""
    return sum(
        int(red.group('n'))
        for line in _SUMMARY_RE.finditer(log_text)
        for red in _RED_COUNT_RE.finditer(line.group('counts'))
    )


def failed_entries(log_text: str) -> list[tuple[str, str]]:
    """``(nodeid, reason)`` for each FAILED/ERROR short-summary line."""
    log_text = strip_github_timestamps(log_text)
    return [
        (m.group('nodeid'), m.group('reason') or '')
        for m in _FAILED_RE.finditer(log_text)
    ]


def crashed_nodeids(log_text: str) -> list[str]:
    """Nodeids from xdist ``worker 'gwN' crashed while running '<nodeid>'``.

    First-seen order. A FAILED reason cut off after ``crashed`` contributes
    that line's own nodeid, the same way ``classify_log`` counts it.
    """
    log_text = strip_github_timestamps(log_text)
    seen: list[str] = []
    found: set[str] = set()

    def add(nodeid: str) -> None:
        if nodeid and nodeid not in found:
            found.add(nodeid)
            seen.append(nodeid)

    for match in _CRASHED_WHILE_RE.finditer(log_text):
        add(match.group('nodeid'))
    for nodeid, reason in failed_entries(log_text):
        if _CRASHED_WHILE_RE.search(reason):
            continue
        if _CRASH_REASON_START_RE.match(reason):
            add(nodeid)
    return seen


def failed_nodeids_are_only(log_text: str, crashed: Iterable[str]) -> bool:
    """True when every FAILED/ERROR line is one of ``crashed``.

    A real assertion or a crash attributed to a different nodeid is false.
    No FAILED lines is true (a bare ``node down`` has nothing to rerun).
    """
    crashed_set = set(crashed)
    for nodeid, reason in failed_entries(log_text):
        crash = _CRASHED_WHILE_RE.search(reason)
        if crash is not None:
            if crash.group('nodeid') not in crashed_set or nodeid not in crashed_set:
                return False
        elif _CRASH_REASON_START_RE.match(reason):
            if nodeid not in crashed_set:
                return False
        else:
            return False
    return True


def classify_log(log_text: str, known_crash_patterns: str | Iterable[str]) -> str:
    """CLEAN, KNOWN_CRASH, or REGRESSION for one pytest log.
    `known_crash_patterns` is one glob or several; a crashed file is
    covered if it matches any of them."""
    if isinstance(known_crash_patterns, str):
        known_crash_patterns = (known_crash_patterns,)
    known_crash_patterns = tuple(known_crash_patterns)
    log_text = strip_github_timestamps(log_text)

    def covered(path: str) -> bool:
        return any(fnmatch.fnmatch(path, p) for p in known_crash_patterns)

    failures = [
        (m.group('nodeid'), m.group('reason') or '')
        for m in _FAILED_RE.finditer(log_text)
    ]
    node_downs = _NODE_DOWN_RE.findall(log_text)
    crashed = {m.group('nodeid') for m in _CRASH_LINE_RE.finditer(log_text)}
    fatals = fatal_errors(log_text)
    red_count = summary_red_count(log_text)

    if not (failures or node_downs or crashed or fatals or red_count):
        return CLEAN

    for nodeid, reason in failures:
        crash_m = _CRASHED_WHILE_RE.search(reason)
        if crash_m is not None:
            crashed.add(crash_m.group('nodeid'))
        elif _CRASH_REASON_START_RE.match(reason):
            # The reason was cut off; the crashed test is this line's own.
            crashed.add(nodeid)
        else:
            # A FAILED/ERROR line that isn't xdist's own crash-attribution
            # shape is a real assertion or exception — unrelated to any
            # worker crash, known or not.
            return REGRESSION

    for nodeid in crashed:
        if not covered(nodeid.split('::')[0]):
            # A worker crash, but not at a site any of this register's
            # patterns covers.
            return REGRESSION

    for kind, test_file in fatals:
        if kind != SEGFAULT:
            return REGRESSION
        if test_file is None:
            # Current thread named no tests/test_*.py (pytest/xdist
            # internals, or Fatal glued onto progress dots). A
            # registered crash FAILED line already attributed the
            # nodeid; a bare node down is the register's "no test body
            # on the stack" case. Only a Fatal with neither is news.
            if not node_downs and not crashed:
                return REGRESSION
        elif not covered(test_file):
            return REGRESSION

    if red_count > len(crashed):
        # Something failed besides the crashes, and its FAILED line is
        # not in the log (no -rfE).
        return REGRESSION

    # Every piece of red is a crash in a file a pattern covers. Any bare
    # `node down` lines left over are the "no test body on the stack"
    # case the register documents for this same crash family — not
    # grounds to call this a regression.
    return KNOWN_CRASH


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument(
        'log', nargs='?', type=Path,
        help='Path to a pytest -rfE log. Reads stdin if omitted.',
    )
    args = parser.parse_args(argv)

    log_text = args.log.read_text(encoding='utf-8') if args.log else sys.stdin.read()
    known_crash_patterns = load_known_crash_patterns()
    verdict = classify_log(log_text, known_crash_patterns)

    print(verdict)
    return 0 if verdict != REGRESSION else 1


if __name__ == '__main__':
    sys.exit(main())
