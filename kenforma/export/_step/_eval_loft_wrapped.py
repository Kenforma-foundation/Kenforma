"""Wrapped-section loft and chart-edge helper mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError


class EvalLoftWrappedMixin:
    def _wire_from_corresponded(
        self, sk, plane_obj, node, rewrite, *, piecewise_spline=False,
    ):
        kind, nodes_2d = rewrite
        if kind == 'spline':
            if piecewise_spline:
                wire = self._piecewise_closed_bspline_wire(nodes_2d, plane_obj)
            else:
                wire = self._closed_bspline_wire(nodes_2d, plane_obj)
            face = self._checked_profile_face(
                wire, node.name, getattr(sk, 'name', '?'), 'spline',
            )
            return self._profile_outer_wire(face, node, sk)
        wire = self._polygon_wire_from_nodes(nodes_2d, plane_obj)
        face = self._occ_face_from_wire(wire, getattr(sk, 'name', '?'))
        return self._profile_outer_wire(face, node, sk)

    @classmethod
    def _thru_sections_guide_callable(cls, maker):
        """Callable guide-curve method on this ThruSections wrap, or None."""
        for name in cls._THRU_SECTIONS_GUIDE_ATTRS:
            cand = getattr(maker, name, None)
            if callable(cand):
                return cand
        return None

    @staticmethod
    def _make_pipe_shell_available():
        """True when this wrap can construct ``BRepOffsetAPI_MakePipeShell``."""
        try:
            from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell
        except ImportError:
            return False
        return BRepOffsetAPI_MakePipeShell is not None

    def _thru_sections_attach_guides(self, maker, guides, node):
        """Attach guide wires if this OCC wrap exposes the method.

        A literal AddGuide instance call is an AttributeError on the
        laptop (pythonocc-core 7.9.3). Probe the wrap; refuse when
        none of the known names is callable, rather than exporting
        an unguided loft the author did not ask for.
        """
        if not guides:
            return
        add_guide = self._thru_sections_guide_callable(maker)
        if add_guide is None:
            raise FeatureBuildError(
                f"'{node.name}': this OpenCASCADE wrap has no "
                "ThruSections guide-curve method, so a loft with "
                "guides cannot be built. Remove guides= from "
                f"'{node.name}'."
            )
        for guide in guides:
            add_guide(guide)

    def _wrapped_feature(self, name):
        """The ``wrapped_section`` feature named ``name``, or ``None``."""
        if not isinstance(name, str):
            return None
        for feature in self._part._features:
            if feature.name == name and feature.kind == 'wrapped_section':
                return feature
        return None

    @staticmethod
    def _wrapped_profile_verb(node) -> str:
        kind = getattr(node, 'kind', '')
        hollow = bool((getattr(node, 'params', None) or {}).get('hollow'))
        if kind == 'cut_extrude':
            return 'cut_extrude'
        if kind == 'revolve':
            return 'cut_revolve' if hollow else 'revolve'
        if kind == 'sweep':
            return 'cut_sweep' if hollow else 'sweep'
        if kind == 'loft':
            return 'cut_loft' if hollow else 'loft'
        return 'extrude'

    def _backstop_wrapped(self, node, params, error_cls):
        """Item 8 sentence if a wrapped section reaches a planar builder."""
        from kenforma.geometry.wrap_sketch import planar_refusal

        verb = self._wrapped_profile_verb(node)
        for key in ('sketch', 'sketch_start', 'sketch_end'):
            feature = self._wrapped_feature((params or {}).get(key))
            if feature is None:
                continue
            sketch_name = (feature.params or {}).get('sketch') or feature.name
            raise error_cls(planar_refusal(node.name, sketch_name, verb))

    def _section_from_feature(self, feature):
        from kenforma.geometry.wrap_sketch import WrappedSection

        params = feature.params or {}
        return WrappedSection(
            name=feature.name,
            sketch_name=params.get('sketch') or '',
            surface=params.get('surface') or 'cylinder',
            radius=float(params.get('radius') or 0.0),
            half_angle=params.get('half_angle'),
            axis=tuple(params.get('axis') or (0.0, 0.0, 1.0)),
            origin=tuple(params.get('origin') or (0.0, 0.0, 0.0)),
            carrier=params.get('carrier'),
        )

    def _backstop_wrapped_loft(self, node, params, error_cls):
        """Repeat the Part loft refusals if a wrapped section is built."""
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.geometry.wrap_sketch import (
            guides_refusal,
            lift_planar,
            profile_kind_refusal,
            profile_vertices,
            vertex_count_refusal,
            winding_refusal,
            windings_oppose,
            world_points_of_section,
        )

        if params.get('guides'):
            raise error_cls(guides_refusal(node.name))
        worlds = []
        labels = []
        counts = []
        for name in list(params.get('sketches') or []):
            feature = self._wrapped_feature(name)
            if feature is not None:
                section = self._section_from_feature(feature)
                sketch, _plane = self._sketches_by_name.get(
                    section.sketch_name, (None, None))
                uv = profile_vertices(sketch)
                if uv is None:
                    raise error_cls(
                        profile_kind_refusal(node.name, section.sketch_name),
                        code='profile_kind')
                worlds.append(world_points_of_section(section, sketch))
                labels.append(section.sketch_name)
                counts.append(len(uv))
                continue
            sketch, plane = self._sketches_by_name.get(name, (None, None))
            uv = profile_vertices(sketch)
            labels.append(getattr(sketch, 'name', name))
            counts.append(0 if uv is None else len(uv))
            frame = sketch_plane_frame(plane) if plane is not None else None
            if frame is None or uv is None:
                worlds.append(None)
            else:
                worlds.append(lift_planar(frame, uv))
        for index in range(len(counts) - 1):
            if counts[index] != counts[index + 1]:
                raise error_cls(
                    vertex_count_refusal(
                        node.name, counts[index], counts[index + 1],
                        labels[index], labels[index + 1]),
                    code='vertex_count')
        for index in range(len(worlds) - 1):
            left, right = worlds[index], worlds[index + 1]
            if left and right and windings_oppose(left, right):
                raise error_cls(
                    winding_refusal(
                        node.name, labels[index], labels[index + 1]),
                    code='winding')

    def _wrapped_occ_surface(self, section):
        from OCC.Core.Geom import Geom_ConicalSurface, Geom_CylindricalSurface
        from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt

        from kenforma.geometry.datum_plane import angle0_basis

        u0, _v0, axis = angle0_basis(section.axis)
        ax3 = gp_Ax3(
            gp_Pnt(*(component * 1000.0 for component in section.origin)),
            gp_Dir(*axis),
            gp_Dir(*u0),
        )
        radius_mm = float(section.radius) * 1000.0
        if section.surface == 'cone':
            return Geom_ConicalSurface(ax3, float(section.half_angle), radius_mm)
        return Geom_CylindricalSurface(ax3, radius_mm)

    def _chart_edge(self, surface_geom, section, s0, z0, s1, z1):
        """One surface edge, then ``BuildCurves3d(edge, 1e-7)``."""
        from kenforma.export._step.evaluator import _chart_uv_mm
        from kenforma.export._step.evaluator import _interpolate_pcurve
        import math

        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
        from OCC.Core.BRepLib import breplib

        if section.surface == 'cone' and (z1 - z0) != 0.0:
            curve = _interpolate_pcurve(
                'cone', section.radius, section.half_angle,
                s0, z0, s1, z1)
            maker = BRepBuilderAPI_MakeEdge(curve, surface_geom, 0.0, 1.0)
        else:
            from OCC.Core.Geom2d import Geom2d_Line, Geom2d_TrimmedCurve
            from OCC.Core.gp import gp_Dir2d, gp_Pnt2d

            u0, v0 = _chart_uv_mm(
                section.surface, section.radius, section.half_angle, s0, z0)
            u1, v1 = _chart_uv_mm(
                section.surface, section.radius, section.half_angle, s1, z1)
            du, dv = u1 - u0, v1 - v0
            length = math.hypot(du, dv)
            if length < 1e-15:
                return None
            line = Geom2d_Line(gp_Pnt2d(u0, v0), gp_Dir2d(du, dv))
            trimmed = Geom2d_TrimmedCurve(line, 0.0, length)
            maker = BRepBuilderAPI_MakeEdge(
                trimmed, surface_geom, 0.0, length)
        if not maker.IsDone():
            raise RuntimeError('chart edge was not done')
        edge = maker.Edge()
        breplib.BuildCurves3d(edge, 1e-7)
        return edge

    def _wrapped_wire(self, section, uv):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeWire

        surface = self._wrapped_occ_surface(section)
        maker = BRepBuilderAPI_MakeWire()
        count = len(uv)
        for index, start in enumerate(uv):
            end = uv[(index + 1) % count]
            edge = self._chart_edge(
                surface, section, start[0], start[1], end[0], end[1])
            if edge is not None:
                maker.Add(edge)
        if not maker.IsDone():
            raise RuntimeError('wrapped section wire was not done')
        return maker.Wire(), surface

    def _cap_face(self, wire, surface, planar: bool):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

        if planar or surface is None:
            maker = BRepBuilderAPI_MakeFace(wire)
        else:
            maker = BRepBuilderAPI_MakeFace(surface, wire)
        if not maker.IsDone():
            raise RuntimeError('wrapped loft cap was not done')
        return maker.Face()

    def _solid_from_sew(self, shape):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeSolid
        from OCC.Core.TopAbs import TopAbs_SHELL, TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods

        if shape is None or shape.IsNull():
            return None

        def collected(kind):
            found = []
            explorer = TopExp_Explorer(shape, kind)
            while explorer.More():
                current = explorer.Current()
                if kind == TopAbs_SOLID:
                    found.append(topods.Solid(current))
                else:
                    found.append(topods.Shell(current))
                explorer.Next()
            return found

        solids = collected(TopAbs_SOLID)
        if len(solids) == 1:
            return solids[0]
        if len(solids) > 1:
            return None
        shells = collected(TopAbs_SHELL)
        if len(shells) != 1:
            return None
        maker = BRepBuilderAPI_MakeSolid(shells[0])
        if not maker.IsDone():
            return None
        return maker.Solid()

    def _sew_wrapped_solid(self, shell, caps, node, error_cls):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Sewing
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepLib import breplib

        sew = BRepBuilderAPI_Sewing(1e-6)
        sew.Add(shell)
        for cap in caps:
            sew.Add(cap)
        sew.Perform()
        solid = self._solid_from_sew(sew.SewedShape())
        if solid is None:
            raise error_cls(
                f"'{node.name}': wrapped loft did not sew into one valid solid.")
        try:
            breplib.OrientClosedSolid(solid)
        except Exception:
            pass
        if not BRepCheck_Analyzer(solid).IsValid():
            raise error_cls(
                f"'{node.name}': wrapped loft did not sew into one valid solid.")
        return solid

    def _loft_wrapped(self, node, params, error_cls):
        """Construction C: open ``ThruSections``, surface caps, sew."""
        from kenforma.export._step.evaluator import _points_coplanar
        from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections

        from kenforma.geometry.wrap_sketch import (
            profile_vertices,
            world_points_of_section,
        )

        try:
            built = []
            for name in list(params.get('sketches') or []):
                feature = self._wrapped_feature(name)
                if feature is not None:
                    section = self._section_from_feature(feature)
                    sketch, _plane = self._sketches_by_name.get(
                        section.sketch_name, (None, None))
                    uv = profile_vertices(sketch)
                    wire, surface = self._wrapped_wire(section, uv)
                    world = world_points_of_section(section, sketch) or []
                    built.append((wire, surface, _points_coplanar(world)))
                else:
                    sketch, plane = self._sketches_by_name.get(
                        name, (None, None))
                    built.append((self._loft_wire(sketch, plane, node), None, True))
            smooth_param = params.get('smooth')
            ruled = (smooth_param is False) or (len(built) == 2 and not smooth_param)
            maker = BRepOffsetAPI_ThruSections(False, ruled)
            maker.CheckCompatibility(False)
            for wire, _surface, _planar in built:
                maker.AddWire(wire)
            maker.Build()
            if not maker.IsDone():
                raise RuntimeError('BRepOffsetAPI_ThruSections was not done')
            shell = maker.Shape()
            caps = [
                self._cap_face(wire, surface, planar)
                for wire, surface, planar in (built[0], built[-1])
            ]
            return self._sew_wrapped_solid(shell, caps, node, error_cls)
        except error_cls:
            raise
        except FeatureBuildError:
            raise
        except Exception as exc:
            raise error_cls(
                f"'{node.name}': wrapped loft did not sew into one valid solid."
            ) from exc

    @staticmethod
    def _fmt_measured(value, limit) -> str:
        """Shortest round-trip that still distinguishes ``value`` from ``limit``."""
        if value == limit:
            return format(value, '.16g')
        for prec in range(1, 17):
            text = format(value, f'.{prec}g')
            try:
                parsed = float(text)
            except ValueError:
                continue
            if (parsed <= limit) == (value <= limit) and parsed != limit:
                return text
        return format(value, '.16g')

    def _loft_maker_not_done(self, node, params, exc=None):
        import OCC
        guides = list(params.get('guides') or [])
        extra = f', guide={guides[0]!r}' if guides else ''
        detail = f'{type(exc).__name__}: {exc}' if exc is not None else ''
        if detail:
            extra = f'{extra}; {detail}' if extra else f'; {detail}'
        message = (
            f"'{node.name}': loft was not done (pythonocc {OCC.VERSION}, "
            f"smoothing={params.get('smooth')}, "
            f"continuity={params.get('continuity')}, "
            f"max_degree={params.get('max_degree')}{extra})."
        )
        if exc is None:
            raise FeatureBuildError(message)
        raise FeatureBuildError(message) from exc

    def _loft_correspondence_sentence(self, node, names, reason):
        listed = ', '.join(str(name) for name in names)
        return (
            f"'{node.name}': loft correspondence could not be resolved "
            f"({reason}) for sections {listed}."
        )
