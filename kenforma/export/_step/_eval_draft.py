"""Draft / taper solid construction & neutral-plane helper mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError


class EvalDraftMixin:
    def _draft(self, node, params, current_solid):
        """Tilt named faces with ``BRepOffsetAPI_DraftAngle``.

        Faces come from ``params['faces']`` and bind the same way a
        fillet does (``_matched_faces_on``). The pull direction is
        ``params['direction']``; the neutral plane is a named face,
        a principal XY/XZ/YZ plane, or the origin plane perpendicular
        to the pull. A missing solid, an unknown face, or an OCC
        refusal raises rather than exporting a part without the draft
        its author asked for. Import-only draft is dispatched above
        via ``_draft_imported_bodies``.
        """
        return self._taper_solid(node, params, current_solid)

    def _taper_solid(self, node, params, solid):
        """Run ``BRepOffsetAPI_DraftAngle`` on one solid, native or imported."""
        from kenforma.geometry.rounding_select import (
            draft_face_ids, draft_pull_direction,
        )
        from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_DraftAngle
        from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

        if solid is None or solid.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': a draft needs a solid to taper, "
                "and this part has none yet. Add a body first, or "
                f"remove '{node.name}'."
            )

        face_ids = draft_face_ids(params)
        if not face_ids:
            raise FeatureBuildError(
                f"'{node.name}': a draft needs at least one named "
                "face to tilt."
            )

        try:
            angle_si = float(params.get('angle_si'))
        except (TypeError, ValueError):
            angle_si = 0.0
        if abs(angle_si) < 1e-12:
            raise FeatureBuildError(
                f"'{node.name}': draft angle must be non-zero, "
                f"got {params.get('angle_si')!r}."
            )
        import math
        if abs(angle_si) >= math.pi / 2.0:
            raise FeatureBuildError(
                f"'{node.name}': draft angle must be inside ±90 "
                f"degrees, got {params.get('angle_si')!r}."
            )

        try:
            pull = draft_pull_direction(params)
        except ValueError as exc:
            raise FeatureBuildError(
                f"'{node.name}': {exc}."
            ) from exc

        direction = gp_Dir(float(pull[0]), float(pull[1]), float(pull[2]))
        origin_si, normal = self._draft_neutral_plane(node, params, pull)
        origin_mm = tuple(float(c) * 1000.0 for c in origin_si)
        neutral = gp_Pln(
            gp_Pnt(float(origin_mm[0]), float(origin_mm[1]),
                   float(origin_mm[2])),
            gp_Dir(float(normal[0]), float(normal[1]), float(normal[2])),
        )

        occ_faces = []
        for ident in face_ids:
            named = self._draft_target_face(node, ident)
            occ_faces.extend(self._matched_faces_on(
                solid, named, node, 'draft'))

        vol_before = self._solid_volume(solid)
        try:
            maker = BRepOffsetAPI_DraftAngle(solid)
            for occ_face in occ_faces:
                maker.Add(occ_face, direction, float(angle_si), neutral)
                if hasattr(maker, 'AddDone') and not maker.AddDone():
                    raise RuntimeError(
                        'BRepOffsetAPI_DraftAngle.Add was not done')
            maker.Build()
            if not maker.IsDone():
                raise RuntimeError(
                    'BRepOffsetAPI_DraftAngle was not done')
            shape = maker.Shape()
        except FeatureBuildError:
            raise
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}': OpenCASCADE refused to draft "
                f"{len(face_ids)} face(s) at {angle_si * 180.0 / math.pi:g}° "
                f"({type(exc).__name__}: {exc}). The usual cause is a "
                "face parallel to the pull, or a taper that would "
                "invert a face. This refuses rather than exporting a "
                "part without the draft its author asked for."
            ) from exc

        if shape is None or shape.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': draft of {len(face_ids)} face(s) "
                "produced no solid."
            )
        vol_after = self._solid_volume(shape)
        if vol_after <= 0.0 or abs(vol_after - vol_before) < 1e-3:
            raise FeatureBuildError(
                f"'{node.name}': draft of {len(face_ids)} face(s) "
                f"did not taper the solid (volume {vol_after:.4f} mm³ "
                f"vs {vol_before:.4f} mm³ before). The usual cause is "
                "a face parallel to the pull. This refuses rather "
                "than exporting a part without the draft its author "
                "asked for."
            )
        return shape

    def _draft_target_face(self, node, selector):
        """The NamedFace a draft names, or a build error."""
        try:
            return self._part.named_face(selector)
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}' asks to draft {selector!r}, which is "
                f"not an active face on this part: {exc}."
            ) from exc

    def _draft_neutral_plane(self, node, params, pull):
        """``(origin_si, normal)`` for the draft's neutral plane."""
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.rounding_select import draft_neutral_origin_si

        params = params or {}
        ident = params.get('neutral')
        if isinstance(ident, str) and ident:
            frame = named_face_frame(self._part, ident)
            if frame is None or not getattr(frame, 'is_plane', False):
                raise FeatureBuildError(
                    f"'{node.name}': neutral {ident!r} is not a "
                    "planar face a draft can hinge on."
                )
            return (tuple(float(c) for c in frame.point),
                    tuple(float(c) for c in frame.normal))

        kind = params.get('neutral_kind')
        origin = draft_neutral_origin_si(params, self._part)
        if kind == 'XY':
            return origin, (0.0, 0.0, 1.0)
        if kind == 'XZ':
            return origin, (0.0, 1.0, 0.0)
        if kind == 'YZ':
            return origin, (1.0, 0.0, 0.0)
        return origin, pull
