"""Regression tests for Issue #207: 60 fps orbit & fast sketch/assembly load.

Covers:
1. Vectorized ``culling.select_tiers()`` exact parity with scalar ``aabb_visible()``.
2. Steady-state orbit caching in ``KenformaGLViewport._upload_material_texture()``
   and ``_material_rows()`` (zero redundant uploads; immediate invalidation on
   transparency, tier, material, or hide changes).
3. Content-addressed solved-sketch disk cache in ``kenforma.solver._sketch_solve_cache``
   (fresh-process hit with 0 SymPy/PCG calls; immediate invalidation on dimension edit).
"""

from __future__ import annotations

import math
from types import SimpleNamespace

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.gpu.culling import (
    TIER_SKIP,
    TIER_TRACE,
    aabb_visible,
    frustum_planes,
    select_tiers,
)
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import ConstraintSolver, SolverConfig
from kenforma.solver._sketch_solve_cache import (
    clear_memory_cache,
    sketch_disk_cache_scope,
)
from kenforma.solver.pcg import PCGSolver
from kenforma.solver.reduction import SympyReducer
from kenforma.ui.gl.viewport import KenformaGLViewport
from kenforma.units import UnitSystem, inch


def _scalar_select_tiers(bounds, cam_pos, cam_target, fov_deg, width, height,
                         near=0.0, far=20.0, pad_m=1.5, up=None):
    planes = frustum_planes(cam_pos, cam_target, fov_deg, width, height,
                            near, far, pad_m, up)
    out = []
    for entry in bounds:
        if entry is None:
            out.append(TIER_SKIP)
            continue
        out.append(TIER_TRACE if aabb_visible(planes, entry[0], entry[1])
                   else TIER_SKIP)
    return out


class TestVectorizedSelectTiersParity:
    def test_exact_parity_across_random_aabbs_and_orbit_poses(self):
        rng = np.random.default_rng(207)
        centers = rng.uniform(-12.0, 12.0, size=(240, 3))
        halves = rng.uniform(0.05, 1.5, size=(240, 3))
        bounds = [
            (tuple((c - h).tolist()), tuple((c + h).tolist()))
            for c, h in zip(centers, halves)
        ]
        # Sprinkle None entries and a NaN box to verify edge-case parity.
        bounds.insert(0, None)
        bounds.insert(50, None)
        bounds.append(((float('nan'), 0.0, 0.0), (1.0, 1.0, 1.0)))
        bounds.append(None)

        poses = [
            ((5.0, 5.0, 4.0), (0.0, 0.0, 0.0), 45.0, 1280, 720),
            ((-8.0, 2.0, 1.0), (1.0, -1.0, 0.5), 60.0, 1920, 1080),
            ((0.0, 0.0, 10.0), (0.0, 0.0, 0.0), 35.0, 800, 600),
            ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), 45.0, 640, 480),
            ((3.0, -9.0, -2.0), (0.0, 0.0, 0.0), 50.0, 1024, 768),
            ((15.0, 15.0, 15.0), (0.0, 0.0, 0.0), 40.0, 1440, 900),
        ]
        for cam_pos, cam_target, fov, w, h in poses:
            got = select_tiers(bounds, cam_pos, cam_target, fov, w, h)
            expected = _scalar_select_tiers(
                bounds, cam_pos, cam_target, fov, w, h,
            )
            assert got == expected
            # Generator input must also work identically.
            assert select_tiers(
                (b for b in bounds), cam_pos, cam_target, fov, w, h,
            ) == expected

    def test_empty_and_all_none_bounds(self):
        assert select_tiers([], (5, 5, 5), (0, 0, 0), 45.0, 800, 600) == []
        assert select_tiers(
            [None, None, None], (5, 5, 5), (0, 0, 0), 45.0, 800, 600,
        ) == [TIER_SKIP, TIER_SKIP, TIER_SKIP]


class TestMaterialTextureUploadCache:
    def test_steady_state_orbit_uploads_once_and_invalidates_on_change(self):
        uploads = []
        row_calls = []

        vp = SimpleNamespace(
            _material_uploaded=None,
            _material_tex=None,
            _hide_cache=None,
            _assembly_instances=[],
            _pick_mode=False,
            MATERIAL_TEXTURE_UNIT=KenformaGLViewport.MATERIAL_TEXTURE_UNIT,
        )

        def fake_upload(rows, tex_attr, target_attr, unit):
            uploads.append(rows.copy())
            setattr(vp, tex_attr, len(uploads))

        def spy_rows(parts, alphas, tiers=(), grid_rows=()):
            row_calls.append(len(parts))
            return KenformaGLViewport._material_rows(
                vp, parts, alphas, tiers, grid_rows,
            )

        vp._upload_rgba32_table = fake_upload
        vp._material_rows = spy_rows

        mat_a = SimpleNamespace(name='aluminum', color_hue=120.0)
        mat_b = SimpleNamespace(name='steel', color_hue=240.0)
        parts = [SimpleNamespace(material=mat_a), SimpleNamespace(material=mat_b)]
        alphas = [1.0, 1.0]
        tiers = [TIER_TRACE, TIER_TRACE]

        # 10 consecutive steady-state orbit frames -> exactly 1 upload & 1 pack.
        for _ in range(10):
            KenformaGLViewport._upload_material_texture(vp, parts, alphas, tiers, [])
        assert len(uploads) == 1
        assert len(row_calls) == 1

        # Transparency change -> immediate re-upload.
        alphas[1] = 0.5
        KenformaGLViewport._upload_material_texture(vp, parts, alphas, tiers, [])
        assert len(uploads) == 2

        # Cull tier change -> immediate re-upload.
        tiers[0] = TIER_SKIP
        KenformaGLViewport._upload_material_texture(vp, parts, alphas, tiers, [])
        assert len(uploads) == 3

        # In-place material hue change -> immediate re-upload.
        mat_a.color_hue = 30.0
        KenformaGLViewport._upload_material_texture(vp, parts, alphas, tiers, [])
        assert len(uploads) == 4

        # Eye-button product hide change -> immediate re-upload.
        vp._hide_cache = (None, None, np.asarray([True, False], dtype=bool))
        KenformaGLViewport._upload_material_texture(vp, parts, alphas, tiers, [])
        assert len(uploads) == 5

        # Pick mode must bypass cache and upload fresh every time.
        vp._pick_mode = True
        KenformaGLViewport._upload_material_texture(vp, parts, alphas, tiers, [])
        assert len(uploads) == 6


class TestSolvedSketchDiskCache:
    @staticmethod
    def _build_rect_sketch(length_in: float, height_in: float) -> Sketch:
        sk = Sketch(
            plane=SketchPlane.XY,
            units=UnitSystem('inch', 'degree'),
            registry=ColorRegistry(),
            name='cached_flange',
        )
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(5.5 * inch, 0.2 * inch, name='B')
        c = sk.point(5.8 * inch, 3.7 * inch, name='C')
        d = sk.point(0.1 * inch, 3.9 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(b, c, name='L2')
        l3 = sk.line(c, d, name='L3')
        l4 = sk.line(d, a, name='L4')
        sk.constrain(
            sk.coincident(a, sk.origin),
            sk.horizontal(l1),
            sk.horizontal(l3),
            sk.vertical(l2),
            sk.vertical(l4),
            sk.length(l1) == length_in * inch,
            sk.length(l2) == height_in * inch,
        )
        return sk

    def test_fresh_run_hits_disk_cache_without_sympy_or_pcg_and_invalidates(
        self, tmp_path, monkeypatch,
    ):
        monkeypatch.setenv('KENFORMA_SKETCH_CACHE_DIR', str(tmp_path))
        monkeypatch.delenv('KENFORMA_DISABLE_SKETCH_CACHE', raising=False)
        clear_memory_cache()

        solver = ConstraintSolver(SolverConfig(tol=1e-8))
        with sketch_disk_cache_scope():
            r1 = solver.solve(self._build_rect_sketch(6.0, 4.0))
        assert r1.converged
        assert not r1.warm_start
        cache_files = list(tmp_path.glob('*.json'))
        assert len(cache_files) == 1

        # Simulate a fresh process: clear in-memory LRU and forbid SymPy/PCG.
        clear_memory_cache()

        def _forbid(*_args, **_kwargs):
            raise AssertionError('SymPy/PCG must not run on disk cache hit')

        monkeypatch.setattr(SympyReducer, 'reduce', _forbid)
        monkeypatch.setattr(PCGSolver, 'solve', _forbid)

        with sketch_disk_cache_scope():
            r2 = solver.solve(self._build_rect_sketch(6.0, 4.0))
        assert r2.converged
        assert not r2.warm_start
        assert r2.iterations == 0
        for pt_name, pos1 in r1.positions.items():
            pos2 = r2.positions[pt_name]
            assert math.isclose(pos1[0], pos2[0], abs_tol=1e-12)
            assert math.isclose(pos1[1], pos2[1], abs_tol=1e-12)

        # Changing a driving dimension must miss the disk cache and re-solve.
        monkeypatch.undo()
        monkeypatch.setenv('KENFORMA_SKETCH_CACHE_DIR', str(tmp_path))
        clear_memory_cache()
        with sketch_disk_cache_scope():
            r3 = solver.solve(self._build_rect_sketch(7.0, 4.0))
        assert r3.converged
        bx, _by = r3.positions['B']
        assert bx == pytest.approx(7.0 * 0.0254, abs=1e-6)
        assert len(list(tmp_path.glob('*.json'))) == 2
