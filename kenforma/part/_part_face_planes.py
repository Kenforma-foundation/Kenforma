"""Offset and face-bound plane helpers extracted from Part."""

from __future__ import annotations

from typing import Optional, Union

from kenforma.part._part_models import ReferencePlane
from kenforma.sketch import SketchPlane


def _as_context_handle(face):
    """A host ``ContextHandle``, or None.

    Duck-typed so ``part`` does not import ``assembly`` at module load.
    """
    inst = getattr(face, 'instance_name', None)
    sid = getattr(face, 'stable_id', None)
    kind = getattr(face, 'kind', None)
    if (
        isinstance(inst, str) and inst
        and isinstance(sid, str) and sid
        and kind in ('face', 'plane')
    ):
        return face
    return None


class PartFacePlanesMixin:
    """Offset and face-bound plane helpers extracted from Part."""

    def offset_plane(
        self,
        from_plane: ReferencePlane,
        offset:     Union[float, object],
        *,
        name:       Optional[str] = None,
        flip:       bool = False,
    ) -> ReferencePlane:
        """Create a reference plane offset from an existing plane.

        ``flip=True`` reverses the inward cut sense used by
        ``thread_hole``, ``hole``, ``oring_groove`` and ``sae_port``.
        The plane still sits at ``offset`` along the source plane's
        normal; the hole helpers then travel the opposite way
        (``cut_extrude`` ``'+Z'`` instead of ``'-Z'``) so a face
        whose natural normal points away from the body can still be
        entered. ``flip=True`` on an already-flipped plane un-flips
        it. An explicit ``direction=`` on the helper overrides this.

        An offset of a framed datum keeps that tilt: origin moves by
        ``offset`` along the parent's normal. An offset of XY / XZ /
        YZ is still the principal plane at that distance.
        """
        plane_name = name or self._auto_name('Plane')
        offset_si  = self._to_si_length(offset, _method='Part.offset_plane', _arg_name='offset')
        inherited = bool(getattr(from_plane, 'flipped', False))
        from kenforma.geometry.sketch_frame import (
            SketchPlaneFrame, placed_sketch_frame,
        )

        frame = None
        placed = placed_sketch_frame(from_plane)
        # Only datums (a truthy placement tag) keep the frame.
        # Face and host offsets stay enum @ d, bit-identical to main.
        if placed is not None and getattr(from_plane, 'placement', None):
            ox, oy, oz = placed.origin
            nx, ny, nz = placed.normal
            frame = SketchPlaneFrame(
                (ox + offset_si * nx, oy + offset_si * ny, oz + offset_si * nz),
                placed.ax_x, placed.ax_y, placed.normal,
            )
            from kenforma.geometry.datum_plane import PlaneConstructionError

            plane = ReferencePlane(
                name     = plane_name,
                plane    = from_plane.plane,
                offset   = sum(o * n for o, n in zip(frame.origin, frame.normal)),
                flipped  = bool(flip) ^ inherited,
                frame    = frame,
                # placement means "the frame is the authority" (hash, pick, SDF).
                placement= getattr(from_plane, 'placement', None),
            )
            self._claim_geometry_name(plane_name, PlaneConstructionError)
            self._datum_planes[plane_name] = plane
            return plane
        return ReferencePlane(
            name     = plane_name,
            plane    = from_plane.plane,
            offset   = offset_si,
            flipped  = bool(flip) ^ inherited,
            frame    = None,
            placement= None,
        )

    def plane_from_face(
        self,
        face,
        name: Optional[str] = None,
    ) -> ReferencePlane:
        """A ``ReferencePlane`` sitting on a named planar face.

        ``face`` is a handle — ``'Boss.top'``, a user alias, or a
        ``NamedFace`` — not a guessed OCC id. Origin is on the face,
        normal is the face normal, and the X/Y axes come from the
        face's existing frame when it has one (a cap whose normal
        agrees with XY / XZ / YZ, including XZ's left-handed
        convention), otherwise a stable right-handed basis.

        ``@part.sketch`` takes a ``ReferencePlane``, not a face id.
        This is the constructor that turns the handle into one, so
        ``sk.line`` / ``sk.circle`` work the same way they do on XY.

        A cylinder or other non-planar surface raises
        :class:`~kenforma.export.step.FeatureBuildError`. Guessing a
        plane from an axis is worse than a named refusal.
        """
        from kenforma.export.step import FeatureBuildError
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.sketch_frame import (
            sketch_frame_from_face, sketch_plane_enum_for_frame,
        )

        handle = _as_context_handle(face)
        if handle is not None:
            return self._plane_from_host_handle(handle, name)

        if hasattr(face, 'identifier'):
            identifier = face.identifier
        else:
            identifier = str(face)

        # Resolve the handle the same way named_face does: aliases
        # work, a consumed face raises FaceNotActiveError, a miss is
        # KeyError. The geometry then says whether it is a plane.
        identifier = self.named_face(identifier).identifier

        face_frame = named_face_frame(self, identifier)
        if face_frame is None:
            # A suppress line sits before this sketch. The published
            # walk has dropped the face; the registration registry
            # still has it, which is what the sketch plane is built from.
            self._ensure_face_registry()
            registration = getattr(self, '_registration_registry', None)
            if registration is not None:
                face_frame = named_face_frame(
                    self, identifier, registry=registration)
        if face_frame is None:
            raise FeatureBuildError(
                f"{identifier} has no plane a sketch can sit on. "
                f"Name a planar face (Boss.top), not a guessed id."
            )
        if not getattr(face_frame, 'is_plane', False):
            kind = getattr(face_frame, 'kind', 'non-planar surface')
            raise FeatureBuildError(
                f"{identifier} is a {kind}, not a plane. A sketch "
                f"has to sit on a planar face — a cylinder has an "
                f"axis, not a plane."
            )

        placed = sketch_frame_from_face(face_frame)
        if placed is None:
            raise FeatureBuildError(
                f"{identifier} is not a flat face a sketch can sit on. "
                f"A cylinder has an axis, not a plane."
            )

        plane_name = name or self._auto_name('Plane')
        enum_name = sketch_plane_enum_for_frame(placed)
        sketch_plane = {
            'XY': SketchPlane.XY,
            'XZ': SketchPlane.XZ,
            'YZ': SketchPlane.YZ,
        }.get(enum_name, SketchPlane.XY)
        offset_si = (
            placed.origin[0] * placed.normal[0]
            + placed.origin[1] * placed.normal[1]
            + placed.origin[2] * placed.normal[2]
        )
        return ReferencePlane(
            name        = plane_name,
            plane       = sketch_plane,
            offset      = float(offset_si),
            frame       = placed,
            source_face = identifier,
        )

    def _plane_from_host_handle(self, handle, name: Optional[str]) -> ReferencePlane:
        """Resolve a ``ContextHandle`` against the live host Part (R2 / K4).

        Published registry only. The owning feature must be in
        ``active_feature_nodes``. Never ``_registration_registry``.
        ``name=`` is required so ``_auto_name('Plane')`` is not called.
        """
        from kenforma.export.step import FeatureBuildError
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.hashing import GeometryHashError, part_geometry_hash
        from kenforma.geometry.registry import FaceNotActiveError, FaceStatus
        from kenforma.geometry.sketch_frame import (
            sketch_frame_from_face, sketch_plane_enum_for_frame,
            sketch_plane_frame,
        )
        from kenforma.part.active import active_feature_nodes
        from kenforma.part.feature_names import lookup_face_source, split_selector

        if name is None:
            raise ValueError(
                'plane_from_face on a ContextHandle requires name= '
                '(the slot key).'
            )

        host = getattr(handle, 'host', None)
        instance_name = handle.instance_name
        stable_id = handle.stable_id
        kind = handle.kind
        part_name = getattr(handle, 'host_part_name', None) or getattr(
            host, 'name', instance_name,
        )
        prefix = f'{instance_name} ({part_name})'

        if host is None:
            raise ValueError(f'{prefix} has no face {stable_id}.')

        try:
            part_geometry_hash(host)
        except GeometryHashError:
            self._host_geometry_uncacheable = True

        if kind == 'plane':
            datum = (
                stable_id if str(stable_id).endswith('_plane')
                else f'{stable_id}_plane'
            )
            host_plane = getattr(host, datum, None)
            if host_plane is None:
                raise ValueError(f'{prefix} has no face {stable_id}.')
            placed = getattr(host_plane, 'frame', None)
            if placed is None:
                placed = sketch_plane_frame(
                    getattr(host_plane.plane, 'value', host_plane.plane),
                    getattr(host_plane, 'offset', 0.0) or 0.0,
                )
            if placed is not None:
                from kenforma.assembly import pose_frame
                placed = pose_frame(host, placed)
            enum_name = sketch_plane_enum_for_frame(placed) if placed else 'XY'
            sketch_plane = {
                'XY': SketchPlane.XY,
                'XZ': SketchPlane.XZ,
                'YZ': SketchPlane.YZ,
            }.get(enum_name, SketchPlane.XY)
            offset_si = getattr(host_plane, 'offset', 0.0) or 0.0
            return ReferencePlane(
                name=name,
                plane=sketch_plane,
                offset=float(offset_si),
                frame=placed,
                source_face=None,
                source_kind='host',
                source_instance=instance_name,
                source_id=stable_id,
                source_handle_kind='plane',
            )

        ensure_host = getattr(host, '_ensure_face_registry', None)
        if callable(ensure_host):
            ensure_host()
        registry = getattr(host, '_face_registry', None)
        published = registry.find(stable_id) if registry is not None else None
        from kenforma.assembly import _context_owner_id
        owner_id = _context_owner_id(host, stable_id, published)
        stem, _rest = split_selector(owner_id)
        owner = lookup_face_source(host, stem)
        active = active_feature_nodes(host)
        if owner is not None and not any(node is owner for node in active):
            from kenforma.assembly import _host_inactive_cause
            cause = _host_inactive_cause(host, owner) or 'is skipped'
            raise ValueError(
                f"{prefix}: Face '{stable_id}' is not on the solid; "
                f"feature '{getattr(owner, 'name', stem)}' {cause}."
            )

        if published is None:
            if owner is not None:
                from kenforma.assembly import _host_inactive_cause
                cause = _host_inactive_cause(host, owner)
                if cause is not None:
                    raise ValueError(
                        f"{prefix}: Face '{stable_id}' is not on the solid; "
                        f"feature '{getattr(owner, 'name', stem)}' {cause}."
                    )
            raise ValueError(f'{prefix} has no face {stable_id}.')

        if getattr(published, 'status', None) is not None and (
                published.status != FaceStatus.ACTIVE):
            try:
                registry.get_active(published.identifier)
            except FaceNotActiveError as exc:
                raise FaceNotActiveError(f'{prefix}: {exc}') from exc

        try:
            face_frame = named_face_frame(
                host, published.identifier, registry=registry,
            )
        except FaceNotActiveError as exc:
            raise FaceNotActiveError(f'{prefix}: {exc}') from exc
        if face_frame is None:
            raise FeatureBuildError(
                f"{prefix}: {stable_id} has no plane a sketch can sit on. "
                f"Name a planar face (Boss.top), not a guessed id."
            )
        if not getattr(face_frame, 'is_plane', False):
            surface = getattr(face_frame, 'kind', 'non-planar surface')
            raise FeatureBuildError(
                f"{prefix}: {stable_id} is a {surface}, not a plane. "
                f"A sketch has to sit on a planar face — a cylinder has "
                f"an axis, not a plane."
            )

        from kenforma.assembly import pose_frame
        posed = pose_frame(host, face_frame)
        placed = sketch_frame_from_face(posed)
        if placed is None:
            raise FeatureBuildError(
                f"{prefix}: {stable_id} is not a flat face a sketch "
                f"can sit on. A cylinder has an axis, not a plane."
            )

        enum_name = sketch_plane_enum_for_frame(placed)
        sketch_plane = {
            'XY': SketchPlane.XY,
            'XZ': SketchPlane.XZ,
            'YZ': SketchPlane.YZ,
        }.get(enum_name, SketchPlane.XY)
        offset_si = (
            placed.origin[0] * placed.normal[0]
            + placed.origin[1] * placed.normal[1]
            + placed.origin[2] * placed.normal[2]
        )
        return ReferencePlane(
            name=name,
            plane=sketch_plane,
            offset=float(offset_si),
            frame=placed,
            source_face=None,
            source_kind='host',
            source_instance=instance_name,
            source_id=stable_id,
            source_handle_kind=kind,
        )
