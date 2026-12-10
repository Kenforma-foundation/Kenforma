"""
tests/test_crash_recovery.py
============================
Where untitled-document recovery is allowed to live.

No Qt. The designs folder is the assertion: recovery must not be
``~/kenforma-designs`` on any platform.
"""

from __future__ import annotations

from pathlib import Path

from kenforma.ui.crash_recovery import recovery_directory


def _not_in_designs(home: Path, path: Path) -> None:
    designs = home / 'kenforma-designs'
    assert designs not in path.parents
    assert path != designs
    assert 'kenforma-designs' not in path.parts


def test_linux_recovery_uses_the_xdg_cache(tmp_path):
    home = tmp_path / 'home'
    cache = tmp_path / 'xdg-cache'
    path = recovery_directory(
        home=home, platform='linux', environ={'XDG_CACHE_HOME': str(cache)},
    )
    assert path == cache / 'kenforma' / 'recovery'
    _not_in_designs(home, path)


def test_linux_recovery_defaults_to_dot_cache(tmp_path):
    home = tmp_path / 'home'
    path = recovery_directory(home=home, platform='linux', environ={})
    assert path == home / '.cache' / 'kenforma' / 'recovery'
    _not_in_designs(home, path)


def test_macos_recovery_uses_the_library_cache(tmp_path):
    home = tmp_path / 'home'
    path = recovery_directory(home=home, platform='darwin', environ={})
    assert path == home / 'Library' / 'Caches' / 'Kenforma' / 'recovery'
    _not_in_designs(home, path)


def test_windows_recovery_uses_local_app_data(tmp_path):
    home = tmp_path / 'home'
    local = tmp_path / 'Local'
    path = recovery_directory(
        home=home, platform='win32', environ={'LOCALAPPDATA': str(local)},
    )
    assert path == local / 'Kenforma' / 'Kenforma' / 'recovery'
    _not_in_designs(home, path)


def test_windows_recovery_falls_back_under_the_home_directory(tmp_path):
    home = tmp_path / 'home'
    path = recovery_directory(home=home, platform='win32', environ={})
    assert path == (
        home / 'AppData' / 'Local' / 'Kenforma' / 'Kenforma' / 'recovery'
    )
    _not_in_designs(home, path)
