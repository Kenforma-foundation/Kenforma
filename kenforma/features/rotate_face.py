"""
kenforma.features.rotate_face
=============================
Self-registering plugin for ``kind='rotate_face'`` (Monolith Burn-Down Wave 6).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

import math
from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def rotate_face(
    self,
    faces,
    axis,
    angle,
    *,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Rotate named planar face(s) about an in-plane axis.

    ``axis`` is ``(origin, direction)`` — a world-XYZ point of
    length Quantities and a 3-vector — a straight named edge, or
    ``part.axis.X`` / ``Y`` / ``Z``. ``angle`` is an angle
    Quantity (right-hand about the axis). Adjacent walls must
    be perpendicular to the host; a draft or chamfer neighbour
    is refused. The face tilts and the square walls extend or
    trim to the new plane. A positive tilt that swings along
    the face normal adds material.

        part.rotate_face(
            'Boss.top',
            ((0 * mm, 0 * mm, 10 * mm), (1, 0, 0)),
            15 * degree, name='Tilt')

    A zero or ±90° angle, a bare float, or an unknown face is
    refused here. A non-planar face, an axis that is not in
    the face plane, a non-square neighbour, or a collapse is
    refused at export.
    """
    from kenforma.part import FeatureNode
    from kenforma.part.face_ops import (
        ANGLE_TOO_LARGE,
        ZERO_ANGLE,
        ZERO_AXIS,
        collect_face_ids,
    )

    label = name or 'RotateFace'
    angle_si = self._to_si_angle(
        angle, _method='Part.rotate_face', _arg_name='angle')
    if (angle_si is None
            or not math.isfinite(angle_si)
            or abs(angle_si) < 1e-12):
        raise ValueError(ZERO_ANGLE.format(name=label))
    if abs(angle_si) >= math.pi / 2.0:
        raise ValueError(ANGLE_TOO_LARGE.format(name=label))

    origin_si, direction = self._rotate_face_axis(axis, label=label)
    mag = math.sqrt(sum(c * c for c in direction))
    if mag == 0.0 or not math.isfinite(mag):
        raise ValueError(ZERO_AXIS.format(name=label))
    direction = tuple(c / mag for c in direction)

    ids = collect_face_ids(self, faces, method='rotate_face')
    feature_name = name or self._auto_name('RotateFace')
    node = FeatureNode(
        name=feature_name,
        kind='rotate_face',
        params={
            'faces': ids,
            'axis_origin_si': [float(c) for c in origin_si],
            'axis_dir': [float(c) for c in direction],
            'angle_si': float(angle_si),
        },
    )
    return self._register_feature(node)


def propagate_rotate_face(reg, node, part):
    """Rotate keeps host names; a later cut re-asserts them."""
    return list((node.params or {}).get('faces') or ())


ROTATE_FACE_SPEC = register_feature(FeatureSpec(
    kind='rotate_face',
    part_method='rotate_face',
    part_builder=rotate_face,
    propagate=propagate_rotate_face,
    occ_eval='kenforma.export._step.face_ops:build_rotate_face',
    format_spec_shipped=True,
    modifies_faces=True,
))
