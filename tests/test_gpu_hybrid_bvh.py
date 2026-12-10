"""
tests/test_gpu_hybrid_bvh.py
============================
Instanced BLAS reuse (#2765 / G24). CPU only: no GL, no ``gpu``
marker, no display.

Main-equivalent arm (``share='id'``): one local AABB per
``id(part)`` — what ``_world_bboxes_for_instances`` did on main.
New arm (``share='key'``): merge objects whose *live* feature-tree
hash matches. ``share='none'`` (one AABB per job) is not a main
path; it is only a labelled control.

The real new behaviour is clone / pinned-copy sharing. A 128-instance
grid of one ``Part`` already did one extent walk on main. Gates are
counts and bytes, not a tight millisecond bound. See
``docs/design/gpu-hybrid-bvh.md``.
"""

from __future__ import annotations

import types

import numpy as np
import pytest

from kenforma.gpu import hybrid_bvh as hb
from kenforma.gpu.orbit_select import pick_instance_along_ray
from kenforma.gpu.shape_match import instance_shape_key
from kenforma.ui.gl.compiler import BVH_THRESHOLD, GlslSdfCompiler


N_REPEAT = 32
N_METRIC = 128
PITCH = 0.050


def _plate(name='Pad', *, side_mm=20.0, thick_mm=4.0):
    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, mm

    part = Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    side = side_mm * mm
    zero = 0.0 * mm
    thick = thick_mm * mm

    @part.sketch(part.XY_plane)
    def pad_profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='pad_outline',
        )
        return sk

    part.extrude(pad_profile, depth=thick, name='Pad')
    return part


def _undrawn_boss():
    """One extrude the GLSL compiler leaves undrawn (polyline + circle)."""
    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, mm

    part = Part(
        name='wing',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        s.polyline(
            [(0 * mm, 0 * mm), (30 * mm, 0 * mm),
             (30 * mm, 20 * mm), (0 * mm, 20 * mm)],
        )
        c = s.point(10 * mm, 8 * mm, name='c')
        s.circle(c, 3 * mm)
        return s

    part.extrude(sk, depth=5 * mm, name='Boss')
    return part


def _with_depth(part, depth_si):
    """Clone whose first extrude depth changed. Source untouched."""
    clone = part.independent_copy()
    for feat in clone.features:
        if feat.kind in ('extrude', 'cut_extrude') and 'depth_si' in feat.params:
            feat.params['depth_si'] = float(depth_si)
            return clone
    raise AssertionError(f'{part.name} has no extrude depth to edit')


def _placed_job(slot, part, col, row, *, pitch=PITCH, origin=(0.0, 0.0, 0.0),
                rotate=0.0):
    """One ``(slot, part, transform)`` job. ``slot`` is the instance id."""
    ox, oy, oz = origin
    T = np.eye(4)
    T[0, 3] = ox + col * pitch
    T[1, 3] = oy + row * pitch
    T[2, 3] = oz
    if rotate:
        c, s = float(np.cos(rotate)), float(np.sin(rotate))
        T[0, 0] = c
        T[0, 1] = -s
        T[1, 0] = s
        T[1, 1] = c
    return (int(slot), part, T)


def _grid_from_parts(parts, *, slot0=0, pitch=PITCH, rotate=False):
    """One job per part. ``slot = slot0 + job_i`` (may differ from job_i)."""
    n = len(parts)
    side = max(1, int(np.ceil(np.sqrt(n))))
    jobs = []
    for job_i, part in enumerate(parts):
        col, row = job_i % side, job_i // side
        ang = (job_i * np.pi / 8.0) if rotate else 0.0
        jobs.append(_placed_job(
            slot0 + job_i, part, col, row, pitch=pitch, rotate=ang))
    return jobs


def _one_part_grid(part, n, **kwargs):
    return _grid_from_parts([part] * n, **kwargs)


def _clone_grid(seed, n, **kwargs):
    return _grid_from_parts(
        [seed.independent_copy() for _ in range(n)], **kwargs)


def _distinct_grid(n, **kwargs):
    """n distinct solids (depth steps). Must not share a BLAS."""
    seed = _plate()
    parts = [_with_depth(seed, 0.004 + k * 1.0e-4) for k in range(n)]
    return _grid_from_parts(parts, **kwargs)


def _assembly_from_jobs(jobs):
    insts = [
        types.SimpleNamespace(part=part, transform=T)
        for _slot, part, T in jobs
    ]
    return types.SimpleNamespace(instances=insts, name='hybrid-grid')


def _mixed_empty_slot_assembly(part):
    """Four slots: filled, vacant, filled, vacant (QA #3012)."""
    t1 = np.eye(4)
    t1[0, 3] = PITCH
    t2 = np.eye(4)
    t2[0, 3] = 2.0 * PITCH
    return types.SimpleNamespace(
        name='empty-slot',
        instances=[
            types.SimpleNamespace(part=part, transform=np.eye(4)),
            types.SimpleNamespace(part=None, transform=np.eye(4)),
            types.SimpleNamespace(part=part, transform=t1),
            types.SimpleNamespace(part=None, transform=t2),
        ],
    )


def _assert_snapshot_equals_fingerprints(compiler, assembly):
    """``compile_assembly`` snapshot must match ``_slot_fingerprints``."""
    keys, xforms = GlslSdfCompiler._slot_fingerprints(assembly)
    assert compiler._last_keys == keys
    stored = compiler._last_world_transforms
    assert stored is not None
    assert len(stored) == len(xforms)
    for left, right in zip(stored, xforms):
        if left is None or right is None:
            assert left is None and right is None
        else:
            np.testing.assert_allclose(left, right, atol=1e-12)
    return keys, xforms


def _fixed_rays(jobs):
    """Down-onto-pad rays, then +X side rays, then misses.

    All downs are first so a slice ``[:N]`` is one hit per job, in
    job-list order. The hit *slot* is ``jobs[i][0]``, not ``i``.
    """
    downs = []
    sides = []
    for _slot, _part, T in jobs:
        cx = float(T[0, 3]) + 0.010
        cy = float(T[1, 3]) + 0.010
        cz = float(T[2, 3]) + 0.002
        downs.append(((cx, cy, cz + 0.20), (0.0, 0.0, -1.0)))
        # Just outside this pad's +X face (20 mm + a few mm). The
        # neighbour at +pitch sits behind the origin.
        sides.append(((float(T[0, 3]) + 0.030, cy, cz), (-1.0, 0.0, 0.0)))
    misses = [
        ((50.0, 50.0, 50.0), (0.0, 0.0, -1.0)),
        ((-2.0, -2.0, 0.5), (0.0, 1.0, 0.0)),
    ]
    return downs + sides + misses


def _fixed_points(jobs):
    pts = []
    for _slot, _part, T in jobs:
        pts.append((
            float(T[0, 3]) + 0.010,
            float(T[1, 3]) + 0.010,
            float(T[2, 3]) + 0.002,
        ))
    pts.append((50.0, 50.0, 50.0))
    return pts


def _assert_boxes_match_per_row(jobs, scene, compiler):
    for job_i, (slot, part, T) in enumerate(jobs):
        expect = compiler._part_world_bbox(part, T)
        assert slot == jobs[job_i][0]
        assert scene.world_mins[job_i] == pytest.approx(expect.min, abs=1e-12)
        assert scene.world_maxs[job_i] == pytest.approx(expect.max, abs=1e-12)


class TestNoPublicApi:
    def test_gpu_package_does_not_export_hybrid_bvh(self):
        import kenforma.gpu as gpu
        assert 'hybrid_bvh' not in gpu.__all__
        assert not hasattr(gpu, '_build_instanced_tlas')
        assert not hasattr(gpu, '_InstancedScene')
        assert not hasattr(gpu, '_live_key_batch')
        assert not hasattr(gpu, '_live_shape_key')


class TestWorldBoxesMatchPerRow:
    """Compiler hook still matches ``_part_world_bbox`` per slot."""

    def test_shared_boxes_match_the_per_instance_path(self):
        part = _plate()
        jobs = _one_part_grid(part, N_REPEAT)
        compiler = GlslSdfCompiler()
        shared = compiler._world_bboxes_for_instances(jobs)
        naive = [
            (slot, compiler._part_world_bbox(part, T))
            for slot, part, T in jobs
        ]
        assert len(shared) == len(naive)
        for (s0, a), (s1, b) in zip(shared, naive):
            assert s0 == s1
            assert a.min == pytest.approx(b.min, abs=1e-12)
            assert a.max == pytest.approx(b.max, abs=1e-12)


class TestIdentityVsMainEquivalent:
    """Pick / point / face ids match main's ``id(part)`` arm."""

    def test_one_part_grid_matches_main_id_arm(self):
        """Same object N times: main already shared. New must match."""
        assert N_REPEAT > BVH_THRESHOLD
        part = _plate()
        jobs = _one_part_grid(part, N_REPEAT)
        compiler = GlslSdfCompiler()
        main = hb._build_instanced_tlas(
            jobs, compiler._part_local_extents, share=hb.SHARE_ID)
        new = hb._build_instanced_tlas(
            jobs, compiler._part_local_extents, share=hb.SHARE_KEY)
        assert main.share == hb.SHARE_ID
        assert new.share == hb.SHARE_KEY
        assert main.n_blas == new.n_blas == 1
        assert main.extent_walks == new.extent_walks == 1
        np.testing.assert_allclose(new.world_mins, main.world_mins)
        np.testing.assert_allclose(new.world_maxs, main.world_maxs)
        rays = _fixed_rays(jobs)
        assert hb._ray_hits(new, rays) == hb._ray_hits(main, rays)
        pts = _fixed_points(jobs)
        assert hb._point_hits(new, pts) == hb._point_hits(main, pts)

        compiler.compile_assembly(_assembly_from_jobs(jobs))
        assert compiler.last_bvh_nodes is not None
        for (ro, rd), (slot, _face) in zip(rays, hb._ray_hits(new, rays)):
            assert pick_instance_along_ray(
                compiler.last_bvh_nodes, ro, rd) == slot

    def test_share_none_is_not_main_on_a_one_part_grid(self):
        """``share='none'`` is a labelled control, not main's grouping."""
        part = _plate()
        jobs = _one_part_grid(part, N_REPEAT)
        compiler = GlslSdfCompiler()
        none = hb._build_instanced_tlas(
            jobs, compiler._part_local_extents, share=hb.SHARE_NONE)
        main = hb._build_instanced_tlas(
            jobs, compiler._part_local_extents, share=hb.SHARE_ID)
        assert none.share == hb.SHARE_NONE
        assert none.n_blas == N_REPEAT
        assert main.n_blas == 1

    def test_face_labels_use_the_job_slot_not_the_list_index(self):
        part = _plate()
        slot0 = 10
        jobs = _one_part_grid(part, N_REPEAT, slot0=slot0)
        compiler = GlslSdfCompiler()
        scene = hb._build_instanced_tlas(
            jobs, compiler._part_local_extents, share=hb.SHARE_KEY)
        n = len(jobs)
        down = hb._ray_hits(scene, _fixed_rays(jobs)[:n])
        side = hb._ray_hits(scene, _fixed_rays(jobs)[n:2 * n])
        for job_i, (slot, face) in enumerate(down):
            assert slot == jobs[job_i][0] == slot0 + job_i
            assert face == 'Pad.top'
        for job_i, (slot, face) in enumerate(side):
            assert slot == jobs[job_i][0] == slot0 + job_i
            assert face == 'Pad.side_0'

    def test_cloned_parts_share_one_blas_against_main_id_arm(self):
        seed = _plate()
        jobs = _clone_grid(seed, 8)
        compiler = GlslSdfCompiler()
        new = hb._build_instanced_tlas(
            jobs, compiler._part_local_extents, share=hb.SHARE_KEY)
        main = hb._build_instanced_tlas(
            jobs, compiler._part_local_extents, share=hb.SHARE_ID)
        assert new.n_blas == 1
        assert main.n_blas == 8
        _assert_boxes_match_per_row(jobs, new, compiler)
        _assert_boxes_match_per_row(jobs, main, compiler)
        rays = _fixed_rays(jobs)
        assert hb._ray_hits(new, rays) == hb._ray_hits(main, rays)

    def test_rotated_clones_share_one_blas(self):
        seed = _plate()
        jobs = _clone_grid(seed, 8, rotate=True)
        compiler = GlslSdfCompiler()
        new = hb._build_instanced_tlas(
            jobs, compiler._part_local_extents, share=hb.SHARE_KEY)
        main = hb._build_instanced_tlas(
            jobs, compiler._part_local_extents, share=hb.SHARE_ID)
        assert new.n_blas == 1
        assert main.n_blas == 8
        _assert_boxes_match_per_row(jobs, new, compiler)
        rays = _fixed_rays(jobs)
        assert hb._ray_hits(new, rays) == hb._ray_hits(main, rays)


class TestFalseShare:
    """Different solids must not collapse to one BLAS."""

    def test_depth_or_sketch_clone_is_two_blas(self):
        seed = _plate(side_mm=20.0, thick_mm=4.0)
        deeper = _with_depth(seed, 0.008)
        wider = _plate(side_mm=30.0, thick_mm=4.0)
        T0 = np.eye(4)
        T1 = np.eye(4)
        T1[0, 3] = PITCH
        T2 = np.eye(4)
        T2[1, 3] = PITCH
        jobs = [(0, seed, T0), (1, deeper, T1), (2, wider, T2)]
        compiler = GlslSdfCompiler()
        new = hb._build_instanced_tlas(
            jobs, compiler._part_local_extents, share=hb.SHARE_KEY)
        assert new.n_blas == 3
        _assert_boxes_match_per_row(jobs, new, compiler)
        shared = compiler._world_bboxes_for_instances(jobs)
        for (slot, box), (want_slot, part, T) in zip(shared, jobs):
            expect = compiler._part_world_bbox(part, T)
            assert slot == want_slot
            assert box.min == pytest.approx(expect.min, abs=1e-12)
            assert box.max == pytest.approx(expect.max, abs=1e-12)

    def test_stale_stored_geometry_hash_does_not_share(self):
        """A stuffed ``geometry_hash`` must not freeze the share key.

        ``Part.geometry_hash`` is a live property, so the stale
        branch is a wrapper (or pin stub) whose instance attribute
        hides it. ``instance_shape_key`` then false-shares;
        ``_live_shape_key`` must not.
        """
        a = _plate()
        b = _with_depth(a, 0.008)
        stale = 'sha256:stale-shared'

        class _StaleHashPart:
            def __init__(self, part, frozen):
                self._part = part
                self.geometry_hash = frozen
                self.name = part.name

            def __getattr__(self, name):
                return getattr(self._part, name)

        wa, wb = _StaleHashPart(a, stale), _StaleHashPart(b, stale)
        assert instance_shape_key(wa) == instance_shape_key(wb) == f'hash:{stale}'
        T1 = np.eye(4)
        T1[0, 3] = PITCH
        jobs = [(0, wa, np.eye(4)), (1, wb, T1)]
        compiler = GlslSdfCompiler()
        new = hb._build_instanced_tlas(
            jobs, compiler._part_local_extents, share=hb.SHARE_KEY)
        assert new.n_blas == 2
        _assert_boxes_match_per_row(jobs, new, compiler)

    def test_hash_raise_with_stale_geometry_hash_does_not_share(
            self, monkeypatch):
        """If ``part_geometry_hash`` raises, do not use a stale hash.

        ``instance_shape_key`` would still return the stuffed
        ``geometry_hash`` and false-share. The raise fallback is
        ``id(part)``, so the two objects must not share.
        """
        a = _plate()
        b = _with_depth(a, 0.008)
        stale = 'sha256:stale-shared'

        class _StaleHashPart:
            def __init__(self, part, frozen):
                self._part = part
                self.geometry_hash = frozen
                self.name = part.name

            def __getattr__(self, name):
                return getattr(self._part, name)

        wa, wb = _StaleHashPart(a, stale), _StaleHashPart(b, stale)
        assert instance_shape_key(wa) == instance_shape_key(wb) == f'hash:{stale}'

        def _raise(_part):
            raise RuntimeError('part_geometry_hash refused')

        monkeypatch.setattr(
            'kenforma.geometry.part_geometry_hash', _raise)
        with pytest.raises(RuntimeError, match='refused'):
            from kenforma.geometry import part_geometry_hash
            part_geometry_hash(wa)

        T1 = np.eye(4)
        T1[0, 3] = PITCH
        jobs = [(0, wa, np.eye(4)), (1, wb, T1)]
        compiler = GlslSdfCompiler()
        new = hb._build_instanced_tlas(
            jobs, compiler._part_local_extents, share=hb.SHARE_KEY)
        assert new.n_blas == 2
        assert new.hash_calls == 0
        key_a, hashed_a = hb._live_shape_key(wa)
        key_b, hashed_b = hb._live_shape_key(wb)
        assert hashed_a is False and hashed_b is False
        assert key_a == f'id:{id(wa)}'
        assert key_b == f'id:{id(wb)}'
        assert key_a != key_b
        _assert_boxes_match_per_row(jobs, new, compiler)


class TestMetricAgainstMainIdArm:
    """CI-measurable vs main's ``id(part)`` grouping. Counts and bytes."""

    def test_one_part_grid_is_already_one_walk_on_main(self):
        """Honesty pin: this scene is not the new win."""
        part = _plate()
        jobs = _one_part_grid(part, N_METRIC)
        compiler = GlslSdfCompiler()
        main = hb._build_instanced_tlas(
            jobs, compiler._part_local_extents, share=hb.SHARE_ID)
        new = hb._build_instanced_tlas(
            jobs, compiler._part_local_extents, share=hb.SHARE_KEY)
        assert main.n_blas == new.n_blas == 1
        assert main.extent_walks == new.extent_walks == 1
        assert main.blas_bytes == new.blas_bytes == hb._AABB_BYTES

    def test_clone_grid_shared_blas_bytes_are_not_worse_than_main_id(self):
        n = N_METRIC
        seed = _plate()
        jobs = _clone_grid(seed, n)
        compiler = GlslSdfCompiler()
        main = hb._build_instanced_tlas(
            jobs, compiler._part_local_extents, share=hb.SHARE_ID)
        new = hb._build_instanced_tlas(
            jobs, compiler._part_local_extents, share=hb.SHARE_KEY)
        assert main.n_blas == n
        assert new.n_blas == 1
        assert new.blas_bytes <= main.blas_bytes
        assert new.blas_bytes == 1 * hb._AABB_BYTES
        assert main.blas_bytes == n * hb._AABB_BYTES
        assert new.extent_walks <= main.extent_walks
        assert new.extent_walks == 1
        assert main.extent_walks == n
        _assert_boxes_match_per_row(jobs, new, compiler)

    def test_distinct_parts_hash_once_per_object(self):
        """No-share cost: one ``part_geometry_hash`` per distinct object."""
        n = N_METRIC
        jobs = _distinct_grid(n)
        compiler = GlslSdfCompiler()
        main = hb._build_instanced_tlas(
            jobs, compiler._part_local_extents, share=hb.SHARE_ID)
        new = hb._build_instanced_tlas(
            jobs, compiler._part_local_extents, share=hb.SHARE_KEY)
        assert main.n_blas == new.n_blas == n
        assert main.extent_walks == new.extent_walks == n
        assert main.hash_calls == 0
        assert new.hash_calls == n
        _assert_boxes_match_per_row(jobs, new, compiler)


def _count_compile(compiler):
    """Wrap ``compiler.compile`` and return a ``{'n': int}`` counter."""
    n = {'n': 0}
    orig = compiler.compile

    def counted(part, *args, **kwargs):
        n['n'] += 1
        return orig(part, *args, **kwargs)

    compiler.compile = counted  # type: ignore[method-assign]
    return n


class TestCompileAssemblySharesLiveKey:
    """G24 product path: clones compile once, like one Part × N."""

    def test_clone_grid_compiles_once_like_one_object(self):
        n = N_METRIC
        seed = _plate()
        one = GlslSdfCompiler()
        n_one = _count_compile(one)
        src_one = one.compile_assembly(_assembly_from_jobs(_one_part_grid(seed, n)))
        clones = GlslSdfCompiler()
        n_clones = _count_compile(clones)
        src_clones = clones.compile_assembly(
            _assembly_from_jobs(_clone_grid(seed, n)))
        print(
            f'G24_COMPILE one={n_one["n"]} clones={n_clones["n"]} '
            f'distinct_one={one.last_compile_stats.distinct_shapes} '
            f'distinct_clones={clones.last_compile_stats.distinct_shapes}',
            flush=True)
        assert n_one['n'] == 1
        assert n_clones['n'] == n_one['n']
        assert one.last_compile_stats.distinct_shapes == 1
        assert clones.last_compile_stats.distinct_shapes == 1
        assert one.last_compile_stats.instance_count == n
        assert clones.last_compile_stats.instance_count == n
        assert src_one == src_clones

    def test_distinct_solids_still_compile_each(self):
        n = 8
        jobs = _distinct_grid(n)
        compiler = GlslSdfCompiler()
        n_compile = _count_compile(compiler)
        compiler.compile_assembly(_assembly_from_jobs(jobs))
        assert n_compile['n'] == n
        assert compiler.last_compile_stats.distinct_shapes == n

    def test_stale_hash_wrappers_do_not_share_partdef(self):
        a = _plate()
        b = _with_depth(a, 0.008)
        stale = 'sha256:stale-shared'

        class _StaleHashPart:
            def __init__(self, part, frozen):
                self._part = part
                self.geometry_hash = frozen
                self.name = part.name

            def __getattr__(self, name):
                return getattr(self._part, name)

        wa, wb = _StaleHashPart(a, stale), _StaleHashPart(b, stale)
        T1 = np.eye(4)
        T1[0, 3] = PITCH
        jobs = [(0, wa, np.eye(4)), (1, wb, T1)]
        compiler = GlslSdfCompiler()
        n_compile = _count_compile(compiler)
        compiler.compile_assembly(_assembly_from_jobs(jobs))
        assert n_compile['n'] == 2
        assert compiler.last_compile_stats.distinct_shapes == 2

    def test_named_clones_each_get_an_undrawn_row(self):
        """Differently named clones share one compile() and each get a row."""
        seed = _undrawn_boss()
        left = seed.independent_copy()
        right = seed.independent_copy()
        key_l, hashed_l = hb._live_shape_key(left)
        key_r, hashed_r = hb._live_shape_key(right)
        assert hashed_l and hashed_r
        assert key_l == key_r
        T1 = np.eye(4)
        T1[0, 3] = PITCH
        scene = types.SimpleNamespace(
            name='wings',
            instances=[
                types.SimpleNamespace(
                    name='wing_l', part=left, transform=np.eye(4)),
                types.SimpleNamespace(
                    name='wing_r', part=right, transform=T1),
            ],
        )
        compiler = GlslSdfCompiler()
        n_compile = _count_compile(compiler)
        compiler.compile_assembly(scene)
        assert n_compile['n'] == 1
        names = [item[0] for item in compiler.last_undrawn]
        assert names == ['wing_l.Boss', 'wing_r.Boss']
        assert all(item[1] == 'extrude' for item in compiler.last_undrawn)

    def test_display_attrs_are_not_in_the_shared_partdef(self):
        """Material and face colour are not hashed and not in the GLSL."""
        from kenforma.part import Material

        steel = _plate().independent_copy()
        painted = steel.independent_copy()
        steel.material = Material.steel()
        painted.named_face('Pad.top').set_color('#ff0000')
        key_s, hashed_s = hb._live_shape_key(steel)
        key_p, hashed_p = hb._live_shape_key(painted)
        assert hashed_s and hashed_p
        assert key_s == key_p
        T1 = np.eye(4)
        T1[0, 3] = PITCH
        compiler = GlslSdfCompiler()
        n_compile = _count_compile(compiler)
        src = compiler.compile_assembly(
            _assembly_from_jobs([(0, steel, np.eye(4)), (1, painted, T1)]))
        assert n_compile['n'] == 1
        assert compiler.last_compile_stats.distinct_shapes == 1
        assert 'sdf_partdef_1' not in src
        assert '#ff0000' not in src
        assert 'Steel 4130' not in src
        assert 'ff0000' not in src.lower()


def _count_geometry_hashes(fn):
    """Count ``part_geometry_hash`` while ``fn`` runs."""
    import kenforma.geometry as geom
    n = {'n': 0}
    orig = geom.part_geometry_hash

    def counted(part, *a, **k):
        n['n'] += 1
        return orig(part, *a, **k)

    geom.part_geometry_hash = counted
    try:
        fn()
    finally:
        geom.part_geometry_hash = orig
    return n['n']


class TestLiveKeyOncePerObject:
    """G24 leftover: one live hash per unique Part per compile.

    #2975 already shared ``compile()``. The leftover was four more
    walks (undrawn, world boxes, fingerprints) via
    ``instance_shape_key`` / ``Part.geometry_hash``. Counts, not a
    tight millisecond bound. GLSL identity is the render pin.
    """

    def test_clone_grid_hashes_once_per_object(self):
        n = N_METRIC
        seed = _plate()
        one_asm = _assembly_from_jobs(_one_part_grid(seed, n))
        clone_asm = _assembly_from_jobs(_clone_grid(seed, n))

        def run_one():
            return GlslSdfCompiler().compile_assembly(one_asm)

        def run_clones():
            return GlslSdfCompiler().compile_assembly(clone_asm)

        src_one = run_one()
        src_clones = run_clones()
        h_one = _count_geometry_hashes(run_one)
        h_clones = _count_geometry_hashes(run_clones)
        print(
            f'G24_LIVE_KEY one_hashes={h_one} clone_hashes={h_clones} '
            f'glsl_equal={src_one == src_clones}',
            flush=True)
        assert src_one == src_clones
        assert h_one == 1
        assert h_clones == n
        one = GlslSdfCompiler()
        clones = GlslSdfCompiler()
        one.compile_assembly(one_asm)
        clones.compile_assembly(clone_asm)
        assert one.last_compile_stats.distinct_shapes == 1
        assert clones.last_compile_stats.distinct_shapes == 1
        assert one.last_sdf_glsl == clones.last_sdf_glsl

    def test_distinct_solids_still_hash_each(self):
        n = 8
        jobs = _distinct_grid(n)
        compiler = GlslSdfCompiler()
        n_hash = _count_geometry_hashes(
            lambda: compiler.compile_assembly(_assembly_from_jobs(jobs)))
        assert n_hash == n
        assert compiler.last_compile_stats.distinct_shapes == n

    def test_stale_hash_fingerprints_do_not_share(self):
        """``_slot_fingerprints`` must not use a stuffed geometry_hash."""
        a = _plate()
        b = _with_depth(a, 0.008)
        stale = 'sha256:stale-shared'

        class _StaleHashPart:
            def __init__(self, part, frozen):
                self._part = part
                self.geometry_hash = frozen
                self.name = part.name

            def __getattr__(self, name):
                return getattr(self._part, name)

        wa, wb = _StaleHashPart(a, stale), _StaleHashPart(b, stale)
        assert instance_shape_key(wa) == instance_shape_key(wb) == f'hash:{stale}'
        T1 = np.eye(4)
        T1[0, 3] = PITCH
        asm = _assembly_from_jobs([(0, wa, np.eye(4)), (1, wb, T1)])
        keys, _xforms = GlslSdfCompiler._slot_fingerprints(asm)
        assert keys[0] != keys[1]
        assert keys[0] == hb._live_shape_key(wa)[0]
        assert keys[1] == hb._live_shape_key(wb)[0]
        compiler = GlslSdfCompiler()
        compiler.compile_assembly(asm)
        assert compiler.last_compile_stats.distinct_shapes == 2
        assert set(compiler._undrawn_by_key) == {keys[0], keys[1]}

    def test_live_key_batch_is_reentrant(self):
        part = _plate()
        with hb._live_key_batch() as outer:
            first, hashed = hb._live_shape_key(part)
            assert hashed is True
            with hb._live_key_batch() as inner:
                assert inner is outer
                again, hashed_again = hb._live_shape_key(part)
            assert again == first
            assert hashed_again is False
        after, hashed_after = hb._live_shape_key(part)
        assert after == first
        assert hashed_after is True

    def test_empty_slot_snapshot_matches_slot_fingerprints(self):
        """#3012 / #2999 N1: vacant slots stay ``'empty'`` in both builders.

        ``compile_assembly`` writes the snapshot itself. If it keyed a
        vacant slot as ``'empty1'`` (or omitted it), ``_last_keys``
        would drift from ``_slot_fingerprints`` and every later
        ``update_assembly`` would REBUILD. QA's four-instance check.
        """
        from kenforma.gpu.shape_match import REFIT, REUSE

        part = _plate()
        asm = _mixed_empty_slot_assembly(part)
        compiler = GlslSdfCompiler()
        src = compiler.compile_assembly(asm)
        keys, _xforms = _assert_snapshot_equals_fingerprints(compiler, asm)
        assert keys.count('empty') == 2
        assert 'empty1' not in keys
        assert keys[1] == keys[3] == 'empty'
        assert keys[0] == keys[2]
        assert keys[0] != 'empty'
        assert compiler.last_compile_stats.distinct_shapes == 1

        src_reuse = compiler.update_assembly(asm)
        assert compiler.last_compile_stats.update == REUSE
        assert src_reuse == src
        _assert_snapshot_equals_fingerprints(compiler, asm)

        vacant_only = _mixed_empty_slot_assembly(part)
        vacant_only.instances[1].transform = np.array(
            vacant_only.instances[1].transform, dtype=float, copy=True)
        vacant_only.instances[1].transform[0, 3] += PITCH
        occupied_before = (keys[0], keys[2])
        src_vacant = compiler.update_assembly(vacant_only)
        vacant_keys, _vacant_xforms = _assert_snapshot_equals_fingerprints(
            compiler, vacant_only)
        assert vacant_keys[0] == occupied_before[0]
        assert vacant_keys[2] == occupied_before[1]
        assert vacant_keys[1] == vacant_keys[3] == 'empty'
        # Vacant slots store None, so a pose on an empty slot is not a
        # move. Pin the kind so a later keying change cannot silently
        # turn this into REFIT/REBUILD (#2999 N2).
        assert compiler.last_compile_stats.update == REUSE
        assert src_vacant == src

        moved = _mixed_empty_slot_assembly(part)
        moved.instances[0].transform = np.array(
            moved.instances[0].transform, dtype=float, copy=True)
        # 0.5 * PITCH, not +PITCH: instance 2 already sits at PITCH
        # (GPU N1 on #3014).
        moved.instances[0].transform[0, 3] += 0.5 * PITCH
        src_refit = compiler.update_assembly(moved)
        assert compiler.last_compile_stats.update == REFIT
        assert src_refit == src
        _assert_snapshot_equals_fingerprints(compiler, moved)
