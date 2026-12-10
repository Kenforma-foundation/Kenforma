"""
tests/test_ui_app.py
====================
Tests for the application shell — the QApplication subclass that sets
the theme, the app metadata, and the Linux desktop integration.

156 statements at 0% coverage: nothing imported it.

Two things shape how this is tested.

**Only one QApplication may exist per process**, and the rest of the
display-tier suite creates a plain one. Constructing
``KenformaApplication`` here would either fail or leak a second
application into every later test, so the constructor is not called.
Its parts are driven directly instead, which is where the behaviour
worth pinning lives anyway.

**The desktop integration writes into the user's home directory** —
``~/.local/share/applications/kenforma.desktop`` and an icon under
``~/.local/share/icons``. A test that ran it unredirected would litter
the machine running the suite, so every test that touches it points
``Path.home()`` at ``tmp_path`` first.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from ._qt import require_editor_qt

# Guards the submodules, not just the PyQt6 package -- and QScintilla,
# which ships separately: KenformaApplication builds the main window,
# which builds the editor. Without this the launch tests failed inside a
# *child process* on a machine with PyQt6 and no PyQt6-QScintilla,
# rather than skipping. See tests/_qt.py.
require_editor_qt()

from kenforma.ui.app import KenformaApplication, _QSS_DARK    # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture
def home(tmp_path, monkeypatch):
    """Point Path.home() at a scratch directory.

    The integration builds its paths from ``Path.home()`` via a
    function-local import, so patching the class method is what reaches
    it — patching the HOME env var alone would not on every platform.
    """
    fake = tmp_path / 'home'
    fake.mkdir()
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: fake))
    return fake


@pytest.fixture
def shell():
    """The integration methods, without constructing a QApplication.

    ``KenformaApplication.__init__`` would need a second QApplication in
    a process that already has one; these methods only touch ``self``
    for attributes the tests supply.
    """
    return KenformaApplication.__new__(KenformaApplication)


def _desktop_file(home: Path) -> Path:
    return home / '.local' / 'share' / 'applications' / 'kenforma.desktop'


def _icon_file(home: Path) -> Path:
    return (home / '.local' / 'share' / 'icons' / 'hicolor' / '256x256'
            / 'apps' / 'kenforma.png')


# ── Theme ─────────────────────────────────────────────────────────────────────

class TestTheme:

    def test_the_stylesheet_is_a_non_empty_string(self):
        assert isinstance(_QSS_DARK, str)
        assert len(_QSS_DARK) > 100

    def test_it_styles_the_widgets_the_app_actually_uses(self):
        for widget in ('QMainWindow', 'QMenuBar', 'QStatusBar'):
            assert widget in _QSS_DARK, widget

    def test_it_is_a_dark_theme(self):
        """Panels read the live theme table (Palette A default)."""
        from kenforma.ui.theme import PALETTE_A
        assert PALETTE_A.panels in _QSS_DARK

    def test_it_has_balanced_braces(self):
        """A stray brace silently drops every rule after it."""
        assert _QSS_DARK.count('{') == _QSS_DARK.count('}')

    def test_disabled_menu_items_are_grey(self):
        """Disabled menu rows use a grey that passes AA at 13px.

        The rule sits on the application stylesheet, so every disabled
        menu item in the app picks it up. Lead can veto the line.
        """
        start = _QSS_DARK.index('QMenu::item:disabled')
        block = _QSS_DARK[start:_QSS_DARK.index('}', start)]
        from kenforma.ui.theme import PALETTE_A, mix_hex
        disabled = mix_hex(
            PALETTE_A.panel_text_secondary, PALETTE_A.panels, 0.45)
        assert disabled in block

    def test_the_stored_theme_is_applied_at_startup(self):
        """Acceptance 2: restart keeps Purple. ``nostartup`` drops this call."""
        import inspect
        source = inspect.getsource(KenformaApplication.__init__)
        assert 'apply_stored_theme(app_settings())' in source


# ── Linux desktop integration ─────────────────────────────────────────────────

@pytest.mark.skipif(
    not sys.platform.startswith('linux'),
    reason='Linux .desktop launcher',
)
class TestDesktopIntegration:

    def test_it_writes_a_desktop_entry(self, shell, home):
        shell._install_linux_desktop_integration()
        assert _desktop_file(home).is_file()

    def test_it_writes_the_icon(self, shell, home):
        shell._install_linux_desktop_integration()
        icon = _icon_file(home)
        assert icon.is_file()
        assert icon.read_bytes().startswith(b'\x89PNG'), 'not a real PNG'

    def test_the_entry_is_a_valid_desktop_file(self, shell, home):
        shell._install_linux_desktop_integration()
        text = _desktop_file(home).read_text(encoding='utf-8')
        assert text.startswith('[Desktop Entry]')
        for key in ('Type=Application', 'Name=Kenforma', 'Icon=kenforma',
                    'Terminal=false'):
            assert key in text, key

    def test_the_wm_class_matches_the_desktop_file_name(self, shell, home):
        """setDesktopFileName('kenforma') and StartupWMClass have to agree
        or the dock shows a generic Python icon — the whole reason this
        integration exists."""
        shell._install_linux_desktop_integration()
        assert 'StartupWMClass=kenforma' in _desktop_file(home).read_text(encoding='utf-8')
        assert _desktop_file(home).stem == 'kenforma'

    def test_the_exec_line_names_a_real_interpreter(self, shell, home):
        import sys
        shell._install_linux_desktop_integration()
        text = _desktop_file(home).read_text(encoding='utf-8')
        exec_line = next(ln for ln in text.splitlines()
                         if ln.startswith('Exec='))
        assert '-m kenforma' in exec_line
        assert sys.executable in exec_line or 'python3' in exec_line

    def test_it_creates_the_directories_it_needs(self, shell, home):
        assert not (home / '.local').exists()
        shell._install_linux_desktop_integration()
        assert _desktop_file(home).parent.is_dir()
        assert _icon_file(home).parent.is_dir()


class TestIdempotency:
    """It runs on every launch, so a second run must be a no-op."""

    def test_running_twice_leaves_the_same_content(self, shell, home):
        shell._install_linux_desktop_integration()
        first = _desktop_file(home).read_text(encoding='utf-8')
        shell._install_linux_desktop_integration()
        assert _desktop_file(home).read_text(encoding='utf-8') == first

    def test_an_unchanged_file_is_not_rewritten(self, shell, home):
        shell._install_linux_desktop_integration()
        target = _desktop_file(home)
        before = target.stat().st_mtime_ns
        shell._install_linux_desktop_integration()
        assert target.stat().st_mtime_ns == before

    def test_a_stale_file_is_replaced(self, shell, home):
        shell._install_linux_desktop_integration()
        target = _desktop_file(home)
        target.write_text('[Desktop Entry]\nName=Something Else\n', encoding='utf-8')
        shell._install_linux_desktop_integration()
        assert 'Name=Kenforma' in target.read_text(encoding='utf-8')

    def test_a_corrupt_icon_is_replaced(self, shell, home):
        shell._install_linux_desktop_integration()
        icon = _icon_file(home)
        icon.write_bytes(b'not a png')
        shell._install_linux_desktop_integration()
        assert icon.read_bytes().startswith(b'\x89PNG')


class TestFailureIsSoft:
    """None of this is worth failing a launch over."""

    def test_a_failing_icon_cache_refresh_is_swallowed(self, shell, home,
                                                        monkeypatch):
        import subprocess
        monkeypatch.setattr('shutil.which', lambda name: '/usr/bin/fake-tool')

        def explode(*a, **k):
            raise OSError('no such tool')
        monkeypatch.setattr(subprocess, 'run', explode)
        shell._install_linux_desktop_integration()      # must not raise
        assert _desktop_file(home).is_file()

    def test_a_timing_out_icon_cache_refresh_is_swallowed(self, shell, home,
                                                           monkeypatch):
        import subprocess
        monkeypatch.setattr('shutil.which', lambda name: '/usr/bin/fake-tool')

        def timeout(*a, **k):
            raise subprocess.TimeoutExpired(cmd='fake', timeout=5)
        monkeypatch.setattr(subprocess, 'run', timeout)
        shell._install_linux_desktop_integration()      # must not raise

    def test_a_failing_chmod_still_leaves_the_file(self, shell, home,
                                                    monkeypatch):
        original = Path.chmod

        def refuse(self, mode, **kwargs):
            if self.name == 'kenforma.desktop':
                raise OSError('read-only filesystem')
            return original(self, mode, **kwargs)
        monkeypatch.setattr(Path, 'chmod', refuse)
        shell._install_linux_desktop_integration()      # must not raise
        assert _desktop_file(home).is_file()

    def test_the_win32_icon_path_is_soft_on_a_non_windows_host(self, shell):
        """ctypes.windll does not exist off Windows; the guard catches
        the AttributeError rather than taking the launch down."""
        shell._window = None
        shell._win32_icon_path = 'nowhere.ico'
        shell._apply_win32_icon()                       # must not raise


class TestTheLaunchPath:
    """Constructs the real KenformaApplication, in its own process.

    This is the one path nothing had ever executed: `__init__` sets the
    metadata, applies the theme, installs the desktop entry and builds
    and shows the main window. It cannot run in-process — a QApplication
    already exists here and only one may — so it runs in a subprocess
    with HOME redirected so the launch writes nothing to the real home.
    """

    SCRIPT = (
        'import sys\n'
        'from PyQt6.QtGui import QSurfaceFormat\n'
        'from kenforma.ui.app import KenformaApplication\n'
        'from kenforma.ui.gl import _PLATFORMS_WITHOUT_OPENGL_WIDGET\n'
        'app = KenformaApplication([])\n'
        'assert app.applicationName() == "Kenforma"\n'
        'assert app.organizationName() == "Kenforma"\n'
        'assert app.applicationVersion()\n'
        'assert app.styleSheet()\n'
        'assert app._window is not None\n'
        'plat = app.platformName()\n'
        'gl = getattr(getattr(app._window, "_viewport", None), "_gl_widget", None)\n'
        'if plat in _PLATFORMS_WITHOUT_OPENGL_WIDGET:\n'
        '    assert gl is None, plat\n'
        'else:\n'
        '    assert gl is not None, plat\n'
        '    if not gl.isValid() or gl.width() < 2 or gl.height() < 2:\n'
        '        gl.resize(64, 64)\n'
        '        gl.show()\n'
        '        app.processEvents()\n'
        '    assert gl.isValid(), (plat, gl.isValid())\n'
        '    ctx = gl.context()\n'
        '    assert ctx is not None and ctx.isValid()\n'
        '    fmt = ctx.format()\n'
        '    assert fmt.majorVersion() >= 3, fmt.majorVersion()\n'
        '    core = QSurfaceFormat.OpenGLContextProfile.CoreProfile\n'
        '    assert fmt.profile() == core, fmt.profile()\n'
        # Mesa reports the realized sample count as 0 or -1. Either is
        # "no MSAA". A multisampled default FBO makes glReadPixels raise
        # GL_INVALID_OPERATION, which is the pick and FPS-harness path.
        '    assert fmt.samples() <= 0, fmt.samples()\n'
        '    gl.makeCurrent()\n'
        '    try:\n'
        '        from OpenGL.GL import (\n'
        '            GL_NO_ERROR, GL_READ_FRAMEBUFFER, GL_RGBA,\n'
        '            GL_UNSIGNED_BYTE, glBindFramebuffer, glGetError,\n'
        '            glReadPixels,\n'
        '        )\n'
        '        fbo = int(gl.defaultFramebufferObject())\n'
        '        glBindFramebuffer(GL_READ_FRAMEBUFFER, fbo)\n'
        '        for _ in range(8):\n'
        '            if glGetError() == GL_NO_ERROR:\n'
        '                break\n'
        '        glReadPixels(0, 0, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE)\n'
        '        err = glGetError()\n'
        '        assert err == GL_NO_ERROR, err\n'
        '    finally:\n'
        '        gl.doneCurrent()\n'
        # Drop the window before the interpreter finalises. A still-shown
        # QOpenGLWidget segfaults inside PyQt\'s shutdown visitor
        # (exit -11). The launch test is not the save prompt: clear the
        # dirty flag so close() does not open a modal nobody can answer.
        'app._window._dirty = False\n'
        'app._window.close()\n'
        'app.processEvents()\n'
        # #3481: capture_output makes stdout a pipe (block-buffered).
        # After #3478 the offscreen step no longer inherits :1, but a
        # loaded hw-full serial run can still SIGSEGV in sip teardown
        # and leave the pipe empty — assert 'LAUNCH_OK' in ''. Flush,
        # then os._exit so the destructor path cannot eat the marker.
        'print("LAUNCH_OK", flush=True)\n'
        'import os as _os\n'
        '_os._exit(0)\n'
    )

    @pytest.fixture
    def launch(self, tmp_path):
        """Run a script against a real KenformaApplication."""
        import os
        import subprocess
        import sys

        def run(script: str):
            from ._app_launch import launch_child_env, parent_pythonpath
            # Inherit the parent's Qt platform. Forcing offscreen here
            # was the quirk: on a machine with a real display the child
            # still ran QOpenGLWidget on the offscreen plugin, which
            # printed "QOpenGLWidget is not supported on this platform"
            # and, on Windows, exited -11. Lead's display proof sets
            # nothing (native windows). The cloud proof sets xcb under
            # Xvfb. An offscreen parent still launches, on the sketch
            # fallback, and does not construct the GL widget.
            # launch_child_env also unbuffers the child and, on a no-GL
            # QPA, drops a leaked session DISPLAY (#3478 / #3481).
            env = launch_child_env(
                os.environ,
                home=str(tmp_path),
                pythonpath=parent_pythonpath(),
            )
            return subprocess.run(
                [sys.executable, '-u', '-c', script],
                capture_output=True, text=True, timeout=180, env=env,
                cwd=str(Path(__file__).parent.parent),
            )
        return run

    def _assert_launch_ok(self, result, label: str) -> None:
        assert 'LAUNCH_OK' in result.stdout, (
            f'{label} launch failed\nreturncode: {result.returncode}\n'
            f'stdout: {result.stdout!r}\nstderr: {result.stderr}')
        assert result.returncode == 0, (
            f'{label} launch exit {result.returncode}\n'
            f'stdout: {result.stdout!r}\nstderr: {result.stderr}')

    def test_the_application_constructs_and_shows_its_window(self, launch):
        result = launch(self.SCRIPT)
        self._assert_launch_ok(result, 'construct')

    @pytest.mark.skipif(
        not sys.platform.startswith('linux'),
        reason='Linux .desktop launcher',
    )
    def test_launching_installs_the_desktop_entry(self, launch, tmp_path):
        launch(self.SCRIPT)
        assert (tmp_path / '.local' / 'share' / 'applications'
                / 'kenforma.desktop').is_file()

    def test_launching_twice_is_safe(self, launch):
        """Every launch reinstalls; the second must be a clean no-op."""
        first = launch(self.SCRIPT)
        second = launch(self.SCRIPT)
        self._assert_launch_ok(first, 'first')
        self._assert_launch_ok(second, 'second')

    def test_the_child_sees_the_parents_import_path(self, launch):
        """Regression: the first version of this fixture moved HOME only,
        which also moves Python's per-user site-packages.  On a machine
        where PyQt6 is a user install (Andrew's laptop) the child then
        could not import it and every launch test failed with
        ModuleNotFoundError."""
        import sys
        result = launch('import sys, json; print(json.dumps(sys.path))')
        assert result.returncode == 0, result.stderr
        child = set(json.loads(result.stdout))
        for entry in sys.path:
            if entry and Path(entry).is_dir():
                assert entry in child, (
                    f'{entry} is on the parent path but not the child\'s')

    def test_the_child_imports_the_same_pyqt6_as_the_parent(self, launch):
        import PyQt6
        result = launch('import PyQt6; print(PyQt6.__file__)')
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == PyQt6.__file__

    def test_no_gl_qpa_matches_the_imported_product_set(self):
        from kenforma.ui.gl import _PLATFORMS_WITHOUT_OPENGL_WIDGET
        from ._app_launch import NO_GL_QPA_PLATFORMS
        assert NO_GL_QPA_PLATFORMS == _PLATFORMS_WITHOUT_OPENGL_WIDGET

    def test_the_requested_format_has_no_samples(self):
        """The format we ask Qt for is unsampled.

        The realized context may report 0 or -1 (see the launch script).
        The request itself is 0: the 64.242 ms pin was measured that way,
        and a sample count of 4 makes the default framebuffer
        multisampled so ``glReadPixels`` fails.
        """
        from kenforma.ui.gl import (
            _PLATFORMS_WITHOUT_OPENGL_WIDGET, gl_surface_format,
        )
        assert gl_surface_format().samples() == 0
        assert 'linuxfb' in _PLATFORMS_WITHOUT_OPENGL_WIDGET

    def test_exec_is_overridden_and_delegates(self):
        """Cheap, in-process: the override exists and is not a stub."""
        import inspect
        source = inspect.getsource(KenformaApplication.exec)
        assert 'super().exec()' in source


class TestNoStrayWrites:
    """The suite must not leave files in the machine's real home."""

    def test_every_path_it_writes_is_under_home(self, shell, home):
        shell._install_linux_desktop_integration()
        written = [p for p in home.rglob('*') if p.is_file()]
        assert written, 'the fixture proved nothing if nothing was written'
        for path in written:
            assert home in path.parents

    def test_the_real_home_is_not_touched(self, shell, home):
        """Belt and braces on the fixture itself: if the monkeypatch ever
        stops reaching Path.home, this notices."""
        import os
        real = Path(os.path.expanduser('~'))
        shell._install_linux_desktop_integration()
        assert Path.home() != real
        assert Path.home() == home
