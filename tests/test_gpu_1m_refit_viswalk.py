"""#3113: mate-drag refit / load_assembly must not re-walk visibility.

#3104 keyed ``sync_product_hide`` on the visibility stamp so a compact
TLAS swap reuses the ``(drawn, mask)`` snapshot. ``load_assembly``
still bumped that stamp on every mate-drag refit, so the 1M Python
walk (~171 ms on this box) ran again even though nothing was hidden.

Chunk 1 (#3132) seeded a gen-0 clock and reused a same-object
snapshot. A file with any hide or ``transparency <= 0`` is then
generation > 0, so the seed missed and every drag frame walked N.
Chunk 2 patches O(k) dirty indices (previous hidden ∪ clock dirty)
across ``Assembly`` objects. Reverting ``_product_hide_drawn`` to a
full scan, or ``_bump_draw_state`` to ``clock.bump()`` with no
index, fails the hidden-file pin.

These pins are counts, not times, except the one ``timing``-marked
budget. The acceptance pin is a live mate-drag: ``load_assembly``
with a new gen-0 ``Assembly`` and a refit plan. Same-object snapshot
reuse is undo/reload only. Reverting ``_sync_hide_after_load`` to an
unconditional ``note_visibility_changed``, or calling
``_product_hidden`` on an already-bound slot, fails that pin.
"""

from __future__ import annotations

import inspect
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.bvh import AABB, BVHBuilder
from kenforma.ui.box_select import instance_is_drawn
from kenforma.ui.gl.viewport import KenformaGLViewport

# Same synthetic as tests/test_gpu_1m_hidewalk_fps.py.
_N = 1_000_000
_REFIT_BUDGET_MS = 40.0


def _grid_ids(ids, pitch=3.0):
    return BVHBuilder().build(
        [(i, AABB(min=[i * pitch, 0.0, 0.0],
                  max=[i * pitch + 0.1, 0.1, 0.1]))
         for i in ids])


def _inst(**kw):
    defaults = dict(
        part=object(), hidden=False, visible=True, transparency=1.0)
    defaults.update(kw)
    return SimpleNamespace(**defaults)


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
        _node_texture_builds=0,
        _bvh_uploaded='resident',
        _shader_builds=3,
        _orbit_fill_cache=None,
        _tlas_generation=0,
        _visibility_generation=0,
        _hidden_indices=(),
        _assembly=assembly,
    )


def _count_walks(monkeypatch):
    calls = {'n': 0, 'drawn': 0, 'hidden': 0}
    real_walk = KenformaGLViewport._product_hide_drawn
    real_drawn = instance_is_drawn
    from kenforma.assembly import PartInstance
    real_hidden = PartInstance._product_hidden

    def counting_walk(self):
        calls['n'] += 1
        return real_walk(self)

    def counting_drawn(inst):
        calls['drawn'] += 1
        return real_drawn(inst)

    def counting_hidden(self):
        calls['hidden'] += 1
        return real_hidden(self)

    monkeypatch.setattr(
        KenformaGLViewport, '_product_hide_drawn', counting_walk)
    monkeypatch.setattr(
        'kenforma.ui.box_select.instance_is_drawn', counting_drawn)
    monkeypatch.setattr(PartInstance, '_product_hidden', counting_hidden)
    return calls


def _mate_drag_refit(view, new_nodes):
    """Pose-only load_assembly tail: new TLAS list, same visibility.

    Does not copy ``_assembly_instances``: the snapshot keys on
    length and the clock object, not list identity. A 1M copy
    inside the timing loop was most of the 40 ms budget.
    """
    view._bvh_nodes_pending = new_nodes
    KenformaGLViewport.note_tlas_changed(view)
    KenformaGLViewport._sync_hide_after_load(view, rebuild=False)


def _brute_drawn(instances):
    """Full ``instance_is_drawn`` walk — the correctness oracle."""
    from kenforma.ui.box_select import instance_is_drawn as drawn
    flags = []
    for inst in instances:
        if inst is None or getattr(inst, 'part', None) is None:
            flags.append(True)
            continue
        flags.append(bool(drawn(inst)))
    return tuple(flags)


def _watched(n, name='refit-vis'):
    from kenforma.assembly import Assembly, PartInstance
    assembly = Assembly(name=name)
    instances = []
    for i in range(n):
        inst = PartInstance(
            name=f'p{i}', source_path=Path(f'p{i}.kenforma'),
            part=object(), units=None)
        assembly._bind_visibility_clock(inst)
        inst._slot_index = len(assembly._instances)
        assembly._instances.append(inst)
        instances.append(inst)
    return assembly, instances


def _watched_shared(n, name='refit-vis'):
    """One already-bound ``PartInstance`` aliased ``n`` times.

    Mate-drag ``_run_now`` builds a new ``Assembly`` each frame and
    ``insert`` binds the clock before ``load_assembly``. Construction
    is O(1) at N=1e6 so the pin counts the product loop, not alloc.
    """
    from kenforma.assembly import Assembly, PartInstance
    assembly = Assembly(name=name)
    proto = PartInstance(
        name='p0', source_path=Path('p0.kenforma'),
        part=object(), units=None)
    assembly._bind_visibility_clock(proto)
    instances = [proto] * n
    assembly._instances = list(instances)
    return assembly, instances


def _watched_one_dirty(n, *, hidden=False, transparent=False,
                       index=0, name='dirty-vis'):
    """``n`` slots, one distinct instance that is hidden or transparent.

    The other slots alias one already-bound proto so construction
    stays cheap at N=1e6. Hiding the proto would hide every slot.
    """
    from kenforma.assembly import Assembly, PartInstance
    assembly = Assembly(name=name)
    proto = PartInstance(
        name='p0', source_path=Path('p0.kenforma'),
        part=object(), units=None)
    assembly._bind_visibility_clock(proto)
    extra = PartInstance(
        name='p-dirty', source_path=Path('p-dirty.kenforma'),
        part=object(), units=None)
    extra._visibility_clock = assembly._visibility_clock
    extra._slot_index = index
    instances = [proto] * n
    instances = list(instances)
    instances[index] = extra
    assembly._instances = instances
    if hidden:
        extra.hidden = True
    if transparent:
        extra.transparency = 0.0
    return assembly, instances


def _stub_load_view(n):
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
    return view


class TestMateDragRefitDoesNotRewalk:

    def test_source_load_assembly_uses_the_incremental_sync(self):
        src = inspect.getsource(KenformaGLViewport.load_assembly)
        assert '_sync_hide_after_load' in src
        assert 'self.note_visibility_changed()' not in src

    def test_mate_drag_load_assembly_seeds_without_hidden_or_walk(
            self, monkeypatch):
        """Acceptance: live mate-drag. New gen-0 Assembly, refit plan.

        ``_on_mate_dragged`` → ``_run_now`` → ``load_assembly`` of a
        freshly constructed assembly. Snapshot reuse does not hit.
        Already-bound slots must not call ``_product_hidden``.
        """
        from kenforma.gpu.shape_match import REFIT

        calls = _count_walks(monkeypatch)
        view = _stub_load_view(2)
        view._would_refit = lambda _a: True
        view._compiler.last_compile_stats = SimpleNamespace(update=REFIT)

        first, _insts = _watched_shared(_N, name='drag-0')
        assert first._visibility_clock.generation == 0
        KenformaGLViewport.load_assembly(view, first)
        assert calls['n'] == 0
        assert calls['drawn'] == 0
        assert calls['hidden'] == 0
        assert view._hide_cache[1] is False
        assert len(view._hide_cache[0]) == _N
        assert all(view._hide_cache[0])

        second, _insts2 = _watched_shared(_N, name='drag-1')
        assert second._visibility_clock.generation == 0
        assert second._visibility_clock is not first._visibility_clock
        KenformaGLViewport.load_assembly(view, second)
        assert calls['n'] == 0
        assert calls['drawn'] == 0
        assert calls['hidden'] == 0
        assert view._hide_cache[0] == (True,) * _N

    def test_mate_drag_refit_does_not_walk_unchanged_instances(
            self, monkeypatch):
        calls = _count_walks(monkeypatch)
        proto = _inst()
        instances = [proto] * _N
        nodes_a = _grid_ids((0, 1))
        nodes_b = _grid_ids((0, 1, 2))
        view = _view(nodes_a, instances)
        KenformaGLViewport.sync_product_hide(view)
        assert calls['n'] == 1
        first_drawn = calls['drawn']
        assert first_drawn == _N

        _mate_drag_refit(view, nodes_b)
        assert calls['n'] == 1
        assert calls['drawn'] == first_drawn

        _mate_drag_refit(view, nodes_a)
        assert calls['n'] == 1
        assert calls['drawn'] == first_drawn

    def test_unconditional_visibility_bump_would_re_walk(self, monkeypatch):
        """The pre-#3113 load_assembly tail. The new helper must not."""
        calls = _count_walks(monkeypatch)
        proto = _inst()
        instances = [proto] * _N
        view = _view(_grid_ids((0, 1)), instances)
        KenformaGLViewport.sync_product_hide(view)
        assert calls['n'] == 1
        KenformaGLViewport.note_visibility_changed(view)
        KenformaGLViewport.sync_product_hide(view)
        assert calls['n'] == 2

    @pytest.mark.timing
    def test_mate_drag_refit_stays_under_budget(self):
        proto = _inst()
        instances = [proto] * _N
        nodes_a = _grid_ids((0, 1))
        nodes_b = _grid_ids((0, 1, 2))
        view = _view(nodes_a, instances)
        KenformaGLViewport.sync_product_hide(view)
        swaps = (nodes_b, nodes_a, nodes_b, nodes_a,
                 nodes_b, nodes_a, nodes_b, nodes_a)
        t0 = time.perf_counter()
        for nodes in swaps:
            _mate_drag_refit(view, nodes)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert elapsed_ms < _REFIT_BUDGET_MS, (
            f'{elapsed_ms:.3f} ms for {len(swaps)} mate-drag refits '
            f'at N={_N} (budget {_REFIT_BUDGET_MS:.1f} ms). '
            f'A hide-walk per refit is the #3113 regression.')


class TestHideAfterRefitMatchesFullWalk:

    def test_hide_after_refit_matches_brute_force(self, monkeypatch):
        calls = _count_walks(monkeypatch)
        instances = [_inst() for _ in range(16)]
        view = _view(_grid_ids(range(16)), instances)
        KenformaGLViewport.sync_product_hide(view)
        _mate_drag_refit(view, _grid_ids(range(16)))
        assert calls['n'] == 1

        instances[3].hidden = True
        KenformaGLViewport.note_visibility_changed(view)
        assert KenformaGLViewport.sync_product_hide(view) is True
        drawn, any_hidden, _n = KenformaGLViewport._product_hide_drawn(view)
        assert any_hidden is True
        assert drawn == _brute_drawn(instances)
        assert drawn[3] is False
        assert all(drawn[i] for i in range(16) if i != 3)
        leaves = {n.part_idx for n in view._hidden_tlas_nodes
                  if n.part_idx >= 0}
        assert 3 not in leaves
        assert 0 in leaves

    def test_hide_during_refit_matches_brute_force(self):
        instances = [_inst() for _ in range(8)]
        view = _view(_grid_ids(range(8)), instances)
        KenformaGLViewport.sync_product_hide(view)
        instances[1].hidden = True
        KenformaGLViewport.note_visibility_changed(view)
        _mate_drag_refit(view, _grid_ids((0, 1, 2, 3)))
        drawn = view._hide_cache[0]
        assert drawn == _brute_drawn(instances)
        assert drawn[1] is False
        leaves = {n.part_idx for n in view._hidden_tlas_nodes
                  if n.part_idx >= 0}
        assert 1 not in leaves

    def test_unhide_after_refit_matches_brute_force(self):
        instances = [_inst() for _ in range(8)]
        instances[2].hidden = True
        view = _view(_grid_ids(range(8)), instances)
        KenformaGLViewport.note_visibility_changed(view)
        KenformaGLViewport.sync_product_hide(view)
        _mate_drag_refit(view, _grid_ids(range(8)))
        instances[2].hidden = False
        KenformaGLViewport.note_visibility_changed(view)
        KenformaGLViewport.sync_product_hide(view)
        drawn = view._hide_cache[0]
        assert drawn == _brute_drawn(instances)
        assert all(drawn)
        assert view._hidden_tlas_nodes is None

    def test_watched_eye_flip_after_refit_matches_brute_force(self):
        assembly, instances = _watched(8)
        view = _view(_grid_ids(range(8)), instances, assembly)
        KenformaGLViewport.sync_product_hide(view)
        _mate_drag_refit(view, _grid_ids(range(8)))
        instances[4].visible = False
        assert KenformaGLViewport.sync_product_hide(view) is True
        drawn = view._hide_cache[0]
        assert drawn == _brute_drawn(instances)
        assert drawn[4] is False


class TestLoadAssemblyWalksAtMostOnce:

    def test_pristine_watched_load_seeds_without_walking(
            self, monkeypatch):
        calls = _count_walks(monkeypatch)
        assembly, _insts = _watched(4)
        proto = _inst()
        instances = [proto] * _N
        view = _view(_grid_ids((0, 1)), instances, assembly)
        KenformaGLViewport._sync_hide_after_load(
            view, n_parts=_N, rebuild=True)
        assert calls['n'] == 0
        assert calls['drawn'] == 0
        assert view._hide_cache[1] is False
        assert len(view._hide_cache[0]) == _N
        assert all(view._hide_cache[0])

    def test_load_then_refit_walks_at_most_once(self, monkeypatch):
        calls = _count_walks(monkeypatch)
        proto = _inst()
        instances = [proto] * _N
        nodes_a = _grid_ids((0, 1))
        view = _view(nodes_a, instances)
        KenformaGLViewport._sync_hide_after_load(view, rebuild=True)
        assert calls['n'] == 1
        _mate_drag_refit(view, _grid_ids((0, 1, 2)))
        assert calls['n'] == 1

    def test_spawn_rewalks_because_length_changed(self, monkeypatch):
        calls = _count_walks(monkeypatch)
        instances = [_inst() for _ in range(8)]
        view = _view(_grid_ids(range(8)), instances)
        KenformaGLViewport.sync_product_hide(view)
        assert calls['n'] == 1
        view._assembly_instances = instances + [_inst()]
        KenformaGLViewport._sync_hide_after_load(view, rebuild=False)
        assert calls['n'] == 2
        assert len(view._hide_cache[0]) == 9

    def test_a_foreign_clock_hidden_instance_is_not_seeded(self, monkeypatch):
        other, foreign = _watched(1, name='other')
        foreign[0].hidden = True
        assembly, instances = _watched(4, name='host')
        instances[0] = foreign[0]
        assembly._instances[0] = foreign[0]
        assert foreign[0]._visibility_clock is other._visibility_clock
        view = _stub_load_view(4)
        calls = _count_walks(monkeypatch)
        KenformaGLViewport.load_assembly(view, assembly)
        assert calls['n'] == 1
        drawn = view._hide_cache[0]
        assert drawn == _brute_drawn(view._assembly_instances)
        assert drawn[0] is False

    def test_pre_hidden_bind_is_not_seeded_as_all_drawn(self, monkeypatch):
        assembly, instances = _watched(4)
        instances[0].hidden = True
        instances[0]._visibility_clock = None
        view = _stub_load_view(4)
        calls = _count_walks(monkeypatch)
        KenformaGLViewport.load_assembly(view, assembly)
        assert calls['n'] == 1
        drawn = view._hide_cache[0]
        assert drawn == _brute_drawn(instances)
        assert drawn[0] is False

    def test_a_second_assembly_at_the_same_generation_does_not_reuse_the_mask(
            self, monkeypatch):
        # C1: stamp is (local, generation, clock). Two watched
        # assemblies at generation 1 with different slots hidden
        # must not share a mask on a non-rebuild sync.
        assembly_a, inst_a = _watched(4, name='hide-a')
        assembly_b, inst_b = _watched(4, name='hide-b')
        inst_a[2].hidden = True
        inst_b[0].hidden = True
        assert assembly_a._visibility_clock.generation == 1
        assert assembly_b._visibility_clock.generation == 1
        assert assembly_a._visibility_clock is not assembly_b._visibility_clock

        view = _view(_grid_ids(range(4)), inst_a, assembly_a)
        KenformaGLViewport.sync_product_hide(view)
        assert view._hide_cache[0] == _brute_drawn(inst_a)
        assert view._hide_cache[0][2] is False

        calls = _count_walks(monkeypatch)
        view._assembly = assembly_b
        view._assembly_instances = inst_b
        KenformaGLViewport._sync_hide_after_load(view, rebuild=False)
        assert calls['n'] == 1
        assert view._hide_cache[0] == _brute_drawn(inst_b)
        assert view._hide_cache[0][0] is False
        assert view._hide_cache[0][2] is True

    def test_a_new_pristine_assembly_seeds_instead_of_reusing(
            self, monkeypatch):
        # Mate-drag ``_run_now`` builds a new Assembly each frame.
        # Snapshot reuse cannot hit; the gen-0 seed is the fast path.
        assembly_a, inst_a = _watched(4, name='old')
        inst_a[1].hidden = True
        view = _view(_grid_ids(range(4)), inst_a, assembly_a)
        KenformaGLViewport.sync_product_hide(view)
        assert view._hide_cache[0][1] is False

        assembly_b, inst_b = _watched(4, name='drag')
        assert assembly_b._visibility_clock.generation == 0
        calls = _count_walks(monkeypatch)
        view._assembly = assembly_b
        view._assembly_instances = inst_b
        KenformaGLViewport._sync_hide_after_load(
            view, n_parts=4, rebuild=False)
        assert calls['n'] == 0
        assert view._hide_cache[0] == _brute_drawn(inst_b)
        assert all(view._hide_cache[0])

    def test_load_assembly_rebuild_then_refit_on_a_stub(self, monkeypatch):
        from kenforma.gpu.shape_match import REFIT

        assembly, instances = _watched(6)
        calls = _count_walks(monkeypatch)
        view = _stub_load_view(6)
        KenformaGLViewport.load_assembly(view, assembly)
        # Pristine watched load seeds; no instance_is_drawn walk.
        assert calls['n'] == 0
        assert view._hide_cache is not None
        assert view._hide_cache[1] is False

        view._compiler.last_compile_stats = SimpleNamespace(update=REFIT)
        view._would_refit = lambda _a: True
        instances[0].transform[0, 3] += 0.15
        KenformaGLViewport.load_assembly(view, assembly)
        assert calls['n'] == 0
        assert view._hide_cache[0] == _brute_drawn(instances)


# A full 1M walk is hundreds of milliseconds. Dirty-index must stay
# a small constant times the slots that actually moved.
_DIRTY_BUDGET = 8
_EQ_N = 32


class TestDirtyIndexWalkOnHiddenFile:

    def test_mate_drag_hidden_file_checks_only_dirty_slots(
            self, monkeypatch):
        """Acceptance: one hidden instance, new Assembly, REFIT plan."""
        from kenforma.gpu.shape_match import REFIT

        view = _stub_load_view(2)
        view._would_refit = lambda _a: True
        view._compiler.last_compile_stats = SimpleNamespace(update=REFIT)
        first, _insts = _watched_one_dirty(
            _N, hidden=True, name='hid-0')
        KenformaGLViewport.load_assembly(view, first)
        assert first._visibility_clock.generation >= 1
        assert view._hide_cache[0][0] is False

        second, _insts2 = _watched_one_dirty(
            _N, hidden=True, name='hid-1')
        assert second._visibility_clock is not first._visibility_clock
        calls = _count_walks(monkeypatch)
        KenformaGLViewport.load_assembly(view, second)
        assert calls['drawn'] <= _DIRTY_BUDGET
        assert calls['drawn'] < _N
        assert calls['hidden'] == 0
        assert view._hide_cache[0][0] is False
        assert view._hide_cache[1] is True
        assert view._hide_cache[0][1] is True
        assert view._hide_cache[0][_N - 1] is True

    def test_mate_drag_transparent_file_checks_only_dirty_slots(
            self, monkeypatch):
        from kenforma.gpu.shape_match import REFIT

        view = _stub_load_view(2)
        view._would_refit = lambda _a: True
        view._compiler.last_compile_stats = SimpleNamespace(update=REFIT)
        first, _insts = _watched_one_dirty(
            _N, transparent=True, name='tr-0')
        KenformaGLViewport.load_assembly(view, first)
        assert view._hide_cache[0][0] is False

        second, _insts2 = _watched_one_dirty(
            _N, transparent=True, name='tr-1')
        calls = _count_walks(monkeypatch)
        KenformaGLViewport.load_assembly(view, second)
        assert calls['drawn'] <= _DIRTY_BUDGET
        assert calls['drawn'] < _N
        assert calls['hidden'] == 0
        assert view._hide_cache[0][0] is False
        assert view._hide_cache[1] is True
        assert view._hide_cache[0][1] is True


class TestDirtyIndexMatchesBruteForce:

    def test_hide_moved_from_2_to_4_matches_brute(self, monkeypatch):
        assembly_a, inst_a = _watched(_EQ_N, name='hide-from')
        inst_a[2].hidden = True
        view = _view(_grid_ids(range(8)), inst_a, assembly_a)
        KenformaGLViewport.sync_product_hide(view)
        assert view._hide_cache[0][2] is False

        assembly_b, inst_b = _watched(_EQ_N, name='hide-to')
        inst_b[4].hidden = True
        calls = _count_walks(monkeypatch)
        view._assembly = assembly_b
        view._assembly_instances = inst_b
        KenformaGLViewport._sync_hide_after_load(view, rebuild=False)
        assert calls['drawn'] <= _DIRTY_BUDGET
        assert calls['drawn'] < _EQ_N
        drawn = view._hide_cache[0]
        assert drawn == _brute_drawn(inst_b)
        assert drawn[2] is True
        assert drawn[4] is False

    def test_unhide_one_of_two_matches_brute(self, monkeypatch):
        assembly_a, inst_a = _watched(_EQ_N, name='two-hid')
        inst_a[2].hidden = True
        inst_a[4].hidden = True
        view = _view(_grid_ids(range(8)), inst_a, assembly_a)
        KenformaGLViewport.sync_product_hide(view)

        assembly_b, inst_b = _watched(_EQ_N, name='one-hid')
        inst_b[4].hidden = True
        calls = _count_walks(monkeypatch)
        view._assembly = assembly_b
        view._assembly_instances = inst_b
        KenformaGLViewport._sync_hide_after_load(view, rebuild=False)
        assert calls['drawn'] <= _DIRTY_BUDGET
        drawn = view._hide_cache[0]
        assert drawn == _brute_drawn(inst_b)
        assert drawn[2] is True
        assert drawn[4] is False

    def test_unhide_all_seeds_and_matches_brute(self, monkeypatch):
        assembly_a, inst_a = _watched(_EQ_N, name='was-hid')
        inst_a[2].hidden = True
        view = _view(_grid_ids(range(8)), inst_a, assembly_a)
        KenformaGLViewport.sync_product_hide(view)

        assembly_b, inst_b = _watched(_EQ_N, name='now-open')
        assert assembly_b._visibility_clock.generation == 0
        calls = _count_walks(monkeypatch)
        view._assembly = assembly_b
        view._assembly_instances = inst_b
        KenformaGLViewport._sync_hide_after_load(
            view, n_parts=_EQ_N, rebuild=False)
        assert calls['n'] == 0
        assert calls['drawn'] == 0
        assert view._hide_cache[0] == _brute_drawn(inst_b)
        assert all(view._hide_cache[0])

    def test_transparency_zero_to_one_matches_brute(self, monkeypatch):
        assembly_a, inst_a = _watched(_EQ_N, name='tr-from')
        inst_a[3].transparency = 0.0
        inst_a[5].transparency = 0.0
        view = _view(_grid_ids(range(8)), inst_a, assembly_a)
        KenformaGLViewport.sync_product_hide(view)

        assembly_b, inst_b = _watched(_EQ_N, name='tr-to')
        inst_b[5].transparency = 0.0
        calls = _count_walks(monkeypatch)
        view._assembly = assembly_b
        view._assembly_instances = inst_b
        KenformaGLViewport._sync_hide_after_load(view, rebuild=False)
        assert calls['drawn'] <= _DIRTY_BUDGET
        drawn = view._hide_cache[0]
        assert drawn == _brute_drawn(inst_b)
        assert drawn[3] is True
        assert drawn[5] is False

    def test_eye_flip_matches_brute(self, monkeypatch):
        assembly_a, inst_a = _watched(_EQ_N, name='eye-a')
        inst_a[1].visible = False
        view = _view(_grid_ids(range(8)), inst_a, assembly_a)
        KenformaGLViewport.sync_product_hide(view)

        assembly_b, inst_b = _watched(_EQ_N, name='eye-b')
        inst_b[6].visible = False
        calls = _count_walks(monkeypatch)
        view._assembly = assembly_b
        view._assembly_instances = inst_b
        KenformaGLViewport._sync_hide_after_load(view, rebuild=False)
        assert calls['drawn'] <= _DIRTY_BUDGET
        drawn = view._hide_cache[0]
        assert drawn == _brute_drawn(inst_b)
        assert drawn[1] is True
        assert drawn[6] is False

    def test_spawn_rewalks_and_matches_brute(self, monkeypatch):
        assembly, instances = _watched(8, name='spawn')
        instances[1].hidden = True
        view = _view(_grid_ids(range(8)), instances, assembly)
        KenformaGLViewport.sync_product_hide(view)
        calls = _count_walks(monkeypatch)
        extra = _inst()
        view._assembly_instances = list(instances) + [extra]
        KenformaGLViewport._sync_hide_after_load(view, rebuild=False)
        # Length change: a full walk is allowed.
        assert calls['n'] == 1
        assert view._hide_cache[0] == _brute_drawn(
            view._assembly_instances)
        assert len(view._hide_cache[0]) == 9

    def test_delete_rewalks_and_matches_brute(self, monkeypatch):
        assembly, instances = _watched(8, name='delete')
        instances[1].hidden = True
        view = _view(_grid_ids(range(8)), instances, assembly)
        KenformaGLViewport.sync_product_hide(view)
        calls = _count_walks(monkeypatch)
        view._assembly_instances = instances[:-1]
        KenformaGLViewport._sync_hide_after_load(view, rebuild=False)
        assert calls['n'] == 1
        assert view._hide_cache[0] == _brute_drawn(
            view._assembly_instances)
        assert len(view._hide_cache[0]) == 7

    def test_c1_same_generation_different_clock_stays_correct(
            self, monkeypatch):
        """#3132 C1: generation alone must not reuse the mask."""
        assembly_a, inst_a = _watched(_EQ_N, name='c1-a')
        assembly_b, inst_b = _watched(_EQ_N, name='c1-b')
        inst_a[2].hidden = True
        inst_b[0].hidden = True
        assert assembly_a._visibility_clock.generation == 1
        assert assembly_b._visibility_clock.generation == 1
        assert assembly_a._visibility_clock is not assembly_b._visibility_clock

        view = _view(_grid_ids(range(8)), inst_a, assembly_a)
        KenformaGLViewport.sync_product_hide(view)
        assert view._hide_cache[0][2] is False

        calls = _count_walks(monkeypatch)
        view._assembly = assembly_b
        view._assembly_instances = inst_b
        KenformaGLViewport._sync_hide_after_load(view, rebuild=False)
        assert calls['n'] == 1
        assert calls['drawn'] <= _DIRTY_BUDGET
        drawn = view._hide_cache[0]
        assert drawn == _brute_drawn(inst_b)
        assert drawn[0] is False
        assert drawn[2] is True
