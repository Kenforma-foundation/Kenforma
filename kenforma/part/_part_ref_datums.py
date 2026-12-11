"""Reference datum lifecycle and OCC axis/normal helpers extracted from Part."""

from __future__ import annotations

from kenforma.part._part_models import (
    CoordinateSystem,
    ReferenceAxis,
    ReferencePoint,
)


class PartRefDatumsMixin:
    """Reference datum lifecycle and OCC axis/normal helpers extracted from Part."""

    def _migrate_reference_geometry(self) -> None:
        """Fill missing save-format keys so a pre-2026-11 pickle loads."""
        data = self.__dict__
        data.setdefault('_datum_axes', {})
        data.setdefault('_datum_points', {})
        data.setdefault('_datum_csys', {})
        # Rebuild missing table entries from feature nodes so a pickle
        # that stored the tree but not the side tables still resolves.
        for node in data.get('_features') or ():
            kind = getattr(node, 'kind', None)
            params = getattr(node, 'params', None) or {}
            name = getattr(node, 'name', None)
            if not name:
                continue
            if kind == 'reference_axis' and name not in data['_datum_axes']:
                data['_datum_axes'][name] = ReferenceAxis(
                    name=name,
                    direction=tuple(params.get('direction') or (0.0, 0.0, 1.0)),
                    origin=tuple(params.get('origin_si') or (0.0, 0.0, 0.0)),
                    construction=params.get('construction'),
                )
            elif kind == 'reference_point' and name not in data['_datum_points']:
                data['_datum_points'][name] = ReferencePoint(
                    name=name,
                    point=tuple(params.get('point_si') or (0.0, 0.0, 0.0)),
                    construction=params.get('construction'),
                )
            elif kind == 'coordinate_system' and name not in data['_datum_csys']:
                data['_datum_csys'][name] = CoordinateSystem(
                    name=name,
                    origin=tuple(params.get('origin_si') or (0.0, 0.0, 0.0)),
                    x_dir=tuple(params.get('x_dir') or (1.0, 0.0, 0.0)),
                    y_dir=tuple(params.get('y_dir') or (0.0, 1.0, 0.0)),
                    z_dir=tuple(params.get('z_dir') or (0.0, 0.0, 1.0)),
                )

    def _unwrap_axis_name(self, axis):
        """``'Cyl'`` from a ``ReferenceAxis`` or ``\"ReferenceAxis('Cyl')\"``."""
        if isinstance(axis, ReferenceAxis):
            return axis.name
        if not isinstance(axis, str):
            return None
        text = axis.strip()
        if text.startswith('ReferenceAxis(') and text.endswith(')'):
            text = text[len('ReferenceAxis('):-1].strip().strip("'\"")
        if text.startswith('user:'):
            text = text[5:]
        return text

    def _datum_token(self, value):
        """Stable name/id for a datum, plane, or face argument."""
        if value is None:
            return None
        if isinstance(value, (ReferenceAxis, ReferencePoint, CoordinateSystem)):
            return value.name
        name = getattr(value, 'name', None)
        if name:
            return str(name)
        ident = getattr(value, 'identifier', None)
        if ident:
            return str(ident)
        if isinstance(value, str):
            return value
        if isinstance(value, (list, tuple)) and len(value) == 3:
            try:
                return [float(c) if not hasattr(c, 'to') else float(
                    self._to_si_length(c, _method='Part.reference_point',
                                      _arg_name='token'))
                        for c in value]
            except (TypeError, ValueError):
                return None
        return None

    def _pattern_axis_token(self, axis) -> str:
        """Save-form axis string. Every user axis is ``user:<name>``."""
        name = self._unwrap_axis_name(axis)
        if not name:
            name = str(axis)
        return f'user:{name}'

    def _replace_node_params(self, node, updates: dict) -> None:
        """Replace ``node.params`` keys via a copy (undo / hash stay put)."""
        current = dict(node.params or {})
        changed = False
        for key, value in updates.items():
            if current.get(key) != value:
                current[key] = value
                changed = True
        if changed:
            node.params = current

    def _assert_datum_deactivation_ok(
            self, feature, *, action: str, rollback_index=None) -> None:
        """Refuse suppress/delete/rollback that would stale an active pattern.

        Raises before any tree write, so there is no undo entry and the
        registry is unchanged.
        """
        from kenforma.geometry.reference import ReferenceGeometryError

        lost_axes = set()
        inactive_ids = set()
        if action == 'rollback':
            limit = rollback_index
            for i, node in enumerate(self._features):
                if limit is not None and i > limit:
                    inactive_ids.add(id(node))
                    if getattr(node, 'kind', None) == 'reference_axis':
                        lost_axes.add(node.name)
        elif feature is not None:
            inactive_ids.add(id(feature))
            if getattr(feature, 'kind', None) == 'reference_axis':
                lost_axes.add(feature.name)
            for axis_node in self._features:
                if getattr(axis_node, 'kind', None) != 'reference_axis':
                    continue
                if self._datum_depends_on(axis_node, feature):
                    lost_axes.add(axis_node.name)

        limit = (rollback_index if action == 'rollback'
                 else getattr(self, '_rollback_index', None))
        for i, node in enumerate(self._features):
            if id(node) in inactive_ids or getattr(node, 'suppressed', False):
                continue
            if limit is not None and i > limit:
                continue
            if getattr(node, 'kind', None) != 'pattern_circular':
                continue
            params = node.params or {}
            name = self._unwrap_axis_name(params.get('axis'))
            if not name or name in self._RESERVED_AXIS_NAMES:
                continue
            if 'axis_point' not in params and 'axis_dir' not in params:
                continue
            if name in lost_axes:
                raise ReferenceGeometryError(
                    f"pattern {node.name!r} axis {name!r} is suppressed, "
                    f"rolled back, or missing.",
                    code='stale_axis')

    def _datum_depends_on(self, datum_node, parent) -> bool:
        """True when ``datum_node`` is built from ``parent`` or its faces."""
        if parent is None:
            return False
        params = datum_node.params or {}
        parent_name = getattr(parent, 'name', None)
        if not parent_name:
            return False
        for key in ('face', 'edge', 'sketch', 'plane_a', 'plane_b'):
            ident = str(params.get(key) or '')
            if ident == parent_name or ident.startswith(parent_name + '.'):
                return True
        return False

    def _forget_reference_datum(self, node) -> None:
        name = getattr(node, 'name', None)
        kind = getattr(node, 'kind', None)
        if not name:
            return
        if kind == 'reference_axis':
            (getattr(self, '_datum_axes', {}) or {}).pop(name, None)
        elif kind == 'reference_point':
            (getattr(self, '_datum_points', {}) or {}).pop(name, None)
        elif kind == 'coordinate_system':
            (getattr(self, '_datum_csys', {}) or {}).pop(name, None)

    def _datum_node_is_active(self, name: str, kind: str) -> bool:
        """True when the datum node is not suppressed or rolled back."""
        for node in getattr(self, 'active_features', ()) or ():
            if node.name == name and node.kind == kind and not node.suppressed:
                return True
        return False

    def _datum_is_usable(self, name: str, kind: str) -> bool:
        """True when the named datum is active and in the live table."""
        if not self._datum_node_is_active(name, kind):
            return False
        if kind == 'reference_axis':
            return name in (getattr(self, '_datum_axes', {}) or {})
        if kind == 'reference_point':
            return name in (getattr(self, '_datum_points', {}) or {})
        if kind == 'coordinate_system':
            return name in (getattr(self, '_datum_csys', {}) or {})
        return True

    def _require_usable_axis(self, axis, *, method: str):
        from kenforma.geometry.reference import ReferenceGeometryError

        name = self._unwrap_axis_name(axis)
        if name is None:
            return
        if name in self._RESERVED_AXIS_NAMES:
            return
        if not self._datum_is_usable(name, 'reference_axis'):
            raise ReferenceGeometryError(
                f"{method} cannot use reference axis {name!r}: it is "
                f"suppressed, rolled back, or missing.",
                code='suppressed_axis')

    def _axis_from_occ_face(self, ident):
        """``(origin, direction, kind)`` from ``BRepAdaptor_Surface``, or None."""
        try:
            from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
            from OCC.Core.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
            from OCC.Core.TopAbs import TopAbs_REVERSED
        except ImportError:
            return None
        try:
            occ = self.named_face(ident)._matched_occ_face()
        except (AttributeError, KeyError, TypeError, ValueError):
            return None
        if occ is None:
            return None
        try:
            surf = BRepAdaptor_Surface(occ, True)
            kind = surf.GetType()
            if kind == GeomAbs_Cylinder:
                ax = surf.Cylinder().Axis()
            elif kind == GeomAbs_Plane:
                ax = surf.Plane().Axis()
            else:
                return None
            loc, direction = ax.Location(), ax.Direction()
            px, py, pz = float(loc.X()), float(loc.Y()), float(loc.Z())
            vec = (direction.X(), direction.Y(), direction.Z())
            if kind == GeomAbs_Plane:
                if occ.Orientation() == TopAbs_REVERSED:
                    vec = (-vec[0], -vec[1], -vec[2])
                try:
                    from OCC.Core.BRepGProp import brepgprop
                    from OCC.Core.GProp import GProp_GProps
                    gprops = GProp_GProps()
                    brepgprop.SurfaceProperties(occ, gprops)
                    if gprops.Mass() > 0.0:
                        com = gprops.CentreOfMass()
                        cx, cy, cz = float(com.X()), float(com.Y()), float(com.Z())
                        sd = (cx - px) * vec[0] + (cy - py) * vec[1] + (cz - pz) * vec[2]
                        px = cx - sd * vec[0]
                        py = cy - sd * vec[1]
                        pz = cz - sd * vec[2]
                except Exception:
                    pass
            origin = (px * 1e-3, py * 1e-3, pz * 1e-3)
            return origin, vec, 'cylinder' if kind == GeomAbs_Cylinder else 'plane'
        except (RuntimeError, TypeError, ValueError):
            return None

    def _resolve_cylinder_axis(self, ident):
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.reference import (
            ReferenceGeometryError, axis_from_point_and_normal,
        )

        frame = named_face_frame(self, ident)
        occ = self._axis_from_occ_face(ident)
        if occ is not None and occ[2] == 'cylinder':
            origin, direction = occ[0], occ[1]
            # BRepAdaptor cylinder sense is not stable across OCC
            # builds (a lateral of an XY extrude can come back as
            # −Z). Honour the tree-predicted sign so a user axis
            # never opposes FaceFrame, and a circular pattern about
            # that axis keeps the same rotation sense with or
            # without OCC.
            predicted = getattr(frame, 'axis', None) if frame is not None else None
            if predicted is not None:
                if (direction[0] * predicted[0]
                        + direction[1] * predicted[1]
                        + direction[2] * predicted[2]) < 0.0:
                    direction = (
                        -direction[0], -direction[1], -direction[2])
            return origin, direction
        if frame is None or not getattr(frame, 'is_cylinder', False):
            raise ReferenceGeometryError(
                f'{ident!r} is not a cylindrical face.',
                code='not_a_cylinder')
        return axis_from_point_and_normal(frame.point, frame.axis)

    def _resolve_plane_normal(self, ident):
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.reference import ReferenceGeometryError, unit

        occ = self._axis_from_occ_face(ident)
        if occ is not None and occ[2] == 'plane':
            return occ[0], unit(occ[1], code='zero_normal')
        frame = named_face_frame(self, ident)
        if frame is None or not getattr(frame, 'is_plane', False):
            raise ReferenceGeometryError(
                f'{ident!r} is not a planar face.',
                code='not_a_plane')
        return frame.point, unit(frame.normal, code='zero_normal')

    def _refresh_reference_geometry(self) -> None:
        """Re-resolve user datums from their construction; restamp patterns."""
        import warnings
        from kenforma.geometry.reference import ReferenceGeometryError

        live_axes, live_points, live_csys = {}, {}, {}
        # Publish into the live tables as each node resolves so a
        # later point or CSYS in this same walk sees the new axis
        # (no one-rebuild lag).
        self._datum_axes = live_axes
        self._datum_points = live_points
        self._datum_csys = live_csys
        reasons = {}
        for node in getattr(self, '_features', ()) or ():
            kind = getattr(node, 'kind', None)
            name = getattr(node, 'name', None)
            params = getattr(node, 'params', None) or {}
            if not name or kind not in (
                    'reference_axis', 'reference_point', 'coordinate_system'):
                continue
            if not self._datum_node_is_active(name, kind):
                continue
            try:
                if kind == 'reference_axis':
                    origin, direction = self._axis_from_stored_params(params)
                    self._replace_node_params(node, {
                        'origin_si': [float(c) for c in origin],
                        'direction': [float(c) for c in direction],
                    })
                    live_axes[name] = ReferenceAxis(
                        name=name, direction=direction, origin=origin,
                        construction=params.get('construction'))
                elif kind == 'reference_point':
                    point = self._point_from_stored_params(params)
                    self._replace_node_params(node, {
                        'point_si': [float(c) for c in point],
                    })
                    live_points[name] = ReferencePoint(
                        name=name, point=point,
                        construction=params.get('construction'))
                else:
                    origin, x, y, z = self._csys_from_stored_params(params)
                    self._replace_node_params(node, {
                        'origin_si': [float(c) for c in origin],
                        'x_dir': [float(c) for c in x],
                        'y_dir': [float(c) for c in y],
                        'z_dir': [float(c) for c in z],
                    })
                    live_csys[name] = CoordinateSystem(
                        name=name, origin=origin, x_dir=x, y_dir=y, z_dir=z)
            except ReferenceGeometryError as exc:
                reasons[name] = f'{exc.code}: {exc}'
            except (TypeError, ValueError, KeyError) as exc:
                reasons[name] = f'{type(exc).__name__}: {exc}'
        self._datum_drop_reasons = reasons
        for dropped, why in reasons.items():
            warnings.warn(
                f'reference geometry {dropped!r} was dropped ({why})',
                UserWarning,
                stacklevel=2,
            )
        self._restamp_pattern_axes()
