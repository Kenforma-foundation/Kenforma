"""
tests/test_gpu_tier_skip_shadow.py
==================================
TIER_SKIP is a primary-ray frustum cull. Off-screen geometry can
still cast a key-light shadow or occlude AO onto a visible receiver.

Round 2: secondary rays ignore ONLY the frustum bit. ``_lodSkip``
(PVS + 4 px pixel floor) and product hide stay on for every ray.
``_cullPrimary`` is declared from the BVH preamble so every
``{SDF_SCENE}`` injector compiles.

Nothing here needs a GPU or a display. The CPU walk is the spec
the GLSL transcribes.
"""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.bvh import AABB, BVHBuilder, BVHGlslEmitter, scene_distance
from kenforma.gpu.culling import (
    AO_REACH_M,
    KEY_LIGHT_DIR,
    SHADOW_REACH_M,
    TIER_SKIP,
    TIER_TRACE,
    select_tiers,
)
from kenforma.gpu.face_pick import camera_ray
from kenforma.gpu.view_basis import pole_safe_basis
from kenforma.ui.gl.shaders import _FRAG_TEMPLATE


CAM = (0.4, 0.5, 3.0)
TGT = (0.0, 0.0, 0.0)
FOV = 45.0
W, H = 1600, 1000


def _key_light():
    v = np.asarray(KEY_LIGHT_DIR, dtype=np.float64)
    return v / np.linalg.norm(v)


def _box(centre, half=0.03):
    c = np.asarray(centre, dtype=np.float64)
    return (tuple(c - half), tuple(c + half))


def _leaf_aabb(lo, hi):
    return AABB(min=list(lo), max=list(hi))


def _box_sdf(lo, hi, p):
    return AABB(min=list(lo), max=list(hi)).distance_to(p)


def _scene(receiver, caster):
    nodes = BVHBuilder().build([
        (0, _leaf_aabb(*receiver)),
        (1, _leaf_aabb(*caster)),
    ])

    def leaf_sdf(idx, p):
        lo, hi = receiver if idx == 0 else caster
        return _box_sdf(lo, hi, p)

    return nodes, leaf_sdf


def _edge_pair():
    """Receiver just inside the left edge; caster just outside.

    Centres are 12 cm apart, so the 8.5 cm AO cone and the 1.5 m
    shadow march both reach. Unpadded select_tiers skips only the
    caster.
    """
    o, rd = camera_ray(0.5, H / 2, W, H, CAM, TGT, FOV)
    edge = np.asarray(o) + np.asarray(rd) * 3.0
    _f, right, _u = pole_safe_basis(CAM, TGT)
    receiver = _box(edge + right * 0.06, 0.03)
    caster = _box(edge - right * 0.06, 0.03)
    tiers = select_tiers([receiver, caster], CAM, TGT, FOV, W, H,
                         pad_m=0.0)
    assert tiers == [TIER_TRACE, TIER_SKIP], tiers
    return receiver, caster, tiers, edge, right


def _light_ray_pair():
    """Receiver at the origin; caster on the key-light ray, off screen."""
    receiver = _box((0.0, 0.0, 0.0), 0.05)
    light = _key_light()
    # t=0.8 is the first sampled station that leaves the unpadded view.
    caster_c = 0.8 * light
    caster = _box(caster_c, 0.05)
    tiers = select_tiers([receiver, caster], CAM, TGT, FOV, W, H,
                         pad_m=0.0)
    assert tiers == [TIER_TRACE, TIER_SKIP], tiers
    assert float(np.linalg.norm(caster_c)) < SHADOW_REACH_M
    # N3: t=0.7 is still inside the unpadded view. The first
    # off-screen station is t=0.8.
    inside_c = 0.7 * light
    inside_box = _box(inside_c, 0.05)
    inside_tiers = select_tiers(
        [receiver, inside_box], CAM, TGT, FOV, W, H, pad_m=0.0)
    assert inside_tiers == [TIER_TRACE, TIER_TRACE], inside_tiers
    return receiver, caster, tiers, caster_c, light


class TestOffFrustumCasterStillShadows:
    """The case that is missing shadows on main."""

    def test_unpadded_frustum_skips_the_caster_on_primary(self):
        _edge_pair()

    def test_primary_walk_misses_the_caster_shadow_walk_hits(self):
        receiver, caster, tiers, _edge, _right = _edge_pair()
        nodes, leaf = _scene(receiver, caster)
        skipped = [t == TIER_SKIP for t in tiers]
        lo, hi = caster
        inside = 0.5 * (np.asarray(lo) + np.asarray(hi))
        primary = scene_distance(
            nodes, leaf, inside, frustum_skip=skipped)
        shadow = scene_distance(
            nodes, leaf, inside, frustum_skip=skipped, primary=False)
        assert primary > 0.05
        assert shadow == pytest.approx(0.0, abs=1e-9)

    def test_shadow_ray_from_receiver_hits_the_light_side_caster(self):
        """Caster sits on the key-light ray, just outside the view.

        A sample between the two boxes is empty on the primary walk
        (caster skipped) and a hit on the shadow walk.
        """
        receiver, caster, tiers, caster_c, light = _light_ray_pair()
        nodes, leaf = _scene(receiver, caster)
        skipped = [t == TIER_SKIP for t in tiers]
        # Just outside the caster, on the receiver side of the light
        # ray. Primary sees only the origin box (~0.6 m). Shadow sees
        # the caster skin.
        sample = 0.72 * light
        primary = scene_distance(
            nodes, leaf, sample, frustum_skip=skipped)
        shadow = scene_distance(
            nodes, leaf, sample, frustum_skip=skipped, primary=False)
        assert primary > 0.5
        assert shadow < 0.08
        assert primary > shadow

    def test_ao_sample_from_the_receiver_sees_the_offscreen_caster(self):
        """Visible face at the screen edge; caster 6 cm off-screen.

        Surface-to-surface is 6 cm, inside AO_REACH_M. The AO tap
        is the same walk as shadow (``primary=False``).
        """
        receiver, caster, tiers, edge, right = _edge_pair()
        lo_r, hi_r = receiver
        lo_c, hi_c = caster
        gap = float(np.linalg.norm(
            0.5 * (np.asarray(lo_c) + np.asarray(hi_c))
            - 0.5 * (np.asarray(lo_r) + np.asarray(hi_r))
        )) - 0.06
        assert 0.0 < gap < AO_REACH_M

        nodes, leaf = _scene(receiver, caster)
        skipped = [t == TIER_SKIP for t in tiers]
        # Closer to the caster than the receiver, still inside the
        # AO cone of the visible face. Primary sees the receiver
        # (~7 cm). AO sees the caster skin.
        tap = edge - right * 0.04
        primary = scene_distance(
            nodes, leaf, tap, frustum_skip=skipped)
        ao = scene_distance(
            nodes, leaf, tap, frustum_skip=skipped, primary=False)
        assert primary > ao
        assert ao < 0.03
        assert primary > 0.04


class TestTheShaderSplitIsTheShippingRule:
    """GLSL must actually drop the skip on those two marches."""

    def test_the_flag_defaults_on_before_sdf_scene(self):
        src = _FRAG_TEMPLATE
        assert 'int _cullPrimary = 1;' in src
        assert src.index('int _cullPrimary = 1;') < src.index('{SDF_SCENE}')
        assert '#ifndef _CULL_PRIMARY_DECL' in src

    def test_calc_ao_clears_the_flag(self):
        fn = _FRAG_TEMPLATE.split('float calcAO', 1)[1].split(
            'float softShadow', 1)[0]
        assert '_cullPrimary = 0;' in fn
        assert '_cullPrimary = 1;' in fn

    def test_soft_shadow_clears_the_flag(self):
        fn = _FRAG_TEMPLATE.split('float softShadow', 1)[1].split(
            'float D_GGX', 1)[0]
        assert '_cullPrimary = 0;' in fn
        assert '_cullPrimary = 1;' in fn

    def test_bvh_leaf_gates_mat_skipped_on_the_flag(self):
        parts = [(i, AABB(min=[i * 0.2, 0.0, 0.0],
                          max=[i * 0.2 + 0.1, 0.1, 0.1]))
                 for i in range(8)]
        pre, scene = BVHGlslEmitter(
            BVHBuilder().build(parts), ['return 1.0;'] * 8).emit()
        assert 'int _cullPrimary = 1;' in pre
        assert '#ifndef _CULL_PRIMARY_DECL' in pre
        assert 'if (matHidden(_id)) return 1e9;' in pre
        assert '_cullPrimary != 0 && matSkipped(_id)' in pre
        assert 'if (matSkipped(_id)) return 1e9;' not in pre
        assert '_cullPrimary != 0 && _pi <= _BVH_CULLED' in scene

    def test_instance_id_still_honours_the_skip(self):
        """A click names what the primary march drew."""
        parts = [(i, AABB(min=[i * 0.2, 0.0, 0.0],
                          max=[i * 0.2 + 0.1, 0.1, 0.1]))
                 for i in range(8)]
        ident = BVHGlslEmitter(
            BVHBuilder().build(parts), ['return 1.0;'] * 8).emit_instance_id()
        assert 'if (matHidden(_pi)) continue;' in ident
        assert 'if (matSkipped(_pi)) continue;' in ident
        assert '_cullPrimary' not in ident


class TestPrimaryCullingGainsStay:
    """Off-frustum instances still drop out of the camera walk."""

    def test_a_far_instance_is_still_skipped_on_primary(self):
        bounds = [((-500.0, -0.1, -0.1), (-499.0, 0.1, 0.1))]
        assert select_tiers(bounds, CAM, TGT, FOV, W, H) == [TIER_SKIP]

    def test_in_view_stays_traced(self):
        bounds = [((-0.1, -0.1, -0.1), (0.1, 0.1, 0.1))]
        assert select_tiers(bounds, CAM, TGT, FOV, W, H) == [TIER_TRACE]


class TestProductHideAppliesToEveryRay:
    """S1. Hide must not ride the bits secondary rays ignore."""

    def test_a_hidden_instance_casts_no_shadow_or_ao_above_threshold(self):
        from kenforma.gpu.live_tlas import build_visible_tlas
        from kenforma.ui.gl.compiler import BVH_THRESHOLD
        from kenforma.ui.gl.viewport import KenformaGLViewport

        n = BVH_THRESHOLD + 1
        pitch = 0.25
        parts = [(i, AABB(min=[i * pitch, 0.0, 0.0],
                          max=[i * pitch + 0.1, 0.1, 0.1]))
                 for i in range(n)]
        nodes = BVHBuilder().build(parts)
        hide_i = 1
        instances = []
        for i in range(n):
            instances.append(type('I', (), {
                'part': object(),
                'hidden': i == hide_i,
                'transparency': 1.0,
                'visible': True,
            })())
        view = type('V', (), {
            '_assembly_instances': instances,
            '_bvh_nodes_pending': nodes,
            '_hidden_tlas_nodes': None,
            '_hidden_tlas_key': None,
            '_node_texture_builds': 0,
            '_bvh_uploaded': None,
            '_orbit_fill_cache': None,
            '_hide_cache': None,
        })()
        KenformaGLViewport.note_visibility_changed(view)
        KenformaGLViewport.sync_product_hide(view)
        drawn = [i != hide_i for i in range(n)]
        report = build_visible_tlas(nodes, drawn)
        assert report.used is True
        walk = report.nodes
        incoming = [TIER_TRACE] * n
        incoming[0] = TIER_SKIP
        stamped = KenformaGLViewport._stamp_product_hide(view, incoming)
        assert stamped[hide_i] == TIER_SKIP
        hidden = [i == hide_i for i in range(n)]
        frustum = [t == TIER_SKIP for t in stamped]

        lo = np.array([hide_i * pitch, 0.0, 0.0])
        hi = lo + 0.1
        inside = 0.5 * (lo + hi)

        def leaf(idx, p):
            box = AABB(min=[idx * pitch, 0.0, 0.0],
                       max=[idx * pitch + 0.1, 0.1, 0.1])
            return box.distance_to(p)

        # Visible TLAS the viewport binds: hidden leaf is gone.
        tlas_d = scene_distance(
            walk, leaf, inside, frustum_skip=frustum,
            hidden=hidden, primary=False)
        assert tlas_d > 0.04

        # Stamp-only interval (full tree, no TLAS drop): hide bit
        # still kills the leaf on the shadow / AO walk.
        stamp_d = scene_distance(
            nodes, leaf, inside, frustum_skip=frustum,
            hidden=hidden, primary=False)
        assert stamp_d > 0.04

        # Hide must not ride frustum_skip: without hidden=, the
        # stamped TIER_SKIP is ignored on primary=False.
        leak = scene_distance(
            nodes, leaf, inside, frustum_skip=frustum, primary=False)
        assert leak == pytest.approx(0.0, abs=1e-9)


class TestCullPrimaryIsDeclaredEverywhere:
    """S2. Every {SDF_SCENE} injector sees int _cullPrimary = 1."""

    def test_every_sdf_scene_template_declares_cull_primary(self):
        from pathlib import Path
        from kenforma.gpu.glsl_eval import compile_field
        from kenforma.ui.gl.compiler import BVH_THRESHOLD, GlslSdfCompiler
        from kenforma.ui.new_document import EMPTY_FIELD_GLSL

        root = Path(__file__).resolve().parents[1]
        injectors = (
            root / 'kenforma' / 'ui' / 'gl' / 'shaders.py',
            root / 'kenforma' / 'gpu' / 'glsl_eval.py',
            root / 'kenforma' / 'gpu' / 'brick_shader.py',
            root / 'kenforma' / 'ui' / 'gl' / 'compiler.py',
            root / 'kenforma' / 'ui' / 'new_document.py',
        )
        hits = []
        for path in injectors:
            text = path.read_text(encoding='utf-8')
            if '{SDF_SCENE}' in text:
                hits.append(path)
                assert 'int _cullPrimary = 1;' in text, path
                # The placeholder line, not a comment that names it.
                placeholder = next(
                    i for i, line in enumerate(text.splitlines())
                    if line.strip() == '{SDF_SCENE}')
                decl = next(
                    i for i, line in enumerate(text.splitlines())
                    if 'int _cullPrimary = 1;' in line)
                assert decl < placeholder, path
        assert hits, 'expected at least _FRAG_TEMPLATE'

        parts = [(i, AABB(min=[i * 0.2, 0.0, 0.0],
                          max=[i * 0.2 + 0.1, 0.1, 0.1]))
                 for i in range(8)]
        pre, scene = BVHGlslEmitter(
            BVHBuilder().build(parts), ['return 1.0;'] * 8).emit()
        assert 'int _cullPrimary = 1;' in pre
        assert 'int _cullPrimary = 1;' not in scene

        stub = (
            'int _cullPrimary = 1;\n'
            'float sdf_scene(vec3 p) { return 1e9; }\n'
        )
        field = compile_field(stub)
        assert float(field(np.array([0.0, 0.0, 0.0]))) >= 1e8
        empty = compile_field(EMPTY_FIELD_GLSL)
        assert float(empty(np.array([0.0, 0.0, 0.0]))) >= 1e8

        import inspect
        from kenforma.gpu.brick_shader import field_from_glsl
        wrapper = inspect.getsource(field_from_glsl)
        assert 'int _cullPrimary = 1;' in wrapper
        assert '#ifndef _CULL_PRIMARY_DECL' in wrapper

        n = BVH_THRESHOLD + 1
        from kenforma.runner import KenformaRunner
        part = KenformaRunner().run(
            str(root / 'examples' / 'filleted_block.kenforma')).part
        assert part is not None
        insts = []
        for k in range(n):
            T = np.eye(4)
            T[0, 3] = 0.2 * k
            insts.append(type('I', (), {'part': part, 'transform': T})())
        src = GlslSdfCompiler().compile_assembly(
            type('A', (), {'instances': insts, 'name': 's2'})())
        assert 'int _cullPrimary = 1;' in src
        assert 'float sdf_scene' in src


class TestLodSkipStaysOnSecondary:
    """S3. Shadow / AO ignore frustum only; PVS / pixel floor stay."""

    def test_secondary_honours_lod_skip_and_ignores_frustum(self):
        parts = [(i, AABB(min=[i * 0.3, 0.0, 0.0],
                          max=[i * 0.3 + 0.1, 0.1, 0.1]))
                 for i in range(4)]
        nodes = BVHBuilder().build(parts)

        def leaf(idx, p):
            return AABB(min=[idx * 0.3, 0.0, 0.0],
                        max=[idx * 0.3 + 0.1, 0.1, 0.1]).distance_to(p)

        lod = [False, True, False, False]
        frustum = [False, False, True, False]
        inside_lod = np.array([0.35, 0.05, 0.05])
        inside_frustum = np.array([0.65, 0.05, 0.05])

        # LOD-gated instance: gone on both walks.
        assert scene_distance(
            nodes, leaf, inside_lod, skipped=lod,
            frustum_skip=frustum) > 0.04
        assert scene_distance(
            nodes, leaf, inside_lod, skipped=lod,
            frustum_skip=frustum, primary=False) > 0.04

        # Frustum-only instance: gone on primary, hit on shadow.
        assert scene_distance(
            nodes, leaf, inside_frustum, skipped=lod,
            frustum_skip=frustum) > 0.04
        assert scene_distance(
            nodes, leaf, inside_frustum, skipped=lod,
            frustum_skip=frustum, primary=False) == pytest.approx(
                0.0, abs=1e-9)

    def test_primary_false_still_applies_lod_cut(self):
        """N1. GLSL shadow walk honours _lodCut; the CPU spec must too."""
        parts = [(i, AABB(min=[i * 2.0, 0.0, 0.0],
                          max=[i * 2.0 + 0.2, 0.2, 0.2]))
                 for i in range(4)]
        nodes = BVHBuilder().build(parts)
        cut = [False] * len(nodes)
        # Cut the root so the walk never reaches a leaf.
        cut[0] = True

        def leaf(idx, p):
            return AABB(min=[idx * 2.0, 0.0, 0.0],
                        max=[idx * 2.0 + 0.2, 0.2, 0.2]).distance_to(p)

        p = np.array([100.0, 100.0, 100.0])
        d_pri = scene_distance(nodes, leaf, p, lod_cut=cut)
        d_sec = scene_distance(
            nodes, leaf, p, lod_cut=cut, primary=False)
        assert d_pri == pytest.approx(d_sec, rel=0, abs=1e-9)
        assert d_sec > 1.0

    def test_lod_on_emit_does_not_gate_lod_skip(self):
        from kenforma.bvh import set_lod_cut
        previous = set_lod_cut(True)
        try:
            parts = [(i, AABB(min=[i * 0.2, 0.0, 0.0],
                              max=[i * 0.2 + 0.1, 0.1, 0.1]))
                     for i in range(8)]
            _pre, scene = BVHGlslEmitter(
                BVHBuilder().build(parts), ['return 1.0;'] * 8).emit()
        finally:
            set_lod_cut(previous)
        assert 'if (_lodSkip(_nd)) continue;' in scene
        assert 'if (_cullPrimary != 0 && _lodSkip(_nd)) continue;' not in scene


_REAL_HIDDEN = '_mat2(i).g > 0.5'
_STUB_HIDDEN = 'bool matHidden(int i) { return false; }'


def _assert_real_mathidden_wins(src: str) -> None:
    """The texel read must win ``_MAT_HIDDEN_DECL`` over the stub."""
    real = src.find(_REAL_HIDDEN)
    stub = src.find(_STUB_HIDDEN)
    assert real != -1, 'shipping fragment is missing the texel matHidden'
    assert stub == -1 or real < stub


def _assemble_shipping_frag(n):
    from kenforma.gpu.brick_shader import BRICK_FETCH_GLSL
    from kenforma.gpu.face_highlight import face_highlight_glsl
    from kenforma.gpu.material_texture import material_fetch_glsl
    from kenforma.runner import KenformaRunner
    from kenforma.ui.gl.compiler import GlslSdfCompiler
    from kenforma.ui.gl.shaders import apply_frag_template
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    part = KenformaRunner().run(
        str(root / 'examples' / 'filleted_block.kenforma')).part
    assert part is not None
    insts = []
    for k in range(n):
        T = np.eye(4)
        T[0, 3] = 0.2 * k
        insts.append(type('I', (), {'part': part, 'transform': T})())
    sdf = GlslSdfCompiler().compile_assembly(
        type('A', (), {'instances': insts, 'name': 'c1'})())
    return apply_frag_template(_FRAG_TEMPLATE, {
        'SDF_SCENE':            sdf,
        'SDF_INSTANCE_ID_STUB': '',
        'BRICK_FETCH':          BRICK_FETCH_GLSL,
        'FACE_HIGHLIGHT':       face_highlight_glsl(),
        'MATERIAL_FETCH':       material_fetch_glsl(n_instances=n),
    })


class TestMatHiddenRealBodyWins:
    """C1. ``_MAT_HIDDEN_DECL`` is first-definition-wins. Materials
    must be assembled before the BVH preamble stub, or hide leaks
    into shadow and AO.
    """

    def test_shipping_frag_real_mathidden_comes_before_the_stub(self):
        from kenforma.ui.gl.compiler import BVH_THRESHOLD
        src = _assemble_shipping_frag(BVH_THRESHOLD + 1)
        assert 'int _cullPrimary = 1;' in src
        _assert_real_mathidden_wins(src)

    def test_swapping_the_two_bodies_fails_the_same_check(self):
        from kenforma.ui.gl.compiler import BVH_THRESHOLD
        src = _assemble_shipping_frag(BVH_THRESHOLD + 1)
        real_fn = (
            'bool  matHidden(int i)       { return _mat2(i).g > 0.5; }')
        stub_fn = _STUB_HIDDEN
        assert real_fn in src and stub_fn in src
        swapped = (src.replace(real_fn, '__REAL__')
                      .replace(stub_fn, real_fn)
                      .replace('__REAL__', stub_fn))
        with pytest.raises(AssertionError):
            _assert_real_mathidden_wins(swapped)
