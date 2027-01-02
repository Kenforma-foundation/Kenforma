"""Assembly SDF compilation, live refit, BVH, and shape-dispatch instancing for GlslSdfCompiler."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from kenforma.assembly import Assembly
import time

import numpy as np

# Symbols bound by kenforma.ui.gl.compiler via _bind_host(globals()) after class
# creation (avoids circular imports when importing this mixin directly).
_HOST_SYMBOLS: tuple[str, ...] = (
    'AssemblyCompileStats',
    'BVH_THRESHOLD',
    'EMPTY_INSTANCE_ID_GLSL',
    'EMPTY_SCENE_GLSL',
    'GlslSdfCompiler',
    'PROFILE_SKETCH_KINDS',
    '_elapsed_ms',
    '_extrude_along_normal',
    '_frame_point',
    '_profile_lines',
    '_sketch_feature_for',
    '_sketch_placement',
    '_sketch_uv_bbox',
    'assembly_viewport_leaves',
    'bool_cull',
    'compose_part_pose',
    'dispatch',
    'part_is_featureless',
)

AssemblyCompileStats: object = None
BVH_THRESHOLD: object = None
EMPTY_INSTANCE_ID_GLSL: object = None
EMPTY_SCENE_GLSL: object = None
GlslSdfCompiler: object = None
PROFILE_SKETCH_KINDS: object = None
_elapsed_ms: object = None
_extrude_along_normal: object = None
_frame_point: object = None
_profile_lines: object = None
_sketch_feature_for: object = None
_sketch_placement: object = None
_sketch_uv_bbox: object = None
assembly_viewport_leaves: object = None
bool_cull: object = None
compose_part_pose: object = None
dispatch: object = None
part_is_featureless: object = None


def _bind_host(host_ns: dict[str, object]) -> None:
    """Populate host-module globals once the host module finishes loading."""
    ns = globals()
    for _name in _HOST_SYMBOLS:
        if _name in host_ns:
            ns[_name] = host_ns[_name]


class _CompilerAssemblyMixin:
    """Assembly SDF compilation, live refit, BVH, and shape-dispatch instancing for GlslSdfCompiler."""

    last_bvh_nodes = None

    #: The rows :mod:`kenforma.gpu.transform_texture` should pack for the
    #: last :meth:`compile_assembly` — one entry per instance *slot*,
    #: ``(Ri, ti, shape_index)`` or None for a slot with no part. Set on
    #: every assembly compile, in both dispatch modes, so that a mode
    #: change needs no second code path on the upload side; only the
    #: shape-dispatch shader reads the texture. Returned through the
    #: compiler for the reason :attr:`last_bvh_nodes` is: whoever
    #: compiled the scene has to upload the same transforms the emitted
    #: dispatch will index, and building them twice is how the two drift.
    last_instance_transforms = None

    #: Instance count, distinct-shape count, and CPU rebuild clocks from
    #: the last :meth:`compile_assembly` or :meth:`update_assembly`. The
    #: scale ladder needs these as numbers, not as something reconstructed
    #: from shader length. None until the first assembly compile.
    last_compile_stats = None

    #: GLSL the last compile or incremental update produced. The live
    #: path returns this unchanged on ``refit`` / ``reuse`` so the
    #: viewport can skip the shader rebuild.
    last_sdf_glsl = None

    #: Fingerprints and world transforms from the last remembered
    #: assembly, so the next :meth:`update_assembly` can classify.
    _last_keys = None
    _last_world_transforms = None
    _last_dispatch = None
    _last_child_order = None
    _last_lod_cut = None
    #: ``set_bool_cull`` / constructor mode last emit honoured. A
    #: flip must not reuse ``last_sdf_glsl``. The GL program itself
    #: is keyed on GLSL text (the SDF_SCENE slot in ``_FRAG_TEMPLATE``).
    _last_bool_cull = None

    #: Per-shape BLAS cache for a one-part solid edit: bodies indexed
    #: by ``sdf_partdef_k``, the GLSL tail after those bodies, and the
    #: fingerprint → shape-index map so an unchanged solid is reused.
    _last_blas_bodies = None
    _last_tail_glsl = None
    _last_slot_shapes = None
    _last_key_to_shape = None

    #: Loft helpers stripped out of per-part bodies and emitted once
    #: in front of the assembly shader. ``compile()`` resets its own
    #: flags, so each part would otherwise define ``loft_hermite1``,
    #: ``loft_hermite2`` and ``loft_ray`` again.
    _asm_loft_helpers = None

    def reset_assembly_state(self) -> None:
        """Drop the incremental snapshot. The next update rebuilds.

        ``load_part`` / ``clear`` call this so a later assembly cannot
        classify against a scene that is no longer on the GPU.
        """
        self.last_bvh_nodes = None
        self.last_instance_transforms = None
        self.last_compile_stats = None
        self.last_sdf_glsl = None
        self._last_keys = None
        self._last_world_transforms = None
        self._last_dispatch = None
        self._last_child_order = None
        self._last_lod_cut = None
        self._last_bool_cull = None
        self._last_blas_bodies = None
        self._last_tail_glsl = None
        self._last_slot_shapes = None
        self._last_key_to_shape = None
        self._asm_loft_helpers = None
        self._undrawn_by_key = {}

    def update_assembly(self, assembly: 'Assembly', *,
                        skip_sdf_instances=None,
                        force_rebuild: bool = False) -> str:
        """Live-path compile: reuse / refit / rebuild.

        :meth:`compile_assembly` always rebuilds — the scale suite
        times that, and a forced rebuild must stay one call. This is
        the method the viewport uses on every assembly load. A
        transform-only edit (same fingerprints, at least one instance
        moved) skips GLSL emit, refits TLAS leaf AABBs, and rebuilds
        the transform rows. A no-op load is ``reuse``. A one-part
        solid change under ``'shape'`` dispatch recompiles that
        ``sdf_partdef`` only, splices it into the last GLSL, and
        refits the TLAS. Spawn / delete / shrink of placements whose
        fingerprints are already in the last snapshot is ``refit``:
        same GLSL, new transform rows, TLAS grow / drop / SAH.

        What still forces :meth:`compile_assembly`:

        * first load (no snapshot)
        * dispatch / child-order / lod-cut flip
        * crossing :data:`kenforma.bvh.DEFAULT_LOD_MIN_INSTANCES`
          (default emit grows ``uLodCut``; spawn-refit cannot splice
          that into a small-scene shader)
        * crossing the transform-texture 2-D ceiling
          (:data:`kenforma.gpu.transform_texture.MAX_INSTANCES`;
          emit grows ``sampler2DArray``)
        * crossing the material-texture 2-D ceiling
          (:data:`kenforma.gpu.material_texture.MAX_INSTANCES`;
          fragment fetch grows ``sampler2DArray``)
        * ``'instance'`` dispatch with a move or instance-list change
          (wrappers bake slot + transform)
        * crossing the flat-union / BVH threshold, or an empty scene
        * a flat-union scene whose instance list grew or shrank
          (that emit names every slot)
        * a new unique solid that cannot be spliced (missing BLAS
          cache, a shape-table gap, ``'instance'`` dispatch)
        """
        from kenforma.gpu.hybrid_bvh import _live_key_batch
        with _live_key_batch():
            return self._update_assembly_live(
                assembly, skip_sdf_instances=skip_sdf_instances,
                force_rebuild=force_rebuild)

    def _update_assembly_live(self, assembly: 'Assembly', *,
                              skip_sdf_instances=None,
                              force_rebuild: bool = False) -> str:
        """Body of :meth:`update_assembly` inside a live-key batch."""
        from kenforma.gpu.shape_match import (
            REFIT, REBUILD, REUSE,
            classify_edits, list_update_kind,
        )

        if force_rebuild:
            return self.compile_assembly(
                assembly, skip_sdf_instances=skip_sdf_instances)

        t0 = time.perf_counter()
        keys, xforms = self._slot_fingerprints(
            assembly, skip_sdf_instances=skip_sdf_instances)

        def _live(src):
            # Reuse, refit, and a one-part splice do not rebuild the
            # prefixed list. Gather it from the fingerprint cache so a
            # deleted instance drops off and a spawned one appears.
            # ``keys`` is the tuple just hashed above; this path must
            # not call ``_live_shape_key`` again.
            self._regather_undrawn(assembly, keys)
            return src

        if not self._can_try_incremental(keys):
            from kenforma.ui.gl._sdf_glsl_cache import (
                assembly_sdf_cache_key,
                deserialize_bvh_nodes,
                deserialize_instance_transforms,
                load_sdf_cache_entry,
                save_sdf_cache_entry,
                serialize_bvh_nodes,
                serialize_instance_transforms,
            )
            asm_cache_key = assembly_sdf_cache_key(
                self, assembly, keys, xforms,
                skip_sdf_instances=skip_sdf_instances,
            )
            if asm_cache_key is not None:
                cached_asm = load_sdf_cache_entry(asm_cache_key)
                if cached_asm is not None:
                    src = str(cached_asm['glsl'])
                    self.last_sdf_glsl = src
                    self.last_undrawn = [
                        (str(r[0]), str(r[1]), str(r[2]))
                        for r in (cached_asm.get('last_undrawn') or ())
                    ]
                    self._undrawn_by_key = {
                        str(k): [(str(r[0]), str(r[1]), str(r[2])) for r in rows]
                        for k, rows in (cached_asm.get('undrawn_by_key') or {}).items()
                    }
                    self.last_instance_transforms = deserialize_instance_transforms(
                        cached_asm.get('last_instance_transforms'),
                    )
                    self.last_bvh_nodes = deserialize_bvh_nodes(
                        cached_asm.get('last_bvh_nodes'),
                    )
                    self._last_blas_bodies = (
                        list(cached_asm['blas_bodies'])
                        if cached_asm.get('blas_bodies') is not None else None
                    )
                    self._last_tail_glsl = cached_asm.get('tail_glsl')
                    self._last_slot_shapes = (
                        tuple(cached_asm['slot_shapes'])
                        if cached_asm.get('slot_shapes') is not None else None
                    )
                    self._last_key_to_shape = (
                        dict(cached_asm['key_to_shape'])
                        if cached_asm.get('key_to_shape') is not None else None
                    )
                    self._remember_snapshot(keys, xforms)
                    self._record_compile_stats(
                        instance_count=int(cached_asm.get('instance_count', 0)),
                        distinct_shapes=int(cached_asm.get('distinct_shapes', 0)),
                        bvh_node_count=len(self.last_bvh_nodes or ()),
                        sdf_chars=len(src),
                        compile_ms=_elapsed_ms(t0),
                        bvh_build_ms=0.0,
                        update=REBUILD,
                        emitted=True,
                        rebuilt_shapes=0,
                    )
                    return src
            src = self.compile_assembly(
                assembly, skip_sdf_instances=skip_sdf_instances)
            if asm_cache_key is not None:
                stats = getattr(self, 'last_compile_stats', None)
                save_sdf_cache_entry(asm_cache_key, {
                    'glsl': src,
                    'last_undrawn': [[str(a), str(b), str(c)] for a, b, c in (self.last_undrawn or ())],
                    'undrawn_by_key': {
                        str(k): [[str(a), str(b), str(c)] for a, b, c in rows]
                        for k, rows in (getattr(self, '_undrawn_by_key', None) or {}).items()
                    },
                    'last_instance_transforms': serialize_instance_transforms(
                        getattr(self, 'last_instance_transforms', None),
                    ),
                    'last_bvh_nodes': serialize_bvh_nodes(
                        getattr(self, 'last_bvh_nodes', None),
                    ),
                    'blas_bodies': getattr(self, '_last_blas_bodies', None),
                    'tail_glsl': getattr(self, '_last_tail_glsl', None),
                    'slot_shapes': (
                        list(self._last_slot_shapes)
                        if getattr(self, '_last_slot_shapes', None) is not None else None
                    ),
                    'key_to_shape': getattr(self, '_last_key_to_shape', None),
                    'instance_count': int(getattr(stats, 'instance_count', 0) if stats else 0),
                    'distinct_shapes': int(getattr(stats, 'distinct_shapes', 0) if stats else 0),
                })
            return src

        n_after = sum(1 for k in keys if k != 'empty')
        n_before = sum(1 for k in self._last_keys if k != 'empty')
        if n_after == 0:
            return self.compile_assembly(
                assembly, skip_sdf_instances=skip_sdf_instances)
        flat_after = n_after <= BVH_THRESHOLD
        flat_before = n_before <= BVH_THRESHOLD
        if flat_after != flat_before:
            return self.compile_assembly(
                assembly, skip_sdf_instances=skip_sdf_instances)
        if flat_after and len(keys) != len(self._last_keys):
            return self.compile_assembly(
                assembly, skip_sdf_instances=skip_sdf_instances)

        moved = self._moved_slots(xforms)
        kind = list_update_kind(self._last_keys, keys, moved)
        # Instance dispatch folds each transform into a wrapper.
        # A move or a list edit there is a GLSL change, not a
        # texture write.
        if dispatch() == 'instance' and kind != REUSE:
            return self.compile_assembly(
                assembly, skip_sdf_instances=skip_sdf_instances)
        if kind == REUSE:
            return _live(self._finish_reuse(t0))
        if kind == REFIT:
            if self._topology_changed(keys):
                src = self._finish_topology_refit(
                    assembly, keys, xforms, t0)
                if src is not None:
                    return _live(src)
            else:
                return _live(self._finish_refit(assembly, keys, xforms, t0))
        if kind == REBUILD:
            kinds = ()
            if len(keys) == len(self._last_keys):
                kinds = classify_edits(self._last_keys, keys, moved)
            src = self._try_partdef_rebuild(
                assembly, keys, xforms, kinds, moved, t0)
            if src is not None:
                return _live(src)
        return self.compile_assembly(assembly)

    def _bool_cull_token(self):
        """Mode the next emit would honour.

        Constructor override wins; otherwise the module global.
        Assembly reuse keys on this so ``set_bool_cull`` cannot
        serve a stale ``last_sdf_glsl``. The compiled program is
        keyed on GLSL text (the SDF_SCENE slot in ``_FRAG_TEMPLATE``);
        there is no part-hash shader cache.
        """
        if self._bool_cull is not None:
            return self._bool_cull
        return bool_cull()

    def _can_try_incremental(self, keys) -> bool:
        if self.last_sdf_glsl is None or self._last_keys is None:
            return False
        if self._bool_cull_token() != self._last_bool_cull:
            return False
        if dispatch() != self._last_dispatch:
            return False
        from kenforma.bvh import child_order as _child_order
        if _child_order() != self._last_child_order:
            return False
        if self._lod_cut_for_keys(keys) != self._last_lod_cut:
            return False
        from kenforma.gpu.transform_texture import needs_tiles as xf_needs_tiles
        from kenforma.gpu.material_texture import needs_tiles as mat_needs_tiles
        if xf_needs_tiles(len(keys)) != xf_needs_tiles(len(self._last_keys)):
            return False
        if mat_needs_tiles(len(keys)) != mat_needs_tiles(len(self._last_keys)):
            return False
        return True

    def _moved_slots(self, xforms) -> list:
        prev = self._last_world_transforms or []
        moved = []
        for i, cur in enumerate(xforms):
            before = prev[i] if i < len(prev) else None
            # A newly appended slot is a placement, not a "move" of
            # an aligned predecessor. list_update_kind ignores the
            # flag when lengths differ; same-length classify_edits
            # never sees this True-from-missing case.
            if i >= len(prev):
                moved.append(False)
            else:
                moved.append(self._transform_changed(before, cur))
        return moved

    def _topology_changed(self, keys) -> bool:
        if self._last_keys is None or len(keys) != len(self._last_keys):
            return True
        return any(
            (a == 'empty') != (b == 'empty')
            for a, b in zip(keys, self._last_keys))

    def _finish_reuse(self, t0: float) -> str:
        from kenforma.gpu.shape_match import REUSE
        src = self.last_sdf_glsl
        prev = self.last_compile_stats
        self._record_compile_stats(
            instance_count=0 if prev is None else prev.instance_count,
            distinct_shapes=0 if prev is None else prev.distinct_shapes,
            bvh_node_count=len(self.last_bvh_nodes or ()),
            sdf_chars=0 if src is None else len(src),
            compile_ms=_elapsed_ms(t0),
            bvh_build_ms=0.0,
            update=REUSE,
            emitted=False,
            rebuilt_shapes=0)
        return src

    def _finish_refit(self, assembly, keys, xforms, t0: float) -> str:
        from kenforma.bvh import refit_tlas
        from kenforma.gpu.shape_match import REFIT

        old_rows = self.last_instance_transforms or []
        prev_xforms = self._last_world_transforms or []
        new_rows = []
        leaf_bboxes = {}
        n_inst = 0
        for i, inst in enumerate(assembly_viewport_leaves(assembly)):
            T = xforms[i] if i < len(xforms) else None
            if inst.part is None or T is None:
                new_rows.append(None)
                continue
            n_inst += 1
            R = T[:3, :3]
            t = T[:3, 3]
            Ri = R.T
            ti = -Ri @ t
            shape_index = 0
            if i < len(old_rows) and old_rows[i] is not None:
                shape_index = old_rows[i][2]
            new_rows.append((Ri, ti, shape_index))
            # Only dirty leaves need a new world box. Unmoved leaves
            # keep the AABB `refit_tlas` copied, and ancestor unions
            # still see them. Recomputing `_part_world_bbox` for every
            # slot is why a 1k-bracket translation cost ~SAH time.
            prev_T = prev_xforms[i] if i < len(prev_xforms) else None
            if self._transform_changed(prev_T, T):
                leaf_bboxes[i] = self._part_world_bbox(inst.part, T)

        t_bvh = time.perf_counter()
        if self.last_bvh_nodes:
            self.last_bvh_nodes = refit_tlas(
                self.last_bvh_nodes, leaf_bboxes)
            bvh_ms = _elapsed_ms(t_bvh)
        else:
            bvh_ms = 0.0

        self.last_instance_transforms = new_rows
        self._remember_snapshot(keys, xforms)
        src = self.last_sdf_glsl
        prev = self.last_compile_stats
        self._record_compile_stats(
            instance_count=n_inst,
            distinct_shapes=0 if prev is None else prev.distinct_shapes,
            bvh_node_count=len(self.last_bvh_nodes or ()),
            sdf_chars=0 if src is None else len(src),
            compile_ms=_elapsed_ms(t0),
            bvh_build_ms=bvh_ms,
            update=REFIT,
            emitted=False,
            rebuilt_shapes=0)
        return src

    def _finish_topology_refit(self, assembly, keys, xforms, t0: float):
        """Spawn / delete / shrink: same GLSL, new TLAS + xf rows.

        Every after-fingerprint must already have a shape index from
        the last snapshot. A new solid is ``rebuild``, not this path.
        """
        from kenforma.gpu.shape_match import REFIT

        key_to_k = self._last_key_to_shape or {}
        if any(k != 'empty' and k not in key_to_k for k in keys):
            return None
        slot_shapes = tuple(
            None if k == 'empty' else key_to_k[k] for k in keys)
        dirty = self._dirty_slots(keys, xforms)
        n_inst, bvh_ms = self._apply_rows_and_tlas(
            assembly, xforms, slot_shapes, dirty)
        self._last_slot_shapes = slot_shapes
        self._remember_snapshot(keys, xforms)
        src = self.last_sdf_glsl
        prev = self.last_compile_stats
        self._record_compile_stats(
            instance_count=n_inst,
            distinct_shapes=0 if prev is None else prev.distinct_shapes,
            bvh_node_count=len(self.last_bvh_nodes or ()),
            sdf_chars=0 if src is None else len(src),
            compile_ms=_elapsed_ms(t0),
            bvh_build_ms=bvh_ms,
            update=REFIT,
            emitted=False,
            rebuilt_shapes=0)
        return src

    def _dirty_slots(self, keys, xforms) -> set:
        prev_keys = self._last_keys or ()
        prev_x = self._last_world_transforms or []
        dirty = set()
        for i, key in enumerate(keys):
            if i >= len(prev_keys) or key != prev_keys[i]:
                dirty.add(i)
                continue
            prev_T = prev_x[i] if i < len(prev_x) else None
            cur_T = xforms[i] if i < len(xforms) else None
            if self._transform_changed(prev_T, cur_T):
                dirty.add(i)
        return dirty

    def _try_partdef_rebuild(self, assembly, keys, xforms, kinds, moved,
                             t0: float):
        """Rebuild dirty ``sdf_partdef`` bodies; reuse the rest.

        Returns the spliced GLSL, or ``None`` to fall through to
        :meth:`compile_assembly` (a gap, missing cache, ``'instance'``
        dispatch, dispatch text not found). A shape-table shrink with
        no new fingerprint is ``refit`` and never reaches here.
        """
        from kenforma.gpu.shape_match import REBUILD

        if dispatch() != 'shape':
            return None
        if not self._last_blas_bodies or self._last_tail_glsl is None:
            return None
        assigned = self._assign_shape_indices(keys)
        if assigned is None:
            return None
        slot_shapes, key_to_k, n_shapes = assigned
        old_n = len(self._last_blas_bodies)
        old_key_to_k = self._last_key_to_shape or {}

        new_bodies = list(self._last_blas_bodies)
        while len(new_bodies) < n_shapes:
            new_bodies.append('')

        compiled: dict[str, str] = {}
        rebuilt = 0
        for i, inst in enumerate(assembly_viewport_leaves(assembly)):
            if inst.part is None:
                continue
            key = keys[i]
            k = slot_shapes[i]
            if k is None:
                continue
            if old_key_to_k.get(key) == k and new_bodies[k]:
                continue
            if key not in compiled:
                compiled[key] = self._compile_partdef(inst.part, k)
                rebuilt += 1
            new_bodies[k] = compiled[key]

        if any(not body for body in new_bodies):
            return None

        spliced = self._splice_partdefs(
            new_bodies, n_shapes, old_n, n_instances=len(keys))
        if spliced is None:
            return None
        src, tail = spliced

        dirty = self._dirty_slots(keys, xforms)
        if kinds:
            dirty |= {
                i for i, kind in enumerate(kinds) if kind == REBUILD
            }
        n_inst, bvh_ms = self._apply_rows_and_tlas(
            assembly, xforms, slot_shapes, dirty)

        self.last_sdf_glsl = src
        self._last_blas_bodies = new_bodies
        self._last_tail_glsl = tail
        self._last_slot_shapes = slot_shapes
        self._last_key_to_shape = dict(key_to_k)
        self._remember_snapshot(keys, xforms)
        self._record_compile_stats(
            instance_count=n_inst,
            distinct_shapes=n_shapes,
            bvh_node_count=len(self.last_bvh_nodes or ()),
            sdf_chars=len(src),
            compile_ms=_elapsed_ms(t0),
            bvh_build_ms=bvh_ms,
            update=REBUILD,
            emitted=True,
            rebuilt_shapes=rebuilt)
        return src

    def _assign_shape_indices(self, keys):
        """Map new fingerprints onto existing ``sdf_partdef`` slots.

        Unchanged keys keep their index. A new key prefers the index
        its slots just freed (in-place BLAS replace). Otherwise it
        appends. Returns ``(slot_shapes, key_to_k, n_shapes)`` or
        ``None`` when the table would shrink or grow a gap — those
        still go through :meth:`compile_assembly`.
        """
        old_key_to_k = self._last_key_to_shape or {}
        old_slot_shapes = self._last_slot_shapes or ()
        old_n = len(self._last_blas_bodies or ())

        key_to_k: dict[str, int] = {}
        for key in keys:
            if key == 'empty':
                continue
            if key in old_key_to_k:
                key_to_k[key] = old_key_to_k[key]

        occupied = set(key_to_k.values())
        freed = [k for k in range(old_n) if k not in occupied]

        next_new = old_n
        new_keys = []
        for key in keys:
            if key == 'empty' or key in key_to_k:
                continue
            if key not in new_keys:
                new_keys.append(key)

        for key in new_keys:
            preferred = []
            for i, kkey in enumerate(keys):
                if kkey != key:
                    continue
                if i < len(old_slot_shapes) and old_slot_shapes[i] is not None:
                    old_k = old_slot_shapes[i]
                    if old_k in freed and old_k not in preferred:
                        preferred.append(old_k)
            if preferred:
                k = min(preferred)
                freed.remove(k)
                key_to_k[key] = k
            else:
                key_to_k[key] = next_new
                next_new += 1

        if not key_to_k:
            return None
        n_shapes = max(key_to_k.values()) + 1
        if n_shapes < old_n:
            return None
        if set(key_to_k.values()) != set(range(n_shapes)):
            return None

        slot_shapes = []
        for key in keys:
            if key == 'empty':
                slot_shapes.append(None)
            else:
                slot_shapes.append(key_to_k[key])
        return tuple(slot_shapes), key_to_k, n_shapes

    def _compile_partdef(self, part, k: int) -> str:
        """Compile one part to a namespaced ``sdf_partdef_k`` body.

        ``compile`` resets ``last_undrawn``. The part's own list is
        cached under its fingerprint and the assembly list is restored,
        so a splice of one solid does not replace every instance's
        notice with that part's unprefixed entries.
        """
        saved = list(self.last_undrawn)
        overlay = getattr(self, 'draft_overlay', None)
        curvature = getattr(self, 'curvature_overlay', None)
        self.draft_overlay = None
        self.curvature_overlay = None
        try:
            raw = self.compile(part)
        finally:
            self.draft_overlay = overlay
            self.curvature_overlay = curvature
        self._remember_undrawn(part)
        self.last_undrawn = saved
        _text_key, body, helpers = self._namespace_partdef(raw, k)
        self._note_loft_helpers(helpers)
        return body

    def _remember_undrawn(self, part) -> None:
        """Cache this part's unprefixed undrawn list under its shape key."""
        from kenforma.gpu.hybrid_bvh import _live_shape_key
        cache = getattr(self, '_undrawn_by_key', None)
        if cache is None:
            cache = {}
            self._undrawn_by_key = cache
        cache[_live_shape_key(part)[0]] = list(self.last_undrawn)

    def _regather_undrawn(self, assembly, keys=None) -> None:
        """Prefix each slot's cached notes with the instance name.

        ``keys`` is the per-slot fingerprint tuple from
        :meth:`_slot_fingerprints` (``'empty'`` for a vacant slot),
        aligned with ``assembly.instances``. :meth:`update_assembly`
        and :meth:`compile_assembly` already hashed those, so they
        pass them in. A caller that omits them hashes via
        ``_live_shape_key``.
        Cache entries whose shape is no longer in the scene are dropped.
        """
        cache = getattr(self, '_undrawn_by_key', None)
        if cache is None:
            cache = {}
            self._undrawn_by_key = cache
        instances = list(assembly_viewport_leaves(assembly))
        if keys is None:
            from kenforma.gpu.hybrid_bvh import _live_shape_key
            resolved = []
            key_cache: dict[int, str] = {}
            for inst in instances:
                part = getattr(inst, 'part', None)
                if part is None:
                    resolved.append('empty')
                    continue
                pid = id(part)
                if pid not in key_cache:
                    key_cache[pid] = _live_shape_key(part)[0]
                resolved.append(key_cache[pid])
            keys = resolved
        live = {key for key in keys if key and key != 'empty'}
        for stale in [key for key in cache if key not in live]:
            del cache[stale]
        gathered = []
        for i, inst in enumerate(instances):
            if i >= len(keys):
                break
            key = keys[i]
            if not key or key == 'empty':
                continue
            notes = cache.get(key) or ()
            if not notes:
                continue
            prefix = getattr(inst, 'name', None) or f'instance{i}'
            for name, kind, reason in notes:
                gathered.append((f'{prefix}.{name}', kind, reason))
        self.last_undrawn = gathered

    @staticmethod
    def _namespace_partdef(raw: str, k: int) -> tuple:
        """Helper-rename ``compile()`` output as ``sdf_partdef_k``.

        Returns ``(text_key, named_body, loft_helpers)``. The text key
        is the body after the ``_polyN`` placeholder pass and before
        the per-k rename — the same share key :meth:`compile_assembly`
        uses. ``seed_`` / ``sdf_loft_`` are renamed only on the named
        body, and the loft preamble functions are removed from it so
        the assembly can emit them once.
        """
        import re as _re
        unnamed = _re.sub(r'\b_poly(\d+)\b', r'_polyPLACEHOLDER_\1', raw)
        unnamed = _re.sub(r'\b_op(\d+)\b', r'_opPLACEHOLDER_\1', unnamed)
        body = unnamed.replace('_polyPLACEHOLDER_', f'_poly_d{k}_')
        body = body.replace('_opPLACEHOLDER_', f'_op_d{k}_')
        body = body.replace(
            'float sdf_scene(vec3 p)', f'float sdf_partdef_{k}(vec3 p)')
        body, helpers = GlslSdfCompiler._strip_loft_helpers(body)
        body = _re.sub(
            r'\b(seed|sdf_loft)_(\w+)', rf'\1_d{k}_\2', body)
        return unnamed, body, helpers

    @staticmethod
    def _strip_loft_helpers(src: str) -> tuple:
        """Drop ``loft_hermite1``, ``loft_hermite2`` and ``loft_ray``.

        ``compile()`` emits them under flags that reset per part, so
        each body would define the same three functions. Calls stay;
        the assembly prepends one copy.
        """
        import re as _re
        names = []
        pieces = []
        cursor = 0
        head = _re.compile(
            r'\b(?:float|vec2)\s+'
            r'(loft_hermite1|loft_hermite2|loft_ray)\s*\(')
        for match in head.finditer(src):
            brace = src.find('{', match.end())
            if brace < 0:
                continue
            depth = 0
            end = brace
            while end < len(src):
                if src[end] == '{':
                    depth += 1
                elif src[end] == '}':
                    depth -= 1
                    if depth == 0:
                        end += 1
                        break
                end += 1
            names.append(match.group(1))
            pieces.append(src[cursor:match.start()])
            cursor = end
        pieces.append(src[cursor:])
        return ''.join(pieces), frozenset(names)

    def _note_loft_helpers(self, helpers) -> None:
        if self._asm_loft_helpers is None:
            self._asm_loft_helpers = set()
        self._asm_loft_helpers.update(helpers)

    def _loft_helper_preamble(self) -> str:
        """One copy of whichever loft helpers the parts actually call."""
        names = self._asm_loft_helpers or ()
        if not names:
            return ''
        from kenforma.ui.gl.loft_sdf import hermite_helpers, ray_helper
        chunks = []
        if 'loft_hermite1' in names or 'loft_hermite2' in names:
            chunks.append(hermite_helpers())
        if 'loft_ray' in names:
            chunks.append(ray_helper())
        return '\n'.join(chunks)

    def _join_partdefs(self, bodies, tail: str) -> str:
        """Bodies plus tail, with the loft preamble in front once."""
        src = '\n'.join(bodies) + '\n' + tail
        pre = self._loft_helper_preamble()
        if pre:
            src = pre + '\n' + src
        return src

    def _splice_partdefs(self, bodies, n_shapes: int, old_n: int,
                         n_instances: int | None = None):
        """Join cached bodies to the last tail, growing the dispatch
        chain when a new unique solid appeared."""
        tail = self._last_tail_glsl
        if n_shapes != old_n:
            old_d = self._shape_dispatch_glsl(old_n, n_instances)
            new_d = self._shape_dispatch_glsl(n_shapes, n_instances)
            if old_d not in tail:
                return None
            tail = tail.replace(old_d, new_d, 1)
        return self._join_partdefs(bodies, tail), tail

    def _apply_rows_and_refit(self, assembly, xforms, slot_shapes, dirty):
        """Rewrite transform rows; refresh the TLAS for this leaf set."""
        return self._apply_rows_and_tlas(
            assembly, xforms, slot_shapes, dirty)

    def _apply_rows_and_tlas(self, assembly, xforms, slot_shapes, dirty):
        """Rewrite transform rows; refit, grow, drop, or SAH-rebuild.

        Same leaf indices: :func:`kenforma.bvh.refit_tlas`. One new
        index: :func:`kenforma.bvh.grow_tlas`. One removed index
        (survivors keep their slots): :func:`kenforma.bvh.drop_tlas_leaf`.
        Anything else — a middle delete that renumbers — is SAH over
        boxes we already have, not a GLSL emit.
        """
        from kenforma.bvh import (
            BVHBuilder, drop_tlas_leaf, grow_tlas, refit_tlas,
        )

        old_nodes = self.last_bvh_nodes or []
        old_leaves = {
            n.part_idx: n.bbox for n in old_nodes if n.part_idx >= 0
        }
        prev_xforms = self._last_world_transforms or []

        new_rows = []
        leaf_bboxes = {}
        n_inst = 0
        for i, inst in enumerate(assembly_viewport_leaves(assembly)):
            T = xforms[i] if i < len(xforms) else None
            if inst.part is None or T is None:
                new_rows.append(None)
                continue
            n_inst += 1
            R = T[:3, :3]
            t = T[:3, 3]
            Ri = R.T
            ti = -Ri @ t
            k = 0 if slot_shapes[i] is None else slot_shapes[i]
            new_rows.append((Ri, ti, k))
            prev_T = prev_xforms[i] if i < len(prev_xforms) else None
            if (i in old_leaves
                    and i not in dirty
                    and not self._transform_changed(prev_T, T)):
                leaf_bboxes[i] = old_leaves[i]
            else:
                leaf_bboxes[i] = self._part_world_bbox(inst.part, T)

        new_idx = set(leaf_bboxes)
        old_idx = set(old_leaves)
        t_bvh = time.perf_counter()
        if not old_nodes:
            bvh_ms = 0.0
        elif new_idx == old_idx:
            self.last_bvh_nodes = refit_tlas(
                old_nodes, {i: leaf_bboxes[i] for i in dirty if i in leaf_bboxes})
            bvh_ms = _elapsed_ms(t_bvh)
        elif (len(new_idx - old_idx) == 1 and old_idx <= new_idx):
            extra = next(iter(new_idx - old_idx))
            nodes = grow_tlas(old_nodes, extra, leaf_bboxes[extra])
            other_dirty = {
                i: leaf_bboxes[i] for i in dirty
                if i != extra and i in leaf_bboxes
            }
            self.last_bvh_nodes = (
                refit_tlas(nodes, other_dirty) if other_dirty else nodes)
            bvh_ms = _elapsed_ms(t_bvh)
        elif (len(old_idx - new_idx) == 1 and new_idx <= old_idx):
            gone = next(iter(old_idx - new_idx))
            nodes = drop_tlas_leaf(old_nodes, gone)
            other_dirty = {
                i: leaf_bboxes[i] for i in dirty if i in leaf_bboxes
            }
            self.last_bvh_nodes = (
                refit_tlas(nodes, other_dirty) if other_dirty else nodes)
            bvh_ms = _elapsed_ms(t_bvh)
        else:
            self.last_bvh_nodes = BVHBuilder().build(
                [(i, bbox) for i, bbox in sorted(leaf_bboxes.items())])
            bvh_ms = _elapsed_ms(t_bvh)

        self.last_instance_transforms = new_rows
        return n_inst, bvh_ms

    @staticmethod
    def _effective_world_transform(inst):
        """The 4x4 ``compile_assembly`` actually uses for a slot.

        Prefers nested ``_world_leaf_transform``, then ``inst.transform``.
        When an unsolved instance still has ``transform == I`` and a
        non-identity ``_initial_transform``, keep the legacy fallback to
        ``_initial_transform``; once ``Assembly.solve()`` sets
        ``inst._pose_solved = True``, a solved identity transform is kept
        as-is instead of reverting to the pre-solve start pose.
        """
        world_leaf = getattr(inst, '_world_leaf_transform', None)
        if world_leaf is not None:
            T = np.array(world_leaf, dtype=float, copy=True)
        else:
            raw = getattr(inst, 'transform', None)
            init_T = getattr(inst, '_initial_transform', None)
            if raw is None:
                T = np.eye(4) if init_T is None else np.array(init_T, dtype=float, copy=True)
            else:
                T = np.array(raw, dtype=float, copy=True)
                if not getattr(inst, '_pose_solved', False) and init_T is not None:
                    eye = np.eye(4)
                    init_arr = np.array(init_T, dtype=float, copy=True)
                    if np.allclose(T, eye, atol=1e-6) and not np.allclose(init_arr, eye, atol=1e-6):
                        T = init_arr
        from kenforma.assembly.explode import apply_explode_translation
        return apply_explode_translation(
            inst, compose_part_pose(T, getattr(inst, 'part', None)))

    @staticmethod
    def _transform_changed(before, after) -> bool:
        if before is None and after is None:
            return False
        if before is None or after is None:
            return True
        return not np.allclose(before, after, atol=1e-6)

    @classmethod
    def _slot_fingerprints(cls, assembly, *, skip_sdf_instances=None):
        """Per-slot shape keys and effective world transforms."""
        from kenforma.gpu.hybrid_bvh import _live_shape_key
        skip_set = frozenset(skip_sdf_instances) if skip_sdf_instances else frozenset()
        keys = []
        xforms = []
        # A thousand instances of one Part would otherwise hash the
        # feature tree a thousand times. Mate-drag keeps the same
        # objects; cache by identity. Clones of one solid share the
        # live key (not a stuffed ``geometry_hash``).
        key_cache: dict[int, str] = {}
        for inst in assembly_viewport_leaves(assembly):
            inst_names = (
                str(getattr(inst, 'name', '')),
                str(getattr(inst, '_viewport_qual_name', '')),
            )
            if inst.part is None or (skip_set and any(n in skip_set for n in inst_names)):
                keys.append('empty')
                xforms.append(None)
            else:
                pid = id(inst.part)
                if pid not in key_cache:
                    key_cache[pid] = _live_shape_key(inst.part)[0]
                keys.append(key_cache[pid])
                xforms.append(cls._effective_world_transform(inst))
        return tuple(keys), xforms

    @staticmethod
    def _lod_cut_for_keys(keys) -> bool:
        """Whether this instance list should emit ``uLodCut``."""
        from kenforma.bvh import lod_cut_wanted
        n = sum(1 for k in keys if k != 'empty')
        return lod_cut_wanted(n)

    def _remember_snapshot(self, keys, xforms) -> None:
        from kenforma.bvh import child_order as _child_order
        self._last_keys = tuple(keys)
        self._last_world_transforms = [
            None if T is None else np.array(T, dtype=float, copy=True)
            for T in xforms
        ]
        self._last_dispatch = dispatch()
        self._last_child_order = _child_order()
        self._last_lod_cut = self._lod_cut_for_keys(keys)
        self._last_bool_cull = self._bool_cull_token()

    def compile_assembly(self, assembly: 'Assembly', *,
                         skip_sdf_instances=None) -> str:
        """
        Compile an assembly using BVH-accelerated SDF evaluation.

        For small assemblies (<= BVH_THRESHOLD parts), falls back to the
        flat union chain (faster for tiny scenes due to BVH overhead).
        For larger assemblies, uses BVH tree traversal O(log N) per step.

        One definition per *distinct* part, not per instance. Each
        instance becomes a one-line sdf_part_N() that applies its inverse
        rigid-body transform and calls the shared definition. The BVH is
        built over the instance bounding boxes in world space.

        R1 stage 1. Before this, `compile(inst.part)` ran once per
        instance and its whole output was pasted in again: the
        starfighter's 13 instances of 4 distinct parts compiled to
        25 403 chars where the distinct parts are 6 380 — a 2.69x
        duplication, and the deck's "shader overflow" exactly. The
        instances differ only by a transform, which is 3 constants.

        R1 stage 1b finished the argument. Three constants per instance
        is still per instance, and at a thousand of them the wrappers
        and the dispatch chain are 312 KB that `glCompileShader` is
        OOM-killed on before a frame exists. Under
        :func:`set_dispatch`'s ``'shape'`` mode the transform becomes a
        texture row and the chain is over distinct *shapes*, so the
        emitted scene stops growing with the instance count altogether:
        a thousand instances of one part emit 1.0004x what thirteen do.
        ``'shape'`` is the default as of 2026-09-09; ``'instance'`` stays
        reachable so the A/B can be re-run. See
        ``docs/gpu-stage1b-dispatch-2026-09-08.md``.
        """
        from kenforma.bvh import BVHBuilder, BVHGlslEmitter, AABB
        from kenforma.gpu.hybrid_bvh import _live_key_batch, _live_shape_key

        t0 = time.perf_counter()
        bvh_build_ms = 0.0
        self._asm_loft_helpers = set()

        parts_glsl    = []
        instance_data = []   # (fn_name, def_name, Ri 3x3, ti 3-vec)
        instance_bboxes = []  # world-space AABB per instance
        shape_of_def  = {}   # 'sdf_partdef_k' → k, for the shape dispatch
        slot_keys: list[str] = []
        slot_xforms: list = []

        # Distinct part definitions, keyed first by the Part object,
        # then by the live feature-tree hash (clones / pinned copies
        # of one solid), then by the compiled text. The identity key
        # catches the usual case (one Part, many PartInstances)
        # without hashing; the live key skips ``compile()`` for
        # distinct objects that are the same solid; the text key
        # still merges two Parts that emit the same field. A stuffed
        # stale ``geometry_hash`` is not a share key — see
        # ``hybrid_bvh._live_shape_key``. One live-key batch covers
        # compile share, undrawn notes, world boxes, and the snapshot
        # so clones are hashed once, not four times.
        defs_by_part: dict = {}
        defs_by_live: dict = {}
        defs_by_text: dict = {}

        skip_set = frozenset(skip_sdf_instances) if skip_sdf_instances else frozenset()
        with _live_key_batch():
            for i, inst in enumerate(assembly_viewport_leaves(assembly)):
                inst_names = (
                    str(getattr(inst, 'name', '')),
                    str(getattr(inst, '_viewport_qual_name', '')),
                )
                if inst.part is None or (skip_set and any(n in skip_set for n in inst_names)):
                    slot_keys.append('empty')
                    slot_xforms.append(None)
                    continue

                fn_name  = f'sdf_part_{i}'
                pid = id(inst.part)
                live_key, _hashed = _live_shape_key(inst.part)
                def_name = defs_by_part.get(pid)
                if def_name is None:
                    def_name = defs_by_live.get(live_key)
                    if def_name is None:
                        # Namespace the per-definition helper functions so
                        # concatenating several parts' GLSL into one shader
                        # does not produce duplicate definitions. Each
                        # part's compile() emits _poly0, _poly1, ... from
                        # zero — without renaming, two parts with polylines
                        # both define _poly0, which is a fragment shader
                        # compile error.
                        #
                        # Keyed by definition rather than by instance now:
                        # two instances of one part share the renaming
                        # because they share the definition.
                        overlay = getattr(self, 'draft_overlay', None)
                        curvature = getattr(self, 'curvature_overlay', None)
                        self.draft_overlay = None
                        self.curvature_overlay = None
                        try:
                            raw = self.compile(inst.part)
                        finally:
                            self.draft_overlay = overlay
                            self.curvature_overlay = curvature
                        self._remember_undrawn(inst.part)
                        text_key, _named, _ = self._namespace_partdef(
                            raw, 0)
                        def_name = defs_by_text.get(text_key)
                        if def_name is None:
                            k = len(defs_by_text)
                            def_name = f'sdf_partdef_{k}'
                            _text_key, body, helpers = self._namespace_partdef(
                                raw, k)
                            parts_glsl.append(body)
                            self._note_loft_helpers(helpers)
                            defs_by_text[text_key] = def_name
                            shape_of_def[def_name] = k
                        defs_by_live[live_key] = def_name
                    defs_by_part[pid] = def_name

                T = self._effective_world_transform(inst)
                slot_keys.append(live_key)
                slot_xforms.append(T)

                R  = T[:3, :3]; t = T[:3, 3]
                Ri = R.T;       ti = -Ri @ t
                instance_data.append((i, fn_name, def_name, Ri, ti))
                instance_bboxes.append((i, inst.part, T))

            self._regather_undrawn(assembly, tuple(slot_keys))
            instance_bboxes = self._world_bboxes_for_instances(instance_bboxes)

        self.last_bvh_nodes = None
        self.last_instance_transforms = self._instance_transform_rows(
            instance_data, shape_of_def)
        if not instance_data:
            # No part to draw. Same empty field as File → New — not
            # the 100 mm placeholder box. A constant 1e9 misses the
            # march (MAX_DIST is 20 m) so the shader never takes the
            # normal, which would be NaN on a flat field.
            src = EMPTY_SCENE_GLSL
            if assembly_viewport_leaves(assembly):
                src += EMPTY_INSTANCE_ID_GLSL
            self.last_sdf_glsl = src
            self._remember_snapshot(tuple(slot_keys), slot_xforms)
            self._clear_blas_cache()
            self._record_compile_stats(
                instance_count=0, distinct_shapes=0, bvh_node_count=0,
                sdf_chars=len(src), compile_ms=_elapsed_ms(t0),
                bvh_build_ms=0.0, rebuilt_shapes=0)
            return src

        shape_mode = dispatch() == 'shape'

        # How a leaf is evaluated, by instance slot. The two dispatch
        # modes differ here and nowhere else: every caller below —
        # the flat union, the flat sdf_instance_id, and the BVH
        # traversal's single dispatch — goes through this one name, so
        # the arms cannot disagree about where an instance's geometry is
        # while agreeing about which instance it is.
        def call(slot: int, fn: str) -> str:
            return f'sdf_instance({slot}, p)' if shape_mode else f'{fn}(p)'

        if shape_mode:
            # ── One branch per distinct shape, transform read as data ──
            n_slots = max(1, len(self.last_instance_transforms or []))
            wrapper_glsl = self._shape_dispatch_glsl(
                len(defs_by_text), n_slots)
        else:
            # ── Emit per-instance wrapper functions ───────────────────────────
            wrapper_lines = []
            for j, (_i, fn, def_name, Ri, ti) in enumerate(instance_data):
                c0 = f'vec3({Ri[0,0]:.6f},{Ri[1,0]:.6f},{Ri[2,0]:.6f})'
                c1 = f'vec3({Ri[0,1]:.6f},{Ri[1,1]:.6f},{Ri[2,1]:.6f})'
                c2 = f'vec3({Ri[0,2]:.6f},{Ri[1,2]:.6f},{Ri[2,2]:.6f})'
                wrapper_lines.append(
                    f'float {fn}(vec3 p) {{'
                    f' vec3 _lp = mat3({c0},{c1},{c2})*p'
                    f' + vec3({ti[0]:.6f},{ti[1]:.6f},{ti[2]:.6f});'
                    f' return {def_name}(_lp); }}'
                )
            wrapper_glsl = '\n'.join(wrapper_lines)

        # ── Choose flat union or BVH ──────────────────────────────────────────
        # sdf_instance_id is flat below the BVH threshold; above it the
        # emitter provides a pruning version. Do not build the O(N)
        # string the BVH path immediately throws away — at 100k that
        # is a megabyte of source that never ships.
        n_inst = len(instance_data)
        if n_inst <= BVH_THRESHOLD:
            # Flat union (faster for tiny assemblies)
            # Simpler flat union — chains sdf_union across all parts.
            # Bug fix: previous version unioned with _fd{j-1} (raw previous
            # part), which caused parts at index 0..N-3 to be dropped from
            # the final scene when N>=3. Now we maintain a running
            # accumulator (cur) and chain it correctly.
            flat_ops = []
            cur = None
            for j, (_i, fn, _dn, _r, _t) in enumerate(instance_data):
                dv = f'_fd{j}'
                # Original slot, not the enumerate index: a part-less
                # instance shifts the list and the material rows do not.
                # matSkipped is the material-texture predicate. A hidden
                # slot contributes 1e9 and its SDF is not the arm taken.
                flat_ops.append(
                    f'    float {dv} = matSkipped({_i}) ? 1e9 : {call(_i, fn)};')
                if cur is None:
                    cur = dv
                else:
                    flat_ops.append(f'    float _fu{j} = sdf_union({cur}, {dv});')
                    cur = f'_fu{j}'
            body  = '\n'.join(flat_ops)
            scene = f'\nfloat sdf_scene(vec3 p) {{\n{body}\n    return {cur};\n}}\n'
            # Flat below the BVH threshold. The flat id walk evaluated
            # every part's full SDF per shaded pixel, which was O(N)
            # sitting beside an O(log N) sdf_scene: the acceleration
            # was real for distance and absent for identity. Tiny
            # scenes stay on this path. The same skip guards the id,
            # or a click names a part the union did not draw.
            id_ops = []
            for j, (_i, fn, def_name, Ri, ti) in enumerate(instance_data):
                id_ops.append(
                    f'    float _di{j} = matSkipped({_i}) ? 1e9 : {call(_i, fn)};')
            # One shape for N=1 and N>1. A hidden slot's distance is
            # 1e9, which does not beat ``_best``, so the id stays -1
            # when every slot is hidden and otherwise names a drawn
            # slot. An early ``return`` inside the ``if`` is not what
            # the CPU field evaluator can run, and the old N=1 path
            # returned 0 even when that slot was the hidden one.
            min_lines = ['    float _best = 1e9; int _id = -1;']
            for j, (_i, _fn, _dn, _r, _t) in enumerate(instance_data):
                min_lines.append(
                    f'    if (_di{j} < _best) {{ _best = _di{j}; _id = {_i}; }}')
            min_lines.append('    return _id;')
            id_body = '\n'.join(id_ops) + '\n' + '\n'.join(min_lines)
            id_fn = f'\nint sdf_instance_id(vec3 p) {{\n{id_body}\n}}\n'
        else:
            # BVH-accelerated
            # Per-part body strings for BVH emitter = just call the wrapper
            # Indexed by the ORIGINAL instance index, not by position in
            # instance_data. The BVH leaves carry that index (it is what
            # instance_bboxes was built with), and _bpt is also what
            # sdf_instance_id now returns — which is what the material and
            # transparency arrays are indexed by, and those are built over
            # every instance, part-less ones included.
            #
            # The two agreed only while no instance had part=None. With
            # one, instance_data shifted down and every leaf dispatched to
            # the wrong part, or past the end of the chain to 1e9 —
            # geometry silently gone. No shipped example has a part-less
            # instance, which is why it never showed.
            n_slots     = max(i for i, *_rest in instance_data) + 1
            part_bodies = ['return 1e9;'] * n_slots
            for i, fn, _dn, _r, _t in instance_data:
                part_bodies[i] = f'return {fn}(p);'
            # R1 stage 1b. In shape mode there is nothing per-instance
            # left for the emitter to unroll: one line replaces the
            # n_slots `_bvh_i` functions and the n_slots-branch chain,
            # and `sdf_instance` above resolves the slot from data. The
            # part-less slot still returns 1e9 — from its NO_SHAPE row
            # rather than from a padded body.
            dispatch_body = 'return sdf_instance(_id, p);' if shape_mode else None
            t_bvh = time.perf_counter()
            nodes   = BVHBuilder().build(instance_bboxes)
            bvh_build_ms = _elapsed_ms(t_bvh)
            # Kept for the caller: the node table is a texture now
            # (kenforma/gpu/bvh_texture.py), so whoever compiled the
            # scene has to upload the same nodes the emitted traversal
            # will index. Returning them through the compiler keeps the
            # two from being built twice and drifting.
            self.last_bvh_nodes = nodes
            emitter = BVHGlslEmitter(nodes, part_bodies,
                                     dispatch_body=dispatch_body)
            bvh_pre, scene = emitter.emit()
            # wrapper_glsl (sdf_part_N, or the shape dispatch) must come
            # BEFORE bvh_pre — _bvh_N calls the wrappers, and _bvh_dispatch
            # calls sdf_instance.
            wrapper_glsl = wrapper_glsl + '\n' + bvh_pre
            scene = '\n' + scene + '\n'
            # ...and sdf_instance_id after the arrays bvh_pre declares.
            id_fn = emitter.emit_instance_id()

        tail = wrapper_glsl + scene + id_fn
        src = self._join_partdefs(parts_glsl, tail)
        self.last_sdf_glsl = src
        keys = tuple(slot_keys)
        self._remember_snapshot(keys, slot_xforms)
        self._remember_blas(assembly, keys, parts_glsl, tail)
        self._record_compile_stats(
            instance_count=n_inst,
            distinct_shapes=len(defs_by_text),
            bvh_node_count=len(self.last_bvh_nodes or ()),
            sdf_chars=len(src),
            compile_ms=_elapsed_ms(t0),
            bvh_build_ms=bvh_build_ms,
            rebuilt_shapes=len(defs_by_text))
        return src

    def _remember_blas(self, assembly, keys, parts_glsl, tail):
        """Snapshot BLAS bodies so the next solid edit can splice.

        Shape indices come from the transform rows the emit loop just
        wrote — the same k ``sdf_instance`` will read.
        """
        key_to_k: dict[str, int] = {}
        slot_shapes = []
        rows = self.last_instance_transforms or []
        for i, inst in enumerate(assembly_viewport_leaves(assembly)):
            if inst.part is None:
                slot_shapes.append(None)
                continue
            if i < len(rows) and rows[i] is not None:
                shape_k = rows[i][2]
            else:
                shape_k = 0
            slot_shapes.append(shape_k)
            key_to_k[keys[i]] = shape_k
        self._last_blas_bodies = list(parts_glsl)
        self._last_tail_glsl = tail
        self._last_slot_shapes = tuple(slot_shapes)
        self._last_key_to_shape = key_to_k

    def _clear_blas_cache(self) -> None:
        self._last_blas_bodies = None
        self._last_tail_glsl = None
        self._last_slot_shapes = None
        self._last_key_to_shape = None
        self._asm_loft_helpers = None

    def _record_compile_stats(self, *, instance_count, distinct_shapes,
                              bvh_node_count, sdf_chars, compile_ms,
                              bvh_build_ms, update=None, emitted=None,
                              rebuilt_shapes=None):
        from kenforma.bvh import child_order as _child_order
        from kenforma.gpu.shape_match import REBUILD
        kind = REBUILD if update is None else update
        did_emit = True if emitted is None else emitted
        if rebuilt_shapes is None:
            rebuilt_shapes = distinct_shapes if did_emit else 0
        self.last_compile_stats = AssemblyCompileStats(
            instance_count=instance_count,
            distinct_shapes=distinct_shapes,
            bvh_node_count=bvh_node_count,
            sdf_chars=sdf_chars,
            compile_ms=compile_ms,
            bvh_build_ms=bvh_build_ms,
            dispatch=dispatch(),
            child_order=_child_order(),
            update=kind,
            emitted=did_emit,
            rebuilt_shapes=rebuilt_shapes,
        )

    @staticmethod
    def _instance_transform_rows(instance_data, shape_of_def):
        """Rows for :func:`kenforma.gpu.transform_texture.pack_transforms`.

        One entry per instance *slot*, not per entry in
        ``instance_data`` — the slot is what the BVH leaves carry, what
        ``sdf_instance_id`` returns and what the material rows are
        indexed by, and a part-less instance makes those two numbers
        differ. The padding here is None, which packs to ``NO_SHAPE``, so
        such a slot contributes nothing rather than borrowing the next
        instance's shape.

        Built in both dispatch modes. It costs a list at compile time,
        and it means the viewport has one upload path rather than one
        per mode — the arrangement that let the node table and the
        traversal drift apart is exactly the one where the data is
        rebuilt somewhere else.
        """
        if not instance_data:
            return []
        n_slots = max(i for i, *_rest in instance_data) + 1
        rows = [None] * n_slots
        for i, _fn, def_name, Ri, ti in instance_data:
            rows[i] = (Ri, ti, shape_of_def[def_name])
        return rows

    @staticmethod
    def _shape_dispatch_glsl(n_shapes: int,
                             n_instances: int | None = None) -> str:
        """``sdf_instance(int, vec3)`` — the shape chain and its texture.

        The whole of R1 stage 1b's emitted change. What it replaces is
        one ``sdf_part_N`` per instance; what it emits is one branch per
        *distinct shape*, and the transform arrives as data.

        The chain is still unrolled, because GLSL 3.3 has no function
        pointers — so an assembly of a thousand genuinely different parts
        walks back into the same compile wall at the same place. Nothing
        shipped is near that (the starfighter is four), and it is written
        down here rather than discovered later.

        Written as an ``else if`` chain assigning to ``_d`` rather than
        as early returns, for one reason: ``kenforma.gpu.glsl_eval``
        refuses a ``return`` inside a branch, and that is what lets the
        two dispatch modes be compared *numerically, in the cloud tier*,
        against the same points — the check that a wrong transform would
        otherwise fail silently by putting geometry somewhere plausible.
        The chain short-circuits at run time exactly as early returns
        would, so the GPU pays nothing for it; a slot with no part
        matches no branch and keeps ``_d``'s 1e9, which is what the
        instance path's padded body returned.
        """
        from kenforma.gpu.transform_texture import transform_fetch_glsl

        lines = [transform_fetch_glsl(n_instances=n_instances),
                 'float sdf_instance(int _id, vec3 p) {',
                 '    vec3 _lp = xfRot(_id)*p + xfOffset(_id);',
                 '    int _k = xfShape(_id);',
                 '    float _d = 1e9;']
        for k in range(n_shapes):
            lead = '    if' if k == 0 else '    else if'
            lines.append(f'{lead} (_k == {k}) {{ _d = sdf_partdef_{k}(_lp); }}')
        lines.append('    return _d;')
        lines.append('}')
        return '\n'.join(lines)

    def _extrude_axis_span(self, part, feature, sk, sk_ref, depth):
        """World-axis throw of an extrude, including ``offset_plane``.

        XY extrudes along Z, XZ along Y, YZ along X. The solid pad
        emitter ignores ``symmetric`` (#2727) and draws
        ``[plane, plane + sign·d]``. A mid-plane pad is
        ``[plane − d/2, plane + d/2]``. Two-sided ``depth_1`` /
        ``depth_2`` is ``[plane − sign·d2, plane + sign·d1]``, matching
        STEP. The AABB is the union of both so the BVH leaf covers
        the field that ships and the solid that STEP builds.
        """
        depth_f = float(depth) if depth is not None else 0.0
        plane_name = self._sketch_plane_of(part, sk) if sk else 'XY'
        axis = {'XZ': 'y', 'YZ': 'x'}.get(plane_name, 'z')
        sk_name = sk_ref if isinstance(sk_ref, str) else getattr(sk, 'name', '')
        plane = self._loft_section_offset(part, sk, sk_name) if sk else 0.0
        ext_dir = str((feature.params or {}).get('direction', '+Z') or '+Z')
        sign = -1.0 if ext_dir.startswith('-') else 1.0
        params = feature.params or {}
        if params.get('depth_1_si') is not None or params.get('depth_2_si') is not None:
            plane, depth_f = self._two_sided_plane_and_depth(
                params, plane, sign, depth_f)
            ends = [plane, plane + sign * depth_f]
            return axis, min(ends), max(ends)
        ends = [plane, plane + sign * depth_f]
        if params.get('symmetric'):
            # Union with the mid-plane throw the emitter does not draw (#2727).
            half = 0.5 * depth_f
            ends.extend([plane - half, plane + half])
        return axis, min(ends), max(ends)

    @staticmethod
    def _z_emitter_profile(sk):
        """Circle, ring, or ellipse only — the Z-axis ``sdf_*_z`` host.

        Off XY those profiles are undrawn unless a fillet / chamfer
        falls through; the emitter is still ``sdf_cylinder_z`` /
        ``sdf_ellipse_z`` at ``(cx, cy, cz)`` (#3277 A3).
        """
        if sk is None:
            return False
        if (_profile_lines(sk) or getattr(sk, '_polylines', {})
                or getattr(sk, '_arcs', {}) or getattr(sk, '_curves', {})):
            return False
        return bool(getattr(sk, '_circles', {})) or bool(
            getattr(sk, '_ellipses', {}))

    @staticmethod
    def _add_axis_span(xs, ys, zs, axis, lo, hi):
        if axis == 'x':
            xs += [lo, hi]
        elif axis == 'y':
            ys += [lo, hi]
        else:
            zs += [lo, hi]

    @staticmethod
    def _add_profile_xy(xs, ys, zs, plane_name, pxs, pys):
        """Sketch (x, y) into world axes for XY / XZ / YZ."""
        if not pxs:
            return
        if plane_name == 'XZ':
            xs += pxs
            zs += pys
        elif plane_name == 'YZ':
            ys += pxs
            zs += pys
        else:
            xs += pxs
            ys += pys

    def _profile_xy_lists(self, sk):
        """Sketch-plane x/y extents, including off-centre circles."""
        pxs, pys = [], []
        for circ in getattr(sk, '_circles', {}).values():
            r = float(circ.radius)
            pxs += [float(circ.center.x) - r, float(circ.center.x) + r]
            pys += [float(circ.center.y) - r, float(circ.center.y) + r]
        for pl in getattr(sk, '_polylines', {}).values():
            xmn, ymn, xmx, ymx = pl.bounding_box_si()
            pxs += [xmn, xmx]
            pys += [ymn, ymx]
        for pt in getattr(sk, '_points', {}).values():
            if getattr(pt, 'name', '') != 'origin':
                pxs.append(float(pt.x))
                pys.append(float(pt.y))
        return pxs, pys

    def _seed_world_corners(self, plane_name, pxs, pys, axis, a0, a1):
        """Eight corners of a profile × extrude-span box, in world."""
        corners = []
        for u in (min(pxs), max(pxs)):
            for v in (min(pys), max(pys)):
                for a in (a0, a1):
                    if plane_name == 'XZ':
                        corners.append((u, a, v) if axis == 'y' else (u, 0.0, v))
                    elif plane_name == 'YZ':
                        corners.append((a, u, v) if axis == 'x' else (0.0, u, v))
                    else:
                        corners.append((u, v, a) if axis == 'z' else (u, v, 0.0))
        return corners

    def _part_local_extents(self, part):
        """Local-space AABB extents of ``part`` (no transform, no margin).

        The feature walk is independent of placement. A 100k grid of
        one solid used to repeat it per instance; compile caches this
        per shape fingerprint (after collapsing ``id(part)``) for
        the batch in :meth:`_world_bboxes_for_instances`.

        An extrude on ``offset_plane`` must use that plane's offset
        as the throw base — the same number ``compile`` already
        writes into the seed. Taking only ``[0, depth]`` clipped
        the micro-turbojet shaft's BVH leaf / brick grid at the
        longest single disk (38 mm) while the solid runs 132 mm
        (#3270). XZ / YZ use the plane normal (#3279). Off-XY
        circle / ring / ellipse hosts that still emit
        ``sdf_cylinder_z`` / ``sdf_ellipse_z`` also union that
        Z-axis box so the field is covered (#3277 A3).
        """
        xs, ys, zs = [], [], []
        sketch_map = {f.name: f.params.get('sketch')
                      for f in part.features
                      if f.kind in PROFILE_SKETCH_KINDS
                      and 'sketch' in f.params}
        from kenforma.geometry.sketch_frame import placed_sketch_frame
        for f in part.active_features:
            if f.kind in ('extrude', 'cut_extrude'):
                sk_ref = f.params.get('sketch')
                sk = sketch_map.get(sk_ref) if isinstance(sk_ref, str) else sk_ref
                depth = f.params.get('depth_si', 0.05)
                sketch_name = (sk_ref if isinstance(sk_ref, str)
                               else getattr(sk, 'name', None))
                # Ahead of principal-plane span logic (#3277): a framed
                # plane's offset is not a world-Z plane_offset.
                if _sketch_placement(part, sketch_name):
                    feature = _sketch_feature_for(part, sk_ref)
                    frame = placed_sketch_frame(
                        (feature.params or {}).get('plane_obj')
                        if feature is not None else None)
                    if frame is not None:
                        box = _sketch_uv_bbox(sk)
                        if box is not None:
                            u0, u1, v0, v1 = box
                            sign = _extrude_along_normal(
                                f.params.get('direction', '+Z'),
                                frame.normal)
                            w0, w1 = self._two_sided_w_span(
                                f.params, sign, depth)
                            for u in (u0, u1):
                                for v in (v0, v1):
                                    for w in (w0, w1):
                                        x, y, z = _frame_point(
                                            frame, u, v, w)
                                        xs.append(x)
                                        ys.append(y)
                                        zs.append(z)
                        continue
                plane_name = self._sketch_plane_of(part, sk) if sk else 'XY'
                if sk:
                    pxs, pys = self._profile_xy_lists(sk)
                    self._add_profile_xy(xs, ys, zs, plane_name, pxs, pys)
                if f.kind == 'extrude':
                    axis, lo, hi = self._extrude_axis_span(
                        part, f, sk, sk_ref, depth)
                    self._add_axis_span(xs, ys, zs, axis, lo, hi)
                    # Off-XY circle / ring / ellipse still take the
                    # Z-emitter (sdf_cylinder_z / sdf_ellipse_z) when
                    # a host rounding falls through. Union that box
                    # so the leaf covers the field, not only CAD.
                    if (plane_name != 'XY' and sk
                            and self._z_emitter_profile(sk)):
                        xs += pxs
                        ys += pys
                        self._add_axis_span(xs, ys, zs, 'z', lo, hi)
            elif f.kind == 'pattern_circular':
                # Copies of a seed around Z (or X/Y) sit outside the
                # seed's own AABB. Without this, a 4-vane hub or an
                # XZ pad ring clips the camera to the seed alone.
                feat_ref = f.params.get('feature')
                seed = next((sf for sf in part.features
                             if sf.name == feat_ref), None)
                if seed is None:
                    continue
                if seed.kind == 'loft':
                    from kenforma.ui.gl.loft_sdf import rotated_loft_aabb
                    box = rotated_loft_aabb(part, f, seed)
                    if box is not None:
                        (x0, y0, z0), (x1, y1, z1) = box
                        xs += [x0, x1]
                        ys += [y0, y1]
                        zs += [z0, z1]
                    continue
                sk_ref = (seed.params or {}).get('sketch')
                sk = sketch_map.get(sk_ref) if isinstance(sk_ref, str) else sk_ref
                if sk is None:
                    continue
                seed_name = (sk_ref if isinstance(sk_ref, str)
                             else getattr(sk, 'name', None))
                # Placed seed: the extrude branch already added the
                # eight frame corners. Copies are noticed, not drawn.
                if _sketch_placement(part, seed_name):
                    continue
                cxs, cys = self._profile_xy_lists(sk)
                if not cxs:
                    continue
                depth = float((seed.params or {}).get('depth_si') or 0.05)
                plane = self._sketch_plane_of(part, sk)
                if seed.kind == 'extrude':
                    throw_axis, a0, a1 = self._extrude_axis_span(
                        part, seed, sk, sk_ref, depth)
                else:
                    throw_axis, a0, a1 = 'z', 0.0, depth
                count = int(f.params.get('count') or 1)
                axis_name = self._pattern_axis_name(
                    f.params.get('axis'), f.params)
                from kenforma.geometry._propagation import circular_pattern_axis
                resolved = circular_pattern_axis(f.params)
                ox, oy, oz = (
                    resolved[0] if resolved is not None
                    else (0.0, 0.0, 0.0))
                axis_dir = resolved[1] if resolved is not None else None
                # Seed box in world (profile × throw), then rotate.
                corners = self._seed_world_corners(
                    plane, cxs, cys, throw_axis, a0, a1)
                step = (2.0 * math.pi / count) if count else 0.0
                for i in range(count):
                    ang = step * i
                    ca, sa = math.cos(ang), math.sin(ang)
                    for x, y, z in corners:
                        px, py, pz = x - ox, y - oy, z - oz
                        if axis_name == 'CUSTOM' and axis_dir is not None:
                            ux, uy, uz = axis_dir
                            mag = (ux * ux + uy * uy + uz * uz) ** 0.5
                            if mag < 1e-15:
                                ux, uy, uz = 0.0, 0.0, 1.0
                            else:
                                ux, uy, uz = ux / mag, uy / mag, uz / mag
                            dot = px * ux + py * uy + pz * uz
                            cx = uy * pz - uz * py
                            cy = uz * px - ux * pz
                            cz = ux * py - uy * px
                            xr = ox + px * ca + cx * sa + ux * dot * (1.0 - ca)
                            yr = oy + py * ca + cy * sa + uy * dot * (1.0 - ca)
                            zr = oz + pz * ca + cz * sa + uz * dot * (1.0 - ca)
                        elif axis_name == 'Y':
                            xr, yr, zr = (
                                ox + ca * px + sa * pz, y,
                                oz + -sa * px + ca * pz)
                        elif axis_name == 'X':
                            xr, yr, zr = (
                                x, oy + ca * py - sa * pz,
                                oz + sa * py + ca * pz)
                        else:
                            xr, yr, zr = (
                                ox + ca * px - sa * py,
                                oy + sa * px + ca * py, z)
                        xs.append(xr)
                        ys.append(yr)
                        zs.append(zr)
            elif f.kind == 'sweep':
                r = max(f.params.get('r_start', 0.05), f.params.get('r_end', 0.05))
                has_spine = bool((f.params or {}).get('spine'))
                seed = self._sweep_torus_seed(f, part, sketch_map) if has_spine else None
                pipe = None if seed is not None or not has_spine else (
                    self._sweep_pipe_seed(f, part, sketch_map))
                mixed = None if seed is not None or pipe is not None or not has_spine else (
                    self._sweep_mixed_seed(f, part, sketch_map))
                if seed is not None:
                    cx, cy, cz, R, rr, perm, *_ = seed
                    extent = R + rr
                    if perm == 'Z':
                        xs += [cx - extent, cx + extent]
                        ys += [cy - extent, cy + extent]
                        zs += [cz - rr, cz + rr]
                    elif perm == 'Y':
                        xs += [cx - extent, cx + extent]
                        ys += [cy - rr, cy + rr]
                        zs += [cz - extent, cz + extent]
                    else:
                        xs += [cx - rr, cx + rr]
                        ys += [cy - extent, cy + extent]
                        zs += [cz - extent, cz + extent]
                elif pipe is not None:
                    stations, radii = pipe
                    for (px, py, pz), rr in zip(stations, radii):
                        xs += [px - rr, px + rr]
                        ys += [py - rr, py + rr]
                        zs += [pz - rr, pz + rr]
                elif mixed is not None:
                    segments, seeds = mixed
                    for a, b, r1, r2 in segments:
                        rr = max(r1, r2)
                        for px, py, pz in (a, b):
                            xs += [px - rr, px + rr]
                            ys += [py - rr, py + rr]
                            zs += [pz - rr, pz + rr]
                    for tseed in seeds:
                        cx, cy, cz, R, rr, perm, *_ = tseed
                        extent = R + rr
                        if perm == 'Z':
                            xs += [cx - extent, cx + extent]
                            ys += [cy - extent, cy + extent]
                            zs += [cz - rr, cz + rr]
                        elif perm == 'Y':
                            xs += [cx - extent, cx + extent]
                            ys += [cy - rr, cy + rr]
                            zs += [cz - extent, cz + extent]
                        else:
                            xs += [cx - rr, cx + rr]
                            ys += [cy - extent, cy + extent]
                            zs += [cz - extent, cz + extent]
                else:
                    xs += [-r, r]; ys += [-r, r]
                    zs += [0.0, f.params.get('length_si', 0.05)]
                    spine_name = (f.params or {}).get('spine')
                    if spine_name:
                        sk = sketch_map.get(spine_name)
                        if sk is not None:
                            for pt in getattr(sk, '_points', {}).values():
                                xs.append(float(pt.x) + r)
                                xs.append(float(pt.x) - r)
                                ys.append(float(pt.y) + r)
                                ys.append(float(pt.y) - r)
                            zs += [-r, r]
            elif f.kind == 'loft':
                from kenforma.ui.gl.loft_sdf import (
                    MARCH_BAND_M, loft_world_corners,
                )
                corners, kappa = loft_world_corners(part, f)
                margin = kappa + MARCH_BAND_M
                for x, y, z in corners:
                    xs += [x - margin, x + margin]
                    ys += [y - margin, y + margin]
                    zs += [z - margin, z + margin]
            elif f.kind == 'revolve':
                sk_ref = f.params.get('sketch')
                sk = sketch_map.get(sk_ref) if isinstance(sk_ref, str) else sk_ref
                if sk:
                    for pl in getattr(sk, '_polylines', {}).values():
                        pts = pl.points_si
                        r = max(p[0] for p in pts)
                        xs += [-r, r]; ys += [-r, r]
                        zs += [min(p[1] for p in pts), max(p[1] for p in pts)]
                    for circ in getattr(sk, '_circles', {}).values():
                        rout = abs(float(circ.center.x)) + float(circ.radius)
                        z0 = float(circ.center.y)
                        r = float(circ.radius)
                        xs += [-rout, rout]; ys += [-rout, rout]
                        zs += [z0 - r, z0 + r]
            elif f.kind == 'import_step':
                from kenforma.geometry.step_import import imported_node_bbox_si
                box = imported_node_bbox_si(part, f)
                if box is not None:
                    (x0, y0, z0), (x1, y1, z1) = box
                    xs += [x0, x1]
                    ys += [y0, y1]
                    zs += [z0, z1]
            elif f.kind == 'import_iges':
                from kenforma.geometry.iges_import import (
                    imported_iges_node_bbox_si,
                )
                box = imported_iges_node_bbox_si(part, f)
                if box is not None:
                    (x0, y0, z0), (x1, y1, z1) = box
                    xs += [x0, x1]
                    ys += [y0, y1]
                    zs += [z0, z1]

        # A featureless Part, or a rebuild with no solid, draws
        # nothing (the empty field above). The ±0.05 floor below is
        # a 100 mm × 100 mm × 50 mm box, and it used to wrap that
        # empty part too — a phantom in the BVH and in Fit. A point
        # box lets the 5 mm world margin stay finite without
        # inventing a cube.
        #
        # The floor stays when the part has an active solid the
        # walker did not measure. That is the skipped-seed
        # population, which still emits
        # ``sdf_box(p, vec3(0.05, 0.05, 0.05))`` so the seed is
        # visible; the camera and the BVH have to enclose it.
        # Same predicate as the 1e9 branch in compile:
        # featureless, or no active solid.
        from kenforma.part.active import has_active_solid
        if not xs and not ys and not zs and (
                part_is_featureless(part) or not has_active_solid(part)):
            return (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        if not xs: xs = [-0.05, 0.05]
        if not ys: ys = [-0.05, 0.05]
        if not zs: zs = [0.0, 0.05]
        return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))

    @staticmethod
    def _world_aabb_from_extents(extents, transform):
        """World AABB of local extents under a 4x4, plus the 10% margin."""
        from kenforma.gpu.hybrid_bvh import _world_aabb_from_extents
        return _world_aabb_from_extents(extents, transform)

    @staticmethod
    def _world_aabb_bounds_from_extents(extents, transforms):
        """Vectorized :meth:`_world_aabb_from_extents` for one solid.

        ``transforms`` is ``(N, 4, 4)``. Returns ``(mins, maxs)`` each
        ``(N, 3)`` — same 8-corner transform and 10% world margin.
        """
        from kenforma.gpu.hybrid_bvh import _world_aabb_bounds_from_extents
        return _world_aabb_bounds_from_extents(extents, transforms)

    def _world_bboxes_for_instances(self, jobs):
        """World AABBs for ``(slot, part, transform)`` rows.

        One feature walk per distinct shape fingerprint (after
        collapsing ``id(part)``), then a numpy corner transform per
        shared solid. Same boxes as calling
        :meth:`_part_world_bbox` per row.
        """
        from kenforma.gpu.hybrid_bvh import _world_boxes_for_jobs
        return _world_boxes_for_jobs(jobs, self._part_local_extents)

    def _part_world_bbox(self, part, transform):
        """Estimate world-space AABB for a part given its 4x4 transform."""
        return self._world_aabb_from_extents(
            self._part_local_extents(part), transform)
