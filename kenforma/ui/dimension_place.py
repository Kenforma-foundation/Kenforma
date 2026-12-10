"""
kenforma.ui.dimension_place
===========================
What a Declare-dimension gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.dimension_emit` turns it into a
``part.named_face(...).dimension`` insertion. The viewport is an
editor for the file, so this is the payload, not a second model.

#839 wrote named-face ``.tolerance`` from a right-click. The leftover:
the kernel already records ``NamedFace.dimension`` on a handle, the
examples write it by hand, and the PMI dock only inspects.
"""

from __future__ import annotations

from dataclasses import dataclass


#: The nine D7 kinds, matching ``DimensionKind``.
KIND_NAMES: tuple[str, ...] = (
    'LINEAR',
    'DIAMETER',
    'DIAMETRAL',
    'RADIAL',
    'ANGULAR',
    'ORDINATE',
    'BASELINE',
    'CHAIN',
    'HOLE',
)

#: Size on one face — a cylinder, a hole callout, a through-section.
SINGLE_FACE_KINDS: frozenset[str] = frozenset({
    'DIAMETER',
    'DIAMETRAL',
    'RADIAL',
    'HOLE',
})

#: Location between two faces. ``ANGULAR`` is the same shape
#: (two rays) but uses an angle unit, so it is listed here too.
TWO_FACE_KINDS: frozenset[str] = frozenset({
    'LINEAR',
    'ORDINATE',
    'BASELINE',
    'CHAIN',
    'ANGULAR',
})

#: The bracket-style width the examples lead with. Written as a
#: bare number; emit multiplies by the file's length (or angle) unit.
DEFAULT_NOMINAL = 10.0

#: A right-angle default when the kind is ``ANGULAR``.
DEFAULT_ANGULAR = 90.0


def default_kind(surface: str = '') -> str:
    """The kind a surface usually wants.

    A cylinder or cone is a diametral size; everything else is a
    linear location. Unknown stays LINEAR — the form the examples
    lead with for a pair of planes.
    """
    label = (surface or '').strip().lower()
    if label in {'cylinder', 'cylindrical', 'cone', 'conical'}:
        return 'DIAMETRAL'
    return 'LINEAR'


def default_nominal(kind: str = 'LINEAR', *, radius_mm=None) -> float:
    """A starting number the form can show.

    A predicted cylinder radius fills a diametral / diameter /
    radial size. ``ANGULAR`` starts at 90. Everything else is 10.
    """
    name = (kind or 'LINEAR').strip().upper()
    if name == 'ANGULAR':
        return DEFAULT_ANGULAR
    try:
        radius = float(radius_mm) if radius_mm is not None else None
    except (TypeError, ValueError):
        radius = None
    if radius is not None and radius > 0.0:
        if name in {'DIAMETRAL', 'DIAMETER'}:
            return radius * 2.0
        if name == 'RADIAL':
            return radius
    return DEFAULT_NOMINAL


def suggest_to_face(face: str, others) -> str:
    """The opposite-looking sibling, else the first other face.

    ``Box.top`` prefers ``Box.bottom``. A missing opposite falls
    back to another face that shares the feature prefix, then to
    the first leftover name. Empty when there is no other face.
    """
    candidates = tuple(
        str(name).strip() for name in (others or ()) if str(name).strip())
    face = (face or '').strip()
    if not face or not candidates:
        return ''
    prefix, sep, suffix = face.rpartition('.')
    opposites = {
        'top': 'bottom', 'bottom': 'top',
        'left': 'right', 'right': 'left',
        'front': 'back', 'back': 'front',
    }
    if sep and suffix in opposites:
        want = f'{prefix}.{opposites[suffix]}'
        if want in candidates:
            return want
    if sep:
        siblings = tuple(
            name for name in candidates if name.startswith(f'{prefix}.'))
        if siblings:
            return siblings[0]
    return candidates[0]


@dataclass(frozen=True)
class DimensionPlacement:
    """A size or location the user asked to write on a named face."""

    face: str
    kind: str = 'LINEAR'
    nominal: float = DEFAULT_NOMINAL
    to: str = ''
    plus_minus: float | None = None
    basic: bool = False

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Declare dimension needs a named face.')
        object.__setattr__(self, 'face', face)

        name = _validate_kind(self.kind)
        object.__setattr__(self, 'kind', name)

        try:
            nominal = float(self.nominal)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                'Dimension nominal must be a positive number.'
            ) from exc
        if nominal <= 0.0:
            raise ValueError('Dimension nominal must be a positive number.')
        object.__setattr__(self, 'nominal', nominal)

        other = (self.to or '').strip()
        if name in SINGLE_FACE_KINDS:
            if other:
                raise ValueError(
                    f'{name} is a size on one face; do not pass to=.')
            object.__setattr__(self, 'to', '')
        else:
            if not other:
                raise ValueError(
                    f'{name} is a location between two faces; pass to=.')
            if other == face:
                raise ValueError(
                    f'{name} needs two different faces, got {face!r} twice.')
            object.__setattr__(self, 'to', other)

        band = _validate_plus_minus(self.plus_minus)
        basic = bool(self.basic)
        if basic and band is not None:
            raise ValueError(
                'A basic (theoretically exact) dimension cannot carry '
                'a plus-minus band.')
        object.__setattr__(self, 'plus_minus', band)
        object.__setattr__(self, 'basic', basic)

    @property
    def is_single_face(self) -> bool:
        return self.kind in SINGLE_FACE_KINDS

    @property
    def is_angular(self) -> bool:
        return self.kind == 'ANGULAR'

    @property
    def face_ids(self) -> tuple[str, ...]:
        if self.to:
            return (self.face, self.to)
        return (self.face,)

    @property
    def face_key(self) -> frozenset:
        return frozenset(self.face_ids)


def _validate_kind(name) -> str:
    text = str(name or '').strip().upper()
    if text not in KIND_NAMES:
        raise ValueError(
            'Kind must be one of the nine DimensionKind names.')
    return text


def _validate_plus_minus(value) -> float | None:
    if value is None or value == '':
        return None
    try:
        band = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            'Plus-minus must be a non-negative number.'
        ) from exc
    if band < 0.0:
        raise ValueError('Plus-minus must be a non-negative number.')
    return band
