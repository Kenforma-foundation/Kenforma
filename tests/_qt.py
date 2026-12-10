"""
tests/_qt.py
============
One guard for every test module that needs Qt.

Why this exists
---------------
``pytest.importorskip('PyQt6')`` is not enough, for two reasons that
compound:

1. It only proves the top-level ``PyQt6`` package imports. That package
   is pure Python; the widget bindings live in ``PyQt6.QtWidgets`` and
   ``PyQt6.QtCore``, whose C extensions dlopen the system Qt libraries.
   A pip-installed PyQt6 on a machine with no ``libEGL.so.1`` imports
   fine and then fails on the first submodule.
2. That failure is a plain ``ImportError``, not a
   ``ModuleNotFoundError`` — the module is right there, a shared object
   it needs is not. Since pytest 8.2, ``importorskip`` re-raises anything
   that is not a ``ModuleNotFoundError`` instead of skipping, on the
   reasoning that a broken install should be loud. For an optional
   hardware tier that reasoning is inverted: the cloud runners are
   *expected* not to have a GL stack, and a collection error there is
   noise that stops the whole run.

So the guard has to attempt the real submodules and treat any
``ImportError`` as "this tier is unavailable here".

Usage
-----
At module level, before importing anything Qt-flavoured::

    from ._qt import require_qt

    require_qt()

    from PyQt6.QtWidgets import QApplication   # noqa: E402

Inside a single test, where the rest of the module does not need Qt::

    require_qt('PyQt6.QtCore', allow_module_level=False)

Either way, when Qt is genuinely present and working nothing changes:
the imports happen, the tests run. The skip reason always carries the
original exception, so a log says *why* the tier was skipped rather than
just that it was.
"""

from __future__ import annotations

import importlib

import pytest


#: The three PyQt6 submodules every widget-tier test module ends up
#: needing, directly or through kenforma.ui — whose own import guards
#: re-raise ImportError if any of them is missing.
QT_WIDGET_MODULES = ('PyQt6.QtCore', 'PyQt6.QtGui', 'PyQt6.QtWidgets')

#: The widget stack plus the editor's QScintilla bindings.
#:
#: ``PyQt6.Qsci`` ships in a **separate distribution** —
#: ``PyQt6-QScintilla``, not ``PyQt6`` — so a machine can have a
#: perfectly good widget stack and no ``Qsci`` at all. Anything that
#: reaches ``kenforma.ui.editor`` needs it, which in practice means
#: anything that builds ``KenformaMainWindow`` or launches the app.
#:
#: Deliberately *not* the default for ``require_qt``: most display-tier
#: tests (the feature tree, the sketch overlay, the panels) never touch
#: the editor, and making them skip without QScintilla would hide them
#: for no reason.
QT_EDITOR_MODULES = QT_WIDGET_MODULES + ('PyQt6.Qsci',)


def require_qt(*module_names: str, allow_module_level: bool = True):
    """Import each named module, or skip.

    Parameters
    ----------
    *module_names
        Fully qualified module names, imported left to right. Defaults to
        ``QT_WIDGET_MODULES`` — the whole widget stack, which is what a
        display-marked module almost always means.
    allow_module_level
        True (the default) skips the whole calling module, which is what
        a module-level guard wants. Pass False when calling from inside a
        test function, where pytest refuses a module-level skip.

    Returns
    -------
    The imported module when one name was given, otherwise a tuple of
    them, so the caller can bind what it needs.

    Raises
    ------
    Skipped
        If any named module raises ``ImportError`` — including the
        ``ModuleNotFoundError`` subclass (Qt not installed at all) and
        the bare ``ImportError`` a missing system library produces.
        Anything else propagates: a Qt module that raises, say,
        ``RuntimeError`` is a real failure and should be seen.
    """
    if not module_names:
        module_names = QT_WIDGET_MODULES

    imported = []
    for name in module_names:
        try:
            imported.append(importlib.import_module(name))
        except ImportError as exc:
            pytest.skip(
                f'{name} is not usable in this environment: '
                f'{type(exc).__name__}: {exc}',
                allow_module_level=allow_module_level,
            )

    _pin_process_qapplication()
    return imported[0] if len(imported) == 1 else tuple(imported)


#: The one strong reference to this process's QApplication (L31).
_PROCESS_QAPP = []


def _pin_process_qapplication():
    """Create or reuse the QApplication once and hold it for the process.

    PyQt6 6.11 ``~QApplication`` runs ``pyqt6_cleanup_qobjects``, which sets
    ``PyQtMonitor::enabled = false`` and never sets it back. After that no
    C++-created wrapper (``QDialogButtonBox.button``, ``findChildren``) is
    marked deleted when its object dies, and sip can return a stale wrapper
    for a reused address: the product-dialog ``_build`` SIGSEGV (L31). A test
    that keeps ``QApplication.instance() or QApplication([])`` in a local
    would otherwise destroy the worker's only app when it returns. Idempotent:
    an existing ``QApplication.instance()`` is reused, never replaced.
    """
    if _PROCESS_QAPP:
        return _PROCESS_QAPP[0]
    import os
    import sys

    widgets = sys.modules.get('PyQt6.QtWidgets')
    if widgets is None:
        return None
    if not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    app = widgets.QApplication.instance()
    if app is None:
        # AA_ShareOpenGLContexts / default 3.3 Core must land before the
        # constructor. A pin created at require_qt() import time would
        # otherwise leave every later GL test with share=False and 2.0
        # NoProfile (L31 H-2).
        try:
            from kenforma.ui.gl import configure_opengl_for_application
        except ImportError:
            pass
        else:
            configure_opengl_for_application()
        app = widgets.QApplication([])
    _PROCESS_QAPP.append(app)
    return app


def release_current_gl_context():
    """Call ``doneCurrent()`` on a thread-current ``QOpenGLContext``.

    A process-lifetime QApplication (L31) keeps a context current
    across files. Stub viewports then hit ``self.context()`` in
    ``KenformaGLViewport._release_scale_target_if_unused``.
    """
    try:
        from PyQt6.QtGui import QOpenGLContext
    except ImportError:
        return
    try:
        ctx = QOpenGLContext.currentContext()
    except Exception:
        return
    if ctx is None:
        return
    done = getattr(ctx, 'doneCurrent', None)
    if not callable(done):
        return
    try:
        done()
    except Exception:
        return


@pytest.fixture(autouse=True)
def release_current_gl_context_after_test():
    """Drop a leftover current GL context after each test in this module.

    Import this fixture into a GL-viewport test module so pytest
    collects it. Autouse applies only to modules that import it, not
    to every ``require_qt`` caller.
    """
    yield
    release_current_gl_context()


def require_editor_qt(*, allow_module_level: bool = True):
    """Guard for tests that reach the editor: widgets **and** QScintilla.

    ``require_qt()`` alone passes on a machine with PyQt6 but no
    ``PyQt6-QScintilla``, and the test then fails inside
    ``kenforma.ui.editor`` instead of skipping — which is what the GPU
    seat hit on ``tests/test_ui_app.py::TestTheLaunchPath``.

    That case is worth naming because the failure happened in a *child
    process*: the launch tests spawn a real application, so nothing the
    parent imports can guard the child. Guarding here works because the
    child runs the same interpreter with the parent's ``sys.path``
    (through ``PYTHONPATH``) — if the parent can import ``PyQt6.Qsci``,
    so can the child, and if it cannot, the module skips before any
    subprocess is spawned.
    """
    return require_qt(*QT_EDITOR_MODULES,
                      allow_module_level=allow_module_level)


def shots_dir(tmp_path):
    """KENFORMA_SHOTS_DIR, then /opt/cursor if writable, else pytest tmp.

    Hardware xvfb cannot mkdir ``/opt/cursor``.
    """
    import os

    override = os.environ.get('KENFORMA_SHOTS_DIR', '').strip()
    if override:
        os.makedirs(override, exist_ok=True)
        return override
    candidate = '/opt/cursor/artifacts/screenshots'
    try:
        os.makedirs(candidate, exist_ok=True)
        return candidate
    except OSError:
        return str(tmp_path)
