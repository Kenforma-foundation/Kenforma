"""The real-OCC tier fails a hung test instead of blocking the run.

The limit applies to the ``occ`` marker only. A pure-Python test is
not timed, and a run without pytest-timeout does not grow a marker
it cannot honour.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import warnings
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


def _assert_literal_timeout_method(method):
    """Expect the method this platform can run, written as a literal.

    Comparing against ``occ_timeout_method()`` would stay green if that
    helper returned ``thread`` on a machine that has ``SIGALRM``.
    """
    if hasattr(signal, 'SIGALRM'):
        assert method == 'signal'
    else:
        assert method == 'thread'


def _load_conftest():
    src = (
        'import sys\n'
        f'sys.path.insert(0, {str(REPO_ROOT)!r})\n'
        f'sys.path.insert(0, {str(REPO_ROOT / "tests")!r})\n'
        'import conftest\n'
        'print(conftest.OCC_TEST_TIMEOUT_ENV)\n'
        'print(conftest.occ_test_timeout_seconds())\n'
    )
    env = dict(os.environ)
    proc = subprocess.run(
        [sys.executable, '-c', src],
        capture_output=True, text=True, timeout=60, env=env,
    )
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.strip().splitlines()
    return lines[-2], lines[-1]


class _Marker:
    def __init__(self, name):
        self.name = name


class _Item:
    def __init__(self, markers):
        self._markers = {name: _Marker(name) for name in markers}
        self.added = []

    def get_closest_marker(self, name):
        return self._markers.get(name)

    def add_marker(self, marker):
        self.added.append(marker)


class TestTheLimitIsTheOccMarkerOnly:

    def test_the_default_is_300_seconds(self, monkeypatch):
        monkeypatch.delenv('KENFORMA_OCC_TEST_TIMEOUT', raising=False)
        sys.path.insert(0, str(REPO_ROOT / 'tests'))
        import conftest
        assert conftest.occ_test_timeout_seconds() == 300.0

    def test_an_env_override_is_honoured(self, monkeypatch):
        sys.path.insert(0, str(REPO_ROOT / 'tests'))
        import conftest
        monkeypatch.setenv('KENFORMA_OCC_TEST_TIMEOUT', '12.5')
        assert conftest.occ_test_timeout_seconds() == 12.5

    def test_non_positive_disables_the_limit(self, monkeypatch):
        sys.path.insert(0, str(REPO_ROOT / 'tests'))
        import conftest
        monkeypatch.setenv('KENFORMA_OCC_TEST_TIMEOUT', '0')
        assert conftest.occ_test_timeout_seconds() is None

    def test_garbage_keeps_the_default(self, monkeypatch):
        sys.path.insert(0, str(REPO_ROOT / 'tests'))
        import conftest
        monkeypatch.setenv('KENFORMA_OCC_TEST_TIMEOUT', 'soon')
        with pytest.warns(UserWarning, match='not a number'):
            assert conftest.occ_test_timeout_seconds() == 300.0

    def test_inf_uses_the_default_and_warns(self, monkeypatch):
        sys.path.insert(0, str(REPO_ROOT / 'tests'))
        import conftest
        monkeypatch.setenv('KENFORMA_OCC_TEST_TIMEOUT', 'inf')
        with pytest.warns(UserWarning, match='not finite'):
            assert conftest.occ_test_timeout_seconds() == 300.0

    def test_negative_inf_uses_300_and_warns(self, monkeypatch):
        """``-inf`` is not finite, so it does not take the disable path."""
        sys.path.insert(0, str(REPO_ROOT / 'tests'))
        import conftest
        monkeypatch.setenv('KENFORMA_OCC_TEST_TIMEOUT', '-inf')
        with pytest.warns(UserWarning, match='not finite'):
            assert conftest.occ_test_timeout_seconds() == 300.0

    def test_a_blank_value_uses_300_without_a_warning(self, monkeypatch):
        """Unset and blank are the same: the default, and no warning.

        Whitespace is blank too. A warning here would fire for an
        empty export of the variable.
        """
        sys.path.insert(0, str(REPO_ROOT / 'tests'))
        import conftest
        for raw in ('', '   '):
            monkeypatch.setenv('KENFORMA_OCC_TEST_TIMEOUT', raw)
            with warnings.catch_warnings():
                warnings.simplefilter('error', UserWarning)
                assert conftest.occ_test_timeout_seconds() == 300.0

    def test_nan_uses_the_default_and_warns(self, monkeypatch):
        sys.path.insert(0, str(REPO_ROOT / 'tests'))
        import conftest
        monkeypatch.setenv('KENFORMA_OCC_TEST_TIMEOUT', 'nan')
        with pytest.warns(UserWarning, match='not finite'):
            assert conftest.occ_test_timeout_seconds() == 300.0

    def test_only_an_occ_test_is_marked(self):
        sys.path.insert(0, str(REPO_ROOT / 'tests'))
        import conftest
        occ = _Item(['occ'])
        plain = _Item([])
        already = _Item(['occ', 'timeout'])
        conftest.apply_occ_test_timeouts(
            [occ, plain, already], 300.0, plugin_loaded=True)
        assert len(occ.added) == 1
        _assert_literal_timeout_method(occ.added[0].kwargs.get('method'))
        assert plain.added == []
        assert already.added == []

    def test_without_sigalrm_the_method_is_thread(self, monkeypatch):
        """A platform with no SIGALRM must not be asked for the signal method."""
        sys.path.insert(0, str(REPO_ROOT / 'tests'))
        import conftest
        monkeypatch.delattr(signal, 'SIGALRM', raising=False)
        assert conftest.occ_timeout_method() == 'thread'
        occ = _Item(['occ'])
        conftest.apply_occ_test_timeouts(
            [occ], 300.0, plugin_loaded=True)
        assert occ.added[0].kwargs.get('method') == 'thread'

    def test_without_the_plugin_nothing_is_marked(self):
        sys.path.insert(0, str(REPO_ROOT / 'tests'))
        import conftest
        occ = _Item(['occ'])
        conftest.apply_occ_test_timeouts(
            [occ], 300.0, plugin_loaded=False)
        assert occ.added == []

    def test_a_fresh_import_reads_the_env(self, monkeypatch):
        monkeypatch.setenv('KENFORMA_OCC_TEST_TIMEOUT', '40')
        name, value = _load_conftest()
        assert name == 'KENFORMA_OCC_TEST_TIMEOUT'
        assert value == '40.0'


class _PluginManager:
    def __init__(self, loaded):
        self.loaded = loaded
        self.names = []

    def hasplugin(self, name):
        self.names.append(name)
        return bool(self.loaded) and name == 'timeout'


class _Config:
    def __init__(self, loaded=True):
        self.pluginmanager = _PluginManager(loaded)


def test_the_collection_hook_marks_an_occ_item(monkeypatch):
    """``pytest_collection_modifyitems`` is what applies the limit.

    Calling the hook (with the env forced to the default) fails if the
    hook is removed or if it stops asking for the timeout plugin.
    """
    monkeypatch.delenv('KENFORMA_OCC_TEST_TIMEOUT', raising=False)
    sys.path.insert(0, str(REPO_ROOT / 'tests'))
    import conftest
    config = _Config(loaded=True)
    occ = _Item(['occ'])
    plain = _Item([])
    conftest.pytest_collection_modifyitems(config, [occ, plain])
    assert config.pluginmanager.names == ['timeout']
    assert len(occ.added) == 1
    assert occ.added[0].args == (300.0,)
    _assert_literal_timeout_method(occ.added[0].kwargs.get('method'))
    assert plain.added == []


@pytest.mark.occ
def test_a_collected_occ_test_carries_the_timeout(request):
    """The hook, not a hand-written marker, is what times this test.

    The expected seconds are whatever ``occ_test_timeout_seconds``
    computed for this process. The limit being off, or pytest-timeout
    being absent, means the hook adds no marker; that is a skip, not
    a failure.
    """
    sys.path.insert(0, str(REPO_ROOT / 'tests'))
    import conftest
    seconds = conftest.occ_test_timeout_seconds()
    if seconds is None:
        pytest.skip(
            f'{conftest.OCC_TEST_TIMEOUT_ENV} disables the occ timeout')
    if not request.config.pluginmanager.hasplugin('timeout'):
        pytest.skip('pytest-timeout is not installed')
    mark = request.node.get_closest_marker('timeout')
    assert mark is not None
    assert mark.args == (seconds,)
    _assert_literal_timeout_method(mark.kwargs.get('method'))


class TestThePolicyIsWrittenDown:

    def test_pytest_ini_states_the_timeout_and_the_retired_runner(self):
        text = (REPO_ROOT / 'pytest.ini').read_text(encoding='utf-8')
        assert 'KENFORMA_OCC_TEST_TIMEOUT' in text
        assert '300' in text
        assert 'not finite' in text
        assert 'pytest-timeout' in text
        assert 'must be installed for the laptop tier' in text
        assert 'returns to Python' in text
        assert 'thread method' in text
        assert 'hardware.yml and the self-hosted runner are retired' in text
        assert 'not occ and not gpu and not display and not latex' in text
        assert 'Timeout >300s' in text
        assert 'is not raised' in text
