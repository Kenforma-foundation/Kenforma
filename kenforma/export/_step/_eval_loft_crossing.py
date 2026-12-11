"""Crossing-guide, station-crossing and folding-skin guard mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError


class EvalLoftCrossingMixin:
    @staticmethod
    def _station_xy_crossing_edges(pts):
        """First non-adjacent crossing pair ``(i, j)``, or ``None``."""
        count = len(pts)
        if count < 4:
            return None

        def _orient(p, q, r):
            return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

        def _on_seg(p, q, r):
            return (
                min(p[0], r[0]) <= q[0] <= max(p[0], r[0])
                and min(p[1], r[1]) <= q[1] <= max(p[1], r[1])
            )

        def _cross(a, b, c, d):
            o1 = _orient(a, b, c)
            o2 = _orient(a, b, d)
            o3 = _orient(c, d, a)
            o4 = _orient(c, d, b)
            if ((o1 > 0) != (o2 > 0)) and ((o3 > 0) != (o4 > 0)):
                return True
            if o1 == 0.0 and _on_seg(a, c, b):
                return True
            if o2 == 0.0 and _on_seg(a, d, b):
                return True
            if o3 == 0.0 and _on_seg(c, a, d):
                return True
            if o4 == 0.0 and _on_seg(c, b, d):
                return True
            return False

        for i in range(count):
            a = pts[i]
            b = pts[(i + 1) % count]
            for j in range(i + 2, count):
                if i == 0 and j == count - 1:
                    continue
                if _cross(a, b, pts[j], pts[(j + 1) % count]):
                    return (i, j)
        return None

    def _refuse_crossing_station(self, node, k, pts, hub_sign, band_hi=None):
        """Caps, intermediates, and in-band samples: simple, same-sign, above floor.

        Floor ``_STATION_AREA_FLOOR_MM2`` is 1e-6 mm²: a 0.01 mm × 40 mm
        blade section is 0.4 mm² and Case A stays above 36 mm², so the
        floor only trips a collapsed line. A large opposite-sign area
        uses the winding clause (OCC N2), not the collapsed sentence.
        ``band_hi`` marks an OCC N1 in-band sample: the crossing
        sentence names the band, not a station.
        """
        area = self._station_xy_signed_area_mm2(pts)
        pair = self._station_xy_crossing_edges(pts)
        if pair is not None:
            i, j = pair
            if band_hi is None:
                where = (
                    f"station {k} of the two-guide loft crosses itself"
                )
            else:
                where = (
                    f"band {k}-{band_hi} of the two-guide loft "
                    "crosses itself"
                )
            raise FeatureBuildError(
                f"'{node.name}': {where} (edges {i} and {j}); "
                "a two-guide loft must not self-intersect "
                "(issue #3332)."
            )
        collapsed = abs(area) < self._STATION_AREA_FLOOR_MM2
        flipped = hub_sign is not None and area * hub_sign <= 0.0
        if collapsed:
            raise FeatureBuildError(
                f"'{node.name}': station {k} of the two-guide loft "
                "has collapsed area; a two-guide loft must not "
                "self-intersect (issue #3332)."
            )
        if flipped:
            raise FeatureBuildError(
                f"'{node.name}': station {k} of the two-guide loft "
                "reverses the hub's winding; a two-guide loft must "
                "not self-intersect (issue #3332)."
            )
        return area

    @classmethod
    def _polygon_newell_normal(cls, pts):
        nx = ny = nz = 0.0
        count = len(pts)
        for i in range(count):
            a = pts[i]
            b = pts[(i + 1) % count]
            nx += (a[1] - b[1]) * (a[2] + b[2])
            ny += (a[2] - b[2]) * (a[0] + b[0])
            nz += (a[0] - b[0]) * (a[1] + b[1])
        return cls._vec_unit((nx, ny, nz))

    @staticmethod
    def _pts_aabb(pts):
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        zs = [p[2] for p in pts]
        return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))

    @staticmethod
    def _aabb_overlap(a, b):
        return not (
            a[3] < b[0] or b[3] < a[0]
            or a[4] < b[1] or b[4] < a[1]
            or a[5] < b[2] or b[5] < a[2]
        )

    @staticmethod
    def _orient_xy(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    @staticmethod
    def _on_seg_xy(p, q, r):
        return (
            min(p[0], r[0]) <= q[0] <= max(p[0], r[0])
            and min(p[1], r[1]) <= q[1] <= max(p[1], r[1])
        )

    @classmethod
    def _segments_intersect_xy(cls, a, b, c, d):
        o1 = cls._orient_xy(a, b, c)
        o2 = cls._orient_xy(a, b, d)
        o3 = cls._orient_xy(c, d, a)
        o4 = cls._orient_xy(c, d, b)
        if ((o1 > 0) != (o2 > 0)) and ((o3 > 0) != (o4 > 0)):
            return True
        if o1 == 0.0 and cls._on_seg_xy(a, c, b):
            return True
        if o2 == 0.0 and cls._on_seg_xy(a, d, b):
            return True
        if o3 == 0.0 and cls._on_seg_xy(c, a, d):
            return True
        if o4 == 0.0 and cls._on_seg_xy(c, b, d):
            return True
        return False

    @classmethod
    def _point_in_polygon_xy(cls, pt, poly):
        """True if ``pt`` is inside or on the boundary of ``poly``."""
        count = len(poly)
        for i in range(count):
            a = poly[i]
            b = poly[(i + 1) % count]
            if cls._orient_xy(a, b, pt) == 0.0 and cls._on_seg_xy(a, pt, b):
                return True
        inside = False
        x, y = pt
        for i in range(count):
            x0, y0 = poly[i]
            x1, y1 = poly[(i + 1) % count]
            if (y0 > y) != (y1 > y):
                xing = (x1 - x0) * (y - y0) / (y1 - y0) + x0
                if x < xing:
                    inside = not inside
        return inside

    def _plane_basis_xy(self, origin, normal):
        x_hat = None
        if abs(normal[0]) < 0.9:
            x_hat = self._vec_unit(self._vec_cross(normal, (1.0, 0.0, 0.0)))
        if x_hat is None:
            x_hat = self._vec_unit(self._vec_cross(normal, (0.0, 1.0, 0.0)))
        if x_hat is None:
            x_hat = self._vec_unit(self._vec_cross(normal, (0.0, 0.0, 1.0)))
        if x_hat is None:
            return None
        y_hat = self._vec_unit(self._vec_cross(normal, x_hat))
        if y_hat is None:
            return None

        def _to_xy(point):
            delta = self._vec_sub(point, origin)
            return (self._vec_dot(delta, x_hat), self._vec_dot(delta, y_hat))

        return _to_xy

    def _polygon_plane_segments(self, pts, origin, normal):
        """Segments of planar ``pts`` that lie on the given plane."""
        eps = self._SKIN_FOLD_PLANE_EPS_MM
        dists = [
            self._vec_dot(self._vec_sub(pt, origin), normal) for pt in pts]
        if all(abs(d) <= eps for d in dists):
            return None  # coplanar: caller does 2-D overlap
        if all(d > eps for d in dists) or all(d < -eps for d in dists):
            return []
        hits = []
        count = len(pts)
        for i in range(count):
            d0 = dists[i]
            d1 = dists[(i + 1) % count]
            p0 = pts[i]
            p1 = pts[(i + 1) % count]
            on0 = abs(d0) <= eps
            on1 = abs(d1) <= eps
            if on0:
                hits.append(p0)
            if on0 or on1:
                continue
            if (d0 > 0.0) != (d1 > 0.0):
                t = d0 / (d0 - d1)
                hits.append(self._vec_add(
                    p0, self._vec_scale(self._vec_sub(p1, p0), t)))
        unique = []
        for hit in hits:
            if any(self._vec_len(self._vec_sub(hit, seen)) <= eps
                   for seen in unique):
                continue
            unique.append(hit)
        if len(unique) < 2:
            return []
        direction = self._vec_sub(unique[1], unique[0])
        if self._vec_len(direction) < eps:
            axis = self._vec_cross(normal, (1.0, 0.0, 0.0))
            if self._vec_len(axis) < 1e-12:
                axis = self._vec_cross(normal, (0.0, 1.0, 0.0))
            direction = axis
        keyed = sorted(
            unique,
            key=lambda p: self._vec_dot(self._vec_sub(p, unique[0]), direction))
        segments = []
        for i in range(0, len(keyed) - 1, 2):
            segments.append((keyed[i], keyed[i + 1]))
        if len(keyed) >= 2 and len(keyed) % 2 == 1:
            segments.append((keyed[-2], keyed[-1]))
        return segments

    def _segment_hits_polygon_in_plane(self, seg, poly, origin, normal):
        to_xy = self._plane_basis_xy(origin, normal)
        if to_xy is None:
            return False
        poly_xy = [to_xy(p) for p in poly]
        a = to_xy(seg[0])
        b = to_xy(seg[1])
        count = len(poly_xy)
        for i in range(count):
            if self._segments_intersect_xy(
                    a, b, poly_xy[i], poly_xy[(i + 1) % count]):
                return True
        return (
            self._point_in_polygon_xy(a, poly_xy)
            or self._point_in_polygon_xy(b, poly_xy)
        )

    def _polygons_overlap_in_plane(self, a_pts, b_pts, origin, normal):
        to_xy = self._plane_basis_xy(origin, normal)
        if to_xy is None:
            return False
        a_xy = [to_xy(p) for p in a_pts]
        b_xy = [to_xy(p) for p in b_pts]
        na, nb = len(a_xy), len(b_xy)
        for i in range(na):
            a0, a1 = a_xy[i], a_xy[(i + 1) % na]
            for j in range(nb):
                if self._segments_intersect_xy(
                        a0, a1, b_xy[j], b_xy[(j + 1) % nb]):
                    return True
        return any(self._point_in_polygon_xy(p, b_xy) for p in a_xy) or any(
            self._point_in_polygon_xy(p, a_xy) for p in b_xy)

    def _section_polygons_intersect(self, a_pts, b_pts):
        """True when planar built-station ``a`` intersects ``b``."""
        if len(a_pts) < 3 or len(b_pts) < 3:
            return False
        if not self._aabb_overlap(self._pts_aabb(a_pts), self._pts_aabb(b_pts)):
            return False
        n_a = self._polygon_newell_normal(a_pts)
        n_b = self._polygon_newell_normal(b_pts)
        if n_a is None or n_b is None:
            return False
        origin_a = a_pts[0]
        segs = self._polygon_plane_segments(b_pts, origin_a, n_a)
        if segs is None:
            return self._polygons_overlap_in_plane(
                a_pts, b_pts, origin_a, n_a)
        if any(self._segment_hits_polygon_in_plane(
                seg, a_pts, origin_a, n_a) for seg in segs):
            return True
        origin_b = b_pts[0]
        segs_rev = self._polygon_plane_segments(a_pts, origin_b, n_b)
        if segs_rev is None:
            return self._polygons_overlap_in_plane(
                a_pts, b_pts, origin_b, n_b)
        return any(self._segment_hits_polygon_in_plane(
            seg, b_pts, origin_b, n_b) for seg in segs_rev)

    def _refuse_folding_skin_bands(self, node, stations_3d):
        """Refuse overlapping built stations (section-overlap rule).

        Pairwise on the ThruSections stations only: intersect polygon
        j with the plane of polygon i and test the segment against i.
        Adjacent pairs catch bowtie bands at an off-centre knee (N3);
        non-adjacent pairs catch inner-side overlap. The 60 in-band
        samples are not in this pass (Lead 2 6069215683).
        """
        if not self._SKIN_FOLD_GUARD:
            return
        for i in range(len(stations_3d)):
            for j in range(i + 1, len(stations_3d)):
                if self._section_polygons_intersect(
                        stations_3d[i], stations_3d[j]):
                    raise FeatureBuildError(
                        f"'{node.name}': band {i}-{j} of the "
                        "two-guide loft folds between stations; a "
                        "two-guide loft must not self-intersect "
                        "(issue #3332)."
                    )

    @staticmethod
    def _skin_self_crossing_message(name, k1, k2):
        return (
            f"'{name}': the two-guide loft skin crosses itself "
            f"between stations {k1} and {k2}; a two-guide loft must "
            "not self-intersect (issue #3332).")

    def _refuse_skin_self_crossing(self, node, stations_3d):
        if not self._SKIN_CROSS_GUARD:
            return
        from kenforma.export._loft_skin import first_ruled_skin_crossing
        hit = first_ruled_skin_crossing(stations_3d)
        if hit is None:
            return
        raise FeatureBuildError(
            self._skin_self_crossing_message(node.name, *hit))
