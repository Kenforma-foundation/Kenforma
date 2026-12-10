"""
tests/test_shader_error_wiring.py
==================================
Tier 5 contract tests for the UI plumbing layer.

Originally covered just the in-UI shader-error signal forwarding; now
also covers the Esc-to-cancel machinery on the main window. Both are
GUI-layer concerns that need PyQt6 to exercise meaningfully; these
tests just verify the symbols exist on the classes (the actual
behavior is tested at the layer below — see
tests/test_assembly_solver_cancel.py for solver cancellation).
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt, require_qt

#: Every test here needs the Qt6 (and for three of them, OpenGL) stack.
pytestmark = pytest.mark.display

# One module-level guard instead of a per-test try/except. The old shape
# only caught "PyQt6 not installed": with PyQt6 installed but its system
# libraries missing, `import PyQt6` succeeded, the guard passed, and then
# kenforma.ui.mainwindow re-raised ImportError from its own import guard
# and the test failed instead of skipping. See tests/_qt.py.
require_qt()


def test_gl_widget_declares_shader_signals_when_gl_available():
    """When PyQt6+PyOpenGL are present, KenformaGLViewport must declare
    both shaderCompileFailed and shaderCompileSucceeded as Qt signals.
    The mainwindow's error-panel wiring depends on this."""
    from kenforma.ui.gl import _GL_AVAILABLE
    if not _GL_AVAILABLE:
        pytest.skip("Qt6 OpenGL stack not available in this environment")

    from kenforma.ui.gl.viewport import KenformaGLViewport
    # Signals are declared at class scope so they're accessible without
    # instantiating (which would require a QApplication).
    assert hasattr(KenformaGLViewport, 'shaderCompileFailed')
    assert hasattr(KenformaGLViewport, 'shaderCompileSucceeded')


def test_parent_viewport_declares_forwarding_signals_when_gl_available():
    """The parent KenformaViewport re-emits the GL widget's shader-compile
    signals so the mainwindow doesn't need to know whether the GL widget
    was lazily created. Both forwarding signals must be present."""
    from kenforma.ui.gl import _GL_AVAILABLE
    if not _GL_AVAILABLE:
        pytest.skip("Qt6 OpenGL stack not available in this environment")

    from kenforma.ui.viewport import KenformaViewport
    assert hasattr(KenformaViewport, 'shaderCompileFailed')
    assert hasattr(KenformaViewport, 'shaderCompileSucceeded')


def test_mainwindow_has_shader_error_handlers_when_gl_available():
    """KenformaMainWindow must define the two slot methods that consume
    the shader-compile signals. The actual signal connection happens at
    __init__ which we don't exercise here (no QApplication)."""
    from kenforma.ui.gl import _GL_AVAILABLE
    if not _GL_AVAILABLE:
        pytest.skip("Qt6 OpenGL stack not available in this environment")

    # The main window builds the editor, which needs
    # PyQt6-QScintilla -- a separate distribution from PyQt6, so a
    # machine can satisfy the module guard above and die here.
    require_editor_qt(allow_module_level=False)
    from kenforma.ui.mainwindow import KenformaMainWindow
    assert callable(getattr(KenformaMainWindow, '_on_shader_compile_failed', None))
    assert callable(getattr(KenformaMainWindow, '_on_shader_compile_succeeded', None))


def test_mainwindow_has_esc_cancel_machinery_when_qt_available():
    """Tier 5: Esc cancels an in-progress solve.

    The main window must declare keyPressEvent (the Esc handler) and
    _make_cancel_callback (the closure that wraps the cancel flag with
    QApplication.processEvents()). The actual cancellation behavior is
    tested at the solver layer in test_assembly_solver_cancel.py — this
    test only verifies that the GUI piece is plumbed.
    """
    # The main window builds the editor, which needs
    # PyQt6-QScintilla -- a separate distribution from PyQt6, so a
    # machine can satisfy the module guard above and die here.
    require_editor_qt(allow_module_level=False)
    from kenforma.ui.mainwindow import KenformaMainWindow
    assert callable(getattr(KenformaMainWindow, 'keyPressEvent', None))
    assert callable(getattr(KenformaMainWindow, '_make_cancel_callback', None))


def test_modules_import_cleanly_when_dependencies_present():
    """When the dependencies are available, the relevant modules must
    import without errors. This catches regressions where a refactor
    breaks the module-level import chain (e.g. circular imports,
    missing symbols at module scope).

    Skips if PyQt6 isn't installed — kenforma.ui.viewport requires it
    unconditionally at import time (the GL pieces are guarded but the
    Qt widget framing isn't)."""
    import kenforma.ui.gl                    # noqa: F401
    import kenforma.ui.gl.viewport           # noqa: F401
    import kenforma.ui.viewport              # noqa: F401
