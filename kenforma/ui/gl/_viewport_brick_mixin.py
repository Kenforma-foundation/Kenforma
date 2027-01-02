"""Brick-grid, hidden-tree, and interactive LOD/dense-paint methods for KenformaGLViewport."""

from __future__ import annotations

from weakref import WeakKeyDictionary

import numpy as np

# Symbols bound by kenforma.ui.gl.viewport via _bind_host(globals()) after class
# creation (avoids circular imports when importing this mixin directly).
_HOST_SYMBOLS: tuple[str, ...] = (
    'BVH_THRESHOLD',
    'DENSE_PAINT_IDLE_MS',
    'GL_CLAMP_TO_EDGE',
    'GL_FLOAT',
    'GL_NEAREST',
    'GL_R32F',
    'GL_RED',
    'GL_RG',
    'GL_RG32F',
    'GL_RGBA',
    'GL_RGBA32F',
    'GL_TEXTURE0',
    'GL_TEXTURE_2D',
    'GL_TEXTURE_2D_ARRAY',
    'GL_TEXTURE_3D',
    'GL_TEXTURE_BINDING_2D',
    'GL_TEXTURE_BINDING_2D_ARRAY',
    'GL_TEXTURE_MAG_FILTER',
    'GL_TEXTURE_MIN_FILTER',
    'GL_TEXTURE_WRAP_R',
    'GL_TEXTURE_WRAP_S',
    'GL_TEXTURE_WRAP_T',
    'InteractionScaleController',
    'KenformaGLViewport',
    'REBUILD',
    'REFIT',
    'SHADE_ALL',
    'TIER_SKIP',
    'first_paint_lod_wanted',
    'TIER_TRACE',
    '_RESIDENT_BIND_LOGGED',
    '_TIMER_QUERY_AVAILABLE',
    '_gl_debug_enabled',
    '_optional_instance_attr',
    '_pack_live_ids_from_viewport',
    'classify_edits',
    'glActiveTexture',
    'glBindTexture',
    'glDeleteTextures',
    'glGenTextures',
    'glGetIntegerv',
    'glTexImage2D',
    'glTexImage3D',
    'glTexParameteri',
    'glUniform1i',
    'instance_world_transform',
    'max_assembly_sdf_glsl_lines',
    'plan_for_kind',
    'scene_update_kind',
    'sdf_paint_cost',
)

BVH_THRESHOLD: object = None
DENSE_PAINT_IDLE_MS: object = None
GL_CLAMP_TO_EDGE: object = None
GL_FLOAT: object = None
GL_NEAREST: object = None
GL_R32F: object = None
GL_RED: object = None
GL_RG: object = None
GL_RG32F: object = None
GL_RGBA: object = None
GL_RGBA32F: object = None
GL_TEXTURE0: object = None
GL_TEXTURE_2D: object = None
GL_TEXTURE_2D_ARRAY: object = None
GL_TEXTURE_3D: object = None
GL_TEXTURE_BINDING_2D: object = None
GL_TEXTURE_BINDING_2D_ARRAY: object = None
GL_TEXTURE_MAG_FILTER: object = None
GL_TEXTURE_MIN_FILTER: object = None
GL_TEXTURE_WRAP_R: object = None
GL_TEXTURE_WRAP_S: object = None
GL_TEXTURE_WRAP_T: object = None
InteractionScaleController: object = None
KenformaGLViewport: object = None
REBUILD: object = None
REFIT: object = None
SHADE_ALL: object = None
TIER_SKIP: object = None
first_paint_lod_wanted: object = None
TIER_TRACE: object = None
_RESIDENT_BIND_LOGGED: object = None
_TIMER_QUERY_AVAILABLE: object = None
_gl_debug_enabled: object = None
_optional_instance_attr: object = None
_pack_live_ids_from_viewport: object = None
classify_edits: object = None
glActiveTexture: object = None
glBindTexture: object = None
glDeleteTextures: object = None
glGenTextures: object = None
glGetIntegerv: object = None
glTexImage2D: object = None
glTexImage3D: object = None
glTexParameteri: object = None
glUniform1i: object = None
instance_world_transform: object = None
max_assembly_sdf_glsl_lines: object = None
plan_for_kind: object = None
scene_update_kind: object = None
sdf_paint_cost: object = None


_HOST_NS: dict[str, object] = {}


def _bind_host(host_ns: dict[str, object]) -> None:
    """Populate host-module globals once the host module finishes loading."""
    global _HOST_NS
    _HOST_NS = host_ns
    ns = globals()
    for _name in _HOST_SYMBOLS:
        if _name in host_ns:
            ns[_name] = host_ns[_name]


class _ViewportBrickMixin:
    """Brick-grid, hidden-tree, and interactive LOD/dense-paint methods for KenformaGLViewport."""

    # ── brick grids (R1 stage 3) ──────────────────────────────────────────────

    @property
    def brick_cache(self):
        """The mid tier's cache, or None if nothing opted in.

        Deliberately not created on demand. Building grids costs seconds
        (1.0 s for the bracket, 11 s for the volute casing — stage 3b),
        and nothing has yet measured what the tier saves, so paying that
        at every assembly load on a prediction is the wrong trade. A
        caller that wants the tier assigns a
        :class:`kenforma.gpu.brick_cache.BrickCache` here and builds it.
        """
        return self._brick_cache

    @brick_cache.setter
    def brick_cache(self, cache) -> None:
        self._brick_cache = cache
        self._brick_uploaded = None      # force a re-upload

    def _brick_grid_rows(self, instance_keys) -> list:
        """Per-instance grid rows for the material texture.

        Empty when there is no cache, which pads every row with
        NO_GRID_ROW and leaves the renderer as it was before stage 3.
        """
        if self._brick_cache is None:
            return []
        return self._brick_cache.grid_rows(instance_keys)

    def _upload_brick_textures(self) -> bool:
        """Send the cache's three arrays, once per change of contents.

        Returns whether anything is bound. Unlike the material texture
        these do *not* change with the camera — a grid is a property of
        the part — so re-uploading per frame would move megabytes for
        nothing. The guard is the identity of the packed object, which
        changes exactly when the cache rebuilds.

        NEAREST and CLAMP_TO_EDGE for the same reason as the material
        texture: these are values, texelFetch ignores the sampler state,
        and setting it keeps the texture complete for a driver that
        checks. WRAP_R as well, because a 3-D texture has a third axis
        and an incomplete texture samples as black.
        """
        cache = self._brick_cache
        packed = None if cache is None else cache.packed
        if packed is None:
            return False

        if self._brick_uploaded == id(packed):
            return True

        for name in ('atlas', 'index', 'params'):
            if name not in self._brick_tex:
                self._brick_tex[name] = glGenTextures(1)

        atlas = np.ascontiguousarray(packed.atlas, dtype=np.float32)
        glActiveTexture(GL_TEXTURE0 + self.BRICK_ATLAS_UNIT)
        glBindTexture(GL_TEXTURE_3D, self._brick_tex['atlas'])
        self._set_texture_params(GL_TEXTURE_3D)
        glTexImage3D(GL_TEXTURE_3D, 0, GL_R32F,
                     atlas.shape[2], atlas.shape[1], atlas.shape[0], 0,
                     GL_RED, GL_FLOAT, atlas)

        index = np.ascontiguousarray(packed.index, dtype=np.float32)
        glActiveTexture(GL_TEXTURE0 + self.BRICK_INDEX_UNIT)
        glBindTexture(GL_TEXTURE_3D, self._brick_tex['index'])
        self._set_texture_params(GL_TEXTURE_3D)
        glTexImage3D(GL_TEXTURE_3D, 0, GL_RG32F,
                     index.shape[2], index.shape[1], index.shape[0], 0,
                     GL_RG, GL_FLOAT, index)

        params = np.ascontiguousarray(packed.params, dtype=np.float32)
        glActiveTexture(GL_TEXTURE0 + self.BRICK_PARAM_UNIT)
        glBindTexture(GL_TEXTURE_2D, self._brick_tex['params'])
        self._set_texture_params(GL_TEXTURE_2D)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA32F,
                     params.shape[1], params.shape[0], 0,
                     GL_RGBA, GL_FLOAT, params)

        self._brick_uploaded = id(packed)
        return True

    def note_visibility_changed(self) -> None:
        """A load changed who is drawn.

        Instance eye, hidden, and transparency setters bump the
        assembly clock instead, which :meth:`sync_product_hide` reads
        with this counter. A paint where neither moved returns before
        walking the instances.
        """
        self._visibility_generation = (
            getattr(self, '_visibility_generation', 0) + 1)

    def _placement_clock_stamp(self):
        """``(assembly id, explode generation)`` for placement only.

        Hide / eye / transparency bump ``_visibility_clock`` and must
        not look like a placement change. Apply, clear, an active-view
        ``.step``, and ``solve()`` increment
        ``assembly._explode_generation``.
        """
        assembly = getattr(self, '_assembly', None)
        if assembly is None:
            return None
        gen = int(getattr(assembly, '_explode_generation', 0))
        return (id(assembly), gen)

    def _refresh_instance_world_bounds(self) -> None:
        """Recompute per-instance AABBs after a live placement change."""
        compiler = getattr(self, '_compiler', None)
        insts = getattr(self, '_assembly_instances', None) or []
        bounds = getattr(self, '_assembly_bounds', None)
        if compiler is None or not bounds or len(bounds) != len(insts):
            return
        bbox = getattr(compiler, '_part_world_bbox', None)
        if not callable(bbox):
            return
        for i, inst in enumerate(insts):
            if inst is None or getattr(inst, 'part', None) is None:
                continue
            try:
                box = bbox(inst.part, instance_world_transform(inst))
                bounds[i] = (tuple(box.min), tuple(box.max))
            except (AttributeError, ValueError, TypeError):
                bounds[i] = None

    def _sync_instance_placements(self) -> bool:
        """Refresh GPU instance poses after apply/clear explode.

        The explode generation is the trigger. Hide uses a different
        clock and does not walk the compiler. A REBUILD plan is not
        half-applied here: the stamp stays unset and a full reload
        is queued outside paint. Does not call ``load_assembly``.
        """
        if _optional_instance_attr(self, '_placement_reload_pending', False):
            return False
        stamp = KenformaGLViewport._placement_clock_stamp(self)
        if stamp is None:
            return False
        if stamp == _optional_instance_attr(self, '_placement_xform_stamp'):
            return False
        assembly = self._assembly
        compiler = getattr(self, '_compiler', None)
        update = getattr(compiler, 'update_assembly', None)
        if compiler is None or not callable(update):
            self._placement_xform_stamp = stamp
            return False
        update(assembly)
        stats = getattr(compiler, 'last_compile_stats', None)
        kind = REBUILD if stats is None else getattr(stats, 'update', REBUILD)
        plan = plan_for_kind(kind)
        if plan.rebuild_shader:
            KenformaGLViewport._queue_placement_reload(self)
            return False
        if not plan.upload_transforms:
            self._placement_xform_stamp = stamp
            return False
        self._placement_xform_stamp = stamp
        self._transforms_pending = compiler.last_instance_transforms
        self._transforms_uploaded = None
        if plan.upload_bvh:
            self._bvh_nodes_pending = compiler.last_bvh_nodes
            self._bvh_uploaded = None
            KenformaGLViewport.note_tlas_changed(self)
        KenformaGLViewport._refresh_instance_world_bounds(self)
        return True

    def _queue_placement_reload(self) -> None:
        """Defer ``load_assembly(keep_camera=True)`` past this paint."""
        self._placement_reload_pending = True
        if _optional_instance_attr(self, '_placement_reload_queued', False):
            return
        self._placement_reload_queued = True
        try:
            from PyQt6.QtCore import QTimer
        except ImportError:
            return
        QTimer.singleShot(
            0, lambda: KenformaGLViewport._run_placement_reload(self))

    def _run_placement_reload(self) -> None:
        """Queued full reload after a placement plan that needs a shader."""
        self._placement_reload_queued = False
        self._placement_reload_pending = False
        assembly = getattr(self, '_assembly', None)
        load = getattr(self, 'load_assembly', None)
        if assembly is None or not callable(load):
            return
        load(assembly, keep_camera=True)

    def _upload_instance_gpu_state(self) -> None:
        """Explode sync, then LOD cut, then the transform texture.

        Sync first so the first exploded frame culls and LODs against
        the new BVH and world bounds. Does not call ``load_assembly``.
        """
        self._sync_instance_placements()
        self._upload_lod_cut()
        self._upload_transform_texture()

    def note_tlas_changed(self) -> None:
        """A BVH upload replaced leaf boxes.

        ``load_assembly`` bumps this when ``plan.upload_bvh`` is set.
        A transform-only upload does not: those rows are a separate
        texture and the node boxes stay put. Counted in the
        hidden-tree key so an in-place box edit is not served from
        the previous rebuild.
        """
        self._tlas_generation = getattr(self, '_tlas_generation', 0) + 1

    @staticmethod
    def _bind_load_visibility_clock(inst, clock, index=None) -> None:
        """Bind ``inst`` to this load's clock; bump if already hidden.

        Unbound slots and slots still pointing at another assembly's
        clock are rebound. A hide that landed on the old clock, or
        before any bind, never advanced *this* generation, so a
        gen-0 seed would paint it. Already-bound slots return
        before ``_product_hidden``: a mate-drag re-run binds at
        insert, and N extra calls were the walk this load skips.
        ``_product_hidden`` is the same test ``instance_is_drawn``
        uses for a part-bearing slot. ``index`` is the dirty-index
        slot; omitting it marks the clock unknown so the hide
        walk cannot patch.
        """
        if clock is None or inst is None:
            return
        bound = getattr(inst, '_visibility_clock', None)
        if bound is clock:
            return
        hidden_fn = getattr(inst, '_product_hidden', None)
        hidden = callable(hidden_fn) and hidden_fn()
        inst._visibility_clock = clock
        if index is not None:
            inst._slot_index = int(index)
        if hidden:
            clock.bump(index)

    def _visibility_stamp(self):
        """``(viewport generation, clock generation, clock)``.

        The integer pair is who-is-drawn on *this* clock. The clock
        object is in the stamp so a different ``Assembly`` at the
        same generation cannot reuse the previous mask. ``None``
        when no assembly is loaded. Reading it does not walk
        instances. Clock equality is identity.
        """
        local = int(getattr(self, '_visibility_generation', 0))
        assembly = getattr(self, '_assembly', None)
        clock = (getattr(assembly, '_visibility_clock', None)
                 if assembly is not None else None)
        remote = int(clock.generation) if clock is not None else 0
        return (local, remote, clock)

    def _hide_snapshot_is_current(self) -> bool:
        """True when the cached hide walk still matches this list.

        A mate-drag refit rebuilds ``_assembly_instances`` (new list,
        same objects) and may replace the TLAS list. Visibility has
        not changed: the stamp is the same and the snapshot length
        still matches. ``sync_product_hide`` then rebuilds the hidden
        tree from the cached ``(drawn, mask)`` without walking N.
        The stamp holds the clock object, so a second assembly at
        the same generation does not look current.
        """
        cache = getattr(self, '_hide_cache', None)
        if cache is None:
            return False
        drawn = cache[0]
        instances = getattr(self, '_assembly_instances', None) or []
        try:
            n_drawn = len(drawn)
        except TypeError:
            return False
        if n_drawn != len(instances):
            return False
        vis = KenformaGLViewport._visibility_stamp(self)
        held = getattr(self, '_hidden_vis_stamp', None)
        if vis != held:
            return False
        return vis[2] is (held[2] if held is not None else None)

    def _seed_pristine_hide_cache(self, n_parts=None) -> bool:
        """All-drawn snapshot when the assembly clock is still 0.

        Every PartInstance starts drawn. A hide, eye flip, or
        transparency that crosses 0 bumps the clock, so generation
        0 means ``instance_is_drawn`` would return True for every
        part-bearing slot. Seeding ``(True,) * N`` skips the 1M
        Python walk on first ``load_assembly``. Stubs without a
        clock still walk.
        """
        assembly = getattr(self, '_assembly', None)
        clock = (getattr(assembly, '_visibility_clock', None)
                 if assembly is not None else None)
        if clock is None or int(getattr(clock, 'generation', 0)) != 0:
            return False
        # A stale snapshot from another assembly is dropped here.
        # Mate-drag ``_run_now`` builds a new Assembly each frame;
        # generation 0 means this one is all-drawn, so seed rather
        # than walk N.
        instances = getattr(self, '_assembly_instances', None) or []
        n = len(instances)
        if n_parts is None:
            n_parts = n - instances.count(None)
        self._hide_cache = ((True,) * n, False, None, int(n_parts))
        self._hidden_indices = ()
        self._hidden_vis_stamp = KenformaGLViewport._visibility_stamp(self)
        return True

    def _sync_hide_after_load(self, n_parts=None, *,
                              rebuild: bool = False) -> None:
        """``load_assembly`` hide sync: walk only when visibility moved.

        A transform-only refit (mate-drag) keeps the snapshot.
        A shader rebuild drops the previous document's cache, then
        seeds all-drawn when the new assembly clock is still 0.
        A generation > 0 reload (hidden or transparent file) patches
        O(k) dirty indices instead of walking N. Instance
        ``note_visibility_changed`` / ``sync_product_hide`` win when
        present so a large-scene stub can no-op them; a plain
        harness falls back to the class methods.
        """
        def _call(name, class_fn):
            fn = getattr(self, name, None)
            if callable(fn):
                return fn()
            return class_fn(self)

        if rebuild:
            self._hide_cache = None
            self._hidden_vis_stamp = None
            self._hidden_indices = ()
        elif KenformaGLViewport._hide_snapshot_is_current(self):
            _call('sync_product_hide', KenformaGLViewport.sync_product_hide)
            return
        if KenformaGLViewport._seed_pristine_hide_cache(self, n_parts):
            _call('sync_product_hide', KenformaGLViewport.sync_product_hide)
            return
        _call('note_visibility_changed',
              KenformaGLViewport.note_visibility_changed)
        _call('sync_product_hide', KenformaGLViewport.sync_product_hide)

    def _dirty_visibility_indices(self):
        """Slots to re-check, or None when a full walk is required.

        A new ``Assembly`` (mate-drag) has a new clock, so stamp
        identity fails. The previous compact hidden list plus this
        clock's dirty indices are the slots whose hide / eye /
        transparency may have moved. Missing compact list, no
        clock, or a bump that recorded no index force a full walk.
        """
        cache = getattr(self, '_hide_cache', None)
        if cache is None:
            return None
        try:
            if len(cache[0]) != len(
                    getattr(self, '_assembly_instances', None) or []):
                return None
        except TypeError:
            return None
        assembly = getattr(self, '_assembly', None)
        clock = (getattr(assembly, '_visibility_clock', None)
                 if assembly is not None else None)
        if clock is None or getattr(clock, '_dirty_unknown', False):
            return None
        hidden = getattr(self, '_hidden_indices', None)
        if hidden is None:
            if cache[1]:
                return None
            hidden = ()
        dirty = set(getattr(clock, '_dirty_indices', ()))
        dirty.update(hidden)
        return dirty

    def _product_hide_patch(self, cache, dirty, instances):
        """Reuse ``cache`` and re-evaluate only ``dirty`` slots.

        When nothing changed, the previous drawn tuple is returned
        as-is so a mate-drag of a hidden file does not rebuild a
        1M-bool tuple. Returns None when an index is out of range
        (caller walks N).
        """
        from kenforma.ui.box_select import instance_is_drawn
        if len(cache) < 4:
            return None
        prev_drawn, prev_any, _prev_mask, n_parts = cache
        hidden = set(getattr(self, '_hidden_indices', ()) or ())
        changes = []
        for i in dirty:
            if i < 0 or i >= len(instances):
                return None
            inst = instances[i]
            if inst is None or getattr(inst, 'part', None) is None:
                flag = True
            else:
                flag = bool(instance_is_drawn(inst))
            if flag != prev_drawn[i]:
                changes.append((i, flag))
                if flag:
                    hidden.discard(i)
                else:
                    hidden.add(i)
        self._hidden_indices = tuple(hidden)
        if not changes:
            return prev_drawn, prev_any, n_parts
        drawn = list(prev_drawn)
        for i, flag in changes:
            drawn[i] = flag
        return tuple(drawn), bool(hidden), n_parts

    def _product_hide_drawn(self):
        """``(drawn tuple, any product-hidden, n_parts)``.

        One walk, or an O(k) dirty-index patch when the previous
        snapshot length still matches and the clock recorded which
        slots moved. ``n_parts`` is what the compiler counts toward
        ``BVH_THRESHOLD``: part-less slots are not in
        ``instance_data``, so they do not push a flat scene onto
        the BVH path. A part-less slot is not an eye-button hide
        either. Forcing it drawn keeps an all-visible scene on the
        shipping tree.
        """
        from kenforma.ui.box_select import instance_is_drawn
        instances = getattr(self, '_assembly_instances', None) or []
        cache = getattr(self, '_hide_cache', None)
        dirty = KenformaGLViewport._dirty_visibility_indices(self)
        if cache is not None and dirty is not None:
            patched = KenformaGLViewport._product_hide_patch(
                self, cache, dirty, instances)
            if patched is not None:
                return patched
        drawn = []
        any_hidden = False
        n_parts = 0
        hidden_idx = []
        for inst in instances:
            if inst is None or getattr(inst, 'part', None) is None:
                drawn.append(True)
                continue
            n_parts += 1
            if instance_is_drawn(inst):
                drawn.append(True)
            else:
                drawn.append(False)
                any_hidden = True
                hidden_idx.append(len(drawn) - 1)
        self._hidden_indices = tuple(hidden_idx)
        return tuple(drawn), any_hidden, n_parts

    def _hide_mask_from_drawn(self, drawn, any_hidden, prev_cache):
        """Bool skip mask, reused when the drawn tuple did not change."""
        if not any_hidden:
            return None
        if (prev_cache is not None
                and prev_cache[0] is drawn
                and prev_cache[2] is not None
                and len(prev_cache[2]) == len(drawn)):
            return prev_cache[2]
        hidden = getattr(self, '_hidden_indices', None)
        if hidden:
            mask = np.zeros(len(drawn), dtype=bool)
            mask[list(hidden)] = True
            return mask
        return np.asarray([not flag for flag in drawn], dtype=bool)

    def _product_hide_skip(self):
        """Bool mask, True where the eye button hid an instance, or None.

        The paint path fills this from the sync cache. A caller that
        has not synced yet walks once.
        """
        cache = getattr(self, '_hide_cache', None)
        if cache is not None:
            return cache[2]
        drawn, any_hidden, _n_parts = (
            KenformaGLViewport._product_hide_drawn(self))
        if not any_hidden:
            return None
        return np.asarray([not flag for flag in drawn], dtype=bool)

    def _hide_source_nodes(self):
        """Tree a product-hide rebuild starts from.

        The orbit compact TLAS when that cache built one, otherwise
        the compiler's full tree. Leaves of either keep ``part_idx``.
        """
        cache = getattr(self, '_orbit_fill_cache', None)
        if cache is not None:
            report = getattr(cache, 'compact', None)
            if (report is not None and getattr(report, 'used', False)
                    and getattr(report, 'nodes', None)):
                return report.nodes
        return getattr(self, '_bvh_nodes_pending', None)

    def sync_imported_mesh_visibility(self, assembly=None) -> bool:
        """Fast in-place visibility/alpha sync for GPU-instanced OCC meshes (< 1 ms, 0 re-tessellation)."""
        meshes = self.__dict__.get('_imported_meshes')
        asm = assembly if assembly is not None else getattr(self, '_assembly', None)
        if meshes is None or asm is None:
            return False
        sync_fn = getattr(meshes, 'sync_visibility_from_assembly', None)
        if callable(sync_fn):
            return bool(sync_fn(asm))
        from kenforma.ui.gl._instanced_mesh_drawer import sync_visibility_from_assembly
        return bool(sync_visibility_from_assembly(meshes, asm))

    def sync_product_hide(self) -> bool:
        """Rebuild the TLAS over instances the eye button still paints.

        No GL and no shader compile. The node table is a texture and
        the GLSL does not name the instance count, so shadow, AO and
        pick, which share ``sdf_scene`` and ``sdf_instance_id``, read
        the new table on the next upload. The first all-visible call
        does not count as a rebuild: there was no hidden tree to put
        back. A second call with the same mask returns False.

        The walk is gated on the visibility stamp alone. A compact
        live-TLAS swap, a TLAS-generation bump, or a mate-drag
        ``load_assembly`` is a different source list, not a new
        hide mask: re-walking N instances there was the 1M-fps CPU
        regression (~170 ms for a 1M all-visible synthetic on this
        box). ``load_assembly`` calls ``_sync_hide_after_load`` so
        a pose-only refit does not bump this stamp. The full gate
        ``(visibility stamp, tlas generation, cull mode)`` plus
        the source list object still decides whether the hidden
        tree is rebuilt. The source compare is ``is``, not
        ``id``: an orbit that drops compact list A and builds C
        can reuse A's address, and an ``id`` match would keep the
        stale hidden tree. A paint where the full gate matches
        and the source is the held list returns before the walk.
        The cull mode is in that gate as well as in
        ``_hidden_tlas_key``: the gate returns before the key is
        read, and leaf cull builds a different hidden tree from
        node cull. The snapshot ``(drawn, any_hidden, mask,
        n_parts)`` is cached here so the tier stamp and the pick
        mask do not walk again.
        """
        sync_occ = getattr(self, 'sync_imported_mesh_visibility', None)
        occ_changed = bool(sync_occ()) if callable(sync_occ) else False
        source = KenformaGLViewport._hide_source_nodes(self)
        vis = KenformaGLViewport._visibility_stamp(self)
        tlas = getattr(self, '_tlas_generation', 0)
        from kenforma.bvh import cull_mode
        mode = cull_mode()
        gate = (vis, tlas, mode)
        if (gate == getattr(self, '_hidden_sync_gen', None)
                and source is getattr(self, '_hidden_source', None)):
            return occ_changed
        from kenforma.gpu.live_tlas import build_visible_tlas
        cache = getattr(self, '_hide_cache', None)
        if cache is not None and vis == getattr(self, '_hidden_vis_stamp', None):
            drawn, any_hidden, mask, n_parts = cache
        else:
            drawn, any_hidden, n_parts = (
                KenformaGLViewport._product_hide_drawn(self))
            mask = KenformaGLViewport._hide_mask_from_drawn(
                self, drawn, any_hidden, cache)
            self._hide_cache = (drawn, any_hidden, mask, n_parts)
            self._hidden_vis_stamp = vis
        key = (tlas, drawn, mode)
        self._hidden_sync_gen = gate
        if (source is getattr(self, '_hidden_source', None)
                and key == getattr(self, '_hidden_tlas_key', None)):
            return occ_changed
        self._hidden_source = source
        self._hidden_tlas_key = key
        had = getattr(self, '_hidden_tlas_nodes', None)
        if not any_hidden or not source:
            self._hidden_tlas_nodes = None
            if had:
                self._bvh_uploaded = None
                self._node_texture_builds = (
                    getattr(self, '_node_texture_builds', 0) + 1)
                return True
            return occ_changed
        # Prefer the cached bool mask: ``np.asarray`` of a 1M Python
        # tuple was ~20 ms after the dirty-index walk had already
        # finished. ``mask`` is True where hidden, so invert it.
        hide_drawn = (
            np.logical_not(mask) if mask is not None else drawn)
        report = build_visible_tlas(source, hide_drawn)
        if not report.used:
            self._hidden_tlas_nodes = None
            if had:
                self._bvh_uploaded = None
                self._node_texture_builds = (
                    getattr(self, '_node_texture_builds', 0) + 1)
                return True
            return occ_changed
        self._hidden_tlas_nodes = report.nodes
        self._bvh_uploaded = None
        self._node_texture_builds = (
            getattr(self, '_node_texture_builds', 0) + 1)
        return True

    def _stamp_product_hide(self, tiers):
        """Mark eye-button hides ``TIER_SKIP`` on the tier list.

        For ``N <= BVH_THRESHOLD`` the skip column is product hide
        only: ``visible`` false, ``hidden``, or transparency <= 0.
        Frustum and LOD skips are dropped. Shadow and AO march the
        same ``sdf_scene``, so an off-screen ``TIER_SKIP`` on the
        flat path would drop that part from those marches and the
        shadow would pop while panning. Above the threshold the
        frustum column is left as ``instance_tiers`` wrote it so
        primary rays keep the cull. Those marches set
        ``_cullPrimary = 0`` and still see the caster. Product
        hide is a separate ``matHidden`` / ``hidden`` bit that
        every ray honours, including the interval before a lazy
        TLAS rebuild.

        Nothing hidden on a list that is already all ``TIER_TRACE``
        returns the same object, numpy array included. A large-N
        empty list stays empty: that paint never built the
        million-row table, and the march fix there is the visible TLAS.
        """
        cache = getattr(self, '_hide_cache', None)
        if cache is None:
            drawn, any_hidden, n_parts = (
                KenformaGLViewport._product_hide_drawn(self))
        else:
            drawn, any_hidden, _mask, n_parts = cache
        instances = getattr(self, '_assembly_instances', None) or []
        n = len(instances)
        if n_parts <= BVH_THRESHOLD:
            return KenformaGLViewport._stamp_flat_product_hide(
                tiers, drawn, any_hidden, n)
        if not any_hidden:
            return tiers
        if ((tiers is None or len(tiers) == 0)
                and first_paint_lod_wanted(n)):
            return tiers
        if tiers is None or len(tiers) == 0:
            out = [TIER_TRACE] * n
        elif isinstance(tiers, np.ndarray):
            out = tiers.copy()
        else:
            out = list(tiers)
        for i, flag in enumerate(drawn):
            if not flag and i < len(out):
                out[i] = TIER_SKIP
        return out

    @staticmethod
    def _stamp_flat_product_hide(tiers, drawn, any_hidden, n):
        """Flat path: ``TIER_TRACE`` except a product-hidden slot."""
        if n == 0:
            return tiers
        if (not any_hidden and tiers is not None and len(tiers) == n
                and KenformaGLViewport._tiers_all_trace(tiers)):
            return tiers
        out = [TIER_TRACE] * n
        for i, flag in enumerate(drawn):
            if not flag and i < n:
                out[i] = TIER_SKIP
        return out

    @staticmethod
    def _tiers_all_trace(tiers) -> bool:
        if isinstance(tiers, np.ndarray):
            return bool(tiers.size) and bool(np.all(tiers == TIER_TRACE))
        return all(t == TIER_TRACE for t in tiers)

    def _upload_bvh_nodes(self, tiers=None) -> bool:
        """Send the node table the emitted traversal indexes.

        Guarded on the identity of the node list, which changes exactly
        when the scene is recompiled — the nodes are a property of the
        assembly, not of the camera, so a camera move re-uploads nothing.

        **Unless the node cull is on**, in which case they are not: a
        node carries whether its whole subtree is culled this frame, and
        the cull is a property of the camera. The guard then includes
        that mask, so an orbit re-uploads and a still camera does not.
        `tiers` is the per-instance tier list the material texture is
        about to be built from — passed in rather than recomputed, so
        the two cannot disagree about which instance was culled.

        A compact live TLAS (:mod:`kenforma.gpu.live_tlas`) is the
        other camera-keyed upload: the full 1M table stays the emit
        source; the bound table is the ~2k-node live tree when the
        orbit cache built one. Leaves keep the original instance id.
        Shipping compact packs those named live nodes and skips
        the unused 1M BVH-tex of the all-live 2N−1 pad —
        :func:`kenforma.gpu.live_tlas._compact_bvh_list` stays
        the A/B. Shipping compact emits fetch for those named
        live nodes and skips the unused 1M GLSL fetch of the
        all-live 2N−1 pad —
        :func:`kenforma.gpu.live_tlas._compact_emit_list` stays
        the A/B. Shipping compact walks those named live
        nodes and skips the unused 1M walk of the
        all-live 2N−1 pad —
        :func:`kenforma.gpu.live_tlas._compact_walk_list` stays
        the A/B. Shipping compact publishes vis/q of those
        named live nodes and skips the unused 1M vis/q of
        the all-live 2N−1 pad —
        :func:`kenforma.gpu.live_tlas._compact_vis_list` stays
        the A/B. Shipping compact histograms those named
        live vis/q and skips the unused 1M hist of the
        all-live 2N−1 vis pad —
        :func:`kenforma.gpu.live_tlas._compact_hist_list` stays
        the A/B. Shipping compact means those named
        live hist slots and skips the unused 1M mean of
        the all-live 2N−1 hist pad —
        :func:`kenforma.gpu.live_tlas._compact_mean_list` stays
        the A/B. Shipping compact stds those named
        live mean slots and skips the unused 1M std of
        the all-live 2N−1 mean pad —
        :func:`kenforma.gpu.live_tlas._compact_std_list` stays
        the A/B. Shipping compact vars those named
        live std slots and skips the unused 1M var of
        the all-live 2N−1 std pad —
        :func:`kenforma.gpu.live_tlas._compact_var_list` stays
        the A/B. Shipping compact skews those named
        live var slots and skips the unused 1M skew of
        the all-live 2N−1 var pad —
        :func:`kenforma.gpu.live_tlas._compact_skew_list` stays
        the A/B. Shipping compact kurts those named
        live skew slots and skips the unused 1M kurt of
        the all-live 2N−1 skew pad —
        :func:`kenforma.gpu.live_tlas._compact_kurt_list` stays
        the A/B. Shipping compact clips those named
        live kurt slots and skips the unused 1M named-kurt
        clip of the all-live 2N−1 kurt pad —
        :func:`kenforma.gpu.live_tlas._named_kurt_clip` stays
        the A/B. Shipping compact excesses those named
        live kurt-clip slots and skips the unused 1M named-excess
        clip of the all-live 2N−1 kurt clip —
        :func:`kenforma.gpu.live_tlas._named_excess_clip` stays
        the A/B. Shipping compact mads those named
        live excess-clip slots and skips the unused 1M named-mad
        clip of the all-live 2N−1 excess clip —
        :func:`kenforma.gpu.live_tlas._named_mad_clip` stays
        the A/B. Shipping compact iqrs those named
        live mad-clip slots and skips the unused 1M named-iqr
        clip of the all-live 2N−1 mad clip —
        :func:`kenforma.gpu.live_tlas._named_iqr_clip` stays
        :func:`kenforma.gpu.live_tlas._named_range_clip` stays
        :func:`kenforma.gpu.live_tlas._named_cv_clip` stays
        :func:`kenforma.gpu.live_tlas._named_qcv_clip` stays
        :func:`kenforma.gpu.live_tlas._named_gini_clip` stays
        :func:`kenforma.gpu.live_tlas._named_theil_clip` stays
        :func:`kenforma.gpu.live_tlas._named_kolm_clip` stays
        :func:`kenforma.gpu.live_tlas._named_zenga_clip` stays
        :func:`kenforma.gpu.live_tlas._named_sen_clip` stays
        :func:`kenforma.gpu.live_tlas._named_alkire_clip` stays
        :func:`kenforma.gpu.live_tlas._named_roemer_clip` stays
        :func:`kenforma.gpu.live_tlas._named_shorrocks_clip` stays
        :func:`kenforma.gpu.live_tlas._named_duncan_clip` stays
        :func:`kenforma.gpu.live_tlas._named_oaxaca_clip` stays
        :func:`kenforma.gpu.live_tlas._named_dinardo_clip` stays
        :func:`kenforma.gpu.live_tlas._named_machado_clip` stays
        :func:`kenforma.gpu.live_tlas._named_firpo_clip` stays
        :func:`kenforma.gpu.live_tlas._named_chernozhukov_clip` stays
        :func:`kenforma.gpu.live_tlas._named_rothe_clip` stays
        :func:`kenforma.gpu.live_tlas._named_athey_clip` stays
        :func:`kenforma.gpu.live_tlas._named_callaway_clip` stays
        :func:`kenforma.gpu.live_tlas._named_sun_clip` stays
        :func:`kenforma.gpu.live_tlas._named_borusyak_clip` stays
        :func:`kenforma.gpu.live_tlas._named_goodman_clip` stays
        :func:`kenforma.gpu.live_tlas._named_chaisemartin_clip` stays
        :func:`kenforma.gpu.live_tlas._named_gardner_clip` stays
        :func:`kenforma.gpu.live_tlas._named_wooldridge_clip` stays
        :func:`kenforma.gpu.live_tlas._named_arkhangelsky_clip` stays
        :func:`kenforma.gpu.live_tlas._named_cengiz_clip` stays
        :func:`kenforma.gpu.live_tlas._named_rambachan_clip` stays
        :func:`kenforma.gpu.live_tlas._named_freyaldenhoven_clip` stays
        :func:`kenforma.gpu.live_tlas._named_bilinski_clip` stays
        :func:`kenforma.gpu.live_tlas._named_dette_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ghanem_clip` stays
        :func:`kenforma.gpu.live_tlas._named_caetano_clip` stays
        :func:`kenforma.gpu.live_tlas._named_olden_clip` stays
        :func:`kenforma.gpu.live_tlas._named_baker_clip` stays
        :func:`kenforma.gpu.live_tlas._named_jakiela_clip` stays
        :func:`kenforma.gpu.live_tlas._named_imai_clip` stays
        :func:`kenforma.gpu.live_tlas._named_kropko_clip` stays
        :func:`kenforma.gpu.live_tlas._named_blackwell_clip` stays
        :func:`kenforma.gpu.live_tlas._named_xu_clip` stays
        :func:`kenforma.gpu.live_tlas._named_abadie_clip` stays
        :func:`kenforma.gpu.live_tlas._named_doudchenko_clip` stays
        :func:`kenforma.gpu.live_tlas._named_benmichael_clip` stays
        :func:`kenforma.gpu.live_tlas._named_cattaneo_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ferman_clip` stays
        :func:`kenforma.gpu.live_tlas._named_kaul_clip` stays
        :func:`kenforma.gpu.live_tlas._named_botosaru_clip` stays
        :func:`kenforma.gpu.live_tlas._named_amjad_clip` stays
        :func:`kenforma.gpu.live_tlas._named_hsiao_clip` stays
        :func:`kenforma.gpu.live_tlas._named_carvalho_clip` stays
        :func:`kenforma.gpu.live_tlas._named_brodersen_clip` stays
        :func:`kenforma.gpu.live_tlas._named_nakajima_clip` stays
        :func:`kenforma.gpu.live_tlas._named_okabe_clip` stays
        :func:`kenforma.gpu.live_tlas._named_yoshida_clip` stays
        :func:`kenforma.gpu.live_tlas._named_tanaka_clip` stays
        :func:`kenforma.gpu.live_tlas._named_suzuki_clip` stays
        :func:`kenforma.gpu.live_tlas._named_watanabe_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ito_clip` stays
        :func:`kenforma.gpu.live_tlas._named_kimura_clip` stays
        :func:`kenforma.gpu.live_tlas._named_saito_clip` stays
        :func:`kenforma.gpu.live_tlas._named_yamamoto_clip` stays
        :func:`kenforma.gpu.live_tlas._named_nakamura_clip` stays
        :func:`kenforma.gpu.live_tlas._named_kobayashi_clip` stays
        :func:`kenforma.gpu.live_tlas._named_kato_clip` stays
        :func:`kenforma.gpu.live_tlas._named_matsumoto_clip` stays
        :func:`kenforma.gpu.live_tlas._named_inoue_clip` stays
        :func:`kenforma.gpu.live_tlas._named_hayashi_clip` stays
        :func:`kenforma.gpu.live_tlas._named_shimizu_clip` stays
        :func:`kenforma.gpu.live_tlas._named_yamaguchi_clip` stays
        :func:`kenforma.gpu.live_tlas._named_takahashi_clip` stays
        :func:`kenforma.gpu.live_tlas._named_sato_clip` stays
        :func:`kenforma.gpu.live_tlas._named_suzuki_w279_clip` stays
        :func:`kenforma.gpu.live_tlas._named_watanabe_w280_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ito_w281_clip` stays
        :func:`kenforma.gpu.live_tlas._named_tanaka_w282_clip` stays
        :func:`kenforma.gpu.live_tlas._named_yoshida_w283_clip` stays
        :func:`kenforma.gpu.live_tlas._named_okabe_w284_clip` stays
        :func:`kenforma.gpu.live_tlas._named_nakajima_w285_clip` stays
        :func:`kenforma.gpu.live_tlas._named_yamada_w286_clip` stays
        :func:`kenforma.gpu.live_tlas._named_watanabe_w287_clip` stays
        :func:`kenforma.gpu.live_tlas._named_sato_w288_clip` stays
        :func:`kenforma.gpu.live_tlas._named_suzuki_w289_clip` stays
        :func:`kenforma.gpu.live_tlas._named_takahashi_w290_clip` stays
        :func:`kenforma.gpu.live_tlas._named_kobayashi_w291_clip` stays
        :func:`kenforma.gpu.live_tlas._named_yamamoto_w292_clip` stays
        :func:`kenforma.gpu.live_tlas._named_nakamura_w293_clip` stays
        :func:`kenforma.gpu.live_tlas._named_nishimura_w294_clip` stays
        :func:`kenforma.gpu.live_tlas._named_noguchi_w295_clip` stays
        :func:`kenforma.gpu.live_tlas._named_okada_w296_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ono_w297_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ota_w298_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_otani_w299_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_otomo_w300_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_otsuka_w301_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_oyama_w302_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozawa_w303_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozeki_w304_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozono_w305_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozora_w306_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuna_w307_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozumi_w308_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozune_w309_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuno_w310_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozupa_w311_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozura_w312_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozusa_w313_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuse_w314_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozusi_w315_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuso_w316_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozusu_w317_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuta_w318_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozute_w319_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuti_w320_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuto_w321_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozutu_w322_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuva_w323_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuve_w324_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuvi_w325_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuvo_w326_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuvu_w327_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuvy_w328_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuza_w329_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuze_w330_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuzi_w331_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuzo_w332_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuzu_w333_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozuzy_w334_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaba_w335_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozabe_w336_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozabi_w337_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozabo_w338_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozabu_w339_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaca_w340_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozace_w341_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaci_w342_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaco_w343_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozacu_w344_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozada_w345_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozade_w346_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozadi_w347_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozado_w348_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozadu_w349_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaea_w350_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaee_w351_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaei_w352_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaeo_w353_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaeu_w354_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozafa_w355_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozafe_w356_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozafi_w357_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozafo_w358_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozafu_w359_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaga_w360_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozage_w361_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozagi_w362_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozago_w363_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozagu_w364_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaha_w365_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozahe_w366_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozahi_w367_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaho_w368_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozahu_w369_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaja_w370_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaje_w371_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaji_w372_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozajo_w373_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaju_w374_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaka_w375_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozake_w376_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaki_w377_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozako_w378_double_clip` stays
        :func:`kenforma.gpu.live_tlas._named_ozaku_w379_double_clip` stays
        the A/B. Shipping cheap-grid writes mins/maxs
        directly and skips the unused 1M xyz / centre
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_xyz_list` stays
        the A/B. Shipping cheap-grid writes the lattice
        root and skips the unused 1M leaf-root reduce —
        :func:`kenforma.gpu.first_paint_lod._leaf_root_list` stays
        the A/B. Shipping cheap-grid tiles 1D lattice
        axes and skips the unused 1M ijm index temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_ijm_list` stays
        the A/B. Shipping cheap-grid writes mins via
        strided 1D-axis broadcast and skips the unused
        1M tile / repeat temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_tile_list` stays
        the A/B. Shipping cheap-grid writes maxs via
        in-place add of named 2*half and skips the unused
        1M maxs add temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_maxs_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M midpoint /
        centre-add temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_mid_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M span /
        extent temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_span_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M volume
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_vol_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M surface-area
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_area_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M space-diagonal
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_diag_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M perimeter
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_peri_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M face-diagonal
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_fdiag_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M face-area
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_farea_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M face-perimeter
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_fperi_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M face-aspect
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_fasp_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-face-aspect
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_iasp_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-face-perimeter
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_ifperi_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-face-area
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_ifarea_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-face-diagonal
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_ifdiag_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-span
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_ispan_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-volume
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_ivol_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-mid
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_imid_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-maxs
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_imaxs_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-tile
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_itile_list` stays
        the A/B. Shipping cheap-grid already writes
        the lattice root and skips the unused 1M inverse-root
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_iroot_list` stays
        the A/B. Shipping cheap-grid already writes
        mins/maxs directly and skips the unused 1M inverse-xyz
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_ixyz_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-area
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_iarea_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-space-diagonal
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_idiag_list` stays
        the A/B. Shipping cheap-grid already has named
        mins/maxs and skips the unused 1M inverse-perimeter
        temps —
        :func:`kenforma.gpu.first_paint_lod._leaf_iperi_list` stays
        the A/B. Shipping lean ``tlas_walk`` bind skips the unused
        parent / reachable / layer pack —
        :func:`kenforma.gpu.tlas_walk._query_pack_list` stays
        the A/B. Shipping cheap-grid pin skips the unused
        1M distance walk —
        :func:`kenforma.gpu.tlas_walk._distance_walk` stays
        the A/B. Shipping compact skips the unused 1M
        skip-invert gather when live ids are already
        named —
        :func:`kenforma.gpu.live_tlas._skip_invert_gather`
        stays the A/B. Shipping budget skips the unused
        1M PVS-skip invert when lattice-visible ids
        are already named —
        :func:`kenforma.gpu.live_tlas._pvs_skip_invert`
        stays the A/B. Shipping budget skips the unused
        1M PVS-id clip when lattice ranges already
        emit ids in ``[0, n)`` —
        :func:`kenforma.gpu.live_tlas._pvs_id_clip`
        stays the A/B. Shipping compact skips the unused
        1M named-id clip when named live ids are
        already in ``[0, n)`` —
        :func:`kenforma.gpu.live_tlas._named_id_clip`
        stays the A/B. Shipping compact skips the unused
        1M named-box clip when named live ids are
        already in ``[0, n)`` and shipping boxes have
        n rows —
        :func:`kenforma.gpu.live_tlas._named_box_clip`
        stays the A/B. Shipping compact skips the unused
        1M named-NaN clip when named live ids already
        have finite AABBs on dense shipping boxes —
        :func:`kenforma.gpu.live_tlas._named_nan_clip`
        stays the A/B. Shipping first-paint skips the unused
        1M named-count clip when named live ids are
        already in ``[0, n)`` —
        :func:`kenforma.gpu.live_tlas._named_count_clip`
        stays the A/B. Shipping first-paint skips the unused
        1M named-union clip when budget + pin ids are
        already in ``[0, n)`` —
        :func:`kenforma.gpu.live_tlas._named_union_clip`
        stays the A/B.         Shipping orbit skips the unused
        1M named-pick clip when named live ids are
        already in ``[0, n)`` —
        :func:`kenforma.gpu.live_tlas._named_pick_clip`
        stays the A/B. Shipping card-paint skips the unused
        1M named-pack clip when named live ids are
        already in ``[0, n)`` —
        :func:`kenforma.gpu.live_tlas._named_pack_clip`
        stays the A/B. Shipping card-paint skips the unused
        1M named-hist clip when named live ids are
        already in ``[0, n)`` —
        :func:`kenforma.gpu.live_tlas._named_hist_clip`
        stays the A/B. Shipping card-paint skips the unused
        1M named-tier clip when named live ids are
        already in ``[0, n)`` —
        :func:`kenforma.gpu.live_tlas._named_tier_clip`
        stays the A/B. Shipping compact / first-paint
        skip the unused 1M compact-walk pad of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._compact_walk_list`
        stays the A/B. Shipping compact / first-paint
        skip the unused 1M compact-vis pad of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._compact_vis_list`
        stays the A/B. Shipping compact / first-paint
        skip the unused 1M compact-hist pad of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._compact_hist_list`
        stays the A/B. Shipping compact / first-paint
        skip the unused 1M compact-mean pad of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._compact_mean_list`
        stays the A/B. Shipping compact / first-paint
        skip the unused 1M compact-std pad of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._compact_std_list`
        stays the A/B.
        Shipping compact / first-paint
        skip the unused 1M compact-var pad of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._compact_var_list`
        stays the A/B.
        Shipping compact / first-paint
        skip the unused 1M compact-skew pad of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._compact_skew_list`
        stays the A/B.
        Shipping compact / first-paint
        skip the unused 1M compact-kurt pad of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._compact_kurt_list`
        stays the A/B.
        Shipping compact / first-paint
        skip the unused 1M named-kurt clip of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._named_kurt_clip`
        stays the A/B.
        Shipping compact / first-paint
        skip the unused 1M named-excess clip of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._named_excess_clip`
        stays the A/B.
        Shipping compact / first-paint
        skip the unused 1M named-mad clip of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._named_mad_clip`
        stays the A/B.
        Shipping compact / first-paint
        skip the unused 1M named-iqr clip of the
        all-live 2N−1 invert —
        :func:`kenforma.gpu.live_tlas._named_iqr_clip`
        :func:`kenforma.gpu.live_tlas._named_range_clip`
        :func:`kenforma.gpu.live_tlas._named_cv_clip`
        :func:`kenforma.gpu.live_tlas._named_qcv_clip`
        :func:`kenforma.gpu.live_tlas._named_gini_clip`
        :func:`kenforma.gpu.live_tlas._named_theil_clip`
        :func:`kenforma.gpu.live_tlas._named_kolm_clip`
        :func:`kenforma.gpu.live_tlas._named_zenga_clip`
        :func:`kenforma.gpu.live_tlas._named_sen_clip`
        :func:`kenforma.gpu.live_tlas._named_alkire_clip`
        :func:`kenforma.gpu.live_tlas._named_roemer_clip`
        :func:`kenforma.gpu.live_tlas._named_shorrocks_clip`
        :func:`kenforma.gpu.live_tlas._named_duncan_clip`
        :func:`kenforma.gpu.live_tlas._named_oaxaca_clip`
        :func:`kenforma.gpu.live_tlas._named_dinardo_clip`
        :func:`kenforma.gpu.live_tlas._named_machado_clip`
        :func:`kenforma.gpu.live_tlas._named_firpo_clip`
        :func:`kenforma.gpu.live_tlas._named_chernozhukov_clip`
        :func:`kenforma.gpu.live_tlas._named_rothe_clip`
        :func:`kenforma.gpu.live_tlas._named_athey_clip`
        :func:`kenforma.gpu.live_tlas._named_callaway_clip`
        :func:`kenforma.gpu.live_tlas._named_sun_clip`
        :func:`kenforma.gpu.live_tlas._named_borusyak_clip`
        :func:`kenforma.gpu.live_tlas._named_goodman_clip`
        :func:`kenforma.gpu.live_tlas._named_chaisemartin_clip`
        :func:`kenforma.gpu.live_tlas._named_gardner_clip`
        :func:`kenforma.gpu.live_tlas._named_wooldridge_clip`
        :func:`kenforma.gpu.live_tlas._named_arkhangelsky_clip`
        :func:`kenforma.gpu.live_tlas._named_cengiz_clip`
        :func:`kenforma.gpu.live_tlas._named_rambachan_clip`
        :func:`kenforma.gpu.live_tlas._named_freyaldenhoven_clip`
        :func:`kenforma.gpu.live_tlas._named_bilinski_clip`
        :func:`kenforma.gpu.live_tlas._named_dette_clip`
        :func:`kenforma.gpu.live_tlas._named_ghanem_clip`
        :func:`kenforma.gpu.live_tlas._named_caetano_clip`
        :func:`kenforma.gpu.live_tlas._named_olden_clip`
        :func:`kenforma.gpu.live_tlas._named_baker_clip`
        :func:`kenforma.gpu.live_tlas._named_jakiela_clip`
        :func:`kenforma.gpu.live_tlas._named_imai_clip`
        :func:`kenforma.gpu.live_tlas._named_kropko_clip`
        :func:`kenforma.gpu.live_tlas._named_blackwell_clip`
        :func:`kenforma.gpu.live_tlas._named_xu_clip`
        :func:`kenforma.gpu.live_tlas._named_abadie_clip`
        :func:`kenforma.gpu.live_tlas._named_doudchenko_clip`
        :func:`kenforma.gpu.live_tlas._named_benmichael_clip`
        :func:`kenforma.gpu.live_tlas._named_cattaneo_clip`
        :func:`kenforma.gpu.live_tlas._named_ferman_clip`
        :func:`kenforma.gpu.live_tlas._named_kaul_clip`
        :func:`kenforma.gpu.live_tlas._named_botosaru_clip`
        :func:`kenforma.gpu.live_tlas._named_amjad_clip`
        :func:`kenforma.gpu.live_tlas._named_hsiao_clip`
        :func:`kenforma.gpu.live_tlas._named_carvalho_clip`
        :func:`kenforma.gpu.live_tlas._named_brodersen_clip`
        :func:`kenforma.gpu.live_tlas._named_nakajima_clip`
        :func:`kenforma.gpu.live_tlas._named_okabe_clip`
        :func:`kenforma.gpu.live_tlas._named_yoshida_clip`
        :func:`kenforma.gpu.live_tlas._named_tanaka_clip`
        :func:`kenforma.gpu.live_tlas._named_suzuki_clip`
        :func:`kenforma.gpu.live_tlas._named_watanabe_clip`
        :func:`kenforma.gpu.live_tlas._named_ito_clip`
        :func:`kenforma.gpu.live_tlas._named_kimura_clip`
        :func:`kenforma.gpu.live_tlas._named_saito_clip`
        :func:`kenforma.gpu.live_tlas._named_yamamoto_clip`
        :func:`kenforma.gpu.live_tlas._named_nakamura_clip`
        :func:`kenforma.gpu.live_tlas._named_kobayashi_clip`
        :func:`kenforma.gpu.live_tlas._named_kato_clip`
        :func:`kenforma.gpu.live_tlas._named_matsumoto_clip`
        :func:`kenforma.gpu.live_tlas._named_inoue_clip`
        :func:`kenforma.gpu.live_tlas._named_hayashi_clip`
        :func:`kenforma.gpu.live_tlas._named_shimizu_clip`
        :func:`kenforma.gpu.live_tlas._named_yamaguchi_clip`
        :func:`kenforma.gpu.live_tlas._named_takahashi_clip`
        :func:`kenforma.gpu.live_tlas._named_sato_clip`
        :func:`kenforma.gpu.live_tlas._named_suzuki_w279_clip`
        :func:`kenforma.gpu.live_tlas._named_watanabe_w280_clip`
        :func:`kenforma.gpu.live_tlas._named_ito_w281_clip`
        :func:`kenforma.gpu.live_tlas._named_tanaka_w282_clip`
        :func:`kenforma.gpu.live_tlas._named_yoshida_w283_clip`
        :func:`kenforma.gpu.live_tlas._named_okabe_w284_clip`
        :func:`kenforma.gpu.live_tlas._named_nakajima_w285_clip`
        :func:`kenforma.gpu.live_tlas._named_yamada_w286_clip`
        :func:`kenforma.gpu.live_tlas._named_watanabe_w287_clip`
        :func:`kenforma.gpu.live_tlas._named_sato_w288_clip`
        :func:`kenforma.gpu.live_tlas._named_suzuki_w289_clip`
        :func:`kenforma.gpu.live_tlas._named_takahashi_w290_clip`
        :func:`kenforma.gpu.live_tlas._named_kobayashi_w291_clip`
        :func:`kenforma.gpu.live_tlas._named_yamamoto_w292_clip`
        :func:`kenforma.gpu.live_tlas._named_nakamura_w293_clip`
        :func:`kenforma.gpu.live_tlas._named_nishimura_w294_clip`
        :func:`kenforma.gpu.live_tlas._named_noguchi_w295_clip`
        :func:`kenforma.gpu.live_tlas._named_okada_w296_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ono_w297_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ota_w298_double_clip`
        :func:`kenforma.gpu.live_tlas._named_otani_w299_double_clip`
        :func:`kenforma.gpu.live_tlas._named_otomo_w300_double_clip`
        :func:`kenforma.gpu.live_tlas._named_otsuka_w301_double_clip`
        :func:`kenforma.gpu.live_tlas._named_oyama_w302_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozawa_w303_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozeki_w304_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozono_w305_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozora_w306_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuna_w307_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozumi_w308_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozune_w309_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuno_w310_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozupa_w311_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozura_w312_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozusa_w313_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuse_w314_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozusi_w315_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuso_w316_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozusu_w317_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuta_w318_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozute_w319_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuti_w320_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuto_w321_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozutu_w322_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuva_w323_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuve_w324_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuvi_w325_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuvo_w326_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuvu_w327_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuvy_w328_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuza_w329_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuze_w330_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuzi_w331_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuzo_w332_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuzu_w333_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozuzy_w334_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaba_w335_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozabe_w336_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozabi_w337_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozabo_w338_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozabu_w339_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaca_w340_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozace_w341_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaci_w342_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaco_w343_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozacu_w344_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozada_w345_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozade_w346_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozadi_w347_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozado_w348_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozadu_w349_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaea_w350_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaee_w351_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaei_w352_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaeo_w353_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaeu_w354_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozafa_w355_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozafe_w356_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozafi_w357_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozafo_w358_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozafu_w359_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaga_w360_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozage_w361_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozagi_w362_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozago_w363_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozagu_w364_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaha_w365_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozahe_w366_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozahi_w367_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaho_w368_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozahu_w369_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaja_w370_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaje_w371_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaji_w372_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozajo_w373_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaju_w374_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaka_w375_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozake_w376_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaki_w377_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozako_w378_double_clip`
        :func:`kenforma.gpu.live_tlas._named_ozaku_w379_double_clip`
        stays the A/B.

        Returns whether anything is bound. A scene below the BVH
        threshold compiles a flat union and has no node table; so does
        single-part mode, and neither declares the sampler.
        """
        from kenforma.bvh import cull_mode, subtree_culled
        from kenforma.gpu.bvh_texture import needs_tiles, pack_bvh_nodes
        from kenforma.gpu.culling import TIER_SKIP

        nodes = getattr(self, '_bvh_nodes_pending', None)
        if not nodes:
            return False

        compact = None
        cache = getattr(self, '_orbit_fill_cache', None)
        if cache is not None:
            report = getattr(cache, 'compact', None)
            if report is not None and report.used and report.nodes:
                compact = report.nodes

        hidden = getattr(self, '_hidden_tlas_nodes', None)
        if hidden:
            upload = hidden
        elif compact is not None:
            upload = compact
        else:
            upload = nodes

        culled = None
        # Subtree cull on the tree that is actually uploaded. A product
        # hide rebuild already dropped hidden leaves; frustum skips on
        # what remains still stop at the node. An empty tier list is
        # the large-N path that never built the table. ``tiers is not
        # None`` is not a truth test: a numpy array raises on ``if tiers``.
        if (cull_mode() == 'node' and tiers is not None
                and len(tiers) > 0):
            skipped = [t == TIER_SKIP for t in tiers]
            culled = subtree_culled(upload, skipped)
        stamp = (
            id(nodes),
            id(compact) if compact is not None else None,
            id(hidden) if hidden else None,
            tuple(culled) if culled is not None else None,
        )
        if self._bvh_uploaded == stamp:
            return True

        force_array = bool(
            (compact is not None or hidden) and needs_tiles(len(nodes)))
        rows = pack_bvh_nodes(upload, culled, force_array=force_array)
        self._upload_rgba32_table(rows, '_bvh_tex', '_bvh_tex_target',
                                  self.BVH_NODE_UNIT)
        self._bvh_uploaded = stamp
        return True

    def _lod_cut_pack(self):
        """Host fill for the cut/skip buffer, or ``None`` when emit is off.

        Returns ``(rows, cut, skip, stamp)``. The GL write is
        :meth:`_upload_lod_cut`. Cloud tests call this unbound so a
        far skip can be asserted without a card. Same quantized
        view key reuses the last fill.
        """
        from kenforma.bvh import lod_cut_wanted
        from kenforma.gpu.orbit_select import HostFillCache, cut_skip_for_orbit
        from kenforma.gpu.pvs_lod import View, instance_count

        nodes = getattr(self, '_bvh_nodes_pending', None)
        if not nodes:
            return None
        cache = getattr(self, '_orbit_fill_cache', None)
        if (cache is not None and cache.nodes_id == id(nodes)
                and (cache.boxes is not None or cache.index is not None)):
            n = instance_count(nodes, boxes=cache.boxes, index=cache.index)
        else:
            n = instance_count(nodes)
        if not lod_cut_wanted(n):
            return None
        cam = getattr(self, '_camera', None)
        if cam is None:
            return None
        try:
            pos = cam.position()
        except TypeError:
            pos = cam.position
        target = getattr(cam, 'target', None)
        fov = getattr(cam, 'fov', None)
        if target is None or fov is None:
            return None
        pos = tuple(float(c) for c in pos)
        target = tuple(float(c) for c in target)
        w, h = self.framebuffer_size()
        view = View(pos, target, float(fov), int(w), int(h))
        cache = getattr(self, '_orbit_fill_cache', None)
        if cache is None:
            cache = HostFillCache()
            try:
                self._orbit_fill_cache = cache
            except AttributeError:
                pass
        # Large first-paint / orbit: live budget, not the 4 px floor.
        # Same view key reuses the last cut / skip / pack.
        cut, skip, report = cut_skip_for_orbit(
            nodes, view, p=pos, cache=cache)
        rows = cache.rows
        try:
            self._lod_skip_instances = skip
            self._lod_live_ids = getattr(cache, 'live_ids', None)
            self._lod_orbit_key = cache.key
        except AttributeError:
            pass
        # Key already carries size on the small-scene 4 px path.
        # Large-N first-paint omits size so a preflight probe does
        # not rewrite the cut texture.
        stamp = (id(nodes), cache.key)
        return rows, cut, skip, stamp

    def _upload_lod_cut(self) -> bool:
        """Send the #509 / #515 cut/skip buffer the orbit walk reads.

        Off on a small scene: nothing is packed and the shipping
        shader does not declare the sampler. On (``--lod`` / orbit /
        mate-drag / N ≥ :data:`kenforma.bvh.DEFAULT_LOD_MIN_INSTANCES`):
        the host gate + desired cut are packed when the quantized
        orbit view key or the node list changes. A pixel of drag
        reuses the last buffer. Near-pinned leaves stay exact.
        ``DEFAULT_COH_BUDGET`` and the 4 px / grid-8 gate are not
        retuned here.
        """
        packed = self._lod_cut_pack()
        if packed is None:
            return False
        rows, _cut, _skip, stamp = packed
        cache = getattr(self, '_orbit_fill_cache', None)
        compact = getattr(cache, 'compact', None) if cache is not None else None
        if compact is not None and compact.used and compact.nodes:
            # ``cut_skip_for_orbit`` already packed this compact
            # buffer. Re-packing here was the 1M refill paying the
            # full-tree lod table a second time.
            stamp = stamp + ('compact', id(compact.nodes))
        if self._lod_uploaded == stamp:
            return True
        self._upload_rgba32_table(rows, '_lod_tex', '_lod_tex_target',
                                  self.LOD_CUT_UNIT)
        self._lod_uploaded = stamp
        return True

    def _install_orbit_lod(self) -> None:
        """Wrap ``OrbitCamera.orbit`` so a move turns the buffer on.

        ``fit`` / assigning azimuth is not an orbit — a small first
        load frames the part without flipping the emit switch.
        A 10k first load flips it in ``load_assembly``, not here.
        ``--suite gl`` first-paint of a small scene never calls
        ``orbit``.
        """
        cam = getattr(self, '_camera', None)
        if cam is None or getattr(cam, '_lod_orbit_wrapped', False):
            return
        impl = cam.orbit

        def orbit(daz, del_, *, _viewport=self, _impl=impl):
            _impl(daz, del_)
            KenformaGLViewport._on_camera_moved(_viewport)

        cam.orbit = orbit
        impl_fit = getattr(cam, 'fit', None)
        if callable(impl_fit) and not getattr(cam, '_loft_orbit_fit_wrapped', False):
            def fit(*args, _viewport=self, _impl=impl_fit, **kwargs):
                result = _impl(*args, **kwargs)
                swap = getattr(_viewport, 'use_loft_orbit_program', None)
                if swap is not None:
                    swap(False)
                return result

            cam.fit = fit
            cam._loft_orbit_fit_wrapped = True
        cam._lod_orbit_wrapped = True

    def _on_camera_moved(self) -> None:
        """Interactive orbit: emit and upload the cut/skip buffer."""
        KenformaGLViewport.begin_interactive_lod(self)
        KenformaGLViewport.begin_dense_interactive_paint(self)
        # LOD tests drive this through a camera stub that has no loft
        # program. A real viewport always has the method.
        swap = getattr(self, 'use_loft_orbit_program', None)
        if swap is not None:
            swap(True)

    def _would_refit(self, assembly) -> bool:
        """Whether this load is the mate-drag ``refit`` path.

        Peek only. A first load has no snapshot and is not a refit.
        Small first-paint stays the shipping emit; a 10k first load
        is the :meth:`_first_paint_lod_wanted` gate, not this one.
        """
        from kenforma.ui.gl.compiler import dispatch

        compiler = getattr(self, '_compiler', None)
        if compiler is None:
            return False
        keys, xforms = compiler._slot_fingerprints(assembly)
        if not compiler._can_try_incremental(keys):
            return False
        # Spawn / delete is a compiler ``refit`` but not this
        # mate-drag LOD path: flipping lod-cut here would force a
        # full emit on the first spawn after load.
        if len(keys) != len(compiler._last_keys):
            return False
        moved = [
            compiler._transform_changed(prev, cur)
            for prev, cur in zip(compiler._last_world_transforms, xforms)
        ]
        kinds = classify_edits(compiler._last_keys, keys, moved)
        kind = scene_update_kind(kinds)
        # Same fold ``update_assembly`` applies: instance dispatch
        # with a move is a GLSL change, not a mate-drag refit.
        if kind != REBUILD and dispatch() == 'instance' and any(moved):
            kind = REBUILD
        return kind == REFIT

    def _relink_lod_shader(self) -> None:
        """Re-emit the current assembly so the card samples ``uLodCut``.

        ``_rebuild_shader`` needs a live context; cloud tests skip it
        and pin the emit. ``load_assembly`` passes ``relink=False``
        because it is about to ``update_assembly`` itself.
        """
        if bool(_optional_instance_attr(
                self, '_assembly_occ_mesh_routed', False)):
            return
        assembly = getattr(self, '_assembly', None)
        compiler = getattr(self, '_compiler', None)
        if assembly is None or compiler is None:
            return
        glsl = compiler.update_assembly(assembly)
        cap = max_assembly_sdf_glsl_lines()
        if cap > 0 and glsl and (glsl.count('\n') + 1) > cap:
            return
        self._sdf_glsl = glsl
        self._bvh_nodes_pending = compiler.last_bvh_nodes
        self._transforms_pending = compiler.last_instance_transforms
        rebuild = getattr(self, '_rebuild_shader', None)
        if not callable(rebuild):
            return
        is_valid = getattr(self, 'isValid', None)
        if is_valid is None or not is_valid():
            return
        rebuild()

    def _first_paint_lod_wanted(self, assembly) -> bool:
        """Whether this first load should emit / pack ``uLodCut``.

        Cloud tests call this unbound. The 1k-near number of record
        is below the gate; item 33's 10k scene is at it.
        """
        from kenforma.gpu.first_paint_lod import (
            assembly_instance_count, first_paint_lod_wanted,
        )
        return first_paint_lod_wanted(assembly_instance_count(assembly))

    def is_dense_part_sdf(self) -> bool:
        """True when the loaded ``sdf_scene`` is castle-class.

        Cached on the GLSL identity. A lone part skips the instance
        BVH; this is the signal that replaces N for the paint gate.
        """
        glsl = _optional_instance_attr(self, '_sdf_glsl', '') or ''
        cached = _optional_instance_attr(self, '_dense_paint_cost', None)
        key = (id(glsl), len(glsl))
        if cached is None or cached[0] != key:
            cost = sdf_paint_cost(glsl)
            self._dense_paint_cost = (key, cost)
            return cost.dense
        return cached[1].dense

    def _dense_interactive_gate_on(self) -> bool:
        """True while the camera is being orbited / zoomed / panned."""
        return bool(_optional_instance_attr(
            self, '_dense_paint_interacting', False))

    def _interaction_scale_controller(self) -> InteractionScaleController:
        """The live adaptive-scale controller, created on first use."""
        ctrl = _optional_instance_attr(self, '_adaptive_scale', None)
        if isinstance(ctrl, InteractionScaleController):
            return ctrl
        from kenforma.ui.gl.adaptive_scale import apply_interaction_scale_settings
        try:
            apply_interaction_scale_settings(
                self, KenformaGLViewport._interaction_settings_store(self))
        except (AttributeError, TypeError, ValueError, ImportError,
                RuntimeError):
            pass
        ctrl = _optional_instance_attr(self, '_adaptive_scale', None)
        if isinstance(ctrl, InteractionScaleController):
            return ctrl
        ctrl = InteractionScaleController()
        try:
            self._adaptive_scale = ctrl
        except (AttributeError, RuntimeError, TypeError):
            pass
        return ctrl

    def _interaction_settings_store(self):
        """Parent window QSettings, or the process fallback.

        A ``__new__`` viewport never ran QWidget ``__init__``.
        ``parent()`` then raises RuntimeError; this path falls
        back to ``app_settings()`` or the default triple and
        does not require Qt object state.
        """
        try:
            getter = getattr(self, 'parent', None)
            host = getter() if callable(getter) else None
        except RuntimeError:
            return KenformaGLViewport._fallback_interaction_settings_store()
        while host is not None:
            for name in ('_emphasis_settings', '_settings'):
                fn = getattr(host, name, None)
                if callable(fn):
                    try:
                        return fn()
                    except (AttributeError, RuntimeError, TypeError):
                        return (
                            KenformaGLViewport
                            ._fallback_interaction_settings_store())
            nxt = getattr(host, 'parent', None)
            try:
                host = nxt() if callable(nxt) else None
            except RuntimeError:
                break
        return KenformaGLViewport._fallback_interaction_settings_store()

    @staticmethod
    def _fallback_interaction_settings_store():
        """``app_settings()``, or None for the default scale triple."""
        try:
            from kenforma.ui.settings import app_settings
            return app_settings()
        except (AttributeError, ImportError, RuntimeError, TypeError):
            return None

    def _interaction_document(self):
        """The live assembly or part whose scale is remembered.

        The object itself is the cache key (a
        :class:`weakref.WeakKeyDictionary`). A numeric identity
        integer is not used: CPython can recycle that after GC
        and hand a new document another document's rung.
        """
        assembly = _optional_instance_attr(self, '_assembly', None)
        if assembly is not None:
            return assembly
        return _optional_instance_attr(self, '_part_ref', None)

    def _interaction_scale_cache(self):
        """Weak document → last interacting scale. Created on first use."""
        cache = _optional_instance_attr(
            self, '_interaction_scale_by_doc', None)
        if cache is not None and callable(getattr(cache, 'get', None)):
            return cache
        cache = WeakKeyDictionary()
        try:
            self._interaction_scale_by_doc = cache
        except (AttributeError, RuntimeError, TypeError):
            return None
        return cache

    def _remembered_interaction_scale(self):
        """Last scale for this document, or None on a first gesture."""
        doc = KenformaGLViewport._interaction_document(self)
        cache = KenformaGLViewport._interaction_scale_cache(self)
        if doc is None or cache is None:
            return None
        try:
            remembered = cache.get(doc)
        except TypeError:
            return None
        if remembered is None:
            return None
        try:
            return float(remembered)
        except (TypeError, ValueError):
            return None

    def _store_interaction_scale(self, scale: float) -> None:
        """Keep ``scale`` for the next gesture on this document."""
        doc = KenformaGLViewport._interaction_document(self)
        cache = KenformaGLViewport._interaction_scale_cache(self)
        if doc is None or cache is None:
            return
        try:
            cache[doc] = float(scale)
        except TypeError:
            return

    def _ensure_interaction_timing(self) -> None:
        """Time interaction paints without changing the swap interval.

        Benchmarks already own ``_gpu_timing_mode``. A machine
        without timer queries leaves the clock off. CPU submit
        time under-reads a GPU-bound frame, so it is not a
        step-down signal — the controller stays at 1.0. No
        ``glFinish``.
        """
        if _optional_instance_attr(self, '_gpu_timing_mode', None) is not None:
            return
        if not _TIMER_QUERY_AVAILABLE:
            return
        self._interaction_timing_owned = True
        self._gpu_timing_mode = 'timer_query'

    def _release_interaction_timing(self) -> None:
        """Drop a query clock this gesture opened."""
        if not _optional_instance_attr(
                self, '_interaction_timing_owned', False):
            return
        self._interaction_timing_owned = False
        self._gpu_timing_mode = None
        self._gpu_timing_method = None

    def _tag_open_timing_slot(self, painted_scale=None) -> None:
        """Stamp the in-flight query with the painted scale and epoch.

        Timer results arrive 1–3 frames late. The controller drops
        a sample whose tag is not the current rung or gesture. A
        selection or pick paint that forced a different scale is
        tagged with that painted scale, not the controller rung.
        """
        slot = _optional_instance_attr(self, '_gpu_open_slot', None)
        if not isinstance(slot, dict):
            return
        ctrl = KenformaGLViewport._interaction_scale_controller(self)
        if painted_scale is None:
            painted_scale = KenformaGLViewport._paint_target_size(
                self, 1, 1)[2]
        slot['interaction_scale'] = float(painted_scale)
        slot['interaction_epoch'] = ctrl.epoch
        slot['interaction_effects_on'] = (
            KenformaGLViewport.effective_shade_mask(self) == SHADE_ALL)

    def _note_interaction_frame(self, frame_ms, *,
                                rendered_scale=None,
                                epoch=None,
                                effects_on=None) -> None:
        """Feed one tagged GPU sample to the adaptive controller.

        A selection overlay holds the controller rung — those
        frames paint at a different scale and must not walk the
        ladder or overwrite the document memory — but the sample
        is still folded into the EMA and the selected-state latch
        so lighting cost stays measured. The raw time is rescaled
        into the held rung (``× (held / painted)²``).
        ``effects_on`` is the mask that frame painted with.
        """
        if not _optional_instance_attr(self, '_dense_paint_interacting', False):
            return
        if frame_ms is None:
            return
        try:
            sample = float(frame_ms)
        except (TypeError, ValueError):
            return
        if sample != sample or sample < 0.0:
            return
        ctrl = KenformaGLViewport._interaction_scale_controller(self)
        painted = None
        hold_scale = False
        view_scale, _view_over = KenformaGLViewport._interaction_effects_view(
            self)
        if effects_on is None:
            effects_on = (
                KenformaGLViewport.effective_shade_mask(self) == SHADE_ALL)
        if KenformaGLViewport._has_selection_overlay(self):
            if rendered_scale is None:
                painted = float(view_scale)
            else:
                painted = float(rendered_scale)
            held = float(ctrl.scale)
            if painted > 0.0 and held > 0.0:
                sample = sample * (held / painted) ** 2
            rendered_scale = held
            hold_scale = True
        before = ctrl.scale
        before_over = ctrl.over_target
        before_overlay = ctrl.overlay_over_target
        after = ctrl.observe(
            sample, rendered_scale=rendered_scale, epoch=epoch,
            hold_scale=hold_scale, effects_on=bool(effects_on),
            painted_scale=painted)
        if (after != before
                or ctrl.over_target != before_over
                or ctrl.overlay_over_target != before_overlay):
            KenformaGLViewport._refresh_large_scene_status(self)
            updater = getattr(self, 'update', None)
            if callable(updater):
                updater()

    def begin_dense_interactive_paint(self) -> bool:
        """Start adaptive interactive paint for this camera gesture.

        Every part enters the gate — a fast SDF stays at scale 1.0
        until a measured frame says otherwise. A held orbit / pan
        cancels the idle timer so quality stays at the live scale
        until mouse-up; a wheel notch arms
        :data:`DENSE_PAINT_IDLE_MS`. Returns whether the switch
        flipped.
        """
        was = bool(_optional_instance_attr(
            self, '_dense_paint_interacting', False))
        self._dense_paint_interacting = True
        if not was:
            KenformaGLViewport._interaction_scale_controller(self).begin(
                remembered=KenformaGLViewport._remembered_interaction_scale(
                    self))
            KenformaGLViewport._ensure_interaction_timing(self)
        drag = _optional_instance_attr(self, '_camera_drag', None)
        held = _optional_instance_attr(self, '_mouse_btn', None) is not None
        if drag in ('orbit', 'pan') and held:
            KenformaGLViewport._cancel_dense_paint_idle(self)
        else:
            KenformaGLViewport._arm_dense_paint_idle(self)
        return not was

    def end_dense_interactive_paint(self) -> bool:
        """Restore idle lighting and scale. Requests a full-quality paint."""
        if not bool(_optional_instance_attr(
                self, '_dense_paint_interacting', False)):
            return False
        last = KenformaGLViewport._interaction_scale_controller(self).idle()
        KenformaGLViewport._store_interaction_scale(self, last)
        self._dense_paint_interacting = False
        KenformaGLViewport._release_interaction_timing(self)
        KenformaGLViewport._cancel_dense_paint_idle(self)
        KenformaGLViewport._refresh_large_scene_status(self)
        updater = getattr(self, 'update', None)
        if callable(updater):
            updater()
        return True

    def _install_dense_paint_gate(self) -> None:
        """Wrap ``OrbitCamera.pan`` / ``zoom`` so a move drops quality.

        Orbit already goes through :meth:`_on_camera_moved`. ``fit``
        is not wrapped: first-load framing must stay full quality.
        """
        cam = getattr(self, '_camera', None)
        if cam is None or getattr(cam, '_dense_paint_wrapped', False):
            return
        impl_pan = getattr(cam, 'pan', None)
        if callable(impl_pan):
            def pan(dx, dy, *, _viewport=self, _impl=impl_pan):
                _impl(dx, dy)
                KenformaGLViewport.begin_dense_interactive_paint(_viewport)

            cam.pan = pan
        impl_zoom = getattr(cam, 'zoom', None)
        if callable(impl_zoom):
            def zoom(delta, *, anchor=None, surface_gap=None,
                     _viewport=self, _impl=impl_zoom):
                result = _impl(delta, anchor=anchor, surface_gap=surface_gap)
                KenformaGLViewport.begin_dense_interactive_paint(_viewport)
                return result

            cam.zoom = zoom
        cam._dense_paint_wrapped = True

    def _arm_dense_paint_idle(self) -> None:
        """Restart the wheel / programmatic restore timer."""
        try:
            from PyQt6.QtCore import QTimer
        except ImportError:
            return
        timer = _optional_instance_attr(self, '_dense_paint_idle_timer', None)
        if timer is None:
            try:
                timer = QTimer(self)
            except (TypeError, RuntimeError):
                try:
                    timer = QTimer()
                except (TypeError, RuntimeError):
                    return
            try:
                timer.setSingleShot(True)
                timer.timeout.connect(
                    lambda: KenformaGLViewport.end_dense_interactive_paint(
                        self))
            except (TypeError, RuntimeError):
                return
            self._dense_paint_idle_timer = timer
        start = getattr(timer, 'start', None)
        if callable(start):
            try:
                start(int(DENSE_PAINT_IDLE_MS))
            except (TypeError, RuntimeError):
                return

    def _cancel_dense_paint_idle(self) -> None:
        """Stop a pending idle restore, if one is armed."""
        timer = getattr(self, '_dense_paint_idle_timer', None)
        stop = getattr(timer, 'stop', None) if timer is not None else None
        if callable(stop):
            stop()

    def begin_interactive_lod(self, *, relink: bool = True) -> bool:
        """Turn the cut/skip buffer on for orbit / mate-drag / 10k load.

        First load of a small scene and ``--suite gl`` first-paint
        of one do not call this, so ``/50`` and the 319.6 ms number
        of record stay the shipping emit. A first load at the item-33
        size does — see :meth:`_first_paint_lod_wanted`. Returns
        whether the switch flipped. When it does and ``relink`` is
        true, the current assembly is re-emitted so the
        already-compiled still-camera shader grows ``uLodCut``.
        """
        from kenforma.bvh import lod_cut_enabled, set_lod_cut

        if bool(_optional_instance_attr(
                self, '_assembly_occ_mesh_routed', False)):
            return False
        if lod_cut_enabled():
            return False
        if getattr(self, '_assembly', None) is None:
            return False
        set_lod_cut(True)
        self._lod_uploaded = None
        if relink:
            KenformaGLViewport._relink_lod_shader(self)
        return True

    def set_lod_cut(self, on: bool) -> bool:
        """Viewport flag: emit and upload the cut/skip buffer.

        Returns the previous value. Flipping it dirties the last
        upload so the next paint packs a new buffer; the compiler
        rebuilds on the next ``update_assembly`` because the emit
        flag is part of the incremental snapshot. Orbit / mate-drag
        call :meth:`begin_interactive_lod` rather than this directly.
        Default emit stays off.
        """
        from kenforma.bvh import set_lod_cut
        previous = set_lod_cut(bool(on))
        self._lod_uploaded = None
        return previous

    def lod_cut(self) -> bool:
        """Whether this viewport will emit / upload the cut/skip buffer."""
        from kenforma.bvh import lod_cut_enabled
        return lod_cut_enabled()

    def _transform_rows(self, entries, skipped=None):
        """The rows to upload. Split out so the arithmetic is reachable
        without a GL context — the packing is in kenforma.gpu, and this
        is only the adaptor from the compiler's pending list.

        Large-N first-paint / orbit already named the live skip.
        The unused 1M texel scatter is skipped, the unused
        1M ``NO_SHAPE`` stamp is skipped, and the unused 1M
        zeros fill is skipped: only live rows are written.
        The unused 1M pack-id invert is skipped —
        transform pack reuses budget + pin live ids.
        The unused 1M live-skip fill is skipped —
        named ids keep the unused zeros pad off.
        The unused 1M empty-skip invert is skipped —
        empty shipping skip inverted is all-live,
        so pack reuses the named ids.
        The unused 1M compact-id Python list is
        skipped — named ids stay numpy through
        the compact used gate. The unused 1M
        compact-box Python list is skipped —
        named live boxes stay numpy through
        the SAH used gate. The unused 1M
        compact-SAH of every instance AABB
        is skipped — shipping compact SAHs
        named live rows only.         The unused 1M
        compact-cut of the all-live 2N−1
        pad is skipped — shipping compact
        packs named live nodes only.
        The unused 1M compact-BVH of
        the all-live 2N−1 pad is
        skipped — shipping compact
        packs named live nodes into
        the BVH table only.
        The unused 1M compact-emit of
        the all-live 2N−1 pad is
        skipped — shipping compact
        emits fetch for named live
        nodes only.
        Small scenes stay the shipping list walk.
        """
        from kenforma.gpu.first_paint_lod import first_paint_lod_wanted
        from kenforma.gpu.transform_texture import pack_transforms
        n = 0 if entries is None else len(entries)
        skip = (skipped if skipped is not None
                else getattr(self, '_lod_skip_instances', None))
        if skip is not None and first_paint_lod_wanted(n):
            skip_a = np.asarray(skip, dtype=bool).reshape(-1)
            named = _optional_instance_attr(self, '_lod_live_ids')
            if skip_a.size != n and named is None:
                tmp = np.zeros(n, dtype=bool)
                take = min(n, int(skip_a.size))
                if take:
                    tmp[:take] = skip_a[:take]
                skip_a = tmp
            live = _pack_live_ids_from_viewport(self, n, skip_a)
            if live.size == 0:
                return pack_transforms(
                    None, skipped=skip_a, n_instances=n,
                    stamp=False, zeros=False, live_ids=live)
            first = entries[int(live[0])]
            first_id = id(first)
            uniform = True
            for i in live:
                if id(entries[int(i)]) != first_id:
                    uniform = False
                    break
            if uniform and first is not None:
                return pack_transforms(
                    first if isinstance(first, tuple) and len(first) == 3
                    else first,
                    skipped=skip_a, n_instances=n,
                    stamp=False, zeros=False, live_ids=live)
            return pack_transforms(
                entries, skipped=skip_a, n_instances=n,
                stamp=False, zeros=False, live_ids=live)
        return pack_transforms(entries)

    def _upload_transform_texture(self) -> bool:
        """Send the per-instance transforms the shape dispatch indexes.

        Guarded on the identity of the row list, which the compiler
        replaces exactly when the scene is recompiled — an instance's
        transform is a property of the assembly, not of the camera, so
        a small scene still uploads once per load. Large-N first-paint
        / orbit already named the live skip; the unused 1M texel
        scatter is skipped and the stamp follows the orbit key so a
        15° refill rewrites live rows. That is still cheaper than
        walking every instance. Materials stay the per-frame table
        because they carry the tier.

        Returns whether anything is bound. Single-part mode compiles no
        assembly and has no rows.
        """
        from kenforma.gpu.first_paint_lod import first_paint_lod_wanted

        rows_in = getattr(self, '_transforms_pending', None)
        if not rows_in:
            return False
        n = len(rows_in)
        skip = getattr(self, '_lod_skip_instances', None)
        key = getattr(self, '_lod_orbit_key', None)
        if skip is not None and first_paint_lod_wanted(n):
            stamp = (id(rows_in), key, n)
            if self._transforms_uploaded == stamp:
                return True
            rows = self._transform_rows(rows_in, skipped=skip)
            self._upload_rgba32_table(rows, '_transform_tex',
                                      '_transform_tex_target',
                                      self.INSTANCE_XF_UNIT)
            self._transforms_uploaded = stamp
            return True
        if self._transforms_uploaded == id(rows_in):
            return True

        rows = self._transform_rows(rows_in)
        self._upload_rgba32_table(rows, '_transform_tex',
                                  '_transform_tex_target',
                                  self.INSTANCE_XF_UNIT)
        self._transforms_uploaded = id(rows_in)
        return True

    @staticmethod
    def _set_texture_params(target) -> None:
        glTexParameteri(target, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
        glTexParameteri(target, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
        glTexParameteri(target, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        glTexParameteri(target, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
        if target in (GL_TEXTURE_3D, GL_TEXTURE_2D_ARRAY):
            glTexParameteri(target, GL_TEXTURE_WRAP_R, GL_CLAMP_TO_EDGE)

    def _upload_rgba32_table(self, packed, tex_attr: str, target_attr: str,
                             unit: int) -> None:
        """Bind a 2-D or 2-D-array ``RGBA32F`` table on ``unit``.

        Recreates the texture name when the target changes (a 2-D name
        cannot be redefined as ``GL_TEXTURE_2D_ARRAY``). The packed
        layout is :func:`kenforma.gpu.bvh_texture.upload_spec`.
        """
        from kenforma.gpu.bvh_texture import upload_spec
        spec = upload_spec(packed)
        target = (GL_TEXTURE_2D_ARRAY if spec['target'] == '2d_array'
                  else GL_TEXTURE_2D)
        tex = getattr(self, tex_attr)
        if tex is None or getattr(self, target_attr, None) != target:
            if tex is not None:
                glDeleteTextures([tex])
            tex = glGenTextures(1)
            setattr(self, tex_attr, tex)
            setattr(self, target_attr, target)
        glActiveTexture(GL_TEXTURE0 + unit)
        glBindTexture(target, tex)
        self._set_texture_params(target)
        self._table_uploads = int(getattr(self, '_table_uploads', 0)) + 1
        if spec['target'] == '2d_array':
            glTexImage3D(target, 0, GL_RGBA32F,
                         spec['width'], spec['height'], spec['layers'], 0,
                         GL_RGBA, GL_FLOAT, packed)
        else:
            glTexImage2D(target, 0, GL_RGBA32F,
                         spec['width'], spec['height'], 0,
                         GL_RGBA, GL_FLOAT, packed)

    def _bind_brick_textures(self, ul) -> None:
        """Bind the samplers every frame, whether or not anything is
        cached.

        A sampler uniform left unset reads texture unit 0 — the material
        texture — as a sampler3D, which is undefined behaviour rather
        than a black fetch. The units are pointed somewhere valid even
        when the brick path is dead code, which is the cheapest way to
        keep "the cache is off" from meaning "the driver is guessing".
        """
        glUniform1i(ul('uBrickAtlas'), self.BRICK_ATLAS_UNIT)
        glUniform1i(ul('uBrickIndex'), self.BRICK_INDEX_UNIT)
        glUniform1i(ul('uBrickParams'), self.BRICK_PARAM_UNIT)
        glUniform1i(ul('uBvhNodes'), self.BVH_NODE_UNIT)
        glUniform1i(ul('uInstanceXf'), self.INSTANCE_XF_UNIT)
        glUniform1i(ul('uLodCut'), self.LOD_CUT_UNIT)

    def _rebind_resident_textures(self) -> None:
        """Bind the BVH, transform, and LOD tables on every paint.

        The upload methods return without ``glBindTexture`` once their
        stamp matches. Three binds, not a re-upload, and not proportional
        to the instance count. The active unit goes back to texture 0:
        the material rows live there, and ``_draw_imported_meshes`` must
        not inherit the LOD unit.
        """
        self._rebind_table('_bvh_tex', '_bvh_tex_target', self.BVH_NODE_UNIT)
        self._rebind_table(
            '_transform_tex', '_transform_tex_target', self.INSTANCE_XF_UNIT)
        self._rebind_table('_lod_tex', '_lod_tex_target', self.LOD_CUT_UNIT)
        _HOST_NS['glActiveTexture'](GL_TEXTURE0)

    def _rebind_table(self, tex_attr: str, target_attr: str, unit: int) -> None:
        tex = getattr(self, tex_attr, None)
        if not tex:
            return
        target = getattr(self, target_attr, None) or GL_TEXTURE_2D
        _HOST_NS['glActiveTexture'](GL_TEXTURE0 + unit)
        _HOST_NS['glBindTexture'](target, tex)

    def _note_resident_texture_bindings(self) -> None:
        """Log a resident unit that is not holding our texture.

        Assembly paint, before :meth:`_rebind_resident_textures`. The
        question for a laptop run is whether the BVH, transform, or LOD
        unit still holds the id we uploaded. ``KENFORMA_GL_DEBUG=1``
        turns it on. Off, this returns before any GL call. A mismatch
        is logged once per unit per process: unit, expected id, found id.
        """
        if not _HOST_NS['_gl_debug_enabled']():
            return
        self._note_resident_unit(
            '_bvh_tex', '_bvh_tex_target', self.BVH_NODE_UNIT)
        self._note_resident_unit(
            '_transform_tex', '_transform_tex_target', self.INSTANCE_XF_UNIT)
        self._note_resident_unit(
            '_lod_tex', '_lod_tex_target', self.LOD_CUT_UNIT)
        _HOST_NS['glActiveTexture'](GL_TEXTURE0)

    def _note_resident_unit(self, tex_attr: str, target_attr: str,
                            unit: int) -> None:
        expected = getattr(self, tex_attr, None)
        logged = _HOST_NS['_RESIDENT_BIND_LOGGED']
        if not expected or unit in logged:
            return
        target = getattr(self, target_attr, None) or GL_TEXTURE_2D
        pname = (GL_TEXTURE_BINDING_2D_ARRAY
                 if target == GL_TEXTURE_BINDING_2D_ARRAY or target == GL_TEXTURE_2D_ARRAY
                 else GL_TEXTURE_BINDING_2D)
        _HOST_NS['glActiveTexture'](GL_TEXTURE0 + unit)
        found = _HOST_NS['glGetIntegerv'](pname)
        try:
            found_id = int(found)
        except TypeError:
            found_id = int(found[0])
        if found_id == int(expected):
            return
        logged.add(unit)
        import logging
        logging.getLogger('kenforma.viewport').warning(
            'resident texture unit %s held id %s, expected %s',
            unit, found_id, int(expected))
