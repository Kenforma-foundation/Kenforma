"""
kenforma.ui.safe_camera
=======================
Safe camera pack — Home / Fit recovery, no Qt.

Seat 5 UX bet #4. Fitzmaurice et al. (Safe 3D Navigation) and Khan
et al. (ViewCube): users get lost in empty or upside-down space;
recovery must be one gesture, always reachable. Digest §1 patterns,
§5.1 viewport verbs, §5.2 rank 4.

No Qt. The window and the viewport paint what this module names.
Decision 5 pins the behaviour strings here so tests do not need a
display. Camera math stays on :class:`~kenforma.ui.gl.camera.OrbitCamera`;
this module only snapshots, restores, and classifies a pose.

What this slice is
------------------
* **Home** restores the known-good framing from when the model loaded
  (or a default isometric + fit when no snapshot exists).
* **Fit** reframes the selection, or the whole model if nothing is
  selected. Orbit is left alone — same contract as ``fit_scene``.
* Home and Fit are always on primary chrome (viewport header) and
  the View menu. Not buried in a long tail.

What this slice is not
----------------------
* The ViewCube widget. That lives in :mod:`kenforma.ui.viewcube`
  and is on when ``VIEWCUBE_V1`` is true. This module still only
  snapshots, restores, and classifies a pose.
* A rewrite of ``ui/gl/``. Call ``fit_scene`` / ``fit_bounds`` and
  the camera's public azimuth / elevation / distance / target.
* Named-face HUD (bet 5). DualBrep / CADFS / Sync clone /
  sheet-metal ribbons / chat-exec AI.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence


# ── One-word stems (localizable; icons stay stable across locales) ───────────

STEM_HOME = 'Home'
STEM_FIT = 'Fit'

# ── Decision 5 — strings that promise a behaviour ────────────────────────────

HOME_DONE = 'Restored the home view.'
FIT_DONE = 'Fitted the view to the scene.'
FIT_SELECTION_DONE = 'Fitted the view to the selection.'
HOME_EMPTY = (
    'Nothing to restore — run a part or an assembly first (F5).')
FIT_EMPTY = (
    'Nothing to fit — run a part or an assembly first (F5).')
NO_VIEWPORT = 'This build has no 3D viewport to fit.'
RECOVERED_HOME = 'Camera recovered — home view restored.'
RECOVERED_FIT = 'Camera recovered — view fitted to the scene.'

HOME_HINT = (
    'Home restores the known-good framing from when the model loaded. '
    'Use it if the camera is lost, upside-down, or looking at empty space.'
)
FIT_HINT = (
    'Fit reframes the selection, or the whole model if nothing is selected. '
    'Orbit stays; only the framing changes.'
)
SAFE_NAV_HELP = (
    'Home restores a known-good framing. Fit reframes the model. '
    'Middle-drag orbits, Alt+left-drag orbits on a trackpad, '
    'right-drag pans, scroll zooms. '
    'If the camera is lost, Home or Fit recovers. '
    'The ViewCube in the corner snaps Front, Top, Right, and the '
    'other faces, edges, and corners.'
)

# Shortcut-sheet phrases. Home and F are viewport-scoped so the editor
# still types / jumps to the start of the line. The View menu and the
# header buttons stay reachable without those keys.
SHEET_HOME = 'Home'
SHEET_FIT = 'F'
SHEET_HOME_ROW = 'Home — restore the known-good camera'
SHEET_FIT_ROW = 'Fit — frame the selection or the whole model'
SHEET_RECOVERY = 'Home or Fit recovers a lost camera'
SHEET_VIEWCUBE = (
    'ViewCube — click Front, Top, Right, or any face, edge, or corner'
)
SHEET_SCOPE = '3D view'

# ── ViewCube ─────────────────────────────────────────────────────────────────

#: On by default. The widget is :mod:`kenforma.ui.viewcube`: six faces,
#: twelve edges, eight corners. Home and Fit are unchanged.
VIEWCUBE_V1 = True
STANDARD_VIEWS = ('Front', 'Top', 'Right')

# ── Lost-camera thresholds (match OrbitCamera clips) ─────────────────────────

#: ``OrbitCamera.orbit`` clips elevation to ±89°. Near either pole the
#: user is looking almost straight along ±Z — Safe 3D Nav's
#: "upside-down / lost framing" case. A snapped Top or Bottom sits
#: just inside ±90° and is a chosen view, not a lost one; see
#: :func:`is_lost`.
ELEVATION_LOST_DEG = 80.0

#: ``OrbitCamera.zoom`` / ``fit`` clamp distance to [0.01, 20] metres.
DISTANCE_MIN_M = 0.01
DISTANCE_MAX_M = 20.0
DISTANCE_LOST_LO_M = 0.015
DISTANCE_LOST_HI_M = 18.0

#: Default isometric when no load-time snapshot exists. Azimuth /
#: elevation of :func:`kenforma.ui.viewcube.home_angles` (Front-Right-Top
#: in :data:`kenforma.ui.viewcube.NAMED_VIEWS`). Fit then frames
#: whatever is loaded. The stock OrbitCamera target is a leftover of
#: the sample bracket and is *not* a known-good home for an arbitrary
#: part.


def _default_home():
    from kenforma.ui.viewcube import home_angles
    azimuth, elevation = home_angles()
    return float(azimuth), float(elevation)


DEFAULT_AZIMUTH_DEG, DEFAULT_ELEVATION_DEG = _default_home()


@dataclass(frozen=True)
class CameraPose:
    """A snapshot of the orbit camera's public fields."""

    azimuth: float
    elevation: float
    distance: float
    target: tuple[float, float, float]
    # Screen up. None derives world +Z from azimuth and elevation.
    # ``write_pose`` does not put a stored roll back onto a free orbit.
    up: Optional[tuple[float, float, float]] = None


@dataclass(frozen=True)
class CameraPack:
    """What the chrome should offer for recovery.

    Derived from whether a GL widget can frame and whether a home
    snapshot exists. Buttons stay visible even when a row is dark —
    a missing viewport is worth saying, not hiding.
    """

    home_enabled: bool
    fit_enabled: bool
    has_home: bool


def read_pose(camera) -> Optional[CameraPose]:
    """Copy azimuth / elevation / distance / target, or None."""
    if camera is None:
        return None
    try:
        target = getattr(camera, 'target')
        xyz = (float(target[0]), float(target[1]), float(target[2]))
        up = getattr(camera, 'view_up', None)
        up_xyz = None
        if up is not None:
            up_xyz = (float(up[0]), float(up[1]), float(up[2]))
        return CameraPose(
            azimuth=float(camera.azimuth),
            elevation=float(camera.elevation),
            distance=float(camera.distance),
            target=xyz,
            up=up_xyz,
        )
    except (AttributeError, TypeError, ValueError, IndexError):
        return None


def write_pose(camera, pose: CameraPose) -> bool:
    """Restore a snapshot onto a camera that already exists.

    Mutates ``target`` in place when it is a 3-vector (numpy or list)
    so an :class:`~kenforma.ui.gl.camera.OrbitCamera` keeps its array
    type and ``pan`` still works. Returns whether the write landed.
    """
    if camera is None or pose is None:
        return False
    try:
        camera.azimuth = float(pose.azimuth)
        camera.elevation = float(pose.elevation)
        camera.distance = float(pose.distance)
        values = (float(pose.target[0]), float(pose.target[1]),
                  float(pose.target[2]))
        target = getattr(camera, 'target', None)
        if target is not None and len(target) >= 3:
            try:
                target[0], target[1], target[2] = values
            except (TypeError, ValueError):
                camera.target = list(values)
        else:
            camera.target = list(values)
        # Free orbit derives up from azimuth and elevation. Restoring
        # a stored roll here would put an old picture roll back into
        # the turntable. The sketch path sets view_up after this write.
        if hasattr(camera, 'view_up'):
            camera.view_up = None
        return True
    except (AttributeError, TypeError, ValueError):
        return False


def apply_default_orientation(camera) -> bool:
    """Reset azimuth / elevation to the default isometric.

    Distance and target stay; the caller then ``fit_scene`` so the
    framing matches whatever is loaded. Used when Home has no
    load-time snapshot.
    """
    if camera is None:
        return False
    try:
        camera.azimuth = float(DEFAULT_AZIMUTH_DEG)
        camera.elevation = float(DEFAULT_ELEVATION_DEG)
        if hasattr(camera, 'view_up'):
            camera.view_up = None
        return True
    except (AttributeError, TypeError, ValueError):
        return False


def read_orientation(camera) -> Optional[tuple[float, float]]:
    """Azimuth and elevation only.

    Fit saves this pair before it reframes. Zoom-to-fit keeps the
    angle the user orbited or snapped to, and changes distance and
    target. Home is the row that restores an orientation.
    """
    if camera is None:
        return None
    try:
        return (float(camera.azimuth), float(camera.elevation))
    except (AttributeError, TypeError, ValueError):
        return None


def restore_orientation(camera, orientation) -> bool:
    """Write azimuth and elevation back. Distance and target stay."""
    if camera is None or orientation is None:
        return False
    try:
        camera.azimuth = float(orientation[0])
        camera.elevation = float(orientation[1])
        return True
    except (AttributeError, TypeError, ValueError, IndexError):
        return False


def _named_pole(elevation: float) -> bool:
    """A ViewCube / numpad Top or Bottom snap, not a free-orbit pole."""
    try:
        from kenforma.ui.viewcube import is_named_pole_elevation
    except ImportError:
        return False
    return is_named_pole_elevation(elevation)


def is_lost(pose: Optional[CameraPose],
            home: Optional[CameraPose] = None) -> bool:
    """Whether the camera has left a recoverable framing.

    True near the elevation poles (upside-down / looking into the
    ground plane), at the zoom clips (inside the solid or a kilometre
    out), or when the target has wandered far from the home target.
    A snapped Top or Bottom is the exception: that elevation is a
    chosen view, so Fit after it does not say the camera was recovered.
    An exact ±90° pose is still lost. None is not lost — there is no
    camera to recover.
    """
    if pose is None:
        return False
    if (abs(pose.elevation) >= ELEVATION_LOST_DEG
            and not _named_pole(pose.elevation)):
        return True
    if pose.distance <= DISTANCE_LOST_LO_M:
        return True
    if pose.distance >= DISTANCE_LOST_HI_M:
        return True
    if home is not None:
        dx = pose.target[0] - home.target[0]
        dy = pose.target[1] - home.target[1]
        dz = pose.target[2] - home.target[2]
        span = max(home.distance, 0.05)
        if (dx * dx + dy * dy + dz * dz) > (span * span):
            return True
    return False


def pack_for(*, can_fit: bool = False,
             has_home: bool = False) -> CameraPack:
    """Home is offered whenever Fit is, or when a snapshot exists."""
    fit_enabled = bool(can_fit)
    home_enabled = bool(can_fit or has_home)
    return CameraPack(
        home_enabled=home_enabled,
        fit_enabled=fit_enabled,
        has_home=bool(has_home),
    )


def home_message(*, restored: bool, was_lost: bool) -> str:
    """Status after Home. Decision 5 pins the recovery sentence."""
    if not restored:
        return HOME_EMPTY
    if was_lost:
        return RECOVERED_HOME
    return HOME_DONE


def fit_message(*, framed: bool, was_lost: bool,
                selection: bool = False) -> str:
    """Status after Fit. ``FIT_DONE`` matches the existing Fit row."""
    if not framed:
        return FIT_EMPTY
    if was_lost:
        return RECOVERED_FIT
    if selection:
        return FIT_SELECTION_DONE
    return FIT_DONE


def world_aabb(
    bbox_min: Sequence[float],
    bbox_max: Sequence[float],
    transform: Optional[Sequence[Sequence[float]]] = None,
) -> Optional[tuple[tuple[float, float, float], tuple[float, float, float]]]:
    """Axis-aligned box of the eight corners, after an optional 4×4.

    Used to frame a selected instance without reaching into
    ``ui/gl/compiler``. ``transform`` is row-major 4×4; None is identity.
    """
    try:
        lo = (float(bbox_min[0]), float(bbox_min[1]), float(bbox_min[2]))
        hi = (float(bbox_max[0]), float(bbox_max[1]), float(bbox_max[2]))
    except (TypeError, ValueError, IndexError):
        return None
    corners = (
        (lo[0], lo[1], lo[2]), (hi[0], lo[1], lo[2]),
        (lo[0], hi[1], lo[2]), (hi[0], hi[1], lo[2]),
        (lo[0], lo[1], hi[2]), (hi[0], lo[1], hi[2]),
        (lo[0], hi[1], hi[2]), (hi[0], hi[1], hi[2]),
    )
    if transform is None:
        return lo, hi
    try:
        t = transform
        out = []
        for x, y, z in corners:
            wx = (float(t[0][0]) * x + float(t[0][1]) * y
                  + float(t[0][2]) * z + float(t[0][3]))
            wy = (float(t[1][0]) * x + float(t[1][1]) * y
                  + float(t[1][2]) * z + float(t[1][3]))
            wz = (float(t[2][0]) * x + float(t[2][1]) * y
                  + float(t[2][2]) * z + float(t[2][3]))
            out.append((wx, wy, wz))
    except (TypeError, ValueError, IndexError):
        return None
    xs = [p[0] for p in out]
    ys = [p[1] for p in out]
    zs = [p[2] for p in out]
    return ((min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))


__all__ = (
    'CameraPack',
    'CameraPose',
    'DEFAULT_AZIMUTH_DEG',
    'DEFAULT_ELEVATION_DEG',
    'DISTANCE_LOST_HI_M',
    'DISTANCE_LOST_LO_M',
    'DISTANCE_MAX_M',
    'DISTANCE_MIN_M',
    'ELEVATION_LOST_DEG',
    'FIT_DONE',
    'FIT_EMPTY',
    'FIT_HINT',
    'FIT_SELECTION_DONE',
    'HOME_DONE',
    'HOME_EMPTY',
    'HOME_HINT',
    'NO_VIEWPORT',
    'RECOVERED_FIT',
    'RECOVERED_HOME',
    'SAFE_NAV_HELP',
    'SHEET_FIT',
    'SHEET_FIT_ROW',
    'SHEET_HOME',
    'SHEET_HOME_ROW',
    'SHEET_RECOVERY',
    'SHEET_SCOPE',
    'SHEET_VIEWCUBE',
    'STANDARD_VIEWS',
    'STEM_FIT',
    'STEM_HOME',
    'VIEWCUBE_V1',
    'apply_default_orientation',
    'fit_message',
    'home_message',
    'is_lost',
    'pack_for',
    'read_orientation',
    'read_pose',
    'restore_orientation',
    'world_aabb',
    'write_pose',
)
