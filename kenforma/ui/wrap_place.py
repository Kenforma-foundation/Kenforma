"""
kenforma.ui.wrap_place
======================
What a Place-wrap gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.wrap_emit` turns it into a ``part.wrap``
insertion. The viewport is an editor for the file, so this is
the payload, not a second model.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from kenforma.part.wrap import normalize_wrap_mode
from kenforma.ui._numeric_text import normalize_numeric_text


NOT_CYLINDRICAL_FACE = 'Wrap needs a cylindrical face'


def parse_wrap_depth(text) -> Optional[float]:
    """A finite wrap depth from a typed field, or None."""
    if text is None or isinstance(text, bool):
        return None
    if isinstance(text, (int, float)):
        value = float(text)
        return value if math.isfinite(value) else None
    raw = normalize_numeric_text(text)
    if not raw:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(value):
        return None
    return value


@dataclass(frozen=True)
class WrapPlacement:
    """A wrap the user asked to write on a closed sketch and a face."""

    sketch_lineno: int
    sketch_name: str
    face: str
    depth: float
    mode: str = 'emboss'
    name: str = ''

    def __post_init__(self) -> None:
        if int(self.sketch_lineno or 0) < 1:
            raise ValueError(
                'Place wrap needs a sketch.')
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Place wrap needs a named cylindrical face.')
        if isinstance(self.depth, str):
            parsed = parse_wrap_depth(self.depth)
            if parsed is None:
                raise ValueError('Wrap needs a depth.')
            depth = parsed
        else:
            try:
                depth = float(self.depth)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    'Wrap needs a depth.'
                ) from exc
        object.__setattr__(self, 'depth', depth)
        object.__setattr__(self, 'face', face)
        object.__setattr__(
            self, 'mode', normalize_wrap_mode(self.mode))
        object.__setattr__(self, 'name', (self.name or '').strip())
        object.__setattr__(
            self, 'sketch_name', (self.sketch_name or '').strip())


def face_is_cylindrical(part, face: str) -> bool:
    """True when ``face`` is a predicted cylinder on ``part``."""
    identifier = (face or '').strip()
    if not identifier or part is None:
        return False
    from kenforma.geometry.face_frame import named_face_frame
    from kenforma.geometry.registry import FaceNotActiveError

    try:
        frame = named_face_frame(part, identifier)
    except (FaceNotActiveError, KeyError, TypeError, ValueError):
        return False
    return bool(frame is not None and getattr(frame, 'is_cylinder', False))
