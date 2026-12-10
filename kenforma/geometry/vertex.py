"""Named vertices of a ``NamedFace``.

Identifier convention::

    <face_identifier>.vertex_<N>

``N`` is the position in the lexicographic XYZ order of the face's
distinct vertices (millimetres, rounded to
:data:`kenforma.geometry.face.EDGE_KEY_PLACES`). The same order the
evaluator uses when ``Part.chamfer_vertex`` names a corner.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from kenforma.geometry.face import NamedFace


@dataclass(frozen=True)
class NamedVertex:
    """A stable handle for one vertex of a named face."""

    identifier: str
    parent_face: Optional['NamedFace'] = None
    index: int = 0


def parse_vertex_identifier(identifier: str) -> Optional[tuple[str, int]]:
    """``(face_identifier, N)`` for ``<face>.vertex_<N>``, else ``None``."""
    if not isinstance(identifier, str) or not identifier:
        return None
    face, separator, index_text = identifier.rpartition('.vertex_')
    if not separator or not face or not index_text.isdigit():
        return None
    return face, int(index_text)


def is_vertex_identifier(identifier: str) -> bool:
    return parse_vertex_identifier(identifier) is not None
