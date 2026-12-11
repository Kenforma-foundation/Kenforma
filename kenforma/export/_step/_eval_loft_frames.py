"""Loft chord-frame, vector alignment and guide-blend mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError


class EvalLoftFramesMixin:
    def _finish_unguided_loft(
            self, node, shape, wires, ruled, params, compat):
        """Heal only when BRepCheck fails; C1 that stays invalid retries C0.

        The green path returns the ThruSections solid untouched. A
        tenth impeller station inside the back disk can emit an
        UnorientableShape C1 interpolant: heal a copy, then C0 on
        the same stations. One warning per recovery. Built
        continuity is recorded on the evaluator only.
        """
        if shape is not None and self._shape_is_valid(shape):
            return shape
        if shape is not None:
            healed = self._heal_brep_solid(shape)
            if self._shape_is_valid(healed):
                self._warnings.append(
                    f"'{node.name}': loft recovered via recovery=heal-only "
                    "(ShapeFix on a copy)"
                )
                return healed
            shape = healed
        if params.get('continuity') != 'C1':
            return shape
        c0 = dict(params)
        c0['continuity'] = 'C0'
        shape = self._thru_sections_solid(wires, ruled, c0, compat)
        if shape is not None and not self._shape_is_valid(shape):
            shape = self._heal_brep_solid(shape)
        if shape is not None and self._shape_is_valid(shape):
            self._record_loft_continuity(node, params, 'C0')
            self._warnings.append(
                f"'{node.name}': loft recovered via recovery=C0 "
                "after C1 was invalid"
            )
        return shape

    def _loft_needs_compatibility(self, extracted):
        kinds = []
        counts = []
        raw_kinds = []
        for item in extracted:
            if item is None:
                return False
            raw_kinds.append(item[0])
            if item[0] == 'analytic':
                kinds.append('analytic')
            else:
                kinds.append('vertices')
                counts.append(len(item[2]))
        if 'spline' in raw_kinds and 'polygon' in raw_kinds:
            return True
        if 'analytic' in kinds and 'vertices' in kinds:
            return True
        return len(set(counts)) > 1 if counts else False

    def _wire_from_nodes_3d(self, nodes_3d):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
        from OCC.Core.gp import gp_Pnt

        if len(nodes_3d) < 3:
            raise RuntimeError('intermediate loft section has fewer than 3 nodes')
        poly = BRepBuilderAPI_MakePolygon()
        for x, y, z in nodes_3d:
            poly.Add(gp_Pnt(float(x), float(y), float(z)))
        poly.Close()
        if not poly.IsDone():
            raise RuntimeError('intermediate loft section was not done')
        return poly.Wire()

    @staticmethod
    def _vec_sub(a, b):
        return (a[0] - b[0], a[1] - b[1], a[2] - b[2])

    @staticmethod
    def _vec_add(*pts):
        x = y = z = 0.0
        for pt in pts:
            x += pt[0]
            y += pt[1]
            z += pt[2]
        return (x, y, z)

    @staticmethod
    def _vec_scale(v, s):
        return (v[0] * s, v[1] * s, v[2] * s)

    @staticmethod
    def _vec_dot(a, b):
        return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]

    @staticmethod
    def _vec_cross(a, b):
        return (
            a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0],
        )

    @staticmethod
    def _vec_len(v):
        return (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) ** 0.5

    @classmethod
    def _vec_unit(cls, v):
        length = cls._vec_len(v)
        if length < 1e-12:
            return None
        return cls._vec_scale(v, 1.0 / length)

    @classmethod
    def _align_vec(cls, vec, ref):
        if cls._vec_dot(vec, ref) < 0.0:
            return cls._vec_scale(vec, -1.0)
        return vec

    def _sample_wire_tangent_at_t(self, wire, t):
        """Unit tangent at arc-length fraction ``t``, toward ``t=1``."""
        t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else float(t))
        dt = 1e-4
        if t <= dt:
            a = self._sample_wire_at_t_mm(wire, 0.0)
            b = self._sample_wire_at_t_mm(wire, dt)
        elif t >= 1.0 - dt:
            a = self._sample_wire_at_t_mm(wire, 1.0 - dt)
            b = self._sample_wire_at_t_mm(wire, 1.0)
        else:
            a = self._sample_wire_at_t_mm(wire, t - dt)
            b = self._sample_wire_at_t_mm(wire, t + dt)
        return self._vec_unit(self._vec_sub(b, a)) or (0.0, 0.0, 0.0)

    def _rail_mean_normal(self, le_t, te_t, chord):
        """Mean of LE and TE rail tangents with the chord removed."""
        le_u = self._vec_unit(le_t)
        te_u = self._vec_unit(te_t)
        if le_u is None and te_u is None:
            return None
        if le_u is None:
            mean = te_u
        elif te_u is None:
            mean = le_u
        else:
            mean = self._vec_unit(self._vec_add(le_u, self._align_vec(te_u, le_u))) or le_u
        chord_u = self._vec_unit(chord)
        if chord_u is None:
            return mean
        return self._vec_unit(self._vec_sub(
            mean, self._vec_scale(chord_u, self._vec_dot(mean, chord_u))))

    def _guided_end_plane_normals(
        self, node, hub_plane, shroud_plane, guides, guide_names,
        hub_name, shroud_name, h0, h1, s0, s1,
    ):
        """User hub/shroud plane normals, signed to the rail-derived ends.

        Returns each end as-is after rail signing. A turn of 90° or
        more is refused (issue #3332) rather than silently flipping
        the shroud (Kernel B1b / KR-A B1).
        """
        n_hub = self._plane_normal(hub_plane)
        n_shroud = self._plane_normal(shroud_plane)
        n_rail_0 = self._rail_mean_normal(
            self._sample_wire_tangent_at_t(guides[0], 0.0),
            self._sample_wire_tangent_at_t(guides[1], 0.0),
            self._vec_sub(h1, h0),
        )
        n_rail_1 = self._rail_mean_normal(
            self._sample_wire_tangent_at_t(guides[0], 1.0),
            self._sample_wire_tangent_at_t(guides[1], 1.0),
            self._vec_sub(s1, s0),
        )
        a, b = guide_names[0], guide_names[1]
        if n_rail_0 is None or n_rail_1 is None:
            raise FeatureBuildError(
                f"'{node.name}': guides '{a}' and '{b}' run along "
                "the chord at a section, so the section side is "
                "undefined."
            )
        n_hub = self._align_vec(n_hub, n_rail_0)
        n_shroud = self._align_vec(n_shroud, n_rail_1)
        if self._vec_dot(n_hub, n_shroud) <= 0.0:
            raise FeatureBuildError(
                self._loft_guides_turn_message(
                    node.name, hub_name, shroud_name)
            )
        return n_hub, n_shroud

    @staticmethod
    def _loft_guides_turn_message(name, hub, shroud):
        return (
            f"'{name}': the guides turn 90° or more between "
            f"'{hub}' and '{shroud}'; a two-guide loft needs less "
            "(issue #3332)."
        )

    def _chord_frame(self, origin, target, span, *, node, a='', b='', k=0):
        """Origin, unit x (along chord), y, z, and chord length in mm.

        ``y = unit(span × x)`` is one reference for the whole loft, so
        a chord that passes 64° elevation does not flip v and w.
        """
        chord = self._vec_sub(target, origin)
        length = self._vec_len(chord)
        if length < 1e-12:
            raise FeatureBuildError(
                f"'{node.name}': guides '{a}' and '{b}' meet at "
                f"station {k} of {self._multi_guide_station_count()}, "
                "so the chord between them is zero."
            )
        x_hat = self._vec_scale(chord, 1.0 / length)
        y_raw = self._vec_cross(span, x_hat)
        y_len = self._vec_len(y_raw)
        if y_len < 1e-6:
            raise FeatureBuildError(
                f"'{node.name}': the chord between guides '{a}' and "
                f"'{b}' is parallel to the span at station {k}."
            )
        y_hat = self._vec_scale(y_raw, 1.0 / y_len)
        z_hat = self._vec_cross(x_hat, y_hat)
        z_len = self._vec_len(z_hat)
        if z_len < 1e-12:
            raise FeatureBuildError(
                f"'{node.name}': the chord between guides '{a}' and "
                f"'{b}' is parallel to the span at station {k}."
            )
        z_hat = self._vec_scale(z_hat, 1.0 / z_len)
        return origin, x_hat, y_hat, z_hat, length

    def _coords_in_chord_frame(self, point, origin, x_hat, y_hat, z_hat, length):
        delta = self._vec_sub(point, origin)
        return (
            self._vec_dot(delta, x_hat) / length,
            self._vec_dot(delta, y_hat),
            self._vec_dot(delta, z_hat),
        )

    def _from_chord_frame(self, uvw, origin, x_hat, y_hat, z_hat, length):
        u, v, w = uvw
        return self._vec_add(
            origin,
            self._vec_scale(x_hat, u * length),
            self._vec_scale(y_hat, v),
            self._vec_scale(z_hat, w),
        )

    def _two_guide_blend_at_t(
        self, node, t, guides, a, b, hub_uvw, shroud_uvw,
        n_hub, n_shroud, prev, k, hub_name, shroud_name, *,
        check_turn,
    ):
        """Station polygon at arc-length fraction ``t`` in (xy mm, 3-D, z)."""
        rails = [self._sample_wire_at_t_mm(g, t) for g in guides]
        span = self._vec_unit(self._vec_add(
            self._vec_scale(n_hub, 1.0 - t),
            self._vec_scale(n_shroud, t),
        ))
        if check_turn and (span is None or self._vec_dot(span, prev) <= 0.0):
            raise FeatureBuildError(
                self._loft_guides_turn_message(node.name, hub_name, shroud_name)
            )
        if span is None:
            span = prev
        rf = self._chord_frame(
            rails[0], rails[1], span, node=node, a=a, b=b, k=k)
        pts = []
        xy = []
        for uh, us in zip(hub_uvw, shroud_uvw):
            uvw = (
                (1.0 - t) * uh[0] + t * us[0],
                (1.0 - t) * uh[1] + t * us[1],
                (1.0 - t) * uh[2] + t * us[2],
            )
            pts.append(self._from_chord_frame(uvw, *rf))
            xy.append((uvw[0] * rf[4], uvw[1]))
        return xy, pts, rf[3]

    def _rewrite_nodes_3d(self, rewrite, plane_obj):
        _kind, nodes_2d = rewrite
        return [
            self._project_to_3d(plane_obj, float(x), float(y))
            for x, y in nodes_2d
        ]

    def _guide_vertex_index(self, nodes_3d, guide):
        best_i = 0
        best = float('inf')
        for index, point in enumerate(nodes_3d):
            gap = self._point_to_shape_mm(point, guide)
            if gap < best:
                best = gap
                best_i = index
        return best_i, best
