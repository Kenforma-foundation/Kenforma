"""Linear, circular, driven pattern & mirror evaluation mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError


class EvalPatternsMixin:
    def _flatten_pattern(self, node):
        """``(seed_shape, additive, placements)`` for a pattern node.

        **Flattened to the primitive, not stacked on a cached compound**,
        and the choice is the substantive one here.

        A pattern of a pattern used to warn *"seed feature has no cached
        shape — pattern skipped"* and build nothing, because
        ``_cache_seed_shape`` is called only from the extrude, revolve,
        sweep and loft branches. Five shipped parts asked for a 2x2 bolt
        pattern and got two holes
        (``docs/pattern-mirror-audit-2026-09-09.md``).

        The obvious repair — have a pattern cache what *it* built and let
        the outer one clone that — reproduces the defect on the building
        side. A pattern's own contribution is instances 1..n-1; its seed
        belongs to the feature underneath. Cloning that contribution
        gives the outer pattern the (i, j>0) instances and never the
        (i, 0) column, which is exactly the hole the naming side was
        missing too.

        So this walks *down* to the primitive instead, and composes the
        transforms on the way back up. The built set becomes the full
        cross product of every level's instances applied to one primitive
        seed — which is precisely what the identifiers compose to,
        ``BoltPattern.instance_i.RowPattern.instance_j.Cut1``, with
        ``(0, 0)`` the bare seed. Naming and building are then the same
        product of the same factors rather than two constructions that
        have to be argued equal.

        It also keeps the shape cache honest: it still holds only what it
        is documented to hold, one standalone shape per primitive
        feature. Nothing has to decide what a pattern's "shape" is.

        Raises ``FeatureBuildError`` naming the feature when the chain
        does not end at a buildable primitive.
        """
        from kenforma.part.feature_names import resolve_feature

        chain = []
        seen = set()
        current = node
        from kenforma.geometry.pattern_driven import PATTERN_CHAIN_KINDS

        while current is not None and current.kind in PATTERN_CHAIN_KINDS:
            if id(current) in seen:
                raise FeatureBuildError(
                    f"'{node.name}': the pattern chain through "
                    f"'{current.name}' is circular, so it has no seed to "
                    f"build from.")
            seen.add(id(current))
            chain.append(current)
            feat_name = (current.params or {}).get('feature')
            # A unique name resolves to that one feature. A repeated
            # name resolves to the child this pattern was given — the
            # occurrence, not whichever feature last used the name.
            current = (resolve_feature(self._part, feat_name, owner=current)
                       if feat_name else None)

        if current is None:
            raise FeatureBuildError(
                f"'{node.name}': its seed chain names "
                f"{(chain[-1].params or {}).get('feature')!r}, which is not "
                f"a feature in this part, so there is nothing to pattern.")

        seed = self._lookup_seed(current.name, node=current)
        if seed is None:
            raise FeatureBuildError(
                f"'{node.name}': its seed resolves to '{current.name}' "
                f"(kind={current.kind}), which builds no shape, so the "
                f"pattern would place {current.kind!r} instances that are "
                f"not there. A pattern of something kenforma does not "
                f"build is refused rather than silently skipped — half a "
                f"bolt circle exported without complaint is the failure "
                f"this replaces.")

        from OCC.Core.gp import gp_Trsf

        seed_shape, additive = seed
        placements = [gp_Trsf()]                # identity — the seed
        for pattern in reversed(chain):
            own = self._own_placements(pattern, pattern.params or {})
            placements = [outer.Multiplied(inner)
                          for outer in own for inner in placements]
        return seed_shape, additive, placements

    def _apply_pattern_linear(self, node, params, current_solid):
        """Build the linear pattern by placing the primitive seed at
        every instance the pattern calls for and fusing/cutting each into
        the accumulator.

        Two-axis patterns (direction_2 / spacing_2 / count_2) and
        patterns *of patterns* are both handled by
        :meth:`_flatten_pattern`, which composes every level's instances
        into one placement list over the primitive seed. Instance (0, 0)
        is the seed itself, already in ``current_solid`` from the earlier
        feature dispatch, so it is skipped here.

        The extent conditions are ``linear_pattern_extent``'s, read
        rather than restated — the third of the three places that used to
        work them out independently, closed for the same reason the
        other two were.

        Additive copies share :meth:`_apply_pattern_copies` with the
        circular path: one multi-tool Fuse (parallel+OBB), pairwise
        fallback on failure or an invalid result.
        """
        seed_shape, additive, placements = self._flatten_pattern(node)
        return self._apply_pattern_copies(
            seed_shape, additive, placements, current_solid)

    def _apply_pattern_circular(self, node, params, current_solid):
        """Build the circular pattern by placing the primitive seed at
        every instance and fusing/cutting each into the accumulator.

        ``angle_rad`` is the *total* sweep in kenforma's API and the
        per-instance step is ``circular_pattern_step``'s — the shared
        definition, because the drawings binder needs the same answer to
        predict where an instance is and used to compute a different one
        for a partial sweep. ``skip`` is ``circular_pattern_skips``', for
        the same reason. Both are read in :meth:`_own_placements`, so a
        nested pattern gets the same answers a top-level one does.

        For ``symmetric=True`` the sweep should be centred on the seed;
        that is not modelled yet and passes through, as before.

        Additive copies share :meth:`_apply_pattern_copies` with the
        linear path: one multi-tool Fuse (parallel+OBB), pairwise
        fallback on failure or an invalid result.
        """
        seed_shape, additive, placements = self._flatten_pattern(node)
        return self._apply_pattern_copies(
            seed_shape, additive, placements, current_solid)

    def _apply_pattern_driven(self, node, params, current_solid):
        """Curve / sketch / fill pattern: flatten then fuse or cut copies."""
        seed_shape, additive, placements = self._flatten_pattern(node)
        return self._apply_pattern_copies(
            seed_shape, additive, placements, current_solid)

    def _driven_placements(self, node):
        """``gp_Trsf`` list for a curve / sketch / fill pattern."""
        from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

        from kenforma.export._step.errors import FeatureBuildError
        from kenforma.geometry.pattern_driven import driven_pattern_placements

        try:
            specs = driven_pattern_placements(self._part, node)
        except ValueError as exc:
            raise FeatureBuildError(str(exc)) from exc
        out = []
        for spec in specs:
            trsf = gp_Trsf()
            dx, dy, dz = spec.translation_si
            if spec.axis is not None and abs(spec.angle) > 1e-15:
                origin = spec.origin_si
                rot = gp_Trsf()
                rot.SetRotation(
                    gp_Ax1(
                        gp_Pnt(origin[0] * 1000.0,
                               origin[1] * 1000.0,
                               origin[2] * 1000.0),
                        gp_Dir(*spec.axis),
                    ),
                    spec.angle,
                )
                trans = gp_Trsf()
                trans.SetTranslation(gp_Vec(
                    dx * 1000.0, dy * 1000.0, dz * 1000.0))
                trsf = trans.Multiplied(rot)
            else:
                trsf.SetTranslation(gp_Vec(
                    dx * 1000.0, dy * 1000.0, dz * 1000.0))
            out.append(trsf)
        if not out:
            out = [gp_Trsf()]
        return out

    def _apply_pattern_copies(self, seed_shape, additive, placements,
                              current_solid):
        """Place every non-seed instance and fuse or cut it into the solid.

        ``copy=True``: a boolean still has to intersect each
        instance. Shared TShape is not proven safe under BOPAlgo.
        Display and STEP assembly export use ``copy=False``.
        #2668: ``_face_geom_surface`` once applied the location twice
        (θ read as 2θ); it now applies it once. This path does not
        fix a new 2θ bug. ``occ_face_attrs`` keys the composed
        location so six located vanes are six cache stations.
        Boolean inputs stay deep copies.

        Additive copies whose cheap AABBs are pairwise disjoint
        fuse among themselves first, then one union with the
        current solid (hub + seed). That hub union keeps only
        the volume floor and ceiling; inclusion is per clone
        (Common of the wheel and the ring hangs). Overlapping
        copies stay on one ``_fuse_many`` of the current solid
        plus every clone. Each of those fuses is one multi-tool
        ``BRepAlgoAPI_Fuse`` (``SetRunParallel`` / ``SetUseOBB`` /
        ``SetNonDestructive``, history on). Cut copies use one
        multi-tool ``BRepAlgoAPI_Cut`` when the tool AABBs are
        pairwise disjoint. Failure or a ``BRepCheck``-invalid
        result falls back to pairwise ``_fuse_parallel`` or one
        ``_cut`` per instance. See
        :mod:`kenforma.export._pattern_boolean`.
        """
        from kenforma.export._pattern_boolean import (
            cut_pattern_copies,
            tool_aabbs_pairwise_disjoint,
        )

        clone_trsfs = placements[1:]
        clones = [
            self._apply_transform(seed_shape, trsf, copy=True)
            for trsf in clone_trsfs
        ]
        if additive:
            previous = getattr(self, '_fuse_copy_placements', None)
            try:
                if not clones:
                    return current_solid
                if len(clones) == 1:
                    self._fuse_copy_placements = None
                    return self._fuse(current_solid, clones[0])
                if tool_aabbs_pairwise_disjoint(clones):
                    self._fuse_copy_placements = clone_trsfs[1:]
                    ring = self._fuse_many(clones[0], clones[1:])
                    self._fuse_copy_placements = None
                    fused = self._native_boolean(
                        'fuse', current_solid, ring, inclusion=False)
                    self._validate_boolean_result(
                        'fuse', fused, current_solid, *clones,
                        placements=clone_trsfs)
                    return fused
                self._fuse_copy_placements = clone_trsfs
                return self._fuse_many(current_solid, clones)
            finally:
                self._fuse_copy_placements = previous
        return cut_pattern_copies(self, current_solid, clones)

    def _mirror_trsf(self, params):
        """``gp_Trsf`` reflecting through the feature's plane.

        A principal plane, an offset of one, or a stored frame (a
        datum or face plane at any angle). Origin is SI metres on the
        node and millimetres in OCC, the same conversion the pattern
        path uses for spacing.
        """
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf

        from kenforma.geometry._propagation import mirror_plane_frame

        try:
            origin_si, normal = mirror_plane_frame(params)
        except ValueError as exc:
            raise FeatureBuildError(
                f"mirror plane is not a principal XY/XZ/YZ plane "
                f"({exc}). A face used as a plane is not built in "
                f"this slice — name a reference plane, or an "
                f"offset of one."
            ) from exc

        origin = tuple(float(c) * 1000.0 for c in origin_si)
        trsf = gp_Trsf()
        trsf.SetMirror(gp_Ax2(gp_Pnt(*origin), gp_Dir(*normal)))
        return trsf

    def _seed_placements(self, seed_node, feature_name):
        """``(seed_shape, additive, placements)`` for a mirror's seed.

        A pattern seed is flattened the same way a nested pattern is,
        so a mirror of a hole row reflects every instance including
        the seed. A primitive seed is the cached standalone shape
        with the identity placement. A seed that builds no shape
        raises rather than reflecting nothing.
        """
        from OCC.Core.gp import gp_Trsf

        from kenforma.geometry.pattern_driven import PATTERN_CHAIN_KINDS

        if seed_node is not None and seed_node.kind in PATTERN_CHAIN_KINDS:
            return self._flatten_pattern(seed_node)

        seed = self._lookup_seed(feature_name, node=seed_node)
        if seed is None:
            kind = seed_node.kind if seed_node is not None else 'missing'
            return None, None, kind
        seed_shape, additive = seed
        return seed_shape, additive, [gp_Trsf()]

    def _apply_mirror(self, node, params, current_solid):
        """Reflect the seed through a principal plane and fuse or cut.

        The mirrored copies are cached as this feature's own seed so a
        later pattern of the mirror has a shape to place — the same
        cache contract extrude / revolve / sweep / loft already keep.
        """
        feat_name = params.get('feature')
        if not feat_name:
            raise FeatureBuildError(
                f"'{node.name}': a mirror has no feature to copy, so "
                f"there is nothing to build."
            )

        from kenforma.part.feature_names import resolve_feature

        seed_node = resolve_feature(self._part, feat_name, owner=node)
        seed_shape, additive, placements = self._seed_placements(
            seed_node, feat_name)
        if seed_shape is None:
            kind = placements
            raise FeatureBuildError(
                f"'{node.name}': its seed {feat_name!r} "
                f"(kind={kind}) builds no shape, so the mirror would "
                f"place a {kind!r} that is not there. A mirror of "
                f"something kenforma does not build is refused rather "
                f"than silently skipped."
            )

        try:
            reflect = self._mirror_trsf(params)
        except FeatureBuildError as exc:
            raise FeatureBuildError(f"'{node.name}': {exc}") from exc

        mirrored = None
        for placement in placements:
            clone = self._apply_transform(
                seed_shape, reflect.Multiplied(placement), copy=True)
            mirrored = (clone if mirrored is None
                        else self._fuse(mirrored, clone))
            current_solid = (self._fuse(current_solid, clone) if additive
                             else self._cut(current_solid, clone))

        if mirrored is not None:
            self._cache_seed_shape(node.name, mirrored, additive=additive, node=node)
        return current_solid
