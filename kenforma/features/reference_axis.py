"""
kenforma.features.reference_axis
================================
Self-registering plugin for ``kind='reference_axis'`` (Monolith Burn-Down Wave 13).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import ReferenceAxis


def reference_axis(
    self,
    *,
    points=None,
    edge=None,
    planes=None,
    face=None,
    point=None,
    name: Optional[str] = None,
) -> 'ReferenceAxis':
    """A feature-tree reference axis (SW 2026 §23.7).

    Build from two points, a straight named edge, two planes, a
    cylindrical face, or a point plus a planar-face normal. The
    axis is a suppressible feature and is written into the save
    format. ``pattern_circular`` and ``plane_through_axis`` accept
    the returned :class:`ReferenceAxis`.
    """
    from kenforma.geometry.reference import (
        axis_from_point_and_normal,
        axis_from_two_planes,
        axis_from_two_points,
    )
    from kenforma.part import ReferenceAxis

    axis_name = name or self._auto_name('Axis')
    chosen = [flag for flag in (points, edge, planes, face)
              if flag is not None]
    if point is not None and face is None:
        raise TypeError(
            "Part.reference_axis(point=...) needs face= for the "
            "face-normal construction.")
    if point is not None:
        chosen = [c for c in chosen if c is not face] + [face]
    if len(chosen) != 1:
        raise TypeError(
            "Part.reference_axis needs exactly one of points=, "
            "edge=, planes=, face=, or point= plus face=.")

    params: dict = {}
    if points is not None:
        if not (isinstance(points, (list, tuple)) and len(points) == 2):
            raise TypeError(
                "Part.reference_axis(points=...) needs two points.")
        p1 = self._point3(
            points[0], method='Part.reference_axis', arg='points')
        p2 = self._point3(
            points[1], method='Part.reference_axis', arg='points')
        origin, direction = axis_from_two_points(p1, p2)
        params = {
            'construction': 'two_points',
            'p1_si': list(p1),
            'p2_si': list(p2),
        }
    elif edge is not None:
        direction, origin, _named = self._axis_placement(
            self.named_edge(edge) if isinstance(edge, str) else edge)
        if origin is None:
            origin = (0.0, 0.0, 0.0)
        handle = getattr(edge, 'identifier', edge)
        params = {
            'construction': 'edge',
            'edge': str(handle),
        }
    elif planes is not None:
        if not (isinstance(planes, (list, tuple)) and len(planes) == 2):
            raise TypeError(
                "Part.reference_axis(planes=...) needs two planes.")
        o1, n1 = self._plane_origin_normal(
            planes[0], method='Part.reference_axis')
        o2, n2 = self._plane_origin_normal(
            planes[1], method='Part.reference_axis')
        origin, direction = axis_from_two_planes(o1, n1, o2, n2)
        params = {
            'construction': 'two_planes',
            'plane_a': str(getattr(planes[0], 'name',
                                   getattr(planes[0], 'identifier',
                                           planes[0]))),
            'plane_b': str(getattr(planes[1], 'name',
                                   getattr(planes[1], 'identifier',
                                           planes[1]))),
        }
    elif point is not None:
        ident = self._face_identifier(face)
        _origin, normal = self._resolve_plane_normal(ident)
        origin_pt = self._point3(
            point, method='Part.reference_axis', arg='point')
        origin, direction = axis_from_point_and_normal(
            origin_pt, normal)
        params = {
            'construction': 'point_normal',
            'point_si': list(origin_pt),
            'face': ident,
        }
    else:
        ident = self._face_identifier(face)
        origin, direction = self._resolve_cylinder_axis(ident)
        params = {
            'construction': 'cylinder',
            'face': ident,
        }

    params['origin_si'] = [float(c) for c in origin]
    params['direction'] = [float(c) for c in direction]
    self._register_reference_feature(axis_name, 'reference_axis', params)
    axis = ReferenceAxis(
        name=axis_name,
        direction=tuple(float(c) for c in direction),
        origin=tuple(float(c) for c in origin),
        construction=params['construction'],
    )
    self._datum_axes[axis_name] = axis
    return axis


def propagate_reference_axis(reg, node, part):
    """User reference geometry names no faces."""
    return None


def eval_reference_axis(evaluator, node, params, current_solid):
    """Reference geometry leaves the evaluated solid unchanged."""
    return current_solid


REFERENCE_AXIS_SPEC = register_feature(FeatureSpec(
    kind='reference_axis',
    part_method='reference_axis',
    part_builder=reference_axis,
    propagate=propagate_reference_axis,
    occ_eval='kenforma.features.reference_axis:eval_reference_axis',
    format_spec_shipped=False,
    modifies_faces=False,
))
