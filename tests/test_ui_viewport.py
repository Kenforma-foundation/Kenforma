"""
tests/test_ui_viewport.py
=========================
Widget-tier tests for ``KenformaViewport``'s tab selection.

Qt6 required, so the file carries the ``display`` marker and the
``require_qt()`` guard; the cloud python jobs deselect it and the
hardware runner runs it.

What is pinned here is which tab the viewport lands on after loading an
assembly, in each of the three states the GL view can be in: loaded,
present but failed to load, and unavailable. Round 6's QA pass flagged
``gl_ok`` in ``load_assembly`` as an unfinished guard -- it was set and
never read, while the selection below it used fixed stack indices. The
indices happened to agree with the guard's intent, because '3D' and
'Assembly' land on the same index when one of them is absent, so there
was no visible bug; these tests hold that agreement in place now that
the selection is made by widget instead.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_qt

# Guards the submodules, not just the PyQt6 package. See tests/_qt.py.
require_qt()

from PyQt6.QtWidgets import QApplication, QWidget            # noqa: E402

from kenforma.assembly import Assembly                       # noqa: E402
from kenforma.ui.viewport import KenformaViewport            # noqa: E402

pytestmark = pytest.mark.display

REPO_ROOT = Path(__file__).parent.parent


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def assembly():
    """A real two-instance assembly over the repo's own bracket part."""
    asm = Assembly(name='test_asm', base_path=REPO_ROOT / 'examples')
    asm.insert('bracket.kenforma')
    asm.insert('bracket.kenforma')
    return asm


@pytest.fixture
def viewport(qapp):
    return KenformaViewport()


class FakeGL(QWidget):
    """Stands in for the GPU seat's widget.

    A real ``KenformaGLViewport`` needs an OpenGL context, which the
    offscreen platform does not give us, so the GL states are driven
    through ``_get_or_create_gl`` instead. Only what the viewport calls
    on it is implemented.
    """

    def __init__(self, *, fail=None):
        super().__init__()
        self._fail = fail
        self.loaded = []

    def load_assembly(self, assembly, *, keep_camera: bool = False):
        del keep_camera
        if self._fail is not None:
            raise self._fail
        self.loaded.append(assembly)


def use_gl(viewport, gl):
    """Make ``_get_or_create_gl`` hand back ``gl`` (or None).

    ``_gl_widget`` is set too, because that is the attribute the reload
    path reads to decide what to keep alive: without it a second load
    would schedule our stand-in for deletion, which is not what happens
    to the real widget.
    """
    viewport._get_or_create_gl = lambda: gl
    viewport._gl_widget = gl
    return gl


# ── The GL view loaded ────────────────────────────────────────────────────────

class TestTheGlViewLoaded:

    def test_the_3d_tab_is_first_and_selected(self, viewport, assembly):
        gl = use_gl(viewport, FakeGL())
        viewport.load_assembly(assembly)
        assert viewport._tabs.tabText(0) == '3D'
        assert viewport._tabs.currentIndex() == 0
        assert viewport._stack.currentWidget() is gl

    def test_the_assembly_tab_is_there_too(self, viewport, assembly):
        use_gl(viewport, FakeGL())
        viewport.load_assembly(assembly)
        assert viewport._tabs.count() == 2
        assert viewport._tabs.tabText(1) == 'Assembly: test_asm'

    def test_the_assembly_view_is_not_what_you_land_on(self, viewport,
                                                       assembly):
        """The regression the finished guard protects: with 3D present,
        the tree must not be the current widget."""
        use_gl(viewport, FakeGL())
        viewport.load_assembly(assembly)
        assert (viewport._stack.currentWidget()
                is not viewport._previews['__assembly__'])

    def test_the_assembly_reaches_the_gl_widget(self, viewport, assembly):
        gl = use_gl(viewport, FakeGL())
        viewport.load_assembly(assembly)
        assert gl.loaded == [assembly]


# ── The GL view failed to load ────────────────────────────────────────────────

class TestTheGlViewFailed:
    """``load_assembly`` raising must leave a usable assembly tab.

    These are the three failure classes the viewport catches; each one
    must land on the tree rather than on a 3D tab that was never added.
    """

    FAILURES = [
        AttributeError('assembly API mismatch'),
        ValueError('bad instance transform'),
        RuntimeError('no GL context'),
    ]

    @pytest.mark.parametrize('failure', FAILURES,
                             ids=lambda e: type(e).__name__)
    def test_it_lands_on_the_assembly_tab(self, viewport, assembly, failure):
        use_gl(viewport, FakeGL(fail=failure))
        viewport.load_assembly(assembly)
        assert viewport._stack.currentWidget() is (
            viewport._previews['__assembly__'])

    @pytest.mark.parametrize('failure', FAILURES,
                             ids=lambda e: type(e).__name__)
    def test_no_3d_tab_is_offered(self, viewport, assembly, failure):
        use_gl(viewport, FakeGL(fail=failure))
        viewport.load_assembly(assembly)
        assert viewport._tabs.count() == 1
        assert viewport._tabs.tabText(0) == 'Assembly: test_asm'
        assert '__3d__' not in viewport._previews

    def test_the_failure_does_not_propagate(self, viewport, assembly):
        """A GL failure is a degraded view, never a broken load."""
        use_gl(viewport, FakeGL(fail=RuntimeError('no GL context')))
        viewport.load_assembly(assembly)      # must not raise
        assert viewport._assembly is assembly


# ── No GL view at all ─────────────────────────────────────────────────────────

class TestNoGlViewAtAll:

    def test_it_lands_on_the_assembly_tab(self, viewport, assembly):
        use_gl(viewport, None)
        viewport.load_assembly(assembly)
        assert viewport._stack.currentWidget() is (
            viewport._previews['__assembly__'])

    def test_only_the_assembly_tab_is_offered(self, viewport, assembly):
        use_gl(viewport, None)
        viewport.load_assembly(assembly)
        assert viewport._tabs.count() == 1
        assert viewport._tabs.tabText(0) == 'Assembly: test_asm'


# ── Reloading ─────────────────────────────────────────────────────────────────

class TestReloading:
    """The GL widget is deliberately kept alive across loads -- removing
    it from the stack destroys its C++ context -- so the selection has
    to keep working on the second load, not just the first."""

    def test_a_second_load_still_selects_3d(self, viewport, assembly):
        gl = use_gl(viewport, FakeGL())
        viewport.load_assembly(assembly)
        viewport.load_assembly(assembly)
        assert viewport._stack.currentWidget() is gl
        assert viewport._tabs.count() == 2

    def test_a_load_that_starts_failing_falls_back(self, viewport, assembly):
        """GL loaded once, then broke: the second load must not leave the
        stack pointing at a 3D tab that is no longer there."""
        gl = use_gl(viewport, FakeGL())
        viewport.load_assembly(assembly)
        gl._fail = RuntimeError('context lost')
        viewport.load_assembly(assembly)
        assert viewport._stack.currentWidget() is (
            viewport._previews['__assembly__'])
        assert viewport._tabs.count() == 1


# ── Scratchpad state ──────────────────────────────────────────────────────────

class TestPlaneVisibilityResets:
    """Round seven, Andrew's decision: reference-plane visibility is
    scratchpad state like aliases and transparency, so a new Part --
    which is what a run produces -- puts the eye toggles back to their
    default. Before this, the planes were the one panel that quietly
    survived F5, which is the opposite of what the UI now says.
    """

    @pytest.fixture
    def part(self):
        from kenforma.runner import KenformaRunner
        result = KenformaRunner().run(
            str(REPO_ROOT / 'examples' / 'bracket.kenforma'))
        assert result.success, result.errors
        return result.part

    def test_loading_a_part_clears_shown_planes(self, viewport, part):
        from kenforma.ui.sketch_overlay import (
            plane_is_visible, reset_plane_visibility, set_plane_visible,
        )
        reset_plane_visibility()

        class Plane:
            name = 'XY'

        plane = Plane()
        set_plane_visible(plane, True)
        assert plane_is_visible(plane)

        use_gl(viewport, None)
        viewport.load_part(part)
        assert not plane_is_visible(plane)

    def test_loading_an_assembly_leaves_them_alone(self, viewport, assembly):
        """An assembly has no reference planes to show, and its own
        scratchpad state (instance transparency) is reset by the rerun
        that rebuilds the instances. Nothing to clear here."""
        from kenforma.ui.sketch_overlay import (
            plane_is_visible, reset_plane_visibility, set_plane_visible,
        )
        reset_plane_visibility()

        class Plane:
            name = 'XY'

        plane = Plane()
        set_plane_visible(plane, True)
        use_gl(viewport, None)
        viewport.load_assembly(assembly)
        assert plane_is_visible(plane)
        reset_plane_visibility()


# ── Desktop context never came up ─────────────────────────────────────────────

class TestAFailedDesktopContext:
    """``AA_UseDesktopOpenGL`` turns off Qt's software GL fallback.

    A widget that is on screen, has a size, and is still
    ``isValid() is False`` must say the desktop context was not
    created, and must not leave a black 3D tab selected. An unshown
    widget, and a visible 0×0 widget, are not that case.
    """

    #: The Help line for a present PyOpenGL whose desktop context failed.
    FAILED_CONTEXT_FIX = (
        "Fix: install or update a GPU driver that provides OpenGL 3.3 core"
    )

    def test_diagnostics_name_the_driver_not_a_pip_install(self, viewport):
        from kenforma.ui.gl_viewport import _GL_AVAILABLE
        if not _GL_AVAILABLE:
            pytest.skip('PyOpenGL is not installed')

        class ShownInvalid:
            def isVisible(self):
                return True

            def isValid(self):
                return False

            def width(self):
                return 64

            def height(self):
                return 48

        viewport._gl_widget = ShownInvalid()
        text = viewport.gl_diagnostics()
        assert text == (
            "OpenGL: NOT available\n"
            "Reason: desktop OpenGL context was not created\n"
            + self.FAILED_CONTEXT_FIX
        )
        assert "pip install PyOpenGL" not in text

    def test_an_unshown_widget_is_still_reported_available(self, viewport):
        from kenforma.ui.gl_viewport import _GL_AVAILABLE
        if not _GL_AVAILABLE:
            pytest.skip('PyOpenGL is not installed')

        class HiddenInvalid:
            def isVisible(self):
                return False

            def isValid(self):
                return False

        viewport._gl_widget = HiddenInvalid()
        assert viewport.gl_diagnostics().startswith('OpenGL: available')

    def test_a_visible_zero_size_widget_is_not_a_failed_context(self, viewport):
        """A collapsed pane is not a missing GL context.

        ``QOpenGLWidget`` stays invalid until it has a non-empty size.
        Treating that as failure would drop a working 3D tab.
        """
        class Empty:
            def isVisible(self):
                return True

            def isValid(self):
                return False

            def width(self):
                return 0

            def height(self):
                return 0

        assert viewport._desktop_context_failed(Empty()) is False

    def test_diagnostics_ignore_a_visible_zero_size_widget(self, viewport):
        from kenforma.ui.gl_viewport import _GL_AVAILABLE
        if not _GL_AVAILABLE:
            pytest.skip('PyOpenGL is not installed')

        class Empty:
            def isVisible(self):
                return True

            def isValid(self):
                return False

            def width(self):
                return 0

            def height(self):
                return 0

        viewport._gl_widget = Empty()
        assert viewport.gl_diagnostics().startswith('OpenGL: available')

    def test_a_shown_invalid_widget_drops_the_3d_tab(
            self, viewport, assembly, qapp, capsys):
        class InvalidGL(FakeGL):
            def isValid(self):
                return False

        use_gl(viewport, InvalidGL())
        viewport.show()
        try:
            qapp.processEvents()
            viewport.load_assembly(assembly)
            assert viewport._tabs.count() == 1
            assert viewport._tabs.tabText(0) == 'Assembly: test_asm'
            assert viewport._stack.currentWidget() is (
                viewport._previews['__assembly__'])
            assert '__3d__' not in viewport._previews
            assert '[Viewport] OpenGL not available:' in capsys.readouterr().out
        finally:
            viewport.hide()
            qapp.processEvents()

    def test_a_failed_context_on_a_part_lands_on_the_sketch(
            self, viewport, qapp):
        """One sketch: 3D is removed, that sketch is current, stack is 1.

        Stack 0 is the empty page. The sketch was added after the 3D
        widget, so removing 3D shifts it to stack index 1.
        """
        from kenforma.part import Part
        from kenforma.units import inch

        part = Part(name='one_sketch')

        @part.sketch(part.XY_plane, name='profile')
        def profile(sk):
            sk.point(0.0 * inch, 0.0 * inch)
            sk.point(1.0 * inch, 0.0 * inch)
            return sk

        profile()

        class InvalidGL(FakeGL):
            def isValid(self):
                return False

            def load_part(self, loaded, *, keep_camera: bool = False):
                del loaded, keep_camera
                return None

        use_gl(viewport, InvalidGL())
        viewport.resize(640, 480)
        viewport.show()
        try:
            qapp.processEvents()
            viewport.load_part(part)
            assert viewport._tabs.count() == 1
            assert viewport._tabs.tabText(0) == 'profile'
            assert viewport._tabs.currentIndex() == 0
            assert '__3d__' not in viewport._previews
            assert viewport._stack.currentIndex() == 1
        finally:
            viewport.hide()
            qapp.processEvents()
