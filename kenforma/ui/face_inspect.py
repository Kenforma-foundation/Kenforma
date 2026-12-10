"""
kenforma.ui.face_inspect
========================
U1 item 2: click a face, get its identifier.

No Qt. The decision half of the gesture — what a click resolves to, what
to say about it, and when to refuse — so it is testable on the cloud
tier and the widget half is left with the click and the panel.

The identifier is the thing an author pastes into a ``.kenforma`` mate
or a ``.kendraw`` dimension, and it is the one string in this project
that cannot be guessed from looking at the model. That is the whole
feature: the name is invisible until something says it.

What a click does, and what it does not
---------------------------------------
It **reports**. It never writes: no clipboard, no insertion at the
editor's cursor, nothing in the file. A click is how you *ask*, and the
Named faces panel's own Copy and Insert actions are how you take the
answer — so a stray click in the viewport can never clobber a clipboard
or an edit position.

That is this module's answer to the question U1 item 2 left open
("insert at cursor or copy — or both, on different clicks?"): neither,
on the click. Flagged for Andrew, who may want the click itself to
copy.

A face that is not ACTIVE is **reported, not refused** — unlike item 1,
which refuses it. A mate to a removed face would be wrong; being told
that the face you just clicked is removed is the most useful thing an
inspector can say, and refusing it would withhold exactly the fact the
user is missing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

from kenforma.ui.named_face_model import UNKNOWN_KIND, FaceRow
from kenforma.ui.picking import FaceCandidate, Refusal, as_face_pick


@dataclass(frozen=True)
class FaceReport:
    """One face, named, with whatever the run knows about it.

    ``row`` is None when no lookup was supplied — the caller wanted the
    identifier and nothing else. It is never None *because the lookup
    failed*: that is a :class:`Refusal`, because an identifier the part
    does not have is not an answer.
    """

    instance_name: str
    identifier:    str
    row:           Optional[FaceRow] = None

    @property
    def label(self) -> str:
        """``plate_top · PlateBody.top`` — how a face is named on screen."""
        return f'{self.instance_name} · {self.identifier}'

    @property
    def status(self) -> str:
        return self.row.status if self.row is not None else ''

    @property
    def is_active(self) -> bool:
        """False for a face the model no longer has, or knows nothing of."""
        return self.row is not None and self.row.is_active

    @property
    def alias(self) -> str:
        return self.row.alias if self.row is not None else ''

    def message(self) -> str:
        """One status-bar line.

        A non-active face leads with its status, because that is the
        surprising part and the reason the identifier will not behave
        the way the user expects when they paste it.
        """
        if self.row is None:
            return self.label

        if not self.row.is_active:
            return (f'{self.label} — {self.row.status.upper()}: this face '
                    f'is not on the part any more, so the id will not '
                    f'resolve in a mate or a dimension.')

        kind = self.row.kind if self.row.kind != UNKNOWN_KIND else ''
        parts = [self.label]
        if kind:
            parts.append(kind)
        if self.row.alias:
            parts.append(f'alias {self.row.alias}')
        return ' — '.join(parts)


def instance_index(assembly, name: str):
    """Where ``name`` sits in ``assembly.instances``, or None.

    The 3D view's highlight API takes an instance *index*, and a pick
    carries an instance *name* — this is the one conversion between
    them. The index is the position in ``assembly.instances``:
    ``KenformaGLViewport.load_assembly`` walks that list in order and
    appends one entry per instance, ``None`` included for a part-less
    one, and its own comment says why ("so the index stays the instance
    index"). So this needs no private attribute of that widget and no
    new API from the GPU seat — but it is a coupling, and it is written
    down here rather than assumed at three call sites.
    """
    if not name or assembly is None:
        return None
    for i, inst in enumerate(getattr(assembly, 'instances', ()) or ()):
        if getattr(inst, 'name', None) == name:
            return i
    return None


def inspect(payload, *, face_lookup=None,
            candidates: Sequence[FaceCandidate] = ()) -> 'FaceReport | Refusal':
    """A viewport click, as a named face — or why it is not one.

    ``payload`` is whatever ``faceSelected`` carried;
    :func:`kenforma.ui.picking.as_face_pick` takes all four shapes, and
    is shared with mate mode so the two cannot disagree about what a
    pick is.

    ``face_lookup(instance_name, identifier)`` returns a
    :class:`~kenforma.ui.named_face_model.FaceRow` or None, read from
    the run on screen. Supplying it is what makes the difference between
    reporting a name and reporting a face: without it the identifier is
    taken on trust, which is right for a caller that has no run to check
    against and wrong for the app.
    """
    pick = as_face_pick(payload, candidates)
    if isinstance(pick, Refusal):
        return pick

    if face_lookup is None:
        return FaceReport(pick.instance_name, pick.face_identifier)

    try:
        row = face_lookup(pick.instance_name, pick.face_identifier)
    except Exception as exc:                      # pragma: no cover - defensive
        return Refusal(
            f'Could not look up {pick.face_identifier} on '
            f'{pick.instance_name}: {exc}',
            'Run again (F5) and click once more.')

    if row is None:
        return Refusal(
            f'{pick.instance_name} has no named face '
            f'{pick.face_identifier!r} in the run on screen.',
            'The file has changed since the last run — press F5 and '
            'click again.')

    return FaceReport(pick.instance_name, pick.face_identifier, row)
