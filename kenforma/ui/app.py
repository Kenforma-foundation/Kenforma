"""
kenforma.ui.app
===============
KenformaApplication — QApplication subclass.

Responsibilities
----------------
- Apply the dark theme (QSS stylesheet)
- Load JetBrains Mono for the editor pane
- Configure high-DPI scaling
- Bootstrap the main window
"""

from __future__ import annotations

# Before PyQt, the GL bootstrap, and the JAX import in
# KenformaApplication.__init__. XLA reads this when the backend starts,
# and the viewport shares the GPU. A value already in the environment wins.
from kenforma._jax_env import disable_xla_preallocate

disable_xla_preallocate()

import sys
from pathlib import Path

# ── Force discrete GPU on Windows (NVIDIA Optimus / AMD Switchable Graphics) ─
# On ASUS laptops with Armoury Crate, the default GPU may be the integrated
# Intel GPU even when an NVIDIA/AMD discrete GPU is present.
#
# Two fixes combined:
# 1. QT_OPENGL=desktop — prevents Qt from falling back to ANGLE (software GL)
# 2. Windows registry — sets "High Performance" GPU preference for python.exe
#    This is the same setting as Windows Settings > Display > Graphics Settings
#    and persists across Armoury Crate power profile changes.

import os
os.environ.setdefault('QT_OPENGL', 'desktop')
os.environ.setdefault('QT_OPENGL_NO_SANITY_CHECK', '1')

try:
    import sys as _sys
    if _sys.platform == 'win32':
        try:
            import winreg
            _python_exe = _sys.executable
            _key_path = r'Software\Microsoft\DirectX\UserGpuPreferences'
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, _key_path,
                0, winreg.KEY_SET_VALUE
            ) as _key:
                winreg.SetValueEx(
                    _key, _python_exe, 0, winreg.REG_SZ, 'GpuPreference=2;'
                )
        except (OSError, PermissionError):
            # Registry write may fail under restricted policy or locked key.
            # Non-fatal — falls back to the OS default GPU.
            pass
        try:
            import ctypes
            ctypes.WinDLL('nvapi64.dll').NvAPI_Initialize()
        except (OSError, AttributeError):
            # OSError: nvapi64.dll missing (no NVIDIA driver).
            # AttributeError: DLL loaded but lacks NvAPI_Initialize symbol.
            # Non-fatal — NVIDIA-specific optimization.
            pass
except (OSError, ImportError):
    # winreg or ctypes unavailable, or other Windows-specific import failure.
    # Block is Windows-only and entirely best-effort.
    pass

# Qt6 availability guard — raises ImportError with instructions if missing
try:
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtGui import QFont, QFontDatabase
    from PyQt6.QtCore import Qt
except ImportError:
    raise ImportError(
        "PyQt6 is required for the Kenforma GUI.\n"
        "Install: pip install PyQt6 PyQt6-QScintilla"
    )


# ── Theme (kenforma.ui.theme; Palette A default) ──────────────────────────────

from kenforma.ui.theme import apply_stored_theme, current_theme, mix_hex


def application_stylesheet(theme=None) -> str:
    """Application QSS for the live (or given) palette."""
    t = theme or current_theme()
    return _QSS_TEMPLATE.format(
        panels=t.panels, text=t.panel_text, secondary=t.panel_text_secondary,
        deep=t.gradient_bottom, line=t.grid_minor, press=t.grid_minor,
        hover=mix_hex(t.panels, t.grid_major, 0.40),
        disabled=mix_hex(t.panel_text_secondary, t.panels, 0.45),
        accent=t.accent,
        # Scrollbar tokens. Distinct from press/hover/line: menus,
        # splitters and docks keep those keys. Recipe matches Measure
        # overflow bars (grid_major on gradient_bottom, ≥3:1).
        sb_track=t.gradient_bottom,
        sb_thumb=t.grid_major,
        sb_hover=mix_hex(t.grid_major, t.panel_text, 0.40),
        sb_pressed=mix_hex(t.grid_major, t.panel_text, 0.22),
        sb_disabled=mix_hex(t.grid_major, t.gradient_bottom, 0.55),
    )


_QSS_TEMPLATE = """
/* Kenforma dark theme */
QWidget {{
    background-color: {panels};
    color: {text};
    font-family: 'JetBrains Mono', 'Fira Code', 'Cascadia Code', monospace;
    font-size: 13px;
}}

QMainWindow {{
    background-color: {panels};
}}

/* Disabled push buttons: muted ink on a flat surface with the hairline
   border colour, so a disabled OK no longer reads like a live one
   (UXC #4108 M1, UXC #4112 H1). Existing tokens only: the
   disabled-menu-item ink (chrome_tokens 'muted'), the panel surface
   ('button_bg') and the hairline line ('button_border'). Set only
   color, background-color and border-color — no border shorthand —
   so the box model and size stay with Fusion. */
QPushButton:disabled {{
    color: {disabled};
    background-color: {panels};
    border-color: {line};
}}

/* Menu bar */
QMenuBar {{
    background-color: {deep};
    color: {text};
    border-bottom: 1px solid {line};
}}
QMenuBar::item:selected {{
    background-color: {hover};
}}
QMenu {{
    background-color: {deep};
    border: 1px solid {press};
}}
QMenu::item:selected {{
    background-color: {hover};
}}
QMenu::item:disabled {{
    color: {disabled};
}}
QMenu::separator {{
    height: 1px;
    background: {line};
    margin: 3px 8px;
}}

/* Status bar */
QStatusBar {{
    background-color: {deep};
    color: {secondary};
    border-top: 1px solid {line};
}}

/* Dock widgets */
QDockWidget {{
    color: {text};
    titlebar-close-icon: url(none);
}}
QDockWidget::title {{
    background-color: {deep};
    padding: 4px 8px;
    border-bottom: 1px solid {line};
}}

/* Splitter */
QSplitter::handle {{
    background-color: {line};
    width: 2px;
    height: 2px;
}}

/* Scroll bars */
QScrollBar:vertical {{
    background-color: {sb_track};
    width: 10px;
    border-radius: 5px;
}}
QScrollBar::handle:vertical {{
    background-color: {sb_thumb};
    border-radius: 5px;
    min-height: 20px;
}}
QScrollBar::handle:vertical:hover {{
    background-color: {sb_hover};
}}
QScrollBar::handle:vertical:pressed {{
    background-color: {sb_pressed};
}}
QScrollBar::handle:vertical:disabled {{
    background-color: {sb_disabled};
}}
QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar:horizontal {{
    background-color: {sb_track};
    height: 10px;
    border-radius: 5px;
}}
QScrollBar::handle:horizontal {{
    background-color: {sb_thumb};
    border-radius: 5px;
    min-width: 20px;
}}
QScrollBar::handle:horizontal:hover {{
    background-color: {sb_hover};
}}
QScrollBar::handle:horizontal:pressed {{
    background-color: {sb_pressed};
}}
QScrollBar::handle:horizontal:disabled {{
    background-color: {sb_disabled};
}}
QScrollBar::add-line:horizontal,
QScrollBar::sub-line:horizontal {{
    width: 0px;
}}

/* Toolbar */
QToolBar {{
    background-color: {deep};
    border-bottom: 1px solid {line};
    spacing: 4px;
    padding: 2px;
}}
QToolButton {{
    background-color: transparent;
    border: none;
    border-radius: 4px;
    padding: 4px 6px;
    color: {text};
    font-size: 11px;
}}
QToolButton:hover {{
    background-color: {hover};
}}
QToolButton:pressed {{
    background-color: {press};
}}
QToolButton:focus {{
    border: 1px solid {accent};
}}

/* Classification badge colors (set via object names) */
QLabel#badge_uncontrolled {{ color: #a6e3a1; }}   /* green */
QLabel#badge_itar         {{ color: #fab387; }}   /* orange */
QLabel#badge_classified   {{ color: #f38ba8; }}   /* red */
"""

_QSS_DARK = application_stylesheet()


# ── Application ───────────────────────────────────────────────────────────────

class KenformaApplication(QApplication):
    """
    Kenforma Qt6 application.

    Handles global setup: theme, fonts, high-DPI, and main window launch.
    """

    def __init__(self, argv: list[str]):
        # Before QApplication. AA_ShareOpenGLContexts, AA_UseDesktopOpenGL,
        # and the default surface format are latched at construction.
        # KenformaGLViewport.setFormat cannot repair a share context that
        # was already created as 2.x compatibility.
        from kenforma.ui import configure_linux_wayland_fallback
        configure_linux_wayland_fallback()
        from kenforma.ui.gl import configure_opengl_for_application
        configure_opengl_for_application()
        super().__init__(argv)

        # ── XLA memory policy: before the JAX import immediately below ────────
        #
        # The app renders on the same GPU it solves on. XLA's default is to
        # preallocate ~75% of device memory when its backend starts, which
        # leaves the SDF viewport competing with the mate solver for the
        # card — on a desktop that already has a compositor and a browser
        # holding VRAM. Turning preallocation off costs a little allocation
        # overhead in the solver and keeps the viewport alive, which is the
        # right trade for an interactive tool.
        #
        # Import of this module already called disable_xla_preallocate().
        # This repeats that policy immediately before the JAX import below
        # and still leaves an explicit setting alone. See
        # kenforma/_jax_env.py and kenforma/gpu/xla_memory.py.
        from kenforma.gpu.xla_memory import configure_xla_for_shared_gpu
        configure_xla_for_shared_gpu()

        # ── JAX x64: enable before any JAX import to avoid float32 truncation ──
        try:
            import jax
            jax.config.update('jax_enable_x64', True)
        except (ImportError, AttributeError):
            # JAX is optional. Missing or older JAX without config.update is
            # non-fatal — solver code paths that need x64 will fail later
            # with a clearer message if relevant.
            pass

        self.setApplicationName('Kenforma')
        self.setApplicationVersion('0.2.0')
        from kenforma.ui.settings import ORGANISATION, app_settings
        self.setOrganizationName(ORGANISATION)   # no spaces → cleaner registry key
        # Open this application's settings store before any panel reads
        # it. See kenforma/ui/settings.py. Apply the persisted palette
        # before the stylesheet so the first paint is the user's choice.
        apply_stored_theme(app_settings())

        # Wayland/X11 dock association: tell the compositor which .desktop
        # file this running window belongs to. Without this, GNOME's dock
        # shows a generic Python icon because it can't link the WMClass
        # 'python3' to any installed .desktop entry. Must match the basename
        # of kenforma.desktop installed below.
        self.setDesktopFileName('kenforma')

        # High-DPI — Qt6 enables this by default, no setAttribute needed.
        # AA_UseHighDpiPixmaps was removed in Qt6 (was Qt5 only).

        # Theme — Palette A unless QSettings already chose B.
        self.setStyleSheet(application_stylesheet())

        # ── App icon ──────────────────────────────────────────────────────────
        from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor, QBrush
        from PyQt6.QtCore import QSize

        # Windows: set AppUserModelID first so shell associates icon correctly
        if sys.platform == 'win32':
            try:
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                    u'Kenforma.Kenforma.1'
                )
            except (OSError, AttributeError):
                # OSError: shell32 unavailable. AttributeError: API symbol
                # missing on older Windows. Non-fatal — taskbar may show
                # a generic Python icon instead.
                pass

        # Linux: install user-level .desktop file + icon under XDG dirs so
        # GNOME/KDE/etc. can link the running window's WMClass=kenforma to
        # an icon. Installed once on first launch; subsequent launches are
        # no-ops. Matches the basename passed to setDesktopFileName above.
        if sys.platform.startswith('linux'):
            try:
                self._install_linux_desktop_integration()
            except (OSError, ImportError) as _e:
                # OSError: XDG dir not writable, or filesystem full.
                # ImportError: helper module missing. Log so users debugging
                # icon issues can see what happened — but don't crash.
                import logging
                logging.getLogger('kenforma.app').info(
                    "Linux desktop integration skipped: %s", _e,
                )

        # Load icon from embedded base64 PNG — no file path dependency
        from PyQt6.QtCore import QByteArray
        import base64
        _icon = None
        try:
            from kenforma.ui._icon_data import ICON_PNG_B64
            _img_bytes = base64.b64decode(ICON_PNG_B64)
            _ba = QByteArray(_img_bytes)
            _px = QPixmap()
            if _px.loadFromData(_ba, 'PNG'):
                _icon = QIcon(_px)
        except (ImportError, ValueError, AttributeError):
            # ImportError: _icon_data module missing (fresh checkout).
            # ValueError: malformed base64. AttributeError: ICON_PNG_B64
            # symbol missing. All fall through to the file-path fallback.
            pass

        # Fallback: also try file path
        if _icon is None or _icon.isNull():
            import kenforma.ui as _ui_pkg
            _ui_dir = Path(_ui_pkg.__file__).parent.resolve()
            for name in ('kenforma.ico', 'kenforma.png'):
                p = _ui_dir / name
                if p.exists():
                    candidate = QIcon(str(p))
                    if not candidate.isNull():
                        _icon = candidate
                        break

        if _icon is None or _icon.isNull():
            _icon = QIcon()   # empty — better than crashing

        self.setWindowIcon(_icon)
        self._app_icon = _icon
        import kenforma.ui as _ui_pkg
        _ui_dir = Path(_ui_pkg.__file__).parent.resolve()

        # Always attempt Win32 icon — LoadImageW loads from file directly,
        # independent of whether the Qt QIcon loaded successfully
        if sys.platform == 'win32':
            self._win32_icon_path = str(_ui_dir / 'kenforma.ico')
        else:
            self._win32_icon_path = None

        # ── Font ─────────────────────────────────────────────────────────────
        # QFont with a point size of -1 means "default size" which triggers
        # a Qt warning. Always set an explicit positive size.
        mono = QFont()
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPointSize(12)   # explicit — never -1
        # Only request JetBrains Mono if it's actually installed
        # QFontDatabase is static in PyQt6 — no instantiation needed
        families = QFontDatabase.families()
        if 'JetBrains Mono' in families:
            mono.setFamily('JetBrains Mono')
        elif 'Cascadia Code' in families:
            mono.setFamily('Cascadia Code')
        elif 'Fira Code' in families:
            mono.setFamily('Fira Code')
        self.setFont(mono)

        # ── Launch main window ────────────────────────────────────────────────
        from kenforma.ui.mainwindow import KenformaMainWindow
        self._window = KenformaMainWindow()
        if self._app_icon is not None:
            self._window.setWindowIcon(self._app_icon)
        self._window.show()
        self._open_startup_document(argv)

        # Windows: set icon on HWND after a short delay so Qt finishes its own
        # window setup (Qt resets WM_SETICON during show() initialization)
        if sys.platform == 'win32' and getattr(self, '_win32_icon_path', None):
            from PyQt6.QtCore import QTimer
            # Retry at 300ms, 1s, 3s — Qt resets WM_SETICON at unpredictable times
            QTimer.singleShot(300,  self._apply_win32_icon)
            QTimer.singleShot(1000, self._apply_win32_icon)
            QTimer.singleShot(3000, self._apply_win32_icon)

    def _apply_win32_icon(self):
        """Apply icon to HWND directly — called 500ms after show() so Qt is done."""
        try:
            import ctypes
            hwnd = int(self._window.winId())
            ico  = self._win32_icon_path
            hbig = ctypes.windll.user32.LoadImageW(None, ico, 1, 256, 256, 0x50)
            hsmall = ctypes.windll.user32.LoadImageW(None, ico, 1, 16, 16, 0x50)
            ctypes.windll.user32.SendMessageW(hwnd, 0x0080, 1, hbig)    # WM_SETICON ICON_BIG
            ctypes.windll.user32.SendMessageW(hwnd, 0x0080, 0, hsmall)  # WM_SETICON ICON_SMALL
        except (OSError, AttributeError, ValueError):
            # OSError: user32 unavailable. AttributeError: API symbol missing.
            # ValueError: winId() returned bad handle. All non-fatal — taskbar
            # gets Qt's default icon instead.
            pass

    def _install_linux_desktop_integration(self):
        """
        Install kenforma.desktop and a 256x256 PNG icon under user-level XDG
        dirs on Linux so GNOME's dock can associate our window with an icon.

        Without this, ``python -m kenforma`` produces a window with WMClass
        'python3' (or similar), which GNOME has no .desktop entry to match.
        Result: generic Python feather in the dock.

        With this, plus ``self.setDesktopFileName('kenforma')`` set above,
        GNOME finds ``kenforma.desktop`` in ~/.local/share/applications/ and
        uses its Icon= line to display our icon in the dock and Activities.

        Idempotent: only writes files that don't already exist or whose
        content has changed. Safe to run on every launch.
        """
        import base64
        from kenforma.ui._icon_data import ICON_PNG_B64

        home = Path.home()
        apps_dir = home / '.local' / 'share' / 'applications'
        icon_dir = home / '.local' / 'share' / 'icons' / 'hicolor' / '256x256' / 'apps'
        apps_dir.mkdir(parents=True, exist_ok=True)
        icon_dir.mkdir(parents=True, exist_ok=True)

        # 1) Icon PNG. The embedded base64 is already a valid PNG, just decode.
        icon_path = icon_dir / 'kenforma.png'
        icon_bytes = base64.b64decode(ICON_PNG_B64)
        if not icon_path.exists() or icon_path.read_bytes() != icon_bytes:
            icon_path.write_bytes(icon_bytes)

        # 2) .desktop entry pointing at the python -m kenforma launch line.
        # NOTE: StartupWMClass must match what the running app reports as its
        # WMClass. With setDesktopFileName('kenforma'), GNOME on Wayland uses
        # the desktop file name itself for matching, so this line is belt-
        # and-braces for X11.
        py = sys.executable or 'python3'
        desktop_path = apps_dir / 'kenforma.desktop'
        desktop_content = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Kenforma\n"
            "GenericName=Parametric CAD\n"
            "Comment=Text-driven parametric CAD\n"
            f"Exec={py} -m kenforma %F\n"
            "Icon=kenforma\n"
            "Terminal=false\n"
            "Categories=Graphics;Engineering;\n"
            "MimeType=text/x-python;\n"
            "StartupNotify=true\n"
            "StartupWMClass=kenforma\n"
        )
        if not desktop_path.exists() or desktop_path.read_text(encoding='utf-8') != desktop_content:
            desktop_path.write_text(desktop_content, encoding='utf-8')
            try:
                desktop_path.chmod(0o755)
            except OSError:
                # Permissions/filesystem error — non-fatal for the .desktop
                # file itself, which is already written. GNOME may warn about
                # the missing executable bit but still display it.
                pass

        # 3) Refresh GNOME's icon cache so the new icon appears without logout.
        # This is best-effort — it's fine if gtk-update-icon-cache isn't found.
        import shutil
        import subprocess
        cache_tool = shutil.which('gtk-update-icon-cache')
        if cache_tool:
            try:
                subprocess.run(
                    [cache_tool, '-q', '-t', '-f',
                     str(home / '.local' / 'share' / 'icons' / 'hicolor')],
                    timeout=5, check=False,
                )
            except (OSError, subprocess.TimeoutExpired, subprocess.SubprocessError):
                # subprocess can fail in many ways on broken Linux setups —
                # any of them just means the icon cache wasn't refreshed,
                # which the user can fix manually with logout/login.
                pass

    def _open_startup_document(self, argv: list[str]) -> None:
        """Cold install: open the hour-path sample on first run only.

        Tests construct ``KenformaMainWindow`` directly, so they do not
        hit this. A path on the command line wins. The first-run flag
        (not an empty recents list — L4) opens the sample. A returning
        user is left on a blank document; Help → Hour path is the
        guided re-entry.
        """
        from kenforma.ui.hour_path import (
            FIRST_RUN_KEY, SAMPLE_VISIBLE, resolve_first_run,
            startup_document,
        )
        from kenforma.ui.settings import app_settings

        settings = app_settings()
        recents = settings.value('recentFiles', []) or []
        if isinstance(recents, str):
            recents = [recents]
        key_present = settings.contains(FIRST_RUN_KEY)
        first_run = resolve_first_run(
            settings.value(FIRST_RUN_KEY), recents, key_present=key_present)
        path = startup_document(argv, first_run=first_run)
        if first_run or not key_present:
            settings.setValue(FIRST_RUN_KEY, False)
        if path is None:
            return
        window = getattr(self, '_window', None)
        if window is None:
            return
        opener = getattr(window, '_open_hour_path_file', None)
        if opener is None:
            return
        opener(path)
        if path.name == 'first_hour.kenforma':
            # start_hour_path_tour would open the sample again; the file
            # is already loaded. Just raise the dock.
            dock = getattr(window, '_hour_path_dock', None)
            if dock is not None:
                dock.setVisible(True)
                dock.raise_()
            completer = getattr(window, '_complete_hour_path_beat', None)
            if completer is not None:
                completer('sample')
            status = getattr(window, '_statusbar', None)
            if status is not None:
                status.show_message(SAMPLE_VISIBLE)

    def exec(self) -> int:
        """Run the event loop."""
        return super().exec()
