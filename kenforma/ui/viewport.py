"""
kenforma.ui.viewport
====================
KenformaViewport — part viewer.

Round 1 (current)
-----------------
Embeds SketchPreviewWidget — a QPainter 2D canvas that renders the
solved sketch entities from the last run: points, lines, arcs, circles,
and parametric/explicit curves. Supports pan (drag), zoom (scroll),
fit (right-click).

Shows a tab bar when the part has multiple sketches, so you can
switch between profiles.

Round 2 (GPU backend)
---------------------
Replace SketchPreviewWidget with a QOpenGLWidget that sphere-traces
the full SDF at 60fps. The tab bar can then switch between:
    3D View   ← SDF raymarcher
    Sketch N  ← 2D QPainter preview (kept for quick reference)
"""

from __future__ import annotations

import inspect
import logging
import math
import weakref
from typing import Optional, TYPE_CHECKING

# Omitted on purpose, distinct from an explicit None. A same-assembly
# reload that leaves these out keeps the last solve and clash report.
_OMITTED = object()

try:
    from PyQt6.QtWidgets import (
        QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
        QTabBar, QStackedWidget, QSizePolicy, QSplitter,
    )
    from PyQt6.QtCore import QEvent, QSize, Qt, pyqtSignal
    from PyQt6.QtGui import QColor, QPalette, QFont
except ImportError:
    raise ImportError("PyQt6 required — pip install PyQt6")

if TYPE_CHECKING:
    from kenforma.part import Part
    from kenforma.sketch import Sketch

from kenforma.ui.viewcube import NAMED_VIEW_ANIMATION_MS, named_view_ref_ms


#: Pixels a gizmo drag must cover before it counts as a drag rather than
#: a click that wobbled. In pixels and not millimetres because it is a
#: property of the hand and the mouse, not of the part: the same wobble
#: is a hundredth of a millimetre on a fitted bracket and a whole one on
#: a fitted engine mount, and neither should rewrite a file.
GIZMO_MIN_DRAG_PX = 3.0

#: Milliseconds the right button must be held still before the radial
#: opens. NX's own number, and the reason the radial moved to this
#: gesture: it is the one gesture in the three-button model that does not
#: collide with view manipulation. Too short and a slow right-click opens
#: the wheel instead of the menu; Andrew is judging the value on the
#: laptop (docs/phase-u2-selection-and-context.md).
RIGHT_HOLD_MS = 250

#: Pixels the pointer may wander between a right press and its release
#: and still count as a click rather than a pan. Pixels, because it is a
#: property of the hand: the same wobble is a millimetre on a fitted
#: bracket and a hundredth on a fitted engine mount.
RIGHT_DEAD_ZONE_PX = 4

def _chrome_header_style(tokens) -> str:
    return f"""
            QWidget#boxSelectHeader {{
                background-color: {tokens['surface']};
                border-bottom: 1px solid {tokens['line']};
            }}
        """


def _chrome_header_label_style(tokens) -> str:
    return f"""
            QLabel {{
                background-color: {tokens['surface']};
                color: {tokens['muted']};
                font-size: 11px;
                font-family: 'JetBrains Mono', monospace;
                padding: 4px 10px;
                border: none;
            }}
        """


def _chrome_tab_style(tokens) -> str:
    return f"""
            QTabBar {{
                background-color: {tokens['surface']};
                border-bottom: 1px solid {tokens['line']};
            }}
            QTabBar::tab {{
                background-color: {tokens['surface']};
                color: {tokens['secondary']};
                font-family: 'JetBrains Mono', monospace;
                font-size: 11px;
                padding: 4px 12px;
                border: none;
                border-right: 1px solid {tokens['line']};
            }}
            QTabBar::tab:selected {{
                color: {tokens['text']};
                border-bottom: 2px solid {tokens['accent']};
            }}
            QTabBar::tab:hover {{
                color: {tokens['hover_fg']};
                background-color: {tokens['hover_bg']};
            }}
        """


def _chrome_empty_style(tokens) -> str:
    return f"""
            QLabel {{
                color: {tokens['empty']};
                font-size: 13px;
                font-family: 'JetBrains Mono', monospace;
            }}
        """


def _chrome_r2_style(tokens) -> str:
    return f"""
            QLabel {{
                color: {tokens['line']};
                font-size: 10px;
                font-family: 'JetBrains Mono', monospace;
                padding: 4px 8px;
                background: transparent;
            }}
        """


def _chrome_hud_style(tokens) -> str:
    return (
        'QLabel#namedFaceHudFloat {'
        f' color: {tokens["hud_fg"]}; background-color: {tokens["hud_bg"]};'
        ' border-radius: 3px;'
        " font-size: 11px; font-family: 'JetBrains Mono', monospace;"
        ' padding: 2px 8px; }'
    )


def _chrome_camera_style(tokens) -> str:
    return (
        'QPushButton#safeCameraHome, QPushButton#safeCameraFit {'
        f' color: {tokens["button_fg"]}; background-color: {tokens["button_bg"]};'
        f' border: 1px solid {tokens["button_border"]}; border-radius: 3px;'
        " font-size: 11px; font-family: 'JetBrains Mono', monospace;"
        ' padding: 2px 8px; margin: 2px 4px; }'
        'QPushButton#safeCameraHome:hover, QPushButton#safeCameraFit:hover {'
        f' color: {tokens["button_hover_fg"]};'
        f' background-color: {tokens["button_hover_bg"]}; }}'
    )


#: Horizontal floor of the 3D pane. The header spans the full pane
#: (above the 268 px feature tree) so SOLID + Home + Fit stay whole.
#: The Box filter row clips when the pane is this narrow; there is
#: no overflow menu. 480 leaves room for a 320 px editor in a 1400 px
#: window (320 + 480 < ~900 leftover after the docks).
_VIEWPORT_MIN_WIDTH = 480
#: Preferred width so a fresh QMainWindow keeps the right dock at
#: ~284 instead of giving it leftover (QA1 A1). Filter row ~560 plus
#: Home / Fit / the SOLID chip.
_VIEWPORT_PREFERRED_WIDTH = 840

#: Longest bbox side the GL loader treats as a solid worth framing.
#: Same floor as ``KenformaGLViewport.MIN_FITTABLE_SPAN_M``.
_FITTABLE_SPAN_M = 1e-5


def _part_has_fittable_solid(part) -> bool:
    """True when ``part.bbox_si`` has a span the GL loader would frame."""
    bbox = getattr(part, 'bbox_si', None)
    if not callable(bbox):
        return False
    try:
        (xmin, ymin, zmin), (xmax, ymax, zmax) = bbox()
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return False
    return max(xmax - xmin, ymax - ymin, zmax - zmin) > _FITTABLE_SPAN_M


def sketch_right_drag_pans(sketch_active: bool) -> bool:
    """The one sketch-versus-normal rebind.

    Right-drag pans in every state, including a sitting sketch. The
    argument is the switch: return ``not sketch_active`` to hand a
    sketch drag to the ring instead.
    """
    # Ruling: right-drag pans. This is the single switch point.
    return True


def right_move_phase(phase: str, dx: float, dy: float, *,
                     sketch_active: bool) -> str:
    """The phase a right-button move leaves, using the real dead zone.

    Inside :data:`RIGHT_DEAD_ZONE_PX` a pending press stays pending, so
    a release is still the context menu and a still hold is still the
    ring. Travel past the dead zone before the hold is ``'panning'``,
    in a sketch and out of one, unless :func:`sketch_right_drag_pans`
    says otherwise. The hold timer is not this function.
    """
    if phase != 'pending':
        return phase
    if (abs(float(dx)) <= RIGHT_DEAD_ZONE_PX
            and abs(float(dy)) <= RIGHT_DEAD_ZONE_PX):
        return 'pending'
    if sketch_active and not sketch_right_drag_pans(sketch_active):
        return 'radial'
    return 'panning'


class _StretchHeaderLabel(QLabel):
    """Part/assembly line that fills leftover chrome, never drives it.

    Hover and clash/solve clauses change the caption. A QLabel's
    default size hint is the text width, so that change grew the
    header row (SOLID / Home / Fit / Box / …) and shoved the 3D
    pane against the right dock. Stretch factor 1 still needs a
    zero-width hint or Qt sums the full caption into the row.
    """

    def sizeHint(self):
        return QSize(0, super().sizeHint().height())

    def minimumSizeHint(self):
        return QSize(0, super().minimumSizeHint().height())


_GL_PLATFORM_SKIP_LOGGED = False


def _new_gl_widget():
    """A ``KenformaGLViewport``, or None when this process cannot host one.

    Offscreen, minimal, vnc, and linuxfb have no RasterGLSurface.
    Constructing ``QOpenGLWidget`` there prints "QOpenGLWidget is not
    supported on this platform" and, on Windows, showing it can
    segfault (exit -11). The sketch fallback is the view on those
    platforms. xcb, windows, wayland, and cocoa construct the real widget.
    """
    global _GL_PLATFORM_SKIP_LOGGED
    from kenforma.ui.gl import platform_supports_opengl_widget
    from kenforma.ui.gl_viewport import KenformaGLViewport, _GL_AVAILABLE

    if not _GL_AVAILABLE or not platform_supports_opengl_widget():
        if _GL_AVAILABLE and not _GL_PLATFORM_SKIP_LOGGED:
            _GL_PLATFORM_SKIP_LOGGED = True
            import logging
            logging.getLogger('kenforma.viewport').info(
                "QOpenGLWidget is not used on this Qt platform; "
                "the viewport stays on the sketch fallback.",
            )
        return None
    return KenformaGLViewport()


#: Stable ids for the tabs F, the chip, and the numpad consult.
#: The visible label can be renamed or translated; these do not.
TAB_3D = '3d'
TAB_DRAWING = 'drawing'


def _solid_in_front(result) -> bool:
    """The ray met the solid. See :func:`sketch_plane_command.solid_in_front`."""
    from kenforma.ui.sketch_plane_command import solid_in_front
    return solid_in_front(result)


def _set_sketch_frame_takes_feature(fn) -> bool:
    """True when ``set_sketch_frame`` accepts ``feature=``."""
    try:
        return 'feature' in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False


def _sitting_key(placed, feature=None):
    """Sitting identity: assignment lineno, then plane + origin. Not a name."""
    frame = getattr(placed, 'frame', None)
    origin = tuple(getattr(frame, 'origin', ()) or ()) if frame is not None else ()
    lineno = int(getattr(placed, 'sketch_lineno', 0) or 0)
    if not lineno and feature is not None:
        lineno = int(getattr(feature, 'lineno', 0) or 0)
    return (
        lineno,
        getattr(placed, 'identifier', None),
        getattr(placed, 'kind', None),
        origin,
    )


_LIVE_VIEWPORTS: weakref.WeakSet = weakref.WeakSet()


def _log_dof_teardown_exception(where: str) -> None:
    logging.getLogger('kenforma.viewport').exception(
        'DOF teardown failed (%s)', where)


def _sync_dof_process_finished(proc) -> None:
    """Ask Qt whether the child has exited. Timeout 0: return at once."""
    try:
        proc.waitForFinished(0)
    except RuntimeError:
        pass


def _wait_dof_process_exit(proc, timeout_ms: int) -> None:
    """Wait for a DOF ``QProcess`` to exit without a blocking wait.

    ``waitForFinished(0)`` on each pass lets Qt reap its own child
    (B1 / review 5622883534). Do not ``waitpid`` a Qt-owned pid: that
    can take the exit status before Qt sees it, so ``QProcess`` never
    reaches ``NotRunning``, ``~QProcess`` then blocks up to 30 s, and
    a reused pid could reap an unrelated child (B4 / review
    5623921485). A positive ``waitForFinished`` timeout sleeps the
    bound on the GUI thread — hardware-quick 39879221075's xvfb step
    then hit 15 minutes.
    """
    import time

    deadline = time.monotonic() + max(0, int(timeout_ms)) / 1000.0
    while True:
        _sync_dof_process_finished(proc)
        try:
            if proc.state() == proc.ProcessState.NotRunning:
                return
        except RuntimeError:
            return
        if time.monotonic() >= deadline:
            return
        time.sleep(0.01)


def _mark_live_viewports_dof_dying() -> None:
    """Refuse respawn on every live viewport before teardown waits."""
    try:
        from PyQt6 import sip
    except ImportError:
        sip = None
    for viewport in list(_LIVE_VIEWPORTS):
        try:
            if sip is not None and sip.isdeleted(viewport):
                continue
            viewport._dof_dying = True
        except Exception:
            _log_dof_teardown_exception('mark dying')


def _reap_app_parented_dof_processes() -> None:
    """Kill leftover DOF ``QProcess`` children parented to the app.

    ``QProcess(QApplication)`` outlives a ``deleteLater`` viewport.
    After the wrappers are sip-deleted, the live-viewport walk skips
    them and the children stay Running until something reaps them.
    """
    try:
        from PyQt6.QtCore import QProcess
        from PyQt6.QtWidgets import QApplication
    except ImportError:
        return
    app = QApplication.instance()
    if app is None:
        return
    try:
        children = list(app.findChildren(QProcess))
    except Exception:
        _log_dof_teardown_exception('list app-parented DOF processes')
        return
    for proc in children:
        try:
            env = proc.processEnvironment()
            if env is None or not env.contains('KENFORMA_DOF_PARENT_PID'):
                continue
            if proc.state() != QProcess.ProcessState.NotRunning:
                try:
                    proc.kill()
                except RuntimeError:
                    pass
                _record_dof_wait()
                _wait_dof_process_exit(proc, 2000)
            proc.deleteLater()
        except Exception:
            _log_dof_teardown_exception('reap app-parented DOF process')


def _shutdown_all_viewport_dof() -> None:
    """Kill every pre-spawned DOF child before QApplication teardown."""
    try:
        from PyQt6 import sip
    except ImportError:
        sip = None
    _mark_live_viewports_dof_dying()
    for viewport in list(_LIVE_VIEWPORTS):
        try:
            if sip is not None and sip.isdeleted(viewport):
                continue
            shutdown = getattr(viewport, '_shutdown_dof', None)
            if not callable(shutdown):
                continue
            shutdown()
        except Exception:
            _log_dof_teardown_exception('shutdown viewport DOF')
    _reap_app_parented_dof_processes()


def _hook_dof_app_quit() -> None:
    try:
        from PyQt6.QtWidgets import QApplication
    except ImportError:
        return
    app = QApplication.instance()
    if app is None or getattr(app, '_kenforma_dof_quit_hooked', False):
        return
    app.aboutToQuit.connect(_shutdown_all_viewport_dof)
    app._kenforma_dof_quit_hooked = True


_dof_spawn_count = 0
_dof_wait_count = 0


def dof_process_counts() -> tuple[int, int]:
    """``(spawns, waits)`` since :func:`reset_dof_process_counts`.

    A spawn is one ``QProcess.start`` of the DOF worker. A wait is one
    ``waitForFinished`` on the close / zombie-reap path (not the
    destroy-closer's 100 ms reap, and not an N6 no-wait kill).
    """
    return (_dof_spawn_count, _dof_wait_count)


def reset_dof_process_counts() -> None:
    global _dof_spawn_count, _dof_wait_count
    _dof_spawn_count = 0
    _dof_wait_count = 0


def _record_dof_spawn() -> None:
    global _dof_spawn_count
    _dof_spawn_count += 1


def _record_dof_wait() -> None:
    global _dof_wait_count
    _dof_wait_count += 1


#: Seconds from ``QProcess.start()`` to the ready handshake. A child
#: that never becomes ready is ``DOF failed``, then killed and respawned.
DOF_CHILD_STARTUP_S = 30.0


class KenformaViewport(QWidget):
    """
    Part viewer — 2D sketch preview in Round 1, SDF raymarcher in Round 2.
    """

    feature_tree_rebuild_requested = pyqtSignal()   # suppression/rollback changed
    #: A feature row was clicked in the tree, by name. Forwarded rather
    #: than reached for, so the main window does not have to know when
    #: the tree was built. U1 item 5 is its first consumer; the signal
    #: itself has existed on FeatureTreePanel since the tree did.
    feature_selected               = pyqtSignal(str)
    feature_hovered                = pyqtSignal(str)
    #: Edit dialog for one existing feature (hole, first slice).
    #: Forwarded the same way ``feature_selected`` is: the tree is
    #: built on the first run and the window connects before that.
    feature_edit_requested         = pyqtSignal(str)
    #: Move one existing feature one slot earlier / later in the file.
    #: Forwarded the same way ``feature_edit_requested`` is.
    feature_reorder_requested      = pyqtSignal(str, int)
    #: Rename one feature in the file. ``(old, new, occurrence)``.
    #: Forwarded the same way ``feature_reorder_requested`` is.
    feature_rename_requested       = pyqtSignal(str, str, int)
    #: Suppress / unsuppress the named feature in the part file.
    feature_suppress_requested     = pyqtSignal(str)
    #: Import DXF… into the named sketch. Forwarded the same way
    #: ``feature_edit_requested`` is.
    dxf_import_requested           = pyqtSignal(str)
    #: A tree gesture that only has a status sentence.
    status_requested               = pyqtSignal(str)
    #: A DeCAD mark was clicked or activated on the feature tree.
    #: Forwarded the same way ``feature_selected`` is: the tree is
    #: built on the first run and the window connects before that.
    edit_mark_activated            = pyqtSignal(str)
    #: U1 item 3, the sketch half: a dimension was dragged on one of the
    #: sketch previews. Carries what it measures now, what the drag asks
    #: for, and what to call it — forwarded from every preview this
    #: viewport builds, so the main window connects once rather than
    #: after each run.
    sketch_dimension_resized       = pyqtSignal(float, float, str)
    sketch_dimension_label_moved   = pyqtSignal(object, float, float)
    sketch_dimension_edit_requested = pyqtSignal(int, object)
    # Assembly context menu, forwarded from the AssemblyView that
    # load_assembly builds. The main window owns the editor, so Open has
    # to travel up; transparency travels up so the 3D view can re-render.
    open_instance_requested        = pyqtSignal(object)   # Path
    move_instance_requested        = pyqtSignal(object)
    insert_part_requested          = pyqtSignal()
    insert_new_part_requested      = pyqtSignal()
    subassembly_flexible_requested = pyqtSignal(str)
    triad_commit_requested         = pyqtSignal()
    triad_cancel_requested         = pyqtSignal()
    status_message                 = pyqtSignal(str)

    # Forwarded from the inner KenformaGLViewport. Subscribers (the
    # main window's error panel) listen here so they don't need to know
    # whether the GL widget was created lazily.
    shaderCompileFailed    = pyqtSignal(str)
    shaderCompileSucceeded = pyqtSignal()

    #: A left-drag rubber-band finished on the 3D view. Carries a
    #: :class:`kenforma.ui.box_select.BoxHit`. Forwarded so the window
    #: can subscribe once, whether the GL widget was pre-created or
    #: built on the first run.
    boxSelected            = pyqtSignal(object)

    #: U1 item 4, drawing half. A stroke finished on a reference plane.
    #: Carries a :class:`~kenforma.ui.sketch_draw.SketchStroke`. The
    #: window writes it; this widget only names what was drawn.
    sketchDrawn            = pyqtSignal(object)
    #: Double-click empty space while sitting. Window calls Exit Sketch.
    sketchExitRequested    = pyqtSignal()
    #: Double-click existing sketch text. Window re-opens the Text dialog.
    sketchTextEditRequested = pyqtSignal(object)

    #: Phase B (#2921). An existing endpoint was dragged onto a snap
    #: target. Carries ``(EndpointDrag, skip)``.
    sketchSnapDragged      = pyqtSignal(object)

    #: U1 item 4, constraint half. Selected overlay entities are ready
    #: to write ``sk.horizontal`` / ``sk.vertical`` / ``sk.equal`` /
    #: ``sk.parallel`` / ``sk.perpendicular`` / ``sk.midpoint`` /
    #: ``sk.coincident`` / ``sk.concentric`` / ``sk.symmetric`` /
    #: ``sk.distance``. Carries ``(kind, picks)`` or a
    #: :class:`~kenforma.ui.picking.Refusal`.
    sketchConstrained      = pyqtSignal(object)

    #: Sketch Fillet / Chamfer pick session. Carries ``(kind, picks)``
    #: when a vertex or two meeting lines are ready, or a
    #: :class:`~kenforma.ui.picking.Refusal` when two lines do not meet.
    sketchCornerPicked     = pyqtSignal(object)

    #: Right-click while Fillet / Chamfer is armed. The window returns
    #: to Select, the same as Esc with no pending line.
    sketchCornerCancelled  = pyqtSignal()

    #: U1 item 4, trim/extend/split half. A click on an overlay line
    #: is ready to rewrite that ``sk.line``. Carries
    #: ``(kind, line, uv)`` or a :class:`~kenforma.ui.picking.Refusal`.
    sketchTrimmed          = pyqtSignal(object)

    #: A relation glyph was clicked. Carries the placed chip (lineno
    #: plus entity names). Chunk 1 selects; chunk 2 will delete.
    sketchRelationSelected = pyqtSignal(object)

    #: A right *click* landed on the 3D view — press and release without
    #: leaving the dead zone. Carries the screen point.
    #:
    #: The main window builds the menu, not this widget: the entries are
    #: mate mode, the docks and the selected instance's actions, and all
    #: three live up there. Raised by an event filter on the GL widget
    #: rather than a contextMenuEvent on it, because ``ui/gl/`` is the
    #: GPU seat's directory and this needs no change to it.
    viewport_menu_requested = pyqtSignal(object)      # QPoint, screen coords

    #: The right button was **held still** past :data:`RIGHT_HOLD_MS`.
    #: The radial's gesture, and a different one from the click above —
    #: which is the whole of U2's first step. Carries the screen point.
    viewport_radial_requested = pyqtSignal(object)    # QPoint, screen coords

    #: U1 item 5. A drag across the 3D view while the feature gizmo is
    #: on, as the model **millimetres** it asks to add to the selected
    #: feature's length. Millimetres and not pixels because only this
    #: widget can convert one to the other — it is the only object with
    #: the camera and the widget height — and because everything
    #: downstream of here already speaks model mm, as item 3 does.
    feature_drag_delta = pyqtSignal(float)

    #: First-slice mate triad. A mate row was clicked in the assembly
    #: list, by name. Forwarded the same way ``feature_selected`` is:
    #: the assembly view is built on each run and the window connects
    #: before that.
    mate_selected = pyqtSignal(str)

    #: An instance row was selected in the assembly tree. Forwarded
    #: the same way ``mate_selected`` is: the assembly view is rebuilt
    #: on each run and the window connects before that.
    instance_selected = pyqtSignal(object)

    #: The section plane changed — a new one, a moved one, or None when
    #: it was cleared. Carries a
    #: :class:`kenforma.ui.section_plane.SectionPlane`, so the status bar
    #: can say where the cut is without reaching in here after every
    #: drag. Nothing downstream writes it anywhere: the section is
    #: view-only by Andrew's decision of 2026-09-09.
    section_changed = pyqtSignal(object)          # SectionPlane or None

    #: Mate-mode chrome (bet #2). Done on the mode chip, and hold-M
    #: over the 3D view. The window owns the state machine; this
    #: widget only names the gesture.
    mate_done_requested = pyqtSignal()
    mate_hold_pressed = pyqtSignal()
    mate_hold_released = pyqtSignal()
    #: Gap scrubber (B2). Aim is a world ray ``(origin, direction)``.
    #: Commit fires on Enter / Commit or a drag past the threshold —
    #: a click with no drag must not write. Cancel drops the pair.
    mate_snap_delta = pyqtSignal(float)
    mate_snap_aim = pyqtSignal(object)
    mate_snap_commit = pyqtSignal()
    mate_snap_cancel = pyqtSignal()
    mate_commit_requested = pyqtSignal()

    #: Safe camera pack (bet #4). Home / Fit on the viewport header.
    #: The window owns the status line; this widget names the gesture
    #: and snapshots the load-time pose.
    home_requested = pyqtSignal()
    fit_requested = pyqtSignal()

    #: Named-face HUD (bet #5). Hover resolved a face (or cleared).
    #: Carries a :class:`~kenforma.ui.named_face_hud.FaceHud`.
    hover_face_changed = pyqtSignal(object)
    #: Sketch on plane: a visible origin-plane quad under the pointer.
    #: ``xy`` / ``xz`` / ``yz``. Empty when the pointer left the quads.
    sketch_datum_hovered = pyqtSignal(str)
    #: A click on a visible origin-plane quad while that pick is on.
    sketch_datum_picked = pyqtSignal(str)
    #: A click on a named face while that pick is on. A ``FacePick``.
    #: A part document has no assembly instances, so the GL widget's
    #: ``faceSelected`` does not fire for it; this signal does.
    sketch_face_picked = pyqtSignal(object)
    #: A click while picking that met no face and no origin-plane quad.
    sketch_plane_missed = pyqtSignal()
    #: A datum-plane row in the feature tree. Same keys.
    plane_selected = pyqtSignal(str)

    #: Named-view 90° duration. Tests set this to 0.
    NAMED_VIEW_ANIMATION_MS = NAMED_VIEW_ANIMATION_MS

    def __init__(self, parent=None):
        super().__init__(parent)
        # Hold-M and the numpad views are keyboard gestures on the 3D
        # pane. The GL child is not parented until a part is shown, so
        # it cannot take focus; this widget is the pane the user sees.
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        from kenforma.ui.sketch_dof import DofSession
        self._dof = DofSession()
        self._dof_highlight_name = None
        self._dof_status_sent = None
        self._dof_deliver_timer = None
        self._dof_ready = False
        self._dof_proc = None
        self._dof_proc_busy = False
        self._dof_pending_frame = None
        self._dof_job_mono = None
        self._dof_dying = False
        self._dof_failed_published = False
        _LIVE_VIEWPORTS.add(self)
        self.destroyed.connect(self._shutdown_dof_for_close)
        self.destroyed.connect(self._stop_view_animation_for_teardown)
        self._dof_destroyed_hooked = True
        self._part: Optional['Part'] = None
        # Draft-analysis colour overlay. Armed by
        # :meth:`set_draft_overlay`; None is off. The GL compiler owns
        # the live attribute when a widget exists; offscreen keeps a
        # headless compiler so tests can read ``draft_overlay``.
        self._draft_overlay = None
        self._compiler = None
        # The section in effect, and the drag that moves it. Here rather
        # than only in getattr defaults because a cut is state a reader
        # of this class should find without grepping for it.
        self._section_plane = None
        self._section_drag_mode = False
        self._section_press = None
        # U1 item 4: the picked sketch plane the overlay draws. Held
        # here so load_part / clear can drop it with the run it came
        # from, without the window reaching into ``_overlay``.
        self._sketch_plane = None
        # Edit Sketch pins this FeatureNode. Survives F5 as
        # ``placed.sketch_lineno`` plus a plane check (#3373 / #3235).
        self._sitting_feature = None
        self._sitting_feature_index = None
        self._sitting_gone = None
        self._sketch_draw_mode = False
        self._authoring_chrome = None
        self._mode_chip = None
        self._mode_done = None
        self._mode_cluster = None
        self._mate_snap_mode = False
        self._mate_snap_press = None
        self._mate_snap_press_pos = None
        self._mate_corridors = ()
        self._mode_commit = None
        self._chip_flash_timer = None
        self._home_pose = None
        # False until a solid was actually framed. File → New frames
        # an empty document and does not count. Every later Run of
        # the same document passes keep_camera, part or assembly,
        # rollback included. File → New, Close, and opening a
        # different file clear it via arm_camera_fit.
        self._document_camera_fitted = False
        self._home_btn = None
        self._fit_btn = None
        self._draw_session = None
        self._sketch_tool = 'auto'
        self._sketch_snap = True
        self._snap_lock = None
        self._snap_skip_start = False
        self._snap_skip_end = False
        self._snap_start_target = None
        self._snap_end_target = None
        self._chain_start_target = None
        self._chain_has_start = False
        self._chain_committed = False
        self._keep_draw_session = False
        self._endpoint_drag = None
        self._endpoint_press = None
        self._constraint_kind = None
        self._constraint_session = None
        self._corner_kind = None
        self._corner_session = None
        self._trim_kind = None
        self._trim_preview_memo = None
        self._smart_dimension = False
        # Lead S2. DOF Tab cycling (#2696) is armed only by a chip
        # click. A tool starting, or leaving the sketch, clears it.
        # Under-constrained geometry does not set this. 9c does not
        # register a Tab QShortcut; Tab is not on the shortcut sheet.
        self._dof_tab_cycling = False
        self._dof_remove_callback = None
        self._overlay_entities = ()
        self._selected_overlay = ()
        self._presentation_callouts = ()
        self._presentation_visible = True
        self._mate_distance_marks = ()
        self._mate_distance_visible = True
        self._sketch_relations_visible = True
        self._show_sketch_dimensions = False
        self._selected_relation = None
        self._last_menu_relation = None
        # Eye overrides and uncalled sketches after Exit (#3390).
        # Keyed by the #3378 identity pin; persisted per document.
        self._user_sketch_visibility = {}
        self._visibility_doc_key = None
        self._idle_sketches = ()
        self._idle_sketch_press = None
        self._last_menu_pixel = None
        # The assembly currently shown, kept so a transparency toggle in
        # the tree can re-push alphas to the GL widget. The solve and
        # the clash report travel with that same object: Edit ▸ Undo
        # reloads it and must not rebuild the tree with neither.
        self._assembly = None
        self._assembly_solve_result = None
        self._assembly_clash_report = None
        # Built on the first .kendraw run and kept alive from then on.
        self._drawing_panel = None
        self._view_anim_timer = None
        self._view_anim_name = None
        self._view_anim_start_az = None
        self._view_anim_start_el = None
        self._view_anim_start_up = None
        self._view_anim_end_up = None
        self._view_anim_t0 = None
        self._view_anim_duration_s = None
        self._view_anim_last_az = None
        self._view_anim_last_el = None
        self._setup_ui()

    def _setup_ui(self):
        self.setAutoFillBackground(True)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        pal = self.palette()
        from kenforma.ui.theme import chrome_tokens
        pal.setColor(QPalette.ColorRole.Window, QColor(chrome_tokens()['window']))
        self.setPalette(pal)

        # Header across the full pane, then feature tree | 3D+sketches.
        # The header used to sit only on the 3D stack, so the 268 px
        # tree ate the Box filter and clipped SOLID to "LID" at the
        # 480 floor (QA1 A1 / A2).
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Feature tree panel — created lazily when part is loaded
        self._feature_tree_widget = None
        # Last feature ``focus_feature`` was asked to frame. Tests
        # without a GL widget read this; the camera path writes it too.
        self._focused_feature = None

        # ── Header bar ────────────────────────────────────────────────────────
        # Label + box-select filter. The bar is chrome: Auto / Instances
        # / Faces, so an assembly can face-filter without first
        # selecting an instance. Switching it is not a program edit.
        header_row = QWidget()
        header_row.setObjectName('boxSelectHeader')
        header_row.setStyleSheet(_chrome_header_style(chrome_tokens()))
        header_layout = QHBoxLayout(header_row)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(0)
        self._header = _StretchHeaderLabel('No part loaded')
        self._header.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._header.setMinimumWidth(0)
        self._header.setStyleSheet(_chrome_header_label_style(chrome_tokens()))
        header_layout.addWidget(self._header, 1)
        self._setup_authoring_chrome(header_layout)
        self._setup_face_hud()
        self._setup_camera_pack(header_layout)
        from kenforma.ui.box_filter import BoxSelectFilterBar
        from kenforma.ui.box_select import FILTER_AUTO
        self._box_filter = FILTER_AUTO
        self._select_through = False
        self._lasso = False
        self._box_filter_bar = BoxSelectFilterBar()
        self._box_filter_bar.filterChanged.connect(self.set_box_filter)
        self._box_filter_bar.selectThroughChanged.connect(self.set_select_through)
        self._box_filter_bar.lassoChanged.connect(self.set_lasso)
        header_layout.addWidget(self._box_filter_bar)
        self._header_row = header_row
        outer.addWidget(header_row)

        body = QWidget()
        body.setObjectName('viewportBody')
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)
        self._body_widget = body
        self._body_layout = body_layout

        _content = QWidget()
        layout = QVBoxLayout(_content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        body_layout.addWidget(_content, 1)
        self._content_widget = _content
        outer.addWidget(body, 1)

        # ── Tab bar for multiple sketches ─────────────────────────────────────
        self._tabs = QTabBar()
        self._tabs.setStyleSheet(_chrome_tab_style(chrome_tokens()))
        self._tabs.setVisible(False)
        self._tabs.currentChanged.connect(self._on_tab_changed)
        layout.addWidget(self._tabs)

        # ── Stacked previews ──────────────────────────────────────────────────
        self._stack = QStackedWidget()
        layout.addWidget(self._stack)

        # Empty state page
        self._empty_label = QLabel(
            'No geometry\n\nRun a .kenforma file to preview the sketch here.'
        )
        self._empty_label.setWordWrap(True)
        self._empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_label.setStyleSheet(_chrome_empty_style(chrome_tokens()))
        self._stack.addWidget(self._empty_label)

        # ── Round 2 hint ──────────────────────────────────────────────────────
        self._r2_label = QLabel('[ SDF viewport — Round 2 ]')
        self._r2_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom
        )
        self._r2_label.setStyleSheet(_chrome_r2_style(chrome_tokens()))
        layout.addWidget(self._r2_label)

        # Store sketch previews: name → SketchPreviewWidget
        self._previews: dict = {}

        # Pre-create the GL widget on a platform that can host one.
        # The process-wide format is set before QApplication
        # (configure_opengl_for_application); this only builds the widget.
        self._gl_widget = None
        try:
            from kenforma.ui.gl_viewport import _GL_AVAILABLE
            if _GL_AVAILABLE:
                self._gl_widget = _new_gl_widget()
            if self._gl_widget is not None:
                # Same signal forwarding as _get_or_create_gl (the lazy path).
                # Both code paths need this — the pre-create path runs at
                # __init__, the lazy path runs the first time load_part is called.
                try:
                    self._gl_widget.shaderCompileFailed.connect(
                        self.shaderCompileFailed
                    )
                    self._gl_widget.shaderCompileSucceeded.connect(
                        self.shaderCompileSucceeded
                    )
                    try:
                        self._gl_widget.boxSelected.connect(self.boxSelected)
                    except (AttributeError, RuntimeError):
                        pass
                except (AttributeError, RuntimeError):
                    pass
                self._apply_emphasis_settings(self._gl_widget)
                self._apply_box_filter(self._gl_widget)
                self._watch_for_context_menu(self._gl_widget)
        except (ImportError, OSError, RuntimeError) as _e:
            # ImportError/OSError: GL libraries missing. RuntimeError: Qt OpenGL
            # context creation failed (no display, no GLX, etc.).
            # The viewport falls back to sketch-only mode.
            import logging
            logging.getLogger('kenforma.viewport').warning(
                "GL pre-create failed, will use sketch-only fallback: %s", _e,
            )
        self._setup_viewcube()

    def sizeHint(self):
        """Preferred width includes the full Box filter row.

        The 480 floor is ``minimumSizeHint``. This preferred width
        is what a fresh QMainWindow uses so the right dock stays
        ~284 (QA1 A1).
        """
        return QSize(
            _VIEWPORT_PREFERRED_WIDTH, super().sizeHint().height())

    def minimumSizeHint(self):
        """Chrome must not drive the editor | 3D splitter.

        BoxSelectFilterBar's default hint is ~560 px and the feature
        tree is a fixed 268. QWidget sums those (~1031) and
        QSplitter treats that as this pane's floor, so the code
        editor cannot drag to 320 (#3039). Report the tree plus
        Home / Fit / the mode chip, not the filter bar. Same
        pattern as ``_StretchHeaderLabel``.
        """
        return QSize(_VIEWPORT_MIN_WIDTH, super().minimumSizeHint().height())

    # ── ViewCube (overlay tool; Home stays; Fit keeps the angle) ─────────────

    def _setup_viewcube(self) -> None:
        """Corner cube on the viewport overlay. Off when ``VIEWCUBE_V1`` is off.

        The axis triad is a sibling of that overlay, parented here above
        the 3D stack. It is not in the overlay mask, not a ``ui/gl``
        widget, and it does not take keyboard focus. Both stay hidden
        when ``VIEWCUBE_V1`` is off.
        """
        from kenforma.ui.axis_triad import AxisTriadWidget
        from kenforma.ui.safe_camera import VIEWCUBE_V1
        from kenforma.ui.viewcube import (
            VIEWCUBE_MARGIN_PX, VIEWCUBE_SIZE_PX, ViewCubeWidget,
        )
        from kenforma.ui.viewport_overlay import ViewportOverlay

        overlay = ViewportOverlay(self)
        self._viewport_overlay = overlay
        cube = ViewCubeWidget()
        cube.view_requested.connect(self._on_viewcube_view)
        self._viewcube = cube
        triad = AxisTriadWidget(self, viewport=self)
        triad.hide()
        self._axis_triad = triad
        self._axis_triad_pref = True
        if VIEWCUBE_V1:
            overlay.add_tool(
                cube,
                anchor='top-right',
                width=VIEWCUBE_SIZE_PX,
                height=VIEWCUBE_SIZE_PX,
                margin=VIEWCUBE_MARGIN_PX,
            )
        else:
            cube.setParent(overlay)
            cube.hide()
        stack = getattr(self, '_stack', None)
        if stack is not None:
            stack.installEventFilter(self)
        self._place_viewcube()

    def _place_viewcube(self) -> None:
        """Match the overlay to the 3D stack. Tools lay themselves out."""
        overlay = getattr(self, '_viewport_overlay', None)
        if overlay is None:
            return
        overlay.place_over(getattr(self, '_stack', None))
        self._place_axis_triad()

    def _axis_triad_should_show(self) -> bool:
        from kenforma.ui.safe_camera import VIEWCUBE_V1

        if not VIEWCUBE_V1:
            return False
        if getattr(self, '_axis_triad_session_hidden', False):
            return False
        return bool(getattr(self, '_axis_triad_pref', True))

    def set_axis_triad_visible(self, visible: bool) -> None:
        """User preference. ``VIEWCUBE_V1`` off keeps the triad hidden."""
        self._axis_triad_pref = bool(visible)
        self._place_axis_triad()

    def set_axis_triad_session_hidden(self, hidden: bool) -> None:
        """Sketch-entry hide. Does not write the user preference."""
        self._axis_triad_session_hidden = bool(hidden)
        self._place_axis_triad()

    @property
    def sketch_others_dimmed(self) -> bool:
        return bool(getattr(self, '_sketch_others_dimmed', False))

    @property
    def sketch_solids_ghosted(self) -> bool:
        return bool(getattr(self, '_sketch_solids_ghosted', False))

    def set_sketch_session_display(self, *, dim_others: bool,
                                   ghost_solids: bool) -> None:
        """Dim other sketches and ghost solids while a sketch is sitting.

        Chrome only. Does not push undo.
        """
        self._sketch_others_dimmed = bool(dim_others)
        self._sketch_solids_ghosted = bool(ghost_solids)
        overlay = self._sketch_overlay()
        if overlay is not None:
            overlay._dim_other_sketches = bool(dim_others)
            update = getattr(overlay, 'update', None)
            if callable(update):
                try:
                    update()
                except (AttributeError, RuntimeError, TypeError):
                    pass
        gl = getattr(self, '_gl_widget', None)
        if gl is not None:
            gl._sketch_ghost_solids = bool(ghost_solids)
            paint = getattr(gl, 'update', None)
            if callable(paint):
                try:
                    paint()
                except (AttributeError, RuntimeError, TypeError):
                    pass

    def _place_axis_triad(self) -> None:
        """Park the triad on the cube's lower-left, in logical pixels.

        The square is a sibling of the overlay, in this viewport's
        coordinates, and it is not added to the overlay mask. Qt then
        delivers a press there to the view underneath.
        """
        import math

        from PyQt6.QtCore import QPoint

        from kenforma.ui.axis_triad import triad_rect

        triad = getattr(self, '_axis_triad', None)
        overlay = getattr(self, '_viewport_overlay', None)
        if triad is None or overlay is None:
            return
        if not self._axis_triad_should_show():
            triad.hide()
            return
        host = getattr(self, '_stack', None)
        try:
            host_w = int(host.width()) if host is not None else 0
            host_h = int(host.height()) if host is not None else 0
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return
        if host_w < 8 or host_h < 8:
            triad.hide()
            return
        try:
            dpr = float(overlay.devicePixelRatioF())
        except (AttributeError, RuntimeError, TypeError, ValueError):
            dpr = 1.0
        rect = triad_rect(float(overlay.width()), float(overlay.height()), dpr)
        local_x = math.floor(rect.x)
        local_y = math.floor(rect.y)
        width = max(0, math.floor(rect.x + rect.w) - local_x)
        height = max(0, math.floor(rect.y + rect.h) - local_y)
        if width < 1 or height < 1:
            triad.hide()
            return
        try:
            origin = overlay.mapTo(self, QPoint(0, 0))
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return
        triad.setGeometry(
            int(origin.x()) + local_x,
            int(origin.y()) + local_y,
            width,
            height,
        )
        triad.show()
        triad.raise_()

    def _camera_view_key(self):
        """Pose the cube and triad paint. None when there is no camera."""
        cam = getattr(getattr(self, '_gl_widget', None), '_camera', None)
        if cam is None:
            return None
        target = getattr(cam, 'target', None)
        try:
            tgt = tuple(float(v) for v in target)
        except (TypeError, ValueError):
            tgt = None
        up = getattr(cam, 'view_up', None)
        if up is not None:
            try:
                up = tuple(float(v) for v in up)
            except (TypeError, ValueError):
                up = None
        return (
            float(getattr(cam, 'azimuth', 0.0) or 0.0),
            float(getattr(cam, 'elevation', 0.0) or 0.0),
            float(getattr(cam, 'distance', 0.0) or 0.0),
            tgt,
            up,
        )

    def _refresh_viewcube(self) -> None:
        """Repaint the cube and the triad after a camera change.

        Both read the camera while painting. Nothing polls. A bare
        mouse-move that did not orbit must not repaint them.
        """
        key = self._camera_view_key()
        if key == getattr(self, '_viewcube_camera_key', object()):
            return
        self._viewcube_camera_key = key
        for name in ('_viewcube', '_axis_triad'):
            widget = getattr(self, name, None)
            if widget is None:
                continue
            try:
                widget.update()
            except (AttributeError, RuntimeError):
                pass

    def _on_viewcube_view(self, name: str) -> None:
        self._snap_viewcube(name)

    def _snap_viewcube(self, name: str) -> bool:
        """Write azimuth / elevation only. Distance and target stay.

        Tweens az/el and slarps screen-up from the live
        ``derived_up`` toward the named view's world up. ``view_up``
        is not cleared at start. Finish calls ``apply_named_view``,
        which clears it. A hand-orbit cancel keeps the interpolated
        up and does not claim the named view arrived. Zoom does not
        cancel.
        """
        from kenforma.ui.sketch_normal_to import reduce_motion_requested
        from kenforma.ui.viewcube import (
            NAMED_VIEWS, named_view_angle_deg, named_view_duration_ms,
            named_view_roll_deg, up_vector,
        )

        gl = getattr(self, '_gl_widget', None)
        camera = getattr(gl, '_camera', None) if gl is not None else None
        item = NAMED_VIEWS.get(name)
        if camera is None or item is None:
            return self._apply_named_view_now(name, camera, gl)
        try:
            start_az = float(camera.azimuth)
            start_el = float(camera.elevation)
        except (AttributeError, TypeError, ValueError):
            return self._apply_named_view_now(name, camera, gl)
        end_az = float(item[0])
        end_el = float(item[1])
        ref_ms = named_view_ref_ms(self.NAMED_VIEW_ANIMATION_MS)
        look = named_view_angle_deg(start_az, start_el, end_az, end_el)
        start_up = self._named_view_camera_up(camera, start_az, start_el)
        end_up = up_vector(end_az, end_el)
        duration = named_view_duration_ms(
            look, ref_ms, named_view_roll_deg(start_up, end_up),
        )
        try:
            host = self.window()
        except (AttributeError, RuntimeError):
            host = None
        if (
            duration <= 0.0
            or not self.isVisible()
            or reduce_motion_requested(host)
        ):
            return self._apply_named_view_now(name, camera, gl)
        return self._start_view_animation(
            name, start_az, start_el, duration)

    def _apply_named_view_now(self, name, camera, gl) -> bool:
        from kenforma.ui.viewcube import apply_named_view

        self._cancel_view_animation()
        ok = apply_named_view(camera, name)
        if gl is not None and ok:
            self._named_view_loft_off(gl)
            self._named_view_repaint(gl)
        else:
            self._refresh_viewcube()
        return bool(ok)

    def _named_view_camera(self):
        gl = getattr(self, '_gl_widget', None)
        return getattr(gl, '_camera', None) if gl is not None else None

    def _named_view_loft_off(self, gl) -> None:
        swap = getattr(gl, 'use_loft_orbit_program', None)
        if swap is not None:
            swap(False)

    def _named_view_repaint(self, gl=None) -> None:
        if gl is None:
            gl = getattr(self, '_gl_widget', None)
        if gl is not None:
            try:
                gl.update()
            except (AttributeError, RuntimeError):
                pass
            overlay = getattr(gl, '_overlay', None)
            if overlay is not None:
                try:
                    overlay.update()
                except (AttributeError, RuntimeError):
                    pass
        self._refresh_viewcube()

    def _named_view_camera_up(self, camera, az, el):
        from kenforma.ui.viewcube import up_vector

        derived = getattr(camera, 'derived_up', None)
        if callable(derived):
            try:
                value = derived()
                return (float(value[0]), float(value[1]), float(value[2]))
            except (AttributeError, TypeError, ValueError, IndexError):
                pass
        stored = getattr(camera, 'up', None)
        if stored is None:
            stored = getattr(camera, 'view_up', None)
        if stored is not None:
            try:
                return (float(stored[0]), float(stored[1]), float(stored[2]))
            except (AttributeError, TypeError, ValueError, IndexError):
                pass
        return up_vector(az, el)

    def _view_anim_user_moved(self) -> bool:
        camera = self._named_view_camera()
        if camera is None:
            return True
        try:
            az = float(camera.azimuth)
            el = float(camera.elevation)
        except (AttributeError, TypeError, ValueError):
            return True
        return az != self._view_anim_last_az or el != self._view_anim_last_el

    def _view_anim_record(self, camera) -> None:
        try:
            self._view_anim_last_az = float(camera.azimuth)
            self._view_anim_last_el = float(camera.elevation)
        except (AttributeError, TypeError, ValueError):
            self._view_anim_last_az = None
            self._view_anim_last_el = None

    def _start_view_animation(
            self, name: str, start_az: float, start_el: float,
            duration_ms: float) -> bool:
        import time

        from PyQt6.QtCore import QTimer
        from kenforma.ui.viewcube import NAMED_VIEWS, apply_named_view, up_vector

        self._cancel_view_animation()
        gl = getattr(self, '_gl_widget', None)
        camera = getattr(gl, '_camera', None) if gl is not None else None
        if camera is None:
            return bool(apply_named_view(camera, name))
        item = NAMED_VIEWS.get(name)
        if item is None:
            return bool(apply_named_view(camera, name))
        if gl is not None:
            self._named_view_loft_off(gl)
        self._view_anim_name = name
        self._view_anim_start_az = float(start_az)
        self._view_anim_start_el = float(start_el)
        self._view_anim_start_up = self._named_view_camera_up(
            camera, start_az, start_el)
        self._view_anim_end_up = up_vector(float(item[0]), float(item[1]))
        self._view_anim_duration_s = max(float(duration_ms), 0.0) / 1000.0
        self._view_anim_t0 = time.monotonic()
        self._view_anim_record(camera)
        parent = self._view_anim_timer_parent(gl)
        timer = QTimer(parent)
        timer.setInterval(16)
        timer.timeout.connect(self._tick_view_animation)
        self._view_anim_timer = timer
        self._hook_view_anim_parent_destroyed(parent)
        timer.start()
        return True

    def _view_anim_timer_parent(self, gl):
        """Parent the 16 ms tick to the GL widget when it is live.

        A viewport-parented timer outlived ``deleteLater`` of the GL
        child; parenting to ``_gl_widget`` (else this viewport) dies
        with the surface the tick paints.
        """
        from kenforma.ui.qt_alive import live_qt, qt_alive

        host = live_qt(gl) if gl is not None else None
        if host is not None:
            return host
        return self if qt_alive(self) else None

    def _hook_view_anim_parent_destroyed(self, parent) -> None:
        if parent is None or parent is self:
            return
        try:
            parent.destroyed.connect(
                self._stop_view_animation_for_teardown,
                Qt.ConnectionType.UniqueConnection,
            )
        except (AttributeError, RuntimeError, TypeError):
            pass

    def _view_anim_hosts_live(self) -> bool:
        """False when this viewport or its GL widget is gone or hidden."""
        try:
            from PyQt6 import sip
        except ImportError:
            sip = None
        if sip is not None:
            try:
                if sip.isdeleted(self):
                    return False
            except (TypeError, RuntimeError, ValueError, AttributeError):
                return False
        try:
            if not self.isVisible():
                return False
        except RuntimeError:
            return False
        gl = getattr(self, '_gl_widget', None)
        if gl is None:
            return True
        if sip is not None:
            try:
                if sip.isdeleted(gl):
                    return False
            except (TypeError, RuntimeError, ValueError, AttributeError):
                return False
        return True

    def _teardown_view_anim_camera(self):
        """Camera for a hide/close land, or None when this viewport or GL is dead.

        Gates on ``qt_alive(self)`` and ``live_qt(gl)``. A Python
        ``_camera`` attribute can still be read after ``sip.delete``;
        that is not a live C++ widget (#3568 HIGH).
        """
        from kenforma.ui.qt_alive import live_qt, qt_alive

        try:
            if not qt_alive(self):
                return None
            gl = live_qt(getattr(self, '_gl_widget', None))
            if gl is None:
                return None
            return getattr(gl, '_camera', None)
        except (AttributeError, RuntimeError, TypeError):
            return None

    def _stop_view_animation_for_teardown(self, *_args) -> None:
        """Stop the 16 ms tick. No snap, no repaint.

        Destroyed and tick-guard paths must not touch a dying GL
        widget or viewport (#3568 HIGH). Hide and close land via
        ``_land_view_animation_for_hide_close``.
        """
        try:
            self._cancel_view_animation()
        except (AttributeError, RuntimeError, TypeError):
            pass

    def _land_view_animation_for_hide_close(self) -> None:
        """Jump az/el to the named view, then stop. Hide/close only."""
        try:
            name = getattr(self, '_view_anim_name', None)
            camera = self._teardown_view_anim_camera()
            self._cancel_view_animation()
            if name and camera is not None:
                from kenforma.ui.viewcube import apply_named_view
                apply_named_view(camera, name)
                self._named_view_repaint()
        except (AttributeError, RuntimeError, TypeError):
            try:
                self._cancel_view_animation()
            except (AttributeError, RuntimeError, TypeError):
                pass

    def _tick_view_animation(self) -> None:
        import time

        from kenforma.ui.viewcube import (
            NAMED_VIEWS, named_view_tween, named_view_up_slerp,
            view_direction,
        )

        if not self._view_anim_hosts_live():
            self._stop_view_animation_for_teardown()
            return
        if getattr(self, '_view_anim_name', None) is None:
            return
        if self._view_anim_user_moved():
            self._cancel_view_animation(user=True)
            return
        camera = self._named_view_camera()
        if camera is None:
            self._cancel_view_animation()
            return
        duration = float(self._view_anim_duration_s or 0.0)
        elapsed = time.monotonic() - float(self._view_anim_t0 or 0.0)
        t = 1.0 if duration <= 0.0 else elapsed / duration
        if t >= 1.0:
            self._finish_view_animation()
            return
        item = NAMED_VIEWS.get(self._view_anim_name)
        if item is None:
            self._cancel_view_animation()
            return
        az, el = named_view_tween(
            self._view_anim_start_az, self._view_anim_start_el,
            float(item[0]), float(item[1]), t)
        up = None
        if (
            self._view_anim_start_up is not None
            and self._view_anim_end_up is not None
        ):
            up = named_view_up_slerp(
                self._view_anim_start_up, self._view_anim_end_up, t,
                view_dir=view_direction(az, el),
            )
        try:
            camera.azimuth = az
            camera.elevation = el
            if up is not None and hasattr(camera, 'view_up'):
                camera.view_up = up
        except (AttributeError, TypeError, ValueError):
            self._cancel_view_animation()
            return
        self._view_anim_record(camera)
        self._named_view_repaint()

    def _finish_view_animation(self) -> None:
        from kenforma.ui.viewcube import apply_named_view

        if self._view_anim_user_moved():
            self._cancel_view_animation(user=True)
            return
        name = self._view_anim_name
        camera = self._named_view_camera()
        self._cancel_view_animation()
        apply_named_view(camera, name)
        self._named_view_repaint()

    def _cancel_view_animation(self, *, user: bool = False) -> None:
        running = (
            getattr(self, '_view_anim_timer', None) is not None
            or getattr(self, '_view_anim_name', None) is not None
        )
        timer = getattr(self, '_view_anim_timer', None)
        if timer is not None:
            try:
                timer.stop()
            except (AttributeError, RuntimeError):
                pass
            disconnect = getattr(getattr(timer, 'timeout', None), 'disconnect', None)
            if callable(disconnect):
                try:
                    disconnect()
                except (TypeError, RuntimeError):
                    pass
            try:
                timer.deleteLater()
            except (AttributeError, RuntimeError):
                pass
        self._view_anim_timer = None
        self._view_anim_name = None
        self._view_anim_start_az = None
        self._view_anim_start_el = None
        self._view_anim_start_up = None
        self._view_anim_end_up = None
        self._view_anim_t0 = None
        self._view_anim_duration_s = None
        self._view_anim_last_az = None
        self._view_anim_last_el = None
        if user and running:
            try:
                self.status_message.emit('View snap cancelled')
            except (AttributeError, RuntimeError, TypeError):
                pass

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_viewcube()

    def showEvent(self, event):
        super().showEvent(event)
        self._place_viewcube()

    def hideEvent(self, event):
        self._land_view_animation_for_hide_close()
        super().hideEvent(event)

    def closeEvent(self, event):
        self._land_view_animation_for_hide_close()
        self._shutdown_dof_for_close()
        super().closeEvent(event)

    # ── Authoring-mode chrome (bet #2) ────────────────────────────────────────

    def _setup_authoring_chrome(self, header_layout) -> None:
        """SOLID / SKETCH / MATE chip + Done. Persistent, not a status flash."""
        from kenforma.ui.mate_chrome import (
            CHIP_MIN_WIDTH_FLOOR, COMMIT_LABEL, DONE_LABEL, INDICATOR_SOLID,
            chrome_for,
        )

        self._authoring_chrome = chrome_for()
        cluster = QWidget()
        cluster.setObjectName('authoringModeCluster')
        cluster_layout = QHBoxLayout(cluster)
        cluster_layout.setContentsMargins(0, 0, 0, 0)
        cluster_layout.setSpacing(4)

        chip = QLabel(INDICATOR_SOLID)
        chip.setObjectName('authoringModeChip')
        chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        chip.setSizePolicy(
            QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        chip.setMinimumWidth(CHIP_MIN_WIDTH_FLOOR)
        self._mode_chip = chip
        cluster_layout.addWidget(chip)

        done = QPushButton(DONE_LABEL)
        done.setObjectName('authoringModeDone')
        done.setVisible(False)
        done.setFlat(True)
        done.setCursor(Qt.CursorShape.PointingHandCursor)
        done.clicked.connect(self.mate_done_requested.emit)
        self._mode_done = done
        cluster_layout.addWidget(done)

        commit = QPushButton(COMMIT_LABEL)
        commit.setObjectName('authoringModeCommit')
        commit.setVisible(False)
        commit.setFlat(True)
        commit.setCursor(Qt.CursorShape.PointingHandCursor)
        commit.clicked.connect(self.mate_commit_requested.emit)
        self._mode_commit = commit
        cluster_layout.addWidget(commit)
        self._mode_cluster = cluster
        header_layout.addWidget(cluster)
        self._paint_authoring_chrome(self._authoring_chrome)

    def _setup_face_hud(self) -> None:
        """Hover badge — float only, never in the header row (UX bet #5).

        A QLabel in the header layout that flips visible on hover
        grows SOLID / Home / Fit / Box / Auto / Instances / Faces
        and reflows the 3D pane at a crushed width. The float is
        parented to this viewport and ``move()``d, so it cannot
        change layout geometry.
        """
        from kenforma.ui.named_face_hud import FaceHud, HUD_HINT

        from kenforma.ui.theme import chrome_tokens
        float_style = _chrome_hud_style(chrome_tokens())
        floating = QLabel('', self)
        floating.setObjectName('namedFaceHudFloat')
        floating.setToolTip(HUD_HINT)
        floating.setStyleSheet(float_style)
        floating.setVisible(False)
        floating.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._face_hud_float = floating
        self._face_hud = FaceHud()
        self._last_pick_result = None
        self._last_hover_pos = None
        # GL-local pixel for sketch scale. Face hover writes viewport
        # (widget-parent) coordinates to ``_last_hover_pos`` for the
        # HUD; that field is never the px/m input.
        self._last_gl_hover_pos = None

    @property
    def face_hud(self):
        """Last :class:`~kenforma.ui.named_face_hud.FaceHud` painted."""
        from kenforma.ui.named_face_hud import FaceHud
        return getattr(self, '_face_hud', None) or FaceHud()

    def set_face_hud(self, hud, *, cursor=None) -> None:
        """Paint the floating HUD. Header chrome stays put."""
        from kenforma.ui.named_face_hud import FaceHud, INSERT_HINT, RENAME_HINT

        hud = hud if hud is not None else FaceHud()
        prev = getattr(self, '_face_hud', None)
        prev_cursor = getattr(self, '_last_hover_pos', None)
        same_hud = hud == prev
        if cursor is not None:
            self._last_hover_pos = cursor
        if same_hud and (cursor is None or cursor == prev_cursor):
            return
        self._face_hud = hud
        floating = getattr(self, '_face_hud_float', None)
        text = self._face_hud.badge
        show = self._face_hud.visible and bool(text)
        if floating is None:
            return
        if same_hud:
            if show:
                self._place_face_hud_float(floating)
            return
        floating.setText(text)
        if show:
            hint = INSERT_HINT if self._face_hud.named else RENAME_HINT
            floating.setToolTip(hint)
            self._place_face_hud_float(floating)
            floating.show()
            floating.raise_()
        else:
            floating.hide()

    def _place_face_hud_float(self, floating) -> None:
        """Sit the floating badge near the last hover, or the header."""
        pos = getattr(self, '_last_hover_pos', None)
        try:
            floating.adjustSize()
            if pos is None:
                x, y = 12, 36
            elif hasattr(pos, 'x') and callable(pos.x):
                x, y = int(pos.x()), int(pos.y())
            else:
                x, y = int(pos[0]), int(pos[1])
            floating.move(x + 12, y + 20)
        except (AttributeError, RuntimeError, TypeError, IndexError):
            pass

    def unnamed_face_pick(self):
        """A :class:`~kenforma.ui.picking.FacePick` for the last unnamed hit.

        ``faceSelected`` emits ``None`` when the GPU named the instance
        but not the face. The UI remembers that pick so mate / inspect
        can refuse with guided rename instead of treating it as a miss.
        """
        from kenforma.ui.named_face_hud import pick_is_unnamed
        from kenforma.ui.picking import FacePick

        result = getattr(self, '_last_pick_result', None)
        if not pick_is_unnamed(result):
            return None
        return FacePick(str(result.instance_name), '')

    def _setup_camera_pack(self, header_layout) -> None:
        """Home / Fit — always visible viewport verbs (UX bet #4)."""
        from kenforma.ui.primary_icons import icon_for
        from kenforma.ui.safe_camera import (
            FIT_HINT, HOME_HINT, STEM_FIT, STEM_HOME,
        )

        from kenforma.ui.theme import chrome_tokens
        style = _chrome_camera_style(chrome_tokens())

        home = QPushButton(STEM_HOME)
        home.setObjectName('safeCameraHome')
        home.setToolTip(HOME_HINT)
        home.setFlat(True)
        home.setCursor(Qt.CursorShape.PointingHandCursor)
        home.setIcon(icon_for('home'))
        home.setStyleSheet(style)
        home.setSizePolicy(
            QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        home.clicked.connect(self.home_requested.emit)
        self._home_btn = home
        header_layout.addWidget(home)

        fit = QPushButton(STEM_FIT)
        fit.setObjectName('safeCameraFit')
        fit.setToolTip(FIT_HINT)
        fit.setFlat(True)
        fit.setCursor(Qt.CursorShape.PointingHandCursor)
        fit.setIcon(icon_for('fit'))
        fit.setStyleSheet(style)
        fit.setSizePolicy(
            QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        fit.clicked.connect(self.fit_requested.emit)
        self._fit_btn = fit
        header_layout.addWidget(fit)

    def apply_theme(self, theme=None) -> None:
        """Restyle header, tabs, empty, HUD, camera, and authoring chrome."""
        from kenforma.ui.theme import chrome_tokens

        tokens = chrome_tokens(theme)
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(tokens['window']))
        self.setPalette(pal)
        header_row = getattr(self, '_header_row', None)
        if header_row is not None:
            header_row.setStyleSheet(_chrome_header_style(tokens))
        header = getattr(self, '_header', None)
        if header is not None:
            header.setStyleSheet(_chrome_header_label_style(tokens))
        tabs = getattr(self, '_tabs', None)
        if tabs is not None:
            tabs.setStyleSheet(_chrome_tab_style(tokens))
        empty = getattr(self, '_empty_label', None)
        if empty is not None:
            empty.setStyleSheet(_chrome_empty_style(tokens))
        r2 = getattr(self, '_r2_label', None)
        if r2 is not None:
            r2.setStyleSheet(_chrome_r2_style(tokens))
        hud = getattr(self, '_face_hud_float', None)
        if hud is not None:
            hud.setStyleSheet(_chrome_hud_style(tokens))
        camera_style = _chrome_camera_style(tokens)
        for name in ('_home_btn', '_fit_btn'):
            btn = getattr(self, name, None)
            if btn is not None:
                btn.setStyleSheet(camera_style)
        chrome = getattr(self, '_authoring_chrome', None)
        if chrome is not None:
            self._paint_authoring_chrome(chrome)
        bar = getattr(self, '_box_filter_bar', None)
        apply = getattr(bar, 'apply_theme', None)
        if callable(apply):
            apply(theme)
        for preview in getattr(self, '_previews', {}).values():
            preview_apply = getattr(preview, 'apply_theme', None)
            if callable(preview_apply):
                preview_apply(theme)
            else:
                update = getattr(preview, 'update', None)
                if callable(update):
                    update()

    @property
    def authoring_chrome(self):
        """Last :class:`~kenforma.ui.mate_chrome.AuthoringChrome` applied."""
        return getattr(self, '_authoring_chrome', None)

    def set_authoring_chrome(self, chrome) -> None:
        """Push mode chip, tint, cursor, and Done from a chrome snapshot."""
        self._authoring_chrome = chrome
        self._paint_authoring_chrome(chrome)
        self._apply_authoring_cursor(chrome)
        self._apply_authoring_tint(chrome)

    def _paint_authoring_chrome(self, chrome) -> None:
        chip = getattr(self, '_mode_chip', None)
        done = getattr(self, '_mode_done', None)
        if chip is None:
            return
        from kenforma.ui.mate_chrome import (
            DONE_LABEL, INDICATOR_MATE, INDICATOR_SKETCH, SKETCH_DONE_LABEL,
            TINT_MATE, TINT_SKETCH, mode_chip_stylesheet, viewport_indicator,
        )
        from kenforma.ui.mode_chip import size_mode_chip

        from kenforma.ui.theme import chrome_tokens
        tokens = chrome_tokens()
        tint = chrome.tint or tokens['muted']
        if chrome.indicator == INDICATOR_MATE:
            fg, bg, border = tokens['hud_fg'], TINT_MATE, TINT_MATE
        elif chrome.indicator == INDICATOR_SKETCH:
            fg, bg, border = tokens['hud_fg'], TINT_SKETCH, TINT_SKETCH
        else:
            fg, bg, border = (
                tokens['chip_fg'], tokens['chip_bg'], tokens['chip_border'])
        chip.setText(viewport_indicator(
            chrome, drawing_tab=self.drawing_tab_active()))
        chip.setToolTip(chrome.banner or chrome.mode)
        # Stylesheet first so fontMetrics sees 11px bold mono / fallback.
        chip.setStyleSheet(mode_chip_stylesheet(fg, bg, border))
        size_mode_chip(chip)
        if done is not None:
            done.setVisible(bool(chrome.done_visible))
            done.setText(
                SKETCH_DONE_LABEL
                if chrome.indicator == INDICATOR_SKETCH else DONE_LABEL)
            done.setToolTip(chrome.banner)
            min_px = int(getattr(chrome, 'done_min_px', 0) or 0)
            if min_px:
                done.setMinimumHeight(min_px)
                hint = done.sizeHint().width()
                done.setMinimumWidth(max(min_px, int(hint) if hint > 0 else min_px))
            else:
                done.setMinimumSize(0, 0)
            done.setStyleSheet(
                'QPushButton#authoringModeDone {'
                f' color: {tint}; background: transparent;'
                f' border: 1px solid {tint}; border-radius: 3px;'
                " font-size: 11px; font-family: 'JetBrains Mono', monospace;"
                ' padding: 2px 8px; margin: 2px 6px 2px 0; }'
                'QPushButton#authoringModeDone:hover {'
                f' color: {tokens["button_hover_fg"]};'
                f' background-color: {tokens["button_hover_bg"]}; }}'
            )
        commit = getattr(self, '_mode_commit', None)
        if commit is not None:
            show_commit = bool(getattr(chrome, 'commit_visible', False))
            commit.setVisible(show_commit)
            commit.setToolTip(chrome.banner)
            commit_px = int(getattr(chrome, 'commit_min_px', 0) or 0)
            if commit_px:
                commit.setMinimumHeight(commit_px)
                hint = commit.sizeHint().width()
                commit.setMinimumWidth(max(
                    commit_px, int(hint) if hint > 0 else commit_px))
            else:
                commit.setMinimumSize(0, 0)
            commit.setStyleSheet(
                'QPushButton#authoringModeCommit {'
                f' color: {tokens["hud_fg"]}; background-color: {tint};'
                f' border: 1px solid {tint}; border-radius: 3px;'
                " font-size: 11px; font-family: 'JetBrains Mono', monospace;"
                ' padding: 2px 8px; margin: 2px 6px 2px 0; }'
                'QPushButton#authoringModeCommit:hover {'
                f' color: {tokens["button_hover_fg"]};'
                f' background-color: {tokens["button_hover_bg"]}; }}'
            )
        cluster = getattr(self, '_mode_cluster', None)
        if cluster is not None:
            from kenforma.ui.mate_chrome import CLUSTER_LEFT_PX
            left = CLUSTER_LEFT_PX if getattr(chrome, 'cluster_left', False) else 0
            try:
                cluster.layout().setContentsMargins(left, 0, 12 if left else 0, 0)
            except (AttributeError, RuntimeError):     # pragma: no cover
                pass

    def _apply_authoring_cursor(self, chrome) -> None:
        from kenforma.ui.mate_chrome import CURSOR_MATE, CURSOR_SKETCH

        if chrome.cursor == CURSOR_MATE:
            shape = Qt.CursorShape.PointingHandCursor
        elif chrome.cursor == CURSOR_SKETCH:
            shape = Qt.CursorShape.CrossCursor
        else:
            shape = Qt.CursorShape.ArrowCursor
        try:
            self.setCursor(shape)
        except (AttributeError, RuntimeError):     # pragma: no cover
            pass
        gl = getattr(self, '_gl_widget', None)
        if gl is None:
            return
        try:
            gl.setCursor(shape)
        except (AttributeError, RuntimeError):     # pragma: no cover
            pass

    def _apply_authoring_tint(self, chrome) -> None:
        """A frame tint around the 3D stack — not a quiet shader wash."""
        from kenforma.ui.mate_chrome import TINT_NONE

        frame = getattr(self, '_content_widget', None)
        if frame is None:
            return
        tint = chrome.tint or TINT_NONE
        try:
            if tint:
                frame.setStyleSheet(
                    f'QWidget {{ border: 2px solid {tint}; }}')
            else:
                frame.setStyleSheet('')
        except (AttributeError, RuntimeError):     # pragma: no cover
            pass

    def flash_mode_chip(self) -> None:
        """Viewport-focus affordance: pulse the chip, then restore chrome."""
        from PyQt6.QtCore import QTimer
        from kenforma.ui.mate_chrome import INDICATOR_MATE, TINT_MATE

        chip = getattr(self, '_mode_chip', None)
        if chip is None:
            return
        from kenforma.ui.theme import chrome_tokens
        tokens = chrome_tokens()
        chip.setStyleSheet(
            f'QLabel#authoringModeChip {{'
            f' color: {tokens["hud_fg"]}; background-color: {TINT_MATE};'
            f' border: 2px solid {tokens["hud_bg"]}; border-radius: 3px;'
            f" font-size: 11px; font-weight: bold;"
            f" font-family: 'JetBrains Mono', monospace;"
            f' padding: 2px 8px; margin: 2px 6px; }}'
        )
        if chip.text() != INDICATOR_MATE:
            chip.setText(INDICATOR_MATE)
        timer = getattr(self, '_chip_flash_timer', None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._restore_flashed_chip)
            self._chip_flash_timer = timer
        timer.start(180)

    def _restore_flashed_chip(self) -> None:
        chrome = getattr(self, '_authoring_chrome', None)
        if chrome is not None:
            self._paint_authoring_chrome(chrome)

    @property
    def mate_snap_mode(self) -> bool:
        return bool(getattr(self, '_mate_snap_mode', False))

    def set_mate_snap_mode(self, on: bool) -> None:
        """Own the left-drag while the gap scrubber is up."""
        self._mate_snap_mode = bool(on)
        if not self._mate_snap_mode:
            self._mate_snap_press = None
            self._mate_snap_press_pos = None

    def mate_corridors(self) -> tuple:
        return tuple(getattr(self, '_mate_corridors', ()) or ())

    def set_mate_corridors(self, corridors) -> None:
        """Axis / face / ghost guides the overlay paints. Empty clears."""
        self._mate_corridors = tuple(corridors or ())
        overlay = self._sketch_overlay()
        setter = getattr(overlay, 'set_mate_corridors', None)
        if callable(setter):
            setter(self._mate_corridors)

    def _mate_pointer_ray(self, event):
        """World ``(origin, direction)`` under the pointer, or None.

        Uses the same Qt→GL flip as sketch drawing. Missing camera or
        widget size is a refuse — screen-Y is not a stand-in axis.
        """
        gl = getattr(self, '_gl_widget', None)
        camera = getattr(gl, '_camera', None)
        if gl is None or camera is None:
            return None
        try:
            from kenforma.ui.sketch_draw import qt_pixel_ray
            pos = event.position()
            cam_pos = camera.position()
            cam_target = camera.target
            fov = float(camera.fov)
            width, height = float(gl.width()), float(gl.height())
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return None
        return qt_pixel_ray(pos.x(), pos.y(), width, height,
                            cam_pos, cam_target, fov)

    def _emit_mate_aim(self, event) -> bool:
        """Push a world ray onto the scrubber. False when there is no ray."""
        ray = self._mate_pointer_ray(event)
        if ray is None:
            return False
        origin, direction = ray
        try:
            payload = (
                (float(origin[0]), float(origin[1]), float(origin[2])),
                (float(direction[0]), float(direction[1]), float(direction[2])),
            )
        except (TypeError, ValueError, IndexError):
            return False
        self.mate_snap_aim.emit(payload)
        return True

    def _mate_snap_event(self, event) -> bool:
        """Press / drag / release while the gap scrubber owns the left button.

        A click that never clears the threshold does not write. Hover
        still aims so the live gap tracks the pointer; the camera keeps
        the move when the button is up.
        """
        from kenforma.ui.mate_snap import drag_past_commit_threshold

        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress:
            if event.button() == Qt.MouseButton.RightButton:
                self._mate_snap_press = None
                self._mate_snap_press_pos = None
                self.mate_snap_cancel.emit()
                return True
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            self._mate_snap_press = event.position()
            self._mate_snap_press_pos = event.position()
            self._emit_mate_aim(event)
            return True
        if kind == QEvent.Type.MouseMove:
            self._emit_mate_aim(event)
            start = getattr(self, '_mate_snap_press', None)
            return start is not None
        if kind == QEvent.Type.MouseButtonRelease:
            start = getattr(self, '_mate_snap_press', None)
            self._mate_snap_press = None
            self._mate_snap_press_pos = None
            if start is None or event.button() != Qt.MouseButton.LeftButton:
                return False
            self._emit_mate_aim(event)
            now = event.position()
            if drag_past_commit_threshold(now.x() - start.x(),
                                          now.y() - start.y()):
                self.mate_snap_commit.emit()
            return True
        return False

    # ── Safe camera pack (bet #4) ─────────────────────────────────────────────

    @property
    def home_pose(self):
        """Load-time :class:`~kenforma.ui.safe_camera.CameraPose`, or None."""
        return getattr(self, '_home_pose', None)

    def remember_home_pose(self) -> bool:
        """Snapshot the GL camera after a successful load."""
        from kenforma.ui.safe_camera import read_pose

        pose = read_pose(getattr(getattr(self, '_gl_widget', None),
                                 '_camera', None))
        self._home_pose = pose
        return pose is not None

    def clear_home_pose(self) -> None:
        self._home_pose = None

    @property
    def document_camera_fitted(self) -> bool:
        """True after this document's first successful camera fit."""
        return bool(getattr(self, '_document_camera_fitted', False))

    def arm_camera_fit(self) -> None:
        """The next part upload is a first load and may frame the camera.

        File → New, Close, and opening a different document call this.
        A re-run or rollback of the document already on screen does not.
        """
        self._document_camera_fitted = False

    def go_home(self) -> bool:
        """Restore the load-time pose, or default isometric + fit.

        Calls existing camera fields and ``fit_scene`` — no rewrite of
        ``ui/gl/``. Returns whether a framing landed.
        """
        from kenforma.ui.safe_camera import (
            apply_default_orientation, write_pose,
        )

        gl = getattr(self, '_gl_widget', None)
        if gl is None:
            return False
        camera = getattr(gl, '_camera', None)
        pose = self.home_pose
        if pose is not None:
            ok = write_pose(camera, pose)
        else:
            apply_default_orientation(camera)
            ok = False
            if hasattr(gl, 'fit_scene'):
                try:
                    ok = bool(gl.fit_scene())
                except (AttributeError, RuntimeError, ValueError):
                    ok = False
        if ok:
            try:
                gl.update()
            except (AttributeError, RuntimeError):
                pass
        self._refresh_viewcube()
        return bool(ok)

    def fit_view(self, bounds=None) -> bool:
        """Re-frame distance and target. Azimuth and elevation stay.

        Same contract as ``fit_scene`` and ``FIT_HINT``: orbit stays,
        only the framing changes. A fit that also writes the angle is
        put back. Home's own ``fit_scene`` is not this path.
        """
        from kenforma.ui.safe_camera import read_orientation, restore_orientation

        gl = getattr(self, '_gl_widget', None)
        if gl is None:
            return False
        camera = getattr(gl, '_camera', None)
        saved = read_orientation(camera)
        ok = False
        if bounds is not None and hasattr(gl, 'fit_bounds'):
            try:
                ok = bool(gl.fit_bounds(*bounds))
            except (AttributeError, RuntimeError, TypeError, ValueError):
                ok = False
        if not ok and hasattr(gl, 'fit_scene'):
            try:
                ok = bool(gl.fit_scene())
            except (AttributeError, RuntimeError, ValueError):
                ok = False
        restore_orientation(camera, saved)
        self._refresh_viewcube()
        if ok:
            try:
                gl.update()
            except (AttributeError, RuntimeError):
                pass
        return ok

    def current_camera_pose(self):
        from kenforma.ui.safe_camera import read_pose

        return read_pose(getattr(getattr(self, '_gl_widget', None),
                                 '_camera', None))

    # ── Right-click on the 3D view ────────────────────────────────────────────

    def _watch_for_context_menu(self, widget) -> None:
        """Have ``widget`` send its right-button gestures here.

        An event filter rather than a ``contextMenuEvent`` override: the
        GL widget is ``kenforma/ui/gl/viewport.py``, which belongs to the
        GPU seat, and a filter installed from this side needs no change
        to their file. Idempotent — both the eager and the lazy GL
        creation paths call it.

        **``PreventContextMenu``, not ``DefaultContextMenu``.** Qt sends
        its own ``ContextMenu`` event on the right *press*, and that is
        half of the defect Andrew reported: the menu opened while the
        same press was already panning. The right button is now read from
        the mouse events themselves, where press, hold and drag can be
        told apart, so Qt's own event is turned off rather than raced
        with.
        """
        if widget is None:
            return
        try:
            widget.installEventFilter(self)
            widget.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
            widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        except (AttributeError, RuntimeError):     # pragma: no cover
            pass
        self._watch_for_hover(widget)

    # ── U2 step 2: hover pre-selection ────────────────────────────────────────
    #
    # SolidWorks calls it dynamic highlight, NX calls it preselection: the
    # face under the cursor lights faintly before any click, so the user
    # aims with the picture rather than with a guess. It is the third of
    # the design note's emphasis levels and the only one driven by a
    # gesture that is not a gesture.
    #
    # **Hover never selects.** That is the GPU seat's whole reason for
    # `set_hover_face` existing beside `set_highlight_face`, which selects
    # the instance first; a cursor crossing a part must not select it.
    #
    # The rate limit is `HoverThrottle` and the reasoning is in its
    # module. The short version: `pick_face_at` renders a pick pass and
    # reads a pixel back — 1.53 ms on the starfighter, measured in #340 —
    # and mouse-move arrives far faster than frames do, so at most one
    # pick per *presented frame*, which is what `frameSwapped` reports.
    # A timer would have to guess the frame rate; the frame does not.

    def _watch_for_hover(self, widget) -> None:
        """Mouse tracking on, and a pick budget tied to the frame rate.

        Both from this side, like the event filter above: the GL widget
        is the GPU seat's file and hover is a UI policy.

        ``setMouseTracking(True)`` is what makes a move with **no button
        held** arrive at all — without it Qt only reports moves during a
        drag, which is every gesture except the one this is for.

        Idempotent, because the two GL creation paths both reach it, and
        a second `connect` on the same signal would pick twice per frame.
        """
        if widget is None or getattr(self, '_hover_watched', None) is widget:
            return
        try:
            widget.setMouseTracking(True)
        except (AttributeError, RuntimeError):     # pragma: no cover
            pass
        try:
            widget.frameSwapped.connect(self._on_frame_presented)
        except (AttributeError, RuntimeError):
            # No such signal on a stub or a build without QOpenGLWidget.
            # Hover still works — the throttle simply stays armed, which
            # degrades to one pick per move rather than none.
            pass
        self._hover_watched = widget
        self._remember_gl_pick(widget)

    def _remember_gl_pick(self, widget) -> None:
        """Remember the last ``pick_face_at`` / ``pick_edge_at`` result.

        ``faceSelected`` drops an unnamed hit (``None``). Wrapping the
        existing pick APIs — not rewriting ``ui/gl/`` — lets mate and
        the HUD see that the click hit an instance with no name.
        """
        if widget is None or getattr(widget, '_named_face_hud_pick', False):
            return
        for name in ('pick_face_at', 'pick_edge_at'):
            fn = getattr(widget, name, None)
            if not callable(fn):
                continue

            def wrap(fn=fn):
                def wrapped(*args, **kwargs):
                    result = fn(*args, **kwargs)
                    self._last_pick_result = result
                    return result
                return wrapped

            setattr(widget, name, wrap())
        widget._named_face_hud_pick = True

    def _pick_menu_target(self, pos) -> None:
        """Resolve what a right-click was aimed at, for the menu.

        Stored rather than emitted with the signal: the signal is a
        ``QPoint`` and three files already listen to that shape, and a
        second value the window can ask for costs nothing next to
        changing a signature every consumer would follow.

        The pick is not throttled — this is one click, not mouse-move,
        and the hover budget exists for a gesture that arrives hundreds
        of times a second. Prefers ``pick_edge_at`` so a click on a
        solid edge becomes an Edge target; a widget older than that
        method still uses ``pick_face_at``. None on any failure, which
        the window reads as empty space: a menu that came up with the
        view-wide entries is a worse outcome than a menu, and a
        right-click may not raise.
        """
        self._last_menu_pick = None
        self._last_menu_overlay = None
        self._last_menu_uv = None
        self._last_menu_dimension = None
        self._last_menu_relation = None
        self._last_menu_idle_sketch = None
        try:
            self._last_menu_pixel = (float(pos.x()), float(pos.y()))
        except (AttributeError, TypeError, ValueError):
            self._last_menu_pixel = None
        if (self._last_menu_pixel is not None
                and getattr(self, '_sketch_plane', None) is None):
            self._last_menu_idle_sketch = self.pick_idle_sketch(
                self._last_menu_pixel[0], self._last_menu_pixel[1])
        gl = getattr(self, '_gl_widget', None)
        if gl is None or pos is None:
            return
        picker = getattr(gl, 'pick_edge_at', None)
        if not callable(picker):
            picker = getattr(gl, 'pick_face_at', None)
        if picker is None:
            self._remember_menu_overlay(pos)
            return
        try:
            self._last_menu_pick = picker(pos.x(), pos.y())
        except (AttributeError, RuntimeError, ValueError):
            self._last_menu_pick = None
        self._remember_menu_overlay(pos)

    def _remember_menu_overlay(self, pos) -> None:
        """The sketch entity under a right-click, or None.

        A line, arc, circle, or point in the overlay. Empty canvas
        stays None so the sketch-tool menu can show. Cleared at the
        start of every pick, including a click with no sketch up.
        """
        self._last_menu_overlay = None
        self._last_menu_uv = None
        self._last_menu_hit_kind = ''
        self._last_menu_relation = None
        if getattr(self, '_sketch_plane', None) is None or pos is None:
            return

        class _At:
            def position(self):
                return pos

        if self.sketch_relations_visible():
            hit = self._relation_hit(_At())
            if hit is not None:
                self._last_menu_relation = hit
                self.set_selected_relation(hit)
                return
        uv = self._uv_at_event(_At())
        self._last_menu_uv = uv
        self._last_menu_hit_kind = ''
        if uv is None:
            return
        from kenforma.ui.sketch_constraint import (
            OverlayCircle, OverlayLine, OverlayPoint,
        )
        from kenforma.ui.sketch_entity_feedback import entity_hover_at

        hover = entity_hover_at(
            uv, self.overlay_entities,
            px_per_m=self._sketch_px_per_m(uv, pos))
        entity = getattr(hover, 'entity', None) if hover is not None else None
        if isinstance(entity, (OverlayLine, OverlayPoint, OverlayCircle)):
            from kenforma.ui.sketch_click import construction_alias
            self._last_menu_overlay = construction_alias(
                entity, self.overlay_entities)
            self._last_menu_hit_kind = str(getattr(hover, 'kind', '') or '')

    @property
    def last_menu_overlay(self):
        """The sketch entity the last right-click hit, or None."""
        return getattr(self, '_last_menu_overlay', None)

    @property
    def last_menu_relation(self):
        """The relation chip the last right-click hit, or None."""
        return getattr(self, '_last_menu_relation', None)

    @property
    def selected_relation(self):
        """The relation currently selected in Select, or None."""
        return getattr(self, '_selected_relation', None)

    def set_selected_relation(self, hit) -> None:
        """Select one relation chip, or several. Empty / None clears."""
        if isinstance(hit, (list, tuple)):
            hits = tuple(item for item in hit if item is not None)
            primary = hits[0] if hits else None
        else:
            hits = (hit,) if hit is not None else ()
            primary = hit
        if primary is not None:
            self._selected_overlay = ()
            self._sync_overlay_selection()
        self._selected_relation = primary
        overlay = self._sketch_overlay()
        setter = getattr(overlay, 'set_relation_selected', None)
        if callable(setter):
            setter(hits if len(hits) > 1 else primary)

    def clear_relation_selection(self) -> bool:
        """Drop the selected relation. True when there was one."""
        had = getattr(self, '_selected_relation', None) is not None
        self._selected_relation = None
        self._last_menu_relation = None
        overlay = self._sketch_overlay()
        setter = getattr(overlay, 'set_relation_selected', None)
        if callable(setter):
            setter(None)
        return had

    @property
    def last_menu_hit_kind(self):
        """Mark or curve kind of the last right-click, or ''."""
        return str(getattr(self, '_last_menu_hit_kind', '') or '')

    @property
    def entity_hover(self):
        """The sitting-sketch hover under the pointer, or None."""
        return getattr(self, '_entity_hover', None)

    def apply_trim_preview_uv(self, uv):
        """Paint the span Trim or Extend would edit at ``uv``. None clears."""
        from kenforma.ui.sketch_trim import KIND_EXTEND, KIND_TRIM
        from kenforma.ui.sketch_trim_preview import PreviewMemo, preview_at

        kind = self.trim_kind
        if kind not in (KIND_TRIM, KIND_EXTEND):
            self._set_trim_preview(None)
            return None
        memo = getattr(self, '_trim_preview_memo', None)
        if memo is None:
            memo = PreviewMemo()
            self._trim_preview_memo = memo
        preview = preview_at(
            kind, uv, self.overlay_entities, memo=memo,
            source=getattr(self, '_overlay_source', None),
            placed=getattr(self, 'sketch_plane', None))
        self._set_trim_preview(preview)
        return preview

    def _apply_trim_stroke_preview(self, samples) -> None:
        from kenforma.ui.sketch_trim_preview import preview_stroke

        self._set_trim_preview(preview_stroke(
            samples, self.overlay_entities,
            source=getattr(self, '_overlay_source', None),
            placed=getattr(self, 'sketch_plane', None)))

    def _disarm_trim(self) -> None:
        """Drop the trim kind, a pending stroke, and the hover preview."""
        self._trim_kind = None
        self._circle_split = None
        self._trim_press = None
        self._trim_samples = []
        self._set_trim_preview(None)
        self._set_snap_lock(None)

    def _set_trim_preview(self, preview) -> None:
        if preview is None:
            memo = getattr(self, '_trim_preview_memo', None)
            if memo is not None:
                memo.clear()
        overlay = self._sketch_overlay()
        setter = getattr(overlay, 'set_trim_preview', None)
        if callable(setter):
            try:
                setter(preview)
            except (AttributeError, RuntimeError, TypeError):
                pass

    def apply_entity_hover_uv(self, uv, *, px_per_m=None):
        """Hover highlight and badge from sketch UV. None clears.

        This is the same path mouse-move uses after it has a UV. It
        does not write a constraint. Repaint is ``overlay.update()``.
        """
        from kenforma.ui.sketch_entity_feedback import entity_hover_at

        hover = None
        if uv is not None:
            scale = px_per_m
            if scale is None:
                scale = self._sketch_px_per_m(uv)
            hover = entity_hover_at(
                uv, self.overlay_entities, px_per_m=scale)
        self._set_entity_hover(hover)
        return hover

    def _sketch_px_per_m(self, uv, pos=None) -> float:
        """Pixels per sketch-metre at ``uv``, or the 1 px/mm fallback.

        ``pos`` is a GL-local pixel. Face hover writes viewport
        coordinates to ``_last_hover_pos`` for the HUD; that field
        is never the scale input. Callers that have a click or move
        pixel pass it; otherwise the last GL-local hover from
        ``_uv_at_event`` is used.
        """
        import math

        from kenforma.ui.sketch_entity_feedback import DEFAULT_PX_PER_M
        from kenforma.ui.sketch_dimension_infer import px_per_m_from_steps
        from kenforma.ui.sketch_draw import uv_at_pixel

        placed = getattr(self, '_sketch_plane', None)
        frame = getattr(placed, 'frame', None)
        gl = getattr(self, '_gl_widget', None)
        camera = getattr(gl, '_camera', None) if gl is not None else None
        if pos is None:
            pos = getattr(self, '_last_gl_hover_pos', None)
        if frame is None or gl is None or camera is None or pos is None:
            return DEFAULT_PX_PER_M
        if uv is None or len(uv) < 2:
            return DEFAULT_PX_PER_M
        try:
            width = float(gl.width())
            height = float(gl.height())
            eye = camera.position()
            target = camera.target
            fov = float(camera.fov)
            right = uv_at_pixel(
                float(pos.x()) + 1.0, float(pos.y()),
                width, height, eye, target, fov, frame)
            down = uv_at_pixel(
                float(pos.x()), float(pos.y()) + 1.0,
                width, height, eye, target, fov, frame)
            step_x = math.hypot(right[0] - uv[0], right[1] - uv[1])
            step_y = math.hypot(down[0] - uv[0], down[1] - uv[1])
            scale = px_per_m_from_steps(step_x, step_y)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return DEFAULT_PX_PER_M
        return scale if scale > 0.0 else DEFAULT_PX_PER_M

    def _entity_hover_select_state(self) -> bool:
        """Hover cursor and status run only in the select / idle state."""
        if getattr(self, 'smart_dimension', False):
            return False
        if getattr(self, 'constraint_kind', None):
            return False
        if getattr(self, 'corner_kind', None):
            return False
        if getattr(self, 'trim_kind', None):
            return False
        if getattr(self, '_endpoint_drag', None) is not None:
            return True
        tool = str(getattr(self, '_sketch_tool', 'auto') or 'auto')
        # Lead 2: auto in draw mode is a draw tool. The SVG badge
        # cursor is only when no draw tool is armed. Endpoint-drag
        # stays select-state.
        if getattr(self, 'sketch_draw_mode', False) and tool != 'select':
            return False
        return tool in ('select', 'auto')

    def _entity_hover_highlight_live(self) -> bool:
        """Orange hover stroke, independent of the cursor/select-state gate.

        True for any sitting sketch. Dimension is first so #3118's
        draw-mode check cannot drop the highlight or ghost.
        """
        if getattr(self, 'smart_dimension', False):
            return True
        return getattr(self, '_sketch_plane', None) is not None

    def _apply_sketch_entity_hover(self, pos) -> None:
        if not self._entity_hover_highlight_live():
            return

        class _At:
            def position(self):
                return pos

        uv = self._uv_at_event(_At())
        if getattr(self, 'trim_kind', None) in ('trim', 'extend'):
            self._set_entity_hover(None)
            self.apply_trim_preview_uv(uv)
            return
        self.apply_entity_hover_uv(uv)

    def _set_entity_hover(self, hover) -> None:
        previous = getattr(self, '_entity_hover', None)
        same = _entity_hover_key(previous) == _entity_hover_key(hover)
        if not same:
            self._entity_hover = hover
        overlay = self._sketch_overlay()
        setter = getattr(overlay, 'set_entity_hover', None)
        if callable(setter):
            try:
                setter(hover)
            except (AttributeError, RuntimeError, TypeError):
                pass
        elif overlay is not None:
            try:
                overlay.update()
            except (AttributeError, RuntimeError):
                pass
        if same or not self._entity_hover_select_state():
            return
        self._apply_entity_hover_cursor(hover)
        status = str(getattr(hover, 'status', '') or '') if hover else ''
        prev_status = str(getattr(previous, 'status', '') or '') if previous else ''
        if status != prev_status:
            try:
                self.status_message.emit(status)
            except (AttributeError, RuntimeError, TypeError):
                pass

    def _apply_entity_hover_cursor(self, hover) -> None:
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QCursor

        from kenforma.ui.hover import SKETCH_HOVER_RESTORE, sketch_hover_cursor

        token = sketch_hover_cursor(hover)
        if token != SKETCH_HOVER_RESTORE:
            try:
                dpr = float(self.devicePixelRatioF())
            except (AttributeError, RuntimeError, TypeError, ValueError):
                dpr = 1.0
            pixmap = _entity_hover_cursor(token, dpr=dpr)
            cursor = QCursor(pixmap, 1, 1)
        elif getattr(self, '_sketch_plane', None) is not None:
            cursor = Qt.CursorShape.CrossCursor
        else:
            cursor = Qt.CursorShape.ArrowCursor
        try:
            self.setCursor(cursor)
        except (AttributeError, RuntimeError, TypeError):
            pass
        gl = getattr(self, '_gl_widget', None)
        if gl is None:
            return
        try:
            gl.setCursor(cursor)
        except (AttributeError, RuntimeError, TypeError):
            pass

    @property
    def last_menu_uv(self):
        """Sketch UV metres of the last right-click, or None."""
        return getattr(self, '_last_menu_uv', None)

    @property
    def last_menu_dimension(self):
        """The dimension the last right-click hit, or None."""
        return getattr(self, '_last_menu_dimension', None)

    @property
    def last_menu_pick(self):
        """What the last right-click was over, or None for empty space.

        A ``PickResult`` from the GL widget. Prefer
        ``pick_edge_at`` (OCC solid, #628) when the widget has it;
        a vintage without that method still answers with
        ``pick_face_at``. None also covers "there was no GL widget"
        and "the pick raised", which the window treats the same way
        — it could not name a target, so the menu is the view-wide
        one.
        """
        return getattr(self, '_last_menu_pick', None)

    @property
    def last_menu_idle_sketch(self):
        """Idle / unconsumed sketch name under the last right-click."""
        return getattr(self, '_last_menu_idle_sketch', None)

    @property
    def last_click_modifiers(self):
        """The keyboard modifiers of the most recent left-button release.

        U2's mouse-model table gives Ctrl+Left its own row — *add to
        selection* — and the payload the GL widget emits carries no
        modifier, so the window reads this instead. Recorded in the
        event filter, which sees the release before the widget does, so
        by the time ``faceSelected`` arrives this is that click's.

        ``NoModifier`` before any click, which is the plain-click
        answer and the safe one: the failure mode of a stale read is a
        click that adds when it should have replaced.
        """
        return getattr(self, '_last_click_modifiers',
                       Qt.KeyboardModifier.NoModifier)

    @property
    def hover_throttle(self):
        """The rate limiter, built on first use so a viewport that never
        sees a mouse never makes one."""
        throttle = getattr(self, '_hover_throttle', None)
        if throttle is None:
            from kenforma.ui.hover import HoverThrottle
            throttle = self._hover_throttle = HoverThrottle()
        return throttle

    def _hover_is_live(self, event=None) -> bool:
        """Whether a move right now should drive the pre-selection.

        No, during anything that is already a gesture: a right-button
        phase, a section drag, a feature gizmo drag, or any move with a
        button held — a drag is aiming the camera, not aiming at a face,
        and re-tinting under the cursor mid-orbit is noise.
        """
        if self._right_state():
            return False
        if self.section_drag_mode or self.gizmo_mode:
            return False
        if event is not None:
            try:
                if event.buttons() != Qt.MouseButton.NoButton:
                    return False
            except (AttributeError, RuntimeError):  # pragma: no cover
                return False
        return True

    def _hover_moved(self, event) -> None:
        """A bare mouse-move over the GL widget."""
        try:
            pos = event.position().toPoint()
        except (AttributeError, RuntimeError):     # pragma: no cover
            return
        if getattr(self, '_sketch_plane', None) is not None:
            self._last_hover_pos = event.position()
            self._last_gl_hover_pos = event.position()
            self._apply_sketch_entity_hover(pos)
        where = self.hover_throttle.moved(pos)
        if where is not None:
            self._hover_pick(where)

    def _start_hover_rearm_timer(self, ms=None) -> None:
        """Re-open the hover gate without waiting for a presented frame."""
        from kenforma.ui.hover import HoverThrottle
        from PyQt6.QtCore import QTimer

        if ms is None:
            ms = HoverThrottle.REARM_MS
        timer = getattr(self, '_hover_rearm_timer', None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._on_hover_rearm)
            self._hover_rearm_timer = timer
        timer.setInterval(int(ms))
        timer.start()

    def _cancel_hover_rearm_timer(self) -> None:
        timer = getattr(self, '_hover_rearm_timer', None)
        if timer is not None:
            try:
                timer.stop()
            except (AttributeError, RuntimeError):
                pass

    def _on_hover_rearm(self) -> None:
        """16 ms elapsed and no frame arrived. Same refill as a swap."""
        self._on_frame_presented()

    def _rearm_hover_after_pick(self, frame_scheduled: bool) -> None:
        from kenforma.ui.hover import HoverThrottle

        throttle = self.hover_throttle
        ms = (HoverThrottle.REARM_MS if throttle.picked(frame_scheduled)
              else HoverThrottle.WATCHDOG_MS)
        self._start_hover_rearm_timer(ms)

    def _on_frame_presented(self) -> None:
        """A frame reached the screen: the pick budget refills."""
        self._cancel_hover_rearm_timer()
        where = self.hover_throttle.frame_presented()
        if where is None:
            return
        if self.sketch_plane_picking:
            self._apply_sketch_hover(where)
        else:
            if getattr(self, '_sketch_plane', None) is not None:
                self._apply_sketch_entity_hover(where)
            self._hover_pick(where)

    def _sketch_plane_hover(self, event) -> None:
        """Face first, origin-plane quad where the ray misses the solid."""
        try:
            pos = event.position().toPoint()
        except (AttributeError, RuntimeError):
            return
        where = self.hover_throttle.moved(pos)
        if where is not None:
            self._apply_sketch_hover(where)
            return
        if not self._plane_quad_blocked():
            self._offer_datum_hover(event)

    def _apply_sketch_hover(self, pos) -> None:
        from kenforma.ui.named_face_hud import FaceHud, hud_from_pick

        try:
            x, y = int(pos.x()), int(pos.y())
        except (AttributeError, TypeError, ValueError):
            return
        result = self._query_sketch_face(x, y)
        self._last_pick_result = result
        gl = getattr(self, '_gl_widget', None)
        before = getattr(gl, 'hover_face', None)
        if getattr(result, 'face', None):
            self._set_hovered_datum(None)
            self._paint_sketch_face(result)
            hud = hud_from_pick(result)
        else:
            self._clear_hover_tint()
            hud = FaceHud()
            # The quad is only the target where the ray misses the
            # solid. A fillet names no face and still hit the body.
            if _solid_in_front(result):
                self._set_hovered_datum(None)
            else:
                self._offer_datum_xy(x, y)
        self.set_face_hud(hud, cursor=self._map_hover_pos(
            getattr(self, '_gl_widget', None), pos) if getattr(
                self, '_gl_widget', None) is not None else None)
        try:
            self.hover_face_changed.emit(hud)
        except (AttributeError, RuntimeError):
            pass
        after = getattr(gl, 'hover_face', None)
        self._rearm_hover_after_pick(before != after)

    def _offer_datum_xy(self, x: int, y: int) -> None:
        if not self.sketch_plane_picking:
            return
        overlay = self._sketch_overlay()
        ask = getattr(overlay, 'datum_plane_at', None)
        key = ''
        if callable(ask):
            try:
                key = ask(int(x), int(y)) or ''
            except (AttributeError, RuntimeError, TypeError, ValueError):
                key = ''
        self._set_hovered_datum(key or None)
        if not key:
            return
        self._clear_hover_tint()
        try:
            self.sketch_datum_hovered.emit(key)
        except (AttributeError, RuntimeError):
            pass

    def _hover_pick(self, pos) -> None:
        """Pick at ``pos`` and set — or clear — the hover tint.

        Never raises. This runs on mouse-move, and a pointer crossing a
        window is not a place an exception may reach the user; the GPU
        seat's own hover methods make the same promise from their side.

        A move that names no face **clears** rather than leaving the last
        one lit: a stale tint under a cursor that has moved off the face
        is worse than no tint, because it says the wrong thing rather
        than nothing.
        """
        gl = getattr(self, '_gl_widget', None)
        if gl is None:
            return
        self._remember_gl_pick(gl)
        try:
            result = gl.pick_face_at(pos.x(), pos.y())
        except (AttributeError, RuntimeError, ValueError):
            return
        self._last_pick_result = result
        mapped = self._map_hover_pos(gl, pos)
        self._last_hover_pos = mapped
        face = getattr(result, 'face', None)
        before = getattr(gl, 'hover_face', None)
        try:
            if face is None:
                gl.clear_hover_face()
            else:
                gl.set_hover_face(getattr(result, 'instance_index', -1), face)
        except (AttributeError, RuntimeError, ValueError):  # pragma: no cover
            pass
        after = getattr(gl, 'hover_face', None)
        self._rearm_hover_after_pick(before != after)
        from kenforma.ui.named_face_hud import hud_from_pick
        hud = hud_from_pick(result)
        self.set_face_hud(hud, cursor=mapped)
        try:
            self.hover_face_changed.emit(hud)
        except (AttributeError, RuntimeError):     # pragma: no cover
            pass
        if self.sketch_plane_picking and face is not None:
            # The throttled pick landed on a solid. Drop the quad
            # highlight that the same pixel also sits inside.
            self._set_hovered_datum(None)

    def _map_hover_pos(self, gl, pos):
        """GL-local ``pos`` in this viewport's coordinates.

        ``QWidget.mapTo`` requires the named parent to be an ancestor.
        The U2 hover stubs (and this HUD's) assign a ``QWidget`` to
        ``_gl_widget`` without parenting it. Calling ``mapTo`` then
        prints ``QWidget::mapTo(): parent must be in parent hierarchy``
        and does **not** raise, so a try/except around the call is not
        enough — the warning is a C++ ``qWarning``, and the floating
        badge is left at GL-local coordinates that are not this
        widget's.
        """
        try:
            if gl is None or not callable(getattr(gl, 'mapTo', None)):
                return pos
            ancestor = getattr(self, 'isAncestorOf', None)
            if not callable(ancestor) or not ancestor(gl):
                return pos
            point = pos.toPoint() if hasattr(pos, 'toPoint') else pos
            return gl.mapTo(self, point)
        except (AttributeError, RuntimeError, TypeError):
            return pos

    def _clear_hover_tint(self) -> None:
        """Drop the pre-selection tint without clearing the HUD badge.

        A left press is about to select; the tint has served its
        purpose. The badge stays so ``I`` still inserts the face the
        pointer was on.
        """
        gl = getattr(self, '_gl_widget', None)
        if gl is None:
            return
        try:
            gl.clear_hover_face()
        except (AttributeError, RuntimeError):     # pragma: no cover
            pass

    @property
    def sketch_plane_picking(self) -> bool:
        """Whether Sketch on plane is waiting for a plane or a flat face."""
        return bool(getattr(self, '_sketch_plane_picking', False))

    def set_sketch_plane_picking(self, on: bool) -> None:
        """Show origin-plane quads as pick targets. Does not write source."""
        self._sketch_plane_picking = bool(on)
        self._datum_press_key = ''
        if not on:
            self._set_hovered_datum(None)

    def _set_hovered_datum(self, key) -> None:
        overlay = self._sketch_overlay()
        setter = getattr(overlay, 'set_hovered_datum', None)
        if callable(setter):
            try:
                setter(key)
            except (AttributeError, RuntimeError, TypeError, ValueError):
                pass

    def _datum_key_at(self, event) -> str:
        """``xy`` / ``xz`` / ``yz`` under ``event``, or ``''``."""
        if not self.sketch_plane_picking:
            return ''
        overlay = self._sketch_overlay()
        ask = getattr(overlay, 'datum_plane_at', None)
        if not callable(ask) or event is None:
            return ''
        try:
            pos = event.position().toPoint()
            hit = ask(int(pos.x()), int(pos.y()))
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return ''
        return hit or ''

    def _pointer_xy(self, event):
        pos = event.position().toPoint()
        return int(pos.x()), int(pos.y())

    def _alt_orbit_press(self, event) -> bool:
        """Alt+left orbits. The pick must not take that press."""
        from kenforma.ui.gl.viewport import _alt_orbit_modifiers
        try:
            return bool(_alt_orbit_modifiers(event.modifiers()))
        except (AttributeError, RuntimeError, TypeError):
            return False

    def _within_click_tolerance(self, event) -> bool:
        """Same 7 px window the GL widget uses for click versus box-select."""
        start = getattr(self, '_sketch_press_pos', None)
        if start is None:
            return False
        try:
            x, y = self._pointer_xy(event)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return False
        from kenforma.ui.gl.viewport import KenformaGLViewport
        dx = x - start[0]
        dy = y - start[1]
        return dx * dx + dy * dy <= (
            KenformaGLViewport._CLICK_VS_DRAG_TOLERANCE_PX_SQ)

    def _drop_sketch_press(self) -> None:
        self._sketch_face_press = None
        self._datum_press_key = ''
        self._sketch_press_pos = None

    def _take_sketch_press(self, event) -> bool:
        """True when the pick owns this left press.

        Alt+left is orbit, so it is not taken. Every other left press
        is taken, including one that hits nothing, so the release can
        say the click missed instead of dropping it.
        """
        if self._alt_orbit_press(event):
            self._drop_sketch_press()
            return False
        try:
            self._sketch_press_pos = self._pointer_xy(event)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            self._sketch_press_pos = None
            return False
        if self._face_under_pointer(event):
            self._datum_press_key = ''
            return True
        self._sketch_face_press = None
        self._datum_press_key = self._datum_key_at(event)
        return True

    def _take_sketch_release(self, event) -> bool:
        """True when the pick owns this left release.

        A drag past the click tolerance writes nothing. A click on a
        face or a solid wins over the quad. A click on a quad emits
        the plane the ray hit. A click on neither emits the miss.
        """
        if self._alt_orbit_press(event):
            self._drop_sketch_press()
            return False
        # No press was stored (Alt+left orbit, or the press was not
        # ours). Leave the release for the GL widget.
        if getattr(self, '_sketch_press_pos', None) is None:
            return False
        if not self._within_click_tolerance(event):
            self._drop_sketch_press()
            return True
        hit = getattr(self, '_sketch_face_press', None)
        key = getattr(self, '_datum_press_key', '') or ''
        self._drop_sketch_press()
        if getattr(hit, 'face', None) or _solid_in_front(hit):
            self._emit_sketch_face(hit)
            return True
        if key:
            self._last_click_modifiers = event.modifiers()
            try:
                self.sketch_datum_picked.emit(key)
            except (AttributeError, RuntimeError):
                pass
            return True
        try:
            self.sketch_plane_missed.emit()
        except (AttributeError, RuntimeError):
            pass
        return True

    def _offer_datum_hover(self, event) -> bool:
        """Highlight an origin plane under the pointer.

        True when a quad was hit, so the face hover does not also
        light a body through the plane. The face tint is the GL
        widget's existing hover; this only paints the quad.
        """
        if not self.sketch_plane_picking:
            return False
        if self._plane_quad_blocked():
            # A named face, or any solid hit, is in front of the quad.
            # The quad is only the target where the ray misses the solid.
            self._set_hovered_datum(None)
            return False
        key = self._datum_key_at(event)
        self._set_hovered_datum(key or None)
        if not key:
            return False
        self._clear_hover_tint()
        try:
            self.sketch_datum_hovered.emit(key)
        except (AttributeError, RuntimeError):
            pass
        return True

    def _last_pick_has_face(self) -> bool:
        """True when the last GL pick named a face."""
        result = getattr(self, '_last_pick_result', None)
        return getattr(result, 'face', None) is not None

    def _plane_quad_blocked(self) -> bool:
        """True when an origin-plane quad must not take this pixel.

        A named face blocks it. So does a solid hit that named no
        face: the ray met the body, and the quad is only the target
        on a miss.
        """
        if self._last_pick_has_face():
            return True
        return _solid_in_front(getattr(self, '_last_pick_result', None))

    def _query_sketch_face(self, x: int, y: int):
        """The named face under a GL-widget pixel, or None.

        A part document is not an assembly: ``pick_face_at`` returns
        before the pick pass. ``pick_part_face_at`` reads that pass.
        """
        gl = getattr(self, '_gl_widget', None)
        if gl is None:
            return None
        instances = getattr(gl, '_assembly_instances', None)
        picker = None
        if not instances:
            picker = getattr(gl, 'pick_part_face_at', None)
        if not callable(picker):
            picker = getattr(gl, 'pick_face_at', None)
        if not callable(picker):
            return None
        try:
            return picker(int(x), int(y))
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return None

    def _face_under_pointer(self, event) -> bool:
        """Synchronous face query. A click cannot wait on the hover throttle.

        Origin-plane quads are large. A pointer on the box is also
        inside one of them, and swallowing that click as a datum would
        open the plane instead of the face. A named face wins.
        """
        if event is None:
            return False
        try:
            pos = event.position().toPoint()
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return False
        result = self._query_sketch_face(int(pos.x()), int(pos.y()))
        self._last_pick_result = result
        # A named face wins. A solid hit that names no face also
        # wins, so the origin quad behind a fillet does not.
        blocks = bool(getattr(result, 'face', None)) or _solid_in_front(result)
        self._sketch_face_press = result if blocks else None
        return blocks

    def _emit_sketch_face(self, result) -> None:
        from kenforma.ui.picking import FacePick

        if result is None:
            return
        face = getattr(result, 'face', None)
        if face:
            name = str(getattr(result, 'instance_name', '') or '')
            payload = FacePick(instance_name=name, face_identifier=str(face))
        elif _solid_in_front(result):
            # Keep the pick result. A FacePick with an empty id is a
            # miss, and classify_hit would not show the notice.
            payload = result
        else:
            return
        try:
            self.sketch_face_picked.emit(payload)
        except (AttributeError, RuntimeError):
            pass

    def _paint_sketch_face(self, result) -> None:
        """Hover tint for a part face. ``None`` instance index is the
        part-run highlight the GL widget already accepts.
        """
        gl = getattr(self, '_gl_widget', None)
        face = getattr(result, 'face', None)
        if gl is None or not face or not hasattr(gl, 'set_hover_face'):
            return
        instances = getattr(gl, '_assembly_instances', None)
        idx = None if not instances else getattr(result, 'instance_index', -1)
        try:
            gl.set_hover_face(idx, face)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            pass

    def _hover_left(self) -> None:
        """The pointer left the widget, or a gesture took over.

        The tint goes with it, and the throttle re-arms so the next
        move picks at once instead of waiting on a frame that nothing
        is currently causing.
        """
        from kenforma.ui.named_face_hud import FaceHud

        self.hover_throttle.reset()
        self._cancel_hover_rearm_timer()
        self._clear_hover_tint()
        self._set_entity_hover(None)
        overlay = self._sketch_overlay()
        setter = getattr(overlay, 'set_relation_hover', None)
        if callable(setter):
            setter(None)
        try:
            self.setToolTip('')
        except (AttributeError, RuntimeError, TypeError):
            pass
        self._set_trim_preview(None)
        self._set_snap_lock(None)
        self.set_face_hud(FaceHud())
        try:
            self.hover_face_changed.emit(self.face_hud)
        except (AttributeError, RuntimeError):     # pragma: no cover
            pass

    # ── U1 item 3: dragging a sketch dimension ────────────────────────────────

    @property
    def sketch_dimension_mode(self) -> bool:
        """Whether a left-drag on a sketch preview resizes rather than pans."""
        return bool(getattr(self, '_sketch_dimension_mode', False))

    def set_sketch_dimension_mode(self, on: bool) -> None:
        """Turn the gesture on across every sketch preview at once.

        Held on the viewport rather than on each preview because the
        previews are rebuilt on every run: a mode that lived on them
        would come back off after each F5, in the middle of the loop the
        gesture is for.
        """
        self._sketch_dimension_mode = bool(on)
        for preview in (self._previews or {}).values():
            try:
                preview.set_dimension_mode(self._sketch_dimension_mode)
            except (AttributeError, RuntimeError):   # pragma: no cover
                pass

    @property
    def draggable_sketch_dimensions(self) -> int:
        """How many dimensions the sketch on screen offers."""
        preview = self._stack.currentWidget() if self._stack else None
        return int(getattr(preview, 'draggable_dimensions', 0) or 0)

    # ── U1 item 5: dragging a feature's length ────────────────────────────────

    def lod_cut(self) -> bool:
        """Whether the GL viewport emits / uploads the cut/skip buffer."""
        gl = getattr(self, '_gl_widget', None)
        if gl is not None and hasattr(gl, 'lod_cut'):
            return bool(gl.lod_cut())
        from kenforma.bvh import lod_cut_enabled
        return lod_cut_enabled()

    def begin_interactive_lod(self) -> bool:
        """Orbit / mate-drag: turn the cut/skip buffer on.

        First load of a small scene and ``--suite gl`` first-paint
        of one do not call this. A 10k first load does (item 33).
        Returns whether the emit switch flipped.
        """
        gl = getattr(self, '_gl_widget', None)
        if gl is not None and hasattr(gl, 'begin_interactive_lod'):
            return bool(gl.begin_interactive_lod())
        from kenforma.bvh import lod_cut_enabled, set_lod_cut
        if lod_cut_enabled():
            return False
        set_lod_cut(True)
        return True

    def set_lod_cut(self, on: bool) -> bool:
        """Viewport flag for the #509 / #515 cut/skip buffer.

        Sets the emit switch and reloads the current assembly so the
        shipping ``near`` walk is rebuilt with (or without) the
        buffer. Default off — same GLSL as main. Orbit / mate-drag
        use :meth:`begin_interactive_lod` instead of flipping this
        for every emit.
        """
        gl = getattr(self, '_gl_widget', None)
        if gl is not None and hasattr(gl, 'set_lod_cut'):
            previous = gl.set_lod_cut(on)
        else:
            from kenforma.bvh import set_lod_cut
            previous = set_lod_cut(bool(on))
        assembly = getattr(self, '_assembly', None)
        if assembly is not None and previous != bool(on):
            self.load_assembly(
                assembly,
                keep_camera=bool(self.document_camera_fitted),
            )
        return previous

    @property
    def gizmo_mode(self) -> bool:
        """Whether a left-drag on the 3D view changes a length."""
        return bool(getattr(self, '_gizmo_mode', False))

    def set_gizmo_mode(self, on: bool) -> None:
        """Turn the drag-a-feature gesture on, and take the left button.

        A mode rather than a modifier, and the same arrangement the
        drawing preview uses for its own drags: a chord that rewrites a
        file is a chord somebody discovers by accident.
        """
        self._gizmo_mode = bool(on)
        self._gizmo_press = None
        if self._gizmo_mode and getattr(self, '_section_drag_mode', False):
            # Both are a left-drag up and down; only one of them can own
            # it. The one just asked for wins.
            self._section_drag_mode = False
            self._section_press = None
        gl = getattr(self, '_gl_widget', None)
        if gl is not None:
            try:
                gl.setCursor(Qt.CursorShape.SizeVerCursor if on
                             else Qt.CursorShape.ArrowCursor)
            except (AttributeError, RuntimeError):  # pragma: no cover
                pass

    def mm_per_pixel(self) -> Optional[float]:
        """Model millimetres one pixel covers at the camera's target.

        ``2 * distance * tan(fov / 2) / height``, the standard
        perspective conversion, in the plane the camera is looking at —
        which is where the part is, because the camera was fitted to it.

        **A coupling, written down rather than assumed**: ``distance``
        and ``fov`` are read off the GL widget's ``_camera``, and that
        attribute is private to ``ui/gl/viewport.py``, the GPU seat's
        file. It is read here, in one place, and None comes back when it
        is not there — a gesture that cannot say how far a pixel is
        refuses rather than inventing a scale, because the number it
        would invent goes straight into somebody's source.
        """
        import math

        gl = getattr(self, '_gl_widget', None)
        camera = getattr(gl, '_camera', None)
        if gl is None or camera is None:
            return None
        try:
            height = int(gl.height())
            distance = float(camera.distance)       # metres
            fov = float(camera.fov)                 # degrees
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return None
        if height <= 0 or distance <= 0 or not 0.0 < fov < 180.0:
            return None
        return 2000.0 * distance * math.tan(math.radians(fov) / 2.0) / height

    # ── Section view: one half-space through the part ─────────────────────────
    #
    # The plane lives here and dies here. Andrew's decision of
    # 2026-09-09 is that a section emits nothing into the .kenforma —
    # it is a way of looking at a part rather than a fact about it —
    # so this is the one U1-era gesture whose state is not in the file,
    # and the viewport is therefore the only thing that can hold it.
    #
    # What each half owns: ``ui/gl/`` renders the half-space (#332,
    # set_clip_plane / clear_clip_plane), ``ui/section_plane.py`` decides
    # which plane and how far it moves, and this is the wiring between
    # them plus the drag.

    @property
    def section_plane(self):
        """The :class:`~kenforma.ui.section_plane.SectionPlane` in effect,
        or None."""
        return getattr(self, '_section_plane', None)

    def set_section_plane(self, plane) -> bool:
        """Cut the 3D view with ``plane``. True when the cut took.

        False, and the plane is not remembered, when the GL widget
        refuses it — no context yet, or a normal it cannot use. Storing
        a plane the renderer rejected would leave the menu ticked and
        the picture whole, which is the one state a section must not
        reach: the user would be looking at an uncut part believing they
        were looking through it.
        """
        if plane is None:
            return self.clear_section()
        gl = getattr(self, '_gl_widget', None)
        if gl is None:
            return False
        try:
            took = bool(gl.set_clip_plane(plane.normal, plane.offset_m))
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return False
        if not took:
            return False
        self._section_plane = plane
        self.section_changed.emit(plane)
        return True

    def clear_section(self) -> bool:
        """Drop the cut. True when there was one to drop."""
        had = getattr(self, '_section_plane', None) is not None
        self._section_plane = None
        self.set_section_drag_mode(False)
        gl = getattr(self, '_gl_widget', None)
        if gl is not None:
            try:
                gl.clear_clip_plane()
            except (AttributeError, RuntimeError):   # pragma: no cover
                pass
        if had:
            self.section_changed.emit(None)
        return had

    # ── U1 item 4: sketch overlay on a picked plane ───────────────────────────
    #
    # The overlay is a child of the GL widget. The window talks to this
    # viewport, not to ``_overlay``: a coupling into ``ui/gl/`` that
    # every other U1 gesture has avoided, and one a missing overlay
    # (no OpenGL) must not turn into an AttributeError in a slot.

    @property
    def dof_session(self):
        """DOF chip, generation, and the cached report. No Qt in the session."""
        return self._dof

    @property
    def sketch_plane(self):
        """The :class:`~kenforma.ui.sketch_on_plane.SketchOnPlane` in
        effect, or None."""
        return getattr(self, '_sketch_plane', None)

    def set_sketch_plane(self, placed, feature=None) -> bool:
        """Sit the overlay on ``placed``. True when it took.

        ``placed`` is a :class:`~kenforma.ui.sketch_on_plane.SketchOnPlane`
        or None (which clears). ``feature`` pins the sitting sketch
        FeatureNode (Edit Sketch). Without a pin, Sketch on Plane
        takes the last sketch on that plane. Switching to a
        different sketch — including a second sketch on the same
        named plane — clears the overlay selection so sketch B never
        keeps sketch A's L1. The overlay is decoration — a missing
        one still remembers the plane so a later GL widget can show
        it, unlike the section cut, which must not claim a clip the
        renderer refused.
        """
        from kenforma.ui.sketch_dof import (
            SITTING_GONE, sitting_feature, stamp_sitting_ordinal,
        )
        from kenforma.ui.sketch_on_plane import pin_placed

        self._last_gl_hover_pos = None
        if placed is None:
            return self.clear_sketch_plane()
        placed = pin_placed(placed, feature) or placed
        lineno = int(getattr(placed, 'sketch_lineno', 0) or 0)
        had_pin = feature is not None or lineno > 0
        part = getattr(self, '_part', None)
        resolved = sitting_feature(part, placed, feature)
        if had_pin and resolved is None:
            self.clear_sketch_plane()
            self._sitting_gone = SITTING_GONE
            return False
        if resolved is not None:
            placed = stamp_sitting_ordinal(placed, part, resolved) or placed
            placed = pin_placed(placed, resolved) or placed
        self._sitting_gone = None
        previous = getattr(self, '_sketch_plane', None)
        previous_feat = getattr(self, '_sitting_feature', None)
        if previous is not None and _sitting_key(
                previous, previous_feat) != _sitting_key(placed, resolved):
            self.set_selected_overlay_lines(())
            self._last_menu_overlay = None
        self._sketch_plane = placed
        self._sitting_feature = resolved
        self._sitting_feature_index = None
        overlay = self._sketch_overlay()
        if overlay is not None:
            overlay._host_viewport = self
            setter = getattr(overlay, 'set_sketch_relations_visible', None)
            if callable(setter):
                setter(self.sketch_relations_visible())
            dims = getattr(overlay, 'set_sketch_dimensions_visible', None)
            if callable(dims):
                dims(self.sketch_dimensions_visible())
            frame_set = getattr(overlay, 'set_sketch_frame', None)
            if callable(frame_set):
                try:
                    if _set_sketch_frame_takes_feature(frame_set):
                        frame_set(
                            placed.frame, placed.identifier, feature=resolved)
                    else:
                        frame_set(placed.frame, placed.identifier)
                        overlay._sitting_feature = resolved
                except (AttributeError, RuntimeError):  # pragma: no cover
                    pass
        self._prepare_dof_for_sketch()
        return True

    def end_dof_tab_cycle(self) -> None:
        """Stop DOF Tab cycling. Writes nothing.

        Lead S2: the cycle starts only after a DOF chip click (#2696)
        and ends on Esc, on a tool starting, or on leaving the sketch.
        This flag is what Tab asks on this tree. When that session is
        present, ``end_tab_cycle`` is the same ending.
        """
        self._dof_tab_cycling = False
        self._dof_status_sent = None
        session = getattr(self, '_dof', None)
        end = getattr(session, 'end_tab_cycle', None)
        if callable(end):
            end()

    def clear_sketch_plane(self) -> bool:
        """Drop the picked-plane overlay. True when there was one."""
        had = getattr(self, '_sketch_plane', None) is not None
        self.cancel_box_select()
        self._set_entity_hover(None)
        self._set_trim_preview(None)
        self._set_snap_lock(None)
        self.end_dof_tab_cycle()
        self._sketch_plane = None
        self._sitting_feature = None
        self._sitting_feature_index = None
        session = getattr(self, '_dof', None)
        if session is not None:
            session.clear_sitting()
            self._sync_dof_highlight()
        self.set_constraint_kind(None)
        self.set_trim_kind(None)
        self.set_smart_dimension(False)
        self.set_overlay_lines(())
        self.set_selected_overlay_lines(())
        self.clear_relation_selection()
        self.set_sketch_draw_mode(False)
        session = getattr(self, '_dynamic_mirror', None)
        if session is not None:
            session.disarm()
        self._sketch_tool = 'auto'
        self._clear_chip_tooltips()
        self._last_gl_hover_pos = None
        overlay = self._sketch_overlay()
        if overlay is not None and hasattr(overlay, 'clear_sketch_frame'):
            try:
                overlay.clear_sketch_frame()
            except (AttributeError, RuntimeError, TypeError):  # pragma: no cover
                pass
        self._apply_entity_hover_cursor(None)
        # Sketch exit: the DOF child is only for a sitting sketch.
        self._shutdown_dof()
        return had

    @property
    def sketch_draw_mode(self) -> bool:
        """Whether a left-drag / click-radius on the 3D view authors."""
        return bool(getattr(self, '_sketch_draw_mode', False))

    @property
    def sketch_tool(self) -> str:
        """Which entity the left button authors: auto / arc / rectangle / polygon / slot / spline / ellipse."""
        return getattr(self, '_sketch_tool', 'auto')

    @property
    def box_filter(self) -> str:
        """Auto / instances / faces — what the next rubber-band grabs."""
        from kenforma.ui.box_select import normalize_filter

        return normalize_filter(getattr(self, '_box_filter', None))

    @property
    def box_filter_bar(self):
        """The chrome bar, or None if the viewport was built without it."""
        return getattr(self, '_box_filter_bar', None)

    def set_box_filter(self, mode: str) -> None:
        """Pin instance-grab vs face-filter. Chrome, not a program edit."""
        from kenforma.ui.box_select import normalize_filter

        mode = normalize_filter(mode)
        self._box_filter = mode
        bar = getattr(self, '_box_filter_bar', None)
        if bar is not None and getattr(bar, 'filter', None) != mode:
            bar.set_filter(mode)
        self._apply_box_filter(getattr(self, '_gl_widget', None))

    def cancel_box_select(self) -> bool:
        """Clear an in-progress rubber-band. True when one was showing."""
        gl = getattr(self, '_gl_widget', None)
        cancel = getattr(gl, '_cancel_box_select', None) if gl is not None else None
        return bool(callable(cancel) and cancel())

    def _apply_box_filter(self, widget) -> None:
        """Push the current filter onto a GL widget that understands it."""
        if widget is None or not hasattr(widget, 'set_box_filter'):
            return
        try:
            widget.set_box_filter(self.box_filter)
        except (AttributeError, RuntimeError, TypeError):
            pass
        if hasattr(widget, 'set_select_through'):
            try:
                widget.set_select_through(self.select_through)
            except (AttributeError, RuntimeError, TypeError):
                pass
        if hasattr(widget, 'set_lasso'):
            try:
                widget.set_lasso(self.lasso)
            except (AttributeError, RuntimeError, TypeError):
                pass

    @property
    def select_through(self) -> bool:
        return bool(getattr(self, '_select_through', False))

    @property
    def lasso(self) -> bool:
        return bool(getattr(self, '_lasso', False))

    def set_select_through(self, on: bool) -> None:
        """Visible-only is off. Chrome, not a file edit. Clicks ignore it."""
        self._select_through = bool(on)
        bar = getattr(self, '_box_filter_bar', None)
        if bar is not None and bar.select_through != self._select_through:
            bar.set_select_through(self._select_through)
        widget = getattr(self, '_gl_widget', None)
        if widget is not None and hasattr(widget, 'set_select_through'):
            try:
                widget.set_select_through(self._select_through)
            except (AttributeError, RuntimeError, TypeError):
                pass

    def set_lasso(self, on: bool) -> None:
        """Freehand stroke instead of a rectangle. Chrome, not a file edit."""
        self._lasso = bool(on)
        bar = getattr(self, '_box_filter_bar', None)
        if bar is not None and bar.lasso != self._lasso:
            bar.set_lasso(self._lasso)
        widget = getattr(self, '_gl_widget', None)
        if widget is not None and hasattr(widget, 'set_lasso'):
            try:
                widget.set_lasso(self._lasso)
            except (AttributeError, RuntimeError, TypeError):
                pass

    @property
    def constraint_kind(self) -> Optional[str]:
        """Constraint the next overlay click writes, or None (drawing)."""
        return getattr(self, '_constraint_kind', None)

    @property
    def overlay_lines(self) -> tuple:
        """Lines the sitting sketch can select, as the file names them."""
        from kenforma.ui.sketch_constraint import OverlayLine

        return tuple(
            item for item in self.overlay_entities
            if isinstance(item, OverlayLine))

    @property
    def overlay_entities(self) -> tuple:
        """Points, lines, circles and arcs the sitting sketch can select.

        Returns the tuple ``set_overlay_lines`` stored. Rebuilt only
        when that setter runs, not on every mouse move.
        """
        cached = getattr(self, '_overlay_entities', None)
        if isinstance(cached, tuple):
            return cached
        lines = getattr(self, '_overlay_lines', None)
        if isinstance(lines, tuple):
            return lines
        return ()

    @property
    def selected_overlay_lines(self) -> tuple:
        return tuple(getattr(self, '_selected_overlay', ()) or ())

    @property
    def constraint_picks(self) -> tuple:
        session = getattr(self, '_constraint_session', None)
        if session is None:
            return ()
        return session.picks

    @property
    def corner_kind(self) -> Optional[str]:
        """Fillet / chamfer the next overlay click resolves, or None."""
        return getattr(self, '_corner_kind', None)

    @property
    def corner_picks(self) -> tuple:
        session = getattr(self, '_corner_session', None)
        if session is None:
            return ()
        return session.picks

    def set_overlay_lines(self, lines) -> None:
        """The sitting sketch's entities, for hit-test and highlight.

        The name is the #572 one. The list may also hold points and
        circles — remaining constraints pick those, not only lines.
        """
        self._overlay_entities = tuple(lines or ())
        self._overlay_lines = self._overlay_entities
        selected = tuple(getattr(self, '_selected_overlay', ()) or ())
        if selected:
            from kenforma.ui.sketch_click import selection_key

            by_key = {}
            for item in self._overlay_entities:
                key = selection_key(item)
                if key is not None:
                    by_key[key] = item
            self._selected_overlay = tuple(
                by_key[key]
                for item in selected
                if (key := selection_key(item)) in by_key
            )
        memo = getattr(self, '_trim_preview_memo', None)
        if memo is not None:
            memo.clear()
        overlay = self._sketch_overlay()
        setter = getattr(overlay, 'set_committed_entities', None)
        if callable(setter):
            try:
                setter(self._overlay_entities)
            except (AttributeError, RuntimeError, TypeError):  # pragma: no cover
                pass
        if selected:
            self._sync_overlay_selection()

    def set_selected_overlay_lines(self, lines) -> None:
        """Highlight these overlay lines. Empty clears."""
        self._selected_overlay = tuple(lines or ())
        if self._selected_overlay:
            self.clear_relation_selection()
        self._sync_overlay_selection()
        notify = getattr(self, '_on_overlay_selection_changed', None)
        if callable(notify):
            notify()

    def presentation_callouts(self) -> tuple:
        return tuple(getattr(self, '_presentation_callouts', ()) or ())

    def presentation_visible(self) -> bool:
        return bool(getattr(self, '_presentation_visible', True))

    def set_presentation_callouts(self, callouts) -> None:
        """Drawable 3D presentation PMI. Empty clears."""
        self._presentation_callouts = tuple(callouts or ())
        overlay = self._sketch_overlay()
        setter = getattr(overlay, 'set_presentation_callouts', None)
        if callable(setter):
            setter(self._presentation_callouts)

    def set_presentation_visible(self, visible: bool) -> None:
        """Show or hide presentation-PMI leaders and labels."""
        self._presentation_visible = bool(visible)
        overlay = self._sketch_overlay()
        setter = getattr(overlay, 'set_presentation_visible', None)
        if callable(setter):
            setter(self._presentation_visible)

    @property
    def draft_overlay(self):
        """The armed :class:`~kenforma.analysis.draft.DraftReport`, or None.

        Prefers the GL compiler when a widget exists. Offscreen stores
        the same attribute on a headless compiler so a toggle can be
        checked without OpenGL.
        """
        gl = getattr(self, '_gl_widget', None)
        if gl is not None:
            compiler = getattr(gl, '_compiler', None)
            if compiler is not None:
                return compiler.draft_overlay
        compiler = getattr(self, '_compiler', None)
        if compiler is not None:
            return compiler.draft_overlay
        return getattr(self, '_draft_overlay', None)

    def set_draft_overlay(self, report) -> None:
        """Arm the draft-analysis colour overlay. ``None`` clears it.

        Forwards to the GL widget when one exists. A widget without
        ``set_draft_overlay`` still arms ``compiler.draft_overlay``
        and asks for a recompile, so a live GL session cannot raise
        ``AttributeError`` inside a Qt slot. Offscreen sets the same
        attribute on a headless compiler. Does not write the part file.
        """
        self._draft_overlay = report
        gl = getattr(self, '_gl_widget', None)
        if gl is not None:
            from kenforma.analysis.curvature import CurvatureReport
            if isinstance(report, CurvatureReport):
                setter = getattr(gl, 'set_curvature_overlay', None)
                if callable(setter):
                    setter(report)
                    return
            setter = getattr(gl, 'set_draft_overlay', None)
            if callable(setter):
                setter(report)
                return
            self._arm_gl_compiler_overlay(gl, report)
            return
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        compiler = getattr(self, '_compiler', None)
        if compiler is None:
            self._compiler = GlslSdfCompiler()
            compiler = self._compiler
        self._apply_compiler_analysis_overlay(compiler, report)

    def _arm_gl_compiler_overlay(self, gl, report) -> None:
        """Set ``compiler.draft_overlay`` and request a recompile."""
        compiler = getattr(gl, '_compiler', None)
        if compiler is None:
            from kenforma.ui.gl.compiler import GlslSdfCompiler
            compiler = GlslSdfCompiler()
            try:
                gl._compiler = compiler
            except (AttributeError, TypeError):
                pass
        if compiler is not None:
            self._apply_compiler_analysis_overlay(compiler, report)
        part = getattr(gl, '_part_ref', None)
        if part is None:
            part = getattr(self, '_part', None)
        load = getattr(gl, 'load_part', None)
        if part is not None and callable(load):
            load(part, keep_camera=True)
            return
        rebuild = getattr(gl, '_rebuild_shader', None)
        if callable(rebuild):
            rebuild()
        update = getattr(gl, 'update', None)
        if callable(update):
            update()

    def clear_draft_overlay(self) -> None:
        """Turn the draft-analysis overlay off."""
        self.set_draft_overlay(None)

    @staticmethod
    def _apply_compiler_analysis_overlay(compiler, report) -> None:
        """Arm draft or curvature on ``compiler``. ``None`` clears both."""
        from kenforma.analysis.curvature import CurvatureReport

        if isinstance(report, CurvatureReport):
            compiler.curvature_overlay = report
            compiler.last_curvature_overlay = report
            return
        compiler.draft_overlay = report
        if report is None:
            compiler.last_draft_overlay = None
            compiler.curvature_overlay = None
            compiler.last_curvature_overlay = None

    @property
    def curvature_overlay(self):
        """The armed :class:`~kenforma.analysis.curvature.CurvatureReport`, or None."""
        gl = getattr(self, '_gl_widget', None)
        if gl is not None:
            compiler = getattr(gl, '_compiler', None)
            if compiler is not None:
                return getattr(compiler, 'curvature_overlay', None)
        compiler = getattr(self, '_compiler', None)
        if compiler is not None:
            return getattr(compiler, 'curvature_overlay', None)
        return None

    def set_curvature_overlay(self, report) -> None:
        """Arm the curvature overlay. ``None`` clears it."""
        self.set_draft_overlay(report)

    def set_presentation_from_run(self, part=None, drawing=None) -> None:
        """Rebuild callouts from the run on screen."""
        from kenforma.geometry.presentation_view import callouts_from_run
        if part is None:
            part = self._part
        self.set_presentation_callouts(
            callouts_from_run(part=part, drawing=drawing))

    def mate_distance_marks(self) -> tuple:
        return tuple(getattr(self, '_mate_distance_marks', ()) or ())

    def mate_distance_visible(self) -> bool:
        return bool(getattr(self, '_mate_distance_visible', True))

    def set_mate_distance_marks(self, marks) -> None:
        """Drawable mate-distance gaps. Empty clears."""
        self._mate_distance_marks = tuple(marks or ())
        overlay = self._sketch_overlay()
        setter = getattr(overlay, 'set_mate_distance_marks', None)
        if callable(setter):
            setter(self._mate_distance_marks)

    def set_mate_distance_visible(self, visible: bool) -> None:
        """Show or hide mate-distance dimension lines."""
        self._mate_distance_visible = bool(visible)
        overlay = self._sketch_overlay()
        setter = getattr(overlay, 'set_mate_distance_visible', None)
        if callable(setter):
            setter(self._mate_distance_visible)

    def set_sketch_relations_visible(self, visible: bool) -> None:
        """Show or hide sketch relation glyphs. Default ON."""
        self._sketch_relations_visible = bool(visible)
        overlay = self._sketch_overlay()
        setter = getattr(overlay, 'set_sketch_relations_visible', None)
        if callable(setter):
            setter(self._sketch_relations_visible)

    def sketch_relations_visible(self) -> bool:
        return bool(getattr(self, '_sketch_relations_visible', True))

    def set_sketch_dimensions_visible(self, visible: bool) -> None:
        """Keep sitting-sketch dimensions after Exit Sketch."""
        self._show_sketch_dimensions = bool(visible)
        overlay = self._sketch_overlay()
        setter = getattr(overlay, 'set_sketch_dimensions_visible', None)
        if callable(setter):
            setter(self._show_sketch_dimensions)

    def sketch_dimensions_visible(self) -> bool:
        return bool(getattr(self, '_show_sketch_dimensions', False))

    def set_mate_distance_from_assembly(self, assembly,
                                        selected_name: str = '') -> None:
        """Rebuild marks from the assembly on screen."""
        from kenforma.ui.mate_overlay import distance_marks
        if assembly is None:
            self.set_mate_distance_marks(())
            return
        self.set_mate_distance_marks(
            distance_marks(assembly, selected_name=selected_name))

    def set_constraint_kind(self, kind) -> None:
        """Pin the left button to a constraint pick, or give it back.

        ``None`` is drawing (the default tool stays ``auto``). A kind
        drops an in-progress stroke so a half-drawn line is not still
        pending under the constraint click. Mate / box-select are not
        this method — they stay on their own paths.
        """
        from kenforma.ui.sketch_constraint import (
            CONSTRAINT_KINDS, ConstraintSession,
        )

        session = getattr(self, '_draw_session', None)
        if session is not None and getattr(session, 'cancel', None):
            session.cancel()
            self._show_sketch_draft(None)
        if kind not in CONSTRAINT_KINDS:
            self._constraint_kind = None
            self._constraint_session = None
            return
        self.end_dof_tab_cycle()
        self._smart_dimension = False
        self._disarm_trim()
        self._corner_kind = None
        self._corner_session = None
        self._constraint_kind = kind
        self._constraint_session = ConstraintSession(kind)

    @property
    def trim_kind(self) -> Optional[str]:
        """``trim`` / ``extend`` / ``split``, or None (drawing or a constraint)."""
        return getattr(self, '_trim_kind', None)

    def set_trim_kind(self, kind) -> None:
        """Pin the left button to a line/arc trim, extend or split, or give it back.

        ``None`` is drawing (the default tool stays ``auto``). A kind
        drops an in-progress stroke and a constraint pick so a
        half-drawn line is not still pending under the trim click.
        """
        from kenforma.ui.sketch_trim import TRIM_EXTEND_KINDS

        session = getattr(self, '_draw_session', None)
        if session is not None and getattr(session, 'cancel', None):
            session.cancel()
            self._show_sketch_draft(None)
        self._constraint_kind = None
        self._constraint_session = None
        self._corner_kind = None
        self._corner_session = None
        self._circle_split = None
        self._trim_press = None
        self._trim_samples = []
        if kind not in TRIM_EXTEND_KINDS:
            self._disarm_trim()
            return
        self.end_dof_tab_cycle()
        self._smart_dimension = False
        self._trim_kind = kind
        self._set_trim_preview(None)
        self._set_snap_lock(None)
        self._set_entity_hover(None)
        self._apply_entity_hover_cursor(None)

    @property
    def smart_dimension(self) -> bool:
        """Smart Dimension owns the left button."""
        return bool(getattr(self, '_smart_dimension', False))

    def set_smart_dimension(self, on: bool) -> None:
        """Take the left button for Dimension, or give it back.

        A constraint, trim, or corner kind is cleared so the two modes
        do not both answer the same click. Drawing stays armed and
        gets the button back when this turns off.
        """
        self._smart_dimension = bool(on)
        if not on:
            return
        self.end_dof_tab_cycle()
        self._constraint_kind = None
        self._constraint_session = None
        self._corner_kind = None
        self._corner_session = None
        self._disarm_trim()
        session = getattr(self, '_draw_session', None)
        if session is not None and getattr(session, 'cancel', None):
            session.cancel()
            self._show_sketch_draft(None)

    def set_corner_kind(self, kind) -> None:
        """Pin the left button to a Sketch Fillet / Chamfer pick, or give it back.

        ``None`` is drawing (the default tool stays ``auto``). A kind
        drops an in-progress stroke, a constraint pick, and trim so
        the corner click is the only left-button consumer. Same
        shape as :meth:`set_constraint_kind`.
        """
        from kenforma.ui.sketch_corner import KINDS, CornerSession

        session = getattr(self, '_draw_session', None)
        if session is not None and getattr(session, 'cancel', None):
            session.cancel()
            self._show_sketch_draft(None)
        if kind not in KINDS:
            self._corner_kind = None
            self._corner_session = None
            return
        self.end_dof_tab_cycle()
        self.set_smart_dimension(False)
        self._disarm_trim()
        self._constraint_kind = None
        self._constraint_session = None
        self._corner_kind = kind
        self._corner_session = CornerSession(kind)

    def cancel_constraint_mode(self) -> bool:
        """Esc: drop constraint / trim / split / corner picks and the kind. True when there was one."""
        had = (self.constraint_kind is not None
               or self.corner_kind is not None
               or self.trim_kind is not None
               or bool(self.selected_overlay_lines))
        if not had:
            return False
        self.set_constraint_kind(None)
        self.set_corner_kind(None)
        self.set_trim_kind(None)
        self.set_selected_overlay_lines(())
        return True

    def pick_overlay_line(self, uv, *, additive: bool = False):
        """One overlay click in UV. Ready picks emit ``sketchConstrained``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_constraint import (
            hit_entity, prompt_for, select_line,
        )

        session = getattr(self, '_constraint_session', None)
        prefer = session.wanted_types() if session is not None else None
        entity = hit_entity(uv, self.overlay_entities, prefer=prefer)
        if entity is None:
            if session is not None:
                self.status_message.emit(prompt_for(session.kind, session.picks))
            return None
        if session is None:
            selected = select_line(
                self.selected_overlay_lines, entity, additive=additive)
            self.set_selected_overlay_lines(selected)
            return entity
        got = session.pick(entity)
        if isinstance(got, Refusal):
            self.sketchConstrained.emit(got)
            return got
        self.set_selected_overlay_lines(session.picks)
        if session.ready:
            payload = (session.kind, session.picks)
            self.set_constraint_kind(None)
            self.sketchConstrained.emit(payload)
            return payload
        self.status_message.emit(prompt_for(session.kind, session.picks))
        return entity

    def pick_overlay_corner(self, uv):
        """One overlay click in UV while Fillet / Chamfer is armed.

        A vertex or two meeting lines emit ``sketchCornerPicked``.
        Two lines that do not meet emit a refusal and stay armed.
        """
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_constraint import hit_entity
        from kenforma.ui.sketch_corner import prompt_for

        session = getattr(self, '_corner_session', None)
        if session is None:
            return None
        prefer = session.wanted_types()
        entity = hit_entity(uv, self.overlay_entities, prefer=prefer)
        if entity is None:
            self.status_message.emit(prompt_for(session.kind, len(session.picks)))
            return None
        got = session.pick(entity, pool=self.overlay_entities)
        if isinstance(got, Refusal):
            self.sketchCornerPicked.emit(got)
            return got
        self.set_selected_overlay_lines(session.picks)
        if session.ready:
            payload = (session.kind, session.picks)
            self.set_corner_kind(None)
            self.sketchCornerPicked.emit(payload)
            return payload
        self.status_message.emit(prompt_for(session.kind, len(session.picks)))
        return entity

    def cancel_corner_session(self) -> bool:
        """Drop the Fillet / Chamfer pick. True when one was armed."""
        if getattr(self, '_corner_session', None) is None:
            return False
        self.set_corner_kind(None)
        self.set_selected_overlay_lines(())
        self.sketchCornerCancelled.emit()
        return True

    def _sync_overlay_selection(self) -> None:
        overlay = self._sketch_overlay()
        if overlay is None or not hasattr(overlay, 'set_selected_names'):
            return
        from kenforma.ui.sketch_entity_feedback import entity_match_names

        names = []
        for line in self.selected_overlay_lines:
            names.extend(entity_match_names(line))
        try:
            overlay.set_selected_names(names)
        except (AttributeError, RuntimeError, TypeError):  # pragma: no cover
            pass

    def pick_overlay_trim(self, uv):
        """One overlay click in UV while trim, extend or split is on."""
        from kenforma.ui.sketch_constraint import hit_line
        from kenforma.ui.sketch_trim import KIND_SPLIT, hit_trim_target, prompt_for

        kind = self.trim_kind
        if kind is None:
            return None
        if kind == KIND_SPLIT:
            target = hit_trim_target(uv, self.overlay_entities)
            if target is None:
                target = hit_line(uv, self.overlay_lines)
        else:
            target = hit_trim_target(uv, self.overlay_entities)
        if target is None:
            self.status_message.emit(prompt_for(kind))
            return None
        from kenforma.ui.sketch_constraint import OverlayCircle
        if (kind == KIND_SPLIT and isinstance(target, OverlayCircle)
                and getattr(target, 'kind', '') == 'circle'):
            from kenforma.ui.sketch_power_trim import note_circle_split
            session, message, pair = note_circle_split(
                getattr(self, '_circle_split', None), target, uv)
            self._circle_split = session
            if pair is None:
                self.status_message.emit(message)
                return message
            self.set_selected_overlay_lines((target,))
            payload = (kind, target, pair)
            self.sketchTrimmed.emit(payload)
            return payload
        self._circle_split = None
        self.set_selected_overlay_lines((target,))
        payload = (kind, target, uv)
        self.sketchTrimmed.emit(payload)
        return payload

    def _sketch_trim_event(self, event) -> bool:
        """Press / move / release while trim, extend or split is on.

        A release within 7 px of the press is a click, including a
        two-pixel jitter. A longer move while Trim is armed is one
        power-trim stroke. Esc and a tool change drop a pending
        circle-split click without writing.
        """
        from PyQt6.QtCore import QEvent, Qt

        from kenforma.ui.sketch_power_trim import release_is_click
        from kenforma.ui.sketch_trim import KIND_TRIM

        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            self._trim_press = self._event_pixel(event)
            uv = self._uv_at_event(event)
            self._trim_samples = [uv] if uv is not None else []
            return True
        if kind == QEvent.Type.MouseMove:
            if getattr(self, '_trim_press', None) is None:
                return False
            uv = self._uv_at_event(event)
            if uv is not None:
                samples = getattr(self, '_trim_samples', None)
                if samples is None:
                    self._trim_samples = [uv]
                    samples = self._trim_samples
                else:
                    samples.append(uv)
                if self.trim_kind == KIND_TRIM and len(samples) >= 2:
                    self._apply_trim_stroke_preview(samples)
            return True
        if kind == QEvent.Type.MouseButtonRelease:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            release = self._event_pixel(event)
            press = getattr(self, '_trim_press', None)
            samples = list(getattr(self, '_trim_samples', ()) or ())
            uv = self._uv_at_event(event)
            self._trim_press = None
            self._trim_samples = []
            self._set_trim_preview(None)
            dx, dy = 0.0, 0.0
            if press is not None and release is not None:
                dx = release[0] - press[0]
                dy = release[1] - press[1]
            click = release_is_click(dx, dy)
            if not click:
                if self.trim_kind == KIND_TRIM and len(samples) >= 2:
                    self.sketchTrimmed.emit(('trim-stroke', None, samples))
                return True
            press_uv = samples[0] if samples else uv
            self.pick_overlay_trim(press_uv if press_uv is not None else uv)
            return True
        return False

    def _smart_dimension_event(self, event) -> bool:
        """Left button while Dimension is the tool. Moves are not swallowed."""
        from PyQt6.QtCore import QEvent, Qt

        handler = getattr(self, '_smart_dimension_handler', None)
        kind = event.type()
        if kind == QEvent.Type.MouseMove:
            # Hit-test the last painted padlock before the move updates
            # pointer_px, so the cursor-following badge is hoverable.
            self._apply_lock_badge_hover(event)
            if callable(handler):
                handler('move', event)
            return False
        if kind == QEvent.Type.MouseButtonPress:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            if callable(handler):
                handler('down', event)
            return True
        if kind == QEvent.Type.MouseButtonRelease:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            if callable(handler):
                handler('press', event)
            return True
        if kind == QEvent.Type.MouseButtonDblClick:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            if self._request_dimension_edit_at_event(event):
                return True
            if callable(handler):
                handler('dblclick', event)
            return True
        return False

    def _sketch_constraint_event(self, event) -> bool:
        """Press / release of the left button while a constraint or corner kind is on."""
        from PyQt6.QtCore import QEvent, Qt

        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress:
            return event.button() == Qt.MouseButton.LeftButton
        if kind == QEvent.Type.MouseMove:
            return False
        if kind == QEvent.Type.MouseButtonRelease:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            if self.corner_kind:
                self.pick_overlay_corner(self._uv_at_event(event))
                return True
            additive = bool(
                event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            self.pick_overlay_line(self._uv_at_event(event), additive=additive)
            return True
        return False

    @property
    def sketch_snap(self) -> bool:
        """True when drawing snaps to nearby marks."""
        return bool(getattr(self, '_sketch_snap', True))

    def set_sketch_snap(self, on: bool) -> None:
        self._sketch_snap = bool(on)
        if not self._sketch_snap:
            self._set_snap_lock(None)
            self._set_entity_hover(None)
            self._set_hv_inference(None)
        overlay = self._sketch_overlay()
        setter = getattr(overlay, 'set_snap_off', None) if overlay else None
        if callable(setter):
            setter(not self._sketch_snap)

    def _set_snap_lock(self, target) -> None:
        """Record the live snap, or None. Drives the overlay glyph."""
        self._snap_lock = target
        overlay = self._sketch_overlay()
        setter = getattr(overlay, 'set_snap_lock', None)
        if callable(setter):
            try:
                setter(target)
            except (AttributeError, RuntimeError, TypeError):
                pass

    def _ctrl_skips_snap(self, event) -> bool:
        try:
            return bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        except (AttributeError, RuntimeError, TypeError):
            return False

    def _set_hv_inference(self, kind) -> None:
        overlay = self._sketch_overlay()
        setter = getattr(overlay, 'set_hv_inference', None) if overlay else None
        if callable(setter):
            setter(kind)

    def _line_start_uv(self):
        """Fixed end of an in-progress line, or None."""
        session = getattr(self, '_draw_session', None)
        if session is None:
            return None
        draft = getattr(session, 'draft', None)
        if draft is not None and getattr(draft, 'kind', '') != 'line':
            return None
        if draft is not None and getattr(draft, 'kind', '') == 'line':
            return draft.start
        tool = str(getattr(self, '_sketch_tool', 'auto') or 'auto')
        if tool not in ('line', 'auto'):
            return None
        return getattr(session, '_press_uv', None)

    def _drag_fixed_uv(self, hover):
        """The un-dragged end of an endpoint-drag, or None."""
        line = getattr(hover, 'entity', None)
        role = str(getattr(getattr(hover, 'dot', None), 'role', '') or '')
        if line is None:
            return None
        if role == 'start':
            return getattr(line, 'end_uv', None)
        if role == 'end':
            return getattr(line, 'start_uv', None)
        return None

    def _allow_on_curve_snap(self, start_uv=None) -> bool:
        """On-curve is a placement snap, not a hover or idle select.

        Lead #3209: a curve body keeps ``hovered_name`` and CrossCursor
        unless a drawing tool is placing a point (Point, or the free
        end of a line / endpoint-drag, which pass ``start_uv``).
        """
        tool = str(getattr(self, '_sketch_tool', 'auto') or 'auto')
        if tool == 'point':
            return True
        return start_uv is not None

    def _chain_point_target(self, uv, carried):
        """Start target for a follow-on chain segment.

        The previous segment's end is already a named point in the
        file, so the next segment reuses it (no new point at the same
        coordinates). An H/V inference carried from the previous
        segment's end never applies to the new segment.
        """
        from kenforma.ui.sketch_snap import (
            KIND_ENDPOINT, KIND_POINT, hv_kind, pointer_snap)

        if hv_kind(carried):
            carried = None
        if uv is None or not self.sketch_snap:
            return carried
        try:
            _snapped, target = pointer_snap(
                uv, self.overlay_entities, skip=False, snap_on=True,
                px_per_m=self._sketch_px_per_m(uv), allow_on_curve=False)
        except Exception:  # noqa: BLE001 - keep the carried target
            return carried
        if target is None or target.kind not in (KIND_ENDPOINT, KIND_POINT):
            return carried
        if not target.point_name:
            return carried
        at = tuple(target.uv)
        if abs(at[0] - uv[0]) > 1e-12 or abs(at[1] - uv[1]) > 1e-12:
            return carried
        return target

    def _snap_uv(self, uv, *, skip: bool = False, start_uv=None):
        """Snap ``uv`` to a mark, tangent, or H/V, or return it unchanged.

        Point snap (endpoint / midpoint / centre / origin) wins over
        tangent, then H/V. ``start_uv`` is the other end of the
        in-progress line. ``_snap_start_target`` is the snap at that
        end (press, or the un-dragged end of an endpoint drag) so
        tangent inference can see the source arc or circle. On-curve
        runs only while placing a point in a drawing tool.
        """
        from kenforma.ui.sketch_entity_feedback import is_mark_kind
        from kenforma.ui.sketch_snap import hv_kind, pointer_snap, snap_hover

        if uv is None or skip or not self.sketch_snap:
            self._set_snap_lock(None)
            if getattr(self, '_draw_session', None) is not None:
                self._set_entity_hover(None)
            if not self._entity_hover_select_state():
                self._apply_entity_hover_cursor(None)
            self._set_hv_inference(None)
            return uv, None
        snapped, target = pointer_snap(
            uv, self.overlay_entities,
            start_uv=start_uv,
            start_target=self._snap_start_target,
            skip=False, snap_on=True,
            px_per_m=self._sketch_px_per_m(uv),
            allow_on_curve=self._allow_on_curve_snap(start_uv))
        if target is None:
            self._set_snap_lock(None)
            self._set_hv_inference(None)
            hover = getattr(self, '_entity_hover', None)
            kind = str(getattr(hover, 'kind', '') or '') if hover else ''
            if hover is not None and (
                    getattr(hover, 'dot', None) is not None
                    or is_mark_kind(kind)):
                self._set_entity_hover(None)
            if not self._entity_hover_select_state():
                self._apply_entity_hover_cursor(None)
            return uv, None
        inference = hv_kind(target)
        if inference:
            self._set_hv_inference(inference)
            self._set_snap_lock(None)
            if getattr(self, '_draw_session', None) is not None:
                self._set_entity_hover(None)
            return snapped, target
        self._set_hv_inference(None)
        hover = snap_hover(target)
        self._set_snap_lock(target)
        self._set_entity_hover(hover)
        self._apply_entity_hover_cursor(
            hover if self._entity_hover_select_state() else None)
        return snapped, target

    def _endpoint_under(self, uv):
        """Line endpoint under ``uv``, even when a named point sits there.

        ``entity_hover_at`` ranks OverlayPoint ahead of the line mark,
        so a Select drag on ``sk.line(A, B)`` would never start. Walk
        OverlayLine endpoints only.
        """
        from kenforma.ui.sketch_constraint import (
            OverlayLine, OverlayPoint, is_overlay_origin,
        )
        from kenforma.ui.sketch_entity_feedback import (
            DOT_ENDPOINT, DEFAULT_PX_PER_M, EntityHover, MARK_HIT_PX,
            _badge_for, _uv_pair, feedback_dots, hover_status, overlay_kind,
        )

        parsed = _uv_pair(uv)
        if parsed is None:
            return None
        scale = self._sketch_px_per_m(uv)
        if not scale or scale <= 0.0:
            scale = DEFAULT_PX_PER_M
        tol = MARK_HIT_PX / scale
        best = None
        best_d = float('inf')
        for item in self.overlay_entities or ():
            if not isinstance(item, OverlayLine):
                continue
            for dot in feedback_dots(item):
                if getattr(dot, 'kind', '') != DOT_ENDPOINT:
                    continue
                at = _uv_pair(dot.uv)
                if at is None:
                    continue
                dist = math.hypot(parsed[0] - at[0], parsed[1] - at[1])
                if dist > tol:
                    continue
                if dist < best_d - 1e-12:
                    best = (item, dot)
                    best_d = dist
        if best is None:
            for item in self.overlay_entities or ():
                if not isinstance(item, OverlayPoint) or not is_overlay_origin(item):
                    continue
                at = _uv_pair(item.uv)
                if at is None:
                    continue
                dist = math.hypot(parsed[0] - at[0], parsed[1] - at[1])
                if dist > tol:
                    continue
                dots = feedback_dots(item)
                best = (item, dots[0] if dots else None)
                break
        if best is None:
            return None
        entity, dot = best
        kind = overlay_kind(entity)
        return EntityHover(
            entity=entity,
            badge=_badge_for(kind, dot),
            kind=dot.kind,
            dot=dot,
            uv=parsed,
            status=hover_status(entity, kind, dot),
        )

    def set_sketch_tool(self, tool: str) -> None:
        """Pin the draw session to a gesture.

        ``auto`` is #510 (drag a line, click-radius a circle). ``arc``
        is centre-radius-sweep; ``rectangle`` is opposite-corner drag;
        ``center_rectangle`` is centre then corner;
        ``polygon`` is click vertices and click the first to close;
        ``slot`` is centre-to-centre then width; ``spline`` is click
        interpolation points, then the last to finish or the first
        to close; ``ellipse`` is centre-major-minor.
        Switching tools drops an in-progress stroke so Esc is not
        required to change kind, and clears a constraint, trim or
        split kind so the default draw path comes back.
        """
        from kenforma.ui.sketch_draw import SKETCH_TOOLS, TOOL_AUTO

        self.cancel_box_select()
        self.end_dof_tab_cycle()
        self._set_snap_lock(None)
        self._chain_start_target = None
        self._chain_has_start = False
        self._chain_committed = False
        self._smart_dimension = False
        self.set_constraint_kind(None)
        self.set_trim_kind(None)
        self._sketch_tool = tool if tool in SKETCH_TOOLS else TOOL_AUTO
        self._clear_chip_tooltips()
        session = getattr(self, '_draw_session', None)
        if session is not None:
            session.set_tool(self._sketch_tool)
            self._show_sketch_draft(session.draft)

    def set_sketch_draw_mode(self, on: bool) -> None:
        """Take the left button for drawing, or give it back.

        On only when the sitting frame is a plane the kernel will
        take — XY / XZ / YZ, an offset of those, or a named planar
        face. A cylinder never sits, so it never draws. Mutually
        exclusive with the gizmo and the section drag — all three are
        a left-button gesture.
        """
        from kenforma.ui.sketch_draw import (
            TOOL_AUTO, SketchDrawSession, can_author,
        )

        on = bool(on) and can_author(getattr(self, '_sketch_plane', None))
        self._sketch_draw_mode = on
        tool = getattr(self, '_sketch_tool', TOOL_AUTO)
        self._draw_session = SketchDrawSession(tool=tool) if on else None
        self._show_sketch_draft(None)
        self._chain_start_target = None
        self._chain_has_start = False
        self._chain_committed = False
        if not on:
            self._set_snap_lock(None)
        if on:
            if self.gizmo_mode:
                self.set_gizmo_mode(False)
            if self.section_drag_mode:
                self.set_section_drag_mode(False)

    def cancel_sketch_stroke(self) -> bool:
        """Esc: drop the in-progress entity. True when there was one."""
        self._set_snap_lock(None)
        self._chain_start_target = None
        self._chain_has_start = False
        self._chain_committed = False
        session = getattr(self, '_draw_session', None)
        if session is None or not session.cancel():
            return False
        self._show_sketch_draft(None)
        self._set_hv_inference(None)
        return True

    def end_sketch_chain(self) -> bool:
        """Double-click: stop a Line / Centerline chain. Clears the snap glyph."""
        self._set_snap_lock(None)
        self._chain_start_target = None
        self._chain_has_start = False
        self._chain_committed = False
        session = getattr(self, '_draw_session', None)
        ender = getattr(session, 'end_chain', None)
        if not callable(ender) or not ender():
            return False
        self._show_sketch_draft(None)
        return True

    def _show_sketch_draft(self, draft) -> None:
        overlay = self._sketch_overlay()
        if overlay is None:
            return
        try:
            if draft is None and hasattr(overlay, 'clear_draft'):
                overlay.clear_draft()
            elif hasattr(overlay, 'set_draft'):
                overlay.set_draft(draft)
            session = getattr(self, '_draw_session', None)
            chains = getattr(session, 'transform_preview', ()) or ()
            shown = chains if draft is not None else ()
            setter = getattr(overlay, 'set_offset_preview', None)
            if callable(setter):
                setter(shown)
            for preview in (getattr(self, '_previews', {}) or {}).values():
                paint = getattr(preview, 'set_transform_preview', None)
                if callable(paint):
                    paint(shown)
        except (AttributeError, RuntimeError, TypeError):  # pragma: no cover
            pass
        hint_cb = getattr(self, '_on_sketch_hint', None)
        session = getattr(self, '_draw_session', None)
        if callable(hint_cb) and session is not None:
            hint_cb(getattr(session, 'status_hint', '') or '')

    def _uv_at_event(self, event):
        """Sketch UV under a mouse event, or None.

        Writes ``_last_gl_hover_pos`` from this event (must be GL-local).
        """
        placed = getattr(self, '_sketch_plane', None)
        frame = getattr(placed, 'frame', None)
        if frame is None:
            return None
        gl = getattr(self, '_gl_widget', None)
        camera = getattr(gl, '_camera', None)
        if gl is None or camera is None:
            return None
        try:
            pos = event.position()
            px, py = float(pos.x()), float(pos.y())
            width = float(gl.width())
            height = float(gl.height())
            cam_pos = camera.position()
            target = camera.target
            fov = float(camera.fov)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return None
        self._last_gl_hover_pos = pos
        from kenforma.ui.sketch_draw import uv_at_pixel
        return uv_at_pixel(px, py, width, height, cam_pos, target, fov, frame)

    def _event_pixel(self, event):
        try:
            pos = event.position()
            return (float(pos.x()), float(pos.y()))
        except (AttributeError, RuntimeError, TypeError):
            return None

    def _feed_draw_session(self, session, uv, skip=False) -> None:
        """Bind overlay hits only when the cached tuple changes."""
        entities = self.overlay_entities
        if getattr(session, 'entities', None) is not entities:
            session.entities = entities
        selected = getattr(self, 'selected_overlay_lines', ()) or ()
        if getattr(session, 'selection', None) is not selected:
            session.selection = selected
        if uv is not None:
            session.px_per_m = self._sketch_px_per_m(uv)
        session.sketch_snap = bool(self.sketch_snap)
        session.snap_skip = bool(skip)

    def _sketch_draw_event(self, event) -> bool:
        """Press, move and release of the left button while drawing.

        Middle-drag orbits and right-drag pans (SolidWorks / Fusion).
        Draw tools consume only left-button input; a hover with no
        button still updates the draft preview.
        """
        from PyQt6.QtCore import QEvent, Qt

        if self._endpoint_drag_event(event):
            return True
        if getattr(self, '_sketch_tool', '') == 'select':
            return self._sketch_select_event(event)
        if getattr(self, '_sketch_tool', '') == 'dynamic_mirror':
            return self._dynamic_mirror_pick_event(event)
        if getattr(self, '_sketch_tool', '') in (
                'convert_entities', 'close_to_model'):
            # Model edge/face pick must see the click. Consuming it
            # here left the status prompt with no way to select.
            return False
        session = getattr(self, '_draw_session', None)
        if session is None or not self.sketch_draw_mode:
            return False
        kind = event.type()
        if kind == QEvent.Type.MouseButtonDblClick:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            if self._request_dimension_edit_at_event(event):
                return True
            if self._request_text_edit_at_event(event):
                return True
            tool = str(getattr(self, '_sketch_tool', '') or '')
            if tool in ('line', 'centerline'):
                session = getattr(self, '_draw_session', None)
                if session is not None and getattr(session, 'pending', False):
                    self.end_sketch_chain()
                    return True
            if tool in ('point', 'text'):
                return True
            if self._overlay_entity_at_event(event) is None:
                self.sketchExitRequested.emit()
                return True
            return False
        if kind == QEvent.Type.MouseButtonPress:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            skip = self._ctrl_skips_snap(event)
            uv, target = self._snap_uv(self._uv_at_event(event), skip=skip)
            self._snap_skip_start = skip
            self._snap_start_target = None if skip else target
            if getattr(session, '_line_start', None) is None:
                self._chain_start_target = None if skip else target
                self._chain_has_start = True
            elif getattr(self, '_chain_has_start', False):
                self._chain_start_target = self._chain_point_target(
                    session._line_start, self._chain_start_target)
            self._feed_draw_session(session, uv, skip=skip)
            session.press(uv, self._event_pixel(event))
            self._show_sketch_draft(session.draft)
            return True
        if kind == QEvent.Type.MouseMove:
            try:
                buttons = event.buttons()
            except (AttributeError, RuntimeError, TypeError):
                buttons = Qt.MouseButton.NoButton
            # #3283: middle-drag must reach camera orbit. Returning
            # True here used to swallow every move in draw mode.
            if buttons & (
                    Qt.MouseButton.MiddleButton | Qt.MouseButton.RightButton):
                return False
            skip = self._ctrl_skips_snap(event)
            uv, target = self._snap_uv(
                self._uv_at_event(event), skip=skip,
                start_uv=self._line_start_uv())
            self._feed_draw_session(session, uv, skip=skip)
            session.move(uv, self._event_pixel(event))
            self._show_sketch_draft(session.draft)
            return True
        if kind == QEvent.Type.MouseButtonRelease:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            skip = self._ctrl_skips_snap(event)
            uv, target = self._snap_uv(
                self._uv_at_event(event), skip=skip,
                start_uv=self._line_start_uv())
            self._snap_skip_end = skip
            self._snap_end_target = None if skip else target
            self._feed_draw_session(session, uv, skip=skip)
            stroke = session.release(uv, self._event_pixel(event))
            self._show_sketch_draft(session.draft)
            self._set_hv_inference(None)
            if stroke is not None:
                tool = str(getattr(self, '_sketch_tool', '') or '')
                if tool in ('line', 'centerline', 'point'):
                    self._set_snap_lock(None)
                self.sketchDrawn.emit(stroke)
            return True
        return False

    def _sketch_select_event(self, event) -> bool:
        """Left-click select / toggle / add / clear while the tool is Select."""
        from PyQt6.QtCore import QEvent, Qt

        if getattr(self, '_sketch_plane', None) is None:
            return False
        try:
            if event.modifiers() & Qt.KeyboardModifier.AltModifier:
                return False
        except (AttributeError, RuntimeError, TypeError):
            pass
        kind = event.type()
        if kind == QEvent.Type.MouseButtonDblClick:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            if self._request_dimension_edit_at_event(event):
                return True
            if self._request_text_edit_at_event(event):
                return True
            if self._overlay_entity_at_event(event) is None:
                self.sketchExitRequested.emit()
                return True
            return True
        if kind == QEvent.Type.MouseButtonPress:
            return event.button() == Qt.MouseButton.LeftButton
        if kind == QEvent.Type.MouseMove:
            self._note_dimension_hover(event)
            return False
        if kind == QEvent.Type.MouseButtonRelease:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            self._apply_overlay_left_click_selection(event)
            return True
        return False

    def _sitting_dimension_at(self, uv):
        """The sitting sketch's dimension at UV metres, or None."""
        from kenforma.ui.sketch_click import dimension_under
        from kenforma.ui.sketch_dof import sitting_sketch

        return dimension_under(
            sitting_sketch(
                getattr(self, '_part', None), self.sketch_plane,
                feature=getattr(self, '_sitting_feature', None)),
            '', self.sketch_plane, uv)

    def _request_dimension_edit_at_event(self, event) -> bool:
        """Double-click a label: emit edit. True when a dimension was under it."""
        dim = self._sitting_dimension_at(self._uv_at_event(event))
        if dim is None:
            return False
        from kenforma.ui.sketch_dof import sitting_sketch

        self.sketch_dimension_edit_requested.emit(
            int(dim.index),
            sitting_sketch(
                getattr(self, '_part', None), self.sketch_plane,
                feature=getattr(self, '_sitting_feature', None)))
        return True

    def _request_text_edit_at_event(self, event) -> bool:
        """Double-click sketch text: emit edit. True when text was under it."""
        from kenforma.ui.sketch_constraint import OverlayText

        entity = self._overlay_entity_at_event(event)
        if not isinstance(entity, OverlayText):
            return False
        self.sketchTextEditRequested.emit(entity)
        return True

    def _note_dimension_hover(self, event) -> None:
        dim = self._sitting_dimension_at(self._uv_at_event(event))
        overlay = self._sketch_overlay()
        setter = getattr(overlay, 'set_dimension_hover', None)
        if callable(setter):
            setter(None if dim is None else dim.index)

    def dynamic_mirror_session(self):
        """Armed Dynamic Mirror axis. Created on first use."""
        session = getattr(self, '_dynamic_mirror', None)
        if session is None:
            from kenforma.ui.sketch_dynamic_mirror import DynamicMirrorSession
            session = self._dynamic_mirror = DynamicMirrorSession()
        return session

    def _dynamic_mirror_pick_event(self, event) -> bool:
        """Left-click picks the axis line. Not a drawing stroke."""
        from PyQt6.QtCore import QEvent, Qt

        kind = event.type()
        if kind == QEvent.Type.MouseButtonRelease:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            entity = self._overlay_entity_at_event(event)
            cb = getattr(self, '_on_dynamic_mirror_pick', None)
            if not callable(cb):
                raise RuntimeError(
                    'Dynamic Mirror pick has no window handler.')
            cb(entity)
            return True
        if kind == QEvent.Type.MouseButtonPress:
            return event.button() == Qt.MouseButton.LeftButton
        if kind == QEvent.Type.MouseMove:
            return bool(event.buttons() & Qt.MouseButton.LeftButton)
        return False

    def _overlay_entity_at_event(self, event):
        """The overlay entity under ``event``, or None."""
        from kenforma.ui.sketch_constraint import (
            OverlayCircle, OverlayLine, OverlayPoint, OverlayText,
        )
        from kenforma.ui.sketch_entity_feedback import entity_hover_at

        uv = self._uv_at_event(event)
        if uv is None:
            return None
        hover = entity_hover_at(
            uv, self.overlay_entities, px_per_m=self._sketch_px_per_m(uv))
        entity = getattr(hover, 'entity', None) if hover is not None else None
        if isinstance(entity, OverlayText):
            return entity
        if isinstance(entity, (OverlayLine, OverlayPoint, OverlayCircle)):
            from kenforma.ui.sketch_click import construction_alias
            return construction_alias(entity, self.overlay_entities)
        return None

    def _apply_overlay_left_click_selection(self, event) -> None:
        """Release-priority left-click: replace, Ctrl-toggle, Shift-add, or clear."""
        from PyQt6.QtCore import Qt

        from kenforma.ui.sketch_click import left_click_selection

        try:
            mods = event.modifiers()
            ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
            shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        except (AttributeError, RuntimeError, TypeError):
            ctrl = False
            shift = False
        entity = self._overlay_entity_at_event(event)
        self.set_selected_overlay_lines(left_click_selection(
            self.selected_overlay_lines, entity, ctrl=ctrl, shift=shift))
        if entity is None:
            self.clear_relation_selection()

    def _apply_overlay_right_click_selection(self) -> None:
        """Release-priority right-click: keep a hit already selected, else replace."""
        from kenforma.ui.sketch_click import clicked_selection

        clicked = getattr(self, '_last_menu_overlay', None)
        if clicked is None:
            return
        self.set_selected_overlay_lines(
            clicked_selection(self.selected_overlay_lines, clicked))

    def _endpoint_drag_event(self, event) -> bool:
        """Select-tool drag of an existing endpoint onto a snap target."""
        from PyQt6.QtCore import QEvent, Qt

        from kenforma.ui.sketch_snap import (
            EndpointDrag, SnapTarget, snap_target_from_dot,
        )

        tool = str(getattr(self, '_sketch_tool', 'auto') or 'auto')
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            if tool != 'select':
                return False
            uv = self._uv_at_event(event)
            hover = self._endpoint_under(uv)
            if hover is None:
                return False
            pixel = self._event_pixel(event)
            self._endpoint_press = (hover, self._ctrl_skips_snap(event), pixel)
            self._endpoint_drag = None
            return False
        if kind == QEvent.Type.MouseMove:
            press = getattr(self, '_endpoint_press', None)
            pending = getattr(self, '_endpoint_drag', None)
            if pending is None and press is not None:
                start = press[2]
                now = self._event_pixel(event)
                if start is None or now is None:
                    return False
                dx = now[0] - start[0]
                dy = now[1] - start[1]
                if math.hypot(dx, dy) < GIZMO_MIN_DRAG_PX:
                    return False
                self._endpoint_drag = press
                pending = press
            if pending is None:
                return False
            skip = pending[1] or self._ctrl_skips_snap(event)
            hover = pending[0]
            fixed = self._drag_fixed_uv(hover)
            if skip:
                self._snap_start_target = None
            elif fixed is not None:
                from kenforma.ui.sketch_snap import snap_target_at
                self._snap_start_target = snap_target_at(
                    fixed, self.overlay_entities,
                    px_per_m=self._sketch_px_per_m(fixed),
                    allow_on_curve=False)
            uv, target = self._snap_uv(
                self._uv_at_event(event), skip=skip, start_uv=fixed)
            if fixed is not None and uv is not None:
                from kenforma.ui.sketch_draw import SketchDraft
                self._show_sketch_draft(SketchDraft('line', fixed, uv))
            return True
        if kind == QEvent.Type.MouseButtonRelease:
            pending = getattr(self, '_endpoint_drag', None)
            self._endpoint_drag = None
            self._endpoint_press = None
            self._show_sketch_draft(None)
            self._set_hv_inference(None)
            if pending is None:
                return False
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            hover, skip = pending[0], pending[1]
            skip = skip or self._ctrl_skips_snap(event)
            if skip:
                self._snap_start_target = None
            uv, target = self._snap_uv(
                self._uv_at_event(event), skip=skip,
                start_uv=self._drag_fixed_uv(hover))
            self._set_snap_lock(None)
            from kenforma.ui.sketch_constraint import is_overlay_origin
            entity = getattr(hover, 'entity', None)
            if is_overlay_origin(entity):
                if target is None:
                    at = uv or (0.0, 0.0)
                    target = SnapTarget(kind='point', uv=tuple(at))
                drag = EndpointDrag(
                    line=entity,
                    role='origin',
                    point_name='origin',
                    from_uv=(0.0, 0.0),
                    target=target,
                )
                self.sketchSnapDragged.emit((drag, skip))
                return True
            if target is None:
                return True
            line = entity
            dot = getattr(hover, 'dot', None)
            if line is None or dot is None:
                return True
            point_name = ''
            if getattr(dot, 'role', '') == 'start':
                point_name = getattr(line, 'start_name', '') or ''
            elif getattr(dot, 'role', '') == 'end':
                point_name = getattr(line, 'end_name', '') or ''
            drag = EndpointDrag(
                line=line,
                role=str(getattr(dot, 'role', '') or ''),
                point_name=point_name,
                from_uv=tuple(dot.uv),
                target=target,
            )
            self.sketchSnapDragged.emit((drag, skip))
            return True
        return False

    def _sketch_overlay(self):
        """The GL widget's SketchOverlay, or None."""
        gl = getattr(self, '_gl_widget', None)
        if gl is None:
            return None
        return getattr(gl, '_overlay', None)

    def _reapply_section(self) -> None:
        """Put the cut back after a run.

        A section that vanished on every F5 would be useless in exactly
        the loop this application is built around — you section a part
        *because* you are about to change what is under the cut. The
        plane is re-sent rather than assumed to have survived because a
        GL widget rebuilt for any reason comes back with no clip, and
        because a plane the new geometry cannot take should drop out of
        the menu rather than linger.
        """
        plane = getattr(self, '_section_plane', None)
        if plane is None:
            return
        self._section_plane = None
        if self.set_section_plane(plane):
            return
        # The new geometry will not take it. The mode goes with the
        # plane, or a left-drag would stay off the widget with nothing
        # left for it to move.
        self.set_section_drag_mode(False)
        self.section_changed.emit(None)

    def _sitting_sketch_state(self):
        """Plane, draw flag, tool, and sketch modes to put back after a Run.

        ``clear_sketch_plane`` re-arms the default draw tool and drops
        constraint, Trim, and Smart Dimension. A mid-sketch Run must
        keep whichever of those was sitting — the same preserve as
        the plane itself (#3182 / #3186). The draw session (a Line
        click-click chain) is parked separately — see
        :meth:`_park_draw_session` (#3419).
        """
        return (
            getattr(self, '_sketch_plane', None),
            bool(getattr(self, '_sketch_draw_mode', False)),
            getattr(self, '_sketch_tool', 'auto'),
            getattr(self, '_constraint_kind', None),
            getattr(self, '_trim_kind', None),
            bool(getattr(self, '_smart_dimension', False)),
            getattr(self, '_corner_kind', None),
        )

    def _park_draw_session(self):
        """Detach the draw session so ``clear_sketch_plane`` cannot cancel it.

        Each Line / Centerline segment write runs ``load_part``, which
        calls ``clear_sketch_plane``. That path hits
        ``set_constraint_kind(None)`` and ``set_trim_kind(None)``,
        both of which ``session.cancel()``, then
        ``set_sketch_draw_mode(False)``, which drops the object. The
        click-click chain lives on this session (``_line_start``,
        ``construction``). Park it only across a re-run the segment
        write itself triggered (``_keep_draw_session``). Ctrl+Z, F5,
        and a hand edit must still cancel, or the next click continues
        from a point that is gone (#3419 / #3424 B1).
        """
        if not getattr(self, '_keep_draw_session', False):
            return None
        session = getattr(self, '_draw_session', None)
        parked = (
            session,
            getattr(self, '_chain_start_target', None),
            bool(getattr(self, '_chain_has_start', False)),
            bool(getattr(self, '_chain_committed', False)),
        )
        self._draw_session = None
        return parked

    def _unpark_draw_session(self, parked) -> None:
        """Put a parked Line / Centerline session back after a re-run."""
        if not parked:
            return
        session, chain_start, chain_has, chain_committed = parked
        if session is None or not getattr(self, '_sketch_draw_mode', False):
            return
        self._draw_session = session
        self._chain_start_target = chain_start
        self._chain_has_start = bool(chain_has)
        self._chain_committed = bool(chain_committed)
        draft = getattr(session, 'draft', None)
        self._show_sketch_draft(draft)

    def _reapply_sketch_plane(self, sitting, draw_on: bool,
                              tool: str | None = None,
                              constraint_kind: str | None = None,
                              trim_kind: str | None = None,
                              smart_dimension: bool = False,
                              corner_kind: str | None = None) -> None:
        """Put a writable-plane overlay back after a run.

        A writable plane comes back so a second stroke does not
        re-pick. Re-pin uses ``sitting.sketch_lineno`` plus a
        plane check, not a function name or list index (#3373 / #3235).
        """
        from kenforma.ui.sketch_draw import can_author

        if sitting is None or not can_author(sitting):
            return
        if tool is not None:
            self._sketch_tool = tool
        if not self.set_sketch_plane(sitting):
            return
        if draw_on:
            self.set_sketch_draw_mode(True)
        if smart_dimension:
            self.set_smart_dimension(True)
        elif trim_kind:
            self.set_trim_kind(trim_kind)
        elif constraint_kind:
            self.set_constraint_kind(constraint_kind)
        elif corner_kind:
            self.set_corner_kind(corner_kind)

    @property
    def section_drag_mode(self) -> bool:
        """Whether a left-drag on the 3D view moves the section offset."""
        return bool(getattr(self, '_section_drag_mode', False))

    def set_section_drag_mode(self, on: bool) -> None:
        """Turn the drag-the-cut gesture on, and take the left button.

        A mode, like the feature gizmo, and mutually exclusive with it:
        both are a left-drag up and down, and a viewport where the same
        gesture sometimes moved a plane and sometimes rewrote a file
        would be a viewport nobody could trust. Turning this on with no
        section in effect does nothing — there is no plane to move.
        """
        on = bool(on) and getattr(self, '_section_plane', None) is not None
        self._section_drag_mode = on
        self._section_press = None
        if on and self.gizmo_mode:
            self.set_gizmo_mode(False)
        gl = getattr(self, '_gl_widget', None)
        if gl is not None:
            try:
                # The gizmo's cursor survives this one being turned off:
                # clearing a section while the gizmo is on must not
                # leave the arrow over a widget that still drags.
                gl.setCursor(Qt.CursorShape.SizeVerCursor
                             if on or self.gizmo_mode
                             else Qt.CursorShape.ArrowCursor)
            except (AttributeError, RuntimeError):  # pragma: no cover
                pass

    def _section_span(self):
        """How far the offset may be dragged, from the part's own extent.

        None when there is no part or its bounding box cannot be had —
        an assembly, a Part without ``bbox_si``, a run that failed. The
        drag then moves unclamped, which is the right refusal: the user
        can see where the plane went and the menu puts it back.
        """
        from kenforma.ui.section_plane import offset_span

        part = getattr(self, '_part', None)
        plane = getattr(self, '_section_plane', None)
        if part is None or plane is None:
            return None
        try:
            bbox = part.bbox_si()
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return None
        return offset_span(bbox, plane.normal)

    def _section_event(self, event) -> bool:
        """Press, drag and release, as a move of the cut along its normal.

        The same shape as :meth:`_gizmo_event` and for the same reason —
        up is more, mm come from :meth:`mm_per_pixel` — but it applies
        the result here instead of emitting it, because the plane is
        this widget's own state and nothing upstream has to hold it.
        """
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            self._section_press = event.position().y()
            return True
        if kind == QEvent.Type.MouseMove:
            start = getattr(self, '_section_press', None)
            if start is None:
                return False
            self._move_section(start - event.position().y())
            self._section_press = event.position().y()
            return True
        if kind == QEvent.Type.MouseButtonRelease:
            start = getattr(self, '_section_press', None)
            self._section_press = None
            return start is not None \
                and event.button() == Qt.MouseButton.LeftButton
        return False

    def _move_section(self, moved_px: float) -> None:
        """Apply one step of a section drag, in pixels.

        Continuous, unlike the feature gizmo: that one waits for the
        release because it rewrites a file and a file rewritten sixty
        times a second is a file nobody can undo. This one only changes
        a picture, and a cut that did not move until you let go would be
        a cut you could not aim.
        """
        from kenforma.ui.section_plane import nudged

        plane = getattr(self, '_section_plane', None)
        if plane is None:
            return
        per_pixel = self.mm_per_pixel()
        if per_pixel is None:
            self.status_message.emit(
                'The 3D view cannot say how far a pixel is, so the cut '
                'cannot be dragged. Run the part again (F5).')
            return
        moved = nudged(plane, moved_px * per_pixel, self._section_span())
        if moved.offset_m != plane.offset_m:
            self.set_section_plane(moved)

    def _gizmo_event(self, event) -> bool:
        """Press, drag and release on the 3D view, as one delta.

        True when the event was taken, which is what keeps it away from
        the GL widget's own mouse handling. Up is longer: a feature
        growing as the mouse rises is the mapping nobody has to learn,
        and it is the sign that would be wrong if it were taken straight
        off the event, whose Y runs down.
        """
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            self._gizmo_press = event.position().y()
            return True
        if kind == QEvent.Type.MouseMove:
            return getattr(self, '_gizmo_press', None) is not None
        if kind == QEvent.Type.MouseButtonRelease:
            start = getattr(self, '_gizmo_press', None)
            self._gizmo_press = None
            if start is None or event.button() != Qt.MouseButton.LeftButton:
                return False
            per_pixel = self.mm_per_pixel()
            if per_pixel is None:
                self.status_message.emit(
                    'The 3D view cannot say how far a pixel is, so a drag '
                    'has no length. Run the part again (F5).')
                return True
            moved = start - event.position().y()
            if abs(moved) < GIZMO_MIN_DRAG_PX:
                return True             # a click that wobbled
            self.feature_drag_delta.emit(moved * per_pixel)
            return True
        return False

    # ── U2 step 1: the right button, split three ways ─────────────────────────
    #
    # Andrew's first defect: a right-click opened the wheel *and* started
    # the pan, and the two fought. They were both right separately — the
    # GL widget pans on any right-button move, with no dead zone and no
    # press/hold discrimination, and this filter turned the same press
    # into a menu. Neither could tell which gesture it was, because
    # nothing was deciding.
    #
    # This decides. Press is held; what happens next says what it was:
    #
    #   released inside the dead zone  → context menu
    #   still held past RIGHT_HOLD_MS  → radial
    #   moved past the dead zone       → pan, unchanged
    #
    # The press is swallowed until then, which is what stops the pan
    # starting under a menu. When it *is* a pan, the press is handed to
    # the GL widget's own ``mousePressEvent`` so the pan runs on their
    # code, with their signs and their scaling, from the point the drag
    # was recognised rather than from the press — no jump.

    def _right_state(self) -> str:
        return getattr(self, '_right_phase', '') or ''

    def _end_right_gesture(self) -> None:
        timer = getattr(self, '_right_timer', None)
        if timer is not None:
            timer.stop()
        self._right_phase = ''
        self._right_press = None

    def _start_right_gesture(self, event) -> None:
        from PyQt6.QtCore import QTimer

        timer = getattr(self, '_right_timer', None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._on_right_held)
            self._right_timer = timer
        self._right_phase = 'pending'
        self._right_press = event.position().toPoint()
        self._right_at = self._right_press
        self._flick_origin = None
        timer.start(RIGHT_HOLD_MS)

    def _on_right_held(self) -> None:
        """The button stayed still long enough. Open the radial.

        The flick origin is the pointer at this moment, not the original
        press. A move after the hold counts from here, including one
        that arrives before the ring has painted.
        """
        if self._right_state() != 'pending':
            return
        self._right_phase = 'radial'
        origin = getattr(self, '_right_at', None) or self._right_press
        self._flick_origin = origin
        gl = getattr(self, '_gl_widget', None)
        where = origin
        try:
            where = gl.mapToGlobal(origin)
        except (AttributeError, RuntimeError):     # pragma: no cover
            pass
        self.viewport_radial_requested.emit(where)

    def _hand_the_press_to_the_viewport(self, event) -> None:
        """Start the GL widget's own pan, from here.

        Its ``mousePressEvent`` rather than its attributes: the handler
        is the contract, the two fields it sets are not, and a synthetic
        press keeps working if they change how a drag is tracked. The
        position is where the drag was *recognised*, so the first pan
        step is from there and the view does not jump by the dead zone.
        """
        from PyQt6.QtGui import QMouseEvent

        gl = getattr(self, '_gl_widget', None)
        if gl is None:
            return
        local = event.position()
        try:
            press = QMouseEvent(
                QEvent.Type.MouseButtonPress, local,
                event.globalPosition(),
                Qt.MouseButton.RightButton, Qt.MouseButton.RightButton,
                Qt.KeyboardModifier.NoModifier)
            gl.mousePressEvent(press)
        except (AttributeError, RuntimeError, TypeError):  # pragma: no cover
            pass

    def _smart_dimension_takes_right_click(self) -> bool:
        """True when a still right-click is the tool's, not the menu.

        Placing a label locks orientation. The value box owns the
        click so a typed number is not dropped on the canvas menu.
        A right-drag never asks this.
        """
        if not getattr(self, 'smart_dimension', False):
            return False
        session = getattr(self, '_smart_session', None)
        if session is None:
            handler = getattr(self, '_smart_dimension_handler', None)
            session = getattr(
                getattr(handler, '__self__', None), '_smart_session', None)
        if session is None or not getattr(session, 'picks', None):
            return False
        from kenforma.ui.sketch_smart_dimension import PLACING, VALUE
        return str(getattr(session, 'state', '') or '') in (PLACING, VALUE)

    def _right_button_event(self, event) -> bool:
        """Press, move and release of the right button. True when taken."""
        kind = event.type()

        if kind == QEvent.Type.MouseButtonPress:
            self._start_right_gesture(event)
            return True

        if kind == QEvent.Type.MouseMove:
            phase = self._right_state()
            if phase == 'pending':
                start = self._right_press
                now = event.position().toPoint()
                self._right_at = now
                nxt = right_move_phase(
                    phase, now.x() - start.x(), now.y() - start.y(),
                    sketch_active=getattr(self, '_sketch_plane', None)
                    is not None)
                if nxt == 'pending':
                    return True             # a wobble, not a pan
                if nxt == 'panning':
                    timer = getattr(self, '_right_timer', None)
                    if timer is not None:
                        timer.stop()
                    self._right_phase = 'panning'
                    self._hand_the_press_to_the_viewport(event)
                    return False
                self._on_right_held()
                return True
            if phase == 'panning':
                return False                # every move after it, too
            return True                     # radial is up; do not disturb it

        if kind == QEvent.Type.MouseButtonRelease:
            phase = self._right_state()
            press = self._right_press
            self._end_right_gesture()
            if phase == 'pending':
                # #3357. A still click locks orientation only while a
                # Smart Dimension label is being placed. Every other
                # right-click is the sketch menu; a right-drag never
                # reaches here (it already became a pan). Corner cancel
                # is after that, and only when a CornerSession is
                # armed — the two cannot both be on
                # (set_smart_dimension / set_corner_kind).
                if self._smart_dimension_takes_right_click():
                    handler = getattr(self, '_smart_dimension_handler', None)
                    if callable(handler):
                        handler('right', event)
                    return True
                if getattr(self, '_corner_session', None) is not None:
                    self.cancel_corner_session()
                    return True
                # U2 step 3. What the cursor was over decides what the
                # menu carries, so the pick happens here — at the press
                # position, not the release, because those differ by up
                # to the dead zone and the user aimed with the press.
                self._pick_menu_target(press)
                self._apply_overlay_right_click_selection()
                where = press
                gl = getattr(self, '_gl_widget', None)
                try:
                    where = gl.mapToGlobal(press)
                except (AttributeError, RuntimeError):   # pragma: no cover
                    pass
                self.viewport_menu_requested.emit(where)
                return True
            if phase == 'panning':
                return False                # the widget ends its own drag
            return True                     # the radial already had it

        return False

    def focusNextPrevChild(self, next: bool) -> bool:  # noqa: N802
        """Tab leaves this pane unless a DOF chip click armed a cycle.

        Lead S2. An active tool, a child editor, and an under-constrained
        sketch that nobody clicked do not qualify: ``dof_tab_allowed``
        is false and Qt moves focus. #2696 gates the same way, on the
        viewport or its GL child having focus. The app filter keeps Tab
        on the Smart Dimension value box before this runs.
        """
        from PyQt6.QtWidgets import QApplication

        from kenforma.ui.viewport_keys import dof_tab_allowed

        try:
            focus = QApplication.focusWidget()
        except (AttributeError, RuntimeError):
            focus = None
        if dof_tab_allowed(self, focus):
            session = getattr(self, '_dof', None)
            if session is not None and session.tab_should_cycle():
                self._cycle_dof(forward=bool(next))
                return True
        return super().focusNextPrevChild(next)

    def note_dof_select(self) -> None:
        """The user sat the overlay on a plane. Bumps the generation."""
        from kenforma.ui.sketch_dof import sitting_sketch
        self._prepare_dof_for_sketch()
        self._dof.select_sketch(sitting_sketch(
            self._part, self.sketch_plane,
            feature=getattr(self, '_sitting_feature', None)))
        self._schedule_dof_delivery()

    def note_dof_stroke(self) -> None:
        """A committed stroke. The diagnosis waits for this run's load."""
        self._dof.commit_stroke()
        self._schedule_dof_delivery()

    def note_dof_constraint(self) -> None:
        """A committed constraint. The diagnosis waits for this run's load."""
        self._dof.commit_constraint()
        self._schedule_dof_delivery()

    def note_dof_remove(self) -> None:
        """Remove bumped the generation so the next load diagnoses again."""
        self._dof.commit_remove()
        self._schedule_dof_delivery()

    def _note_dof_load(self) -> None:
        from kenforma.ui.sketch_dof import sitting_sketch
        self._dof.load_part(sitting_sketch(
            self._part, self.sketch_plane,
            feature=getattr(self, '_sitting_feature', None)))
        self._schedule_dof_delivery()

    def _schedule_dof_delivery(self) -> None:
        self._publish_dof_chrome()
        if self._dof.queued is None:
            return
        self._arm_dof_timeout()
        self._arm_dof_timer()

    def _arm_dof_timer(self) -> None:
        try:
            from PyQt6.QtCore import QTimer
            timer = getattr(self, '_dof_deliver_timer', None)
            if timer is None:
                timer = QTimer(self)
                timer.setSingleShot(True)
                timer.timeout.connect(self._deliver_dof)
                self._dof_deliver_timer = timer
            if timer.isActive():
                return
            timer.start(0)
        except (ImportError, RuntimeError):
            self._deliver_dof()

    def _dof_result_bridge(self):
        from kenforma.ui.qt_alive import qt_alive
        bridge = getattr(self, '_dof_bridge', None)
        if bridge is not None and qt_alive(bridge):
            return bridge
        from PyQt6.QtCore import QObject, Qt, pyqtSignal
        from PyQt6.QtWidgets import QApplication
        import weakref

        class _Bridge(QObject):
            finished = pyqtSignal(int, object, object)

        host = QApplication.instance()
        bridge = _Bridge(host)
        viewport = weakref.ref(self)

        def deliver(generation, report, error):
            vp = viewport()
            if vp is None or not qt_alive(vp):
                return
            vp._on_dof_worker_done(generation, report, error)

        bridge.finished.connect(deliver, Qt.ConnectionType.QueuedConnection)
        self._dof_bridge = bridge
        return bridge

    def _dof_uses_process(self) -> bool:
        """True when diagnosis runs in ``kenforma.ui.dof_process``."""
        from kenforma.ui.sketch_dof import _entity_dof
        if getattr(self, '_dof_worker_action', None):
            return True
        return self._dof._diagnose_fn is _entity_dof

    def _dof_thread_alive(self) -> bool:
        thread = getattr(self, '_dof_worker_thread', None)
        return thread is not None and thread.is_alive()

    def _dof_worker_live(self) -> bool:
        if self._dof_thread_alive():
            return True
        return bool(getattr(self, '_dof_proc_busy', False))

    def _dof_process_running(self) -> bool:
        try:
            from PyQt6.QtCore import QProcess
        except ImportError:
            return False
        proc = getattr(self, '_dof_proc', None)
        return proc is not None and proc.state() != QProcess.ProcessState.NotRunning

    def _stop_dof_timeout(self) -> None:
        timer = getattr(self, '_dof_timeout_timer', None)
        if timer is None:
            return
        try:
            timer.stop()
        except RuntimeError:
            pass

    def _stop_dof_watch(self) -> None:
        timer = getattr(self, '_dof_watch_timer', None)
        if timer is None:
            return
        try:
            timer.stop()
        except RuntimeError:
            pass

    def _dof_startup_limit(self) -> float:
        import os
        raw = os.environ.get('KENFORMA_DOF_STARTUP_S')
        if raw:
            try:
                return float(raw)
            except ValueError:
                pass
        return DOF_CHILD_STARTUP_S

    def _stop_dof_startup(self) -> None:
        timer = getattr(self, '_dof_startup_timer', None)
        if timer is not None:
            try:
                timer.stop()
            except RuntimeError:
                pass
        self._dof_startup_mono = None

    def _arm_dof_startup_deadline(self) -> None:
        """Bound from ``start()``. Does not reset an already-running clock."""
        import time
        try:
            from PyQt6.QtCore import QTimer
        except ImportError:
            return
        if getattr(self, '_dof_startup_mono', None) is None:
            self._dof_startup_mono = time.monotonic()
        remaining = (
            self._dof_startup_limit()
            - (time.monotonic() - self._dof_startup_mono)
        )
        timer = getattr(self, '_dof_startup_timer', None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._on_dof_startup_timeout)
            self._dof_startup_timer = timer
        timer.start(max(0, int(remaining * 1000)))

    def _dof_waiting_for_child(self) -> bool:
        if getattr(self, '_dof_proc_busy', False):
            return True
        if getattr(self, '_dof_pending_frame', None) is not None:
            return True
        session = getattr(self, '_dof', None)
        return session is not None and session.chip_text() == 'DOF pending'

    def _on_dof_startup_timeout(self) -> None:
        if not self._dof_slots_live():
            return
        # Ready children (including a busy job) are the 5 s timer's
        # problem. A started child that never handshakes is this
        # deadline: import deadlock, stuck driver init, etc.
        if getattr(self, '_dof_ready', False):
            return
        if not self._dof_waiting_for_child():
            return
        self._maybe_publish_dof_failed()
        self._kill_dof_process(wait=True)
        self._ensure_dof_process()

    def _dof_job_elapsed(self) -> float:
        origin = getattr(self, '_dof_handoff_mono', None)
        if origin is None:
            return 0.0
        import time
        return time.monotonic() - origin

    def _dof_ready_job_elapsed(self) -> float:
        """Seconds since the job was written to a ready child."""
        origin = getattr(self, '_dof_job_mono', None)
        if origin is None:
            return 0.0
        import time
        return time.monotonic() - origin

    def _dof_should_kill_on_timeout(self) -> bool:
        """Kill only a ready child whose 5 s job budget is spent.

        N12: a not-yet-ready child is left for the 30 s startup
        deadline. B8: spawn time is not charged to this kill.
        """
        if not getattr(self, '_dof_ready', False):
            return False
        if getattr(self, '_dof_job_mono', None) is None:
            return False
        from kenforma.ui.sketch_dof import DIAGNOSIS_TIMEOUT_S
        return self._dof_ready_job_elapsed() >= DIAGNOSIS_TIMEOUT_S

    def _dof_child_died(self) -> bool:
        """True when the child has already exited (crash check)."""
        if getattr(self, '_dof_killing', False):
            return False
        proc = getattr(self, '_dof_proc', None)
        if proc is None:
            return False
        try:
            from PyQt6.QtCore import QProcess
            return proc.state() == QProcess.ProcessState.NotRunning
        except RuntimeError:
            return True

    def _maybe_publish_dof_failed(self) -> None:
        """Publish ``DOF failed`` once; later polls must not re-enter."""
        if getattr(self, '_dof_failed_published', False):
            self._stop_dof_watch()
            return
        self._publish_dof_failed()

    def _publish_dof_failed(self) -> None:
        # QA1: a dead child must not keep the 50 ms watch calling this.
        if getattr(self, '_dof_failed_published', False):
            self._stop_dof_watch()
            self._stop_dof_timeout()
            return
        self._dof_failed_published = True
        self._stop_dof_watch()
        self._stop_dof_timeout()
        if self._dof.mark_failed(child_exit=True):
            self._dof_proc_busy = False
            self._publish_dof_chrome()

    def _arm_dof_timeout(self) -> None:
        """UI-side 5 s chip. Armed when the pending check starts.

        The chip bound is ``time.monotonic()`` from the first pending
        origin. Once a job is written to a ready child, the timer is
        the remaining 5 s job budget (B8: spawn is not charged). A
        not-yet-ready child still shows the chip at 5 s (N12) and
        is not killed.
        """
        import time
        try:
            from PyQt6.QtCore import QTimer
            from kenforma.ui.sketch_dof import DIAGNOSIS_TIMEOUT_S
        except ImportError:
            return
        if getattr(self, '_dof_handoff_mono', None) is None:
            self._dof_handoff_mono = time.monotonic()
        try:
            if getattr(self._dof, '_diag_origin', None) is None:
                self._dof._diag_origin = float(self._dof._clock())
        except Exception:
            pass
        pending_left = DIAGNOSIS_TIMEOUT_S - self._dof_job_elapsed()
        if getattr(self, '_dof_job_mono', None) is not None:
            job_left = DIAGNOSIS_TIMEOUT_S - self._dof_ready_job_elapsed()
            # Chip stays on the pending origin. After it has fired,
            # the remaining job budget owns the next fire (kill).
            remaining = job_left if pending_left <= 0 else pending_left
        else:
            remaining = pending_left
            if remaining <= 0:
                # Chip is already due and the child is not ready. N12
                # leaves it; do not spin a 0 ms restart.
                return
        timer = getattr(self, '_dof_timeout_timer', None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._on_dof_timeout)
            self._dof_timeout_timer = timer
        timer.start(max(0, int(remaining * 1000)))

    def _on_dof_timeout(self) -> None:
        if self._dof_child_died():
            self._maybe_publish_dof_failed()
            return
        if self._dof.current_report() is not None:
            return
        waiting = (
            self._dof_proc_busy
            or self._dof_thread_alive()
            or getattr(self, '_dof_pending_frame', None) is not None
            or self._dof.queued is not None
            or getattr(self._dof, '_in_flight', None) is not None
            or self._dof.chip_text() == 'DOF pending'
        )
        if not waiting:
            return
        elapsed = self._dof_job_elapsed()
        self._dof_last_elapsed_s = elapsed
        import logging
        logging.getLogger('kenforma.viewport').info(
            'DOF timed out after %.3fs (budget 5.000s)', elapsed)
        if self._dof.mark_timeout():
            self._publish_dof_chrome()
        if self._dof_should_kill_on_timeout():
            self._kill_dof_process()
            self._ensure_dof_process()
            return
        # N12: not ready, or ready with job budget left — leave the
        # child. Re-arm so a hung ready job still dies at 5 s of work.
        if getattr(self, '_dof_ready', False) and (
                getattr(self, '_dof_job_mono', None) is not None):
            self._arm_dof_timeout()

    def _weak_dof_slot(self, method_name: str):
        """Slot that does not keep this viewport alive.

        ``QProcess`` is parented to ``QApplication``. A bound-method
        connection from that process is a root: ``vp = None`` plus
        ``gc.collect()`` cannot destroy the viewport or fire the
        closer, so the child stays running. A weakref closure does
        not.
        """
        viewport = weakref.ref(self)

        def slot(*args):
            vp = viewport()
            if vp is None:
                return
            getattr(vp, method_name)(*args)

        return slot

    def _disconnect_dof_process(self, proc) -> None:
        for signal, stored, bound in (
            (getattr(proc, 'readyReadStandardOutput', None),
             getattr(proc, '_kf_stdout_slot', None),
             self._on_dof_stdout),
            (getattr(proc, 'finished', None),
             getattr(proc, '_kf_finished_slot', None),
             self._on_dof_proc_finished),
            (getattr(proc, 'errorOccurred', None),
             getattr(proc, '_kf_error_slot', None),
             self._on_dof_proc_error),
        ):
            if signal is None:
                continue
            for slot in (stored, bound):
                if slot is None:
                    continue
                try:
                    signal.disconnect(slot)
                except (TypeError, RuntimeError):
                    pass

    def _kill_dof_process(self, *, wait: bool = False) -> None:
        self._dof_proc_busy = False
        self._dof_pending_frame = None
        self._dof_ready = False
        self._dof_handoff_mono = None
        self._dof_job_mono = None
        self._stop_dof_timeout()
        self._stop_dof_startup()
        proc = getattr(self, '_dof_proc', None)
        if proc is None:
            return
        self._dof_killing = True
        self._disconnect_dof_process(proc)
        try:
            proc.setParent(None)
        except RuntimeError:
            pass
        try:
            proc.kill()
            # N6: do not block the UI thread on a busy edit or timeout.
            # A positive waitForFinished timeout sleeps that bound on
            # the GUI thread (B1). waitForFinished(0) lets Qt reap.
            if wait:
                _record_dof_wait()
                _wait_dof_process_exit(proc, 2000)
            if proc.state() == proc.ProcessState.NotRunning:
                proc.deleteLater()
            else:
                zombies = getattr(self, '_dof_zombies', None)
                if zombies is None:
                    zombies = []
                    self._dof_zombies = zombies
                zombies.append(proc)
        except RuntimeError:
            pass
        self._dof_proc = None
        self._dof_stdout_buf = bytearray()
        self._dof_killing = False

    def _reap_dof_zombies(self) -> None:
        zombies = list(getattr(self, '_dof_zombies', None) or [])
        self._dof_zombies = []
        for proc in zombies:
            try:
                self._disconnect_dof_process(proc)
            except RuntimeError:
                pass
            try:
                proc.kill()
                _record_dof_wait()
                _wait_dof_process_exit(proc, 2000)
                proc.deleteLater()
            except RuntimeError:
                pass

    def _dof_slots_live(self) -> bool:
        """False while this viewport or its child is being torn down."""
        if getattr(self, '_dof_dying', False) or getattr(self, '_dof_killing', False):
            return False
        from kenforma.ui.qt_alive import qt_alive
        return qt_alive(self)

    def _prepare_dof_for_sketch(self) -> None:
        """Sketch is active: clear a leftover teardown flag and pre-spawn."""
        self._dof_dying = False
        self._dof_failed_published = False
        self._ensure_dof_process()

    def _shutdown_dof_for_close(self, *_args) -> None:
        """Real window close or QObject destroy. Do not respawn after this."""
        try:
            self._dof_dying = True
        except Exception:
            pass
        try:
            self._shutdown_dof()
        except (AttributeError, RuntimeError):
            pass

    def _shutdown_dof(self) -> None:
        # Do not set ``_dof_dying`` here. File → New / blank-document
        # ``clear()`` calls ``clear_sketch_plane`` → this method, and
        # the same viewport must be able to spawn again (B14 window
        # mid-check on hardware-quick 39879221075 printed ``CHILD 0``
        # when dying stayed true). Close / destroy / ``_shutdown_all``
        # set the flag on those paths before they wait.
        try:
            self._dof._bump()
        except Exception:
            pass
        for name in (
            '_dof_watch_timer', '_dof_deliver_timer', '_dof_timeout_timer',
            '_dof_startup_timer',
        ):
            timer = getattr(self, name, None)
            if timer is None:
                continue
            try:
                timer.stop()
            except RuntimeError:
                pass
        self._kill_dof_process(wait=True)
        self._dof_proc = None
        self._reap_dof_zombies()
        thread = getattr(self, '_dof_worker_thread', None)
        if thread is not None and thread.is_alive():
            thread.join(0.2)

    def _ensure_dof_process(self):
        """One persistent DOF child. Pre-spawned on sketch entry; ready after handshake."""
        if getattr(self, '_dof_dying', False):
            return None
        try:
            from PyQt6.QtCore import QProcess, QProcessEnvironment
            from PyQt6.QtWidgets import QApplication
        except ImportError:
            return None
        from kenforma.ui.qt_alive import qt_alive
        proc = getattr(self, '_dof_proc', None)
        if proc is not None and qt_alive(proc):
            if proc.state() != QProcess.ProcessState.NotRunning:
                return proc
        import os
        from kenforma.ui.dof_process import worker_command
        host = QApplication.instance()
        proc = QProcess(host)
        proc.setProcessChannelMode(
            QProcess.ProcessChannelMode.SeparateChannels)
        proc.setStandardErrorFile(QProcess.nullDevice())
        env = QProcessEnvironment.systemEnvironment()
        env.insert('KENFORMA_DOF_PARENT_PID', str(os.getpid()))
        proc.setProcessEnvironment(env)
        stdout_slot = self._weak_dof_slot('_on_dof_stdout')
        finished_slot = self._weak_dof_slot('_on_dof_proc_finished')
        error_slot = self._weak_dof_slot('_on_dof_proc_error')
        proc.readyReadStandardOutput.connect(stdout_slot)
        proc.finished.connect(finished_slot)
        proc.errorOccurred.connect(error_slot)
        proc._kf_stdout_slot = stdout_slot
        proc._kf_finished_slot = finished_slot
        proc._kf_error_slot = error_slot
        program, args = worker_command()
        proc.start(program, args)
        _record_dof_spawn()
        self._dof_proc = proc
        self._dof_stdout_buf = bytearray()
        self._dof_killing = False
        self._dof_ready = False

        def _reap_orphaned_dof(*_args):
            # Capture ``proc`` only. ``deleteLater`` without ``close()``
            # drops the bound ``_shutdown_dof_for_close`` receiver.
            # getattr on a already-deleted QProcess during destroyed
            # is a fatal abort (xvfb display tier, this fold).
            try:
                from PyQt6 import sip
            except ImportError:
                sip = None
            try:
                if sip is not None and sip.isdeleted(proc):
                    return
                for name, attr in (
                    ('finished', '_kf_finished_slot'),
                    ('errorOccurred', '_kf_error_slot'),
                    ('readyReadStandardOutput', '_kf_stdout_slot'),
                ):
                    signal = getattr(proc, name, None)
                    slot = getattr(proc, attr, None)
                    if signal is None or slot is None:
                        continue
                    try:
                        signal.disconnect(slot)
                    except (TypeError, RuntimeError):
                        pass
                proc.kill()
                _wait_dof_process_exit(proc, 100)
                proc.deleteLater()
            except Exception:
                _log_dof_teardown_exception('reap orphaned DOF')

        proc._kf_destroyed_reap = _reap_orphaned_dof
        try:
            self.destroyed.connect(_reap_orphaned_dof)
        except RuntimeError:
            pass
        # Bound slots gone: a dropped viewport can collect. Finalize
        # reaps if sip does not fire ``destroyed`` on wrapper death.
        weakref.finalize(self, _reap_orphaned_dof)
        self._arm_dof_startup_deadline()
        _hook_dof_app_quit()
        return proc

    def _flush_dof_pending_frame(self) -> None:
        frame = getattr(self, '_dof_pending_frame', None)
        proc = getattr(self, '_dof_proc', None)
        if frame is None or proc is None or not getattr(self, '_dof_ready', False):
            return
        try:
            from PyQt6.QtCore import QProcess
            if proc.state() != QProcess.ProcessState.Running:
                return
            proc.write(frame)
            self._dof_pending_frame = None
            self._dof_proc_busy = True
            import time
            self._dof_job_mono = time.monotonic()
            if getattr(self, '_dof_handoff_mono', None) is None:
                self._dof_handoff_mono = time.monotonic()
            self._arm_dof_timeout()
        except RuntimeError:
            pass

    def _submit_dof_job(self, job: dict) -> None:
        import pickle
        import time
        from kenforma.ui.dof_process import pack_frame
        proc = self._ensure_dof_process()
        if proc is None:
            self._dof.mark_failed()
            return
        started = time.perf_counter()
        self._dof_pending_frame = pack_frame(
            pickle.dumps(job, protocol=pickle.HIGHEST_PROTOCOL))
        self._dof_last_pack_s = time.perf_counter() - started
        if not getattr(self, '_dof_ready', False):
            self._arm_dof_startup_deadline()
        self._flush_dof_pending_frame()

    def _on_dof_stdout(self) -> None:
        if not self._dof_slots_live():
            return
        proc = getattr(self, '_dof_proc', None)
        if proc is None:
            return
        try:
            self._dof_stdout_buf.extend(bytes(proc.readAllStandardOutput()))
        except RuntimeError:
            return
        import pickle
        import struct
        buf = self._dof_stdout_buf
        header = struct.Struct('>I')
        while len(buf) >= header.size:
            size = header.unpack(buf[:header.size])[0]
            if len(buf) < header.size + size:
                return
            blob = bytes(buf[header.size:header.size + size])
            del buf[:header.size + size]
            try:
                result = pickle.loads(blob)
            except Exception as exc:
                self._on_dof_worker_done(self._dof.generation, None, exc)
                return
            self._on_dof_process_result(result)

    def _on_dof_proc_error(self, error) -> None:
        if not self._dof_slots_live():
            return
        try:
            from PyQt6.QtCore import QProcess
            fatal = error in (
                QProcess.ProcessError.FailedToStart,
                QProcess.ProcessError.Crashed,
            )
        except Exception:
            fatal = True
        if not fatal:
            return
        self._dof_ready = False
        if self._dof_waiting_for_child():
            self._maybe_publish_dof_failed()

    def _on_dof_process_result(self, result: dict) -> None:
        if result.get('ready'):
            self._dof_ready = True
            self._stop_dof_startup()
            self._flush_dof_pending_frame()
            return
        from kenforma.ui.dof_process import report_from_wire
        generation = int(result.get('generation') or 0)
        error = result.get('error')
        report = None
        if error is None:
            try:
                report = report_from_wire(result.get('report'))
            except Exception as exc:
                error = exc
        self._on_dof_worker_done(generation, report, error)

    def _on_dof_proc_finished(self, exit_code=0, _status=None) -> None:
        if not self._dof_slots_live():
            return
        pending = (
            getattr(self, '_dof_proc_busy', False)
            or getattr(self, '_dof_pending_frame', None) is not None
        )
        self._dof_proc_busy = False
        self._dof_ready = False
        if pending:
            self._maybe_publish_dof_failed()

    def _start_dof_thread_fallback(self, request) -> None:
        """Injected ``_diagnose_fn`` (tests). Production uses the process."""
        if self._dof_worker_live():
            return
        import copy
        import threading
        from kenforma.ui.qt_alive import qt_alive

        generation = request.generation
        snapshot = copy.deepcopy(request.sketch)
        diagnose = self._dof._diagnose
        session = self._dof

        def should_stop() -> bool:
            return session.should_stop_for(generation)

        bridge = self._dof_result_bridge()

        def run():
            try:
                report = diagnose(snapshot, should_stop=should_stop)
                error = None
            except Exception as exc:
                report, error = None, exc
            try:
                if qt_alive(bridge):
                    bridge.finished.emit(generation, report, error)
            except RuntimeError:
                pass

        thread = threading.Thread(target=run, daemon=True)
        self._dof_worker_thread = thread
        thread.start()

    def _start_dof_worker(self) -> None:
        """Diagnose a serialized snapshot out of process. At most one live."""
        if not getattr(self, '_dof_destroyed_hooked', False):
            self.destroyed.connect(self._shutdown_dof_for_close)
            self._dof_destroyed_hooked = True
        if not self._dof_uses_process():
            if self._dof_worker_live():
                return
            request = self._dof.hold_in_flight()
            if request is None:
                return
            self._start_dof_thread_fallback(request)
            self._arm_dof_timeout()
            return
        if self._dof_proc_busy:
            self._kill_dof_process()
            self._ensure_dof_process()
        if self._dof.queued is not None:
            request = self._dof.hold_in_flight()
        else:
            request = self._dof._in_flight
        if request is None:
            return
        self._submit_dof_job({
            'generation': request.generation,
            'sketch': request.sketch,
            'action': getattr(self, '_dof_worker_action', None) or 'diagnose',
            'sleep_s': float(getattr(self, '_dof_worker_sleep_s', 0) or 0),
            'message': getattr(self, '_dof_worker_message', None),
        })

    def _arm_dof_watch(self) -> None:
        try:
            from PyQt6.QtCore import QTimer
        except ImportError:
            return
        timer = getattr(self, '_dof_watch_timer', None)
        if timer is None:
            timer = QTimer(self)
            timer.setInterval(50)
            timer.timeout.connect(self._watch_dof)
            self._dof_watch_timer = timer
        if not timer.isActive():
            timer.start()

    def _watch_dof(self) -> None:
        if self._dof.chip_text() == 'DOF failed':
            self._stop_dof_watch()
            return
        pending = (
            self._dof_proc_busy or self._dof_thread_alive()
            or getattr(self, '_dof_pending_frame', None) is not None
        )
        if pending and self._dof_child_died():
            self._maybe_publish_dof_failed()
            return
        if (
            not getattr(self, '_dof_ready', False)
            and not self._dof_process_running()
            and getattr(self, '_dof_pending_frame', None) is not None
            and getattr(self, '_dof_startup_mono', None) is not None
        ):
            import time
            if (
                time.monotonic() - self._dof_startup_mono
                >= self._dof_startup_limit()
            ):
                self._on_dof_startup_timeout()
                return
        from kenforma.ui.sketch_dof import DIAGNOSIS_TIMEOUT_S
        running = self._dof_proc_busy or self._dof_thread_alive()
        pending_check = (
            running
            or getattr(self, '_dof_pending_frame', None) is not None
            or self._dof.chip_text() == 'DOF pending'
        )
        chip_due = (
            pending_check
            and getattr(self, '_dof_job_mono', None) is None
            and getattr(self, '_dof_handoff_mono', None) is not None
            and self._dof_job_elapsed() >= DIAGNOSIS_TIMEOUT_S
        )
        job_due = (
            pending_check
            and self._dof_should_kill_on_timeout()
        )
        if chip_due or job_due or (
                pending_check
                and getattr(self, '_dof_job_mono', None) is None
                and self._dof.expire_if_due()):
            if self._dof_child_died():
                self._maybe_publish_dof_failed()
                return
            if (chip_due or job_due) and self._dof.mark_timeout():
                self._dof_last_elapsed_s = (
                    self._dof_ready_job_elapsed() if job_due
                    else self._dof_job_elapsed())
            if job_due:
                self._kill_dof_process()
                self._ensure_dof_process()
            self._publish_dof_chrome()
        text = self._dof.chip_text()
        if text not in ('DOF pending',):
            timer = getattr(self, '_dof_watch_timer', None)
            if timer is not None:
                timer.stop()

    def _on_dof_worker_done(self, generation, report, error) -> None:
        self._dof_worker_thread = None
        self._dof_proc_busy = False
        self._dof_job_mono = None
        self._stop_dof_timeout()
        if error is not None:
            import logging
            logging.getLogger('kenforma.viewport').exception(
                'sketch DOF diagnosis failed', exc_info=error
                if isinstance(error, BaseException) else None)
        from kenforma.ui.sketch_dof import DOF_TIMEOUT_STATUS
        if (
            self._dof_uses_process()
            and error is None
            and report is not None
            and getattr(report, 'complete', True)
            and self._dof.status_line == DOF_TIMEOUT_STATUS
            and generation == self._dof.generation
            and self._dof_process_running()
        ):
            # N12: late report from the child we left alive.
            self._dof._status_line = ''
        self._dof.apply_worker_result(generation, report, error=error)
        self._publish_dof_chrome()
        if self._dof.queued is not None and not self._dof_worker_live():
            self._start_dof_worker()
            self._arm_dof_watch()

    def _deliver_dof(self) -> None:
        if self._dof.expire_if_due():
            self._publish_dof_chrome()
            return
        if self._dof.queued is None:
            self._publish_dof_chrome()
            return
        self._dof_failed_published = False
        self._arm_dof_timeout()
        self._start_dof_worker()
        self._arm_dof_watch()
        self._publish_dof_chrome()

    def _cycle_dof(self, *, forward: bool) -> None:
        before = self._dof.highlight_id
        self._dof.cycle(forward=forward)
        self._publish_dof_chrome()
        if self._dof.highlight_id != before:
            self._frame_dof_entity()

    def _on_dof_chip_click(self) -> None:
        before = self._dof.highlight_id
        try:
            # The click does not receive the editor buffer, and the
            # session returns it unchanged. Nothing here writes the file.
            self._dof.click_chip('')
        except Exception:
            import logging
            logging.getLogger('kenforma.viewport').exception(
                'sketch DOF chip click failed')
        # Lead S2: a chip click arms Tab cycling when the report still
        # has an under-constrained entity. Geometry alone does not.
        # Over-constrained with conflicts opens the list instead.
        if self._dof.tab_should_cycle():
            self._dof_tab_cycling = True
        self._publish_dof_chrome()
        selected = getattr(self._dof, 'selected_dimension', None)
        if selected is not None and hasattr(self, 'set_selected_overlay_lines'):
            self.set_selected_overlay_lines((selected,))
        if self._dof.highlight_id != before:
            self._frame_dof_entity()

    def _on_dof_row_click(self, index: int) -> None:
        """Select the entity the open list's row ``index`` names."""
        click = getattr(self._dof, 'click_conflict_row', None)
        if not callable(click):
            return
        before = self._dof.highlight_id
        try:
            if not click(index):
                return
        except Exception:
            import logging
            logging.getLogger('kenforma.viewport').exception(
                'sketch DOF conflict-row click failed')
            return
        self._publish_dof_chrome()
        selected = getattr(self._dof, 'selected_dimension', None)
        if hasattr(self, 'set_selected_overlay_lines'):
            if selected is not None:
                self.set_selected_overlay_lines((selected,))
            else:
                self.set_selected_overlay_lines(())
        if self._dof.highlight_id and self._dof.highlight_id != before:
            self._frame_dof_entity()

    def _request_dof_remove(self, index: int) -> None:
        """Remove row ``index``. The window writes one undo step."""
        if not getattr(self._dof, 'list_open', False):
            return
        rows = self._dof.conflict_rows()
        if index < 0 or index >= len(rows):
            return
        callback = getattr(self, '_dof_remove_callback', None)
        if callable(callback):
            callback(rows[index])

    def clear_dof_highlight(self) -> bool:
        """Esc dropped the jump highlight. Writes nothing."""
        cleared = self._dof.clear_highlight()
        overlay = self._sketch_overlay()
        if overlay is not None:
            clear = getattr(overlay, 'clear_dof_remove_rects', None)
            if callable(clear):
                clear()
        if cleared:
            self._dof_status_sent = None
            if hasattr(self, 'set_selected_overlay_lines'):
                self.set_selected_overlay_lines(())
            self._publish_dof_chrome()
        return cleared

    def _dof_tab_forward(self, event):
        """True for Tab, False for Shift+Tab, None for any other key."""
        try:
            key = event.key()
        except (AttributeError, RuntimeError):
            return None
        if key == Qt.Key.Key_Backtab:
            return False
        if key != Qt.Key.Key_Tab:
            return None
        try:
            modifiers = event.modifiers()
        except (AttributeError, RuntimeError):
            modifiers = Qt.KeyboardModifier.NoModifier
        if modifiers & Qt.KeyboardModifier.ShiftModifier:
            return False
        return True

    def _dof_overlay_local(self, event):
        overlay = self._sketch_overlay()
        if overlay is None:
            return None, None
        gl = getattr(self, '_gl_widget', None)
        try:
            local = overlay.mapFrom(gl, event.position().toPoint())
        except (AttributeError, RuntimeError, TypeError):
            return overlay, None
        return overlay, local

    def _relation_hit(self, event):
        """The placed relation chip under ``event``, or None."""
        overlay = self._sketch_overlay()
        if overlay is None:
            return None
        try:
            raw = event.position() if hasattr(event, 'position') else event
            raw = raw() if callable(raw) else raw
            pos = raw.toPoint() if hasattr(raw, 'toPoint') else raw
        except (AttributeError, RuntimeError, TypeError):
            return None
        gl = getattr(self, '_gl_widget', None)
        local = pos
        try:
            parent = overlay.parent() if hasattr(overlay, 'parent') else None
            parent = parent() if callable(parent) else parent
            if parent is gl and gl is not None:
                local = overlay.mapFrom(gl, pos)
        except (AttributeError, RuntimeError, TypeError):
            local = pos
        hit = getattr(overlay, 'relation_hit', None)
        if not callable(hit):
            return None
        try:
            return hit(local)
        except (AttributeError, RuntimeError, TypeError):
            return None

    def _relation_chips_interactive(self) -> bool:
        """Glyph press and hover only in Select, with no stroke in progress.

        Line / Arc (and smart-dimension) must still draw and snap when
        the pointer is over a chip. Select is the only tool that takes
        a chip click.
        """
        if not self.sketch_relations_visible():
            return False
        if getattr(self, '_sketch_plane', None) is None:
            return False
        if getattr(self, 'smart_dimension', False):
            return False
        tool = str(getattr(self, '_sketch_tool', '') or '')
        if tool != 'select':
            return False
        session = getattr(self, '_draw_session', None)
        if session is not None and getattr(session, 'pending', False):
            return False
        return True

    def _apply_lock_badge_hover(self, event) -> bool:
        """Hover the painted lock badge: lock / right-click unlock tooltip."""
        from kenforma.ui.sketch_smart_dimension import lock_badge_hover_tooltip

        session = getattr(self, '_smart_session', None)
        if session is None:
            handler = getattr(self, '_smart_dimension_handler', None)
            session = getattr(
                getattr(handler, '__self__', None), '_smart_session', None)
        hover = self._event_pixel(event)
        tip = lock_badge_hover_tooltip(session, hover)
        if not tip:
            self._clear_lock_badge_tooltip()
            return False
        try:
            self.setToolTip(tip)
        except (AttributeError, RuntimeError, TypeError):
            pass
        gl = getattr(self, '_gl_widget', None)
        if gl is not None:
            try:
                gl.setToolTip(tip)
            except (AttributeError, RuntimeError, TypeError):
                pass
        return True

    def _clear_lock_badge_tooltip(self) -> None:
        """Drop the padlock tooltip when the pointer leaves the badge."""
        from kenforma.ui.sketch_smart_dimension import LOCK_LINE

        tip = LOCK_LINE
        for widget in (self, getattr(self, '_gl_widget', None)):
            if widget is None:
                continue
            try:
                current = widget.toolTip()
            except (AttributeError, RuntimeError, TypeError):
                continue
            if current != tip:
                continue
            try:
                widget.setToolTip('')
            except (AttributeError, RuntimeError, TypeError):
                pass

    def _apply_dof_chip_hover(self, event) -> bool:
        """Hover the DOF chip: colour-key tooltip on viewport and GL."""
        if not self._dof_chip_hit(event):
            self._clear_dof_chip_tooltip()
            return False
        from kenforma.ui.sketch_status import status_colour_key_tooltip

        tip = status_colour_key_tooltip()
        try:
            self.setToolTip(tip)
        except (AttributeError, RuntimeError, TypeError):
            pass
        gl = getattr(self, '_gl_widget', None)
        if gl is not None:
            try:
                gl.setToolTip(tip)
            except (AttributeError, RuntimeError, TypeError):
                pass
        return True

    def _clear_dof_chip_tooltip(self) -> None:
        """Drop the colour-key tooltip when the pointer leaves the chip."""
        from kenforma.ui.sketch_status import status_colour_key_tooltip

        tip = status_colour_key_tooltip()
        for widget in (self, getattr(self, '_gl_widget', None)):
            if widget is None:
                continue
            try:
                current = widget.toolTip()
            except (AttributeError, RuntimeError, TypeError):
                continue
            if current != tip:
                continue
            try:
                widget.setToolTip('')
            except (AttributeError, RuntimeError, TypeError):
                pass

    def _apply_relation_hover(self, event) -> bool:
        """Hover a glyph: tooltip plus both entities. Does not swallow."""
        if not self._relation_chips_interactive():
            self._clear_chip_tooltips()
            return False
        from kenforma.ui.sketch_relations import tooltip_text
        hit = self._relation_hit(event)
        overlay = self._sketch_overlay()
        tip = tooltip_text(hit) if hit is not None else ''
        try:
            self.setToolTip(tip)
        except (AttributeError, RuntimeError, TypeError):
            pass
        gl = getattr(self, '_gl_widget', None)
        if gl is not None:
            try:
                gl.setToolTip(tip)
            except (AttributeError, RuntimeError, TypeError):
                pass
        if overlay is not None:
            setter = getattr(overlay, 'set_relation_hover', None)
            if callable(setter):
                setter(hit)
        return hit is not None

    def _on_relation_glyph_click(self, hit) -> None:
        self.set_selected_overlay_lines(())
        self.set_selected_relation(hit)
        try:
            self.sketchRelationSelected.emit(hit)
        except (AttributeError, RuntimeError, TypeError):
            pass
        try:
            from kenforma.ui.sketch_relations import tooltip_text
            self.status_message.emit(tooltip_text(hit))
        except (AttributeError, RuntimeError, TypeError):
            pass

    def _chip_tooltip_is_set(self) -> bool:
        """True when a relation hover or chip tooltip is showing."""
        overlay = self._sketch_overlay()
        if overlay is not None:
            if getattr(overlay, '_relation_hover_id', None) is not None:
                return True
            names = getattr(overlay, '_relation_hover_names', None)
            if names:
                return True
        for widget in (self, getattr(self, '_gl_widget', None)):
            if widget is None:
                continue
            try:
                if widget.toolTip():
                    return True
            except (AttributeError, RuntimeError, TypeError):
                continue
        return False

    def _clear_chip_tooltips(self) -> None:
        """Drop a relation / DOF chip tooltip on a tool switch or exit.

        Hover sets the tip on both the viewport and the GL widget. A
        tool switch or Exit Sketch does not send another mouse-move,
        so the tip has to be cleared here rather than waiting for the
        next hover. A bare move that never set a tip must not repaint
        the overlay.
        """
        if not self._chip_tooltip_is_set():
            return
        overlay = self._sketch_overlay()
        setter = getattr(overlay, 'set_relation_hover', None)
        if callable(setter):
            setter(None)
        for widget in (self, getattr(self, '_gl_widget', None)):
            if widget is None:
                continue
            try:
                widget.setToolTip('')
            except (AttributeError, RuntimeError, TypeError):
                pass

    def _dof_chip_hit(self, event) -> bool:
        overlay, local = self._dof_overlay_local(event)
        rect = getattr(overlay, 'dof_chip_rect', None) if overlay is not None else None
        if local is None or rect is None or rect.isNull() or not rect.isValid():
            return False
        return bool(rect.contains(local))

    def _dof_remove_hit_index(self, event):
        overlay, local = self._dof_overlay_local(event)
        if overlay is None or local is None:
            return None
        hit = getattr(overlay, 'dof_remove_hit', None)
        if not callable(hit):
            return None
        try:
            return hit(local)
        except (AttributeError, RuntimeError, TypeError):
            return None

    def _dof_row_hit_index(self, event):
        overlay, local = self._dof_overlay_local(event)
        if overlay is None or local is None:
            return None
        hit = getattr(overlay, 'dof_row_hit', None)
        if not callable(hit):
            return None
        try:
            return hit(local)
        except (AttributeError, RuntimeError, TypeError):
            return None

    def _sync_dof_highlight(self) -> None:
        overlay = self._sketch_overlay()
        if overlay is None or not hasattr(overlay, 'set_selected_names'):
            return
        name = self._dof.highlight_name()
        previous = getattr(self, '_dof_highlight_name', None)
        try:
            if name:
                self._dof_highlight_name = name
                from kenforma.ui.sketch_entity_feedback import (
                    entity_match_names, overlay_entity_for_kernel_name,
                    write_name_for_kernel_name,
                )
                entities = getattr(self, 'overlay_entities', ()) or ()
                item = overlay_entity_for_kernel_name(entities, name)
                if item is not None:
                    overlay.set_selected_names(entity_match_names(item))
                    self.set_selected_overlay_lines((item,))
                else:
                    write = write_name_for_kernel_name(entities, name)
                    overlay.set_selected_names({write} if write else set())
                    self._select_overlay_named(name)
            elif previous:
                self._dof_highlight_name = None
                overlay.set_selected_names(set())
        except (AttributeError, RuntimeError, TypeError):
            pass

    def _select_overlay_named(self, name: str) -> None:
        """Select the overlay entity a DOF/solver kernel name names.

        Resolve once through ``kernel_name``, then match identity
        (``write_name``, or the assignment-line key when that is empty).
        """
        if not name or not hasattr(self, 'set_selected_overlay_lines'):
            return
        from kenforma.ui.sketch_entity_feedback import (
            entity_match_names, overlay_entity_for_kernel_name,
            write_name_for_kernel_name,
        )

        entities = getattr(self, 'overlay_entities', ()) or ()
        item = overlay_entity_for_kernel_name(entities, name)
        if item is not None:
            self.set_selected_overlay_lines((item,))
            return
        write = write_name_for_kernel_name(entities, name)
        for item in entities:
            if write and write in entity_match_names(item):
                self.set_selected_overlay_lines((item,))
                return

    def _frame_dof_entity(self) -> None:
        """Reveal the jumped entity. Never zooms in. Never ``fit_scene``."""
        from kenforma.ui.sketch_dof import (
            entity_named, entity_world_aabb, reveal_entity_camera,
        )

        entity = entity_named(self._dof.sketch, self._dof.highlight_id or '')
        frame = getattr(getattr(self, 'sketch_plane', None), 'frame', None)
        bounds = entity_world_aabb(entity, frame)
        if bounds is None:
            return
        gl = getattr(self, '_gl_widget', None)
        camera = getattr(gl, '_camera', None) if gl is not None else None
        if camera is None:
            return
        try:
            width = int(gl.width())
            height = int(gl.height())
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return
        try:
            if not reveal_entity_camera(
                    camera, bounds, width=width, height=height):
                return
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return
        try:
            gl.update()
        except (AttributeError, RuntimeError):
            pass
        self._refresh_viewcube()

    def _status_bar_text(self) -> str:
        """The window status-bar sentence, or empty."""
        try:
            window = self.window()
        except (AttributeError, RuntimeError):
            return ''
        bar = getattr(window, '_statusbar', None)
        label = getattr(bar, '_msg_label', None)
        try:
            return str(label.text() or '')
        except (AttributeError, RuntimeError, TypeError):
            return ''

    def _dof_status_may_replace(self) -> bool:
        """False only while a panel-delete Deleted sentence owns the bar."""
        try:
            window = self.window()
        except (AttributeError, RuntimeError):
            window = None
        bar = getattr(window, '_statusbar', None)
        holds = getattr(bar, 'holds_over_dof', None)
        if callable(holds) and holds():
            return False
        return True

    def _dof_progress_may_replace(self) -> bool:
        """False when a refusal or one-shot hold owns the bar.

        Leftover ``N DOF left`` and progress (DOF failed / timed
        out) both give way to ``✗`` and a tool-message hold. A
        create-dimension not-created sentence is one of those
        refusals: sitting diagnosis must not clear it so the
        later Edit-diverged notice has nothing to replace.
        The overconstrained mixed-warning line uses
        ``mixed_warning_may_replace`` when this gate is open.
        """
        try:
            window = self.window()
        except (AttributeError, RuntimeError):
            window = None
        bar = getattr(window, '_statusbar', None)
        if bar is not None and getattr(bar, '_hold_error', False):
            return False
        if bar is not None and getattr(bar, '_held', False):
            return False
        return not self._status_bar_text().startswith('✗ ')

    def _publish_dof_chrome(self) -> None:
        # Snap-pending is not part of the chrome key. A report (or a
        # no-op publish after one) must still clear it; debounce only
        # the overlay repaint and status emit.
        overlay = self._sketch_overlay()
        if overlay is not None:
            clear_pending = getattr(overlay, 'set_snap_dof_pending', None)
            if callable(clear_pending):
                clear_pending(False)
        line = self._dof.status_line
        key = (
            self._dof.chip_text(),
            line,
            getattr(self._dof, '_report_generation', None),
            getattr(self._dof, 'highlight_id', None),
            bool(getattr(self._dof, 'list_open', False)),
        )
        if key == getattr(self, '_dof_chrome_key', None):
            return
        self._dof_chrome_key = key
        self._sync_dof_highlight()
        if not line:
            # Esc (and any other clear) blanks the jump line. Forget
            # the last emit so the next click or hover can say it again.
            self._dof_status_sent = None
        elif line != getattr(self, '_dof_status_sent', None):
            from kenforma.ui.sketch_dof import (
                DOF_FAILED_STATUS, DOF_TIMEOUT_STATUS,
                is_mixed_warning_line, mixed_warning_may_replace,
            )
            from kenforma.ui.sketch_relations import overconstrained_status

            progress = line in (DOF_FAILED_STATUS, DOF_TIMEOUT_STATUS)
            if not self._dof_status_may_replace():
                # A panel-delete hold owns the bar. Drop the key so a
                # later publish (after the clock expires) can emit.
                self._dof_chrome_key = None
            elif not self._dof_progress_may_replace():
                pass
            elif (
                not progress
                and is_mixed_warning_line(line)
                and not mixed_warning_may_replace(
                    self._status_bar_text(),
                    list_open=bool(getattr(self._dof, 'list_open', False)))
            ):
                pass
            else:
                published = (
                    overconstrained_status()
                    if is_mixed_warning_line(line) else line
                )
                self._dof_status_sent = published
                try:
                    self.status_message.emit(published)
                except (AttributeError, RuntimeError):
                    pass
        if overlay is not None:
            if not getattr(self._dof, 'list_open', False):
                clear = getattr(overlay, 'clear_dof_remove_rects', None)
                if callable(clear):
                    clear()
            try:
                overlay.update()
            except (AttributeError, RuntimeError):
                pass
        callback = getattr(self, '_relations_findings_callback', None)
        if callable(callback):
            try:
                callback()
            except (AttributeError, RuntimeError, TypeError):
                pass

    def _triad_key(self, event, *, press: bool) -> bool:
        """Digits and Esc/Enter belong to an active Move, not to S."""
        gl = getattr(self, '_gl_widget', None)
        session = getattr(gl, '_triad_session', None) if gl is not None else None
        if session is None or not getattr(session, 'active', False):
            return False
        key = event.key()
        if key == Qt.Key.Key_Shift:
            session.shift = bool(press)
            return False
        if not press:
            return False
        text = event.text() or ''
        if text and text in '0123456789-.':
            from kenforma.ui.triad_input import type_into_triad
            if type_into_triad(gl, text):
                self.status_message.emit(session.status)
                return True
            return False
        if key == Qt.Key.Key_Escape:
            from kenforma.ui.triad_commit import MOVE_CANCELLED
            from kenforma.ui.triad_input import cancel_move
            cancel_move(gl)
            self.status_message.emit(MOVE_CANCELLED)
            self.triad_cancel_requested.emit()
            try:
                gl.update()
            except (AttributeError, RuntimeError):
                pass
            return True
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.triad_commit_requested.emit()
            return True
        return False

    def _triad_ray(self, event):
        from kenforma.gpu.projection import ray_through_qt_pixel
        from kenforma.ui.gl.camera import screen_up
        from kenforma.ui.gl.triad_draw import screen_primitives

        gl = self._gl_widget
        camera = getattr(gl, '_camera', None)
        session = getattr(gl, '_triad_session', None)
        if camera is None or session is None:
            return None, None
        point = event.position()
        width = float(gl.width())
        height = float(gl.height())
        eye = camera.position()
        up = screen_up(camera)
        primitives = screen_primitives(
            origin=session.origin, eye=eye, target=camera.target,
            fov_deg=camera.fov, width=width, height=height, up=up,
            dpr=float(gl.devicePixelRatio() or 1.0),
            hover=session.hover)
        ray = ray_through_qt_pixel(
            float(point.x()), float(point.y()), width, height,
            eye, camera.target, camera.fov, up)
        return primitives, ray

    def _triad_press(self, event) -> bool:
        gl = getattr(self, '_gl_widget', None)
        session = getattr(gl, '_triad_session', None) if gl is not None else None
        if session is None or not getattr(session, 'active', False):
            return False
        primitives, ray = self._triad_ray(event)
        if not primitives or ray is None:
            return False
        point = event.position()
        if not session.press(
                primitives, float(point.x()), float(point.y()), ray[0], ray[1]):
            return False
        self._triad_dragging = True
        self.status_message.emit(session.status)
        return True

    def _triad_drag(self, event) -> None:
        gl = self._gl_widget
        session = getattr(gl, '_triad_session', None)
        if session is None:
            return
        _primitives, ray = self._triad_ray(event)
        if ray is None:
            return
        session.drag(ray[0], ray[1])
        point = event.position()
        session.hover_at(_primitives, float(point.x()), float(point.y()))
        self.status_message.emit(session.status)
        try:
            gl.update()
        except (AttributeError, RuntimeError):
            pass

    def eventFilter(self, watched, event):
        """The GL widget's right button, and its gizmo drag, as signals."""
        try:
            kind = event.type()
        except (AttributeError, RuntimeError):     # pragma: no cover
            return False
        if watched is getattr(self, '_stack', None) and kind == QEvent.Type.Resize:
            self._place_viewcube()
            return super().eventFilter(watched, event)

        if watched is not getattr(self, '_gl_widget', None):
            return super().eventFilter(watched, event)

        if kind == QEvent.Type.KeyPress and self._triad_key(event, press=True):
            return True
        if kind == QEvent.Type.KeyRelease and self._triad_key(event, press=False):
            return True
        if kind == QEvent.Type.KeyPress:
            try:
                is_esc = event.key() == Qt.Key.Key_Escape
            except (AttributeError, RuntimeError, TypeError):
                is_esc = False
            if is_esc and self.cancel_box_select():
                return True
        # Tab does not arrive as keyPressEvent: Qt traverses focus in
        # focusNextPrevChild first. This filter sees the key before that.
        # It consumes Tab and Shift+Tab only while a chip click armed
        # the cycle and tab_cycles is still true.
        if kind == QEvent.Type.KeyPress:
            forward = self._dof_tab_forward(event)
            if forward is not None:
                from kenforma.ui.viewport_keys import dof_tab_allowed
                from PyQt6.QtWidgets import QApplication
                try:
                    focus = QApplication.focusWidget()
                except (AttributeError, RuntimeError):
                    focus = None
                if (dof_tab_allowed(self, focus)
                        and self._dof.tab_should_cycle()):
                    self._cycle_dof(forward=forward)
                    return True
                return False

        if (kind == QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.LeftButton
                and self._triad_press(event)):
            return True
        if (kind == QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.LeftButton):
            remove_at = self._dof_remove_hit_index(event)
            if (remove_at is not None
                    and getattr(self._dof, 'list_open', False)):
                self._request_dof_remove(remove_at)
                return True
            row_at = self._dof_row_hit_index(event)
            if (row_at is not None
                    and getattr(self._dof, 'list_open', False)):
                self._on_dof_row_click(row_at)
                return True
            if self._dof_chip_hit(event):
                self._on_dof_chip_click()
                return True
            if self._relation_chips_interactive():
                relation = self._relation_hit(event)
                if relation is not None:
                    self._on_relation_glyph_click(relation)
                    return True
        if kind == QEvent.Type.MouseMove and getattr(self, '_triad_dragging', False):
            self._triad_drag(event)
            return True
        if (kind == QEvent.Type.MouseButtonRelease
                and event.button() == Qt.MouseButton.LeftButton
                and getattr(self, '_triad_dragging', False)):
            self._triad_dragging = False
            return True

        if kind in (QEvent.Type.MouseMove,
                    QEvent.Type.MouseButtonRelease,
                    QEvent.Type.Wheel):
            self._refresh_viewcube()

        # Hold-M is not handled here. The app-level ViewportKeyFilter
        # decides it, so a focused code editor still receives the letter.

        if kind == QEvent.Type.ContextMenu:
            # Turned off in _watch_for_context_menu; swallowed here in
            # case a platform sends one anyway, because letting it
            # through would open a second menu behind the first.
            return True

        # The right button first, and before the gizmo, because the
        # gizmo is a left-button gesture and its handler answers False
        # for every other button — which *returns*, so asking it first
        # would drop the right button on the floor whenever the mode was
        # on. Order is the thing that was wrong when the menu and the pan
        # fought, so it is worth saying why this one is what it is.
        if kind in (QEvent.Type.MouseButtonPress,
                    QEvent.Type.MouseButtonRelease):
            if (event.button() == Qt.MouseButton.RightButton
                    and self.mate_snap_mode
                    and kind == QEvent.Type.MouseButtonPress):
                return self._mate_snap_event(event)
            if event.button() == Qt.MouseButton.RightButton:
                return self._right_button_event(event)
        elif kind == QEvent.Type.MouseMove and self._right_state():
            return self._right_button_event(event)

        # U2 step 2. Three events, none of them taken — hover is a thing
        # that happens *alongside* whatever else the move means, and a
        # filter that swallowed the move would stop the camera.
        if kind == QEvent.Type.Leave:
            self._hover_left()
            if self.sketch_plane_picking:
                self._set_hovered_datum(None)
            return False
        elif kind == QEvent.Type.MouseMove and self._hover_is_live(event):
            if self._apply_dof_chip_hover(event):
                return False
            if self._apply_relation_hover(event):
                return False
            if self.sketch_plane_picking:
                self._sketch_plane_hover(event)
            elif not self._offer_datum_hover(event):
                self._hover_moved(event)
        elif (kind == QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.LeftButton):
            # A drag is starting, or a click is. The pre-selection
            # tint has served its purpose; the HUD badge stays so I
            # still inserts the face under the pointer.
            self.hover_throttle.reset()
            self._clear_hover_tint()
            if (self.sketch_plane_picking and not self.smart_dimension
                    and self._take_sketch_press(event)):
                return True
            if (getattr(self, '_sketch_plane', None) is None
                    and not self.sketch_plane_picking):
                self._idle_sketch_press = self._event_pixel(event)

        if (self.sketch_plane_picking
                and not self.smart_dimension
                and kind == QEvent.Type.MouseButtonRelease
                and event.button() == Qt.MouseButton.LeftButton
                and self._take_sketch_release(event)):
            return True

        if (kind == QEvent.Type.MouseButtonRelease
                and event.button() == Qt.MouseButton.LeftButton
                and getattr(self, '_sketch_plane', None) is None
                and not self.sketch_plane_picking
                and not self.sketch_draw_mode
                and self._take_idle_sketch_click(event)):
            return True

        if (kind == QEvent.Type.MouseButtonRelease
                and event.button() == Qt.MouseButton.LeftButton):
            # Recorded before the GL widget handles the release, so the
            # modifier is the one the click was made with by the time
            # its faceSelected reaches the window. Reading
            # QApplication.keyboardModifiers() there would ask a global
            # a question only this event can answer.
            self._last_click_modifiers = event.modifiers()

        if kind in (QEvent.Type.MouseButtonPress,
                    QEvent.Type.MouseMove,
                    QEvent.Type.MouseButtonRelease,
                    QEvent.Type.MouseButtonDblClick):
            # The two left-drag modes are mutually exclusive by
            # construction (see set_section_drag_mode), so the order of
            # these two is not load-bearing — but asking is, because
            # both handlers return for a button that is not theirs.
            if self.smart_dimension:
                return self._smart_dimension_event(event)
            if self.trim_kind:
                return self._sketch_trim_event(event)
            if self.constraint_kind or self.corner_kind:
                return self._sketch_constraint_event(event)
            tool = str(getattr(self, '_sketch_tool', '') or '')
            if (tool not in ('convert_entities', 'close_to_model')
                    and (self.sketch_draw_mode
                         or (getattr(self, '_sketch_plane', None) is not None
                             and tool == 'select'))):
                return self._sketch_draw_event(event)
            if self.section_drag_mode:
                return self._section_event(event)
            if self.gizmo_mode:
                return self._gizmo_event(event)
            if self.mate_snap_mode:
                return self._mate_snap_event(event)

        return super().eventFilter(watched, event)

    # ── Public API ────────────────────────────────────────────────────────────

    def _load_feature_tree(self, part) -> None:
        """Create or update the feature tree panel for a part."""
        try:
            from kenforma.ui.feature_tree import FeatureTreePanel
        except ImportError:
            return

        outer_layout = getattr(self, '_body_layout', None) or self.layout()
        if self._feature_tree_widget is None:
            ft = FeatureTreePanel()
            ft.rebuild_requested.connect(self._on_feature_tree_rebuild)
            ft.visibility_changed.connect(self._on_sketch_visibility_changed)
            ft.feature_selected.connect(self.feature_selected)
            if hasattr(ft, 'feature_hovered'):
                ft.feature_hovered.connect(self.feature_hovered)
            if hasattr(ft, 'plane_selected'):
                ft.plane_selected.connect(self.plane_selected)
            if hasattr(ft, 'feature_edit_requested'):
                ft.feature_edit_requested.connect(self.feature_edit_requested)
            if hasattr(ft, 'feature_reorder_requested'):
                ft.feature_reorder_requested.connect(
                    self.feature_reorder_requested)
            if hasattr(ft, 'feature_rename_requested'):
                ft.feature_rename_requested.connect(
                    self.feature_rename_requested)
            if hasattr(ft, 'feature_suppress_requested'):
                ft.feature_suppress_requested.connect(
                    self.feature_suppress_requested)
            if hasattr(ft, 'dxf_import_requested'):
                ft.dxf_import_requested.connect(self.dxf_import_requested)
            if hasattr(ft, 'subassembly_flexible_requested'):
                ft.subassembly_flexible_requested.connect(
                    self.subassembly_flexible_requested)
            if hasattr(ft, 'status_requested'):
                ft.status_requested.connect(self.status_requested)
            if hasattr(ft, 'edit_mark_activated'):
                ft.edit_mark_activated.connect(self.edit_mark_activated)
            if hasattr(ft, 'tree_selection_changed'):
                ft.tree_selection_changed.connect(
                    self._push_tree_sketch_selection)
            self._feature_tree_widget = ft
            outer_layout.insertWidget(0, ft)

        self._feature_tree_widget.load_part(part)
        self._feature_tree_widget.show()

    def focus_feature(self, name: str) -> bool:
        """Select ``name`` in the tree and frame it in the 3D view.

        The tree half always runs when the row exists. The camera half
        needs a GL widget and a bbox; a sketch, a missing feature, or
        a sketch-only fallback leaves the camera alone and still
        returns whether the tree moved. ``_focused_feature`` records
        the ask so a test without OpenGL can see the jump.
        """
        self._focused_feature = name or None
        selected = False
        tree = getattr(self, '_feature_tree_widget', None)
        if tree is not None and name:
            selected = bool(tree.select_feature(name))

        framed = False
        from kenforma.ui.edit_debug import feature_frame_si
        box = feature_frame_si(getattr(self, '_part', None), name)
        gl = getattr(self, '_gl_widget', None)
        if box is not None and gl is not None and hasattr(gl, 'fit_bounds'):
            try:
                framed = bool(gl.fit_bounds(*box))
            except (AttributeError, RuntimeError, TypeError, ValueError):
                framed = False
        return selected or framed

    def _on_feature_tree_rebuild(self):
        """Suppression or rollback changed — trigger rerun via parent chain."""
        p = self.parent()
        while p is not None:
            run = getattr(p, '_run_now_after_edit', None)
            if not callable(run):
                run = getattr(p, '_run_now', None)
            if callable(run):
                run()
                break
            p = p.parent() if hasattr(p, 'parent') and callable(p.parent) else None

    def _on_sketch_visibility_changed(self, feature, visible):
        """Eye toggled — remember the user override and repaint."""
        from kenforma.ui.sketch_normal_to import (
            apply_idle_sketch_visibility,
            remember_user_sketch_visibility,
        )

        remember_user_sketch_visibility(
            self, feature, visible,
            ident=getattr(feature, 'ident', None),
            name=str(getattr(feature, 'name', '') or ''),
        )
        apply_idle_sketch_visibility(self)
        gl = getattr(self, '_gl_widget', None)
        if gl and hasattr(gl, '_overlay') and gl._overlay:
            gl._overlay.update()

    def set_idle_sketches(self, items) -> None:
        """Stroke uncalled sketches after Exit. Empty clears."""
        self._idle_sketches = tuple(items or ())
        overlay = self._sketch_overlay()
        if overlay is None:
            return
        overlay._host_viewport = self
        if getattr(overlay, '_part', None) is None and self._part is not None:
            loader = getattr(overlay, 'load_part', None)
            if callable(loader):
                loader(self._part)
        setter = getattr(overlay, 'set_idle_sketches', None)
        if callable(setter):
            setter(self._idle_sketches)

    def pick_idle_sketch(self, x, y, *, tol_px: float = 8.0):
        """Name of a drawn idle or unconsumed sketch under the pixel."""
        overlay = self._sketch_overlay()
        if overlay is None:
            return None
        overlay._host_viewport = self
        picker = getattr(overlay, 'pick_idle_sketch', None)
        if not callable(picker):
            return None
        return picker(x, y, tol_px=tol_px)

    def _take_idle_sketch_click(self, event) -> bool:
        """Select a drawn unconsumed sketch on a click, not a drag."""
        press = getattr(self, '_idle_sketch_press', None)
        self._idle_sketch_press = None
        pixel = self._event_pixel(event)
        if press is None or pixel is None:
            return False
        if math.hypot(pixel[0] - press[0], pixel[1] - press[1]) > 7.0:
            return False
        name = self.pick_idle_sketch(pixel[0], pixel[1])
        if not name:
            return False
        tree = getattr(self, '_feature_tree_widget', None)
        select = getattr(tree, 'select_feature', None)
        if callable(select):
            select(name)
        overlay = self._sketch_overlay()
        if overlay is not None:
            overlay._host_viewport = self
            setter = getattr(overlay, 'set_selected_sketches', None)
            if callable(setter):
                setter((name,))
        return True

    def _push_tree_sketch_selection(self, names=None) -> None:
        """The current sketch row (R2). A non-sketch row or a clear empties.

        Single-select only. Does not move the camera (R6). Does not
        write the eye, planes, or the editor.
        """
        if names is None:
            tree = getattr(self, '_feature_tree_widget', None)
            getter = getattr(tree, 'selected_feature_names', None)
            names = getter() if callable(getter) else ()
        part = getattr(self, '_part', None)
        feats = getattr(part, 'features', ()) or ()
        by_name = {f.name: f for f in feats}
        current = None
        for name in names or ():
            current = name
            break
        sketches = []
        feat = by_name.get(current) if current else None
        if feat is not None and getattr(feat, 'kind', '') == 'sketch':
            sketches.append(feat.name)
        elif current:
            tree = getattr(self, '_feature_tree_widget', None)
            idle = getattr(tree, 'idle_row_named', None)
            if callable(idle) and idle(current) is not None:
                sketches.append(current)
        overlay = self._sketch_overlay()
        if overlay is None:
            return
        overlay._host_viewport = self
        setter = getattr(overlay, 'set_selected_sketches', None)
        if callable(setter):
            setter(sketches)

    def _emphasis_settings(self):
        """The QSettings the parent window already uses, or None.

        Walks up so a viewport embedded in the main window reads the
        same store as View ▸ Selection Tint / Highlight Tint /
        Part Tint, and a viewport built
        alone in a test does not open the machine's real settings.
        """
        parent = self.parent()
        while parent is not None:
            getter = getattr(parent, '_settings', None)
            if callable(getter):
                try:
                    return getter()
                except (AttributeError, RuntimeError, TypeError):
                    return None
            parent = parent.parent() if callable(getattr(parent, 'parent', None)) else None
        return None

    def _apply_emphasis_settings(self, widget) -> None:
        """Push stored tints onto a freshly built GL widget."""
        try:
            from kenforma.ui.emphasis import apply_emphasis_settings
            apply_emphasis_settings(widget, self._emphasis_settings())
        except (AttributeError, TypeError, ValueError):
            # A widget without set_emphasis_colors, or a corrupt
            # store: today's look is already the default.
            pass

    def _apply_interaction_scale_settings(self, widget) -> None:
        """Push stored target / floor onto the adaptive-scale controller.

        Called from Edit ▸ Preferences. Window / GL construction
        does not read these keys — the controller loads them on
        first use from the cached store.
        """
        try:
            from kenforma.ui.gl.adaptive_scale import (
                apply_interaction_scale_settings,
            )
            apply_interaction_scale_settings(widget, self._emphasis_settings())
        except (AttributeError, TypeError, ValueError, ImportError):
            pass

    def _get_or_create_gl(self):
        """Lazily create the GL viewport. Returns None if unavailable.
        Never caches None — always retries so installing PyOpenGL and
        rerunning works without restarting the app."""
        # Return cached widget only if it was successfully created
        if getattr(self, '_gl_widget', None) is not None:
            return self._gl_widget
        try:
            from kenforma.ui.gl_viewport import (
                _GL_AVAILABLE, _GL_IMPORT_ERROR
            )
            if not _GL_AVAILABLE:
                print(f"[Viewport] OpenGL not available: {_GL_IMPORT_ERROR}")
                print("[Viewport] Fix: pip install PyOpenGL PyOpenGL_accelerate")
                return None
            widget = _new_gl_widget()
            if widget is None:
                return None
            self._apply_emphasis_settings(widget)
            self._apply_box_filter(widget)
            # Forward shader-compile signals up so the mainwindow's error
            # panel can subscribe on the parent KenformaViewport without
            # caring whether the GL widget was lazily created.
            try:
                widget.shaderCompileFailed.connect(self.shaderCompileFailed)
                widget.shaderCompileSucceeded.connect(self.shaderCompileSucceeded)
                try:
                    widget.boxSelected.connect(self.boxSelected)
                except (AttributeError, RuntimeError):
                    pass
            except (AttributeError, RuntimeError):
                # Older GL widget without the signals, or Qt teardown race.
                pass
            self._gl_widget = widget
            self._watch_for_context_menu(widget)
            overlay = getattr(self, '_draft_overlay', None)
            if overlay is not None:
                self.set_draft_overlay(overlay)
            return self._gl_widget
        except (ImportError, OSError, RuntimeError) as e:
            # Same failure modes as the pre-create above.
            import logging
            logging.getLogger('kenforma.viewport').warning(
                "GL widget creation failed: %s", e,
            )
            import traceback; traceback.print_exc()
        return None

    def _desktop_context_failed(self, gl) -> bool:
        """True when a shown, non-empty widget never got a desktop GL context.

        ``isValid`` is false until the widget is shown, so a hidden
        widget is not a failure. A visible widget with no pixels (a
        collapsed splitter, or before layout has given it a size) is
        not a failure either: ``QOpenGLWidget`` initializes on show or
        resize only once the size is non-empty. ``AA_UseDesktopOpenGL``
        disables Qt's software fallback; a widget that stays invalid
        once it is on screen and has a size is the no-GL case.
        """
        if gl is None:
            return False

        def _failed_now() -> bool:
            return (
                bool(gl.isVisible())
                and int(gl.width()) > 0
                and int(gl.height()) > 0
                and not bool(gl.isValid())
            )

        try:
            if not (bool(gl.isVisible()) and not bool(gl.isValid())):
                return False
        except (AttributeError, RuntimeError):
            return False
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            app.processEvents()
        try:
            return _failed_now()
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return False

    def _retire_failed_desktop_context(self, gl) -> bool:
        """Drop a shown 3D view whose desktop context was not created.

        Leaves the widget object in place so a later load does not
        construct a second ``QOpenGLWidget``. Returns True when the
        3D tab was removed.
        """
        if not self._desktop_context_failed(gl):
            return False
        print(
            "[Viewport] OpenGL not available: "
            "desktop OpenGL context was not created"
        )
        if self._stack.indexOf(gl) >= 0:
            self._stack.removeWidget(gl)
        self._previews.pop('__3d__', None)
        for i in range(self._tabs.count() - 1, -1, -1):
            if self._tabs.tabData(i) == TAB_3D:
                self._tabs.removeTab(i)
        return True

    def gl_diagnostics(self) -> str:
        """Return a diagnostic string about OpenGL availability."""
        try:
            from kenforma.ui.gl_viewport import _GL_AVAILABLE, _GL_IMPORT_ERROR
            if _GL_AVAILABLE:
                gl = getattr(self, '_gl_widget', None)
                failed = False
                if gl is not None:
                    try:
                        # Same rule as _desktop_context_failed: unshown,
                        # or visible but 0×0, is not a failed context.
                        # Help → OpenGL Diagnostics only reports a widget
                        # that was shown with a size and still has none.
                        failed = (
                            bool(gl.isVisible())
                            and int(gl.width()) > 0
                            and int(gl.height()) > 0
                            and not bool(gl.isValid())
                        )
                    except (AttributeError, RuntimeError, TypeError, ValueError):
                        failed = False
                if failed:
                    return (
                        "OpenGL: NOT available\n"
                        "Reason: desktop OpenGL context was not created\n"
                        "Fix: install or update a GPU driver that "
                        "provides OpenGL 3.3 core"
                    )
                return "OpenGL: available ✓"
            return f"OpenGL: NOT available\nReason: {_GL_IMPORT_ERROR}\nFix: pip install PyOpenGL PyOpenGL_accelerate"
        except (ImportError, AttributeError) as e:
            # ImportError: gl_viewport module missing. AttributeError: the
            # _GL_AVAILABLE / _GL_IMPORT_ERROR sentinels weren't defined
            # (broken install).
            return f"OpenGL: import failed — {e}"

    def load_part(self, part: 'Part', *, keep_camera: bool = False) -> None:
        """
        Load a Part — 3D GL viewport as primary tab, sketch previews secondary.
        Falls back to sketch-only if OpenGL is unavailable.

        ``keep_camera=False`` is a first open (or New): frame at the
        iso. ``keep_camera=True`` is a later Run / F5, including the
        rollback bar, and leaves the orbit alone. A true request
        before any fit has landed is a first load. A sitting sketch
        is the exception: File → New never fitted, so the first
        stroke's Run would otherwise dump the Normal To look for the
        iso. Exit still restores through the entry snapshot. A solid
        that appears while sitting latches ``document_camera_fitted``
        without rewriting Home, so the first Run after Exit keeps
        the restored view (#3186 / GPU N1).
        """
        from kenforma.ui.sketch_preview import SketchPreviewWidget

        sitting, draw_on, tool, constraint_kind, trim_kind, smart_dimension, corner_kind = (
            self._sitting_sketch_state())
        parked = self._park_draw_session()
        if keep_camera and not self.document_camera_fitted:
            keep_camera = False
        if sitting is not None:
            keep_camera = True

        self._part = part
        # A part replaces any assembly; drop it so a late transparency
        # signal cannot re-render one that is no longer on screen.
        self._assembly = None
        self._assembly_solve_result = None
        self._assembly_clash_report = None
        if not keep_camera:
            self.clear_home_pose()

        # Reference-plane visibility is scratchpad state, like face
        # aliases and instance transparency: a new Part means a new run,
        # so the eye toggles go back to their default. Without this the
        # planes were the one panel that quietly survived F5, which is
        # the opposite of what the UI now tells the user. See
        # kenforma.ui.scratchpad.
        from kenforma.ui.sketch_overlay import reset_plane_visibility
        reset_plane_visibility()
        # A writable plane (XY / XZ / YZ, an offset of those, or a
        # named planar face) is the same plane after F5, so it is put
        # back — drawing a second line must not require re-picking.
        # clear_sketch_plane re-arms the default draw tool and drops
        # constraint / Trim / Smart Dimension; _reapply puts them back.
        self.clear_sketch_plane()

        # Clear old previews — but keep the GL widget alive (removing it from
        # the stack and calling deleteLater destroys the C++ OpenGL context)
        gl_widget = getattr(self, '_gl_widget', None)
        # #3147: removeWidget + addWidget moves Qt focus to the editor.
        # Restore it only when the live GL widget already had it — do
        # not steal #3091's launch caret.
        gl_had_focus = False
        if gl_widget is not None:
            try:
                gl_had_focus = bool(gl_widget.hasFocus())
            except (AttributeError, RuntimeError):
                gl_had_focus = False
        # The drawing preview is kept alive across reloads like the GL
        # widget: rebuilding it would throw away the author's zoom and
        # pan on every F5.
        keep = {gl_widget, getattr(self, '_drawing_panel', None)}
        while self._stack.count() > 1:
            w = self._stack.widget(1)
            self._stack.removeWidget(w)
            if w not in keep:
                w.deleteLater()   # only delete sketch previews, not GL viewport
        self._previews.clear()

        self._tabs.blockSignals(True)
        while self._tabs.count():
            self._tabs.removeTab(0)

        # ── Feature tree FIRST — restores suppression/rollback onto part ─
        # Must happen before sketch list is computed so active_features is correct
        from kenforma.ui.sketch_normal_to import apply_idle_sketch_visibility
        apply_idle_sketch_visibility(self, part, sitting=sitting is not None)
        self._load_feature_tree(part)

        # Compute sketch list AFTER feature tree restores rollback/suppress state
        active = getattr(part, 'active_features', part.features)
        sketches = [
            (f.name, f.params['sketch'])
            for f in active
            if f.kind == 'sketch' and 'sketch' in f.params
        ]

        # ── 3D GL viewport tab (primary) ──────────────────────────────────
        gl = self._get_or_create_gl()
        if gl is not None:
            from kenforma.export.step import FeatureBuildError
            try:
                framed = self._upload_part_scene(
                    gl, part, keep_camera=keep_camera)
                self._stack.addWidget(gl)
                self._previews['__3d__'] = gl
                self._add_tab('3D', TAB_3D)
            except FeatureBuildError:
                # The Run handler, and the undo / new-document guards,
                # surface this. It is not drawn as a sharp stand-in.
                raise
            except (AttributeError, ValueError, RuntimeError) as e:
                # AttributeError: Part API mismatch. ValueError: a
                # feature parameter the GL path cannot consume.
                # RuntimeError: a GL context failure. Sketch tabs stay.
                # A compiler FeatureBuildError is re-raised above.
                import logging
                logging.getLogger('kenforma.viewport').warning(
                    "GL load_part failed: %s", e,
                )
                import traceback; traceback.print_exc()
                gl = None
                self._record_scene_glsl(part)
            else:
                # The cut, put back on the new geometry. See
                # _reapply_section for why it is re-sent and not assumed.
                self._reapply_section()
                if framed and self.remember_home_pose():
                    self._document_camera_fitted = True
                elif (sitting is not None
                      and not self.document_camera_fitted
                      and _part_has_fittable_solid(part)):
                    # A solid arrived while the sketch still owns the
                    # camera. Latch fitted without rewriting Home: the
                    # first Run after Exit must keep the restored view
                    # instead of snapping to the iso (#3186 / GPU N1).
                    # Skip bbox once fitted — a later stroke must not
                    # pay for it again (GPU N4).
                    self._document_camera_fitted = True
        else:
            self._record_scene_glsl(part)
        self._reapply_sketch_plane(
            sitting, draw_on, tool,
            constraint_kind, trim_kind, smart_dimension, corner_kind)
        self._unpark_draw_session(parked)
        self._note_dof_load()

        # ── Sketch preview tabs (secondary) ───────────────────────────────
        for name, sk in sketches:
            preview = SketchPreviewWidget()
            preview._dof_session = self._dof
            report = self._dof.current_report()
            findings = report.findings if report is not None else None
            preview.load_sketch(sk, name, findings=findings)
            preview.dimension_resized.connect(self.sketch_dimension_resized)
            preview.dimension_label_moved.connect(
                self.sketch_dimension_label_moved)
            preview.dimension_edit_requested.connect(
                lambda index, sketch=sk: (
                    self.sketch_dimension_edit_requested.emit(index, sketch)))
            preview.status_message.connect(self.status_message)
            preview.set_dimension_mode(self.sketch_dimension_mode)
            self._stack.addWidget(preview)
            self._previews[name] = preview
            self._tabs.addTab(name)

        # Select 3D tab if available, else last sketch. A shown widget
        # whose desktop context never came up is the no-GL case: drop
        # the black 3D tab and land on the sketch (or the empty page).
        if gl is not None:
            self._tabs.setCurrentIndex(0)
            self._stack.setCurrentIndex(1)
            if gl_had_focus:
                try:
                    gl.setFocus(Qt.FocusReason.OtherFocusReason)
                except (AttributeError, RuntimeError):
                    pass
            if self._retire_failed_desktop_context(gl):
                gl = None
        if gl is None and sketches:
            last_idx = len(sketches) - 1
            self._tabs.setCurrentIndex(last_idx)
            self._stack.setCurrentIndex(last_idx + 1)
        elif gl is None:
            self._stack.setCurrentIndex(0)

        self._tabs.blockSignals(False)
        self._tabs.setVisible(self._tabs.count() > 0)

        mat = part.material.name if hasattr(part, 'material') else ''
        self._header.setText(
            f"Part: '{part.name}'  ·  "
            f"{part.n_features} features  ·  "
            f"{len(sketches)} sketch{'es' if len(sketches) != 1 else ''}  ·  "
            f"{mat}"
        )
        self.set_presentation_from_run(part=part)
        self.set_mate_distance_marks(())
        self.set_mate_corridors(())
        self.set_mate_snap_mode(False)
        # load_part resets plane visibility. A featureless Part is
        # File → New / startup: the three datum planes are the origin,
        # and they must be on without a separate eye click. A part
        # that has features keeps the hidden-by-default planes.
        from kenforma.ui.new_document import part_is_featureless
        if part_is_featureless(part):
            self.show_origin_planes()

    def scene_glsl(self) -> str:
        """SDF GLSL last uploaded. Featureless New is the empty field.

        Reads the scene, not FakeGL ``cleared``. Prefer the widget's
        uploaded source when one is attached.
        """
        gl = getattr(self, '_gl_widget', None)
        uploaded = getattr(gl, '_sdf_glsl', None)
        if uploaded:
            return uploaded
        return getattr(self, '_scene_glsl', '') or ''

    def _record_scene_glsl(self, part) -> None:
        from kenforma.ui.new_document import scene_glsl_for_part
        self._scene_glsl = scene_glsl_for_part(part)

    def _upload_part_scene(self, gl, part, *, keep_camera: bool = False) -> bool:
        """Upload SDF. The compiler is the only shader build.

        ``gl.load_part`` compiles and rebuilds once, including for
        File → New. A featureless Part is the empty field that
        compile already emitted. This does not write ``_sdf_glsl``
        again and does not rebuild a second time. A failure in that
        load propagates to the caller, which logs it.

        ``keep_camera`` is always forwarded. The loader returns True
        only when it fitted a solid; that bool is this method's return.
        A TypeError from the compile is not caught and retried without
        ``keep_camera``: that would reset the camera on a real error.
        """
        from kenforma.ui.new_document import scene_glsl_for_part
        framed = False
        loader = getattr(gl, 'load_part', None)
        if callable(loader):
            framed = bool(loader(part, keep_camera=keep_camera))
        uploaded = getattr(gl, '_sdf_glsl', '') or ''
        self._scene_glsl = uploaded or scene_glsl_for_part(part)
        return framed

    def show_origin_planes(self) -> None:
        """Turn on XY / XZ / YZ for the part currently loaded.

        ``load_part`` resets plane visibility. File → New must not
        wait on F5 of typed boilerplate — the three datum planes
        are the origin. The overlay already draws them; this is
        the eye-toggle, not a GL rewrite.
        """
        part = getattr(self, '_part', None)
        if part is None:
            return
        from kenforma.ui.sketch_overlay import set_plane_visible
        for plane in (
            getattr(part, 'XY_plane', None),
            getattr(part, 'XZ_plane', None),
            getattr(part, 'YZ_plane', None),
        ):
            if plane is not None:
                set_plane_visible(plane, True)
        tree = getattr(self, '_feature_tree_widget', None)
        rebuild = getattr(tree, '_rebuild_tree', None)
        if callable(rebuild):
            rebuild()
        self._on_sketch_visibility_changed(None, True)

    def _component_part(self, assembly):
        """First instance part that has features.

        The rollback bar and the suppress column are the part
        feature tree. An assembly document shows that tree for one
        component so a step back and a suppress re-run this
        assembly with the scratchpad applied, the same way a part
        document does.
        """
        for inst in getattr(assembly, 'instances', ()) or ():
            part = getattr(inst, 'part', None)
            features = getattr(part, 'features', None) if part is not None else None
            if features:
                return part
        return None

    def load_assembly(self, assembly, solve_result=_OMITTED,
                      clash_report=_OMITTED, *, keep_camera: bool = False) -> None:
        """Load an Assembly — shows the assembly tree tab.

        ``keep_camera=False`` asks the loader to frame. Home and
        ``_document_camera_fitted`` are stored only when that call
        returns True, which is a solid that was actually fitted.
        ``keep_camera=True`` re-uploads the assembly and leaves
        position, target, up, fov and the Home pose alone. A true
        request before any fit has landed is a first load. A sitting
        sketch keeps the camera the same way :meth:`load_part` does,
        and the sitting plane plus sketch modes are put back after
        ``clear_sketch_plane`` the same way (#3186 / QA2 N1).

        The feature tree is the first component that has features,
        loaded before the GPU upload so a rollback or a suppress
        restored onto that part is what gets compiled.

        A reload of this same assembly object that omits
        ``solve_result`` or ``clash_report`` reuses the last value
        this viewport was given. :meth:`apply_clash_report` updates
        that remembered report. An explicit ``None``, or a different
        assembly, does not reuse. Edit ▸ Undo reloads the assembly
        on screen this way, so the mate status and the clash list
        stay. The window may still mark the clash list stale.
        """
        from kenforma.ui.assembly_view import AssemblyView

        sitting, draw_on, tool, constraint_kind, trim_kind, smart_dimension, corner_kind = (
            self._sitting_sketch_state())
        parked = self._park_draw_session()
        if keep_camera and not self.document_camera_fitted:
            keep_camera = False
        if sitting is not None:
            keep_camera = True

        same = assembly is getattr(self, '_assembly', None)
        if solve_result is _OMITTED:
            solve_result = self._assembly_solve_result if same else None
        if clash_report is _OMITTED:
            clash_report = self._assembly_clash_report if same else None

        self._part = None
        if not keep_camera:
            self.clear_home_pose()
        self.clear_sketch_plane()
        self.set_presentation_callouts(())
        self.set_mate_distance_from_assembly(assembly)

        # Clear old previews — keep GL widget alive
        gl_widget = getattr(self, '_gl_widget', None)
        gl_had_focus = False
        if gl_widget is not None:
            try:
                gl_had_focus = bool(gl_widget.hasFocus())
            except (AttributeError, RuntimeError):
                gl_had_focus = False
        keep = {gl_widget, getattr(self, '_drawing_panel', None)}
        while self._stack.count() > 1:
            w = self._stack.widget(1)
            self._stack.removeWidget(w)
            if w not in keep:
                w.deleteLater()
        self._previews.clear()

        self._tabs.blockSignals(True)
        while self._tabs.count():
            self._tabs.removeTab(0)

        # Before the GPU upload. Restores the rollback bar and the
        # suppress scratchpad onto the component the compiler reads.
        component = self._component_part(assembly)
        if component is not None:
            self._load_feature_tree(component)
        tree = getattr(self, '_feature_tree_widget', None)
        if tree is not None and hasattr(tree, 'set_subassemblies'):
            tree.set_chrome_context(in_assembly=True)
            tree.set_subassemblies(
                getattr(assembly, 'subassemblies', ()) or ())

        # Single assembly tab
        # 3D GL viewport for assembly
        gl = self._get_or_create_gl()
        gl_ok = False
        framed = False
        if gl is not None:
            try:
                framed = bool(gl.load_assembly(
                    assembly, keep_camera=keep_camera))
                self._stack.addWidget(gl)
                self._previews['__3d__'] = gl
                self._add_tab('3D', TAB_3D)
                gl_ok = True
                # True only when the loader fitted a solid. A later
                # Run must not latch the posed camera as Home.
                if framed and self.remember_home_pose():
                    self._document_camera_fitted = True
                elif (sitting is not None
                      and not self.document_camera_fitted
                      and _part_has_fittable_solid(component)):
                    self._document_camera_fitted = True
            except (AttributeError, ValueError, RuntimeError) as e:
                # Same failure classes as load_part above.
                import logging
                logging.getLogger('kenforma.viewport').warning(
                    "GL load_assembly failed: %s", e,
                )

        asm_view = AssemblyView()
        asm_view.load_assembly(
            assembly, solve_result=solve_result, clash_report=clash_report)
        asm_view.open_instance_requested.connect(self.open_instance_requested)
        asm_view.move_requested.connect(self.move_instance_requested)
        asm_view.insert_part_requested.connect(self.insert_part_requested)
        asm_view.insert_new_part_requested.connect(
            self.insert_new_part_requested)
        if hasattr(asm_view, 'subassembly_flexible_requested'):
            asm_view.subassembly_flexible_requested.connect(
                self.subassembly_flexible_requested)
        asm_view.transparency_changed.connect(self._on_instance_transparency)
        asm_view.visibility_changed.connect(self._on_instance_visibility)
        asm_view.status_message.connect(self.status_message)
        asm_view.mate_selected.connect(self.mate_selected)
        asm_view.instance_selected.connect(self.instance_selected)
        self._assembly = assembly
        self._assembly_solve_result = solve_result
        self._assembly_clash_report = clash_report
        self._stack.addWidget(asm_view)
        self._previews['__assembly__'] = asm_view
        self._tabs.addTab(f'Assembly: {assembly.name}')

        # 3D first when the GL view actually loaded, otherwise the tree.
        # ``gl_ok`` rather than ``gl is not None``: a GL widget that
        # exists but raised out of load_assembly added no tab, so its
        # widget is not in the stack either.  Selecting by widget keeps
        # this right whatever the stack indices happen to be — the two
        # cases used to agree only because '3D' and 'Assembly' land on
        # the same index when one of them is absent.
        self._tabs.setCurrentIndex(0)
        self._stack.setCurrentWidget(gl if gl_ok else asm_view)
        if gl_ok and gl_had_focus:
            try:
                gl.setFocus(Qt.FocusReason.OtherFocusReason)
            except (AttributeError, RuntimeError):
                pass
        if gl_ok and self._retire_failed_desktop_context(gl):
            self._stack.setCurrentWidget(asm_view)
            self._tabs.setCurrentIndex(0)
        self._tabs.blockSignals(False)
        self._tabs.setVisible(True)

        self._header.setText(self._assembly_header(assembly, clash_report))
        self._reapply_sketch_plane(
            sitting, draw_on, tool,
            constraint_kind, trim_kind, smart_dimension, corner_kind)
        self._unpark_draw_session(parked)
        self._note_dof_load()

    def _assembly_header(self, assembly, report) -> str:
        """The assembly title ``load_assembly`` and ``apply_clash_report`` share.

        One sentence, so a clash update cannot drift from the text
        written when the assembly was loaded.
        """
        from kenforma.ui.interference import header_clause

        n = assembly.n_instances
        return (
            f"Assembly: '{assembly.name}'  ·  "
            f"{n} part{'s' if n != 1 else ''}  ·  "
            f"{assembly.n_mates} mates  ·  "
            f"{assembly.classification}"
            f"{header_clause(report)}"
        )

    def apply_clash_report(self, report) -> None:
        """Fill clash marks on the assembly already on screen.

        Does not reload the 3D view. The scene was built at open;
        the check only changes the tree marks and the header clause.
        The report is remembered with the assembly on screen, so a
        later reload of that same object does not drop it.
        """
        self._assembly_clash_report = report
        view = None
        previews = getattr(self, '_previews', None)
        if isinstance(previews, dict):
            view = previews.get('__assembly__')
        apply = getattr(view, 'apply_clash_report', None)
        if callable(apply):
            apply(report)
        assembly = getattr(self, '_assembly', None)
        if assembly is None:
            return
        self._header.setText(self._assembly_header(assembly, report))

    def _on_instance_transparency(self, instance, alpha: float) -> None:
        """Push a changed instance alpha to the 3D view.

        The GL widget reads ``inst.transparency`` off every instance when
        it loads an assembly, so re-loading the same assembly object is
        the supported way to make a changed alpha visible without
        reaching into the GPU seat's internals.
        """
        gl = getattr(self, '_gl_widget', None)
        assembly = getattr(self, '_assembly', None)
        if gl is None or assembly is None:
            return
        try:
            sync_occ = getattr(gl, 'sync_imported_mesh_visibility', None)
            if getattr(gl, '_assembly_occ_mesh_routed', False) and callable(sync_occ):
                sync_occ(assembly)
                gl.update()
                return
            gl.load_assembly(
                assembly,
                keep_camera=bool(self.document_camera_fitted),
            )
            gl.update()
        except (AttributeError, ValueError, RuntimeError) as e:
            # Same failure classes the initial load tolerates: a missing
            # GL stack must not break the tree-side toggle, which has
            # already taken effect on the instance.
            import logging
            logging.getLogger('kenforma.viewport').warning(
                "GL transparency refresh failed: %s", e,
            )

    def _on_instance_visibility(self) -> None:
        """Repaint after Hide / Isolate / Exit Isolate.

        The kernel hide flag already bumped the assembly visibility
        clock. A paint runs ``sync_product_hide``; this only asks for
        one. Reloading the assembly is the transparency path and would
        rebuild the tree's isolate session.
        """
        gl = getattr(self, '_gl_widget', None)
        if gl is None:
            return
        try:
            sync = getattr(gl, 'sync_product_hide', None)
            if callable(sync):
                sync()
            gl.update()
        except (AttributeError, ValueError, RuntimeError) as e:
            import logging
            logging.getLogger('kenforma.viewport').warning(
                "GL visibility refresh failed: %s", e,
            )

    def show_drawing_preview(self, result, *, kendraw_path=None) -> None:
        """Add or update the Drawing tab for a rendered .kendraw sheet.

        Lives in the viewport's tab bar rather than a right-hand dock: a
        B-size sheet needs the wide pane, and the 3D view of the part the
        drawing references stays available on its own tab beside it.
        """
        from kenforma.ui.drawing_preview import DrawingPreviewPanel

        panel = getattr(self, '_drawing_panel', None)
        if panel is None:
            panel = DrawingPreviewPanel()
            panel.status_message.connect(self.status_message)
            self._drawing_panel = panel
        if self._previews.get('__drawing__') is not panel:
            # A run rebuilt the tab bar; re-attach the surviving panel.
            self._stack.addWidget(panel)
            self._previews['__drawing__'] = panel
            self._add_tab('Drawing', TAB_DRAWING)
        panel.show_result(result, kendraw_path=kendraw_path)

        # Select it: the author pressed F5 on a drawing, so the sheet is
        # what they asked to see.
        idx = self._tabs.count() - 1
        self._tabs.setCurrentIndex(idx)
        self._stack.setCurrentIndex(idx + 1)
        self._tabs.setVisible(True)
        self._apply_drawing_tab_chrome()

    def clear_drawing_preview(self) -> None:
        """Empty the Drawing tab's contents, if one exists."""
        panel = getattr(self, '_drawing_panel', None)
        if panel is not None:
            panel.clear()

    @property
    def drawing_preview(self):
        """The drawing panel, or None before one has been made."""
        return getattr(self, '_drawing_panel', None)

    def clear(self) -> None:
        """Drop the previous document's viewport chrome.

        File → New used to flip the stack back to the empty page and
        leave the feature tree, its suppression scratchpad, and the
        last sketch tabs in place. The editor was a new file; the
        tree was not.
        """
        self.cancel_box_select()
        self._part = None
        self._assembly = None
        self._assembly_solve_result = None
        self._assembly_clash_report = None
        self._focused_feature = None
        self._scene_glsl = ''
        self._draft_overlay = None
        compiler = getattr(self, '_compiler', None)
        if compiler is not None:
            compiler.draft_overlay = None
            compiler.last_draft_overlay = None
            compiler.curvature_overlay = None
            compiler.last_curvature_overlay = None
        self.arm_camera_fit()
        self.clear_home_pose()
        self.arm_camera_fit()
        self.clear_section()
        self.clear_sketch_plane()
        from kenforma.ui.sketch_overlay import reset_plane_visibility
        reset_plane_visibility()
        self._idle_sketches = ()
        overlay = self._sketch_overlay()
        if overlay is not None:
            setter = getattr(overlay, 'set_idle_sketches', None)
            if callable(setter):
                setter(())

        tree = getattr(self, '_feature_tree_widget', None)
        if tree is not None:
            clearer = getattr(tree, 'clear', None)
            if callable(clearer):
                clearer()
            try:
                tree.hide()
            except (AttributeError, RuntimeError):
                pass

        gl = getattr(self, '_gl_widget', None)
        if gl is not None:
            drop = getattr(gl, 'clear', None)
            if callable(drop):
                try:
                    drop()
                except (AttributeError, RuntimeError, TypeError):
                    pass
            camera = getattr(gl, '_camera', None)
            frame = getattr(camera, 'frame_empty_document', None)
            if callable(frame):
                # File → Close has no follow-up load_part. The empty
                # page is the same iso File → New frames (#3186).
                frame()

        self.clear_drawing_preview()

        keep = {
            gl,
            getattr(self, '_drawing_panel', None),
            self._stack.widget(0) if self._stack.count() else None,
        }
        while self._stack.count() > 1:
            w = self._stack.widget(1)
            self._stack.removeWidget(w)
            if w not in keep:
                w.deleteLater()
        self._previews.clear()

        self._tabs.blockSignals(True)
        while self._tabs.count():
            self._tabs.removeTab(0)
        self._tabs.blockSignals(False)
        self._tabs.setVisible(False)
        self._stack.setCurrentIndex(0)
        self._header.setText('No part loaded')
        self._apply_drawing_tab_chrome()

    # ── Tab switching ─────────────────────────────────────────────────────────

    def _add_tab(self, label: str, tab_id: str | None = None) -> int:
        """Add a tab. ``tab_id`` is what the chrome checks, not the label."""
        index = self._tabs.addTab(label)
        if tab_id:
            self._tabs.setTabData(index, tab_id)
        return index

    def _tab_index(self, tab_id: str) -> int:
        tabs = getattr(self, '_tabs', None)
        if tabs is None:
            return -1
        for index in range(tabs.count()):
            if tabs.tabData(index) == tab_id:
                return index
        return -1

    def drawing_tab_active(self) -> bool:
        """True when the Drawing tab is the one on screen.

        The check is the tab's stored id, not its label, so a rename
        or a translation does not stop F, the chip, or the numpad.
        """
        tabs = getattr(self, '_tabs', None)
        if tabs is None or tabs.isHidden():
            return False
        index = tabs.currentIndex()
        if index < 0:
            return False
        return tabs.tabData(index) == TAB_DRAWING

    def toggle_sheet_and_3d(self) -> None:
        """Sheet | 3D. Switch between the Drawing tab and the 3D tab."""
        tabs = getattr(self, '_tabs', None)
        if tabs is None:
            return
        if self.drawing_tab_active():
            other = self._tab_index(TAB_3D)
            if other >= 0:
                tabs.setCurrentIndex(other)
            return
        drawing = self._tab_index(TAB_DRAWING)
        if drawing >= 0:
            tabs.setCurrentIndex(drawing)

    def _apply_drawing_tab_chrome(self) -> None:
        """Drawing tab: chip reads DRAWING, and the 3D header verbs hide.

        Home, Fit, and the box-select bar frame the 3D camera. On the
        sheet they would sit beside Fit sheet and mean the wrong thing.
        """
        drawing = self.drawing_tab_active()
        for name in ('_home_btn', '_fit_btn', '_box_filter_bar'):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.setVisible(not drawing)
        chip = getattr(self, '_mode_chip', None)
        chrome = getattr(self, '_authoring_chrome', None)
        if chip is not None and chrome is not None:
            self._paint_authoring_chrome(chrome)

    def _on_tab_changed(self, idx: int) -> None:
        if idx >= 0:
            self._stack.setCurrentIndex(idx + 1)
        self._apply_drawing_tab_chrome()


def _entity_hover_key(hover):
    if hover is None:
        return None
    entity = getattr(hover, 'entity', None)
    dot = getattr(hover, 'dot', None)
    return (
        getattr(entity, 'key', None) or getattr(entity, 'name', ''),
        str(getattr(hover, 'kind', '') or ''),
        str(getattr(dot, 'role', '') or '') if dot is not None else '',
    )


_HOVER_CURSOR_CACHE = {}


def _entity_hover_cursor(badge: str, dpr: float = 1.0):
    """32 px SVG cursor, rendered at the screen pixel ratio."""
    from PyQt6.QtCore import QByteArray, QRectF, Qt
    from PyQt6.QtGui import QPainter, QPixmap
    from PyQt6.QtSvg import QSvgRenderer

    from kenforma.ui.sketch_entity_feedback import CURSOR_BADGE_PX

    kind = str(badge or 'line')
    if kind not in ('line', 'arc', 'point', 'midpoint', 'centre'):
        kind = 'line'
    scale = max(1.0, float(dpr) if dpr else 1.0)
    cache_key = (kind, round(scale, 3))
    cached = _HOVER_CURSOR_CACHE.get(cache_key)
    if cached is not None:
        return cached
    logical = int(CURSOR_BADGE_PX)
    pixels = max(logical, int(round(logical * scale)))
    svg = _hover_cursor_svg(kind)
    renderer = QSvgRenderer(QByteArray(svg.encode('utf-8')))
    pixmap = QPixmap(pixels, pixels)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, pixels, pixels))
    painter.end()
    pixmap.setDevicePixelRatio(scale)
    _HOVER_CURSOR_CACHE[cache_key] = pixmap
    return pixmap


def _hover_cursor_svg(kind: str) -> str:
    from importlib.resources import files

    name = f'hover_{kind}.svg'
    return files('kenforma.ui').joinpath('cursors', name).read_text(
        encoding='utf-8')
