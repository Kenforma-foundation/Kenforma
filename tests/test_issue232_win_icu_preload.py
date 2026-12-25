"""Regression tests for Issue #232: Windows System32 icuuc.dll preload in ui.gl & conftest."""

from __future__ import annotations

import builtins
import ctypes
import importlib
import subprocess
import sys

import kenforma.ui
import kenforma.ui.gl as ui_gl


def test_ui_gl_preloads_windows_icu_before_pyqt_probe(monkeypatch):
    """Importing kenforma.ui.gl must call _preload_windows_system_icu() before PyQt6."""
    events: list[str] = []
    real_import = builtins.__import__

    def fake_preload():
        events.append('preload')

    def spy_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == 'PyQt6.QtOpenGLWidgets' or name.startswith('PyQt6'):
            events.append(f'import:{name}')
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(kenforma.ui, '_preload_windows_system_icu', fake_preload)
    monkeypatch.setattr(builtins, '__import__', spy_import)
    importlib.reload(ui_gl)

    assert 'preload' in events
    qt_indices = [i for i, e in enumerate(events) if e.startswith('import:PyQt6')]
    assert qt_indices, f'Expected PyQt6 probe during reload, saw {events}'
    assert events.index('preload') < qt_indices[0]


def test_conftest_load_initial_conftests_preloads_icu_on_win32(monkeypatch):
    """conftest.pytest_load_initial_conftests preloads System32\\icuuc.dll on win32."""
    import tests.conftest as root_conftest

    loaded: list[str] = []

    def fake_win_dll(path: str):
        loaded.append(path)
        return object()

    monkeypatch.setattr(sys, 'platform', 'win32')
    monkeypatch.setattr(ctypes, 'WinDLL', fake_win_dll, raising=False)
    monkeypatch.setenv('SystemRoot', r'D:\WinOS')

    root_conftest.pytest_load_initial_conftests(None, None, [])
    assert loaded == [r'D:\WinOS\System32\icuuc.dll']


def test_conftest_preload_noop_on_linux_and_suppresses_oserror(monkeypatch):
    """Non-Windows is a no-op; missing/unreadable icuuc.dll OSError is suppressed."""
    import tests.conftest as root_conftest

    loaded: list[str] = []

    def fake_win_dll(path: str):
        loaded.append(path)
        raise OSError('missing icuuc.dll')

    monkeypatch.setattr(sys, 'platform', 'linux')
    monkeypatch.setattr(ctypes, 'WinDLL', fake_win_dll, raising=False)
    root_conftest.pytest_load_initial_conftests(None, None, [])
    assert loaded == []

    monkeypatch.setattr(sys, 'platform', 'win32')
    monkeypatch.delenv('SystemRoot', raising=False)
    root_conftest.pytest_load_initial_conftests(None, None, [])
    assert loaded == [r'C:\Windows\System32\icuuc.dll']


def test_zero_occ_import_hygiene_issue232():
    """Importing kenforma.ui.gl must not eagerly pull in OCC."""
    code = (
        "import sys, kenforma.ui.gl; "
        "bad = [m for m in sys.modules if m.startswith('OCC')]; "
        "assert not bad, f'Forbidden eager OCC imports: {bad}'"
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
