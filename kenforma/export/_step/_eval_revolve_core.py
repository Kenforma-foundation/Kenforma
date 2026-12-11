"""Revolve, cut-revolve and axis-resolution mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError


class EvalRevolveCoreMixin:
    def _revolve(self, node, params):
        """Build a revolve solid from the referenced sketch.

        Two-direction (``angle2_rad`` or ``angle2_deg``) rotates the
        face back by ``angle2`` and sweeps the total ``angle +
        angle2``. Thin (``thin_si``) revolves the profile and an
        inward offset and subtracts, so the wall thickness is the
        authored thin.
        """
        from kenforma.geometry._propagation import (
            _revolve_angle2_rad,
            revolve_sweep_angle_rad,
        )
        from kenforma.geometry.wrap_sketch import WrapLoftError
        self._backstop_wrapped(node, params, WrapLoftError)
        from OCC.Core.gp import gp_Pnt, gp_Dir, gp_Ax1
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol

        sk, plane_obj = self._resolve_sketch(params)
        if sk is None:
            raise RuntimeError(f"Sketch '{params.get('sketch')}' not found")

        face = self._sketch_to_face(sk, plane_obj, node)

        axis_pt  = params.get('axis_point', [0.0, 0.0, 0.0])
        axis_dir = params.get('axis_dir',   [0.0, 0.0, 1.0])
        angle    = revolve_sweep_angle_rad(params)
        if angle is None:
            angle = 2 * 3.141592653589793
        angle2 = _revolve_angle2_rad(params) or 0.0

        ax = gp_Ax1(
            gp_Pnt(
                float(axis_pt[0]) * 1000.0,
                float(axis_pt[1]) * 1000.0,
                float(axis_pt[2]) * 1000.0,
            ),
            gp_Dir(float(axis_dir[0]), float(axis_dir[1]), float(axis_dir[2])),
        )
        if angle2:
            from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
            from OCC.Core.gp import gp_Trsf
            trsf = gp_Trsf()
            trsf.SetRotation(ax, -float(angle2))
            face = BRepBuilderAPI_Transform(face, trsf, True).Shape()
        thin_si = params.get('thin_si')
        if thin_si is not None:
            try:
                wall = float(thin_si)
            except (TypeError, ValueError):
                wall = 0.0
            if wall > 0.0:
                inner_face = self._thin_revolve_inner_face(
                    sk, plane_obj, node, wall)
                if angle2:
                    inner_face = BRepBuilderAPI_Transform(
                        inner_face, trsf, True).Shape()
                outer = BRepPrimAPI_MakeRevol(face, ax, float(angle))
                inner = BRepPrimAPI_MakeRevol(inner_face, ax, float(angle))
                if not outer.IsDone() or not inner.IsDone():
                    raise RuntimeError("BRepPrimAPI_MakeRevol failed")
                return self._cut(outer.Shape(), inner.Shape())
        revol = BRepPrimAPI_MakeRevol(face, ax, float(angle))
        if not revol.IsDone():
            raise RuntimeError("BRepPrimAPI_MakeRevol failed")
        return revol.Shape()

    def _thin_revolve_inner_face(self, sk, plane_obj, node, thin_si):
        """Planar face of the inward-offset thin-revolve profile."""
        from kenforma.geometry._propagation import offset_closed_polyline
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeFace,
            BRepBuilderAPI_MakePolygon,
        )
        from OCC.Core.gp import gp_Pnt

        polylines = list(getattr(sk, '_polylines', {}).values())
        if not polylines:
            raise FeatureBuildError(
                f"'{node.name}': a thin revolve needs a closed polyline "
                "profile to offset."
            )
        points = list(getattr(polylines[0], 'points_si', ()) or ())
        inner = offset_closed_polyline(points, float(thin_si))
        if len(inner) < 3:
            raise FeatureBuildError(
                f"'{node.name}': thin offset of the revolve profile "
                "did not produce a closed section."
            )
        poly = BRepBuilderAPI_MakePolygon()
        for x, y in inner:
            wx, wy, wz = self._project_to_3d(plane_obj, float(x), float(y))
            poly.Add(gp_Pnt(wx, wy, wz))
        poly.Close()
        if not poly.IsDone():
            raise RuntimeError(
                "BRepBuilderAPI_MakePolygon failed for thin revolve offset"
            )
        face = BRepBuilderAPI_MakeFace(poly.Wire())
        if not face.IsDone():
            raise RuntimeError(
                "BRepBuilderAPI_MakeFace failed for thin revolve offset"
            )
        return face.Face()

    def _sweep(self, node, params):
        """Build a sweep solid: frustum on +Z, or a pipe along ``spine``.

        Without ``params['spine']`` this is the straight concentric
        reducer: cone or cylinder from ``r_start`` / ``r_end`` /
        ``length_si`` at ``z_offset``. The start-circle centre
        supplies XY so an offset bore sits on that circle, not
        the world origin (origin-centred sketches stay put).
        With a spine sketch the start (and optional end) circle
        is ``MakePipeShell`` along that open wire.

        For ``cut_sweep`` (kind ``'sweep'`` with ``hollow=True``),
        the same shape is produced and the caller cuts it from
        the accumulator — including an import-only body via
        ``_cut_imported_bodies``.
        """
        from kenforma.geometry.sweep_path import is_general_sweep
        from kenforma.geometry.wrap_sketch import WrapLoftError
        self._backstop_wrapped(node, params, WrapLoftError)
        if is_general_sweep(params):
            return self._sweep_general(node, params)
        if params.get('spine'):
            return self._sweep_along_spine(node, params)

        from OCC.Core.gp import gp_Pnt, gp_Dir, gp_Ax2
        from OCC.Core.BRepPrimAPI import (
            BRepPrimAPI_MakeCone,
            BRepPrimAPI_MakeCylinder,
        )

        r_start_si = params.get('r_start')
        r_end_si   = params.get('r_end')
        length_si  = params.get('length_si')
        z_offset_si = params.get('z_offset', 0.0)

        if r_start_si is None or r_end_si is None or length_si is None:
            raise RuntimeError(
                "sweep feature missing r_start, r_end, or length_si "
                f"(got r_start={r_start_si}, r_end={r_end_si}, "
                f"length_si={length_si})"
            )

        # Convert SI metres to OCC mm
        r_start_mm = float(r_start_si)  * 1000.0
        r_end_mm   = float(r_end_si)    * 1000.0
        length_mm  = float(length_si)   * 1000.0
        z_off_mm   = float(z_offset_si) * 1000.0

        if r_start_mm <= 0.0 or r_end_mm <= 0.0:
            raise RuntimeError(
                f"sweep radii must be positive (got {r_start_mm}, {r_end_mm} mm)"
            )
        if length_mm <= 0.0:
            raise RuntimeError(
                f"sweep length must be positive (got {length_mm} mm)"
            )

        # Local axis frame: XY from the start circle (origin if
        # the sketch is concentric or missing), Z from z_offset.
        bx, by = 0.0, 0.0
        start_name = params.get('sketch_start')
        if start_name:
            sk, plane_obj = self._sketches_by_name.get(
                start_name, (None, None))
            circles = list(getattr(sk, '_circles', {}).values()) if sk else []
            if circles:
                circ = circles[0]
                wx, wy, _wz = self._project_to_3d(
                    plane_obj,
                    float(circ.center.x),
                    float(circ.center.y),
                )
                bx, by = float(wx), float(wy)
        base = gp_Pnt(bx, by, z_off_mm)
        ax = gp_Ax2(base, gp_Dir(0.0, 0.0, 1.0))

        # Cylinder for equal radii (cleaner B-rep); cone for tapers.
        # Note on the IsDone() trap: BRepPrimAPI_MakeCone and
        # BRepPrimAPI_MakeCylinder inherit IsDone() from
        # BRepBuilderAPI_MakeShape but don't reliably set it to True
        # right after construction. The canonical pythonocc pattern is
        # to call .Shape() directly and let it raise on geometry
        # problems. (Trying to gate on IsDone() incorrectly reported
        # "MakeCone/Cylinder failed" on all four pipe_reducer sweeps in
        # Andrew's first run, even though the geometry was valid.)
        try:
            if abs(r_start_mm - r_end_mm) < 1e-9:
                maker = BRepPrimAPI_MakeCylinder(ax, r_start_mm, length_mm)
            else:
                maker = BRepPrimAPI_MakeCone(ax, r_start_mm, r_end_mm, length_mm)
            shape = maker.Shape()
        except Exception as e:
            kind = 'Cylinder' if abs(r_start_mm - r_end_mm) < 1e-9 else 'Cone'
            raise RuntimeError(
                f"BRepPrimAPI_Make{kind} (sweep) failed: "
                f"r_start={r_start_mm:.4f}mm, r_end={r_end_mm:.4f}mm, "
                f"length={length_mm:.4f}mm, z_offset={z_off_mm:.4f}mm — "
                f"underlying error: {type(e).__name__}: {e}"
            ) from e

        if shape is None or shape.IsNull():
            raise RuntimeError(
                "BRepPrimAPI sweep produced a null shape "
                f"(r_start={r_start_mm:.4f}, r_end={r_end_mm:.4f}, "
                f"length={length_mm:.4f}, z_offset={z_off_mm:.4f})"
            )
        return shape
