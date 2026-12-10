"""
kenforma.ui.selection
=====================
Which faces (and, for a box-select in an assembly, instances) are
selected, and in what order.

No Qt import: U2's selection is a list of picks, and a list of picks is
testable on the cloud tier. The widget half — what a click does, what
a left-drag box does, what Esc does, which of these the 3D view
emphasises — lives in ``kenforma.ui.mainwindow``.

Why the window does not just keep the last pick
-----------------------------------------------
It did, and that is defect 2 in the design note. Two things need more
than one:

* **Ctrl-click adds** (U2's mouse-model table), so there has to be
  something to add *to*;
* **quick mates** (U2 step 4) offer the kinds that apply to a *pair* of
  faces, so the pair has to survive the second click that completes it.

The order matters as much as the set. A mate between two faces is not
symmetric in the UI — the first face picked is the one that moves —
so this is a list, not a set, and :attr:`latest` is the end of it.

What the 3D view shows
----------------------
The latest face still owns single-select chrome
(``set_highlight_face`` takes one surface). A list of two or more
switches the viewport to a derived multi-tint: every parent instance
is marked, and the latest face uses the multi colour rather than the
solid single-select fill. Hover stays the stored highlight tint.
The status line still carries the count.

Bulk-select (FreeCAD-style coalesce)
------------------------------------
A box of N hits is one gesture. FreeCAD's ``SelectionSingleton`` can
``addSelection`` per object and chatter: N ``AddSelection`` messages
and N undo commands. Kenforma holds those adds inside
:class:`SelectionCoalesce` and flushes **one** ``set`` / ``clear``
on mouse-up. :func:`apply_box` is that flush: one
:class:`SelectionMessage` and one chrome undo snapshot, not one per
hit. A click is still one hit / one message.

Identity
--------
A face is ``(instance_name, identifier)``. The instance name is part of
it because the same named face on two instances of the same part is two
different faces, and a mate between them is a real mate.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator, List, Optional, Tuple

#: A selected face: the instance it is on, and its named-face id.
FaceKey = Tuple[Optional[str], str]

#: FreeCAD ``SelectionChanges`` kinds, as this module speaks them.
MSG_ADD = 'add'
MSG_SET = 'set'
MSG_CLEAR = 'clear'


class FaceSelection:
    """The faces the user has picked, oldest first.

    Empty is the normal resting state, not an error: a click that hits
    nothing clears, and Esc clears.
    """

    def __init__(self) -> None:
        self._faces: List[FaceKey] = []

    # ── the three gestures ────────────────────────────────────────────

    def replace(self, instance_name, identifier) -> bool:
        """A plain click: this face and nothing else.

        Returns whether the selection changed. Clicking the face that
        is already the whole selection changes nothing, and saying so
        lets the caller skip a repaint — at click rate that hardly
        matters, but the same answer is what keeps hover cheap and it
        costs nothing to be consistent.
        """
        key = self._key(instance_name, identifier)
        if self._faces == [key]:
            return False
        self._faces = [key]
        return True

    def add(self, instance_name, identifier) -> bool:
        """Ctrl-click: **toggle** this face in the selection.

        Toggle rather than append, because that is what SolidWorks and
        NX do and it is the only way a user can take a face back out
        without starting over. Ctrl-clicking the last face of a
        selection empties it, which is the same place Esc lands.

        A re-added face goes on the **end**, not back where it was: the
        order is "what I picked, in the order I picked it", and a face
        the user just clicked is the most recent thing they picked.
        """
        key = self._key(instance_name, identifier)
        if key in self._faces:
            self._faces.remove(key)
            return True
        self._faces.append(key)
        return True

    def clear(self) -> bool:
        """Esc, or a click on empty space. Returns whether it did anything."""
        if not self._faces:
            return False
        self._faces = []
        return True

    def replace_all(self, faces) -> bool:
        """A plain box-select: these faces and nothing else.

        Order is the order they arrived, duplicates dropped. An empty
        iterable is a clear. Returns whether the list changed.
        """
        new = self._unique_keys(faces)
        if self._faces == new:
            return False
        self._faces = new
        return True

    def add_all(self, faces) -> bool:
        """Ctrl+box: **union**, not toggle.

        A click toggles because that is the only way to take one face
        back out. A box that toggled would drop every already-selected
        face that happened to land in it, which is not what SolidWorks
        or NX do and is not what a user dragging a larger box meant.
        Already-selected faces stay where they were; new ones append.
        """
        changed = False
        for key in self._unique_keys(faces):
            if key in self._faces:
                continue
            self._faces.append(key)
            changed = True
        return changed

    # ── reading it ────────────────────────────────────────────────────

    @property
    def latest(self) -> Optional[FaceKey]:
        """The most recently picked face — the one the 3D view marks."""
        return self._faces[-1] if self._faces else None

    @property
    def pair(self) -> Optional[Tuple[FaceKey, FaceKey]]:
        """The two selected faces, in pick order, or None.

        None for any count but two. Quick mates (step 4) offer kinds
        for a *pair*; one face has nothing to mate to and three is not
        a mate, so both are the same answer here rather than something
        the caller has to work out from a length.
        """
        if len(self._faces) != 2:
            return None
        return (self._faces[0], self._faces[1])

    def __len__(self) -> int:
        return len(self._faces)

    def __iter__(self) -> Iterator[FaceKey]:
        return iter(self._faces)

    def __contains__(self, key) -> bool:
        return key in self._faces

    def __repr__(self) -> str:                      # pragma: no cover
        return f'FaceSelection({self._faces!r})'

    # ── internals ─────────────────────────────────────────────────────

    @staticmethod
    def _key(instance_name, identifier) -> FaceKey:
        """Normalise to the tuple this class stores.

        The instance name is left as it comes — None for a part run is
        a real answer (one body, no instance table), not a missing one,
        the same distinction ``_highlight_index`` makes in the window.
        The identifier is required: a pick that named no face is not a
        selection, and the caller filters those out before it gets here.
        """
        return (instance_name, str(identifier))

    @classmethod
    def _unique_keys(cls, faces) -> List[FaceKey]:
        """``faces`` as FaceKeys, first occurrence kept."""
        out: List[FaceKey] = []
        seen = set()
        for item in faces:
            if isinstance(item, (tuple, list)) and len(item) == 2:
                key = cls._key(item[0], item[1])
            else:
                raise TypeError(
                    f'a selected face is (instance, identifier), not {item!r}')
            if key in seen:
                continue
            seen.add(key)
            out.append(key)
        return out


class InstanceSelection:
    """The instances a box-select grabbed, oldest first.

    Empty is the resting state. A part run has no instance table, so
    this stays empty there — faces go in :class:`FaceSelection`. Names
    are what the rest of the UI already speaks (``partSelected``, the
    ring, the assembly view); the viewport keeps the index for the
    tint, and the window converts.
    """

    def __init__(self) -> None:
        self._names: List[str] = []

    def replace_all(self, names) -> bool:
        new = self._unique(names)
        if self._names == new:
            return False
        self._names = new
        return True

    def add_all(self, names) -> bool:
        """Ctrl+box: union. Same reason :meth:`FaceSelection.add_all`."""
        changed = False
        for name in self._unique(names):
            if name in self._names:
                continue
            self._names.append(name)
            changed = True
        return changed

    def clear(self) -> bool:
        if not self._names:
            return False
        self._names = []
        return True

    @property
    def latest(self) -> Optional[str]:
        return self._names[-1] if self._names else None

    def __len__(self) -> int:
        return len(self._names)

    def __iter__(self) -> Iterator[str]:
        return iter(self._names)

    def __contains__(self, name) -> bool:
        return name in self._names

    def __repr__(self) -> str:                      # pragma: no cover
        return f'InstanceSelection({self._names!r})'

    @staticmethod
    def _unique(names) -> List[str]:
        out: List[str] = []
        seen = set()
        for name in names:
            if name is None or name == '':
                continue
            text = str(name)
            if text in seen:
                continue
            seen.add(text)
            out.append(text)
        return out


# ── One gesture, one message ──────────────────────────────────────────


@dataclass(frozen=True)
class SelectionState:
    """Faces and instances at one moment. A box-select is two of these.

    Frozen so an undo lambda can hold the before/after without the
    live lists moving underneath it.
    """

    faces: Tuple[FaceKey, ...] = ()
    instances: Tuple[str, ...] = ()

    @property
    def empty(self) -> bool:
        return not self.faces and not self.instances

    @classmethod
    def capture(cls, face_sel, inst_sel=None) -> 'SelectionState':
        inst = () if inst_sel is None else tuple(inst_sel)
        return cls(faces=tuple(face_sel), instances=inst)

    def restore(self, face_sel, inst_sel) -> bool:
        """Write both lists. Returns whether anything changed."""
        changed_faces = face_sel.replace_all(self.faces)
        changed_inst = inst_sel.replace_all(self.instances)
        return changed_faces or changed_inst


@dataclass(frozen=True)
class SelectionMessage:
    """What observers hear after a gesture.

    A box of many hits is still one message. ``n_hits`` is how many
    the rectangle named; ``state`` is the selection after the gesture.
    """

    kind: str
    state: SelectionState
    n_hits: int = 0


@dataclass(frozen=True)
class BoxApply:
    """Result of :func:`apply_box`. ``message`` is None on a no-op."""

    changed: bool
    message: Optional[SelectionMessage]
    before: SelectionState
    after: SelectionState


class SelectionCoalesce:
    """Hold per-hit notifies; flush one ``set`` / ``clear`` on exit.

    FreeCAD's box-select can fire ``AddSelection`` for every object
    that lands in the rectangle. Inside this context those adds are
    silent; :meth:`flush` emits one message with the last state and
    the summed hit count. Nested contexts flush only at the outermost
    exit, so :func:`apply_box` can wrap the same bus the window
    already opened for the drag-up.
    """

    def __init__(self) -> None:
        self._depth = 0
        self._pending: Optional[SelectionMessage] = None
        self._hits = 0
        self.messages: List[SelectionMessage] = []

    def __enter__(self) -> 'SelectionCoalesce':
        self._depth += 1
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        self._depth -= 1
        if self._depth == 0:
            self.flush()
        return False

    def notify(self, kind, state, *, hits=1) -> None:
        """Record a selection change. Held while a context is open."""
        n = 0 if hits is None else int(hits)
        if n < 0:
            n = 0
        if self._depth > 0:
            self._hits += n
            final_kind = MSG_CLEAR if state.empty else MSG_SET
            self._pending = SelectionMessage(
                kind=final_kind, state=state, n_hits=self._hits)
            return
        self._emit(SelectionMessage(kind=str(kind), state=state, n_hits=n))

    @property
    def pending(self) -> Optional[SelectionMessage]:
        """The held message, if a context has not flushed yet."""
        return self._pending

    def flush(self) -> Optional[SelectionMessage]:
        """Emit the held message, or None when nothing was pending."""
        held = self._pending
        if held is None:
            self._hits = 0
            return None
        self._pending = None
        self._hits = 0
        self._emit(held)
        return held

    def _emit(self, message: SelectionMessage) -> None:
        self.messages.append(message)


def _instance_names(instances):
    """``(index, name)`` rows or bare names → names for the store."""
    names = []
    for item in instances:
        if isinstance(item, (tuple, list)) and len(item) == 2:
            names.append(item[1])
        else:
            names.append(item)
    return names


def apply_box(face_sel, inst_sel, faces=(), instances=(), *,
              add=False, bus=None) -> BoxApply:
    """Apply a rubber-band as one gesture.

    ``faces`` / ``instances`` are what :class:`~kenforma.ui.box_select.BoxHit`
    carries. Ctrl+box (``add=True``) unions; a plain box replaces.
    An empty box is a clear unless ``add`` held it. Returns one
    :class:`BoxApply`: ``message`` is one :class:`SelectionMessage`
    even when the box named many hits, or None when nothing changed.

    Per-hit ``add`` / ``notify`` inside ``bus`` still flush as one
    message — that is the chatter this exists to stop.
    """
    if bus is None:
        bus = SelectionCoalesce()
    before = SelectionState.capture(face_sel, inst_sel)
    face_keys = tuple(faces) if faces else ()
    inst_rows = tuple(instances) if instances else ()

    if not face_keys and not inst_rows:
        if add:
            return BoxApply(False, None, before, before)
        face_sel.clear()
        inst_sel.clear()
        after = SelectionState.capture(face_sel, inst_sel)
        if after == before:
            return BoxApply(False, None, before, after)
        message = SelectionMessage(kind=MSG_CLEAR, state=after, n_hits=0)
        with bus:
            bus.notify(message.kind, message.state, hits=0)
        return BoxApply(True, message, before, after)

    if face_keys:
        if add:
            face_sel.add_all(face_keys)
        else:
            inst_sel.clear()
            face_sel.replace_all(face_keys)
        n_hits = len(face_keys)
    elif add:
        inst_sel.add_all(_instance_names(inst_rows))
        n_hits = len(inst_rows)
    else:
        face_sel.clear()
        inst_sel.replace_all(_instance_names(inst_rows))
        n_hits = len(inst_rows)

    after = SelectionState.capture(face_sel, inst_sel)
    if after == before:
        return BoxApply(False, None, before, after)
    message = SelectionMessage(
        kind=MSG_CLEAR if after.empty else MSG_SET,
        state=after, n_hits=n_hits)
    # One notify for the whole list. A caller that looped
    # ``notify(..., hits=1)`` would still leave one message —
    # :class:`SelectionCoalesce` is what makes that true.
    with bus:
        bus.notify(message.kind, message.state, hits=n_hits)
    return BoxApply(True, message, before, after)
