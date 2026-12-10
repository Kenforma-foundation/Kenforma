"""Make an occ pytest-timeout visible in the log (#3262).

pytest-timeout 2.4.0 (the pin in setup.py) fails with
``Timeout (>300.0s) from pytest-timeout.`` — see
``PYTEST_FAILURE_MESSAGE`` in that plugin. The fail is a setup
``ERROR`` when a module fixture is the thing that ran long, and
under ``-q`` / xdist the short summary can drop the reason, so a
300 s death looks like a bare ERROR (the #3260 shape).

This module prints ``Timeout >300s <nodeid>`` — the exact phrase
the issue asked for — and prefixes the crash line so ``-rfEs``
names the budget and the test. It does not change the 300 s
default.
"""

from __future__ import annotations

import re
import sys

#: Exact phrase issue #3262 asked for. Seconds drop a trailing ``.0``
#: so the default prints ``Timeout >300s``, not ``Timeout >300.0s``.
OCC_TIMEOUT_PHRASE = 'Timeout >{seconds}s'

#: pytest-timeout 2.4.0: ``Timeout (>300.0s) from pytest-timeout.``
#: Older wording and our own line are accepted too.
_TIMEOUT_SECONDS_RE = re.compile(
    r'Timeout\s*(?:\(\s*>?\s*| >\s*)(?P<seconds>\d+(?:\.\d+)?)s',
)
_TIMEOUT_HINTS = (
    'from pytest-timeout',
    '+++ Timeout +++',
    'Timeout >',
    'Timeout (>',
)


def format_timeout_seconds(seconds: float) -> str:
    """``300.0`` → ``300`` so the log matches ``Timeout >300s``."""
    value = float(seconds)
    if value.is_integer():
        return str(int(value))
    return f'{value:g}'


def format_occ_timeout_line(nodeid: str, seconds: float) -> str:
    shown = format_timeout_seconds(seconds)
    return f'{OCC_TIMEOUT_PHRASE.format(seconds=shown)} {nodeid}'


def timeout_seconds_from_text(text: str):
    match = _TIMEOUT_SECONDS_RE.search(text or '')
    if match is None:
        return None
    return float(match.group('seconds'))


def text_is_timeout(text: str) -> bool:
    blob = text or ''
    if timeout_seconds_from_text(blob) is not None:
        return True
    return any(hint in blob for hint in _TIMEOUT_HINTS)


def report_longrepr_text(report) -> str:
    parts = [str(getattr(report, 'longrepr', '') or '')]
    crash = getattr(getattr(report, 'longrepr', None), 'reprcrash', None)
    if crash is not None:
        parts.append(str(getattr(crash, 'message', '') or ''))
    for _name, content in getattr(report, 'sections', ()) or ():
        parts.append(str(content))
    return '\n'.join(parts)


def report_is_timeout(report) -> bool:
    """True when this pytest report is a pytest-timeout death."""
    if not getattr(report, 'failed', False):
        return False
    return text_is_timeout(report_longrepr_text(report))


def annotate_timeout_report(report, seconds: float, *, write=None):
    """Prefix the crash line and write ``Timeout >Ns <nodeid>``.

    Returns the line, or ``None`` when this report is not a timeout.
    ``write`` defaults to ``sys.__stderr__.write`` so pytest's own
    capture cannot hide it from the CI log.
    """
    if not report_is_timeout(report):
        return None
    found = timeout_seconds_from_text(report_longrepr_text(report))
    budget = found if found is not None else float(seconds)
    line = format_occ_timeout_line(report.nodeid, budget)
    crash = getattr(getattr(report, 'longrepr', None), 'reprcrash', None)
    if crash is not None:
        message = str(getattr(crash, 'message', '') or '')
        if line not in message:
            crash.message = f'{line} — {message}' if message else line
    dest = write if write is not None else sys.__stderr__.write
    dest(line + '\n')
    sections = list(getattr(report, 'sections', None) or [])
    sections.append(('occ-timeout', line))
    report.sections = sections
    return line
