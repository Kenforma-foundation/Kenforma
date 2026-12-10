"""
tests/test_qt_guard.py
======================
Tests for the Qt guard in ``tests/_qt.py``.

This file is deliberately *not* display-marked: the guard is the thing
that decides whether the display tier runs at all, so it has to be
exercised in the pure-Python cloud jobs, on machines with no Qt.

The case that matters is the one that broke: PyQt6 installed from pip on
a machine with no ``libEGL.so.1``. ``import PyQt6`` succeeds, ``import
PyQt6.QtWidgets`` raises a bare ``ImportError`` (not
``ModuleNotFoundError``), and since pytest 8.2 ``importorskip`` re-raises
that instead of skipping — so two display modules errored at collection
and took the whole run down with them. It is reproduced here with a fake
import, so the regression is caught without needing a broken Qt install.
"""

from __future__ import annotations

import importlib

import pytest

from ._qt import (
    QT_EDITOR_MODULES,
    QT_WIDGET_MODULES,
    require_editor_qt,
    require_qt,
)


#: The exact text CPython produces when a C extension's shared library is
#: missing. Not a ModuleNotFoundError — the module is there, its
#: dependency is not.
LIBEGL_MESSAGE = 'libEGL.so.1: cannot open shared object file: No such file or directory'

#: A name no real module answers to, so the fake importer below can be
#: told apart from a genuine import.
FAKE = 'kenforma_qt_guard_probe'


def _failing_import(monkeypatch, exc):
    """Make importing FAKE raise `exc`; everything else imports normally."""
    real = importlib.import_module

    def fake_import(name, *args, **kwargs):
        if name == FAKE or name.startswith(FAKE + '.'):
            raise exc
        return real(name, *args, **kwargs)

    monkeypatch.setattr(importlib, 'import_module', fake_import)


# ── The import works ──────────────────────────────────────────────────────────

class TestWorkingImport:
    """Nothing changes when the module is importable."""

    def test_returns_the_module(self):
        assert require_qt('json') is importlib.import_module('json')

    def test_returns_a_tuple_for_several(self):
        got = require_qt('json', 'math')
        assert got == (importlib.import_module('json'),
                       importlib.import_module('math'))

    def test_does_not_skip(self):
        # If this raised Skipped the test would report as skipped, not
        # passed — so reaching the assert is itself the assertion.
        require_qt('json')
        assert True


# ── The import is broken ──────────────────────────────────────────────────────

class TestBrokenImport:
    """A missing system library must skip, not error."""

    def test_bare_import_error_skips(self, monkeypatch):
        _failing_import(monkeypatch, ImportError(LIBEGL_MESSAGE))
        with pytest.raises(pytest.skip.Exception) as excinfo:
            require_qt(FAKE)
        assert 'Skipped' in type(excinfo.value).__name__

    def test_skip_reason_keeps_the_original_message(self, monkeypatch):
        _failing_import(monkeypatch, ImportError(LIBEGL_MESSAGE))
        with pytest.raises(pytest.skip.Exception) as excinfo:
            require_qt(FAKE)
        reason = str(excinfo.value)
        assert LIBEGL_MESSAGE in reason, (
            f'the skip reason must say why: {reason!r}'
        )
        assert 'ImportError' in reason
        assert FAKE in reason

    def test_skips_at_module_level_by_default(self, monkeypatch):
        # allow_module_level is what lets a module-level call skip the
        # whole file instead of raising "Using pytest.skip outside of a
        # test is not allowed".
        _failing_import(monkeypatch, ImportError(LIBEGL_MESSAGE))
        with pytest.raises(pytest.skip.Exception) as excinfo:
            require_qt(FAKE)
        assert excinfo.value.allow_module_level is True

    def test_in_body_call_does_not_ask_for_module_level(self, monkeypatch):
        _failing_import(monkeypatch, ImportError(LIBEGL_MESSAGE))
        with pytest.raises(pytest.skip.Exception) as excinfo:
            require_qt(FAKE, allow_module_level=False)
        assert excinfo.value.allow_module_level is False

    def test_module_not_found_also_skips(self, monkeypatch):
        # The plain "Qt isn't installed" case still has to skip, which is
        # all importorskip ever did.
        _failing_import(monkeypatch, ModuleNotFoundError(f"No module named '{FAKE}'"))
        with pytest.raises(pytest.skip.Exception) as excinfo:
            require_qt(FAKE)
        assert FAKE in str(excinfo.value)

    def test_first_failure_wins(self, monkeypatch):
        # A later name must not mask an earlier failure.
        _failing_import(monkeypatch, ImportError(LIBEGL_MESSAGE))
        with pytest.raises(pytest.skip.Exception) as excinfo:
            require_qt(FAKE, 'json')
        assert FAKE in str(excinfo.value)

    def test_non_import_errors_propagate(self, monkeypatch):
        """A Qt module that raises something else is a real failure.

        Swallowing every exception would turn a genuine breakage into a
        silent skip, which is the failure mode pytest 8.2 was guarding
        against. Only ImportError means "this tier is unavailable".
        """
        _failing_import(monkeypatch, RuntimeError('Qt exploded'))
        with pytest.raises(RuntimeError):
            require_qt(FAKE)


# ── The default argument ──────────────────────────────────────────────────────

class TestDefaults:

    def test_default_is_the_widget_stack(self):
        assert QT_WIDGET_MODULES == (
            'PyQt6.QtCore', 'PyQt6.QtGui', 'PyQt6.QtWidgets',
        )

    def test_no_args_imports_the_widget_stack(self, monkeypatch):
        """require_qt() with no names must try QT_WIDGET_MODULES."""
        tried = []
        real = importlib.import_module

        def fake_import(name, *args, **kwargs):
            tried.append(name)
            if name.startswith('PyQt6'):
                raise ImportError(LIBEGL_MESSAGE)
            return real(name, *args, **kwargs)

        monkeypatch.setattr(importlib, 'import_module', fake_import)
        with pytest.raises(pytest.skip.Exception):
            require_qt()
        assert tried[0] == QT_WIDGET_MODULES[0]


# ── The editor stack ──────────────────────────────────────────────────────────

class TestTheEditorGuard:
    """``PyQt6.Qsci`` ships in its own distribution (PyQt6-QScintilla),
    so a machine can have a working widget stack and no editor bindings.

    That is not hypothetical: it is what the GPU seat hit. The widget
    guard passed, and ``tests/test_ui_app.py::TestTheLaunchPath`` then
    failed inside the *child process* it spawns rather than skipping.
    """

    def test_the_editor_stack_is_the_widget_stack_plus_qsci(self):
        assert QT_EDITOR_MODULES == QT_WIDGET_MODULES + ('PyQt6.Qsci',)

    def test_qsci_is_not_in_the_widget_default(self):
        """Deliberately: most display-tier tests never reach the editor,
        and making them skip without QScintilla would hide them for no
        reason."""
        assert 'PyQt6.Qsci' not in QT_WIDGET_MODULES

    @staticmethod
    def _only_qsci_missing(monkeypatch):
        """A widget stack that works and no QScintilla, whatever this
        machine actually has.

        The first version of these two tests let the real widget
        modules through and faked only Qsci, which works here and says
        nothing on the cloud runners: with no PyQt6 at all the guard
        fails at QtCore and never reaches Qsci. It passed for the wrong
        reason locally and failed honestly in CI.
        """
        def fake_import(name, *args, **kwargs):
            if name == 'PyQt6.Qsci':
                raise ModuleNotFoundError("No module named 'PyQt6.Qsci'")
            if name.startswith('PyQt6'):
                return object()          # a widget stack that imports
            raise AssertionError(f'unexpected import: {name}')

        monkeypatch.setattr(importlib, 'import_module', fake_import)

    def test_a_missing_qsci_skips_rather_than_fails(self, monkeypatch):
        self._only_qsci_missing(monkeypatch)
        with pytest.raises(pytest.skip.Exception):
            require_editor_qt()

    def test_the_reason_names_qsci(self, monkeypatch):
        """A log has to say which piece was missing: 'Qt is unavailable'
        sends the reader to the wrong package."""
        self._only_qsci_missing(monkeypatch)
        with pytest.raises(pytest.skip.Exception) as caught:
            require_editor_qt(allow_module_level=False)
        assert 'PyQt6.Qsci' in str(caught.value)

    def test_a_complete_stack_does_not_skip(self, monkeypatch):
        """The other direction: with everything importable the guard
        returns the modules rather than skipping."""
        def fake_import(name, *args, **kwargs):
            assert name.startswith('PyQt6'), name
            return object()

        monkeypatch.setattr(importlib, 'import_module', fake_import)
        assert len(require_editor_qt()) == len(QT_EDITOR_MODULES)

    def test_a_broken_widget_stack_still_skips_first(self, monkeypatch):
        """The widget modules come first, so their failure is the one
        reported -- Qsci is never reached."""
        real = importlib.import_module

        def fake_import(name, *args, **kwargs):
            if name.startswith('PyQt6.Qt'):
                raise ImportError(LIBEGL_MESSAGE)
            if name == 'PyQt6.Qsci':
                raise AssertionError('should not be reached')
            return real(name, *args, **kwargs)

        monkeypatch.setattr(importlib, 'import_module', fake_import)
        with pytest.raises(pytest.skip.Exception) as caught:
            require_editor_qt(allow_module_level=False)
        assert 'libEGL' in str(caught.value)

    def test_it_tries_the_editor_modules_in_order(self, monkeypatch):
        """Whatever this machine has, the guard asks for the editor
        modules left to right and stops at the first one missing."""
        tried = []
        real = importlib.import_module

        def fake_import(name, *args, **kwargs):
            tried.append(name)
            return real(name, *args, **kwargs)

        monkeypatch.setattr(importlib, 'import_module', fake_import)
        try:
            require_editor_qt(allow_module_level=False)
        except pytest.skip.Exception:
            pass
        assert tried == list(QT_EDITOR_MODULES[:len(tried)])
        assert tried, 'the guard imported nothing at all'
