"""
kenforma.ui
===========
Qt6 user interface for Kenforma.

Structure
---------
app         — KenformaApplication (QApplication subclass, theme, fonts)
mainwindow  — KenformaMainWindow (main window, dock layout)
editor      — KenformaEditor (QScintilla DSL editor with syntax highlighting)
viewport    — KenformaViewport (QOpenGLWidget, SDF raymarcher placeholder)
statusbar   — KenformaStatusBar (DOF, solve time, classification badge)
jarvis_panel — JARVIS dock: offline named tools / look-loop (no live LLM)

Entry point
-----------
    python -m kenforma.ui          # launches the GUI
    kenforma-ui                    # installed console script (setup.py)
"""

import ctypes
import ntpath
import os
import sys


def _preload_windows_system_icu() -> None:
    """Preload Windows System32 ``icuuc.dll`` before PyQt6 imports.

    Prevents conda-forge's ``Library\\bin\\icuuc.dll`` from colliding with
    PyPI ``PyQt6-Qt6 6.12.1`` on native Windows. No-op on non-Windows or
    when ``System32\\icuuc.dll`` is absent.
    """
    if sys.platform != 'win32':
        return
    win_dll = getattr(ctypes, 'WinDLL', None)
    if win_dll is None:
        return
    sys_root = os.environ.get('SystemRoot') or r'C:\Windows'
    icu_path = ntpath.join(sys_root, 'System32', 'icuuc.dll')
    try:
        win_dll(icu_path)
    except OSError:
        pass


def _is_missing_pyqt6_error(exc: ImportError) -> bool:
    """True only when *exc* indicates PyQt6 itself is missing (not a DLL load failure)."""
    msg = str(exc)
    if 'dll load failed' in msg.lower():
        return False
    name = getattr(exc, 'name', None) or ''
    if name == 'PyQt6' or name.startswith('PyQt6.'):
        return True
    return "No module named 'PyQt6" in msg


def configure_linux_wayland_fallback(
    env: dict[str, str] | None = None,
    *,
    platform: str | None = None,
) -> str | None:
    """Prefer Qt ``xcb`` on Linux Wayland+XWayland when ``QT_QPA_PLATFORM`` is unset.

    Prevents ``Cannot find EGLConfig`` segfaults on Ubuntu Wayland + NVIDIA
    while respecting any explicit ``QT_QPA_PLATFORM`` (e.g. ``offscreen`` or
    ``wayland``).
    """
    plat = sys.platform if platform is None else platform
    target = os.environ if env is None else env
    if (
        plat.startswith('linux')
        and target.get('WAYLAND_DISPLAY')
        and target.get('DISPLAY')
        and 'QT_QPA_PLATFORM' not in target
    ):
        target['QT_QPA_PLATFORM'] = 'xcb'
        return 'xcb'
    return None


def launch():
    """Launch the Kenforma GUI."""
    from kenforma.ui.dof_process import maybe_run_worker
    maybe_run_worker()
    _preload_windows_system_icu()
    configure_linux_wayland_fallback()
    try:
        from kenforma.tools.clash_subprocess import enable_frozen_workers
        enable_frozen_workers()
        from kenforma.ui.app import KenformaApplication
        app = KenformaApplication(sys.argv)
        app.exec()
    except ImportError as e:
        if _is_missing_pyqt6_error(e):
            print("Kenforma UI requires PyQt6: pip install PyQt6 PyQt6-QScintilla")
            print(f"  {e}")
            raise SystemExit(1) from e
        raise
