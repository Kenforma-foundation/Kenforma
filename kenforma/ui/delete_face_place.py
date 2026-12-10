"""
kenforma.ui.delete_face_place
=============================
What a Place-delete-face gesture asked for, as a plain record.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DeleteFacePlacement:
    """A delete-face the user asked to write on a named face."""

    face: str
    name: str = ''

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Place delete face needs a named face.')
        object.__setattr__(self, 'face', face)
