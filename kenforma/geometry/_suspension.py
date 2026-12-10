"""
kenforma.geometry._suspension
=============================
What suppressing a feature does to a datum or a tolerance declared on
its faces — Andrew's decision of 2026-09-08 (``docs/decisions.md``).

The rule
--------
``validate_datum_table`` and ``validate_tolerance_table`` used to
**raise** whenever a declared face stopped being on the boundary, and
suppressing the feature that made the face is one of the ways that
happens. That made suppression — a normal, reversible thing to do while
working — an error the author could only get out of by clearing the
declaration, which is the one thing they did not want to do.

So a declaration whose face is missing *because its feature is
suppressed* enters a **suspended** state instead:

- it stays declared, so ``part.datums`` and ``part.tolerances`` still
  list it and nothing has to be re-typed;
- a warning names **both the face and the feature**, because "datum A
  is suspended" without the feature leaves the author hunting for the
  toggle that did it;
- it **returns** the moment the feature is unsuppressed — the next
  rebuild finds the face ACTIVE again and clears the suspension;
- a **draft export warns and renders**, a **release refuses**. That
  asymmetry is D6's release gate, and it is the reason the leniency is
  safe rather than merely lenient: the state that a draft tolerates is
  exactly the state a controlled document must not carry.

What still raises, and why the distinction is narrow
----------------------------------------------------
Only suppression suspends. Every other way a declared face can go —
welded INTERIOR, cut REMOVED, absorbed MERGED, the feature gone from
the tree altogether — keeps raising, because none of them has a toggle
that puts the face back. **A SPLIT face still refuses too**, and must:
which fragment inherits a reference frame or a tolerance zone is an
engineering decision Andrew settled the other way (D5 design doc §10,
answer 3). Suspension is for a face that is coming back; a split face
is not coming back, it has become two other faces.

The **rollback bar** also takes a feature out of the rebuild and is
just as reversible, and it is deliberately *not* covered here: the
decision names suppression, and reading it wider would be this seat
guessing at a call that belongs to Andrew. Rolling back past a
datum-carrying feature raises today and still does.

How the feature is found
------------------------
The awkward part. Once the feature is suppressed its faces are not in
the registry at all, so there is no ``NamedFace`` left to ask for its
``created_by``. Two consequences:

1. ``Datum`` and ``Tolerance`` capture ``created_by`` **at declaration
   time**, when the face is in hand. It is a fact about the
   declaration, not mutable state, so it sits on the frozen value
   object without making it any less value-like.
2. A record written before this existed — one restored from a pickle,
   or built by hand in a test — falls back to the identifier's own
   prefix, since ``Boss1.bottom`` is created by ``Boss1``. That is a
   convention rather than a guarantee, which is why it is the fallback
   and not the primary.

The suspended state itself is **derived, never stored**: every call to
either validate function recomputes it from the feature tree and the
registry and replaces the part's table wholesale. Nothing has to
remember to clear it, and an undo that rewinds the suppression is
handled by the rebuild it already triggers. The previous table is kept
only long enough to answer "is this new?", so that a suspension warns
once when it happens rather than on every subsequent rebuild.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from kenforma.part import Part


#: What a suspended annotation is called on a datum record.
KIND_DATUM: str = 'datum'

#: ...and on a tolerance record.
KIND_TOLERANCE: str = 'tolerance'


class SuspendedAnnotationWarning(UserWarning):
    """A declared datum or tolerance is suspended by a suppressed feature.

    A ``UserWarning`` rather than a bespoke base: it is addressed to
    the person editing the part, and ``pytest.ini``'s ``default``
    warning policy means it reaches every run summary rather than
    being filtered away.
    """


@dataclass(frozen=True)
class Suspension:
    """One suspended declaration: what it is, its face, and the feature.

    Frozen and comparable, which is what lets the validate functions
    tell a *new* suspension from one that was already in force and warn
    only about the first — including the case where the same letter
    becomes suspended by a different feature, which compares unequal
    and so warns again.
    """

    kind:    str            # KIND_DATUM | KIND_TOLERANCE
    label:   str            # 'A' for a datum; 'FLATNESS' for a tolerance
    face_id: str
    feature: str

    def __str__(self) -> str:
        subject = (f'Datum {self.label}' if self.kind == KIND_DATUM
                   else f'{self.label} tolerance')
        return (f'{subject} on {self.face_id!r}, suspended by suppressed '
                f'feature {self.feature!r}')

    def message(self) -> str:
        """The sentence the warning and the release refusal both use."""
        subject = (f'Datum {self.label}' if self.kind == KIND_DATUM
                   else f'The {self.label} tolerance')
        return (
            f'{subject} on {self.face_id!r} is suspended: feature '
            f'{self.feature!r}, which creates that face, is suppressed. '
            f'The declaration is kept and comes back when '
            f'{self.feature!r} is unsuppressed — '
            f'part.unsuppress(part.get_feature({self.feature!r})). A draft '
            f'export renders and warns; release() refuses while it is '
            f'suspended.')


# ── Finding the feature ───────────────────────────────────────────────────────

def suspending_feature(part: 'Part', face_id: str,
                       created_by: Optional[str] = None) -> Optional[str]:
    """The suppressed feature that explains ``face_id``'s absence, or None.

    ``None`` means "not suppression", and every caller turns that into
    the error it used to raise unconditionally. ``created_by`` is the
    feature the declaration recorded; the identifier prefix is the
    fallback for a record that predates it (see the module docstring).
    """
    name = created_by or face_id.split('.', 1)[0]
    if not name:
        return None
    feature = None
    index = getattr(part, '_feature_index', None)
    if isinstance(index, dict):
        feature = index.get(name)
    if feature is None:
        for node in getattr(part, '_features', ()) or ():
            if getattr(node, 'name', None) == name:
                feature = node
                break
    if feature is None:
        return None
    if getattr(feature, 'suppressed', False):
        return name
    # The face's own feature is skipped, not flagged. The toggle that
    # brings the face back is the suppressed feature upstream of it.
    # A cut with nothing left to cut has no source link to that
    # feature, so a miss here still suspends when the creator is
    # absent from the published walk and some feature is suppressed.
    # The rollback bar is not that walk: those faces stay published.
    cause = _suppressed_ancestor(part, feature)
    if cause:
        return cause
    return _published_skip_cause(part, feature)


def _published_skip_cause(part, feature) -> Optional[str]:
    """A suppressed name, when ``feature`` publishes no faces because of it."""
    from kenforma.part.active import publishing_feature_nodes

    publishing = {id(node) for node in publishing_feature_nodes(part)}
    if id(feature) in publishing:
        return None
    flagged = [
        getattr(node, 'name', None)
        for node in (getattr(part, '_features', None) or ())
        if getattr(node, 'suppressed', False) and getattr(node, 'name', None)
    ]
    if not flagged:
        return None
    return flagged[-1]


def _suppressed_ancestor(part, node, seen=None) -> Optional[str]:
    """Name of a suppressed feature this node was built from, or None."""
    from kenforma.part.active import feature_sources

    if getattr(node, 'suppressed', False):
        return getattr(node, 'name', None) or None
    seen = set() if seen is None else seen
    if id(node) in seen:
        return None
    seen.add(id(node))
    feats = getattr(part, '_features', None) or ()
    for source in feature_sources(node, feats):
        found = _suppressed_ancestor(part, source, seen)
        if found:
            return found
    return None


# ── The part's two suspension tables ──────────────────────────────────────────

def replace_suspensions(part: 'Part', attribute: str,
                        current: dict) -> None:
    """Store ``current`` on the part and warn about what is new in it.

    ``attribute`` is ``'_suspended_datums'`` or
    ``'_suspended_tolerances'``; both map a stable key (a letter, or a
    face-and-characteristic pair) to a :class:`Suspension`. Entries
    that were there before and are unchanged do not warn again, so
    suppressing one feature produces one warning rather than one per
    subsequent rebuild.

    ``stacklevel=5`` walks back out through the validate function,
    ``_rebuild_face_registry`` and ``suppress`` to the author's own
    ``part.suppress(...)`` line, which is where they would look for it.
    Suppression is the only thing that *creates* a suspension, so that
    is the path worth pointing at; ``undo``/``redo`` land there too,
    and a warning re-raised from a later feature registration points
    one frame short, at ``_register_feature``. Being one frame out is
    the cost of a shared helper and it is cheaper than four copies of
    the ``warnings.warn`` call at four different depths.
    """
    previous = getattr(part, attribute, None) or {}
    for key in sorted(current):
        suspension = current[key]
        if previous.get(key) != suspension:
            warnings.warn(suspension.message(), SuspendedAnnotationWarning,
                          stacklevel=5)
    setattr(part, attribute, current)


def suspended_datums(part: 'Part') -> dict:
    """``letter → Suspension`` for every suspended datum on this part."""
    return dict(getattr(part, '_suspended_datums', None) or {})


def suspended_tolerances(part: 'Part') -> tuple:
    """Every suspended tolerance on this part, in a stable order."""
    table = getattr(part, '_suspended_tolerances', None) or {}
    return tuple(table[key] for key in sorted(table))


def suspended_annotations(part: 'Part') -> tuple:
    """Every suspended datum and tolerance on this part.

    Datums first, in letter order, then tolerances — the order the two
    tables are checked in, so a message listing them reads the same way
    twice running. This is the whole of what the drawing layer needs:
    ``Drawing.export`` warns about it and ``Drawing.release`` refuses
    on it.
    """
    datums = suspended_datums(part)
    return tuple(datums[letter] for letter in sorted(datums)) + \
        suspended_tolerances(part)
