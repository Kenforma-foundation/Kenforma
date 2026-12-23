"""Regression tests for Issue #224: Windows UI launch icuuc.dll preload & narrowed ImportError."""

from __future__ import annotations

import builtins
import ctypes
import sys

import pytest

import kenforma.ui as ui_mod


def test_preload_windows_system_icu_noop_on_non_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(sys, 'platform', 'linux')
    monkeypatch.setattr(ctypes, 'WinDLL', lambda p: calls.append(p), raising=False)

    ui_mod._preload_windows_system_icu()
    assert calls == []


def test_preload_windows_system_icu_loads_system32_and_respects_systemroot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(sys, 'platform', 'win32')
    monkeypatch.setattr(ctypes, 'WinDLL', lambda p: calls.append(p), raising=False)

    monkeypatch.delenv('SystemRoot', raising=False)
    ui_mod._preload_windows_system_icu()
    assert calls == [r'C:\Windows\System32\icuuc.dll']

    calls.clear()
    monkeypatch.setenv('SystemRoot', r'D:\WinSys')
    ui_mod._preload_windows_system_icu()
    assert calls == [r'D:\WinSys\System32\icuuc.dll']


def test_preload_windows_system_icu_ignores_oserror(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(_path: str) -> None:
        raise OSError('missing icuuc.dll')

    monkeypatch.setattr(sys, 'platform', 'win32')
    monkeypatch.setattr(ctypes, 'WinDLL', _boom, raising=False)
    ui_mod._preload_windows_system_icu()


def _install_import_hook(monkeypatch: pytest.MonkeyPatch, target_prefix: str, exc: ImportError) -> None:
    real_import = builtins.__import__

    def _fake_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == target_prefix or name.startswith(target_prefix + '.'):
            raise exc
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, '__import__', _fake_import)


def test_launch_missing_pyqt6_prints_hint_and_exits(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    order: list[str] = []
    monkeypatch.setattr(ui_mod, '_preload_windows_system_icu', lambda: order.append('preload'))
    monkeypatch.delitem(sys.modules, 'kenforma.ui.app', raising=False)
    _install_import_hook(
        monkeypatch,
        'kenforma.ui.app',
        ModuleNotFoundError("No module named 'PyQt6.QtWidgets'", name='PyQt6.QtWidgets'),
    )

    with pytest.raises(SystemExit) as excinfo:
        ui_mod.launch()

    assert excinfo.value.code == 1
    assert order == ['preload']
    out = capsys.readouterr().out
    assert 'Kenforma UI requires PyQt6: pip install PyQt6 PyQt6-QScintilla' in out
    assert 'PyQt6.QtWidgets' in out


def test_launch_dll_load_failed_reraises_without_misleading_hint(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(ui_mod, '_preload_windows_system_icu', lambda: None)
    monkeypatch.delitem(sys.modules, 'kenforma.ui.app', raising=False)
    dll_err = ImportError(
        'DLL load failed while importing QtCore: The specified procedure could not be found.',
        name='PyQt6.QtCore',
    )
    _install_import_hook(monkeypatch, 'kenforma.ui.app', dll_err)

    with pytest.raises(ImportError, match='DLL load failed while importing QtCore'):
        ui_mod.launch()

    out = capsys.readouterr().out
    assert 'Kenforma UI requires PyQt6' not in out


def test_launch_unrelated_import_error_reraises_without_misleading_hint(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(ui_mod, '_preload_windows_system_icu', lambda: None)
    monkeypatch.delitem(sys.modules, 'kenforma.tools.clash_subprocess', raising=False)
    unrelated_err = ImportError(
        "cannot import name 'enable_frozen_workers' from 'kenforma.tools.clash_subprocess'",
        name='kenforma.tools.clash_subprocess',
    )
    _install_import_hook(monkeypatch, 'kenforma.tools.clash_subprocess', unrelated_err)

    with pytest.raises(ImportError, match='enable_frozen_workers'):
        ui_mod.launch()

    out = capsys.readouterr().out
    assert 'Kenforma UI requires PyQt6' not in out
