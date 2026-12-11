"""Sketch B-spline and Bezier wire construction mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError


class EvalWireBsplineMixin:
    def _sketch_axis_normal(self, plane_obj):
        """Unit normal ``ax_x × ax_y`` of the projected sketch frame.

        XZ is left-handed versus ``_plane_normal`` (+Y): sketch-x ×
        sketch-y is −Y. ``Geom_Parabola`` takes ``YDir = N × XDir``, so
        this cross is the axis normal. Using ``_plane_normal`` mirrors
        the edge on XZ.
        """
        from kenforma.geometry.sketch_frame import sketch_plane_frame

        frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
        if frame is not None:
            ax, ay = frame.ax_x, frame.ax_y
        else:
            origin = self._project_to_3d(plane_obj, 0.0, 0.0)
            px = self._project_to_3d(plane_obj, 1.0, 0.0)
            py = self._project_to_3d(plane_obj, 0.0, 1.0)
            ax = (px[0] - origin[0], px[1] - origin[1], px[2] - origin[2])
            ay = (py[0] - origin[0], py[1] - origin[1], py[2] - origin[2])
        return (
            float(ax[1] * ay[2] - ax[2] * ay[1]),
            float(ax[2] * ay[0] - ax[0] * ay[2]),
            float(ax[0] * ay[1] - ax[1] * ay[0]),
        )

    def _make_parabola_edge(self, seg, plane_obj, label):
        """Oriented ``TopoDS_Edge`` whose ends match the sketch points.

        Start and end are checked on the current focus/vertex parabola
        (always, not only at authoring) at ``point_on_parabola``'s
        default 1e-6 m — OCC's vertex/edge tolerance and the
        solver's max metre-scaled residual. A just-converged solve
        (~1e-8 RMS) is not refused here. ``u0 > u1`` is swapped and
        the edge reversed so OCC does not silently flip orientation;
        ``FirstVertex`` / ``LastVertex`` then use ``cumOri=True`` so
        the reversed edge reports the geometric start and end.
        """
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
        from OCC.Core.TopExp import topexp
        from OCC.Core.TopoDS import topods

        from kenforma.sketch._conic import point_on_parabola

        _k, x0, y0, x1, y1, fx, fy, vx, vy = seg
        focus = (float(fx), float(fy))
        vertex = (float(vx), float(vy))
        start = (float(x0), float(y0))
        end = (float(x1), float(y1))
        if not point_on_parabola(focus, vertex, start):
            raise FeatureBuildError(
                f"loop {label!r}: start is not on the parabola "
                "defined by focus and vertex.")
        if not point_on_parabola(focus, vertex, end):
            raise FeatureBuildError(
                f"loop {label!r}: end is not on the parabola "
                "defined by focus and vertex.")
        curve, u0, u1 = self._parabola_edge_args(seg, plane_obj)
        reversed_trim = u0 > u1
        if reversed_trim:
            u0, u1 = u1, u0
        maker = BRepBuilderAPI_MakeEdge(curve, u0, u1)
        if not maker.IsDone():
            raise RuntimeError(
                f"BRepBuilderAPI_MakeEdge failed for {label!r}")
        built = maker.Edge()
        if reversed_trim:
            built = topods.Edge(built.Reversed())
        want0 = self._project_to_3d(plane_obj, start[0], start[1])
        want1 = self._project_to_3d(plane_obj, end[0], end[1])
        first = BRep_Tool.Pnt(topexp.FirstVertex(built, True))
        last = BRep_Tool.Pnt(topexp.LastVertex(built, True))
        tol = self._PARABOLA_END_TOL_MM

        def _dist(point, xyz):
            return ((point.X() - xyz[0]) ** 2
                    + (point.Y() - xyz[1]) ** 2
                    + (point.Z() - xyz[2]) ** 2) ** 0.5

        if (_dist(first, want0) > tol) or (_dist(last, want1) > tol):
            raise FeatureBuildError(
                f"loop {label!r}: parabola edge end does not match "
                "the sketch point.")
        return built

    @staticmethod
    def _copy_gp_pnt(point):
        """Copy a ``gp_Pnt`` while its owner is still alive."""
        from OCC.Core.gp import gp_Pnt

        return gp_Pnt(float(point.X()), float(point.Y()), float(point.Z()))

    def _bspline_geom_from_nodes(self, points_si, closed, plane_obj):
        """One ``Geom_BSplineCurve`` from Barry–Goldman poles and ``k/n`` knots.

        A closed curve is periodic: ``3n`` poles, distinct knots
        ``k/n`` at multiplicity 3. An open curve is clamped: end
        multiplicity 4 (degree+1) and ``3(n-1)+1`` poles, interior
        knots at ``k/(n-1)`` of multiplicity 3.
        """
        from OCC.Core.Geom import Geom_BSplineCurve
        from OCC.Core.TColgp import TColgp_Array1OfPnt
        from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
        from OCC.Core.gp import gp_Pnt

        from kenforma.sketch._catmull import (
            bezier_spans, periodic_knot_vector, periodic_poles,
        )

        pts = [tuple(float(c) for c in row[:2]) for row in points_si]
        n = len(pts)
        if n < 2:
            raise FeatureBuildError(
                "a points-form B-spline needs at least two nodes"
            )
        if closed:
            poles_si = periodic_poles(pts, closed=True)
            flat = [float(k) for k in periodic_knot_vector(n)]
            knots = []
            mults = []
            index = 0
            while index < len(flat):
                knots.append(flat[index])
                count = 1
                while (index + count < len(flat)
                       and flat[index + count] == flat[index]):
                    count += 1
                mults.append(count)
                index += count
            periodic = True
        else:
            spans = bezier_spans(pts, closed=False)
            poles_si = []
            for b0, b1, b2, _b3 in spans:
                poles_si.extend((b0, b1, b2))
            poles_si.append(spans[-1][3])
            if n == 2:
                knots = [0.0, 1.0]
                mults = [4, 4]
            else:
                knots = [float(k) / float(n - 1) for k in range(n)]
                mults = [4] + [3] * (n - 2) + [4]
            periodic = False
        poles_mm = [
            self._project_to_3d(plane_obj, float(p[0]), float(p[1]))
            for p in poles_si
        ]
        arr = TColgp_Array1OfPnt(1, len(poles_mm))
        for i, xyz in enumerate(poles_mm, 1):
            arr.SetValue(i, gp_Pnt(*xyz))
        karr = TColStd_Array1OfReal(1, len(knots))
        for i, knot in enumerate(knots, 1):
            karr.SetValue(i, float(knot))
        marr = TColStd_Array1OfInteger(1, len(mults))
        for i, mult in enumerate(mults, 1):
            marr.SetValue(i, int(mult))
        return Geom_BSplineCurve(arr, karr, marr, 3, periodic)

    def _vertex_at_xy(self, plane_obj, xy, cache):
        """Shared ``TopoDS_Vertex`` at a sketch-space metre point."""
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
        from OCC.Core.gp import gp_Pnt

        key = (round(float(xy[0]) / 1e-7), round(float(xy[1]) / 1e-7))
        found = cache.get(key)
        if found is not None:
            return found
        xyz = self._project_to_3d(plane_obj, float(xy[0]), float(xy[1]))
        vertex = BRepBuilderAPI_MakeVertex(gp_Pnt(*xyz)).Vertex()
        cache[key] = vertex
        return vertex

    def _closed_bspline_wire(self, points_si, plane_obj):
        """One periodic B-spline edge whose only vertex is ``points[0]``."""
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire

        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.TopExp import topexp

        geom = self._bspline_geom_from_nodes(points_si, True, plane_obj)
        cache = {}
        vertex = self._vertex_at_xy(plane_obj, points_si[0], cache)
        edge = BRepBuilderAPI_MakeEdge(geom, vertex, vertex)
        if not edge.IsDone():
            edge = BRepBuilderAPI_MakeEdge(geom)
        if not edge.IsDone():
            raise FeatureBuildError(
                "BRepBuilderAPI_MakeEdge failed for a periodic B-spline"
            )
        built = edge.Edge()
        first = topexp.FirstVertex(built)
        last = topexp.LastVertex(built)
        at = self._copy_gp_pnt(BRep_Tool.Pnt(first))
        _ = last
        expected = self._project_to_3d(
            plane_obj, float(points_si[0][0]), float(points_si[0][1]))
        if ((at.X() - expected[0]) ** 2
                + (at.Y() - expected[1]) ** 2
                + (at.Z() - expected[2]) ** 2) ** 0.5 > 1e-4:
            raise FeatureBuildError(
                "a closed B-spline edge must have its vertex at points[0]"
            )
        wire = BRepBuilderAPI_MakeWire(built)
        if not wire.IsDone():
            raise FeatureBuildError(
                "BRepBuilderAPI_MakeWire failed for a periodic B-spline"
            )
        return wire.Wire()

    def _bspline_geom_from_bezier_span(self, b0, b1, b2, b3, plane_obj):
        """Degree-3 clamped ``Geom_BSplineCurve`` for one Catmull span."""
        from OCC.Core.Geom import Geom_BSplineCurve
        from OCC.Core.TColgp import TColgp_Array1OfPnt
        from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
        from OCC.Core.gp import gp_Pnt

        poles_mm = [
            self._project_to_3d(plane_obj, float(p[0]), float(p[1]))
            for p in (b0, b1, b2, b3)
        ]
        arr = TColgp_Array1OfPnt(1, 4)
        for i, xyz in enumerate(poles_mm, 1):
            arr.SetValue(i, gp_Pnt(*xyz))
        karr = TColStd_Array1OfReal(1, 2)
        karr.SetValue(1, 0.0)
        karr.SetValue(2, 1.0)
        marr = TColStd_Array1OfInteger(1, 2)
        marr.SetValue(1, 4)
        marr.SetValue(2, 4)
        return Geom_BSplineCurve(arr, karr, marr, 3, False)

    def _style_spline_bspline_geom(self, poles_si, degree, plane_obj):
        """Clamped uniform ``Geom_BSplineCurve`` matching the kernel evaluator."""
        from OCC.Core.Geom import Geom_BSplineCurve
        from OCC.Core.TColgp import TColgp_Array1OfPnt
        from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
        from OCC.Core.gp import gp_Pnt

        from kenforma.sketch._style_spline import unique_knots_and_multiplicities

        poles_mm = [
            self._project_to_3d(plane_obj, float(p[0]), float(p[1]))
            for p in poles_si
        ]
        arr = TColgp_Array1OfPnt(1, len(poles_mm))
        for i, xyz in enumerate(poles_mm, 1):
            arr.SetValue(i, gp_Pnt(*xyz))
        knots, mults = unique_knots_and_multiplicities(
            len(poles_si), int(degree),
        )
        karr = TColStd_Array1OfReal(1, len(knots))
        for i, knot in enumerate(knots, 1):
            karr.SetValue(i, float(knot))
        marr = TColStd_Array1OfInteger(1, len(mults))
        for i, mult in enumerate(mults, 1):
            marr.SetValue(i, int(mult))
        return Geom_BSplineCurve(arr, karr, marr, int(degree), False)

    def _piecewise_closed_bspline_wire(self, points_si, plane_obj):
        """Closed wire of one open B-spline edge per Catmull span.

        A single periodic edge has one vertex. ThruSections cannot pair
        that with an N-vertex polygon, and the mixed solid fails
        ``BRepCheck_Analyzer``. One edge per corresponded node gives
        matching vertices.
        """
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire

        from kenforma.sketch._catmull import bezier_spans

        nodes = [tuple(float(c) for c in row[:2]) for row in points_si]
        if len(nodes) < 3:
            raise FeatureBuildError(
                "a closed piecewise B-spline loft section needs at least "
                "three nodes"
            )
        cache = {}
        maker = BRepBuilderAPI_MakeWire()
        for index, (b0, b1, b2, b3) in enumerate(bezier_spans(nodes, True)):
            start = nodes[index]
            end = nodes[(index + 1) % len(nodes)]
            geom = self._bspline_geom_from_bezier_span(
                b0, b1, b2, b3, plane_obj)
            v0 = self._vertex_at_xy(plane_obj, start, cache)
            v1 = self._vertex_at_xy(plane_obj, end, cache)
            edge = BRepBuilderAPI_MakeEdge(geom, v0, v1)
            if not edge.IsDone():
                raise FeatureBuildError(
                    "BRepBuilderAPI_MakeEdge failed for a piecewise "
                    "B-spline loft span"
                )
            maker.Add(edge.Edge())
        if not maker.IsDone():
            raise FeatureBuildError(
                "BRepBuilderAPI_MakeWire failed for a piecewise "
                "B-spline loft section"
            )
        return maker.Wire()

    def _open_bspline_edge(self, points_si, plane_obj, start_xy, end_xy, cache):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge

        geom = self._bspline_geom_from_nodes(points_si, False, plane_obj)
        v0 = self._vertex_at_xy(plane_obj, start_xy, cache)
        v1 = self._vertex_at_xy(plane_obj, end_xy, cache)
        edge = BRepBuilderAPI_MakeEdge(geom, v0, v1)
        if not edge.IsDone():
            raise FeatureBuildError(
                "BRepBuilderAPI_MakeEdge failed for an open B-spline"
            )
        return edge.Edge()

    def _mixed_spline_wire(self, sk, plane_obj, points_curves):
        """Line edges on the spline end vertices, one closed wire."""
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire

        from kenforma.sketch._catmull import points_to_si
        from kenforma.sketch._spline_loop import (
            profile_open_spline_line_edges, walk_closed_spline_loop,
        )

        edges = profile_open_spline_line_edges(sk, points_curves)
        walked = walk_closed_spline_loop(edges)
        if walked is None:
            return None
        curves_by_name = {curve._name: curve for curve in points_curves}
        cache = {}
        maker = BRepBuilderAPI_MakeWire()
        for name in walked.edge_names:
            curve = curves_by_name.get(name)
            if curve is not None:
                scale = curve._length_to_si(1.0)
                pts = points_to_si(curve._points, scale)
                start = walked.vertices[('spline', name, 'start')]
                end = walked.vertices[('spline', name, 'end')]
                maker.Add(self._open_bspline_edge(
                    pts, plane_obj, start, end, cache))
                continue
            start = walked.vertices[('line', name, 'start')]
            end = walked.vertices[('line', name, 'end')]
            edge = BRepBuilderAPI_MakeEdge(
                self._vertex_at_xy(plane_obj, start, cache),
                self._vertex_at_xy(plane_obj, end, cache),
            )
            if not edge.IsDone():
                raise FeatureBuildError(
                    f"BRepBuilderAPI_MakeEdge failed for line {name!r}"
                )
            maker.Add(edge.Edge())
        if not maker.IsDone():
            raise FeatureBuildError(
                "BRepBuilderAPI_MakeWire failed for a mixed spline loop"
            )
        return maker.Wire()

    def _polygon_wire_from_nodes(self, points_si, plane_obj):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
        from OCC.Core.gp import gp_Pnt

        poly = BRepBuilderAPI_MakePolygon()
        for x, y in points_si:
            xyz = self._project_to_3d(plane_obj, float(x), float(y))
            poly.Add(gp_Pnt(*xyz))
        poly.Close()
        if not poly.IsDone():
            raise FeatureBuildError(
                "BRepBuilderAPI_MakePolygon failed for a corresponded section"
            )
        return poly.Wire()
