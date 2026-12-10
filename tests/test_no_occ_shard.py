"""
tests/test_no_occ_shard.py
==========================
The no-OCC shard (Lead 2, 2026-09-29 06:26 CT): ``ci/no_occ_shard.py``
and its must-run list ``ci/no_occ_tests.txt``.

Some tests skip themselves wherever pythonocc-core is installed: they pin
what kenforma does WITHOUT OpenCascade. Every occ runner has OCC, so they
ran nowhere, and the release allowlist carried them as by-design skips.
Now pr-tier.yml and release.yml run them in a Python-only venv, and each
must pass. These pins keep the list equal to what the tree has (a new
no-OCC test must be listed, a listed one must still be such a test), keep
them off the allowlist, and pin the runner's verdict, with mutants.

Owned by the QA seat. Stdlib plus pytest; the end-to-end case runs pytest
in a subprocess on a two-test tree.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SHARD = REPO_ROOT / 'ci' / 'no_occ_shard.py'
LIST = REPO_ROOT / 'ci' / 'no_occ_tests.txt'
ALLOWLIST = REPO_ROOT / 'ci' / 'release_skip_allowlist.txt'


def _module(source: str | None = None, name: str = 'no_occ_shard_under_test'):
    spec = importlib.util.spec_from_file_location(name, SHARD)
    mod = importlib.util.module_from_spec(spec)
    if source is None:
        spec.loader.exec_module(mod)
    else:
        exec(compile(source, str(SHARD), 'exec'), mod.__dict__)  # noqa: S102 - mutant of our own file
    return mod


ns = _module()

#: Mechanical count from ``ci/no_occ_shard.py find`` (must match the list).
EXPECTED = 23


# ── the shipped list against the tree ─────────────────────────────────

def test_the_list_is_exactly_the_no_occ_tests_in_the_tree():
    listed = ns.read_list(LIST)
    assert len(listed) == EXPECTED, listed
    assert len(set(listed)) == len(listed) and listed == sorted(listed)
    assert sorted(ns.find(REPO_ROOT / 'tests', REPO_ROOT)) == listed


def test_no_listed_test_is_allowlisted():
    """Must run: the release judge would call an allowlisted pass stale."""
    allowed = {ln.split(' | ', 1)[0].strip() for ln in ALLOWLIST.read_text(encoding='utf-8').splitlines()
               if ln.strip() and not ln.startswith('#')}
    assert not allowed & set(ns.read_list(LIST))


def test_every_listed_file_exists():
    for nid in ns.read_list(LIST):
        assert (REPO_ROOT / nid.split('::', 1)[0]).is_file(), nid


# ── the static finder ─────────────────────────────────────────────────

SAMPLE = '''
import pytest
HAS_OCC = True

def occ_available():
    return True

@pytest.mark.skipif(HAS_OCC, reason='no-OCC path')
class TestClassSkip:
    def test_a(self):
        pass

@pytest.mark.skipif(not HAS_OCC, reason='needs OCC')
class TestNeedsOcc:
    def test_b(self):
        pass

@pytest.mark.skipif(HAS_OCC, reason='x')
def test_decorated():
    pass

def test_body_skip():
    if occ_available():
        pytest.skip('no-OCC return')

def test_negated_body_skip():
    if not occ_available():
        pytest.skip('needs OCC')

def test_is_none():
    spec = None
    if spec is None:
        pytest.skip('occ missing')

def test_compound():
    if occ_available() and HAS_OCC:
        pytest.skip('compound')

def test_try_else_skip():
    try:
        import OCC.Core.BRepTools  # noqa: F401
    except ImportError:
        pass
    else:
        pytest.skip('OCC is present')

def test_try_except_skip():
    try:
        import OCC.Core  # noqa: F401
    except ImportError:
        pytest.skip('needs OCC')

def test_occ_branch_without_skip():
    value = 0
    if HAS_OCC:
        value = 1
    assert value in (0, 1)

def test_try_other_import_else_skip():
    try:
        import json  # noqa: F401
    except ImportError:
        pass
    else:
        pytest.skip('not about OCC')

def test_plain():
    assert True
'''

WANT = sorted([
    'tests/test_sample.py::TestClassSkip::test_a',
    'tests/test_sample.py::test_decorated',
    'tests/test_sample.py::test_body_skip',
    'tests/test_sample.py::test_try_else_skip',
])


@pytest.fixture()
def sample(tmp_path):
    (tmp_path / 'tests').mkdir()
    (tmp_path / 'tests' / 'test_sample.py').write_text(SAMPLE, encoding='utf-8')
    return tmp_path


def assert_finder(m, root: Path) -> None:
    assert sorted(m.find(root / 'tests', root)) == WANT


def test_the_finder_rules(sample):
    assert_finder(ns, sample)


# ── the verdict ───────────────────────────────────────────────────────

A, B = 'tests/test_x.py::test_a', 'tests/test_x.py::TestK::test_b'


def assert_verdict(m) -> None:
    assert m.verdict([A, B], {A: 'passed', B: 'passed'}) == []
    for bad in ('skipped', 'failed', 'error'):
        got = m.verdict([A, B], {A: 'passed', B: bad})
        assert got and bad in got[0] and B in got[0], (bad, got)
    assert any('missing' in p for p in m.verdict([A, B], {A: 'passed'}))
    assert any('unlisted' in p for p in m.verdict([A], {A: 'passed', B: 'passed'}))
    assert m.verdict([], {}) != []


def test_the_verdict():
    assert_verdict(ns)


JUNIT = '''<?xml version="1.0"?><testsuites><testsuite name="pytest">
<testcase classname="tests.test_x" name="test_a" file="tests/test_x.py"/>
<testcase classname="tests.test_x.TestK" name="test_b" file="tests/test_x.py"><skipped message="s"/></testcase>
<testcase classname="tests.test_x" name="test_c" file="tests/test_x.py"><failure message="f"/></testcase>
</testsuite></testsuites>'''


def assert_junit(m, tmp_path: Path) -> None:
    path = tmp_path / 'j.xml'
    path.write_text(JUNIT, encoding='utf-8')
    assert m.junit_outcomes(path) == {A: 'passed', B: 'skipped', 'tests/test_x.py::test_c': 'failed'}


def test_junit_nodeids(tmp_path):
    assert_junit(ns, tmp_path)


def test_run_refuses_when_occ_imports(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ns, 'occ_importable', lambda: True)
    assert ns.run(LIST, tmp_path / 'j.xml', sys.executable) == 1
    assert 'importable' in capsys.readouterr().out
    assert not (tmp_path / 'j.xml').exists(), 'no pytest run with OCC present'


E2E = '''
import pytest

def test_ok():
    assert True

def test_skips():
    pytest.skip('OCC present')
'''


@pytest.mark.parametrize('listed, rc', [(['test_e2e.py::test_ok'], 0),
                                        (['test_e2e.py::test_ok', 'test_e2e.py::test_skips'], 1),
                                        (['test_e2e.py::test_gone'], 1)])
def test_run_end_to_end(tmp_path, monkeypatch, listed, rc):
    (tmp_path / 'test_e2e.py').write_text(E2E, encoding='utf-8')
    (tmp_path / 'list.txt').write_text('# c\n' + '\n'.join(listed) + '\n', encoding='utf-8')
    monkeypatch.setattr(ns, 'occ_importable', lambda: False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv('GITHUB_STEP_SUMMARY', raising=False)
    assert ns.run(tmp_path / 'list.txt', tmp_path / 'j.xml', sys.executable) == rc


# ── mutants of ci/no_occ_shard.py ──────────────────────────────────────

MUTANTS = {
    'negation-counts': ("    if not isinstance(node, (ast.Name, ast.Attribute, ast.Call)):\n        return False\n", ''),
    'no-class-skip': ('class_skip or _skipif_occ(n.decorator_list))', 'class_skip)'),
    'no-decorator': ('if class_skip or _skipif_occ(n.decorator_list) or _body_skips_with_occ(n):',
                     'if class_skip or _body_skips_with_occ(n):'),
    'no-try-else': ('if catches and s.orelse and', 'if False and'),
    'any-try-counts': ('isinstance(s, ast.Try) and _imports_occ(s.body)', 'isinstance(s, ast.Try)'),
    'skip-not-first': ('s.body and _is_pytest_skip(s.body[0])', 's.body'),
    'skip-passes': ("elif got != 'passed':", "elif got not in ('passed', 'skipped'):"),
    'missing-passes': ("problems.append(f'missing: {nid} (not in the JUnit)')", 'pass'),
    'unlisted-passes': ("problems.append(f'unlisted: {nid} ran but is not on the list')", 'pass'),
    'empty-passes': ("problems.append('the list is empty: the shard would prove nothing')", 'pass'),
    'junit-ignores-skip': ("for tag in ('failure', 'error', 'skipped'):", "for tag in ('failure', 'error'):"),
}


@pytest.mark.parametrize('name', sorted(MUTANTS))
def test_each_mutant_breaks_a_rule(sample, tmp_path, name):
    old, new = MUTANTS[name]
    src = SHARD.read_text(encoding='utf-8')
    assert src.count(old) == 1, name
    m = _module(src.replace(old, new), name=f'no_occ_mutant_{name}')
    with pytest.raises(AssertionError):
        assert_finder(m, sample)
        assert_verdict(m)
        assert_junit(m, tmp_path)


def test_run_mutant_without_the_occ_refusal(tmp_path, monkeypatch):
    src = SHARD.read_text(encoding='utf-8')
    old = '    if occ_importable():\n'
    assert src.count(old) == 1
    m = _module(src.replace(old, '    if False:\n'), name='no_occ_mutant_refusal')
    monkeypatch.setattr(m, 'occ_importable', lambda: True)
    (tmp_path / 'test_e2e.py').write_text(E2E, encoding='utf-8')
    (tmp_path / 'list.txt').write_text('test_e2e.py::test_ok\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv('GITHUB_STEP_SUMMARY', raising=False)
    assert m.run(tmp_path / 'list.txt', tmp_path / 'j.xml', sys.executable) == 0, 'the mutant would run with OCC'
