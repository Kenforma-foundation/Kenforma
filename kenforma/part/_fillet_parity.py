"""Refusal-message constants for SolidWorks-parity fillet and vertex chamfer.

``Part.fillet_full_round``, ``Part.fillet_faces``, and ``Part.chamfer_vertex``
are registered as ``@register_feature`` plugins in ``kenforma/features/``.
Refusal sentences here are exact; tests match them with ``re.escape``.
"""

from __future__ import annotations

NON_ADJACENT_FACES = (
    'Part.fillet_faces: the two face sets share no edge '
    '(non-adjacent faces).'
)

CENTER_NOT_BETWEEN = (
    'Part.fillet_full_round: the center face is not between f1 and f2.'
)

SIDES_NOT_PLANAR_PARALLEL = (
    'Part.fillet_full_round: f1 and f2 must be planar and parallel.'
)

RADIUS_TOO_LARGE = (
    'Part.fillet_faces: radius is too large for the selected faces.'
)

VERTEX_NOT_3_VALENT = (
    'Part.chamfer_vertex: the vertex is not 3-valent.'
)

NONPOSITIVE_DISTANCES = (
    'Part.chamfer_vertex: distances must be positive.'
)

DISTANCE_EXCEEDS_EDGE = (
    'Part.chamfer_vertex: a distance exceeds its edge length.'
)

CURVED_INCIDENT_EDGE = (
    'Part.chamfer_vertex: an incident edge is curved.'
)

CHAMFER_VOLUME_WRONG = (
    'Part.chamfer_vertex: the cut did not remove the tetrahedron volume.'
)
