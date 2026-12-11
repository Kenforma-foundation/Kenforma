"""Core shell/hollow solid construction & face-thickness lookup mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError


class EvalShellCoreMixin:
    def _hollow_solid(self, node, params, solid):
        """Run ``BRepOffset_MakeOffset.MakeThickSolid`` on one solid.

        Arguments match today's ``MakeThickSolidByJoin`` on a uniform
        shell (Skin, Intersection=False, SelfInter=False, GeomAbs_Arc,
        RemoveIntEdges=False, Tol 1e-3 mm). Per-face walls use
        ``SetOffsetOnFace``. The closed path still promotes a
        ``TopoDS_Shell`` through ``_solid_from_closed_shell`` and wraps
        the cut in ``FeatureBuildError``.
        """
        from kenforma.geometry.rounding_select import (
            shell_face_thickness, shell_opening_ids,
        )
        from OCC.Core.BRepOffset import BRepOffset_MakeOffset, BRepOffset_Skin
        from OCC.Core.GeomAbs import GeomAbs_Arc

        if solid is None or solid.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': a shell needs a solid to hollow, "
                "and this part has none yet. Add a body first, or "
                f"remove '{node.name}'."
            )

        import math

        try:
            thickness_si = float(params.get('thickness_si'))
        except (TypeError, ValueError):
            thickness_si = 0.0
        if not math.isfinite(thickness_si) or thickness_si <= 0.0:
            raise FeatureBuildError(
                f"'{node.name}': shell thickness must be positive, "
                f"got {params.get('thickness_si')!r}."
            )
        thickness_mm = thickness_si * 1000.0
        override_si = shell_face_thickness(params)
        override_mm = {}
        for ident, value in override_si.items():
            try:
                value_si = float(value)
            except (TypeError, ValueError):
                value_si = float('nan')
            if not math.isfinite(value_si) or value_si <= 0.0:
                raise FeatureBuildError(
                    f"'{node.name}': face_thickness={ident!r} needs a "
                    f"positive finite wall, got {value!r}."
                )
            override_mm[ident] = value_si * 1000.0

        opening_ids = shell_opening_ids(params)
        opening_faces = []
        for ident in opening_ids:
            named = self._shell_opening_face(node, ident)
            for occ_face in self._matched_faces_on(
                    solid, named, node, 'shell'):
                opening_faces.append(occ_face)

        override_faces = {}
        for ident, value_mm in override_mm.items():
            named = self._shell_override_face(node, ident)
            matched = self._matched_faces_on(solid, named, node, 'shell')
            if not matched:
                raise FeatureBuildError(
                    f"'{node.name}' asks for a wall on {ident!r}, "
                    "which is not an active face on this part."
                )
            for occ_face in matched:
                override_faces[occ_face] = (ident, value_mm)

        vol_before = self._solid_volume(solid)
        face_ids = {}
        if override_faces:
            face_ids = self._shell_face_identifiers(solid, node)
            self._refuse_mixed_shell_tangent_chain(
                node, solid, opening_faces, override_faces, face_ids,
                thickness_mm)
            self._refuse_mixed_shell_concave_blend(
                node, solid, opening_faces, override_faces, face_ids,
                thickness_mm)
        # Curvature first, then thicker-than-solid — the viewport
        # compiler's order. A filleted cube that also fails clearance
        # must raise the same sentence on both paths (#3126).
        self._refuse_if_shell_past_convex_radius(
            node, solid, opening_faces, thickness_mm, override_faces,
            face_ids)
        self._refuse_if_shell_thicker_than_solid(
            node, solid, opening_faces, thickness_mm, vol_before,
            override_faces=override_faces)

        try:
            maker = BRepOffset_MakeOffset()
            maker.Initialize(
                solid, -thickness_mm, 1.0e-3, BRepOffset_Skin,
                False, False, GeomAbs_Arc, False, False)
            for occ_face in opening_faces:
                maker.AddFace(occ_face)
            for occ_face, (_ident, value_mm) in override_faces.items():
                maker.SetOffsetOnFace(occ_face, -value_mm)
            maker.MakeThickSolid()
            if not maker.IsDone():
                raise RuntimeError(
                    'BRepOffset_MakeOffset.MakeThickSolid was not done')
            shape = maker.Shape()
        except FeatureBuildError:
            raise
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}': inward offset of {thickness_mm:.4f} mm "
                f"failed ({type(exc).__name__}: {exc}). The wall may "
                "be thicker than the solid, or an opening face may "
                "not sit on the solid as it stands. This refuses "
                "rather than exporting a part without the shell its "
                "author asked for."
            ) from exc

        if shape is None or shape.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': inward offset of {thickness_mm:.4f} mm "
                "produced no solid."
            )

        if opening_ids:
            self._refuse_if_shell_did_not_hollow(
                node, solid, shape, thickness_mm, vol_before)
            self._refuse_if_shell_count_wrong(node, shape, openings=True)
            return shape

        # MakeThickSolid of a closed filleted box returns the
        # inward offset as a TopoDS_Shell. BRepAlgoAPI_Cut refuses a
        # shell tool, so a closed shell becomes a solid first. An
        # open shell is refused here and is never wrapped.
        # The cut itself raises a bare RuntimeError when it is not
        # done. That sits outside the offset handler above, and
        # evaluate() would warn and keep the unhollowed solid.
        # Name it as a build error instead.
        shape = self._solid_from_closed_shell(node, shape)
        try:
            hollow = self._cut(solid, shape)
        except FeatureBuildError:
            raise
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}': cutting the inward offset out of the "
                f"solid failed ({type(exc).__name__}: {exc}). This "
                "refuses rather than exporting a part without the "
                "shell its author asked for."
            ) from exc
        if hollow is None or hollow.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': cutting the inward offset out of the "
                "solid produced no hollow body."
            )
        self._refuse_if_shell_did_not_hollow(
            node, solid, hollow, thickness_mm, vol_before)
        self._refuse_if_shell_count_wrong(node, hollow, openings=False)
        return hollow

    def _solid_from_closed_shell(self, node, shape):
        """Promote a closed offset shell to a solid. Leave a solid alone.

        ``ShapeFix_Solid.SolidFromShell`` runs only after
        ``BRepCheck_Shell.Closed`` reports the shell closed and no
        non-degenerated edge is free. A zero-length edge
        (``BRep_Tool.Degenerated``) is not an opening: a box with all
        twelve edges filleted leaves those on the inward offset and
        is still closed. An open shell raises ``FeatureBuildError``
        naming which check failed. The solid must then pass
        ``BRepCheck_Analyzer``, carry a shell ``Orientation`` of
        ``BRepCheck_NoError``, and have positive GProp volume.
        """
        from OCC.Core.BRepCheck import (
            BRepCheck_Analyzer,
            BRepCheck_NoError,
            BRepCheck_Shell,
        )
        from OCC.Core.ShapeFix import ShapeFix_Solid
        from OCC.Core.TopAbs import TopAbs_SHELL, TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods

        if shape is None or shape.IsNull():
            return shape
        if shape.ShapeType() != TopAbs_SHELL:
            return shape

        shell = topods.Shell(shape)
        closed = int(BRepCheck_Shell(shell).Closed(False))
        free_edges = self._free_edge_count(shell)
        closed_ok = closed == int(BRepCheck_NoError)
        if not closed_ok or free_edges:
            reasons = []
            if not closed_ok:
                reasons.append(
                    f"BRepCheck_Shell.Closed status {closed} "
                    f"(a closed shell reports {int(BRepCheck_NoError)})"
                )
            if free_edges:
                noun = 'edge' if free_edges == 1 else 'edges'
                reasons.append(
                    f"{free_edges} free {noun} "
                    "(each meets fewer than two faces)"
                )
            detail = '; '.join(reasons)
            raise FeatureBuildError(
                f"'{node.name}': inward offset is an open shell "
                f"({detail}). An open shell is not wrapped into a solid."
            )

        try:
            fixer = ShapeFix_Solid()
            fixer.SetCreateOpenSolidMode(False)
            solid = fixer.SolidFromShell(shell)
        except FeatureBuildError:
            raise
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}': inward offset is a closed shell, but "
                "ShapeFix_Solid.SolidFromShell failed "
                f"({type(exc).__name__}: {exc})."
            ) from exc
        if solid is None or solid.IsNull() or solid.ShapeType() != TopAbs_SOLID:
            raise FeatureBuildError(
                f"'{node.name}': inward offset is a closed shell, but "
                "ShapeFix_Solid.SolidFromShell produced no solid."
            )

        volume = self._solid_volume(solid)
        if volume < 0.0:
            solid.Reverse()
            volume = self._solid_volume(solid)

        if not BRepCheck_Analyzer(solid).IsValid():
            raise FeatureBuildError(
                f"'{node.name}': ShapeFix_Solid.SolidFromShell produced "
                "a solid that BRepCheck_Analyzer reports invalid."
            )
        walk = TopExp_Explorer(solid, TopAbs_SHELL)
        if not walk.More():
            raise FeatureBuildError(
                f"'{node.name}': ShapeFix_Solid.SolidFromShell produced "
                "a solid with no shell to orient."
            )
        oriented = BRepCheck_Shell(topods.Shell(walk.Current())).Orientation(False)
        if int(oriented) != int(BRepCheck_NoError):
            raise FeatureBuildError(
                f"'{node.name}': ShapeFix_Solid.SolidFromShell produced "
                "a solid whose shell is not correctly oriented "
                f"(BRepCheck_Shell orientation status {int(oriented)})."
            )
        if volume <= 0.0:
            raise FeatureBuildError(
                f"'{node.name}': ShapeFix_Solid.SolidFromShell produced "
                f"a solid whose volume is {volume:.4f} mm³, which is "
                "not positive."
            )
        return solid

    @staticmethod
    def _free_edge_count(shell) -> int:
        """Non-degenerated edges that meet fewer than two faces.

        ``BRep_Tool.Degenerated`` marks a zero-length edge. Counting
        those as free made a closed all-edges fillet look open
        (``BRepCheck_Shell.Closed`` was already ``NoError``).
        """
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
        from OCC.Core.TopExp import topexp
        from OCC.Core.TopoDS import topods
        from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

        ancestors = TopTools_IndexedDataMapOfShapeListOfShape()
        topexp.MapShapesAndAncestors(
            shell, TopAbs_EDGE, TopAbs_FACE, ancestors)
        free = 0
        for index in range(1, ancestors.Size() + 1):
            edge = topods.Edge(ancestors.FindKey(index))
            if BRep_Tool.Degenerated(edge):
                continue
            if ancestors.FindFromIndex(index).Size() < 2:
                free += 1
        return free

    def _shell_override_face(self, node, selector):
        """The NamedFace a per-face wall names, or a build error.

        An override must be active at build. A face an upstream edit
        removed is not silently given the default.
        """
        try:
            return self._part.named_face(selector)
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}' asks for a wall on {selector!r}, "
                f"which is not an active face on this part: {exc}."
            ) from exc

    def _shell_face_identifiers(self, solid, node):
        """OCC face → registry identifier for faces this matcher can name."""
        from kenforma.geometry.step_import import iter_faces

        registry = getattr(self._part, '_face_registry', None)
        if registry is None:
            return {}
        named = []
        for face in getattr(registry, 'all_faces', lambda: ())():
            status = getattr(face, 'status', None)
            name = getattr(status, 'name', None)
            if name is not None and name != 'ACTIVE':
                continue
            named.append(face)
        out = {}
        for occ_face in iter_faces(solid):
            for candidate in named:
                try:
                    matched = self._matched_faces_on(
                        solid, candidate, node, 'shell')
                except FeatureBuildError:
                    continue
                except Exception:
                    continue
                if any(occ_face.IsSame(item) for item in matched):
                    out[occ_face] = candidate.identifier
                    break
        return out

    def _shell_face_thickness_mm(
            self, occ_face, default_mm, override_faces) -> float:
        for stored, (_ident, value_mm) in override_faces.items():
            if occ_face.IsSame(stored):
                return float(value_mm)
        return float(default_mm)
