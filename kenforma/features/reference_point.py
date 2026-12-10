"""
kenforma.features.reference_point
=================================
Self-registering plugin for ``kind='reference_point'`` (Monolith Burn-Down Wave 13).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import ReferencePoint


def reference_point(
    self,
    *,
    arc=None,
    face=None,
    intersection=None,
    projection=None,
    offset=None,
    name: Optional[str] = None,
) -> 'ReferencePoint':
    """A feature-tree reference point (SW 2026 §23.7).

    Build from an arc or circle centre, a face centroid, an
    intersection, a projection, or an offset along an edge.
    """
    from kenforma.geometry.datum_plane import lift_point
    from kenforma.geometry.face_frame import named_face_frame
    from kenforma.geometry.reference import (
        ReferenceGeometryError,
        offset_along_axis,
        project_point_to_axis,
        project_point_to_plane,
    )
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.part import ReferencePoint

    point_name = name or self._auto_name('Point')
    chosen = [flag for flag in (arc, face, intersection, projection, offset)
              if flag is not None]
    if len(chosen) != 1:
        raise TypeError(
            "Part.reference_point needs exactly one of arc=, face=, "
            "intersection=, projection=, or offset=.")

    params: dict = {}
    if arc is not None:
        sketch, plane_obj = self._sketch_holding(arc)
        center = getattr(arc, 'center', None)
        if sketch is None or center is None:
            raise ReferenceGeometryError(
                'arc= needs a sketch arc or circle.',
                code='not_an_arc')
        frame = sketch_plane_frame(plane_obj)
        if frame is None:
            raise ReferenceGeometryError(
                'arc= sits on a plane that has no frame.',
                code='no_plane')
        point = lift_point((center.x, center.y), frame)
        params = {
            'construction': 'arc_centre',
            'arc': getattr(arc, 'name', None),
            'sketch': getattr(sketch, 'name', None),
        }
    elif face is not None:
        ident = self._face_identifier(face)
        frame = named_face_frame(self, ident)
        if frame is None:
            raise ReferenceGeometryError(
                f'{ident!r} has no predicted centroid.',
                code='no_centroid')
        point = frame.point
        params = {
            'construction': 'face_centroid',
            'face': ident,
        }
    elif intersection is not None:
        if not (isinstance(intersection, (list, tuple))
                and len(intersection) == 2):
            raise TypeError(
                "Part.reference_point(intersection=...) needs two "
                "axes or planes.")
        point = self._intersect_reference(*intersection)
        params = {
            'construction': 'intersection',
            'item_a': self._datum_token(intersection[0]),
            'item_b': self._datum_token(intersection[1]),
        }
    elif projection is not None:
        if not (isinstance(projection, (list, tuple))
                and len(projection) == 2):
            raise TypeError(
                "Part.reference_point(projection=...) needs "
                "(point, plane_or_axis).")
        source, onto = projection
        src = self._resolve_ref_point(
            source, method='Part.reference_point', arg='projection')
        try:
            origin, normal = self._plane_origin_normal(
                onto, method='Part.reference_point')
            point = project_point_to_plane(src, origin, normal)
        except (TypeError, ReferenceGeometryError):
            origin, direction = self._resolve_ref_axis(
                onto, method='Part.reference_point')
            point = project_point_to_axis(src, origin, direction)
        params = {
            'construction': 'projection',
            'source': self._datum_token(source),
            'source_si': list(src),
            'onto': self._datum_token(onto),
        }
    else:
        if not (isinstance(offset, (list, tuple)) and len(offset) >= 2):
            raise TypeError(
                "Part.reference_point(offset=...) needs "
                "(edge, distance).")
        edge, distance = offset[0], offset[1]
        direction, origin, _named = self._axis_placement(
            self.named_edge(edge) if isinstance(edge, str) else edge)
        dist_si = self._to_si_length(
            distance, _method='Part.reference_point', _arg_name='offset')
        point = offset_along_axis(
            origin or (0.0, 0.0, 0.0), direction, dist_si)
        params = {
            'construction': 'edge_offset',
            'edge': str(getattr(edge, 'identifier', edge)),
            'distance_si': float(dist_si),
        }

    params['point_si'] = [float(c) for c in point]
    self._register_reference_feature(point_name, 'reference_point', params)
    ref = ReferencePoint(
        name=point_name,
        point=tuple(float(c) for c in point),
        construction=params['construction'],
    )
    self._datum_points[point_name] = ref
    return ref


def propagate_reference_point(reg, node, part):
    """User reference geometry names no faces."""
    return None


def eval_reference_point(evaluator, node, params, current_solid):
    """Reference geometry leaves the evaluated solid unchanged."""
    return current_solid


REFERENCE_POINT_SPEC = register_feature(FeatureSpec(
    kind='reference_point',
    part_method='reference_point',
    part_builder=reference_point,
    propagate=propagate_reference_point,
    occ_eval='kenforma.features.reference_point:eval_reference_point',
    format_spec_shipped=False,
    modifies_faces=False,
))
