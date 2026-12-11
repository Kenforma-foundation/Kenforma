"""Analytic convexity, principal curvature & shell-thickness validation mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError


class EvalShellCurvatureMixin:
    def _analytic_face_is_convex(self, face, surf, kind) -> bool:
        """True when the curvature centre lies inside the material.

        Compare the outward face normal (surface normal, flipped when
        the face is reversed) with the direction to the curvature
        centre. A hole wall or inside fillet points toward that
        centre and is concave.
        """
        from OCC.Core.BRepLProp import BRepLProp_SLProps
        from OCC.Core.GeomAbs import (
            GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Sphere,
        )
        from OCC.Core.gp import gp_Lin, gp_Pnt
        from OCC.Core.TopAbs import TopAbs_REVERSED

        def closest_on_axis(axis, point):
            loc = axis.Location()
            direction = axis.Direction()
            t = (
                (point.X() - loc.X()) * direction.X()
                + (point.Y() - loc.Y()) * direction.Y()
                + (point.Z() - loc.Z()) * direction.Z()
            )
            return gp_Pnt(
                loc.X() + t * direction.X(),
                loc.Y() + t * direction.Y(),
                loc.Z() + t * direction.Z(),
            )

        if kind == GeomAbs_Cylinder:
            axis = gp_Lin(surf.Cylinder().Axis())

            def centre_at(point, _axis=axis):
                return closest_on_axis(_axis, point)
        elif kind == GeomAbs_Sphere:
            loc = surf.Sphere().Location()

            def centre_at(point, _loc=loc):
                return _loc
        elif kind == GeomAbs_Cone:
            axis = gp_Lin(surf.Cone().Axis())

            def centre_at(point, _axis=axis):
                return closest_on_axis(_axis, point)
        else:
            return False

        umin, umax = surf.FirstUParameter(), surf.LastUParameter()
        vmin, vmax = surf.FirstVParameter(), surf.LastVParameter()
        reversed_face = face.Orientation() == TopAbs_REVERSED
        saw_convex = False
        saw_sample = False
        for i in range(7):
            u = umin + (umax - umin) * i / 6.0
            for j in range(7):
                v = vmin + (vmax - vmin) * j / 6.0
                try:
                    props = BRepLProp_SLProps(surf, u, v, 1, 1.0e-6)
                except Exception:
                    continue
                if not props.IsNormalDefined():
                    continue
                try:
                    point = surf.Value(u, v)
                    normal = props.Normal()
                except Exception:
                    continue
                if reversed_face:
                    normal.Reverse()
                try:
                    centre = centre_at(point)
                except Exception:
                    continue
                to_x = centre.X() - point.X()
                to_y = centre.Y() - point.Y()
                to_z = centre.Z() - point.Z()
                length = (to_x * to_x + to_y * to_y + to_z * to_z) ** 0.5
                if length < 1e-15:
                    continue
                saw_sample = True
                # Outward normal away from the centre → convex.
                if (normal.X() * to_x + normal.Y() * to_y
                        + normal.Z() * to_z) < -1e-12:
                    saw_convex = True
                    break
            if saw_convex:
                break
        return saw_convex if saw_sample else False

    def _convex_principal_radius_mm(self, face):
        """Smallest convex principal radius of ``face``, or None.

        Convex means the centre of curvature lies inside the material.
        A concave principal radius does not refuse. Skip samples where
        curvature is undefined. Analytic cylinder / sphere / cone
        radii apply only when the outward face normal points away
        from the curvature centre (a hole wall or inside fillet is
        never capped). A general B-spline is a 7×7 UV sample, not
        the exact minimum radius on a narrow variable blend.
        """
        import math

        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.BRepLProp import BRepLProp_SLProps
        from OCC.Core.GeomAbs import (
            GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Sphere, GeomAbs_Torus,
        )
        from OCC.Core.gp import gp_Lin
        from OCC.Core.TopAbs import TopAbs_REVERSED

        try:
            surf = BRepAdaptor_Surface(face)
        except Exception:
            return None
        kind = surf.GetType()
        if kind == GeomAbs_Cylinder:
            if not self._analytic_face_is_convex(face, surf, kind):
                return None
            return float(surf.Cylinder().Radius())
        if kind == GeomAbs_Sphere:
            if not self._analytic_face_is_convex(face, surf, kind):
                return None
            return float(surf.Sphere().Radius())
        if kind == GeomAbs_Cone:
            if not self._analytic_face_is_convex(face, surf, kind):
                return None
            cone = surf.Cone()
            semi = abs(float(cone.SemiAngle()))
            cos_a = math.cos(semi)
            if cos_a <= 1e-15:
                return 0.0
            axis = gp_Lin(cone.Axis())
            umin, umax = surf.FirstUParameter(), surf.LastUParameter()
            vmin, vmax = surf.FirstVParameter(), surf.LastVParameter()
            radii = []
            for i in range(7):
                u = umin + (umax - umin) * i / 6.0
                for j in range(7):
                    v = vmin + (vmax - vmin) * j / 6.0
                    try:
                        point = surf.Value(u, v)
                        dist = float(axis.Distance(point))
                    except Exception:
                        continue
                    radii.append(dist / cos_a)
            if not radii:
                return 0.0
            return min(radii)
        # Torus and everything else: UV grid, both principals, convex only.
        umin, umax = surf.FirstUParameter(), surf.LastUParameter()
        vmin, vmax = surf.FirstVParameter(), surf.LastVParameter()
        reversed_face = face.Orientation() == TopAbs_REVERSED
        convex = []
        for i in range(7):
            u = umin + (umax - umin) * i / 6.0
            for j in range(7):
                v = vmin + (vmax - vmin) * j / 6.0
                try:
                    props = BRepLProp_SLProps(surf, u, v, 2, 1.0e-6)
                except Exception:
                    continue
                if not props.IsCurvatureDefined():
                    continue
                try:
                    k1 = float(props.MaxCurvature())
                    k2 = float(props.MinCurvature())
                except Exception:
                    continue
                for kappa in (k1, k2):
                    signed = -kappa if reversed_face else kappa
                    # Outward normal: a convex wall (cylinder, outer
                    # torus) has the centre of curvature inside the
                    # material, opposite that normal, so signed
                    # curvature is negative.
                    if signed >= -1e-12:
                        continue
                    radius = 1.0 / abs(kappa)
                    convex.append(radius)
        if kind == GeomAbs_Torus and not convex:
            return None
        if not convex:
            return None
        return min(convex)

    def _refuse_if_shell_count_wrong(self, node, result, *, openings: bool
                                     ) -> None:
        """Open shells have one shell; a closed hollow has two.

        Relative to a simply-connected input. A solid that already
        has an internal void (an earlier closed shell, or an import)
        is out of scope: the extra shell would fail this count.
        """
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.TopAbs import TopAbs_SHELL
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        if not BRepCheck_Analyzer(result).IsValid():
            raise FeatureBuildError(
                f"'{node.name}': the hollowed solid is not valid "
                "(BRepCheck_Analyzer)."
            )
        seen = TopTools_IndexedMapOfShape()
        walk = TopExp_Explorer(result, TopAbs_SHELL)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()
        expected = 1 if openings else 2
        if seen.Size() == expected:
            return
        raise FeatureBuildError(
            f"'{node.name}': hollowed solid has {seen.Size()} shell(s); "
            f"expected {expected}."
        )

    def _refuse_if_shell_thicker_than_solid(
            self, node, solid, openings, thickness_mm, vol_before,
            override_faces=None) -> None:
        """Refuse a wall that cannot fit, before trusting OCC.

        On pythonocc-core 7.9.3, ``MakeThickSolidByJoin`` of a 6 mm
        wall through a 5 mm open slab returns ``IsDone`` with the
        original 1000 mm³ / 6-face solid unchanged. That is not a
        hollow. Measure remaining-face inward clearance and refuse
        when that face's own wall is thicker than the solid. Two
        facing remaining planes with material between them also
        refuse when the sum of their walls is not less than the
        clearance, but only when ``face_thickness`` is set — a
        uniform shell keeps main's behaviour (a 4 mm slot with a
        2 mm wall still builds).
        """
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import iter_faces, same_occ_face

        override_faces = override_faces or {}
        opening_faces = list(openings or ())
        remaining = []
        for face in iter_faces(solid):
            if any(same_occ_face(face, opened) for opened in opening_faces):
                continue
            remaining.append(face)
        worst = None
        for face in remaining:
            clearance = self._plane_inward_clearance_mm(solid, face)
            if clearance is None:
                continue
            wall = self._shell_face_thickness_mm(
                face, thickness_mm, override_faces)
            if wall >= clearance - 1e-6:
                if worst is None or clearance < worst[0]:
                    worst = (clearance, wall, None)
        pair = None
        if override_faces:
            pair = self._opposing_shell_walls_overflow_mm(
                remaining, thickness_mm, override_faces, occ_face_attrs)
        if pair is not None:
            fit, w1, w2 = pair
            raise FeatureBuildError(
                f"'{node.name}': inward offsets of {w1:.4f} mm and "
                f"{w2:.4f} mm exceed the {fit:.4f} mm remaining-face "
                f"clearance (volume {vol_before:.4f} mm³). This "
                "refuses rather than exporting an unhollowed part."
            )
        if worst is None:
            return
        fit, wall, _unused = worst
        raise FeatureBuildError(
            f"'{node.name}': inward offset of {wall:.4f} mm "
            "is thicker than the solid (remaining-face clearance "
            f"{fit:.4f} mm; volume {vol_before:.4f} mm³). This "
            "refuses rather than exporting an unhollowed part."
        )

    def _opposing_shell_walls_overflow_mm(
            self, remaining, default_mm, override_faces, occ_face_attrs):
        """``(clearance, w1, w2)`` when two facing walls cannot both fit.

        Only planes with material between them (``(pb − pa) · na < 0``
        for outward ``na``). Faces across a slot or a gap offset
        away from each other and are not paired.
        """
        planes = []
        for face in remaining:
            try:
                attrs = occ_face_attrs(face)
            except Exception:
                continue
            if attrs.get('kind') != 'plane':
                continue
            normal = attrs.get('normal')
            point = attrs.get('point')
            if normal is None or point is None:
                continue
            wall = self._shell_face_thickness_mm(
                face, default_mm, override_faces)
            planes.append((face, point, normal, wall))
        worst = None
        for i, (_a, pa, na, wa) in enumerate(planes):
            for _b, pb, nb, wb in planes[i + 1:]:
                dot = na[0] * nb[0] + na[1] * nb[1] + na[2] * nb[2]
                if dot > -0.999:
                    continue
                length = (na[0] ** 2 + na[1] ** 2 + na[2] ** 2) ** 0.5
                if length < 1e-15:
                    continue
                span = (
                    (pb[0] - pa[0]) * na[0]
                    + (pb[1] - pa[1]) * na[1]
                    + (pb[2] - pa[2]) * na[2]
                ) / length
                if span >= -1e-9:
                    continue
                gap = abs(span)
                if wa + wb < gap - 1e-6:
                    continue
                if worst is None or gap < worst[0]:
                    worst = (gap, wa, wb)
        return worst

    @staticmethod
    def _plane_inward_clearance_mm(solid, face):
        """AABB extent of ``solid`` inward from a planar face, or None.

        For a convex box this is the distance to the opposite side.
        Non-planes return None so the volume post-check decides.
        """
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRepBndLib import brepbndlib

        try:
            attrs = occ_face_attrs(face)
        except Exception:
            return None
        if attrs.get('kind') != 'plane':
            return None
        normal = attrs.get('normal')
        point = attrs.get('point')
        if normal is None or point is None:
            return None
        box = Bnd_Box()
        brepbndlib.Add(solid, box)
        if box.IsVoid():
            return None
        x0, y0, z0, x1, y1, z1 = box.Get()
        clearance = 0.0
        for x in (x0, x1):
            for y in (y0, y1):
                for z in (z0, z1):
                    inward = -(
                        (x - point[0]) * normal[0]
                        + (y - point[1]) * normal[1]
                        + (z - point[2]) * normal[2]
                    )
                    if inward > clearance:
                        clearance = inward
        return clearance

    def _refuse_if_shell_did_not_hollow(
            self, node, solid, result, thickness_mm, vol_before) -> None:
        """Refuse when OCC returned the original solid (or no cavity).

        Measured on 7.9.3: a too-thick open ``MakeThickSolidByJoin``
        is ``IsDone`` and valid, volume unchanged. That is a fake
        hollow — refuse it. ``thickness_mm`` is the message only; the
        check is ``vol_after < vol_before - 1e-3``, so a per-face
        shell does not need the override map here.
        """
        vol_after = self._solid_volume(result)
        if vol_after > 0.0 and vol_after < vol_before - 1e-3:
            return
        raise FeatureBuildError(
            f"'{node.name}': inward offset of {thickness_mm:.4f} mm "
            f"did not hollow the solid (volume {vol_after:.4f} mm³ "
            f"vs {vol_before:.4f} mm³ before). The wall may be "
            "thicker than the solid. This refuses rather than "
            "exporting an unhollowed part."
        )
