"""
kenforma.ui.sketch_on_plane
===========================
U1 item 4, first slice: pick a plane or a planar face, and sit the
sketch overlay on that frame.

No Qt. The window turns the mode on, feeds it the viewport's
``faceSelected`` payloads (or a standard-plane key from the menu), and
hands the resulting frame to the overlay. Everything decidable without
a display — whether a pick is taken, which frame it names, what the
status bar says — is here.

What this slice does, and what it does not
------------------------------------------
It **places**. A successful pick or a chosen XY/XZ/YZ plane becomes a
:class:`SketchOnPlane` the overlay can draw. The drawing half —
:mod:`kenforma.ui.sketch_draw` and :mod:`kenforma.ui.sketch_emit` —
writes ``sk.line`` / ``sk.circle`` / ``sk.arc`` / a closed
``sk.line`` rectangle / a closed ``sk.line`` polygon (N≥3) /
a two-arc two-line slot / ``sk.curve_points`` (interpolation
spline) / ``sk.ellipse`` when that frame is a reference plane
(XY / XZ / YZ, or an
``offset_plane`` of those) or a named planar face
(``part.plane_from_face('Boss.top')``). A cylinder stays refused:
the kernel's ``plane_from_face`` is ``FeatureBuildError``. Selected
overlay entities write ``sk.horizontal`` / ``sk.vertical`` /
``sk.equal`` / ``sk.parallel`` / ``sk.perpendicular`` /
``sk.midpoint`` / ``sk.coincident`` / ``sk.concentric`` /
``sk.symmetric`` / ``sk.distance``
(:mod:`kenforma.ui.sketch_constraint`); construction unwraps in the
kernel. A click on a line or an arc can trim a dangling end
back to a finite crossing, or extend the clicked end to another
line's supporting line or a finite arc
(:mod:`kenforma.ui.sketch_trim`). Split still breaks one
``sk.line`` into two that share a minted or reused point
(:mod:`kenforma.ui.sketch_split`) — lines only. Circles,
ellipses and splines are not cutters and are not trimmed.
The default draw tool
stays auto.

The outline refuses a face with no name ("no plane to anchor to"). A
cylinder is refused the same way the section view refuses it: an axis
is not a plane, and guessing one of the two planes you could build
from an axis would be guessing at what the user meant.

Units
-----
The frame is :class:`~kenforma.geometry.sketch_frame.SketchPlaneFrame`:
origin in **SI metres**, axes dimensionless. That is what
``named_face_frame`` and ``sketch_plane_frame`` already speak, so this
module converts nothing.
"""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass, replace
from typing import Optional, Sequence, Tuple

from kenforma.geometry.sketch_frame import (
    SUPPORTED_SKETCH_PLANES, SketchPlaneFrame, sketch_plane_frame,
)
from kenforma.ui.picking import Refusal, as_face_pick, angle_between_deg
from kenforma.ui.section_plane import unit

Vec3 = Tuple[float, float, float]

#: How close a face normal must be to a canonical Kenforma plane before
#: we reuse that plane's axes — including XZ's documented left-handed
#: convention. Same window the pick resolver already uses, so a face
#: that resolved as ``+Z`` sits on XY rather than on a freshly built
#: basis that happens to point the same way.
ALIGN_DEG = 5.0

#: What the status bar says when the mode comes on. Names the exit,
#: because a mode that eats clicks must say how to stop.
STARTED = ('Sketch on plane: click a planar face. Esc to cancel.')

#: And when it goes off.
STOPPED = 'Left the sketch.'

#: When the mode is on but the file is an assembly.
NOT_A_PART = ('Sketch on plane needs a part — open the .kenforma that '
              'builds one, not an assembly.')

#: When there is no run to place a plane against.
NEED_A_PART = 'Run a part first (F5).'


@dataclass(frozen=True)
class StandardPlane:
    """One of the three reference planes a menu can name.

    ``key`` is what a menu dispatches on, never the label — the same
    contract :class:`~kenforma.ui.section_plane.StandardPlane` uses.
    ``plane`` is the canonical ``'XY'`` / ``'XZ'`` / ``'YZ'``
    ``sketch_plane_frame`` accepts.
    """

    key:   str
    label: str
    plane: str


#: The three reference planes, in the order a menu lists them. The keys
#: match the section view's so a later reader does not have two
#: spellings of the same three planes.
STANDARD_PLANES: Tuple[StandardPlane, ...] = (
    StandardPlane('xy', 'XY plane', 'XY'),
    StandardPlane('xz', 'XZ plane', 'XZ'),
    StandardPlane('yz', 'YZ plane', 'YZ'),
)


@dataclass(frozen=True)
class SketchOnPlane:
    """A sketch sitting on a picked plane, as the overlay draws it.

    ``identifier`` is what was chosen — ``'Boss1.top'`` or ``'XY'`` —
    and is carried so the status line can name it without the caller
    remembering. ``kind`` is ``'face'`` or ``'plane'``. ``frame`` is
    the world placement the overlay projects.
    """

    identifier:    str
    frame:         SketchPlaneFrame
    kind:          str
    instance_name: str = ''
    context_slot:  str = ''
    datum_registered: bool = False
    # Edit Sketch pins the AST ``def`` lineno (#3235). Not a name.
    # ``sketch_function`` is display / DXF, and a refuse-only
    # agreement check on an ordinal rematch (#3373 B7). An
    # in-place rename at the same lineno re-stamps it. It never
    # selects. ``sketch_body_key`` is a name-independent body
    # fingerprint (name= bindings, or a normalized AST dump when
    # those are absent). Empty never confirms a rename. Ordinal +
    # plane count re-identify after a line shift.
    sketch_function: str = ''
    sketch_lineno: int = 0
    sketch_ordinal: int = -1
    sketch_plane_count: int = 0
    sketch_body_key: tuple = ()


class SketchOnPlaneMode:
    """One "start a sketch on a plane" gesture.

    The window drives it: ``toggle()`` from the menu, ``pick(payload,
    part)`` from the viewport's ``faceSelected``, ``choose_plane(key)``
    from the View submenu. Every one of those returns text for the
    status bar, so the window never composes a message itself.

    Off by default. Clicking in the viewport already means "select this
    face"; this mode takes that click over, so it is turned on
    deliberately — the same shape as mate mode.
    """

    def __init__(self):
        self._active = False
        self._current: Optional[SketchOnPlane] = None

    @property
    def active(self) -> bool:
        return self._active

    @property
    def current(self) -> Optional[SketchOnPlane]:
        return self._current

    def toggle(self) -> str:
        return self.stop() if self._active else self.start()

    def start(self) -> str:
        self._active = True
        return STARTED

    def stop(self) -> str:
        self._active = False
        self._current = None
        return STOPPED

    def pick(self, payload, part) -> 'SketchOnPlane | Refusal | str':
        """Take one ``faceSelected`` payload against ``part``.

        Silent when the mode is off — the click belongs to the
        identifier inspector then, and saying anything would be noise.
        A :class:`SketchOnPlane` is a hit; a :class:`Refusal` is why
        not; a string is the status line for a no-op the caller should
        still show (unused today, reserved so the window can treat
        every return the same way later).
        """
        if not self._active:
            return ''
        placed = place_on_pick(payload, part)
        if isinstance(placed, SketchOnPlane):
            self._current = placed
        return placed

    def choose_plane(self, key: str) -> 'SketchOnPlane | Refusal':
        """One of the three reference planes, by menu key."""
        placed = place_on_standard(key)
        if isinstance(placed, SketchOnPlane):
            self._current = placed
            self._active = True
        return placed

    def choose_offset(self, key: str, offset_si: float
                      ) -> 'SketchOnPlane | Refusal':
        """An ``offset_plane`` of a standard plane, by menu key."""
        placed = place_on_offset(key, offset_si)
        if isinstance(placed, SketchOnPlane):
            self._current = placed
            self._active = True
        return placed

    def choose_face(self, identifier: str, part,
                    *, instance_name: str = '') -> 'SketchOnPlane | Refusal':
        """A named face, as the context menu and View ▸ On selected face
        both mean it — no mode required, the user already named the face.
        """
        placed = place_on_identifier(identifier, part,
                                     instance_name=instance_name)
        if isinstance(placed, SketchOnPlane):
            self._current = placed
        return placed

    def accept(self, placed: 'SketchOnPlane') -> 'SketchOnPlane':
        """Sit on a ready placement. Used after Insert new part…"""
        self._active = True
        self._current = placed
        return placed


def pin_placed(placed, feature):
    """Copy of ``placed`` with the FeatureNode's assignment lineno pinned.

    ``feature.lineno`` is the ``def`` assignment line. Not a
    function name (#3235) and not a ``params`` key (geometry hash).
    ``sketch_function`` is DXF / status, and a refuse-only
    agreement check on an ordinal rematch (#3373 B7).
    """
    if placed is None or feature is None:
        return placed
    params = getattr(feature, 'params', None) or {}
    lineno = int(getattr(feature, 'lineno', 0) or 0)
    name = str(params.get('function') or getattr(feature, 'name', '') or '')
    updates = {}
    if lineno:
        updates['sketch_lineno'] = lineno
    if name:
        updates['sketch_function'] = name
    key = body_key_from_feature(feature)
    if key:
        updates['sketch_body_key'] = key
    if not updates:
        return placed
    try:
        return replace(placed, **updates)
    except TypeError:
        return placed


def _authored_names(names) -> tuple:
    """Drop origin; shared so def and feature keys use the same filter."""
    return tuple(
        name for name in names
        if name and name != 'origin'
    )


def _dump_body(node) -> str:
    """Normalized AST dump of a ``def`` body. Always present when there is one."""
    body = getattr(node, 'body', None) if node is not None else None
    if not body:
        return ''
    return ast.dump(
        ast.Module(body=list(body), type_ignores=[]), annotate_fields=True)


def body_key_from_def(node) -> tuple:
    """Body fingerprint of a sketch ``def``.

    ``name=`` bindings when present (same members as
    :func:`body_key_from_feature`). Otherwise a normalized AST dump,
    so a sketch with no ``name=`` entities still has a key. Empty
    never confirms a rename.
    """
    names = []
    for child in ast.walk(node) if node is not None else ():
        if not isinstance(child, ast.keyword) or child.arg != 'name':
            continue
        val = getattr(child, 'value', None)
        if isinstance(val, ast.Constant) and isinstance(val.value, str):
            names.append(val.value)
    authored = _authored_names(names)
    if authored:
        return authored
    dump = _dump_body(node)
    return (dump,) if dump else ()


def body_key_from_feature(feat) -> tuple:
    """Same ``name=`` members as :func:`body_key_from_def`, excluding origin.

    Auto-named entities have no authored ``name=`` in the file, so
    they are omitted here only when the sketch stored no non-origin
    names — then the key is empty and cannot confirm a rename.
    """
    params = getattr(feat, 'params', None) or {}
    sketch = params.get('sketch')
    if sketch is None or isinstance(sketch, str):
        return ()
    names = [
        str(getattr(entity, 'name', '') or '')
        for entity in getattr(sketch, 'entities', ()) or ()
    ]
    return _authored_names(names)


def rename_body_holds(cand_key, stamped, peer_keys=()) -> bool:
    """True when a name change is still the pinned body.

    An empty candidate or stamp never confirms. A key that matches
    another live peer is another sketch's body, not a rename.
    """
    cand = tuple(cand_key or ())
    stamp = tuple(stamped or ())
    if not cand or not stamp:
        return False
    if cand != stamp:
        return False
    return all(tuple(peer or ()) != cand for peer in peer_keys)


# ── Placement ─────────────────────────────────────────────────────────────────

def place_on_standard(key: str) -> 'SketchOnPlane | Refusal':
    """The reference plane ``key`` names, at the origin.

    Origin, not the part's middle: a sketch on ``part.XY_plane`` starts
    at z = 0, which is where every shipped first-extrude sits. The
    section view cuts through the middle for a different reason — a
    z = 0 cut through a plate on the build plate removes nothing.
    """
    for standard in STANDARD_PLANES:
        if standard.key == key:
            frame = sketch_plane_frame(standard.plane)
            if frame is None:                              # pragma: no cover
                return Refusal(
                    f'{standard.label} has no frame this can place.',
                    'That is a kernel bug — the three reference planes '
                    'must always place.')
            return SketchOnPlane(standard.plane, frame, 'plane')
    return Refusal(
        f'{key!r} is not a reference plane.',
        f'Use one of: {", ".join(p.key for p in STANDARD_PLANES)}.')


def place_on_offset(key: str, offset_si: float) -> 'SketchOnPlane | Refusal':
    """The reference plane ``key`` names, pushed along its normal.

    ``offset_si`` is SI metres, matching :func:`sketch_plane_frame`.
    """
    placed = place_on_standard(key)
    if isinstance(placed, Refusal):
        return placed
    try:
        offset = float(offset_si)
    except (TypeError, ValueError):
        return Refusal(
            'That offset is not a length.',
            'offset_plane takes a finite SI metre offset.')
    if not math.isfinite(offset):
        return Refusal(
            'That offset is not a length.',
            'offset_plane takes a finite SI metre offset.')
    frame = sketch_plane_frame(placed.identifier, offset)
    if frame is None:                                      # pragma: no cover
        return Refusal(
            f'{placed.identifier} has no offset frame this can place.',
            'That is a kernel bug — the three reference planes '
            'must always place.')
    return SketchOnPlane(placed.identifier, frame, 'plane')


NO_FRAME = '{name} has no plane this can sit a sketch on.'
NO_FRAME_FIX = (
    'Pick a planar named face, a reference plane, or a '
    'datum plane.')
MISSED_DATUM = 'That click missed every plane.'
MISSED_DATUM_FIX = 'Pick a visible datum plane, or XY / XZ / YZ.'
NOT_A_DATUM = '{name} is not a datum plane.'
NOT_A_DATUM_FIX = (
    'Pick a plane from the feature tree, or one of the three '
    'reference planes.')


def place_on_frame(identifier: str, plane_or_frame, *,
                   registered: bool = False
                   ) -> 'SketchOnPlane | Refusal':
    """Sit on a caller-supplied frame — a datum plane, not XY stand-in."""
    from kenforma.geometry.sketch_frame import placed_sketch_frame

    if isinstance(plane_or_frame, SketchPlaneFrame):
        frame = plane_or_frame
    else:
        frame = placed_sketch_frame(plane_or_frame)
    if frame is None:
        name = identifier or 'that plane'
        return Refusal(NO_FRAME.format(name=name), NO_FRAME_FIX)
    name = str(identifier or '').strip() or 'datum'
    return SketchOnPlane(name, frame, 'plane',
                         datum_registered=bool(registered))


def place_on_datum(part, name: str) -> 'SketchOnPlane | Refusal':
    """The user datum ``name`` on ``part``, or why it is not one."""
    if part is None:
        return Refusal(NEED_A_PART)
    key = str(name or '').strip()
    if not key:
        return Refusal(MISSED_DATUM, MISSED_DATUM_FIX)
    for plane in getattr(part, 'datum_planes', ()) or ():
        if str(getattr(plane, 'name', '') or '') == key:
            return place_on_frame(key, plane, registered=True)
    return Refusal(NOT_A_DATUM.format(name=key), NOT_A_DATUM_FIX)


def place_on_pick(payload, part) -> 'SketchOnPlane | Refusal':
    """A viewport click, as a sketch frame — or why it is not one.

    :func:`as_face_pick` is shared with mate mode and the identifier
    inspector so the three cannot disagree about what a pick is. The
    extra sentence on an unnamed face is why it matters *here*.
    """
    pick = as_face_pick(
        payload,
        unnamed_because='A sketch has to sit on a named plane.')
    if isinstance(pick, Refusal):
        return pick
    return place_on_identifier(pick.face_identifier, part,
                               instance_name=pick.instance_name)


def place_on_identifier(identifier: str, part,
                        *, instance_name: str = '') -> 'SketchOnPlane | Refusal':
    """``identifier`` on ``part``, as a sketch frame — or why not."""
    if not identifier:
        return Refusal(
            'That face has no name.',
            "Name it — part.rename_face('Feature.face', 'my_name') — "
            'and run again (F5). A sketch has to sit on a named plane.')
    if part is None:
        return Refusal(NEED_A_PART)

    from kenforma.geometry.face_frame import named_face_frame
    from kenforma.geometry.registry import FaceNotActiveError

    try:
        face = named_face_frame(part, identifier)
    except (FaceNotActiveError, KeyError, ValueError) as exc:
        return Refusal(str(exc))

    if face is None:
        return Refusal(
            f'{identifier} has no plane this can sit a sketch on.',
            'Pick a planar named face, or one of the three reference '
            'planes.')

    frame = frame_from_face(face)
    if frame is None:
        return Refusal(
            f'{identifier} is not a flat face a sketch can sit on.',
            'A cylinder has an axis, not a plane. Pick a planar face, '
            'or one of the three reference planes.')
    return SketchOnPlane(identifier, frame, 'face',
                         instance_name=instance_name)


def frame_from_face(face) -> Optional[SketchPlaneFrame]:
    """The sketch frame of a planar :class:`FaceFrame`, or None.

    None for a cylinder or anything without a usable normal and point.
    When the normal agrees with a canonical Kenforma plane the axes
    come from there — so a ``Boss1.top`` on an XY extrude sits on XY's
    axes, including XZ's left-handed convention when that is the match,
    rather than on a right-handed basis that would disagree with every
    existing sketch on that plane.
    """
    if face is None:
        return None
    kind = getattr(face, 'kind', None)
    if kind is not None and kind != 'plane':
        return None
    if hasattr(face, 'is_plane') and not face.is_plane:
        return None

    axes = axes_for_normal(getattr(face, 'normal', None))
    origin = _as_point(getattr(face, 'point', None))
    if axes is None or origin is None:
        return None
    return SketchPlaneFrame(origin, axes.ax_x, axes.ax_y, axes.normal)


def axes_for_normal(normal) -> Optional[SketchPlaneFrame]:
    """``(ax_x, ax_y, normal)`` for ``normal``, origin unused.

    Prefers a canonical plane when the normal agrees with one; otherwise
    a right-handed basis (``ax_x × ax_y == normal``).
    """
    n = unit(normal)
    if n is None:
        return None

    for name in SUPPORTED_SKETCH_PLANES:
        canon = sketch_plane_frame(name)
        if canon is None:                                  # pragma: no cover
            continue
        if angle_between_deg(n, canon.normal) <= ALIGN_DEG:
            return SketchPlaneFrame((0.0, 0.0, 0.0),
                                    canon.ax_x, canon.ax_y, canon.normal)
        flipped = _negate(canon.normal)
        if angle_between_deg(n, flipped) <= ALIGN_DEG:
            return SketchPlaneFrame((0.0, 0.0, 0.0),
                                    canon.ax_x, _negate(canon.ax_y), flipped)

    hint = (0.0, 0.0, 1.0) if abs(n[2]) < 0.9 else (1.0, 0.0, 0.0)
    ax_x = unit(_cross(hint, n))
    if ax_x is None:
        return None
    ax_y = unit(_cross(n, ax_x))
    if ax_y is None:
        return None
    return SketchPlaneFrame((0.0, 0.0, 0.0), ax_x, ax_y, n)


def quad_corners(frame: SketchPlaneFrame, size: float) -> Tuple[Vec3, ...]:
    """The four corners of a square of half-width ``size`` on ``frame``.

    Order is (-x,-y), (+x,-y), (+x,+y), (-x,+y) in the sketch's own
    axes, so the overlay can stroke them as a loop without inventing a
    winding.
    """
    try:
        size = float(size)
    except (TypeError, ValueError):
        size = 0.0
    if not math.isfinite(size) or size < 0.0:
        size = 0.0
    return (
        _at(frame, -size, -size),
        _at(frame,  size, -size),
        _at(frame,  size,  size),
        _at(frame, -size,  size),
    )


def axis_end(frame: SketchPlaneFrame, which: str, length: float) -> Vec3:
    """World point ``length`` along ``frame``'s x or y axis from the origin."""
    axis = frame.ax_x if which == 'x' else frame.ax_y
    try:
        length = float(length)
    except (TypeError, ValueError):
        length = 0.0
    if not math.isfinite(length):
        length = 0.0
    o = frame.origin
    return (o[0] + length * axis[0],
            o[1] + length * axis[1],
            o[2] + length * axis[2])


def describe(placed: Optional[SketchOnPlane]) -> str:
    """One status-bar line for the overlay in effect."""
    if placed is None:
        return 'No sketch plane. Pick a face or a reference plane.'
    if placed.kind == 'face':
        where = placed.identifier
        return (f'Sketch on {where}. '
                f'Left-drag a line, click-radius a circle. '
                f'Esc cancels a stroke.')
    return (f'Sketch on the {placed.identifier} plane. '
            f'Left-drag a line, click-radius a circle. '
            f'Esc cancels a stroke.')


# ── Small vector helpers ──────────────────────────────────────────────────────

def _negate(vector: Sequence[float]) -> Vec3:
    return (-float(vector[0]), -float(vector[1]), -float(vector[2]))


def _cross(a: Sequence[float], b: Sequence[float]) -> Vec3:
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _at(frame: SketchPlaneFrame, u: float, v: float) -> Vec3:
    o, x, y = frame.origin, frame.ax_x, frame.ax_y
    return (o[0] + u * x[0] + v * y[0],
            o[1] + u * x[1] + v * y[1],
            o[2] + u * x[2] + v * y[2])


def _as_point(point) -> Optional[Vec3]:
    if point is None:
        return None
    try:
        values = [float(v) for v in point]
    except (TypeError, ValueError):
        return None
    if len(values) != 3 or not all(math.isfinite(v) for v in values):
        return None
    return (values[0], values[1], values[2])
