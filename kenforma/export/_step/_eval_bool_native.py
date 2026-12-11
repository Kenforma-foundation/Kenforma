"""Native OCC boolean execution and multi-tool fuse/cut mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError
from kenforma.export._step.occ_util import _CUT_VOLUME_EPS_MM3
from kenforma.part._derived_sketch import PROFILE_SKETCH_KINDS


class EvalBoolNativeMixin:
    def _fuse(self, base, new):
        """Union — if base is None, the new solid seeds the accumulator."""
        if new is None:
            return base
        if base is None:
            return new
        return self._native_boolean('fuse', base, new)

    def _cut_tool_is_missing(self, tool) -> bool:
        """True for a null, empty, or face-less cut tool."""
        if tool is None:
            return True
        try:
            if tool.IsNull():
                return True
        except Exception:
            return True
        from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer

        for kind in (TopAbs_SOLID, TopAbs_SHELL, TopAbs_FACE):
            if TopExp_Explorer(tool, kind).More():
                return False
        return True

    def _cut(self, base, tool):
        """Subtract — base must already exist.

        Heal / fuzzy retry is the shared ``_native_boolean`` path.
        An empty or null tool refuses before the op: the cut must
        remove volume. No SimplifyResult / UnifySameDomain.
        """
        if base is None:
            return base
        if self._cut_tool_is_missing(tool):
            self._refuse_boolean(
                "boolean cut has no tool (empty or null). "
                "The cut must remove volume."
            )
        return self._native_boolean('cut', base, tool)

    def _common(self, a, b):
        """Intersection of two solids (Kernel #1373 product path).

        Wave 209 leftover identity uses the same Common primitive
        and refuses rather than inventing a solid when the op
        fails or an operand is missing.
        """
        if a is None or b is None:
            return None
        return self._native_boolean('common', a, b)

    def _intersect(self, a, b):
        """Alias of ``_common`` for leftover identity compose."""
        return self._common(a, b)

    @staticmethod
    def _solid_volume(shape) -> float:
        """Signed volume in mm³, or 0.0 for anything unmeasurable.

        ``GProp_GProps.Mass`` after ``VolumeProperties`` is signed: a
        reversed / inside-out solid is negative. Do not ``abs()`` it —
        the imported-boolean path treats ``volume < 0`` as
        ``invalid_result``.
        """
        if shape is None:
            return 0.0
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        try:
            props = GProp_GProps()
            brepgprop.VolumeProperties(shape, props)
            return float(props.Mass())
        except Exception:                    # pragma: no cover - defensive
            return 0.0

    def _refuse_if_cut_loft_empty_or_miss(self, node, before, after) -> None:
        """Refuse a hollow loft that misses the body or leaves nothing.

        ``cut_revolve`` / ``cut_extrude`` warn when the tool never
        reaches the solid. A cut loft that misses, or that consumes
        the whole body, is a refuse — the brief is empty-result /
        no-intersection, and a quietly uncut (or empty) export is
        the wrong solid.
        """
        volume_before = self._solid_volume(before)
        volume_after = self._solid_volume(after)
        if after is None or volume_after <= _CUT_VOLUME_EPS_MM3:
            raise FeatureBuildError(
                f"'{node.name}': cut_loft produced no solid volume "
                f"({volume_after:.6f} mm3). The loft consumed the "
                "body, or the operation is empty. This refuses "
                "rather than exporting an empty part."
            )
        if volume_before <= 0.0:
            return
        if volume_before - volume_after > _CUT_VOLUME_EPS_MM3:
            return
        raise FeatureBuildError(
            f"'{node.name}': cut_loft does not intersect the body "
            "— the loft tool misses the solid (volume unchanged "
            f"at {volume_after:.6f} mm3). This refuses rather than "
            "exporting an uncut part."
        )

    def _warn_if_cut_removed_nothing(self, node, before, after) -> None:
        """Warn when a cut took no material off the accumulator.

        A cut tool authored so it never reaches the material leaves the
        solid's volume unchanged, and the boolean still imprints the
        tool's footprint on whatever face it grazes — so the part looks
        subtly wrong rather than obviously wrong, and the named faces the
        cut declares have nothing to bind to. spur_gear's tooth gaps are
        the shipped example: sketched on the XY plane and cut along -Z
        while the blank extrudes +Z, so every one of the 24 tools sits
        entirely below the gear.

        Silence here is what let that ship. The check costs one volume
        computation per cut and is worth it.
        """
        volume_before = self._solid_volume(before)
        volume_after = self._solid_volume(after)
        if volume_before <= 0.0:
            return
        if volume_before - volume_after > _CUT_VOLUME_EPS_MM3:
            return
        self._warnings.append(
            f"Feature {node.name!r} (kind={node.kind}) removed no material: "
            f"the solid's volume is unchanged at {volume_after:.3f} mm3. Its "
            "cut tool does not reach the body — check the sketch plane, the "
            "cut direction and the depth."
        )

    def _resolve_sketch(self, params):
        """Look up the Sketch + ReferencePlane referenced by a feature."""
        ref = params.get('sketch')
        if ref is None:
            return None, None
        if isinstance(ref, str):
            return self._sketches_by_name.get(ref, (None, None))
        # A Sketch object (older code paths) — find its registered plane
        for f in self._part._features:
            if f.kind in PROFILE_SKETCH_KINDS and f.params.get('sketch') is ref:
                return ref, f.params.get('plane_obj')
        return ref, None

    @staticmethod
    def _project_to_3d(plane_obj, x_2d, y_2d):
        """
        Map a 2D sketch coordinate (in metres) to a 3D world point in
        millimetres given the sketch's plane and offset.

        Conventions match gl_viewport.py and
        :func:`kenforma.geometry.sketch_frame.sketch_plane_frame`:
            XY @ off → (x, y, off)
            XZ @ off → (x, off, y)
            YZ @ off → (off, x, y)

        A ``ReferencePlane`` built from a named face carries its own
        frame (origin on the face). That placement is the authority;
        reconstructing from the plane name and offset would put
        sketch (0, 0) at the world-origin projection instead.

        OCC works in mm internally — STEP file units are also written
        as MM, so we scale here once and stay in mm for the rest of
        the export pipeline.
        """
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.sketch._base import SketchPlane

        frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
        if frame is not None:
            o, ax, ay = frame.origin, frame.ax_x, frame.ax_y
            return (
                (o[0] + x_2d * ax[0] + y_2d * ay[0]) * 1000.0,
                (o[1] + x_2d * ax[1] + y_2d * ay[1]) * 1000.0,
                (o[2] + x_2d * ax[2] + y_2d * ay[2]) * 1000.0,
            )

        offset = float(getattr(plane_obj, 'offset', 0.0)) if plane_obj else 0.0
        plane = getattr(plane_obj, 'plane', SketchPlane.XY) if plane_obj else SketchPlane.XY
        x_mm = x_2d * 1000.0
        y_mm = y_2d * 1000.0
        o_mm = offset * 1000.0
        if plane == SketchPlane.XZ:
            return (x_mm, o_mm, y_mm)
        if plane == SketchPlane.YZ:
            return (o_mm, x_mm, y_mm)
        return (x_mm, y_mm, o_mm)   # XY default

    @staticmethod
    def _plane_normal(plane_obj):
        """
        Unit normal for the sketch's plane in world coordinates.
        Used to define the prism direction for extrudes.
        """
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.sketch._base import SketchPlane

        frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
        if frame is not None:
            return frame.normal
        plane = getattr(plane_obj, 'plane', SketchPlane.XY) if plane_obj else SketchPlane.XY
        if plane == SketchPlane.XZ:
            return (0.0, 1.0, 0.0)
        if plane == SketchPlane.YZ:
            return (1.0, 0.0, 0.0)
        return (0.0, 0.0, 1.0)

    @staticmethod
    def _circular_wire(center_mm, normal, radius_mm):
        """A closed circular wire, in mm, on the plane through
        ``center_mm`` with the given normal."""
        from OCC.Core.gp import gp_Pnt, gp_Circ, gp_Ax2, gp_Dir
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
        )

        ax = gp_Ax2(gp_Pnt(*center_mm), gp_Dir(*normal))
        edge = BRepBuilderAPI_MakeEdge(gp_Circ(ax, radius_mm))
        if not edge.IsDone():
            raise RuntimeError(
                f"BRepBuilderAPI_MakeEdge (circle r={radius_mm:.4f}mm) failed")
        wire = BRepBuilderAPI_MakeWire(edge.Edge())
        if not wire.IsDone():
            raise RuntimeError(
                f"BRepBuilderAPI_MakeWire (circle r={radius_mm:.4f}mm) failed")
        return wire.Wire()

    def _elliptical_wire(self, ellipse, plane_obj):
        """A closed elliptical wire, in mm, for a ``SketchEllipse``.

        The entity gives a centre, two semi-axes and a rotation of the
        major axis from the sketch's +X. Those lift into world space
        through the same projection every other profile uses: the centre
        by projecting it, and the major-axis direction by projecting a
        point one unit along it and subtracting.

        ``gp_Elips`` requires major >= minor and takes the major axis as
        its frame's X direction. kenforma's ``semi_major`` and
        ``semi_minor`` are just the names the author gave them and are
        not always in that order — spur_gear's gap profile has
        ``semi_major`` 1.571 mm against ``semi_minor`` 3.25 mm — so when
        they come in swapped the axes are exchanged and the rotation
        turned a quarter turn, which describes the same ellipse in the
        form OCC accepts.
        """
        import math

        from OCC.Core.gp import gp_Pnt, gp_Dir, gp_Ax2, gp_Elips
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
        )

        a_mm = float(ellipse.semi_major) * 1000.0
        b_mm = float(ellipse.semi_minor) * 1000.0
        angle = float(ellipse.angle_rad)
        if b_mm > a_mm:
            a_mm, b_mm = b_mm, a_mm
            angle += math.pi / 2.0
        if b_mm <= 0.0 or a_mm <= 0.0:
            raise RuntimeError(
                f"ellipse {getattr(ellipse, 'name', '?')!r} has a "
                f"non-positive axis ({a_mm:.4f} x {b_mm:.4f} mm)")

        cx2, cy2 = float(ellipse.center.x), float(ellipse.center.y)
        center = self._project_to_3d(plane_obj, cx2, cy2)
        # One metre along the major axis in sketch coordinates, projected
        # and de-translated: the world direction of that axis, without
        # this module needing its own copy of the plane's axis table.
        along = self._project_to_3d(plane_obj,
                                    cx2 + math.cos(angle),
                                    cy2 + math.sin(angle))
        major_dir = tuple(p - c for p, c in zip(along, center))

        ax = gp_Ax2(gp_Pnt(*center),
                    gp_Dir(*self._plane_normal(plane_obj)),
                    gp_Dir(*major_dir))
        edge = BRepBuilderAPI_MakeEdge(gp_Elips(ax, a_mm, b_mm))
        if not edge.IsDone():
            raise RuntimeError(
                f"BRepBuilderAPI_MakeEdge (ellipse {a_mm:.4f} x {b_mm:.4f} mm) "
                "failed")
        wire = BRepBuilderAPI_MakeWire(edge.Edge())
        if not wire.IsDone():
            raise RuntimeError(
                f"BRepBuilderAPI_MakeWire (ellipse {a_mm:.4f} x {b_mm:.4f} mm) "
                "failed")
        return wire.Wire()

    def _conic_geom(self, seg, plane_obj):
        """Rational quadratic ``Geom_BSplineCurve`` for a conic segment.

        Poles are start / apex / end in millimetres. The middle weight
        is ``rho / (1 - rho)``. Clamped knots ``0, 1`` at multiplicity 3.
        """
        from OCC.Core.Geom import Geom_BSplineCurve
        from OCC.Core.TColgp import TColgp_Array1OfPnt
        from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
        from OCC.Core.gp import gp_Pnt

        from kenforma.sketch._conic import conic_weight

        _k, x0, y0, x1, y1, ax, ay, rho = seg
        poles_mm = [
            self._project_to_3d(plane_obj, float(x0), float(y0)),
            self._project_to_3d(plane_obj, float(ax), float(ay)),
            self._project_to_3d(plane_obj, float(x1), float(y1)),
        ]
        arr = TColgp_Array1OfPnt(1, 3)
        for i, xyz in enumerate(poles_mm, 1):
            arr.SetValue(i, gp_Pnt(*xyz))
        warr = TColStd_Array1OfReal(1, 3)
        weight = float(conic_weight(rho))
        warr.SetValue(1, 1.0)
        warr.SetValue(2, weight)
        warr.SetValue(3, 1.0)
        karr = TColStd_Array1OfReal(1, 2)
        karr.SetValue(1, 0.0)
        karr.SetValue(2, 1.0)
        marr = TColStd_Array1OfInteger(1, 2)
        marr.SetValue(1, 3)
        marr.SetValue(2, 3)
        return Geom_BSplineCurve(arr, warr, karr, marr, 2, False)

    def _parabola_edge_args(self, seg, plane_obj):
        """``(Geom_Parabola, u0, u1)`` in millimetres for ``MakeEdge``.

        OCC parameterises ``P(U) = V + (U²/(4f)) X + U Y``. ``U`` is
        the sketch-plane height of the vertex frame, scaled to mm.
        """
        from OCC.Core.Geom import Geom_Parabola
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Parab

        from kenforma.sketch._conic import parabola_frame, parabola_parameter

        _k, x0, y0, x1, y1, fx, fy, vx, vy = seg
        focus = (float(fx), float(fy))
        vertex = (float(vx), float(vy))
        frame = parabola_frame(focus, vertex)
        if frame is None:
            raise RuntimeError('parabola focus and vertex coincide')
        (ux, uy), _normal, focal = frame
        vertex_mm = self._project_to_3d(plane_obj, vertex[0], vertex[1])
        along = self._project_to_3d(plane_obj, vertex[0] + ux, vertex[1] + uy)
        xdir = tuple(p - c for p, c in zip(along, vertex_mm))
        axes = gp_Ax2(
            gp_Pnt(*vertex_mm),
            gp_Dir(*self._sketch_axis_normal(plane_obj)),
            gp_Dir(*xdir),
        )
        focal_mm = float(focal) * 1000.0
        try:
            curve = Geom_Parabola(axes, focal_mm)
        except TypeError:
            curve = Geom_Parabola(gp_Parab(axes, focal_mm))
        u0 = parabola_parameter(focus, vertex, (float(x0), float(y0)))
        u1 = parabola_parameter(focus, vertex, (float(x1), float(y1)))
        if u0 is None or u1 is None:
            raise RuntimeError('parabola trim points have no parameter')
        return curve, float(u0) * 1000.0, float(u1) * 1000.0
