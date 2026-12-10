"""Rule-3 ``quarantine`` marker: non-strict xfail; dispatch report job.

Owned by QA. A test red on main twice in 7 days is marked
``@pytest.mark.quarantine(issue=...)`` (docs/ci-quarantine.md).
Default CI applies a non-strict xfail. The hardware job
(``workflow_dispatch`` only, Andrew 2026-11-21) sets
``KENFORMA_QUARANTINE_REPORT=1`` and runs ``-m quarantine``
without xfail; that job reports and does not block.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from tests.conftest import (
    apply_quarantine_xfails,
    markexpr_selects_quarantine,
    quarantine_items_are_deselected,
    quarantine_report_mode,
    quarantine_ticket,
)


REPO_ROOT = Path(__file__).resolve().parent.parent
CI_MARKEXPRS = (
    'not occ and not gpu and not display and not latex',
    'occ',
    'not gpu and not display and not latex',
    'gpu or display or latex',
    'gpu or display',
    'display and not occ and not gpu',
    '',
)


def test_the_marker_is_registered_with_the_policy():
    text = (REPO_ROOT / 'pytest.ini').read_text(encoding='utf-8')
    line = next(ln for ln in text.splitlines() if 'quarantine' in ln
                and not ln.lstrip().startswith('#'))
    assert 'flaky on main' in line
    assert 'docs/ci-quarantine.md' in line
    assert 'non-strict xfail' in line


def test_ci_markexprs_do_not_select_quarantine():
    assert markexpr_selects_quarantine('quarantine')
    assert markexpr_selects_quarantine('quarantine and not gpu')
    assert not markexpr_selects_quarantine('not quarantine')
    for expr in CI_MARKEXPRS:
        assert not markexpr_selects_quarantine(expr), expr


def test_quarantine_items_are_deselected_unless_named():
    class _Config:
        def __init__(self, markexpr):
            self.option = type('opt', (), {'markexpr': markexpr})()

    class _NoneConfig:
        pass

    assert quarantine_items_are_deselected(_Config(''))
    assert quarantine_items_are_deselected(_Config(CI_MARKEXPRS[0]))
    assert not quarantine_items_are_deselected(_Config('quarantine'))
    assert not quarantine_items_are_deselected(_NoneConfig())


def test_xfail_is_non_strict_and_names_the_issue(monkeypatch):
    class _Item:
        def __init__(self, issue=None):
            self.issue = issue
            self.added = []

        def get_closest_marker(self, name):
            if name != 'quarantine' or self.issue is None:
                return None
            return type('mark', (), {
                'kwargs': {'issue': self.issue}, 'args': (),
            })()

        def add_marker(self, mark):
            self.added.append(mark)

    monkeypatch.delenv('KENFORMA_QUARANTINE_REPORT', raising=False)
    kept, marked = _Item(), _Item('#3079')
    apply_quarantine_xfails([kept, marked])
    assert kept.added == []
    assert len(marked.added) == 1
    xfail = marked.added[0]
    assert xfail.name == 'xfail'
    assert xfail.kwargs.get('strict') is False
    assert '#3079' in xfail.kwargs.get('reason', '')


def test_report_mode_leaves_the_test_as_a_real_result(monkeypatch):
    monkeypatch.setenv('KENFORMA_QUARANTINE_REPORT', '1')
    assert quarantine_report_mode() is True

    class _Item:
        def __init__(self):
            self.added = []

        def get_closest_marker(self, name):
            return object() if name == 'quarantine' else None

        def add_marker(self, mark):
            self.added.append(mark)

    item = _Item()
    apply_quarantine_xfails([item])
    assert item.added == []


def test_pytest_knows_the_marker(pytestconfig):
    names = [m.split(':', 1)[0].strip() for m in pytestconfig.getini('markers')]
    assert any(name.split('(', 1)[0] == 'quarantine' for name in names)


#: Node id -> ticket. Function-level ``@pytest.mark.quarantine``.
QUARANTINED = {
    'tests/test_real_display_focus_workers.py::'
    'test_plain_n2_puts_the_real_display_focus_tests_on_one_worker':
        '#3567',
    'tests/test_ui_sketch_trim_preview.py::'
    'test_trim_hover_recomputes_when_geometry_under_the_same_name_changes':
        '#3243',
    'tests/test_ui_extrude_place.py::'
    'test_select_sketch_extrude_writes_source_and_volume':
        '#3050',
    'tests/test_ui_sketch_typed_dimension_display.py::'
    'test_not_created_status_sticks_after_real_auto_run_on_extrude':
        '#3613',
}

#: Module path -> ticket. File-level ``pytestmark`` is refused (N1).
QUARANTINED_MODULES = {}

_MARK = re.compile(
    r'pytest\.mark\.quarantine\((?:issue|reason)=["\']([^"\']+)["\']\)')
_CLASS = re.compile(r'^class (\w+)')
_DEF = re.compile(r'^( *)def (\w+)')


def _quarantine_nodes():
    """``(nodeid, ticket)`` for every function-level quarantine mark."""
    found = {}
    for path in sorted((REPO_ROOT / 'tests').glob('test_*.py')):
        rel = path.relative_to(REPO_ROOT).as_posix()
        ticket = None
        current_class = None
        for line in path.read_text(encoding='utf-8').splitlines():
            cls = _CLASS.match(line)
            if cls:
                current_class = cls.group(1)
                continue
            hit = _MARK.search(line)
            if hit and line.lstrip().startswith('@'):
                ticket = hit.group(1)
                continue
            fn = _DEF.match(line)
            if fn is None:
                continue
            indent, name = fn.group(1), fn.group(2)
            if indent == '':
                current_class = None
            if ticket is None:
                continue
            if indent and current_class:
                node = f'{rel}::{current_class}::{name}'
            else:
                node = f'{rel}::{name}'
            found[node] = ticket
            ticket = None
    return found


def _quarantine_modules():
    """``path -> ticket`` for a module-level ``pytestmark`` quarantine."""
    found = {}
    for path in sorted((REPO_ROOT / 'tests').glob('test_*.py')):
        rel = path.relative_to(REPO_ROOT).as_posix()
        text = path.read_text(encoding='utf-8')
        if 'pytestmark' not in text:
            continue
        for line in text.splitlines():
            if line.lstrip().startswith('@'):
                continue
            hit = _MARK.search(line)
            if hit:
                found[rel] = hit.group(1)
                break
    return found


def test_exactly_these_nodes_carry_quarantine_tickets():
    assert _quarantine_nodes() == QUARANTINED
    assert _quarantine_modules() == QUARANTINED_MODULES


def test_the_policy_doc_names_the_bar_and_the_nightly_job():
    text = (REPO_ROOT / 'docs' / 'ci-quarantine.md').read_text(
        encoding='utf-8')
    assert 'twice' in text and '7 days' in text
    assert 'KENFORMA_QUARANTINE_REPORT' in text
    assert 'hardware.yml' in text
    assert '#3567' in text
    assert '#3050' in text
    assert '#3243' in text
    assert '#3613' in text
    assert '#3579' in text
    assert 'cpu-runner display tier native segfault (Qt/llvmpipe)' in text
    assert 'continue-on-error' in text


def test_hardware_yml_has_a_non_blocking_nightly_quarantine_job():
    import yaml
    text = (REPO_ROOT / '.github' / 'workflows' / 'hardware.yml').read_text(
        encoding='utf-8')
    doc = yaml.safe_load(text)
    job = doc['jobs']['quarantine']
    assert job.get('continue-on-error') is True
    assert str(job.get('if', '')).strip() == (
        "github.event_name == 'workflow_dispatch'")
    assert job.get('runs-on') == ['self-hosted', 'linux', 'gpu']
    env = job.get('env') or {}
    assert env.get('KENFORMA_QUARANTINE_REPORT') == '1'
    report = next(
        step for step in job['steps'] if step.get('name') == 'Quarantine report')
    assert report.get('continue-on-error') is True
    assert '-m quarantine' in report['run']
    assert '"$RUNNER_TEMP/kf-venv/bin/python"' in report['run']


def test_ticket_helper_prefers_issue():
    mark = type('mark', (), {
        'kwargs': {'issue': '#3079', 'reason': 'old'}, 'args': (),
    })()
    assert quarantine_ticket(mark) == '#3079'
    old = type('mark', (), {'kwargs': {'reason': '#3243'}, 'args': ()})()
    assert quarantine_ticket(old) == '#3243'
