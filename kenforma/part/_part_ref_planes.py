"""Curve-normal and wrapped-section plane helpers extracted from Part."""

from __future__ import annotations

from typing import Optional

from kenforma.part._part_models import FeatureNode, ReferencePlane


class PartRefPlanesMixin:
    """Curve-normal and wrapped-section plane helpers extracted from Part."""

    def plane_normal_to_curve(
        self,
        curve,
        at,
        *,
        name: Optional[str] = None,
    ) -> ReferencePlane:
        """Datum plane whose normal is the curve tangent at ``at``."""
        from kenforma.geometry.datum_plane import (
            PlaneConstructionError,
            arc_at,
            frame_normal_to_tangent,
            lift_point,
            lift_tangent,
            line_at,
            nearest_on_arc,
            nearest_on_segments,
            polyline_at,
        )
        from kenforma.geometry.sketch_frame import sketch_plane_frame

        plane_name = name or self._auto_name('Datum')
        self._claim_geometry_name(plane_name, PlaneConstructionError)
        sketch, plane_obj = self._sketch_holding(curve)
        frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
        if frame is None:
            raise PlaneConstructionError(
                'curve is not a line, polyline, or arc on a sketch plane.',
                code='curve_kind')

        mode, payload = self._curve_parameter(curve, at, 'curve')
        if hasattr(curve, '_points_si'):
            points = list(curve._points_si)
            if mode == 'point':
                t, distance = nearest_on_segments(points, payload, closed=True)
                if distance > 1e-9:
                    raise PlaneConstructionError(
                        'point is more than 1e-9 m off the curve.',
                        code='point_off_curve')
            else:
                t = payload
            point_xy, tangent_xy = polyline_at(points, t, closed=True)
        elif hasattr(curve, '_sweep_rad') and hasattr(curve, '_radius_si'):
            center = (float(curve._center._x_si), float(curve._center._y_si))
            if mode == 'point':
                t, distance = nearest_on_arc(
                    center, curve._radius_si, curve.start_angle,
                    curve.sweep_angle, payload)
                if distance > 1e-9:
                    raise PlaneConstructionError(
                        'point is more than 1e-9 m off the curve.',
                        code='point_off_curve')
            else:
                t = payload
            point_xy, tangent_xy = arc_at(
                center, curve._radius_si, curve.start_angle,
                curve.sweep_angle, t)
        elif hasattr(curve, '_start') and hasattr(curve, '_end'):
            start = (float(curve._start._x_si), float(curve._start._y_si))
            end = (float(curve._end._x_si), float(curve._end._y_si))
            if mode == 'point':
                t, distance = nearest_on_segments(
                    (start, end), payload, closed=False)
                if distance > 1e-9:
                    raise PlaneConstructionError(
                        'point is more than 1e-9 m off the curve.',
                        code='point_off_curve')
            else:
                t = payload
            located, tangent_xy = line_at(start, end, t)
            point_xy = (located[0], located[1])
        else:
            raise PlaneConstructionError(
                'curve is not a line, polyline, or arc.',
                code='curve_kind')

        origin = lift_point(point_xy, frame)
        tangent = lift_tangent(tangent_xy, frame)
        placed = frame_normal_to_tangent(origin, tangent)
        return self._store_datum(placed, 'normal_to_curve', plane_name)

    def _sketch_samples(self, sketch) -> list:
        samples = []
        for polyline in (getattr(sketch, '_polylines', None) or {}).values():
            samples.extend(list(getattr(polyline, '_points_si', None) or ()))
        for line in (getattr(sketch, '_lines', None) or {}).values():
            samples.append((float(line._start._x_si), float(line._start._y_si)))
            samples.append((float(line._end._x_si), float(line._end._y_si)))
        return samples

    def wrap_section(
        self,
        sketch,
        *,
        radius=None,
        axis=None,
        origin=None,
        carrier=None,
        name: Optional[str] = None,
    ):
        """Wrap ``sketch`` onto a cylinder or a cone. No section-type argument."""
        import math

        from kenforma.geometry.datum_plane import (
            angle0_basis, closest_point_on_axis, distance_to_axis,
        )
        from kenforma.geometry.wrap_sketch import (
            WrapSketchError,
            WrappedSection,
            cone_radius,
            read_carrier,
        )

        section_name = name or self._auto_name('Wrap')
        self._claim_geometry_name(section_name, WrapSketchError)
        sk = self._resolve_sketch(sketch)
        if sk is None:
            raise TypeError(
                "Part.wrap_section(sketch=...) needs a Sketch or a sketch "
                f"function, got {type(sketch).__name__}.")
        self.refuse_spline_on_wrap(sk)

        surface = 'cylinder'
        half_angle = None
        axis_raw = (0.0, 0.0, 1.0)
        anchor = (0.0, 0.0, 0.0)
        apex = None
        carrier_axis = None
        carrier_radius = None
        carrier_id = None
        if isinstance(carrier, str):
            carrier_id = carrier
        elif hasattr(carrier, 'identifier'):
            carrier_id = carrier.identifier
        elif isinstance(carrier, dict):
            carrier_id = carrier.get('carrier')

        if carrier is not None:
            info = read_carrier(carrier, self)
            surface = info['surface']
            axis_raw = info['axis']
            anchor = info['point']
            apex = info['apex']
            half_angle = info['half_angle']
            carrier_axis = info['axis']
            carrier_radius = info['radius']

        if axis is None:
            _u0, _v0, axis_vec = angle0_basis(axis_raw)
        else:
            direction, _point, _named = self._axis_placement(axis)
            _u0, _v0, axis_vec = angle0_basis(direction)
            if carrier_axis is not None:
                _cu, _cv, carrier_vec = angle0_basis(carrier_axis)
                if 1.0 - sum(a * b for a, b in zip(axis_vec, carrier_vec)) > 1e-9:
                    raise WrapSketchError(
                        'axis does not match the carrier axis.',
                        code='axis_disagrees')

        if origin is None:
            origin_si = closest_point_on_axis(anchor, axis_vec)
        else:
            origin_si = self._point3(
                origin, method='Part.wrap_section', arg='origin')
            if distance_to_axis(origin_si, anchor, axis_vec) > 1e-9:
                raise WrapSketchError(
                    'origin is more than 1e-9 m off the axis.',
                    code='point_off_axis')

        if radius is not None:
            radius_m = self._to_si_length(
                radius, _method='Part.wrap_section', _arg_name='radius')
        elif surface == 'cylinder' and carrier_radius is not None:
            radius_m = float(carrier_radius)
        elif surface == 'cone' and apex is not None and half_angle is not None:
            along = sum((origin_si[i] - apex[i]) * axis_vec[i] for i in range(3))
            radius_m = along * math.tan(float(half_angle))
        else:
            raise TypeError(
                "Part.wrap_section(radius=...) needs a length Quantity.")

        if radius_m <= 0.0:
            code = 'cone_radius_collapsed' if surface == 'cone' else 'non_positive_radius'
            raise WrapSketchError(
                'wrap radius must be positive.', code=code)

        if surface == 'cone' and half_angle is not None:
            for s_coord, z_coord in self._sketch_samples(sk):
                if cone_radius(radius_m, half_angle, z_coord) <= 0.0:
                    raise WrapSketchError(
                        'cone radius collapsed at a vertex.',
                        code='cone_radius_collapsed')

        section = WrappedSection(
            name=section_name,
            sketch_name=sk.name,
            surface=surface,
            radius=float(radius_m),
            half_angle=None if half_angle is None else float(half_angle),
            axis=axis_vec,
            origin=origin_si,
            carrier=carrier_id,
        )
        node = FeatureNode(
            name=section_name,
            kind='wrapped_section',
            params={
                'sketch': sk.name,
                'surface': section.surface,
                'radius': section.radius,
                'half_angle': section.half_angle,
                'axis': section.axis,
                'origin': section.origin,
                'carrier': section.carrier,
            },
        )
        self._register_feature(node)
        return section

    def _loft_section(self, ref, *, index: int):
        """``('wrapped', section)`` or ``('planar', sketch)``."""
        from kenforma.geometry.wrap_sketch import (
            WrapLoftError, profile_kind_refusal, profile_vertices,
        )

        wrapped = self._lookup_wrapped(ref)
        if wrapped is not None:
            sketch_node = self._feature_index.get(wrapped.sketch_name)
            sketch = None
            if sketch_node is not None and sketch_node.kind == 'sketch':
                sketch = (sketch_node.params or {}).get('sketch')
            # A curve-only source still fails here, before profile_kind.
            self._require_profile(
                sketch, _method='Part.loft', _arg_name=f'sketches[{index}]')
            if profile_vertices(sketch) is None:
                raise WrapLoftError(
                    profile_kind_refusal(
                        getattr(self, '_loft_feature_name', 'Loft'),
                        wrapped.sketch_name),
                    code='profile_kind')
            return 'wrapped', wrapped, sketch
        sketch = self._require_profile(
            self._resolve_sketch(ref),
            _method='Part.loft',
            _arg_name=f'sketches[{index}]',
        )
        if sketch is None:
            raise TypeError(
                f"Part.loft(sketches[{index}]=...) needs a Sketch or a "
                f"sketch function, got {type(ref).__name__}.")
        return 'planar', None, sketch

    def _check_wrapped_loft(self, feature_name: str, resolved) -> None:
        """Vertex count and world winding, only when a section is wrapped."""
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.geometry.wrap_sketch import (
            WrapLoftError,
            lift_planar,
            profile_vertices,
            vertex_count_refusal,
            winding_refusal,
            windings_oppose,
            world_points_of_section,
        )

        worlds = []
        labels = []
        counts = []
        for kind, section, sketch in resolved:
            uv = profile_vertices(sketch)
            count = 0 if uv is None else len(uv)
            if kind == 'wrapped':
                worlds.append(world_points_of_section(section, sketch))
                labels.append(section.sketch_name)
            else:
                if uv is None:
                    worlds.append(None)
                else:
                    plane_obj = None
                    for feature in self._features:
                        if (feature.kind == 'sketch'
                                and (feature.params or {}).get('sketch') is sketch):
                            plane_obj = (feature.params or {}).get('plane_obj')
                            break
                    frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
                    worlds.append(None if frame is None else lift_planar(frame, uv))
                labels.append(sketch.name)
            counts.append(count)
        for index in range(len(counts) - 1):
            if counts[index] != counts[index + 1]:
                raise WrapLoftError(
                    vertex_count_refusal(
                        feature_name, counts[index], counts[index + 1],
                        labels[index], labels[index + 1]),
                    code='vertex_count')
        for index in range(len(worlds) - 1):
            left, right = worlds[index], worlds[index + 1]
            if not left or not right:
                continue
            if windings_oppose(left, right):
                raise WrapLoftError(
                    winding_refusal(
                        feature_name, labels[index], labels[index + 1]),
                    code='winding')
