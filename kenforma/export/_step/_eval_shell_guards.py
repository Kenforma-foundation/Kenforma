"""Mixed-shell tangent-chain, concave-blend & convexity guard mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError


class EvalShellGuardsMixin:
    def _refuse_mixed_shell_tangent_chain(
            self, node, solid, opening_faces, override_faces, face_ids,
            default_mm) -> None:
        """Refuse mixed thicknesses on a G1-tangent chain.

        After ``BRepLib.EncodeRegularity(shape, 1e-6)``, an edge is G1
        when ``BRep_Tool.Continuity`` is not ``GeomAbs_C0``.
        Uniform shells skip this check. When it runs,
        ``EncodeRegularity`` writes those flags onto a
        ``BRepBuilderAPI_Copy`` of ``solid``, not onto
        ``current_solid``.
        """
        from kenforma.geometry.step_import import iter_faces, same_occ_face
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Copy
        from OCC.Core.BRepLib import breplib
        from OCC.Core.GeomAbs import GeomAbs_C0
        from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
        from OCC.Core.TopExp import topexp
        from OCC.Core.TopoDS import topods
        from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

        if not override_faces:
            return
        probe = BRepBuilderAPI_Copy(solid).Shape()
        breplib.EncodeRegularity(probe, 1.0e-6)
        original_faces = list(iter_faces(solid))
        probe_faces = list(iter_faces(probe))
        to_original = {
            id(copied): orig
            for copied, orig in zip(probe_faces, original_faces)
        }

        def original_of(face):
            return to_original.get(id(face), face)

        remaining = [
            face for face in probe_faces
            if not any(
                same_occ_face(original_of(face), opened)
                for opened in opening_faces)
        ]
        parent = {id(face): face for face in remaining}

        def find(face):
            key = id(face)
            while id(parent[key]) != key:
                parent[key] = parent[id(parent[key])]
                key = id(parent[key])
            return parent[key]

        def union(a, b):
            ra, rb = find(a), find(b)
            if id(ra) != id(rb):
                parent[id(ra)] = rb

        ancestors = TopTools_IndexedDataMapOfShapeListOfShape()
        topexp.MapShapesAndAncestors(
            probe, TopAbs_EDGE, TopAbs_FACE, ancestors)
        for index in range(1, ancestors.Size() + 1):
            edge = topods.Edge(ancestors.FindKey(index))
            faces = ancestors.FindFromIndex(index)
            if faces.Size() != 2:
                continue
            f1 = topods.Face(faces.First())
            f2 = topods.Face(faces.Last())
            if id(f1) not in parent or id(f2) not in parent:
                # Remaining-face list uses different Python wrappers.
                left = next((f for f in remaining if f.IsSame(f1)), None)
                right = next((f for f in remaining if f.IsSame(f2)), None)
                if left is None or right is None:
                    continue
                f1, f2 = left, right
            try:
                continuity = BRep_Tool.Continuity(edge, f1, f2)
            except Exception:
                continue
            if int(continuity) == int(GeomAbs_C0):
                continue
            union(f1, f2)

        groups = {}
        for face in remaining:
            root = id(find(face))
            groups.setdefault(root, []).append(face)
        for faces in groups.values():
            if len(faces) < 2:
                continue
            named = []
            values = []
            for face in faces:
                orig = original_of(face)
                value = self._shell_face_thickness_mm(
                    orig, default_mm, override_faces)
                ident = self._shell_curvature_face_name(
                    orig, face_ids, override_faces, node)
                named.append(ident)
                values.append(value)
            if len(set(values)) < 2:
                continue
            raise FeatureBuildError(
                f"'{node.name}': face_thickness mixes values on the "
                f"G1-tangent chain {', '.join(named)}."
            )

    def _refuse_mixed_shell_concave_blend(
            self, node, solid, opening_faces, override_faces, face_ids,
            default_mm) -> None:
        """Refuse mixed walls across a concave remaining edge.

        ``GeomAbs_Arc`` builds a tube at a concave edge from one
        ancestor's offset. Two different walls have no well-defined
        blend radius, so this refuses rather than guessing.
        """
        from kenforma.geometry.step_import import iter_faces, same_occ_face
        from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
        from OCC.Core.TopExp import topexp
        from OCC.Core.TopoDS import topods
        from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

        if not override_faces:
            return
        remaining = [
            face for face in iter_faces(solid)
            if not any(same_occ_face(face, opened) for opened in opening_faces)
        ]
        ancestors = TopTools_IndexedDataMapOfShapeListOfShape()
        topexp.MapShapesAndAncestors(
            solid, TopAbs_EDGE, TopAbs_FACE, ancestors)
        for index in range(1, ancestors.Size() + 1):
            edge = topods.Edge(ancestors.FindKey(index))
            faces = ancestors.FindFromIndex(index)
            if faces.Size() != 2:
                continue
            f1 = topods.Face(faces.First())
            f2 = topods.Face(faces.Last())
            left = next((f for f in remaining if f.IsSame(f1)), None)
            right = next((f for f in remaining if f.IsSame(f2)), None)
            if left is None or right is None:
                continue
            w1 = self._shell_face_thickness_mm(
                left, default_mm, override_faces)
            w2 = self._shell_face_thickness_mm(
                right, default_mm, override_faces)
            if abs(w1 - w2) <= 1e-9:
                continue
            n1 = self._outward_face_normal_at_edge(left, edge)
            n2 = self._outward_face_normal_at_edge(right, edge)
            a = self._shell_curvature_face_name(
                left, face_ids, override_faces, node)
            b = self._shell_curvature_face_name(
                right, face_ids, override_faces, node)
            if n1 is None or n2 is None:
                raise FeatureBuildError(
                    f"'{node.name}': face_thickness mixes values on the "
                    f"edge between {a} and {b}, and the face normal at "
                    f"the edge midpoint could not be computed."
                )
            if not self._edge_is_concave_on_solid(solid, edge, n1, n2):
                continue
            raise FeatureBuildError(
                f"'{node.name}': face_thickness mixes values on the "
                f"concave edge between {a} and {b}."
            )

    def _edge_is_concave_on_solid(self, solid, edge, n1, n2) -> bool:
        """True when the material occupies more than 180° at ``edge``.

        Four quadrant samples in the plane of the outward normals
        at the edge midpoint: one inside is a convex corner; three
        inside is a concave notch. That is the edge where
        ``GeomAbs_Arc`` would build a tube from a single offset.
        """
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
        from OCC.Core.TopAbs import TopAbs_IN
        from OCC.Core.gp import gp_Pnt

        try:
            curve = BRepAdaptor_Curve(edge)
            mid = 0.5 * (curve.FirstParameter() + curve.LastParameter())
            point = curve.Value(mid)
        except Exception:
            return False
        px, py, pz = point.X(), point.Y(), point.Z()
        eps = 1.0e-3
        inside = 0
        classifier = BRepClass3d_SolidClassifier(solid)
        for s1, s2 in ((1.0, 1.0), (1.0, -1.0), (-1.0, 1.0), (-1.0, -1.0)):
            probe = gp_Pnt(
                px + eps * (s1 * n1[0] + s2 * n2[0]),
                py + eps * (s1 * n1[1] + s2 * n2[1]),
                pz + eps * (s1 * n1[2] + s2 * n2[2]),
            )
            try:
                classifier.Perform(probe, 1.0e-6)
            except Exception:
                continue
            if classifier.State() == TopAbs_IN:
                inside += 1
        return inside >= 3

    @staticmethod
    def _outward_face_normal_at_edge(face, edge):
        """Outward unit normal of ``face`` at the midpoint of ``edge``.

        Uses the edge pcurve UV when the edge lies on the face,
        else projects the midpoint onto the surface. The surface
        normal is flipped when the face is ``TopAbs_REVERSED``.
        """
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
        from OCC.Core.BRepLProp import BRepLProp_SLProps
        from OCC.Core.GeomAPI import GeomAPI_ProjectPointOnSurf
        from OCC.Core.TopAbs import TopAbs_REVERSED

        u = v = None
        try:
            pcurve, first, last = BRep_Tool.CurveOnSurface(edge, face)
            if pcurve is not None:
                mid = 0.5 * (float(first) + float(last))
                uv = pcurve.Value(mid)
                u, v = float(uv.X()), float(uv.Y())
        except Exception:
            u = v = None
        if u is None:
            try:
                curve = BRepAdaptor_Curve(edge)
                mid = 0.5 * (curve.FirstParameter() + curve.LastParameter())
                point = curve.Value(mid)
                projected = GeomAPI_ProjectPointOnSurf(
                    point, BRep_Tool.Surface(face))
                if projected.NbPoints() < 1:
                    return None
                u, v = projected.LowerDistanceParameters()
            except Exception:
                return None
        try:
            props = BRepLProp_SLProps(
                BRepAdaptor_Surface(face, True), u, v, 1, 1.0e-6)
            if not props.IsNormalDefined():
                return None
            normal = props.Normal()
            if face.Orientation() == TopAbs_REVERSED:
                normal.Reverse()
        except Exception:
            return None
        length = (normal.X() ** 2 + normal.Y() ** 2 + normal.Z() ** 2) ** 0.5
        if length < 1e-15:
            return None
        return (normal.X() / length, normal.Y() / length, normal.Z() / length)

    def _refuse_if_shell_past_convex_radius(
            self, node, solid, opening_faces, default_mm, override_faces,
            face_ids) -> None:
        """Refuse a wall that is not less than a face's convex radius."""
        from kenforma.geometry._propagation import (
            _SHELL_CURVATURE_TOL_SI, format_shell_curvature_error,
        )
        from kenforma.geometry.step_import import iter_faces, same_occ_face

        if not face_ids:
            face_ids = self._shell_face_identifiers(solid, node)
        tol_mm = float(_SHELL_CURVATURE_TOL_SI) * 1000.0
        best = None
        for face in iter_faces(solid):
            if any(same_occ_face(face, opened) for opened in opening_faces):
                continue
            radius_mm = self._convex_principal_radius_mm(face)
            if radius_mm is None:
                continue
            thickness_mm = self._shell_face_thickness_mm(
                face, default_mm, override_faces)
            if radius_mm > thickness_mm + tol_mm:
                continue
            ident = self._shell_curvature_face_name(
                face, face_ids, override_faces, node,
                radius_si=radius_mm / 1000.0)
            if (best is None or radius_mm < best[0]
                    or (radius_mm == best[0] and ident < best[1])):
                best = (radius_mm, ident, thickness_mm)
        if best is None:
            return
        radius_mm, ident, thickness_mm = best
        raise FeatureBuildError(
            format_shell_curvature_error(
                node.name, thickness_mm / 1000.0,
                radius_mm / 1000.0, ident)
        )

    def _shell_curvature_face_name(
            self, face, face_ids, override_faces, node, radius_si=None) -> str:
        """Shared curvature face name (OCC and the viewport)."""
        from kenforma.geometry._propagation import shell_curvature_face_label
        from kenforma.geometry.step_import import surface_kind_name

        ident = face_ids.get(face)
        if ident is None:
            for stored, (name, _mm) in override_faces.items():
                if face.IsSame(stored):
                    ident = name
                    break
        kind = surface_kind_name(face)
        owner = self._shell_face_owner_name(face, node)
        return shell_curvature_face_label(
            ident, surface_kind=kind, owner_name=owner,
            part=getattr(self, '_part', None), shell_node=node,
            radius_si=radius_si,
        )

    def _shell_face_owner_name(self, face, node):
        """Owning feature for an unmatched face: registry, else tree order."""
        registry = getattr(self._part, '_face_registry', None)
        if registry is not None:
            kind_owners = []
            for named in getattr(registry, 'all_faces', lambda: ())():
                created = getattr(named, 'created_by', None)
                ident = getattr(named, 'identifier', '') or ''
                if created and (ident.endswith('.fillet')
                                or ident.endswith('.chamfer')
                                or 'torus' in ident
                                or ident.endswith('.lateral')):
                    if created not in kind_owners:
                        kind_owners.append(created)
            if len(kind_owners) == 1:
                return kind_owners[0]
        features = list(getattr(self._part, '_features', None) or ())
        owner = None
        for feature in features:
            if feature is node or getattr(feature, 'name', None) == getattr(
                    node, 'name', None):
                break
            if getattr(feature, 'kind', None) in (
                    'fillet', 'chamfer', 'revolve', 'extrude'):
                owner = getattr(feature, 'name', None)
        return owner
