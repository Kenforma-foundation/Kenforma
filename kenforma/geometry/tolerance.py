"""
kenforma.geometry.tolerance
===========================
Geometric tolerance declarations — Phase D7.1.

The first step of D7 (model-based definition), and the one that needs
neither of the phase's two prerequisites. See
``docs/phase-d7-mbd-design.md`` §2.

**A tolerance is a property of the geometry, not of a sheet.** That is
Andrew's D7 answer to "do the D5 objects carry PMI, or does PMI get its
own model", and it is D5-3's argument one object later: a flatness
callout is a fact about the part, and two sheets that disagree about it
are two sheets one of which is wrong. So ``tolerance`` writes into a
part-scoped table and every drawing of the part reads the same one::

    part.named_face('Boss1.top').tolerance(
        Characteristic.FLATNESS, ToleranceZone(0.05))

    part.named_face('Cut1.wall').tolerance(
        Characteristic.POSITION,
        ToleranceZone(0.100, diametral=True, modifier=Modifier.MMC),
        datums=('A', DatumReference('B', Modifier.MMC), 'C'))

This module is ``datum.py``'s twin and is deliberately shaped like it:
the declaration lives under ``kenforma/geometry/``, the *reference* to
it — the drawn feature control frame — stays in
``kenforma/drawing/annotation/gdt.py``, and the imports between them are
function-local because ``geometry`` sits below ``drawing`` in the
layering.

Where it differs from a datum, and why
--------------------------------------
**A face may carry several tolerances**, so the table is a list rather
than a letter-keyed dict. A located hole normally carries both a
position tolerance and a perpendicularity one, and there is no letter to
key them by. What is refused is the *same characteristic twice on one
face*: two flatness callouts on one surface are two requirements and one
of them is wrong, which is the same argument
``DatumLetterInUseError`` makes about a letter. ``clear_tolerance`` is
the way out, as ``clear_datum`` is there.

**The semantics are not re-validated here.** ``Tolerance`` checks itself
by building the ``FeatureControlFrame`` a sheet would draw from it, and
letting that object's own ``__post_init__`` refuse. A form tolerance
that cites datums, a diametral zone on flatness, a fourth datum
reference, a letter used twice in one frame — every one of those rules
already exists in ``gdt.py``, tested, and a second copy here would be a
second copy that could disagree. The frame is built and thrown away; it
is a validator, not a stored object.

**Datum letters are not checked at declaration.** A part file may well
declare a tolerance before the datum it cites, and
``gdt._check_datums_declared`` already makes that check at *render*
time, where the drawing and the part are both in hand and an unknown
letter becomes a recorded skip rather than a crash. Moving it earlier
would make the two disagree about when a letter has to exist. D7's
exporter refuses on the same check (design doc §5, third row).

Surviving the registry rebuild
------------------------------
Exactly as datums do, and for the same reason: ``_rebuild_face_registry``
throws the registry away on every feature registration, and an entry
whose face has been consumed must be raised on rather than silently
dropped. ``validate_tolerance_table`` runs beside
``validate_datum_table`` at both call sites, and reports the same three
situations — the face is gone, the face SPLIT, the face is no longer on
the boundary — because to a reader they are the same situation as they
are for a datum: *the face you declared it on is not there any more*.

A tolerance citing nothing is worse than a datum citing nothing, if
anything. A drawing missing a datum symbol is visibly missing one; a
part whose position tolerance quietly stopped applying to a hole looks
exactly like a part that never had one.

**Except when the feature is merely suppressed** (2026-09-08, Andrew's
decision). Then the tolerance is suspended rather than broken: it stays
declared, it warns naming the face and the feature, and it returns when
the feature is unsuppressed. A draft export renders, a release refuses.
The argument, and why SPLIT is still not in it, is in
``kenforma/geometry/_suspension.py``; the twinning with ``datum.py``
holds here too, down to the shared machinery both call.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from kenforma.geometry.face import NamedFace
    from kenforma.part import Part


class ToleranceError(Exception):
    """Base for every geometric-tolerance declaration failure."""


class ToleranceAlreadyDeclaredError(ToleranceError, ValueError):
    """This face already carries this characteristic.

    Two flatness callouts on one surface are two requirements, and one
    of them is wrong. ``clear_tolerance`` is the way out.
    """


class ToleranceNotDeclaredError(ToleranceError, ValueError):
    """``FeatureControlFrame.of`` / ``CompositeFrame.of`` was asked for
    a tolerance the part does not declare, or was not told which of
    several to draw.

    A ``ValueError`` as well, because it is raised while *building* a
    frame and every other refusal at that moment is one — a caller that
    already handles an ill-formed frame handles this too.
    """


class ToleranceFaceConsumedError(ToleranceError):
    """The face a tolerance was declared on is no longer on the boundary.

    ``datum.DatumFaceConsumedError``'s twin, and it folds REMOVED,
    MERGED and INTERIOR together for the same reason: to a reader they
    are one situation, and the message names the actual status.
    """


@dataclass(frozen=True)
class Tolerance:
    """One declared geometric tolerance: a face, and the semantic three.

    ``face_id`` is the face's ``identifier`` rather than the
    ``NamedFace``, for ``Datum``'s reason: the registry is rebuilt from
    scratch on every feature registration, so a held ``NamedFace`` goes
    stale and the identifier does not.

    ``characteristic``, ``zone`` and ``datums`` are exactly a feature
    control frame's semantic three — the D5 objects unchanged, which is
    what makes the AP242 mapping a table rather than a translation
    layer (``docs/phase-d7-outline.md`` §2).

    ``composite`` is the Y14.5 composite form's lower (tighter)
    segment — the same ``ToleranceZone`` the sheet
    ``CompositeFrame`` already draws. ``composite_datums`` is
    that segment's usually-shorter reference frame. One
    characteristic, two segments, one declaration: two
    position callouts on one face remain
    ``ToleranceAlreadyDeclaredError``.

    ``created_by`` is ``Datum``'s new field for ``Datum``'s reason: a
    suppressed feature's faces are gone from the registry, so which
    feature to blame for a suspension has to have been captured while
    the face was still in hand.
    """

    face_id:        str
    characteristic: object = None
    zone:           object = None
    datums:         tuple = ()
    created_by:     Optional[str] = None
    present_at:     Optional[object] = None
    composite:      Optional[object] = None
    composite_datums: tuple = ()

    def __post_init__(self):
        # Function-local: see the module docstring on layering.
        from kenforma.drawing.annotation.gdt import DatumReference

        if not isinstance(self.face_id, str) or not self.face_id:
            raise ValueError(
                f'Tolerance face_id must be a non-empty face identifier, '
                f'got {self.face_id!r}.')

        # A bare letter is accepted and wrapped. The frame refuses one
        # with a message telling you to wrap it, which is right for an
        # annotation an author types by hand; on the part side the
        # letters usually come from a tuple beside the datum
        # declarations, and making the caller write DatumReference three
        # times to say ('A', 'B', 'C') buys nothing.
        datums = _as_datums(self.datums, DatumReference)
        object.__setattr__(self, 'datums', datums)
        composite_datums = _as_datums(self.composite_datums, DatumReference)
        object.__setattr__(self, 'composite_datums', composite_datums)

        if self.composite is None and composite_datums:
            raise ValueError(
                'composite_datums names the lower segment of a '
                'Y14.5 composite frame — pass composite=<ToleranceZone> '
                'as well, or omit the letters.')

        # Validate by building the frame a sheet would draw from this,
        # and letting its own rules refuse. See the module docstring.
        frame_for_tolerance(self)

    @property
    def is_composite(self) -> bool:
        """True when this declaration is the two-segment composite form."""
        return self.composite is not None

    def __str__(self) -> str:
        letters = ' '.join(d.as_text() for d in self.datums)
        name = getattr(self.characteristic, 'name', self.characteristic)
        text = (f'{name} {self.zone.as_text()} on {self.face_id}'
                + (f' → {letters}' if letters else ''))
        if self.composite is None:
            return text
        lower = ' '.join(d.as_text() for d in self.composite_datums)
        return (f'{text} // {self.composite.as_text()}'
                + (f' → {lower}' if lower else ''))


# ── Declaring ─────────────────────────────────────────────────────────────────

def declare_tolerance(named_face: 'NamedFace', characteristic, zone,
                      *, datums=(), composite=None,
                      composite_datums=(),
                      tangent_plane=False,
                      unequally_disposed=False,
                      unequally_disposed_offset=None,
                      translation=False,
                      derived=False,
                      unit_basis=False,
                      average=False,
                      mmc=False,
                      lmc=False,
                      diametral=False,
                      datum_mmc=None,
                      datum_lmc=None,
                      reference=False,
                      basic=False) -> 'NamedFace':
    """Register a geometric tolerance on ``named_face``'s part.

    The body of ``NamedFace.tolerance``, kept here so the whole story
    reads in one file and ``face.py`` gains a method rather than a
    policy — ``declare_datum``'s arrangement exactly.

    ``composite`` is the Y14.5 composite lower segment. One
    characteristic still occupies one table row.

    ``tangent_plane=True`` is the #1062 leftover: the FCF
    cell letters ``Ⓣ``. It sets ``ToleranceZone.tangent_plane``
    so ``FeatureControlFrame.of`` draws the same cell.
    ``unequally_disposed=True`` is the Wave 183
    leftover (#1074 / #1076 ``udp_place`` parked
    this): the FCF cell letters ``Ⓤ``. It sets
    ``ToleranceZone.unequally_disposed`` so
    ``FeatureControlFrame.of`` draws the same
    cell. Dimension-letter ``Ⓤ`` stays #1076.
    ``unequally_disposed_offset=`` is the
    Wave 184 leftover (first unused honest
    sibling after #1156 glyph-only FCF Ⓤ):
    the FCF cell letters the amount after
    Ⓤ. It sets
    ``ToleranceZone.unequally_disposed_offset``
    so ``FeatureControlFrame.of`` draws the
    same cell. Glyph-only FCF Ⓤ stays
    #1156. Dimension-letter amount stays
    #1082.
    ``translation=True`` is the #1081 leftover:
    the FCF cell letters ``▶``. It sets
    ``ToleranceZone.translation``.
    ``derived=True`` is the #1098 leftover:
    the FCF cell letters ``Ⓓ``. It sets
    ``ToleranceZone.derived``.
    ``unit_basis=True`` is the #1105 leftover:
    the FCF cell letters ``UB``. It sets
    ``ToleranceZone.unit_basis``.
    ``average=True`` is the #1111 leftover:
    the FCF cell letters ``AVG``. It sets
    ``ToleranceZone.average``.
    ``mmc=True`` is the #1117 leftover:
    the FCF cell letters ``Ⓜ``. It sets
    ``ToleranceZone.mmc``.
    ``lmc=True`` is the LMC sibling:
    the FCF cell letters ``Ⓛ``. It sets
    ``ToleranceZone.lmc``. Refused
    together with ``mmc=True``.
    ``diametral=True`` is the Wave 179
    leftover: the FCF cell letters
    ``⌀``. It sets
    ``ToleranceZone.diametral`` — the
    same field D5 already carries.
    The flag does not double-letter
    when the zone is already diametral.
    ``datum_mmc=`` / ``datum_lmc=``
    are the Wave 180 leftover: they
    set ``DatumReference.mmc`` /
    ``DatumReference.lmc`` on the
    named letters so the FCF datum
    cell letters ``Ⓜ`` / ``Ⓛ``.
    A letter or a sequence of
    letters; refused when a letter
    is not in ``datums`` /
    ``composite_datums``. Zone
    ``mmc=True`` / ``lmc=True``
    stay #1123. Mark-as-datum-MMC/LMC
    UI stays the chrome pairing.
    ``reference=True`` is the #1088 leftover:
    the FCF cell letters Y14.5 §1.7.6
    parentheses around the zone value. It
    sets ``ToleranceZone.reference``.
    ``basic=True`` is the #1092 leftover:
    the FCF cell letters a Y14.5 §1.3.23
    theoretically exact box around the
    zone value. It sets
    ``ToleranceZone.basic``. Overlay
    box strokes stay #841.

    Returns the face, for chaining.
    """
    from dataclasses import replace

    from kenforma.geometry.dimension import _as_unequally_disposed_offset

    if tangent_plane and not getattr(zone, 'tangent_plane', False):
        zone = replace(zone, tangent_plane=True)
    if unequally_disposed and not getattr(
            zone, 'unequally_disposed', False):
        zone = replace(zone, unequally_disposed=True)
    offset = _as_unequally_disposed_offset(unequally_disposed_offset)
    if offset is not None and getattr(
            zone, 'unequally_disposed_offset', None) != offset:
        zone = replace(
            zone, unequally_disposed=True,
            unequally_disposed_offset=offset)
    if translation and not getattr(zone, 'translation', False):
        zone = replace(zone, translation=True)
    if derived and not getattr(zone, 'derived', False):
        zone = replace(zone, derived=True)
    if unit_basis and not getattr(zone, 'unit_basis', False):
        zone = replace(zone, unit_basis=True)
    if average and not getattr(zone, 'average', False):
        zone = replace(zone, average=True)
    if mmc and not getattr(zone, 'mmc', False):
        zone = replace(zone, mmc=True)
    if lmc and not getattr(zone, 'lmc', False):
        zone = replace(zone, lmc=True)
    if diametral and not getattr(zone, 'diametral', False):
        zone = replace(zone, diametral=True)
    datums, composite_datums = _apply_datum_material(
        tuple(datums or ()), tuple(composite_datums or ()),
        datum_mmc=datum_mmc, datum_lmc=datum_lmc)
    if reference and not getattr(zone, 'reference', False):
        zone = replace(zone, reference=True)
    if basic and not getattr(zone, 'basic', False):
        zone = replace(zone, basic=True)
    part = _part_of(named_face)
    table = _table_of(part)
    tolerance = Tolerance(face_id=named_face.identifier,
                          characteristic=characteristic, zone=zone,
                          datums=datums,
                          composite=composite,
                          composite_datums=composite_datums,
                          created_by=getattr(named_face, 'created_by', None))

    for existing in table:
        if existing.face_id == tolerance.face_id and \
                existing.characteristic is tolerance.characteristic:
            raise ToleranceAlreadyDeclaredError(
                f'Face {named_face.identifier!r} already carries a '
                f'{_name(tolerance.characteristic)} tolerance of '
                f'{existing.zone.as_text()}. Two of one characteristic on '
                f'one face are two requirements and one of them is wrong — '
                f'clear it first with '
                f'part.clear_tolerance({named_face.identifier!r}, '
                f'{_name(tolerance.characteristic)}), or put the second on '
                f'the face it actually applies to.')

    table.append(tolerance)
    part._last_pmi = tolerance
    return named_face


def tolerances_of(named_face: 'NamedFace') -> tuple:
    """Every ``Tolerance`` declared on this face, in declaration order."""
    try:
        part = _part_of(named_face)
    except ToleranceError:
        return ()
    return tuple(t for t in _table_of(part)
                 if t.face_id == named_face.identifier)


# ── The post-rebuild check ────────────────────────────────────────────────────

def validate_tolerance_table(part: 'Part') -> None:
    """Re-check every declared tolerance against the rebuilt registry.

    ``validate_datum_table``'s twin, called from the same two places and
    a no-op for a part that declares none — so it costs nothing until
    somebody does.

    Deterministic: entries are checked in declaration order, so a part
    whose features break two tolerances at once always reports the same
    one.

    Raising leaves the part with the offending feature applied and the
    tolerance still declared, so every later rebuild raises again until
    the author resolves it. That is deliberate, and it is the same
    reasoning as for datums with one thing added: a drawing missing a
    datum symbol is visibly missing one, while a part whose position
    tolerance quietly stopped applying to a hole looks exactly like a
    part that never had one.

    **One case does not raise**, ``validate_datum_table``'s: a face
    missing because the feature that creates it is *suppressed*. That
    tolerance is suspended, not broken — it warns, stays declared, and
    lands in ``part.suspended_tolerances`` until the feature comes
    back. ``kenforma/geometry/_suspension.py`` holds the reasoning and
    the boundary; SPLIT is outside it here exactly as it is there.

    The suspension table is rebuilt on every call rather than edited,
    so unsuppressing needs no bookkeeping: the rebuild it triggers
    finds the face ACTIVE and the entry is simply not written again.
    """
    from kenforma.geometry._suspension import (
        KIND_TOLERANCE, Suspension, replace_suspensions, suspending_feature,
    )
    from kenforma.geometry.face import FaceStatus

    table = getattr(part, '_tolerances', None)
    if not table:
        # The last tolerance may just have been cleared, and nothing
        # else would drop its suspension entry.
        if getattr(part, '_suspended_tolerances', None):
            part._suspended_tolerances = {}
        return
    registry = part._face_registry
    suspended: dict = {}

    for tolerance in table:
        name = _name(tolerance.characteristic)
        face = registry.find(tolerance.face_id)
        if face is None:
            feature = suspending_feature(part, tolerance.face_id,
                                         tolerance.created_by)
            if feature is not None:
                suspended[(tolerance.face_id, name)] = Suspension(
                    kind=KIND_TOLERANCE, label=name,
                    face_id=tolerance.face_id, feature=feature)
                continue
            raise ToleranceFaceConsumedError(
                f'A {name} tolerance was declared on '
                f'{tolerance.face_id!r}, which is no longer in the part at '
                f'all — the feature that created it has gone. Undo the '
                f'change (part.undo()), or drop the declaration with '
                f'part.clear_tolerance({tolerance.face_id!r}, {name}) and '
                f're-declare it on a face that exists.')
        if face.status != FaceStatus.ACTIVE:
            raise ToleranceFaceConsumedError(
                f'A {name} tolerance was declared on '
                f'{tolerance.face_id!r}, which is now {face.status.value} — '
                f'no longer a face on the B-rep boundary, so there is '
                f'nothing for the tolerance to apply to. Undo the change '
                f'(part.undo()), or call '
                f'part.clear_tolerance({tolerance.face_id!r}, {name}) and '
                f're-declare it on a face that is still there.')

    replace_suspensions(part, '_suspended_tolerances', suspended)


# ── Internals ─────────────────────────────────────────────────────────────────

def _as_datums(datums, DatumReference) -> tuple:
    """Bare letters become ``DatumReference``; already-wrapped stay."""
    return tuple(
        DatumReference(d) if isinstance(d, str) else d
        for d in (datums or ())
    )


def _datum_letter_set(value) -> frozenset:
    """Letters named by ``datum_mmc=`` / ``datum_lmc=``."""
    if value is None or value is False:
        return frozenset()
    from kenforma.drawing.annotation.gdt import validate_datum_letter
    if isinstance(value, str):
        return frozenset({validate_datum_letter(value)})
    if isinstance(value, (list, tuple, set, frozenset)):
        return frozenset(validate_datum_letter(item) for item in value)
    raise ValueError(
        'datum_mmc / datum_lmc names a datum letter or a sequence '
        f'of letters, got {value!r}.')


def _mark_datum_material(datums, mmc_letters, lmc_letters) -> tuple:
    """Set leftover ``mmc`` / ``lmc`` on matching ``DatumReference``s."""
    from dataclasses import replace

    marked = []
    for datum in datums:
        kwargs = {}
        if datum.letter in mmc_letters and not getattr(datum, 'mmc', False):
            kwargs['mmc'] = True
        if datum.letter in lmc_letters and not getattr(datum, 'lmc', False):
            kwargs['lmc'] = True
        marked.append(replace(datum, **kwargs) if kwargs else datum)
    return tuple(marked)


def _apply_datum_material(datums, composite_datums, *,
                          datum_mmc=None, datum_lmc=None) -> tuple:
    """Wrap letters, then stamp Wave 180 leftover flags.

    Returns ``(datums, composite_datums)``. A named letter must
    appear on the upper or lower segment — omitted rather than
    inventing a datum the author did not write.
    """
    from kenforma.drawing.annotation.gdt import DatumReference

    datums = _as_datums(datums, DatumReference)
    composite_datums = _as_datums(composite_datums, DatumReference)
    mmc_letters = _datum_letter_set(datum_mmc)
    lmc_letters = _datum_letter_set(datum_lmc)
    both = mmc_letters & lmc_letters
    if both:
        letters = ', '.join(sorted(both))
        raise ValueError(
            f'Datum {letters} cannot be both MMC and LMC — '
            'Y14.5 material condition is one circled letter.')
    asked = mmc_letters | lmc_letters
    if asked:
        seen = {d.letter for d in datums} | {
            d.letter for d in composite_datums}
        missing = asked - seen
        if missing:
            names = ', '.join(sorted(missing))
            raise ValueError(
                f'datum_mmc / datum_lmc names {names}, which is '
                'not in datums or composite_datums. Add that letter '
                'to the reference frame first.')
        datums = _mark_datum_material(datums, mmc_letters, lmc_letters)
        composite_datums = _mark_datum_material(
            composite_datums, mmc_letters, lmc_letters)
    return datums, composite_datums


def frame_for_tolerance(tolerance, *, applies_to=None, pos=None):
    """The sheet frame this declaration paints — single or composite.

    Builds a ``FeatureControlFrame`` for a one-segment callout, or
    a ``CompositeFrame`` when ``composite`` is set. The overlay
    and the sheet constructor share this so the two-row box
    cannot grow a second table. ``FeatureControlFrame.of`` stays
    the upper segment. ``CompositeFrame.of`` is the Wave 227
    leftover that consumes the stacked box.
    """
    from kenforma.drawing.annotation.gdt import (
        CompositeFrame, FeatureControlFrame,
    )

    upper = FeatureControlFrame(
        characteristic=tolerance.characteristic,
        zone=tolerance.zone,
        datums=getattr(tolerance, 'datums', ()) or (),
        applies_to=applies_to,
        pos=pos,
    )
    composite = getattr(tolerance, 'composite', None)
    if composite is None:
        return upper
    lower = FeatureControlFrame(
        characteristic=tolerance.characteristic,
        zone=composite,
        datums=getattr(tolerance, 'composite_datums', ()) or (),
        applies_to=applies_to,
        pos=pos,
    )
    return CompositeFrame(upper=upper, lower=lower)


def _name(characteristic) -> str:
    """A characteristic's printable name, for a message."""
    return getattr(characteristic, 'name', str(characteristic))


def _part_of(named_face: 'NamedFace') -> 'Part':
    """The Part owning this face, or a clear error saying why there isn't one.

    ``NamedFace.part`` is the walk; this adds the message, exactly as
    ``datum._part_of`` does with the same property.
    """
    part: Optional['Part'] = getattr(named_face, 'part', None)
    if part is None:
        raise ToleranceError(
            f'Cannot declare a tolerance on {named_face.identifier!r}: the '
            f'face has no owning Part. A geometric tolerance is part-scoped '
            f'by design (two drawings of one part must not disagree about '
            f'what is flat to 0.05), so a face from a standalone '
            f'FaceRegistry cannot carry one.')
    return part


def _table_of(part: 'Part') -> list:
    """The part's tolerance list, created on first use.

    Lazily, rather than relying on ``Part.__init__``, so a part
    unpickled or restored from a state that predates D7 still works —
    ``datum._table_of``'s reason.
    """
    table = getattr(part, '_tolerances', None)
    if table is None:
        table = []
        part._tolerances = table
    return table
