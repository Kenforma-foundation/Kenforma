"""
kenforma.ui.gl
==============
OpenGL SDF raymarcher viewport, split across:

  __init__.py   — _GL_AVAILABLE / _GL_IMPORT_ERROR sentinels
  camera.py     — OrbitCamera
  shaders.py    — GLSL vert/frag source + material palette
  compiler.py   — GlslSdfCompiler (Part feature tree → GLSL SDF)
  viewport.py   — KenformaGLViewport (QOpenGLWidget)

The probe for PyOpenGL / PyQt6 OpenGL widgets lives here so every
sub-module can import `_GL_AVAILABLE` from a single source of truth
without re-running the probe.

For backward compatibility, kenforma/ui/gl_viewport.py is a thin shim
that re-exports the public surface (KenformaGLViewport, GlslSdfCompiler,
OrbitCamera, _GL_AVAILABLE, _GL_IMPORT_ERROR, _FRAG_TEMPLATE,
_VERT_SRC, _MATERIAL_PRESETS, _part_material) so older import paths
keep working.
"""

from __future__ import annotations

from kenforma.ui import _preload_windows_system_icu

# Preload Windows System32\icuuc.dll before the PyQt6 probe below so direct
# imports of kenforma.ui.gl.* in Windows conda environments do not collide
# with conda-forge's Library\bin\icuuc.dll (0xc0000139).
_preload_windows_system_icu()

# ── PyQt6 + PyOpenGL availability probe ────────────────────────────────────────
#
# Run once at package import. The probe checks both PyQt6.QtOpenGLWidgets
# (provides QOpenGLWidget) and PyOpenGL.GL (provides the GL entry points
# the viewport calls). If either is missing or broken, the viewport falls
# back gracefully — see viewport.py's class declaration.
_GL_IMPORT_ERROR: str | None = None
try:
    from PyQt6.QtOpenGLWidgets import QOpenGLWidget          # noqa: F401
    from OpenGL.GL import glClearColor                        # noqa: F401
    _GL_AVAILABLE = True
except (ImportError, OSError, AttributeError) as _e:
    # PyOpenGL is an optional dependency; missing or partial installs raise
    # ImportError. Linux machines without GL libraries raise OSError when
    # the C extension tries to dlopen libGL. Some Windows installs raise
    # AttributeError on glPushAttrib etc. Any other exception type
    # indicates a real bug we want to see, not a missing-GL condition.
    _GL_AVAILABLE = False
    _GL_IMPORT_ERROR = str(_e)


#: Qt platform plugins with no RasterGLSurface. QOpenGLWidget's
#: constructor prints "QOpenGLWidget is not supported on this platform"
#: there, and showing the widget on Windows can exit -11 (segfault).
#: ``linuxfb`` is the framebuffer plugin; it has no GL surface either.
_PLATFORMS_WITHOUT_OPENGL_WIDGET = frozenset({
    'offscreen', 'minimal', 'vnc', 'linuxfb',
})


def gl_surface_format(swap_interval=None):
    """Desktop GL 3.3 core, no MSAA — the viewport's requested format.

    ``swap_interval`` is applied only when the caller passes one.
    Measurement asks for 0, and it has to be set before the context
    is created: ``QOpenGLWidget`` presents through the top-level
    window's swap, so ``__GL_SYNC_TO_VBLANK`` does not set Qt's
    interval. The interactive format leaves the platform default.

    The widget used to call ``QSurfaceFormat.setDefaultFormat`` after
    its own ``QOpenGLWidget`` constructor, which is after
    ``QApplication`` already exists. The widget then kept the default
    2.x compatibility context (Mesa promotes that to a compatibility
    profile; Windows can fail the context outright).

    Samples stay 0. The SDF pass is one full-screen triangle, so MSAA
    does not change the fragment shader, and a multisampled default
    framebuffer makes ``glReadPixels`` raise ``GL_INVALID_OPERATION``.
    The 64.242 ms pin was measured with 0 samples.
    """
    from PyQt6.QtGui import QSurfaceFormat

    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    fmt.setSamples(0)
    if swap_interval is not None:
        fmt.setSwapInterval(int(swap_interval))
    return fmt


def configure_opengl_for_application() -> None:
    """Set the GL format and attributes before ``QApplication`` exists.

    ``AA_ShareOpenGLContexts``, ``AA_UseDesktopOpenGL``, and
    ``QSurfaceFormat.setDefaultFormat`` are read when the application
    is constructed. Calling them afterwards does not change the global
    share context. No-op when GL is unavailable or an application
    already exists (the attributes would be ignored).
    """
    if not _GL_AVAILABLE:
        return
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QSurfaceFormat
    from PyQt6.QtWidgets import QApplication

    if QApplication.instance() is not None:
        return
    QApplication.setAttribute(
        Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
    desktop = getattr(Qt.ApplicationAttribute, 'AA_UseDesktopOpenGL', None)
    if desktop is not None:
        QApplication.setAttribute(desktop, True)
    QSurfaceFormat.setDefaultFormat(gl_surface_format())


def platform_supports_opengl_widget() -> bool:
    """False on offscreen, minimal, vnc, and linuxfb."""
    try:
        from PyQt6.QtWidgets import QApplication
    except ImportError:
        return False
    app = QApplication.instance()
    if app is None:
        return False
    name = (app.platformName() or '').strip().lower()
    if not name:
        return False
    return name not in _PLATFORMS_WITHOUT_OPENGL_WIDGET
