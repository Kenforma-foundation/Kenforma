"""Profile-to-face, annular ring and slot/text profile mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.config import _parse_axis_string
from kenforma.export._step.errors import FeatureBuildError
from kenforma.export._step.occ_util import _translate_shape


class EvalProfileFacesMixin:
    def _extrude(self, node, params):
        """Build a prism solid from the referenced sketch.

        The prism is extruded from the sketch's plane in the direction
        specified by ``params['direction']`` (e.g. ``'+Z'`` for an
        outward extrude, ``'-Z'`` for a cut going through the host).

        Historical bug — fixed Phase D3 A1 investigation:
        Before, this method ignored ``params['direction']`` and always
        extruded in the plane's outward normal direction. For a
        cut_extrude with ``direction='-Z'`` on a sketch sitting at the
        top of the host (e.g. bracket's bolt-hole sketch on
        ``offset_plane(XY_plane, offset=THICK)``), this produced a cut
        tool **above** the host instead of through it. The boolean op
        then produced degenerate "lid stub" topology with no
        cylindrical walls, and named-face binding for ``Cut1.wall``
        had nothing to match against.

        The fix flips the prism vector when the direction string is
        anti-parallel to the plane's outward normal. For directions
        perpendicular to the plane normal (e.g. extrude '+X' from an
        XY-plane sketch — unusual but legal), we emit a warning and
        fall back to the plane normal; D3+ would add proper off-axis
        extrude support.

        ``symmetric=True`` spans ``±depth/2`` about the sketch plane,
        the same rule ``Part.cut_extrude`` documents and the GPU
        compiler already emits for a cut. ``BRepPrimAPI_MakePrism``
        starts at the face, so the face is shifted back by half the
        depth along the extrusion direction and the prism still sweeps
        the full depth. The shift uses ``_prism_sign``, so a reversed
        direction and the plane-normal fallback both centre on the
        axis the prism actually travels. Pads and cuts share this
        method. ``up_to`` (through-all, next, or a face) together with
        ``symmetric`` is refused: a finite depth centred on the plane
        is not a span to both terminations. ``draft`` and ``thin`` on
        an ``extrude`` node are not applied here — a later ``draft``
        feature tapers the solid this method returns. A
        ``cut_extrude`` with ``thin`` / ``draft`` builds that tool
        here so the subtract matches the authored wall and taper.
        """
        from kenforma.geometry.wrap_sketch import WrapLoftError
        self._backstop_wrapped(node, params, WrapLoftError)
        from OCC.Core.gp import gp_Vec
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism

        sk, plane_obj = self._resolve_sketch(params)
        if sk is None:
            raise RuntimeError(f"Sketch '{params.get('sketch')}' not found")

        if params.get('symmetric') and params.get('up_to') not in (None, ''):
            up_to = params.get('up_to')
            raise FeatureBuildError(
                f"'{node.name}': symmetric=True with up_to="
                f"{up_to!r} is not built. A symmetric extrude "
                "spans ±depth/2 about the sketch plane. "
                "Through-all and up-to would have to run both "
                "ways out to the termination, and this evaluator "
                "does not. Pass a depth and leave up_to unset, "
                "or drop symmetric."
            )

        depth = params.get('depth_si')
        if depth is None or depth <= 0:
            raise RuntimeError("Extrude depth missing or non-positive")

        if (getattr(node, 'kind', None) == 'cut_extrude'
                and (params.get('thin') or params.get('draft_si'))):
            return self._extrude_cut_thin_draft(
                node, params, sk, plane_obj, depth)

        face = self._sketch_to_face(sk, plane_obj, node)
        nx, ny, nz = self._plane_normal(plane_obj)
        depth_mm = depth * 1000.0
        sign = self._prism_sign(node, params, nx, ny, nz)
        from kenforma.geometry._propagation import extrude_face_shift_mm
        shift, depth_mm = extrude_face_shift_mm(
            params, (nx, ny, nz), sign, depth_mm)
        if any(shift):
            face = _translate_shape(face, *shift)

        prism_vec = gp_Vec(
            nx * depth_mm * sign,
            ny * depth_mm * sign,
            nz * depth_mm * sign,
        )
        prism = BRepPrimAPI_MakePrism(face, prism_vec)
        if not prism.IsDone():
            raise RuntimeError("BRepPrimAPI_MakePrism failed")
        solid = prism.Shape()
        if self._lineage is not None:
            self._lineage.register_prism_seed(
                node,
                prism,
                face,
                solid,
                is_cut=(getattr(node, 'kind', None) == 'cut_extrude'),
            )
        return solid

    def _extrude_cut_thin_draft(self, node, params, sk, plane_obj, depth):
        """Thin-wall and/or drafted cut tool for ``cut_extrude``.

        ``Part.extrude`` still stores ``thin`` / ``draft`` without
        applying them. Only a cut that asked for a wall or a taper
        comes through here, so an ordinary solid cut stays on
        ``MakePrism``.
        """
        from kenforma.geometry._propagation import extrude_face_shift_mm
        from kenforma.part._cut_extrude import (
            CUT_EXTRUDE_DRAFT_COLLAPSE,
            CUT_EXTRUDE_MULTI_LOOP,
            CUT_EXTRUDE_THIN_DRAFT_NEEDS_CLOSED,
            CUT_EXTRUDE_THIN_GE_HALF_WIDTH,
            cut_extrude_profiles,
            draft_offset_si,
            thin_profiles,
        )

        profiles = cut_extrude_profiles(sk)
        if len(profiles) > 1:
            raise FeatureBuildError(CUT_EXTRUDE_MULTI_LOOP)
        profile = profiles[0] if profiles else None
        if profile is None:
            raise FeatureBuildError(CUT_EXTRUDE_THIN_DRAFT_NEEDS_CLOSED)
        if profile[0] == 'open' and not (
                params.get('thin') and params.get('thickness_si')):
            raise FeatureBuildError(CUT_EXTRUDE_THIN_DRAFT_NEEDS_CLOSED)
        thin_si = params.get('thickness_si') if params.get('thin') else None
        thin_dir = str(params.get('thin_dir') or 'inward')
        draft_si = params.get('draft_si')
        draft_dir = str(params.get('draft_dir') or 'outward')
        try:
            outer, inner = thin_profiles(profile, thin_si, thin_dir)
            far_delta = draft_offset_si(depth, draft_si, draft_dir)
        except ValueError as exc:
            raise FeatureBuildError(str(exc)) from exc

        nx, ny, nz = self._plane_normal(plane_obj)
        depth_mm = float(depth) * 1000.0
        sign = self._prism_sign(node, params, nx, ny, nz)
        shift, depth_mm = extrude_face_shift_mm(
            params, (nx, ny, nz), sign, depth_mm)
        sweep = (
            nx * depth_mm * sign,
            ny * depth_mm * sign,
            nz * depth_mm * sign,
        )
        try:
            tool = self._prism_or_frustum(
                node, outer, plane_obj, sweep, far_delta)
            if inner is not None:
                core = self._prism_or_frustum(
                    node, inner, plane_obj, sweep, far_delta)
                tool = self._cut(tool, core)
        except ValueError as exc:
            msg = str(exc)
            if msg in (
                CUT_EXTRUDE_THIN_GE_HALF_WIDTH,
                CUT_EXTRUDE_DRAFT_COLLAPSE,
                CUT_EXTRUDE_MULTI_LOOP,
                CUT_EXTRUDE_THIN_DRAFT_NEEDS_CLOSED,
            ):
                raise FeatureBuildError(msg) from exc
            raise
        if tool is None:
            raise FeatureBuildError(
                f"'{node.name}': thin/draft cut tool failed to build."
            )
        if any(shift):
            tool = _translate_shape(tool, *shift)
        return tool

    def _prism_or_frustum(self, node, profile, plane_obj, sweep, far_delta_si):
        """Prism of ``profile``, or a ruled frustum when ``far_delta_si``."""
        from kenforma.part._cut_extrude import _offset_profile
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
        from OCC.Core.gp import gp_Vec

        start = self._profile_to_face(profile, plane_obj, node)
        if abs(float(far_delta_si)) <= 1e-16:
            prism = BRepPrimAPI_MakePrism(start, gp_Vec(*sweep))
            if not prism.IsDone():
                raise RuntimeError("BRepPrimAPI_MakePrism failed")
            return prism.Shape()
        try:
            far = _offset_profile(profile, far_delta_si)
        except ValueError as exc:
            from kenforma.part._cut_extrude import (
                CUT_EXTRUDE_DRAFT_COLLAPSE,
                CUT_EXTRUDE_THIN_GE_HALF_WIDTH,
            )
            if str(exc) == CUT_EXTRUDE_THIN_GE_HALF_WIDTH:
                raise FeatureBuildError(CUT_EXTRUDE_DRAFT_COLLAPSE) from exc
            raise
        start_wire = self._profile_to_wire(profile, plane_obj, node)
        end_wire = _translate_shape(
            self._profile_to_wire(far, plane_obj, node), *sweep)
        return self._ruled_frustum(node, start_wire, end_wire)

    def _ruled_frustum(self, node, start_wire, end_wire):
        from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections

        maker = BRepOffsetAPI_ThruSections(True, True)
        maker.AddWire(start_wire)
        maker.AddWire(end_wire)
        maker.Build()
        if not maker.IsDone():
            raise FeatureBuildError(
                f"'{node.name}': drafted cut tool failed to build."
            )
        shape = maker.Shape()
        if shape is None or shape.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': drafted cut tool failed to build."
            )
        return shape

    def _profile_to_wire(self, profile, plane_obj, node):
        kind = profile[0]
        if kind == 'circle':
            _k, cx, cy, radius = profile
            center = self._project_to_3d(plane_obj, cx, cy)
            normal = self._plane_normal(plane_obj)
            return self._circular_wire(center, normal, radius * 1000.0)
        if kind == 'ellipse':
            from types import SimpleNamespace

            _k, cx, cy, semi_a, semi_b, ang = profile
            ellipse = SimpleNamespace(
                semi_major=semi_a,
                semi_minor=semi_b,
                angle_rad=ang,
                center=SimpleNamespace(x=cx, y=cy),
                name=getattr(node, 'name', 'ellipse'),
            )
            return self._elliptical_wire(ellipse, plane_obj)
        if kind == 'polygon':
            return self._polygon_wire(profile[1], plane_obj, closed=True)
        from kenforma.part._cut_extrude import (
            CUT_EXTRUDE_THIN_DRAFT_NEEDS_CLOSED,
        )
        raise FeatureBuildError(CUT_EXTRUDE_THIN_DRAFT_NEEDS_CLOSED)

    def _profile_to_face(self, profile, plane_obj, node):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

        wire = self._profile_to_wire(profile, plane_obj, node)
        face = BRepBuilderAPI_MakeFace(wire)
        if not face.IsDone():
            raise RuntimeError(
                f"BRepBuilderAPI_MakeFace failed for {node.name!r}"
            )
        return face.Face()

    def _polygon_wire(self, pts_si, plane_obj, *, closed: bool = True):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
        from OCC.Core.gp import gp_Pnt

        maker = BRepBuilderAPI_MakePolygon()
        for x, y in pts_si:
            maker.Add(gp_Pnt(*self._project_to_3d(plane_obj, x, y)))
        if closed:
            maker.Close()
        if not maker.IsDone():
            raise RuntimeError("BRepBuilderAPI_MakePolygon failed")
        return maker.Wire()

    def _prism_sign(self, node, params, nx, ny, nz) -> float:
        """``+1`` along +normal, ``-1`` along -normal.

        Same rule ``_extrude`` and the countersink cone use, so a
        ``-Z`` cut from a top face still travels into the host.
        """
        direction_raw = params.get('direction', '+Z')
        if not isinstance(direction_raw, bool) and isinstance(direction_raw, (int, float)):
            if direction_raw == 1:
                return 1.0
            if direction_raw == -1:
                return -1.0
            raise FeatureBuildError(
                f"Feature {node.name!r} has invalid numeric direction {direction_raw!r}; "
                "expected 1, -1, '+normal', '-normal', or an axis string."
            )
        if isinstance(direction_raw, str):
            key = direction_raw.strip().lower()
            if key in ('+1', '1', '+normal', 'normal'):
                return 1.0
            if key in ('-1', '-normal'):
                return -1.0
        try:
            dir_vec = _parse_axis_string(direction_raw)
        except (ValueError, TypeError, AttributeError) as exc:
            raise FeatureBuildError(
                f"Feature {node.name!r} has invalid direction {direction_raw!r}; "
                "expected an axis string ('+Z', '-Z', ...), '+normal'/'-normal', or 1/-1."
            ) from exc
        if dir_vec is None:
            return 1.0
        dot = nx * dir_vec[0] + ny * dir_vec[1] + nz * dir_vec[2]
        if dot > 0.5:
            return 1.0
        if dot < -0.5:
            return -1.0
        # Direction is roughly perpendicular to plane normal —
        # non-axial extrude. Not yet supported; warn and use
        # +normal so something gets built.
        self._warnings.append(
            f"Feature {node.name!r} requested direction "
            f"{direction_raw!r} but the sketch plane's normal is "
            f"({nx:+.2f}, {ny:+.2f}, {nz:+.2f}); non-axial extrudes "
            "are not yet supported. Falling back to plane normal."
        )
        return 1.0

    def _countersink_cone(self, node, params):
        """Truncated cone matching the #656 viewport stamps.

        A countersink is still ``cut_extrude`` of the large-end
        circle in the tree. After #656 the viewport is
        ``sdf_frustum`` from ``hole_countersink_*``. Exporting that
        circle as a cylinder would be a different solid. Incomplete
        stamps raise ``FeatureBuildError`` rather than that cylinder.
        """
        from kenforma.export._step.evaluator import countersink_cone_or_refuse
        r_large, r_small, depth, _angle = countersink_cone_or_refuse(
            params, name=node.name)

        sk, plane_obj = self._resolve_sketch(params)
        if sk is None:
            raise FeatureBuildError(
                f"'{node.name}': countersink cone has no sketch "
                f"{params.get('sketch')!r} to place its axis."
            )
        circles = list(getattr(sk, '_circles', {}).values())
        if len(circles) != 1:
            raise FeatureBuildError(
                f"'{node.name}': countersink cone needs exactly one "
                "circle to place the axis; sketch "
                f"{getattr(sk, 'name', '?')!r} has {len(circles)}."
            )
        circ = circles[0]
        cx2, cy2 = float(circ.center.x), float(circ.center.y)
        wx, wy, wz = self._project_to_3d(plane_obj, cx2, cy2)
        nx, ny, nz = self._plane_normal(plane_obj)
        sign = self._prism_sign(node, params, nx, ny, nz)

        from OCC.Core.gp import gp_Pnt, gp_Dir, gp_Ax2
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCone

        ax = gp_Ax2(
            gp_Pnt(wx, wy, wz),
            gp_Dir(nx * sign, ny * sign, nz * sign),
        )
        r1_mm = r_large * 1000.0
        r2_mm = r_small * 1000.0
        h_mm = depth * 1000.0
        try:
            shape = BRepPrimAPI_MakeCone(ax, r1_mm, r2_mm, h_mm).Shape()
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}': BRepPrimAPI_MakeCone (countersink) "
                f"failed: r1={r1_mm:.4f}mm, r2={r2_mm:.4f}mm, "
                f"h={h_mm:.4f}mm — {type(exc).__name__}: {exc}"
            ) from exc
        if shape is None or shape.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': BRepPrimAPI_MakeCone (countersink) "
                f"produced a null shape (r1={r1_mm:.4f}, r2={r2_mm:.4f}, "
                f"h={h_mm:.4f})."
            )
        return shape
