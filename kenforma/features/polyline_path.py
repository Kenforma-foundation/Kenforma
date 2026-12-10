"""
kenforma.features.polyline_path
===============================
Self-registering plugin for ``kind='polyline_path'`` (Monolith Burn-Down Wave 16).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def polyline_path(self, points, name: Optional[str] = None) -> 'FeatureNode':
    """A 3D polyline path for :meth:`sweep`. Not a solid.

    ``points`` is at least two ``(x, y, z)`` length Quantities.
    """
    from kenforma.geometry.sweep_path import (
        round_hash_float,
        validate_polyline,
    )
    from kenforma.part import FeatureNode

    feature_name = name or self._auto_name('Path')
    stored = []
    for index, point in enumerate(points):
        if len(point) != 3:
            raise TypeError(
                "Part.polyline_path(points=...) needs (x, y, z) "
                f"triples, got a point of length {len(point)}."
            )
        stored.append(tuple(
            round_hash_float(self._to_si_length(
                coord,
                _method='Part.polyline_path',
                _arg_name=f'points[{index}][{axis}]',
            ))
            for axis, coord in enumerate(point)
        ))
    validate_polyline(stored, name=feature_name)
    return self._register_feature(FeatureNode(
        name=feature_name,
        kind='polyline_path',
        params={'points_si': tuple(stored)},
    ))


def propagate_polyline_path(reg, node, part):
    """A 3D polyline is a sweep path, not a solid. No-op."""
    return None


POLYLINE_PATH_SPEC = register_feature(FeatureSpec(
    kind='polyline_path',
    part_method='polyline_path',
    part_builder=polyline_path,
    propagate=propagate_polyline_path,
    occ_eval=None,
    format_spec_shipped=False,
    modifies_faces=False,
))
