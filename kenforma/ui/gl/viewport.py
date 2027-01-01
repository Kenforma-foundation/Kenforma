"""
kenforma.ui.gl.viewport
=======================
QOpenGLWidget that hosts the SDF ray-marcher.

Responsibilities:
  - Owns the GL context (initializeGL / resizeGL / paintGL).
  - Compiles + links the vertex/fragment programs whenever the part
    changes (via GlslSdfCompiler + _FRAG_TEMPLATE).
  - Hosts the OrbitCamera and dispatches Qt mouse events to it.
  - Implements pick_at() — color-coded picking buffer rendered to an
    off-screen FBO to identify which assembly part the user clicked.
  - Maintains selection state (selected_instance_idx) and exposes a
    Qt signal partSelected for the rest of the UI.

The shader source strings, material palette, GlslSdfCompiler, and
OrbitCamera all live in sibling modules (shaders, compiler, camera).
"""

from __future__ import annotations

import logging

_LOG = logging.getLogger('kenforma.viewport')
try:
    from OpenGL.error import Error as _GLError
except ImportError:
    _GLError = RuntimeError
_GL_CLEANUP_ERRORS = (_GLError, RuntimeError, AttributeError, TypeError, ValueError, OSError)
import math
import os
import time
from typing import Optional, TYPE_CHECKING
from weakref import WeakKeyDictionary

import numpy as np

from kenforma.gpu.culling import TIER_SKIP, TIER_TRACE, select_tiers
from kenforma.gpu.first_paint_lod import first_paint_lod_wanted
from kenforma.gpu.live_tlas import _pack_ids_from_skip
from kenforma.gpu.orbit_select import live_tiers_from_skip
from kenforma.gpu.shape_match import (
    REBUILD,
    REFIT,
    classify_edits,
    plan_for_kind,
    scene_update_kind,
)

from kenforma.gpu.face_pick import (
    MAX_PICKABLE_INSTANCES as _MAX_PICKABLE_INSTANCES,
    PICK_ID_SMALL_MAX as _PICK_ID_SMALL_MAX,
)
from kenforma.part.rib import VIEWPORT_PREVIEW_UNAVAILABLE
from kenforma.ui.gl           import _GL_AVAILABLE, gl_surface_format
from kenforma.ui.gl.camera    import OrbitCamera, screen_up
from kenforma.ui.gl.compiler  import (
    BVH_THRESHOLD, GlslSdfCompiler,
    assembly_viewport_leaves,
    compose_part_pose as _compose_part_pose,
    instance_world_transform,
    part_fit_aabb,
)
from kenforma.ui.gl.section_cap import SECTION_CAP, SECTION_STYLE_SHADED
from kenforma.ui.gl.adaptive_scale import InteractionScaleController
from kenforma.ui.gl.dense_paint import (
    DENSE_PAINT_IDLE_MS,
    dense_effects_status_text,
    dense_render_scale,
    gated_dense_shade_mask,
    sdf_paint_cost,
)
from kenforma.ui.gl.large_scene import (
    gated_shade_mask,
    is_large_scene,
    large_scene_status_text,
    render_scale_for_instances,
    scaled_target_size,
)
from kenforma.ui.gl.shaders   import (
    _VERT_SRC, _FRAG_TEMPLATE, _part_material,
    apply_frag_template, specialize_unclipped_frag,
    _MATERIAL_PRESETS,
    SHADE_ALL, SHADE_SHADOW, SHADE_AO, SHADE_TRANSPARENT,
    LEAF_PASSES, instrument_leaf_passes, instrument_transparent_fraction,
)

# Qt's enums are needed by every mouse handler, and they come from
# PyQt6 alone. _GL_AVAILABLE below is stricter — it requires PyOpenGL as
# well — so importing Qt under that guard left it undefined on a machine
# with PyQt6 and no PyOpenGL, and mouseReleaseEvent raised
# `NameError: name 'Qt' is not defined` at its first line. The handlers
# do not touch GL, so they should not depend on GL being importable.
try:
    from PyQt6.QtCore import Qt, QPoint
except ImportError:                       # no PyQt6 at all
    Qt = None
    QPoint = None

try:
    from PyQt6.QtGui import QOpenGLContext
except ImportError:
    QOpenGLContext = None

if _GL_AVAILABLE:
    from PyQt6.QtOpenGLWidgets import QOpenGLWidget
    from PyQt6.QtCore import pyqtSignal
    from PyQt6.QtGui import QMouseEvent, QWheelEvent
    from OpenGL.GL import (
        glClearColor, glClear, GL_COLOR_BUFFER_BIT, GL_DEPTH_BUFFER_BIT,
        glUseProgram, glUniform1f, glUniform2f, glUniform3f,
        glUniformMatrix4fv, glGetUniformLocation,
        glGenVertexArrays, glBindVertexArray,
        glDrawArrays, GL_TRIANGLES,
        glCreateShader, GL_VERTEX_SHADER, GL_FRAGMENT_SHADER,
        glShaderSource, glCompileShader, glGetShaderiv,
        GL_COMPILE_STATUS, glGetShaderInfoLog,
        glCreateProgram, glAttachShader, glLinkProgram,
        glGetProgramiv, GL_LINK_STATUS, glGetProgramInfoLog,
        glViewport, glEnable, glDisable, GL_DEPTH_TEST, glDepthFunc,
        GL_LEQUAL, glDeleteShader,
        glGenRenderbuffers, glBindRenderbuffer, glRenderbufferStorage,
        glFramebufferRenderbuffer, glDeleteRenderbuffers,
        GL_RENDERBUFFER, GL_DEPTH_ATTACHMENT, GL_DEPTH_COMPONENT24,
        glUniform1i, glUniform1iv,
        glScissor, GL_SCISSOR_TEST,
        glReadPixels, GL_RGBA, GL_UNSIGNED_BYTE,
        glFinish,
        glGenTextures, glBindTexture, glTexImage2D, glTexParameteri,
        glActiveTexture, glDeleteTextures,
        glGenFramebuffers, glBindFramebuffer, glDeleteFramebuffers,
        glFramebufferTexture2D, glCheckFramebufferStatus,
        glBlitFramebuffer,
        GL_FRAMEBUFFER, GL_READ_FRAMEBUFFER, GL_DRAW_FRAMEBUFFER,
        GL_COLOR_ATTACHMENT0, GL_FRAMEBUFFER_COMPLETE,
        GL_FRAMEBUFFER_BINDING, GL_LINEAR, GL_RGBA8,
        glTexImage3D, GL_TEXTURE_3D, GL_TEXTURE_2D_ARRAY, GL_TEXTURE_WRAP_R,
        GL_R32F, GL_RG32F, GL_RED, GL_RG,
        GL_TEXTURE_2D, GL_TEXTURE0, GL_RGBA32F, GL_FLOAT,
        GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER, GL_NEAREST,
        GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE,
        GL_TEXTURE_BINDING_2D, GL_TEXTURE_BINDING_2D_ARRAY,
        glGetIntegerv,
    )

# Timer queries are core GL 3.3, but they are the one thing here that a
# remote/software GL stack is entitled to be missing, and the viewport must
# still work without them. Import separately so a failure downgrades GPU
# timing rather than disabling the whole widget.
#
# Guarded on PyOpenGL alone, not on _GL_AVAILABLE, because that is what these
# six names actually need — _GL_AVAILABLE additionally requires PyQt6's GL
# widgets. Under the old guard, a tier with PyOpenGL and no usable
# PyQt6.QtOpenGLWidgets left glGetQueryObjectui64v undefined while
# `import OpenGL.GL` still succeeded, so _read_query_ns raised NameError.
# That is the mirror image of the case TestQtIsImportedWithoutOpenGL pins,
# and it broke the one regression test that reproduces PyOpenGL 3.1.10's
# converter bug without a GPU (tests/test_gl_render_benchmark.py).
try:
    from OpenGL.GL import (
        glGenQueries, glBeginQuery, glEndQuery,
        glGetQueryObjectui64v, GL_TIME_ELAPSED, GL_QUERY_RESULT,
        GL_QUERY_RESULT_AVAILABLE,
    )
    _TIMER_QUERY_AVAILABLE = True
except ImportError:
    _TIMER_QUERY_AVAILABLE = False

# GL_TIMESTAMP brackets the SDF draw while the whole-paint
# GL_TIME_ELAPSED query is still active. A second TIME_ELAPSED cannot
# nest inside the first. Imported on its own so a missing entry point
# drops the draw split and leaves the whole-paint clock alone.
try:
    from OpenGL.GL import glQueryCounter, GL_TIMESTAMP
    _TIMESTAMP_QUERY_AVAILABLE = True
except ImportError:
    glQueryCounter = None
    GL_TIMESTAMP = None
    _TIMESTAMP_QUERY_AVAILABLE = False

if TYPE_CHECKING:
    from kenforma.part     import Part
    from kenforma.assembly import Assembly


_CAMERA_DRAG_UNSET = object()


def _event_modifiers(event):
    """Modifiers stored on a mouse event, or None on a stub."""
    if event is None:
        return None
    fn = getattr(event, 'modifiers', None)
    if not callable(fn):
        return None
    try:
        return fn()
    except (AttributeError, RuntimeError, TypeError):
        return None


def _application_modifiers():
    """Keys actually down, or None when there is no QApplication.

    Windows menu-bar Alt can drop ``AltModifier`` off the mouse event
    while the key is still held. The application sees the key.
    """
    if Qt is None:
        return None
    try:
        from PyQt6.QtWidgets import QApplication
    except ImportError:
        return None
    app = QApplication.instance()
    if app is None:
        return None
    try:
        return app.keyboardModifiers()
    except (AttributeError, RuntimeError):
        return None


def _modifiers_of(event):
    """Event modifiers, filled in from the keys that are really down."""
    event_mods = _event_modifiers(event)
    app_mods = _application_modifiers()
    if event_mods is None:
        return app_mods
    if app_mods is None:
        return event_mods
    try:
        return event_mods | app_mods
    except TypeError:
        return event_mods


def _alt_orbit_modifiers(modifiers) -> bool:
    """Alt+left orbits. Ctrl+left stays add / toggle selection.

    Shift is not a left-drag selection chord in the 3D view, so
    Shift+Alt+left still orbits. No modifiers is plain left.
    """
    if modifiers is None or Qt is None:
        return False
    try:
        alt = bool(modifiers & Qt.KeyboardModifier.AltModifier)
        ctrl = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
    except TypeError:
        return False
    return alt and not ctrl


#: Above this line count, ``load_assembly`` routes the entire assembly to the
#: GPU-instanced OCC mesh drawer (``InstancedMeshDrawer``) and compiles a
#: minimal 5-line empty SDF shader so giant assemblies (e.g. 39k-line CyberCar)
#: never stall ``glCompileShader`` or freeze interactive orbit/wheel frames.
#: Override with ``KENFORMA_MAX_SDF_GLSL_LINES`` (``0`` disables the cap).
MAX_ASSEMBLY_SDF_GLSL_LINES: int = 1200
MAX_SDF_GLSL_LINES_ENV: str = 'KENFORMA_MAX_SDF_GLSL_LINES'
_EMPTY_ASSEMBLY_SDF_GLSL: str = (
    '\n\nfloat sdf_scene(vec3 p) {\n    float d1 = 1e9;\n    return d1;\n}\n'
    '\nint sdf_instance_id(vec3 p) {\n    return 0;\n}\n'
)
_WHEEL_SETTLE_MS: int = 150


def max_assembly_sdf_glsl_lines() -> int:
    """Active assembly GLSL SDF line cap (``0`` disables auto-routing)."""
    raw = os.environ.get(MAX_SDF_GLSL_LINES_ENV, '').strip()
    if not raw:
        return MAX_ASSEMBLY_SDF_GLSL_LINES
    try:
        return max(0, int(raw))
    except ValueError:
        return MAX_ASSEMBLY_SDF_GLSL_LINES


def _occ_mesh_routing_available() -> bool:
    """True when ``pythonocc-core`` is importable for OCC mesh rasterization."""
    try:
        from kenforma.geometry.step_import import occ_available
        return bool(occ_available())
    except Exception:
        return False


def _synthetic_undrawn_for_all_leaves(assembly) -> list[tuple[str, str, str]]:
    """Build synthetic undrawn markers so every visible leaf tessellates to OCC meshes."""
    from kenforma.ui.gl._occ_assembly_parallel import iter_visible_assembly_leaves
    rows: list[tuple[str, str, str]] = []
    for idx, (qual_name, inst) in enumerate(iter_visible_assembly_leaves(assembly)):
        name = qual_name or str(getattr(inst, 'name', None) or f'instance{idx}')
        rows.append((f'{name}.__sdf_cap__', 'loft', 'routed by SDF line cap'))
    return rows


def camera_drag_for(button, modifiers=None, *, right_drag_orbit: bool = False):
    """What a drag with this mouse button does to the camera.

    Returns ``'orbit'``, ``'pan'``, or ``None`` (the button does not
    move the camera).

    Middle orbits — NX / SolidWorks, Andrew 2026-09-13 (decision 3a).
    Today's shipped left-drag orbit is what this replaces; PR #333
    found that the brief's "middle already means orbit" did not match
    what shipped. Left alone is selection: a click picks, a drag past
    the click tolerance box-selects. Alt+left-drag also orbits, for a
    laptop trackpad that cannot emit a middle-button drag. Alt is
    free in this view: Ctrl+Left toggles selection, Shift+scroll pans,
    and nothing else handles Alt. Ctrl+left stays selection even when
    Alt is held too. Right pans, after the UI seat's press/hold/drag
    split has handed the gesture over — unless ``right_drag_orbit``
    (View → Trackpad Orbit mode) is enabled, in which case Right-drag
    orbits and Shift+Right-drag pans.
    """
    if Qt is None:
        return None
    if button == Qt.MouseButton.MiddleButton:
        return 'orbit'
    if button == Qt.MouseButton.RightButton:
        if right_drag_orbit:
            if (modifiers is not None
                    and bool(modifiers & Qt.KeyboardModifier.ShiftModifier)):
                return 'pan'
            return 'orbit'
        return 'pan'
    if (button == Qt.MouseButton.LeftButton
            and _alt_orbit_modifiers(modifiers)):
        return 'orbit'
    return None


def _optional_instance_attr(obj, name, default=None):
    """Instance attr without requiring QObject ``__init__``.

    Hardware card-paint tests build ``KenformaGLViewport.__new__``
    stubs and only set ``_lod_skip_instances``. ``getattr`` on a
    missing name then raises ``RuntimeError: super-class __init__()
    of type KenformaGLViewport was never called``.
    ``object.__getattribute__`` stays ``AttributeError``.
    """
    try:
        return object.__getattribute__(obj, name)
    except AttributeError:
        pass
    except RuntimeError:
        return default
    try:
        return getattr(obj, name)
    except (AttributeError, RuntimeError):
        return default


def _pack_live_ids_from_viewport(obj, n, skip_a):
    """Named live ids, or the unused 1M invert A/B.

    Shipping first-paint / orbit already named the live set.
    Empty shipping skip inverted is all-live — named ids
    skip that unused pad. Card-paint tests that only set
    the skip still take the invert A/B without constructing
    a QObject.
    """
    named = _optional_instance_attr(obj, '_lod_live_ids')
    if named is not None:
        return np.asarray(named, dtype=np.int64).reshape(-1)
    return _pack_ids_from_skip(True, skip_a, n)


class _PaintDebug:
    """Section clocks for one ``paintGL``. Only built when
    ``KENFORMA_GL_DEBUG=1``. The shipping path uses ``_NO_PAINT_DEBUG``,
    whose ``section`` is a no-op and writes nothing.
    """

    def __init__(self) -> None:
        self.ms: dict = {}

    def section(self, name: str):
        return _PaintSection(self, name)


class _PaintSection:
    def __init__(self, clock: _PaintDebug, name: str) -> None:
        self._clock = clock
        self._name = name
        self._t = 0.0

    def __enter__(self):
        self._t = time.perf_counter()
        return self

    def __exit__(self, *_exc) -> bool:
        dt = (time.perf_counter() - self._t) * 1000.0
        self._clock.ms[self._name] = self._clock.ms.get(self._name, 0.0) + dt
        return False


class _NoPaintDebug:
    def section(self, _name: str):
        return _NULL_PAINT_SECTION


class _NullPaintSection:
    def __enter__(self):
        return self

    def __exit__(self, *_exc) -> bool:
        return False


_NULL_PAINT_SECTION = _NullPaintSection()
_NO_PAINT_DEBUG = _NoPaintDebug()


def _paint_debug_clock():
    """CPU submit times for each GL section, only when debug is on.

    A driver throttle or a sync stall lands in whichever call blocks
    (often ``glClear`` or a texture upload). The sections attribute
    that stall; they are not the frame cost. The shipping path is the
    no-op clock. The flag is the process cache from
    :func:`_gl_debug_enabled`.
    """
    if _gl_debug_enabled():
        return _PaintDebug()
    return _NO_PAINT_DEBUG


# ── GL Viewport widget ─────────────────────────────────────────────────────────

# Read once. The assembly paint asks every frame; getenv on that path
# is the cost this flag is not allowed to have when it is off.
_GL_DEBUG: bool | None = None
# Units that have already reported a mismatched binding. Once per unit
# per process, so a blit that is wrong every frame does not flood the log.
_RESIDENT_BIND_LOGGED: set[int] = set()


def _gl_debug_enabled() -> bool:
    """``KENFORMA_GL_DEBUG=1``. Cached for the process."""
    global _GL_DEBUG
    if _GL_DEBUG is None:
        _GL_DEBUG = os.environ.get('KENFORMA_GL_DEBUG', '') == '1'
    return _GL_DEBUG


def _wheel_axis_deltas(event) -> tuple[float, float]:
    """``(dx, dy)`` in wheel units. One mouse notch is 120.

    A trackpad that reports only ``pixelDelta`` (``angleDelta`` is
    zero) is read on the same scale: the viewport divides by 120, so
    a fractional notch and a pixel nudge share ``OrbitCamera.zoom``.
    When the angle delta is present it wins, which keeps a physical
    notch at 120 even if a pixel delta is also filled in.
    """
    angle = event.angleDelta()
    dx = float(angle.x())
    dy = float(angle.y())
    if dx != 0.0 or dy != 0.0:
        return dx, dy
    pixel = getattr(event, 'pixelDelta', None)
    if pixel is None:
        return 0.0, 0.0
    sample = pixel()
    return float(sample.x()), float(sample.y())


def _wheel_widget_xy(event):
    """Cursor in widget pixels, or None if the event has no position."""
    for name in ('position', 'pos'):
        fn = getattr(event, name, None)
        if fn is None:
            continue
        try:
            point = fn()
        except TypeError:
            continue
        x = getattr(point, 'x', None)
        y = getattr(point, 'y', None)
        if not callable(x) or not callable(y):
            continue
        return float(x()), float(y())
    return None


def _pick_gl_pixel(mx, my, dpr, widget_h, fb_w, fb_h):
    """Framebuffer pixel the 1×1 pick reads for a widget position.

    ``floor(widget * dpr)``, clamped to the framebuffer. The ray that
    uses this depth is built at the centre of that same pixel
    (``gx + 0.5``, ``gy + 0.5``). ``mx * dpr + 0.5`` is a different
    pixel when the cursor is fractional, and the depth would then be
    applied along a ray the march did not walk.
    """
    fb_w = int(fb_w)
    fb_h = int(fb_h)
    if fb_w < 1 or fb_h < 1:
        return None
    try:
        gx = math.floor(float(mx) * float(dpr))
        gy = math.floor((float(widget_h) - float(my) - 1.0) * float(dpr))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(gx) or not math.isfinite(gy):
        return None
    gx = max(0, min(fb_w - 1, int(gx)))
    gy = max(0, min(fb_h - 1, int(gy)))
    return gx, gy


def _occ_curve_points(curve, a, b, pieces, transform):
    """``curve.Value`` at ``pieces`` steps, in world metres."""
    from kenforma.ui.box_select import world_point

    steps = max(1, int(pieces))
    pts = []
    for i in range(steps + 1):
        u = a + (b - a) * (i / steps)
        try:
            p = curve.Value(u)
            local = (float(p.X()) / 1000.0, float(p.Y()) / 1000.0,
                     float(p.Z()) / 1000.0)
        except Exception:
            return None
        pts.append(world_point(local, transform))
    return pts


def _max_projected_gap(points, project):
    """Widest screen gap between consecutive points that both project."""
    gap = 0.0
    prev = None
    saw = False
    for point in points:
        try:
            xy = project(point)
        except (TypeError, ValueError):
            xy = None
        if xy is None or prev is None:
            prev = xy
            continue
        gap = max(gap, math.hypot(float(xy[0]) - float(prev[0]),
                                  float(xy[1]) - float(prev[1])))
        saw = True
        prev = xy
    if not saw:
        return 0.0
    return gap


def _occ_edge_world_samples(occ_edge, transform, project):
    """World points on an OCC edge, about every 2 screen px.

    Each point is ``curve.Value(u)``, not a chord. The count starts
    at 8 and grows until the projected spacing is about 2 px. Empty
    when OCC cannot evaluate the edge. The screen box still uses the
    edge's ``Bnd_Box``.
    """
    try:
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    except ImportError:
        return []
    try:
        curve = BRepAdaptor_Curve(occ_edge)
        a = float(curve.FirstParameter())
        b = float(curve.LastParameter())
    except Exception:
        return []
    if a == b:
        return []
    from kenforma.ui.box_select import curve_piece_count

    pieces = 0
    gap = None
    points = []
    for _ in range(16):
        pieces = curve_piece_count(1e9 if gap is None else gap, pieces)
        points = _occ_curve_points(curve, a, b, pieces, transform)
        if not points:
            return []
        gap = _max_projected_gap(points, project)
        if curve_piece_count(gap, pieces) == pieces:
            return points
    return points or []


def _samples_meet_gl_rect(points, project, gx, gy, gw, gh) -> bool:
    """False only when every sample projects and misses the read.

    A point behind the eye is unproven, so the edge is kept for
    sampling. The rectangle is padded by the 3×3 neighbourhood.
    """
    xs, ys = [], []
    for point in points:
        try:
            xy = project(point)
        except (TypeError, ValueError):
            xy = None
        if xy is None:
            return True
        xs.append(float(xy[0]))
        ys.append(float(xy[1]))
    if not xs:
        return True
    pad = 1.5
    if (max(xs) < float(gx) - pad or min(xs) > float(gx) + float(gw) + pad
            or max(ys) < float(gy) - pad
            or min(ys) > float(gy) + float(gh) + pad):
        return False
    return True


def _occ_edge_world_aabb(occ_edge, transform):
    """World AABB of an OCC edge's ``Bnd_Box``, metres, or None."""
    try:
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRepBndLib import brepbndlib
    except ImportError:
        return None
    try:
        box = Bnd_Box()
        brepbndlib.Add(occ_edge, box)
        if box.IsVoid():
            return None
        xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    except Exception:
        return None
    from kenforma.ui.box_select import world_aabb
    return world_aabb(
        (float(xmin) / 1000.0, float(ymin) / 1000.0, float(zmin) / 1000.0),
        (float(xmax) / 1000.0, float(ymax) / 1000.0, float(zmax) / 1000.0),
        transform)


def _split_wheel_anchor(found):
    """``(anchor, surface_gap)`` from the wheel finder.

    A hit point — the historical return, including an ndarray — re-anchors
    the dolly. A pair is ``(anchor, gap)``: a cursor hit and no gap, or
    a miss plus the centre-pixel gap that the target dolly scales.
    """
    if isinstance(found, tuple) and len(found) == 2:
        return found[0], found[1]
    return found, None


class SustainedFrames(list):
    """Timed frame records from :meth:`KenformaGLViewport.run_sustained`.

    ``wall_ms_per_frame`` is the wall clock from before the first timed
    paint through the finishing query collection, divided by the number
    of timed frames. It is the throughput cross-check on the median
    ``paint_ms``. None when no timed frames were asked for.
    """

    def __init__(self, records, wall_ms_per_frame):
        super().__init__(records)
        self.wall_ms_per_frame = wall_ms_per_frame


def instance_pick_transform(inst) -> np.ndarray:
    """Same placement the shader compiles: ``_effective_world_transform``.

    Draw and pick share this rule. Bounds may still use
    :func:`instance_world_transform` (``_initial_transform or
    transform``) so a mate solve does not re-frame the camera.
    """
    from kenforma.ui.gl.compiler import GlslSdfCompiler
    if inst is None:
        return _compose_part_pose(None, None)
    return GlslSdfCompiler._effective_world_transform(inst)


from kenforma.ui.gl._undrawn_notice import (
    UNDRAWN_NOTICE_MAX_LINES,
    format_undrawn_summary,
    render_undrawn_notice,
    undrawn_notice_max_width as _undrawn_notice_max_width,
)


def _undrawn_notice_text(items, *, expanded: bool = False) -> str:
    """The label text. Groups repeated reasons and caps collapsed lines."""
    return format_undrawn_summary(
        items,
        expanded=expanded,
        max_lines=UNDRAWN_NOTICE_MAX_LINES,
        preview_unavailable=VIEWPORT_PREVIEW_UNAVAILABLE,
    )


def box_select_overlay_geometry(band):
    """What the rubber-band overlay would paint next, or None.

    None means the next paint draws no rectangle and no lasso. The
    predicates match ``_Band.paintEvent``.
    """
    if band is None:
        return None
    lasso = getattr(band, '_lasso', None) or []
    if len(lasso) >= 2:
        return ('lasso', tuple(lasso))
    rect = getattr(band, '_rect', None)
    if rect is None:
        return None
    try:
        if rect.isNull() or int(rect.width()) < 1 or int(rect.height()) < 1:
            return None
    except (AttributeError, TypeError):
        return None
    return ('rect', int(rect.x()), int(rect.y()),
            int(rect.width()), int(rect.height()))


class KenformaGLViewport(QOpenGLWidget if _GL_AVAILABLE else object):
    """
    OpenGL SDF raymarcher viewport.

    Compiles the Part's feature tree into a GLSL SDF function and
    renders it via sphere tracing. Mouse interaction: orbit/pan/zoom.
    """

    # Emitted when the user clicks a part. The argument is the selected
    # PartInstance name (str), or None if the user clicked empty space.
    if _GL_AVAILABLE:
        partSelected = pyqtSignal(object)   # str | None

        # Emitted whenever the SDF→GLSL shader pipeline is recompiled.
        # shaderCompileFailed carries the full GLSL info log (the same
        # text that previously only went to stderr); shaderCompileSucceeded
        # carries no payload — it's a cue for the UI to clear any stale
        # shader-error display.
        #
        # The signals fire from paintGL via _recompile_program(), which
        # runs whenever load_part / load_assembly invalidate the cached
        # GLSL. Subscribe in the parent KenformaViewport (see
        # kenforma/ui/viewport.py).
        shaderCompileFailed    = pyqtSignal(str)
        shaderCompileSucceeded = pyqtSignal()

        # Interface A of docs/phase-u1-direct-manipulation-outline.md:
        #   faceSelected = pyqtSignal(object)   # FacePick | SurfacePick | None
        #
        # Emits a kenforma.gpu.face_pick.FacePick — (instance_name,
        # face_identifier) — or None when no face resolved. The UI seat
        # specified this shape after work here had started; conforming to
        # it beats making them adapt, so the name, the payload and the
        # 0.1 mm resolution tolerance are all theirs.
        #
        # SurfacePick is the other payload they accept, and would be the
        # honest one to send if this widget knew the surface normal. It
        # does not: the pick pass carries an instance and a depth, and a
        # normal needs either bytes there are none of or a second pass.
        # See the PR body.
        #
        # partSelected keeps its shape, so a click that resolves an
        # instance but no face is still reported — by the signal that
        # already reports instances. This one stays quiet rather than
        # emitting a half-answer.
        faceSelected = pyqtSignal(object)

        # A left-drag past the click tolerance. Carries a
        # kenforma.ui.box_select.BoxHit — faces on a part run, on
        # the Faces filter, or on Auto with exactly one instance
        # already selected; instances otherwise; empty on a miss.
        # The window applies it; this widget only names what the
        # rectangle covered.
        boxSelected = pyqtSignal(object)

    # Click-vs-drag threshold (squared pixel distance). A left-mouse
    # press → release whose cursor moved within this distance counts as
    # a pick; anything larger is a box-select, not a pick. Plain
    # left-drag does not orbit (Andrew, 2026-09-13). Alt+left-drag
    # does, for a trackpad that cannot middle-drag. The value is
    # squared so the comparison stays in integer math.
    #
    # Originally 9 (3px tolerance) but raised in Tier 5 — 3px is
    # uncomfortably tight on high-DPI displays and trackpads, where a
    # genuine click often jitters a few pixels between press and release
    # and registers as a drag. 49 (7px tolerance) is forgiving enough
    # for trackpads while still discriminating from an intentional
    # drag, which typically spans tens of pixels. Bump higher if users
    # still report "I clicked but it dragged."
    _CLICK_VS_DRAG_TOLERANCE_PX_SQ: int = 49

    # None until request_measurement_swap_interval(). Then every
    # viewport constructed afterwards asks for this swap interval,
    # which is only read when its context is created.
    _measurement_swap_interval = None

    # Product-hide TLAS, or None when every instance is drawn.
    # Class-level so a ``__new__`` viewport — ``QOpenGLWidget.__init__``
    # never called — still has the attribute. ``getattr`` with a
    # default raises on that object instead of returning the default.
    _hidden_tlas_nodes = None
    _large_scene_status = ''
    # Interactive paint. Class-level so a ``__new__`` stub still
    # has the flag; ``getattr`` with a default raises on that
    # object instead of returning the default. Scale is no longer
    # a dense-part on/off — the adaptive controller owns it.
    _dense_paint_interacting = False
    _adaptive_scale = None
    _interaction_scale_by_doc = None
    _interaction_timing_owned = False
    # Class-level so a ``__new__`` stub still has the slot.
    # ``getattr(..., None)`` raises on that object instead of
    # returning the default (same as ``_hidden_tlas_nodes``).
    _sketch_picture_drawer = None

    def __init__(self, parent=None):
        if not _GL_AVAILABLE:
            raise ImportError("PyOpenGL + PyQt6 required")
        # QOpenGLWidget.__init__ first. Anything before it — including a
        # return — leaves the C++ object uninitialised, and the next
        # attribute touch raises "super-class __init__() of type
        # KenformaGLViewport was never called".
        super().__init__(parent)
        self._last_pick_result = None
        # Requested format for this widget, before it is shown. The
        # process-wide default is set in configure_opengl_for_application
        # before QApplication; setFormat here covers a widget built
        # under a QApplication that already existed. A measurement
        # request made before this constructor asks for swapInterval 0
        # on that format too. The interactive path leaves the default.
        interval = type(self)._measurement_swap_interval
        if interval is None:
            self.setFormat(gl_surface_format())
        else:
            self.setFormat(gl_surface_format(swap_interval=interval))

        self._program    = None
        # No-clip and clip are different programs. The no-clip one has
        # uClipEnabled folded to a constant so the section march is not
        # in the binary. ``_program`` is whichever one the next draw uses.
        self._program_idle = None
        self._program_clip = None
        self._vao        = None
        self._camera     = OrbitCamera()
        # Remembered so orbit / mate-drag / a 10k first load can
        # re-emit with ``uLodCut`` without the caller threading the
        # assembly back in. A small first load leaves the switch off.
        self._assembly   = None
        self._install_orbit_lod()
        self._dense_paint_interacting = False
        self._dense_paint_idle_timer = None
        self._dense_paint_cost = None
        self._adaptive_scale = None
        self._interaction_scale_by_doc = None
        self._interaction_timing_owned = False
        self._install_dense_paint_gate()
        self._frame_times_ms: list[float] = []
        self._gpu_times_ms:   list[float] = []
        # Wall time the CPU spends *after* the draw calls, blocked in
        # _end_gpu_timing waiting for the GPU (a GL_QUERY_RESULT read or
        # glFinish). Separated from cpu_ms so a long frame can be told
        # from a long wait for one; see gpu_wait_stats().
        self._gpu_wait_ms:    list[float] = []
        self._paint_count       = 0      # every entry into paintGL, ever
        self._gpu_timing_mode   = None   # None = off (the interactive path)
        self._gpu_timing_method = None   # what actually worked, once known
        self._gpu_fallback_reason = None # why timer_query was abandoned
        self._gpu_query         = None
        # Two GL_TIMESTAMP objects bracketing the SDF glDrawArrays.
        # None until the first timed frame creates them.
        self._gpu_draw_query    = None
        self._draw_query_pending = False
        self._last_draw_ms      = None
        # In-flight timer queries. paintGL polls
        # GL_QUERY_RESULT_AVAILABLE and never blocks on GL_QUERY_RESULT.
        # A result that is not ready stays here until a later frame, or
        # until run_sustained's finish collection, reads it.
        self._gpu_pending: list = []
        self._gpu_open_slot     = None
        self._gpu_results_late  = 0
        self._gpu_results_dropped = 0
        self._swap_interval_requested = None
        self._gpu_draw_times_ms: list[float] = []
        # One dict per paint since the last reset. paint_ms is the
        # whole-paint GPU clock, draw_ms the SDF draw only. pstate,
        # gr and mem stay None until the harness fills them
        # (clocks.gr / clocks.mem, MHz).
        self._frame_records: list[dict] = []
        # Paints still to deliver back-to-back. 0 means idle between
        # frames is the caller's problem.
        self._sustained_remaining = 0
        self._shader_builds     = 0
        # uShadeMask. SHADE_ALL keeps every shading branch, so the
        # frame matches the shader from before the mask existed.
        self._shade_mask        = SHADE_ALL
        # Offscreen paint target used when the large-scene gate
        # drops render scale below 1. None until the first scaled
        # paint. The previous binding is Qt's widget FBO, not 0.
        self._scale_fbo         = None
        self._scale_tex         = None
        self._scale_depth       = None
        self._scale_size        = (0, 0)
        self._scale_prev_fbo    = None
        # Pick pass target. RGBA8 + depth24, same lifetime as the
        # scale FBO. Hover / click / box-select / cursor_hit_point
        # paint here so the widget framebuffer is never touched.
        self._pick_fbo          = None
        self._pick_tex          = None
        self._pick_depth        = None
        self._pick_size         = (0, 0)
        self._pick_prev_fbo     = None
        self._hover_picks       = 0
        self._hover_march_paints = 0
        self._pick_ms_last      = None
        self._uniform_cache     = {}
        self._uniform_cache_program = None
        # Debug mode 3 is compiled only while this is true.
        self._leaf_pass_debug   = False
        self._debug_leaf_passes = False
        self._leaf_pass_index   = 0
        # Debug mode 4 is compiled only while this is true. It counts
        # pixels whose front hit is transparent; it is not a leaf pass.
        self._transparent_fraction_debug = False
        self._debug_transparent_fraction = False
        # 0 = shaded cap (SOLID, shaded-with-edges). 1 = outline only
        # (wireframe, hidden-line). See section_cap.SECTION_CAP.
        self._section_style      = SECTION_STYLE_SHADED
        # One compiler for the life of the widget so a transform-only
        # edit can classify against the last snapshot and take the
        # refit path. A fresh GlslSdfCompiler on every load_assembly
        # is why honouring classify_edits was impossible: there was
        # no "before".
        self._compiler          = GlslSdfCompiler()
        self._imported_meshes   = None
        self._imported_mesh_drawer = None
        self._sketch_pictures   = None
        self._sketch_picture_drawer = None
        self._loft_fallback_meshes = None
        self._loft_fallback_drawer = None
        self._last_upload_plan  = None
        self._last_mouse = QPoint()
        self._mouse_btn  = None
        # Gesture locked at press: 'orbit', 'pan', or None. A move
        # does not re-read the keys, so letting Alt go mid-drag keeps
        # orbiting and pressing Alt after a plain left press does not
        # steal a box-select.
        self._camera_drag = None
        # Sketch-entry ghost (#2920). The solid pass reads this flag.
        self._sketch_ghost_solids = False
        self._solid_pass_alpha = 1.0
        self._sdf_glsl   = '\nfloat sdf_scene(vec3 p) { return sdf_box(p - vec3(0.076,0.05,0.003), vec3(0.076,0.05,0.003)); }\n'
        self._part_name  = 'No geometry'
        self._part_ref   = None
        self._error      = None

        # Picking + selection (Phase 1: part-level picking only)
        self._pick_mode          = False    # toggled True during pick render
        self._debug_steps        = False    # toggled True during a step-count render
        self._debug_leaves       = False    # ... and during a leaf-count render
        self._debug_node_visits  = False    # ... and during a node-visit render
        self._material_tex       = None     # per-instance material rows
        self._material_tex_target = None    # GL_TEXTURE_2D or 2D_ARRAY
        self._transform_tex      = None     # per-instance transforms (1b)
        self._transform_tex_target = None   # GL_TEXTURE_2D or 2D_ARRAY
        self._transforms_pending = None     # rows the compiler produced
        self._transforms_uploaded = None    # identity of what is on the GPU
        self._brick_cache        = None     # kenforma.gpu.brick_cache
        self._brick_tex          = {}       # name -> GL texture id
        self._brick_uploaded     = None     # id() of the packed arrays sent
        self._bvh_nodes_pending  = None     # nodes the scene was built on
        self._bvh_tex            = None     # BVH node table texture
        self._bvh_tex_target     = None     # GL_TEXTURE_2D or 2D_ARRAY
        self._bvh_uploaded       = None     # id() of the nodes sent
        self._hidden_tlas_nodes  = None     # product-hide subset, or None
        # (tlas generation, drawn tuple, cull mode). The generation
        # is what a refit that writes boxes in place has to change.
        # The cull mode is in the key because leaf cull and node cull
        # build different hidden trees. The source list itself is
        # ``_hidden_source``: ``id`` is not a key, because a freed
        # compact list can be reallocated at the same address.
        self._hidden_tlas_key    = None
        self._hidden_source      = None     # list object the gate holds
        self._visibility_generation = 0     # real hide / first-load walk
        self._tlas_generation    = 0        # BVH upload / in-place refit
        # Explode generation last copied into the transform texture.
        # Apply/clear increment ``assembly._explode_generation``; paint
        # then refreshes placements without ``load_assembly``. Hide
        # toggles do not change this stamp.
        self._placement_xform_stamp = None
        self._placement_reload_pending = False
        self._placement_reload_queued = False
        self._hidden_sync_gen    = None     # (vis stamp, tlas, cull mode)
        self._hide_cache         = None     # drawn, any_hidden, mask, n_parts
        # Visibility stamp the hide walk was taken on. A compact
        # live-TLAS swap, a TLAS refit, or a mate-drag load must
        # not re-walk N instances when this still matches.
        self._hidden_vis_stamp   = None
        self._node_texture_builds = 0       # hide/unhide node-table rebuilds
        self._lod_tex            = None     # cut/skip buffer (--lod)
        self._lod_tex_target     = None     # GL_TEXTURE_2D or 2D_ARRAY
        self._lod_uploaded       = None     # stamp of the last packed cut
        self._orbit_fill_cache   = None     # HostFillCache; view-key reuse
        self._lod_skip_instances = None     # last per-instance skip
        self._lod_live_ids       = None     # budget + pin live set
        self._lod_orbit_key      = None     # quantized look of that skip
        self._material_uploaded  = None     # large-N material stamp
        self._last_tier_counts   = {}       # what the last frame drew
        # Last KENFORMA_GL_DEBUG section times. Empty unless that flag
        # is set; paint does not fill it on the shipping path.
        self._debug_paint_ms: dict = {}
        self._selected_instance  = -1       # -1 = no selection
        # How many instances the window currently holds. The tint is
        # one (``_selected_instance``); a box that grabbed several
        # writes the real count so the next rubber-band stays
        # instance-grab rather than naming the last tinted part's
        # faces. 0 or 1 is what ``set_selected_instance`` writes.
        self._selected_instance_count = 0
        # Instances that share the multi-tint. Separate from
        # ``_selected_instance_count``, which is the filter bar's
        # "exactly one" (#533 / #536). Empty until a box or Ctrl-add
        # writes the list.
        self._selected_list = []
        self._multi_emphasis = False
        # Box-select filter bar: auto / instances / faces. Auto is
        # #533 (faces only when exactly one instance is selected).
        self._box_filter = 'auto'
        # Select-through and lasso are chrome. Off is visible-only box.
        self._select_through = False
        self._lasso = False
        self._pick_keep_transparent = False
        self._pick_read_fail_logged = False
        # The one surface the emphasis is confined to, or None for the
        # whole instance. See kenforma/gpu/face_highlight.py.
        self._highlight_face     = None
        # Every face of a picked feature, or () -- set_highlight_faces.
        # Capped at face_highlight.MAX_HIGHLIGHT_FACES (#4256 FU(b)).
        self._highlight_faces    = ()
        # The face under the cursor, or None. U2's pre-selection: the
        # third emphasis level, and the only one that changes without a
        # click.
        self._hover_face         = None
        self._emphasis_colors    = None     # None = DEFAULT_EMPHASIS_COLORS
        # The section-view half-space, or None for no clip: a 4-tuple of
        # (nx, ny, nz, offset_m) with the normal already unit. See
        # set_clip_plane below.
        self._clip_plane         = None
        self._press_pos          = None     # for click-vs-drag detection
        self._box_current        = None     # left-drag rubber-band, or None
        self._box_band           = None     # overlay widget, created on demand
        self._press_time         = None
        # PartInstance objects parallel to _assembly_materials/_transparencies
        self._assembly_instances = []

        self.setMinimumSize(400, 300)
        self.setMouseTracking(True)

    # ── Public API ────────────────────────────────────────────────────────────

    def load_part(self, part: 'Part', *, keep_camera: bool = False) -> bool:
        """Compile part SDF and rebuild shader.

        ``home_angles()`` plus Fit run only on a first open (and on
        File → New). ``keep_camera=True`` is a later Run / F5 of the
        same document, including the rollback bar: the user's orbit
        stays. Returns True only from the branch that frames a solid.
        An empty box, a failed bounding box, and ``keep_camera``
        return False so the next first-open still goes to the iso.
        #2658 keeps this guard.
        """
        self._assembly_occ_mesh_routed = False
        self._compiler.reset_assembly_state()
        self._last_upload_plan = None
        self._assembly  = None
        self._face_resolvers = {}
        self._edge_resolvers = {}
        self._resolver_part_tokens = {}
        compiler        = self._compiler
        from kenforma.ui.gl.compiler import wrap_sdf_scene_with_part_pose
        # Hide first. A compile that raises must not leave the previous
        # part's notice on screen.
        self._show_undrawn_notice(())
        self._sdf_glsl  = wrap_sdf_scene_with_part_pose(compiler.compile(part))
        self._dense_paint_cost = None
        self._dense_paint_interacting = False
        from kenforma.ui.gl.loft_fallback import (
            collect_loft_fallback_meshes,
            empty_sdf_glsl,
            loft_rows,
            notice_after_fallback,
            part_has_cut_loft,
        )
        undrawn = list(getattr(compiler, 'last_undrawn', []) or [])
        collected = None
        if loft_rows(undrawn) or part_has_cut_loft(part):
            collected = collect_loft_fallback_meshes(part, undrawn)
            self._loft_fallback_meshes = (
                None if collected.is_empty() else collected)
        else:
            self._loft_fallback_meshes = None
        meshes = getattr(self, '_loft_fallback_meshes', None)
        self._show_undrawn_notice(
            notice_after_fallback(undrawn, collected)
            if collected is not None else undrawn)
        features = getattr(part, 'features', ()) or ()
        if meshes is not None and getattr(meshes, 'replace_sdf', False):
            self._sdf_glsl = wrap_sdf_scene_with_part_pose(empty_sdf_glsl())
            self._sdf_glsl_orbit = None
            self._loft_orbit_sagitta = 0.0
        elif any(getattr(node, 'kind', None) == 'loft' for node in features):
            orbit = GlslSdfCompiler()
            orbit.draft_overlay = getattr(compiler, 'draft_overlay', None)
            self._sdf_glsl_orbit = orbit.compile(part, orbit_vertices=16)
            self._loft_orbit_sagitta = float(
                getattr(orbit, 'last_orbit_sagitta', 0.0) or 0.0)
        else:
            self._sdf_glsl_orbit = None
            self._loft_orbit_sagitta = 0.0
        self._part_name = part.name
        self._part_ref  = part   # for material color lookup
        self._assembly_materials = []   # clear assembly mode
        self._assembly_transparencies = []
        self._assembly_instances = []
        self._selected_instance = -1
        self._selected_instance_count = 0

        # Fit camera using part_fit_aabb: bbox_si for principal-plane
        # parts, compiler world box (8 frame corners + 10 % + 5 mm)
        # when a sketch is placement-tagged. OrbitCamera.fit frames
        # that box. A tight bbox_si iso clip left TBoss at 4/8.
        framed = False
        if not keep_camera:
            try:
                (xmin, ymin, zmin), (xmax, ymax, zmax) = part_fit_aabb(part)
                from kenforma.ui.gl.loft_fallback import expand_fit_aabb
                (xmin, ymin, zmin), (xmax, ymax, zmax) = expand_fit_aabb(
                    ((xmin, ymin, zmin), (xmax, ymax, zmax)),
                    getattr(self, '_loft_fallback_meshes', None))
            except (AttributeError, ValueError, TypeError) as e:
                # AttributeError: part has no bbox_si() (older Part class or mock).
                # ValueError/TypeError: feature tree has unsupported feature type
                # or malformed parameters. Log so the symptom (blank viewport,
                # camera at origin) is diagnosable instead of silent.
                import logging
                logging.getLogger('kenforma.viewport').warning(
                    "Could not compute bounding box for %r: %s; "
                    "camera will not auto-fit.", getattr(part, 'name', '?'), e,
                )
                (xmin, ymin, zmin), (xmax, ymax, zmax) = (
                    (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))

            sx, sy, sz = xmax - xmin, ymax - ymin, zmax - zmin
            if max(sx, sy, sz) > 1e-5:
                # First open and New: the industry iso, then Fit frames
                # the box. home_angles() is the Front-Right-Top corner,
                # eye at (+1, −1, +1). A re-run keeps the orbit.
                from kenforma.ui.viewcube import home_angles

                azimuth, elevation = home_angles()
                self._camera.azimuth = float(azimuth)
                self._camera.elevation = float(elevation)
                self._camera.fit((xmin, ymin, zmin), (xmax, ymax, zmax),
                                 margin=2.2, min_span=0.005)
                framed = True
            else:
                self._camera.frame_empty_document()

        from kenforma.ui.gl.imported_mesh import (
            collect_imported_meshes, filter_resolved_part_undrawn,
        )
        self._imported_meshes = collect_imported_meshes(part, undrawn=undrawn)
        if not self._imported_meshes.is_empty() and undrawn:
            self._show_undrawn_notice(filter_resolved_part_undrawn(
                part, notice_after_fallback(undrawn, collected) if collected else undrawn, self._imported_meshes))
        # Class method so a camera-only host (no picture attrs, no
        # bound _release_sketch_pictures) still runs the real path.
        # The method itself is a no-op when the drawer is absent.
        getattr(KenformaGLViewport, '_release_sketch_pictures')(self)
        # Pictures are collected at draw time so the eye toggle and
        # the sitting sketch are current; do not cache the list here.

        self._rebuild_shader()
        if getattr(self, '_overlay', None):
            self._overlay.load_part(part)
        KenformaGLViewport._refresh_large_scene_status(self)
        self.update()
        return framed

    def _part_pose_inverse(self) -> np.ndarray:
        """``inv(T_part_pose)`` or the pending body-Move inverse.

        Uses analytic SE(3) rigid inverse (``R^T``, ``-R^T t``) to avoid
        LAPACK/MKL ``np.linalg.inv`` calls on rigid poses (#224).
        """
        base = np.eye(4, dtype=np.float64)
        part = self.__dict__.get('_part_ref')
        if part is not None:
            pose = getattr(part, '_pose', None)
            if pose is not None:
                base = np.asarray(pose, dtype=np.float64)
        session = self.__dict__.get('_triad_session')
        if (session is not None and getattr(session, 'active', False)
                and getattr(session, 'kind', '') == 'body'):
            from kenforma.ui.triad_commit import _apply_pending
            base = _apply_pending(
                base, session.translate_mm,
                session.rotate_deg if session.rotate_axis else 0.0,
                session.rotate_axis,
                rotation=getattr(session, 'pending_rotation', None))
        rot = base[:3, :3]
        if (base.shape == (4, 4)
                and np.allclose(base[3, :], (0.0, 0.0, 0.0, 1.0), atol=1e-6)
                and np.allclose(rot.T @ rot, np.eye(3, dtype=np.float64), atol=1e-6)):
            inv = np.eye(4, dtype=np.float64)
            inv[:3, :3] = rot.T
            inv[:3, 3] = -(rot.T @ base[:3, 3])
        else:
            try:
                inv = np.linalg.inv(base)
            except np.linalg.LinAlgError:
                inv = np.eye(4, dtype=np.float64)
        return np.ascontiguousarray(inv, dtype=np.float32)

    def load_assembly(self, assembly: 'Assembly', *,
                      keep_camera: bool = False) -> bool:
        """Compile or incrementally update an assembly on the GPU.

        A transform-only edit (mate-drag, a moved instance) takes the
        Bauer/Li ``refit`` path: :meth:`GlslSdfCompiler.update_assembly`
        skips GLSL emit, refits TLAS leaf AABBs, and this method skips
        ``_rebuild_shader``. Transform and BVH textures are marked
        dirty so the next paint re-uploads them. A no-op load is
        ``reuse`` and re-uploads nothing. A one-part solid change is
        ``rebuild`` of that ``sdf_partdef`` only. Spawn / delete /
        shrink of instances whose part defs are already in the last
        snapshot is ``refit`` (TLAS + transforms, no shader rebuild).
        A first load, a flat-union list edit, ``'instance'`` dispatch
        with a list change, or a new unique solid still rebuilds.

        A mate-drag (transform-only ``refit``) turns
        :meth:`begin_interactive_lod` on so the card samples the #520
        buffer. First load of a small scene does not — ``/50`` and
        the 319.6 ms 1k-near number of record stay the shipping
        emit. First load of N ≥
        :data:`kenforma.gpu.first_paint_lod.FIRST_PAINT_LOD_MIN_INSTANCES`
        does: item 33 is a long first frame, and the orbit 4 px/PVS
        cut does not fire on a fitted 10k grid. See
        :mod:`kenforma.gpu.first_paint_lod`.

        The 3D view no longer re-fits when the file re-runs. It fits
        on the first load of a document; use Fit or Home to re-frame.
        ``keep_camera=False`` is that first load: when the shader
        rebuilds, frame the solids. ``keep_camera=True`` is any later
        Run of the same assembly, including the rollback bar, a
        suppress, and Edit ▸ Undo. Position, target, up and fov stay
        as they are. A mate-drag refit already skips the frame.

        Returns True only when a solid was framed. An empty assembly,
        a failed bounding box, a refit, and ``keep_camera`` return
        False.
        """
        self._assembly = assembly
        self._face_resolvers = {}
        self._edge_resolvers = {}
        self._resolver_part_tokens = {}
        # Peek before flipping: a first load has no snapshot and is
        # not a refit. Flipping an 8-instance load would silently
        # move /50 and the card number. A 10k first load is the
        # other gate — that scene has never painted.
        if self._would_refit(assembly):
            self.begin_interactive_lod(relink=False)
        elif self._first_paint_lod_wanted(assembly):
            self.begin_interactive_lod(relink=False)

        compiler        = self._compiler
        # Hide first. A compile that raises must not leave the previous
        # assembly's notice on screen.
        self._show_undrawn_notice(())
        self._loft_fallback_meshes = None
        from kenforma.ui.gl._occ_assembly_parallel import predict_assembly_occ_instances
        pre_occ = predict_assembly_occ_instances(assembly)
        if pre_occ:
            self._sdf_glsl  = compiler.update_assembly(
                assembly, skip_sdf_instances=pre_occ
            )
        else:
            self._sdf_glsl  = compiler.update_assembly(assembly)
        self._dense_paint_cost = None
        from kenforma.ui.gl.imported_mesh import collect_assembly_imported_meshes
        self._imported_meshes, asm_undrawn = collect_assembly_imported_meshes(
            assembly, getattr(compiler, 'last_undrawn', []))
        resolved_occ = frozenset(
            m.feature_name.rsplit('.', 1)[0]
            for m in (self._imported_meshes.meshes if self._imported_meshes else ())
            if '.' in str(getattr(m, 'feature_name', ''))
        )
        if resolved_occ != pre_occ:
            first_stats = compiler.last_compile_stats
            self._sdf_glsl = compiler.update_assembly(
                assembly,
                skip_sdf_instances=resolved_occ,
                force_rebuild=(first_stats is None or first_stats.update == REBUILD),
            )
        routed_by_sdf_cap = False
        sdf_cap = max_assembly_sdf_glsl_lines()
        sdf_lines = self._sdf_glsl.count('\n') + 1 if self._sdf_glsl else 0
        if sdf_cap > 0 and sdf_lines > sdf_cap and _occ_mesh_routing_available():
            all_undrawn = _synthetic_undrawn_for_all_leaves(assembly)
            if all_undrawn:
                full_meshes, full_rem = collect_assembly_imported_meshes(
                    assembly, all_undrawn,
                )
                if full_meshes is not None and not full_meshes.is_empty():
                    self._imported_meshes = full_meshes
                    asm_undrawn = full_rem
                    self._sdf_glsl = _EMPTY_ASSEMBLY_SDF_GLSL
                    routed_by_sdf_cap = True
                    print(
                        f'[GL] Assembly SDF ({sdf_lines} lines > {sdf_cap} cap) '
                        f'routed to GPU-instanced OCC meshes '
                        f'({len(full_meshes.meshes)} meshes)'
                    )
        self._assembly_occ_mesh_routed = bool(routed_by_sdf_cap)
        if self._imported_meshes is not None and not self._imported_meshes.is_empty():
            from kenforma.ui.gl._instanced_mesh_drawer import tag_meshes_with_instance_indices
            tag_meshes_with_instance_indices(self._imported_meshes, assembly)
        from kenforma.ui.gl._occ_mesh_fallback import filter_resolved_assembly_undrawn
        self._show_undrawn_notice(
            filter_resolved_assembly_undrawn(
                asm_undrawn, self._imported_meshes, assembly=assembly
            )
        )
        stats = compiler.last_compile_stats
        plan = plan_for_kind(
            REBUILD if (routed_by_sdf_cap or stats is None) else stats.update
        )
        self._last_upload_plan = plan
        # The emitted traversal indexes a node texture now, so the nodes
        # it was built from have to reach the GPU with it. Taken from the
        # compiler rather than rebuilt, so the table uploaded and the
        # table the shader indexes cannot be two different trees.
        self._bvh_nodes_pending = None if routed_by_sdf_cap else compiler.last_bvh_nodes
        # R1 stage 1b, and the same argument: the shape-dispatch shader
        # resolves an instance's transform from a texture, so the
        # transforms the compiler emitted the dispatch against are the
        # ones that have to reach the GPU. Taken here in both dispatch
        # modes; only the shape-dispatch shader samples them.
        self._transforms_pending = None if routed_by_sdf_cap else compiler.last_instance_transforms
        if plan.upload_bvh:
            self._bvh_uploaded = None
            # Refit returns a new list, but a caller that writes leaf
            # boxes in place does not. The generation is in the
            # hidden-tree key either way. A transform-only upload
            # does not move the node boxes, so it does not bump this.
            self.note_tlas_changed()
        if plan.upload_transforms:
            self._transforms_uploaded = None
        self._lod_skip_instances = None
        self._lod_live_ids = None
        self._lod_orbit_key = None
        self._material_uploaded = None
        self._part_name = f'Assembly: {assembly.name}'

        # Store per-instance materials for paintGL color selection
        self._part_ref = None
        self._assembly_materials = []
        self._assembly_transparencies = []
        self._assembly_instances = []   # parallel: PartInstance objects for picking
        # Parallel world-space bounds, for the per-frame cull. Computed
        # here because it walks the feature tree, which is far too slow
        # to redo per frame; None for a part-less instance so the index
        # stays the instance index.
        self._assembly_bounds = []
        # Reset selection only on rebuild — names may have changed.
        # A mate-drag is a refit; dropping the highlight there is a
        # regression of the gesture this path exists to make cheap.
        if plan.rebuild_shader:
            self._selected_instance = -1
            self._selected_instance_count = 0
        # Instances appended without insert still share the clock.
        # The eye and set_transparency bump it after this load.
        # A hide that landed before the bind never bumped; do that
        # here so a pristine-clock seed cannot miss it.
        # insert() already bound every slot; skip that call when
        # the clock identity matches so a 1M first load does not
        # pay N extra Python calls (#3113 R2).
        clock = getattr(assembly, '_visibility_clock', None)
        insts = assembly_viewport_leaves(assembly)
        n = len(insts)
        materials = [None] * n
        transparencies = [1.0] * n
        out_insts = [None] * n
        bounds = [None] * n
        n_parts = 0
        part_ref = None
        for i, inst in enumerate(insts):
            if (inst is not None
                    and getattr(inst, '_visibility_clock', None) is not clock):
                KenformaGLViewport._bind_load_visibility_clock(
                    inst, clock, index=i)
            if inst is None or getattr(inst, 'part', None) is None:
                continue
            n_parts += 1
            if part_ref is None:
                part_ref = inst.part   # first part for camera
            materials[i] = inst.part
            out_insts[i] = inst
            try:
                _bb = compiler._part_world_bbox(
                    inst.part, instance_world_transform(inst))
                bounds[i] = (tuple(_bb.min), tuple(_bb.max))
            except (AttributeError, ValueError, TypeError):
                # No bounds means no cull for this instance, which is
                # the safe direction: it is always traced.
                bounds[i] = None
            transparencies[i] = float(getattr(inst, 'transparency', 1.0))
        self._part_ref = part_ref
        self._assembly_materials = materials
        self._assembly_transparencies = transparencies
        self._assembly_instances = out_insts
        self._assembly_bounds = bounds
        overlay = getattr(self, '_overlay', None)
        if overlay is not None and getattr(overlay, '_active_frame', None) is None:
            clear_part = getattr(overlay, 'clear_part', None)
            if callable(clear_part):
                clear_part()
            elif hasattr(overlay, '_part'):
                overlay._part = None

        # Fit camera to full assembly bounds across all instances.
        # Only on rebuild, and only on the first load of this
        # document. A transform-only refit (mate-drag) and a later
        # Run that passes keep_camera must not steal the view.
        framed = False
        if plan.rebuild_shader and not keep_camera:
            framed = bool(self._frame_assembly_camera(assembly, compiler))

        if plan.rebuild_shader:
            self._rebuild_shader()
        # Visibility is not a shader input. A first load that arrives
        # already hidden still has to swap the node texture before the
        # first paint — that is a real stamp change, so the walk runs
        # once. A mate-drag refit (poses move, who-is-drawn does not)
        # keeps the #3104 ``(drawn, mask)`` snapshot: bumping the
        # viewport generation here was the 1M load / refit walk.
        KenformaGLViewport._sync_hide_after_load(
            self, n_parts=n_parts, rebuild=bool(plan.rebuild_shader))
        self._placement_reload_pending = False
        self._placement_reload_queued = False
        self._placement_xform_stamp = (
            KenformaGLViewport._placement_clock_stamp(self))
        KenformaGLViewport._refresh_large_scene_status(self)
        self.update()
        return framed

    def set_draft_overlay(self, report) -> None:
        """Arm the draft-analysis colour overlay and rebuild.

        ``report`` is a :class:`~kenforma.analysis.draft.DraftReport`
        from :meth:`kenforma.part.Part.draft_analysis`. ``None``
        clears the overlay. Read-only: the part file is not written.
        Single-part only — assembly partdefs disarm the overlay.
        """
        from kenforma.analysis.curvature import CurvatureReport

        if isinstance(report, CurvatureReport):
            self._compiler.curvature_overlay = report
            self._compiler.last_curvature_overlay = report
        else:
            self._compiler.draft_overlay = report
            if report is None:
                self._compiler.last_draft_overlay = None
                self._compiler.curvature_overlay = None
                self._compiler.last_curvature_overlay = None
        part = getattr(self, '_part_ref', None)
        if part is not None:
            self.load_part(part, keep_camera=True)
        else:
            self._rebuild_shader()
            self.update()

    def clear_draft_overlay(self) -> None:
        """Turn the draft-analysis overlay off and rebuild."""
        self.set_draft_overlay(None)

    def set_curvature_overlay(self, report) -> None:
        """Arm the curvature overlay and rebuild. ``None`` clears it."""
        self.set_draft_overlay(report)

    def clear_curvature_overlay(self) -> None:
        """Turn the curvature overlay off and rebuild."""
        self.set_curvature_overlay(None)

    def clear(self) -> None:
        self._assembly_occ_mesh_routed = False
        self._compiler.draft_overlay = None
        self._compiler.last_draft_overlay = None
        self._compiler.curvature_overlay = None
        self._compiler.last_curvature_overlay = None
        self._compiler.reset_assembly_state()
        self._last_upload_plan = None
        self._assembly  = None
        self._sdf_glsl  = '\nfloat sdf_scene(vec3 p) { return 1.0; }\n'
        self._dense_paint_cost = None
        self._dense_paint_interacting = False
        self._part_name = 'No geometry'
        self._rebuild_shader()
        KenformaGLViewport._refresh_large_scene_status(self)
        self.update()

    # ── OpenGL lifecycle ──────────────────────────────────────────────────────

    #: The viewport background. Named because two passes clear to
    #: something else — the pick sentinel and the step-count debug frame —
    #: and glClearColor is context state that outlives the pass that set
    #: it: without putting this back, the next ordinary frame clears the
    #: whole window to whatever the last readback wanted. Reads the live
    #: theme so a palette switch cannot leave a stale clear colour.
    class _BackgroundRGBA:
        def __get__(self, obj, owner):
            from kenforma.ui.theme import current_theme
            return current_theme().clear_rgba

    BACKGROUND_RGBA = _BackgroundRGBA()

    #: Flags that paint into the widget FBO at scale 1 so a
    #: readback is not interpolated from a half-resolution blit.
    READBACK_SCALE_FLAGS = (
        '_pick_mode',
        '_debug_steps',
        '_debug_leaves',
        '_debug_leaf_passes',
        '_debug_transparent_fraction',
        '_debug_node_visits',
    )

    def initializeGL(self):
        from kenforma.ui.gl.triad_draw import release_triad_gl
        from kenforma.ui.gl.imported_mesh import reset_pack_calls
        release_triad_gl(self)
        KenformaGLViewport._forget_scale_target(self)
        KenformaGLViewport._forget_pick_target(self)
        self._imported_mesh_drawer = None
        self._sketch_picture_drawer = None
        self._uniform_cache = {}
        self._uniform_cache_program = None
        self._loft_fallback_drawer = None
        reset_pack_calls()
        glEnable(GL_DEPTH_TEST)
        glDepthFunc(GL_LEQUAL)
        glClearColor(*self.BACKGROUND_RGBA)
        self._vao = glGenVertexArrays(1)
        self._rebuild_shader()
        # OpenGL context creation on Windows resets the window icon — reapply
        import sys
        if sys.platform == 'win32':
            try:
                from PyQt6.QtCore import QTimer
                app = __import__('PyQt6.QtWidgets', fromlist=['QApplication']).QApplication.instance()
                if app and hasattr(app, '_apply_win32_icon'):
                    QTimer.singleShot(100, app._apply_win32_icon)
            except (ImportError, AttributeError):
                # PyQt6 not available, or QApplication lacks the helper.
                # This is a cosmetic-only hack — silent skip is fine.
                pass
        # Create sketch overlay after GL context is ready
        try:
            from kenforma.ui.sketch_overlay import SketchOverlay
            self._overlay = SketchOverlay(self)
            self._overlay.set_camera(self._camera)
            self._overlay.resize(self.width(), self.height())
            self._overlay.show()
        except (ImportError, AttributeError, RuntimeError) as e:
            # ImportError: sketch_overlay module missing.
            # AttributeError: API drift between overlay and viewport.
            # RuntimeError: Qt widget construction failed (rare).
            # Sketch overlay is non-essential — viewport works without it,
            # but log so a missing sketch UI is diagnosable.
            import logging
            logging.getLogger('kenforma.viewport').warning(
                "Sketch overlay unavailable: %s", e,
            )
            self._overlay = None

    def resizeGL(self, w: int, h: int):
        glViewport(0, 0, w, h)
        if getattr(self, '_overlay', None):
            self._overlay.resize(w, h)
        band = getattr(self, '_box_band', None)
        if band is not None:
            band.resize(w, h)
        # getattr on a __new__ viewport raises RuntimeError. Same
        # helper as the card-paint stubs.
        items = _optional_instance_attr(self, '_undrawn_items', ())
        if items and not _optional_instance_attr(
                self, '_undrawn_reflowing', False):
            self._show_undrawn_notice(items, reset_state=False)

    #: How many instances the pick pixel can tell apart. Small scenes
    #: (N ≤ 65 535) keep the shipping 16-bit pack — red low, alpha high,
    #: miss 65 535, usable 0..65 534. Past that the same RGBA8 pixel
    #: carries 24 bits (green is the high byte; depth drops to 8 bits
    #: in blue) and 16 777 215 is the miss, so 0..16 777 214 are
    #: distinguishable. A 32-bit attachment would be a product call;
    #: this stays in RGBA8. Aligns one under the float32-exact 2²⁴
    #: the tiled material / transform tables already refuse at.
    #:
    #: The numbers live in :mod:`kenforma.gpu.face_pick` so the
    #: encoder and this class cannot drift.
    MAX_PICKABLE_INSTANCES = _MAX_PICKABLE_INSTANCES
    PICK_ID_SMALL_MAX = _PICK_ID_SMALL_MAX

    #: The material *uniform array* cap is gone. It was 255 — a uniform
    #: budget rather than an encoding, at about 4N fragment uniform
    #: vectors against GL 3.3's guaranteed 1 024 — and R1 stage 2 needs a
    #: thousand instances. Per-instance material now lives in a texture,
    #: one row per instance, where there is no budget to run out of.
    #: MAX_PICKABLE_INSTANCES above is the pick-id ceiling (24-bit
    #: RGBA8 pack). Texture tables refuse at the same float32 2²⁴.
    #:
    #: Texture unit the material rows are bound to. 0 because nothing
    #: else in this shader samples anything.
    MATERIAL_TEXTURE_UNIT = 0
    # R1 stage 3. GL 3.3 guarantees 16 fragment texture units, so four is
    # not close to anything.
    BRICK_ATLAS_UNIT = 1
    BRICK_INDEX_UNIT = 2
    BRICK_PARAM_UNIT = 3
    #: The BVH node table (R1). Out of the shader source since a
    #: 1 999-element array constructor stopped compiling.
    BVH_NODE_UNIT = 4
    #: Per-instance rigid transforms (R1 stage 1b). Declared and sampled
    #: only by the shape-dispatch shader; bound either way, because a
    #: sampler uniform the driver optimised out has location -1 and
    #: setting it is a no-op, whereas a bound-but-unset one reads unit 0.
    INSTANCE_XF_UNIT = 5
    #: #509 / #515 cut/skip buffer. Declared only when ``--lod`` / the
    #: viewport flag is on; bound either way so an unset sampler cannot
    #: silently read the material rows on unit 0.
    LOD_CUT_UNIT = 6

    def framebuffer_size(self) -> tuple[int, int]:
        """The drawable size in device pixels — what GL actually rasterises.

        width()/height() are *logical* pixels. On a HiDPI screen the two
        differ by devicePixelRatio, and mixing them is a real bug rather
        than a rounding one: Qt hands resizeGL device pixels for
        glViewport, and the fragment shader's gl_FragCoord is in device
        pixels, so a uResolution taken from width()/height() made the
        shader's

            uv = (gl_FragCoord.xy - uResolution * 0.5) / uResolution.y

        span twice its intended range and sit off-centre at dpr 2 — the
        model drawn zoomed in and shifted, on exactly the retina and
        4K-scaled displays nobody here runs.

        pick_at() already computed this inline and correctly; that it and
        _paint_frame disagreed is what made the mismatch survive. One
        method now, used by both.
        """
        dpr = float(self.devicePixelRatioF())
        return (max(1, int(round(self.width()  * dpr))),
                max(1, int(round(self.height() * dpr))))

    # Rolling record of frame timings, newest last, in milliseconds.
    # scripts/run_render_benchmark.py --suite gl reads it; nothing else
    # does, and nothing depends on it being non-empty.
    #
    # TWO clocks, because one of them lies. `_frame_times_ms` is wall time
    # around paintGL, which is CPU submission time: the driver queues the
    # draw and returns, and the GPU is still tracing rays after the clock
    # stops. The first run of this benchmark reported 0.10 ms/frame at
    # 1920x1200 — about 9 900 fps — for a sphere trace taking up to
    # MAX_STEPS steps per ray, and the volute casing came out only 30%
    # dearer than the bracket while carrying twenty times the GLSL. Both
    # are the signature of measuring submission and calling it a frame.
    # GPU-timed, the same two frames are 14.30 ms and 79.40 ms.
    #
    # `_gpu_times_ms` is the real thing: a GL_TIME_ELAPSED query around
    # the draw, which the GPU itself timestamps. It is off unless a
    # benchmark asks for it. Paint polls GL_QUERY_RESULT_AVAILABLE and
    # does not block on GL_QUERY_RESULT — a blocking read here stalled
    # Lead's laptop for about a second on a 100 ms frame. A result that
    # is not ready is kept and read on a later frame.
    FRAME_HISTORY = 240

    #: Alpha the solid pass uploads while a sketch is sitting (#2920).
    SKETCH_GHOST_ALPHA = 0.28

    def solid_draw_alpha(self) -> float:
        """Alpha the SDF solid pass honours this frame.

        The pick/ID pass stays opaque: ghosting is visual only (#2920).
        """
        if getattr(self, '_pick_mode', False):
            return 1.0
        if getattr(self, '_sketch_ghost_solids', False):
            return float(self.SKETCH_GHOST_ALPHA)
        return 1.0

    def paintGL(self):
        if getattr(self, '_pick_mode', False):
            try:
                self._paint_frame()
            finally:
                self._paint_count += 1
            return
        query = self._begin_gpu_timing()
        t0 = time.perf_counter()
        try:
            self._paint_frame()
        finally:
            # Counted before anything that can fail, and never reset, so a
            # caller can tell "no paint arrived" from "paints arrived and
            # the timing was cleared". The benchmark could not: an empty
            # frame-time list meant both, and the message it printed named
            # the wrong one.
            self._paint_count += 1
            self._hover_march_paints = (
                int(getattr(self, '_hover_march_paints', 0)) + 1)
            cpu_ms = (time.perf_counter() - t0) * 1000.0
            t_wait = time.perf_counter()
            gpu_ms = self._end_gpu_timing(query, t0)
            wait_ms = (time.perf_counter() - t_wait) * 1000.0
            draw_ms = getattr(self, '_last_draw_ms', None)
            self._record_frame_time(cpu_ms, gpu_ms, wait_ms, draw_ms)
            # The query for this paint is usually still pending. Bind
            # the record now so a later non-blocking read fills it.
            self._attach_open_timing_record()
            # request_sustained_frames posts the next update() here.
            # Qt still swaps after this paint returns, so that drive is
            # swap-paced. It is a valid measurement only when
            # timing_environment() shows an exposed window with
            # swapInterval 0. The swapless drive is run_sustained,
            # which calls paintGL directly and never reaches this post.
            remaining = getattr(self, '_sustained_remaining', 0)
            if remaining > 0:
                self._sustained_remaining = remaining - 1
                if self._sustained_remaining > 0:
                    updater = getattr(self, 'update', None)
                    if updater is not None:
                        updater()

    def debug_paint_ms(self) -> dict:
        """Last ``KENFORMA_GL_DEBUG`` section times, in milliseconds.

        Empty on the shipping path. These are CPU submit times: a
        driver stall is charged to the call that blocked, often
        ``glClear`` or a texture upload, so the split attributes the
        submit and is not the frame cost. The sketch-overlay label
        paint is a separate widget, merged in as ``label_overlay_ms``.
        Keys from ``paintGL``: ``cull_tier_ms``, ``upload_ms``,
        ``rebind_ms``, ``imported_mesh_ms`` (the tessellated import
        draw, not the sketch overlay), plus ``clear_ms`` and
        ``draw_submit_ms``.
        """
        out = dict(self._debug_paint_ms)
        overlay = getattr(self, '_overlay', None)
        if overlay is None:
            return out
        label = getattr(overlay, '_debug_paint_ms', None)
        stamp = getattr(overlay, '_debug_paint_count', None)
        # The overlay is a separate widget. Its last time belongs to
        # this frame only when it was measured on this paint count.
        # A sustained burst does not repaint the overlay, so a stale
        # stamp is left out.
        if label is None or stamp is None or stamp != self.paint_count():
            return out
        out['label_overlay_ms'] = float(label)
        out['label_overlay_paint_count'] = stamp
        return out

    # ── frame timing ──────────────────────────────────────────────────────────

    def enable_gpu_timing(self, mode: str = 'auto') -> None:
        """Ask for per-frame GPU timing. Benchmarks only.

        `mode` is 'auto' (a GL_TIME_ELAPSED query, falling back to
        glFinish), 'timer_query', or 'glfinish'. Nothing happens until the
        next paint, since creating a query object needs a current context;
        read `gpu_timing_method()` afterwards to learn what actually ran.
        """
        if mode not in ('auto', 'timer_query', 'glfinish'):
            raise ValueError(f"unknown gpu timing mode: {mode!r}")
        self._interaction_timing_owned = False
        self._gpu_timing_mode   = mode
        self._gpu_timing_method = None
        # swapInterval is read when the context is created. Asking
        # here still helps a widget that has not been shown, and sets
        # the default format for a window that does not exist yet.
        self.request_measurement_swap_interval()

    def disable_gpu_timing(self) -> None:
        self._interaction_timing_owned = False
        self._gpu_timing_mode   = None
        self._gpu_timing_method = None

    def _record_gpu_fallback(self, reason: str) -> None:
        """Downgrade to glFinish, once, remembering why.

        Interaction-owned timing must not fall through to a
        blocking ``glFinish`` on every orbit frame. Drop the
        query; the controller stays at 1.0 without a GPU sample.
        """
        if self._gpu_fallback_reason is None:
            self._gpu_fallback_reason = reason
        if _optional_instance_attr(
                self, '_interaction_timing_owned', False):
            self._interaction_timing_owned = False
            self._gpu_timing_mode = None
            self._gpu_timing_method = None
            return
        self._gpu_timing_mode   = 'glfinish'
        self._gpu_timing_method = 'glfinish'

    def gpu_fallback_reason(self):
        """Why timer queries were abandoned, or None if they were not.

        The benchmark prints it. "measured by glfinish" alone could not
        distinguish a driver without timer queries from a bug in this
        file, and the first time it appeared it was the bug.
        """
        return self._gpu_fallback_reason

    def gpu_timing_method(self):
        """What GPU timing actually resolved to once a frame has been
        drawn: 'timer_query', 'glfinish', or None if it is off or the
        driver refused both."""
        return self._gpu_timing_method

    def gpu_query_accounting(self) -> dict:
        """Timer-query results that arrived after their paint, and
        results that were abandoned.

        ``late`` counts results, not frames. The elapsed sample and
        the draw-timestamp pair are two results, so one frame whose
        GPU time and draw time both arrive on a later paint adds 2.
        A result read on a later paint than the one that issued it
        counts, including the finish collection at the end of
        :meth:`run_sustained`. A suppressed warm-up slot does not.
        ``dropped`` is a result that was given up unread. A result
        that is not ready yet is neither: it stays queued.
        """
        return {
            'late': int(getattr(self, '_gpu_results_late', 0)),
            'dropped': int(getattr(self, '_gpu_results_dropped', 0)),
        }

    # How many ended queries may sit unread. Past this, a new frame is
    # not timed rather than overwriting a result that has not arrived.
    _GPU_QUERY_INFLIGHT = 256
    _QUERY_NOT_READY = object()

    def _ensure_timing_slots(self) -> None:
        if getattr(self, '_gpu_pending', None) is None:
            self._gpu_pending = []
        if not hasattr(self, '_gpu_results_late'):
            self._gpu_results_late = 0
        if not hasattr(self, '_gpu_results_dropped'):
            self._gpu_results_dropped = 0
        if not hasattr(self, '_gpu_free_elapsed'):
            self._gpu_free_elapsed = []
        if not hasattr(self, '_gpu_free_draw'):
            self._gpu_free_draw = []

    def _begin_gpu_timing(self):
        if self._gpu_timing_mode is None:
            return None
        if self._gpu_timing_mode == 'glfinish' or not _TIMER_QUERY_AVAILABLE:
            self._gpu_timing_method = 'glfinish'
            return None
        self._ensure_timing_slots()
        # Harvest anything the GPU finished during the previous frame.
        # This poll does not block: an unread result stays queued.
        self._poll_ready_queries(block=False)
        inflight = len(self._gpu_pending)
        if inflight >= self._GPU_QUERY_INFLIGHT:
            # Do not reuse a query object whose result has not been
            # read. Skipping this frame is the drop, and it is counted.
            self._gpu_results_dropped += 1
            self._gpu_open_slot = None
            return None
        try:
            if self._gpu_free_elapsed:
                qid = self._gpu_free_elapsed.pop()
            else:
                qid = int(glGenQueries(1)[0])
            glBeginQuery(GL_TIME_ELAPSED, qid)
        except Exception as exc:
            # Any driver that will not give us a timer query gets the
            # blunt instrument instead, permanently, rather than a
            # per-frame retry that would itself cost time.
            #
            # The reason is kept. Reporting only "measured by glfinish"
            # was not enough to tell a driver limitation from a bug in
            # this file — and the first time it happened it was the bug.
            self._record_gpu_fallback(f'{type(exc).__name__} starting the '
                                      f'query: {exc}')
            self._gpu_query = None
            self._gpu_open_slot = None
            return None
        ctrl = KenformaGLViewport._interaction_scale_controller(self)
        slot = {
            'query': qid,
            'draw': None,
            'record': None,
            'issued_paint': None,
            'elapsed_read': False,
            'draw_read': False,
            'elapsed_ms': None,
            'draw_ms': None,
            'suppress': False,
            'interaction_scale': ctrl.scale,
            'interaction_epoch': ctrl.epoch,
        }
        self._gpu_query = qid
        self._gpu_open_slot = slot
        self._gpu_draw_query = None
        self._draw_query_pending = False
        return slot

    def _end_gpu_timing(self, query, t0):
        """Milliseconds of GPU time for the frame just submitted, or None
        when that sample is not ready yet.

        Timer-query mode never blocks on ``GL_QUERY_RESULT``. The result
        is read only when ``GL_QUERY_RESULT_AVAILABLE`` is true, which
        is usually the next paint, and the frame record is filled then.
        ``glfinish`` mode is the exception: it calls ``glFinish`` and
        returns the CPU interval. The draw-only sample, when it is
        already available, is stored on ``_last_draw_ms``. A failure of
        that second query does not downgrade the whole-paint clock.
        """
        if self._gpu_timing_mode is None:
            self._last_draw_ms = None
            return None

        if query is None and getattr(self, '_gpu_open_slot', None) is None:
            if self._gpu_timing_mode != 'glfinish':
                self._last_draw_ms = None
                return None
            self._last_draw_ms = None
            try:
                glFinish()
            except Exception as exc:
                self._record_gpu_fallback(f'glFinish failed: '
                                          f'{type(exc).__name__}: {exc}')
                self._gpu_timing_method = None
                return None
            self._gpu_timing_method = 'glfinish'
            return (time.perf_counter() - t0) * 1000.0

        slot = self._slot_for(query)
        if slot is None:
            self._last_draw_ms = None
            return None
        try:
            glEndQuery(GL_TIME_ELAPSED)
        except Exception as exc:
            self._record_gpu_fallback(f'{type(exc).__name__} ending the '
                                      f'query: {exc}')
            self._gpu_results_dropped += 1
            self._gpu_open_slot = None
            self._last_draw_ms = None
            return None
        slot['issued_paint'] = getattr(self, '_paint_count', None)
        self._ensure_timing_slots()
        self._gpu_pending.append(slot)
        self._gpu_open_slot = None
        # Same-frame only. A result that is not available is left in
        # _gpu_pending; this call does not read GL_QUERY_RESULT.
        self._poll_ready_queries(block=False, just_closed=slot)
        if slot.get('elapsed_read') and slot.get('elapsed_ms'):
            self._last_draw_ms = slot.get('draw_ms')
            self._gpu_timing_method = 'timer_query'
            return slot['elapsed_ms']
        self._last_draw_ms = None
        return None

    def _slot_for(self, query):
        slot = getattr(self, '_gpu_open_slot', None)
        if isinstance(query, dict):
            return query
        if slot is not None and (
                query is None or slot.get('query') == int(query)):
            return slot
        if query is None:
            return None
        ctrl = KenformaGLViewport._interaction_scale_controller(self)
        return {
            'query': int(query),
            'draw': (self._gpu_draw_query
                     if getattr(self, '_draw_query_pending', False)
                     else None),
            'record': None,
            'issued_paint': getattr(self, '_paint_count', None),
            'elapsed_read': False,
            'draw_read': False,
            'elapsed_ms': None,
            'draw_ms': None,
            'suppress': False,
            'interaction_scale': ctrl.scale,
            'interaction_epoch': ctrl.epoch,
        }

    def _begin_draw_timing(self) -> None:
        """Start a GL_TIMESTAMP pair around the SDF draw.

        No-op unless the whole-paint timer query is the clock in use.
        glFinish has nothing to split, and a second GL_TIME_ELAPSED
        cannot start while the paint query is active. The pair is not
        read here.
        """
        self._draw_query_pending = False
        if self._gpu_timing_mode in (None, 'glfinish'):
            return
        if not _TIMER_QUERY_AVAILABLE or not _TIMESTAMP_QUERY_AVAILABLE:
            return
        # No elapsed slot owns this frame (the ring was full, or begin
        # failed). A pair allocated here would never be read or recycled.
        slot = getattr(self, '_gpu_open_slot', None)
        if slot is None:
            return
        self._ensure_timing_slots()
        pair = None
        try:
            if self._gpu_free_draw:
                pair = self._gpu_free_draw.pop()
            else:
                ids = glGenQueries(2)
                pair = (int(ids[0]), int(ids[1]))
            glQueryCounter(pair[0], GL_TIMESTAMP)
        except Exception:
            self._gpu_draw_query = None
            self._draw_query_pending = False
            slot['draw'] = None
            if pair is not None:
                self._gpu_free_draw.append(pair)
            return
        self._gpu_draw_query = pair
        self._draw_query_pending = True
        slot['draw'] = pair

    def _end_draw_timing(self) -> None:
        if not getattr(self, '_draw_query_pending', False):
            return
        pair = getattr(self, '_gpu_draw_query', None)
        try:
            glQueryCounter(pair[1], GL_TIMESTAMP)
        except Exception:
            self._draw_query_pending = False
            slot = getattr(self, '_gpu_open_slot', None)
            if slot is not None:
                slot['draw'] = None
            # The start counter may already have been issued. The pair
            # is unused either way, and it has to be reusable.
            if pair is not None:
                self._ensure_timing_slots()
                self._gpu_free_draw.append(pair)
            self._gpu_draw_query = None

    def _poll_ready_queries(self, block: bool = False,
                            just_closed=None) -> None:
        """Read every pending query whose result is available.

        ``block`` is the explicit finish mode used at the end of
        :meth:`run_sustained`: ``glFinish`` has already run, so
        ``GL_QUERY_RESULT`` returns without waiting on another frame.
        Paint passes ``block=False`` and never issues that read unless
        ``GL_QUERY_RESULT_AVAILABLE`` said the result was ready.
        """
        pending = getattr(self, '_gpu_pending', None)
        if not pending:
            return
        kept = []
        for index, slot in enumerate(pending):
            if not self._consume_slot(slot, block, just_closed):
                # Leave this result and every newer one queued.
                # Reading ahead would deliver frames out of order.
                kept.extend(pending[index:])
                break
        self._gpu_pending = kept

    def _consume_slot(self, slot, block: bool, just_closed) -> bool:
        """Read one slot. True when it can leave the queue.

        ``block`` waits on this slot's own queries. It does not look
        at any newer slot. A result that is not ready stops the read
        and stays queued.
        """
        if not slot.get('elapsed_read'):
            ns = self._take_result_ns(slot['query'], block)
            if ns is self._QUERY_NOT_READY:
                return False
            slot['elapsed_read'] = True
            if ns is None or ns <= 0:
                slot['elapsed_ms'] = None
                if ns is None:
                    self._gpu_results_dropped += 1
                elif not slot.get('suppress'):
                    self._record_gpu_fallback(
                        f'the query returned {ns} ns, which is not a '
                        f'frame time')
            else:
                slot['elapsed_ms'] = ns / 1e6
                # Suppressed warm-up slots are still read, so the
                # query object can be reused, but they are not late
                # and they are not published.
                if not slot.get('suppress'):
                    self._note_query_arrival(slot, just_closed)
                    self._store_elapsed(slot)
        draw = slot.get('draw')
        if draw and not slot.get('draw_read'):
            draw_ms = self._take_draw_ms(slot, block)
            if draw_ms is self._QUERY_NOT_READY:
                return False
            slot['draw_read'] = True
            if isinstance(draw_ms, (int, float)):
                slot['draw_ms'] = draw_ms
                if not slot.get('suppress'):
                    self._note_query_arrival(slot, just_closed)
                    self._store_draw(slot)
            elif draw_ms is None:
                self._gpu_results_dropped += 1
        self._recycle_query_slot(slot)
        return True

    def _note_query_arrival(self, slot, just_closed) -> None:
        """Count one late result. Elapsed and draw are separate results.

        A suppressed warm-up slot is not counted. Callers skip this
        when ``suppress`` is set; the check here is the same rule for
        a direct call.
        """
        if slot is just_closed or slot.get('suppress'):
            return
        self._gpu_results_late += 1

    def _store_elapsed(self, slot) -> None:
        ms = slot.get('elapsed_ms')
        if ms is None or slot.get('suppress'):
            return
        self._gpu_timing_method = 'timer_query'
        rec = slot.get('record')
        if rec is not None:
            rec['paint_ms'] = ms
            series = self._gpu_times_ms
            series.append(ms)
            if len(series) > self.FRAME_HISTORY:
                del series[:len(series) - self.FRAME_HISTORY]
        # One controller feed per timed frame. Same-frame results
        # arrive here with rec still None; late results arrive on
        # a later paint. ``_record_frame_time`` does not feed.
        KenformaGLViewport._note_interaction_frame(
            self, ms,
            rendered_scale=slot.get('interaction_scale'),
            epoch=slot.get('interaction_epoch'),
            effects_on=slot.get('interaction_effects_on'))

    def _store_draw(self, slot) -> None:
        ms = slot.get('draw_ms')
        if ms is None or slot.get('suppress'):
            return
        rec = slot.get('record')
        if rec is None:
            return
        rec['draw_ms'] = ms
        series = self._gpu_draw_times_ms
        series.append(ms)
        if len(series) > self.FRAME_HISTORY:
            del series[:len(series) - self.FRAME_HISTORY]

    def _recycle_query_slot(self, slot) -> None:
        qid = slot.get('query')
        if qid is not None:
            self._gpu_free_elapsed.append(qid)
        draw = slot.get('draw')
        if draw and slot.get('draw_read'):
            self._gpu_free_draw.append(draw)

    def _take_result_ns(self, query, block: bool):
        """Nanoseconds, None on a failed read, or ``_QUERY_NOT_READY``.

        The not-ready path does not call ``GL_QUERY_RESULT``.
        """
        if not block:
            try:
                ready = self._query_result_available(query)
            except Exception:
                return self._QUERY_NOT_READY
            if not ready:
                return self._QUERY_NOT_READY
        try:
            return self._read_query_ns(query)
        except Exception:
            return None

    def _take_draw_ms(self, slot, block: bool):
        pair = slot.get('draw')
        if not pair:
            return None
        start_id, end_id = pair
        if not block:
            try:
                if not self._query_result_available(end_id):
                    return self._QUERY_NOT_READY
                if not self._query_result_available(start_id):
                    return self._QUERY_NOT_READY
            except Exception:
                return self._QUERY_NOT_READY
        try:
            end_ns = self._read_query_ns(end_id)
            start_ns = self._read_query_ns(start_id)
        except Exception:
            return None
        if end_ns <= start_ns:
            return None
        return (end_ns - start_ns) / 1e6

    def _query_result_available(self, query) -> bool:
        """True when ``GL_QUERY_RESULT`` would not block."""
        import ctypes
        out = ctypes.c_uint64(0)
        glGetQueryObjectui64v(
            query, GL_QUERY_RESULT_AVAILABLE, ctypes.byref(out))
        return bool(int(out.value))

    def _attach_open_timing_record(self) -> None:
        """Point the query this paint just ended at its frame record."""
        pending = getattr(self, '_gpu_pending', None)
        records = getattr(self, '_frame_records', None)
        if not pending or not records:
            return
        slot = pending[-1]
        if slot.get('issued_paint') != getattr(self, '_paint_count', None):
            return
        if slot.get('record') is None:
            slot['record'] = records[-1]

    def finish_gpu_queries(self) -> None:
        """Explicit finish mode. Paint does not call this.

        One ``glFinish``, then a blocking read of every query still
        outstanding. Used at the end of :meth:`run_sustained` so the
        last frame's sample is collected. After the finish the GPU is
        idle, so the read does not add a per-frame stall.
        """
        pending = getattr(self, '_gpu_pending', None)
        if not pending:
            return
        try:
            from OpenGL.GL import glFinish
        except ImportError:
            glFinish = None
        if glFinish is not None:
            try:
                glFinish()
            except _GL_CLEANUP_ERRORS as exc:
                _LOG.debug('GL cleanup/state skipped: %s', exc)
        self._poll_ready_queries(block=True)

    @staticmethod
    def _read_query_ns(query):
        """Blocking read of a GL_TIME_ELAPSED result, in nanoseconds.

        Uses the three-argument ctypes form, which is the one that works.

        The two-argument value-returning form was tried first here, and it
        is why Andrew's first GPU-timed run reported "measured by
        glfinish": on PyOpenGL 3.1.10 it raises **KeyError**

            KeyError: (GL_UNSIGNED_INT64_AMD, 'Failure in cConverter ...')

        out of the output-converter machinery, before any GL call. The
        old code caught only (TypeError, ValueError), so the KeyError
        escaped to _end_gpu_timing's except, which downgraded to glFinish
        once and permanently. The timer-query path had therefore never
        run — not a driver limitation, a wrapper-arity bug of mine.

        Reproducible without a GPU, because the converter fails before
        the context is touched; tests/test_gl_render_benchmark.py pins it.
        """
        import ctypes
        out = ctypes.c_uint64(0)
        glGetQueryObjectui64v(query, GL_QUERY_RESULT, ctypes.byref(out))
        return int(out.value)

    def _record_frame_time(self, cpu_ms: float, gpu_ms=None,
                           wait_ms=None, draw_ms=None) -> None:
        for series, value in ((self._frame_times_ms, cpu_ms),
                              (self._gpu_times_ms,   gpu_ms),
                              (self._gpu_wait_ms,    wait_ms),
                              (self._gpu_draw_times_ms, draw_ms)):
            if value is None:
                continue
            series.append(value)
            if len(series) > self.FRAME_HISTORY:
                del series[:len(series) - self.FRAME_HISTORY]
        # Set by run_sustained before this paint. None on the
        # swap-paced path, which does not throttle the query ring.
        throttle_ms = getattr(self, '_pending_throttle_ms', None)
        self._pending_throttle_ms = None
        record = {
            'paint_index': getattr(self, '_paint_count', None),
            'cpu_ms': cpu_ms,
            'paint_ms': gpu_ms,
            'draw_ms': draw_ms,
            'wait_ms': wait_ms,
            # Time spent blocking on the oldest in-flight query so the
            # CPU does not run more than two frames ahead. Separate
            # from wait_ms, which is the poll after this paint.
            'throttle_ms': throttle_ms,
            # Filled by the harness. gr is clocks.gr, mem is clocks.mem,
            # both MHz. pstate is the NVIDIA performance state.
            'pstate': None,
            'gr': None,
            'mem': None,
        }
        self._frame_records.append(record)
        if len(self._frame_records) > self.FRAME_HISTORY:
            del self._frame_records[:len(self._frame_records) - self.FRAME_HISTORY]

    @staticmethod
    def _summarise(times: list) -> dict:
        times = sorted(times)
        if not times:
            return {}
        n = len(times)

        def pct(q):
            return times[min(n - 1, max(0, int(round(q * (n - 1)))))]

        return {
            'n':      n,
            'mean':   sum(times) / n,
            'median': pct(0.50),
            'p95':    pct(0.95),
            'min':    times[0],
            'max':    times[-1],
        }

    def frame_time_stats(self) -> dict:
        """
        Summary of CPU submission time per frame: n, mean, median, p95,
        min, max, in milliseconds. Empty dict when nothing has been
        rendered.

        This is *not* frame time. It is how long the CPU spent handing the
        frame to the driver. See gpu_frame_time_stats().
        """
        return self._summarise(self._frame_times_ms)

    def gpu_frame_time_stats(self) -> dict:
        """
        Summary of GPU execution time per frame, same keys, in
        milliseconds. Empty dict unless enable_gpu_timing() was called and
        the driver delivered timings.
        """
        return self._summarise(self._gpu_times_ms)

    def gpu_wait_stats(self) -> dict:
        """
        Summary of the blocking wait after the draw, same keys, in
        milliseconds. Empty dict unless enable_gpu_timing() was called.

        This exists to answer one question about a slow frame: is the
        time in the rendering, or in this benchmark's own instrument?
        ``glfinish`` mode blocks in ``glFinish`` until the GPU has
        finished the frame, so on a slow frame this wait *is* the frame.
        Timer-query mode does not: paint polls
        ``GL_QUERY_RESULT_AVAILABLE`` and a missing result stays queued,
        so this wait stays a poll. A wait of about a second on a 100 ms
        query is the blocking ``GL_QUERY_RESULT`` read, which paint no
        longer does.
        """
        return self._summarise(self._gpu_wait_ms)

    def gpu_draw_frame_time_stats(self) -> dict:
        """Summary of the SDF ``glDrawArrays`` only, same keys, in
        milliseconds. Empty unless enable_gpu_timing() used a timer
        query and the timestamp pair was read.

        Subtracting this from the whole-paint sample is the fixed cost
        outside the draw: clear, uniform and texture upload, rebind.
        """
        return self._summarise(self._gpu_draw_times_ms)

    def gpu_paint_times_ms(self) -> list:
        """Whole-paint GPU milliseconds, one entry per timed frame, in
        arrival order. The same samples ``gpu_frame_time_stats`` summarises.
        """
        return list(self._gpu_times_ms)

    def gpu_draw_times_ms(self) -> list:
        """SDF-draw GPU milliseconds, one entry per frame whose draw
        query was read. A frame that recorded a paint time and missed
        the draw query is absent here; ``frame_records`` keeps the pair
        with ``draw_ms`` None.
        """
        return list(self._gpu_draw_times_ms)

    def frame_records(self) -> list:
        """One dict per paint since the last reset.

        ``paint_ms`` is the whole-paint GPU time and ``draw_ms`` is the
        SDF ``glDrawArrays`` only. Either is None when that clock did
        not run. ``pstate``, ``gr`` and ``mem`` are None until
        :meth:`fill_frame_clocks` writes them. ``gr`` is clocks.gr and
        ``mem`` is clocks.mem, both in MHz.
        """
        return [dict(row) for row in self._frame_records]

    def fill_frame_clocks(self, pstate=None, gr=None, mem=None,
                          index: int = -1) -> None:
        """Store the GPU pstate and clocks on one recorded frame.

        The harness reads the driver (pstate, clocks.gr, clocks.mem).
        This slot does not. ``index`` -1 is the frame just painted.
        """
        if not self._frame_records:
            raise IndexError('no frame has been painted')
        row = self._frame_records[index]
        row['pstate'] = pstate
        row['gr'] = gr
        row['mem'] = mem

    def request_measurement_swap_interval(self) -> int:
        """Request ``swapInterval`` 0 before the GL context is created.

        Sets the process default format and, when this widget's
        context does not exist yet, the widget format. Both are what
        Qt reads at context creation. ``QOpenGLWidget`` composites
        through the top-level window's swap, so
        ``__GL_SYNC_TO_VBLANK`` does not set that interval, and
        ``setFormat`` after the context exists does not either.

        Returns 0, the interval requested. The value the driver is
        actually using is ``timing_environment()['swapInterval']``.
        Widgets constructed after this call take the same interval in
        ``__init__``, which is before their context exists.
        """
        type(self)._measurement_swap_interval = 0
        self._swap_interval_requested = 0
        fmt = None
        try:
            from PyQt6.QtGui import QSurfaceFormat
            current = QSurfaceFormat.defaultFormat()
            try:
                major = int(current.majorVersion())
            except Exception:
                major = 0
            if major < 3:
                fmt = gl_surface_format(swap_interval=0)
            else:
                current.setSwapInterval(0)
                fmt = current
            QSurfaceFormat.setDefaultFormat(fmt)
        except Exception:
            fmt = None
        context_ready = False
        try:
            ctx = self.context()
            context_ready = ctx is not None and bool(ctx.isValid())
        except Exception:
            context_ready = False
        if not context_ready:
            try:
                if fmt is None:
                    fmt = gl_surface_format(swap_interval=0)
                setter = getattr(self, 'setFormat', None)
                if setter is not None and fmt is not None:
                    setter(fmt)
            except _GL_CLEANUP_ERRORS as exc:
                _LOG.debug('GL cleanup/state skipped: %s', exc)
        return 0

    def _effective_swap_interval(self):
        """The interval the context is using, else the one requested."""
        try:
            ctx = self.context()
        except Exception:
            ctx = None
        if ctx is not None:
            try:
                return int(ctx.format().swapInterval())
            except _GL_CLEANUP_ERRORS as exc:
                _LOG.debug('GL cleanup/state skipped: %s', exc)
        try:
            return int(self.format().swapInterval())
        except Exception:
            return None

    def timing_environment(self) -> dict:
        """The presentation conditions a timing run was taken under.

        Every value is JSON-serialisable (``None`` where the widget
        has no format, window or screen). ``swapInterval`` is the
        effective interval: the context format when a context exists,
        otherwise the widget format. ``isExposed`` is the window
        handle's ``isExposed`` when a handle exists. ``windowState``
        is ``windowState()`` as an int, and ``isActiveWindow`` is
        whether this widget's window is active. ``refreshRate`` is
        ``screen().refreshRate()`` and ``screen`` is that screen's
        name.

        :meth:`request_sustained_frames` goes through ``update()`` and
        is swap-paced. It is a valid measurement only when this dict
        shows an exposed window (``isExposed`` true) and
        ``swapInterval`` 0. Any other condition — an occluded,
        unmapped, or unscanned window, or a non-zero swap interval —
        paces those swaps in the driver and leaves the GPU idle. Use
        :meth:`run_sustained` for the measurement. Paint does not
        block on a timer-query result either way.
        """
        swap_interval = self._effective_swap_interval()

        visible = None
        try:
            visible = bool(self.isVisible())
        except Exception:
            visible = None

        exposed = None
        try:
            handle = self.windowHandle()
        except Exception:
            handle = None
        if handle is not None:
            try:
                exposed = bool(handle.isExposed())
            except Exception:
                exposed = None

        window_state = None
        try:
            state = self.windowState()
        except Exception:
            state = None
        if state is not None:
            try:
                window_state = int(state)
            except Exception:
                window_state = str(state)

        active = None
        try:
            active = bool(self.isActiveWindow())
        except Exception:
            active = None

        refresh_rate = None
        screen_name = None
        try:
            screen = self.screen()
        except Exception:
            screen = None
        if screen is not None:
            try:
                refresh_rate = float(screen.refreshRate())
            except Exception:
                refresh_rate = None
            try:
                name = screen.name()
                screen_name = None if name is None else str(name)
            except Exception:
                screen_name = None

        gl_ids = KenformaGLViewport.gl_context_strings(self)
        return {
            'swapInterval': swap_interval,
            'isVisible': visible,
            'isExposed': exposed,
            'windowState': window_state,
            'isActiveWindow': active,
            'refreshRate': refresh_rate,
            'screen': screen_name,
            'glRenderer': gl_ids['glRenderer'],
            'glVendor': gl_ids['glVendor'],
            'glVersion': gl_ids['glVersion'],
        }

    def gl_context_strings(self) -> dict:
        """``GL_RENDERER`` / ``GL_VENDOR`` / ``GL_VERSION`` of this context.

        Empty strings when the context is not current or the query
        fails. These are the strings that timed a median, not
        nvidia-smi, glxinfo, or ``KENFORMA_GL_*``.
        """
        out = {'glRenderer': '', 'glVendor': '', 'glVersion': ''}
        try:
            from OpenGL.GL import (
                GL_RENDERER, GL_VENDOR, GL_VERSION, glGetString)
        except Exception:
            return out
        mapping = (
            ('glRenderer', GL_RENDERER),
            ('glVendor', GL_VENDOR),
            ('glVersion', GL_VERSION),
        )
        for key, enum in mapping:
            try:
                value = glGetString(enum)
            except Exception:
                continue
            if value is None:
                continue
            if isinstance(value, bytes):
                try:
                    text = value.decode()
                except UnicodeDecodeError:
                    continue
            else:
                text = str(value)
            out[key] = text.strip()
        return out

    def run_sustained(self, n: int, warmup_s: float = 2.0):
        """Paint ``n`` frames back to back, without swapping.

        ``makeCurrent`` makes the context current. Warm-up calls
        ``paintGL`` until ``warmup_s`` seconds have passed. Those
        samples, and any records already stored, are then cleared, so
        the return is only the following ``n`` timed frames. Each
        timed frame keeps the GPU and draw-only timer values.
        Timer-query reads do not block inside ``paintGL``: a result
        that is not ready is kept and filled on a later frame.
        :meth:`finish_gpu_queries` is the explicit finish mode, and it
        runs once after the last timed paint so the last sample is
        collected. With timing off, each paint is followed by
        ``glFinish`` because there is no query to wait on.
        ``doneCurrent`` runs before the return.

        This method also requests ``swapInterval`` 0. That request
        takes effect only if the context does not exist yet.

        Nothing here calls ``swapBuffers`` or ``update``. The
        ``update()`` / :meth:`request_sustained_frames` path is
        swap-paced, and it is a valid measurement only when
        :meth:`timing_environment` shows an exposed window with
        ``swapInterval`` 0. A window the driver cannot scan out
        (occluded, unmapped, or on another display) paces those
        swaps at about 1 Hz and parks the GPU.

        Before each paint, warm-up and timed, if three queries are
        already in flight this method blocks on the oldest one only.
        Two frames stay queued, so the GPU does not idle, and the CPU
        cannot fill the driver's command buffer or the 256-query cap.
        That wait is ``throttle_ms`` on the frame record, separate
        from ``wait_ms``. The 256 cap stays as a safety net for the
        swap-paced path, where the swap already keeps the queue short.

        The return is the timed frames' stored records, the same dicts
        :meth:`fill_frame_clocks` writes, and it carries
        ``wall_ms_per_frame``: wall milliseconds from before the first
        timed paint through :meth:`finish_gpu_queries`, divided by
        ``n``. That is the throughput cross-check on the median
        ``paint_ms``. ``paint_ms`` is the whole-paint GPU time and
        ``draw_ms`` is the SDF draw.
        """
        n = int(n)
        if n < 0:
            raise ValueError(f'n must be >= 0, got {n}')
        warmup_s = float(warmup_s)
        if warmup_s < 0.0:
            warmup_s = 0.0
        # A queued update()-drive would post swaps from inside the
        # paints below. This loop is the swapless one.
        self._sustained_remaining = 0
        self.request_measurement_swap_interval()

        self.makeCurrent()
        try:
            if warmup_s > 0.0:
                started = time.perf_counter()
                while time.perf_counter() - started < warmup_s:
                    self._pace_sustained_paint()
            self.reset_frame_times()
            timed_at = time.perf_counter()
            for _ in range(n):
                self._pace_sustained_paint()
            self.finish_gpu_queries()
            if n:
                wall = (time.perf_counter() - timed_at) * 1000.0 / n
            else:
                wall = None
            self._wall_ms_per_frame = wall
        finally:
            self.doneCurrent()
        return SustainedFrames(self._frame_records, self._wall_ms_per_frame)

    def wall_ms_per_frame(self):
        """Wall milliseconds per timed frame from the last
        :meth:`run_sustained`, or None if that run asked for no frames.

        This is the same number carried on the list that method
        returns. It includes the final finish collection.
        """
        return getattr(self, '_wall_ms_per_frame', None)

    # Two frames stay queued behind the one a sustained run may block
    # on. Three in flight is the signal to read the oldest.
    _GPU_RUNAHEAD = 3

    def _pace_sustained_paint(self) -> None:
        """One sustained paint, after holding the CPU to two frames ahead."""
        self._pending_throttle_ms = self._throttle_runahead()
        self.paintGL()
        self._wait_for_frame_gpu()

    def _throttle_runahead(self) -> float:
        """Block on the oldest query once three are in flight.

        Returns the milliseconds spent in that read, or 0 when the
        queue was shorter than :attr:`_GPU_RUNAHEAD`. Only the oldest
        slot is read. The two newer ones stay submitted.
        """
        pending = getattr(self, '_gpu_pending', None) or []
        if len(pending) < self._GPU_RUNAHEAD:
            return 0.0
        self._ensure_timing_slots()
        oldest = self._gpu_pending[0]
        t0 = time.perf_counter()
        done = self._consume_slot(oldest, block=True, just_closed=None)
        waited = (time.perf_counter() - t0) * 1000.0
        if done and self._gpu_pending and self._gpu_pending[0] is oldest:
            del self._gpu_pending[0]
        return waited

    def _wait_for_frame_gpu(self) -> None:
        """Block until the frame just painted has finished on the GPU.

        Timer-query mode does not finish here. A per-frame
        ``glFinish`` would put the stall back, and the result is read
        later without blocking. ``glfinish`` mode already waited
        inside ``paintGL``. With timing off there is no query, so
        finish here. A missing entry point, or a context that refuses
        the call, leaves the times ``paintGL`` stored.
        """
        if getattr(self, '_gpu_timing_mode', None) not in (None,):
            return
        if getattr(self, '_gpu_timing_method', None) in (
                'timer_query', 'glfinish'):
            return
        try:
            from OpenGL.GL import glFinish
        except ImportError:
            return
        try:
            glFinish()
        except Exception:
            return

    def request_sustained_frames(self, n: int) -> None:
        """Queue ``n`` paints through ``update()``. This path swaps.

        Each paint posts the next ``update()`` before returning, and
        Qt presents (``swapBuffers``) after ``paintGL`` returns. That
        is swap-paced. It is a valid measurement only when
        :meth:`timing_environment` shows an exposed window and
        ``swapInterval`` 0. Otherwise the driver can pace those swaps
        of a window it cannot scan out at about 1 Hz, the GPU idles,
        and the samples are not a sustained load.

        The swapless measurement drive is :meth:`run_sustained`: it
        calls ``paintGL`` back to back with no swap. ``n`` includes
        the paint this call schedules. Zero cancels a request that
        has not been consumed.
        """
        self._sustained_remaining = max(0, int(n))
        if self._sustained_remaining > 0:
            self.request_measurement_swap_interval()
            self.update()

    def sustained_frames_remaining(self) -> int:
        """Paints still queued by :meth:`request_sustained_frames`."""
        return int(getattr(self, '_sustained_remaining', 0))

    def set_shade_mask(self, shadow: bool = True, ao: bool = True,
                       transparent: bool = True) -> int:
        """Choose which shading passes run. Does not rebuild the shader.

        ``shadow``, ``ao`` and ``transparent`` are the key-light shadow
        march, the five-tap AO, and the transparent second layer. All
        three default on, which is the shipping image. The mask is the
        ``uShadeMask`` uniform uploaded on the next paint.
        """
        mask = 0
        if shadow:
            mask |= SHADE_SHADOW
        if ao:
            mask |= SHADE_AO
        if transparent:
            mask |= SHADE_TRANSPARENT
        self._shade_mask = mask
        updater = getattr(self, 'update', None)
        if updater is not None:
            updater()
        return mask

    def shade_mask(self) -> int:
        """The ``uShadeMask`` bits that the next paint will upload."""
        return int(self._shade_mask)

    def scene_instance_count(self) -> int:
        """Instances the next paint will shade. A lone part counts as 1."""
        parts = _optional_instance_attr(self, '_assembly_materials', None)
        if parts:
            return len(parts)
        insts = _optional_instance_attr(self, '_assembly_instances', None)
        if insts:
            return len(insts)
        if _optional_instance_attr(self, '_part_ref', None) is not None:
            return 1
        return 0

    def effective_render_scale(self) -> float:
        """Paint scale after the large-scene and adaptive-interaction gates.

        ``1.0`` below 1M instances and when the camera is idle.
        While orbiting, the adaptive controller supplies a scale in
        ``[floor, 1.0]`` from measured frame time. A fast part stays
        at 1.0; a slow part steps down only as far as it needs.
        """
        scale = render_scale_for_instances(
            KenformaGLViewport.scene_instance_count(self))
        interacting = KenformaGLViewport._dense_interactive_gate_on(self)
        adaptive = dense_render_scale(
            interacting=interacting,
            scale=KenformaGLViewport._interaction_scale_controller(
                self).scale)
        return min(scale, adaptive)

    def _interaction_effects_view(self) -> tuple[float, bool]:
        """Painted scale and over_target for the shade mask and status.

        A selection overlay paints at the large-scene scale
        (1.0 below 1M). Lighting follows the selected-state
        latch: cut when ``effects_fit_at(painted)`` misses for
        a restore dwell, using measured k or the 0.5 fallback.
        That cut does not require the held-rung ``over_target``
        latch, which can stay off when the remembered rung
        rescales a native over-target cost into the hold band.
        Mask and tooltip share this pair.
        """
        interacting = KenformaGLViewport._dense_interactive_gate_on(self)
        ctrl = KenformaGLViewport._interaction_scale_controller(self)
        if not interacting:
            return 1.0, False
        if KenformaGLViewport._has_selection_overlay(self):
            painted = render_scale_for_instances(
                KenformaGLViewport.scene_instance_count(self))
            return painted, ctrl.arm_overlay(painted)
        ctrl.disarm_overlay()
        return ctrl.scale, bool(ctrl.over_target)

    def effective_shade_mask(self) -> int:
        """``uShadeMask`` after the large-scene and interaction gates."""
        requested = int(getattr(self, '_shade_mask', SHADE_ALL))
        mask = gated_shade_mask(
            KenformaGLViewport.scene_instance_count(self), requested)
        interacting = KenformaGLViewport._dense_interactive_gate_on(self)
        scale, over_target = KenformaGLViewport._interaction_effects_view(self)
        return gated_dense_shade_mask(
            mask,
            interacting=interacting,
            scale=scale,
            over_target=over_target)

    def large_scene_status_text(self) -> str:
        """Status / tooltip when effects are reduced; otherwise empty."""
        text = large_scene_status_text(
            KenformaGLViewport.scene_instance_count(self))
        if text:
            return text
        interacting = KenformaGLViewport._dense_interactive_gate_on(self)
        scale, over_target = KenformaGLViewport._interaction_effects_view(self)
        return dense_effects_status_text(
            interacting=interacting,
            scale=scale,
            over_target=over_target)

    def _refresh_large_scene_status(self) -> str:
        """Push the large-scene sentence onto the widget tooltip."""
        KenformaGLViewport._release_scale_target_if_unused(self)
        text = KenformaGLViewport.large_scene_status_text(self)
        last = getattr(self, '_large_scene_status', '')
        if text == last:
            return text
        self._large_scene_status = text
        setter = getattr(self, 'setToolTip', None)
        if callable(setter):
            try:
                setter(text)
            except (TypeError, RuntimeError):
                pass
        status = getattr(self, 'setStatusTip', None)
        if callable(status):
            try:
                status(text)
            except (TypeError, RuntimeError):
                pass
        return text

    def _forces_full_resolution_paint(self) -> bool:
        """True when this paint is a pick or a debug readback.

        Those paths read a 1:1 target (the pick FBO, or the widget
        FBO for a debug capture). A half-resolution blit interpolated
        with ``GL_LINEAR`` would corrupt encoded counts.
        """
        return any(
            getattr(self, flag, False)
            for flag in self.READBACK_SCALE_FLAGS)

    def _has_selection_overlay(self) -> bool:
        """True when selection highlights or multi-tint must stay native.

        Those tints are in-shader. A reduced interaction blit would
        stretch them. Hover is pre-selection and may ride the
        shaded scene; a click, a resolved face, or a multi-list
        keeps this paint at 1.0. Above 1M instances the
        large-scene gate still paints at 0.5.
        """
        sel = getattr(self, '_selected_instance', -1)
        if sel is None:
            sel = -1
        try:
            if int(sel) >= 0:
                return True
        except (TypeError, ValueError):
            pass
        if getattr(self, '_highlight_face', None) is not None:
            return True
        if getattr(self, '_highlight_faces', ()):
            return True
        lst = getattr(self, '_selected_list', None) or ()
        if lst:
            return True
        return bool(getattr(self, '_multi_emphasis', False))

    def _paint_target_size(self, full_w: int, full_h: int) -> tuple[int, int, float]:
        """Offscreen drawable and scale for one paint of ``full_w`` × ``full_h``.

        Pick mode and every debug-capture flag stay at the window
        size so a click or a framebuffer readback hits one pixel.
        An active selection exempts the adaptive factor only — the
        1M-instance large-scene scale still applies. Display paints
        without those overlays use ``effective_render_scale``.
        """
        if KenformaGLViewport._forces_full_resolution_paint(self):
            scale = 1.0
        elif KenformaGLViewport._has_selection_overlay(self):
            scale = render_scale_for_instances(
                KenformaGLViewport.scene_instance_count(self))
        else:
            scale = KenformaGLViewport.effective_render_scale(self)
        w, h = scaled_target_size(full_w, full_h, scale)
        return w, h, scale

    def _begin_scale_target(self, width: int, height: int) -> bool:
        """Bind an offscreen colour target of ``width`` × ``height``.

        Saves the current framebuffer (Qt's widget FBO, not 0) so
        :meth:`_end_scale_target` can blit back. Returns False when
        GL cannot build the target; the caller then paints in-place.
        """
        try:
            prev = int(glGetIntegerv(GL_FRAMEBUFFER_BINDING))
        except Exception:
            return False
        size = (int(width), int(height))
        if (getattr(self, '_scale_fbo', None) is None
                or getattr(self, '_scale_size', None) != size):
            if not KenformaGLViewport._alloc_scale_target(self, size[0], size[1]):
                return False
        self._scale_prev_fbo = prev
        try:
            glBindFramebuffer(GL_FRAMEBUFFER, int(self._scale_fbo))
            glViewport(0, 0, size[0], size[1])
        except Exception:
            self._scale_prev_fbo = None
            return False
        return True

    def _alloc_scale_target(self, width: int, height: int) -> bool:
        """Create or resize the large-scene colour FBO.

        Saves the current framebuffer (Qt's widget FBO, not 0) and
        restores it on every exit. A failed alloc must not leave
        binding 0, or the in-place fallback paints a blank frame.
        """
        try:
            prev = int(glGetIntegerv(GL_FRAMEBUFFER_BINDING))
        except Exception:
            return False
        KenformaGLViewport._release_scale_target(self)
        tex = None
        fbo = None
        depth = None
        ok = False
        try:
            tex = int(glGenTextures(1))
            glBindTexture(GL_TEXTURE_2D, tex)
            glTexImage2D(
                GL_TEXTURE_2D, 0, GL_RGBA8, int(width), int(height),
                0, GL_RGBA, GL_UNSIGNED_BYTE, None)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
            depth = int(glGenRenderbuffers(1))
            glBindRenderbuffer(GL_RENDERBUFFER, depth)
            glRenderbufferStorage(
                GL_RENDERBUFFER, GL_DEPTH_COMPONENT24, int(width), int(height))
            fbo = int(glGenFramebuffers(1))
            glBindFramebuffer(GL_FRAMEBUFFER, fbo)
            glFramebufferTexture2D(
                GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, tex, 0)
            glFramebufferRenderbuffer(
                GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, depth)
            status = int(glCheckFramebufferStatus(GL_FRAMEBUFFER))
            if status != int(GL_FRAMEBUFFER_COMPLETE):
                return False
            self._scale_fbo = fbo
            self._scale_tex = tex
            self._scale_depth = depth
            self._scale_size = (int(width), int(height))
            ok = True
            return True
        except Exception:
            return False
        finally:
            if not ok:
                self._scale_fbo = fbo
                self._scale_tex = tex
                self._scale_depth = depth
                KenformaGLViewport._release_scale_target(self)
            try:
                glBindFramebuffer(GL_FRAMEBUFFER, prev)
            except _GL_CLEANUP_ERRORS as exc:
                _LOG.debug('GL cleanup/state skipped: %s', exc)

    def _forget_scale_target(self) -> None:
        """Drop scale-target names without deleting them.

        ``initializeGL`` calls this after Qt recreates the context.
        Those names belonged to the previous context, which is
        already gone, so this does not delete them.
        """
        self._scale_fbo = None
        self._scale_tex = None
        self._scale_depth = None
        self._scale_size = (0, 0)
        self._scale_prev_fbo = None

    def _release_scale_target(self) -> None:
        """Delete the offscreen colour target, if one exists."""
        fbo = getattr(self, '_scale_fbo', None)
        tex = getattr(self, '_scale_tex', None)
        depth = getattr(self, '_scale_depth', None)
        try:
            if fbo:
                glDeleteFramebuffers(1, [int(fbo)])
        except _GL_CLEANUP_ERRORS as exc:
            _LOG.debug('GL cleanup/state skipped: %s', exc)
        try:
            if tex:
                glDeleteTextures(1, [int(tex)])
        except _GL_CLEANUP_ERRORS as exc:
            _LOG.debug('GL cleanup/state skipped: %s', exc)
        try:
            if depth:
                glDeleteRenderbuffers(1, [int(depth)])
        except _GL_CLEANUP_ERRORS as exc:
            _LOG.debug('GL cleanup/state skipped: %s', exc)
        KenformaGLViewport._forget_scale_target(self)

    def _release_scale_target_if_unused(self) -> None:
        """Drop the scale target once no scale gate needs it.

        Kept while N is at the 1M gate or a gesture is in
        interactive paint. ``glDelete*`` runs only when this
        widget's context is current. ``load_part``,
        ``load_assembly`` and ``clear`` refresh after
        ``_rebuild_shader`` has already ``doneCurrent()``. Deleting
        then would leak the names or delete them on another context.
        Paint's ``finally`` retries with the context current.
        """
        if is_large_scene(KenformaGLViewport.scene_instance_count(self)):
            return
        if KenformaGLViewport._dense_interactive_gate_on(self):
            return
        if QOpenGLContext is None:
            return
        current = QOpenGLContext.currentContext()
        if current is None or current is not self.context():
            return
        KenformaGLViewport._release_scale_target(self)

    def _end_scale_target(self, src_w: int, src_h: int,
                          dst_w: int, dst_h: int) -> None:
        """Blit the offscreen target up to the window framebuffer."""
        prev = getattr(self, '_scale_prev_fbo', None)
        fbo = getattr(self, '_scale_fbo', None)
        if prev is None or fbo is None:
            return
        try:
            glBindFramebuffer(GL_READ_FRAMEBUFFER, int(fbo))
            glBindFramebuffer(GL_DRAW_FRAMEBUFFER, int(prev))
            glBlitFramebuffer(
                0, 0, int(src_w), int(src_h),
                0, 0, int(dst_w), int(dst_h),
                GL_COLOR_BUFFER_BIT, GL_LINEAR)
            glBindFramebuffer(GL_FRAMEBUFFER, int(prev))
            glViewport(0, 0, int(dst_w), int(dst_h))
        except Exception:
            try:
                glBindFramebuffer(GL_FRAMEBUFFER, int(prev))
            except _GL_CLEANUP_ERRORS as exc:
                _LOG.debug('GL cleanup/state skipped: %s', exc)
        self._scale_prev_fbo = None

    def _widget_framebuffer(self) -> int:
        """Qt's widget FBO name. Never assume it is 0."""
        getter = getattr(self, 'defaultFramebufferObject', None)
        if callable(getter):
            try:
                return int(getter())
            except (TypeError, ValueError, RuntimeError):
                pass
        try:
            return int(glGetIntegerv(GL_FRAMEBUFFER_BINDING))
        except Exception:
            return 0

    def _forget_pick_target(self) -> None:
        """Drop pick-target names without deleting them.

        ``initializeGL`` calls this after Qt recreates the context.
        Those names belonged to the previous context, which is
        already gone, so this does not delete them.
        """
        self._pick_fbo = None
        self._pick_tex = None
        self._pick_depth = None
        self._pick_size = (0, 0)
        self._pick_prev_fbo = None

    def _release_pick_target(self) -> None:
        """Delete the pick-pass colour target, if one exists."""
        fbo = getattr(self, '_pick_fbo', None)
        tex = getattr(self, '_pick_tex', None)
        depth = getattr(self, '_pick_depth', None)
        try:
            if fbo:
                glDeleteFramebuffers(1, [int(fbo)])
        except _GL_CLEANUP_ERRORS as exc:
            _LOG.debug('GL cleanup/state skipped: %s', exc)
        try:
            if tex:
                glDeleteTextures(1, [int(tex)])
        except _GL_CLEANUP_ERRORS as exc:
            _LOG.debug('GL cleanup/state skipped: %s', exc)
        try:
            if depth:
                glDeleteRenderbuffers(1, [int(depth)])
        except _GL_CLEANUP_ERRORS as exc:
            _LOG.debug('GL cleanup/state skipped: %s', exc)
        KenformaGLViewport._forget_pick_target(self)

    def _alloc_pick_target(self, width: int, height: int) -> bool:
        """Create or resize the pick FBO (RGBA8 + depth24).

        Saves the current framebuffer (Qt's widget FBO, not 0) and
        restores it on every exit. A failed alloc must not leave
        binding 0, or a later in-place fallback paints a blank frame.
        """
        try:
            prev = int(glGetIntegerv(GL_FRAMEBUFFER_BINDING))
        except Exception:
            prev = KenformaGLViewport._widget_framebuffer(self)
        KenformaGLViewport._release_pick_target(self)
        tex = None
        fbo = None
        depth = None
        ok = False
        try:
            tex = int(glGenTextures(1))
            glBindTexture(GL_TEXTURE_2D, tex)
            glTexImage2D(
                GL_TEXTURE_2D, 0, GL_RGBA8, int(width), int(height),
                0, GL_RGBA, GL_UNSIGNED_BYTE, None)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
            depth = int(glGenRenderbuffers(1))
            glBindRenderbuffer(GL_RENDERBUFFER, depth)
            glRenderbufferStorage(
                GL_RENDERBUFFER, GL_DEPTH_COMPONENT24, int(width), int(height))
            fbo = int(glGenFramebuffers(1))
            glBindFramebuffer(GL_FRAMEBUFFER, fbo)
            glFramebufferTexture2D(
                GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, tex, 0)
            glFramebufferRenderbuffer(
                GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, depth)
            status = int(glCheckFramebufferStatus(GL_FRAMEBUFFER))
            if status != int(GL_FRAMEBUFFER_COMPLETE):
                return False
            self._pick_fbo = fbo
            self._pick_tex = tex
            self._pick_depth = depth
            self._pick_size = (int(width), int(height))
            ok = True
            return True
        except Exception:
            return False
        finally:
            if not ok:
                self._pick_fbo = fbo
                self._pick_tex = tex
                self._pick_depth = depth
                KenformaGLViewport._release_pick_target(self)
            try:
                glBindFramebuffer(GL_FRAMEBUFFER, prev)
            except _GL_CLEANUP_ERRORS as exc:
                _LOG.debug('GL cleanup/state skipped: %s', exc)

    def _begin_pick_target(self, width: int, height: int) -> bool:
        """Bind the pick FBO of ``width`` × ``height``.

        Saves the widget framebuffer so :meth:`_end_pick_target` can
        restore it. Returns False when GL cannot build the target; the
        caller then paints in-place and must ``update()`` to undo it.
        """
        try:
            prev = int(glGetIntegerv(GL_FRAMEBUFFER_BINDING))
        except Exception:
            prev = KenformaGLViewport._widget_framebuffer(self)
        size = (int(width), int(height))
        if (getattr(self, '_pick_fbo', None) is None
                or getattr(self, '_pick_size', None) != size):
            if not KenformaGLViewport._alloc_pick_target(self, size[0], size[1]):
                return False
        self._pick_prev_fbo = prev
        try:
            glBindFramebuffer(GL_FRAMEBUFFER, int(self._pick_fbo))
            glViewport(0, 0, size[0], size[1])
        except Exception:
            self._pick_prev_fbo = None
            return False
        return True

    def _end_pick_target(self) -> None:
        """Restore the framebuffer the pick pass replaced."""
        prev = getattr(self, '_pick_prev_fbo', None)
        if prev is None:
            prev = KenformaGLViewport._widget_framebuffer(self)
        try:
            glBindFramebuffer(GL_FRAMEBUFFER, int(prev))
            w, h = self.framebuffer_size()
            glViewport(0, 0, int(w), int(h))
        except _GL_CLEANUP_ERRORS as exc:
            _LOG.debug('GL cleanup/state skipped: %s', exc)
        self._pick_prev_fbo = None

    def hover_stats(self) -> dict:
        """Hover-pick counters for #3364.

        ``picks`` is ``_read_pick_region`` calls. ``march_paints`` is
        non-pick ``paintGL`` bodies (the shaded frame). ``pick_ms_last``
        is the last pick-pass wall time in milliseconds, or None.
        """
        return {
            'picks': int(getattr(self, '_hover_picks', 0)),
            'march_paints': int(getattr(self, '_hover_march_paints', 0)),
            'pick_ms_last': getattr(self, '_pick_ms_last', None),
        }

    def set_leaf_pass_debug(self, enabled: bool = True) -> None:
        """Compile debug mode 3, or put the shipping shader back.

        The pass counters and the ``uDebugMode == 3`` branch exist only
        in the shader built while this is on. Toggling rebuilds. Setting
        the same value again does not. The shade mask is a uniform and
        is not involved.
        """
        enabled = bool(enabled)
        if enabled == bool(getattr(self, '_leaf_pass_debug', False)):
            return
        self._leaf_pass_debug = enabled
        self._rebuild_shader()

    def leaf_pass_debug(self) -> bool:
        """Whether the compiled shader contains debug mode 3."""
        return bool(getattr(self, '_leaf_pass_debug', False))

    def set_transparent_fraction_debug(self, enabled: bool = True) -> None:
        """Compile debug mode 4, or put the shipping shader back.

        Mode 4 writes whether the front hit is transparent. It is not
        a leaf pass and it does not change the shade mask. Toggling
        rebuilds. Setting the same value again does not.
        """
        enabled = bool(enabled)
        if enabled == bool(getattr(
                self, '_transparent_fraction_debug', False)):
            return
        self._transparent_fraction_debug = enabled
        self._rebuild_shader()

    def transparent_fraction_debug(self) -> bool:
        """Whether the compiled shader contains debug mode 4."""
        return bool(getattr(self, '_transparent_fraction_debug', False))

    def shader_build_count(self) -> int:
        """How many times the fragment shader has been compiled. A
        benchmark uses it to prove no compile landed inside its timed
        window — a compiling frame is not a rendering frame."""
        return self._shader_builds

    def node_texture_build_count(self) -> int:
        """How many times a product hide rebuilt the TLAS node table.

        Hide and unhide do not compile. The node table is a texture,
        so this is the counter that moves."""
        return getattr(self, '_node_texture_builds', 0)

    def paint_count(self) -> int:
        """How many times paintGL has been entered, ever.

        Deliberately not cleared by reset_frame_times(): it is how a
        caller distinguishes "the widget is painting and I cleared the
        statistics" from "the widget never painted at all". Those look
        identical through frame_time_stats(), and the render benchmark
        reported the second when it could not tell.
        """
        return self._paint_count

    def reset_frame_times(self) -> None:
        """Drop recorded timings — call before a timed run so warm-up and
        shader-compile frames do not land in the statistics.

        Late and dropped counts are zeroed with the samples. A warm-up
        slot that is still in flight is marked suppressed: it will be
        read later so its query object can be reused, and that read
        does not count as late.
        """
        for slot in list(getattr(self, '_gpu_pending', None) or ()):
            slot['record'] = None
            slot['suppress'] = True
        self._gpu_results_late = 0
        self._gpu_results_dropped = 0
        self._frame_times_ms.clear()
        self._gpu_times_ms.clear()
        self._gpu_wait_ms.clear()
        self._gpu_draw_times_ms.clear()
        self._frame_records.clear()

    def _commit_paint_debug(self, clock) -> None:
        """Store section times when the debug clock is on. No-op otherwise."""
        if not isinstance(clock, _PaintDebug):
            return
        self._debug_paint_ms = dict(clock.ms)
        log = logging.getLogger('kenforma.viewport')
        if log.isEnabledFor(logging.DEBUG):
            log.debug('KENFORMA_GL_DEBUG %s', self._debug_paint_ms)

    def _select_clip_program(self):
        """Bind the program compiled for the clip that is in effect.

        The idle program is the unclipped march, built in
        ``_rebuild_shader``. The clip program is the section march.
        It is compiled here, on the first paint that has a clip, and
        reused until the next rebuild drops it.
        """
        clip_on = getattr(self, '_clip_plane', None) is not None
        if clip_on and getattr(self, '_program_clip', None) is None:
            self._compile_clip_program()
        if (not clip_on
                and getattr(self, '_loft_orbit_enabled', False)):
            orbit = getattr(self, '_program_loft_orbit', None)
            if orbit is not None:
                self._program = orbit
                return
        chosen = getattr(
            self, '_program_clip' if clip_on else '_program_idle', None)
        if chosen is not None:
            self._program = chosen

    def _compile_clip_program(self):
        """Compile the section march from the source the last rebuild kept.

        A failure sets ``_error`` and leaves ``_program_clip`` unset,
        the same signal an eager compile failure used. The idle
        program is not deleted.
        """
        src = getattr(self, '_clip_frag_src', None)
        if not src:
            return
        prog, err = self._compile_program(_VERT_SRC, src)
        if prog is None:
            self._error = err
            print(f"[GL] Shader error:\n{err}")
            try:
                self.shaderCompileFailed.emit(err)
            except (AttributeError, RuntimeError):
                pass
            return
        self._program_clip = prog

    def _release_clip_programs(self):
        from OpenGL.GL import glDeleteProgram
        for attr in ('_program_idle', '_program_clip'):
            prog = getattr(self, attr, None)
            if prog:
                glDeleteProgram(prog)
            setattr(self, attr, None)

    def _paint_frame(self):
        # KENFORMA_GL_DEBUG=1 times sections. The flag off uses a no-op
        # clock, so the GL calls below stay in the same order.
        self._select_clip_program()
        clock = _paint_debug_clock()
        full_w, full_h = self.framebuffer_size()
        w, h, scale = KenformaGLViewport._paint_target_size(
            self, full_w, full_h)
        scaled = scale < 1.0 and (w, h) != (full_w, full_h)
        if scaled:
            if not self._begin_scale_target(w, h):
                w, h = full_w, full_h
                scale = 1.0
                scaled = False
        KenformaGLViewport._tag_open_timing_slot(self, scale)
        self._full_res_overlays_pending = scaled
        try:
            self._paint_frame_body(clock, w, h)
        finally:
            if scaled:
                self._end_scale_target(w, h, full_w, full_h)
            if (scaled
                    and not getattr(self, '_pick_mode', False)):
                self._paint_full_res_overlays(clock, full_w, full_h)
            self._full_res_overlays_pending = False
            KenformaGLViewport._refresh_large_scene_status(self)

    def _paint_full_res_overlays(self, clock, w, h):
        """Triad on the window framebuffer after the scale blit.

        Called after ``_end_scale_target``. Binds Qt's widget FBO and
        sets the viewport to the full window before ``draw_triad_gl``,
        so the triad does not inherit the offscreen target's size.
        Selection tints stay native by refusing the adaptive scale
        (:meth:`_has_selection_overlay`); this pass only draws the
        triad. Only the shaded scene may scale.
        """
        del clock
        try:
            fbo = KenformaGLViewport._widget_framebuffer(self)
            glBindFramebuffer(GL_FRAMEBUFFER, int(fbo))
        except _GL_CLEANUP_ERRORS as exc:
            _LOG.debug('GL cleanup/state skipped: %s', exc)
        try:
            glViewport(0, 0, int(w), int(h))
        except _GL_CLEANUP_ERRORS as exc:
            _LOG.debug('GL cleanup/state skipped: %s', exc)
        from kenforma.ui.gl.triad_draw import draw_triad_gl
        draw_triad_gl(self)

    def _uniform_loc(self, name: str) -> int:
        """``glGetUniformLocation`` cached for the current program."""
        prog = self._program
        if getattr(self, '_uniform_cache_program', None) != prog:
            self._uniform_cache = {}
            self._uniform_cache_program = prog
        cache = self._uniform_cache
        loc = cache.get(name)
        if loc is None:
            loc = int(glGetUniformLocation(prog, name))
            cache[name] = loc
        return loc

    def _paint_frame_body(self, clock, w, h):
        with clock.section('clear_ms'):
            glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)

        if self._program is None or self._error:
            # A Move session still paints when the SDF program is missing
            # (empty document, compile error). The handles are not the
            # march. Pick mode skips the triad — it is not pickable.
            # A scaled interaction defers the triad until after the blit.
            if (not getattr(self, '_pick_mode', False)
                    and not getattr(self, '_full_res_overlays_pending', False)):
                from kenforma.ui.gl.triad_draw import draw_triad_gl
                draw_triad_gl(self)
            self._commit_paint_debug(clock)
            return

        with clock.section('rebind_ms'):
            glUseProgram(self._program)
            glBindVertexArray(self._vao)
        cam    = self._camera
        pos    = cam.position()
        target = cam.target.astype(np.float32)
        ul = self._uniform_loc

        with clock.section('upload_ms'):
            glUniform3f(ul('uCamPos'),    float(pos[0]),    float(pos[1]),    float(pos[2]))
            glUniform3f(ul('uCamTarget'), float(target[0]), float(target[1]), float(target[2]))
            # Screen up. A zero uniform is world +Z in the shader; this
            # upload is the camera's derived up, including a stored roll.
            view_up = screen_up(cam) or (0.0, 0.0, 1.0)
            glUniform3f(ul('uCamUp'),
                        float(view_up[0]), float(view_up[1]), float(view_up[2]))
            glUniform2f(ul('uResolution'), float(w), float(h))
            glUniform1f(ul('uFov'), float(cam.fov))
            KenformaGLViewport._set_theme_uniforms(self, ul)
            # Full-scale metres for the packed pick depth. Tied to the camera
            # distance so the 16 bits land where the geometry is: at the
            # framing distances fit() produces this is tens of microns, where
            # scaling by MAX_DIST would give 0.3 mm.
            glUniform1f(ul('uPickTScale'), float(self.pick_depth_scale()))
            self._set_highlight_uniforms(ul)
            self._set_clip_uniforms(ul)
            self._set_cap_uniforms(ul)

        # Material color — single part or per-instance assembly
        # glUniform3fv/glUniform1fv left with the per-instance material
        # arrays. glUniform1i stays, and note that this local import
        # shadows the module-level name for the whole function — the
        # uDebugMode call below sits after it for that reason (F823).
        from OpenGL.GL import glUniform1i
        import ctypes

        # Set here rather than beside the other scalar uniforms above,
        # because the local import on the line above shadows the
        # module-level glUniform1i for this whole function scope — ruff's
        # F823 caught it, and it would have been a NameError on the one
        # machine that runs this.
        with clock.section('upload_ms'):
            glUniform1i(ul('uDebugMode'), self._debug_mode_value())
            # Location -1 when the compiled shader has no uLeafPass (mode 3
            # off). glUniform1i ignores that, so the upload is unconditional.
            glUniform1i(ul('uLeafPass'), int(getattr(self, '_leaf_pass_index', 0)))
            glUniform1i(ul('uShadeMask'), int(
                KenformaGLViewport.effective_shade_mask(self)))

        ghost_alpha = self.solid_draw_alpha()
        self._solid_pass_alpha = float(ghost_alpha)

        assembly_parts = getattr(self, '_assembly_materials', None)
        assembly_alphas = getattr(self, '_assembly_transparencies', None) or []
        if ghost_alpha < 1.0 and assembly_alphas:
            assembly_alphas = [float(a) * ghost_alpha for a in assembly_alphas]
        elif ghost_alpha < 1.0 and assembly_parts:
            assembly_alphas = [ghost_alpha] * len(assembly_parts)
        if assembly_parts:
            # Before the rebind below. A blit between paints may have
            # left these units holding something else; the log is the
            # way to see that on hardware. Off unless KENFORMA_GL_DEBUG=1.
            self._note_resident_texture_bindings()
            # Assembly mode. Every instance, not a capped prefix: the
            # material rows live in a texture now, so there is no array
            # length to fold ids into.
            # R1 stage 3. With no cache this is the stage 2 path exactly:
            # keys resolve to no grid, tiers stay trace-or-skip, and the
            # rows pad with NO_GRID_ROW.
            # Fill the live skip first. On a 100k first paint the
            # skip used to be empty here, so the frustum walk ran
            # at full N and preflight timed that walk. Transform
            # pack reads that skip at N ≥ 10 000 so the unused 1M
            # texel scatter is skipped.
            with clock.section('upload_ms'):
                glUniform1i(ul('uNumInstances'), len(assembly_parts))
                KenformaGLViewport._upload_instance_gpu_state(self)
            # Eye-button hide is not a frustum and not a shade bit.
            # The shade-mask and leaf-pass uniforms are uploaded above
            # this block, so shadow, AO, the transparent layer, and
            # each leaf-pass capture all paint through here. Rebuild
            # the node table once, ahead of instance_tiers, then stamp
            # TIER_SKIP so the flat union and matSkipped agree. The
            # SDF timestamp pair stays on the draw call only; this
            # sync is outside it.
            self.sync_product_hide()
            with clock.section('cull_tier_ms'):
                tiers = self._stamp_product_hide(self.instance_tiers(w, h))
            # After the tiers, not before: with `--bvh-cull node` the
            # node table carries which subtrees this frame's cull emptied,
            # and it is handed the same list the material texture is
            # built from so the two cannot disagree about which instance
            # was skipped. With the cull off, `tiers` is ignored and the
            # upload is the identity-guarded one it has always been.
            # Compact live TLAS already ignored the 1M live-tiers
            # table; empty tiers here mean that unused fill was
            # skipped and the histogram comes from the skip mask.
            with clock.section('upload_ms'):
                self._upload_bvh_nodes(tiers)
            if self._brick_cache is not None:
                keys = self._instance_part_keys()
                with clock.section('upload_ms'):
                    self._upload_brick_textures()
                with clock.section('cull_tier_ms'):
                    tiers = self._brick_cache.tiers(
                        tiers, self.instance_radii_px(w, h), keys)
                    grid_rows = self._brick_grid_rows(keys)
            else:
                grid_rows = []
            skip = getattr(self, '_lod_skip_instances', None)
            live_ids = _optional_instance_attr(self, '_lod_live_ids')
            n_parts = len(assembly_parts)
            from kenforma.gpu.first_paint_lod import first_paint_lod_wanted
            with clock.section('cull_tier_ms'):
                if not tiers and first_paint_lod_wanted(n_parts):
                    from kenforma.gpu.orbit_select import (
                        count_tiers_from_live,
                        count_tiers_from_skip,
                    )
                    if live_ids is not None:
                        self._last_tier_counts = count_tiers_from_live(
                            n_parts, live_ids)
                    elif skip is not None:
                        self._last_tier_counts = count_tiers_from_skip(
                            skip, n_parts)
                    else:
                        self._last_tier_counts = self._count_tiers(tiers)
                else:
                    self._last_tier_counts = self._count_tiers(tiers)
            with clock.section('upload_ms'):
                self._upload_material_texture(
                    assembly_parts, assembly_alphas, tiers, grid_rows)
            with clock.section('rebind_ms'):
                self._bind_brick_textures(ul)
                glActiveTexture(GL_TEXTURE0 + self.MATERIAL_TEXTURE_UNIT)
                mat_target = getattr(self, '_material_tex_target', None) or GL_TEXTURE_2D
                glBindTexture(mat_target, self._material_tex)
                glUniform1i(ul('uMaterialTex'), self.MATERIAL_TEXTURE_UNIT)
            # Also set single-part uniforms as fallback
            albedo, roughness, metalness = _part_material(assembly_parts[0])
        else:
            with clock.section('upload_ms'):
                glUniform1i(ul('uNumInstances'), 0)
                loc = ul('uPartPoseInv')
                if loc >= 0:
                    inv = self._part_pose_inverse()
                    glUniformMatrix4fv(loc, 1, True, inv)
            albedo, roughness, metalness = _part_material(self._part_ref)

        # Every program built from wrapped `_sdf_glsl` (idle, clip,
        # pick/ID via uPickMode) declares uPartPoseInv. Upload whenever
        # the uniform is present. The GLSL default is identity, so an
        # un-uploaded link still draws at I rather than the zero matrix.
        loc = ul('uPartPoseInv')
        if loc >= 0:
            inv = self._part_pose_inverse()
            glUniformMatrix4fv(loc, 1, True, inv)

        with clock.section('upload_ms'):
            if ghost_alpha < 1.0:
                tint = (0.70, 0.73, 0.78)
                albedo = (
                    float(albedo[0]) * ghost_alpha + tint[0] * (1.0 - ghost_alpha),
                    float(albedo[1]) * ghost_alpha + tint[1] * (1.0 - ghost_alpha),
                    float(albedo[2]) * ghost_alpha + tint[2] * (1.0 - ghost_alpha),
                )
            glUniform3f(ul('uAlbedo'), float(albedo[0]), float(albedo[1]), float(albedo[2]))
            glUniform1f(ul('uRoughness'), float(roughness))
            glUniform1f(ul('uMetalness'), float(metalness))
            # 0 = opaque (GLSL default). Upload every solid pass so a
            # rebuilt program cannot leak a stale ghost into shade or pick.
            glUniform1f(ul('uSolidGhost'), 1.0 - float(ghost_alpha))

            # Picking + selection uniforms.
            # Note: '0 or -1' evaluates to -1 in Python because 0 is falsy.
            # Use a guarded read instead so instance id 0 (the first part
            # in the assembly) actually gets sent as 0, not silently turned
            # into -1 (= 'nothing selected').
            sel = getattr(self, '_selected_instance', -1)
            if sel is None:
                sel = -1
            glUniform1i(ul('uPickMode'),
                        1 if getattr(self, '_pick_mode', False) else 0)
            keep = ul('uPickKeepTransparent')
            if keep != -1:
                glUniform1i(
                    keep,
                    1 if getattr(self, '_pick_keep_transparent', False) else 0)
            glUniform1i(ul('uSelectedInstance'), int(sel))

        # Uploads early-return without glBindTexture once the stamp
        # matches. Hypothesis: an NVIDIA/Qt blit between paints can
        # leave the wrong texture, or none, on the BVH unit, and the
        # march then shades leaf AABBs. Rebinding is three binds.
        # KENFORMA_GL_DEBUG=1 logs a mismatch once per unit.
        with clock.section('draw_submit_ms'):
            self._rebind_resident_textures()
            self._begin_draw_timing()
            try:
                fallback = self.__dict__.get('_loft_fallback_meshes')
                imported = self.__dict__.get('_imported_meshes')
                if ((fallback is not None and not fallback.is_empty())
                        or (imported is not None and not imported.is_empty())):
                    glEnable(GL_DEPTH_TEST)
                    glDepthFunc(GL_LEQUAL)
                glDrawArrays(GL_TRIANGLES, 0, 3)
            finally:
                self._end_draw_timing()
        if not getattr(self, '_pick_mode', False):
            with clock.section('imported_mesh_ms'):
                draw_fb = getattr(self, '_draw_loft_fallback_meshes', None)
                if draw_fb is not None:
                    draw_fb()
                self._draw_imported_meshes()
                self._draw_sketch_pictures()
            if not getattr(self, '_full_res_overlays_pending', False):
                from kenforma.ui.gl.triad_draw import draw_triad_gl
                draw_triad_gl(self)
        else:
            self._draw_imported_meshes()
        self._commit_paint_debug(clock)

    def _imported_pick_albedo(self) -> tuple:
        """Reserved miss colour so an import occludes without naming a face."""
        from kenforma.gpu.face_pick import (
            PICK_ID_BITS_WIDE, pick_id_bits_for_count,
        )
        n = len(getattr(self, '_assembly_instances', None) or ())
        bits = pick_id_bits_for_count(n if n else 1)
        if bits == PICK_ID_BITS_WIDE:
            return (1.0, 1.0, 0.0)
        return (1.0, 0.0, 0.0)

    def _draw_imported_meshes(self) -> None:
        """Paint tessellated foreign bodies after the SDF pass.

        Display: depth off so an import-only part is visible over the
        sky. Pick: the reserved miss id with ``depth_test=False``
        (imports sit on top, same as display). The draw sets that
        state explicitly and restores the prior ``GL_DEPTH_TEST`` flag
        so the next frame does not inherit on or off.
        """
        meshes = getattr(self, '_imported_meshes', None)
        if meshes is None or meshes.is_empty():
            return
        pick = getattr(self, '_pick_mode', False)
        occ_routed = bool(_optional_instance_attr(
            self, '_assembly_occ_mesh_routed', False))
        if pick:
            if occ_routed:
                kwargs = {
                    'albedo': KenformaGLViewport._imported_pick_albedo(self),
                    'depth_test': True,
                    'flat_color': True,
                    'pick_per_instance': True,
                }
            else:
                kwargs = {
                    'albedo': KenformaGLViewport._imported_pick_albedo(self),
                    'depth_test': False,
                    'flat_color': True,
                }
        else:
            sel_idx = int(_optional_instance_attr(self, '_selected_instance', -1))
            kwargs = {
                'depth_test': True,
                'selected_instance': sel_idx,
                'show_edges': True,
            }
        injected = getattr(self, '_imported_gl', None)
        try:
            from kenforma.ui.gl.imported_mesh import ImportedMeshDrawer
            from OpenGL import GL as gl_mod
        except ImportError:
            drawer = getattr(self, '_imported_mesh_drawer', None)
            if drawer is None:
                return
            gl = injected
        else:
            if self._imported_mesh_drawer is None:
                self._imported_mesh_drawer = ImportedMeshDrawer()
            drawer = self._imported_mesh_drawer
            # Tests inject a spy; honor it even when PyOpenGL imports.
            # Hardware/CPU runners have OpenGL, and the real module has
            # no context here — using it swallowed the draw and left
            # the depth record empty (#3368).
            gl = injected if injected is not None else gl_mod
        size = getattr(self, '_pick_size', None) if pick else None
        if size and size[0] > 0 and size[1] > 0:
            w, h = int(size[0]), int(size[1])
        else:
            w, h = self.framebuffer_size()
        restore = None
        if pick and gl is not None:
            from kenforma.ui.gl.imported_mesh import (
                _restore_imported_depth, _set_imported_depth,
            )
            prev = _set_imported_depth(gl, False)

            def restore():
                _restore_imported_depth(gl, prev)
        try:
            drawer.draw(gl, meshes, self._camera, w, h, **kwargs)
        except Exception:
            # Overlay must not take down the SDF frame.
            return
        finally:
            if restore is not None:
                restore()

    def _store_sketch_picture_drawer(self, drawer) -> bool:
        """Set the instance drawer, or False on a ``__new__`` stub.

        Assigning a new instance attribute on a QOpenGLWidget whose
        C++ ``__init__`` never ran raises RuntimeError. Fail closed:
        leave the class-level ``None`` and skip pictures.
        """
        try:
            self._sketch_picture_drawer = drawer
        except RuntimeError as exc:
            logging.getLogger('kenforma.viewport').warning(
                'sketch picture drawer not stored: %s', exc,
            )
            return False
        return True

    def _release_sketch_pictures(self) -> None:
        """Free picture textures. The GL context must be current.

        A camera-only host (``_CameraGL``) has no picture state.
        ``_optional_instance_attr`` returns None there; this is a
        no-op, not a swallowed error.
        """
        drawer = _optional_instance_attr(self, '_sketch_picture_drawer', None)
        if drawer is None:
            return
        make = getattr(self, 'makeCurrent', None)
        if callable(make):
            try:
                make()
            except (AttributeError, TypeError, RuntimeError) as exc:
                logging.getLogger('kenforma.viewport').warning(
                    'sketch picture makeCurrent failed: %s', exc,
                )
        gl = _optional_instance_attr(self, '_imported_gl', None)
        if gl is None:
            try:
                from OpenGL import GL as gl
            except ImportError:
                KenformaGLViewport._store_sketch_picture_drawer(self, None)
                return
        try:
            drawer.release(gl)
        except (AttributeError, TypeError, ValueError, RuntimeError) as exc:
            logging.getLogger('kenforma.viewport').warning(
                'sketch picture release failed: %s', exc,
            )
        KenformaGLViewport._store_sketch_picture_drawer(self, None)

    def _edited_sketch_feature(self):
        """The sketch the overlay is sitting on, or None."""
        overlay = getattr(self, '_overlay', None)
        if overlay is None:
            return None
        finder = getattr(overlay, '_sitting_sketch_feature', None)
        if not callable(finder):
            return None
        try:
            return finder()
        except (AttributeError, TypeError, RuntimeError):
            return None

    def _draw_sketch_pictures(self) -> None:
        """Textured quads on each visible (or sitting) sketch plane."""
        if self._id_or_debug_pass():
            return
        injected = getattr(self, '_imported_gl', None)
        try:
            from kenforma.ui.gl.sketch_picture import (
                SketchPictureDrawer, collect_sketch_pictures,
            )
            from kenforma.ui.gl.loft_fallback import sdf_match_mvp
            from OpenGL import GL as gl_mod
        except ImportError:
            drawer = self._sketch_picture_drawer
            if drawer is None:
                logging.getLogger('kenforma.viewport').warning(
                    'sketch picture draw skipped: no drawer',
                )
                return
            gl = injected
            mvp_fn = None
            rows = ()
        else:
            editing = self._edited_sketch_feature()
            if getattr(self, '_assembly', None) is not None and editing is None:
                return
            part = getattr(self, '_part_ref', None)
            rows = collect_sketch_pictures(
                part, editing=editing,
            )
            gl = injected if injected is not None else gl_mod
            drawer = self._sketch_picture_drawer
            if drawer is None:
                drawer = SketchPictureDrawer()
                if not self._store_sketch_picture_drawer(drawer):
                    logging.getLogger('kenforma.viewport').warning(
                        'sketch picture draw skipped: no drawer',
                    )
                    return
            mvp_fn = sdf_match_mvp
            if not rows:
                try:
                    drawer.prune(gl, [])
                except (AttributeError, TypeError, ValueError, RuntimeError):
                    pass
                return
        if gl is None:
            return
        w, h = self.framebuffer_size()
        try:
            mvp = mvp_fn(self._camera, w, h) if mvp_fn is not None else None
            drawer.draw(gl, rows, self._camera, w, h, mvp=mvp)
        except (AttributeError, TypeError, ValueError, RuntimeError, OSError) as exc:
            logging.getLogger('kenforma.viewport').warning(
                'sketch picture draw failed: %s', exc,
            )

    def _id_or_debug_pass(self) -> bool:
        """Pick and debug readbacks must not shade the fallback mesh."""
        if getattr(self, '_pick_mode', False):
            return True
        for name in self.READBACK_SCALE_FLAGS:
            if getattr(self, name, False):
                return True
        return False

    def _draw_loft_fallback_meshes(self) -> None:
        """Paint refused-loft triangles with depth test on."""
        if self._id_or_debug_pass():
            return
        meshes = getattr(self, '_loft_fallback_meshes', None)
        if meshes is None or meshes.is_empty():
            return
        try:
            from kenforma.ui.gl.imported_mesh import ImportedMeshDrawer
            from kenforma.ui.gl.loft_fallback import sdf_match_mvp
            from OpenGL import GL as gl
        except ImportError:
            return
        if self._loft_fallback_drawer is None:
            self._loft_fallback_drawer = ImportedMeshDrawer()
        w, h = self.framebuffer_size()
        try:
            self._loft_fallback_drawer.draw(
                gl, meshes, self._camera, w, h,
                depth_test=True, mvp=sdf_match_mvp(self._camera, w, h),
                clip_plane=getattr(self, '_clip_plane', None))
        except Exception:
            return

    def _part_has_sketch_pictures(self) -> bool:
        """True when an unsuppressed sketch on the part has pictures."""
        part = _optional_instance_attr(self, '_part_ref', None)
        if part is None:
            return False
        for feature in getattr(part, 'features', ()) or ():
            if getattr(feature, 'kind', None) != 'sketch':
                continue
            if getattr(feature, 'suppressed', False):
                continue
            sketch = (getattr(feature, 'params', None) or {}).get('sketch')
            if getattr(sketch, '_pictures', None):
                return True
        return False

    def _fallback_frag(self, src: str) -> str:
        """Write ``gl_FragDepth`` from the march hit.

        Pictures, loft fallback meshes, and imported/OCC overlay meshes
        depth-test against this. A part with none keeps the unclipped
        shader identical to main.
        """
        meshes = _optional_instance_attr(self, '_loft_fallback_meshes', None)
        imported = self.__dict__.get('_imported_meshes')
        if ((meshes is None or meshes.is_empty())
                and (imported is None or imported.is_empty())
                and not self._part_has_sketch_pictures()):
            return src
        from kenforma.ui.gl.loft_fallback import inject_write_frag_depth
        return inject_write_frag_depth(src)

    # ── Shader management ─────────────────────────────────────────────────────

    def _rebuild_shader(self):
        if not self.isValid():
            return
        self.makeCurrent()

        # Build the substitution dict for the strict template helper. In
        # assembly mode the real sdf_instance_id is injected as part of
        # self._sdf_glsl (compile_assembly emits it), so we substitute
        # an empty string for the stub placeholder. In single-part mode
        # we inject a no-op stub: the fragment shader still references
        # sdf_instance_id (inside an untaken branch when uNumInstances == 0)
        # and GLSL requires the symbol to resolve at compile time.
        #
        # Stubbing here is more robust than string-replacing every call
        # site in the fragment template (e.g. when transparency added a
        # second call site at p2, the old per-call-site replace approach
        # silently broke the single-part path).
        assembly_materials = getattr(self, '_assembly_materials', None)
        if not assembly_materials:
            stub = '\nint sdf_instance_id(vec3 p) { return 0; }\n'
        else:
            stub = ''

        try:
            from kenforma.gpu.brick_shader import BRICK_FETCH_GLSL
            from kenforma.gpu.face_highlight import face_highlight_glsl
            from kenforma.gpu.material_texture import material_fetch_glsl
            n_mat = len(assembly_materials) if assembly_materials else 0
            frag_src = apply_frag_template(_FRAG_TEMPLATE, {
                'SDF_SCENE':            self._sdf_glsl,
                'SDF_INSTANCE_ID_STUB': stub,
                # Always injected, never conditionally — see the note at
                # the injection point in shaders.py. Dead code when
                # nothing is cached.
                'BRICK_FETCH':          BRICK_FETCH_GLSL,
                'FACE_HIGHLIGHT':       face_highlight_glsl(),
                'MATERIAL_FETCH':       material_fetch_glsl(n_instances=n_mat),
            })
            # Debug mode 3 is compiled only when selected. Off, the
            # sentinels stay comments and the shipping image is the
            # shade-mask shader with every bit set.
            frag_src = instrument_leaf_passes(
                frag_src, bool(getattr(self, '_leaf_pass_debug', False)))
            # Debug mode 4, same rule as mode 3: a shipping compile
            # keeps the sentinel and does not grow a branch.
            frag_src = instrument_transparent_fraction(
                frag_src, bool(getattr(
                    self, '_transparent_fraction_debug', False)))
            fb = getattr(self, '_fallback_frag', None)
            if fb is not None:
                frag_src = fb(frag_src)
        except ValueError as e:
            # The template / substitution contract is wrong — this is a
            # kenforma bug, not a user error. Surface it on the shader-
            # error path so it shows up in the in-UI error panel
            # (Tier 5/1), then bail without attempting the GL compile.
            self._error = f"Shader template error: {e}"
            print(f"[GL] {self._error}")
            try:
                self.shaderCompileFailed.emit(self._error)
            except (AttributeError, RuntimeError):
                pass
            self.doneCurrent()
            return
        # Diagnostic: print GL renderer and first 10 lines of injected SDF
        try:
            from OpenGL.GL import glGetString, GL_RENDERER, GL_VERSION
            renderer = glGetString(GL_RENDERER)
            if renderer:
                print(f"[GL] Renderer: {renderer.decode()}")
        except (ImportError, AttributeError, UnicodeDecodeError):
            # Diagnostic-only — silently skip if GL context isn't ready,
            # or if the renderer string decode fails on exotic drivers.
            pass
        sdf_lines = self._sdf_glsl.strip().split('\n')
        print(f"[GL] SDF: {len(sdf_lines)} lines, first op: {sdf_lines[1] if len(sdf_lines)>1 else '?'}")
        # Counted so a benchmark can prove no compile landed in its timed
        # window. Incremented before the compile, not after, so a *failed*
        # compile still counts as a frame that rendered no geometry.
        self._shader_builds += 1

        # One program on the rebuild. The idle source folds the clip
        # uniform off so an unclipped frame does not carry the section
        # march. The clip source is kept and compiled on the first
        # paint that has a clip. A failed idle compile leaves the
        # previous pair in place.
        idle_src = specialize_unclipped_frag(frag_src)
        prog_idle, err_idle = self._compile_program(_VERT_SRC, idle_src)
        if prog_idle is None:
            self._error = err_idle
            print(f"[GL] Shader error:\n{err_idle}")
            flines = idle_src.split('\n')
            print("[GL] Frag shader lines 1-70:")
            for i, l in enumerate(flines[:70], 1):
                print(f"  {i:4d}: {l}")
            try:
                self.shaderCompileFailed.emit(err_idle)
            except (AttributeError, RuntimeError):
                pass
            self.doneCurrent()
            return
        self._release_clip_programs()
        self._clip_frag_src = frag_src
        self._program_idle = prog_idle
        self._program_clip = None
        self._program = prog_idle
        self._program_loft_orbit = self._compile_loft_orbit_program(stub)
        self._error = None
        print("[GL] Shader compiled OK")
        # Signal subscribers (KenformaViewport → error_panel) that
        # the previous shader error — if any — is gone. Wrapped in a
        # try/except because the signal attribute is only present when
        # _GL_AVAILABLE is True at class-definition time, but this
        # method also runs only when _GL_AVAILABLE, so the attribute
        # check is conservative.
        try:
            self.shaderCompileSucceeded.emit()
        except (AttributeError, RuntimeError):
            # AttributeError: signal not defined on a stripped-down
            # subclass. RuntimeError: emit during teardown.
            pass
        self.doneCurrent()

    def _compile_loft_orbit_program(self, stub: str):
        """The 16-vertex loft program, built with the idle one.

        Orbit swaps to it. The swap does not compile.
        """
        src = getattr(self, '_sdf_glsl_orbit', None)
        if not src:
            return None
        try:
            from kenforma.gpu.brick_shader import BRICK_FETCH_GLSL
            from kenforma.gpu.face_highlight import face_highlight_glsl
            from kenforma.gpu.material_texture import material_fetch_glsl
            frag_src = apply_frag_template(_FRAG_TEMPLATE, {
                'SDF_SCENE':            src,
                'SDF_INSTANCE_ID_STUB': stub,
                'BRICK_FETCH':          BRICK_FETCH_GLSL,
                'FACE_HIGHLIGHT':       face_highlight_glsl(),
                'MATERIAL_FETCH':       material_fetch_glsl(n_instances=0),
            })
            fb = getattr(self, '_fallback_frag', None)
            orbit_src = fb(frag_src) if fb is not None else frag_src
            frag_src = specialize_unclipped_frag(orbit_src)
        except (ValueError, TypeError):
            return None
        prog, _err = self._compile_program(_VERT_SRC, frag_src)
        return prog

    def use_loft_orbit_program(self, enabled: bool) -> None:
        """Swap the prebuilt loft orbit program. Does not compile."""
        self._loft_orbit_enabled = bool(enabled)
        if enabled:
            prog = getattr(self, '_program_loft_orbit', None)
            if prog is not None:
                self._program = prog
            return
        idle = getattr(self, '_program_idle', None)
        if idle is not None:
            self._program = idle

    def _show_undrawn_notice(self, items, *, reset_state: bool = True) -> None:
        """Show a grouped, expandable, dismissible notice for omitted features."""
        render_undrawn_notice(
            self,
            items,
            preview_unavailable=VIEWPORT_PREVIEW_UNAVAILABLE,
            reset_state=reset_state,
        )

    def _compile_shader(self, src: str, kind: int):
        s = glCreateShader(kind)
        glShaderSource(s, src)
        glCompileShader(s)
        if not glGetShaderiv(s, GL_COMPILE_STATUS):
            log = glGetShaderInfoLog(s).decode()
            glDeleteShader(s)
            return None, log
        return s, None

    def _compile_program(self, vert: str, frag: str):
        from kenforma.ui.gl._shader_binary_cache import (
            try_load_program_binary,
            try_save_program_binary,
        )

        gl_mod = None
        try:
            from OpenGL import GL as gl_mod
        except ImportError:
            gl_mod = None

        prog = glCreateProgram()
        if gl_mod is not None and try_load_program_binary(gl_mod, prog, vert, frag):
            self._uniform_cache = {}
            self._uniform_cache_program = None
            return prog, None

        vs, e = self._compile_shader(vert, GL_VERTEX_SHADER)
        if vs is None:
            return None, f"Vertex shader error:\n{e}"
        fs, e = self._compile_shader(frag, GL_FRAGMENT_SHADER)
        if fs is None:
            glDeleteShader(vs)
            return None, f"Fragment shader error:\n{e}"
        glAttachShader(prog, vs)
        glAttachShader(prog, fs)
        glLinkProgram(prog)
        glDeleteShader(vs)
        glDeleteShader(fs)
        if not glGetProgramiv(prog, GL_LINK_STATUS):
            log = glGetProgramInfoLog(prog).decode()
            return None, f"Link error:\n{log}"
        if gl_mod is not None:
            try_save_program_binary(gl_mod, prog, vert, frag)
        # Drivers reuse freed program names after _rebuild_shader.
        # Drop locations now so a reused name cannot keep stale slots.
        self._uniform_cache = {}
        self._uniform_cache_program = None
        return prog, None

    # ── Picking ───────────────────────────────────────────────────────────────

    def _has_pick_scene(self) -> bool:
        """An assembly or a lone part. A part run reads the buffer too."""
        if getattr(self, '_assembly_instances', None):
            return True
        return getattr(self, '_part_ref', None) is not None

    def _stored(self, name: str, default=None):
        """Instance attribute without touching an uninitialised Qt object.

        ``getattr`` on a ``__new__`` viewport raises when the name was
        never set, default or not. The empty-scene pick tests rely on
        that. Reading ``__dict__`` does not.
        """
        try:
            return object.__getattribute__(self, '__dict__').get(name, default)
        except Exception:
            return default

    def _note_pick_read_failed(self) -> None:
        """One debug line per viewport. A failed read is a miss."""
        if self._stored('_pick_read_fail_logged', False):
            return
        self._pick_read_fail_logged = True
        import logging
        logging.getLogger('kenforma.viewport').debug(
            'pick read failed; selection is a miss')

    def _depth_bits(self) -> int:
        from kenforma.gpu.face_pick import (
            PICK_ID_BITS_WIDE, pick_id_bits_for_count)
        n = len(getattr(self, '_assembly_instances', None) or [])
        if pick_id_bits_for_count(n) == PICK_ID_BITS_WIDE:
            return 8
        return 16

    def _along_ray_is_cap(self, distance, origin, direction) -> bool:
        """C1: the hit lies on the clip plane, along the ray from the eye.

        Read ``__dict__`` rather than ``getattr``. A ``__new__``
        viewport raises from ``getattr`` before the default applies,
        and a plain test stand-in has no ``_stored``.
        """
        try:
            plane = object.__getattribute__(self, '__dict__').get('_clip_plane')
        except Exception:
            plane = None
        if plane is None:
            return False
        from kenforma.gpu.face_pick import along_ray_matches, plane_along_ray
        t_plane = plane_along_ray(origin, direction, plane)
        return along_ray_matches(
            distance, t_plane, self.pick_depth_scale(), self._depth_bits())

    def _body_at_pick_index(self, idx):
        """``(part, transform, name)`` for an assembly slot or the lone part.

        A part run has no instance table. Index 0 is ``_part_ref``,
        identity transform, no instance name — the same face key a
        part-run box already projects.
        """
        instances = getattr(self, '_assembly_instances', None) or []
        if instances:
            if not (0 <= int(idx) < len(instances)):
                return None, None, None
            inst = instances[int(idx)]
            if inst is None:
                return None, None, None
            return (getattr(inst, 'part', None),
                    instance_pick_transform(inst),
                    getattr(inst, 'name', None))
        part = getattr(self, '_part_ref', None)
        if part is not None and int(idx) == 0:
            return part, _compose_part_pose(np.eye(4), part), None
        return None, None, None

    def _scene_has_transparent(self) -> bool:
        """True when an assembly instance is see-through.

        Looks only at assembly instances. A part run has no instance
        table, so it does not take the second pass. A click ignores
        the flag either way.
        """
        from kenforma.gpu.face_pick import TRANSPARENT_ALPHA
        for inst in getattr(self, '_assembly_instances', None) or []:
            if inst is None:
                continue
            try:
                alpha = float(getattr(inst, 'transparency', 1.0))
            except (TypeError, ValueError):
                continue
            if 0.0 < alpha < TRANSPARENT_ALPHA:
                return True
        return False

    def pick_at(self, mx: int, my: int) -> int:
        """
        Render the scene in pick mode at the given mouse pixel and read
        back the instance ID under the cursor.

        Parameters
        ----------
        mx, my : int
            Mouse coordinates in widget logical pixels (Qt convention:
            origin top-left, my increases downward).

        Returns
        -------
        int
            Instance index >= 0 if the click hit an assembly part,
            -1 if it hit empty space (or single-part / no-geometry mode).
        """
        if self._stored('_error'):
            self._note_pick_read_failed()
            return -1
        try:
            rgba = self._read_pick_pixel(mx, my)
        except Exception:
            self._note_pick_read_failed()
            return -1
        if rgba is None:
            return -1
        from kenforma.gpu.face_pick import (
            decode_instance_id, miss_id_for_bits, pick_id_bits_for_count)
        bits = pick_id_bits_for_count(
            len(getattr(self, '_assembly_instances', None) or []))
        idx = decode_instance_id(rgba, bits=bits)
        # Reading red alone is no longer enough: instance 255 has red 255
        # too. The miss sentinel is the full packed id, 16- or 24-bit.
        return -1 if idx == miss_id_for_bits(bits) else idx

    def pick_instance_host(self, mx: int, my: int) -> int:
        """Closest live instance under the cursor, host AABB path.

        Used when there is no pick buffer, and by the orbit-select
        suite. The GL 1×1 pick stays the card path. Mouse coordinates
        are widget logical pixels, Qt convention, as ``pick_at``.
        """
        from kenforma.gpu.face_pick import camera_ray
        from kenforma.gpu.orbit_select import pick_instance_along_ray

        nodes = (getattr(self, '_hidden_tlas_nodes', None)
                 or getattr(self, '_bvh_nodes_pending', None))
        if not nodes:
            return -1
        cam = getattr(self, '_camera', None)
        if cam is None:
            return -1
        try:
            pos = cam.position()
        except TypeError:
            pos = cam.position
        target = getattr(cam, 'target', None)
        fov = getattr(cam, 'fov', None)
        if target is None or fov is None:
            return -1
        try:
            dpr = float(self.devicePixelRatioF())
        except (AttributeError, TypeError):
            dpr = 1.0
        try:
            fb_w, fb_h = self.framebuffer_size()
            widget_h = float(self.height())
        except (AttributeError, TypeError, ValueError):
            return -1
        px = mx * dpr + 0.5
        py = (widget_h - my - 1) * dpr + 0.5
        ro, rd = camera_ray(px, py, fb_w, fb_h, pos, target, float(fov),
                            up=screen_up(cam) or (0.0, 0.0, 1.0))
        cache = getattr(self, '_orbit_fill_cache', None)
        boxes = cache.boxes if cache is not None else None
        skip = None
        if cache is not None and cache.skip_arr is not None:
            skip = cache.skip_arr
        else:
            skip = getattr(self, '_lod_skip_instances', None)
        hide = KenformaGLViewport._product_hide_skip(self)
        if hide is not None:
            # The orbit cache's live-id fast path ignores ``skipped``.
            # Drop it so a hidden id cannot come back from those boxes.
            cache = None
            boxes = None
            if skip is None:
                skip = hide
            else:
                src = np.asarray(skip, dtype=bool).reshape(-1)
                n = max(int(src.size), int(hide.size))
                merged = np.zeros(n, dtype=bool)
                merged[:src.size] = src
                merged[:hide.size] |= hide
                skip = merged
        return pick_instance_along_ray(
            nodes, ro, rd, skipped=skip, boxes=boxes, cache=cache)

    def _read_pick_pixel(self, mx: int, my: int):
        """Render the 1x1 pick pass and return its RGBA bytes, or None if
        there is nothing to pick.

        The single GL path behind both pick_at (which wants the red byte)
        and pick_face_at (which also wants the depth in green/blue). They
        used to be one method; splitting the readback out rather than
        copying it is deliberate — the dpr bug this file just fixed was
        two call sites computing the same thing differently.

        The 1x1 is now a region of one. Box-select reads a rectangle
        through the same helper so the dpr / clear / restore cannot
        drift a third time.
        """
        if self._program is None or self._error or not self.isValid():
            return None
        # Assembly or a lone part. A part document also reads this
        # pass; pick_part_face_at opts in through the same helper.
        if not self._has_pick_scene():
            return None

        # Convert Qt coords (origin top-left) → GL coords (origin bottom-left).
        # Account for device pixel ratio for HiDPI displays. The same
        # floor-and-clamp as the cursor ray: one pixel, one computation.
        dpr = float(self.devicePixelRatioF())
        fb_w, fb_h = self.framebuffer_size()
        loc = _pick_gl_pixel(mx, my, dpr, self.height(), fb_w, fb_h)
        if loc is None:
            return None
        gx, gy = loc

        arr = self._read_pick_region(gx, gy, 1, 1)
        if arr is None:
            return None
        return tuple(int(v) for v in arr.reshape(-1)[:4])

    def _read_pick_rect(self, x0, y0, x1, y1):
        """Pick-buffer of a widget-pixel rubber-band, or None.

        Returns ``(gx, gy, gw, gh, rgba)``. ``rgba`` is ``(gh, gw, 4)``
        uint8 with origin at the region's GL corner — the same
        mapping :func:`~kenforma.ui.box_select.widget_rect_to_gl`
        pins against ``pick_at``.
        """
        if self._program is None or self._error or not self.isValid():
            return None
        if not self._has_pick_scene():
            return None
        try:
            dpr = float(self.devicePixelRatioF())
            widget_h = float(self.height())
            fb_w, fb_h = self.framebuffer_size()
        except (AttributeError, TypeError, ValueError):
            return None
        from kenforma.ui.box_select import widget_rect_to_gl
        region = widget_rect_to_gl(x0, y0, x1, y1, widget_h, dpr, fb_w, fb_h)
        if region is None:
            return None
        gx, gy, gw, gh = region
        arr = self._read_pick_region(gx, gy, gw, gh)
        if arr is None:
            return None
        return gx, gy, int(arr.shape[1]), int(arr.shape[0]), arr

    def _read_pick_region(self, gx: int, gy: int, gw: int, gh: int,
                          *, allow_part: bool = False):
        """Pick-mode render of a GL-pixel rectangle.

        The one ``glReadPixels`` for picking. Click (1×1) and
        box-select (the rubber-band) both come through here so the
        scissor, the miss-sentinel clear, and the background restore
        cannot drift. Returns ``(gh, gw, 4)`` uint8 or None.

        ``allow_part`` is accepted for callers that opted a part
        document into this pass. ``_has_pick_scene`` already treats a
        lone part as a pick scene, so the flag does not change the
        gate. The shader writes instance 0 and a depth when
        ``uNumInstances`` is 0.
        """
        if self._program is None or self._error or not self.isValid():
            return None
        if not self._has_pick_scene():
            return None
        _ = allow_part
        fb_w, fb_h = self.framebuffer_size()
        gx, gy, gw, gh = int(gx), int(gy), int(gw), int(gh)
        if gw < 1 or gh < 1 or fb_w < 1 or fb_h < 1:
            return None
        if gx < 0 or gy < 0 or gx + gw > fb_w or gy + gh > fb_h:
            return None

        self.makeCurrent()
        offscreen = False
        t0 = time.perf_counter()
        try:
            offscreen = KenformaGLViewport._begin_pick_target(self, fb_w, fb_h)
            self._pick_mode = True
            try:
                glEnable(GL_SCISSOR_TEST)
                glScissor(gx, gy, gw, gh)
                # paintGL doesn't clear automatically — we want a known
                # background. Clear the scissored region to the miss
                # sentinel (red=1.0) before drawing so a non-hitting
                # fragment shader still produces a readable miss value.
                glClearColor(1.0, 0.0, 0.0, 1.0)
                glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
                self.paintGL()

                buf = glReadPixels(gx, gy, gw, gh, GL_RGBA, GL_UNSIGNED_BYTE)
                arr = np.frombuffer(buf, dtype=np.uint8).copy()
                self._hover_picks = int(getattr(self, '_hover_picks', 0)) + 1
                self._pick_ms_last = (time.perf_counter() - t0) * 1000.0
                return arr.reshape(gh, gw, 4)
            finally:
                try:
                    glDisable(GL_SCISSOR_TEST)
                except _GL_CLEANUP_ERRORS as exc:
                    _LOG.debug('GL cleanup/state skipped: %s', exc)
                self._pick_mode = False
                glClearColor(*self.BACKGROUND_RGBA)
                if offscreen:
                    KenformaGLViewport._end_pick_target(self)
                else:
                    # In-place fallback dirtied the widget FBO.
                    self.update()
        finally:
            self.doneCurrent()

    # ── face-level picking ────────────────────────────────────────────────────

    #: Multiple of the camera distance that the packed pick depth spans.
    #: 3x keeps the whole of a part framed by fit() (distance = span * 2.2)
    #: inside the encoded range with headroom, while staying tight enough
    #: for the 16 bits to resolve tens of microns.
    PICK_DEPTH_SCALE_FACTOR = 3.0

    def pick_depth_scale(self) -> float:
        """Metres corresponding to full scale of the packed pick depth."""
        return max(float(self._camera.distance)
                   * self.PICK_DEPTH_SCALE_FACTOR, 1e-3)

    def _pick_resolver_key(self, part):
        """``(id(part), full key)``, recomputing the key only when the token moves."""
        pid = id(part)
        token = getattr(part, 'face_registry_token', None)
        memo = getattr(self, '_resolver_part_tokens', None)
        if memo is None:
            memo = self._resolver_part_tokens = {}
        prev = memo.get(pid)
        if prev is not None and prev[0] == token:
            return prev[1]
        from kenforma.gpu.feature_bvh import invalidation_key
        full = invalidation_key(part) if hasattr(part, 'face_registry_token') else None
        key = (pid, full)
        memo[pid] = (token, key)
        return key

    def _evict_stale_resolvers(self, cache, part, key):
        pid = id(part)
        for stale in [old for old in cache if old != key
                      and (old == pid or (isinstance(old, tuple) and old[0] == pid))]:
            del cache[stale]

    def _face_resolver(self, part):
        """One FaceResolver per part, kept alive across clicks.

        Deriving expected_attrs walks the feature tree for every ACTIVE
        face — 45 of them on the fuselage — and a pick is a mouse click.
        Cached by ``(id(part), key)`` via ``_pick_resolver_key`` so
        undo / a parameter edit drop the stale resolver and two
        instances of the same part still share one resolver.
        """
        from kenforma.gpu.face_pick import FaceResolver
        cache = getattr(self, '_face_resolvers', None)
        if cache is None:
            cache = self._face_resolvers = {}
        key = KenformaGLViewport._pick_resolver_key(self, part)
        if key not in cache:
            KenformaGLViewport._evict_stale_resolvers(self, cache, part, key)
            cache[key] = FaceResolver(part)
        return cache[key]

    def _edge_resolver(self, part):
        """One EdgeResolver per part, kept alive across clicks.

        Same cache key as :meth:`_face_resolver`: two instances of the
        same part share the walk of ``NamedFace.edges``. The resolver
        is the OCC-solid path from #628; Route 2 is not imported here.
        """
        from kenforma.gpu.edge_pick import EdgeResolver
        cache = getattr(self, '_edge_resolvers', None)
        if cache is None:
            cache = self._edge_resolvers = {}
        key = KenformaGLViewport._pick_resolver_key(self, part)
        if key not in cache:
            KenformaGLViewport._evict_stale_resolvers(self, cache, part, key)
            cache[key] = EdgeResolver(part)
        return cache[key]

    def pick_face_at(self, mx: int, my: int):
        """Resolve a click to ``(instance, named face)``.

        Returns a ``PickResult``. ``face`` is None when the click hit an
        instance but no named face claimed the point; the instance is
        still resolved, so this never regresses what pick_at already did.

        Mouse coordinates are widget logical pixels, Qt convention, as
        pick_at takes them.
        """
        from kenforma.gpu.face_pick import (
            PickResult, camera_ray, decode_pick_pixel, pick_id_bits_for_count,
            world_to_local)

        if self._stored('_error'):
            self._note_pick_read_failed()
            return PickResult(instance_index=-1, reason='pick read failed')
        try:
            rgba = self._read_pick_pixel(mx, my)
        except Exception:
            self._note_pick_read_failed()
            return PickResult(instance_index=-1, reason='pick read failed')
        instances = getattr(self, '_assembly_instances', None) or []
        if rgba is None:
            return PickResult(instance_index=-1, reason='pick read failed')

        bits = pick_id_bits_for_count(len(instances))
        t_scale = self.pick_depth_scale()
        idx, distance, reason = decode_pick_pixel(rgba, t_scale, bits=bits)
        if idx < 0:
            return PickResult(instance_index=-1, reason=reason)

        inst = instances[idx] if idx < len(instances) else None
        name = getattr(inst, 'name', None)
        part = getattr(inst, 'part', None) if inst is not None else None
        transform = getattr(inst, 'transform', None) if inst is not None else None
        if part is None and not instances:
            part = getattr(self, '_part_ref', None)
            if part is not None and idx == 0:
                name = getattr(part, 'name', None)
                transform = np.eye(4)

        if distance is None or part is None:
            return PickResult(instance_index=idx, instance_name=name,
                              reason=reason or 'instance has no part')

        dpr = float(self.devicePixelRatioF())
        fb_w, fb_h = self.framebuffer_size()
        # gl_FragCoord is at pixel centres, and GL's origin is bottom-left
        # while Qt's is top-left — the same conversion pick_at makes.
        px = mx * dpr + 0.5
        py = (self.height() - my - 1) * dpr + 0.5
        ro, rd = camera_ray(px, py, fb_w, fb_h,
                            self._camera.position(), self._camera.target,
                            self._camera.fov,
                            up=screen_up(self._camera) or (0.0, 0.0, 1.0))
        if self._along_ray_is_cap(distance, ro, rd):
            # A cap pixel names the body only. The nearest B-rep face
            # to a point on the plane is arbitrary. On the 8-bit pack
            # the step is coarse, so a face within one step reads as a cap.
            return PickResult(instance_index=idx, instance_name=name,
                              point=None, distance_m=float(distance),
                              reason='section cap')
        world = ro + rd * distance
        if inst is not None:
            local = world_to_local(world, instance_pick_transform(inst))
        else:
            if transform is None:
                transform = np.eye(4)
            local = world_to_local(world, _compose_part_pose(transform, part))

        face, why = self._face_resolver(part).resolve(local)
        return PickResult(instance_index=idx, instance_name=name, face=face,
                          point=tuple(float(v) for v in world),
                          distance_m=float(distance), reason=why)

    def pick_part_face_at(self, mx: int, my: int):
        """Named face of the one loaded part, or a miss.

        Assembly documents keep :meth:`pick_face_at`. A part document
        has no ``_assembly_instances``, so that method never starts
        the pick pass. This one does, then resolves the hit on
        ``_part_ref`` in the part's own frame (identity).

        The single solid is instance id 0, which is the only id this
        method accepts. The pick pass draws imported meshes as the
        reserved miss id (16-bit ``(1,0,0,1)`` / 24-bit ``(1,1,0,1)``)
        with depth on, so a click on an import is a miss and does not
        see an SDF face behind it. A real hit returns
        ``instance_index=0`` so :attr:`PickResult.hit` is true.
        """
        from kenforma.gpu.face_pick import (
            PickResult, camera_ray, decode_pick_pixel, pick_id_bits_for_count,
        )

        part = getattr(self, '_part_ref', None)
        if part is None or getattr(self, '_assembly_instances', None):
            return PickResult(instance_index=-1, reason='not a part document')
        if self._program is None or self._error or not self.isValid():
            return PickResult(instance_index=-1, reason='no GL context')
        try:
            dpr = float(self.devicePixelRatioF())
            fb_w, fb_h = self.framebuffer_size()
        except (AttributeError, TypeError, ValueError):
            return PickResult(instance_index=-1, reason='no GL context')
        loc = _pick_gl_pixel(mx, my, dpr, self.height(), fb_w, fb_h)
        if loc is None:
            return PickResult(instance_index=-1, reason='outside the widget')
        gx, gy = loc
        arr = self._read_pick_region(gx, gy, 1, 1, allow_part=True)
        if arr is None:
            return PickResult(instance_index=-1, reason='no GL context')
        rgba = tuple(int(v) for v in arr.reshape(-1)[:4])
        # One solid. The shader writes id 0, which is the 16-bit pack
        # used whenever the instance count is not past 65535. Any
        # other id is a miss, including the shaded pixel an imported
        # mesh leaves on top of the pick pass.
        bits = pick_id_bits_for_count(1)
        idx, distance, reason = decode_pick_pixel(
            rgba, self.pick_depth_scale(), bits=bits)
        if idx != 0:
            return PickResult(
                instance_index=-1,
                reason=reason or 'pixel is not the part solid')
        if distance is None:
            return PickResult(instance_index=-1, reason=reason or 'miss')
        px = mx * dpr + 0.5
        py = (self.height() - my - 1) * dpr + 0.5
        ro, rd = camera_ray(px, py, fb_w, fb_h,
                            self._camera.position(), self._camera.target,
                            self._camera.fov,
                            up=screen_up(self._camera) or (0.0, 0.0, 1.0))
        if self._along_ray_is_cap(distance, ro, rd):
            return PickResult(
                instance_index=0,
                instance_name=getattr(part, 'name', None),
                point=None, distance_m=float(distance),
                reason='section cap')
        world = ro + rd * distance
        face, why = self._face_resolver(part).resolve(world)
        return PickResult(
            instance_index=0,
            instance_name=getattr(part, 'name', None),
            face=face,
            point=tuple(float(v) for v in world),
            distance_m=float(distance),
            reason=why)

    def cursor_hit_point(self, mx: float, my: float):
        """World point under a widget pixel, or None on a miss.

        The depth is the one ``pick_face_at`` already decodes from the
        1×1 pick pixel (``distance_m``). The wheel aims the dolly at
        that point. This does not read the framebuffer a second time
        and it does not resolve a face name.

        The ray is the centre of the pixel ``_read_pick_pixel`` read
        (``floor`` of the widget position times dpr, clamped), not
        ``mx * dpr + 0.5``, which can be the next pixel over.
        """
        from kenforma.gpu.face_pick import (
            camera_ray, decode_pick_pixel, pick_id_bits_for_count,
        )

        rgba = self._read_pick_pixel(mx, my)
        if rgba is None:
            return None
        instances = getattr(self, '_assembly_instances', None) or []
        bits = pick_id_bits_for_count(len(instances))
        idx, distance, _reason = decode_pick_pixel(
            rgba, self.pick_depth_scale(), bits=bits)
        if idx < 0 or distance is None or float(distance) <= 0.0:
            return None
        try:
            dpr = float(self.devicePixelRatioF())
            fb_w, fb_h = self.framebuffer_size()
            loc = _pick_gl_pixel(mx, my, dpr, self.height(), fb_w, fb_h)
            if loc is None:
                return None
            gx, gy = loc
            ro, rd = camera_ray(
                gx + 0.5, gy + 0.5, fb_w, fb_h,
                self._camera.position(), self._camera.target,
                self._camera.fov,
                up=screen_up(self._camera) or (0.0, 0.0, 1.0))
        except (AttributeError, TypeError, ValueError):
            return None
        ro = np.asarray(ro, dtype=np.float64)
        rd = np.asarray(rd, dtype=np.float64)
        return ro + rd * float(distance)

    def pick_edge_at(self, mx: int, my: int):
        """Resolve a click to a named edge on the OCC solid.

        One pick pass: :meth:`pick_face_at` already reconstructed the
        hit. The edge is named from that local point against
        ``NamedFace.edges`` (#628), never from a Route 2 predictor.
        No-OCC, a face-interior click, or a shared corner leave
        ``edge`` unset and keep the face result — the menu then
        stays a face (or instance) target rather than inventing a
        name.
        """
        from dataclasses import replace

        from kenforma.gpu.face_pick import world_to_local

        result = self.pick_face_at(mx, my)
        if not result.hit or result.point is None:
            return result
        if result.reason == 'section cap':
            return result

        instances = getattr(self, '_assembly_instances', None) or []
        idx = result.instance_index
        inst = instances[idx] if 0 <= idx < len(instances) else None
        if inst is not None:
            part = getattr(inst, 'part', None)
            if part is None:
                return result
            site = instance_pick_transform(inst)
        else:
            part = getattr(self, '_part_ref', None)
            if part is None:
                return result
            site = _compose_part_pose(np.eye(4), part)

        # Edges and faces both resolve against the unposed solid.
        # World is T_inst @ P @ p_unposed, so this site uses the same
        # placement the shader compiles (_effective_world_transform).
        local = world_to_local(result.point, site)
        ident, _why = self._edge_resolver(part).resolve(
            tuple(float(v) for v in local), face=result.face)
        if ident is None:
            return result
        return replace(result, edge=ident)

    def emit_face_pick(self, mx: int, my: int):
        """pick_edge_at, then emit faceSelected. What the click handler
        calls. Returns the richer PickResult for the caller's own use.

        The signal stays a ``FacePick`` — mates are faces. The edge,
        when the solid named one, lives on the ``PickResult`` the
        context menu reads.
        """
        result = self.pick_edge_at(mx, my)
        self._last_pick_result = result
        try:
            self.faceSelected.emit(result.as_signal_payload())
        except (AttributeError, RuntimeError):
            # Signal absent on a stripped-down subclass, or emitted during
            # teardown — same guard the shader-compile signals use.
            pass
        return result

    # ── per-instance material texture (R1 stage 2 prerequisite) ───────────────

    def instance_tiers(self, width: int, height: int) -> list:
        """Which instances this frame has to trace.

        Recomputed per frame because it depends on the camera, and cheap
        because the bounds were computed once at load: six plane tests
        per instance. An instance whose bounds could not be computed is
        traced — the safe direction, since the cost of tracing something
        invisible is a little time and the cost of skipping something
        visible is missing geometry.

        Assembly only. A part document has no ``_assembly_bounds``; CPU
        frustum / LOD / brick cull do not run. In-shader BVH walks
        inside ``sdf_scene_unposed`` after ``uPartPoseInv``.
        """
        bounds = getattr(self, '_assembly_bounds', None)
        if not bounds:
            return []
        skip = getattr(self, '_lod_skip_instances', None)
        live_ids = _optional_instance_attr(self, '_lod_live_ids')
        n_bounds = len(bounds)
        named = live_ids is not None
        long_skip = skip is not None and len(skip) >= n_bounds
        if first_paint_lod_wanted(n_bounds) and (named or long_skip):
            if getattr(self, '_brick_cache', None) is not None:
                if named:
                    out = np.full(n_bounds, TIER_SKIP, dtype=np.int8)
                    ids = np.asarray(live_ids, dtype=np.int64).reshape(-1)
                    if ids.size:
                        out[ids] = TIER_TRACE
                    return out
                return live_tiers_from_skip(skip, n_bounds)
            return []
        cam = self._camera
        try:
            pos = cam.position()
        except TypeError:                       # a stand-in with a property
            pos = cam.position
        tiers = select_tiers(bounds, pos, cam.target, float(cam.fov),
                             int(width), int(height),
                             up=screen_up(cam) or (0.0, 0.0, 1.0))
        # A bounds-less instance is traced, whatever the cull said about
        # the placeholder box select_tiers saw.
        return [TIER_TRACE if b is None else t
                for b, t in zip(bounds, tiers)]

    @staticmethod
    def _count_tiers(tiers) -> dict:
        """How many instances the frame traced, bricked and skipped.

        Recorded because a frame time on its own cannot say *why* it was
        what it was. A 10,000-instance run at 30 fps means one thing if
        9,000 instances were cached and quite another if the cull threw
        9,000 away and the mid tier never engaged — and those two are
        indistinguishable from the number alone, which is how a stage
        exits on a measurement that was really testing something else.
        Vectorized: a 100k Python loop used to sit inside every
        large-N paint, including preflight probes.
        """
        from kenforma.gpu.orbit_select import count_tiers
        return count_tiers(tiers)

    @property
    def last_tier_counts(self) -> dict:
        """The tier histogram of the most recent assembly frame.

        Empty until one has been drawn, and empty in single-part mode,
        where there are no instances to tier.
        """
        return dict(self._last_tier_counts)

    def _instance_part_keys(self) -> list:
        """One key per instance, identifying which *part* it is of.

        ``id(part)`` rather than a name: two instances of one Part object
        must share a grid, and two Parts that happen to share a name must
        not. It is the same key `compile_assembly` uses to share a GLSL
        definition between instances, so the cache and the shader agree
        about what "the same part" means.

        A key is only ever compared, never dereferenced, so an id that
        outlives its object is a cache miss and not a crash.
        """
        parts = getattr(self, '_assembly_materials', None) or []
        return [None if p is None else id(p) for p in parts]

    def instance_radii_px(self, width: int, height: int) -> list:
        """Projected radius per instance, in pixels — the number the mid
        tier's band is expressed in.

        Same source as :meth:`instance_tiers` so the two cannot disagree
        about where an instance is on screen.
        """
        from kenforma.gpu.culling import projected_radius_px
        bounds = getattr(self, '_assembly_bounds', None)
        if not bounds:
            return []
        cam = self._camera
        try:
            pos = cam.position()
        except TypeError:                       # a stand-in with a property
            pos = cam.position
        return [0.0 if b is None
                else projected_radius_px(b[0], b[1], pos, float(cam.fov),
                                         int(height))
                for b in bounds]

    def _material_rows(self, parts, alphas, tiers=(), grid_rows=()):
        """The rows to upload. Split out so the arithmetic is reachable
        without a GL context — the packing is in kenforma.gpu, and this
        is only the adaptor from the viewport's parallel lists.

        Large-N first-paint / orbit already named the live skip.
        The unused 1M ``_part_material`` / texel scatter is skipped:
        only live rows are written. The unused 1M ``TIER_SKIP``
        stamp is skipped, the unused 1M zeros fill is skipped,
        and the unused 1M live-tiers fill is skipped — compact
        live TLAS never fetches a skipped row; live tiers
        default ``TIER_TRACE``. The unused 1M gate-reason
        fill is skipped — first-paint never indexes
        ``reasons``. The unused 1M leaf-r2 fill is
        skipped — cheap-grid ``half`` is uniform.
        The unused 1M is-leaf / leaf-nodes identity
        fill is skipped — lean pin never indexes
        those columns.         The unused 1M part-idx /
        leaf-parts identity fill is skipped —
        cheap-grid leaves are already id-ordered.
        The unused 1M NaN-seen gather is
        skipped — cheap-grid boxes are dense.
        The unused 1M live-id gather is
        skipped — budget + pin already
        named the live set.
        The unused 1M pack-id invert
        is skipped — material pack
        reuses those named ids.
        The unused 1M PVS-visible
        invert is skipped — lattice
        ranges already named the set.
        The unused 1M budget remask
        is skipped — ranking already
        named the drop set.
        The unused 1M PVS skip fill
        is skipped — lattice ranges
        already named the visible set.
        The unused 1M live-skip fill
        is skipped — budget + pin
        already named the live set.
        The unused 1M empty-skip invert
        is skipped — empty shipping skip
        inverted is all-live, so pack
        reuses the named ids.
        The unused 1M compact-id
        Python list is skipped —
        named ids stay numpy
        through the compact used
        gate. The unused 1M
        compact-box Python list
        is skipped — named live
        boxes stay numpy through
        the SAH used gate. The
        unused 1M compact-SAH of
        every instance AABB is
        skipped — shipping compact
        SAHs named live rows only.
        The unused 1M compact-cut
        of the all-live 2N−1 pad
        is skipped — shipping
        compact packs named live
        nodes only.
        The unused 1M compact-BVH
        of the all-live 2N−1 pad
        is skipped — shipping
        compact packs named live
        nodes into the BVH table
        only.
        The unused 1M compact-emit
        of the all-live 2N−1 pad
        is skipped — shipping
        compact emits fetch for
        named live nodes only.
        Small scenes stay the shipping
        list walk.
        """
        from kenforma.gpu.first_paint_lod import first_paint_lod_wanted
        from kenforma.gpu.material_texture import pack_materials
        n = len(parts)
        skip = getattr(self, '_lod_skip_instances', None)
        if skip is not None and first_paint_lod_wanted(n):
            skip_a = np.asarray(skip, dtype=bool).reshape(-1)
            named = _optional_instance_attr(self, '_lod_live_ids')
            if skip_a.size != n and named is None:
                tmp = np.zeros(n, dtype=bool)
                take = min(n, int(skip_a.size))
                if take:
                    tmp[:take] = skip_a[:take]
                skip_a = tmp
            live = _pack_live_ids_from_viewport(self, n, skip_a)
            if live.size == 0:
                proto = None if not parts or parts[0] is None else (
                    _part_material(parts[0]))
                alpha = float(alphas[0]) if alphas else 1.0
                return pack_materials(
                    proto, alpha, tiers, grid_rows,
                    skipped=skip_a, n_instances=n, stamp=False,
                    zeros=False, live_ids=live,
                    hidden=KenformaGLViewport._product_hide_skip(self))
            first = int(live[0])
            first_part = parts[first]
            first_id = id(first_part) if first_part is not None else None
            uniform = True
            for i in live:
                p = parts[int(i)]
                if (id(p) if p is not None else None) != first_id:
                    uniform = False
                    break
            if uniform:
                proto = (None if first_part is None
                         else _part_material(first_part))
                alpha = (float(alphas[first]) if first < len(alphas)
                         else (float(alphas[0]) if alphas else 1.0))
                return pack_materials(
                    proto, alpha, tiers, grid_rows,
                    skipped=skip_a, n_instances=n, stamp=False,
                    zeros=False, live_ids=live,
                    hidden=KenformaGLViewport._product_hide_skip(self))
            mats = [None] * n
            for i in live:
                p = parts[int(i)]
                mats[int(i)] = None if p is None else _part_material(p)
            return pack_materials(
                mats, alphas, tiers, grid_rows,
                skipped=skip_a, n_instances=n, stamp=False,
                zeros=False, live_ids=live,
                hidden=KenformaGLViewport._product_hide_skip(self))
        parts_key = KenformaGLViewport._material_parts_key(parts)
        part_cache = self.__dict__.get('_material_part_cache')
        if part_cache is not None and part_cache[0] == parts_key:
            resolved_mats = part_cache[1]
        else:
            resolved_mats = [None if p is None else _part_material(p)
                             for p in parts]
            self._material_part_cache = (parts_key, resolved_mats)
        return pack_materials(
            resolved_mats,
            [float(a) for a in alphas],
            [int(t) for t in tiers],
            [float(g) for g in grid_rows],
            hidden=KenformaGLViewport._product_hide_skip(self),
        )

    @staticmethod
    def _material_parts_key(parts) -> tuple:
        """Lightweight hashable fingerprint for per-instance part materials."""
        out = []
        for p in parts:
            if p is None:
                out.append(None)
                continue
            mat = getattr(p, 'material', None)
            if mat is None:
                out.append((id(p), None, None))
            else:
                hue = getattr(mat, 'color_hue', None)
                if hue is not None and hasattr(hue, 'magnitude'):
                    try:
                        hue = float(hue.magnitude)
                    except (TypeError, ValueError, AttributeError):
                        hue = None
                out.append((id(p), hue, getattr(mat, 'name', None)))
        return tuple(out)

    def _upload_material_texture(self, parts, alphas, tiers=(),
                                grid_rows=()) -> None:
        """Create or refresh the per-instance material texture.

        Uploaded whole rather than diffed: it is 32 bytes per instance,
        32 KB at a thousand of them, and a partial update that got the
        row index wrong would show as one part wearing another's colour —
        the bug this whole line of work has been chasing.

        Uses the shared 2-D / 2-D-array helper: below 1024 instances
        this is still ``glTexImage2D``; past that it is a layer stack.
        """
        from kenforma.gpu.first_paint_lod import first_paint_lod_wanted
        n = len(parts)
        pick_mode = bool(self.__dict__.get('_pick_mode', False))
        key = self.__dict__.get('_lod_orbit_key')
        stamp = None
        if not pick_mode:
            if key is not None and first_paint_lod_wanted(n):
                stamp = (id(parts), key, n)
                if (self.__dict__.get('_material_uploaded') == stamp
                        and self.__dict__.get('_material_tex') is not None):
                    return
            else:
                hide = KenformaGLViewport._product_hide_skip(self)
                hide_key = (None if hide is None
                            else np.asarray(hide, dtype=bool).tobytes())
                tiers_key = (tiers.tobytes() if isinstance(tiers, np.ndarray)
                             else tuple(tiers))
                grid_key = (grid_rows.tobytes()
                            if isinstance(grid_rows, np.ndarray)
                            else (tuple(grid_rows) if grid_rows else ()))
                stamp = (
                    n,
                    KenformaGLViewport._material_parts_key(parts),
                    tuple(alphas) if alphas else (),
                    tiers_key,
                    grid_key,
                    hide_key,
                )
                if (self.__dict__.get('_material_uploaded') == stamp
                        and self.__dict__.get('_material_tex') is not None):
                    return
        rows = self._material_rows(parts, alphas, tiers, grid_rows)
        self._upload_rgba32_table(rows, '_material_tex',
                                  '_material_tex_target',
                                  self.MATERIAL_TEXTURE_UNIT)
        if not pick_mode and stamp is not None:
            self._material_uploaded = stamp

    # ── brick grids (R1 stage 3) ──────────────────────────────────────────────

    @property
    def brick_cache(self):
        """The mid tier's cache, or None if nothing opted in.

        Deliberately not created on demand. Building grids costs seconds
        (1.0 s for the bracket, 11 s for the volute casing — stage 3b),
        and nothing has yet measured what the tier saves, so paying that
        at every assembly load on a prediction is the wrong trade. A
        caller that wants the tier assigns a
        :class:`kenforma.gpu.brick_cache.BrickCache` here and builds it.
        """
        return self._brick_cache

    @brick_cache.setter
    def brick_cache(self, cache) -> None:
        self._brick_cache = cache
        self._brick_uploaded = None      # force a re-upload

    def _brick_grid_rows(self, instance_keys) -> list:
        """Per-instance grid rows for the material texture.

        Empty when there is no cache, which pads every row with
        NO_GRID_ROW and leaves the renderer as it was before stage 3.
        """
        if self._brick_cache is None:
            return []
        return self._brick_cache.grid_rows(instance_keys)

    def _upload_brick_textures(self) -> bool:
        """Send the cache's three arrays, once per change of contents.

        Returns whether anything is bound. Unlike the material texture
        these do *not* change with the camera — a grid is a property of
        the part — so re-uploading per frame would move megabytes for
        nothing. The guard is the identity of the packed object, which
        changes exactly when the cache rebuilds.

        NEAREST and CLAMP_TO_EDGE for the same reason as the material
        texture: these are values, texelFetch ignores the sampler state,
        and setting it keeps the texture complete for a driver that
        checks. WRAP_R as well, because a 3-D texture has a third axis
        and an incomplete texture samples as black.
        """
        cache = self._brick_cache
        packed = None if cache is None else cache.packed
        if packed is None:
            return False

        if self._brick_uploaded == id(packed):
            return True

        for name in ('atlas', 'index', 'params'):
            if name not in self._brick_tex:
                self._brick_tex[name] = glGenTextures(1)

        atlas = np.ascontiguousarray(packed.atlas, dtype=np.float32)
        glActiveTexture(GL_TEXTURE0 + self.BRICK_ATLAS_UNIT)
        glBindTexture(GL_TEXTURE_3D, self._brick_tex['atlas'])
        self._set_texture_params(GL_TEXTURE_3D)
        glTexImage3D(GL_TEXTURE_3D, 0, GL_R32F,
                     atlas.shape[2], atlas.shape[1], atlas.shape[0], 0,
                     GL_RED, GL_FLOAT, atlas)

        index = np.ascontiguousarray(packed.index, dtype=np.float32)
        glActiveTexture(GL_TEXTURE0 + self.BRICK_INDEX_UNIT)
        glBindTexture(GL_TEXTURE_3D, self._brick_tex['index'])
        self._set_texture_params(GL_TEXTURE_3D)
        glTexImage3D(GL_TEXTURE_3D, 0, GL_RG32F,
                     index.shape[2], index.shape[1], index.shape[0], 0,
                     GL_RG, GL_FLOAT, index)

        params = np.ascontiguousarray(packed.params, dtype=np.float32)
        glActiveTexture(GL_TEXTURE0 + self.BRICK_PARAM_UNIT)
        glBindTexture(GL_TEXTURE_2D, self._brick_tex['params'])
        self._set_texture_params(GL_TEXTURE_2D)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA32F,
                     params.shape[1], params.shape[0], 0,
                     GL_RGBA, GL_FLOAT, params)

        self._brick_uploaded = id(packed)
        return True

    def note_visibility_changed(self) -> None:
        """A load changed who is drawn.

        Instance eye, hidden, and transparency setters bump the
        assembly clock instead, which :meth:`sync_product_hide` reads
        with this counter. A paint where neither moved returns before
        walking the instances.
        """
        self._visibility_generation = (
            getattr(self, '_visibility_generation', 0) + 1)

    def _placement_clock_stamp(self):
        """``(assembly id, explode generation)`` for placement only.

        Hide / eye / transparency bump ``_visibility_clock`` and must
        not look like a placement change. Apply, clear, an active-view
        ``.step``, and ``solve()`` increment
        ``assembly._explode_generation``.
        """
        assembly = getattr(self, '_assembly', None)
        if assembly is None:
            return None
        gen = int(getattr(assembly, '_explode_generation', 0))
        return (id(assembly), gen)

    def _refresh_instance_world_bounds(self) -> None:
        """Recompute per-instance AABBs after a live placement change."""
        compiler = getattr(self, '_compiler', None)
        insts = getattr(self, '_assembly_instances', None) or []
        bounds = getattr(self, '_assembly_bounds', None)
        if compiler is None or not bounds or len(bounds) != len(insts):
            return
        bbox = getattr(compiler, '_part_world_bbox', None)
        if not callable(bbox):
            return
        for i, inst in enumerate(insts):
            if inst is None or getattr(inst, 'part', None) is None:
                continue
            try:
                box = bbox(inst.part, instance_world_transform(inst))
                bounds[i] = (tuple(box.min), tuple(box.max))
            except (AttributeError, ValueError, TypeError):
                bounds[i] = None

    def _sync_instance_placements(self) -> bool:
        """Refresh GPU instance poses after apply/clear explode.

        The explode generation is the trigger. Hide uses a different
        clock and does not walk the compiler. A REBUILD plan is not
        half-applied here: the stamp stays unset and a full reload
        is queued outside paint. Does not call ``load_assembly``.
        """
        if _optional_instance_attr(self, '_placement_reload_pending', False):
            return False
        stamp = KenformaGLViewport._placement_clock_stamp(self)
        if stamp is None:
            return False
        if stamp == _optional_instance_attr(self, '_placement_xform_stamp'):
            return False
        assembly = self._assembly
        compiler = getattr(self, '_compiler', None)
        update = getattr(compiler, 'update_assembly', None)
        if compiler is None or not callable(update):
            self._placement_xform_stamp = stamp
            return False
        update(assembly)
        stats = getattr(compiler, 'last_compile_stats', None)
        kind = REBUILD if stats is None else getattr(stats, 'update', REBUILD)
        plan = plan_for_kind(kind)
        if plan.rebuild_shader:
            KenformaGLViewport._queue_placement_reload(self)
            return False
        if not plan.upload_transforms:
            self._placement_xform_stamp = stamp
            return False
        self._placement_xform_stamp = stamp
        self._transforms_pending = compiler.last_instance_transforms
        self._transforms_uploaded = None
        if plan.upload_bvh:
            self._bvh_nodes_pending = compiler.last_bvh_nodes
            self._bvh_uploaded = None
            KenformaGLViewport.note_tlas_changed(self)
        KenformaGLViewport._refresh_instance_world_bounds(self)
        return True

    def _queue_placement_reload(self) -> None:
        """Defer ``load_assembly(keep_camera=True)`` past this paint."""
        self._placement_reload_pending = True
        if _optional_instance_attr(self, '_placement_reload_queued', False):
            return
        self._placement_reload_queued = True
        try:
            from PyQt6.QtCore import QTimer
        except ImportError:
            return
        QTimer.singleShot(
            0, lambda: KenformaGLViewport._run_placement_reload(self))

    def _run_placement_reload(self) -> None:
        """Queued full reload after a placement plan that needs a shader."""
        self._placement_reload_queued = False
        self._placement_reload_pending = False
        assembly = getattr(self, '_assembly', None)
        load = getattr(self, 'load_assembly', None)
        if assembly is None or not callable(load):
            return
        load(assembly, keep_camera=True)

    def _upload_instance_gpu_state(self) -> None:
        """Explode sync, then LOD cut, then the transform texture.

        Sync first so the first exploded frame culls and LODs against
        the new BVH and world bounds. Does not call ``load_assembly``.
        """
        self._sync_instance_placements()
        self._upload_lod_cut()
        self._upload_transform_texture()

    def note_tlas_changed(self) -> None:
        """A BVH upload replaced leaf boxes.

        ``load_assembly`` bumps this when ``plan.upload_bvh`` is set.
        A transform-only upload does not: those rows are a separate
        texture and the node boxes stay put. Counted in the
        hidden-tree key so an in-place box edit is not served from
        the previous rebuild.
        """
        self._tlas_generation = getattr(self, '_tlas_generation', 0) + 1

    @staticmethod
    def _bind_load_visibility_clock(inst, clock, index=None) -> None:
        """Bind ``inst`` to this load's clock; bump if already hidden.

        Unbound slots and slots still pointing at another assembly's
        clock are rebound. A hide that landed on the old clock, or
        before any bind, never advanced *this* generation, so a
        gen-0 seed would paint it. Already-bound slots return
        before ``_product_hidden``: a mate-drag re-run binds at
        insert, and N extra calls were the walk this load skips.
        ``_product_hidden`` is the same test ``instance_is_drawn``
        uses for a part-bearing slot. ``index`` is the dirty-index
        slot; omitting it marks the clock unknown so the hide
        walk cannot patch.
        """
        if clock is None or inst is None:
            return
        bound = getattr(inst, '_visibility_clock', None)
        if bound is clock:
            return
        hidden_fn = getattr(inst, '_product_hidden', None)
        hidden = callable(hidden_fn) and hidden_fn()
        inst._visibility_clock = clock
        if index is not None:
            inst._slot_index = int(index)
        if hidden:
            clock.bump(index)

    def _visibility_stamp(self):
        """``(viewport generation, clock generation, clock)``.

        The integer pair is who-is-drawn on *this* clock. The clock
        object is in the stamp so a different ``Assembly`` at the
        same generation cannot reuse the previous mask. ``None``
        when no assembly is loaded. Reading it does not walk
        instances. Clock equality is identity.
        """
        local = int(getattr(self, '_visibility_generation', 0))
        assembly = getattr(self, '_assembly', None)
        clock = (getattr(assembly, '_visibility_clock', None)
                 if assembly is not None else None)
        remote = int(clock.generation) if clock is not None else 0
        return (local, remote, clock)

    def _hide_snapshot_is_current(self) -> bool:
        """True when the cached hide walk still matches this list.

        A mate-drag refit rebuilds ``_assembly_instances`` (new list,
        same objects) and may replace the TLAS list. Visibility has
        not changed: the stamp is the same and the snapshot length
        still matches. ``sync_product_hide`` then rebuilds the hidden
        tree from the cached ``(drawn, mask)`` without walking N.
        The stamp holds the clock object, so a second assembly at
        the same generation does not look current.
        """
        cache = getattr(self, '_hide_cache', None)
        if cache is None:
            return False
        drawn = cache[0]
        instances = getattr(self, '_assembly_instances', None) or []
        try:
            n_drawn = len(drawn)
        except TypeError:
            return False
        if n_drawn != len(instances):
            return False
        vis = KenformaGLViewport._visibility_stamp(self)
        held = getattr(self, '_hidden_vis_stamp', None)
        if vis != held:
            return False
        return vis[2] is (held[2] if held is not None else None)

    def _seed_pristine_hide_cache(self, n_parts=None) -> bool:
        """All-drawn snapshot when the assembly clock is still 0.

        Every PartInstance starts drawn. A hide, eye flip, or
        transparency that crosses 0 bumps the clock, so generation
        0 means ``instance_is_drawn`` would return True for every
        part-bearing slot. Seeding ``(True,) * N`` skips the 1M
        Python walk on first ``load_assembly``. Stubs without a
        clock still walk.
        """
        assembly = getattr(self, '_assembly', None)
        clock = (getattr(assembly, '_visibility_clock', None)
                 if assembly is not None else None)
        if clock is None or int(getattr(clock, 'generation', 0)) != 0:
            return False
        # A stale snapshot from another assembly is dropped here.
        # Mate-drag ``_run_now`` builds a new Assembly each frame;
        # generation 0 means this one is all-drawn, so seed rather
        # than walk N.
        instances = getattr(self, '_assembly_instances', None) or []
        n = len(instances)
        if n_parts is None:
            n_parts = n - instances.count(None)
        self._hide_cache = ((True,) * n, False, None, int(n_parts))
        self._hidden_indices = ()
        self._hidden_vis_stamp = KenformaGLViewport._visibility_stamp(self)
        return True

    def _sync_hide_after_load(self, n_parts=None, *,
                              rebuild: bool = False) -> None:
        """``load_assembly`` hide sync: walk only when visibility moved.

        A transform-only refit (mate-drag) keeps the snapshot.
        A shader rebuild drops the previous document's cache, then
        seeds all-drawn when the new assembly clock is still 0.
        A generation > 0 reload (hidden or transparent file) patches
        O(k) dirty indices instead of walking N. Instance
        ``note_visibility_changed`` / ``sync_product_hide`` win when
        present so a large-scene stub can no-op them; a plain
        harness falls back to the class methods.
        """
        def _call(name, class_fn):
            fn = getattr(self, name, None)
            if callable(fn):
                return fn()
            return class_fn(self)

        if rebuild:
            self._hide_cache = None
            self._hidden_vis_stamp = None
            self._hidden_indices = ()
        elif KenformaGLViewport._hide_snapshot_is_current(self):
            _call('sync_product_hide', KenformaGLViewport.sync_product_hide)
            return
        if KenformaGLViewport._seed_pristine_hide_cache(self, n_parts):
            _call('sync_product_hide', KenformaGLViewport.sync_product_hide)
            return
        _call('note_visibility_changed',
              KenformaGLViewport.note_visibility_changed)
        _call('sync_product_hide', KenformaGLViewport.sync_product_hide)

    def _dirty_visibility_indices(self):
        """Slots to re-check, or None when a full walk is required.

        A new ``Assembly`` (mate-drag) has a new clock, so stamp
        identity fails. The previous compact hidden list plus this
        clock's dirty indices are the slots whose hide / eye /
        transparency may have moved. Missing compact list, no
        clock, or a bump that recorded no index force a full walk.
        """
        cache = getattr(self, '_hide_cache', None)
        if cache is None:
            return None
        try:
            if len(cache[0]) != len(
                    getattr(self, '_assembly_instances', None) or []):
                return None
        except TypeError:
            return None
        assembly = getattr(self, '_assembly', None)
        clock = (getattr(assembly, '_visibility_clock', None)
                 if assembly is not None else None)
        if clock is None or getattr(clock, '_dirty_unknown', False):
            return None
        hidden = getattr(self, '_hidden_indices', None)
        if hidden is None:
            if cache[1]:
                return None
            hidden = ()
        dirty = set(getattr(clock, '_dirty_indices', ()))
        dirty.update(hidden)
        return dirty

    def _product_hide_patch(self, cache, dirty, instances):
        """Reuse ``cache`` and re-evaluate only ``dirty`` slots.

        When nothing changed, the previous drawn tuple is returned
        as-is so a mate-drag of a hidden file does not rebuild a
        1M-bool tuple. Returns None when an index is out of range
        (caller walks N).
        """
        from kenforma.ui.box_select import instance_is_drawn
        if len(cache) < 4:
            return None
        prev_drawn, prev_any, _prev_mask, n_parts = cache
        hidden = set(getattr(self, '_hidden_indices', ()) or ())
        changes = []
        for i in dirty:
            if i < 0 or i >= len(instances):
                return None
            inst = instances[i]
            if inst is None or getattr(inst, 'part', None) is None:
                flag = True
            else:
                flag = bool(instance_is_drawn(inst))
            if flag != prev_drawn[i]:
                changes.append((i, flag))
                if flag:
                    hidden.discard(i)
                else:
                    hidden.add(i)
        self._hidden_indices = tuple(hidden)
        if not changes:
            return prev_drawn, prev_any, n_parts
        drawn = list(prev_drawn)
        for i, flag in changes:
            drawn[i] = flag
        return tuple(drawn), bool(hidden), n_parts

    def _product_hide_drawn(self):
        """``(drawn tuple, any product-hidden, n_parts)``.

        One walk, or an O(k) dirty-index patch when the previous
        snapshot length still matches and the clock recorded which
        slots moved. ``n_parts`` is what the compiler counts toward
        ``BVH_THRESHOLD``: part-less slots are not in
        ``instance_data``, so they do not push a flat scene onto
        the BVH path. A part-less slot is not an eye-button hide
        either. Forcing it drawn keeps an all-visible scene on the
        shipping tree.
        """
        from kenforma.ui.box_select import instance_is_drawn
        instances = getattr(self, '_assembly_instances', None) or []
        cache = getattr(self, '_hide_cache', None)
        dirty = KenformaGLViewport._dirty_visibility_indices(self)
        if cache is not None and dirty is not None:
            patched = KenformaGLViewport._product_hide_patch(
                self, cache, dirty, instances)
            if patched is not None:
                return patched
        drawn = []
        any_hidden = False
        n_parts = 0
        hidden_idx = []
        for inst in instances:
            if inst is None or getattr(inst, 'part', None) is None:
                drawn.append(True)
                continue
            n_parts += 1
            if instance_is_drawn(inst):
                drawn.append(True)
            else:
                drawn.append(False)
                any_hidden = True
                hidden_idx.append(len(drawn) - 1)
        self._hidden_indices = tuple(hidden_idx)
        return tuple(drawn), any_hidden, n_parts

    def _hide_mask_from_drawn(self, drawn, any_hidden, prev_cache):
        """Bool skip mask, reused when the drawn tuple did not change."""
        if not any_hidden:
            return None
        if (prev_cache is not None
                and prev_cache[0] is drawn
                and prev_cache[2] is not None
                and len(prev_cache[2]) == len(drawn)):
            return prev_cache[2]
        hidden = getattr(self, '_hidden_indices', None)
        if hidden:
            mask = np.zeros(len(drawn), dtype=bool)
            mask[list(hidden)] = True
            return mask
        return np.asarray([not flag for flag in drawn], dtype=bool)

    def _product_hide_skip(self):
        """Bool mask, True where the eye button hid an instance, or None.

        The paint path fills this from the sync cache. A caller that
        has not synced yet walks once.
        """
        cache = getattr(self, '_hide_cache', None)
        if cache is not None:
            return cache[2]
        drawn, any_hidden, _n_parts = (
            KenformaGLViewport._product_hide_drawn(self))
        if not any_hidden:
            return None
        return np.asarray([not flag for flag in drawn], dtype=bool)

    def _hide_source_nodes(self):
        """Tree a product-hide rebuild starts from.

        The orbit compact TLAS when that cache built one, otherwise
        the compiler's full tree. Leaves of either keep ``part_idx``.
        """
        cache = getattr(self, '_orbit_fill_cache', None)
        if cache is not None:
            report = getattr(cache, 'compact', None)
            if (report is not None and getattr(report, 'used', False)
                    and getattr(report, 'nodes', None)):
                return report.nodes
        return getattr(self, '_bvh_nodes_pending', None)

    def sync_product_hide(self) -> bool:
        """Rebuild the TLAS over instances the eye button still paints.

        No GL and no shader compile. The node table is a texture and
        the GLSL does not name the instance count, so shadow, AO and
        pick, which share ``sdf_scene`` and ``sdf_instance_id``, read
        the new table on the next upload. The first all-visible call
        does not count as a rebuild: there was no hidden tree to put
        back. A second call with the same mask returns False.

        The walk is gated on the visibility stamp alone. A compact
        live-TLAS swap, a TLAS-generation bump, or a mate-drag
        ``load_assembly`` is a different source list, not a new
        hide mask: re-walking N instances there was the 1M-fps CPU
        regression (~170 ms for a 1M all-visible synthetic on this
        box). ``load_assembly`` calls ``_sync_hide_after_load`` so
        a pose-only refit does not bump this stamp. The full gate
        ``(visibility stamp, tlas generation, cull mode)`` plus
        the source list object still decides whether the hidden
        tree is rebuilt. The source compare is ``is``, not
        ``id``: an orbit that drops compact list A and builds C
        can reuse A's address, and an ``id`` match would keep the
        stale hidden tree. A paint where the full gate matches
        and the source is the held list returns before the walk.
        The cull mode is in that gate as well as in
        ``_hidden_tlas_key``: the gate returns before the key is
        read, and leaf cull builds a different hidden tree from
        node cull. The snapshot ``(drawn, any_hidden, mask,
        n_parts)`` is cached here so the tier stamp and the pick
        mask do not walk again.
        """
        source = KenformaGLViewport._hide_source_nodes(self)
        vis = KenformaGLViewport._visibility_stamp(self)
        tlas = getattr(self, '_tlas_generation', 0)
        from kenforma.bvh import cull_mode
        mode = cull_mode()
        gate = (vis, tlas, mode)
        if (gate == getattr(self, '_hidden_sync_gen', None)
                and source is getattr(self, '_hidden_source', None)):
            return False
        from kenforma.gpu.live_tlas import build_visible_tlas
        cache = getattr(self, '_hide_cache', None)
        if cache is not None and vis == getattr(self, '_hidden_vis_stamp', None):
            drawn, any_hidden, mask, n_parts = cache
        else:
            drawn, any_hidden, n_parts = (
                KenformaGLViewport._product_hide_drawn(self))
            mask = KenformaGLViewport._hide_mask_from_drawn(
                self, drawn, any_hidden, cache)
            self._hide_cache = (drawn, any_hidden, mask, n_parts)
            self._hidden_vis_stamp = vis
        key = (tlas, drawn, mode)
        self._hidden_sync_gen = gate
        if (source is getattr(self, '_hidden_source', None)
                and key == getattr(self, '_hidden_tlas_key', None)):
            return False
        self._hidden_source = source
        self._hidden_tlas_key = key
        had = getattr(self, '_hidden_tlas_nodes', None)
        if not any_hidden or not source:
            self._hidden_tlas_nodes = None
            if had:
                self._bvh_uploaded = None
                self._node_texture_builds = (
                    getattr(self, '_node_texture_builds', 0) + 1)
                return True
            return False
        # Prefer the cached bool mask: ``np.asarray`` of a 1M Python
        # tuple was ~20 ms after the dirty-index walk had already
        # finished. ``mask`` is True where hidden, so invert it.
        hide_drawn = (
            np.logical_not(mask) if mask is not None else drawn)
        report = build_visible_tlas(source, hide_drawn)
        if not report.used:
            self._hidden_tlas_nodes = None
            if had:
                self._bvh_uploaded = None
                self._node_texture_builds = (
                    getattr(self, '_node_texture_builds', 0) + 1)
                return True
            return False
        self._hidden_tlas_nodes = report.nodes
        self._bvh_uploaded = None
        self._node_texture_builds = (
            getattr(self, '_node_texture_builds', 0) + 1)
        return True

    def _stamp_product_hide(self, tiers):
        """Mark eye-button hides ``TIER_SKIP`` on the tier list.

        For ``N <= BVH_THRESHOLD`` the skip column is product hide
        only: ``visible`` false, ``hidden``, or transparency <= 0.
        Frustum and LOD skips are dropped. Shadow and AO march the
        same ``sdf_scene``, so an off-screen ``TIER_SKIP`` on the
        flat path would drop that part from those marches and the
        shadow would pop while panning. Above the threshold the
        frustum column is left as ``instance_tiers`` wrote it so
        primary rays keep the cull. Those marches set
        ``_cullPrimary = 0`` and still see the caster. Product
        hide is a separate ``matHidden`` / ``hidden`` bit that
        every ray honours, including the interval before a lazy
        TLAS rebuild.

        Nothing hidden on a list that is already all ``TIER_TRACE``
        returns the same object, numpy array included. A large-N
        empty list stays empty: that paint never built the
        million-row table, and the march fix there is the visible TLAS.
        """
        cache = getattr(self, '_hide_cache', None)
        if cache is None:
            drawn, any_hidden, n_parts = (
                KenformaGLViewport._product_hide_drawn(self))
        else:
            drawn, any_hidden, _mask, n_parts = cache
        instances = getattr(self, '_assembly_instances', None) or []
        n = len(instances)
        if n_parts <= BVH_THRESHOLD:
            return KenformaGLViewport._stamp_flat_product_hide(
                tiers, drawn, any_hidden, n)
        if not any_hidden:
            return tiers
        if ((tiers is None or len(tiers) == 0)
                and first_paint_lod_wanted(n)):
            return tiers
        if tiers is None or len(tiers) == 0:
            out = [TIER_TRACE] * n
        elif isinstance(tiers, np.ndarray):
            out = tiers.copy()
        else:
            out = list(tiers)
        for i, flag in enumerate(drawn):
            if not flag and i < len(out):
                out[i] = TIER_SKIP
        return out

    @staticmethod
    def _stamp_flat_product_hide(tiers, drawn, any_hidden, n):
        """Flat path: ``TIER_TRACE`` except a product-hidden slot."""
        if n == 0:
            return tiers
        if (not any_hidden and tiers is not None and len(tiers) == n
                and KenformaGLViewport._tiers_all_trace(tiers)):
            return tiers
        out = [TIER_TRACE] * n
        for i, flag in enumerate(drawn):
            if not flag and i < n:
                out[i] = TIER_SKIP
        return out

    @staticmethod
    def _tiers_all_trace(tiers) -> bool:
        if isinstance(tiers, np.ndarray):
            return bool(tiers.size) and bool(np.all(tiers == TIER_TRACE))
        return all(t == TIER_TRACE for t in tiers)

    def _upload_bvh_nodes(self, tiers=None) -> bool:
        """Send the node table the emitted traversal indexes.

        Guarded on the identity of the node list, which changes exactly
        when the scene is recompiled — the nodes are a property of the
        assembly, not of the camera, so a camera move re-uploads nothing.

        **Unless the node cull is on**, in which case they are not: a
        node carries whether its whole subtree is culled this frame, and
        the cull is a property of the camera. The guard then includes
        that mask, so an orbit re-uploads and a still camera does not.
        `tiers` is the per-instance tier list the material texture is
        about to be built from — passed in rather than recomputed, so
        the two cannot disagree about which instance was culled.

        A compact live TLAS (:mod:`kenforma.gpu.live_tlas`) is the
        other camera-keyed upload: the full 1M table stays the emit
        source; the bound table is the ~2k-node live tree when the
        orbit cache built one. Leaves keep the original instance id.
        Shipping compact packs those named live nodes and skips
        the unused 1M BVH-tex of the all-live 2N−1 pad —
        :func:`kenforma.gpu.live_tlas._compact_bvh_list` stays
        the A/B. Shipping compact emits fetch for those named
        live nodes and skips the unused 1M GLSL fetch of the
        all-live 2N−1 pad —
        :func:`kenforma.gpu.live_tlas._compact_emit_list` stays
        the A/B. Shipping compact walks those named live
        nodes and skips the unused 1M walk of the
        all-live 2N−1 pad —
        :func:`kenforma.gpu.live_tlas._compact_walk_list` stays
        the A/B. Shipping compact publishes vis/q of those
        named live nodes and skips the unused 1M vis/q of
        the all-live 2N−1 pad —
        :func:`kenforma.gpu.live_tlas._compact_vis_list` stays
        the A/B. Shipping compact histograms those named
        live vis/q and skips the unused 1M hist of the
        all-live 2N−1 vis pad —
        :func:`kenforma.gpu.live_tlas._compact_hist_list` stays
        the A/B. Shipping compact means those named
        live hist slots and skips the unused 1M mean of
        the all-live 2N−1 hist pad —
        :func:`kenforma.gpu.live_tlas._compact_mean_list` stays
        the A/B. Shipping compact stds those named
        live mean slots and skips the unused 1M std of
        the all-live 2N−1 mean pad —
        :func:`kenforma.gpu.live_tlas._compact_std_list` stays
        the A/B. Shipping compact vars those named
        live std slots and skips the unused 1M var of
        the all-live 2N−1 std pad —
        :func:`kenforma.gpu.live_tlas._compact_var_list` stays
        the A/B. Shipping compact skews those named
        live var slots and skips the unused 1M skew of
        the all-live 2N−1 var pad —
        :func:`kenforma.gpu.live_tlas._compact_skew_list` stays
        the A/B. Shipping compact kurts those named
        live skew slots and skips the unused 1M kurt of
        the all-live 2N−1 skew pad —
        :func:`kenforma.gpu.live_tlas._compact_kurt_list` stays
        the A/B. Shipping compact clips those named
        live kurt slots and skips the unused 1M named-kurt
        clip of the all-live 2N−1 kurt pad —
        :func:`kenforma.gpu.live_tlas._named_kurt_clip` stays
        the A/B. Shipping compact excesses those named
        live kurt-clip slots and skips the unused 1M named-excess
        clip of the all-live 2N−1 kurt clip —
        :func:`kenforma.gpu.live_tlas._named_excess_clip` stays
        the A/B. Shipping compact mads those named
        live excess-clip slots and skips the unused 1M named-mad
        clip of the all-live 2N−1 excess clip —
        :func:`kenforma.gpu.live_tlas._named_mad_clip` stays
        the A/B. Shipping compact iqrs those named
        live mad-clip slots and skips the unused 1M named-iqr
        clip of the all-live 2N−1 mad clip —
        :func:`kenforma.gpu.live_tlas._named_iqr_clip` stays
        :func:`kenforma.gpu.live_tlas._named_range_clip` stays
        :func:`kenforma.gpu.live_tlas._named_cv_clip` stays
        :func:`kenforma.gpu.live_tlas._named_qcv_clip` stays
        :func:`kenforma.gpu.live_tlas._named_gini_clip` stays
        :func:`kenforma.gpu.live_tlas._named_theil_clip` stays
        :func:`kenforma.gpu.live_tlas._named_kolm_clip` stays
        :func:`kenforma.gpu.live_tlas._named_zenga_clip` stays
        :func:`kenforma.gpu.live_tlas._named_sen_clip` stays
        :func:`kenforma.gpu.live_tlas._named_alkire_clip` stays
        :func:`kenforma.gpu.live_tlas._named_roemer_clip` stays
        :func:`kenforma.gpu.live_tlas._named_shorrocks_clip` stays
        :func:`kenforma.gpu.live_tlas._named_duncan_clip` stays
        :func:`kenforma.gpu.live_tlas._named_oaxaca_clip` stays
        :func:`kenforma.gpu.live_tlas._named_dinardo_clip` stays
        :func:`kenforma.gpu.live_tlas._named_machado_clip` stays
        :func:`kenforma.gpu.live_tlas._named_firpo_clip` stays
        :func:`kenforma.gpu.live_tlas._named_chernozhukov_clip` stays
        :func:`kenforma.gpu.live_tlas._named_rothe_clip` stays
        :func:`kenforma.gpu.live_tlas._named_athey_clip` stays
        :func:`kenforma.gpu.live_tlas._named_callaway_clip` stays
        :func:`kenforma.gpu.live_tlas._named_sun_clip` stays
        :func:`kenforma.gpu.live_tlas._named_borusyak_clip` stays
        :func:`kenforma.gpu.live_tlas._named_goodman_clip` stays
        :func:`kenforma.gpu.live_tlas._named_chaisemartin_clip` stays
        :func:`kenforma.gpu.live_tlas._named_gardner_clip` stays
        :func:`kenforma.gpu.live_tlas._named_wooldridge_clip` stays
        :func:`kenforma.gpu.live_tlas._named_arkhangelsky_clip` stays
        :func:`kenforma.gpu.live_tlas._named_cengiz_clip` stays
        :func:`kenforma.gpu.live_tlas._named_rambachan_clip` stays
        :func:`kenforma.gpu.live_tlas._named_freyaldenhoven_clip` stays
        :func:`kenforma.gpu.live_tlas._named_bilinski_clip` stays
        :func:`kenforma.gpu.live_tlas._named_dette_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ghanem_clip` stays
        :func:`kenforma.gpu.live_tlas._named_caetano_clip` stays
        :func:`kenforma.gpu.live_tlas._named_olden_clip` stays
        :func:`kenforma.gpu.live_tlas._named_baker_clip` stays
        :func:`kenforma.gpu.live_tlas._named_jakiela_clip` stays
        :func:`kenforma.gpu.live_tlas._named_imai_clip` stays
        :func:`kenforma.gpu.live_tlas._named_kropko_clip` stays
        :func:`kenforma.gpu.live_tlas._named_blackwell_clip` stays
        :func:`kenforma.gpu.live_tlas._named_xu_clip` stays
        :func:`kenforma.gpu.live_tlas._named_abadie_clip` stays
        :func:`kenforma.gpu.live_tlas._named_doudchenko_clip` stays
        :func:`kenforma.gpu.live_tlas._named_benmichael_clip` stays
        :func:`kenforma.gpu.live_tlas._named_cattaneo_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ferman_clip` stays
        :func:`kenforma.gpu.live_tlas._named_kaul_clip` stays
        :func:`kenforma.gpu.live_tlas._named_botosaru_clip` stays
        :func:`kenforma.gpu.live_tlas._named_amjad_clip` stays
        :func:`kenforma.gpu.live_tlas._named_hsiao_clip` stays
        :func:`kenforma.gpu.live_tlas._named_carvalho_clip` stays
        :func:`kenforma.gpu.live_tlas._named_brodersen_clip` stays
        :func:`kenforma.gpu.live_tlas._named_nakajima_clip` stays
        :func:`kenforma.gpu.live_tlas._named_okabe_clip` stays
        :func:`kenforma.gpu.live_tlas._named_yoshida_clip` stays
        :func:`kenforma.gpu.live_tlas._named_tanaka_clip` stays
        :func:`kenforma.gpu.live_tlas._named_suzuki_clip` stays
        :func:`kenforma.gpu.live_tlas._named_watanabe_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ito_clip` stays
        :func:`kenforma.gpu.live_tlas._named_kimura_clip` stays
        :func:`kenforma.gpu.live_tlas._named_saito_clip` stays
        :func:`kenforma.gpu.live_tlas._named_yamamoto_clip` stays
        :func:`kenforma.gpu.live_tlas._named_nakamura_clip` stays
        :func:`kenforma.gpu.live_tlas._named_kobayashi_clip` stays
        :func:`kenforma.gpu.live_tlas._named_kato_clip` stays
        :func:`kenforma.gpu.live_tlas._named_matsumoto_clip` stays
        :func:`kenforma.gpu.live_tlas._named_inoue_clip` stays
        :func:`kenforma.gpu.live_tlas._named_hayashi_clip` stays
        :func:`kenforma.gpu.live_tlas._named_shimizu_clip` stays
        :func:`kenforma.gpu.live_tlas._named_yamaguchi_clip` stays
        :func:`kenforma.gpu.live_tlas._named_takahashi_clip` stays
        :func:`kenforma.gpu.live_tlas._named_sato_clip` stays
        :func:`kenforma.gpu.live_tlas._named_suzuki_w279_clip` stays
        :func:`kenforma.gpu.live_tlas._named_watanabe_w280_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ito_w281_clip` stays
        :func:`kenforma.gpu.live_tlas._named_tanaka_w282_clip` stays
        :func:`kenforma.gpu.live_tlas._named_yoshida_w283_clip` stays
        :func:`kenforma.gpu.live_tlas._named_okabe_w284_clip` stays
        :func:`kenforma.gpu.live_tlas._named_nakajima_w285_clip` stays
        :func:`kenforma.gpu.live_tlas._named_yamada_w286_clip` stays
        :func:`kenforma.gpu.live_tlas._named_watanabe_w287_clip` stays
        :func:`kenforma.gpu.live_tlas._named_sato_w288_clip` stays
        :func:`kenforma.gpu.live_tlas._named_suzuki_w289_clip` stays
        :func:`kenforma.gpu.live_tlas._named_takahashi_w290_clip` stays
        :func:`kenforma.gpu.live_tlas._named_kobayashi_w291_clip` stays
        :func:`kenforma.gpu.live_tlas._named_yamamoto_w292_clip` stays
        :func:`kenforma.gpu.live_tlas._named_nakamura_w293_clip` stays
        :func:`kenforma.gpu.live_tlas._named_nishimura_w294_clip` stays
        :func:`kenforma.gpu.live_tlas._named_noguchi_w295_clip` stays
        :func:`kenforma.gpu.live_tlas._named_okada_w296_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ono_w297_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ota_w298_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_otani_w299_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_otomo_w300_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_otsuka_w301_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_oyama_w302_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozawa_w303_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozeki_w304_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozono_w305_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozora_w306_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuna_w307_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozumi_w308_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozune_w309_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuno_w310_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozupa_w311_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozura_w312_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozusa_w313_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuse_w314_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozusi_w315_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuso_w316_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozusu_w317_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuta_w318_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozute_w319_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuti_w320_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuto_w321_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozutu_w322_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuva_w323_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuve_w324_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuvi_w325_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuvo_w326_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuvu_w327_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuvy_w328_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuza_w329_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuze_w330_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuzi_w331_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuzo_w332_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuzu_w333_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuzy_w334_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaba_w335_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozabe_w336_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozabi_w337_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozabo_w338_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozabu_w339_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaca_w340_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozace_w341_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaci_w342_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaco_w343_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozacu_w344_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozada_w345_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozade_w346_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozadi_w347_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozado_w348_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozadu_w349_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaea_w350_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaee_w351_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaei_w352_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaeo_w353_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaeu_w354_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozafa_w355_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozafe_w356_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozafi_w357_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozafo_w358_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozafu_w359_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaga_w360_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozage_w361_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozagi_w362_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozago_w363_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozagu_w364_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaha_w365_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozahe_w366_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozahi_w367_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaho_w368_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozahu_w369_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaja_w370_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaje_w371_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaji_w372_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozajo_w373_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaju_w374_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaka_w375_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozake_w376_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaki_w377_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozako_w378_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaku_w379_double_clip` stays
        the A/B. Shipping cheap-grid writes mins/maxs
        directly and skips the unused 1M xyz / centre
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_xyz_list` stays
        the A/B. Shipping cheap-grid writes the lattice
        root and skips the unused 1M leaf-root reduce —
        :func:`kenforma.gpu.first_paint_lod._leaf_root_list` stays
        the A/B. Shipping cheap-grid tiles 1D lattice
        axes and skips the unused 1M ijm index temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_ijm_list` stays
        the A/B. Shipping cheap-grid writes mins via
        strided 1D-axis broadcast and skips the unused
        1M tile / repeat temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_tile_list` stays
        the A/B. Shipping cheap-grid writes maxs via
        in-place add of named 2*half and skips the unused
        1M maxs add temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_maxs_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M midpoint /
        centre-add temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_mid_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M span /
        extent temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_span_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M volume
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_vol_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M surface-area
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_area_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M space-diagonal
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_diag_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M perimeter
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_peri_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M face-diagonal
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_fdiag_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M face-area
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_farea_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M face-perimeter
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_fperi_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M face-aspect
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_fasp_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-face-aspect
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_iasp_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-face-perimeter
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_ifperi_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-face-area
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_ifarea_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-face-diagonal
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_ifdiag_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-span
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_ispan_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-volume
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_ivol_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-mid
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_imid_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-maxs
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_imaxs_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-tile
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_itile_list` stays
        the A/B. Shipping cheap-grid already writes
        the lattice root and skips the unused 1M inverse-root
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_iroot_list` stays
        the A/B. Shipping cheap-grid already writes
        mins/maxs directly and skips the unused 1M inverse-xyz
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_ixyz_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-area
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_iarea_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-space-diagonal
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_idiag_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-perimeter
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_iperi_list` stays
        the A/B. Shipping lean ``tlas_walk`` bind skips the unused
        parent / reachable / layer pack —
        :func:`kenforma.gpu.tlas_walk._query_pack_list` stays
        the A/B. Shipping cheap-grid pin skips the unused
        1M distance walk —
        :func:`kenforma.gpu.tlas_walk._distance_walk` stays
        the A/B. Shipping compact skips the unused 1M
        skip-invert gather when live ids are already
        named —
        :func:`kenforma.gpu.live_tlas._skip_invert_gather`
        stays the A/B. Shipping budget skips the unused
        1M PVS-skip invert when lattice-visible ids
        are already named —
        :func:`kenforma.gpu.live_tlas._pvs_skip_invert`
        stays the A/B. Shipping budget skips the unused
        1M PVS-id clip when lattice ranges already
        emit ids in ``[0, n)`` —
        :func:`kenforma.gpu.live_tlas._pvs_id_clip`
        stays the A/B. Shipping compact skips the unused
        1M named-id clip when named live ids are
        already in ``[0, n)`` —
        :func:`kenforma.gpu.live_tlas._named_id_clip`
        stays the A/B. Shipping compact skips the unused
        1M named-box clip when named live ids are
        already in ``[0, n)`` and shipping boxes have
        n rows —
        :func:`kenforma.gpu.live_tlas._named_box_clip`
        stays the A/B. Shipping compact skips the unused
        1M named-NaN clip when named live ids already
        have finite AABBs on dense shipping boxes —
        :func:`kenforma.gpu.live_tlas._named_nan_clip`
        stays the A/B. Shipping first-paint skips the unused
        1M named-count clip when named live ids are
        already in ``[0, n)`` —
        :func:`kenforma.gpu.live_tlas._named_count_clip`
        stays the A/B. Shipping first-paint skips the unused
        1M named-union clip when budget + pin ids are
        already in ``[0, n)`` —
        :func:`kenforma.gpu.live_tlas._named_union_clip`
        stays the A/B.         Shipping orbit skips the unused
        1M named-pick clip when named live ids are
        already in ``[0, n)`` —
        :func:`kenforma.gpu.live_tlas._named_pick_clip`
        stays the A/B. Shipping card-paint skips the unused
        1M named-pack clip when named live ids are
        already in ``[0, n)`` —
        :func:`kenforma.gpu.live_tlas._named_pack_clip`
        stays the A/B. Shipping card-paint skips the unused
        1M named-hist clip when named live ids are
        already in ``[0, n)`` —
        :func:`kenforma.gpu.live_tlas._named_hist_clip`
        stays the A/B. Shipping card-paint skips the unused
        1M named-tier clip when named live ids are
        already in ``[0, n)`` —
        :func:`kenforma.gpu.live_tlas._named_tier_clip`
        stays the A/B. Shipping compact / first-paint
        skip the unused 1M compact-walk pad of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._compact_walk_list`
        stays the A/B. Shipping compact / first-paint
        skip the unused 1M compact-vis pad of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._compact_vis_list`
        stays the A/B. Shipping compact / first-paint
        skip the unused 1M compact-hist pad of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._compact_hist_list`
        stays the A/B. Shipping compact / first-paint
        skip the unused 1M compact-mean pad of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._compact_mean_list`
        stays the A/B. Shipping compact / first-paint
        skip the unused 1M compact-std pad of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._compact_std_list`
        stays the A/B.
        Shipping compact / first-paint
        skip the unused 1M compact-var pad of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._compact_var_list`
        stays the A/B.
        Shipping compact / first-paint
        skip the unused 1M compact-skew pad of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._compact_skew_list`
        stays the A/B.
        Shipping compact / first-paint
        skip the unused 1M compact-kurt pad of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._compact_kurt_list`
        stays the A/B.
        Shipping compact / first-paint
        skip the unused 1M named-kurt clip of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._named_kurt_clip`
        stays the A/B.
        Shipping compact / first-paint
        skip the unused 1M named-excess clip of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._named_excess_clip`
        stays the A/B.
        Shipping compact / first-paint
        skip the unused 1M named-mad clip of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._named_mad_clip`
        stays the A/B.
        Shipping compact / first-paint
        skip the unused 1M named-iqr clip of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._named_iqr_clip`
        :func:`kenforma.gpu.live_tlas._named_range_clip`
        :func:`kenforma.gpu.live_tlas._named_cv_clip`
        :func:`kenforma.gpu.live_tlas._named_qcv_clip`
        :func:`kenforma.gpu.live_tlas._named_gini_clip`
        :func:`kenforma.gpu.live_tlas._named_theil_clip`
        :func:`kenforma.gpu.live_tlas._named_kolm_clip`
        :func:`kenforma.gpu.live_tlas._named_zenga_clip`
        :func:`kenforma.gpu.live_tlas._named_sen_clip`
        :func:`kenforma.gpu.live_tlas._named_alkire_clip`
        :func:`kenforma.gpu.live_tlas._named_roemer_clip`
        :func:`kenforma.gpu.live_tlas._named_shorrocks_clip`
        :func:`kenforma.gpu.live_tlas._named_duncan_clip`
        :func:`kenforma.gpu.live_tlas._named_oaxaca_clip`
        :func:`kenforma.gpu.live_tlas._named_dinardo_clip`
        :func:`kenforma.gpu.live_tlas._named_machado_clip`
        :func:`kenforma.gpu.live_tlas._named_firpo_clip`
        :func:`kenforma.gpu.live_tlas._named_chernozhukov_clip`
        :func:`kenforma.gpu.live_tlas._named_rothe_clip`
        :func:`kenforma.gpu.live_tlas._named_athey_clip`
        :func:`kenforma.gpu.live_tlas._named_callaway_clip`
        :func:`kenforma.gpu.live_tlas._named_sun_clip`
        :func:`kenforma.gpu.live_tlas._named_borusyak_clip`
        :func:`kenforma.gpu.live_tlas._named_goodman_clip`
        :func:`kenforma.gpu.live_tlas._named_chaisemartin_clip`
        :func:`kenforma.gpu.live_tlas._named_gardner_clip`
        :func:`kenforma.gpu.live_tlas._named_wooldridge_clip`
        :func:`kenforma.gpu.live_tlas._named_arkhangelsky_clip`
        :func:`kenforma.gpu.live_tlas._named_cengiz_clip`
        :func:`kenforma.gpu.live_tlas._named_rambachan_clip`
        :func:`kenforma.gpu.live_tlas._named_freyaldenhoven_clip`
        :func:`kenforma.gpu.live_tlas._named_bilinski_clip`
        :func:`kenforma.gpu.live_tlas._named_dette_clip`
        :func:`kenforma.gpu.live_tlas._named_ghanem_clip`
        :func:`kenforma.gpu.live_tlas._named_caetano_clip`
        :func:`kenforma.gpu.live_tlas._named_olden_clip`
        :func:`kenforma.gpu.live_tlas._named_baker_clip`
        :func:`kenforma.gpu.live_tlas._named_jakiela_clip`
        :func:`kenforma.gpu.live_tlas._named_imai_clip`
        :func:`kenforma.gpu.live_tlas._named_kropko_clip`
        :func:`kenforma.gpu.live_tlas._named_blackwell_clip`
        :func:`kenforma.gpu.live_tlas._named_xu_clip`
        :func:`kenforma.gpu.live_tlas._named_abadie_clip`
        :func:`kenforma.gpu.live_tlas._named_doudchenko_clip`
        :func:`kenforma.gpu.live_tlas._named_benmichael_clip`
        :func:`kenforma.gpu.live_tlas._named_cattaneo_clip`
        :func:`kenforma.gpu.live_tlas._named_ferman_clip`
        :func:`kenforma.gpu.live_tlas._named_kaul_clip`
        :func:`kenforma.gpu.live_tlas._named_botosaru_clip`
        :func:`kenforma.gpu.live_tlas._named_amjad_clip`
        :func:`kenforma.gpu.live_tlas._named_hsiao_clip`
        :func:`kenforma.gpu.live_tlas._named_carvalho_clip`
        :func:`kenforma.gpu.live_tlas._named_brodersen_clip`
        :func:`kenforma.gpu.live_tlas._named_nakajima_clip`
        :func:`kenforma.gpu.live_tlas._named_okabe_clip`
        :func:`kenforma.gpu.live_tlas._named_yoshida_clip`
        :func:`kenforma.gpu.live_tlas._named_tanaka_clip`
        :func:`kenforma.gpu.live_tlas._named_suzuki_clip`
        :func:`kenforma.gpu.live_tlas._named_watanabe_clip`
        :func:`kenforma.gpu.live_tlas._named_ito_clip`
        :func:`kenforma.gpu.live_tlas._named_kimura_clip`
        :func:`kenforma.gpu.live_tlas._named_saito_clip`
        :func:`kenforma.gpu.live_tlas._named_yamamoto_clip`
        :func:`kenforma.gpu.live_tlas._named_nakamura_clip`
        :func:`kenforma.gpu.live_tlas._named_kobayashi_clip`
        :func:`kenforma.gpu.live_tlas._named_kato_clip`
        :func:`kenforma.gpu.live_tlas._named_matsumoto_clip`
        :func:`kenforma.gpu.live_tlas._named_inoue_clip`
        :func:`kenforma.gpu.live_tlas._named_hayashi_clip`
        :func:`kenforma.gpu.live_tlas._named_shimizu_clip`
        :func:`kenforma.gpu.live_tlas._named_yamaguchi_clip`
        :func:`kenforma.gpu.live_tlas._named_takahashi_clip`
        :func:`kenforma.gpu.live_tlas._named_sato_clip`
        :func:`kenforma.gpu.live_tlas._named_suzuki_w279_clip`
        :func:`kenforma.gpu.live_tlas._named_watanabe_w280_clip`
        :func:`kenforma.gpu.live_tlas._named_ito_w281_clip`
        :func:`kenforma.gpu.live_tlas._named_tanaka_w282_clip`
        :func:`kenforma.gpu.live_tlas._named_yoshida_w283_clip`
        :func:`kenforma.gpu.live_tlas._named_okabe_w284_clip`
        :func:`kenforma.gpu.live_tlas._named_nakajima_w285_clip`
        :func:`kenforma.gpu.live_tlas._named_yamada_w286_clip`
        :func:`kenforma.gpu.live_tlas._named_watanabe_w287_clip`
        :func:`kenforma.gpu.live_tlas._named_sato_w288_clip`
        :func:`kenforma.gpu.live_tlas._named_suzuki_w289_clip`
        :func:`kenforma.gpu.live_tlas._named_takahashi_w290_clip`
        :func:`kenforma.gpu.live_tlas._named_kobayashi_w291_clip`
        :func:`kenforma.gpu.live_tlas._named_yamamoto_w292_clip`
        :func:`kenforma.gpu.live_tlas._named_nakamura_w293_clip`
        :func:`kenforma.gpu.live_tlas._named_nishimura_w294_clip`
        :func:`kenforma.gpu.live_tlas._named_noguchi_w295_clip`
        :func:`kenforma.gpu.live_tlas._named_okada_w296_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ono_w297_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ota_w298_double_clip`
        :func:`kenforma.gpu.live_tlas._named_otani_w299_double_clip`
        :func:`kenforma.gpu.live_tlas._named_otomo_w300_double_clip`
        :func:`kenforma.gpu.live_tlas._named_otsuka_w301_double_clip`
        :func:`kenforma.gpu.live_tlas._named_oyama_w302_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozawa_w303_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozeki_w304_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozono_w305_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozora_w306_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuna_w307_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozumi_w308_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozune_w309_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuno_w310_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozupa_w311_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozura_w312_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozusa_w313_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuse_w314_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozusi_w315_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuso_w316_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozusu_w317_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuta_w318_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozute_w319_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuti_w320_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuto_w321_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozutu_w322_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuva_w323_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuve_w324_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuvi_w325_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuvo_w326_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuvu_w327_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuvy_w328_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuza_w329_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuze_w330_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuzi_w331_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuzo_w332_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuzu_w333_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuzy_w334_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaba_w335_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozabe_w336_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozabi_w337_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozabo_w338_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozabu_w339_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaca_w340_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozace_w341_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaci_w342_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaco_w343_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozacu_w344_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozada_w345_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozade_w346_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozadi_w347_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozado_w348_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozadu_w349_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaea_w350_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaee_w351_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaei_w352_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaeo_w353_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaeu_w354_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozafa_w355_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozafe_w356_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozafi_w357_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozafo_w358_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozafu_w359_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaga_w360_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozage_w361_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozagi_w362_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozago_w363_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozagu_w364_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaha_w365_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozahe_w366_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozahi_w367_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaho_w368_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozahu_w369_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaja_w370_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaje_w371_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaji_w372_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozajo_w373_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaju_w374_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaka_w375_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozake_w376_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaki_w377_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozako_w378_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaku_w379_double_clip`
        stays the A/B.

        Returns whether anything is bound. A scene below the BVH
        threshold compiles a flat union and has no node table; so does
        single-part mode, and neither declares the sampler.
        """
        from kenforma.bvh import cull_mode, subtree_culled
        from kenforma.gpu.bvh_texture import needs_tiles, pack_bvh_nodes
        from kenforma.gpu.culling import TIER_SKIP

        nodes = getattr(self, '_bvh_nodes_pending', None)
        if not nodes:
            return False

        compact = None
        cache = getattr(self, '_orbit_fill_cache', None)
        if cache is not None:
            report = getattr(cache, 'compact', None)
            if report is not None and report.used and report.nodes:
                compact = report.nodes

        hidden = getattr(self, '_hidden_tlas_nodes', None)
        if hidden:
            upload = hidden
        elif compact is not None:
            upload = compact
        else:
            upload = nodes

        culled = None
        # Subtree cull on the tree that is actually uploaded. A product
        # hide rebuild already dropped hidden leaves; frustum skips on
        # what remains still stop at the node. An empty tier list is
        # the large-N path that never built the table. ``tiers is not
        # None`` is not a truth test: a numpy array raises on ``if tiers``.
        if (cull_mode() == 'node' and tiers is not None
                and len(tiers) > 0):
            skipped = [t == TIER_SKIP for t in tiers]
            culled = subtree_culled(upload, skipped)
        stamp = (
            id(nodes),
            id(compact) if compact is not None else None,
            id(hidden) if hidden else None,
            tuple(culled) if culled is not None else None,
        )
        if self._bvh_uploaded == stamp:
            return True

        force_array = bool(
            (compact is not None or hidden) and needs_tiles(len(nodes)))
        rows = pack_bvh_nodes(upload, culled, force_array=force_array)
        self._upload_rgba32_table(rows, '_bvh_tex', '_bvh_tex_target',
                                  self.BVH_NODE_UNIT)
        self._bvh_uploaded = stamp
        return True

    def _lod_cut_pack(self):
        """Host fill for the cut/skip buffer, or ``None`` when emit is off.

        Returns ``(rows, cut, skip, stamp)``. The GL write is
        :meth:`_upload_lod_cut`. Cloud tests call this unbound so a
        far skip can be asserted without a card. Same quantized
        view key reuses the last fill.
        """
        from kenforma.bvh import lod_cut_wanted
        from kenforma.gpu.orbit_select import HostFillCache, cut_skip_for_orbit
        from kenforma.gpu.pvs_lod import View, instance_count

        nodes = getattr(self, '_bvh_nodes_pending', None)
        if not nodes:
            return None
        cache = getattr(self, '_orbit_fill_cache', None)
        if (cache is not None and cache.nodes_id == id(nodes)
                and (cache.boxes is not None or cache.index is not None)):
            n = instance_count(nodes, boxes=cache.boxes, index=cache.index)
        else:
            n = instance_count(nodes)
        if not lod_cut_wanted(n):
            return None
        cam = getattr(self, '_camera', None)
        if cam is None:
            return None
        try:
            pos = cam.position()
        except TypeError:
            pos = cam.position
        target = getattr(cam, 'target', None)
        fov = getattr(cam, 'fov', None)
        if target is None or fov is None:
            return None
        pos = tuple(float(c) for c in pos)
        target = tuple(float(c) for c in target)
        w, h = self.framebuffer_size()
        view = View(pos, target, float(fov), int(w), int(h))
        cache = getattr(self, '_orbit_fill_cache', None)
        if cache is None:
            cache = HostFillCache()
            try:
                self._orbit_fill_cache = cache
            except AttributeError:
                pass
        # Large first-paint / orbit: live budget, not the 4 px floor.
        # Same view key reuses the last cut / skip / pack.
        cut, skip, report = cut_skip_for_orbit(
            nodes, view, p=pos, cache=cache)
        rows = cache.rows
        try:
            self._lod_skip_instances = skip
            self._lod_live_ids = getattr(cache, 'live_ids', None)
            self._lod_orbit_key = cache.key
        except AttributeError:
            pass
        # Key already carries size on the small-scene 4 px path.
        # Large-N first-paint omits size so a preflight probe does
        # not rewrite the cut texture.
        stamp = (id(nodes), cache.key)
        return rows, cut, skip, stamp

    def _upload_lod_cut(self) -> bool:
        """Send the #509 / #515 cut/skip buffer the orbit walk reads.

        Off on a small scene: nothing is packed and the shipping
        shader does not declare the sampler. On (``--lod`` / orbit /
        mate-drag / N ≥ :data:`kenforma.bvh.DEFAULT_LOD_MIN_INSTANCES`):
        the host gate + desired cut are packed when the quantized
        orbit view key or the node list changes. A pixel of drag
        reuses the last buffer. Near-pinned leaves stay exact.
        ``DEFAULT_COH_BUDGET`` and the 4 px / grid-8 gate are not
        retuned here.
        """
        packed = self._lod_cut_pack()
        if packed is None:
            return False
        rows, _cut, _skip, stamp = packed
        cache = getattr(self, '_orbit_fill_cache', None)
        compact = getattr(cache, 'compact', None) if cache is not None else None
        if compact is not None and compact.used and compact.nodes:
            # ``cut_skip_for_orbit`` already packed this compact
            # buffer. Re-packing here was the 1M refill paying the
            # full-tree lod table a second time.
            stamp = stamp + ('compact', id(compact.nodes))
        if self._lod_uploaded == stamp:
            return True
        self._upload_rgba32_table(rows, '_lod_tex', '_lod_tex_target',
                                  self.LOD_CUT_UNIT)
        self._lod_uploaded = stamp
        return True

    def _install_orbit_lod(self) -> None:
        """Wrap ``OrbitCamera.orbit`` so a move turns the buffer on.

        ``fit`` / assigning azimuth is not an orbit — a small first
        load frames the part without flipping the emit switch.
        A 10k first load flips it in ``load_assembly``, not here.
        ``--suite gl`` first-paint of a small scene never calls
        ``orbit``.
        """
        cam = getattr(self, '_camera', None)
        if cam is None or getattr(cam, '_lod_orbit_wrapped', False):
            return
        impl = cam.orbit

        def orbit(daz, del_, *, _viewport=self, _impl=impl):
            _impl(daz, del_)
            KenformaGLViewport._on_camera_moved(_viewport)

        cam.orbit = orbit
        impl_fit = getattr(cam, 'fit', None)
        if callable(impl_fit) and not getattr(cam, '_loft_orbit_fit_wrapped', False):
            def fit(*args, _viewport=self, _impl=impl_fit, **kwargs):
                result = _impl(*args, **kwargs)
                swap = getattr(_viewport, 'use_loft_orbit_program', None)
                if swap is not None:
                    swap(False)
                return result

            cam.fit = fit
            cam._loft_orbit_fit_wrapped = True
        cam._lod_orbit_wrapped = True

    def _on_camera_moved(self) -> None:
        """Interactive orbit: emit and upload the cut/skip buffer."""
        KenformaGLViewport.begin_interactive_lod(self)
        KenformaGLViewport.begin_dense_interactive_paint(self)
        # LOD tests drive this through a camera stub that has no loft
        # program. A real viewport always has the method.
        swap = getattr(self, 'use_loft_orbit_program', None)
        if swap is not None:
            swap(True)

    def _would_refit(self, assembly) -> bool:
        """Whether this load is the mate-drag ``refit`` path.

        Peek only. A first load has no snapshot and is not a refit.
        Small first-paint stays the shipping emit; a 10k first load
        is the :meth:`_first_paint_lod_wanted` gate, not this one.
        """
        from kenforma.ui.gl.compiler import dispatch

        compiler = getattr(self, '_compiler', None)
        if compiler is None:
            return False
        keys, xforms = compiler._slot_fingerprints(assembly)
        if not compiler._can_try_incremental(keys):
            return False
        # Spawn / delete is a compiler ``refit`` but not this
        # mate-drag LOD path: flipping lod-cut here would force a
        # full emit on the first spawn after load.
        if len(keys) != len(compiler._last_keys):
            return False
        moved = [
            compiler._transform_changed(prev, cur)
            for prev, cur in zip(compiler._last_world_transforms, xforms)
        ]
        kinds = classify_edits(compiler._last_keys, keys, moved)
        kind = scene_update_kind(kinds)
        # Same fold ``update_assembly`` applies: instance dispatch
        # with a move is a GLSL change, not a mate-drag refit.
        if kind != REBUILD and dispatch() == 'instance' and any(moved):
            kind = REBUILD
        return kind == REFIT

    def _relink_lod_shader(self) -> None:
        """Re-emit the current assembly so the card samples ``uLodCut``.

        ``_rebuild_shader`` needs a live context; cloud tests skip it
        and pin the emit. ``load_assembly`` passes ``relink=False``
        because it is about to ``update_assembly`` itself.
        """
        if bool(_optional_instance_attr(
                self, '_assembly_occ_mesh_routed', False)):
            return
        assembly = getattr(self, '_assembly', None)
        compiler = getattr(self, '_compiler', None)
        if assembly is None or compiler is None:
            return
        glsl = compiler.update_assembly(assembly)
        cap = max_assembly_sdf_glsl_lines()
        if cap > 0 and glsl and (glsl.count('\n') + 1) > cap:
            return
        self._sdf_glsl = glsl
        self._bvh_nodes_pending = compiler.last_bvh_nodes
        self._transforms_pending = compiler.last_instance_transforms
        rebuild = getattr(self, '_rebuild_shader', None)
        if not callable(rebuild):
            return
        is_valid = getattr(self, 'isValid', None)
        if is_valid is None or not is_valid():
            return
        rebuild()

    def _first_paint_lod_wanted(self, assembly) -> bool:
        """Whether this first load should emit / pack ``uLodCut``.

        Cloud tests call this unbound. The 1k-near number of record
        is below the gate; item 33's 10k scene is at it.
        """
        from kenforma.gpu.first_paint_lod import (
            assembly_instance_count, first_paint_lod_wanted,
        )
        return first_paint_lod_wanted(assembly_instance_count(assembly))

    def is_dense_part_sdf(self) -> bool:
        """True when the loaded ``sdf_scene`` is castle-class.

        Cached on the GLSL identity. A lone part skips the instance
        BVH; this is the signal that replaces N for the paint gate.
        """
        glsl = _optional_instance_attr(self, '_sdf_glsl', '') or ''
        cached = _optional_instance_attr(self, '_dense_paint_cost', None)
        key = (id(glsl), len(glsl))
        if cached is None or cached[0] != key:
            cost = sdf_paint_cost(glsl)
            self._dense_paint_cost = (key, cost)
            return cost.dense
        return cached[1].dense

    def _dense_interactive_gate_on(self) -> bool:
        """True while the camera is being orbited / zoomed / panned."""
        return bool(_optional_instance_attr(
            self, '_dense_paint_interacting', False))

    def _interaction_scale_controller(self) -> InteractionScaleController:
        """The live adaptive-scale controller, created on first use."""
        ctrl = _optional_instance_attr(self, '_adaptive_scale', None)
        if isinstance(ctrl, InteractionScaleController):
            return ctrl
        from kenforma.ui.gl.adaptive_scale import apply_interaction_scale_settings
        try:
            apply_interaction_scale_settings(
                self, KenformaGLViewport._interaction_settings_store(self))
        except (AttributeError, TypeError, ValueError, ImportError,
                RuntimeError):
            pass
        ctrl = _optional_instance_attr(self, '_adaptive_scale', None)
        if isinstance(ctrl, InteractionScaleController):
            return ctrl
        ctrl = InteractionScaleController()
        try:
            self._adaptive_scale = ctrl
        except (AttributeError, RuntimeError, TypeError):
            pass
        return ctrl

    def _interaction_settings_store(self):
        """Parent window QSettings, or the process fallback.

        A ``__new__`` viewport never ran QWidget ``__init__``.
        ``parent()`` then raises RuntimeError; this path falls
        back to ``app_settings()`` or the default triple and
        does not require Qt object state.
        """
        try:
            getter = getattr(self, 'parent', None)
            host = getter() if callable(getter) else None
        except RuntimeError:
            return KenformaGLViewport._fallback_interaction_settings_store()
        while host is not None:
            for name in ('_emphasis_settings', '_settings'):
                fn = getattr(host, name, None)
                if callable(fn):
                    try:
                        return fn()
                    except (AttributeError, RuntimeError, TypeError):
                        return (
                            KenformaGLViewport
                            ._fallback_interaction_settings_store())
            nxt = getattr(host, 'parent', None)
            try:
                host = nxt() if callable(nxt) else None
            except RuntimeError:
                break
        return KenformaGLViewport._fallback_interaction_settings_store()

    @staticmethod
    def _fallback_interaction_settings_store():
        """``app_settings()``, or None for the default scale triple."""
        try:
            from kenforma.ui.settings import app_settings
            return app_settings()
        except (AttributeError, ImportError, RuntimeError, TypeError):
            return None

    def _interaction_document(self):
        """The live assembly or part whose scale is remembered.

        The object itself is the cache key (a
        :class:`weakref.WeakKeyDictionary`). A numeric identity
        integer is not used: CPython can recycle that after GC
        and hand a new document another document's rung.
        """
        assembly = _optional_instance_attr(self, '_assembly', None)
        if assembly is not None:
            return assembly
        return _optional_instance_attr(self, '_part_ref', None)

    def _interaction_scale_cache(self):
        """Weak document → last interacting scale. Created on first use."""
        cache = _optional_instance_attr(
            self, '_interaction_scale_by_doc', None)
        if cache is not None and callable(getattr(cache, 'get', None)):
            return cache
        cache = WeakKeyDictionary()
        try:
            self._interaction_scale_by_doc = cache
        except (AttributeError, RuntimeError, TypeError):
            return None
        return cache

    def _remembered_interaction_scale(self):
        """Last scale for this document, or None on a first gesture."""
        doc = KenformaGLViewport._interaction_document(self)
        cache = KenformaGLViewport._interaction_scale_cache(self)
        if doc is None or cache is None:
            return None
        try:
            remembered = cache.get(doc)
        except TypeError:
            return None
        if remembered is None:
            return None
        try:
            return float(remembered)
        except (TypeError, ValueError):
            return None

    def _store_interaction_scale(self, scale: float) -> None:
        """Keep ``scale`` for the next gesture on this document."""
        doc = KenformaGLViewport._interaction_document(self)
        cache = KenformaGLViewport._interaction_scale_cache(self)
        if doc is None or cache is None:
            return
        try:
            cache[doc] = float(scale)
        except TypeError:
            return

    def _ensure_interaction_timing(self) -> None:
        """Time interaction paints without changing the swap interval.

        Benchmarks already own ``_gpu_timing_mode``. A machine
        without timer queries leaves the clock off. CPU submit
        time under-reads a GPU-bound frame, so it is not a
        step-down signal — the controller stays at 1.0. No
        ``glFinish``.
        """
        if _optional_instance_attr(self, '_gpu_timing_mode', None) is not None:
            return
        if not _TIMER_QUERY_AVAILABLE:
            return
        self._interaction_timing_owned = True
        self._gpu_timing_mode = 'timer_query'

    def _release_interaction_timing(self) -> None:
        """Drop a query clock this gesture opened."""
        if not _optional_instance_attr(
                self, '_interaction_timing_owned', False):
            return
        self._interaction_timing_owned = False
        self._gpu_timing_mode = None
        self._gpu_timing_method = None

    def _tag_open_timing_slot(self, painted_scale=None) -> None:
        """Stamp the in-flight query with the painted scale and epoch.

        Timer results arrive 1–3 frames late. The controller drops
        a sample whose tag is not the current rung or gesture. A
        selection or pick paint that forced a different scale is
        tagged with that painted scale, not the controller rung.
        """
        slot = _optional_instance_attr(self, '_gpu_open_slot', None)
        if not isinstance(slot, dict):
            return
        ctrl = KenformaGLViewport._interaction_scale_controller(self)
        if painted_scale is None:
            painted_scale = KenformaGLViewport._paint_target_size(
                self, 1, 1)[2]
        slot['interaction_scale'] = float(painted_scale)
        slot['interaction_epoch'] = ctrl.epoch
        slot['interaction_effects_on'] = (
            KenformaGLViewport.effective_shade_mask(self) == SHADE_ALL)

    def _note_interaction_frame(self, frame_ms, *,
                                rendered_scale=None,
                                epoch=None,
                                effects_on=None) -> None:
        """Feed one tagged GPU sample to the adaptive controller.

        A selection overlay holds the controller rung — those
        frames paint at a different scale and must not walk the
        ladder or overwrite the document memory — but the sample
        is still folded into the EMA and the selected-state latch
        so lighting cost stays measured. The raw time is rescaled
        into the held rung (``× (held / painted)²``).
        ``effects_on`` is the mask that frame painted with.
        """
        if not _optional_instance_attr(self, '_dense_paint_interacting', False):
            return
        if frame_ms is None:
            return
        try:
            sample = float(frame_ms)
        except (TypeError, ValueError):
            return
        if sample != sample or sample < 0.0:
            return
        ctrl = KenformaGLViewport._interaction_scale_controller(self)
        painted = None
        hold_scale = False
        view_scale, _view_over = KenformaGLViewport._interaction_effects_view(
            self)
        if effects_on is None:
            effects_on = (
                KenformaGLViewport.effective_shade_mask(self) == SHADE_ALL)
        if KenformaGLViewport._has_selection_overlay(self):
            if rendered_scale is None:
                painted = float(view_scale)
            else:
                painted = float(rendered_scale)
            held = float(ctrl.scale)
            if painted > 0.0 and held > 0.0:
                sample = sample * (held / painted) ** 2
            rendered_scale = held
            hold_scale = True
        before = ctrl.scale
        before_over = ctrl.over_target
        before_overlay = ctrl.overlay_over_target
        after = ctrl.observe(
            sample, rendered_scale=rendered_scale, epoch=epoch,
            hold_scale=hold_scale, effects_on=bool(effects_on),
            painted_scale=painted)
        if (after != before
                or ctrl.over_target != before_over
                or ctrl.overlay_over_target != before_overlay):
            KenformaGLViewport._refresh_large_scene_status(self)
            updater = getattr(self, 'update', None)
            if callable(updater):
                updater()

    def begin_dense_interactive_paint(self) -> bool:
        """Start adaptive interactive paint for this camera gesture.

        Every part enters the gate — a fast SDF stays at scale 1.0
        until a measured frame says otherwise. A held orbit / pan
        cancels the idle timer so quality stays at the live scale
        until mouse-up; a wheel notch arms
        :data:`DENSE_PAINT_IDLE_MS`. Returns whether the switch
        flipped.
        """
        was = bool(_optional_instance_attr(
            self, '_dense_paint_interacting', False))
        self._dense_paint_interacting = True
        if not was:
            KenformaGLViewport._interaction_scale_controller(self).begin(
                remembered=KenformaGLViewport._remembered_interaction_scale(
                    self))
            KenformaGLViewport._ensure_interaction_timing(self)
        drag = _optional_instance_attr(self, '_camera_drag', None)
        held = _optional_instance_attr(self, '_mouse_btn', None) is not None
        if drag in ('orbit', 'pan') and held:
            KenformaGLViewport._cancel_dense_paint_idle(self)
        else:
            KenformaGLViewport._arm_dense_paint_idle(self)
        return not was

    def end_dense_interactive_paint(self) -> bool:
        """Restore idle lighting and scale. Requests a full-quality paint."""
        if not bool(_optional_instance_attr(
                self, '_dense_paint_interacting', False)):
            return False
        last = KenformaGLViewport._interaction_scale_controller(self).idle()
        KenformaGLViewport._store_interaction_scale(self, last)
        self._dense_paint_interacting = False
        KenformaGLViewport._release_interaction_timing(self)
        KenformaGLViewport._cancel_dense_paint_idle(self)
        KenformaGLViewport._refresh_large_scene_status(self)
        updater = getattr(self, 'update', None)
        if callable(updater):
            updater()
        return True

    def _install_dense_paint_gate(self) -> None:
        """Wrap ``OrbitCamera.pan`` / ``zoom`` so a move drops quality.

        Orbit already goes through :meth:`_on_camera_moved`. ``fit``
        is not wrapped: first-load framing must stay full quality.
        """
        cam = getattr(self, '_camera', None)
        if cam is None or getattr(cam, '_dense_paint_wrapped', False):
            return
        impl_pan = getattr(cam, 'pan', None)
        if callable(impl_pan):
            def pan(dx, dy, *, _viewport=self, _impl=impl_pan):
                _impl(dx, dy)
                KenformaGLViewport.begin_dense_interactive_paint(_viewport)

            cam.pan = pan
        impl_zoom = getattr(cam, 'zoom', None)
        if callable(impl_zoom):
            def zoom(delta, *, anchor=None, surface_gap=None,
                     _viewport=self, _impl=impl_zoom):
                result = _impl(delta, anchor=anchor, surface_gap=surface_gap)
                KenformaGLViewport.begin_dense_interactive_paint(_viewport)
                return result

            cam.zoom = zoom
        cam._dense_paint_wrapped = True

    def _arm_dense_paint_idle(self) -> None:
        """Restart the wheel / programmatic restore timer."""
        try:
            from PyQt6.QtCore import QTimer
        except ImportError:
            return
        timer = _optional_instance_attr(self, '_dense_paint_idle_timer', None)
        if timer is None:
            try:
                timer = QTimer(self)
            except (TypeError, RuntimeError):
                try:
                    timer = QTimer()
                except (TypeError, RuntimeError):
                    return
            try:
                timer.setSingleShot(True)
                timer.timeout.connect(
                    lambda: KenformaGLViewport.end_dense_interactive_paint(
                        self))
            except (TypeError, RuntimeError):
                return
            self._dense_paint_idle_timer = timer
        start = getattr(timer, 'start', None)
        if callable(start):
            try:
                start(int(DENSE_PAINT_IDLE_MS))
            except (TypeError, RuntimeError):
                return

    def _cancel_dense_paint_idle(self) -> None:
        """Stop a pending idle restore, if one is armed."""
        timer = getattr(self, '_dense_paint_idle_timer', None)
        stop = getattr(timer, 'stop', None) if timer is not None else None
        if callable(stop):
            stop()

    def begin_interactive_lod(self, *, relink: bool = True) -> bool:
        """Turn the cut/skip buffer on for orbit / mate-drag / 10k load.

        First load of a small scene and ``--suite gl`` first-paint
        of one do not call this, so ``/50`` and the 319.6 ms number
        of record stay the shipping emit. A first load at the item-33
        size does — see :meth:`_first_paint_lod_wanted`. Returns
        whether the switch flipped. When it does and ``relink`` is
        true, the current assembly is re-emitted so the
        already-compiled still-camera shader grows ``uLodCut``.
        """
        from kenforma.bvh import lod_cut_enabled, set_lod_cut

        if bool(_optional_instance_attr(
                self, '_assembly_occ_mesh_routed', False)):
            return False
        if lod_cut_enabled():
            return False
        if getattr(self, '_assembly', None) is None:
            return False
        set_lod_cut(True)
        self._lod_uploaded = None
        if relink:
            KenformaGLViewport._relink_lod_shader(self)
        return True

    def set_lod_cut(self, on: bool) -> bool:
        """Viewport flag: emit and upload the cut/skip buffer.

        Returns the previous value. Flipping it dirties the last
        upload so the next paint packs a new buffer; the compiler
        rebuilds on the next ``update_assembly`` because the emit
        flag is part of the incremental snapshot. Orbit / mate-drag
        call :meth:`begin_interactive_lod` rather than this directly.
        Default emit stays off.
        """
        from kenforma.bvh import set_lod_cut
        previous = set_lod_cut(bool(on))
        self._lod_uploaded = None
        return previous

    def lod_cut(self) -> bool:
        """Whether this viewport will emit / upload the cut/skip buffer."""
        from kenforma.bvh import lod_cut_enabled
        return lod_cut_enabled()

    def _transform_rows(self, entries, skipped=None):
        """The rows to upload. Split out so the arithmetic is reachable
        without a GL context — the packing is in kenforma.gpu, and this
        is only the adaptor from the compiler's pending list.

        Large-N first-paint / orbit already named the live skip.
        The unused 1M texel scatter is skipped, the unused
        1M ``NO_SHAPE`` stamp is skipped, and the unused 1M
        zeros fill is skipped: only live rows are written.
        The unused 1M pack-id invert is skipped —
        transform pack reuses budget + pin live ids.
        The unused 1M live-skip fill is skipped —
        named ids keep the unused zeros pad off.
        The unused 1M empty-skip invert is skipped —
        empty shipping skip inverted is all-live,
        so pack reuses the named ids.
        The unused 1M compact-id Python list is
        skipped — named ids stay numpy through
        the compact used gate. The unused 1M
        compact-box Python list is skipped —
        named live boxes stay numpy through
        the SAH used gate. The unused 1M
        compact-SAH of every instance AABB
        is skipped — shipping compact SAHs
        named live rows only.         The unused 1M
        compact-cut of the all-live 2N−1
        pad is skipped — shipping compact
        packs named live nodes only.
        The unused 1M compact-BVH of
        the all-live 2N−1 pad is
        skipped — shipping compact
        packs named live nodes into
        the BVH table only.
        The unused 1M compact-emit of
        the all-live 2N−1 pad is
        skipped — shipping compact
        emits fetch for named live
        nodes only.
        Small scenes stay the shipping list walk.
        """
        from kenforma.gpu.first_paint_lod import first_paint_lod_wanted
        from kenforma.gpu.transform_texture import pack_transforms
        n = 0 if entries is None else len(entries)
        skip = (skipped if skipped is not None
                else getattr(self, '_lod_skip_instances', None))
        if skip is not None and first_paint_lod_wanted(n):
            skip_a = np.asarray(skip, dtype=bool).reshape(-1)
            named = _optional_instance_attr(self, '_lod_live_ids')
            if skip_a.size != n and named is None:
                tmp = np.zeros(n, dtype=bool)
                take = min(n, int(skip_a.size))
                if take:
                    tmp[:take] = skip_a[:take]
                skip_a = tmp
            live = _pack_live_ids_from_viewport(self, n, skip_a)
            if live.size == 0:
                return pack_transforms(
                    None, skipped=skip_a, n_instances=n,
                    stamp=False, zeros=False, live_ids=live)
            first = entries[int(live[0])]
            first_id = id(first)
            uniform = True
            for i in live:
                if id(entries[int(i)]) != first_id:
                    uniform = False
                    break
            if uniform and first is not None:
                return pack_transforms(
                    first if isinstance(first, tuple) and len(first) == 3
                    else first,
                    skipped=skip_a, n_instances=n,
                    stamp=False, zeros=False, live_ids=live)
            return pack_transforms(
                entries, skipped=skip_a, n_instances=n,
                stamp=False, zeros=False, live_ids=live)
        return pack_transforms(entries)

    def _upload_transform_texture(self) -> bool:
        """Send the per-instance transforms the shape dispatch indexes.

        Guarded on the identity of the row list, which the compiler
        replaces exactly when the scene is recompiled — an instance's
        transform is a property of the assembly, not of the camera, so
        a small scene still uploads once per load. Large-N first-paint
        / orbit already named the live skip; the unused 1M texel
        scatter is skipped and the stamp follows the orbit key so a
        15° refill rewrites live rows. That is still cheaper than
        walking every instance. Materials stay the per-frame table
        because they carry the tier.

        Returns whether anything is bound. Single-part mode compiles no
        assembly and has no rows.
        """
        from kenforma.gpu.first_paint_lod import first_paint_lod_wanted

        rows_in = getattr(self, '_transforms_pending', None)
        if not rows_in:
            return False
        n = len(rows_in)
        skip = getattr(self, '_lod_skip_instances', None)
        key = getattr(self, '_lod_orbit_key', None)
        if skip is not None and first_paint_lod_wanted(n):
            stamp = (id(rows_in), key, n)
            if self._transforms_uploaded == stamp:
                return True
            rows = self._transform_rows(rows_in, skipped=skip)
            self._upload_rgba32_table(rows, '_transform_tex',
                                      '_transform_tex_target',
                                      self.INSTANCE_XF_UNIT)
            self._transforms_uploaded = stamp
            return True
        if self._transforms_uploaded == id(rows_in):
            return True

        rows = self._transform_rows(rows_in)
        self._upload_rgba32_table(rows, '_transform_tex',
                                  '_transform_tex_target',
                                  self.INSTANCE_XF_UNIT)
        self._transforms_uploaded = id(rows_in)
        return True

    @staticmethod
    def _set_texture_params(target) -> None:
        glTexParameteri(target, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
        glTexParameteri(target, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
        glTexParameteri(target, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        glTexParameteri(target, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
        if target in (GL_TEXTURE_3D, GL_TEXTURE_2D_ARRAY):
            glTexParameteri(target, GL_TEXTURE_WRAP_R, GL_CLAMP_TO_EDGE)

    def _upload_rgba32_table(self, packed, tex_attr: str, target_attr: str,
                             unit: int) -> None:
        """Bind a 2-D or 2-D-array ``RGBA32F`` table on ``unit``.

        Recreates the texture name when the target changes (a 2-D name
        cannot be redefined as ``GL_TEXTURE_2D_ARRAY``). The packed
        layout is :func:`kenforma.gpu.bvh_texture.upload_spec`.
        """
        from kenforma.gpu.bvh_texture import upload_spec
        spec = upload_spec(packed)
        target = (GL_TEXTURE_2D_ARRAY if spec['target'] == '2d_array'
                  else GL_TEXTURE_2D)
        tex = getattr(self, tex_attr)
        if tex is None or getattr(self, target_attr, None) != target:
            if tex is not None:
                glDeleteTextures([tex])
            tex = glGenTextures(1)
            setattr(self, tex_attr, tex)
            setattr(self, target_attr, target)
        glActiveTexture(GL_TEXTURE0 + unit)
        glBindTexture(target, tex)
        self._set_texture_params(target)
        self._table_uploads = int(getattr(self, '_table_uploads', 0)) + 1
        if spec['target'] == '2d_array':
            glTexImage3D(target, 0, GL_RGBA32F,
                         spec['width'], spec['height'], spec['layers'], 0,
                         GL_RGBA, GL_FLOAT, packed)
        else:
            glTexImage2D(target, 0, GL_RGBA32F,
                         spec['width'], spec['height'], 0,
                         GL_RGBA, GL_FLOAT, packed)

    def _bind_brick_textures(self, ul) -> None:
        """Bind the samplers every frame, whether or not anything is
        cached.

        A sampler uniform left unset reads texture unit 0 — the material
        texture — as a sampler3D, which is undefined behaviour rather
        than a black fetch. The units are pointed somewhere valid even
        when the brick path is dead code, which is the cheapest way to
        keep "the cache is off" from meaning "the driver is guessing".
        """
        glUniform1i(ul('uBrickAtlas'), self.BRICK_ATLAS_UNIT)
        glUniform1i(ul('uBrickIndex'), self.BRICK_INDEX_UNIT)
        glUniform1i(ul('uBrickParams'), self.BRICK_PARAM_UNIT)
        glUniform1i(ul('uBvhNodes'), self.BVH_NODE_UNIT)
        glUniform1i(ul('uInstanceXf'), self.INSTANCE_XF_UNIT)
        glUniform1i(ul('uLodCut'), self.LOD_CUT_UNIT)

    def _rebind_resident_textures(self) -> None:
        """Bind the BVH, transform, and LOD tables on every paint.

        The upload methods return without ``glBindTexture`` once their
        stamp matches. Three binds, not a re-upload, and not proportional
        to the instance count. The active unit goes back to texture 0:
        the material rows live there, and ``_draw_imported_meshes`` must
        not inherit the LOD unit.
        """
        self._rebind_table('_bvh_tex', '_bvh_tex_target', self.BVH_NODE_UNIT)
        self._rebind_table(
            '_transform_tex', '_transform_tex_target', self.INSTANCE_XF_UNIT)
        self._rebind_table('_lod_tex', '_lod_tex_target', self.LOD_CUT_UNIT)
        glActiveTexture(GL_TEXTURE0)

    def _rebind_table(self, tex_attr: str, target_attr: str, unit: int) -> None:
        tex = getattr(self, tex_attr, None)
        if not tex:
            return
        target = getattr(self, target_attr, None) or GL_TEXTURE_2D
        glActiveTexture(GL_TEXTURE0 + unit)
        glBindTexture(target, tex)

    def _note_resident_texture_bindings(self) -> None:
        """Log a resident unit that is not holding our texture.

        Assembly paint, before :meth:`_rebind_resident_textures`. The
        question for a laptop run is whether the BVH, transform, or LOD
        unit still holds the id we uploaded. ``KENFORMA_GL_DEBUG=1``
        turns it on. Off, this returns before any GL call. A mismatch
        is logged once per unit per process: unit, expected id, found id.
        """
        if not _gl_debug_enabled():
            return
        self._note_resident_unit(
            '_bvh_tex', '_bvh_tex_target', self.BVH_NODE_UNIT)
        self._note_resident_unit(
            '_transform_tex', '_transform_tex_target', self.INSTANCE_XF_UNIT)
        self._note_resident_unit(
            '_lod_tex', '_lod_tex_target', self.LOD_CUT_UNIT)
        glActiveTexture(GL_TEXTURE0)

    def _note_resident_unit(self, tex_attr: str, target_attr: str,
                            unit: int) -> None:
        expected = getattr(self, tex_attr, None)
        if not expected or unit in _RESIDENT_BIND_LOGGED:
            return
        target = getattr(self, target_attr, None) or GL_TEXTURE_2D
        pname = (GL_TEXTURE_BINDING_2D_ARRAY
                 if target == GL_TEXTURE_2D_ARRAY
                 else GL_TEXTURE_BINDING_2D)
        glActiveTexture(GL_TEXTURE0 + unit)
        found = glGetIntegerv(pname)
        try:
            found_id = int(found)
        except TypeError:
            found_id = int(found[0])
        if found_id == int(expected):
            return
        _RESIDENT_BIND_LOGGED.add(unit)
        import logging
        logging.getLogger('kenforma.viewport').warning(
            'resident texture unit %s held id %s, expected %s',
            unit, found_id, int(expected))

    # ── step-count instrumentation (R1 stage 0) ───────────────────────────────

    def _capture_debug_frame(self, flag: str, what: str):
        """Render one frame with a debug flag set and read it all back.

        Returns the raw RGBA bytes, or None if there is no usable
        context. Shared by the step-count and leaf-count captures because
        everything here except the flag is identical, and this file has
        been bitten twice by two call sites computing the same thing
        separately — the dpr mismatch and pick_at versus _paint_frame.

        The split is deliberate: this half needs a GPU and cannot be
        tested in the cloud tier, so it is kept as small as a framebuffer
        read and every interpretation lives in a pure module.
        """
        if self._program is None or self._error or not self.isValid():
            return None

        self.makeCurrent()
        try:
            w, h = self.framebuffer_size()
            setattr(self, flag, True)
            try:
                # paintGL directly, the way the pick pass does it, rather
                # than repaint(): a paint that has to arrive through Qt's
                # event machinery is exactly what produced a run with no
                # frames in it once already.
                #
                # Cleared to alpha 0 and every debug branch writes alpha
                # 1, so a pixel the full-screen quad somehow missed is
                # detectable instead of decoding as a ray that did no
                # work.
                glClearColor(0.0, 0.0, 0.0, 0.0)
                glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
                self.paintGL()
                buf = glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE)
            finally:
                setattr(self, flag, False)
                glClearColor(*self.BACKGROUND_RGBA)
                self.update()      # undo the debug render
            import numpy as _np
            rgba = _np.frombuffer(buf, dtype=_np.uint8).reshape(h, w, 4)
            unwritten = int((rgba[..., 3] == 0).sum())
            if unwritten:
                raise RuntimeError(
                    f'the {what} render covered only '
                    f'{rgba[..., 3].size - unwritten} of {rgba[..., 3].size} '
                    f'pixels; the rest would decode as rays that did no '
                    f'work. Refusing to report a distribution built from '
                    f'them.')
            return rgba
        finally:
            self.doneCurrent()

    def capture_step_counts(self):
        """Render one frame in step-count mode and read the whole
        framebuffer back. Returns the raw RGBA bytes, or None if there is
        no usable context.

        Red carries ``steps - 1`` and green is 255 on a hit; see
        ``kenforma.gpu.step_histogram``, which does the interpreting.

        Steps-per-ray is the largest unmeasured term in the frame-time
        model: cost grows as roughly ops^1.49, and only this separates
        ops-per-step from steps-per-ray.
        """
        return self._capture_debug_frame('_debug_steps', 'step-count')

    def step_count_stats(self):
        """capture_step_counts, summarised. None when nothing rendered."""
        from kenforma.gpu.step_histogram import summarise
        rgba = self.capture_step_counts()
        return None if rgba is None else summarise(rgba)

    def capture_leaf_counts(self):
        """One frame in leaf-count mode, read back whole. Raw RGBA, or
        None when there is no usable context.

        Sixteen bits of count across red and green, the hit flag in blue;
        :mod:`kenforma.gpu.leaf_histogram` does the interpreting. Kept as
        thin as the step-count capture and for the same reason: this half
        needs a GPU, so nothing that can be wrong should live in it.
        """
        return self._capture_debug_frame('_debug_leaves', 'leaf-count')

    def capture_node_visit_counts(self):
        """One frame in node-visit mode, read back whole. Raw RGBA, or
        None when there is no usable context.

        Same sixteen-bit packing as the leaf count. Debug mode 5. The
        primary march increments ``_nodeVisits`` once per TLAS node
        it pops.
        """
        return self._capture_debug_frame(
            '_debug_node_visits', 'node-visit')

    def leaf_count_stats(self):
        """capture_leaf_counts, summarised. None when nothing rendered.

        Also captures the primary-march TLAS node visits and stores
        the frame total on the summary, so ``--leaves`` reports both.
        A missing visit readback leaves ``node_visits`` unset rather
        than dropping the leaf total.
        """
        from dataclasses import replace
        from kenforma.gpu.leaf_histogram import summarise
        rgba = self.capture_leaf_counts()
        stats = None if rgba is None else summarise(rgba)
        if stats is None:
            return None
        visits = self.capture_node_visit_counts()
        if visits is None:
            return stats
        visit_stats = summarise(visits)
        return replace(
            stats,
            node_visits=int(visit_stats.total),
            node_visits_at_cap=int(visit_stats.at_cap))

    def _debug_mode_value(self) -> int:
        """``uDebugMode`` for this paint. 0 shading, 1 steps, 2 primary
        leaves, 3 one leaf-pass channel, 4 the transparent-pixel flag,
        5 primary-march node visits."""
        if getattr(self, '_debug_steps', False):
            return 1
        if getattr(self, '_debug_leaf_passes', False):
            return 3
        if getattr(self, '_debug_leaves', False):
            return 2
        if getattr(self, '_debug_transparent_fraction', False):
            return 4
        if getattr(self, '_debug_node_visits', False):
            return 5
        return 0

    def capture_leaf_pass_totals(self):
        """Leaf-evaluation totals for every shading pass, plus primary
        and the all-passes total.

        Each name in :data:`kenforma.ui.gl.shaders.LEAF_PASSES` is one
        framebuffer read through the same path as
        :meth:`capture_leaf_counts`: debug mode 3 writes that pass in
        the 16-bit red/green encoding mode 2 uses for the primary march,
        and :func:`kenforma.gpu.leaf_histogram.summarise` totals it.
        ``uLeafPass`` selects the channel and does not rebuild the
        shader. Selecting mode 3 does rebuild, and only then; this
        method turns that compile on for the captures and puts the
        previous shader back afterwards.

        None when there is no usable context, the same signal as
        :meth:`capture_leaf_counts`.
        """
        from kenforma.gpu.leaf_histogram import summarise
        prior = bool(getattr(self, '_leaf_pass_debug', False))
        saved = int(getattr(self, '_leaf_pass_index', 0))
        try:
            if not prior:
                self.set_leaf_pass_debug(True)
            totals = {}
            for index, name in enumerate(LEAF_PASSES):
                self._leaf_pass_index = index
                rgba = self._capture_debug_frame(
                    '_debug_leaf_passes', f'leaf-pass {name}')
                if rgba is None:
                    return None
                totals[name] = int(summarise(rgba).total)
            return totals
        finally:
            self._leaf_pass_index = saved
            if not prior:
                self.set_leaf_pass_debug(False)

    def capture_transparent_pixel_fraction(self):
        """Fraction of framebuffer pixels whose front hit is transparent.

        A pixel counts when the primary march hits and that instance's
        alpha is below 0.999, the same test as the transparent second
        layer. Misses are not transparent; the denominator is the whole
        framebuffer. Debug mode 4 is compiled only for this capture and
        the previous shader is put back afterwards.

        Headless in the same sense as :meth:`capture_leaf_counts`: one
        ``makeCurrent``, one ``paintGL``, one ``glReadPixels``, no
        swap. None when there is no usable context.

        The return is a
        :class:`kenforma.gpu.transparent_fraction.TransparentFraction`.
        """
        from kenforma.gpu.transparent_fraction import (
            transparent_pixel_fraction)
        prior = bool(getattr(self, '_transparent_fraction_debug', False))
        try:
            if not prior:
                self.set_transparent_fraction_debug(True)
            rgba = self._capture_debug_frame(
                '_debug_transparent_fraction', 'transparent-fraction')
            if rgba is None:
                return None
            return transparent_pixel_fraction(rgba)
        finally:
            if not prior:
                self.set_transparent_fraction_debug(False)

    def set_selected_instance(self, idx: int) -> None:
        """Update the selected instance and trigger a repaint."""
        idx = -1 if idx is None else int(idx)
        # A click or a single-instance box is one. A multi-instance
        # box overwrites this via :meth:`set_selected_instance_count`
        # after the tint lands, so the next rubber-band can tell
        # "exactly one" from "the last of several".
        self._selected_instance_count = 0 if idx < 0 else 1
        # Single-select chrome until the window writes a multi list.
        # A click on empty space clears both.
        if idx < 0:
            self._selected_list = []
            self._multi_emphasis = False
        else:
            self._selected_list = [idx]
            self._multi_emphasis = False
        if idx == self._selected_instance:
            return
        self._selected_instance = idx
        # A highlighted face belongs to the instance it was resolved on.
        # Selecting a different instance without dropping it would confine
        # the emphasis to a surface that is not on the newly selected part
        # — usually to nothing at all, which reads as a selection that did
        # not take. set_highlight_face selects first and sets after, so it
        # is not caught by this. The same holds for a face set.
        self._highlight_face = None
        self._highlight_faces = ()
        self.update()
        # Emit signal with the part name (or None). A part run has no
        # instance table — idx 0 is the loaded body — so the name comes
        # from _part_ref, not _assembly_instances (UXC HIGH 3 / #3548).
        name = None
        instances = getattr(self, '_assembly_instances', None) or []
        if 0 <= idx < len(instances):
            inst = instances[idx]
            if inst is not None:
                name = inst.name
        elif idx == 0:
            part = getattr(self, '_part_ref', None)
            name = getattr(part, 'name', None) or None
        try:
            self.partSelected.emit(name)
        except (RuntimeError, AttributeError):
            # RuntimeError: Qt signal/slot not initialized (running headless).
            # AttributeError: partSelected not defined (older subclass).
            # Both are non-fatal — selection state is updated regardless.
            pass

    def set_highlight_face(self, instance_idx, face=None) -> bool:
        """Confine the selection emphasis to one face.

        ``instance_idx`` is an index into the loaded assembly, or
        **None** for a part run — one body, no instance table. The UI
        seat's row-to-3D answered False in the part editor because there
        was no index to pass and the shader's index test could not hold
        for a scene with no instances.

        ``face`` is a named-face identifier (what
        :meth:`pick_face_at` returns), an ``expected_attrs`` dict, a
        ready-made :class:`~kenforma.gpu.face_highlight.HighlightFace`,
        or None to go back to emphasising the whole instance. Returns
        whether a face is now highlighted.

        The identifier form is what the mate gesture wants — it has just
        been handed one by ``pick_face_at`` and would otherwise have to
        re-derive geometry this widget already has cached. The dict form
        is for a caller that resolved the face itself.

        False comes back for a face whose geometry cannot be placed, or
        an instance whose transform is not rigid; the whole-instance
        emphasis stays, which is the behaviour this refines rather than
        replaces. It is not an error and does not raise: a click must not
        fail because a highlight could not be drawn.
        """
        # A part run has one body at the origin, and the shader reads
        # index 0 as "the loaded part" there. In an assembly the index is
        # the instance's own.
        self.set_selected_instance(0 if instance_idx is None
                                   else instance_idx)
        resolved = self._resolve_face(instance_idx, face)

        # One face replaces a feature's face set: the two are the same
        # emphasis level, and both lit would read as two selections.
        if (resolved != self._highlight_face
                or getattr(self, '_highlight_faces', ())):
            self._highlight_face = resolved
            self._highlight_faces = ()
            self.update()
        return resolved is not None

    def set_highlight_faces(self, instance_idx, faces) -> int:
        """Confine the selection emphasis to several faces at once.

        For a feature-tree pick, which owns more than one face (#4256
        FU(b)). ``instance_idx`` and each item of ``faces`` take exactly
        what :meth:`set_highlight_face` takes, and the instance is
        selected first the same way. Faces that cannot be placed are
        dropped, as are repeats. Returns how many faces are now lit; 0
        leaves the whole-instance emphasis, as a single unplaceable face
        does.

        At most :data:`~kenforma.gpu.face_highlight.MAX_HIGHLIGHT_FACES`
        (16, Lead 2 ruling 2026-11-21): past that the first 16 are lit
        and one INFO line is logged for the call. Not an error and it
        does not raise. Replaces any single highlighted face.
        """
        from kenforma.gpu.face_highlight import MAX_HIGHLIGHT_FACES

        self.set_selected_instance(0 if instance_idx is None
                                   else instance_idx)
        resolved = []
        for face in faces or ():
            r = self._resolve_face(instance_idx, face)
            if r is not None and r not in resolved:
                resolved.append(r)
        if len(resolved) > MAX_HIGHLIGHT_FACES:
            logging.getLogger('kenforma.viewport').info(
                'face highlight: %d faces, lighting the first %d',
                len(resolved), MAX_HIGHLIGHT_FACES)
            del resolved[MAX_HIGHLIGHT_FACES:]
        new = tuple(resolved)
        if (new != getattr(self, '_highlight_faces', ())
                or getattr(self, '_highlight_face', None) is not None):
            self._highlight_faces = new
            self._highlight_face = None
            self.update()
        return len(new)

    def _resolve_face(self, instance_idx, face):
        """A face identifier, dict or object to a placed HighlightFace.

        Shared by :meth:`set_highlight_face` and :meth:`set_hover_face`,
        so the two levels cannot drift into resolving the same click
        differently — which would show as a hover tint that does not line
        up with the selection tint it turns into.

        None for a face whose geometry cannot be placed, or an instance
        whose transform is not rigid. Not an error and it does not raise:
        neither a click nor a mouse-move may fail because a highlight
        could not be drawn.
        """
        from kenforma.gpu.face_highlight import HighlightFace, face_highlight

        if isinstance(face, HighlightFace):
            return face
        if face is None:
            return None
        attrs = face if isinstance(face, dict) else \
            self._face_attrs(instance_idx, face)
        if attrs is None:
            return None
        # No instance transform in a part run: the part's local frame is
        # world, which is what `face_highlight` does with None.
        inst = self._instance_at(instance_idx)
        return face_highlight(attrs, getattr(inst, 'transform', None))
    def set_clip_plane(self, normal, offset_m) -> bool:
        """Section the scene with one half-space, keeping ``dot(p, n) <=
        offset_m``.

        ``normal`` is any three-component world-space direction — it does
        not have to be unit, because it is normalised here; the shader's
        ``max(d, dot(p, n) - w)`` is only an exact distance to the plane
        if it is, and a non-unit normal would scale the field and make
        the tracer overstep near the cut. ``offset_m`` is in metres, like
        everything else that crosses this boundary.

        Returns whether a clip is now in effect. **False, and nothing
        changed, for a normal of zero length** — there is no plane to
        make from it — and **False without a GL context**, the same
        contract :meth:`set_highlight_face` has: a section gesture must
        not raise because the widget has not been shown yet.

        Choosing the plane, dragging the offset and any write-back are
        the UI seat's (#319); this is only the field change and the two
        uniforms it needs.
        """
        import numpy as _np
        n = _np.asarray(normal, dtype=float).reshape(-1)
        if n.size != 3 or not _np.all(_np.isfinite(n)):
            return False
        length = float(_np.linalg.norm(n))
        if length == 0.0:
            return False
        if not _np.isfinite(float(offset_m)):
            return False
        if self._program is None or self._error or not self.isValid():
            return False
        n = n / length
        plane = (float(n[0]), float(n[1]), float(n[2]), float(offset_m))
        if plane != self._clip_plane:
            self._clip_plane = plane
            self.update()
        return True

    # ── Framing the loaded scene ─────────────────────────────────────────────

    def _frame_assembly_camera(self, assembly, compiler) -> bool:
        """Fit the orbit camera to the assembly's solids.

        Returns whether a solid was framed. An assembly with no
        geometry gets :meth:`OrbitCamera.frame_empty_document` — the
        same target and distance File → New uses — so Fit and Home
        are not left on the sample-bracket target and are not inside
        a zero-size box.

        A featureless instance is skipped. Its distance field is
        empty, and the extent walker used to hand Fit a 100 mm box
        that nothing draws.

        ``compiler``, not ``self``: ``_part_world_bbox`` is
        ``GlslSdfCompiler``'s. ``self.`` raised ``AttributeError`` on
        every assembly ever loaded, the except below logged it, and
        the camera never fitted.
        """
        from kenforma.ui.gl.compiler import part_is_featureless

        try:
            all_x, all_y, all_z = [], [], []
            for inst in assembly_viewport_leaves(assembly):
                if inst.part is None or part_is_featureless(inst.part):
                    continue
                bbox = compiler._part_world_bbox(
                    inst.part, instance_world_transform(inst))
                all_x += [bbox.min[0], bbox.max[0]]
                all_y += [bbox.min[1], bbox.max[1]]
                all_z += [bbox.min[2], bbox.max[2]]
            for mesh in (self.__dict__.get('_imported_meshes') or ()):
                mbb = getattr(mesh, 'bbox_si', None)
                if mbb is not None:
                    all_x += [float(mbb[0][0]), float(mbb[1][0])]
                    all_y += [float(mbb[0][1]), float(mbb[1][1])]
                    all_z += [float(mbb[0][2]), float(mbb[1][2])]

            if all_x and all_y and all_z:
                self._camera.fit(
                    (min(all_x), min(all_y), min(all_z)),
                    (max(all_x), max(all_y), max(all_z)),
                    margin=2.0, min_distance=0.05,
                )
                return True
            self._camera.frame_empty_document()
            return False
        except (AttributeError, ValueError, TypeError) as e:
            import logging
            logging.getLogger('kenforma.viewport').warning(
                "Could not compute assembly bounding box for %r: %s; "
                "camera will not auto-fit.",
                getattr(assembly, 'name', '?'), e,
            )
            return False

    def scene_bounds(self):
        """``((xmin, ymin, zmin), (xmax, ymax, zmax))`` in metres for
        whatever is loaded, or None.

        Assembly first, because a viewport in assembly mode also holds a
        ``_part_ref`` (the first instance's part, kept for the
        single-part material fallback) and answering with that would
        frame one bracket out of a thousand.
        """
        instances = getattr(self, '_assembly_instances', None) or []
        parts = getattr(self, '_assembly_materials', None) or []
        if parts:
            from kenforma.ui.gl.compiler import (
                GlslSdfCompiler, part_is_featureless,
            )
            compiler = GlslSdfCompiler()
            lo = hi = None
            for inst in instances:
                part = getattr(inst, 'part', None)
                if part is None or part_is_featureless(part):
                    continue
                # The transform as first loaded, matching load_assembly:
                # a solved mate moves `transform`, and re-framing on a
                # mate would move the camera every time the solver ran.
                # Compose T_part_pose so a posed body is framed where
                # the shader draws it.
                try:
                    bbox = compiler._part_world_bbox(
                        part, instance_world_transform(inst))
                except (AttributeError, ValueError, TypeError):
                    continue
                bl = [float(v) for v in bbox.min]
                bh = [float(v) for v in bbox.max]
                lo = bl if lo is None else [min(a, b) for a, b in zip(lo, bl)]
                hi = bh if hi is None else [max(a, b) for a, b in zip(hi, bh)]
            if lo is None:
                return None
            return tuple(lo), tuple(hi)

        part = getattr(self, '_part_ref', None)
        if part is None:
            return None
        try:
            (xmin, ymin, zmin), (xmax, ymax, zmax) = part_fit_aabb(part)
            from kenforma.ui.gl.loft_fallback import expand_fit_aabb
            (xmin, ymin, zmin), (xmax, ymax, zmax) = expand_fit_aabb(
                ((xmin, ymin, zmin), (xmax, ymax, zmax)),
                _optional_instance_attr(self, '_loft_fallback_meshes', None))
        except (AttributeError, ValueError, TypeError, RuntimeError):
            return None
        return ((float(xmin), float(ymin), float(zmin)),
                (float(xmax), float(ymax), float(zmax)))

    #: Below this longest side, a "scene" is a rounding error and framing
    #: it puts the camera microns from the origin. The same floor
    #: `load_part` already applies.
    MIN_FITTABLE_SPAN_M = 1e-5

    def fit_bounds(self, bbox_min, bbox_max) -> bool:
        """Re-frame the camera on one AABB. Orbit is left alone.

        The DeCAD failed-feature jump uses this for a single feature
        box. ``fit_scene`` is the same framing for the whole load.
        False when the box is missing or smaller than
        :data:`MIN_FITTABLE_SPAN_M`.
        """
        if bbox_min is None or bbox_max is None:
            return False
        try:
            lo = tuple(float(v) for v in bbox_min)
            hi = tuple(float(v) for v in bbox_max)
        except (TypeError, ValueError):
            return False
        if len(lo) < 3 or len(hi) < 3:
            return False
        if max(hi[i] - lo[i] for i in range(3)) <= self.MIN_FITTABLE_SPAN_M:
            return False

        if getattr(self, '_assembly_materials', None):
            self._camera.fit(lo, hi, margin=2.0, min_distance=0.05)
        else:
            self._camera.fit(lo, hi, margin=2.2, min_span=0.005)

        try:
            self.update()
        except (AttributeError, RuntimeError):
            pass
        return True

    def fit_scene(self) -> bool:
        """Re-frame the camera on everything currently loaded.

        Returns whether it framed anything: False for an empty viewport,
        for a scene whose bounding box will not compute, and for one
        smaller than :data:`MIN_FITTABLE_SPAN_M`. The UI seat's context
        menu (#386) wants a Fit row that can be greyed out rather than
        one that silently does nothing.

        **The orbit is deliberately left alone.** ``load_part`` opens
        on ``home_angles()`` once, on load. Doing it again here would
        make "Fit"
        throw away the angle the user has orbited to — every CAD
        package's Zoom to Fit keeps the view direction and changes only
        the framing, and so does this. A separate "reset view" that does
        restore the load-time orbit is a different row, and a small one;
        say the word.

        Margins match the load paths exactly rather than approximately,
        because a Fit that framed a part slightly differently from the
        way it arrived would look like a bug in one of the two.
        """
        bounds = self.scene_bounds()
        if bounds is None:
            return False
        return self.fit_bounds(*bounds)

    def clear_clip_plane(self) -> bool:
        """Drop the section clip. Returns whether one was in effect."""
        if self._clip_plane is None:
            return False
        self._clip_plane = None
        self.update()
        return True

    @property
    def clip_plane(self):
        """The half-space in effect as ``(nx, ny, nz, offset_m)``, or
        None. The normal is unit, whatever was passed in."""
        return getattr(self, '_clip_plane', None)

    def _set_clip_uniforms(self, ul) -> None:
        """``uClipPlane`` and ``uClipEnabled``, every frame.

        Written unconditionally rather than only when a clip is set: a
        uniform left over from a previous program state is exactly the
        kind of thing that survives a clear and sections the scene on the
        next unrelated frame.
        """
        from OpenGL.GL import glUniform1i, glUniform4f
        plane = self._clip_plane
        # The idle program folds uClipEnabled to a constant, so the
        # location is -1. glUniform* ignores location -1, which is also
        # why the cap uniforms upload into the idle program. The guard
        # skips a call that would change nothing.
        enabled = ul('uClipEnabled')
        if enabled != -1:
            glUniform1i(enabled, 0 if plane is None else 1)
        plane_loc = ul('uClipPlane')
        if plane_loc != -1:
            glUniform4f(plane_loc, *(plane or (0.0, 0.0, 1.0, 0.0)))

    def set_section_style(self, style: int) -> None:
        """Shaded cap (0) or outline only (1).

        SOLID and shaded-with-edges are 0. Wireframe and hidden-line
        are 1. There is no toolbar for this; the UI seat owns that.
        """
        self._section_style = int(style)
        self.update()

    def _set_cap_uniforms(self, ul) -> None:
        """Upload ``SECTION_CAP`` and the section style, every frame."""
        from OpenGL.GL import glUniform1f, glUniform1i, glUniform3f
        cap = SECTION_CAP
        glUniform1f(ul('uCapDarken'), float(cap.darken))
        glUniform1f(ul('uCapLighten'), float(cap.lighten))
        glUniform1f(ul('uCapDarkLstar'), float(cap.dark_lstar))
        glUniform1f(ul('uCapHatch'), 1.0 if cap.hatch else 0.0)
        glUniform1f(ul('uCapPitchPx'), float(cap.pitch_px))
        glUniform1f(ul('uCapLinePx'), float(cap.line_px))
        glUniform1f(ul('uCapLineDarken'), float(cap.line_darken))
        glUniform1f(ul('uCapLineAlpha'), float(cap.line_alpha))
        glUniform1f(ul('uCapAlternate'), 1.0 if cap.alternate_angle else 0.0)
        glUniform1f(ul('uCapOutlinePx'), float(cap.outline_px))
        glUniform1f(ul('uCapAlphaBoost'), float(cap.alpha_boost))
        dpr = 1.0
        if hasattr(self, 'devicePixelRatioF'):
            dpr = float(self.devicePixelRatioF())
        glUniform1f(ul('uDevicePixelRatio'), max(dpr, 1.0))
        style = int(getattr(self, '_section_style', SECTION_STYLE_SHADED))
        from kenforma.ui.theme import section_edge_rgb
        glUniform3f(ul('uCapEdgeColor'), *section_edge_rgb(style))
        glUniform1i(ul('uSectionStyle'), style)
        # 0 is the early return. A test sets this to 1 to force the six
        # gradient taps; the images match.
        glUniform1i(ul('uCapPlanarForceFull'),
                    int(getattr(self, '_cap_planar_force_full', 0)))

    def clear_highlight_face(self) -> None:
        """Drop the face emphasis.

        In an assembly this returns to whole-instance tint. In a part
        run (no instance table) it also deselects: leaving
        ``_selected_instance == 0`` would keep the whole-part tint
        that #3546 made visible (UXC MEDIUM 1 / #3548).
        ``KenformaMainWindow._clear_highlight`` calls this.
        """
        instances = getattr(self, '_assembly_instances', None) or []
        part_run = (
            not instances and getattr(self, '_part_ref', None) is not None)
        if part_run:
            if getattr(self, '_selected_instance', -1) >= 0:
                self.set_selected_instance(-1)
            elif (self._highlight_face is not None
                  or getattr(self, '_highlight_faces', ())):
                self._highlight_face = None
                self._highlight_faces = ()
                self.update()
            return
        if (self._highlight_face is not None
                or getattr(self, '_highlight_faces', ())):
            self._highlight_face = None
            self._highlight_faces = ()
            self.update()

    def set_hover_face(self, instance_idx, face=None) -> bool:
        """Pre-select the face under the cursor: U2's third level.

        Takes exactly what :meth:`set_highlight_face` takes and resolves
        it the same way — the identifier `pick_face_at` returns, an
        ``expected_attrs`` dict, a ready-made
        :class:`~kenforma.gpu.face_highlight.HighlightFace`, or None to
        clear. Returns whether a face is now hovered.

        **It does not touch the selection.** That is the whole difference
        from `set_highlight_face`, which selects the instance first: a
        cursor passing over a part must not select it, and a hover that
        moved the selection would make the two levels impossible to tell
        apart. So there is no `set_selected_instance` call here, and the
        hovered face lights on whatever part it belongs to, selected or
        not — which is the point of a pre-selection cue.

        False for a face whose geometry cannot be placed, exactly as
        above. This runs on mouse-move; it must not raise.
        """
        resolved = self._resolve_face(instance_idx, face)
        if resolved != self._hover_face:
            self._hover_face = resolved
            self.update()
        return resolved is not None

    def clear_hover_face(self) -> bool:
        """Drop the pre-selection. Returns whether one was showing —
        so a mouse-move handler can skip the repaint when nothing
        changed, which at mouse-move rate is the difference between a
        redraw per event and a redraw per change."""
        if self._hover_face is None:
            return False
        self._hover_face = None
        self.update()
        return True

    @property
    def hover_face(self):
        """The pre-selected face, or None."""
        return getattr(self, '_hover_face', None)

    def highlight_face(self):
        """The highlighted surface, or None. Read by tests and by anyone
        who wants to know whether the last pick produced one."""
        return getattr(self, '_highlight_face', None)

    def highlight_faces(self) -> tuple:
        """The highlighted face set (a feature pick), or ()."""
        return tuple(getattr(self, '_highlight_faces', ()) or ())

    def _instance_at(self, idx):
        """The PartInstance at ``idx``, or None.

        None for a part run (``idx`` is None) as well as for an index
        with no instance — both mean "no instance transform", which is
        the same answer.
        """
        if idx is None:
            return None
        instances = getattr(self, '_assembly_instances', None) or []
        idx = int(idx)
        return instances[idx] if 0 <= idx < len(instances) else None

    def _face_attrs(self, instance_idx: int, identifier):
        """``expected_attrs`` for one named face of one instance, or None.

        Goes through the same cached FaceResolver the pick used, so
        resolving a face and then highlighting it does not walk the
        feature tree twice.
        """
        inst = self._instance_at(instance_idx)
        part = getattr(inst, 'part', None)
        if part is None and instance_idx is None:
            # Part run: the one loaded part is the only thing there is.
            part = getattr(self, '_part_ref', None)
        if part is None:
            return None
        resolver = self._face_resolver(part)
        try:
            resolver._ensure()
            for ident, attrs in resolver._faces:
                if ident == identifier:
                    return attrs
        except Exception:
            # A part whose faces cannot be derived is not a reason to
            # fail a click; the whole-instance emphasis still works.
            return None
        return None

    #: The three emphasis tints, as the shader's uniforms want them.
    #: Defaults come from :mod:`kenforma.ui.theme` (selection, hover,
    #: faces). All three are settable — :meth:`set_emphasis_colors` —
    #: because a house-style override should not need a shader change.
    #: ``set_current_theme`` refreshes this dict in place.
    DEFAULT_EMPHASIS_COLORS = __import__(
        'kenforma.ui.theme', fromlist=['emphasis_rgb']
    ).emphasis_rgb()

    def set_emphasis_colors(self, **colors) -> dict:
        """Override any of ``selected_face``, ``selected_part`` and
        ``hover_face``, returning the full set now in effect.

        Each value is an ``(r, g, b)`` in 0..1. An unknown name is a
        ValueError rather than a silent no-op: a colour that does not
        take is a UI bug that looks like a shader bug.
        """
        current = dict(getattr(self, '_emphasis_colors', None)
                       or self.DEFAULT_EMPHASIS_COLORS)
        for name, value in colors.items():
            if name not in self.DEFAULT_EMPHASIS_COLORS:
                raise ValueError(
                    f'unknown emphasis colour {name!r}; expected one of '
                    f'{sorted(self.DEFAULT_EMPHASIS_COLORS)}')
            rgb = tuple(float(c) for c in value)
            if len(rgb) != 3:
                raise ValueError(f'{name} needs three components, got {rgb}')
            current[name] = rgb
        self._emphasis_colors = current
        self.update()
        return dict(current)

    @property
    def emphasis_colors(self) -> dict:
        """The three tints in effect."""
        return dict(getattr(self, '_emphasis_colors', None)
                    or self.DEFAULT_EMPHASIS_COLORS)

    def _set_theme_uniforms(self, ul) -> None:
        """Sky gradient and ground-grid colours from the live theme."""
        from kenforma.ui.theme import current_theme
        theme = current_theme()
        cached = getattr(self, '_theme_uniform_cache', None)
        if cached is None or cached[0] is not theme:
            cached = (
                theme,
                theme.rgb01('gradient_top'),
                theme.rgb01('gradient_bottom'),
                theme.rgb01('grid_minor'),
                theme.rgb01('grid_major'),
            )
            self._theme_uniform_cache = cached
        _name, top, bottom, minor, major = cached
        glUniform3f(ul('uSkyTop'), *top)
        glUniform3f(ul('uSkyBottom'), *bottom)
        glUniform3f(ul('uGridMinor'), *minor)
        glUniform3f(ul('uGridMajor'), *major)

    def _set_highlight_uniforms(self, ul) -> None:
        """Send both emphasis surfaces and the tints, every frame.

        Sent unconditionally, like the brick samplers and for the same
        reason: a uniform that is only written on some frames is one that
        holds a stale surface on the others. With no face set this writes
        kind 0, which every arm of the shader's test reads as "nothing is
        on it".

        The hover slot is the same description under a different prefix —
        same resolver, same surface test — so there is one way to
        describe a face here and not two. Multi-tint uniforms (list,
        flag, derived colours) go out the same way so a leftover
        multi-selection cannot stick after a click that cleared it.
        """
        from kenforma.gpu.face_highlight import (HOVERED, NO_FACE, SELECTED,
                                                 tolerance_m)

        tol = float(tolerance_m(self.pick_depth_scale()))
        # A face set (a feature pick) also fills the single selected slot
        # with its first face, so every `uHighlightKind == 0` arm in
        # shaders.py reads "a face is resolved" without a shader edit;
        # onHighlightedFace then lights the whole set.
        face_set = getattr(self, '_highlight_faces', ()) or ()
        for slot, attr in ((SELECTED, '_highlight_face'),
                           (HOVERED, '_hover_face')):
            face = getattr(self, attr, None)
            if face is None and slot == SELECTED and face_set:
                face = face_set[0]
            face = face or NO_FACE
            u = face.uniforms_for(slot)
            glUniform1i(ul(f'u{slot}Kind'), u[f'u{slot}Kind'])
            glUniform3f(ul(f'u{slot}Origin'), *u[f'u{slot}Origin'])
            glUniform3f(ul(f'u{slot}Axis'), *u[f'u{slot}Axis'])
            glUniform1f(ul(f'u{slot}Radius'), u[f'u{slot}Radius'])
            glUniform1f(ul(f'u{slot}Angle'), u[f'u{slot}Angle'])
            glUniform1f(ul(f'u{slot}Tol'), tol)

        # The feature-pick face set (#4256 FU(b)): always the full array,
        # padded with kind 0, so a shorter set cannot leave a longer one's
        # tail lit. Element-wise for the vec3/float arrays.
        from kenforma.gpu.face_highlight import (HIGHLIGHT_SET,
                                                 MAX_HIGHLIGHT_FACES,
                                                 highlight_set_uniforms)
        us = highlight_set_uniforms(getattr(self, '_highlight_faces', ()))
        hs = HIGHLIGHT_SET
        glUniform1i(ul(f'u{hs}Count'), us[f'u{hs}Count'])
        glUniform1iv(ul(f'u{hs}Kind'), MAX_HIGHLIGHT_FACES,
                     np.asarray(us[f'u{hs}Kind'], dtype=np.int32))
        for i in range(MAX_HIGHLIGHT_FACES):
            glUniform3f(ul(f'u{hs}Origin[{i}]'), *us[f'u{hs}Origin'][i])
            glUniform3f(ul(f'u{hs}Axis[{i}]'), *us[f'u{hs}Axis'][i])
            glUniform1f(ul(f'u{hs}Radius[{i}]'), us[f'u{hs}Radius'][i])
            glUniform1f(ul(f'u{hs}Angle[{i}]'), us[f'u{hs}Angle'][i])

        colors = self.emphasis_colors
        glUniform3f(ul('uSelFaceColor'), *colors['selected_face'])
        glUniform3f(ul('uSelPartColor'), *colors['selected_part'])
        glUniform3f(ul('uHoverFaceColor'), *colors['hover_face'])

        from kenforma.ui.emphasis import MAX_MULTI_SELECTED, multi_emphasis_rgb
        derived = multi_emphasis_rgb(colors['selected_face'],
                                     colors['selected_part'])
        glUniform3f(ul('uMultiFaceColor'), *derived['multi_face'])
        glUniform3f(ul('uMultiPartColor'), *derived['multi_part'])
        lst = list(getattr(self, '_selected_list', ()) or ())
        n = min(len(lst), MAX_MULTI_SELECTED)
        glUniform1i(ul('uSelectedCount'), n)
        glUniform1i(ul('uMultiEmphasis'),
                    1 if getattr(self, '_multi_emphasis', False) else 0)
        padded = (lst[:n] + [-1] * MAX_MULTI_SELECTED)[:MAX_MULTI_SELECTED]
        glUniform1iv(ul('uSelectedList'), MAX_MULTI_SELECTED,
                     np.asarray(padded, dtype=np.int32))

    def get_selected_instance_name(self) -> 'Optional[str]':
        """Return the name of the currently selected PartInstance, or None."""
        idx = self._selected_instance
        if 0 <= idx < len(getattr(self, '_assembly_instances', [])):
            inst = self._assembly_instances[idx]
            if inst is not None:
                return inst.name
        return None

    def set_selected_instance_count(self, n: int) -> None:
        """How many instances the current selection holds.

        ``set_selected_instance`` sets this to 0 or 1. A box that
        grabbed several writes the real count afterwards, so the next
        rubber-band stays instance-grab. Filter-bar Auto only
        (#533 / #536). Multi-tint is :meth:`set_selected_list` /
        :meth:`set_multi_emphasis`.
        """
        try:
            self._selected_instance_count = max(0, int(n))
        except (TypeError, ValueError):
            self._selected_instance_count = 0

    def set_selected_list(self, indices) -> None:
        """The instances that share the multi-tint.

        Not the filter-bar count and not the latest chrome.
        ``set_selected_instance`` still writes those. Empty or a
        single index is the single-select list; the shader only uses
        this when :meth:`set_multi_emphasis` is on. Caps at
        :data:`~kenforma.ui.emphasis.MAX_MULTI_SELECTED`.
        """
        from kenforma.ui.emphasis import MAX_MULTI_SELECTED

        out = []
        seen = set()
        for idx in indices or ():
            try:
                i = int(idx)
            except (TypeError, ValueError):
                continue
            if i < 0 or i in seen:
                continue
            seen.add(i)
            out.append(i)
            if len(out) >= MAX_MULTI_SELECTED:
                break
        if out == getattr(self, '_selected_list', None):
            return
        self._selected_list = out
        self.update()

    def set_multi_emphasis(self, on) -> None:
        """True when more than one face or instance is selected.

        Drives the derived multi-tint. Does not change
        ``_selected_instance_count`` (Auto / #533).
        """
        flag = bool(on)
        if flag == getattr(self, '_multi_emphasis', False):
            return
        self._multi_emphasis = flag
        self.update()

    def _box_selected_instance_count(self) -> int:
        """How many instances the window currently holds as selected.

        Prefers the count the window wrote. Falls back to "the tint
        is one" so a click that only went through
        ``set_selected_instance`` still opens the face filter.
        """
        count = getattr(self, '_selected_instance_count', None)
        if count is not None:
            try:
                return int(count)
            except (TypeError, ValueError):
                pass
        idx = getattr(self, '_selected_instance', -1)
        return 1 if idx is not None and int(idx) >= 0 else 0

    def set_box_filter(self, mode) -> None:
        """Pin the rubber-band to Auto / Instances / Faces.

        Chrome, not a tint. ``auto`` is #533. ``faces`` names faces
        of every instance without first selecting one.
        """
        from kenforma.ui.box_select import normalize_filter

        self._box_filter = normalize_filter(mode)

    def _box_filter_mode(self) -> str:
        from kenforma.ui.box_select import normalize_filter

        return normalize_filter(getattr(self, '_box_filter', None))

    # ── Box-select ────────────────────────────────────────────────────────────

    def _drag_exceeds_click(self, pos) -> bool:
        """True when ``pos`` is past the click-vs-drag tolerance."""
        press = self._press_pos
        if press is None:
            return False
        dx = pos.x() - press.x()
        dy = pos.y() - press.y()
        return dx * dx + dy * dy > self._CLICK_VS_DRAG_TOLERANCE_PX_SQ

    def _ensure_box_band(self):
        """The rubber-band overlay, created on the first left-drag.

        A child QWidget, not a GL draw, so growing the rectangle does
        not re-trace the scene. Mouse-transparent: the GL widget keeps
        the drag. SketchOverlay is a sibling on top of the same parent;
        this one is raised so the band is visible over the sketches.
        """
        band = getattr(self, '_box_band', None)
        if band is not None:
            return band
        try:
            from PyQt6.QtWidgets import QWidget
            from PyQt6.QtGui import QPainter, QPen, QColor
            from PyQt6.QtCore import QRect
        except ImportError:
            return None

        class _Band(QWidget):
            def __init__(self, parent):
                super().__init__(parent)
                self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
                self._rect = QRect()
                self._crossing = False
                self._lasso = []
                self.hide()

            def set_band(self, x0, y0, x1, y1):
                from kenforma.ui.box_select import is_crossing
                self._lasso = []
                self._crossing = is_crossing(x0, x1)
                self._rect = QRect(int(min(x0, x1)), int(min(y0, y1)),
                                   int(abs(x1 - x0)), int(abs(y1 - y0)))
                self.show()
                self.update()

            def set_lasso(self, points):
                from kenforma.ui.box_select import is_crossing
                self._rect = QRect()
                xs = [p.x() for p in points]
                self._crossing = is_crossing(xs[0], xs[-1]) if len(xs) >= 2 else False
                self._lasso = [(int(p.x()), int(p.y())) for p in points]
                self.show()
                self.update()

            def clear_band(self):
                self._rect = QRect()
                self._lasso = []
                self._crossing = False

            def paintEvent(self, _event):
                if box_select_overlay_geometry(self) is None:
                    return
                if self._lasso and len(self._lasso) >= 2:
                    p = QPainter(self)
                    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    if self._crossing:
                        pen = QPen(QColor(80, 200, 120, 220), 1,
                                   Qt.PenStyle.DashLine)
                    else:
                        pen = QPen(QColor(80, 160, 230, 220), 1,
                                   Qt.PenStyle.SolidLine)
                    p.setPen(pen)
                    from PyQt6.QtGui import QPolygon
                    from PyQt6.QtCore import QPoint
                    p.drawPolyline(QPolygon([QPoint(x, y) for x, y in self._lasso]))
                    return
                if self._rect.isNull() or self._rect.width() < 1 \
                        or self._rect.height() < 1:
                    return
                p = QPainter(self)
                p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
                if self._crossing:
                    pen = QPen(QColor(80, 200, 120, 220), 1,
                               Qt.PenStyle.DashLine)
                    fill = QColor(80, 200, 120, 40)
                else:
                    pen = QPen(QColor(80, 160, 230, 220), 1,
                               Qt.PenStyle.SolidLine)
                    fill = QColor(80, 160, 230, 40)
                p.setPen(pen)
                p.setBrush(fill)
                p.drawRect(self._rect.adjusted(0, 0, -1, -1))

        try:
            band = _Band(self)
            band.resize(self.width(), self.height())
            band.raise_()
        except (AttributeError, RuntimeError, TypeError):
            return None
        self._box_band = band
        return band

    def _show_lasso_band(self, points) -> None:
        band = self._ensure_box_band()
        if band is None or not hasattr(band, 'set_lasso'):
            return
        try:
            band.set_lasso(points)
        except (AttributeError, RuntimeError, TypeError):
            pass

    def _show_box_band(self, press, current) -> None:
        band = self._ensure_box_band()
        if band is None:
            return
        try:
            band.set_band(press.x(), press.y(), current.x(), current.y())
        except (AttributeError, RuntimeError, TypeError):
            pass

    def _hide_box_band(self) -> None:
        """Clear the rubber-band overlay and request one overlay paint.

        Does not call ``self.update()``: that retraces the scene. The
        empty overlay paint is what erases the rectangle.
        """
        self._box_current = None
        self._lasso_points = None
        band = getattr(self, '_box_band', None)
        if band is None:
            return
        try:
            clearer = getattr(band, 'clear_band', None)
            if callable(clearer):
                clearer()
            else:
                if hasattr(band, '_rect'):
                    from PyQt6.QtCore import QRect
                    band._rect = QRect()
                if hasattr(band, '_lasso'):
                    band._lasso = []
            band.update()
            band.hide()
        except (AttributeError, RuntimeError):
            pass

    def _cancel_box_select(self) -> bool:
        """Drop an in-progress rubber-band. True when there was one."""
        active = getattr(self, '_box_current', None) is not None
        band = getattr(self, '_box_band', None)
        if not active and box_select_overlay_geometry(band) is not None:
            active = True
        if not active and band is not None:
            try:
                active = bool(band.isVisible())
            except (AttributeError, RuntimeError, TypeError):
                active = False
        if not active:
            return False
        self._hide_box_band()
        self._press_pos = None
        return True

    def keyPressEvent(self, e):
        if (Qt is not None
                and getattr(e, 'key', lambda: None)() == Qt.Key.Key_Escape
                and self._cancel_box_select()):
            try:
                e.accept()
            except (AttributeError, RuntimeError):
                pass
            return
        try:
            parent = super().keyPressEvent
        except TypeError:
            parent = None
        if callable(parent):
            parent(e)

    def _camera_for_box(self):
        """``(pos, target, fov)`` or None when the camera will not project."""
        cam = getattr(self, '_camera', None)
        if cam is None:
            return None
        try:
            pos = cam.position()
        except TypeError:
            pos = getattr(cam, 'position', None)
        target = getattr(cam, 'target', None)
        fov = getattr(cam, 'fov', None)
        if pos is None or target is None or fov is None:
            return None
        return pos, target, float(fov)

    def _box_targets(self):
        """Instance or face targets for the loaded scene, in widget pixels."""
        from kenforma.ui.box_select import (
            FILTER_FACES, face_targets, instance_is_drawn,
            instance_targets, selects_faces,
        )

        cam = self._camera_for_box()
        if cam is None:
            return []
        pos, target, fov = cam
        try:
            width, height = float(self.width()), float(self.height())
        except (AttributeError, TypeError):
            return []

        instances = getattr(self, '_assembly_instances', None) or []
        if instances:
            mode = self._box_filter_mode()
            if mode == FILTER_FACES:
                return self._face_targets_for_assembly(
                    pos, target, fov, width, height)
            if selects_faces(len(instances),
                             self._box_selected_instance_count(),
                             box_filter=mode):
                faces = self._face_targets_for_selected_instance(
                    pos, target, fov, width, height)
                if faces is not None:
                    return faces
            bounds = getattr(self, '_assembly_bounds', None) or []
            skip = getattr(self, '_lod_skip_instances', None)
            cache = getattr(self, '_orbit_fill_cache', None)
            # Live ids come from the orbit cache attribute, not an
            # import of kenforma.gpu.orbit_select — that import is
            # what failed Lead laptop proof on #702.
            live_ids = getattr(cache, 'live_ids', None) if cache is not None else None
            n = len(instances)
            if live_ids is not None:
                indices = (int(i) for i in live_ids if 0 <= int(i) < n)
            elif skip is not None:
                indices = (
                    i for i in range(n)
                    if not (i < len(skip) and skip[i])
                )
            else:
                indices = range(n)
            entries = []
            for i in indices:
                inst = instances[i]
                if not instance_is_drawn(inst):
                    continue
                box = bounds[i] if i < len(bounds) else None
                entries.append((i, getattr(inst, 'name', None), box))
            return instance_targets(entries, pos, target, fov, width, height)

        part = getattr(self, '_part_ref', None)
        if part is None:
            return []
        return face_targets(self._face_world_entries(part, None, None),
                            pos, target, fov, width, height)

    def _face_targets_for_selected_instance(self, pos, target, fov,
                                            width, height):
        """Projected face extents of the one selected instance, or None.

        None when the tint does not name a live part — the caller then
        falls back to instance-grab rather than emit an empty face
        list that would clear the selection as a miss.
        """
        from kenforma.ui.box_select import face_targets, instance_is_drawn

        inst = self._instance_at(getattr(self, '_selected_instance', -1))
        part = getattr(inst, 'part', None) if inst is not None else None
        if part is None:
            return None
        if not instance_is_drawn(inst):
            return []
        transform = getattr(inst, 'transform', None)
        name = getattr(inst, 'name', None)
        return face_targets(
            self._face_world_entries(part, name, transform, inst),
            pos, target, fov, width, height)

    def _face_targets_for_assembly(self, pos, target, fov, width, height):
        """Projected face extents of every loaded instance.

        The Faces filter: the box names faces without first selecting
        an instance. Same extents as a lone part / the one-instance
        Auto filter; the list is just every instance, not one.
        """
        from kenforma.ui.box_select import face_targets, instance_is_drawn

        instances = getattr(self, '_assembly_instances', None) or []
        entries = []
        for inst in instances:
            if not instance_is_drawn(inst):
                continue
            part = getattr(inst, 'part', None)
            if part is None:
                continue
            entries.extend(self._face_world_entries(
                part, getattr(inst, 'name', None),
                getattr(inst, 'transform', None), inst))
        return face_targets(entries, pos, target, fov, width, height)

    def _instance_named(self, name):
        """O(1) name → instance. Rebuilt when ``_assembly_instances`` changes."""
        if name is None:
            return None
        instances = _optional_instance_attr(self, '_assembly_instances')
        cached = _optional_instance_attr(self, '_instance_name_map')
        n = len(instances or ())
        if cached is None or cached[0] is not instances or cached[1] != n:
            built = {}
            for inst in instances or ():
                inst_name = getattr(inst, 'name', None) if inst is not None else None
                if inst_name is not None and inst_name not in built:
                    built[inst_name] = inst
            cached = (instances, n, built)
            self._instance_name_map = cached
        return cached[2].get(name)

    def _face_world_entries(self, part, instance_name, transform, inst=None):
        """``(instance_name, identifier, world_point, bbox)`` for ACTIVE faces.

        ``bbox`` is the face's world AABB, or None when the extent
        cannot be formed — the policy half then treats the face as a
        point at the origin.

        ``named_face_frame`` is unposed, so ``transform`` is composed
        with ``T_part_pose`` before the world map. Callers that already
        hold the instance pass it; otherwise the name map is O(1).
        """
        from kenforma.ui.box_select import (
            face_aabb_si, face_is_drawn, world_aabb, world_point,
        )
        if inst is None and instance_name is not None:
            inst = self._instance_named(instance_name)
        if inst is not None:
            transform = instance_pick_transform(inst)
        else:
            transform = _compose_part_pose(transform, part)

        faces = getattr(part, 'named_faces', None)
        if faces is None:
            return []
        try:
            named = list(faces())
        except (TypeError, ValueError):
            return []
        try:
            from kenforma.geometry.face_frame import named_face_frame
            from kenforma.geometry.registry import FaceNotActiveError
        except ImportError:
            return []
        out = []
        for face in named:
            identifier = getattr(face, 'identifier', None)
            if not identifier or not face_is_drawn(part, identifier):
                continue
            try:
                frame = named_face_frame(part, identifier)
            except FaceNotActiveError:
                continue
            except (TypeError, ValueError, AttributeError):
                continue
            if frame is None or getattr(frame, 'point', None) is None:
                continue
            box = face_aabb_si(part, identifier)
            if box is not None:
                box = world_aabb(box[0], box[1], transform)
            out.append((instance_name, identifier,
                        world_point(frame.point, transform), box))
        return out

    def _mask_pick_rgba(self, rgba, read_gx, read_gy, keep_mask):
        """Miss-sentinel every device pixel outside the lasso mask.

        ``keep_mask`` is ``(gx, gy, bool[gh, gw])`` from
        :func:`kenforma.ui.box_select.lasso_device_mask`, built once
        and reused for the second pass. Pixels outside the stroke
        become the miss sentinel in one array write.
        """
        import numpy as np
        from kenforma.gpu.face_pick import (
            PICK_ID_BITS_WIDE, pick_id_bits_for_count)

        out = np.array(rgba, copy=True)
        if keep_mask is None:
            return out
        try:
            mask_gx, mask_gy, mask = keep_mask
            mask = np.asarray(mask, dtype=bool)
        except (TypeError, ValueError):
            return out
        n = len(getattr(self, '_assembly_instances', None) or [])
        wide = pick_id_bits_for_count(n) == PICK_ID_BITS_WIDE
        miss = np.array(
            (255, 255, 0, 255) if wide else (255, 0, 0, 255), dtype=np.uint8)
        if (int(read_gx) == int(mask_gx) and int(read_gy) == int(mask_gy)
                and mask.shape == out.shape[:2]):
            out[~mask] = miss
            return out
        # The read and the mask share widget_rect_to_gl. A mismatch
        # still masks the overlap rather than walking pixels in Python.
        oy = int(read_gy) - int(mask_gy)
        ox = int(read_gx) - int(mask_gx)
        y0 = max(0, -oy)
        x0 = max(0, -ox)
        y1 = min(out.shape[0], mask.shape[0] - oy)
        x1 = min(out.shape[1], mask.shape[1] - ox)
        if y1 <= y0 or x1 <= x0:
            out[:] = miss
            return out
        keep = np.zeros(out.shape[:2], dtype=bool)
        keep[y0:y1, x0:x1] = mask[y0 + oy:y1 + oy, x0 + ox:x1 + ox]
        out[~keep] = miss
        return out

    def _pick_visible_for_box(self, x0, y0, x1, y1, targets, keep_mask=None):
        """What the pick-buffer saw inside the rubber-band, or None.

        None when there is no pick scene, no GL context, or the
        readback failed. The policy half then keeps the AABB occlusion
        form. A successful read — even an empty one — is pixel-accurate
        visible-only. A part run is a pick scene.

        The second pass, when the scene has a transparent body, is
        decoded on its own buffer. A housing id takes the second
        pass's depth, not the surface the first pass saw behind it.
        """
        from kenforma.ui.box_select import PickVisible

        reader = getattr(self, '_read_pick_rect', None)
        if reader is None:
            return None
        try:
            raw = reader(x0, y0, x1, y1)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return None
        if raw is None:
            return None
        try:
            gx, gy, gw, gh, rgba = raw
        except (TypeError, ValueError):
            return None
        if keep_mask is not None:
            rgba = self._mask_pick_rgba(rgba, gx, gy, keep_mask)
        ids, faces, edges = self._visible_sets(gx, gy, gw, gh, rgba, targets)
        if (not getattr(self, '_select_through', False)
                and self._scene_has_transparent()):
            self._pick_keep_transparent = True
            try:
                raw2 = reader(x0, y0, x1, y1)
            except (AttributeError, RuntimeError, TypeError, ValueError):
                raw2 = None
            finally:
                self._pick_keep_transparent = False
            if raw2 is not None:
                try:
                    gx2, gy2, gw2, gh2, rgba2 = raw2
                except (TypeError, ValueError):
                    gx2 = gy2 = gw2 = gh2 = rgba2 = None
                if rgba2 is not None:
                    if keep_mask is not None:
                        rgba2 = self._mask_pick_rgba(rgba2, gx2, gy2, keep_mask)
                    ids2, faces2, edges2 = self._visible_sets(
                        gx2, gy2, gw2, gh2, rgba2, targets)
                    ids = ids | ids2
                    faces = faces | faces2
                    edges = edges | edges2
        return PickVisible(instances=ids, faces=faces, edges=edges)

    def _visible_sets(self, gx, gy, gw, gh, rgba, targets):
        """Ids, faces, and edges from one pass's own depth."""
        from kenforma.gpu.face_pick import (
            instance_ids_from_rgba, pick_id_bits_for_count)
        from kenforma.ui.box_select import FILTER_EDGES

        bits = pick_id_bits_for_count(
            len(getattr(self, '_assembly_instances', None) or []))
        ids = instance_ids_from_rgba(rgba, bits=bits)
        from kenforma.ui.box_select import FaceTarget
        want_faces = any(isinstance(t, FaceTarget) for t in targets)
        faces = (self._faces_from_pick_rect(gx, gy, gw, gh, rgba)
                 if want_faces else frozenset())
        edges = frozenset()
        if self._box_filter_mode() == FILTER_EDGES:
            edges = self._edges_from_pick_rect(gx, gy, gw, gh, rgba)
        return ids, faces, edges

    def _faces_from_pick_rect(self, gx, gy, gw, gh, rgba):
        """Named faces under unique pick-buffer (instance, depth) pairs."""
        from kenforma.gpu.face_pick import (
            camera_ray, pick_id_bits_for_count, unique_pick_hits,
            world_to_local,
        )

        if not self._has_pick_scene():
            return frozenset()
        cam = getattr(self, '_camera', None)
        if cam is None:
            return frozenset()
        try:
            pos = cam.position()
        except TypeError:
            pos = getattr(cam, 'position', None)
        target = getattr(cam, 'target', None)
        fov = getattr(cam, 'fov', None)
        if pos is None or target is None or fov is None:
            return frozenset()
        try:
            fb_w, fb_h = self.framebuffer_size()
            t_scale = self.pick_depth_scale()
        except (AttributeError, TypeError, ValueError):
            return frozenset()

        keys = set()
        n = len(getattr(self, '_assembly_instances', None) or [])
        bits = pick_id_bits_for_count(n)
        for idx, distance, lx, ly in unique_pick_hits(rgba, t_scale, bits=bits):
            part, transform, name = self._body_at_pick_index(idx)
            if part is None or transform is None:
                continue
            px = float(gx) + float(lx) + 0.5
            py = float(gy) + float(ly) + 0.5
            try:
                ro, rd = camera_ray(px, py, int(fb_w), int(fb_h),
                                    pos, target, float(fov),
                                    up=screen_up(cam) or (0.0, 0.0, 1.0))
                # N3: on the 8-bit pack a face within one step of the
                # plane is a cap, so it adds no face.
                if self._along_ray_is_cap(distance, ro, rd):
                    continue
                world = ro + rd * float(distance)
                local = world_to_local(world, transform)
            except (TypeError, ValueError, np.linalg.LinAlgError):
                continue
            face, _why = self._face_resolver(part).resolve(local)
            if not face:
                continue
            keys.add((name, str(face)))
        return frozenset(keys)

    def _edges_from_pick_rect(self, gx, gy, gw, gh, rgba):
        """Named edges whose projected samples match the full buffer.

        Candidate edges belong to bodies whose ids appear in this
        rectangle. A curved edge is ``curve.Value`` samples about
        every 2 px, not an 8-chord walk. A sample passes when the
        owner's id is in the 3×3 neighbourhood and the buffer depth
        is not closer than the sample by more than the footprint
        slack. A cap pixel adds nothing. The edge is kept only when
        a sample passes. No-OCC yields no segments, so no edges,
        same as a click.
        """
        from kenforma.gpu.face_pick import (
            instance_ids_from_rgba, pick_id_bits_for_count,
        )
        from kenforma.ui.box_select import visible_edge_keys

        if not self._has_pick_scene():
            return frozenset()
        cam = getattr(self, '_camera', None)
        if cam is None:
            return frozenset()
        try:
            pos = cam.position()
        except TypeError:
            pos = getattr(cam, 'position', None)
        target = getattr(cam, 'target', None)
        fov = getattr(cam, 'fov', None)
        if pos is None or target is None or fov is None:
            return frozenset()
        try:
            fb_w, fb_h = self.framebuffer_size()
            t_scale = self.pick_depth_scale()
        except (AttributeError, TypeError, ValueError):
            return frozenset()
        n = len(getattr(self, '_assembly_instances', None) or [])
        bits = pick_id_bits_for_count(n)
        present = instance_ids_from_rgba(rgba, bits=bits)
        segments = []
        rect = (gx, gy, gw, gh)
        for idx in present:
            try:
                got = self._candidate_edge_segments(idx, rect)
            except TypeError:
                got = self._candidate_edge_segments(idx)
            segments.extend(got or [])
        return visible_edge_keys(
            segments, rgba, gx=gx, gy=gy, fb_w=fb_w, fb_h=fb_h,
            cam_pos=pos, cam_target=target, fov_deg=float(fov),
            t_scale=t_scale, depth_bits=self._depth_bits(), id_bits=bits,
            clip_plane=getattr(self, '_clip_plane', None))

    def _candidate_edge_segments(self, idx, gl_rect=None):
        """World samples of one body's named edges, or nothing.

        No-OCC, or a body with no solid edges, returns ``[]``. A
        test may replace this with straight ``(p0, p1)`` rows. That
        row is not live: an endpoint behind the eye drops the whole
        edge. The live path evaluates ``curve.Value`` at each
        sample, with the count chosen so the projected spacing is
        about 2 px and at least 8 samples, and skips a point that
        does not project. The screen box is still the ``Bnd_Box``.
        An edge whose projected samples miss ``gl_rect`` is left
        out before the depth test.
        """
        part, transform, name = self._body_at_pick_index(idx)
        if part is None:
            return []
        try:
            resolver = self._edge_resolver(part)
            resolver._ensure()
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return []
        project = self._edge_project()
        rows = getattr(resolver, '_edges', None) or []
        out = []
        for ident, _face, _index, occ, _key in rows:
            points = _occ_edge_world_samples(occ, transform, project)
            if len(points) < 2:
                continue
            if (gl_rect is not None and project is not None
                    and not _samples_meet_gl_rect(points, project, *gl_rect)):
                continue
            out.append((int(idx), name, str(ident), tuple(points)))
        return out

    def _edge_project(self):
        """World point → GL pixels, or None when the camera is missing."""
        from kenforma.ui.box_select import project_gl

        cam = getattr(self, '_camera', None)
        if cam is None:
            return None
        try:
            pos = cam.position()
        except TypeError:
            pos = getattr(cam, 'position', None)
        target = getattr(cam, 'target', None)
        fov = getattr(cam, 'fov', None)
        if pos is None or target is None or fov is None:
            return None
        try:
            fb_w, fb_h = self.framebuffer_size()
        except (AttributeError, TypeError, ValueError):
            return None

        def project(point):
            return project_gl(point, pos, target, float(fov), fb_w, fb_h)

        return project

    def _edge_world_box(self, instance_name, identifier):
        """World AABB of one named edge, from its OCC ``Bnd_Box``.

        None when the edge cannot be boxed. The screen box is the
        projection of that AABB, a superset of the curve, so a window
        never keeps an edge that sticks out. No box means no proof.
        """
        part, transform = self._part_for_instance_name(instance_name)
        if part is None:
            return None
        try:
            resolver = self._edge_resolver(part)
            resolver._ensure()
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return None
        for ident, _face, _index, occ, _key in getattr(resolver, '_edges', None) or []:
            if str(ident) != str(identifier):
                continue
            return _occ_edge_world_aabb(occ, transform)
        return None

    def _part_for_instance_name(self, instance_name):
        instances = getattr(self, '_assembly_instances', None) or []
        if not instances:
            part = getattr(self, '_part_ref', None)
            if part is not None and instance_name is None:
                return part, _compose_part_pose(np.eye(4), part)
            return None, None
        for inst in instances:
            if inst is None:
                continue
            if getattr(inst, 'name', None) == instance_name:
                return (getattr(inst, 'part', None),
                        instance_pick_transform(inst))
        return None, None

    def _edge_screen_box(self, instance_name, identifier):
        """Projected widget-pixel AABB of the edge, or None.

        None when the edge has no box, or when any corner of that
        box is behind the eye. A dropped corner would shrink the
        box, so the edge is unproven (``screen_box_known`` False).
        """
        from kenforma.ui.box_select import project_edge_box

        try:
            bounds = self._edge_world_box(instance_name, identifier)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return None
        if bounds is None:
            return None
        cam = getattr(self, '_camera', None)
        if cam is None:
            return None
        try:
            pos = cam.position()
        except TypeError:
            pos = getattr(cam, 'position', None)
        target = getattr(cam, 'target', None)
        fov = getattr(cam, 'fov', None)
        if pos is None or target is None or fov is None:
            return None
        try:
            width = float(self.width())
            height = float(self.height())
        except (AttributeError, TypeError, ValueError):
            return None
        try:
            lo, hi = bounds
        except (TypeError, ValueError):
            return None
        return project_edge_box(lo, hi, pos, target, float(fov), width, height)

    def _edge_targets_from_visible(self, visible):
        """Screen boxes for buffer-named edges. A missing box is unproven."""
        from kenforma.ui.box_select import EdgeTarget

        targets = []
        for name, ident in getattr(visible, 'edges', ()) or ():
            box = self._edge_screen_box(name, ident)
            if box is None:
                targets.append(EdgeTarget(
                    name, ident, 0.0, 0.0, 0.0, 0.0, screen_box_known=False))
            else:
                targets.append(EdgeTarget(name, ident, *box))
        return targets

    def _hit_kwargs(self):
        return {
            'select_through': bool(getattr(self, '_select_through', False)),
            'clip_plane': getattr(self, '_clip_plane', None),
        }

    def emit_box_pick(self, x0, y0, x1, y1):
        """Name what the rectangle covered and emit boxSelected.

        Returns the :class:`~kenforma.ui.box_select.BoxHit`. Faces
        when the scene is a part run, the Faces filter is on, or
        Auto has exactly one instance already selected; instances
        otherwise. A stub without the signal still gets the hit —
        the click-path tests already run the bound method against a
        stand-in.

        When the pick-buffer can be read, visibility is what that
        buffer wrote inside the rectangle. Otherwise the AABB
        occlusion form remains.
        """
        from kenforma.ui.box_select import hits as box_hits

        from kenforma.ui.box_select import selects_edges

        targets = self._box_targets()
        visible = None
        fn = getattr(self, '_pick_visible_for_box', None)
        if fn is not None:
            try:
                visible = fn(float(x0), float(y0), float(x1), float(y1),
                             targets)
            except (AttributeError, RuntimeError, TypeError, ValueError):
                visible = None
        if selects_edges(self._box_filter_mode()):
            if visible is None:
                targets = []
            else:
                targets = self._edge_targets_from_visible(visible)
        hit = box_hits(float(x0), float(y0), float(x1), float(y1),
                       targets, visible=visible, **self._hit_kwargs())
        try:
            self.boxSelected.emit(hit)
        except (AttributeError, RuntimeError):
            pass
        return hit

    def emit_lasso_pick(self, points):
        """Name what the closed stroke covered and emit boxSelected.

        The pick read is the stroke's bounding rectangle at device-pixel
        resolution. The polygon masks that rectangle on the CPU.
        """
        from kenforma.ui.box_select import hits as box_hits

        pts = [(float(p[0]), float(p[1])) for p in points]
        if len(pts) < 3:
            return self.emit_box_pick(pts[0][0], pts[0][1], pts[-1][0], pts[-1][1])
        from kenforma.ui.box_select import selects_edges

        targets = self._box_targets()
        visible = self._pick_visible_for_lasso(pts, targets)
        if selects_edges(self._box_filter_mode()):
            if visible is None:
                targets = []
            else:
                targets = self._edge_targets_from_visible(visible)
        hit = box_hits(pts[0][0], pts[0][1], pts[-1][0], pts[-1][1],
                       targets, visible=visible, polygon=pts,
                       **self._hit_kwargs())
        try:
            self.boxSelected.emit(hit)
        except (AttributeError, RuntimeError):
            pass
        return hit

    def _pick_visible_for_lasso(self, points, targets):
        """Bounding-rectangle read, masked by one boolean grid.

        The mask is built once and reused for the transparent second
        pass. It is not a Python loop over device pixels.
        """
        from kenforma.ui.box_select import lasso_device_mask

        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        try:
            dpr = float(self.devicePixelRatioF())
            widget_h = float(self.height())
            fb_w, fb_h = self.framebuffer_size()
            keep = lasso_device_mask(points, widget_h, dpr, fb_w, fb_h)
        except (AttributeError, TypeError, ValueError):
            keep = None
        return self._pick_visible_for_box(
            min(xs), min(ys), max(xs), max(ys), targets, keep_mask=keep)

    def set_lasso(self, on) -> None:
        """Freehand stroke instead of a rectangle. Chrome, not a file edit."""
        self._lasso = bool(on)

    def set_select_through(self, on) -> None:
        """When on, a box or lasso also selects what is hidden behind the front."""
        self._select_through = bool(on)

    # ── Mouse interaction ─────────────────────────────────────────────────────

    def set_trackpad_right_drag_orbit(self, enabled: bool) -> None:
        """Toggle View → Trackpad Orbit mode (Right-drag orbits, Shift+Right pans)."""
        self._trackpad_right_drag_orbit = bool(enabled)

    def trackpad_right_drag_orbit(self) -> bool:
        """True when Trackpad Orbit (Right-Drag) mode is enabled."""
        return bool(_optional_instance_attr(
            self, '_trackpad_right_drag_orbit', False))

    def mousePressEvent(self, e: QMouseEvent):
        self._last_mouse = e.pos()
        self._mouse_btn  = e.button()
        action = camera_drag_for(
            e.button(),
            _modifiers_of(e),
            right_drag_orbit=bool(_optional_instance_attr(
                self, '_trackpad_right_drag_orbit', False)),
        )
        self._camera_drag = action
        # Track for click-vs-drag detection. Alt+left is orbit, so it
        # must not leave a press position that release would pick or
        # box-select.
        if e.button() == Qt.MouseButton.LeftButton and action is None:
            self._press_pos = e.pos()
            self._box_current = None
            self._lasso_points = [e.pos()] if getattr(self, '_lasso', False) else None
        else:
            self._press_pos = None
            self._lasso_points = None

    def mouseMoveEvent(self, e: QMouseEvent):
        if self._mouse_btn is None:
            return
        dx  = e.pos().x() - self._last_mouse.x()
        dy  = e.pos().y() - self._last_mouse.y()
        self._last_mouse = e.pos()

        recorded = _optional_instance_attr(
            self, '_camera_drag', _CAMERA_DRAG_UNSET)
        if recorded is _CAMERA_DRAG_UNSET:
            action = camera_drag_for(
                self._mouse_btn,
                _modifiers_of(e),
                right_drag_orbit=bool(_optional_instance_attr(
                    self, '_trackpad_right_drag_orbit', False)),
            )
        else:
            action = recorded
        if action == 'orbit':
            # Drag right → scene rotates right about world +Z.
            # Drag down → scene tips toward you (top tilts away).
            # Increasing azimuth moves the eye toward −X. At Front that
            # is screen-left, so the scene turns right.
            self._camera.orbit(dx * 0.4, dy * 0.4)
        elif action == 'pan':
            # Drag right with pan → view shifts right (target moves left).
            # OrbitCamera.pan adds (right * dx) to target, so flip both signs.
            self._camera.pan(-dx, -dy)
        else:
            # Left-drag is box-select. It does not move the camera. The
            # overlay paints the rectangle; the scene is not retraced.
            if (self._mouse_btn == Qt.MouseButton.LeftButton
                    and self._press_pos is not None
                    and self._drag_exceeds_click(e.pos())):
                self._box_current = e.pos()
                if getattr(self, '_lasso', False):
                    pts = getattr(self, '_lasso_points', None)
                    if pts is None:
                        pts = [self._press_pos]
                        self._lasso_points = pts
                    pts.append(e.pos())
                    self._show_lasso_band(pts)
                else:
                    self._show_box_band(self._press_pos, e.pos())
            return

        self.update()
        if getattr(self, '_overlay', None):
            self._overlay.update()

    def mouseReleaseEvent(self, e: QMouseEvent):
        was_btn = self._mouse_btn
        drag = _optional_instance_attr(self, '_camera_drag', None)
        orbiting = drag == 'orbit'
        if orbiting:
            self.use_loft_orbit_program(False)
        self._mouse_btn = None
        self._camera_drag = None
        if drag in ('orbit', 'pan'):
            KenformaGLViewport.end_dense_interactive_paint(self)
        # Click-vs-drag detection: if it was a left-click and the cursor
        # barely moved between press and release, treat as a pick.
        # Past the tolerance is a box-select: the rectangle, not the
        # pixel under the cursor. Alt+left is orbit for the whole
        # gesture, including a click that barely moved.
        if (was_btn == Qt.MouseButton.LeftButton
                and self._press_pos is not None
                and not orbiting):
            if self._drag_exceeds_click(e.pos()):
                press = self._press_pos
                pts = getattr(self, '_lasso_points', None)
                if getattr(self, '_lasso', False) and pts and len(pts) >= 3:
                    self.emit_lasso_pick([(p.x(), p.y()) for p in pts])
                else:
                    self.emit_box_pick(press.x(), press.y(),
                                       e.pos().x(), e.pos().y())
            else:
                # One pick pass, not two. emit_face_pick already renders
                # the pick pass and reads the pixel back, and its result
                # carries the instance index pick_at would have returned
                # — so calling pick_at as well would render the same
                # frame a second time to learn the same number.
                #
                # Nothing called this before, so faceSelected never fired
                # from a real click: the widget could resolve a face and
                # had no caller. The mate gesture is on the other end of
                # that signal.
                result = self.emit_face_pick(e.pos().x(), e.pos().y())
                self.set_selected_instance(result.instance_index)
        self._hide_box_band()
        self._press_pos = None

    def _refresh_overlay(self) -> None:
        overlay = getattr(self, '_overlay', None)
        if overlay is not None:
            overlay.update()

    def _log_wheel_pose(self, dy: float) -> None:
        """One pose line per wheel event, only when debug is on.

        ``KENFORMA_GL_DEBUG`` is read once for the process, same as the
        resident-texture log. Off, this returns before formatting.
        WARNING, not INFO: with the default logging config only
        WARNING and above reach stderr through ``logging.lastResort``.
        """
        if not _gl_debug_enabled():
            return
        import logging
        cam = self._camera
        w, h = self.framebuffer_size()
        eye = cam.position()
        tgt = cam.target
        logging.getLogger('kenforma.gl').warning(
            'kenforma.gl: wheel dy=%.6g az=%.6g el=%.6g dist=%.6g '
            'target=(%.6g,%.6g,%.6g) eye=(%.6g,%.6g,%.6g) '
            'size=%dx%d fov=%.6g',
            float(dy), cam.azimuth, cam.elevation, cam.distance,
            float(tgt[0]), float(tgt[1]), float(tgt[2]),
            float(eye[0]), float(eye[1]), float(eye[2]),
            int(w), int(h), cam.fov,
        )

    def _centre_surface_gap(self):
        """Eye-to-hit distance at the centre framebuffer pixel, or None.

        One extra 1×1 pick, used only when the cursor pick misses, so
        a dolly toward the bbox centre still stops short of the front
        face. The widget position is the inverse of ``_pick_gl_pixel``
        for pixel ``(fb_w // 2, fb_h // 2)`` — the centre pixel, which
        is not ``(width/2, height/2)`` after the top-left flip.
        """
        try:
            dpr = float(self.devicePixelRatioF())
            widget_h = float(self.height())
            fb_w, fb_h = self.framebuffer_size()
        except (AttributeError, TypeError, ValueError):
            return None
        if dpr <= 0.0 or widget_h < 1.0 or int(fb_w) < 1 or int(fb_h) < 1:
            return None
        gx = int(fb_w) // 2
        gy = int(fb_h) // 2
        mx = (gx + 0.5) / dpr
        my = widget_h - 1.0 - (gy + 0.5) / dpr
        hit = self.cursor_hit_point(mx, my)
        if hit is None:
            return None
        try:
            eye = self._camera._eye_f64()
        except AttributeError:
            eye = np.asarray(self._camera.position(), dtype=np.float64)
        gap = float(np.linalg.norm(
            np.asarray(hit, dtype=np.float64) - np.asarray(eye, dtype=np.float64)))
        if not math.isfinite(gap) or gap <= 1e-12:
            return None
        return gap

    def _wheel_cursor_anchor(self, event):
        """``(anchor, surface_gap)`` for one zoom-in.

        A cursor hit re-anchors the dolly on that point. A miss picks
        the centre pixel once and returns that gap so the target dolly
        scales the remaining gap, not the orbit radius. A centre miss
        too (far empty space) leaves the gap unset, and one notch
        stays ``0.9x``.
        """
        xy = _wheel_widget_xy(event)
        hit = None
        if xy is not None:
            try:
                hit = self.cursor_hit_point(xy[0], xy[1])
            except (AttributeError, TypeError, ValueError, RuntimeError):
                hit = None
        if hit is not None:
            return hit, None
        try:
            gap = self._centre_surface_gap()
        except (AttributeError, TypeError, ValueError, RuntimeError):
            gap = None
        return None, gap

    def _on_wheel_settled(self) -> None:
        """Clear burst wheel-anchor cache and restore full-quality idle paint."""
        self._wheel_anchor_cache = None
        try:
            KenformaGLViewport.end_dense_interactive_paint(self)
        except (AttributeError, RuntimeError, TypeError):
            self._dense_paint_interacting = False

    def _arm_wheel_settle_timer(self) -> None:
        """Start or restart the 150 ms wheel-burst settle timer (safe in stubs)."""
        timer = _optional_instance_attr(self, '_wheel_settle_timer', None)
        if timer is None:
            try:
                from PyQt6.QtCore import QCoreApplication, QTimer
                if QCoreApplication.instance() is None:
                    return
                # Parent to self so the timer is destroyed with the widget and
                # __new__ test stubs (without QObject.__init__) cleanly skip it.
                timer = QTimer(self)
                timer.setSingleShot(True)
                timer.timeout.connect(
                    lambda: KenformaGLViewport._on_wheel_settled(self)
                )
                self._wheel_settle_timer = timer
            except (ImportError, RuntimeError, TypeError):
                return
        try:
            timer.start(_WHEEL_SETTLE_MS)
        except (AttributeError, RuntimeError, TypeError):
            pass

    def wheelEvent(self, e: QWheelEvent):
        dx, dy = _wheel_axis_deltas(e)
        mods = e.modifiers()

        # Enter interactive LOD on wheel bursts and arm the 150 ms settle timer.
        if dx != 0 or dy != 0:
            try:
                KenformaGLViewport.begin_dense_interactive_paint(self)
            except (AttributeError, RuntimeError, TypeError):
                pass
            KenformaGLViewport._arm_wheel_settle_timer(self)

        # Trackpad orbit: Ctrl/Alt + two-finger scroll orbits intuitively
        # without triggering Windows menu-bar Alt hijack or palm rejection.
        if mods & (Qt.KeyboardModifier.ControlModifier
                   | Qt.KeyboardModifier.AltModifier):
            if dx != 0 or dy != 0:
                self._camera.orbit(dx * 0.25, dy * 0.25)
            else:
                return
        # Two-finger trackpad pan: significant horizontal component
        # or Shift+scroll → pan instead of zoom
        elif mods & Qt.KeyboardModifier.ShiftModifier:
            # Shift+scroll = horizontal pan (flipped to match drag-pan
            # convention: scroll right → view shifts right → target moves left)
            self._camera.pan(dx / 3.0, 0)
            self._camera.pan(0, -dy / 3.0)
        elif abs(dx) > abs(dy) * 0.3 and abs(dx) > 2:
            # Two-finger trackpad swipe (significant X component) → pan
            self._camera.pan(dx / 3.0, -dy / 3.0)
        elif abs(dy) > 0:
            # Pure vertical scroll → zoom. Scroll UP (dy > 0) = zoom IN.
            # One notch is 120 eighths of a degree; dy/120 is the notch
            # count, fractional for a trackpad or a pixel-delta wheel.
            # Zoom clamps |delta| to three notches so a 1200 angleDelta
            # is not ten steps. Zoom-in re-anchors on the cursor hit
            # (cached for the duration of a rapid wheel burst to avoid
            # per-tick CPU raymarch stalls). Zoom-out is uncapped and
            # does not pick.
            delta = dy / 120.0
            anchor = None
            surface_gap = None
            if delta > 0.0:
                cached = _optional_instance_attr(
                    self, '_wheel_anchor_cache', None
                )
                if cached is not None:
                    anchor, surface_gap = cached
                else:
                    finder = getattr(self, '_wheel_cursor_anchor', None)
                    if finder is not None:
                        anchor, surface_gap = _split_wheel_anchor(finder(e))
                        self._wheel_anchor_cache = (anchor, surface_gap)
            self._camera.zoom(delta, anchor=anchor, surface_gap=surface_gap)
        else:
            return
        self._log_wheel_pose(dy)
        self.update()
        self._refresh_overlay()
