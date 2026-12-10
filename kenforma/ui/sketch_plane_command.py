"""
kenforma.ui.sketch_plane_command
================================
Pick state for the right-click Sketch on plane command.

Private to this command. Not ``kenforma/ui/pick_session.py`` — that
file is added by U1 #2629 and an add/add of it already blocked another
PR. The shape matches #2629 so this can move onto that module after
it merges:

* ``start(owner, *, pick_filter, on_preview, on_commit)`` returns None
* ``offer_pick(hit)`` — a refused hit does not call ``on_preview``
* ``commit()`` / ``cancel()`` — ``commit`` is the only write

``owner.set_status(message)`` shows a refusal. ``owner.cancel()`` runs
from ``cancel`` after the session has already ended, so it restores
chrome and does not re-enter ``cancel``.
"""

from __future__ import annotations

from typing import Optional

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_on_plane import (
    STANDARD_PLANES, SketchOnPlane, place_on_datum, place_on_identifier,
    place_on_standard,
)

#: Status bar while the command is waiting for a plane or a flat face.
PROMPT = 'Pick a plane or a flat face; Esc cancels'

#: Hover or click on a cylinder (or any non-plane). Pick mode stays on.
NOT_FLAT = "That face isn't flat. Pick a plane or a flat face."

#: A click that met none of the drawn origin-plane quads. Shown in the
#: status bar. The pick stays up; nothing is written.
MISSED_PLANE = 'That click missed every plane.'

_PLANE_KEYS = {
    'xy': 'xy', 'xz': 'xz', 'yz': 'yz',
    'XY': 'xy', 'XZ': 'xz', 'YZ': 'yz',
}


class SketchPlaneOwner:
    """The pick session's owner. Not the window, so ``set_status`` stays
    off ``KenformaMainWindow``. ``cancel`` restores chrome after the
    session has already ended.

    Lives here, not above ``KenformaMainWindow`` in ``mainwindow.py``:
    the menu-import sweep takes the first class in that file.
    """

    def __init__(self, window):
        self._window = window

    def set_status(self, message: str) -> None:
        self._window._statusbar.show_message(message)

    def cancel(self) -> None:
        self._window._restore_sketch_plane_pick()


class SketchPlanePick:
    """One Sketch-on-plane pick. One at a time, on the window."""

    def __init__(self) -> None:
        self._active = False
        self._owner = None
        self._filter = None
        self._preview = None
        self._commit = None

    @property
    def active(self) -> bool:
        return self._active

    def start(self, owner, *, pick_filter, on_preview, on_commit) -> None:
        """Install this command as the pick session. Returns None.

        A second start cancels the first with no source write, the
        same rule as #2629.
        """
        if self._active:
            self.cancel()
        self._owner = owner
        self._filter = pick_filter
        self._preview = on_preview
        self._commit = on_commit
        self._active = True

    def offer_pick(self, hit) -> None:
        """A hover or a click. A refused hit does not call ``on_preview``."""
        if not self._active or self._filter is None:
            return
        message = self._filter(hit)
        if message:
            setter = getattr(self._owner, 'set_status', None)
            if callable(setter):
                setter(message)
            return
        if self._preview is not None:
            self._preview(hit)

    def commit(self) -> None:
        """The accepted hit writes. Ends the session first."""
        if not self._active:
            return
        callback = self._commit
        self._clear()
        if callback is not None:
            callback()

    def cancel(self) -> None:
        """Esc. Write nothing. Tell the owner to restore chrome."""
        if not self._active:
            return
        owner = self._owner
        self._clear()
        closer = getattr(owner, 'cancel', None)
        if callable(closer):
            closer()

    def _clear(self) -> None:
        self._active = False
        self._owner = None
        self._filter = None
        self._preview = None
        self._commit = None


def text_change_span(before: str, after: str):
    """The one smallest span between ``before`` and ``after``.

    Common prefix and common suffix, so an ``_ensure_length_unit``
    edit and the inserted sketch are one undo step. None when the
    texts are equal. The tuple is ``(start, end, expected, replacement)``
    for :meth:`KenformaEditor.replace_spans`.
    """
    if before == after:
        return None
    prefix = 0
    limit = min(len(before), len(after))
    while prefix < limit and before[prefix] == after[prefix]:
        prefix += 1
    suffix = 0
    while (suffix < len(before) - prefix
           and suffix < len(after) - prefix
           and before[-1 - suffix] == after[-1 - suffix]):
        suffix += 1
    end = len(before) - suffix
    return (prefix, end, before[prefix:end], after[prefix:len(after) - suffix])


def origin_plane_key(value) -> str:
    """``xy`` / ``xz`` / ``yz`` for a menu key or a reference plane."""
    if isinstance(value, str):
        text = value.strip()
    else:
        raw = getattr(value, 'plane', None)
        enum = getattr(raw, 'value', raw)
        text = str(enum or getattr(value, 'name', '') or '')
    text = text.replace('_plane', '').strip().lower()
    return _PLANE_KEYS.get(text, '')


def pickable_sketch_planes(part) -> tuple[str, ...]:
    """Keys Sketch-on-plane pick offers: XY / XZ / YZ, then user datums."""
    keys = [item.key for item in STANDARD_PLANES]
    for plane in getattr(part, 'datum_planes', ()) or ():
        name = str(getattr(plane, 'name', '') or '').strip()
        if name and name not in keys:
            keys.append(name)
    return tuple(keys)


def pick_key_for_plane(plane) -> str:
    """Tree / hover key for ``plane``: ``xy`` or the datum name."""
    if plane is None:
        return ''
    if getattr(plane, 'placement', None):
        return str(getattr(plane, 'name', '') or '').strip()
    from kenforma.geometry.sketch_frame import placed_sketch_frame

    if (placed_sketch_frame(plane) is not None
            and not getattr(plane, 'source_face', None)):
        return str(getattr(plane, 'name', '') or '').strip()
    return origin_plane_key(plane)


def datum_plane_key(hit, part) -> str:
    """User-datum name ``hit`` names, or ``''``."""
    if part is None:
        return ''
    if isinstance(hit, str):
        text = hit.strip()
    else:
        text = str(getattr(hit, 'datum', None) or '').strip()
    if not text:
        return ''
    names = {
        str(getattr(plane, 'name', '') or '')
        for plane in getattr(part, 'datum_planes', ()) or ()
    }
    return text if text in names else ''


def solid_in_front(hit) -> bool:
    """True when the ray met the solid, named face or not.

    ``distance_m`` is set on every solid hit: a fillet, a torus, a
    point past the 0.1 mm tolerance, an ambiguous revolve, and a
    section-cap pixel. ``hit`` is the same fact once the part pick
    returns instance 0. A miss has neither, and that is the only
    place an origin-plane quad may take the click.
    """
    if hit is None or isinstance(hit, (str, dict)):
        return False
    if getattr(hit, 'hit', False):
        return True
    return getattr(hit, 'distance_m', None) is not None


def notice_for_solid_without_face(hit) -> str:
    """The existing refusal when the solid was hit and no flat face was named.

    A part with no placeable named face gets the unnamed sentence.
    Everything else the resolver refuses on a real hit — fillet,
    torus, tolerance, ambiguous revolve, section cap — gets the
    not-flat sentence this command already shows for a cylinder.
    """
    reason = str(getattr(hit, 'reason', '') or '')
    if 'no placeable' in reason:
        from kenforma.ui.named_face_hud import unnamed_face_message
        return unnamed_face_message(instance_name_of(hit) or 'part')
    return NOT_FLAT


def face_identifier_of(hit) -> str:
    """The named-face id a click or hover carried, or ``''``."""
    if hit is None or isinstance(hit, str):
        return ''
    if isinstance(hit, dict):
        for key in ('face', 'face_identifier', 'identifier'):
            value = hit.get(key)
            if isinstance(value, str) and value:
                return value
        return ''
    for attr in ('face_identifier', 'face', 'identifier'):
        value = getattr(hit, attr, None)
        if isinstance(value, str) and value:
            return value
    return ''


def instance_name_of(hit) -> str:
    if hit is None or isinstance(hit, str) or isinstance(hit, dict):
        if isinstance(hit, dict):
            name = hit.get('instance') or hit.get('instance_name') or ''
            return str(name) if name else ''
        return ''
    name = getattr(hit, 'instance_name', '') or ''
    return str(name) if name else ''


def classify_hit(hit, part):
    """``('accept', placed)``, ``('refuse', notice)``, or ``('miss', None)``.

    A reference-plane key is an accept. A user datum name is an
    accept. A named planar face is an
    accept. A named non-plane is :data:`NOT_FLAT`. A solid hit that
    names no face is the not-flat notice, or the unnamed sentence
    when the part has no placeable named face. Anything else is a
    miss: the command stays in pick mode and does not scold.
    """
    key = origin_plane_key(hit) if isinstance(hit, str) else ''
    if not key and not isinstance(hit, str):
        key = origin_plane_key(getattr(hit, 'datum', None) or '')
    if key:
        placed = place_on_standard(key)
        if isinstance(placed, SketchOnPlane):
            return 'accept', placed
        return 'refuse', str(placed)

    datum = datum_plane_key(hit, part)
    if datum:
        placed = place_on_datum(part, datum)
        if isinstance(placed, SketchOnPlane):
            return 'accept', placed
        return 'refuse', str(placed)

    identifier = face_identifier_of(hit)
    if not identifier:
        if solid_in_front(hit):
            return 'refuse', notice_for_solid_without_face(hit)
        return 'miss', None
    placed = place_on_identifier(
        identifier, part, instance_name=instance_name_of(hit))
    if isinstance(placed, SketchOnPlane):
        return 'accept', placed
    if isinstance(placed, Refusal) and (
            'not a flat face' in placed.message
            or 'no plane' in placed.message):
        return 'refuse', NOT_FLAT
    if isinstance(placed, Refusal):
        return 'refuse', str(placed)
    return 'miss', None


def stable_placed(part, placed: Optional[SketchOnPlane]
                  ) -> Optional[SketchOnPlane]:
    """Rewrite a face hit onto the public occurrence-keyed name.

    #2608 stamps that name on ``NamedFace.identifier``. Sketch
    placement already writes it through ``plane_from_face``. An alias
    resolves; a miss keeps the identifier the pick already carried.
    """
    if placed is None or placed.kind != 'face':
        return placed
    named = getattr(part, 'named_face', None)
    if not callable(named):
        return placed
    try:
        face = named(placed.identifier)
    except Exception:
        return placed
    ident = getattr(face, 'identifier', None)
    if not isinstance(ident, str) or not ident or ident == placed.identifier:
        return placed
    return SketchOnPlane(
        ident, placed.frame, 'face', instance_name=placed.instance_name)
