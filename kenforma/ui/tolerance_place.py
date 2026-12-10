"""
kenforma.ui.tolerance_place
===========================
What a Declare-tolerance gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.tolerance_emit` turns it into a
``part.named_face(...).tolerance`` insertion. The viewport is an
editor for the file, so this is the payload, not a second model.

#833 wrote named-face ``as_datum`` from a right-click. The leftover:
the kernel already records ``NamedFace.tolerance`` on a handle, the
examples write it by hand, and the PMI dock only inspects.
"""

from __future__ import annotations

from dataclasses import dataclass


#: The 14 Y14.5 names, matching ``Characteristic``.
CHARACTERISTIC_NAMES: tuple[str, ...] = (
    'STRAIGHTNESS',
    'FLATNESS',
    'CIRCULARITY',
    'CYLINDRICITY',
    'PROFILE_LINE',
    'PROFILE_SURFACE',
    'ANGULARITY',
    'PERPENDICULARITY',
    'PARALLELISM',
    'POSITION',
    'CONCENTRICITY',
    'SYMMETRY',
    'CIRCULAR_RUNOUT',
    'TOTAL_RUNOUT',
)

#: Form characteristics take no datums — they constrain a face
#: against itself. Same set as ``gdt.FORM_CHARACTERISTICS``.
FORM_CHARACTERISTICS: frozenset[str] = frozenset({
    'STRAIGHTNESS',
    'FLATNESS',
    'CIRCULARITY',
    'CYLINDRICITY',
})

#: Characteristics whose zone may carry the ⌀ prefix.
DIAMETRAL_CHARACTERISTICS: frozenset[str] = frozenset({
    'POSITION',
    'CONCENTRICITY',
    'STRAIGHTNESS',
})

#: The bracket example's flatness zone. Written as a bare number,
#: the same spelling the kernel examples use.
DEFAULT_ZONE = 0.05


def default_characteristic(kind: str = '') -> str:
    """The characteristic a surface kind usually wants.

    A plane is a flatness callout; a cylinder or cone is an axis
    form. Unknown stays FLATNESS — the form the examples lead with.
    """
    label = (kind or '').strip().lower()
    if label in {'cylinder', 'cylindrical', 'cone', 'conical'}:
        return 'CYLINDRICITY'
    return 'FLATNESS'


@dataclass(frozen=True)
class TolerancePlacement:
    """A geometric tolerance the user asked to write on a named face."""

    face: str
    characteristic: str = 'FLATNESS'
    zone: float = DEFAULT_ZONE
    diametral: bool = False
    datums: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Declare tolerance needs a named face.')
        object.__setattr__(self, 'face', face)

        name = _validate_characteristic(self.characteristic)
        object.__setattr__(self, 'characteristic', name)

        try:
            zone = float(self.zone)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                'Tolerance zone must be a positive number.'
            ) from exc
        if zone <= 0.0:
            raise ValueError('Tolerance zone must be a positive number.')
        object.__setattr__(self, 'zone', zone)

        letters = _validate_datums(self.datums)
        if name in FORM_CHARACTERISTICS and letters:
            raise ValueError(
                f'{name} is a form tolerance and takes no datums.')
        object.__setattr__(self, 'datums', letters)

        diametral = bool(self.diametral)
        if diametral and name not in DIAMETRAL_CHARACTERISTICS:
            raise ValueError(
                f'A diametral zone is not meaningful for {name}.')
        object.__setattr__(self, 'diametral', diametral)

    @property
    def is_form(self) -> bool:
        return self.characteristic in FORM_CHARACTERISTICS


def _validate_characteristic(name) -> str:
    text = str(name or '').strip().upper()
    if text not in CHARACTERISTIC_NAMES:
        raise ValueError(
            'Characteristic must be one of the 14 Y14.5 names.')
    return text


def _validate_datums(datums) -> tuple[str, ...]:
    from kenforma.drawing.annotation.gdt import (
        MAX_DATUM_REFERENCES, validate_datum_letter,
    )

    if datums is None or datums == '':
        raw = ()
    elif isinstance(datums, str):
        raw = tuple(
            piece.strip() for piece in datums.replace(',', ' ').split()
            if piece.strip())
    else:
        raw = tuple(str(letter).strip() for letter in datums if str(letter).strip())

    letters = tuple(validate_datum_letter(letter) for letter in raw)
    if len(letters) > MAX_DATUM_REFERENCES:
        raise ValueError(
            'A frame carries at most three datum references.')
    if len(set(letters)) != len(letters):
        raise ValueError('Datum letters must be distinct within a frame.')
    return letters
