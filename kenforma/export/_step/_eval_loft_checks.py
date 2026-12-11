"""Loft guide precheck, postcheck and validity helper mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError


class EvalLoftChecksMixin:
    def _shape_distance_mm(self, shape_a, shape_b):
        from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape

        extrema = BRepExtrema_DistShapeShape(shape_a, shape_b)
        extrema.Perform()
        if not extrema.IsDone() or extrema.NbSolution() == 0:
            return float('inf')
        return max(0.0, float(extrema.Value()))

    def _point_to_shape_mm(self, point_mm, shape):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
        from OCC.Core.gp import gp_Pnt

        vertex = BRepBuilderAPI_MakeVertex(
            gp_Pnt(float(point_mm[0]), float(point_mm[1]), float(point_mm[2]))
        ).Vertex()
        return self._shape_distance_mm(vertex, shape)

    def _sample_wire_mm(self, wire, count):
        from OCC.Core.BRepAdaptor import BRepAdaptor_CompCurve

        curve = BRepAdaptor_CompCurve(wire)
        first = float(curve.FirstParameter())
        last = float(curve.LastParameter())
        if count <= 1:
            pnt = curve.Value(first)
            return [(float(pnt.X()), float(pnt.Y()), float(pnt.Z()))]
        points = []
        span = last - first
        for i in range(count):
            pnt = curve.Value(first + span * i / (count - 1))
            points.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
        return points

    def _gap_exceeds_limit(self, gap, limit):
        return gap > limit * (1.0 + self._LOFT_GAP_EPS)

    def _loft_solid_skin(self, shape):
        """Outer shell (or face compound). Interior points are not distance 0."""
        from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SHELL
        from OCC.Core.TopExp import TopExp_Explorer

        try:
            shells = TopExp_Explorer(shape, TopAbs_SHELL)
            if shells.More():
                return shells.Current()
            from OCC.Core.BRep import BRep_Builder
            from OCC.Core.TopoDS import TopoDS_Compound

            builder = BRep_Builder()
            compound = TopoDS_Compound()
            builder.MakeCompound(compound)
            faces = TopExp_Explorer(shape, TopAbs_FACE)
            n = 0
            while faces.More():
                builder.Add(compound, faces.Current())
                n += 1
                faces.Next()
            if n:
                return compound
        except Exception:
            pass
        return shape

    @staticmethod
    def _loft_shape_is_solid(shape):
        """True when ``shape`` is a solid or contains one. No BRepCheck."""
        try:
            from OCC.Core.TopAbs import TopAbs_SOLID
            from OCC.Core.TopExp import TopExp_Explorer

            if shape.ShapeType() == TopAbs_SOLID:
                return True
            return bool(TopExp_Explorer(shape, TopAbs_SOLID).More())
        except Exception:
            return False

    def _loft_positive_orientation(self, shape):
        """Flip a negative-volume loft so the gate sees a forward solid.

        ThruSections of a bent stack can emit a BRepCheck-valid solid
        whose signed GProp mass is negative. ``shape.Reversed()`` flips
        the sign. A null or zero-volume shape is left for the gate.
        """
        if shape is None or getattr(shape, 'IsNull', lambda: True)():
            return shape
        if self._solid_volume(shape) < 0.0:
            return shape.Reversed()
        return shape

    def _require_loft_result_valid(self, node, shape):
        """One BRepCheck, closed shells, and a forward positive-volume solid.

        Called once per loft, at ``_apply_feature``. ``BRep_Tool.IsClosed``
        counts free edges modulo 2; BRepCheck is the non-manifold guard.
        Stored ``Closed()`` flags are not consulted. A reversed or
        negative-volume solid is refused even when BRepCheck is valid.
        """
        if shape is None or getattr(shape, 'IsNull', lambda: True)():
            raise FeatureBuildError(
                f"'{node.name}': loft contributed no solid."
            )
        if not self._loft_shape_is_solid(shape):
            raise FeatureBuildError(
                f"'{node.name}': loft contributed no solid."
            )
        try:
            from OCC.Core.BRepCheck import BRepCheck_Analyzer
            valid = BRepCheck_Analyzer(shape).IsValid()
        except Exception:
            valid = False
        if not valid:
            raise FeatureBuildError(
                f"'{node.name}': loft is not a valid solid."
            )
        try:
            from OCC.Core.BRep import BRep_Tool
            from OCC.Core.TopAbs import TopAbs_SHELL
            from OCC.Core.TopExp import TopExp_Explorer

            shells = TopExp_Explorer(shape, TopAbs_SHELL)
            found = False
            while shells.More():
                found = True
                shell = shells.Current()
                if not bool(BRep_Tool.IsClosed(shell)):
                    raise FeatureBuildError(
                        f"'{node.name}': loft is not closed."
                    )
                shells.Next()
            if not found:
                raise FeatureBuildError(
                    f"'{node.name}': loft is not closed."
                )
        except FeatureBuildError:
            raise
        except Exception:
            raise FeatureBuildError(
                f"'{node.name}': loft is not closed."
            ) from None
        # Signed GProp mass is the orientation check. A sewn or
        # ThruSections solid often carries TopAbs_REVERSED while the
        # volume is still positive; shape.Reversed() flips the sign.
        volume = self._solid_volume(shape)
        if volume <= 0.0:
            raise FeatureBuildError(
                f"'{node.name}': loft is reversed."
            )

    def _require_guided_loft_valid(self, node, shape):
        """BRepCheck, closure, and solid-type on the guided post-check."""
        self._require_loft_result_valid(node, shape)

    def _circle_centre_mm(self, extracted_item, sk, plane_obj):
        if extracted_item is not None and extracted_item[0] == 'analytic':
            profile = extracted_item[1]
            return tuple(float(c) for c in profile.centre)
        circles = list(getattr(sk, '_circles', {}).values())
        if len(circles) != 1:
            return None
        circle = circles[0]
        return self._project_to_3d(
            plane_obj,
            float(circle._center._x_si),
            float(circle._center._y_si),
        )

    def _circle_radius_mm(self, extracted_item, sk):
        if extracted_item is not None and extracted_item[0] == 'analytic':
            return float(extracted_item[1].radius)
        circles = list(getattr(sk, '_circles', {}).values())
        if len(circles) != 1:
            return None
        return float(circles[0]._radius_si) * 1000.0

    def _loft_guide_precheck(self, node, sections, extracted, wires, guide, guide_name):
        limit = self._LOFT_PRE_LIMIT_MM
        samples = self._sample_wire_mm(guide, 2)
        for end, (sk, _plane), wire in (
                (samples[0], sections[0], wires[0]),
                (samples[-1], sections[-1], wires[-1])):
            gap = self._point_to_shape_mm(end, wire)
            if self._gap_exceeds_limit(gap, limit):
                raise FeatureBuildError(
                    f"'{node.name}': guide '{guide_name}' does not touch "
                    f"section '{sk.name}' (distance {self._fmt_measured(gap, limit)} mm, "
                    "limit 1e-4 mm)."
                )
        for (sk, _plane_obj), item, wire in zip(sections, extracted, wires):
            if item is not None and item[0] == 'analytic':
                gap = self._shape_distance_mm(wire, guide)
            elif item is not None and item[0] == 'two_spline':
                nodes_3d = [pt for side in item[2] for pt in side]
                gap = min(self._point_to_shape_mm(pt, guide) for pt in nodes_3d)
            elif item is not None:
                _kind, _nodes_2d, nodes_3d = item
                gap = min(self._point_to_shape_mm(pt, guide) for pt in nodes_3d)
            else:
                gap = self._shape_distance_mm(wire, guide)
            if self._gap_exceeds_limit(gap, limit):
                raise FeatureBuildError(
                    f"'{node.name}': guide '{guide_name}' does not touch "
                    f"section '{sk.name}' (distance {self._fmt_measured(gap, limit)} mm, "
                    "limit 1e-4 mm)."
                )

    def _tilted_circle_samples_mm(self, centre, normal, radius, spine_dir):
        import math

        nx, ny, nz = (float(c) for c in normal)
        sx, sy, sz = (float(c) for c in spine_dir)
        tilt = (
            ny * sz - nz * sy,
            nz * sx - nx * sz,
            nx * sy - ny * sx,
        )
        length = math.sqrt(tilt[0] ** 2 + tilt[1] ** 2 + tilt[2] ** 2)
        if length < 1e-15:
            if abs(nx) < 0.9:
                other = (1.0, 0.0, 0.0)
            else:
                other = (0.0, 1.0, 0.0)
            tilt = (
                ny * other[2] - nz * other[1],
                nz * other[0] - nx * other[2],
                nx * other[1] - ny * other[0],
            )
            length = math.sqrt(tilt[0] ** 2 + tilt[1] ** 2 + tilt[2] ** 2)
        if length < 1e-15:
            return []
        t_hat = (tilt[0] / length, tilt[1] / length, tilt[2] / length)
        perp = (
            ny * t_hat[2] - nz * t_hat[1],
            nz * t_hat[0] - nx * t_hat[2],
            nx * t_hat[1] - ny * t_hat[0],
        )
        plen = math.sqrt(perp[0] ** 2 + perp[1] ** 2 + perp[2] ** 2)
        if plen < 1e-15:
            return []
        p_hat = (perp[0] / plen, perp[1] / plen, perp[2] / plen)
        cx, cy, cz = (float(c) for c in centre)
        r = float(radius)
        return [
            (cx + r * t_hat[0], cy + r * t_hat[1], cz + r * t_hat[2]),
            (cx - r * t_hat[0], cy - r * t_hat[1], cz - r * t_hat[2]),
            (cx + r * p_hat[0], cy + r * p_hat[1], cz + r * p_hat[2]),
            (cx - r * p_hat[0], cy - r * p_hat[1], cz - r * p_hat[2]),
        ]

    def _spine_dir_mm(self, centres):
        if len(centres) < 2:
            return (0.0, 0.0, 1.0)
        dx = centres[-1][0] - centres[0][0]
        dy = centres[-1][1] - centres[0][1]
        dz = centres[-1][2] - centres[0][2]
        return (dx, dy, dz)

    def _solid_volume_mm3(self, shape):
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)
        return float(props.Mass())

    def _loft_guide_postcheck(
        self, node, shape, sections, extracted, wires, guide, *, polygon,
    ):
        if shape is None or shape.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': loft guide produced non-positive volume "
                "(0 mm^3)."
            )
        volume = self._solid_volume_mm3(shape)
        if volume <= 0.0:
            raise FeatureBuildError(
                f"'{node.name}': loft guide produced non-positive volume "
                f"({self._fmt_measured(volume, 0.0)} mm^3)."
            )
        limit = self._LOFT_POST_LIMIT_MM
        skin = self._loft_solid_skin(shape)
        farthest = 0.0
        for point in self._sample_wire_mm(guide, 21):
            farthest = max(farthest, self._point_to_shape_mm(point, skin))
        if polygon:
            for item in extracted:
                if item is None or item[0] == 'analytic':
                    continue
                for point in item[2]:
                    farthest = max(farthest, self._point_to_shape_mm(point, skin))
        else:
            centres = []
            for (sk, plane_obj), item in zip(sections, extracted):
                centre = self._circle_centre_mm(item, sk, plane_obj)
                if centre is not None:
                    centres.append(centre)
            spine_dir = self._spine_dir_mm(centres)
            for (sk, plane_obj), item in zip(sections, extracted):
                centre = self._circle_centre_mm(item, sk, plane_obj)
                radius = self._circle_radius_mm(item, sk)
                if centre is None or radius is None:
                    continue
                normal = self._plane_normal(plane_obj)
                for point in self._tilted_circle_samples_mm(
                        centre, normal, radius, spine_dir):
                    farthest = max(farthest, self._point_to_shape_mm(point, skin))
        if self._gap_exceeds_limit(farthest, limit):
            raise FeatureBuildError(
                f"'{node.name}': loft guide is off the solid "
                f"(max distance {self._fmt_measured(farthest, limit)} mm, "
                "limit 0.05 mm)."
            )

    def _polyline_through_centres(self, centres):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
        from OCC.Core.gp import gp_Pnt

        poly = BRepBuilderAPI_MakePolygon()
        for centre in centres:
            poly.Add(gp_Pnt(float(centre[0]), float(centre[1]), float(centre[2])))
        if not poly.IsDone():
            raise RuntimeError('loft circle spine was not done')
        return poly.Wire()

    def _loft_section_kind(self, item, sk):
        if item is not None:
            if item[0] == 'analytic':
                return type(item[1]).__name__.replace('Profile', '').lower()
            return item[0]
        if list(getattr(sk, '_circles', {}).values()):
            return 'circle'
        if list(getattr(sk, '_ellipses', {}).values()):
            return 'ellipse'
        return 'polygon'

    def _apply_thru_smoothing(self, maker, params):
        continuity = params.get('continuity')
        max_degree = params.get('max_degree')
        parametrisation = params.get('parametrisation')
        if params.get('smooth'):
            maker.SetSmoothing(True)
        if continuity is not None:
            from OCC.Core.GeomAbs import GeomAbs_C0, GeomAbs_C1, GeomAbs_C2
            maker.SetContinuity({
                'C0': GeomAbs_C0, 'C1': GeomAbs_C1, 'C2': GeomAbs_C2,
            }[continuity])
        if max_degree is not None:
            maker.SetMaxDegree(int(max_degree))
        if parametrisation is not None and not params.get('smooth'):
            from OCC.Core.Approx import (
                Approx_Centripetal, Approx_ChordLength, Approx_IsoParametric,
            )
            maker.SetParType({
                'iso': Approx_IsoParametric,
                'chord': Approx_ChordLength,
                'centripetal': Approx_Centripetal,
            }[parametrisation])

    def _thru_sections_solid(self, wires, ruled, params, compat):
        """One ``BRepOffsetAPI_ThruSections`` solid, or raise."""
        from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections

        maker = BRepOffsetAPI_ThruSections(True, ruled)
        maker.CheckCompatibility(compat)
        self._apply_thru_smoothing(maker, params)
        for wire in wires:
            maker.AddWire(wire)
        maker.Build()
        if not maker.IsDone():
            raise RuntimeError('BRepOffsetAPI_ThruSections was not done')
        return maker.Shape()

    def _record_loft_continuity(self, node, params, continuity):
        """Record the continuity that actually built on the evaluator.

        Never writes ``params`` or ``node.params``. A C0 recovery
        must not rewrite the author's C1 request: a second build
        still tries C1 and warns again, and save/UI stay C1.
        """
        name = getattr(node, 'name', None) or ''
        self._loft_built_continuity[name] = continuity
