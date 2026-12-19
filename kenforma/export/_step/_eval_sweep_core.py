"""Sweep, cut-sweep and spine-wire evaluation mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError
from kenforma.export._step.errors import SweepNoVolume
from kenforma.export._step.errors import SweepProfileFarFromPath
from kenforma.export._step.errors import SweepProfileHasHole
from kenforma.export._step.errors import SweepProfileNotClosed
from kenforma.export._step.errors import SweepSelfIntersection
from kenforma.export._step.sweep import _frustum_chain
from kenforma.export._step.sweep import _pipe_shell
from kenforma.export._step.sweep import _sharp_polyline_legs


class EvalSweepCoreMixin:
    def _sweep_along_spine(self, node, params):
        """Circular section(s) swept along a named spine wire.

        ``BRepOffsetAPI_MakePipeShell`` with Frenet mode
        (``SetMode(True)``). The circle is added with contact off
        and correction on. Contact would translate an already-centred
        profile until the path start sat on the profile edge, one
        tube radius off the sketched path. Correction turns a circle
        that lies in the path's plane until it is perpendicular to
        the tangent; without it that circle exports a solid of no
        volume. One circle is a constant pipe; two different radii
        are a taper along the path. An empty or missing spine raises.
        A solid with no volume raises rather than being exported.
        A circle whose centre is more than 1e-6 m from the spine
        wire warns. A Frenet pipe-shell keeps that section where
        it was sketched. A sharp taper is a frustum chain along
        the spine, so the section is placed on the spine.
        """
        spine_name = params.get('spine')
        sk, plane_obj = self._sketches_by_name.get(
            spine_name, (None, None))
        if sk is None:
            raise FeatureBuildError(
                f"'{node.name}': spine {spine_name!r} is not a "
                "sketch in this part, so there is no path to sweep."
            )
        spine_wire = self._open_wire(sk, plane_obj, node, role='spine')

        start_name = params.get('sketch_start')
        end_name = params.get('sketch_end')
        profiles = []
        centres_mm = []
        radii_mm = []
        at_sketch_origin = []
        for sketch_name in (start_name, end_name):
            if not sketch_name:
                continue
            psk, pplane = self._sketches_by_name.get(
                sketch_name, (None, None))
            if psk is None:
                raise FeatureBuildError(
                    f"'{node.name}': section {sketch_name!r} is not a "
                    "sketch in this part, so there is no profile to "
                    "sweep."
                )
            circles = list(getattr(psk, '_circles', {}).values())
            if len(circles) != 1:
                raise FeatureBuildError(
                    f"'{node.name}': sketch {getattr(psk, 'name', '?')!r} "
                    "must contain exactly one circle to sweep along "
                    "a spine."
                )
            circ = circles[0]
            # Sketch radius is SI metres; this builder works in mm.
            radii_mm.append(float(circ.radius) * 1000.0)
            cx_si, cy_si = float(circ.center.x), float(circ.center.y)
            at_sketch_origin.append(abs(cx_si) <= 1e-9 and abs(cy_si) <= 1e-9)
            centres_mm.append(self._project_to_3d(pplane, cx_si, cy_si))
            try:
                face = self._sketch_to_face(psk, pplane, node)
            except FeatureBuildError:
                raise
            except Exception as exc:
                raise FeatureBuildError(
                    f"'{node.name}': sweep profile "
                    f"{getattr(psk, 'name', '?')!r} has no circle "
                    f"this builder can read ({exc})."
                ) from exc
            wire = self._profile_outer_wire(face, node, psk)
            profiles.append(wire)
            if start_name == end_name:
                radii_mm = radii_mm[:1]
                break

        if not profiles:
            raise FeatureBuildError(
                f"'{node.name}': a sweep along a spine needs a "
                "circular profile."
            )

        # Distance to the spine wire, not to the path start: a
        # circle at the sketch origin is on the wire when the wire
        # passes through the origin, even if the path begins elsewhere.
        # 1e-6 m, in the millimetres this builder works in.
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
        from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
        from OCC.Core.gp import gp_Pnt

        off_spine_mm = 1e-3
        off_spine_gaps = []
        for centre in centres_mm:
            try:
                vertex = BRepBuilderAPI_MakeVertex(
                    gp_Pnt(float(centre[0]), float(centre[1]),
                           float(centre[2]))
                ).Vertex()
                extrema = BRepExtrema_DistShapeShape(spine_wire, vertex)
                extrema.Perform()
                if not extrema.IsDone() or extrema.NbSolution() == 0:
                    continue
                gap_mm = max(0.0, float(extrema.Value()))
            except Exception:
                continue
            if gap_mm > off_spine_mm:
                off_spine_gaps.append(gap_mm)

        # pythonocc 7.9 and 8.0.1 MakePipeShell, in the default
        # Transformed transition, sweeps only the first straight
        # leg of a sharp polyline. A second profile on that same
        # call is not done at all (the expansion-loop bore).
        # Equal radii are one constant section — the second
        # circle is the same pipe — so it is dropped and the
        # single-profile sweep, which does finish, is used.
        # A sharp taper is built leg by leg as cones: the
        # pipe-shell taper comes back as BSplines, and the
        # binder names those laterals as cones. Those cones
        # sit on the spine, not at an off-spine sketch.
        if (len(profiles) == 2 and len(radii_mm) == 2
                and abs(radii_mm[0] - radii_mm[1]) <= 1e-4):
            profiles = profiles[:1]
            radii_mm = radii_mm[:1]
        sharp_legs = _sharp_polyline_legs(spine_wire)
        use_frusta = bool(sharp_legs) and len(profiles) == 2
        # Reusable origin-centred profiles (sketched at (0, 0)) swept along a
        # non-origin spine translate cleanly to the spine's start point; profiles
        # explicitly sketched away from (0, 0) stay where sketched.
        if (not use_frusta and len(profiles) == 1 and off_spine_gaps
                and at_sketch_origin and at_sketch_origin[0]):
            from OCC.Core.BRepAdaptor import BRepAdaptor_CompCurve
            from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
            from OCC.Core.TopoDS import topods
            from OCC.Core.gp import gp_Trsf, gp_Vec

            cc = BRepAdaptor_CompCurve(spine_wire)
            p_start = cc.Value(cc.FirstParameter())
            c0 = centres_mm[0]
            trsf = gp_Trsf()
            trsf.SetTranslation(gp_Vec(
                float(p_start.X()) - float(c0[0]),
                float(p_start.Y()) - float(c0[1]),
                float(p_start.Z()) - float(c0[2]),
            ))
            profiles[0] = topods.Wire(
                BRepBuilderAPI_Transform(profiles[0], trsf, True).Shape()
            )
            off_spine_gaps = []
        if use_frusta:
            placement = 'The section is placed on the spine.'
        else:
            placement = 'The section stays where it was sketched.'
        for gap_mm in off_spine_gaps:
            self._warnings.append(
                f"'{node.name}': the circle centre is "
                f"{gap_mm:.4g} mm off the spine. {placement}"
            )
        try:
            if use_frusta:
                shape = _frustum_chain(sharp_legs, radii_mm[0], radii_mm[1])
            else:
                shape = _pipe_shell(
                    spine_wire, profiles, miter=sharp_legs is not None)
        except FeatureBuildError as exc:
            msg = str(exc)
            if msg.startswith(f"'{node.name}'"):
                raise
            raise FeatureBuildError(f"'{node.name}': {msg}") from exc
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}': sweep along spine {spine_name!r} "
                f"failed ({type(exc).__name__}: {exc}). The spine "
                "may not be a single open curve, or the profile "
                "may not be a circle. This refuses rather than "
                "exporting a part without the sweep its author "
                "asked for."
            ) from exc

        if shape is None or shape.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': sweep along spine {spine_name!r} "
                "produced no solid."
            )
        if self._solid_volume(shape) <= 0.0:
            raise FeatureBuildError(
                f"'{node.name}': sweep along spine {spine_name!r} "
                "produced a solid with no volume. This refuses "
                "rather than exporting an empty solid."
            )
        return shape

    def _sweep_general(self, node, params):
        """General MakePipeShell sweep: helix, polyline, or a non-circle section.

        Calls ``pipe_shell_plan`` / ``pipe_shell_builder`` with both
        Add flags explicit. The circle block does not come through here.
        """
        from kenforma.geometry.sweep_path import (
            TWIST_MULTI_EDGE,
            no_volume_reason,
            pipe_shell_plan,
            profile_has_circle,
            section_correction,
        )

        try:
            path_kind, spine, path_node = self._general_sweep_spine(node, params)
            start_name = params.get('sketch_start')
            end_name = params.get('sketch_end')
            guide_names = list(params.get('guides') or [])
            thin_si = params.get('thin_si')
            psk, pplane, face, wire = self._general_sweep_profile(
                node, start_name, allow_open=thin_si is not None)
            if end_name and end_name != start_name:
                self._general_sweep_profile(
                    node, end_name, allow_open=thin_si is not None)
            section = face if face is not None else wire
            if section is not None:
                self._refuse_profile_far_from_path(node, spine, section)
            start_sk, _ = self._sketches_by_name.get(start_name, (None, None))
            end_sk, _ = self._sketches_by_name.get(
                end_name or start_name, (None, None))
            circle = bool(
                start_sk is not None
                and end_sk is not None
                and profile_has_circle(start_sk, path_kind)
                and profile_has_circle(end_sk, path_kind)
            )
            twist = params.get('twist_rad') is not None or params.get(
                'twist_law') is not None
            scale = params.get('scale')
            scale_kind = None
            if scale is not None:
                scale_kind = 'samples' if len(scale) > 2 else 'linear'
            plan = pipe_shell_plan(
                path_kind,
                profile_has_circle=circle,
                orientation=params.get('orientation'),
                binormal=params.get('binormal'),
                twist=twist,
                scale=scale_kind,
                guides=bool(guide_names),
                thin=thin_si is not None,
            )
            if plan.legacy is not None:
                raise FeatureBuildError(
                    f"'{node.name}': a general sweep reached the "
                    f"legacy {plan.legacy} plan."
                )
            correction = plan.add_correction
            if correction is None:
                correction = plan.law_correction
            if correction is None:
                correction = section_correction(plan.base_frame or 'frenet')
            n_edges = self._wire_edge_count(spine)
            if twist and n_edges > 1:
                raise FeatureBuildError(TWIST_MULTI_EDGE)
            if len(guide_names) > 1:
                from kenforma.geometry.sweep_path import GUIDE_TOO_MANY
                raise FeatureBuildError(
                    GUIDE_TOO_MANY.format(name=node.name, n=len(guide_names)))
            if guide_names and n_edges > 1:
                from kenforma.geometry.sweep_path import GUIDE_MULTI_EDGE
                raise FeatureBuildError(
                    GUIDE_MULTI_EDGE.format(name=node.name))
            aux = None
            if plan.frame == 'aux' and n_edges <= 1 and not guide_names:
                aux = self._twist_auxiliary_wire(
                    spine, params, plan.base_frame or 'frenet')
            guide_wire = None
            if guide_names:
                guide_wire = self._sweep_guide_wire(node, guide_names[0])
            inner_wire = None
            if thin_si is not None:
                wire, inner_wire = self._thin_sweep_wires(
                    node, params, wire, face, psk, pplane)
            shape = self._make_pipe_shell(
                spine, wire, plan, params, node,
                aux=aux, correction=correction, scale=scale,
                guide=guide_wire,
            )
            if inner_wire is not None:
                inner = self._make_pipe_shell(
                    spine, inner_wire, plan, params, node,
                    aux=aux, correction=correction, scale=scale,
                    guide=guide_wire,
                )
                shape = self._cut(shape, inner)
        except (
            SweepProfileNotClosed, SweepProfileFarFromPath,
            SweepSelfIntersection, SweepProfileHasHole, SweepNoVolume,
            FeatureBuildError,
        ):
            raise
        except Exception as exc:
            # pythonocc-core 8.0.1 raises RuntimeError; Standard_Failure
            # is not a BaseException and cannot be caught.
            raise FeatureBuildError(
                f"'{node.name}': sweep failed "
                f"({type(exc).__name__}: {exc})."
            ) from exc

        solid_ok = True
        if hasattr(shape, 'IsNull') and shape.IsNull():
            solid_ok = False
        volume = self._solid_volume(shape) if solid_ok else float('nan')
        refused = no_volume_reason(node.name, volume)
        if refused:
            raise SweepNoVolume(refused)
        self._refuse_self_intersecting_sweep(node, shape)
        if face is None:
            face = self._face_from_closed_wire(wire, node)
        self._orientation_postcheck(node, params, face, spine)
        return shape

    def _general_sweep_spine(self, node, params):
        """``(path_kind, spine_wire, path_node)`` for a general sweep."""
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.gp import gp_Pnt

        path_name = params.get('path_feature')
        if path_name:
            path_node = self._path_by_name.get(path_name)
            if path_node is None:
                raise FeatureBuildError(
                    f"'{node.name}': path {path_name!r} is not a "
                    "helix, polyline path, or 3D sketch in this part."
                )
            if path_node.kind == 'helix':
                helix = self._helix_wire_from_params(path_node.params or {})
                from OCC.Core.TopAbs import TopAbs_EDGE
                if helix.ShapeType() == TopAbs_EDGE:
                    helix = BRepBuilderAPI_MakeWire(helix).Wire()
                return (
                    'helix',
                    helix,
                    path_node,
                )
            if path_node.kind == 'sketch_3d':
                sketch = (path_node.params or {}).get('sketch')
                if sketch is None:
                    raise FeatureBuildError(
                        f"'{node.name}': 3D sketch {path_name!r} "
                        "has no path."
                    )
                points = sketch.path_points_si()
                return (
                    'polyline',
                    self._polyline_wire_from_params({'points_si': points}),
                    path_node,
                )
            return (
                'polyline',
                self._polyline_wire_from_params(path_node.params or {}),
                path_node,
            )
        spine_name = params.get('spine')
        if spine_name:
            sk, plane_obj = self._sketches_by_name.get(
                spine_name, (None, None))
            if sk is None:
                raise FeatureBuildError(
                    f"'{node.name}': spine {spine_name!r} is not a "
                    "sketch in this part, so there is no path to sweep."
                )
            return (
                'sketch',
                self._open_wire(sk, plane_obj, node, role='spine'),
                None,
            )
        length_si = params.get('length_si')
        if length_si is None:
            raise FeatureBuildError(
                f"'{node.name}': a general sweep needs a path or a length."
            )
        z_off = float(params.get('z_offset') or 0.0) * 1000.0
        length_mm = float(length_si) * 1000.0
        edge = BRepBuilderAPI_MakeEdge(
            gp_Pnt(0.0, 0.0, z_off),
            gp_Pnt(0.0, 0.0, z_off + length_mm),
        ).Edge()
        return 'straight', BRepBuilderAPI_MakeWire(edge).Wire(), None
