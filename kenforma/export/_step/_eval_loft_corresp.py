"""Loft section correspondence and vertex-alignment mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError


class EvalLoftCorrespMixin:
    @staticmethod
    def _offset_open_xy(pts, dist):
        """Left-hand mitred offset of an open 2-D polyline.

        Interior vertices use the mitre length ``dist / cos(θ/2)``
        along the unit bisector so the wall stays thickness ``|dist|``.
        A corner sharper than a 10× mitre (or a fold-back) returns
        ``None`` so the caller can refuse.
        """
        import math

        if len(pts) < 2:
            return None

        def _unit(dx, dy):
            length = math.hypot(dx, dy)
            if length <= 1e-15:
                return None
            return (dx / length, dy / length)

        def _left(tx, ty):
            return (-ty, tx)

        out = []
        last = len(pts) - 1
        for index, point in enumerate(pts):
            if index == 0:
                tang = _unit(pts[1][0] - point[0], pts[1][1] - point[1])
                if tang is None:
                    return None
                nx, ny = _left(*tang)
                out.append((point[0] + nx * dist, point[1] + ny * dist))
                continue
            if index == last:
                tang = _unit(
                    point[0] - pts[index - 1][0],
                    point[1] - pts[index - 1][1],
                )
                if tang is None:
                    return None
                nx, ny = _left(*tang)
                out.append((point[0] + nx * dist, point[1] + ny * dist))
                continue
            t1 = _unit(
                point[0] - pts[index - 1][0],
                point[1] - pts[index - 1][1],
            )
            t2 = _unit(
                pts[index + 1][0] - point[0],
                pts[index + 1][1] - point[1],
            )
            if t1 is None or t2 is None:
                return None
            n1 = _left(*t1)
            n2 = _left(*t2)
            denom = 1.0 + n1[0] * n2[0] + n1[1] * n2[1]
            nx = n1[0] + n2[0]
            ny = n1[1] + n2[1]
            if abs(denom) <= 1e-6:
                return None
            if math.hypot(nx, ny) / abs(denom) > 10.0:
                return None
            out.append((
                point[0] + nx / denom * dist,
                point[1] + ny / denom * dist,
            ))
        return out

    def _open_wire(self, sk, plane_obj, node, *, role: str):
        """Open OCC wire for a loft guide or sweep spine, in mm.

        Accepts a single line, an open chain of lines, a polyline
        (used without forcing Close), a single arc, or an open mix
        of lines and arcs (straight legs + circular elbows). A
        circle or an empty sketch is refused — those are sections,
        not paths.
        """
        from kenforma.export._step.evaluator import _chain_mixed_open_edges
        from kenforma.export._step.evaluator import _chain_lines_into_open_path
        from OCC.Core.gp import gp_Pnt
        from OCC.Core.GC import GC_MakeArcOfCircle
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
            BRepBuilderAPI_MakePolygon,
        )

        from kenforma.geometry.sweep_path import _construction_entity_ids

        label = getattr(sk, 'name', '?')
        skip = _construction_entity_ids(sk)
        circles = [
            c for c in (getattr(sk, '_circles', {}) or {}).values()
            if id(c) not in skip
        ]
        ellipses = [
            e for e in (getattr(sk, '_ellipses', {}) or {}).values()
            if id(e) not in skip
        ]
        if circles or ellipses:
            offender = (circles or ellipses)[0]
            ent_name = (
                getattr(offender, 'name', None)
                or getattr(offender, '_name', None)
                or type(offender).__name__
            )
            raise FeatureBuildError(
                f"'{node.name}': sketch {label!r} contains closed circle "
                f"or ellipse {ent_name!r}; a {role} is an open curve, "
                "not a section."
            )
        arcs = [
            arc for arc in (getattr(sk, '_arcs', {}) or {}).values()
            if id(arc) not in skip
        ]
        polylines = [
            poly for poly in (getattr(sk, '_polylines', {}) or {}).values()
            if id(poly) not in skip
        ]
        lines = [
            ln for ln in (getattr(sk, '_lines', {}) or {}).values()
            if id(ln) not in skip
        ]

        if len(arcs) == 1 and not polylines and not lines:
            arc = arcs[0]
            start = arc.start_point
            mid = arc.point_at(0.5)
            end = arc.end_point
            p1 = self._project_to_3d(plane_obj, float(start.x), float(start.y))
            p2 = self._project_to_3d(plane_obj, float(mid.x), float(mid.y))
            p3 = self._project_to_3d(plane_obj, float(end.x), float(end.y))
            try:
                maker = GC_MakeArcOfCircle(
                    gp_Pnt(*p1), gp_Pnt(*p2), gp_Pnt(*p3))
                if not maker.IsDone():
                    raise RuntimeError('GC_MakeArcOfCircle was not done')
                edge = BRepBuilderAPI_MakeEdge(maker.Value())
                if not edge.IsDone():
                    raise RuntimeError('BRepBuilderAPI_MakeEdge (arc) failed')
                wire = BRepBuilderAPI_MakeWire(edge.Edge())
                if not wire.IsDone():
                    raise RuntimeError('BRepBuilderAPI_MakeWire (arc) failed')
                return wire.Wire()
            except FeatureBuildError:
                raise
            except Exception as exc:
                raise FeatureBuildError(
                    f"'{node.name}': {role} {label!r} arc could not "
                    f"be built ({type(exc).__name__}: {exc})."
                ) from exc

        if polylines and not arcs:
            pts = list(polylines[0].points_si)
            if len(pts) < 2:
                raise FeatureBuildError(
                    f"'{node.name}': {role} {label!r} polyline has "
                    "fewer than two points, so there is no path."
                )
            poly = BRepBuilderAPI_MakePolygon()
            for x2, y2 in pts:
                wx, wy, wz = self._project_to_3d(
                    plane_obj, float(x2), float(y2))
                poly.Add(gp_Pnt(wx, wy, wz))
            if not poly.IsDone():
                raise FeatureBuildError(
                    f"'{node.name}': {role} {label!r} polyline could "
                    "not be built."
                )
            return poly.Wire()

        if lines and not arcs:
            ordered = _chain_lines_into_open_path(lines)
            if ordered is None:
                raise FeatureBuildError(
                    f"'{node.name}': {role} {label!r} lines do not "
                    "form a single open path. A closed loop is a "
                    f"section, not a {role}."
                )
            poly = BRepBuilderAPI_MakePolygon()
            for sk_pt in ordered:
                wx, wy, wz = self._project_to_3d(
                    plane_obj, float(sk_pt.x), float(sk_pt.y))
                poly.Add(gp_Pnt(wx, wy, wz))
            if not poly.IsDone():
                raise FeatureBuildError(
                    f"'{node.name}': {role} {label!r} line path "
                    "could not be built."
                )
            return poly.Wire()

        if lines and arcs and not polylines:
            mixed = []
            for ln in lines:
                p0 = self._project_to_3d(
                    plane_obj, float(ln.start.x), float(ln.start.y))
                p1 = self._project_to_3d(
                    plane_obj, float(ln.end.x), float(ln.end.y))
                mixed.append((p0, p1, ('line', p0, p1)))
            for arc in arcs:
                start = arc.start_point
                mid = arc.point_at(0.5)
                end = arc.end_point
                p0 = self._project_to_3d(
                    plane_obj, float(start.x), float(start.y))
                p_mid = self._project_to_3d(
                    plane_obj, float(mid.x), float(mid.y))
                p1 = self._project_to_3d(
                    plane_obj, float(end.x), float(end.y))
                mixed.append((p0, p1, ('arc', p0, p_mid, p1)))
            ordered = _chain_mixed_open_edges(mixed)
            if ordered is None:
                raise FeatureBuildError(
                    f"'{node.name}': {role} {label!r} lines and "
                    "arcs do not form a single open path. A "
                    f"closed loop is a section, not a {role}."
                )
            try:
                wire = BRepBuilderAPI_MakeWire()
                for _p0, _p1, payload in ordered:
                    kind = payload[0]
                    if kind == 'line':
                        _, a, b = payload
                        edge = BRepBuilderAPI_MakeEdge(
                            gp_Pnt(*a), gp_Pnt(*b))
                    else:
                        _, a, mid, b = payload
                        maker = GC_MakeArcOfCircle(
                            gp_Pnt(*a), gp_Pnt(*mid), gp_Pnt(*b))
                        if not maker.IsDone():
                            raise RuntimeError(
                                'GC_MakeArcOfCircle was not done')
                        edge = BRepBuilderAPI_MakeEdge(maker.Value())
                    if not edge.IsDone():
                        raise RuntimeError(
                            'BRepBuilderAPI_MakeEdge (mixed) failed')
                    wire.Add(edge.Edge())
                if not wire.IsDone():
                    raise RuntimeError(
                        'BRepBuilderAPI_MakeWire (mixed) failed')
                return wire.Wire()
            except FeatureBuildError:
                raise
            except Exception as exc:
                raise FeatureBuildError(
                    f"'{node.name}': {role} {label!r} mixed "
                    "line+arc path could not be built "
                    f"({type(exc).__name__}: {exc})."
                ) from exc

        present = sorted(
            attr[1:] for attr in ('_polylines', '_circles', '_ellipses',
                                  '_lines', '_arcs', '_conics',
                                  '_parabolas', '_curves')
            if getattr(sk, attr, None)
        )
        raise FeatureBuildError(
            f"'{node.name}': sketch {label!r} has no {role} this "
            "exporter can build: it holds "
            f"{', '.join(present) if present else 'no entities'}, "
            "and only a line, an open line chain, a polyline, "
            "an arc, or an open mix of lines and arcs is "
            "supported."
        )

    def _loft_wire(self, sk, plane_obj, node):
        """Outer wire of a loft section, in mm.

        Reuses :meth:`_sketch_to_face` so the profiles a loft accepts
        are exactly the profiles an extrude already builds. A ring
        (two concentric circles) is refused: ThruSections of the
        outer wire alone would be a solid disc, and naming
        ``.lateral_inner`` for a face that is not there is the
        defect this file exists to stop.
        """
        circles = list(getattr(sk, '_circles', {}).values())
        if len(circles) > 1:
            raise FeatureBuildError(
                f"'{node.name}': sketch {getattr(sk, 'name', '?')!r} "
                f"has {len(circles)} circles; a loft of a ring (or of "
                "two disjoint discs) is not in this slice. Use one "
                "closed profile per section."
            )
        try:
            face = self._sketch_to_face(sk, plane_obj, node)
        except FeatureBuildError:
            raise
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}': sketch {getattr(sk, 'name', '?')!r} "
                f"has no profile this loft can build ({exc})."
            ) from exc
        return self._profile_outer_wire(face, node, sk)

    def _loft_section_is_bare(self, sk, *, kind):
        """True when the section holds only the corresponded entity.

        The polygon and spline branches rebuild a wire from nodes
        alone. Any other buildable entity (a hole, a second loop,
        leftover lines or arcs) must go through ``_loft_wire``.
        Construction geometry is not buildable.
        """
        from kenforma.sketch._spline_loop import (
            construction_entity_ids, leftover_boundary_records, profile_curves,
        )

        skip = construction_entity_ids(sk)
        points, callables = profile_curves(sk)
        if callables:
            return False

        def _live(collection):
            return [
                entity
                for entity in (getattr(sk, collection, None) or {}).values()
                if id(entity) not in skip
            ]

        if kind == 'spline':
            closed = [curve for curve in points if curve._closed]
            if len(closed) != 1 or len(points) != 1:
                return False
            leftover = leftover_boundary_records(sk, {id(closed[0])})
            return not leftover
        if kind == 'two_spline':
            from kenforma.sketch._spline_loop import two_open_spline_loop
            return two_open_spline_loop(sk) is not None
        if kind == 'polygon':
            if points:
                return False
            polylines = _live('_polylines')
            if len(polylines) != 1:
                return False
            leftover = leftover_boundary_records(sk, {id(polylines[0])})
            return not leftover
        if kind == 'circle':
            if points or _live('_polylines'):
                return False
            circles = _live('_circles')
            if len(circles) != 1:
                return False
            leftover = leftover_boundary_records(sk, {id(circles[0])})
            return not leftover
        if kind == 'ellipse':
            if points or _live('_polylines'):
                return False
            ellipses = _live('_ellipses')
            if len(ellipses) != 1:
                return False
            leftover = leftover_boundary_records(sk, {id(ellipses[0])})
            return not leftover
        return False
