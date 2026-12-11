"""Extrude, cut-extrude, frustum and thin-draft evaluation mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError


class EvalExtrudeCoreMixin:
    def _occ_face_for_group(self, group, plane_obj, feature, sketch_name):
        """One ``TopoDS_Face`` for an outer loop and its holes.

        A plain loop keeps the wire orientation the author drew, which
        is what a single polyline, circle, ellipse or line loop used
        to build. A holed face is oriented from the wires themselves,
        each one against the plane normal. A circle is built
        counter-clockwise about that normal. A polygon follows the
        projected sketch order, which is the opposite sense on the XZ
        plane. Judging both from the 2D signed area, or flipping every
        hole together, leaves one of them wound the wrong way, and the
        face comes out invalid. Each wire is reversed on its own:
        the outer counter-clockwise about the normal, each hole the
        other way. ``BRepCheck_Analyzer`` has to accept that face, and
        the face area has to match the sketch area. A miss raises
        ``FeatureBuildError`` rather than a ``RuntimeError`` the
        evaluator would turn into a warning and a missing solid.
        """
        from kenforma.export.sketch_loops import loop_abs_area_m2

        if not group.holes:
            return self._occ_face_from_wire(
                self._occ_wire(group.outer, plane_obj),
                group.outer.label,
            )

        expected_mm2 = (
            loop_abs_area_m2(group.outer)
            - sum(loop_abs_area_m2(hole) for hole in group.holes)
        ) * 1.0e6
        try:
            face = self._occ_holed_face(group, plane_obj)
        except FeatureBuildError:
            raise
        except Exception as exc:
            detail = f'{type(exc).__name__}: {exc}'
            face = None
        else:
            detail = (
                'the face area did not match the sketch, or '
                'BRepCheck_Analyzer rejected the face'
            )
        if face is not None and (
                self._face_area_matches(face, expected_mm2)
                and self._shape_is_valid(face)):
            return face
        raise FeatureBuildError(
            f"'{feature}': sketch {sketch_name!r} profile "
            f"{group.outer.label!r} with {len(group.holes)} hole(s) "
            f"did not build a valid face: {detail}"
        )

    def _occ_holed_face(self, group, plane_obj):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

        normal = self._plane_normal(plane_obj)
        outer = self._occ_wire(group.outer, plane_obj)
        if not self._wire_ccw_about(outer, normal):
            outer = outer.Reversed()
        maker = BRepBuilderAPI_MakeFace(outer)
        if not maker.IsDone():
            raise FeatureBuildError(
                f"BRepBuilderAPI_MakeFace failed for {group.outer.label!r}"
            )
        for hole in group.holes:
            wire = self._occ_wire(hole, plane_obj)
            # A hole runs against the outer, so a wire that is already
            # counter-clockwise about the plane normal is reversed.
            if self._wire_ccw_about(wire, normal):
                wire = wire.Reversed()
            maker.Add(wire)
            if not maker.IsDone():
                raise FeatureBuildError(
                    "BRepBuilderAPI_MakeFace failed adding hole "
                    f"{hole.label!r}"
                )
        return maker.Face()

    @staticmethod
    def _wire_ccw_about(wire, normal) -> bool:
        """True when ``wire`` turns counter-clockwise about ``normal``.

        The sign is the Newell area of samples on the wire, dotted
        with the plane normal. A circle built on that normal and a
        polygon projected onto XZ do not share a 2D winding, so the
        3D wire is what decides the reverse.
        """
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods

        points = []
        explorer = TopExp_Explorer(wire, TopAbs_EDGE)
        while explorer.More():
            curve = BRepAdaptor_Curve(topods.Edge(explorer.Current()))
            first = curve.FirstParameter()
            span = curve.LastParameter() - first
            for frac in (0.0, 0.25, 0.5, 0.75):
                point = curve.Value(first + span * frac)
                points.append((point.X(), point.Y(), point.Z()))
            explorer.Next()
        if len(points) < 3:
            return True
        nx = ny = nz = 0.0
        for index, point in enumerate(points):
            nxt = points[(index + 1) % len(points)]
            nx += (point[1] - nxt[1]) * (point[2] + nxt[2])
            ny += (point[2] - nxt[2]) * (point[0] + nxt[0])
            nz += (point[0] - nxt[0]) * (point[1] + nxt[1])
        return (nx * normal[0] + ny * normal[1] + nz * normal[2]) > 0.0

    @staticmethod
    def _shape_is_valid(shape) -> bool:
        """True when ``BRepCheck_Analyzer`` accepts ``shape``.

        A hole wired the same way as the outer boundary fails this
        check. The builder reverses those wires before the face is
        returned.
        """
        from OCC.Core.BRepCheck import BRepCheck_Analyzer

        try:
            return bool(BRepCheck_Analyzer(shape).IsValid())
        except Exception:
            return False

    @staticmethod
    def _face_area_matches(face, expected_mm2) -> bool:
        """True when the built face has the sketch's area, in mm².

        A hole wired the wrong way round comes back as the outer disc
        (or as outer-plus-hole). That misses by the hole's own area,
        which is far more than a tenth of a percent.
        """
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        props = GProp_GProps()
        brepgprop.SurfaceProperties(face, props)
        actual = abs(float(props.Mass()))
        tol = max(1e-2, abs(expected_mm2) * 1e-3)
        return abs(actual - abs(expected_mm2)) <= tol

    def _occ_face_from_wire(self, wire, label):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

        face = BRepBuilderAPI_MakeFace(wire)
        if not face.IsDone():
            raise RuntimeError(
                f"BRepBuilderAPI_MakeFace failed for {label!r}"
            )
        return face.Face()

    def _occ_wire(self, loop, plane_obj):
        """Closed wire for one loop, in millimetres, on ``plane_obj``."""
        import math

        from OCC.Core.gp import gp_Pnt
        from OCC.Core.GC import GC_MakeArcOfCircle
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakePolygon,
            BRepBuilderAPI_MakeWire,
        )

        if loop.kind == 'circle':
            cx, cy, radius = loop.circle
            center = self._project_to_3d(plane_obj, cx, cy)
            normal = self._plane_normal(plane_obj)
            return self._circular_wire(center, normal, radius * 1000.0)

        if loop.kind == 'ellipse':
            from types import SimpleNamespace
            cx, cy, semi_a, semi_b, ang = loop.ellipse
            ellipse = SimpleNamespace(
                semi_major=semi_a,
                semi_minor=semi_b,
                angle_rad=ang,
                center=SimpleNamespace(x=cx, y=cy),
                name=loop.label,
            )
            return self._elliptical_wire(ellipse, plane_obj)

        if loop.kind == 'polygon':
            poly = BRepBuilderAPI_MakePolygon()
            for seg in loop.segments:
                wx, wy, wz = self._project_to_3d(
                    plane_obj, float(seg[1]), float(seg[2]))
                poly.Add(gp_Pnt(wx, wy, wz))
            poly.Close()
            if not poly.IsDone():
                raise RuntimeError(
                    f"BRepBuilderAPI_MakePolygon failed for {loop.label!r}"
                )
            return poly.Wire()

        maker = BRepBuilderAPI_MakeWire()
        for seg in loop.segments:
            kind = seg[0]
            if kind == 'line':
                p0 = self._project_to_3d(plane_obj, float(seg[1]), float(seg[2]))
                p1 = self._project_to_3d(plane_obj, float(seg[3]), float(seg[4]))
                edge = BRepBuilderAPI_MakeEdge(gp_Pnt(*p0), gp_Pnt(*p1))
            elif kind == 'arc':
                _k, cx, cy, radius, start, sweep = seg
                if abs(sweep) >= 2.0 * math.pi - 1e-6:
                    center = self._project_to_3d(plane_obj, cx, cy)
                    normal = self._plane_normal(plane_obj)
                    wire = self._circular_wire(
                        center, normal, radius * 1000.0)
                    if sweep < 0.0:
                        wire = wire.Reversed()
                    maker.Add(wire)
                    continue
                def _at(angle, cx=cx, cy=cy, radius=radius):
                    return self._project_to_3d(
                        plane_obj,
                        cx + radius * math.cos(angle),
                        cy + radius * math.sin(angle),
                    )
                curve = GC_MakeArcOfCircle(
                    gp_Pnt(*_at(start)),
                    gp_Pnt(*_at(start + 0.5 * sweep)),
                    gp_Pnt(*_at(start + sweep)),
                )
                if not curve.IsDone():
                    raise RuntimeError(
                        f"GC_MakeArcOfCircle failed for {loop.label!r}"
                    )
                edge = BRepBuilderAPI_MakeEdge(curve.Value())
            elif kind == 'conic':
                edge = BRepBuilderAPI_MakeEdge(
                    self._conic_geom(seg, plane_obj))
            elif kind == 'parabola':
                maker.Add(self._make_parabola_edge(seg, plane_obj, loop.label))
                continue
            elif kind == 'style_spline':
                _k, poles, degree, forward = seg
                pts = list(poles)
                if not forward:
                    pts = list(reversed(pts))
                geom = self._style_spline_bspline_geom(
                    pts, int(degree), plane_obj,
                )
                edge = BRepBuilderAPI_MakeEdge(geom)
            else:
                raise RuntimeError(
                    f"loop {loop.label!r} has an unexpected segment {kind!r}"
                )
            if not edge.IsDone():
                raise RuntimeError(
                    f"BRepBuilderAPI_MakeEdge failed for {loop.label!r}"
                )
            maker.Add(edge.Edge())
        if not maker.IsDone():
            raise RuntimeError(
                f"BRepBuilderAPI_MakeWire failed for {loop.label!r}"
            )
        return maker.Wire()

    def _compound_of_faces(self, faces):
        from OCC.Core.BRep import BRep_Builder
        from OCC.Core.TopoDS import TopoDS_Compound

        builder = BRep_Builder()
        compound = TopoDS_Compound()
        builder.MakeCompound(compound)
        for face in faces:
            builder.Add(compound, face)
        return compound

    def _profile_outer_wire(self, face, node, sk):
        """The one wire of a plain profile.

        Loft and sweep consume a single wire. A hole or a second outer
        profile must not be dropped on the floor: the outer wire alone
        would be a different solid, which is the failure this refuses.
        """
        from OCC.Core.BRepTools import breptools
        from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_WIRE
        from OCC.Core.TopExp import TopExp_Explorer

        label = getattr(sk, 'name', '?')
        if face is None or face.ShapeType() != TopAbs_FACE:
            raise FeatureBuildError(
                f"'{node.name}': sketch {label!r} has more than one "
                "outer profile. A loft section or sweep profile is "
                "one closed wire."
            )
        n_wires = 0
        explorer = TopExp_Explorer(face, TopAbs_WIRE)
        while explorer.More():
            n_wires += 1
            explorer.Next()
        if n_wires != 1:
            raise FeatureBuildError(
                f"'{node.name}': sketch {label!r} is a profile with "
                "a hole. A loft or sweep of the outer wire alone "
                "would drop the hole."
            )
        wire = breptools.OuterWire(face)
        if wire is None or wire.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': sketch {label!r} produced no outer "
                "wire, so there is no section to loft or sweep."
            )
        return wire
