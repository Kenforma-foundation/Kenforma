"""
kenforma.geometry.datum
=======================
Datum declarations — Phase D5.1.

A datum is a property of the **geometry**, not of a sheet. Two drawings
of the same part must not be able to disagree about which face is datum
A, so ``as_datum`` writes into a part-scoped table and every drawing
reads the same one::

    part.named_face('mounting_face').as_datum('A')

That is design doc D5-3, and it is the whole reason this module lives
under ``kenforma/geometry/`` rather than beside the feature control
frames that reference it. ``kenforma/drawing/annotation/gdt.py`` holds
the *reference* to a letter (``DatumReference``); this holds the
*declaration*.

The letter rule is shared, not duplicated
-----------------------------------------
``validate_datum_letter`` shipped in D5.2 and is imported here rather
than reimplemented, so a letter that is legal to declare is legal to
reference and vice versa. The import is function-local: ``geometry``
sits below ``drawing`` in the layering, and deferring it to call time
keeps a part build from pulling the drawing package in at import time.
It is the same reason ``NamedFace._resolve_edges`` defers its imports.

Surviving the registry rebuild (D5-4)
-------------------------------------
``Part._rebuild_face_registry`` throws the ``FaceRegistry`` away and
re-propagates from the feature list on every feature registration, and
re-applies snapshotted aliases afterwards. Datums must survive that
too — but *not* the way aliases do. An alias whose identifier no longer
exists is dropped silently, which is right for a display name and
catastrophic for a datum: the drawing would go on citing a datum that
references nothing.

So the table lives on the ``Part`` rather than the registry, and is not
rebuilt at all. What runs after each rebuild is
``validate_datum_table``, which checks that every declared face is
still a face you could put a datum symbol on, and raises if it is not.
That is the same "survives the rebuild" guarantee with the silent-loss
failure removed.

Refusing rather than guessing (D5-5)
------------------------------------
Two things can happen to a datum's face, and neither has a safe
automatic answer:

- It stops being on the boundary — welded INTERIOR by a boolean, or cut
  REMOVED. ``DatumFaceConsumedError``.
  This is not hypothetical: ``coffee_mug.kendraw`` shipped for months
  with its only dimension missing because it anchored on
  ``Handle.bottom``, the handle extrude's inner cap, which the union
  with the mug body consumed (PR #29). A datum in that position would
  reference nothing at all, and the drawing must refuse.

D5-5 also named a SPLIT case, ``DatumFaceSplitError``, for a datum whose
face a later feature cut into pieces. **It was retired 2026-09-09** with
the rest of the SPLIT/MERGED model: nothing ever assigned either status,
so the branch could not run. The shipped model is one name owning
several OCC faces, which is why a cut that divides a datum surface
leaves the datum ACTIVE and still citable rather than fragmenting it.
Both remaining statuses are folded into the consumed error rather than
given one each: to the reader they are one situation — the face you
declared is not there any more — and the error names the actual status
so the message stays accurate.

The one case that no longer refuses (2026-09-08)
------------------------------------------------
**Suppressing the feature that made the face suspends the datum
instead of raising.** Andrew's decision, and the reasoning is that
suppression is a normal, reversible edit: a datum that survives it is
not a dangling datum, it is a datum waiting for a toggle. The
declaration stays, a warning names the face *and* the feature, and the
next rebuild after ``unsuppress`` puts it back. What keeps the leniency
honest is the export/release asymmetry — a draft renders, a release
refuses — so nothing suspended can reach a controlled document.

Everything else above is unchanged, including SPLIT: see
``kenforma/geometry/_suspension.py``, which holds the shared machinery
and the argument for the boundary.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from kenforma.geometry.face import NamedFace
    from kenforma.part import Part


# ── Datum kinds ───────────────────────────────────────────────────────────────

#: A planar datum feature establishes a plane. The common case, and the
#: fallback when the surface kind cannot be determined.
DATUM_KIND_PLANE: str = 'plane'

#: A cylindrical or conical datum feature establishes an **axis**, not a
#: surface — which is why the kind matters downstream rather than being
#: decoration: a position tolerance to a cylindrical datum is measured
#: from its axis.
DATUM_KIND_AXIS: str = 'axis'

#: A spherical datum feature establishes a point.
DATUM_KIND_POINT: str = 'point'

DATUM_KINDS: frozenset = frozenset({
    DATUM_KIND_PLANE, DATUM_KIND_AXIS, DATUM_KIND_POINT,
})


# ── Errors ────────────────────────────────────────────────────────────────────

class DatumError(Exception):
    """Base for every datum declaration failure."""


class DatumLetterInUseError(DatumError, ValueError):
    """The letter is already declared on a different face of this part.

    A reference frame is only unambiguous if each letter names one
    feature. Inherits ValueError because it is a bad argument to
    ``as_datum``, so callers already catching ValueError keep working.
    """


class FaceAlreadyDatumError(DatumError, ValueError):
    """The face already carries a different datum letter.

    One face, one letter. Two letters on one face would let a frame
    cite the same feature twice under different names.
    """


class DatumFaceConsumedError(DatumError):
    """A declared datum's face is no longer on the B-rep boundary.

    Raised at declaration-refresh time — when a later feature welds the
    face INTERIOR, cuts it REMOVED, absorbs it into a MERGED face, or
    removes the feature that created it outright.
    """


class DatumTargetError(DatumError):
    """Base for a Y14.5 datum-target declaration failure."""


class DatumTargetNotOnDatumError(DatumTargetError, ValueError):
    """A target was declared on a face that does not carry that letter.

    The divided circle names a spot *on* a declared datum feature
    (Y14.5 §4.24). ``as_datum`` first, then ``datum_target``.
    """


class DatumTargetIndexInUseError(DatumTargetError, ValueError):
    """This letter already has a target at that one-based index.

    A1 is the first target on datum A. Two A1s would let a fixture
    drawing disagree with the model about which pad is which.
    """


class DatumTargetNotDeclaredError(DatumTargetError, ValueError):
    """``DatumTarget.of`` was asked for a target the part does not
    declare, or was not told which of several to draw.

    A ``ValueError`` as well, because it is raised while *building*
    a sheet target and every other refusal at that moment is one —
    a caller that already handles an ill-formed target handles this
    too. Overlay datum-target furniture stays #1023; this leftover
    is the sheet consume, not a second table.
    """


# ── Datum ─────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Datum:
    """One declared datum: a letter, the face it names, and what that
    face establishes.

    ``face_id`` is the face's ``identifier`` rather than the
    ``NamedFace`` itself, deliberately. The registry is rebuilt from
    scratch on every feature registration, so a held ``NamedFace``
    would go stale; the identifier is the stable reference, and
    ``validate_datum_table`` looks it up fresh each time.

    ``created_by`` is the feature that made the face, captured at
    declaration because a suppressed feature's faces leave the registry
    entirely and there is then nothing left to ask. It is a fact about
    the declaration rather than mutable state, so it sits on the frozen
    value without making it less value-like; ``_suspension.py`` explains
    what reads it and what happens when it is absent.
    """

    letter:     str
    face_id:    str
    kind:       str = DATUM_KIND_PLANE
    created_by: Optional[str] = None

    def __post_init__(self):
        # Function-local: see the module docstring on layering.
        from kenforma.drawing.annotation.gdt import validate_datum_letter

        object.__setattr__(self, 'letter', validate_datum_letter(self.letter))
        if not isinstance(self.face_id, str) or not self.face_id:
            raise ValueError(
                f'Datum face_id must be a non-empty face identifier, got '
                f'{self.face_id!r}.')
        if self.kind not in DATUM_KINDS:
            raise ValueError(
                f'Datum kind must be one of {sorted(DATUM_KINDS)}, got '
                f'{self.kind!r}.')

    def __str__(self) -> str:
        return f'{self.letter} → {self.face_id} ({self.kind})'


@dataclass(frozen=True)
class DeclaredDatumTarget:
    """One Y14.5 §4.24 datum target on a declared datum feature.

    The sheet already draws the divided circle
    (``kenforma.drawing.annotation.datum_symbol.DatumTarget``).
    This is the part-scoped fact the 3D overlay consumes —
    same argument ``Datum`` makes about the boxed letter.
    Wave 224 leftover: ``DatumTarget.of`` is the shop-sheet
    consume of this declaration (letter / index / area).
    Wave 225 leftover: ``movable=True`` is the shop-sheet
    filled triangle on the leader. Overlay movable stays
    #1034.
    ``area`` is the circular target diameter in millimetres;
    ``None`` is a target *point* (the X on the feature, empty
    upper half).
    ``movable`` is the Y14.5 §4.24 movable-target triangle
    on the leader — the simulator may translate to contact.
    A fixed target stays the divided circle (#1023).
    """

    letter:     str
    index:      int
    face_id:    str
    area:       Optional[float] = None
    movable:    bool = False
    created_by: Optional[str] = None

    def __post_init__(self):
        from kenforma.drawing.annotation.gdt import validate_datum_letter

        object.__setattr__(self, 'letter', validate_datum_letter(self.letter))
        if not isinstance(self.face_id, str) or not self.face_id:
            raise ValueError(
                f'Datum-target face_id must be a non-empty face '
                f'identifier, got {self.face_id!r}.')
        if not isinstance(self.index, int) or isinstance(self.index, bool):
            raise ValueError(
                f'Datum-target index must be an integer, got '
                f'{self.index!r}.')
        if self.index < 1:
            raise ValueError(
                f'Datum-target index is one-based — A1 is the first '
                f'target, not A0. Got {self.index}.')
        object.__setattr__(self, 'movable', bool(self.movable))
        if self.area is not None:
            if (not isinstance(self.area, (int, float))
                    or isinstance(self.area, bool)):
                raise ValueError(
                    f'Datum-target area must be a number of '
                    f'millimetres, got {self.area!r}.')
            if self.area <= 0:
                raise ValueError(
                    f'Datum-target area must be positive, got '
                    f'{self.area}. Omit it for a target point '
                    f'rather than passing zero.')
            object.__setattr__(self, 'area', float(self.area))

    @property
    def label(self) -> str:
        """``A1`` — the lower half of the divided circle."""
        return f'{self.letter}{self.index}'

    @property
    def is_point(self) -> bool:
        """True when no area was given: a target point, drawn as an X."""
        return self.area is None

    def area_text(self, *, ascii_only: bool = False) -> str:
        """``⌀6.000`` / ``D6.000``; empty for a target point."""
        if self.area is None:
            return ''
        prefix = 'D' if ascii_only else '⌀'
        return f'{prefix}{self.area:.3f}'

    def as_text(self, *, ascii_only: bool = False) -> str:
        """``A1`` for a point, ``A1 ⌀6.000`` for an area."""
        area = self.area_text(ascii_only=ascii_only)
        return f'{self.label} {area}' if area else self.label

    def __str__(self) -> str:
        return self.as_text()


# ── Deriving the kind from the geometry ───────────────────────────────────────

def derive_datum_kind(named_face: 'NamedFace') -> str:
    """What the face establishes: a plane, an axis or a point.

    Reads the matched OCC surface. Falls back to ``DATUM_KIND_PLANE``
    when OCC is unavailable, when the face does not bind, or when the
    surface is something else (a B-spline patch, say) — a plane is both
    the overwhelmingly common datum feature and the reading that makes
    a downstream tolerance measure from the surface itself rather than
    from a derived axis, which is the safer default to be wrong about.

    An author who knows better passes ``kind=`` to ``as_datum``.
    """
    occ_face = named_face._matched_occ_face()
    if occ_face is None:
        return DATUM_KIND_PLANE
    try:
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import (
            GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Sphere,
        )
    except ImportError:                       # pragma: no cover - see above
        return DATUM_KIND_PLANE
    try:
        kind = BRepAdaptor_Surface(occ_face).GetType()
    except Exception:                         # pragma: no cover - defensive
        return DATUM_KIND_PLANE
    if kind in (GeomAbs_Cylinder, GeomAbs_Cone):
        return DATUM_KIND_AXIS
    if kind == GeomAbs_Sphere:
        return DATUM_KIND_POINT
    if kind == GeomAbs_Plane:
        return DATUM_KIND_PLANE
    return DATUM_KIND_PLANE


# ── Declaration ───────────────────────────────────────────────────────────────

def declare_datum(named_face: 'NamedFace', letter: str,
                  *, kind: Optional[str] = None) -> 'NamedFace':
    """Register ``named_face`` as datum ``letter`` on its part.

    The body of ``NamedFace.as_datum``, kept here so the whole datum
    story reads in one file and ``face.py`` gains a two-line method
    rather than a policy.

    Returns the face, for chaining.
    """
    from kenforma.drawing.annotation.gdt import validate_datum_letter

    letter = validate_datum_letter(letter)
    part = _part_of(named_face)
    table = _table_of(part)

    existing = table.get(letter)
    if existing is not None and existing.face_id != named_face.identifier:
        raise DatumLetterInUseError(
            f'Datum {letter} is already declared on '
            f'{existing.face_id!r}. A reference frame is only '
            f'unambiguous if each letter names one feature — clear it '
            f'first, or use another letter.')

    for other in table.values():
        if other.face_id == named_face.identifier and other.letter != letter:
            raise FaceAlreadyDatumError(
                f'Face {named_face.identifier!r} already carries datum '
                f'{other.letter}. One face, one letter.')

    if kind is None:
        kind = derive_datum_kind(named_face)
    # ``created_by`` is captured now because it cannot be recovered
    # later: suppressing the feature takes its faces out of the registry
    # altogether, and the suspension check needs to know which feature
    # to blame. See ``_suspension.suspending_feature``.
    table[letter] = Datum(letter=letter, face_id=named_face.identifier,
                          kind=kind,
                          created_by=getattr(named_face, 'created_by', None))
    return named_face


def datum_of(named_face: 'NamedFace') -> Optional[Datum]:
    """The ``Datum`` declared on this face, or None."""
    try:
        part = _part_of(named_face)
    except DatumError:
        return None
    for datum in _table_of(part).values():
        if datum.face_id == named_face.identifier:
            return datum
    return None


def declare_datum_target(named_face: 'NamedFace', index: int = 1,
                         *, area: Optional[float] = None,
                         movable: bool = False
                         ) -> 'NamedFace':
    """Register a Y14.5 §4.24 target on ``named_face``'s datum letter.

    The face must already carry ``as_datum``. The index is
    one-based (A1, A2, A3). ``area`` is a circular target
    diameter in millimetres; omit it for a point (the X).
    ``movable=True`` paints the filled triangle on the
    leader — overlay leftover of #1023. Wave 225 leftover:
    the shop-sheet ``DatumTarget`` consumes that flag.

    Returns the face, for chaining.
    """
    part = _part_of(named_face)
    datum = datum_of(named_face)
    if datum is None:
        raise DatumTargetNotOnDatumError(
            f'Cannot declare a datum target on '
            f'{named_face.identifier!r}: the face does not '
            f'carry a datum letter. Call as_datum first — '
            f'Y14.5 §4.24 names a spot on a declared datum '
            f'feature, not a free-floating circle.')
    target = DeclaredDatumTarget(
        letter=datum.letter,
        index=index,
        face_id=named_face.identifier,
        area=area,
        movable=movable,
        created_by=getattr(named_face, 'created_by', None),
    )
    table = _targets_of(part)
    key = (target.letter, target.index)
    existing = table.get(key)
    if (existing is not None
            and existing.face_id != named_face.identifier):
        raise DatumTargetIndexInUseError(
            f'Datum target {target.label} is already declared '
            f'on {existing.face_id!r}. Clear it first, or use '
            f'another index.')
    table[key] = target
    return named_face


def targets_of(named_face: 'NamedFace') -> tuple:
    """Every ``DeclaredDatumTarget`` on this face, index order."""
    try:
        part = _part_of(named_face)
    except DatumError:
        return ()
    found = [
        target for target in _targets_of(part).values()
        if target.face_id == named_face.identifier
    ]
    return tuple(sorted(found, key=lambda item: (item.letter, item.index)))


def clear_datum_targets_for(part: 'Part', letter: str) -> None:
    """Drop every target on ``letter``. Idempotent."""
    key = str(letter).strip().upper()
    table = getattr(part, '_datum_targets', None)
    if not table:
        return
    for pair in list(table):
        if pair[0] == key:
            table.pop(pair, None)


def clear_datum_target(part: 'Part', letter: str, index: int) -> None:
    """Undeclare one target. Idempotent."""
    table = getattr(part, '_datum_targets', None)
    if not table:
        return
    table.pop((str(letter).strip().upper(), int(index)), None)


# ── The post-rebuild check (D5-4, D5-5) ───────────────────────────────────────

def validate_datum_table(part: 'Part') -> None:
    """Re-check every declared datum against the freshly built registry.

    Called by ``Part._rebuild_face_registry`` after ``propagate_all``,
    and by ``_restore_state`` after an undo or redo. A no-op for a part
    with no datums, which is every part that predates D5.1 — so this
    costs nothing until someone declares one.

    Deterministic: datums are checked in letter order, so a part whose
    features break two datums at once always reports the same one.

    Raising here leaves the part with the offending feature applied and
    the datum still declared, so every later rebuild raises again until
    the author resolves it — deliberately, because a dangling datum is
    exactly what must not be quietly carried forward. There are two
    ways out and the messages name both: ``part.undo()``, which puts
    the face and the datum back, or ``part.clear_datum(letter)``
    followed by a fresh declaration.

    **One case does not raise**: a face missing because the feature
    that creates it is *suppressed*. That datum is suspended rather
    than broken — it comes back with the feature — so it warns, stays
    declared, and is recorded in ``part.suspended_datums``. See
    ``kenforma/geometry/_suspension.py``. Everything else here is
    unchanged, SPLIT included.

    The suspension table is rebuilt from scratch on every call rather
    than edited, so an unsuppress needs no bookkeeping of its own: the
    rebuild it already triggers finds the face ACTIVE and the letter
    simply is not in the new table.
    """
    from kenforma.geometry._suspension import (
        KIND_DATUM, Suspension, replace_suspensions, suspending_feature,
    )
    from kenforma.geometry.face import FaceStatus

    table = getattr(part, '_datums', None)
    if not table:
        # Clear a stale suspension table: the last datum may just have
        # been cleared, and nothing else would drop its entry.
        if getattr(part, '_suspended_datums', None):
            part._suspended_datums = {}
        registry = part._face_registry
        _validate_datum_targets(part, registry, {})
        return
    registry = part._face_registry
    suspended: dict = {}

    for letter in sorted(table):
        datum = table[letter]
        face = registry.find(datum.face_id)
        if face is None:
            feature = suspending_feature(part, datum.face_id,
                                         datum.created_by)
            if feature is not None:
                suspended[letter] = Suspension(
                    kind=KIND_DATUM, label=letter, face_id=datum.face_id,
                    feature=feature)
                continue
            raise DatumFaceConsumedError(
                f'Datum {letter} was declared on {datum.face_id!r}, which is '
                f'no longer in the part at all — the feature that created it '
                f'has gone. A drawing citing datum {letter} would reference '
                f'nothing. Undo the change (part.undo()), or drop the '
                f'declaration with part.clear_datum({letter!r}) and re-declare '
                f'it on a face that exists.')
        if face.status != FaceStatus.ACTIVE:
            raise DatumFaceConsumedError(
                f'Datum {letter} was declared on {datum.face_id!r}, which is '
                f'now {face.status.value} — no longer a face on the B-rep '
                f'boundary, so nothing can carry the datum symbol. Undo the '
                f'change (part.undo()), or call '
                f'part.clear_datum({letter!r}) and re-declare datum {letter} '
                f'on a face that is still there.')

    replace_suspensions(part, '_suspended_datums', suspended)
    _validate_datum_targets(part, registry, suspended)


def _validate_datum_targets(part: 'Part', registry, suspended: dict) -> None:
    """Re-check every declared target against the rebuilt registry.

    A target whose letter was cleared is dropped (``clear_datum``
    already does this; this is the restore-path twin). A target
    whose face is gone raises the same consumed error the datum
    table uses, unless the feature is suppressed.
    """
    from kenforma.geometry.face import FaceStatus

    table = getattr(part, '_datum_targets', None)
    if not table:
        return
    letters = set(getattr(part, '_datums', {}) or {})
    for key in list(table):
        target = table[key]
        if target.letter not in letters and target.letter not in suspended:
            table.pop(key, None)
            continue
        face = registry.find(target.face_id)
        if face is None:
            if target.letter in suspended:
                continue
            raise DatumFaceConsumedError(
                f'Datum target {target.label} was declared on '
                f'{target.face_id!r}, which is no longer in the '
                f'part at all. Undo the change (part.undo()), or '
                f'drop the target with part.clear_datum_target('
                f'{target.letter!r}, {target.index}).')
        if face.status != FaceStatus.ACTIVE:
            raise DatumFaceConsumedError(
                f'Datum target {target.label} was declared on '
                f'{target.face_id!r}, which is now '
                f'{face.status.value} — no longer a face on the '
                f'B-rep boundary. Undo the change (part.undo()), '
                f'or call part.clear_datum_target('
                f'{target.letter!r}, {target.index}).')


# ── Internals ─────────────────────────────────────────────────────────────────

def _part_of(named_face: 'NamedFace') -> 'Part':
    """The Part owning this face, or a clear error saying why there isn't one."""
    part = getattr(named_face, 'part', None)
    if part is None:
        raise DatumError(
            f'Cannot declare a datum on {named_face.identifier!r}: the face '
            f'has no owning Part. A datum is part-scoped by design (two '
            f'drawings of one part must not disagree about datum A), so a '
            f'face from a standalone FaceRegistry cannot carry one.')
    return part


def _table_of(part: 'Part') -> dict:
    """The part's datum table, created on first use.

    Created lazily rather than in ``Part.__init__`` so a Part
    unpickled or restored from a state that predates D5.1 still works.
    """
    table = getattr(part, '_datums', None)
    if table is None:
        table = {}
        part._datums = table
    return table


def _targets_of(part: 'Part') -> dict:
    """The part's ``(letter, index) → DeclaredDatumTarget`` table."""
    table = getattr(part, '_datum_targets', None)
    if table is None:
        table = {}
        part._datum_targets = table
    return table


def _areas_match(left, right) -> bool:
    """True when both sides are a point, or the same millimetre diameter."""
    if left is None and right is None:
        return True
    if left is None or right is None:
        return False
    return abs(float(left) - float(right)) < 1e-9


def _face_id_of_target(annotation) -> Optional[str]:
    """Named-face identifier a sheet ``DatumTarget`` anchors on, if any."""
    applies_to = getattr(annotation, 'applies_to', None)
    if applies_to is None:
        return None
    geom_ref = getattr(applies_to, 'geom_ref', None)
    if geom_ref is not None:
        identifier = getattr(geom_ref, 'identifier', None)
        if identifier:
            return str(identifier)
    identifier = getattr(applies_to, 'identifier', None)
    if identifier:
        return str(identifier)
    return None


def target_is_view_of(annotation, declared: DeclaredDatumTarget) -> bool:
    """True when ``annotation`` draws ``declared``'s letter / index / area.

    Sheet consume of the Wave 224 leftover: a ``DatumTarget`` is a
    *view* of a ``DeclaredDatumTarget``, the same match
    ``frame_is_view_of`` already uses for a frame. Letter, one-based
    index, and area (or both omitted for a point) must agree. Wave
    225 leftover: movable must agree too — a sheet that drops the
    triangle is not a view of a movable declaration. Face matches
    when the sheet names one — an unanchored ``.of`` still counts,
    the way ``FeatureControlFrame.of`` without ``applies_to`` still
    shows the declaration. Overlay movable stays #1034.
    """
    if annotation is None or declared is None:
        return False
    if getattr(annotation, 'datum', None) != declared.letter:
        return False
    try:
        index = int(getattr(annotation, 'index', 0) or 0)
    except (TypeError, ValueError):
        return False
    if index != declared.index:
        return False
    if not _areas_match(getattr(annotation, 'area', None), declared.area):
        return False
    if (bool(getattr(annotation, 'movable', False))
            != bool(getattr(declared, 'movable', False))):
        return False
    face_id = _face_id_of_target(annotation)
    if face_id is not None and face_id != declared.face_id:
        return False
    return True


def declared_datum_target_for(annotation, drawing) -> bool:
    """True when the matching part declaration is this datum target.

    Sheet consume of the Wave 224 leftover: first matching
    ``DeclaredDatumTarget`` wins — the same walk
    ``declared_translation_for`` already uses. Overlay divided
    circle stays #1023; Wave 225 leftover is the movable
    triangle on that same stroke. Overlay movable stays
    #1034. A boxed datum letter is never this consume
    (that stays #756 / ``DatumFeatureSymbol``).
    """
    if annotation is None or drawing is None:
        return False
    reader = getattr(drawing, 'declared_datum_targets', None)
    declared = reader() if callable(reader) else ()
    for target in declared or ():
        if target_is_view_of(annotation, target):
            return True
    return False
