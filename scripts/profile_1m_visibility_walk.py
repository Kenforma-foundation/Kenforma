#!/usr/bin/env python3
"""Box timing for the 1M visibility walk (#3113 / G23).

Measures ``load_assembly`` / mate-drag hide sync at N=1e6 on this
host. Not a laptop fps card — QA1 records ``--suite 1m-fps``.

  python3 scripts/profile_1m_visibility_walk.py

Prints a before/after table. ``before`` is the pre-#3113 tail
(unconditional ``note_visibility_changed`` + ``sync_product_hide``).
``after`` is ``_sync_hide_after_load`` (cache + pristine seed +
dirty-index patch). End-to-end ``load_assembly`` rows include the
materials / bounds / clock-bind loop.

Also prints cProfile top cumulative entries for:

  (a) pristine first ``load_assembly``
  (b) mate-drag reload of a file with one hidden instance
  (c) mate-drag reload of a file with one ``transparency <= 0`` instance
"""

from __future__ import annotations

import cProfile
import io
import pstats
import statistics
import time
from pathlib import Path
from types import SimpleNamespace

from kenforma.assembly import Assembly, PartInstance
from kenforma.bvh import AABB, BVHBuilder
from kenforma.gpu.shape_match import REFIT
from kenforma.ui.gl.viewport import KenformaGLViewport

N = 1_000_000
REPEATS = 5
PROFILE_TOP = 10


def _grid_ids(ids, pitch=3.0):
    return BVHBuilder().build(
        [(i, AABB(min=[i * pitch, 0.0, 0.0],
                  max=[i * pitch + 0.1, 0.1, 0.1]))
         for i in ids])


def _inst():
    return SimpleNamespace(
        part=object(), hidden=False, visible=True, transparency=1.0)


def _view(nodes, instances, assembly=None):
    return SimpleNamespace(
        _assembly_instances=instances,
        _bvh_nodes_pending=nodes,
        _hidden_tlas_nodes=None,
        _hidden_tlas_key=None,
        _hidden_source=None,
        _hidden_sync_gen=None,
        _hidden_vis_stamp=None,
        _hide_cache=None,
        _hidden_indices=(),
        _node_texture_builds=0,
        _bvh_uploaded='resident',
        _shader_builds=3,
        _orbit_fill_cache=None,
        _tlas_generation=0,
        _visibility_generation=0,
        _assembly=assembly,
    )


def _part_instance(name):
    return PartInstance(
        name=name, source_path=Path(f'{name}.kenforma'),
        part=object(), units=None)


def _assembly_shared(n, name, *, hidden=False, transparent=False):
    """O(1) construction: one proto aliased ``n`` times, plus one slot.

    A hidden / transparent file needs a distinct instance so the
    proto is not hidden in every slot.
    """
    assembly = Assembly(name=name)
    proto = _part_instance(f'{name}-proto')
    assembly._bind_visibility_clock(proto)
    instances = [proto] * n
    if hidden or transparent:
        extra = _part_instance(f'{name}-slot')
        extra._visibility_clock = assembly._visibility_clock
        extra._slot_index = 0
        instances = list(instances)
        instances[0] = extra
        assembly._instances = instances
        if hidden:
            extra.hidden = True
        if transparent:
            extra.transparency = 0.0
    else:
        assembly._instances = instances
    return assembly, instances


def _stub_load_view(n=2):
    """Enough of a GL viewport for unbound ``load_assembly``."""
    from tests._viewport_api import _ViewportApi

    view = _ViewportApi()
    view._compiler = SimpleNamespace(
        last_compile_stats=SimpleNamespace(update='rebuild'),
        last_bvh_nodes=_grid_ids(range(n)),
        last_instance_transforms=None,
        last_undrawn=[],
        update_assembly=lambda _a: '',
        _part_world_bbox=lambda _p, _t: AABB(
            min=[0.0, 0.0, 0.0], max=[0.1, 0.1, 0.1]),
    )
    view.update = lambda: None
    view._rebuild_shader = lambda: None
    view._frame_assembly_camera = lambda *_a, **_k: False
    view._would_refit = lambda _a: False
    view._first_paint_lod_wanted = lambda _a: False
    view.begin_interactive_lod = lambda **_k: False
    view._face_resolvers = {}
    view._edge_resolvers = {}
    view._resolver_part_tokens = {}
    view._part_name = ''
    view._sdf_glsl = ''
    view._last_upload_plan = None
    view._lod_skip_instances = None
    view._lod_live_ids = None
    view._lod_orbit_key = None
    view._material_uploaded = None
    view._selected_instance = -1
    view._selected_instance_count = 0
    view._bvh_uploaded = None
    view._transforms_uploaded = None
    view._transforms_pending = None
    view._bvh_nodes_pending = None
    view._hide_cache = None
    view._hidden_indices = ()
    view._hidden_vis_stamp = None
    view._hidden_sync_gen = None
    view._hidden_tlas_key = None
    view._hidden_source = None
    view._hidden_tlas_nodes = None
    view._visibility_generation = 0
    view._tlas_generation = 0
    view._assembly = None
    return view


def _median_ms(fn, repeats=REPEATS, setup=None):
    samples = []
    for _ in range(repeats):
        if setup is not None:
            setup()
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000.0)
    return statistics.median(samples), min(samples), max(samples)


def _reset_hide(view):
    view._hide_cache = None
    view._hidden_indices = ()
    view._hidden_vis_stamp = None
    view._hidden_sync_gen = None
    view._hidden_tlas_key = None
    view._hidden_source = None
    view._hidden_tlas_nodes = None
    view._visibility_generation = 0
    view._tlas_generation = 0


def _cprofile(label, fn):
    profiler = cProfile.Profile()
    profiler.enable()
    fn()
    profiler.disable()
    stream = io.StringIO()
    stats = pstats.Stats(profiler, stream=stream)
    stats.sort_stats('cumulative')
    stats.print_stats(PROFILE_TOP)
    print(f'cProfile {label}  (top {PROFILE_TOP} cumulative)')
    print(stream.getvalue().rstrip())
    print()


def main() -> int:
    proto = _inst()
    instances = [proto] * N
    nodes_a = _grid_ids((0, 1))
    nodes_b = _grid_ids((0, 1, 2))
    view = _view(nodes_a, instances)

    def _warm():
        _reset_hide(view)
        view._assembly = None
        view._bvh_nodes_pending = nodes_a
        view._assembly_instances = instances
        KenformaGLViewport.sync_product_hide(view)

    def first_walk():
        _reset_hide(view)
        view._assembly = None
        view._bvh_nodes_pending = nodes_a
        KenformaGLViewport.sync_product_hide(view)

    def before_refit():
        view._bvh_nodes_pending = nodes_b
        KenformaGLViewport.note_tlas_changed(view)
        KenformaGLViewport.note_visibility_changed(view)
        KenformaGLViewport.sync_product_hide(view)

    def after_refit():
        view._bvh_nodes_pending = nodes_b
        KenformaGLViewport.note_tlas_changed(view)
        KenformaGLViewport._sync_hide_after_load(view, rebuild=False)

    from kenforma.assembly import Assembly as _Asm
    assembly = _Asm(name='profile-1m')

    def after_pristine_load():
        _reset_hide(view)
        view._assembly = assembly
        view._bvh_nodes_pending = nodes_a
        KenformaGLViewport._sync_hide_after_load(
            view, n_parts=N, rebuild=True)

    hidden_drag = {'assembly': None, 'instances': None}
    trans_drag = {'assembly': None, 'instances': None}

    def _prepare_dirty_drag(store, *, hidden=False, transparent=False):
        first, insts = _assembly_shared(
            N, 'dirty-warm', hidden=hidden, transparent=transparent)
        _reset_hide(view)
        view._assembly = first
        view._bvh_nodes_pending = nodes_a
        view._assembly_instances = insts
        KenformaGLViewport.sync_product_hide(view)
        nxt, nxt_insts = _assembly_shared(
            N, 'dirty-next', hidden=hidden, transparent=transparent)
        view._assembly = nxt
        view._assembly_instances = nxt_insts
        store['assembly'] = nxt
        store['instances'] = nxt_insts

    def _warm_hidden():
        _prepare_dirty_drag(hidden_drag, hidden=True)

    def _warm_transparent():
        _prepare_dirty_drag(trans_drag, transparent=True)

    def before_hidden_refit():
        KenformaGLViewport.note_tlas_changed(view)
        KenformaGLViewport.note_visibility_changed(view)
        KenformaGLViewport.sync_product_hide(view)

    def after_hidden_refit():
        KenformaGLViewport.note_tlas_changed(view)
        KenformaGLViewport._sync_hide_after_load(view, rebuild=False)

    def after_transparent_refit():
        KenformaGLViewport.note_tlas_changed(view)
        KenformaGLViewport._sync_hide_after_load(view, rebuild=False)

    load_view = _stub_load_view(2)
    load_view._would_refit = lambda _a: True
    load_view._compiler.last_compile_stats = SimpleNamespace(update=REFIT)

    def _reset_load_view():
        _reset_hide(load_view)
        load_view._assembly = None
        load_view._assembly_instances = []
        load_view._assembly_materials = []
        load_view._assembly_transparencies = []
        load_view._assembly_bounds = []
        load_view._part_ref = None

    pristine_next = {'i': 0}
    hidden_next = {'i': 0}
    trans_next = {'i': 0}

    def first_load_e2e():
        _reset_load_view()
        asm, _insts = _assembly_shared(
            N, f'e2e-first-{pristine_next["i"]}')
        pristine_next['i'] += 1
        KenformaGLViewport.load_assembly(load_view, asm)

    def _warm_pristine_drag():
        _reset_load_view()
        first, _insts = _assembly_shared(N, 'e2e-pristine-warm')
        KenformaGLViewport.load_assembly(load_view, first)

    def pristine_drag_e2e():
        asm, _insts = _assembly_shared(
            N, f'e2e-pristine-{pristine_next["i"]}')
        pristine_next['i'] += 1
        KenformaGLViewport.load_assembly(load_view, asm)

    def _warm_hidden_drag_e2e():
        _reset_load_view()
        first, _insts = _assembly_shared(
            N, 'e2e-hidden-warm', hidden=True)
        KenformaGLViewport.load_assembly(load_view, first)

    def hidden_drag_e2e():
        asm, _insts = _assembly_shared(
            N, f'e2e-hidden-{hidden_next["i"]}', hidden=True)
        hidden_next['i'] += 1
        KenformaGLViewport.load_assembly(load_view, asm)

    def _warm_trans_drag_e2e():
        _reset_load_view()
        first, _insts = _assembly_shared(
            N, 'e2e-trans-warm', transparent=True)
        KenformaGLViewport.load_assembly(load_view, first)

    def trans_drag_e2e():
        asm, _insts = _assembly_shared(
            N, f'e2e-trans-{trans_next["i"]}', transparent=True)
        trans_next['i'] += 1
        KenformaGLViewport.load_assembly(load_view, asm)

    print(f'N = {N}  repeats = {REPEATS}')
    print()
    # Warm the import / first AABB build before any timed row.
    first_walk()

    rows = [
        ('first _product_hide_drawn (load walk)', first_walk, None),
        ('mate-drag refit BEFORE (bump + sync)', before_refit, _warm),
        ('mate-drag refit AFTER (_sync_hide_after_load)', after_refit, _warm),
        ('pristine load_assembly AFTER (seed, clock 0)',
         after_pristine_load, None),
        ('hidden-file drag BEFORE (bump + sync)',
         before_hidden_refit, _warm_hidden),
        ('hidden-file drag AFTER (_sync_hide_after_load)',
         after_hidden_refit, _warm_hidden),
        ('transparency-0 drag AFTER (_sync_hide_after_load)',
         after_transparent_refit, _warm_transparent),
        ('first load_assembly end-to-end', first_load_e2e, None),
        ('pristine drag load_assembly end-to-end',
         pristine_drag_e2e, _warm_pristine_drag),
        ('hidden-file drag load_assembly end-to-end',
         hidden_drag_e2e, _warm_hidden_drag_e2e),
        ('transparency-0 drag load_assembly end-to-end',
         trans_drag_e2e, _warm_trans_drag_e2e),
    ]
    print(f'{"path":<52} {"median_ms":>10} {"min_ms":>10} {"max_ms":>10}')
    print('-' * 84)
    for label, fn, setup in rows:
        if setup is not None:
            setup()
        fn()
        med, lo, hi = _median_ms(fn, setup=setup)
        print(f'{label:<52} {med:10.3f} {lo:10.3f} {hi:10.3f}')
    print()
    print('cProfile of load_assembly at N=1e6 (cloud box, not a laptop card)')
    print()

    def _case_a():
        _reset_load_view()
        asm, _insts = _assembly_shared(N, 'cprof-a')
        KenformaGLViewport.load_assembly(load_view, asm)

    def _case_b():
        nxt, _insts2 = _assembly_shared(N, 'cprof-b', hidden=True)
        KenformaGLViewport.load_assembly(load_view, nxt)

    def _case_c():
        nxt, _insts2 = _assembly_shared(N, 'cprof-c', transparent=True)
        KenformaGLViewport.load_assembly(load_view, nxt)

    def _warm_case_b():
        _reset_load_view()
        first, _insts = _assembly_shared(N, 'cprof-b-warm', hidden=True)
        KenformaGLViewport.load_assembly(load_view, first)

    def _warm_case_c():
        _reset_load_view()
        first, _insts = _assembly_shared(N, 'cprof-c-warm', transparent=True)
        KenformaGLViewport.load_assembly(load_view, first)

    # Warm compiler / viewport stubs so import noise is not the top line.
    _case_a()
    _cprofile('(a) pristine first load_assembly', _case_a)
    _warm_case_b()
    _cprofile('(b) hidden-file mate-drag load_assembly', _case_b)
    _warm_case_c()
    _cprofile('(c) transparency-0 mate-drag load_assembly', _case_c)

    print('Laptop fps stays QA1 --suite 1m-fps. Do not invent a card.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
