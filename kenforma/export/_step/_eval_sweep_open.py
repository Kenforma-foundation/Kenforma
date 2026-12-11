"""Open-wire, guide-curve and loft-section extraction mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError
from kenforma.export._step.errors import SweepProfileNotClosed


class EvalSweepOpenMixin:
    def _twist_auxiliary_wire(self, spine, params, base_frame):
        """33-sample auxiliary spine, 3 mm off the base frame."""
        import math

        from OCC.Core.BRepAdaptor import BRepAdaptor_CompCurve
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.GCPnts import GCPnts_AbscissaPoint
        from OCC.Core.GeomAPI import GeomAPI_Interpolate
        from OCC.Core.TColgp import TColgp_HArray1OfPnt
        from OCC.Core.gp import gp_Pnt

        from kenforma.geometry.sweep_path import SAMPLE_COUNT

        curve = BRepAdaptor_CompCurve(spine)
        length = GCPnts_AbscissaPoint.Length(curve)
        if length <= 0.0:
            raise FeatureBuildError('sweep path has no length')
        twist_rad = params.get('twist_rad')
        twist_law = params.get('twist_law')
        last = SAMPLE_COUNT - 1
        points = TColgp_HArray1OfPnt(1, SAMPLE_COUNT)
        for index in range(SAMPLE_COUNT):
            fraction = index / last
            if twist_law is not None:
                angle = float(twist_law[index])
            elif twist_rad is not None:
                angle = float(twist_rad) * fraction
            else:
                angle = 0.0
            station = GCPnts_AbscissaPoint(
                curve, length * fraction, curve.FirstParameter())
            param = station.Parameter()
            point = curve.Value(param)
            tangent = curve.DN(param, 1)
            tx, ty, tz = tangent.X(), tangent.Y(), tangent.Z()
            tlen = math.hypot(tx, ty, tz)
            if tlen <= 0.0:
                raise FeatureBuildError('sweep path tangent vanished')
            tangent_hat = (tx / tlen, ty / tlen, tz / tlen)
            if base_frame == 'binormal':
                stored = params.get('binormal') or (0.0, 0.0, 1.0)
                up = self._perp_to_tangent(tangent_hat, stored)
            else:
                try:
                    d2 = curve.DN(param, 2)
                    up = (d2.X(), d2.Y(), d2.Z())
                    if math.hypot(*up) < 1e-12:
                        up = self._perp_to_tangent(
                            tangent_hat, (0.0, 0.0, 1.0))
                    else:
                        proj = (
                            up[0] * tangent_hat[0]
                            + up[1] * tangent_hat[1]
                            + up[2] * tangent_hat[2]
                        )
                        up = (
                            up[0] - proj * tangent_hat[0],
                            up[1] - proj * tangent_hat[1],
                            up[2] - proj * tangent_hat[2],
                        )
                except Exception:
                    up = self._perp_to_tangent(tangent_hat, (0.0, 0.0, 1.0))
            ulen = math.hypot(*up)
            if ulen <= 0.0:
                up = self._perp_to_tangent(tangent_hat, (0.0, 0.0, 1.0))
                ulen = math.hypot(*up)
            up = (up[0] / ulen, up[1] / ulen, up[2] / ulen)
            side = (
                tangent_hat[1] * up[2] - tangent_hat[2] * up[1],
                tangent_hat[2] * up[0] - tangent_hat[0] * up[2],
                tangent_hat[0] * up[1] - tangent_hat[1] * up[0],
            )
            direction = (
                math.cos(angle) * up[0] + math.sin(angle) * side[0],
                math.cos(angle) * up[1] + math.sin(angle) * side[1],
                math.cos(angle) * up[2] + math.sin(angle) * side[2],
            )
            points.SetValue(index + 1, gp_Pnt(
                point.X() + 3.0 * direction[0],
                point.Y() + 3.0 * direction[1],
                point.Z() + 3.0 * direction[2],
            ))
        interpolate = GeomAPI_Interpolate(points, False, 1e-7)
        interpolate.Perform()
        edge = BRepBuilderAPI_MakeEdge(interpolate.Curve()).Edge()
        return BRepBuilderAPI_MakeWire(edge).Wire()

    @staticmethod
    def _perp_to_tangent(tangent, hint):
        hx, hy, hz = (
            float(hint[0]), float(hint[1]), float(hint[2]),
        )
        cross = (
            hy * tangent[2] - hz * tangent[1],
            hz * tangent[0] - hx * tangent[2],
            hx * tangent[1] - hy * tangent[0],
        )
        if (cross[0] * cross[0] + cross[1] * cross[1]
                + cross[2] * cross[2]) < 1e-18:
            hx, hy, hz = (1.0, 0.0, 0.0)
            cross = (
                hy * tangent[2] - hz * tangent[1],
                hz * tangent[0] - hx * tangent[2],
                hx * tangent[1] - hy * tangent[0],
            )
        return cross

    def _make_pipe_shell(self, spine, profile, plan, params, node, *,
                         aux=None, correction, scale=None, guide=None):
        """One MakePipeShell. Both Add / SetLaw flags are explicit."""
        from kenforma.geometry.sweep_path import (
            GUIDE_MULTI_EDGE, TWIST_MULTI_EDGE, not_closed_message,
            pipe_shell_builder,
        )

        frame = plan.frame
        # pythonocc-core 8.0.1 cannot pair SetMode(aux) with a
        # multi-edge RightCorner spine (TopoDS_UnCompatibleShapes).
        # Twist on many edges is refused, not silently dropped.
        if frame == 'aux' and aux is None and guide is None:
            raise FeatureBuildError(TWIST_MULTI_EDGE)

        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_RightCorner
        from OCC.Core.BRepFill import BRepFill_ContactOnBorder, BRepFill_NoContact
        from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell
        from OCC.Core.Law import Law_Interpol, Law_Linear
        from OCC.Core.TColgp import TColgp_Array1OfPnt2d
        from OCC.Core.gp import gp_Dir, gp_Pnt2d

        maker = BRepOffsetAPI_MakePipeShell(spine)
        n_edges = self._wire_edge_count(spine)
        if guide is not None and n_edges > 1:
            raise FeatureBuildError(GUIDE_MULTI_EDGE.format(name=node.name))
        if frame == 'aux' and n_edges > 1:
            raise FeatureBuildError(TWIST_MULTI_EDGE)
        if guide is not None:
            maker.SetMode(guide, True, BRepFill_ContactOnBorder)
        elif frame == 'aux':
            maker.SetMode(aux, False, BRepFill_NoContact)
        elif frame == 'corrected_frenet':
            maker.SetMode(False)
        elif frame == 'binormal':
            axis = params.get('binormal') or (0.0, 0.0, 1.0)
            maker.SetMode(gp_Dir(
                float(axis[0]), float(axis[1]), float(axis[2])))
        else:
            maker.SetMode(True)
        if plan.transition == 'right_corner' or n_edges > 1:
            maker.SetTransitionMode(BRepBuilderAPI_RightCorner)
        if scale is not None and plan.scale_law is not None:
            if plan.scale_law == 'Law_Linear' and len(scale) == 2:
                law = Law_Linear()
                law.Set(0.0, float(scale[0]), 1.0, float(scale[1]))
            else:
                law = Law_Interpol()
                samples = TColgp_Array1OfPnt2d(1, len(scale))
                last = max(len(scale) - 1, 1)
                for index, value in enumerate(scale):
                    samples.SetValue(
                        index + 1,
                        gp_Pnt2d(index / last, float(value)),
                    )
                law.Set(samples)
            contact, flag = pipe_shell_builder(
                contact=False, correction=bool(correction))
            maker.SetLaw(profile, law, contact, flag)
        else:
            contact, flag = pipe_shell_builder(
                contact=False, correction=bool(correction))
            maker.Add(profile, contact, flag)
        maker.Build()
        if not maker.IsDone():
            raise FeatureBuildError('BRepOffsetAPI_MakePipeShell was not done')
        if not maker.MakeSolid():
            raise SweepProfileNotClosed(not_closed_message(node.name))
        return maker.Shape()

    @staticmethod
    def _sketch_is_open_thin_profile(sk) -> bool:
        from kenforma.export._step.evaluator import _chain_lines_into_open_path
        from kenforma.export._step.evaluator import _chain_lines_by_xy
        if getattr(sk, '_circles', None) or getattr(sk, '_ellipses', None):
            return False
        from kenforma.geometry.sweep_path import _construction_entity_ids
        skip = _construction_entity_ids(sk)
        polys = [
            poly for poly in (getattr(sk, '_polylines', None) or {}).values()
            if id(poly) not in skip
        ]
        lines = [
            ln for ln in (getattr(sk, '_lines', None) or {}).values()
            if id(ln) not in skip
        ]
        if lines and not polys:
            if _chain_lines_into_open_path(lines) is not None:
                return True
            return _chain_lines_by_xy(lines) is not None
        if len(polys) == 1 and getattr(polys[0], 'closed', True) is False:
            return True
        return False

    def _sweep_guide_wire(self, node, guide_name):
        gsk, gplane = self._sketches_by_name.get(guide_name, (None, None))
        if gsk is None:
            raise FeatureBuildError(
                f"'{node.name}': guide {guide_name!r} is not a "
                "sketch in this part, so there is no guide curve."
            )
        return self._open_wire(gsk, gplane, node, role='guide')

    def _thin_sweep_wires(self, node, params, wire, face, psk, pplane):
        """``(outer_wire, inner_wire_or_None)`` for a thin sweep section.

        Private to this evaluator — #3617 / #3620 have not merged a
        shared thin helper.
        """
        from kenforma.export._step.offset_analytic import _offset_closed_wire
        from kenforma.geometry.sweep_path import THIN_TOO_THICK

        thin_si = float(params['thin_si'])
        thin_dir = params.get('thin_dir') or 'both'
        thin_mm = thin_si * 1000.0
        shown = f'{thin_si * 1000.0:g} mm'
        if face is None:
            return self._thin_open_strip_wire(
                node, psk, pplane, thin_mm, thin_dir), None
        if thin_dir == 'inside':
            inward, outward = thin_mm, 0.0
        elif thin_dir == 'outside':
            inward, outward = 0.0, thin_mm
        else:
            inward = outward = thin_mm * 0.5
        outer = wire
        if outward:
            off = _offset_closed_wire(wire, outward)
            if off is None:
                raise FeatureBuildError(
                    THIN_TOO_THICK.format(name=node.name, t=shown))
            outer = off
        inner = None
        if inward:
            off = _offset_closed_wire(wire, -inward)
            if off is None:
                raise FeatureBuildError(
                    THIN_TOO_THICK.format(name=node.name, t=shown))
            inner = off
        return outer, inner

    def _thin_open_strip_wire(self, node, sk, plane_obj, thin_mm, thin_dir):
        """Closed strip around an open profile, from a 2D offset."""
        from kenforma.export._step.evaluator import _chain_lines_into_open_path
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
        from OCC.Core.gp import gp_Pnt
        from kenforma.geometry.sweep_path import (
            THIN_SHARP_CORNER, THIN_TOO_THICK, _construction_entity_ids,
        )

        skip = _construction_entity_ids(sk)
        xy = []
        polylines = [
            poly for poly in (getattr(sk, '_polylines', {}) or {}).values()
            if id(poly) not in skip
        ]
        lines = [
            ln for ln in (getattr(sk, '_lines', {}) or {}).values()
            if id(ln) not in skip
        ]
        if polylines:
            xy = [
                (float(x) * 1000.0, float(y) * 1000.0)
                for x, y in (polylines[0].points_si or ())
            ]
        elif lines:
            ordered = _chain_lines_into_open_path(lines)
            if ordered is None:
                raise FeatureBuildError(
                    f"'{node.name}': open thin profile is not a "
                    "single path."
                )
            xy = [
                (float(pt.x) * 1000.0, float(pt.y) * 1000.0)
                for pt in ordered
            ]
        if len(xy) < 2:
            raise FeatureBuildError(
                THIN_TOO_THICK.format(
                    name=node.name, t=f'{thin_mm:g} mm'))
        if thin_dir == 'both':
            plus = self._offset_open_xy(xy, thin_mm * 0.5)
            minus = self._offset_open_xy(xy, -thin_mm * 0.5)
            if plus is None or minus is None:
                raise FeatureBuildError(
                    THIN_SHARP_CORNER.format(name=node.name))
            ring = plus + list(reversed(minus))
        else:
            sign = -1.0 if thin_dir == 'inside' else 1.0
            off = self._offset_open_xy(xy, sign * thin_mm)
            if off is None:
                raise FeatureBuildError(
                    THIN_SHARP_CORNER.format(name=node.name))
            ring = list(xy) + list(reversed(off))
        poly = BRepBuilderAPI_MakePolygon()
        for x2, y2 in ring:
            wx, wy, wz = self._project_to_3d(plane_obj, x2 / 1000.0, y2 / 1000.0)
            # `_project_to_3d` takes sketch SI metres and returns mm.
            poly.Add(gp_Pnt(wx, wy, wz))
        if ring:
            x2, y2 = ring[0]
            wx, wy, wz = self._project_to_3d(plane_obj, x2 / 1000.0, y2 / 1000.0)
            poly.Add(gp_Pnt(wx, wy, wz))
            poly.Close()
        if not poly.IsDone():
            raise FeatureBuildError(
                THIN_TOO_THICK.format(
                    name=node.name, t=f'{thin_mm:g} mm'))
        return poly.Wire()
