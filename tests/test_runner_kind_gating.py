"""
tests/test_runner_kind_gating.py
================================
What ``KF_RUNNER_KIND`` skips, pinned: on the laptop, nothing.

``ci/runner_kind.sh`` sets ``KF_RUNNER_KIND`` in hardware.yml
(tests/test_runner_kind.py). ``tests/conftest.py`` reads it at
collection. Under ``cloud-gpu`` (the Spot T4: shared vCPUs, xvfb, no
desktop session) it skips, each with a reason starting
``KF_RUNNER_KIND=cloud-gpu:``, tests marked ``timing``, the
``real_display_focus`` xdist group, and the ``gpu`` tier. Under
``laptop`` or unset it skips nothing, so the laptop's coverage does not
drop. Any other value stops the session. The terminal summary prints
``KF_RUNNER_KIND=<kind>: N skipped for runner kind``.

Owned by the QA seat. Pure Python; one subprocess smoke on a test that
skips before it builds anything.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
CONFTEST = REPO_ROOT / 'tests' / 'conftest.py'
SMOKE = ('tests/test_starfighter.py::TestItStaysCheapEnoughToDemo::'
         'test_the_assembly_builds_quickly')
GATING = ('RUNNER_KIND_ENV', 'RUNNER_KINDS', 'RUNNER_KIND_SKIP_PREFIX',
          'T4_CUDA_RUNNER',
          'runner_kind', 'runner_kind_skip_reason', 'apply_runner_kind_skips',
          'runner_kind_skip_count')


class _Item:
    def __init__(self, *marks):
        self._marks = {mark.name: mark for mark in marks}
        self.added = []

    def get_closest_marker(self, name):
        return self._marks.get(name)

    def add_marker(self, marker):
        self.added.append(marker)


def _item(*names):
    marks = []
    for name in names:
        if isinstance(name, tuple):
            marks.append(getattr(pytest.mark, name[0])(*name[1:]).mark)
        else:
            marks.append(getattr(pytest.mark, name).mark)
    return _Item(*marks)


def _gating_source() -> str:
    """The gating definitions from conftest, as one module's source."""
    text = CONFTEST.read_text(encoding='utf-8')
    tree = ast.parse(text)
    parts = []
    for node in tree.body:
        names = []
        if isinstance(node, ast.FunctionDef):
            names = [node.name]
        elif isinstance(node, ast.Assign):
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
        if set(names) & set(GATING):
            parts.append(ast.get_source_segment(text, node))
    assert len(parts) == len(GATING), len(parts)
    return '\n\n'.join(parts) + '\n'


def _namespace(source: str, env: dict) -> dict:
    ns = {'pytest': pytest, 'os': types.SimpleNamespace(environ=env)}
    exec(compile(source, 'conftest-gating', 'exec'), ns)
    return ns


def assert_gating(source: str) -> None:
    """The behaviour the design asks for, on a copy of the definitions."""
    prefix = 'KF_RUNNER_KIND=cloud-gpu: '
    gated = [_item('timing'), _item(('xdist_group', 'real_display_focus')),
             _item('gpu')]
    kept = [_item(), _item('display'), _item('occ'), _item('latex'),
            _item(('xdist_group', 'clash_pool'))]
    ns = _namespace(source, {'KF_RUNNER_KIND': 'cloud-gpu'})
    kind = ns['runner_kind']()
    assert kind == 'cloud-gpu', kind
    assert ns['apply_runner_kind_skips'](gated + kept, kind) == len(gated)
    for item in gated:
        assert len(item.added) == 1, item._marks
        mark = item.added[0].mark
        assert mark.name == 'skip'
        reason = mark.kwargs.get('reason', '')
        assert reason.startswith(prefix) and reason[len(prefix):].strip(), reason
    for item in kept:
        assert item.added == [], item._marks

    t4 = _namespace(source, {
        'KF_RUNNER_KIND': 'cloud-gpu', 'RUNNER_NAME': 'kf-runner-gpu-1'})
    t4_kind = t4['runner_kind']()
    gpu_on_t4, timing_on_t4 = _item('gpu'), _item('timing')
    assert t4['runner_kind_skip_reason'](gpu_on_t4, t4_kind) is None
    assert t4['runner_kind_skip_reason'](timing_on_t4, t4_kind)

    everything = _item('timing', 'gpu', 'display',
                       ('xdist_group', 'real_display_focus'))
    for env in ({'KF_RUNNER_KIND': 'laptop'}, {}, {'KF_RUNNER_KIND': ''}):
        ns = _namespace(source, env)
        kind = ns['runner_kind']()
        assert kind == env.get('KF_RUNNER_KIND') or kind is None, (env, kind)
        assert ns['apply_runner_kind_skips']([everything], kind) == 0, env
        assert everything.added == [], env
    for bad in ('cloud', 'Laptop', 'gpu', ' laptop', 'cloud_gpu', 't4'):
        ns = _namespace(source, {'KF_RUNNER_KIND': bad})
        with pytest.raises(pytest.UsageError):
            ns['runner_kind']()
            raise AssertionError(f'{bad!r} accepted')


def test_cloud_gpu_skips_with_a_reason_and_the_laptop_skips_nothing():
    assert_gating(_gating_source())


def test_the_collection_hook_applies_it(monkeypatch):
    monkeypatch.syspath_prepend(str(REPO_ROOT / 'tests'))
    import conftest

    class _Config:
        pluginmanager = types.SimpleNamespace(hasplugin=lambda name: False)
        option = types.SimpleNamespace(markexpr='')

        def getoption(self, name, default=None):
            return default

    monkeypatch.delenv('KENFORMA_OCC_TEST_TIMEOUT', raising=False)
    for kind, want in (('cloud-gpu', 1), ('laptop', 0), (None, 0)):
        if kind is None:
            monkeypatch.delenv('KF_RUNNER_KIND', raising=False)
        else:
            monkeypatch.setenv('KF_RUNNER_KIND', kind)
        timed, plain = _item('timing'), _item()
        conftest.pytest_collection_modifyitems(_Config(), [timed, plain])
        assert len(timed.added) == want, kind
        assert plain.added == [], kind

    # The hook is one pass over the items. It gives what the helpers
    # gave (occ timeout, scale, quarantine, runner-kind skip) and
    # reads each marker at most once per item.
    class _Counted(_Item):
        def __init__(self, *marks):
            super().__init__(*marks)
            self.reads = []

        def get_closest_marker(self, name):
            self.reads.append(name)
            return super().get_closest_marker(name)

    class _Hook:
        def __init__(self):
            self.deselected = []

        def pytest_deselected(self, items):
            self.deselected.append(list(items))

    class _FullConfig:
        def __init__(self, loaded, markexpr, run_scale):
            self.pluginmanager = types.SimpleNamespace(
                hasplugin=lambda name: loaded and name == 'timeout')
            self.option = types.SimpleNamespace(
                markexpr=markexpr, run_scale=run_scale)
            self.hook = _Hook()

    specs = [(), ('occ',), ('occ', ('timeout', 5)), ('scale',),
             ('scale', 'occ', 'timing'), ('timing',), ('gpu', 'occ'),
             (('xdist_group', 'real_display_focus'),), ('display', 'scale'),
             ('latex',)]

    def outcome(one_pass, loaded, markexpr, run_scale):
        config = _FullConfig(loaded, markexpr, run_scale)
        originals = [_Counted(*_item(*spec)._marks.values()) for spec in specs]
        items = list(originals)
        if one_pass:
            conftest.pytest_collection_modifyitems(config, items)
        else:
            conftest.apply_occ_test_timeouts(
                items, conftest.occ_test_timeout_seconds(),
                config.pluginmanager.hasplugin('timeout'))
            conftest.deselect_scale_items(config, items)
            conftest.deselect_slow_items(config, items)
            conftest.apply_quarantine_xfails(items)
            conftest.apply_runner_kind_skips(items, conftest.runner_kind())
        result = (
            [originals.index(item) for item in items],
            [[originals.index(item) for item in batch]
             for batch in config.hook.deselected],
            [[(m.mark.name, m.mark.args, m.mark.kwargs) for m in item.added]
             for item in originals],
        )
        return result, originals

    selections = (('', False), ('scale', False), ('', True),
                  ('not occ and not gpu and not display and not latex', False))
    for limit in (None, '0', '7'):
        if limit is None:
            monkeypatch.delenv('KENFORMA_OCC_TEST_TIMEOUT', raising=False)
        else:
            monkeypatch.setenv('KENFORMA_OCC_TEST_TIMEOUT', limit)
        for kind in ('cloud-gpu', 'laptop', None):
            if kind is None:
                monkeypatch.delenv('KF_RUNNER_KIND', raising=False)
            else:
                monkeypatch.setenv('KF_RUNNER_KIND', kind)
            for loaded in (True, False):
                for markexpr, run_scale in selections:
                    case = (limit, kind, loaded, markexpr, run_scale)
                    got, counted = outcome(True, loaded, markexpr, run_scale)
                    want, _ = outcome(False, loaded, markexpr, run_scale)
                    assert got == want, case
                    # --run-scale or -m scale keeps them; otherwise the
                    # three scale items go, in collection order.
                    scale_kept = run_scale or markexpr == 'scale'
                    assert got[1] == ([] if scale_kept else [[3, 4, 8]]), case
                    for item in counted:
                        assert len(item.reads) == len(set(item.reads)), (
                            case, item.reads)


def test_the_summary_counts_runner_kind_skips_only(monkeypatch):
    monkeypatch.syspath_prepend(str(REPO_ROOT / 'tests'))
    import conftest
    ours = types.SimpleNamespace(longrepr=(
        'x.py', 3, 'Skipped: KF_RUNNER_KIND=cloud-gpu: timing bound'))
    other = types.SimpleNamespace(longrepr=('x.py', 4, 'Skipped: no OCC'))
    assert conftest.runner_kind_skip_count([ours, other, ours]) == 2
    assert conftest.runner_kind_skip_count([]) == 0


def test_the_marker_is_registered_with_its_rule():
    text = (REPO_ROOT / 'pytest.ini').read_text(encoding='utf-8')
    line = next(line for line in text.splitlines()
                if line.strip().startswith('timing:'))
    assert 'KF_RUNNER_KIND=cloud-gpu' in line
    assert 'runs everywhere else' in line


@pytest.mark.skipif(sys.platform != 'linux', reason='subprocess smoke')
def test_the_smoke_node_skips_on_the_t4_with_its_reason(tmp_path):
    env = dict(os.environ, KF_RUNNER_KIND='cloud-gpu', PYTHONDONTWRITEBYTECODE='1')
    result = subprocess.run(
        [sys.executable, '-m', 'pytest', SMOKE, '-q', '-rs',
         '-p', 'no:cacheprovider', '-p', 'no:xdist'],
        cwd=REPO_ROOT, env=env, capture_output=True, text=True, timeout=240,
        check=False)
    out = result.stdout
    if 'KF_RUNNER_KIND=cloud-gpu: timing bound' not in out and (
            'ModuleNotFoundError' in out or 'ImportError' in out):
        pytest.skip('the smoke module does not import here')
    assert result.returncode == 0, out + result.stderr
    assert '1 skipped' in out, out
    assert ('KF_RUNNER_KIND=cloud-gpu: timing bound not asserted on the '
            'Spot T4; the laptop runs it') in out, out
    assert 'KF_RUNNER_KIND=cloud-gpu: 1 skipped for runner kind' in out, out


@pytest.mark.skipif(sys.platform != 'linux', reason='subprocess smoke')
def test_an_unknown_kind_stops_the_session():
    env = dict(os.environ, KF_RUNNER_KIND='cloud', PYTHONDONTWRITEBYTECODE='1')
    result = subprocess.run(
        [sys.executable, '-m', 'pytest', '--collect-only', '-q',
         '-p', 'no:cacheprovider', '-p', 'no:xdist',
         'tests/test_runner_kind_gating.py'],
        cwd=REPO_ROOT, env=env, capture_output=True, text=True, timeout=120,
        check=False)
    assert result.returncode == 4, result
    assert "KF_RUNNER_KIND='cloud'" in result.stdout + result.stderr


def test_each_mutant_fails_the_pin():
    """Design section 5.4, mutants 1-5, and two neighbours."""
    source = _gating_source()

    def dies(label, old, new):
        assert source.count(old) == 1, (label, old)
        try:
            assert_gating(source.replace(old, new))
        except (AssertionError, KeyError, TypeError, AttributeError,
                pytest.UsageError):
            return
        raise AssertionError(f'gating mutant {label} survived')

    # 1. the laptop gets a reason too.
    dies('laptop_skips', "    if kind != 'cloud-gpu':\n        return None\n",
         '    if kind is None:\n        return None\n')
    # 2. timing no longer checked.
    dies('no_timing', "item.get_closest_marker('timing') is not None",
         'False')
    # 3. real_display_focus no longer checked.
    dies('no_focus', "group.args[0] == 'real_display_focus'", 'False')
    # 4. an unknown kind is treated as unset.
    dies('unknown_is_unset', '    if raw not in RUNNER_KINDS:\n        raise',
         '    if raw not in RUNNER_KINDS:\n        return None\n        raise')
    # 5. a reason emptied.
    dies('empty_reason', "RUNNER_KIND_SKIP_PREFIX = 'KF_RUNNER_KIND=cloud-gpu: '",
         "RUNNER_KIND_SKIP_PREFIX = ''")
    dies('blank_reason', "(RUNNER_KIND_SKIP_PREFIX + 'timing bound not asserted on '\n"
         "                'the Spot T4; the laptop runs it')",
         "(RUNNER_KIND_SKIP_PREFIX + ' ')")
    # Neighbours: gpu no longer gated; a blank value is an error.
    dies('no_gpu', "item.get_closest_marker('gpu') is not None", 'False')
    dies('blank_errors', "    if raw is None or raw == '':\n",
         '    if raw is None:\n')
