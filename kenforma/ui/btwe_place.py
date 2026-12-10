"""
kenforma.ui.btwe_place
======================
What a Mark-as-between-A/B gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.btwe_emit` turns it into
``between_from`` / ``between_to`` keywords on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#983 wrote named-face ``between=True`` from a right-click
so the #980 ``↔`` note paints. The leftover: drawings
already paint the Y14.5 §3.3.19 **named extremities**
after the between symbol when ``between_from`` /
``between_to`` are set (#1017; ``↔ A/B``). #983 still
writes the bare ``↔`` flag. This row authors the
extremity pair — new keywords, not a redo of
``between=True`` alone. The pair implies
``between=True``. Both letters or neither; letters
normalise to A–Z; I, O, Q are reserved (they read as
1 and 0 — same grammar as a datum letter); the two
letters must be distinct. Declare dimension (#845)
still writes the size without the pair. The keywords
compose with the furniture the kind already uses —
including ``between=True``, ``places=N``,
``equally_spaced=True``, ``typical=True``,
``continuous_feature=True``, ``all_around=True``,
``all_over=True``, ``thru=True`` and ``chamfer=True``
— and are refused on a location stack or a hole
callout (``ORDINATE`` / ``BASELINE`` / ``CHAIN`` /
``ORIGIN`` / ``HOLE``).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BetweenExtremitiesPlacement:
    """A ↔ A/B pair the user asked to write on a named face."""

    face: str
    between_from: str = 'A'
    between_to: str = 'B'

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as between A/B needs a named face.')
        object.__setattr__(self, 'face', face)
        start = _validate_extremity(
            self.between_from, role='between_from')
        end = _validate_extremity(
            self.between_to, role='between_to')
        if start == end:
            raise ValueError(
                'A between note needs two distinct '
                'extremities — Y14.5 §3.3.19 letters '
                f'↔ A/B, not {start!r} twice.')
        object.__setattr__(self, 'between_from', start)
        object.__setattr__(self, 'between_to', end)

    @property
    def label(self) -> str:
        """↔ A/B — the suffix #1017 paints after the size."""
        return f'↔ {self.between_from}/{self.between_to}'


def _validate_extremity(letter, *, role: str) -> str:
    """Y14.5 §3.3.19 extremity letter. This chrome authors both."""
    if letter is None or (isinstance(letter, str) and not str(letter).strip()):
        raise ValueError(
            f'{role} must be a single letter — Y14.5 '
            f'§3.3.19 names the extremities after ↔; '
            f'pass between_from and between_to together.')
    if not isinstance(letter, str):
        raise ValueError(
            f'{role} must be a single letter — Y14.5 '
            f'§3.3.19 names the extremities after ↔, '
            f'got {type(letter).__name__}.')
    from kenforma.drawing.annotation.gdt import validate_datum_letter
    try:
        return validate_datum_letter(letter)
    except ValueError as exc:
        raise ValueError(
            f'{role} must be a single letter — Y14.5 '
            f'§3.3.19 names the extremities after ↔ '
            f'(I, O, Q reserved). {exc}'
        ) from exc
