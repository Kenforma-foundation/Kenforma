#!/usr/bin/env python3
"""
scripts/rerun_known_worker_crashes.py
=====================================
After a hardware pytest step exits non-zero, decide whether the only
red is a `docs/flake-register.md` §1 known worker crash, and if so
rerun each crashed nodeid once in a fresh process.

This is not a second classifier. The verdict is
`scripts/classify_worker_crash.py` (`CLEAN` / `KNOWN_CRASH` /
`REGRESSION`). This script only extracts the xdist
``worker 'gwN' crashed while running '<nodeid>'`` nodeids, asks
whether every FAILED/ERROR line is one of those nodeids, and reruns.

A red step becomes green only when all of these hold:

  * the original pytest exit code is ``1`` (collection/usage ``2``–``5``
    stay that rc; they are not recovered);
  * the log does not contain ``maximum crashed workers reached``
    (the restart cap; the rest of the tier did not run);
  * at least one crashed nodeid matches a register pattern, and no
    more than ``MAX_RECOVERED`` (3) such nodeids;
  * no pytest-timeout ``+++ Timeout +++`` or faulthandler
    ``Timeout (`` falls inside a crashed test's own section (its
    pytest ``-v`` start line through the next test's ``-v`` start).
    A dump in another test — the bladerow / clash 240 s faulthandler
    dump — does not disqualify. No ``-v`` start for a crashed
    nodeid falls back to an anywhere-match (fail-closed);
  * the log has no OOM kill (``Out of memory``, ``MemoryError``,
    a ``Killed`` line);
  * ``cwc.fatal_errors()`` supplies one ``Segmentation fault`` per
    known-crash nodeid (a timeout or OOM death has no such block).
    A Fatal whose current thread named no ``tests/test_*.py`` still
    covers the xdist-attributed nodeid;
  * each known-crash nodeid then passes once as
    ``python -m pytest -p no:xdist -p no:cacheprovider <nodeid>``
    with the caller's extra args (the same ``-m`` markers and, on
    the serial tier, the same ``--timeout`` / faulthandler flags).

Known-crash nodeids are still rerun when `classify_log` is
`REGRESSION` because of other non-crash FAILED lines. Those other
reds keep the step red; the output says the known crashes were
recovered. A failed isolated rerun, `CLEAN` with a non-zero rc
(usage / collection), a timeout/OOM, too many crashes, or the
restart cap still refuse. Nothing is skipped, xfailed, or deselected.

On a recovered step, one ``::warning::`` per nodeid names the test
and the flake-register entry, and ``$GITHUB_STEP_SUMMARY`` gets
``recovered N known worker crash(es) (docs/flake-register.md §1)``.
When other reds remain, that line ends ``; other failures remain``.

Usage
-----
    python scripts/rerun_known_worker_crashes.py \\
        --log path/to/tier.log --rc 1 \\
        --python "$RUNNER_TEMP/kf-venv/bin/python" -- \\
        --timeout 300 --timeout-method thread -o faulthandler_timeout=240 \\
        -m "gpu or display or latex"
"""

from __future__ import annotations

import argparse
import fnmatch
import os
import re
import shlex
import subprocess
import sys
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import classify_worker_crash as cwc  # noqa: E402

FLAKE_ENTRY = 'docs/flake-register.md §1'
# 37044782609 had three §1 crashes in one serial step (gw0/gw1/gw2
# replacements). 2 would leave that run red after the timeout-scope
# fix; 3 is the observed count, not the restart cap (5).
MAX_RECOVERED = 3
# Same start-of-line text the serial step greps for.
_CAP_RE = re.compile(r'^maximum crashed workers reached: [0-9]+', re.MULTILINE)
_TIMEOUT_MARKERS = ('+++ Timeout +++', 'Timeout (', 'Timeout >')
_OOM_MARKERS = ('Out of memory', 'MemoryError')
# A section opens only at a pytest -v start: the nodeid is the first
# token (``Fatal Python error`` or ``Timeout (0:04:00)!`` may follow).
# Progress, short-summary FAILED/ERROR, and xdist's crash line come
# after the dump, so they must not open the section — a log with no
# -v start (``-q``, or a nodeid with a space) falls back to the
# anywhere-match instead.
_V_START_RE = re.compile(r'^(?P<nodeid>tests/\S+::\S+)')
_KILLED_LINE_RE = re.compile(r'^(?:Killed|Killed process)\b')


def isolated_rerun_command(
    python: str, nodeid: str, extra: Sequence[str] = (),
) -> list[str]:
    """One fresh pytest process for ``nodeid``. Extra args are the markers."""
    return [
        python, '-m', 'pytest',
        '-p', 'no:xdist', '-p', 'no:cacheprovider',
        *extra, '--', nodeid,
    ]


def _rerun_subprocess_timeout(extra: Sequence[str]) -> int:
    """Seconds for ``subprocess.run(cmd, timeout=``. Prefer the forwarded
    ``--timeout``, plus a minute so pytest-timeout can fire first."""
    words = list(extra)
    for i, word in enumerate(words):
        if word == '--timeout' and i + 1 < len(words):
            return int(words[i + 1]) + 60
        if word.startswith('--timeout='):
            return int(word.split('=', 1)[1]) + 60
    return 360


def _log_has_timeout(log_text: str) -> bool:
    """Anywhere-match. Used only as the fail-closed fallback when a
    crashed nodeid has no section, and by the mutation test."""
    return any(marker in log_text for marker in _TIMEOUT_MARKERS)


def _v_starts(log_text: str) -> list[tuple[int, str]]:
    """``(offset, nodeid)`` for each pytest ``-v`` start line."""
    found: list[tuple[int, str]] = []
    pos = 0
    for line in log_text.splitlines(keepends=True):
        match = _V_START_RE.match(line)
        if match is not None:
            found.append((pos, match.group('nodeid')))
        pos += len(line)
    return found


def _section_for_nodeid(log_text: str, nodeid: str) -> str | None:
    """Text from ``nodeid``'s first ``-v`` start through the next test.

    One live worker: the serial step is ``-n 1``, and a replacement
    after a crash is still one process, so ``-v`` lines are not
    interleaved. A ``-n 8`` log can interleave workers; this
    sectioner does not try to un-interleave them.
    """
    starts = _v_starts(log_text)
    for i, (pos, start_id) in enumerate(starts):
        if start_id != nodeid:
            continue
        end_at = len(log_text)
        for later_pos, later_id in starts[i + 1:]:
            if later_id != nodeid:
                end_at = later_pos
                break
        return log_text[pos:end_at]
    return None


def _timeout_in_crashed_sections(
    log_text: str, crashed: Sequence[str],
) -> bool:
    """True when a timeout marker sits inside a crashed test's section.

    A marker in another test (the 240 s faulthandler dump on the
    bladerow or clash gate) does not count. No ``-v`` start for a
    crashed nodeid falls back to an anywhere-match (fail-closed).
    """
    for nodeid in crashed:
        section = _section_for_nodeid(log_text, nodeid)
        if section is None:
            if _log_has_timeout(log_text):
                return True
        elif any(marker in section for marker in _TIMEOUT_MARKERS):
            return True
    return False


def _log_has_oom(log_text: str) -> bool:
    """OOM is fail-closed on the whole log; it is never an expected dump."""
    if any(marker in log_text for marker in _OOM_MARKERS):
        return True
    return any(
        _KILLED_LINE_RE.match(line.strip())
        for line in log_text.splitlines()
    )


def _file_is_known_crash(path: str, patterns: Iterable[str]) -> bool:
    return any(fnmatch.fnmatch(path, pattern) for pattern in patterns)


def _known_crashed_nodeids(
    crashed: Sequence[str], patterns: Iterable[str],
) -> list[str]:
    """Crashed nodeids whose file matches a register pattern, first-seen order."""
    return [nodeid for nodeid in crashed
            if _file_is_known_crash(nodeid.split('::')[0], patterns)]


def _segfaults_cover_crashed_nodeids(log_text: str, crashed: Sequence[str]) -> bool:
    """One ``Segmentation fault`` from ``cwc.fatal_errors()`` per nodeid.

    A Fatal whose current thread named no ``tests/test_*.py`` file
    (pytest/xdist internals only, or a Fatal glued onto progress dots)
    still covers one crashed nodeid: xdist already attributed that
    nodeid. A timeout or OOM death has no Segmentation fault at all.
    """
    remaining = [
        path for kind, path in cwc.fatal_errors(log_text)
        if kind == cwc.SEGFAULT
    ]
    for nodeid in crashed:
        test_file = nodeid.split('::')[0]
        if test_file in remaining:
            remaining.remove(test_file)
        elif None in remaining:
            remaining.remove(None)
        else:
            return False
    return True


def _append_step_summary(n_recovered: int, *, other_reds: bool = False) -> None:
    path = os.environ.get('GITHUB_STEP_SUMMARY')
    if not path:
        return
    extra = '; other failures remain' if other_reds else ''
    line = f'recovered {n_recovered} known worker crash(es) ({FLAKE_ENTRY}){extra}\n'
    with Path(path).open('a', encoding='utf-8') as handle:
        handle.write(line)


def handle_known_crash_reruns(
    *,
    log_text: str,
    rc: int,
    python: str,
    extra: Sequence[str] = (),
    run_pytest: Callable[[list[str]], int] | None = None,
) -> int:
    """Exit code for the hardware step after reading ``log_text``.

    ``run_pytest`` is the isolated rerun; tests pass a stub. The default
    is ``subprocess.run(cmd, timeout=...)``.
    """
    if rc != 1:
        return rc

    if run_pytest is None:
        timeout = _rerun_subprocess_timeout(extra)

        def run_pytest(cmd: list[str]) -> int:
            return subprocess.run(cmd, timeout=timeout).returncode

    log_text = cwc.strip_github_timestamps(log_text)
    if _CAP_RE.search(log_text):
        crashed = cwc.crashed_nodeids(log_text)
        last = crashed[-1] if crashed else 'an unnamed test'
        print(
            f'::error::worker restart cap reached, last crash in {last}; '
            'the tests after it did not run',
            flush=True,
        )
        return rc

    patterns = cwc.load_known_crash_patterns()
    verdict = cwc.classify_log(log_text, patterns)
    crashed = cwc.crashed_nodeids(log_text)
    known = _known_crashed_nodeids(crashed, patterns)
    other_reds = (
        verdict != cwc.KNOWN_CRASH
        or not cwc.failed_nodeids_are_only(log_text, known)
    )
    print(f'classify_worker_crash: {verdict}', flush=True)

    if not known:
        if verdict == cwc.KNOWN_CRASH:
            print(
                "KNOWN_CRASH but no worker 'gwN' crashed while running "
                "'<nodeid>' line; not rerunning",
                flush=True,
            )
        else:
            print(
                'not an isolated flake-register §1 crash; not rerunning',
                flush=True,
            )
        return rc

    if _timeout_in_crashed_sections(log_text, known):
        print(
            '+++ Timeout +++, Timeout (, or Timeout > in a crashed '
            'test section; not recovering a pytest-timeout or '
            'faulthandler kill as flake-register §1',
            flush=True,
        )
        return rc

    if _log_has_oom(log_text):
        print(
            'Out of memory, MemoryError, or Killed in the log; '
            'not recovering an OOM death as flake-register §1',
            flush=True,
        )
        return rc

    if not _segfaults_cover_crashed_nodeids(log_text, known):
        print(
            'no Segmentation fault from cwc.fatal_errors() for every '
            'crashed nodeid; not rerunning a timeout or OOM death',
            flush=True,
        )
        return rc

    if len(known) > MAX_RECOVERED:
        listed = ', '.join(known)
        print(
            f'::error::{len(known)} known worker crashes exceeds '
            f'MAX_RECOVERED={MAX_RECOVERED}: {listed}; not rerunning',
            flush=True,
        )
        return rc

    results: list[tuple[str, int]] = []
    for nodeid in known:
        cmd = isolated_rerun_command(python, nodeid, extra)
        print('rerun:', ' '.join(shlex.quote(part) for part in cmd), flush=True)
        results.append((nodeid, run_pytest(cmd)))

    failed = [(nodeid, code) for nodeid, code in results if code != 0]
    if failed:
        for nodeid, code in failed:
            print(f'isolated rerun failed: {nodeid} (exit {code})', flush=True)
        return rc

    for nodeid, _code in results:
        print(
            f'::warning::known worker crash ({FLAKE_ENTRY}) in {nodeid}; '
            'isolated rerun passed',
            flush=True,
        )
    n_recovered = len(results)
    if other_reds:
        print(
            f'recovered {n_recovered} known worker crash(es) ({FLAKE_ENTRY}); '
            'other failures remain',
            flush=True,
        )
        _append_step_summary(n_recovered, other_reds=True)
        return rc
    _append_step_summary(n_recovered)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument(
        '--log', type=Path, required=True,
        help='pytest log the hardware step teed (serial-tier.log or pure-occ).',
    )
    parser.add_argument(
        '--rc', type=int, required=True,
        help='Exit code of that pytest run. Only rc 1 may recover.',
    )
    parser.add_argument(
        '--python', default=sys.executable,
        help='Interpreter for the isolated rerun (the job venv).',
    )
    parser.add_argument(
        'pytest_args', nargs='*',
        help='Extra pytest args forwarded to each rerun (the same -m markers).',
    )
    args = parser.parse_args(argv)
    log_text = args.log.read_text(encoding='utf-8', errors='replace')
    return handle_known_crash_reruns(
        log_text=log_text,
        rc=args.rc,
        python=args.python,
        extra=args.pytest_args,
    )


if __name__ == '__main__':
    sys.exit(main())
