"""#3262: a pytest-timeout on an occ test must name the budget and the id.

pytest-timeout 2.4.0 fails with ``Timeout (>300.0s) from pytest-timeout.``
Under ``-q`` / xdist that reason can vanish from the short summary.
``tests/occ_timeout_log.py`` prints ``Timeout >300s <nodeid>`` and
prefixes the crash line so ``-rfEs`` still proves the timeout.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.occ_timeout_log import (
    annotate_timeout_report,
    format_occ_timeout_line,
    format_timeout_seconds,
    report_is_timeout,
    text_is_timeout,
    timeout_seconds_from_text,
)


REPO_ROOT = Path(__file__).resolve().parent.parent


def test_default_budget_prints_timeout_gt_300s_without_a_decimal():
    line = format_occ_timeout_line(
        'tests/test_geometry_split_face_edges.py::test_castle',
        300.0,
    )
    assert line == (
        'Timeout >300s tests/test_geometry_split_face_edges.py::test_castle'
    )
    assert format_timeout_seconds(300) == '300'
    assert format_timeout_seconds(0.3) == '0.3'


def test_pytest_timeout_24_message_is_a_timeout():
    """The plugin's own fail text, not only our printed line."""
    plugin = 'Failed: Timeout (>300.0s) from pytest-timeout.'
    assert text_is_timeout(plugin)
    assert timeout_seconds_from_text(plugin) == 300.0
    older = 'Timeout (300.0s) from pytest-timeout.'
    assert text_is_timeout(older)
    assert timeout_seconds_from_text(older) == 300.0
    assert text_is_timeout('+++ Timeout +++')
    assert not text_is_timeout('worker crashed while running')


class _Crash:
    def __init__(self, message):
        self.message = message


class _Longrepr:
    def __init__(self, message):
        self.reprcrash = _Crash(message)

    def __str__(self):
        return self.reprcrash.message


def _report(message, *, failed=True, nodeid='tests/foo.py::test_bar'):
    return SimpleNamespace(
        failed=failed,
        nodeid=nodeid,
        longrepr=_Longrepr(message),
        sections=[],
    )


def test_annotate_writes_the_phrase_and_prefixes_the_crash_line():
    written = []
    report = _report('Failed: Timeout (>300.0s) from pytest-timeout.')
    line = annotate_timeout_report(report, 300.0, write=written.append)
    assert line == 'Timeout >300s tests/foo.py::test_bar'
    assert written == ['Timeout >300s tests/foo.py::test_bar\n']
    assert report.longrepr.reprcrash.message.startswith(
        'Timeout >300s tests/foo.py::test_bar — '
    )
    assert any(section == ('occ-timeout', line) for section in report.sections)
    assert report_is_timeout(report)


def test_annotate_ignores_a_plain_failure():
    written = []
    report = _report('Failed: assert 1 == 2')
    assert annotate_timeout_report(report, 300.0, write=written.append) is None
    assert written == []
    assert report.longrepr.reprcrash.message == 'Failed: assert 1 == 2'


def test_annotate_ignores_a_passing_report():
    written = []
    report = _report(
        'Failed: Timeout (>300.0s) from pytest-timeout.', failed=False)
    assert annotate_timeout_report(report, 300.0, write=written.append) is None
    assert written == []


def test_a_live_timeout_log_shows_timeout_gt_and_the_id(tmp_path):
    """pytest-timeout + -rfEs, with our hook, must print Timeout >Ns <id>."""
    pytest.importorskip('pytest_timeout')
    (tmp_path / 'conftest.py').write_text(
        'import sys\n'
        f'sys.path[:0] = [{str(REPO_ROOT / "tests")!r}, {str(REPO_ROOT)!r}]\n'
        'from occ_timeout_log import annotate_timeout_report\n'
        '\n'
        'def pytest_runtest_logreport(report):\n'
        '    if getattr(report, "failed", False):\n'
        '        annotate_timeout_report(report, 300.0)\n',
        encoding='utf-8',
    )
    (tmp_path / 'test_probe.py').write_text(
        'import time\n'
        'import pytest\n'
        'pytestmark = [pytest.mark.occ, pytest.mark.timeout(0.3)]\n'
        '\n'
        'def test_sleeps():\n'
        '    time.sleep(5)\n',
        encoding='utf-8',
    )
    env = dict(os.environ)
    env['KENFORMA_OCC_TEST_TIMEOUT'] = '300'
    proc = subprocess.run(
        [
            sys.executable, '-m', 'pytest', 'test_probe.py',
            '-q', '-rfEs',
            '-p', 'no:xdist', '-p', 'no:cacheprovider', '-p', 'no:pytest-qt',
        ],
        cwd=tmp_path, capture_output=True, text=True, timeout=20, env=env,
    )
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, out
    assert 'Timeout >0.3s' in out, out
    assert 'test_probe.py::test_sleeps' in out, out
    combined = [
        line for line in out.splitlines()
        if 'Timeout >0.3s' in line and 'test_sleeps' in line
    ]
    assert combined, out


def test_conftest_hook_calls_the_annotator():
    text = (REPO_ROOT / 'tests' / 'conftest.py').read_text(encoding='utf-8')
    assert 'annotate_timeout_report' in text
    assert 'Timeout >300s' in text
    hook = text[text.index('def pytest_runtest_logreport'):]
    assert 'annotate_timeout_report' in hook
    assert 'report.failed' in hook
