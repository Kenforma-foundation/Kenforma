"""Reference geometry stored-param reconstruction helpers extracted from Part."""

from __future__ import annotations

from kenforma.part._part_models import (
    FeatureNode,
    ReferenceAxis,
    ReferencePlane,
    ReferencePoint,
)


class PartRefGeomIOMixin:
    """Reference geometry stored-param reconstruction helpers extracted from Part."""

    def _axis_from_stored_params(self, params):
        from kenforma.geometry.reference import axis_from_two_points

        construction = params.get('construction')
        if construction == 'loaded':
            from kenforma.geometry.reference import ReferenceGeometryError
            real = params.get('loaded_construction')
            if real and real not in ('loaded', None):
                try:
                    trial = dict(params)
                    trial['construction'] = real
                    return self._axis_from_stored_params(trial)
                except (ReferenceGeometryError, TypeError, ValueError, KeyError):
                    pass
            return (
                tuple(params.get('origin_si') or (0.0, 0.0, 0.0)),
                tuple(params.get('direction') or (0.0, 0.0, 1.0)),
            )
        if construction == 'two_points':
            return axis_from_two_points(params['p1_si'], params['p2_si'])
        if construction == 'cylinder':
            return self._resolve_cylinder_axis(params['face'])
        if construction == 'point_normal':
            from kenforma.geometry.reference import axis_from_point_and_normal
            _origin, normal = self._resolve_plane_normal(params['face'])
            return axis_from_point_and_normal(params['point_si'], normal)
        if construction == 'two_planes':
            o1, n1 = self._plane_origin_normal(
                params.get('plane_a'), method='Part.reference_axis')
            o2, n2 = self._plane_origin_normal(
                params.get('plane_b'), method='Part.reference_axis')
            from kenforma.geometry.reference import axis_from_two_planes
            return axis_from_two_planes(o1, n1, o2, n2)
        if construction == 'edge':
            direction, origin, _named = self._axis_placement(
                self.named_edge(params['edge']))
            return (origin or (0.0, 0.0, 0.0)), direction
        return (
            tuple(params.get('origin_si') or (0.0, 0.0, 0.0)),
            tuple(params.get('direction') or (0.0, 0.0, 1.0)),
        )

    def _point_from_stored_params(self, params):
        from kenforma.geometry.reference import ReferenceGeometryError

        construction = params.get('construction')
        if construction == 'loaded':
            real = params.get('loaded_construction')
            if real and real not in ('loaded', None):
                try:
                    trial = dict(params)
                    trial['construction'] = real
                    return self._point_from_stored_params(trial)
                except (ReferenceGeometryError, TypeError, ValueError, KeyError):
                    pass
            return tuple(params.get('point_si') or (0.0, 0.0, 0.0))
        if construction == 'face_centroid':
            from kenforma.geometry.face_frame import named_face_frame
            ident = params.get('face')
            frame = named_face_frame(self, ident)
            if frame is None:
                raise ReferenceGeometryError(
                    f'{ident!r} has no predicted centroid.',
                    code='parent_missing')
            return frame.point
        if construction == 'arc_centre':
            from kenforma.geometry.datum_plane import lift_point
            from kenforma.geometry.sketch_frame import sketch_plane_frame
            sketch_name = params.get('sketch')
            arc_name = params.get('arc')
            sketch, plane_obj = None, None
            for feature in getattr(self, '_features', ()) or ():
                if getattr(feature, 'kind', None) != 'sketch':
                    continue
                if feature.name != sketch_name:
                    continue
                sketch = (feature.params or {}).get('sketch')
                plane_obj = (feature.params or {}).get('plane_obj')
                break
            if sketch is None:
                raise ReferenceGeometryError(
                    f'arc {arc_name!r} sketch {sketch_name!r} is missing.',
                    code='parent_missing')
            arc = None
            for collection in ('_arcs', '_circles'):
                arc = (getattr(sketch, collection, None) or {}).get(arc_name)
                if arc is not None:
                    break
            center = getattr(arc, 'center', None)
            if center is None:
                raise ReferenceGeometryError(
                    f'arc {arc_name!r} has no centre.',
                    code='parent_missing')
            frame = sketch_plane_frame(plane_obj)
            if frame is None:
                raise ReferenceGeometryError(
                    'arc sits on a plane that has no frame.',
                    code='no_plane')
            return lift_point((center.x, center.y), frame)
        if construction == 'intersection':
            return self._intersect_reference(
                params.get('item_a'), params.get('item_b'))
        if construction == 'projection':
            from kenforma.geometry.reference import (
                project_point_to_axis, project_point_to_plane,
            )
            source = params.get('source')
            if isinstance(source, str):
                src = self._resolve_ref_point(
                    source, method='Part.reference_point', arg='projection')
            else:
                raw = params.get('source_si') or source
                src = tuple(float(c) for c in raw)
            onto = params.get('onto')
            try:
                origin, normal = self._plane_origin_normal(
                    onto, method='Part.reference_point')
                return project_point_to_plane(src, origin, normal)
            except (TypeError, ReferenceGeometryError, KeyError):
                origin, direction = self._resolve_ref_axis(
                    onto, method='Part.reference_point')
                return project_point_to_axis(src, origin, direction)
        if construction == 'edge_offset':
            from kenforma.geometry.reference import offset_along_axis
            direction, origin, _named = self._axis_placement(
                self.named_edge(params['edge']))
            return offset_along_axis(
                origin or (0.0, 0.0, 0.0), direction,
                float(params.get('distance_si') or 0.0))
        return tuple(params.get('point_si') or (0.0, 0.0, 0.0))

    def _csys_from_stored_params(self, params):
        from kenforma.geometry.reference import orthonormal_frame

        origin_ref = params.get('origin_ref')
        if isinstance(origin_ref, str):
            origin = self._resolve_ref_point(
                origin_ref, method='Part.coordinate_system', arg='origin')
        elif isinstance(origin_ref, (list, tuple)) and len(origin_ref) == 3:
            origin = tuple(float(c) for c in origin_ref)
        else:
            origin = tuple(float(c) for c in (
                params.get('origin_si') or (0.0, 0.0, 0.0)))

        def _dir(key, stored):
            ref = params.get(key)
            if not ref:
                return tuple(stored) if stored else None
            if isinstance(ref, (list, tuple)) and len(ref) == 3:
                return tuple(float(c) for c in ref)
            found = (getattr(self, '_datum_axes', {}) or {}).get(ref)
            if found is not None:
                return tuple(float(c) for c in found.direction)
            if ref in self._RESERVED_AXIS_NAMES:
                return {
                    'X': (1.0, 0.0, 0.0),
                    'Y': (0.0, 1.0, 0.0),
                    'Z': (0.0, 0.0, 1.0),
                }[ref]
            try:
                _origin, direction = self._resolve_ref_axis(
                    ref, method='Part.coordinate_system')
                return direction
            except (TypeError, ValueError, KeyError):
                return tuple(stored) if stored else None

        x = _dir('x_axis_ref', params.get('x_dir'))
        y = _dir('y_axis_ref', params.get('y_dir'))
        z = _dir('z_axis_ref', params.get('z_dir'))
        if x is None and y is None and z is None:
            return (
                origin,
                tuple(params.get('x_dir') or (1.0, 0.0, 0.0)),
                tuple(params.get('y_dir') or (0.0, 1.0, 0.0)),
                tuple(params.get('z_dir') or (0.0, 0.0, 1.0)),
            )
        return orthonormal_frame(origin, x_dir=x, y_dir=y, z_dir=z)

    def _restamp_pattern_axes(self) -> None:
        from kenforma.geometry.reference import ReferenceGeometryError

        updates = []
        for node in getattr(self, 'active_features', None) or ():
            if getattr(node, 'kind', None) != 'pattern_circular':
                continue
            if getattr(node, 'suppressed', False):
                continue
            params = dict(node.params or {})
            name = self._unwrap_axis_name(params.get('axis'))
            if not name or name in self._RESERVED_AXIS_NAMES:
                continue
            if 'axis_point' not in params and 'axis_dir' not in params:
                continue
            axis = (getattr(self, '_datum_axes', {}) or {}).get(name)
            if axis is None or not self._datum_is_usable(name, 'reference_axis'):
                raise ReferenceGeometryError(
                    f"pattern {node.name!r} axis {name!r} is suppressed, "
                    f"rolled back, or missing.",
                    code='stale_axis')
            new_point = [float(c) for c in axis.origin]
            new_dir = [float(c) for c in axis.direction]
            if (params.get('axis_point') != new_point
                    or params.get('axis_dir') != new_dir):
                params['axis_point'] = new_point
                params['axis_dir'] = new_dir
                updates.append((node, params))
        for node, params in updates:
            node.params = params

    def _user_pattern_axis(self, axis):
        """``(origin, direction)`` for a user ``ReferenceAxis``, else None.

        Principal X/Y/Z stay on the shipped ``axis`` string so a file
        that patterned about ``part.axis.Z`` does not grow new keys.
        """
        name = self._unwrap_axis_name(axis)
        if name is not None:
            found = (getattr(self, '_datum_axes', {}) or {}).get(name)
            if found is not None:
                axis = found
        if not isinstance(axis, ReferenceAxis):
            return None
        if axis.name in self._RESERVED_AXIS_NAMES:
            origin = tuple(float(c) for c in getattr(
                axis, 'origin', (0.0, 0.0, 0.0)))
            if origin == (0.0, 0.0, 0.0):
                return None
        self._require_usable_axis(axis, method='Part.pattern_circular')
        origin = tuple(float(c) for c in getattr(
            axis, 'origin', (0.0, 0.0, 0.0)))
        direction = tuple(float(c) for c in axis.direction)
        return origin, direction

    def _face_identifier(self, face) -> str:
        if hasattr(face, 'identifier'):
            return self.named_face(face.identifier).identifier
        return self.named_face(str(face)).identifier

    def _plane_origin_normal(self, plane, *, method: str):
        """``(origin, unit normal)`` from a ReferencePlane or planar face."""
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.reference import ReferenceGeometryError, unit
        from kenforma.geometry.sketch_frame import (
            placed_sketch_frame, sketch_plane_frame,
        )

        if isinstance(plane, str) and plane in (
                'XY_plane', 'XZ_plane', 'YZ_plane'):
            plane = getattr(self, plane)
        elif isinstance(plane, str) and plane in getattr(
                self, '_datum_planes', {}):
            plane = self._datum_planes[plane]
        if (isinstance(plane, str) or hasattr(plane, 'identifier')) and not (
                isinstance(plane, ReferencePlane)):
            ident = self._face_identifier(plane)
            frame = named_face_frame(self, ident)
            if frame is None or not getattr(frame, 'is_plane', False):
                raise ReferenceGeometryError(
                    f'{ident!r} is not a planar face.',
                    code='not_a_plane')
            return frame.point, unit(frame.normal, code='zero_normal')
        placed = placed_sketch_frame(plane) or sketch_plane_frame(plane)
        if placed is None:
            raise TypeError(
                f"{method} needs a ReferencePlane or a planar face, "
                f"got {type(plane).__name__}.")
        return placed.origin, unit(placed.normal, code='zero_normal')

    def _resolve_ref_point(self, value, *, method: str, arg: str):
        """SI triple from a Quantity triple, a ReferencePoint, or a name."""
        from kenforma.geometry.reference import ReferenceGeometryError

        if isinstance(value, ReferencePoint):
            found = (getattr(self, '_datum_points', {}) or {}).get(value.name)
            if found is not None:
                value = found
            if not self._datum_is_usable(value.name, 'reference_point'):
                raise ReferenceGeometryError(
                    f"{method}({arg}=...) cannot use reference point "
                    f"{value.name!r}: it is suppressed, rolled back, "
                    f"or missing.",
                    code='suppressed_point')
            return tuple(float(c) for c in value.point)
        if isinstance(value, str):
            found = (getattr(self, '_datum_points', {}) or {}).get(value)
            if found is None or not self._datum_is_usable(
                    value, 'reference_point'):
                raise ReferenceGeometryError(
                    f"{method}({arg}=...) has no reference point {value!r}.",
                    code='unknown_point')
            return tuple(float(c) for c in found.point)
        return self._point3(value, method=method, arg=arg)

    def _resolve_ref_axis(self, value, *, method: str):
        """``(origin, direction)`` from a ReferenceAxis, name, or edge."""
        if isinstance(value, str):
            name = self._unwrap_axis_name(value)
            found = (getattr(self, '_datum_axes', {}) or {}).get(name or value)
            if found is not None:
                value = found
            else:
                value = self.named_edge(value)
        if isinstance(value, ReferenceAxis):
            found = (getattr(self, '_datum_axes', {}) or {}).get(value.name)
            if found is not None:
                value = found
            self._require_usable_axis(value, method=method)
            return (
                tuple(float(c) for c in getattr(
                    value, 'origin', (0.0, 0.0, 0.0))),
                tuple(float(c) for c in value.direction),
            )
        direction, point, _named = self._axis_placement(value)
        return (point or (0.0, 0.0, 0.0)), direction

    def _register_reference_feature(self, name: str, kind: str, params: dict):
        from kenforma.geometry.reference import ReferenceGeometryError

        self._claim_geometry_name(name, ReferenceGeometryError)
        node = FeatureNode(name=name, kind=kind, params=params)
        return self._register_feature(node)
