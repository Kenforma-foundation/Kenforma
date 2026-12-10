"""
kenforma.ui.shell_place
=======================
What a Place-shell gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.shell_emit` turns it into a ``part.shell``
insertion. The viewport is an editor for the file, so this is
the payload, not a second model.

#814 wrote whole-face fillet / chamfer from a named-face
right-click. Edit shell already names the openings it leaves
put. A closed hollow is an empty openings list. Per-face
``face_thickness`` is ``((ident, magnitude, unit), …)``;
an empty tuple omits the keyword. A two-tuple uses the file unit.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ShellPlacement:
    """A shell the user asked to write.

    ``face`` is the first opening when the gesture named one.
    ``openings`` is the full list the dialog collected; empty is a
    closed hollow. ``face_thickness`` is the override rows.
    """

    face: str = ''
    thickness: float = 0.0
    name: str = ''          # blank → kernel auto-name
    openings: tuple = ()
    face_thickness: tuple = ()

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        object.__setattr__(self, 'face', face)
        named = []
        for item in self.openings or ():
            text = str(item or '').strip()
            if text and text not in named:
                named.append(text)
        if face and face not in named:
            named.insert(0, face)
        object.__setattr__(self, 'openings', tuple(named))
        rows = []
        seen = set()
        for row in self.face_thickness or ():
            if not row:
                continue
            ident = str(row[0] or '').strip()
            if not ident or ident in seen:
                continue
            try:
                mag = float(row[1])
            except (TypeError, ValueError, IndexError):
                continue
            if mag <= 0.0:
                continue
            seen.add(ident)
            unit = ''
            if len(row) >= 3 and row[2]:
                unit = str(row[2])
            rows.append((ident, mag, unit) if unit else (ident, mag))
        object.__setattr__(self, 'face_thickness', tuple(rows))
        try:
            thickness = float(self.thickness)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                'Shell needs a positive wall thickness.'
            ) from exc
        if thickness <= 0.0:
            raise ValueError(
                'Shell needs a positive wall thickness.')
        object.__setattr__(self, 'thickness', thickness)
