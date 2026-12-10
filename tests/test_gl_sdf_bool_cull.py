"""Host tests for paint-field AABB culling of trusted SDF booleans.

No GL context. Guards live in ``GlslSdfCompiler``; pick / viewport
defaults are unchanged. Below ``FEATURE_BVH_MIN_LEAVES`` the GLSL is
byte-identical to an ``off`` compile.
"""

from __future__ import annotations

import importlib.util
import re
import types
from pathlib import Path

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.gpu.face_pick import FaceResolver
from kenforma.gpu.feature_bvh import (
    FEATURE_BVH_MIN_LEAVES,
    FeatureBvh,
    PAINT_BOX_PAD_M,
    publishing_leaf_count,
    publishing_leaf_nodes,
    trusted_paint_boxes_si,
)
from kenforma.gpu.glsl_eval import PRIMITIVES, compile_field
from kenforma.part import Material, Part
from kenforma.ui.gl.compiler import (
    BOOL_CULL_MODES,
    GlslSdfCompiler,
    bool_cull,
    set_bool_cull,
)
from kenforma.units import UnitSystem, degree, mm

from tests.dense_part_pick_fixture import (
    make_dense_pick_part,
    make_drafted_dense_pick_part,
    make_mixed_kind_pick_part,
)

REPO = Path(__file__).resolve().parents[1]
SWEEP = REPO / 'tools' / 'gpu_orbit_sweep.py'


def _sweep():
    spec = importlib.util.spec_from_file_location('gpu_orbit_sweep', SWEEP)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sweep = _sweep()


def _blank(name: str) -> Part:
    return Part(
        name=name,
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )


def _plate_with_hole(name: str = 'cull_plate', *,
                     up_to=None, fillet=False) -> Part:
    """One trusted plate and one circle cut. Optional untrusted extras."""
    part = _blank(name)
    zero = 0.0 * mm

    @part.sketch(part.XY_plane, name='plate')
    def plate(sk):
        sk.polyline(
            [(zero, zero), (40 * mm, zero), (40 * mm, 40 * mm),
             (zero, 40 * mm)],
            name='outline',
        )
        return sk

    part.extrude(plate, depth=8 * mm, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=8 * mm)

    @part.sketch(top, name='hole')
    def hole(sk):
        sk.circle(sk.point(20 * mm, 20 * mm, name='c'), 4 * mm, name='h')
        return sk

    kwargs = {'name': 'Cut'}
    if up_to is not None:
        kwargs['up_to'] = up_to
    part.cut_extrude(hole, depth=8 * mm, **kwargs)
    if fillet:
        part.fillet(part.named_face('Plate.top'), radius=1 * mm, name='TopRound')
    return part


def _block_with_plane_circle(plane: str) -> Part:
    """Circle cut on XZ (``sdf_cylinder``) or YZ (``_op`` helper)."""
    part = _blank(f'cull_{plane.lower()}_cyl')
    zero = 0.0 * mm
    size = 40.0 * mm
    thick = 20.0 * mm

    @part.sketch(part.XY_plane, name='body')
    def body(sk):
        sk.polyline(
            [(zero, zero), (size, zero), (size, size), (zero, size)],
            name='outline',
        )
        return sk

    part.extrude(body, depth=thick, name='Block')
    if plane == 'XZ':
        @part.sketch(part.XZ_plane, name='side')
        def hole(sk):
            sk.circle(sk.point(20 * mm, 10 * mm, name='c'), 4 * mm, name='h')
            return sk
        part.cut_extrude(hole, depth=size, direction='+Y', name='Cut')
    else:
        @part.sketch(part.YZ_plane, name='side')
        def hole(sk):
            sk.circle(sk.point(20 * mm, 10 * mm, name='c'), 4 * mm, name='h')
            return sk
        part.cut_extrude(hole, depth=size, direction='+X', name='Cut')
    return part


def _plate_with_countersink() -> Part:
    part = _blank('cull_csk')
    zero = 0.0 * mm

    @part.sketch(part.XY_plane, name='plate')
    def plate(sk):
        sk.polyline(
            [(zero, zero), (40 * mm, zero), (40 * mm, 40 * mm),
             (zero, 40 * mm)],
            name='outline',
        )
        return sk

    part.extrude(plate, depth=10 * mm, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=10 * mm)
    part.hole(
        plane=top, center=(20 * mm, 20 * mm),
        kind='countersink', size='M8', through=True,
    )
    return part


def _plate_with_polyline_cut() -> Part:
    part = _blank('cull_slot')
    zero = 0.0 * mm

    @part.sketch(part.XY_plane, name='plate')
    def plate(sk):
        sk.polyline(
            [(zero, zero), (40 * mm, zero), (40 * mm, 40 * mm),
             (zero, 40 * mm)],
            name='outline',
        )
        return sk

    part.extrude(plate, depth=8 * mm, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=8 * mm)

    @part.sketch(top, name='slot')
    def slot(sk):
        sk.polyline(
            [(12 * mm, 18 * mm), (28 * mm, 18 * mm),
             (28 * mm, 22 * mm), (12 * mm, 22 * mm)],
            name='slot_outline',
        )
        return sk

    part.cut_extrude(slot, depth=8 * mm, name='Slot')
    return part


def _compile(part, *, cull=None) -> str:
    return GlslSdfCompiler(bool_cull=cull).compile(part)


def _guard_count(glsl: str) -> int:
    return glsl.count('<= abs(')


def test_pad_matches_feature_bvh():
    assert PAINT_BOX_PAD_M == pytest.approx(5.1e-3)
    assert FEATURE_BVH_MIN_LEAVES == 65
    assert BOOL_CULL_MODES == ('auto', 'on', 'off')
    assert bool_cull() == 'auto'


def test_set_bool_cull_round_trip():
    previous = set_bool_cull('off')
    try:
        assert previous == 'auto'
        assert bool_cull() == 'off'
        part = make_dense_pick_part(64)
        assert _compile(part) == _compile(part, cull=False)
        assert _guard_count(_compile(part)) == 0
    finally:
        set_bool_cull(previous)
    assert bool_cull() == 'auto'


def test_below_threshold_glsl_is_byte_identical():
    below = make_dense_pick_part(63)
    assert publishing_leaf_count(below) == 64
    auto = _compile(below)
    off = _compile(below, cull=False)
    assert auto == off
    assert _guard_count(auto) == 0
    assert sweep.check_truncated_glsl(auto) is None


def test_filleted_block_is_byte_identical():
    from kenforma.runner import KenformaRunner
    result = KenformaRunner(verbose=False).run(
        str(REPO / 'examples' / 'filleted_block.kenforma'))
    assert result.success and result.part is not None
    part = result.part
    assert publishing_leaf_count(part) < FEATURE_BVH_MIN_LEAVES
    auto = _compile(part)
    off = _compile(part, cull=False)
    assert auto == off
    assert _guard_count(auto) == 0


def test_forced_on_emits_guards_on_a_small_part():
    part = _plate_with_hole()
    assert publishing_leaf_count(part) < FEATURE_BVH_MIN_LEAVES
    off = _compile(part, cull=False)
    on = _compile(part, cull=True)
    assert on != off
    assert _guard_count(off) == 0
    assert _guard_count(on) == 1
    assert 'Cut' in trusted_paint_boxes_si(part)
    assert sweep.check_truncated_glsl(on) is None
    assert sweep.undeclared_glsl_idents(on) == []


def test_dense_pick_auto_emits_one_guard_per_trusted_cut():
    part = make_dense_pick_part(64)
    assert publishing_leaf_count(part) == FEATURE_BVH_MIN_LEAVES
    boxes = trusted_paint_boxes_si(part)
    cuts = [name for name, leaf in
            ((leaf.name, leaf) for leaf in FeatureBvh(part).leaves)
            if leaf.trusted and leaf.kind == 'cut_extrude']
    glsl = _compile(part)
    off = _compile(part, cull=False)
    assert glsl != off
    assert _guard_count(glsl) == len(cuts)
    assert _guard_count(glsl) == sum(
        1 for name in boxes
        if part.get_feature(name) is not None
        and part.get_feature(name).kind == 'cut_extrude')
    assert sweep.check_truncated_glsl(glsl) is None
    assert sweep.undeclared_glsl_idents(glsl) == []


def test_untrusted_kinds_stay_unguarded():
    mixed = make_mixed_kind_pick_part()
    boxes = trusted_paint_boxes_si(mixed)
    assert 'ArcBoss' not in boxes
    assert 'UpTo' not in boxes
    assert 'TopRound' not in boxes
    on = _compile(mixed, cull=True)
    off = _compile(mixed, cull=False)
    # Forced-on still skips untrusted operands; only trusted cuts wrap.
    trusted_cuts = [
        node.name for node in publishing_leaf_nodes(mixed)
        if node.name in boxes and node.kind == 'cut_extrude'
    ]
    assert _guard_count(on) == len(trusted_cuts)
    assert 'sdf_subtract' in off
    if 'UpTo' in {n.name for n in mixed.features}:
        assert 'UpTo' not in boxes


def test_later_face_modifier_demotes_the_host():
    drafted = make_drafted_dense_pick_part()
    boxes = trusted_paint_boxes_si(drafted)
    tree = FeatureBvh(drafted)
    plate = tree.leaf('Plate')
    assert plate is not None and plate.trusted is False
    assert 'Plate' not in boxes
    glsl = _compile(drafted, cull=True)
    assert _guard_count(glsl) == sum(
        1 for name in boxes
        if drafted.get_feature(name) is not None
        and drafted.get_feature(name).kind == 'cut_extrude')


def test_up_to_cut_is_unguarded():
    part = _plate_with_hole(up_to='next')
    boxes = trusted_paint_boxes_si(part)
    assert 'Cut' not in boxes
    glsl = _compile(part, cull=True)
    assert _guard_count(glsl) == 0


def test_polyline_cut_guard_compiles():
    part = _plate_with_polyline_cut()
    glsl = _compile(part, cull=True)
    assert _guard_count(glsl) == 1
    assert '_op' in glsl
    assert sweep.check_truncated_glsl(glsl) is None
    field = compile_field(glsl)
    mid = np.array([[0.020, 0.020, 0.004]])
    assert np.isfinite(field(mid)).all()


def _sample_points(part, n=250, seed=0):
    boxes = list(trusted_paint_boxes_si(part).values())
    rng = np.random.default_rng(seed)
    extents = part.bbox_si()
    if extents is None:
        lo = np.array([-0.02, -0.02, -0.02])
        hi = np.array([0.06, 0.06, 0.03])
    else:
        lo = np.asarray(extents[0], dtype=np.float64) - 0.04
        hi = np.asarray(extents[1], dtype=np.float64) + 0.04
    pts = rng.uniform(lo, hi, size=(n, 3))
    # A few samples sitting on the plate mid-plane and far outside.
    extras = [
        [0.020, 0.020, 0.004],
        [0.001, 0.001, 0.001],
        [0.20, 0.20, 0.20],
        [-0.10, 0.020, 0.004],
    ]
    if boxes:
        cx, cy, cz, hx, hy, hz = boxes[0]
        extras.append([cx + hx + 0.02, cy, cz])
        extras.append([cx, cy, cz])
    return np.vstack([pts, np.asarray(extras, dtype=np.float64)])


def _assert_fields_match(part):
    guarded = _compile(part, cull=True)
    open_ = _compile(part, cull=False)
    assert _guard_count(guarded) >= 1
    fg = compile_field(guarded)
    fu = compile_field(open_)
    pts = _sample_points(part)
    g = np.asarray(fg(pts), dtype=np.float64)
    u = np.asarray(fu(pts), dtype=np.float64)
    assert g.shape == u.shape
    # Conservative: never larger than the true field.
    assert np.all(g <= u + 1e-12)
    # Exact skip / exact eval: the fields agree.
    np.testing.assert_allclose(g, u, rtol=0.0, atol=1e-12)
    surface = np.abs(u) < 2.0e-4
    if np.any(surface):
        np.testing.assert_allclose(g[surface], u[surface], atol=1e-12)
    boxes = list(trusted_paint_boxes_si(part).values())
    if boxes:
        outside = np.ones(len(pts), dtype=bool)
        for cx, cy, cz, hx, hy, hz in boxes:
            q = np.abs(pts - np.array([cx, cy, cz]))
            inside = np.all(q <= np.array([hx, hy, hz]), axis=1)
            outside &= ~inside
        if np.any(outside):
            np.testing.assert_allclose(g[outside], u[outside], atol=1e-12)


def test_guarded_field_matches_on_synthetic_plate():
    _assert_fields_match(_plate_with_hole())


def test_guarded_field_matches_on_polyline_cut():
    _assert_fields_match(_plate_with_polyline_cut())


def test_guarded_field_matches_on_dense_pick():
    _assert_fields_match(make_dense_pick_part(64))


def test_pick_tree_unchanged_by_paint_boxes():
    part = make_dense_pick_part(64)
    before = FeatureBvh(part)
    _compile(part)
    after = FeatureBvh(part)
    assert [(leaf.name, leaf.trusted, leaf.kind) for leaf in before.leaves] == [
        (leaf.name, leaf.trusted, leaf.kind) for leaf in after.leaves
    ]
    assert FaceResolver(part).uses_feature_bvh is True
    paint = trusted_paint_boxes_si(part)
    for name, box in paint.items():
        leaf = after.leaf(name)
        assert leaf is not None and leaf.trusted
        assert box is not None
        assert all(half > 0.0 for half in box[3:])


_GUARD_RE = re.compile(
    r'float\s+(\w+)\s*=\s*(sdf_box\(p - vec3\([^)]+\),\s*vec3\([^)]+\)\));\s*'
    r'float\s+\w+\s*=\s*\(\1\s*<=\s*abs\(\w+\)\)\s*\?\s*'
    r'sdf_subtract\(\w+,\s*(.+?)\)\s*:\s*\w+;',
)


def _box_distance(pts, box):
    cx, cy, cz, hx, hy, hz = box
    center = np.array([cx, cy, cz], dtype=np.float64)
    return PRIMITIVES['sdf_box'](
        np.asarray(pts, dtype=np.float64) - center,
        np.array([hx, hy, hz], dtype=np.float64),
    )


def _glsl_before_scene(glsl: str) -> str:
    i = glsl.find('float sdf_scene')
    assert i >= 0
    return glsl[:i]


def _eval_expr(glsl: str, expr: str, pts: np.ndarray) -> np.ndarray:
    src = _glsl_before_scene(glsl) + (
        f'float sdf_scene(vec3 p) {{\n    return {expr};\n}}\n'
    )
    return np.asarray(compile_field(src)(pts), dtype=np.float64)


def _guarded_operands(glsl: str):
    found = _GUARD_RE.findall(glsl)
    assert found, 'expected at least one guarded subtract'
    return found


def test_inside_base_near_tool_is_exact():
    """C2: d<0 just outside the padded box, and inside near the wall."""
    part = _plate_with_hole()
    box = trusted_paint_boxes_si(part)['Cut']
    guarded = _compile(part, cull=True)
    open_ = _compile(part, cull=False)
    fg = compile_field(guarded)
    fu = compile_field(open_)
    cz = box[2]

    xs = np.linspace(0.001, 0.039, 39)
    ys = np.linspace(0.001, 0.039, 39)
    xx, yy = np.meshgrid(xs, ys, indexing='xy')
    pts = np.column_stack([xx.ravel(), yy.ravel(), np.full(xx.size, cz)])

    u = np.asarray(fu(pts), dtype=np.float64)
    g = np.asarray(fg(pts), dtype=np.float64)
    box_d = _box_distance(pts, box)
    inside = u < -1.0e-6
    outside_box = box_d > 0.0
    inside_box = box_d <= 0.0
    abs_u = np.abs(u)
    skip = box_d > abs_u
    eval_out = outside_box & (box_d < abs_u)

    below = inside & eval_out
    above = inside & skip
    near_wall = inside & inside_box & (abs_u < 2.0e-3)
    assert np.any(below), 'need d<0 just outside the box with box_d < |d|'
    assert np.any(above), 'need d<0 skip (box_d > |d|) just outside the tool'
    assert np.any(near_wall), 'need d<0 inside the box near the cut wall'
    np.testing.assert_allclose(g, u, rtol=0.0, atol=1e-12)
    assert np.any(skip)
    # The skip samples are the ones just outside the padded box.
    skip_pts = pts[above]
    assert np.all(_box_distance(skip_pts, box) > 0.0)


def test_sdf_box_is_at_least_its_padded_aabb():
    """C2: ``sdf_box`` itself never underestimates its padded AABB.

    A point/line rectangle cut is untrusted (``_lines``), so the
    compiler does not wrap that operand. The skip algebra still
    needs this primitive to sit outside its own support.
    """
    hx, hy, hz = 0.008, 0.002, 0.0045
    pad = PAINT_BOX_PAD_M
    box = (0.0, 0.0, 0.0, hx + pad, hy + pad, hz + pad)
    rng = np.random.default_rng(2)
    pts = rng.uniform(-0.06, 0.06, size=(200, 3))
    box_d = _box_distance(pts, box)
    outside = box_d > 1.0e-12
    tool = PRIMITIVES['sdf_box'](
        pts, np.array([hx, hy, hz], dtype=np.float64))
    np.testing.assert_array_less(box_d[outside] - 1.0e-12, tool[outside])


@pytest.mark.parametrize(
    'factory, marker',
    [
        (_plate_with_hole, 'sdf_cylinder_z'),
        (_plate_with_polyline_cut, '_poly'),
        (lambda: _block_with_plane_circle('XZ'), 'sdf_cylinder('),
        (lambda: _block_with_plane_circle('YZ'), '_op'),
        (_plate_with_countersink, 'sdf_frustum'),
    ],
    ids=('cylinder_z', 'polyN', 'cylinder_y', 'cylinder_x', 'frustum'),
)
def test_operand_distance_is_at_least_box_distance(factory, marker):
    """C2: each emitted tool SDF is a lower bound of its padded AABB."""
    part = factory()
    glsl = _compile(part, cull=True)
    operands = [op for _n, _b, op in _guarded_operands(glsl)]
    helpers = _glsl_before_scene(glsl)
    if marker == '_poly':
        assert any(op.startswith('_op') for op in operands)
        assert '_poly' in helpers
    elif marker == '_op':
        assert any(op.startswith('_op') for op in operands)
    else:
        assert any(marker in op for op in operands)
    rng = np.random.default_rng(1)
    for _name, box_expr, operand in _guarded_operands(glsl):
        nums = [float(x) for x in re.findall(r'[-+]?\d+\.\d+', box_expr)]
        assert len(nums) == 6
        box = tuple(nums)
        pts = rng.uniform(
            [box[0] - box[3] - 0.04, box[1] - box[4] - 0.04,
             box[2] - box[5] - 0.04],
            [box[0] + box[3] + 0.04, box[1] + box[4] + 0.04,
             box[2] + box[5] + 0.04],
            size=(120, 3),
        )
        extras = np.array([
            [box[0] + box[3] + 0.002, box[1], box[2]],
            [box[0] - box[3] - 0.002, box[1], box[2]],
            [box[0], box[1] + box[4] + 0.002, box[2]],
            [box[0], box[1], box[2] + box[5] + 0.002],
        ])
        pts = np.vstack([pts, extras])
        box_d = _eval_expr(glsl, box_expr, pts)
        outside = box_d > 1.0e-12
        assert np.any(outside)
        operand_d = _eval_expr(glsl, operand, pts)
        np.testing.assert_array_less(
            box_d[outside] - 1.0e-12, operand_d[outside])


def test_frag_template_keys_shader_on_glsl_text():
    """C3: the program is built from GLSL text, not a part-hash key.

    Do not import ``KenformaGLViewport`` here — that file is the
    xvfb constructor list, and this test is host-only.
    """
    from kenforma.ui.gl.shaders import _FRAG_TEMPLATE
    assert '{SDF_SCENE}' in _FRAG_TEMPLATE
    rebuild = (
        Path(__file__).resolve().parents[1]
        / 'kenforma' / 'ui' / 'gl' / 'viewport.py'
    ).read_text(encoding='utf-8')
    assert "'SDF_SCENE':            self._sdf_glsl" in rebuild


def test_bool_cull_flip_invalidates_assembly_reuse():
    """C3: set_bool_cull must not serve a stale last_sdf_glsl."""
    part = _plate_with_hole()
    t1 = np.eye(4)
    t2 = np.eye(4)
    t2[0, 3] = 0.08
    asm = types.SimpleNamespace(
        instances=[
            types.SimpleNamespace(part=part, transform=t1),
            types.SimpleNamespace(part=part, transform=t2),
        ],
        name='cull-asm',
    )
    previous = set_bool_cull('on')
    try:
        compiler = GlslSdfCompiler()
        src_on = compiler.compile_assembly(asm)
        assert _guard_count(src_on) >= 1
        reused = compiler.update_assembly(asm)
        assert compiler.last_compile_stats.emitted is False
        assert reused == src_on
        set_bool_cull('off')
        src_off = compiler.update_assembly(asm)
        assert compiler.last_compile_stats.emitted is True
        assert _guard_count(src_off) == 0
        assert src_off != src_on
    finally:
        set_bool_cull(previous)
    assert bool_cull() == 'auto'
