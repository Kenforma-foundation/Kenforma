"""Helix, polyline spine and twist-auxiliary wire mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError
from kenforma.export._step.errors import SweepProfileFarFromPath
from kenforma.export._step.errors import SweepProfileHasHole
from kenforma.export._step.errors import SweepProfileNotClosed
from kenforma.export._step.errors import SweepSelfIntersection


class EvalSweepSpineMixin:
    def _general_sweep_profile(self, node, sketch_name, *, allow_open=False):
        """Profile face and outer wire. Raises the item-6 classes."""
        from OCC.Core.BRepTools import breptools
        from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_WIRE
        from OCC.Core.TopExp import TopExp_Explorer

        from kenforma.geometry.sweep_path import (
            has_hole_message, not_closed_message,
        )

        if not sketch_name:
            raise SweepProfileNotClosed(not_closed_message(node.name))
        psk, pplane = self._sketches_by_name.get(sketch_name, (None, None))
        if psk is None:
            raise FeatureBuildError(
                f"'{node.name}': section {sketch_name!r} is not a "
                "sketch in this part, so there is no profile to sweep."
            )
        if allow_open and self._sketch_is_open_thin_profile(psk):
            return psk, pplane, None, self._open_wire(
                psk, pplane, node, role='profile')
        try:
            face = self._sketch_to_face(psk, pplane, node)
        except FeatureBuildError:
            raise SweepProfileNotClosed(not_closed_message(node.name))
        except Exception as exc:
            raise SweepProfileNotClosed(not_closed_message(node.name)) from exc
        if face is None or face.ShapeType() != TopAbs_FACE:
            raise SweepProfileNotClosed(not_closed_message(node.name))
        n_wires = 0
        explorer = TopExp_Explorer(face, TopAbs_WIRE)
        while explorer.More():
            n_wires += 1
            explorer.Next()
        if n_wires > 1:
            raise SweepProfileHasHole(has_hole_message(node.name))
        if n_wires < 1:
            raise SweepProfileNotClosed(not_closed_message(node.name))
        wire = breptools.OuterWire(face)
        if wire is None or wire.IsNull():
            raise SweepProfileNotClosed(not_closed_message(node.name))
        return psk, pplane, face, wire

    def _face_from_closed_wire(self, wire, node):
        """Face of a closed thin-strip wire. Refuses if the face cannot be built."""
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
        from OCC.Core.TopAbs import TopAbs_FACE

        from kenforma.geometry.sweep_path import THIN_FACE

        refused = FeatureBuildError(THIN_FACE.format(name=node.name))
        if wire is None or wire.IsNull():
            raise refused
        maker = BRepBuilderAPI_MakeFace(wire, True)
        if not maker.IsDone():
            raise refused
        face = maker.Face()
        if face is None or face.IsNull() or face.ShapeType() != TopAbs_FACE:
            raise refused
        return face

    def _refuse_profile_far_from_path(self, node, spine, face):
        from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
        from OCC.Core.BRepTools import BRepTools_WireExplorer
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import topexp
        from OCC.Core.TopoDS import topods

        from kenforma.geometry.sweep_path import (
            PROFILE_DISTANCE_LIMIT_M, far_from_path_message,
        )

        try:
            # pythonocc-core 8.0.1 wraps FirstVertex for Edge only.
            if spine.ShapeType() == TopAbs_EDGE:
                vertex = topexp.FirstVertex(topods.Edge(spine))
            else:
                explorer = BRepTools_WireExplorer(spine)
                vertex = explorer.CurrentVertex()
            extrema = BRepExtrema_DistShapeShape(vertex, face)
            extrema.Perform()
            if not extrema.IsDone() or extrema.NbSolution() == 0:
                raise SweepProfileFarFromPath(far_from_path_message(node.name))
            gap_m = max(0.0, float(extrema.Value()) / 1000.0)
        except SweepProfileFarFromPath:
            raise
        except Exception as exc:
            raise SweepProfileFarFromPath(
                far_from_path_message(node.name)) from exc
        if gap_m > PROFILE_DISTANCE_LIMIT_M:
            raise SweepProfileFarFromPath(far_from_path_message(node.name))

    def _refuse_self_intersecting_sweep(self, node, shape):
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Check

        from kenforma.geometry.sweep_path import self_intersection_message

        check = BRepAlgoAPI_Check(shape)
        if hasattr(check, 'Perform'):
            check.Perform()
        if not check.IsValid():
            raise SweepSelfIntersection(self_intersection_message(node.name))

    def _orientation_postcheck(self, node, params, face, spine):
        """O2: sample the section at most four times and check the law.

        The sample angles are ``orientation_postcheck_samples`` (tilt
        axis, opposite, and ±90°). At each sample the profile-face
        normal must be defined. A profile in the path's plane
        (``|n · T_start|`` under ``ORIENTATION_DEGENERATE_DOT``) is
        refused. A finite tilt is not: the spec's XZ helix volume is
        ``area · cos γ · L`` with no bound on ``γ``.
        """
        import math

        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.BRepLProp import BRepLProp_SLProps
        from OCC.Core.TopAbs import TopAbs_REVERSED

        from kenforma.geometry.sweep_path import (
            ORIENTATION_DEGENERATE_DOT,
            ORIENTATION_MISMATCH,
            orientation_postcheck_samples,
        )

        tilt = float((params or {}).get('tilt_axis_deg') or 0.0)
        samples = orientation_postcheck_samples(tilt)
        self._last_orientation_samples = samples
        expected = self._spine_start_tangent(spine)
        if expected is None or face is None:
            raise FeatureBuildError(ORIENTATION_MISMATCH.format(name=node.name))
        surface = BRepAdaptor_Surface(face, True)
        umin, umax = surface.FirstUParameter(), surface.LastUParameter()
        vmin, vmax = surface.FirstVParameter(), surface.LastVParameter()
        mid_u = 0.5 * (umin + umax)
        mid_v = 0.5 * (vmin + vmax)
        du = 0.25 * (umax - umin)
        dv = 0.25 * (vmax - vmin)
        for angle in samples:
            rad = math.radians(angle)
            u = mid_u + du * math.cos(rad)
            v = mid_v + dv * math.sin(rad)
            sl = BRepLProp_SLProps(surface, u, v, 1, 1e-6)
            if not sl.IsNormalDefined():
                raise FeatureBuildError(
                    ORIENTATION_MISMATCH.format(name=node.name))
            normal = sl.Normal()
            direction = (normal.X(), normal.Y(), normal.Z())
            if face.Orientation() == TopAbs_REVERSED:
                direction = tuple(-component for component in direction)
            length = math.hypot(*direction)
            if length < 1e-12:
                raise FeatureBuildError(
                    ORIENTATION_MISMATCH.format(name=node.name))
            hat = tuple(component / length for component in direction)
            if abs(sum(hat[i] * expected[i] for i in range(3))) < (
                    ORIENTATION_DEGENERATE_DOT):
                raise FeatureBuildError(
                    ORIENTATION_MISMATCH.format(name=node.name))
        return samples

    def _spine_start_tangent(self, spine):
        """Unit tangent of ``spine`` at the start of the first edge.

        ``BRepAdaptor_Curve.FirstParameter`` is the geometric start.
        A ``REVERSED`` first edge starts at ``LastParameter`` and
        travels against the geometric tangent, so that parameter is
        used and the tangent is flipped.
        """
        import math

        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        from OCC.Core.BRepLProp import BRepLProp_CLProps
        from OCC.Core.BRepTools import BRepTools_WireExplorer
        from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_REVERSED
        from OCC.Core.TopoDS import topods

        if spine is None:
            return None
        if spine.ShapeType() == TopAbs_EDGE:
            edge = topods.Edge(spine)
        else:
            explorer = BRepTools_WireExplorer(spine)
            if not explorer.More():
                return None
            edge = explorer.Current()
        curve = BRepAdaptor_Curve(edge)
        reversed_edge = edge.Orientation() == TopAbs_REVERSED
        param = (
            curve.LastParameter() if reversed_edge
            else curve.FirstParameter()
        )
        sl = BRepLProp_CLProps(curve, param, 1, 1e-6)
        if not sl.IsTangentDefined():
            return None
        from OCC.Core.gp import gp_Dir
        tangent = gp_Dir()
        sl.Tangent(tangent)
        direction = (float(tangent.X()), float(tangent.Y()), float(tangent.Z()))
        if reversed_edge:
            direction = tuple(-component for component in direction)
        length = math.hypot(*direction)
        if length < 1e-12:
            return None
        return tuple(component / length for component in direction)

    def _helix_wire_from_params(self, params):
        """Cylinder or cone UV helix edge, then ``BuildCurve3d(1e-7, C2, 14)``.

        Returns the helix edge. ``TopExp.LastVertex`` on that edge is
        the path end. The spine caller wraps it as a wire for
        MakePipeShell. pythonocc-core 8.0.1 takes
        ``Geom_ConicalSurface(Ax3, Ang, Radius)``.
        """
        import math

        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
        from OCC.Core.BRepLib import breplib
        from OCC.Core.GCE2d import GCE2d_MakeSegment
        from OCC.Core.Geom import Geom_ConicalSurface, Geom_CylindricalSurface
        from OCC.Core.GeomAbs import GeomAbs_C2
        from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt, gp_Pnt2d

        from kenforma.geometry.sweep_path import (
            BUILD_CURVE3D_MAX_DEGREE, BUILD_CURVE3D_TOLERANCE,
        )

        radius = float(params['radius_si']) * 1000.0
        pitch = float(params['pitch_si']) * 1000.0
        turns = float(params['turns'])
        hand = params.get('hand') or 'right'
        end_radius = params.get('end_radius_si')
        sign = 1.0 if hand == 'right' else -1.0
        theta = sign * 2.0 * math.pi * turns
        axis = gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
        if end_radius is None:
            surface = Geom_CylindricalSurface(axis, radius)
            v_end = pitch * turns
        else:
            radius1 = float(end_radius) * 1000.0
            height = pitch * turns
            semi = math.atan((radius1 - radius) / height)
            surface = Geom_ConicalSurface(axis, semi, radius)
            v_end = math.hypot(height, radius1 - radius)
        segment = GCE2d_MakeSegment(
            gp_Pnt2d(0.0, 0.0), gp_Pnt2d(theta, v_end)).Value()
        edge = BRepBuilderAPI_MakeEdge(segment, surface).Edge()
        breplib.BuildCurve3d(
            edge, BUILD_CURVE3D_TOLERANCE, GeomAbs_C2,
            BUILD_CURVE3D_MAX_DEGREE)
        return edge

    def _polyline_wire_from_params(self, params):
        """Open ``MakePolygon`` through the stored SI points, in mm.

        A path from ``Part.pipe_run`` also stores ``bend_radius_si``;
        its corners become tangent ``GC_MakeArcOfCircle`` bends.
        """
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
        from OCC.Core.gp import gp_Pnt

        if params.get('bend_radius_si'):
            return self._filleted_polyline_wire(params)
        polygon = BRepBuilderAPI_MakePolygon()
        for point in params.get('points_si') or ():
            polygon.Add(gp_Pnt(
                float(point[0]) * 1000.0,
                float(point[1]) * 1000.0,
                float(point[2]) * 1000.0,
            ))
        if not polygon.IsDone():
            raise FeatureBuildError('polyline path did not make a wire')
        return polygon.Wire()

    @staticmethod
    def _filleted_polyline_wire(params):
        """G1 wire of straight legs and arc bends, in mm (pipe_run)."""
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.GC import GC_MakeArcOfCircle
        from OCC.Core.gp import gp_Pnt

        from kenforma.routing.weldment import RouteError, fillet_route

        def pnt(p):
            return gp_Pnt(p[0] * 1000.0, p[1] * 1000.0, p[2] * 1000.0)

        try:
            segments = fillet_route(
                params.get('points_si') or (), params['bend_radius_si'])
        except RouteError as exc:
            raise FeatureBuildError(f'pipe run path: {exc}') from exc
        wire = BRepBuilderAPI_MakeWire()
        for seg in segments:
            if seg.kind == 'arc':
                maker = GC_MakeArcOfCircle(
                    pnt(seg.start), pnt(seg.mid), pnt(seg.end))
                if not maker.IsDone():
                    raise FeatureBuildError(
                        'pipe run path: GC_MakeArcOfCircle was not done')
                edge = BRepBuilderAPI_MakeEdge(maker.Value())
            else:
                edge = BRepBuilderAPI_MakeEdge(pnt(seg.start), pnt(seg.end))
            if not edge.IsDone():
                raise FeatureBuildError('pipe run path: an edge failed')
            wire.Add(edge.Edge())
        if not wire.IsDone():
            raise FeatureBuildError('pipe run path did not make a wire')
        return wire.Wire()

    @staticmethod
    def _wire_edge_count(spine):
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import TopExp_Explorer

        count = 0
        explorer = TopExp_Explorer(spine, TopAbs_EDGE)
        while explorer.More():
            count += 1
            explorer.Next()
        return count
