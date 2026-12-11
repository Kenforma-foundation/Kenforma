"""Multi-guide loft validation helpers extracted from Part."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from kenforma.part import Part


class PartLoftGuidesMixin:
    """Multi-guide loft validation helpers extracted from Part."""

    def _loft_centerline_points_m(self, sketch):
        """World-metre polyline of a centerline, sampling an arc."""
        from kenforma.sketch._spline_loop import construction_entity_ids

        plane = self._plane_for_sketch(sketch)
        skip = construction_entity_ids(sketch)
        polylines = [
            poly for poly in (getattr(sketch, '_polylines', None) or {}).values()
            if id(poly) not in skip
        ]
        lines = [
            ln for ln in (getattr(sketch, '_lines', None) or {}).values()
            if id(ln) not in skip
        ]
        arcs = [
            arc for arc in (getattr(sketch, '_arcs', None) or {}).values()
            if id(arc) not in skip
        ]
        if len(polylines) == 1 and not lines and not arcs:
            return [
                self._loft_xy_to_m(plane, float(x), float(y))
                for x, y in (polylines[0].points_si or ())
            ]
        if len(lines) == 1 and not polylines and not arcs:
            ln = lines[0]
            return [
                self._loft_xy_to_m(plane, float(ln.start.x), float(ln.start.y)),
                self._loft_xy_to_m(plane, float(ln.end.x), float(ln.end.y)),
            ]
        if len(arcs) == 1 and not polylines and not lines:
            arc = arcs[0]
            pts = []
            for i in range(33):
                sample = arc.point_at(i / 32.0)
                pts.append(self._loft_xy_to_m(
                    plane, float(sample.x), float(sample.y)))
            return pts
        return self._loft_path_points_m(sketch)

    @staticmethod
    def _plane_origin_normal_m(plane_obj):
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.sketch._base import SketchPlane

        frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
        if frame is not None:
            return frame.origin, frame.normal
        offset = float(getattr(plane_obj, 'offset', 0.0)) if plane_obj else 0.0
        plane = (
            getattr(plane_obj, 'plane', SketchPlane.XY)
            if plane_obj else SketchPlane.XY
        )
        if plane == SketchPlane.XZ:
            return (0.0, offset, 0.0), (0.0, 1.0, 0.0)
        if plane == SketchPlane.YZ:
            return (offset, 0.0, 0.0), (1.0, 0.0, 0.0)
        return (0.0, 0.0, offset), (0.0, 0.0, 1.0)

    @staticmethod
    def _world_m_to_sketch_xy(plane_obj, point):
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.sketch._base import SketchPlane

        frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
        if frame is not None:
            o, ax, ay = frame.origin, frame.ax_x, frame.ax_y
            dx = point[0] - o[0]
            dy = point[1] - o[1]
            dz = point[2] - o[2]
            return (
                dx * ax[0] + dy * ax[1] + dz * ax[2],
                dx * ay[0] + dy * ay[1] + dz * ay[2],
            )
        plane = (
            getattr(plane_obj, 'plane', SketchPlane.XY)
            if plane_obj else SketchPlane.XY
        )
        if plane == SketchPlane.XZ:
            return (point[0], point[2])
        if plane == SketchPlane.YZ:
            return (point[1], point[2])
        return (point[0], point[1])

    @staticmethod
    def _segment_plane_hit_m(a, b, origin, normal):
        vx, vy, vz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        denom = vx * normal[0] + vy * normal[1] + vz * normal[2]
        if abs(denom) <= 1e-15:
            # Segment parallel to the plane: keep an endpoint that sits
            # on it so a centerline that starts in the profile still
            # counts as passing through.
            da = ((a[0] - origin[0]) * normal[0]
                  + (a[1] - origin[1]) * normal[1]
                  + (a[2] - origin[2]) * normal[2])
            if abs(da) <= 1e-9:
                return a
            return None
        t = (((origin[0] - a[0]) * normal[0]
              + (origin[1] - a[1]) * normal[1]
              + (origin[2] - a[2]) * normal[2]) / denom)
        if t < -1e-9 or t > 1.0 + 1e-9:
            return None
        t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
        return (a[0] + t * vx, a[1] + t * vy, a[2] + t * vz)

    @staticmethod
    def _loft_too_many_guides_message(name, n):
        return (
            f"'{name}': Part.loft(...) takes at most two guide "
            f"curves; '{name}' was given {n}."
        )

    _LOFT_GUIDE_TOUCH_MM = 1e-4
    _LOFT_ON_STATION_GAP_MM = 1e-4

    def _check_multi_loft_guides(self, feature_name, resolved, guide_pairs):
        seen = set()
        for name, sketch in guide_pairs:
            if name in seen:
                raise ValueError(
                    f"'{feature_name}': guide '{name}' is listed "
                    f"more than once."
                )
            seen.add(name)
            if self._loft_guide_is_closed(sketch):
                raise ValueError(
                    f"'{feature_name}': guide '{name}' is a "
                    f"closed curve."
                )
            if self._loft_guide_is_unsupported_chain(sketch):
                raise ValueError(
                    f"'{feature_name}': guide '{name}' is a "
                    f"line+arc chain; a two-guide loft does not "
                    f"support mixed chains (issue #3332)."
                )
        section_sketches = [
            sketch for kind, _section, sketch in resolved
            if kind != 'wrapped' and sketch is not None
        ]
        if len(section_sketches) != 2:
            raise ValueError(
                f"'{feature_name}': a loft with "
                f"{len(guide_pairs)} guides needs two sections, "
                f"got {len(section_sketches)}."
            )
        spline_sides = [
            self._loft_two_spline_sides_m(sketch)
            for sketch in section_sketches
        ]
        if all(sides is not None for sides in spline_sides):
            self._check_two_spline_loft_guides(
                feature_name, section_sketches, spline_sides, guide_pairs)
            return
        if any(sides is not None for sides in spline_sides):
            for sketch, sides in zip(section_sketches, spline_sides):
                if sides is not None:
                    raise ValueError(
                        f"'{feature_name}': a loft with 2 guides needs "
                        f"polygon sections; section '{sketch.name}' is a "
                        f"spline (issue #3332)."
                    )
        for sketch in section_sketches:
            kind = self._loft_authoring_section_kind(sketch)
            if kind != 'polygon':
                raise ValueError(
                    f"'{feature_name}': a loft with 2 guides needs "
                    f"polygon sections; section '{sketch.name}' is a "
                    f"{kind} (issue #3332)."
                )
            if not self._loft_section_points_m(sketch):
                raise ValueError(
                    f"'{feature_name}': a loft with 2 guides needs "
                    f"single-polyline sections; '{sketch.name}' is "
                    f"not one (issue #3332)."
                )
        counts = [
            len(self._loft_section_points_m(sk)) for sk in section_sketches
        ]
        if counts[0] != counts[1] or counts[0] < 3:
            raise ValueError(
                f"'{feature_name}': loft guides need matching vertex "
                f"counts on '{section_sketches[0].name}' and "
                f"'{section_sketches[1].name}'."
            )
        first_pts = self._loft_section_points_m(section_sketches[0])
        last_pts = self._loft_section_points_m(section_sketches[1])
        for name, guide in guide_pairs:
            for section in section_sketches:
                if self._loft_guide_meets_section(guide, section):
                    continue
                raise ValueError(
                    f"'{feature_name}': guide '{name}' does not "
                    f"meet section '{section.name}'."
                )
            guide_pts = self._loft_path_points_m(guide)
            if guide_pts and first_pts and last_pts:
                if self._loft_guide_is_reversed(
                        guide_pts, first_pts, last_pts):
                    raise ValueError(
                        f"'{feature_name}': guide '{name}' runs from "
                        f"'{section_sketches[1].name}' toward "
                        f"'{section_sketches[0].name}'; draw it from "
                        f"the first section to the last."
                    )

    def _check_two_spline_loft_guides(
            self, feature_name, section_sketches, spline_sides, guide_pairs):
        counts = [tuple(sorted(len(s) for s in sides)) for sides in spline_sides]
        if counts[0] != counts[1] or min(counts[0]) < 2:
            raise ValueError(
                f"'{feature_name}': loft guides need matching vertex "
                f"counts on '{section_sketches[0].name}' and "
                f"'{section_sketches[1].name}'.")
        first_pts = self._loft_spline_junctions_m(spline_sides[0])
        last_pts = self._loft_spline_junctions_m(spline_sides[1])
        for name, guide in guide_pairs:
            for section, sides in zip(section_sketches, spline_sides):
                if not self._loft_guide_meets_spline_le_te(guide, sides):
                    raise ValueError(self._loft_spline_le_te_message(
                        feature_name, section.name))
            guide_pts = self._loft_path_points_m(guide)
            if not (guide_pts and first_pts and last_pts):
                continue
            if self._loft_guide_is_reversed(guide_pts, first_pts, last_pts):
                raise ValueError(
                    f"'{feature_name}': guide '{name}' runs from "
                    f"'{section_sketches[1].name}' toward "
                    f"'{section_sketches[0].name}'; draw it from "
                    f"the first section to the last.")

    @staticmethod
    def _loft_spline_le_te_message(name, section):
        return (
            f"'{name}': a two-guide spline loft needs the rails at "
            f"the LE and TE vertices of '{section}' (issue #3332).")

    @staticmethod
    def _loft_spline_junctions_m(sides):
        return [sides[0][0], sides[0][-1]] if sides else []

    def _loft_guide_meets_spline_le_te(self, guide, sides) -> bool:
        guide_pts = self._loft_path_points_m(guide)
        if not guide_pts or not sides:
            return True
        limit_m = self._LOFT_GUIDE_TOUCH_MM * 1e-3
        junctions, interiors, seen = [], [], set()
        for side in sides:
            last = len(side) - 1
            for index, point in enumerate(side):
                if index in (0, last):
                    key = tuple(round(c, 10) for c in point)
                    if key not in seen:
                        seen.add(key)
                        junctions.append(point)
                else:
                    interiors.append(point)
        if not junctions:
            return False
        gap = self._point_to_polyline_m
        best_j = min(gap(pt, guide_pts) for pt in junctions)
        if best_j > limit_m:
            return False
        return not (interiors and min(gap(pt, guide_pts)
                                      for pt in interiors) + 1e-12 < best_j)

    def _loft_two_spline_sides_m(self, sketch):
        from kenforma.sketch._spline_loop import two_open_spline_nodes_si
        sides = two_open_spline_nodes_si(sketch)
        if sides is None:
            return None
        plane = self._plane_for_sketch(sketch)
        return tuple(
            [self._loft_xy_to_m(plane, float(x), float(y)) for x, y in side]
            for side in sides)

    def _plane_for_sketch(self, sketch):
        if sketch is None:
            return None
        wanted = getattr(sketch, 'name', None)
        for feature in self._features:
            if getattr(feature, 'kind', '') != 'sketch':
                continue
            params = getattr(feature, 'params', None) or {}
            sk = params.get('sketch')
            if sk is sketch or (
                    sk is not None and getattr(sk, 'name', None) == wanted):
                return params.get('plane_obj')
        return None

    @staticmethod
    def _loft_guide_is_closed(sketch) -> bool:
        """True when the path returns to its start (a loop, not a rail)."""
        from kenforma.sketch._spline_loop import (
            construction_entity_ids, lines_form_closed_cycle,
        )

        skip = construction_entity_ids(sketch)
        polylines = [
            poly for poly in (getattr(sketch, '_polylines', None) or {}).values()
            if id(poly) not in skip
        ]
        if len(polylines) == 1:
            pts = list(polylines[0].points_si or ())
            if len(pts) >= 3:
                dx = float(pts[0][0]) - float(pts[-1][0])
                dy = float(pts[0][1]) - float(pts[-1][1])
                if dx * dx + dy * dy <= 1e-18:
                    return True
        return bool(lines_form_closed_cycle(sketch))

    def _loft_guide_meets_section(self, guide, section) -> bool:
        """True when a section vertex lies on the guide within 1e-4 mm."""
        guide_pts = self._loft_path_points_m(guide)
        section_pts = self._loft_section_points_m(section)
        if not guide_pts or not section_pts:
            return True
        limit_m = self._LOFT_GUIDE_TOUCH_MM * 1e-3
        for point in section_pts:
            if self._point_to_polyline_m(point, guide_pts) <= limit_m:
                return True
        return False

    @staticmethod
    def _loft_authoring_section_kind(sketch) -> str:
        if getattr(sketch, '_circles', None):
            return 'circle'
        if getattr(sketch, '_ellipses', None):
            return 'ellipse'
        if getattr(sketch, '_curves', None):
            return 'spline'
        return 'polygon'

    @staticmethod
    def _loft_guide_is_reversed(guide_pts, first_pts, last_pts) -> bool:
        start, end = guide_pts[0], guide_pts[-1]
        d0f = Part._point_to_polyline_m(start, first_pts)
        d0l = Part._point_to_polyline_m(start, last_pts)
        d1f = Part._point_to_polyline_m(end, first_pts)
        d1l = Part._point_to_polyline_m(end, last_pts)
        return (d0l + d1f) + 1e-9 < (d0f + d1l)

    @staticmethod
    def _loft_guide_is_unsupported_chain(sketch) -> bool:
        """True for a mixed line+arc (or multi-arc) guide sketch."""
        from kenforma.sketch._spline_loop import construction_entity_ids

        skip = construction_entity_ids(sketch)
        n_poly = sum(
            1 for poly in (getattr(sketch, '_polylines', None) or {}).values()
            if id(poly) not in skip
        )
        n_lines = sum(
            1 for ln in (getattr(sketch, '_lines', None) or {}).values()
            if id(ln) not in skip
        )
        n_arcs = sum(
            1 for arc in (getattr(sketch, '_arcs', None) or {}).values()
            if id(arc) not in skip
        )
        kinds = (n_poly > 0) + (n_lines > 0) + (n_arcs > 0)
        return kinds > 1 or n_arcs > 1

    @staticmethod
    def _loft_is_knee(a, b, c) -> bool:
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - b[0], c[1] - b[1], c[2] - b[2]
        ul = (ux * ux + uy * uy + uz * uz) ** 0.5
        vl = (vx * vx + vy * vy + vz * vz) ** 0.5
        if ul < 1e-15 or vl < 1e-15:
            return False
        cx = (uy / ul) * (vz / vl) - (uz / ul) * (vy / vl)
        cy = (uz / ul) * (vx / vl) - (ux / ul) * (vz / vl)
        cz = (ux / ul) * (vy / vl) - (uy / ul) * (vx / vl)
        return (cx * cx + cy * cy + cz * cz) ** 0.5 > 1e-3
