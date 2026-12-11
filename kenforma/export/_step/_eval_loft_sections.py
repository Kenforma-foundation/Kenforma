"""Additional loft section correspondence helper mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError


class EvalLoftSectionsMixin:
    def _loft_section_nodes(self, sk, plane_obj):
        """``('vertices', nodes_2d, nodes_3d)``, ``('analytic', profile)``, or None."""
        from kenforma.sketch._catmull import points_to_si
        from kenforma.sketch._spline_loop import (
            construction_entity_ids, profile_curves,
        )
        from kenforma.sketch.profile_correspondence import (
            CircleProfile, EllipseProfile,
        )

        skip = construction_entity_ids(sk)
        points, _callables = profile_curves(sk)
        closed = [curve for curve in points if curve._closed]
        if self._loft_section_is_bare(sk, kind='two_spline'):
            from kenforma.sketch._spline_loop import two_open_spline_nodes_si
            sides_2d = two_open_spline_nodes_si(sk)
            if sides_2d is not None:
                sides_3d = tuple(
                    [self._project_to_3d(plane_obj, float(x), float(y))
                     for x, y in side]
                    for side in sides_2d
                )
                return 'two_spline', sides_2d, sides_3d
        if len(closed) == 1 and self._loft_section_is_bare(sk, kind='spline'):
            scale = closed[0]._length_to_si(1.0)
            nodes_2d = [
                (float(x), float(y))
                for x, y in points_to_si(closed[0]._points, scale)
            ]
            nodes_3d = [
                self._project_to_3d(plane_obj, x, y) for x, y in nodes_2d
            ]
            return 'spline', nodes_2d, nodes_3d
        polylines = [
            poly for poly in (getattr(sk, '_polylines', None) or {}).values()
            if id(poly) not in skip
        ]
        if len(polylines) == 1 and self._loft_section_is_bare(sk, kind='polygon'):
            raw = list(polylines[0]._points_si or ())
            if any(len(pt) != 2 for pt in raw):
                raise FeatureBuildError(
                    f"sketch {getattr(sk, 'name', '?')!r}: _points_si must "
                    "be 2-D sketch coordinates, not a 3-tuple."
                )
            nodes_2d = [(float(x), float(y)) for x, y in raw]
            if len(nodes_2d) >= 3:
                nodes_3d = [
                    self._project_to_3d(plane_obj, x, y) for x, y in nodes_2d
                ]
                return 'polygon', nodes_2d, nodes_3d
        circles = [
            circle for circle in (getattr(sk, '_circles', None) or {}).values()
            if id(circle) not in skip
        ]
        if len(circles) == 1 and self._loft_section_is_bare(sk, kind='circle'):
            circle = circles[0]
            cx, cy = float(circle._center._x_si), float(circle._center._y_si)
            centre = self._project_to_3d(plane_obj, cx, cy)
            return 'analytic', CircleProfile(
                centre=centre,
                normal=self._plane_normal(plane_obj),
                radius=float(circle._radius_si) * 1000.0,
            )
        ellipses = [
            ellipse for ellipse in (getattr(sk, '_ellipses', None) or {}).values()
            if id(ellipse) not in skip
        ]
        if len(ellipses) == 1 and self._loft_section_is_bare(sk, kind='ellipse'):
            ellipse = ellipses[0]
            cx, cy = float(ellipse._center._x_si), float(ellipse._center._y_si)
            centre = self._project_to_3d(plane_obj, cx, cy)
            return 'analytic', EllipseProfile(
                centre=centre,
                normal=self._plane_normal(plane_obj),
                major=float(ellipse._semi_major) * 1000.0,
                minor=float(ellipse._semi_minor) * 1000.0,
                rotation=float(ellipse._angle_rad),
            )
        return None

    @staticmethod
    def _loft_pairing_ms(section, reference):
        """Mean-square vertex distance after subtracting each centroid.

        A cyclic roll is a better loft pairing only when this drops.
        Cambered airfoils keep the authored trailing-edge seam; a
        cycled square rolls back onto the reference corners.
        """
        n = len(section)
        if n == 0 or n != len(reference):
            return float('inf')
        cs = tuple(sum(point[i] for point in section) / n for i in range(3))
        cr = tuple(
            sum(point[i] for point in reference) / n for i in range(3))
        acc = 0.0
        for a, b in zip(section, reference):
            dx = (a[0] - cs[0]) - (b[0] - cr[0])
            dy = (a[1] - cs[1]) - (b[1] - cr[1])
            dz = (a[2] - cs[2]) - (b[2] - cr[2])
            acc += dx * dx + dy * dy + dz * dz
        return acc / n

    def _correspond_loft_sections(self, extracted):
        """Rewrite vertex lists. Analytic sections keep their authored wires.

        Winding first (``section_winding``), then ``centroid_shift`` on
        the aligned tuple. The first polygon keeps its authored order.
        Circle and ellipse seams do not move. A polar restart that
        worsens pairing is not applied (cambered airfoil TE).
        """
        from kenforma.sketch.profile_correspondence import (
            centroid_shift, deterministic_start_point, section_winding,
        )

        if extracted and any(
                item is not None and item[0] == 'two_spline'
                for item in extracted):
            return [None] * len(extracted)
        if not extracted or any(item is None for item in extracted):
            for item in extracted or ():
                if item is None:
                    continue
                kind = item[0]
                if kind == 'analytic':
                    deterministic_start_point(item[1])
                else:
                    deterministic_start_point(
                        tuple((x / 1000.0, y / 1000.0, z / 1000.0)
                              for x, y, z in item[2]))
            return [None] * len(extracted or ())
        kinds = [item[0] for item in extracted]
        if all(kind == 'analytic' for kind in kinds):
            for item in extracted:
                deterministic_start_point(item[1])
            return [None] * len(extracted)
        if any(kind == 'analytic' for kind in kinds):
            for item in extracted:
                if item[0] == 'analytic':
                    deterministic_start_point(item[1])
                else:
                    deterministic_start_point(
                        tuple((x / 1000.0, y / 1000.0, z / 1000.0)
                              for x, y, z in item[2]))
            return [None] * len(extracted)

        def _to_si(nodes_3d):
            return tuple(
                (x / 1000.0, y / 1000.0, z / 1000.0) for x, y, z in nodes_3d)

        def _apply_aligned(nodes_2d, nodes_3d, aligned):
            authored = _to_si(nodes_3d)
            if tuple(aligned) == authored:
                return list(nodes_2d), list(nodes_3d)
            rest_2d = [nodes_2d[0]] + list(reversed(nodes_2d[1:]))
            rest_3d = [nodes_3d[0]] + list(reversed(nodes_3d[1:]))
            return rest_2d, rest_3d

        first_kind, first_2d, first_3d = extracted[0]
        deterministic_start_point(_to_si(first_3d))
        prev_2d, prev_3d = list(first_2d), list(first_3d)
        rewritten = [(first_kind, prev_2d)]
        for kind, nodes_2d, nodes_3d in extracted[1:]:
            prev_si = _to_si(prev_3d)
            nodes_si = _to_si(nodes_3d)
            deterministic_start_point(nodes_si)
            aligned, did_reverse = section_winding(nodes_si, prev_si)
            working_2d, working_3d = list(nodes_2d), list(nodes_3d)
            if did_reverse:
                working_2d, working_3d = _apply_aligned(
                    working_2d, working_3d, aligned)
            shift = centroid_shift(aligned, prev_si)
            if shift is not None:
                k = int(shift) % len(working_2d)
                rolled_2d = working_2d[k:] + working_2d[:k]
                rolled_3d = working_3d[k:] + working_3d[:k]
                if (self._loft_pairing_ms(rolled_3d, prev_3d)
                        < self._loft_pairing_ms(working_3d, prev_3d)):
                    working_2d, working_3d = rolled_2d, rolled_3d
            rewritten.append((kind, list(working_2d)))
            prev_2d, prev_3d = list(working_2d), list(working_3d)
        return rewritten
