"""
kenforma.features.offset_face
=============================
Self-registering plugin for ``kind='offset_face'`` (Monolith Burn-Down Wave 11).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

import math
from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def offset_face(
    self,
    faces,
    distance,
    *,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Offset named planar face(s) of the current solid.

    Positive ``distance`` is along the face normal (outward on
    a typical solid) and adds material. Negative removes it.

        part.offset_face('Boss.top', 2 * mm, name='Raise')
        part.offset_face(['Boss.top', 'Boss.bottom'], -1 * mm)

    A zero distance is refused here. A non-planar face is
    refused at export.
    """
    from kenforma.part import FeatureNode
    from kenforma.part.face_ops import (
        MIN_THICKNESS_SI,
        NONPOSITIVE_DISTANCE,
        TOO_SMALL_DISTANCE,
        collect_face_ids,
    )

    distance_si = self._to_si_length(
        distance, _method='Part.offset_face', _arg_name='distance')
    if (distance_si is None or not math.isfinite(distance_si)
            or float(distance_si) == 0.0):
        raise ValueError(NONPOSITIVE_DISTANCE)
    if abs(float(distance_si)) < MIN_THICKNESS_SI:
        raise ValueError(TOO_SMALL_DISTANCE)

    ids = collect_face_ids(self, faces, method='offset_face')
    feature_name = name or self._auto_name('Offset')
    node = FeatureNode(
        name=feature_name,
        kind='offset_face',
        params={
            'faces': ids,
            'distance_si': float(distance_si),
        },
    )
    return self._register_feature(node)


def propagate_offset_face(reg, node, part):
    """Offset keeps host names — the face moved, it was not replaced."""
    return None


OFFSET_FACE_SPEC = register_feature(FeatureSpec(
    kind='offset_face',
    part_method='offset_face',
    part_builder=offset_face,
    propagate=propagate_offset_face,
    occ_eval='kenforma.export._step.face_ops:build_offset_face',
    format_spec_shipped=True,
    modifies_faces=True,
))
