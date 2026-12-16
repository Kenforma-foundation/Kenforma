"""
kenforma.drawing.annotation.gdt
===============================
The Y14.5-2018 geometric tolerancing entity model (D5.2) and its
first renderer (D5.3).

The entities are pure data: a ``FeatureControlFrame`` holds validated
Y14.5 semantics and no drawing state. Placement is a second, separate
pass — ``compute_frame_geometry`` turns a frame plus an origin into
boxes and text positions in sheet mm, and the backends only format
those numbers. That split is what makes the TikZ backend a check on
the model rather than a second implementation of it: if the model
cannot express a frame precisely, the release output is visibly wrong;
and it is what lets three backends agree about where a frame sits.

What this module ships
----------------------
- ``Characteristic`` — the 14 geometric characteristics, grouped.
- ``Modifier`` — MMC / LMC / RFS.
- ``ToleranceZone`` — the tolerance compartment: value, optional ⌀
  prefix, optional material modifier.
- ``DatumReference`` — one datum letter with its own modifier.
- ``FeatureControlFrame`` — the annotation.
- ``CompositeFrame`` — two frames sharing a characteristic, stacked.
- ``as_text()`` on both, in Unicode or ASCII.
- ``compute_frame_geometry`` — the drawn box, in sheet mm (D5.3).
- ``render`` — the SVG segmented frame and its leader (D5.3, D5-7).

What it does not
----------------
Tolerance arithmetic of any kind. And no *typesetting*: the SVG
preview answers "is this the frame I meant, in the right place" with
Unicode glyphs in a sans-serif face. Constructed vector glyphs and
release-grade output are TikZ's job (D5.6-D5.7); reportlab PDF is
D5.5 and will render the same geometry in the ASCII form.

The rules encoded here were confirmed by Andrew against his copy of
Y14.5-2018 on 2026-09-06 (design doc §10): a frame attaches to a
feature or a dimension and never to a bare point; form tolerances take
no datum references; a frame carries at most three datum references;
``I``, ``O`` and ``Q`` are unavailable as datum letters; there are 14
geometric characteristics.

Deliberately no pinpoint section numbers. The claims are confirmed;
the citations would be this seat's rather than Andrew's, and a wrong
section number in a standards-bearing module is worse than none.

See ``docs/phase-d5-gdt-design.md`` §4 and D5-1, D5-2, D5-6, D5-7.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Optional

from kenforma.drawing._abc import Annotation

if TYPE_CHECKING:
    from kenforma.drawing.document import Drawing
    from kenforma.drawing.backend.svg import SVGBackend


# ── Characteristics ───────────────────────────────────────────────────────────

class Characteristic(Enum):
    """The 14 geometric characteristics.

    The value is the ASCII mnemonic used by ``as_text(ascii_only=True)``
    — short, unambiguous, and stable enough to assert on. The Unicode
    glyph and the grouping live in the tables below rather than on the
    member, because a characteristic is one thing and its rendering is
    three (ASCII, Unicode, constructed TikZ).
    """

    # Form — no datum references, by definition: a form tolerance
    # constrains a feature against itself.
    STRAIGHTNESS    = 'STR'
    FLATNESS        = 'FLT'
    CIRCULARITY     = 'CIR'
    CYLINDRICITY    = 'CYL'
    # Profile
    PROFILE_LINE    = 'PROFL'
    PROFILE_SURFACE = 'PROFS'
    # Orientation
    ANGULARITY      = 'ANG'
    PERPENDICULARITY = 'PERP'
    PARALLELISM     = 'PARA'
    # Location
    POSITION        = 'POS'
    CONCENTRICITY   = 'CONC'
    SYMMETRY        = 'SYM'
    # Runout
    CIRCULAR_RUNOUT = 'CRUN'
    TOTAL_RUNOUT    = 'TRUN'


#: Form characteristics take no datum references. Passing any is a
#: construction error rather than something a renderer quietly drops.
FORM_CHARACTERISTICS: frozenset = frozenset({
    Characteristic.STRAIGHTNESS,
    Characteristic.FLATNESS,
    Characteristic.CIRCULARITY,
    Characteristic.CYLINDRICITY,
})

#: Characteristics whose tolerance zone may be diametral (the ⌀ prefix
#: inside the frame). A diametral zone on, say, flatness is meaningless.
#: Per ASME Y14.5-2018 §9.3.2.1, orientation tolerances (perpendicularity,
#: parallelism, angularity) also take cylindrical (⌀) zones on axes/centerlines.
DIAMETRAL_ZONE_CHARACTERISTICS: frozenset = frozenset({
    Characteristic.POSITION,
    Characteristic.CONCENTRICITY,
    Characteristic.STRAIGHTNESS,      # of an axis
    Characteristic.PERPENDICULARITY,  # of an axis / centerline (Y14.5 §9.3.2.1)
    Characteristic.PARALLELISM,       # of an axis / centerline (Y14.5 §9.3.2.1)
    Characteristic.ANGULARITY,        # of an axis / centerline (Y14.5 §9.3.2.1)
})

#: Unicode glyph per characteristic, for the SVG preview and the CLI.
#: TikZ constructs its own from primitives (design doc D5-8) and does
#: not read this table.
CHARACTERISTIC_GLYPHS: dict = {
    Characteristic.STRAIGHTNESS:     '⏤',
    Characteristic.FLATNESS:         '⏥',
    Characteristic.CIRCULARITY:      '○',
    Characteristic.CYLINDRICITY:     '⌭',
    Characteristic.PROFILE_LINE:     '⌒',
    Characteristic.PROFILE_SURFACE:  '⌓',
    Characteristic.ANGULARITY:       '∠',
    Characteristic.PERPENDICULARITY: '⊥',
    Characteristic.PARALLELISM:      '∥',
    Characteristic.POSITION:         '⌖',
    Characteristic.CONCENTRICITY:    '◎',
    Characteristic.SYMMETRY:         '⌯',
    Characteristic.CIRCULAR_RUNOUT:  '↗',
    Characteristic.TOTAL_RUNOUT:     '⌰',
}


class Modifier(Enum):
    """Material condition modifier.

    ``RFS`` is the Y14.5 default and is drawn as nothing at all — the
    absence of a modifier *is* regardless-of-feature-size. It is a
    member rather than ``None`` so callers can be explicit, and
    ``is_drawn`` is the single place that knows it renders empty.
    """

    MMC = 'M'      # maximum material condition
    LMC = 'L'      # least material condition
    RFS = 'S'      # regardless of feature size — the default, drawn as nothing

    @property
    def is_drawn(self) -> bool:
        """False for RFS, which Y14.5 expresses by omission."""
        return self is not Modifier.RFS

    @property
    def glyph(self) -> str:
        """Circled letter for the preview; empty for RFS."""
        return {Modifier.MMC: 'Ⓜ', Modifier.LMC: 'Ⓛ'}.get(self, '')

    @property
    def ascii(self) -> str:
        """``(M)`` / ``(L)``; empty for RFS."""
        return f'({self.value})' if self.is_drawn else ''


# ── Datum letters ─────────────────────────────────────────────────────────────

#: Y14.5 reserves I, O and Q as datum letters — they read as 1 and 0.
RESERVED_DATUM_LETTERS: frozenset = frozenset({'I', 'O', 'Q'})

#: A frame carries a primary, a secondary and a tertiary datum. More
#: than three does not describe a reference frame.
MAX_DATUM_REFERENCES: int = 3


def validate_datum_letter(letter: str) -> str:
    """Return ``letter`` normalised, or raise ``ValueError``.

    Shared by ``DatumReference`` here and by ``NamedFace.as_datum`` in
    D5.1, so a letter that is legal to declare is legal to reference
    and vice versa.
    """
    if not isinstance(letter, str):
        raise ValueError(
            f'Datum letter must be a string, got {type(letter).__name__}.')
    normalised = letter.strip().upper()
    if len(normalised) != 1 or not normalised.isalpha():
        raise ValueError(
            f'Datum letter must be a single letter, got {letter!r}.')
    if normalised in RESERVED_DATUM_LETTERS:
        raise ValueError(
            f'Datum letter {normalised!r} is reserved by Y14.5 — I, O and Q '
            f'are excluded because they read as 1 and 0. Use another letter.')
    return normalised


@dataclass(frozen=True)
class DatumReference:
    """One datum in a frame's reference frame, with its own modifier.

    The modifier here is the datum's, not the tolerance's: a frame can
    read ``|⌖|⌀0.1 Ⓜ|A|BⓂ|C|`` where the zone and datum B carry
    independent MMC.

    ``mmc=True`` / ``lmc=True`` are the Wave 180 leftover: the
    same circled letter after the datum, authored as a boolean
    sibling of ``modifier``. Modifier.MMC / LMC already letter
    this glyph; the flag does not double-letter when the
    modifier already carries that circled letter, and refuses
    a conflicting pair (``mmc=True`` + modifier LMC, or
    ``lmc=True`` + modifier MMC). Zone ``mmc=True`` /
    ``lmc=True`` stay #1123 — this leftover is the *datum
    cell*. Mark-as-datum-MMC/LMC UI stays the chrome pairing.
    """

    letter:   str
    modifier: Modifier = Modifier.RFS
    mmc: bool = False
    lmc: bool = False

    def __post_init__(self):
        object.__setattr__(self, 'letter', validate_datum_letter(self.letter))
        if not isinstance(self.modifier, Modifier):
            raise ValueError(
                f'DatumReference modifier must be a Modifier, got '
                f'{self.modifier!r}.')
        object.__setattr__(self, 'mmc', bool(self.mmc))
        object.__setattr__(self, 'lmc', bool(self.lmc))
        if self.mmc and self.lmc:
            raise ValueError(
                'A datum reference cannot be both MMC and LMC — '
                'Y14.5 material condition is one circled letter.')
        if self.mmc and self.modifier is Modifier.LMC:
            raise ValueError(
                'A datum reference cannot carry mmc=True with '
                'modifier LMC — Y14.5 material condition is '
                'one circled letter.')
        if self.lmc and self.modifier is Modifier.MMC:
            raise ValueError(
                'A datum reference cannot carry lmc=True with '
                'modifier MMC — Y14.5 material condition is '
                'one circled letter.')

    def as_text(self, *, ascii_only: bool = False) -> str:
        suffix = self.modifier.ascii if ascii_only else self.modifier.glyph
        leftover = ''
        if self.mmc and self.modifier is not Modifier.MMC:
            leftover = '(M)' if ascii_only else 'Ⓜ'
        elif self.lmc and self.modifier is not Modifier.LMC:
            leftover = '(L)' if ascii_only else 'Ⓛ'
        if suffix or leftover:
            return f'{self.letter}{suffix}{leftover}'
        return self.letter


# ── Tolerance zone ────────────────────────────────────────────────────────────

def _as_unequally_disposed_offset(value) -> Optional[float]:
    """Y14.5 amount after ``Ⓤ``, or ``None``. Magnitude ≥ 0."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(
            'An unequally-disposed offset is the Y14.5 '
            'amount after Ⓤ — a magnitude ≥ 0, not a '
            f'flag (got {value!r}).'
        )
    if hasattr(value, 'to') and hasattr(value, 'magnitude'):
        number = float(value.to('millimeter').magnitude)
    else:
        number = float(value)
    if number < 0:
        raise ValueError(
            'An unequally-disposed offset is the Y14.5 '
            'amount after Ⓤ — a magnitude ≥ 0 '
            f'(got {number}).'
        )
    return number


@dataclass(frozen=True)
class ToleranceZone:
    """The frame's tolerance compartment.

    ``diametral`` is the ⌀ prefix — a cylindrical zone rather than a
    width. ``precision`` matches the dimension annotations' default so
    a frame's value and its feature's dimension print alike.
    """

    value:     float
    diametral: bool = False
    modifier:  Modifier = Modifier.RFS
    precision: int = 3
    tangent_plane: bool = False
    unequally_disposed: bool = False
    unequally_disposed_offset: Optional[float] = None
    translation: bool = False
    derived: bool = False
    unit_basis: bool = False
    average: bool = False
    mmc: bool = False
    lmc: bool = False
    reference: bool = False
    basic: bool = False

    def __post_init__(self):
        if not isinstance(self.value, (int, float)) or isinstance(self.value, bool):
            raise ValueError(
                f'ToleranceZone value must be a number, got {self.value!r}.')
        if self.value <= 0:
            raise ValueError(
                f'ToleranceZone value must be positive, got {self.value}. '
                f'A zone of zero or less does not constrain anything.')
        if not isinstance(self.modifier, Modifier):
            raise ValueError(
                f'ToleranceZone modifier must be a Modifier, got '
                f'{self.modifier!r}.')
        if self.precision < 0:
            raise ValueError(
                f'ToleranceZone precision must be >= 0, got {self.precision}.')
        object.__setattr__(self, 'tangent_plane', bool(self.tangent_plane))
        object.__setattr__(
            self, 'unequally_disposed', bool(self.unequally_disposed))
        object.__setattr__(
            self, 'unequally_disposed_offset',
            _as_unequally_disposed_offset(self.unequally_disposed_offset))
        if self.unequally_disposed_offset is not None:
            object.__setattr__(self, 'unequally_disposed', True)
        object.__setattr__(self, 'translation', bool(self.translation))
        object.__setattr__(self, 'derived', bool(self.derived))
        object.__setattr__(self, 'unit_basis', bool(self.unit_basis))
        object.__setattr__(self, 'average', bool(self.average))
        object.__setattr__(self, 'mmc', bool(self.mmc))
        object.__setattr__(self, 'lmc', bool(self.lmc))
        object.__setattr__(self, 'reference', bool(self.reference))
        object.__setattr__(self, 'basic', bool(self.basic))
        if self.mmc and self.lmc:
            raise ValueError(
                'A tolerance zone cannot be both MMC and LMC — '
                'Y14.5 material condition is one circled letter.')
        if self.mmc and self.modifier is Modifier.LMC:
            raise ValueError(
                'A tolerance zone cannot carry mmc=True with '
                'modifier LMC — Y14.5 material condition is '
                'one circled letter.')
        if self.lmc and self.modifier is Modifier.MMC:
            raise ValueError(
                'A tolerance zone cannot carry lmc=True with '
                'modifier MMC — Y14.5 material condition is '
                'one circled letter.')
        if self.basic and self.reference:
            raise ValueError(
                'A tolerance zone cannot be both theoretically exact '
                '(basic) and reference — Y14.5 §1.3.23 boxes the '
                'value; §1.7.6 parentheses it.')

    def as_text(self, *, ascii_only: bool = False) -> str:
        # The two forms space the modifier differently on purpose: the
        # circled Unicode glyph needs air to read as a separate symbol
        # ('⌀0.100 Ⓜ'), while the parenthesised ASCII form reads as one
        # token and a space would suggest a separate cell
        # ('D0.100(M)'). Both are the canonical forms in design doc
        # D5-6, and both are what the tests assert on.
        # Tangent plane Ⓣ is the same circled-letter family
        # (#1062 leftover): Unicode `` Ⓣ`` after the value /
        # MMC glyph; ASCII ``(T)`` as one token.
        # Unequally disposed Ⓤ is the Wave 183
        # leftover (#1156): Unicode `` Ⓤ``
        # after Ⓣ; ASCII ``(U)`` as one token.
        # Dimension-letter ``Ⓤ`` stays #1076.
        # The Wave 184 leftover is the amount
        # after Ⓤ (`` Ⓤ 0.100`` /
        # ``(U)0.100``) when
        # ``unequally_disposed_offset=`` is
        # set on the zone. Glyph-only FCF
        # Ⓤ stays #1156. Dimension-letter
        # amount stays #1082.
        # Translation ▶ is the #1082 sibling:
        # Unicode `` ▶`` after Ⓤ / the
        # offset; ASCII ``(>)`` as one token.
        # Derived-feature Ⓓ is the #1098
        # leftover sibling: Unicode `` Ⓓ``
        # after ▶; ASCII ``(D)`` as one
        # token. The requirement applies
        # to the derived median line /
        # plane / point.
        # Unit-basis UB is the #1105
        # leftover sibling: Unicode `` UB``
        # after Ⓓ; ASCII ``(UB)`` as one
        # token. The requirement is
        # specified on a unit basis.
        # Average AVG is the #1111
        # leftover sibling: Unicode `` AVG``
        # after UB; ASCII ``(AVG)`` as one
        # token. The requirement is
        # specified as an average.
        # MMC Ⓜ / LMC Ⓛ are the #1117
        # leftover siblings: Unicode
        # `` Ⓜ`` / `` Ⓛ`` after AVG;
        # ASCII ``(M)`` / ``(L)`` as one
        # token. The requirement applies
        # at maximum / least material
        # condition. Refused together.
        # Modifier.MMC / LMC already
        # letter this glyph after the
        # value; the flag does not
        # double-letter when the
        # modifier already carries it.
        # Diametral ⌀ is the Wave 179
        # leftover sibling: the zone
        # prefix D5 already letters
        # (``⌀0.100`` / ``D0.100``).
        # ``NamedFace.tolerance(...,
        # diametral=True)`` sets the
        # same field. The flag does
        # not double-letter.
        # Reference parentheses are the
        # #1088 leftover (Y14.5 §1.7.6):
        # wrap the zone cell, same form
        # the size-dim overlay already
        # letters. Notes sit *inside*
        # the wrap (``(0.050 ▶)`` /
        # ``(0.050(>))``).
        # The theoretically exact box is
        # the #1092 leftover (Y14.5
        # §1.3.23): wrap the zone cell
        # in ``[`` ``]``, same form a
        # shop drawing letters around a
        # TED. Notes sit *inside* the
        # wrap (``[0.050 ▶]`` /
        # ``[0.050(>)]``). Overlay
        # size-dim box strokes stay
        # #841; this leftover is the
        # cell. Refused together with
        # ``reference=``.
        nominal = f'{self.value:.{self.precision}f}'
        offset = self.unequally_disposed_offset
        if ascii_only:
            prefix = 'D' if self.diametral else ''
            tp = '(T)' if self.tangent_plane else ''
            ud = '(U)' if self.unequally_disposed else ''
            if ud and offset is not None:
                ud += f'{offset:.{self.precision}f}'
            trl = '(>)' if self.translation else ''
            drv = '(D)' if self.derived else ''
            ub = '(UB)' if self.unit_basis else ''
            avg = '(AVG)' if self.average else ''
            mmc = '(M)' if self.mmc and self.modifier is not Modifier.MMC else ''
            lmc = '(L)' if self.lmc and self.modifier is not Modifier.LMC else ''
            text = f'{prefix}{nominal}{self.modifier.ascii}{tp}{ud}{trl}{drv}{ub}{avg}{mmc}{lmc}'
            if self.basic and not (
                    text.startswith('[') and text.endswith(']')):
                text = f'[{text}]'
            if self.reference and not (
                    text.startswith('(') and text.endswith(')')):
                text = f'({text})'
            return text
        prefix = '⌀' if self.diametral else ''
        glyph  = self.modifier.glyph
        tp = ' Ⓣ' if self.tangent_plane else ''
        ud = ' Ⓤ' if self.unequally_disposed else ''
        if ud and offset is not None:
            ud += f' {offset:.{self.precision}f}'
        trl = ' ▶' if self.translation else ''
        drv = ' Ⓓ' if self.derived else ''
        ub = ' UB' if self.unit_basis else ''
        avg = ' AVG' if self.average else ''
        mmc = ' Ⓜ' if self.mmc and self.modifier is not Modifier.MMC else ''
        lmc = ' Ⓛ' if self.lmc and self.modifier is not Modifier.LMC else ''
        if glyph:
            text = f'{prefix}{nominal} {glyph}{tp}{ud}{trl}{drv}{ub}{avg}{mmc}{lmc}'
        else:
            text = f'{prefix}{nominal}{tp}{ud}{trl}{drv}{ub}{avg}{mmc}{lmc}'
        if self.basic and not (
                text.startswith('[') and text.endswith(']')):
            text = f'[{text}]'
        if self.reference and not (
                text.startswith('(') and text.endswith(')')):
            text = f'({text})'
        return text


# ── Feature control frame ─────────────────────────────────────────────────────

@dataclass
class FeatureControlFrame(Annotation):
    """A Y14.5 feature control frame.

    Parameters
    ----------
    characteristic
        Which of the 14 geometric characteristics this frame controls.
    zone
        The tolerance compartment.
    datums
        The reference frame, in order: primary, secondary, tertiary.
        Empty for a form tolerance, which constrains a feature against
        itself and takes no datums.
    applies_to
        What the frame qualifies — an existing ``Annotation`` (the
        frame hangs beneath that dimension, or on its extension line)
        or a ``ViewFace`` (a leader to the surface). **Never a point.**
        D5.3 resolves it; D5.2 only carries it.
    pos
        Explicit sheet-mm placement. ``None`` means "inherit from
        ``applies_to``", which is the normal case for a frame beneath
        a dimension: it should move when the dimension moves.

    Validation happens at construction, so an ill-formed frame cannot
    reach a backend. What is *not* checked here: that the datum letters
    exist on the part. A drawing is often written before the part is
    finished, so that check belongs at render time (D5.3), where the
    part is in hand and an unknown letter becomes a recorded skip.
    """

    characteristic: Characteristic = None
    zone:           ToleranceZone = None
    datums:         tuple = ()
    applies_to:     object = None
    pos:            Optional[tuple] = None

    def __post_init__(self):
        if not isinstance(self.characteristic, Characteristic):
            raise ValueError(
                f'FeatureControlFrame characteristic must be a '
                f'Characteristic, got {self.characteristic!r}.')
        if not isinstance(self.zone, ToleranceZone):
            raise ValueError(
                f'FeatureControlFrame zone must be a ToleranceZone, got '
                f'{self.zone!r}.')

        datums = tuple(self.datums or ())
        for d in datums:
            if not isinstance(d, DatumReference):
                raise ValueError(
                    f'FeatureControlFrame datums must be DatumReference '
                    f'objects, got {d!r}. Wrap a bare letter: '
                    f'DatumReference({d!r}).')
        object.__setattr__(self, 'datums', datums)

        if len(datums) > MAX_DATUM_REFERENCES:
            raise ValueError(
                f'A feature control frame carries at most '
                f'{MAX_DATUM_REFERENCES} datum references (primary, '
                f'secondary, tertiary); got {len(datums)}.')

        letters = [d.letter for d in datums]
        if len(set(letters)) != len(letters):
            raise ValueError(
                f'Datum letters must be distinct within a frame; got '
                f'{letters}. A letter cannot be both primary and secondary.')

        if self.characteristic in FORM_CHARACTERISTICS and datums:
            raise ValueError(
                f'{self.characteristic.name} is a form tolerance and takes '
                f'no datum references — it constrains the feature against '
                f'itself. Got {letters}.')

        if self.zone.diametral and \
                self.characteristic not in DIAMETRAL_ZONE_CHARACTERISTICS:
            raise ValueError(
                f'A diametral (⌀) tolerance zone is not meaningful for '
                f'{self.characteristic.name}. Diametral zones apply to '
                f'{sorted(c.name for c in DIAMETRAL_ZONE_CHARACTERISTICS)}.')

        if self.pos is not None:
            object.__setattr__(self, 'pos', tuple(self.pos))

    # ── Reading a tolerance off the part (Phase D7.1) ────────────────────────

    @classmethod
    def of(cls, named_face, characteristic=None, *, applies_to=None,
           pos=None) -> 'FeatureControlFrame':
        """The frame that draws a tolerance the **part** declares::

            part.named_face('Boss1.top').tolerance(
                Characteristic.FLATNESS, ToleranceZone(0.05))
            ...
            d.annotate(FeatureControlFrame.of(
                part.named_face('Boss1.top'), applies_to=view.face(face)))

        Under Andrew's D7 answer to Q2 a tolerance is a fact about the
        part, so a frame on a sheet stops being the definition and
        becomes a *view* of one. This is that lookup. It refuses when
        the part declares nothing, for the reason
        ``_check_datums_declared`` refuses an undeclared letter: a frame
        that silently drew a tolerance nobody declared would be a
        requirement invented by the drawing.

        ``characteristic`` may be omitted when the face declares exactly
        one tolerance, and is required when it declares several — a
        located hole normally carries both position and
        perpendicularity, and guessing which one a bare call meant is
        the kind of silent wrongness a released drawing cannot carry.

        ``applies_to`` and ``pos`` are the frame's own, unchanged: where
        the tolerance is *declared* is a fact about the part, and where
        it is *drawn* is a fact about the sheet.

        Constructing a ``FeatureControlFrame`` directly still works and
        is not deprecated. A part that declares no tolerances is not a
        wrong part; it is a part nobody has done MBD for — the same
        standing-down ``_declared_datum_letters`` already does for a
        part with no datum table.

        A ``composite=`` declaration still yields the upper segment
        here. ``CompositeFrame.of`` is the Wave 227 leftover that
        consumes the stacked box.
        """
        from kenforma.geometry.tolerance import ToleranceNotDeclaredError

        declared = tuple(getattr(named_face, 'tolerances', ()) or ())
        identifier = getattr(named_face, 'identifier', named_face)

        if not declared:
            raise ToleranceNotDeclaredError(
                f'Face {identifier!r} declares no geometric tolerance, so '
                f'there is nothing for FeatureControlFrame.of to draw. '
                f'Declare it on the part — '
                f'part.named_face({identifier!r}).tolerance(...) — or build '
                f'the frame directly if this one really belongs to the sheet '
                f'rather than to the part.')

        if characteristic is None:
            if len(declared) > 1:
                names = ', '.join(t.characteristic.name for t in declared)
                raise ToleranceNotDeclaredError(
                    f'Face {identifier!r} declares {len(declared)} '
                    f'tolerances ({names}), so FeatureControlFrame.of needs '
                    f'to be told which one: pass it as the second argument.')
            match = declared[0]
        else:
            matches = [t for t in declared
                       if t.characteristic is characteristic]
            if not matches:
                names = ', '.join(t.characteristic.name for t in declared)
                raise ToleranceNotDeclaredError(
                    f'Face {identifier!r} declares no '
                    f'{getattr(characteristic, "name", characteristic)} '
                    f'tolerance. It declares: {names}.')
            match = matches[0]

        return cls(characteristic=match.characteristic, zone=match.zone,
                   datums=match.datums, applies_to=applies_to, pos=pos)

    # ── Annotation interface ─────────────────────────────────────────────────

    def uses_default_tolerance(self) -> bool:
        """False: a frame always carries its own tolerance zone.

        Part of the ``Annotation`` contract — ``Drawing.export`` audits
        every annotation for an implicit tolerance before dispatching.
        """
        return False

    def render(self, backend: 'SVGBackend', drawing: 'Drawing') -> None:
        """Draw the frame: box, dividers, cell text, and a leader when
        it points at a surface.

        Anchoring runs first and can raise ``AnchorUnresolved`` or
        ``UnboundFaceError``; both are skippable, so a frame that
        cannot be placed costs itself and shows up in the export
        warnings rather than vanishing from the sheet.
        """
        _render_frame(self, backend, drawing)

    def render_pdf(self, backend, drawing: 'Drawing') -> None:
        """The same frame through reportlab (D5.5).

        Parallel to ``render`` in the way every annotation here is: one
        geometry computation, two emitters. The PDF one asks for the
        ASCII text form, because the font it has cannot draw the Y14.5
        glyphs — see ``PDFBackend.ascii_glyphs``.
        """
        _render_frame_pdf(self, backend, drawing)

    def render_latex(self, backend, drawing: 'Drawing') -> None:
        """The same frame through TikZ (D5.7) — the release path.

        The one emitter that draws the Y14.5 symbols rather than
        setting them: the characteristic, the ⌀ prefix and the material
        modifiers all come from the constructed macro library (D5-8).
        """
        _render_frame_latex(self, backend, drawing)


    def render_dxf(self, backend, drawing: 'Drawing') -> None:
        """The same frame as R12 entities (D6 item 3), in ASCII."""
        _render_frame_dxf(self, backend, drawing)

    # ── Canonical text form (design doc D5-6) ────────────────────────────────

    def as_text(self, *, ascii_only: bool = False) -> str:
        """The single-line Y14.5 reading of this frame.

        One definition, three consumers: the SVG fallback content, the
        CLI's printable form, and what the tests assert on. Defining it
        once is what stops the preview, the terminal and the suite
        drifting apart.

            |⌖|⌀0.100 Ⓜ|A|BⓂ|C|          ascii_only=False
            |POS|D0.100(M)|A|B(M)|C|      ascii_only=True
        """
        head = (self.characteristic.value if ascii_only
                else CHARACTERISTIC_GLYPHS[self.characteristic])
        cells = [head, self.zone.as_text(ascii_only=ascii_only)]
        cells.extend(d.as_text(ascii_only=ascii_only) for d in self.datums)
        return '|' + '|'.join(cells) + '|'

    def __str__(self) -> str:
        return self.as_text()


@dataclass
class CompositeFrame(Annotation):
    """Two frames stacked under one characteristic symbol.

    The Y14.5 composite form: an upper segment locating a pattern as a
    whole and a lower segment controlling the features within it, to a
    tighter zone and usually a shorter reference frame. Modelled as one
    annotation with two rows rather than two frames, because that is
    what it is — a single control with two segments, sharing the
    characteristic compartment.

    Andrew kept this in D5 (design doc §10, answer 4).
    """

    upper: FeatureControlFrame = None
    lower: FeatureControlFrame = None

    def __post_init__(self):
        for name, frame in (('upper', self.upper), ('lower', self.lower)):
            if not isinstance(frame, FeatureControlFrame):
                raise ValueError(
                    f'CompositeFrame {name} must be a FeatureControlFrame, '
                    f'got {frame!r}.')
        if self.upper.characteristic is not self.lower.characteristic:
            raise ValueError(
                f'A composite frame shares one characteristic across both '
                f'segments; got {self.upper.characteristic.name} above and '
                f'{self.lower.characteristic.name} below. Two different '
                f'characteristics are two separate frames.')
        if self.lower.zone.value > self.upper.zone.value:
            raise ValueError(
                f'A composite frame\'s lower segment is the tighter control: '
                f'expected lower <= upper, got {self.lower.zone.value} > '
                f'{self.upper.zone.value}.')

    @property
    def characteristic(self) -> Characteristic:
        """The shared characteristic. Validated equal at construction."""
        return self.upper.characteristic

    @property
    def applies_to(self):
        """A composite frame qualifies one feature; the upper segment
        carries the anchor."""
        return self.upper.applies_to

    @property
    def pos(self):
        """Also the upper segment's, for the same reason.

        A composite frame is one box: it has one position, and letting
        the two segments disagree about it would describe something
        that cannot be drawn. D5.3 found this the direct way — the
        anchoring pass reads ``frame.pos`` for every frame kind, and a
        ``CompositeFrame`` did not have one.
        """
        return self.upper.pos

    def uses_default_tolerance(self) -> bool:
        return False

    def render(self, backend: 'SVGBackend', drawing: 'Drawing') -> None:
        """Draw both segments under one characteristic compartment."""
        _render_frame(self, backend, drawing)

    def render_pdf(self, backend, drawing: 'Drawing') -> None:
        """Both segments through reportlab (D5.5)."""
        _render_frame_pdf(self, backend, drawing)

    def render_latex(self, backend, drawing: 'Drawing') -> None:
        """Both segments through TikZ (D5.7), under one drawn symbol."""
        _render_frame_latex(self, backend, drawing)


    def render_dxf(self, backend, drawing: 'Drawing') -> None:
        """Both segments as R12 entities, under one ASCII symbol."""
        _render_frame_dxf(self, backend, drawing)

    def as_text(self, *, ascii_only: bool = False) -> str:
        """Both segments, upper first, separated by ``//``.

        The stacked box has no single-line form in the standard; ``//``
        is this codebase's convention for "second segment", chosen
        because it cannot occur inside a cell.
        """
        return (self.upper.as_text(ascii_only=ascii_only) + ' // '
                + self.lower.as_text(ascii_only=ascii_only))

    def __str__(self) -> str:
        return self.as_text()

    # ── Reading a composite off the part (Wave 227 leftover) ────────────────

    @classmethod
    def of(cls, named_face, characteristic=None, *, applies_to=None,
           pos=None) -> 'CompositeFrame':
        """The stacked frame that draws a ``composite=`` the **part** declares::

            part.named_face('Cut1.wall').tolerance(
                Characteristic.POSITION,
                ToleranceZone(0.5, diametral=True),
                datums=('A', 'B', 'C'),
                composite=ToleranceZone(0.1, diametral=True),
                composite_datums=('A',))
            ...
            d.annotate(CompositeFrame.of(
                part.named_face('Cut1.wall'), applies_to=view.face(face)))

        Under Andrew's D7 answer to Q2 a composite is a fact about the
        part, so a stacked box on a sheet stops being the definition
        and becomes a *view* of one. This is that lookup. It refuses
        when the part declares no composite, for the reason
        ``FeatureControlFrame.of`` refuses an undeclared tolerance: a
        stacked box that silently drew a lower segment nobody declared
        would be a requirement invented by the drawing.

        ``characteristic`` may be omitted when the face declares exactly
        one composite, and is required when it declares several.

        ``applies_to`` and ``pos`` are the frame's own, unchanged:
        where the composite is *declared* is a fact about the part,
        and where it is *drawn* is a fact about the sheet.

        Upper zone, upper datums, lower zone, and lower datums come
        from the declaration. Overlay composite stays #1029
        (``frame_for_tolerance`` / ``is_composite``). Mark as
        composite FCF stays #1031. ``FeatureControlFrame.of`` stays
        the upper segment. This leftover is the shop-sheet stacked
        box, not a second table.

        Constructing a ``CompositeFrame`` directly still works when
        the part has declared no composite — the same standing-down
        ``FeatureControlFrame(...)`` already does.
        """
        from kenforma.geometry.tolerance import (
            ToleranceNotDeclaredError,
            frame_for_tolerance,
        )

        declared = tuple(getattr(named_face, 'tolerances', ()) or ())
        identifier = getattr(named_face, 'identifier', named_face)
        composites = tuple(
            tolerance for tolerance in declared
            if getattr(tolerance, 'is_composite', False)
        )

        if not declared:
            raise ToleranceNotDeclaredError(
                f'Face {identifier!r} declares no geometric tolerance, so '
                f'there is nothing for CompositeFrame.of to draw. '
                f'Declare it on the part — '
                f'part.named_face({identifier!r}).tolerance(..., '
                f'composite=<ToleranceZone>) — or build the frame '
                f'directly if this one really belongs to the sheet '
                f'rather than to the part.')

        if not composites:
            names = ', '.join(t.characteristic.name for t in declared)
            raise ToleranceNotDeclaredError(
                f'Face {identifier!r} declares no composite frame, so '
                f'there is nothing for CompositeFrame.of to draw. It '
                f'declares: {names}. Pass composite=<ToleranceZone> on '
                f'the part, or use FeatureControlFrame.of for a '
                f'single-row frame.')

        if characteristic is None:
            if len(composites) > 1:
                names = ', '.join(t.characteristic.name for t in composites)
                raise ToleranceNotDeclaredError(
                    f'Face {identifier!r} declares {len(composites)} '
                    f'composite frames ({names}), so CompositeFrame.of '
                    f'needs to be told which one: pass it as the second '
                    f'argument.')
            match = composites[0]
        else:
            matches = [t for t in composites
                       if t.characteristic is characteristic]
            if not matches:
                names = ', '.join(t.characteristic.name for t in composites)
                raise ToleranceNotDeclaredError(
                    f'Face {identifier!r} declares no composite '
                    f'{getattr(characteristic, "name", characteristic)} '
                    f'frame. It declares: {names}.')
            match = matches[0]

        frame = frame_for_tolerance(
            match, applies_to=applies_to, pos=pos)
        if not isinstance(frame, cls):
            raise ToleranceNotDeclaredError(
                f'Face {identifier!r} did not yield a CompositeFrame '
                f'from CompositeFrame.of.')
        return frame


# ── Frame geometry (D5-7) ─────────────────────────────────────────────────────

#: Text height inside a frame cell. Matches ``DIM_TEXT_HEIGHT`` so a
#: frame and the dimension it hangs under print at the same size.
#: A capital-letter height (Decision 8 / Y14.2).
FCF_TEXT_HEIGHT_MM: float = 3.5

#: Space between a cell's text and its dividers, on every side. Y14.5
#: asks for compartments "large enough to contain the entry"; 1.5 mm
#: either side of 3.5 mm text is the proportion on Andrew's drawings.
FCF_CELL_PADDING_MM: float = 1.5

#: One segment's height: text plus padding above and below.
FCF_ROW_HEIGHT_MM: float = FCF_TEXT_HEIGHT_MM + 2 * FCF_CELL_PADDING_MM

#: Advance width of one character as a fraction of the **em**, for the
#: sans-serif stack the SVG backend names. An estimate — SVG gives no
#: font metrics without rendering — but a *deterministic* one, which
#: is what matters: every backend computing a frame's width from this
#: constant puts the dividers in the same place, and the golden-file
#: tests can assert exact numbers.
#:
#: Decision 8 made the lettering nominal a capital height, so callers
#: that size against that nominal convert it to an em first
#: (``lettering_em_size``). Title-block NOTES wrap now uses the
#: capital em in the leftover-4 band; REV wrap still multiplies
#: this by the em it actually sets so the 34-character cell still
#: holds the draft marking. Identifying fields, leftover captions,
#: and leftover-4 note lines letter at 5.0 mm capitals.
FCF_CHAR_WIDTH_FACTOR: float = 0.6

#: No compartment is narrower than it is tall. A datum compartment
#: holds one letter, and left to the text metric alone it would come
#: out a little narrower than the frame is deep — visibly a slot rather
#: than the square-ish cell drawings use. This is the floor that stops
#: that, and it is the only case that reaches it.
FCF_MIN_CELL_WIDTH_MM: float = FCF_ROW_HEIGHT_MM

#: Air between a datum letter and its circled modifier. Without this
#: the constructed 3.5 mm circle sits on the letter and the SVG / PDF
#: one-string emit of ``BⓂ`` draws the same overlap.
FCF_MODIFIER_GAP_MM: float = 0.8

#: Gap between a dimension and a frame hanging beneath it (D5-2 form 1).
FCF_BELOW_DIMENSION_GAP_MM: float = 2.0

#: Where a leader-attached frame sits relative to its face's attachment
#: point when the author gave no ``pos`` (D5-2 form 2). Up and to the
#: right, the drafting default for a surface callout.
FCF_LEADER_DEFAULT_OFFSET_MM: tuple = (18.0, 12.0)


def _cell_width(text: str) -> float:
    """Width of a compartment holding ``text``, in mm."""
    from kenforma.drawing.backend._styles import lettering_em_size
    ink = (len(text) * lettering_em_size(FCF_TEXT_HEIGHT_MM)
           * FCF_CHAR_WIDTH_FACTOR)
    return max(FCF_MIN_CELL_WIDTH_MM, ink + 2 * FCF_CELL_PADDING_MM)


@dataclass(frozen=True)
class FrameCell:
    """One compartment of a drawn frame.

    ``x`` is the cell's left edge relative to the frame's lower-left
    origin; ``y`` its bottom edge, which is 0 for a single frame and
    steps up by ``FCF_ROW_HEIGHT_MM`` for a composite's upper segment.
    """

    text:   str
    x:      float
    y:      float
    width:  float
    height: float = FCF_ROW_HEIGHT_MM
    runs:   Optional[tuple] = None

    @property
    def centre(self) -> tuple:
        """Cell centre, relative to the frame origin — where the text goes."""
        return (self.x + self.width / 2.0, self.y + self.height / 2.0)


@dataclass(frozen=True)
class FrameGeometry:
    """Everything needed to draw one frame, computed and nothing else.

    Pure arithmetic in sheet mm, so the SVG emitter (and D5.5's PDF
    one, and D5.7's TikZ one) are formatting passes over the same
    numbers. That is what makes the placement-parity test of the design
    doc's risk table possible at all: three backends, one geometry.

    ``head`` is the characteristic compartment. It is separate from
    ``rows`` because in a composite frame it spans both segments — one
    symbol, two rows of tolerance — which is exactly what distinguishes
    a composite frame from two frames stacked.
    """

    origin:  tuple                 # lower-left of the box, sheet mm
    head:    FrameCell
    rows:    tuple                 # tuple[tuple[FrameCell, ...], ...], lowest row first
    width:   float
    height:  float
    leader:  Optional[tuple] = None    # (tail, tip) in sheet mm, or None

    @property
    def row_dividers(self) -> tuple:
        """Y offsets of the horizontal dividers between segments.

        Empty for a single frame. For a composite, the one line
        separating the two segments — and it starts at the head cell's
        right edge, because the shared characteristic compartment is
        not divided.
        """
        return tuple(i * FCF_ROW_HEIGHT_MM for i in range(1, len(self.rows)))

    def cells(self) -> tuple:
        """Every cell, head first then each row bottom-up. Deterministic
        order so tests and golden files can rely on it."""
        out = [self.head]
        for row in self.rows:
            out.extend(row)
        return tuple(out)


def _row_texts(frame: 'FeatureControlFrame', *, ascii_only: bool) -> list:
    """The non-head compartments of one frame, left to right."""
    cells = [frame.zone.as_text(ascii_only=ascii_only)]
    cells.extend(d.as_text(ascii_only=ascii_only) for d in frame.datums)
    return cells


def _datum_cell_width(datum) -> float:
    """Compartment width that fits the letter, gap, and circled modifier.

    Preview runs (the SVG / PDF glyphs) and constructed TikZ runs
    share this width, so the cell is the wider of the two.
    """
    preview = _runs_width(_datum_runs(datum, constructed=False))
    constructed = _runs_width(_datum_runs(datum, constructed=True))
    ink = max(preview, constructed)
    return max(FCF_MIN_CELL_WIDTH_MM, ink + 2 * FCF_CELL_PADDING_MM)


def _row_cell_specs(frame: 'FeatureControlFrame', *, ascii_only: bool) -> list:
    """``(text, width, runs)`` for each non-head compartment, left to right.

    Datum cells with a modifier carry preview ``runs`` so SVG and PDF
    can draw the letter and the circled glyph as two boxes with a gap
    instead of one string. DXF keeps the ASCII ``cell.text``.
    """
    texts = _row_texts(frame, ascii_only=ascii_only)
    zone_text = texts[0]
    specs = [(zone_text, _cell_width(zone_text), None)]
    for datum, text in zip(frame.datums, texts[1:]):
        width = _datum_cell_width(datum)
        if ascii_only:
            width = max(width, _cell_width(text))
        runs = None
        if not ascii_only:
            preview = tuple(_datum_runs(datum, constructed=False))
            if len(preview) > 1:
                runs = preview
        specs.append((text, width, runs))
    return specs


def compute_frame_geometry(
    frame,
    *,
    origin: tuple,
    ascii_only: bool = False,
    leader: Optional[tuple] = None,
) -> FrameGeometry:
    """Lay out a ``FeatureControlFrame`` or ``CompositeFrame``.

    ``origin`` is the box's lower-left corner in sheet mm. The caller
    (``_anchor_frame``) works that out from the anchor; this function
    only does arithmetic, so it is testable without a part, a view or
    OCC.

    Composite rows are padded to a common width by widening the last
    compartment of the shorter row. The outer box has to be rectangular
    and the segments carry different numbers of datums, so the slack
    goes somewhere; putting it in the final compartment is what drawings
    do, and it keeps every divider except the last one aligned with the
    text it separates.
    """
    segments = ([frame.lower, frame.upper]
                if isinstance(frame, CompositeFrame) else [frame])

    head_text = (frame.characteristic.value if ascii_only
                 else CHARACTERISTIC_GLYPHS[frame.characteristic])
    head_width = _cell_width(head_text)

    row_specs = [_row_cell_specs(seg, ascii_only=ascii_only)
                 for seg in segments]
    body_width = max(sum(width for _text, width, _runs in specs)
                     for specs in row_specs)

    rows: list = []
    for i, specs in enumerate(row_specs):
        widths = [width for _text, width, _runs in specs]
        slack = body_width - sum(widths)
        widths[-1] += slack
        y = i * FCF_ROW_HEIGHT_MM
        x = head_width
        row: list = []
        for (text, _width, runs), width in zip(specs, widths):
            row.append(FrameCell(
                text=text, x=x, y=y, width=width, runs=runs))
            x += width
        rows.append(tuple(row))

    height = FCF_ROW_HEIGHT_MM * len(segments)
    return FrameGeometry(
        origin=tuple(origin),
        head=FrameCell(text=head_text, x=0.0, y=0.0,
                       width=head_width, height=height),
        rows=tuple(rows),
        width=head_width + body_width,
        height=height,
        leader=leader,
    )


# ── Anchoring (D5-2) ──────────────────────────────────────────────────────────

def _declared_datum_letters(drawing) -> Optional[frozenset]:
    """Letters declared on the parts this drawing views, or None.

    ``None`` means "no part in this drawing knows about datums". D5.1
    gave ``Part`` its table, so a real part answers; a stub, a part
    built by a test, or anything else without one does not, and the
    check stands down for it rather than rejecting every frame. A frame
    citing an undeclared letter is a real error and this is where it
    surfaces; a frame citing a letter on a part that cannot answer is
    not.
    """
    letters: set = set()
    answered = False
    for view in getattr(drawing, 'views', ()):
        table = getattr(getattr(view, 'part', None), 'datums', None)
        if table is None:
            continue
        try:
            keys = list(table.keys())
        except AttributeError:
            continue
        answered = True
        letters.update(str(k).upper() for k in keys)
    return frozenset(letters) if answered else None


def _check_datums_declared(frame, drawing) -> None:
    """Raise ``AnchorUnresolved`` if the frame cites an undeclared letter.

    A render-time check rather than a construction-time one on purpose
    (design doc §4): a drawing is often written before the part is
    finished, so "does datum Z exist" is only answerable here, with the
    part in hand. Being a skip rather than a crash means the rest of
    the sheet still renders and the missing frame shows up in the
    export warnings.
    """
    from kenforma.drawing.backend._backend_base import AnchorUnresolved

    declared = _declared_datum_letters(drawing)
    if declared is None:
        return
    segments = ([frame.upper, frame.lower]
                if isinstance(frame, CompositeFrame) else [frame])
    cited = sorted({d.letter for seg in segments for d in seg.datums})
    missing = [letter for letter in cited if letter not in declared]
    if missing:
        raise AnchorUnresolved(
            f'Frame references datum {", ".join(missing)}, which the part '
            f'does not declare. Declared: '
            f'{", ".join(sorted(declared)) or "(none)"}. Add '
            f'part.named_face(...).as_datum({missing[0]!r}) or correct the '
            f'reference.')


def _frame_segments(frame):
    """The one or two feature-control segments a frame draws."""
    if isinstance(frame, CompositeFrame):
        return (frame.upper, frame.lower)
    return (frame,)


def _semantic_three(obj) -> tuple:
    """The D5 three STEP 4e writes: characteristic, zone, datums."""
    zone = getattr(obj, 'zone', None)
    datums = tuple(
        (getattr(datum, 'letter', None), getattr(datum, 'modifier', None),
         bool(getattr(datum, 'mmc', False)),
         bool(getattr(datum, 'lmc', False)))
        for datum in (getattr(obj, 'datums', ()) or ())
    )
    return (
        getattr(obj, 'characteristic', None),
        getattr(zone, 'value', None),
        bool(getattr(zone, 'diametral', False)),
        getattr(zone, 'modifier', None),
        bool(getattr(zone, 'tangent_plane', False)),
        bool(getattr(zone, 'unequally_disposed', False)),
        getattr(zone, 'unequally_disposed_offset', None),
        bool(getattr(zone, 'translation', False)),
        bool(getattr(zone, 'derived', False)),
        bool(getattr(zone, 'unit_basis', False)),
        bool(getattr(zone, 'average', False)),
        bool(getattr(zone, 'mmc', False)),
        bool(getattr(zone, 'lmc', False)),
        bool(getattr(zone, 'reference', False)),
        bool(getattr(zone, 'basic', False)),
        datums,
    )


def _face_id_of_anchor(anchor) -> Optional[str]:
    """The named-face identifier an ``applies_to`` points at, if any.

    A ``ViewFace`` / ``ViewCircle`` carries ``geom_ref``. A frame hung
    beneath a dimension follows that annotation's own anchor — the
    same walk relevance uses — so a position frame under a diametral
    callout still names the hole.
    """
    if anchor is None:
        return None
    geom_ref = getattr(anchor, 'geom_ref', None)
    if geom_ref is not None:
        identifier = getattr(geom_ref, 'identifier', None)
        if identifier:
            return str(identifier)
        parent = getattr(geom_ref, 'parent_face', None)
        identifier = getattr(parent, 'identifier', None)
        if identifier:
            return str(identifier)
    identifier = getattr(anchor, 'identifier', None)
    if identifier:
        return str(identifier)
    for attribute in ('circle', 'from_', 'to_', 'applies_to', 'feature'):
        inner = getattr(anchor, attribute, None)
        if inner is None or inner is anchor:
            continue
        found = _face_id_of_anchor(inner)
        if found:
            return found
    return None


def _tolerance_matches_segment(tolerance, segment) -> bool:
    """True when ``segment`` is a view of ``tolerance``'s semantic three."""
    return _semantic_three(tolerance) == _semantic_three(segment)


def _composite_view(tolerance):
    """A stand-in whose semantic three is the composite lower segment."""
    from types import SimpleNamespace

    return SimpleNamespace(
        characteristic=getattr(tolerance, 'characteristic', None),
        zone=getattr(tolerance, 'composite', None),
        datums=getattr(tolerance, 'composite_datums', ()) or (),
    )


def _composite_matches_segment(tolerance, segment) -> bool:
    """True when ``segment`` is a view of ``tolerance``'s lower three."""
    if getattr(tolerance, 'composite', None) is None:
        return False
    return _semantic_three(_composite_view(tolerance)) == _semantic_three(
        segment)


def frame_is_view_of(frame, tolerance) -> bool:
    """True when ``frame`` draws ``tolerance``'s semantic three.

    The Document consume (#580) already refuses a frame that is not a
    view of ``Part.tolerances``. This is that same match, exposed so
    the sheet can list which declarations it actually draws without
    re-stating the three fields.

    Wave 227 leftover: a ``CompositeFrame`` is a view only when the
    upper segment matches the declaration *and* the lower segment
    matches ``composite=`` / ``composite_datums=``. A sheet that
    drops the lower zone, or invents a stacked box on a single-row
    declaration, is not a view. ``FeatureControlFrame.of`` still
    matches the upper segment of a composite — that constructor
    stays the one-row consume.
    """
    if isinstance(frame, CompositeFrame):
        return (
            _tolerance_matches_segment(tolerance, frame.upper)
            and _composite_matches_segment(tolerance, frame.lower)
        )
    return _tolerance_matches_segment(tolerance, frame)


def _describe_declared(declared) -> str:
    """A short listing for a refusal message."""
    if not declared:
        return '(none)'
    parts = []
    for tolerance in declared:
        name = getattr(getattr(tolerance, 'characteristic', None),
                       'name', tolerance)
        zone = getattr(tolerance, 'zone', None)
        zone_text = zone.as_text() if zone is not None else '?'
        face_id = getattr(tolerance, 'face_id', '?')
        text = f'{name} {zone_text} on {face_id}'
        composite = getattr(tolerance, 'composite', None)
        if composite is not None:
            lower = composite.as_text() if hasattr(composite, 'as_text') else '?'
            letters = ' '.join(
                getattr(d, 'as_text', lambda: getattr(d, 'letter', ''))()
                for d in (getattr(tolerance, 'composite_datums', ()) or ())
            )
            text = (f'{text} // {lower}'
                    + (f' → {letters}' if letters else ''))
        parts.append(text)
    return ', '.join(parts)


def _check_tolerance_declared(frame, drawing) -> None:
    """Raise ``AnchorUnresolved`` if the frame is not a view of the part.

    Andrew's D7 Q2: a tolerance is a fact about the part, so a frame
    on a sheet that disagrees with ``Part.tolerances`` is a
    requirement the drawing invented. STEP 4e already writes that
    table; this is the Document consume of the same one.

    Stands down when no loaded part has done MBD — a part that
    declares nothing is not a wrong part, and
    ``FeatureControlFrame(...)`` with an inline characteristic and
    zone keeps working, exactly as a drawing of a part with no datum
    table keeps working today.

    A skip rather than a crash, for ``_check_datums_declared``'s
    reason: the rest of the sheet still renders and the invented
    frame shows up in the export warnings.
    """
    from kenforma.drawing.backend._backend_base import AnchorUnresolved

    reader = getattr(drawing, 'declared_tolerances', None)
    declared = tuple(reader() if callable(reader) else ())
    if not declared:
        return

    face_id = _face_id_of_anchor(getattr(frame, 'applies_to', None))
    if face_id is not None:
        candidates = tuple(
            t for t in declared if getattr(t, 'face_id', None) == face_id)
    else:
        candidates = declared

    if isinstance(frame, CompositeFrame):
        if any(frame_is_view_of(frame, tolerance)
               for tolerance in candidates):
            return
        name = getattr(getattr(frame, 'characteristic', None),
                       'name', frame)
        zone = getattr(frame.lower, 'zone', None)
        zone_text = zone.as_text() if zone is not None else '?'
        ctor = 'CompositeFrame.of(...)'
        if face_id is not None:
            raise AnchorUnresolved(
                f'CompositeFrame draws {name} {zone_text} as if it '
                f'applied to {face_id!r}, which the part does not '
                f'declare as a composite. Declared on that face: '
                f'{_describe_declared(candidates)}. A composite is a '
                f'fact about the part (D7 Q2); draw a view of one with '
                f'{ctor} or correct the frame.')
        raise AnchorUnresolved(
            f'CompositeFrame draws {name} {zone_text}, which the part '
            f'does not declare as a composite. Declared: '
            f'{_describe_declared(declared)}. A composite is a fact '
            f'about the part (D7 Q2); draw a view of one with {ctor} '
            f'or correct the frame.')

    for segment in _frame_segments(frame):
        if any(_tolerance_matches_segment(tolerance, segment)
               for tolerance in candidates):
            continue
        name = getattr(getattr(segment, 'characteristic', None),
                       'name', segment)
        zone = getattr(segment, 'zone', None)
        zone_text = zone.as_text() if zone is not None else '?'
        if face_id is not None:
            raise AnchorUnresolved(
                f'Frame draws {name} {zone_text} as if it applied to '
                f'{face_id!r}, which the part does not declare that '
                f'way. Declared on that face: '
                f'{_describe_declared(candidates)}. A tolerance is a '
                f'fact about the part (D7 Q2); draw a view of one with '
                f'FeatureControlFrame.of(...) or correct the frame.')
        raise AnchorUnresolved(
            f'Frame draws {name} {zone_text}, which the part does not '
            f'declare. Declared: {_describe_declared(declared)}. A '
            f'tolerance is a fact about the part (D7 Q2); draw a view '
            f'of one with FeatureControlFrame.of(...) or correct the '
            f'frame.')


def _anchor_frame(frame, drawing, *, ascii_only: bool) -> FrameGeometry:
    """Resolve a frame's anchor and lay it out, in sheet mm.

    The three Y14.5 attachment forms of D5-2 collapse into two
    resolution paths here, and the difference is what the frame hangs
    off rather than how it is drawn:

    - **Beneath a dimension, or on its extension line** — ``applies_to``
      is an ``Annotation``. The frame takes its own ``pos`` when it has
      one (which is how a frame lands on an extension line), and
      otherwise inherits the dimension's, centred beneath it, so it
      moves when the dimension moves. No leader: the frame's position
      *is* its attachment.
    - **By leader to a surface** — ``applies_to`` is a ``ViewFace``. The
      frame sits at its ``pos``, or at a default offset from the face,
      and a leader runs from the box to the face's attachment point.

    A frame with neither an ``applies_to`` nor a ``pos`` has nowhere to
    go, and one hanging beneath a dimension that has no ``pos`` of its
    own has nothing to inherit. Both raise ``AnchorUnresolved``, which
    ``Backend.render`` records as a skip.
    """
    from kenforma.drawing.backend._backend_base import AnchorUnresolved
    from kenforma.drawing.view.orthographic import ViewFace

    _check_datums_declared(frame, drawing)
    _check_tolerance_declared(frame, drawing)

    applies_to = frame.applies_to
    pos = frame.pos

    if isinstance(applies_to, ViewFace):
        # Same rule as the datum symbols (STATUS §4 item 21): the
        # leader lands on the feature's boundary on the side the frame
        # is on, not in the middle of the face. `pos` may be None here —
        # the next branch is what fills it in — so the default offset
        # supplies the direction in that case.
        tip = applies_to.attach_on_sheet(pos, FCF_LEADER_DEFAULT_OFFSET_MM)
        if pos is None:
            pos = (tip[0] + FCF_LEADER_DEFAULT_OFFSET_MM[0],
                   tip[1] + FCF_LEADER_DEFAULT_OFFSET_MM[1])
        # Lay out once against a provisional origin to learn the box
        # size, then attach the leader to the box edge nearest the face
        # and lay out again. Two passes because the tail depends on the
        # width and the width does not depend on the tail.
        provisional = compute_frame_geometry(
            frame, origin=(0.0, 0.0), ascii_only=ascii_only)
        origin = (pos[0] - provisional.width / 2.0,
                  pos[1] - provisional.height / 2.0)
        tail = _leader_tail(origin, provisional.width, provisional.height, tip)
        return compute_frame_geometry(
            frame, origin=origin, ascii_only=ascii_only, leader=(tail, tip))

    if applies_to is not None:
        anchor_pos = getattr(applies_to, 'pos', None)
        if pos is None and anchor_pos is None:
            raise AnchorUnresolved(
                f'Frame hangs beneath a '
                f'{type(applies_to).__name__} that has no pos of its own, so '
                f'there is nothing to inherit. Give the frame an explicit '
                f'pos, or place the annotation it qualifies.')
        provisional = compute_frame_geometry(
            frame, origin=(0.0, 0.0), ascii_only=ascii_only)
        if pos is not None:
            origin = (pos[0] - provisional.width / 2.0,
                      pos[1] - provisional.height / 2.0)
        else:
            # Centred under the dimension's text, one gap below it.
            origin = (
                anchor_pos[0] - provisional.width / 2.0,
                anchor_pos[1] - FCF_BELOW_DIMENSION_GAP_MM - provisional.height,
            )
        return compute_frame_geometry(
            frame, origin=origin, ascii_only=ascii_only)

    if pos is None:
        raise AnchorUnresolved(
            'Frame has neither an applies_to nor a pos, so there is nothing '
            'to place it against. A feature control frame qualifies a '
            'feature or a dimension (Y14.5) — give it applies_to=<dimension> '
            'or applies_to=view.face(<named face>).')
    provisional = compute_frame_geometry(
        frame, origin=(0.0, 0.0), ascii_only=ascii_only)
    return compute_frame_geometry(
        frame,
        origin=(pos[0] - provisional.width / 2.0,
                pos[1] - provisional.height / 2.0),
        ascii_only=ascii_only,
    )


def _leader_tail(origin: tuple, width: float, height: float,
                 tip: tuple) -> tuple:
    """Where on the frame's box the leader starts.

    The midpoint of whichever of the four edges faces the target, so
    the leader leaves the frame on the side the surface is on and does
    not cut back across the box. Ties (the target on a diagonal) resolve
    to the horizontal edge, which keeps the choice deterministic.
    """
    ox, oy = origin
    cx, cy = ox + width / 2.0, oy + height / 2.0
    dx, dy = tip[0] - cx, tip[1] - cy
    if abs(dy) > abs(dx):
        return (cx, oy + height) if dy > 0 else (cx, oy)
    return (ox + width, cy) if dx > 0 else (ox, cy)


# ── SVG rendering (D5-7) ──────────────────────────────────────────────────────

#: Stroke width of the frame box and its dividers. Y14.2 draws the
#: frame as a thin line, the same weight as a dimension line.
FCF_STROKE_WIDTH_MM: float = 0.25


def _backend_wants_ascii(backend) -> bool:
    """Whether this backend should use the ASCII text form.

    D5-7 says SVG draws the Unicode glyphs and falls back to ASCII when
    a glyph is unavailable. Only the backend knows: SVG hands the file
    to a browser with the whole Unicode range, while the PDF backend's
    font is missing nine of the fourteen characteristic symbols and
    both material modifiers (measured in D5.5). So the backend declares
    it — ``Backend.ascii_glyphs`` — and the annotation asks, rather
    than the annotation guessing from its own module.

    ``getattr`` rather than an attribute read because a test double
    standing in for a backend need not implement the whole ABC.
    """
    return bool(getattr(backend, 'ascii_glyphs', False))


def _frame_css_class(frame) -> str:
    """SVG group class for a shop-sheet frame.

    Wave 227 leftover: a stacked box marks
    ``class="feature-control-frame composite"`` so a sheet that
    drops the lower segment is not a view of a ``composite=``
    declaration. The token is regex-friendly (``\\bcomposite\\b``).
    A single-row frame keeps ``class="feature-control-frame"``
    and does not invent this token.
    """
    css = 'feature-control-frame'
    if isinstance(frame, CompositeFrame):
        css = f'{css} composite'
    return css


def _emit_frame_svg(backend, geom: FrameGeometry, desc: str,
                    *, css_class: str = 'feature-control-frame') -> None:
    """Emit one laid-out frame as SVG.

    A pure formatting pass over ``geom`` — every coordinate was decided
    by ``compute_frame_geometry``, so this function makes no placement
    decisions of its own and D5.5 / D5.7 can render the identical
    numbers.
    """
    from kenforma.drawing.annotation._svg_helpers import svg_font_size
    from kenforma.drawing.annotation.dimension import _arrowhead_svg, _line_svg
    from kenforma.drawing.backend._styles import (
        ARROWHEAD_FILL,
        DIM_ARROWHEAD_LENGTH,
        DIM_ARROWHEAD_HALF_WIDTH,
        fmt,
    )
    from kenforma.drawing.backend.svg import _xml_escape

    ox, oy = geom.origin
    sw = fmt(FCF_STROKE_WIDTH_MM)

    backend.emit_line(
        f'    <g class="{css_class}" '
        f'stroke="black" stroke-width="{sw}" fill="none">'
    )
    # The canonical text form as a <desc>, always in ASCII. A machine
    # reading the SVG — QA's sweep, a diff, a future importer — gets the
    # frame's Y14.5 reading without parsing the box back out of paths,
    # and it stays legible whatever the glyph situation is.
    backend.emit_line(f'      <desc>{_xml_escape(desc)}</desc>')

    # Outer box.
    backend.emit_line(
        f'      <rect x="{fmt(ox)}" y="{fmt(oy)}" '
        f'width="{fmt(geom.width)}" height="{fmt(geom.height)}"/>'
    )

    # Vertical dividers: the right edge of every cell except the last in
    # each row. The head divider spans the full height; a row's internal
    # dividers span only that row, which is what makes a composite frame
    # read as one control with two segments.
    backend.emit_line(_line_svg(
        (ox + geom.head.width, oy),
        (ox + geom.head.width, oy + geom.height),
    ))
    for row in geom.rows:
        for cell in row[:-1]:
            backend.emit_line(_line_svg(
                (ox + cell.x + cell.width, oy + cell.y),
                (ox + cell.x + cell.width, oy + cell.y + cell.height),
            ))

    # Horizontal divider between composite segments, starting at the
    # head cell's right edge so the shared characteristic is undivided.
    for dy in geom.row_dividers:
        backend.emit_line(_line_svg(
            (ox + geom.head.width, oy + dy),
            (ox + geom.width, oy + dy),
        ))

    # Leader, when the frame points at a surface.
    if geom.leader is not None:
        tail, tip = geom.leader
        backend.emit_line(_line_svg(tail, tip))
        ux, uy = tail[0] - tip[0], tail[1] - tip[1]
        norm = math.hypot(ux, uy)
        if norm > 1e-9:
            ux, uy = ux / norm, uy / norm
            backend.emit_line(_arrowhead_svg(
                tip=tip,
                u_inward=(ux, uy),
                u_perp=(-uy, ux),
                length=DIM_ARROWHEAD_LENGTH,
                half_width=DIM_ARROWHEAD_HALF_WIDTH,
                fill=ARROWHEAD_FILL,
            ))

    # Cell text. Each in its own local Y-flip so it reads right-side-up
    # under the backend's outer engineering-convention flip, the same
    # trick the dimension values and the title block use.
    for cell in geom.cells():
        cx, cy = cell.centre
        if cell.runs:
            _emit_runs_svg(backend, cell.runs, (ox + cx, oy + cy))
            continue
        tx, ty = ox + cx, oy + cy
        backend.emit_line(
            f'      <g transform="translate({fmt(tx)},{fmt(ty)}) '
            f'scale(1,-1)" stroke="none" fill="black">'
        )
        backend.emit_line(
            f'        <text x="0" y="{fmt(FCF_TEXT_HEIGHT_MM / 3.0)}" '
            f'font-family="DejaVu Sans, Helvetica, Arial, Liberation Sans, sans-serif" '
            f'font-size="{svg_font_size(FCF_TEXT_HEIGHT_MM)}" '
            f'text-anchor="middle">{_xml_escape(cell.text)}</text>'
        )
        backend.emit_line('      </g>')

    backend.emit_line('    </g>')


def _render_frame(frame, backend, drawing) -> None:
    """Shared render body for ``FeatureControlFrame`` and ``CompositeFrame``."""
    ascii_only = _backend_wants_ascii(backend)
    geom = _anchor_frame(frame, drawing, ascii_only=ascii_only)
    _emit_frame_svg(
        backend, geom, frame.as_text(ascii_only=True),
        css_class=_frame_css_class(frame),
    )


# ── PDF rendering (D5.5) ──────────────────────────────────────────────────────

def _emit_frame_pdf(backend, geom: FrameGeometry, desc: str) -> None:
    """Emit one laid-out frame through reportlab.

    The direct twin of ``_emit_frame_svg``: same ``FrameGeometry``,
    different primitives. Neither emitter decides anything about
    placement, which is what lets a placement-parity test compare the
    two outputs of one drawing.
    """
    from kenforma.drawing.annotation._pdf_helpers import (
        pdf_draw_arrowhead, pdf_draw_line, pdf_draw_text,
    )
    from kenforma.drawing.backend._styles import (
        DIM_ARROWHEAD_HALF_WIDTH, DIM_ARROWHEAD_LENGTH,
    )

    canvas = backend._canvas
    ox, oy = geom.origin

    canvas.saveState()
    canvas.setStrokeColorRGB(0, 0, 0)
    canvas.setLineWidth(FCF_STROKE_WIDTH_MM)

    canvas.rect(ox, oy, geom.width, geom.height, stroke=1, fill=0)

    pdf_draw_line(canvas, (ox + geom.head.width, oy),
                  (ox + geom.head.width, oy + geom.height))
    for row in geom.rows:
        for cell in row[:-1]:
            pdf_draw_line(canvas,
                          (ox + cell.x + cell.width, oy + cell.y),
                          (ox + cell.x + cell.width, oy + cell.y + cell.height))
    for dy in geom.row_dividers:
        pdf_draw_line(canvas, (ox + geom.head.width, oy + dy),
                      (ox + geom.width, oy + dy))

    if geom.leader is not None:
        tail, tip = geom.leader
        pdf_draw_line(canvas, tail, tip)
        ux, uy = tail[0] - tip[0], tail[1] - tip[1]
        norm = math.hypot(ux, uy)
        if norm > 1e-9:
            ux, uy = ux / norm, uy / norm
            pdf_draw_arrowhead(canvas, tip=tip, u_inward=(ux, uy),
                               u_perp=(-uy, ux),
                               length=DIM_ARROWHEAD_LENGTH,
                               half_width=DIM_ARROWHEAD_HALF_WIDTH)
    canvas.restoreState()

    # Text after restoreState: pdf_draw_text manages its own state, and
    # leaving the stroke settings applied would give the glyphs an
    # outline they should not have.
    for cell in geom.cells():
        cx, cy = cell.centre
        if cell.runs:
            _emit_runs_pdf(canvas, cell.runs, (ox + cx, oy + cy))
            continue
        pdf_draw_text(canvas, ox + cx, oy + cy - FCF_TEXT_HEIGHT_MM / 3.0,
                      cell.text, size=FCF_TEXT_HEIGHT_MM, anchor='middle')


def _render_frame_pdf(frame, backend, drawing) -> None:
    """Shared PDF render body for both frame kinds."""
    ascii_only = _backend_wants_ascii(backend)
    geom = _anchor_frame(frame, drawing, ascii_only=ascii_only)
    _emit_frame_pdf(backend, geom, frame.as_text(ascii_only=True))


# ── TikZ rendering (D5.7) ─────────────────────────────────────────────────────
#
# The release path, and the one place the three backends legitimately
# differ in what they draw rather than only in how. SVG sets the Y14.5
# glyphs as Unicode text; PDF degrades them to ASCII because its font
# has nine of the fourteen missing; TikZ *constructs* them, which is the
# whole of design decision D5-8 and the reason a released drawing is
# typeset through this backend and no other.
#
# Placement is still computed once. Every box, divider and cell
# rectangle below comes from `compute_frame_geometry`, unchanged. What
# is new is only what goes *inside* a cell, and it is driven off the
# frame's own fields — the characteristic, the zone, the datum
# references — rather than parsed back out of the cell's text. Parsing
# would be a second, private decomposition of the frame, and a second
# decomposition is how the backends would come to disagree.

#: Width of a constructed symbol, as a multiple of the text height.
#: The library guarantees every symbol fits a square of this side; see
#: `_tikz_symbols.SYMBOL_BOX_FACTOR`, which this is asserted against.
_TIKZ_SYMBOL_WIDTH_FACTOR: float = 1.0


def _zone_runs(zone) -> list:
    """The drawn pieces of a tolerance compartment, left to right.

    ``('sym', macro)`` for a constructed symbol, ``('text', s)`` for
    characters. Built from the zone rather than from its text form, so
    the ⌀ prefix and the material modifier become vector symbols on a
    released sheet instead of the letters ``D`` and ``(M)``.
    Wave 186 leftover: ``tangent_plane=True`` emits the
    constructed circled T after the modifier — the same
    Y14.5 furniture ``as_text`` already letters as ``Ⓣ``
    / ``(T)``. Dimension-letter ``Ⓣ`` stays #1062.
    Wave 187 leftover: ``derived=True`` emits the
    constructed circled D after that tangent-plane
    note — the same Y14.5 furniture ``as_text``
    already letters as ``Ⓓ`` / ``(D)``.
    Dimension-letter ``Ⓓ`` stays #1105.
    Wave 188 leftover: ``unit_basis=True`` emits
    the spelled ``UB`` after that derived note —
    the same Y14.5 furniture ``as_text`` already
    letters as ``UB`` / ``(UB)``. Dimension-letter
    ``UB`` stays #1111.
    Wave 189 leftover: ``average=True`` emits
    the spelled ``AVG`` after that unit-basis
    note — the same Y14.5 furniture ``as_text``
    already letters as ``AVG`` / ``(AVG)``.
    Dimension-letter ``AVG`` stays #1117.
    Wave 190 leftover: ``reference=True``
    wraps the zone cell in Y14.5 §1.7.6
    parentheses — the same furniture
    ``as_text`` already letters as
    ``(0.050)``. Notes sit *inside* the
    wrap. Dimension parentheses stay #1092.
    FCF-cell ``AVG`` stays #1190.
    Wave 191 leftover: ``basic=True``
    wraps the zone cell in Y14.5 §1.3.23
    ``[`` ``]`` — the same furniture
    ``as_text`` already letters as
    ``[0.050]``. Notes sit *inside* the
    wrap. Dimension TED box stays #1098.
    FCF-cell parentheses stay #1196.
    """
    from kenforma.drawing.annotation._symbols import (
        AVERAGE_SYMBOL, UNIT_BASIS_SYMBOL,
    )
    from kenforma.drawing.backend._tikz_symbols import (
        DERIVED_MACRO, DIAMETER_MACRO, TANGENT_PLANE_MACRO,
        modifier_macro,
    )

    runs: list = []
    if zone.diametral:
        runs.append(('sym', DIAMETER_MACRO))
    runs.append(('text', f'{zone.value:.{zone.precision}f}'))
    macro = modifier_macro(zone.modifier)
    if macro:
        runs.append(('sym', macro))
    if bool(getattr(zone, 'tangent_plane', False)):
        runs.append(('sym', TANGENT_PLANE_MACRO))
    if bool(getattr(zone, 'derived', False)):
        runs.append(('sym', DERIVED_MACRO))
    if bool(getattr(zone, 'unit_basis', False)):
        runs.append(('text', f' {UNIT_BASIS_SYMBOL["latex"]}'))
    if bool(getattr(zone, 'average', False)):
        runs.append(('text', f' {AVERAGE_SYMBOL["latex"]}'))
    if bool(getattr(zone, 'basic', False)):
        already = (
            runs
            and runs[0] == ('text', '[')
            and runs[-1] == ('text', ']')
        )
        if not already:
            runs = [('text', '['), *runs, ('text', ']')]
    if bool(getattr(zone, 'reference', False)):
        already = (
            runs
            and runs[0] == ('text', '(')
            and runs[-1] == ('text', ')')
        )
        if not already:
            runs = [('text', '('), *runs, ('text', ')')]
    return runs


def _datum_modifier_pieces(datum):
    """Drawn modifiers after the datum letter, in lettering order.

    The leftover ``mmc=`` / ``lmc=`` flags are the same circled
    letter as ``modifier``, and they do not double when that
    modifier already carries it.
    """
    pieces = []
    if datum.modifier.is_drawn:
        pieces.append(datum.modifier)
    if datum.mmc and datum.modifier is not Modifier.MMC:
        pieces.append(Modifier.MMC)
    elif datum.lmc and datum.modifier is not Modifier.LMC:
        pieces.append(Modifier.LMC)
    return pieces


def _datum_runs(datum, *, constructed: bool = True) -> list:
    """The drawn pieces of a datum compartment: the letter, a gap,
    then each modifier as a constructed circled letter or a glyph."""
    from kenforma.drawing.backend._tikz_symbols import modifier_macro

    runs: list = [('text', datum.letter)]
    for modifier in _datum_modifier_pieces(datum):
        runs.append(('gap', FCF_MODIFIER_GAP_MM))
        if constructed:
            macro = modifier_macro(modifier)
            if macro:
                runs.append(('sym', macro))
        else:
            glyph = modifier.glyph
            if glyph:
                runs.append(('sym', glyph))
    return runs


def _run_piece_width(kind, value) -> float:
    """Advance width of one run, in mm.

    A letter or a single-character glyph uses the collision gate's
    text-width estimate so the emitted boxes and the gate's boxes
    agree. A constructed TikZ macro stays a square of the text
    height.
    """
    if kind == 'gap':
        return float(value)
    text = str(value)
    if kind == 'sym' and len(text) != 1:
        return _TIKZ_SYMBOL_WIDTH_FACTOR * FCF_TEXT_HEIGHT_MM
    from kenforma.drawing.annotation.dimension import (
        _estimated_text_width_mm,
    )
    return _estimated_text_width_mm(text, FCF_TEXT_HEIGHT_MM)


def _runs_width(runs) -> float:
    """How wide a run list draws, in mm.

    Symbols that are constructed TikZ macros are a square of the
    text height. Letters and circled glyphs use the collision
    gate's text-width estimate, which is also how the cell was
    sized, so a run stays centred in its reserved box.
    """
    return sum(_run_piece_width(kind, value) for kind, value in runs)


def datum_glyph_boxes(datum) -> tuple:
    """Axis-aligned boxes of the datum letter and its first modifier.

    Origin is the left of the run, vertically centred on zero. Each
    box is ``(x0, y0, x1, y1)``. The modifier box is ``None`` when
    the datum draws no circled letter. The two boxes do not meet:
    ``FCF_MODIFIER_GAP_MM`` sits between them.
    """
    half = FCF_TEXT_HEIGHT_MM / 2.0
    x = 0.0
    letter_box = None
    modifier_box = None
    for kind, value in _datum_runs(datum, constructed=True):
        width = _run_piece_width(kind, value)
        if kind == 'text' and letter_box is None:
            letter_box = (x, -half, x + width, half)
        elif kind == 'sym' and modifier_box is None:
            modifier_box = (x, -half, x + width, half)
        x += width
    if letter_box is None:
        raise ValueError('datum_glyph_boxes expected a datum letter')
    return letter_box, modifier_box


def _emit_runs_latex(backend, runs, centre: tuple) -> None:
    """Draw a run list centred on ``centre``.

    Symbols sit on the cell's vertical centre; text sits on a baseline
    a third of its height below it, which is the same nudge the SVG and
    PDF emitters apply so a line of digits looks optically centred in
    its compartment rather than sitting high.
    """
    from kenforma.drawing.annotation._latex_helpers import tex_draw_text
    from kenforma.drawing.backend._tikz_symbols import call_at

    cx, cy = centre
    x = cx - _runs_width(runs) / 2.0
    for kind, value in runs:
        width = _run_piece_width(kind, value)
        if kind == 'sym':
            backend.emit_line('  ' + call_at(value, x + width / 2.0, cy))
        elif kind == 'text':
            tex_draw_text(backend, x + width / 2.0,
                          cy - FCF_TEXT_HEIGHT_MM / 3.0, value,
                          size=FCF_TEXT_HEIGHT_MM, anchor='middle')
        x += width


def _emit_runs_svg(backend, runs, centre: tuple) -> None:
    """Draw a run list centred on ``centre`` as SVG text.

    A ``sym`` run is a circled glyph (or other single character)
    reserved a square of the text height, matching the constructed
    symbol box the LaTeX backend draws.
    """
    from kenforma.drawing.annotation._svg_helpers import svg_font_size
    from kenforma.drawing.backend._styles import SHEET_FONT_FAMILY, fmt
    from kenforma.drawing.backend.svg import _xml_escape

    cx, cy = centre
    x = cx - _runs_width(runs) / 2.0
    for kind, value in runs:
        width = _run_piece_width(kind, value)
        if kind in ('text', 'sym'):
            tx, ty = x + width / 2.0, cy
            backend.emit_line(
                f'      <g transform="translate({fmt(tx)},{fmt(ty)}) '
                f'scale(1,-1)" stroke="none" fill="black">'
            )
            backend.emit_line(
                f'        <text x="0" y="{fmt(FCF_TEXT_HEIGHT_MM / 3.0)}" '
                f'font-family="{SHEET_FONT_FAMILY}" '
                f'font-size="{svg_font_size(FCF_TEXT_HEIGHT_MM)}" '
                f'text-anchor="middle">{_xml_escape(str(value))}</text>'
            )
            backend.emit_line('      </g>')
        x += width


def _emit_runs_pdf(canvas, runs, centre: tuple) -> None:
    """Draw a run list centred on ``centre`` through reportlab."""
    from kenforma.drawing.annotation._pdf_helpers import pdf_draw_text

    cx, cy = centre
    x = cx - _runs_width(runs) / 2.0
    for kind, value in runs:
        width = _run_piece_width(kind, value)
        if kind in ('text', 'sym'):
            pdf_draw_text(
                canvas, x + width / 2.0, cy - FCF_TEXT_HEIGHT_MM / 3.0,
                str(value), size=FCF_TEXT_HEIGHT_MM, anchor='middle')
        x += width


def _emit_frame_latex(backend, geom: FrameGeometry, frame) -> None:
    """Emit one laid-out frame as TikZ.

    Box, dividers and leader are a formatting pass over ``geom``,
    exactly as in the other two emitters. Only the cell contents come
    from ``frame``, and only because they are drawn rather than set.
    """
    from kenforma.drawing.annotation._latex_helpers import (
        tex_draw_arrowhead, tex_draw_line,
    )
    from kenforma.drawing.backend._styles import (
        DIM_ARROWHEAD_HALF_WIDTH, DIM_ARROWHEAD_LENGTH,
    )
    from kenforma.drawing.backend._tikz_symbols import call_at, symbol_macro

    ox, oy = geom.origin

    backend.emit_line(
        f'  % feature control frame: {frame.as_text(ascii_only=True)}')
    backend.emit_line(
        f'  \\draw[line width={FCF_STROKE_WIDTH_MM}mm, black] '
        f'({ox},{oy}) rectangle ({ox + geom.width},{oy + geom.height});'
    )

    tex_draw_line(backend, (ox + geom.head.width, oy),
                  (ox + geom.head.width, oy + geom.height),
                  width_mm=FCF_STROKE_WIDTH_MM)
    for row in geom.rows:
        for cell in row[:-1]:
            tex_draw_line(backend,
                          (ox + cell.x + cell.width, oy + cell.y),
                          (ox + cell.x + cell.width, oy + cell.y + cell.height),
                          width_mm=FCF_STROKE_WIDTH_MM)
    for dy in geom.row_dividers:
        tex_draw_line(backend, (ox + geom.head.width, oy + dy),
                      (ox + geom.width, oy + dy),
                      width_mm=FCF_STROKE_WIDTH_MM)

    if geom.leader is not None:
        tail, tip = geom.leader
        tex_draw_line(backend, tail, tip, width_mm=FCF_STROKE_WIDTH_MM)
        ux, uy = tail[0] - tip[0], tail[1] - tip[1]
        norm = math.hypot(ux, uy)
        if norm > 1e-9:
            ux, uy = ux / norm, uy / norm
            tex_draw_arrowhead(backend, tip=tip, u_inward=(ux, uy),
                               u_perp=(-uy, ux),
                               length=DIM_ARROWHEAD_LENGTH,
                               half_width=DIM_ARROWHEAD_HALF_WIDTH)

    # The characteristic, once, centred on the head compartment — which
    # spans both segments of a composite frame, so this is one symbol
    # for two rows and not two.
    hx, hy = geom.head.centre
    backend.emit_line(
        '  ' + call_at(symbol_macro(frame.characteristic), ox + hx, oy + hy))

    segments = ([frame.lower, frame.upper]
                if isinstance(frame, CompositeFrame) else [frame])
    for row, segment in zip(geom.rows, segments):
        for index, cell in enumerate(row):
            runs = (_zone_runs(segment.zone) if index == 0
                    else _datum_runs(segment.datums[index - 1]))
            cx, cy = cell.centre
            _emit_runs_latex(backend, runs, (ox + cx, oy + cy))


def _render_frame_latex(frame, backend, drawing) -> None:
    """Shared TikZ render body for both frame kinds.

    ``ascii_only=True`` for the geometry, matching what
    ``LaTeXBackend.ascii_glyphs`` asks for — so a frame's compartments
    are sized against strings rather than against glyph widths TeX
    would have to be asked for. What is drawn inside them is
    constructed regardless.
    """
    geom = _anchor_frame(frame, drawing, ascii_only=True)
    _emit_frame_latex(backend, geom, frame)


def _emit_frame_dxf(backend, geom: FrameGeometry) -> None:
    """Emit one laid-out frame as R12 entities.

    The direct twin of ``_emit_frame_pdf``: same ``FrameGeometry``,
    different primitives, no placement decided here. The cell text
    arrives already in the ASCII form of D5-6, because
    ``_render_frame_dxf`` asks for it — R12 encodes ⌖ correctly and a
    receiving SHX font still draws a box, which is Andrew's Q1.
    """
    from kenforma.drawing.annotation._dxf_helpers import (
        dxf_draw_arrowhead, dxf_draw_line, dxf_draw_polyline, dxf_draw_text,
    )
    from kenforma.drawing.backend._styles import (
        DIM_ARROWHEAD_HALF_WIDTH, DIM_ARROWHEAD_LENGTH,
    )

    ox, oy = geom.origin
    dxf_draw_polyline(
        backend,
        [(ox, oy), (ox + geom.width, oy),
         (ox + geom.width, oy + geom.height), (ox, oy + geom.height)],
        width_mm=FCF_STROKE_WIDTH_MM, close=True)

    dxf_draw_line(backend, (ox + geom.head.width, oy),
                  (ox + geom.head.width, oy + geom.height),
                  width_mm=FCF_STROKE_WIDTH_MM)
    for row in geom.rows:
        for cell in row[:-1]:
            dxf_draw_line(backend,
                          (ox + cell.x + cell.width, oy + cell.y),
                          (ox + cell.x + cell.width,
                           oy + cell.y + cell.height),
                          width_mm=FCF_STROKE_WIDTH_MM)
    for dy in geom.row_dividers:
        dxf_draw_line(backend, (ox + geom.head.width, oy + dy),
                      (ox + geom.width, oy + dy),
                      width_mm=FCF_STROKE_WIDTH_MM)

    if geom.leader is not None:
        tail, tip = geom.leader
        dxf_draw_line(backend, tail, tip, width_mm=FCF_STROKE_WIDTH_MM)
        ux, uy = tail[0] - tip[0], tail[1] - tip[1]
        norm = math.hypot(ux, uy)
        if norm > 1e-9:
            ux, uy = ux / norm, uy / norm
            dxf_draw_arrowhead(backend, tip=tip, u_inward=(ux, uy),
                               u_perp=(-uy, ux),
                               length=DIM_ARROWHEAD_LENGTH,
                               half_width=DIM_ARROWHEAD_HALF_WIDTH)

    for cell in geom.cells():
        cx, cy = cell.centre
        dxf_draw_text(backend, ox + cx, oy + cy - FCF_TEXT_HEIGHT_MM / 3.0,
                      cell.text, size=FCF_TEXT_HEIGHT_MM, anchor='middle')


def _render_frame_dxf(frame, backend, drawing) -> None:
    """Shared DXF render body for both frame kinds.

    ``ascii_only=True`` for the geometry, matching
    ``DXFBackend.ascii_glyphs`` — and here, unlike TikZ, what is drawn
    inside the compartments is the ASCII too. A DXF's reader supplies
    the font, and nobody can promise what it holds.
    """
    _emit_frame_dxf(backend, _anchor_frame(frame, drawing, ascii_only=True))
