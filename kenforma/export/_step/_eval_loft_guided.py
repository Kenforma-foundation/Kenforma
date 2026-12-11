"""Guided loft solid, connectors and seam-alignment mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export import _loft_guides
from kenforma.export._step import step_attr
from kenforma.export._step.errors import FeatureBuildError
from kenforma.export._step.sweep import _make_pipe_shell


class EvalLoftGuidedMixin:
    def _multi_guide_postcheck(
            self, node, shape, guides, guide_names, station_ts=None):
        """Rails on the skin, plus a real solid (not a folded sliver).

        ``BRepAlgoAPI_Check`` is not used here: constructor +
        ``Perform()`` made blade ``evaluate()`` 26.6× slower on this
        VM (#3337). Station self-crossing, in-band (u, v) samples,
        and the Case B pairwise station-overlap check run before ThruSections.
        ``BRepCheck_Analyzer`` here is a named postcheck backstop;
        ``_require_loft_result_valid`` still runs its own Analyzer
        at ``_apply_feature``. Volume below
        ``_LOFT_EMPTY_VOLUME_FRAC`` (1e-6) of the AABB is the
        near-empty fold that ``volume <= 0`` used to miss.
        """
        if shape is None or shape.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': loft guide produced non-positive volume "
                "(0 mm^3)."
            )
        if not self._shape_is_valid(shape):
            raise FeatureBuildError(
                f"'{node.name}': the two-guide loft postcheck reports "
                "an invalid solid (BRepCheck_Analyzer)."
            )
        volume = self._solid_volume_mm3(shape)
        if volume <= 0.0:
            raise FeatureBuildError(
                f"'{node.name}': loft guide produced non-positive volume "
                f"({self._fmt_measured(volume, 0.0)} mm^3)."
            )
        corners = self._bbox_corners_mm(shape)
        if corners is not None:
            x0, y0, z0, x1, y1, z1 = corners
            bbox_vol = max(0.0, (x1 - x0) * (y1 - y0) * (z1 - z0))
            if bbox_vol > 0.0 and volume < (
                    self._LOFT_EMPTY_VOLUME_FRAC * bbox_vol):
                raise FeatureBuildError(
                    f"'{node.name}': loft guide produced near-zero "
                    f"volume ({self._fmt_measured(volume, 0.0)} mm^3) "
                    "relative to its bounding box."
                )
        limit = self._LOFT_MULTI_GUIDE_LIMIT_MM
        skin = self._loft_solid_skin(shape)
        rail = _loft_guides.skin_edge_compound(skin)
        ts = (station_ts if station_ts is not None
              else self._two_guide_station_ts(guides))
        for guide, guide_name in zip(guides, guide_names):
            farthest = 0.0
            verts, _curved = self._wire_polyline_mm(guide)
            samples = list(verts)
            for t in ts:
                samples.append(self._sample_wire_at_t_mm(guide, t))
            for t0, t1 in zip(ts, ts[1:]):
                samples.append(self._sample_wire_at_t_mm(guide, 0.5 * (t0 + t1)))
            for i in range(101):
                samples.append(self._sample_wire_at_t_mm(guide, i / 100.0))
            for point in samples:
                farthest = max(farthest, self._point_to_shape_mm(point, rail))
            if self._gap_exceeds_limit(farthest, limit):
                raise FeatureBuildError(
                    _loft_guides.rail_off_solid_message(
                        node.name, guide_name,
                        self._fmt_measured(farthest, limit),
                        self._LOFT_MAX_STATIONS if getattr(
                            self, '_loft_stations_truncated', False)
                        else None))

    def _guided_loft_solid(
        self, node, params, sections, extracted, wires, guide, guide_name,
    ):
        from OCC.Core.BRepFill import BRepFill_ContactOnBorder

        kinds = [
            self._loft_section_kind(item, sk)
            for (sk, _plane), item in zip(sections, extracted)
        ]
        all_circles = all(kind == 'circle' for kind in kinds)
        all_polygons = all(kind == 'polygon' for kind in kinds)
        mixed_spline_polygon = (
            all(kind == 'polygon' or kind == 'spline' for kind in kinds)
            and any(kind == 'spline' for kind in kinds)
            and any(kind == 'polygon' for kind in kinds)
        )
        if all_circles:
            centres = []
            for (sk, plane_obj), item in zip(sections, extracted):
                centre = self._circle_centre_mm(item, sk, plane_obj)
                if centre is None:
                    raise FeatureBuildError(
                        f"'{node.name}': loft guide circle path needs a "
                        f"circle centre on '{sk.name}'."
                    )
                centres.append(centre)
            spine = self._polyline_through_centres(centres)
            try:
                shape = step_attr('_make_pipe_shell', _make_pipe_shell)(
                    spine,
                    wires,
                    frame=guide,
                    contact_mode=BRepFill_ContactOnBorder,
                    curvilinear_equivalence=True,
                    with_contact=False,
                    with_correction=False,
                )
            except FeatureBuildError:
                raise
            except Exception as exc:
                self._loft_maker_not_done(node, params, exc)
            self._loft_guide_postcheck(
                node, shape, sections, extracted, wires, guide, polygon=False)
            return shape
        if all_polygons or mixed_spline_polygon:
            try:
                shape = step_attr('_make_pipe_shell', _make_pipe_shell)(
                    guide,
                    wires,
                    frame=False,
                    contact_mode=None,
                    curvilinear_equivalence=None,
                    with_contact=False,
                    with_correction=False,
                )
            except FeatureBuildError:
                raise
            except Exception as exc:
                self._loft_maker_not_done(node, params, exc)
            self._loft_guide_postcheck(
                node, shape, sections, extracted, wires, guide, polygon=True)
            return shape
        kind = next(
            (k for k in kinds if k not in ('circle', 'polygon')),
            'mixed',
        )
        raise FeatureBuildError(
            f"'{node.name}': loft guide cannot follow {kind} sections."
        )

    def _apply_loft_connectors(
        self, node, params, sections, extracted, rewritten, wires, *,
        mixed_spline_polygon,
    ):
        """Rotate / split section starts so connector points pair up."""
        connectors = list(params.get('connectors') or [])
        if not connectors:
            return rewritten, wires
        nsec = len(sections)
        seams = []
        extras = [[] for _ in range(nsec)]
        for index, conn in enumerate(connectors):
            if not isinstance(conn, (list, tuple)) or len(conn) != nsec:
                raise FeatureBuildError(
                    "loft connector needs one point per profile "
                    f"({0 if not isinstance(conn, (list, tuple)) else len(conn)}"
                    f" given, {nsec} profiles)."
                )
            for i in range(nsec):
                xy = (float(conn[i][0]), float(conn[i][1]))
                if index == 0:
                    seams.append(xy)
                else:
                    extras[i].append(xy)
        prepared = []
        for i, ((sk, plane_obj), rewrite, item) in enumerate(
                zip(sections, rewritten, extracted)):
            if rewrite is not None:
                kind, nodes_2d = rewrite
                nodes = self._nodes_with_connector_seams(
                    list(nodes_2d), seams[i], extras[i])
                prepared.append(('nodes', kind, nodes, sk, plane_obj))
            elif item is not None and item[0] == 'analytic':
                wire = self._analytic_wire_with_seam(
                    item[1], sk, plane_obj, seams[i])
                prepared.append(('wire', wire))
            else:
                nodes = self._section_nodes_2d(sk)
                if nodes:
                    nodes = self._nodes_with_connector_seams(
                        nodes, seams[i], extras[i])
                    prepared.append(('nodes', 'polygon', nodes, sk, plane_obj))
                else:
                    wire = self._circle_wire_from_sketch_seam(
                        sk, plane_obj, seams[i])
                    prepared.append(('wire', wire if wire is not None else wires[i]))
        node_items = [
            (i, item) for i, item in enumerate(prepared) if item[0] == 'nodes'
        ]
        if node_items:
            target = max(len(item[2]) for _i, item in node_items)
            for i, item in node_items:
                _tag, kind, nodes, sk, plane_obj = item
                if len(nodes) < target:
                    nodes = self._insert_nodes_to_count(nodes, target)
                prepared[i] = ('nodes', kind, nodes, sk, plane_obj)
        new_rewritten = []
        new_wires = []
        for item in prepared:
            if item[0] == 'nodes':
                _tag, kind, nodes, sk, plane_obj = item
                new_rewritten.append((kind, nodes))
                new_wires.append(self._wire_from_corresponded(
                    sk, plane_obj, node, (kind, nodes),
                    piecewise_spline=mixed_spline_polygon,
                ))
            else:
                new_rewritten.append(None)
                new_wires.append(item[1])
        return new_rewritten, new_wires

    @classmethod
    def _nodes_with_connector_seams(cls, nodes, seam, extras):
        nodes = [(float(x), float(y)) for x, y in nodes]
        for extra in extras:
            nodes = cls._insert_xy_on_polyline(nodes, extra)
        nodes = cls._insert_xy_on_polyline(nodes, seam)
        k = cls._nearest_vertex_index(nodes, seam)
        return nodes[k:] + nodes[:k]

    @classmethod
    def _insert_xy_on_polyline(cls, nodes, xy, tol=1e-6):
        if cls._nearest_vertex_dist(nodes, xy) <= tol:
            return nodes
        n = len(nodes)
        if n < 2:
            return list(nodes) + [tuple(xy)]
        best_i, best_d = 0, float('inf')
        for i in range(n):
            d = cls._xy_seg_dist_2d(
                xy, nodes[i], nodes[(i + 1) % n])
            if d < best_d:
                best_i, best_d = i, d
        return nodes[:best_i + 1] + [tuple(xy)] + nodes[best_i + 1:]

    @staticmethod
    def _insert_nodes_to_count(nodes, target):
        import math

        nodes = [(float(x), float(y)) for x, y in nodes]
        while len(nodes) < target:
            n = len(nodes)
            best_i, best_len = 0, -1.0
            for i in range(n):
                a, b = nodes[i], nodes[(i + 1) % n]
                length = math.hypot(b[0] - a[0], b[1] - a[1])
                if length > best_len:
                    best_i, best_len = i, length
            nxt = nodes[(best_i + 1) % n]
            mid = (
                (nodes[best_i][0] + nxt[0]) * 0.5,
                (nodes[best_i][1] + nxt[1]) * 0.5,
            )
            nodes = nodes[:best_i + 1] + [mid] + nodes[best_i + 1:]
        return nodes

    @staticmethod
    def _nearest_vertex_index(nodes, xy):
        import math

        best_i, best_d = 0, float('inf')
        for i, (x, y) in enumerate(nodes):
            d = math.hypot(x - xy[0], y - xy[1])
            if d < best_d:
                best_i, best_d = i, d
        return best_i

    @staticmethod
    def _nearest_vertex_dist(nodes, xy):
        import math

        if not nodes:
            return float('inf')
        return min(math.hypot(x - xy[0], y - xy[1]) for x, y in nodes)

    @staticmethod
    def _xy_seg_dist_2d(pt, a, b):
        import math

        ax, ay = a
        bx, by = b
        px, py = pt
        vx, vy = bx - ax, by - ay
        span = vx * vx + vy * vy
        if span <= 0.0:
            return math.hypot(px - ax, py - ay)
        t = ((px - ax) * vx + (py - ay) * vy) / span
        t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
        return math.hypot(px - (ax + t * vx), py - (ay + t * vy))

    def _section_nodes_2d(self, sk):
        from kenforma.sketch._spline_loop import construction_entity_ids

        skip = construction_entity_ids(sk)
        polylines = [
            poly for poly in (getattr(sk, '_polylines', None) or {}).values()
            if id(poly) not in skip
        ]
        if len(polylines) == 1:
            raw = list(polylines[0]._points_si or ())
            return [(float(x), float(y)) for x, y in raw]
        return []

    def _analytic_wire_with_seam(self, profile, sk, plane_obj, seam_xy):
        from kenforma.sketch.profile_correspondence import CircleProfile

        if isinstance(profile, CircleProfile):
            return self._circle_wire_seam_mm(
                profile.centre, profile.normal, profile.radius,
                self._project_to_3d(plane_obj, seam_xy[0], seam_xy[1]),
            )
        return self._circle_wire_from_sketch_seam(sk, plane_obj, seam_xy)

    def _circle_wire_from_sketch_seam(self, sk, plane_obj, seam_xy):
        circles = list(getattr(sk, '_circles', {}).values())
        if len(circles) != 1:
            return None
        circle = circles[0]
        centre = self._project_to_3d(
            plane_obj,
            float(circle._center._x_si),
            float(circle._center._y_si),
        )
        radius_mm = float(circle._radius_si) * 1000.0
        seam = self._project_to_3d(plane_obj, seam_xy[0], seam_xy[1])
        return self._circle_wire_seam_mm(
            centre, self._plane_normal(plane_obj), radius_mm, seam)

    @staticmethod
    def _circle_wire_seam_mm(centre, normal, radius_mm, seam_mm):
        import math

        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

        dx = seam_mm[0] - centre[0]
        dy = seam_mm[1] - centre[1]
        dz = seam_mm[2] - centre[2]
        if math.hypot(dx, dy, dz) <= 1e-12:
            dx, dy, dz = 1.0, 0.0, 0.0
        ax2 = gp_Ax2(
            gp_Pnt(float(centre[0]), float(centre[1]), float(centre[2])),
            gp_Dir(float(normal[0]), float(normal[1]), float(normal[2])),
            gp_Dir(dx, dy, dz),
        )
        edge = BRepBuilderAPI_MakeEdge(gp_Circ(ax2, float(radius_mm)))
        if not edge.IsDone():
            raise FeatureBuildError(
                'BRepBuilderAPI_MakeEdge failed for a connector seam'
            )
        wire = BRepBuilderAPI_MakeWire(edge.Edge())
        if not wire.IsDone():
            raise FeatureBuildError(
                'BRepBuilderAPI_MakeWire failed for a connector seam'
            )
        return wire.Wire()
