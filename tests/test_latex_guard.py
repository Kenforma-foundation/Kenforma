"""
tests/test_latex_guard.py
=========================
Tests for the LaTeX guard in ``tests/_latex.py``.

Deliberately NOT latex-marked: the guard decides whether the latex tier
runs at all, so it has to be exercised in the pure-Python cloud jobs, on
machines with no TeX distribution — which is exactly where it will be
making its decision.

The same reasoning as ``tests/test_qt_guard.py``. A guard that silently
stops matching is worse than no guard: the tier looks covered and is not.
"""

from __future__ import annotations

import subprocess

import pytest

from ._latex import require_latex, LATEXMK, VERSION_TIMEOUT_S


class TestWhenTheToolchainIsAbsent:

    def test_missing_binary_skips(self, monkeypatch):
        monkeypatch.setattr('shutil.which', lambda _: None)
        with pytest.raises(pytest.skip.Exception) as excinfo:
            require_latex()
        assert 'not on PATH' in str(excinfo.value)

    def test_the_reason_names_the_binary(self, monkeypatch):
        monkeypatch.setattr('shutil.which', lambda _: None)
        with pytest.raises(pytest.skip.Exception) as excinfo:
            require_latex('some-other-tex-tool')
        assert 'some-other-tex-tool' in str(excinfo.value)

    def test_skips_at_module_level_by_default(self, monkeypatch):
        monkeypatch.setattr('shutil.which', lambda _: None)
        with pytest.raises(pytest.skip.Exception) as excinfo:
            require_latex()
        assert excinfo.value.allow_module_level is True

    def test_in_body_call_does_not_ask_for_module_level(self, monkeypatch):
        monkeypatch.setattr('shutil.which', lambda _: None)
        with pytest.raises(pytest.skip.Exception) as excinfo:
            require_latex(allow_module_level=False)
        assert excinfo.value.allow_module_level is False


class TestWhenTheToolchainIsBroken:
    """Present is not the same as working."""

    def _present_at(self, monkeypatch, path='/usr/bin/latexmk'):
        monkeypatch.setattr('shutil.which', lambda _: path)
        return path

    def test_nonzero_version_exit_skips(self, monkeypatch):
        path = self._present_at(monkeypatch)

        def fake_run(cmd, **kw):
            assert cmd[0] == path, 'must probe the resolved path, not the name'
            return subprocess.CompletedProcess(cmd, 1, '', 'perl: not found\n')

        monkeypatch.setattr(subprocess, 'run', fake_run)
        with pytest.raises(pytest.skip.Exception) as excinfo:
            require_latex()
        reason = str(excinfo.value)
        assert 'failed --version' in reason
        assert 'perl: not found' in reason, 'the reason must carry the diagnosis'

    def test_timeout_skips(self, monkeypatch):
        self._present_at(monkeypatch)

        def fake_run(cmd, **kw):
            raise subprocess.TimeoutExpired(cmd, VERSION_TIMEOUT_S)

        monkeypatch.setattr(subprocess, 'run', fake_run)
        with pytest.raises(pytest.skip.Exception) as excinfo:
            require_latex()
        assert 'did not answer --version' in str(excinfo.value)

    def test_oserror_skips(self, monkeypatch):
        self._present_at(monkeypatch)

        def fake_run(cmd, **kw):
            raise PermissionError(13, 'Permission denied')

        monkeypatch.setattr(subprocess, 'run', fake_run)
        with pytest.raises(pytest.skip.Exception) as excinfo:
            require_latex()
        assert 'could not be executed' in str(excinfo.value)
        assert 'PermissionError' in str(excinfo.value)


class TestWhenTheToolchainWorks:

    def test_returns_the_resolved_path(self, monkeypatch):
        monkeypatch.setattr('shutil.which', lambda _: '/opt/texlive/bin/latexmk')
        monkeypatch.setattr(
            subprocess, 'run',
            lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, 'Latexmk 4.83\n', ''),
        )
        assert require_latex() == '/opt/texlive/bin/latexmk'

    def test_does_not_skip(self, monkeypatch):
        monkeypatch.setattr('shutil.which', lambda _: '/usr/bin/latexmk')
        monkeypatch.setattr(
            subprocess, 'run',
            lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, 'Latexmk\n', ''),
        )
        require_latex()   # reaching the next line is the assertion
        assert True


class TestTheContract:
    """What the drawings seat will rely on at D5.6."""

    def test_the_default_binary_is_latexmk(self):
        assert LATEXMK == 'latexmk'

    def test_the_marker_is_registered(self, pytestconfig):
        """A marker nobody registered is a warning, not a selector."""
        markers = pytestconfig.getini('markers')
        names = [m.split(':', 1)[0].strip() for m in markers]
        assert 'latex' in names, (
            f'pytest.ini must register the latex marker; got {names}'
        )

    def test_the_cloud_selection_excludes_latex(self, pytestconfig):
        """The comment in pytest.ini documents the cloud -m string.

        It is prose, so nothing enforces it but this. If the documented
        selection stops excluding a hardware tier, the cloud jobs start
        failing on machines that cannot run it.
        """
        import pathlib
        ini = pathlib.Path(pytestconfig.rootpath) / 'pytest.ini'
        text = ini.read_text(encoding='utf-8')
        assert 'not latex' in text, (
            'pytest.ini no longer documents excluding the latex tier from '
            'the cloud selection'
        )
        for tier in ('occ', 'gpu', 'display', 'latex'):
            assert f'not {tier}' in text, f'{tier} missing from the cloud -m string'
