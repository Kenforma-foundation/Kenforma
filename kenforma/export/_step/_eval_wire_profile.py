"""Sketch arc/circle/ellipse/polygon profile wire construction mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError


class EvalWireProfileMixin:
    def _checked_profile_face(self, wire, feature, sketch_name, label):
        """``MakeFace`` then ``BRepCheck_Analyzer``. Degenerate faces raise."""
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

        maker = BRepBuilderAPI_MakeFace(wire)
        if not maker.IsDone():
            raise FeatureBuildError(
                f"'{feature}': sketch {sketch_name!r} profile {label!r} "
                "did not build a face."
            )
        face = maker.Face()
        area = self._face_area_mm2(face)
        if area <= 1e-9 or not self._shape_is_valid(face):
            raise FeatureBuildError(
                f"'{feature}': sketch {sketch_name!r} profile {label!r} "
                f"failed BRepCheck_Analyzer (area {area:.6g} mm²)."
            )
        return face

    def _points_curve_face(self, points_si, closed, plane_obj, *,
                           feature, sketch_name, label):
        """Build and check a face from a node list. Used by OCC tests."""
        if closed:
            wire = self._closed_bspline_wire(points_si, plane_obj)
        else:
            raise FeatureBuildError(
                f"'{feature}': sketch {sketch_name!r} profile {label!r} "
                "is an open curve with no closing lines."
            )
        return self._checked_profile_face(wire, feature, sketch_name, label)

    def _refuse_unconsumed_spline_entities(self, sk, node, consumed_ids):
        """Defence in depth: leftover profile entities must not drop."""
        from kenforma.sketch._spline_loop import (
            leftover_boundary_records, leftover_is_other_closed_loop,
        )

        leftover = leftover_boundary_records(sk, consumed_ids)
        if not leftover:
            return
        feature = getattr(node, 'name', None) or getattr(sk, 'name', '?')
        label = getattr(sk, 'name', '?')
        collections = {collection for collection, _entity in leftover}
        if leftover_is_other_closed_loop(leftover) and (
                collections & {'_arcs', '_circles', '_ellipses'}):
            raise FeatureBuildError(
                f"'{feature}': sketch {label!r} is a profile with "
                "a hole. A loft or sweep of the outer wire alone "
                "would drop the hole."
            )
        if leftover_is_other_closed_loop(leftover):
            raise FeatureBuildError(
                f"'{feature}': sketch {label!r} has more than one "
                "outer profile. A loft section or sweep profile is "
                "one closed wire."
            )
        raise FeatureBuildError(
            f"'{feature}': sketch {label!r} has extra profile "
            "geometry that this spline face does not consume. "
            "Remove the extra entities or join them into one loop."
        )

    def _spline_profile_face(self, sk, plane_obj, node=None):
        """Curve branch of ``_sketch_to_face``, or ``None``.

        One closed ``curve_points`` is a periodic edge. An open spline
        plus lines that ``walk_closed_spline_loop`` reports as one
        cycle is a mixed wire. Construction curves are not profile
        edges. Multi-loop sketches are refused at authoring. Any
        leftover non-construction entity is refused here as well.
        """
        from kenforma.sketch._catmull import points_to_si
        from kenforma.sketch._spline_loop import (
            consumed_spline_profile_ids, profile_curves,
            profile_open_spline_line_edges, walk_closed_spline_loop,
        )

        feature = getattr(node, 'name', None) or getattr(sk, 'name', '?')
        sketch_name = getattr(sk, 'name', '?') or '?'
        points, _callables = profile_curves(sk)
        if not points:
            return None
        closed = [curve for curve in points if curve._closed]
        if closed:
            self._refuse_unconsumed_spline_entities(
                sk, node,
                consumed_spline_profile_ids(sk, closed_curve=closed[0]),
            )
            curve = closed[0]
            scale = curve._length_to_si(1.0)
            pts = points_to_si(curve._points, scale)
            return self._points_curve_face(
                pts, True, plane_obj,
                feature=feature, sketch_name=sketch_name, label=curve._name,
            )
        if not getattr(sk, '_lines', None):
            from kenforma.sketch._spline_loop import two_open_spline_loop
            found = two_open_spline_loop(sk)
            if found is None:
                return None
            _opened, walked = found
            self._refuse_unconsumed_spline_entities(
                sk, node,
                consumed_spline_profile_ids(sk, walked=walked),
            )
            wire = self._mixed_spline_wire(sk, plane_obj, points)
            if wire is None:
                return None
            return self._checked_profile_face(
                wire, feature, sketch_name, points[0]._name,
            )
        edges = profile_open_spline_line_edges(sk, points)
        walked = walk_closed_spline_loop(edges)
        if walked is None:
            return None
        self._refuse_unconsumed_spline_entities(
            sk, node,
            consumed_spline_profile_ids(sk, walked=walked),
        )
        wire = self._mixed_spline_wire(sk, plane_obj, points)
        if wire is None:
            return None
        return self._checked_profile_face(
            wire, feature, sketch_name, points[0]._name,
        )

    def _sketch_to_face(self, sk, plane_obj, node=None):
        """Build planar OCC face(s) from every closed loop in a sketch.

        A points-form curve is the first branch: one periodic B-spline
        edge, or a mixed line-and-spline wire whose line edges share
        the spline end vertices. Loops otherwise are line/arc chains,
        full circles, ellipses and closed polylines. Nesting is by
        containment: the outermost loop is an outer boundary, a loop
        inside it is a hole, and a loop inside a hole is an island
        (its own face), by even-odd depth. Disjoint outer profiles
        are separate faces. One face comes back as a ``TopoDS_Face``.
        Several faces come back as a compound, which
        ``BRepPrimAPI_MakePrism`` and ``MakeRevol`` sweep together.

        A loop that crosses or overlaps another, including a circle
        tangent to another loop, or a line/arc chain that does not
        close, raises ``FeatureBuildError`` naming those loops and the
        feature. A second closed loop beside a spline is refused at
        authoring rather than classified. Continuing would export a
        different solid, so the evaluator does not turn that into a
        warning.

        Containment is not a bounding box and not a walk of wire
        vertices. A closed circle, ellipse, or B-spline is one edge
        with a single vertex, so that walk collapses. Crossing is the
        wire-to-wire distance from ``BRepExtrema_DistShapeShape``:
        at or below 1e-5 mm the wires touch or cross. Only a pair
        with a real gap is then nested. The smaller wire is sampled
        on the curve, at a quarter, a half and three quarters of each
        edge's parameter range, and those points are classified with
        ``BRepClass_FaceClassifier`` on the larger face. Inside is a
        hole or an island, by even-odd depth.

        An open curve beside a real profile stays a reference. A
        closed curve is refused before any face is built.
        """
        from kenforma.export.sketch_loops import (
            ClassifiedFace,
            closed_profile_loops,
            nest_loops,
        )

        feature = getattr(node, 'name', None) or getattr(sk, 'name', '?')
        sketch_name = getattr(sk, 'name', '?') or '?'
        spline_face = self._spline_profile_face(sk, plane_obj, node)
        if spline_face is not None:
            return spline_face
        loops = closed_profile_loops(sk, feature=feature)
        if len(loops) == 1:
            groups = (ClassifiedFace(outer=loops[0], holes=()),)
        else:
            built = {}
            for loop in loops:
                wire = self._occ_wire(loop, plane_obj)
                built[id(loop)] = (
                    wire,
                    self._occ_face_from_wire(wire, loop.label),
                )

            def relate(left, right, built=built):
                return self._containment_by_classifier(left, right, built)

            groups = nest_loops(
                loops, feature=feature, sketch_name=sketch_name,
                relate=relate)
        faces = [
            self._occ_face_for_group(
                group, plane_obj, feature, sketch_name)
            for group in groups
        ]
        if len(faces) == 1:
            return faces[0]
        return self._compound_of_faces(faces)

    def _containment_by_classifier(self, left, right, built):
        """``a_inside_b``, ``b_inside_a``, ``disjoint`` or ``intersect``.

        The decision is ``_relate_wires``. A wire-to-wire distance at
        or below tolerance is an intersection before any point is
        classified, so a closed spline that crosses between the
        sample parameters is still a crossing. Curve samples of the
        smaller wire on the larger face decide containment only when
        the wires have a gap.
        """
        from kenforma.export.sketch_loops import loops_touch

        if loops_touch(left, right):
            return 'intersect'
        wire_a, face_a = built[id(left)]
        wire_b, face_b = built[id(right)]
        return self._relate_wires(wire_a, face_a, wire_b, face_b)

    def _relate_wires(self, wire_a, face_a, wire_b, face_b):
        """Containment of two built wires, without using their vertices.

        A closed circle, ellipse, or B-spline has one vertex, so a
        vertex test cannot see a crossing. ``BRepExtrema`` distance
        is that test, and it runs before the samples. The samples
        then say which wire is inside the other. Three parameters
        per edge are not enough to notice a spline that leaves a
        circle between them; a distance of zero does.
        """
        if self._wires_meet(wire_a, wire_b):
            return 'intersect'
        area_a = self._face_area_mm2(face_a)
        area_b = self._face_area_mm2(face_b)
        if area_a <= area_b:
            smaller, larger, contained = wire_a, face_b, 'a_inside_b'
        else:
            smaller, larger, contained = wire_b, face_a, 'b_inside_a'
        state = self._wire_against_face(smaller, larger)
        if state == 'in':
            return contained
        if state == 'intersect':
            return 'intersect'
        return 'disjoint'

    def _wire_against_face(self, wire, face) -> str:
        """``in``, ``out`` or ``intersect`` for ``wire`` against ``face``."""
        saw_in = False
        saw_out = False
        for point in self._curve_samples(wire):
            where = self._classify_point3d(face, point)
            if where in ('on', 'unknown'):
                return 'intersect'
            if where == 'in':
                saw_in = True
            elif where == 'out':
                saw_out = True
        if saw_in and saw_out:
            return 'intersect'
        if saw_in:
            return 'in'
        return 'out'

    @staticmethod
    def _wires_meet(wire_a, wire_b) -> bool:
        """True when the wires touch or cross.

        ``BRepExtrema_DistShapeShape`` measures the gap. Distance at
        or below 1e-5 mm — the same tolerance as
        ``BRepClass_FaceClassifier`` — is a touch or a crossing, and
        the caller raises the named overlap error. A closed spline
        can cross a circle between the three sample parameters and
        still have every sample inside; the distance is zero there.
        A failed extrema is not treated as a gap.
        """
        from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape

        extrema = BRepExtrema_DistShapeShape(wire_a, wire_b)
        extrema.Perform()
        if not extrema.IsDone() or extrema.NbSolution() == 0:
            return True
        return float(extrema.Value()) <= 1e-5

    @staticmethod
    def _curve_samples(wire):
        """Points on each edge at 1/4, 1/2 and 3/4 of its parameter.

        The endpoints are one vertex on a closed circle, ellipse, or
        B-spline, so they are not the sample. The mid-parameter point
        is on the curve and is not that vertex.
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
            last = curve.LastParameter()
            span = last - first
            for frac in (0.25, 0.5, 0.75):
                points.append(curve.Value(first + span * frac))
            explorer.Next()
        return points

    @staticmethod
    def _face_area_mm2(face) -> float:
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        props = GProp_GProps()
        brepgprop.SurfaceProperties(face, props)
        return abs(float(props.Mass()))

    @staticmethod
    def _classify_point3d(face, point) -> str:
        """``in``, ``out``, ``on`` or ``unknown`` for a millimetre point.

        The tolerance is 1e-5 mm: a hole that clears its wall is
        inside, and a point that sits on the wire is on it.
        """
        from OCC.Core.BRepClass import BRepClass_FaceClassifier
        from OCC.Core.TopAbs import TopAbs_IN, TopAbs_ON, TopAbs_OUT

        classifier = BRepClass_FaceClassifier()
        classifier.Perform(face, point, 1e-5)
        state = classifier.State()
        if state == TopAbs_IN:
            return 'in'
        if state == TopAbs_ON:
            return 'on'
        if state == TopAbs_OUT:
            return 'out'
        return 'unknown'
