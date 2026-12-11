"""Multi-guide loft solid and spline-rail junction mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError


class EvalLoftMultiGuideMixin:
    def _multi_guide_loft_solid(
        self, node, params, sections, extracted, rewritten,
        wires, guides, guide_names,
    ):
        """Ruled ThruSections through rail-mapped intermediate sections.

        Two polygon sections, or two open ``curve_points`` per section
        meeting at the LE/TE rail vertices. Stations come from
        ``_two_guide_station_ts``; spline sides are re-interpolated so
        ThruSections sees two edges (~22 faces). Ruled and C0. N == 1
        stays on ``_guided_loft_solid``.
        """
        from kenforma.part import Part as _Part

        if len(guides) > 2:
            raise FeatureBuildError(
                _Part._loft_too_many_guides_message(node.name, len(guides))
            )
        if any(params.get(key) not in (None, False) for key in (
                'smooth', 'continuity', 'max_degree', 'parametrisation')):
            raise FeatureBuildError(
                f"'{node.name}': a loft with 2 guides is ruled and "
                "C0; unset smooth, continuity, max_degree, and "
                "parametrisation (issue #3332)."
            )
        if len(set(guide_names)) != len(guide_names):
            dup = next(
                name for name in guide_names if guide_names.count(name) > 1)
            raise FeatureBuildError(
                f"'{node.name}': guide '{dup}' is listed more than once."
            )
        if len(wires) != 2:
            raise FeatureBuildError(
                f"'{node.name}': a loft with {len(guides)} guides "
                f"needs two sections, got {len(wires)}."
            )
        self._loft_wire_sample_cache = {}
        for guide, guide_name in zip(guides, guide_names):
            self._loft_guide_precheck(
                node, sections, extracted, wires, guide, guide_name)
        try:
            ts = self._two_guide_station_ts(guides)
        except ValueError as exc:
            raise FeatureBuildError(f"'{node.name}': {exc}") from exc
        self._refuse_crossing_guides(node, guides, guide_names, ts)

        kinds = [
            self._loft_section_kind(item, sk)
            for (sk, _plane), item in zip(sections, extracted)
        ]
        if all(kind == 'two_spline' for kind in kinds):
            return self._multi_guide_spline_loft(
                node, params, sections, extracted, guides, guide_names, ts)
        if any(kind == 'two_spline' for kind in kinds):
            spline = next(
                sk.name for (sk, _plane), kind in zip(sections, kinds)
                if kind == 'two_spline')
            raise FeatureBuildError(
                f"'{node.name}': a loft with 2 guides needs "
                f"polygon sections; section '{spline}' is a "
                "spline (issue #3332)."
            )
        for (sk, _plane), item, rewrite in zip(sections, extracted, rewritten):
            kind = self._loft_section_kind(item, sk)
            if kind != 'polygon':
                raise FeatureBuildError(
                    f"'{node.name}': a loft with 2 guides needs "
                    f"polygon sections; section '{sk.name}' is a "
                    f"{kind} (issue #3332)."
                )
            if rewrite is None:
                raise FeatureBuildError(
                    f"'{node.name}': a loft with 2 guides needs "
                    f"single-polyline sections; '{sk.name}' is not "
                    "one (issue #3332)."
                )
        hub_nodes = self._rewrite_nodes_3d(rewritten[0], sections[0][1])
        shroud_nodes = self._rewrite_nodes_3d(rewritten[-1], sections[-1][1])
        if len(hub_nodes) != len(shroud_nodes) or len(hub_nodes) < 3:
            raise FeatureBuildError(
                f"'{node.name}': loft guides need matching vertex "
                f"counts on '{sections[0][0].name}' and "
                f"'{sections[-1][0].name}'."
            )

        hub_idx = []
        shroud_idx = []
        hub_owner = {}
        shroud_owner = {}
        for guide, guide_name in zip(guides, guide_names):
            hi, _hg = self._guide_vertex_index(hub_nodes, guide)
            si, _sg = self._guide_vertex_index(shroud_nodes, guide)
            if hi in hub_owner or si in shroud_owner:
                other = hub_owner.get(hi, shroud_owner.get(si))
                raise FeatureBuildError(
                    f"'{node.name}': guides '{other}' and '{guide_name}' "
                    "meet a section at the same vertex."
                )
            hub_owner[hi] = guide_name
            shroud_owner[si] = guide_name
            hub_idx.append(hi)
            shroud_idx.append(si)

        a, b = guide_names[0], guide_names[1]
        n_int = len(ts) - 2
        h0, h1 = hub_nodes[hub_idx[0]], hub_nodes[hub_idx[1]]
        s0, s1 = shroud_nodes[shroud_idx[0]], shroud_nodes[shroud_idx[1]]
        # KR-A 5455014418: station plane contains chord LE→TE. Normal is
        # the linear blend of the user hub/shroud planes (picked blend,
        # not refuse). Rail-mean(LE′,TE′) minus chord orients the ends
        # and B1 (no flip); it does not tilt intermediate stations, so
        # parallel end planes stay parallel. Never centroid/area/thick.
        n_hub, n_shroud = self._guided_end_plane_normals(
            node, sections[0][1], sections[-1][1], guides, guide_names,
            sections[0][0].name, sections[-1][0].name, h0, h1, s0, s1)
        hf = self._chord_frame(h0, h1, n_hub, node=node, a=a, b=b, k=0)
        sf = self._chord_frame(
            s0, s1, n_shroud, node=node, a=a, b=b, k=n_int + 1)
        hub_uvw = [
            self._coords_in_chord_frame(pt, *hf) for pt in hub_nodes]
        shroud_uvw = [
            self._coords_in_chord_frame(pt, *sf) for pt in shroud_nodes]
        hub_xy = [(uh[0] * hf[4], uh[1]) for uh in hub_uvw]
        hub_area = self._refuse_crossing_station(node, 0, hub_xy, None)
        hub_sign = 1.0 if hub_area > 0.0 else -1.0
        extra = []
        prev = hf[3]
        stations_3d = [hub_nodes]
        hub_name = sections[0][0].name
        shroud_name = sections[-1][0].name
        n_sub = self._BAND_SUBSAMPLES
        # Integer stations first so Case A still names station 2,
        # not a band-1-2 sample that may already cross.
        for step, t in enumerate(ts[1:], start=1):
            xy, pts, z_hat = self._two_guide_blend_at_t(
                node, t, guides, a, b, hub_uvw, shroud_uvw,
                n_hub, n_shroud, prev, step, hub_name, shroud_name,
                check_turn=True)
            prev = z_hat
            self._refuse_crossing_station(node, step, xy, hub_sign)
            stations_3d.append(pts)
            if step <= n_int:
                extra.append(self._wire_from_nodes_3d(pts))
        stations_3d[-1] = shroud_nodes
        if n_sub > 0:
            for step in range(1, n_int + 2):
                t0 = ts[step - 1]
                t1 = ts[step]
                for sample in range(1, n_sub + 1):
                    t_s = t0 + (t1 - t0) * sample / (n_sub + 1)
                    xy_s, _pts_s, _z_s = self._two_guide_blend_at_t(
                        node, t_s, guides, a, b, hub_uvw, shroud_uvw,
                        n_hub, n_shroud, prev, step - 1, hub_name,
                        shroud_name, check_turn=False)
                    self._refuse_crossing_station(
                        node, step - 1, xy_s, hub_sign, band_hi=step)
        self._refuse_folding_skin_bands(node, stations_3d)
        self._refuse_skin_self_crossing(node, stations_3d)

        all_wires = (
            [self._wire_from_nodes_3d(hub_nodes)]
            + extra
            + [self._wire_from_nodes_3d(shroud_nodes)]
        )
        compat = self._loft_needs_compatibility(extracted)
        ruled_params = {
            key: value for key, value in params.items()
            if key not in (
                'smooth', 'continuity', 'max_degree', 'parametrisation')
        }
        shape = self._thru_sections_solid(
            all_wires, True, ruled_params, compat)
        shape = self._loft_positive_orientation(shape)
        self._multi_guide_postcheck(node, shape, guides, guide_names, ts)
        return shape

    def _multi_guide_spline_loft(
        self, node, params, sections, extracted, guides, guide_names,
        station_ts=None,
    ):
        """Ruled ThruSections of two-open-spline sections (issue #3332)."""
        from kenforma.export._loft_skin import (
            orient_side_le_te, sample_two_spline_ring,
            wire_from_two_splines_3d)
        hub_name, shroud_name = sections[0][0].name, sections[-1][0].name
        a, b = guide_names[0], guide_names[1]
        hub_le, hub_te = self._spline_rail_junctions(
            node, extracted[0][2], guides, guide_names, hub_name)
        shroud_le, shroud_te = self._spline_rail_junctions(
            node, extracted[-1][2], guides, guide_names, shroud_name)
        hub_or = [orient_side_le_te(s, hub_le, hub_te) for s in extracted[0][2]]
        shroud_or = [
            orient_side_le_te(s, shroud_le, shroud_te)
            for s in extracted[-1][2]]
        ts = (station_ts if station_ts is not None
              else self._two_guide_station_ts(guides))
        n_int = len(ts) - 2
        n_hub, n_shroud = self._guided_end_plane_normals(
            node, sections[0][1], sections[-1][1], guides, guide_names,
            hub_name, shroud_name, hub_le, hub_te, shroud_le, shroud_te)
        hf = self._chord_frame(
            hub_le, hub_te, n_hub, node=node, a=a, b=b, k=0)
        sf = self._chord_frame(
            shroud_le, shroud_te, n_shroud, node=node, a=a, b=b, k=n_int + 1)
        hub_u, hub_l, shroud_u, shroud_l = self._pair_spline_sides(
            node, hub_or, shroud_or, hf, sf, hub_name, shroud_name)
        def frame_pts(pts, fr):
            return [self._coords_in_chord_frame(pt, *fr) for pt in pts]
        hub_uvw_u, hub_uvw_l = frame_pts(hub_u, hf), frame_pts(hub_l, hf)
        shroud_uvw_u, shroud_uvw_l = (
            frame_pts(shroud_u, sf), frame_pts(shroud_l, sf))
        hub_ring = hub_u + list(reversed(hub_l[1:-1]))
        hub_xy = [(uh[0] * hf[4], uh[1]) for uh in frame_pts(hub_ring, hf)]
        hub_sign = 1.0 if self._refuse_crossing_station(
            node, 0, hub_xy, None) > 0.0 else -1.0
        extra, prev = [], hf[3]
        stations_3d, ns = [hub_ring], self._SKIN_CROSS_SAMPLES
        stations_skin = [sample_two_spline_ring(hub_u, hub_l, ns)]
        for step, t in enumerate(ts[1:], start=1):
            xy_u, pts_u, prev = self._two_guide_blend_at_t(
                node, t, guides, a, b, hub_uvw_u, shroud_uvw_u,
                n_hub, n_shroud, prev, step, hub_name, shroud_name,
                check_turn=True)
            xy_l, pts_l, _z = self._two_guide_blend_at_t(
                node, t, guides, a, b, hub_uvw_l, shroud_uvw_l,
                n_hub, n_shroud, prev, step, hub_name, shroud_name,
                check_turn=False)
            pts_l = [pts_u[0]] + list(pts_l[1:-1]) + [pts_u[-1]]
            self._refuse_crossing_station(
                node, step, xy_u + list(reversed(xy_l[1:-1])), hub_sign)
            stations_3d.append(pts_u + list(reversed(pts_l[1:-1])))
            stations_skin.append(sample_two_spline_ring(pts_u, pts_l, ns))
            if step <= n_int:
                extra.append(wire_from_two_splines_3d(pts_u, pts_l))
        stations_3d[-1] = shroud_u + list(reversed(shroud_l[1:-1]))
        stations_skin[-1] = sample_two_spline_ring(shroud_u, shroud_l, ns)
        self._refuse_folding_skin_bands(node, stations_3d)
        self._refuse_skin_self_crossing(node, stations_skin)
        skip = ('smooth', 'continuity', 'max_degree', 'parametrisation')
        shape = self._loft_positive_orientation(self._thru_sections_solid(
            [wire_from_two_splines_3d(hub_u, hub_l)] + extra
            + [wire_from_two_splines_3d(shroud_u, shroud_l)],
            True, {k: v for k, v in params.items() if k not in skip},
            self._loft_needs_compatibility(extracted)))
        self._multi_guide_postcheck(node, shape, guides, guide_names, ts)
        return shape

    def _spline_rail_junctions(
            self, node, sides, guides, guide_names, section_name):
        from kenforma.part import Part as _Part
        junctions = [sides[0][0], sides[0][-1]]
        interiors = [pt for side in sides for pt in side[1:-1]]
        picked, owners = [], {}
        msg = _Part._loft_spline_le_te_message(node.name, section_name)
        for guide, guide_name in zip(guides, guide_names):
            gaps = [self._point_to_shape_mm(pt, guide) for pt in junctions]
            best = min(range(len(junctions)), key=lambda i: gaps[i])
            nearer = interiors and min(
                self._point_to_shape_mm(pt, guide)
                for pt in interiors) + 1e-12 < gaps[best]
            if gaps[best] > self._LOFT_PRE_LIMIT_MM or nearer:
                raise FeatureBuildError(msg)
            if best in owners:
                raise FeatureBuildError(
                    f"'{node.name}': guides '{owners[best]}' and "
                    f"'{guide_name}' meet a section at the same vertex.")
            owners[best] = guide_name
            picked.append(junctions[best])
        return picked[0], picked[1]

    def _pair_spline_sides(
            self, node, hub_sides, shroud_sides, hf, sf,
            hub_name, shroud_name):
        def _mean_v(side, frame):
            return sum(self._coords_in_chord_frame(pt, *frame)[1]
                       for pt in side) / float(len(side))

        hi = sorted(range(2), key=lambda i: _mean_v(hub_sides[i], hf))
        si = sorted(range(2), key=lambda i: _mean_v(shroud_sides[i], sf))
        hub_low, hub_up = hub_sides[hi[0]], hub_sides[hi[1]]
        shroud_low, shroud_up = shroud_sides[si[0]], shroud_sides[si[1]]
        if (len(hub_low) != len(shroud_low) or len(hub_up) != len(shroud_up)
                or min(len(hub_low), len(hub_up)) < 2):
            raise FeatureBuildError(
                f"'{node.name}': loft guides need matching vertex "
                f"counts on '{hub_name}' and '{shroud_name}'.")
        return hub_up, hub_low, shroud_up, shroud_low

    def _wire_polyline_mm(self, wire):
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepTools import BRepTools_WireExplorer
        from OCC.Core.GeomAbs import GeomAbs_Line
        from OCC.Core.TopExp import topexp

        pts = []
        curved = False
        first = True
        exp = BRepTools_WireExplorer(wire)
        while exp.More():
            edge = exp.Current()
            if BRepAdaptor_Curve(edge).GetType() != GeomAbs_Line:
                curved = True
            p1 = BRep_Tool.Pnt(topexp.FirstVertex(edge))
            p2 = BRep_Tool.Pnt(topexp.LastVertex(edge))
            a = (float(p1.X()), float(p1.Y()), float(p1.Z()))
            b = (float(p2.X()), float(p2.Y()), float(p2.Z()))
            if first:
                pts.append(a)
                first = False
            pts.append(b)
            exp.Next()
        return pts, curved

    def _refuse_crossing_guides(self, node, guides, guide_names, station_ts=None):
        """Refuse a chord that vanishes or rotates more than 90°.

        A 90°+ chord rotation is the same inside-out winding as a
        crossing pair, so it uses that sentence.
        """
        a, b = guide_names[0], guide_names[1]
        ts = (station_ts if station_ts is not None
              else self._two_guide_station_ts(guides))
        n_mid = max(1, len(ts) - 2)
        for step, t in enumerate(ts[1:-1], start=1):
            p0 = self._sample_wire_at_t_mm(guides[0], t)
            p1 = self._sample_wire_at_t_mm(guides[1], t)
            if self._vec_len(self._vec_sub(p1, p0)) < 1e-9:
                raise FeatureBuildError(
                    f"'{node.name}': guides '{a}' and '{b}' meet at "
                    f"station {step} of {n_mid}, so the chord "
                    "between them is zero."
                )
        first = None
        for i in range(101):
            t = i / 100.0
            p0 = self._sample_wire_at_t_mm(guides[0], t)
            chord = self._vec_sub(
                self._sample_wire_at_t_mm(guides[1], t), p0)
            length = self._vec_len(chord)
            if length < 1e-9:
                if 0 < i < 100:
                    raise FeatureBuildError(
                        f"'{node.name}': guides '{a}' and '{b}' "
                        "cross between the sections, so the loft "
                        "would turn inside out."
                    )
                continue
            hat = self._vec_scale(chord, 1.0 / length)
            if first is None:
                first = hat
            elif self._vec_dot(first, hat) < 0.0:
                raise FeatureBuildError(
                    f"'{node.name}': guides '{a}' and '{b}' "
                    "cross between the sections, so the loft "
                    "would turn inside out."
                )

    @staticmethod
    def _station_xy_signed_area_mm2(pts):
        area = 0.0
        count = len(pts)
        for i in range(count):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % count]
            area += x0 * y1 - x1 * y0
        return 0.5 * area
