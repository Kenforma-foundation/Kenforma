"""
tests/test_timing_marker_audit.py
=================================
Every test that asserts a measured time carries ``@pytest.mark.timing``.

``tests/conftest.py`` skips ``timing`` tests on the Spot T4
(``KF_RUNNER_KIND=cloud-gpu``) and runs them everywhere else. A bound
added without the mark would run on shared vCPUs and flake there, so
``tests/timing_audit.py`` scans ``tests/test_*.py`` and this pin fails
on an unmarked one. Unmarked itself: it reads source, it times nothing.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.timing_audit import (
    EXCLUDED_TIMING,
    file_findings,
    timing_audit,
    timing_findings,
)


REPO = Path(__file__).resolve().parent.parent
STARFIGHTER = ('tests/test_starfighter.py::TestItStaysCheapEnoughToDemo::'
               'test_the_assembly_builds_quickly')
SHADE = next(iter(EXCLUDED_TIMING))


@pytest.fixture(scope='module')
def findings():
    return timing_findings(REPO)


def _flagged(source: str) -> list[tuple[str, bool]]:
    return file_findings('tests/test_x.py', source)


def test_every_timed_assert_is_marked_or_excluded(findings):
    assert timing_audit(REPO, findings=findings) == []


def test_the_smoke_test_is_found_and_marked(findings):
    assert (STARFIGHTER, True) in findings


def test_the_tiers_named_in_the_design_are_found(findings):
    marked = {node for node, carried in findings if carried}
    for node in (
        'tests/test_gl_render_benchmark.py::TestTheScaleSuite::'
        'test_one_thousand_brackets_report_cpu_times',
        'tests/test_clash_subprocess.py::TestPrepareHasItsOwnBudget::'
        'test_a_hung_prepare_is_unavailable',
        'tests/test_gpu_new.py::TestVectorizedCurveEvaluate::'
        'test_vectorized_faster_than_loop_large_n',
        'tests/test_clash_responsiveness.py::TestTheEventLoopKeepsTicking::'
        'test_a_busy_worker_leaves_the_parent_under_100_ms',
    ):
        assert node in marked, node


def test_every_exclusion_has_a_reason():
    assert EXCLUDED_TIMING
    for node, reason in EXCLUDED_TIMING.items():
        assert node.startswith('tests/test_') and '::' in node
        assert reason.strip(), node


# The scanner, on small sources.

def test_a_direct_bound_is_flagged():
    src = ('import time\n'
           'def test_a():\n'
           '    t = time.perf_counter()\n'
           '    work()\n'
           '    assert time.perf_counter() - t < 1.0\n')
    assert _flagged(src) == [('tests/test_x.py::test_a', False)]


def test_a_name_chain_and_an_if_raise_are_flagged():
    src = ('from time import monotonic as now\n'
           'def test_a():\n'
           '    start = now()\n'
           '    elapsed = now() - start\n'
           '    took = elapsed * 1000\n'
           '    if took > 5:\n'
           '        raise AssertionError(took)\n')
    assert _flagged(src) == [('tests/test_x.py::test_a', False)]


def test_a_helper_that_returns_or_asserts_a_time_propagates():
    src = ('import time\n'
           'def _took(fn):\n'
           '    t = time.process_time()\n'
           '    fn()\n'
           '    return time.process_time() - t\n'
           'class TestA:\n'
           '    def _gap(self):\n'
           '        t = time.perf_counter()\n'
           '        assert time.perf_counter() - t < 0.1\n'
           '    def test_returns(self):\n'
           '        assert _took(print) < 2\n'
           '    def test_asserts(self):\n'
           '        self._gap()\n')
    assert _flagged(src) == [
        ('tests/test_x.py::TestA::test_returns', False),
        ('tests/test_x.py::TestA::test_asserts', False),
    ]


def test_a_deadline_poll_and_a_backdated_attribute_are_not_flagged():
    src = ('import time\n'
           'def test_poll(pool):\n'
           '    deadline = time.monotonic() + 5\n'
           '    while time.monotonic() < deadline:\n'
           '        pass\n'
           '    pool._started = time.perf_counter() - 200\n'
           '    assert pool.done\n')
    assert _flagged(src) == []


def test_module_class_and_function_marks_all_count():
    body = ('    t = time.perf_counter()\n'
            '    assert time.perf_counter() - t < 1\n')
    module = 'import time\nimport pytest\npytestmark = [pytest.mark.timing]\n'
    assert _flagged(module + 'def test_a():\n' + body) == [
        ('tests/test_x.py::test_a', True)]
    klass = ('import time\nimport pytest\n@pytest.mark.timing\n'
             'class TestA:\n    def test_a(self):\n'
             + ''.join('    ' + line + '\n' for line in body.splitlines()))
    assert _flagged(klass) == [('tests/test_x.py::TestA::test_a', True)]
    fn = ('import time\nimport pytest\n@pytest.mark.timing\n'
          'def test_a():\n' + body)
    assert _flagged(fn) == [('tests/test_x.py::test_a', True)]


# Mutants: each broken input must fail the audit.

def test_dropping_the_mark_from_the_smoke_test_fails(findings):
    mutated = [(node, False if node == STARFIGHTER else carried)
               for node, carried in findings]
    problems = timing_audit(REPO, findings=mutated)
    assert any(STARFIGHTER in p and 'mark it' in p for p in problems)


def test_dropping_the_mark_from_the_source_fails():
    path = REPO / 'tests' / 'test_starfighter.py'
    source = path.read_text(encoding='utf-8')
    marked = ('    @pytest.mark.timing\n'
              '    def test_the_assembly_builds_quickly(')
    assert source.count(marked) == 1
    mutated = source.replace(
        marked, '    def test_the_assembly_builds_quickly(')
    rows = file_findings('tests/test_starfighter.py', mutated)
    problems = timing_audit(REPO, findings=rows, excluded={})
    assert any(STARFIGHTER in p for p in problems)


def test_an_empty_exclusion_reason_fails(findings):
    excluded = dict(EXCLUDED_TIMING)
    excluded[SHADE] = '  '
    problems = timing_audit(REPO, findings=findings, excluded=excluded)
    assert any('empty reason' in p for p in problems)


def test_a_stale_exclusion_fails(findings):
    excluded = dict(EXCLUDED_TIMING)
    excluded['tests/test_gone.py::test_gone'] = 'was a bound once'
    problems = timing_audit(REPO, findings=findings, excluded=excluded)
    assert any('test_gone' in p and 'does not flag' in p for p in problems)


def test_marked_and_excluded_fails(findings):
    excluded = dict(EXCLUDED_TIMING)
    excluded[STARFIGHTER] = 'both at once'
    problems = timing_audit(REPO, findings=findings, excluded=excluded)
    assert any('both marked timing and excluded' in p for p in problems)


def test_dropping_an_exclusion_fails(findings):
    excluded = dict(EXCLUDED_TIMING)
    excluded.pop(SHADE)
    problems = timing_audit(REPO, findings=findings, excluded=excluded)
    assert any(SHADE in p for p in problems)
