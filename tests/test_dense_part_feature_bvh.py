"""G26 dense single-part feature BVH — resolver-level phase-1 build.

Maps spec acceptance (docs/design/sc-dense-part-feature-bvh.md on #2774)
to tests. Live ``pick_face_at`` is
``tests/test_dense_part_feature_bvh_display.py``. OCC boxes / edge
identity are ``tests/test_dense_part_feature_bvh_occ.py``. Not castle;
not the 1M path.
"""

from __future__ import annotations

import sys
import time

import pytest

from kenforma.color import ColorRegistry
from kenforma.gpu.face_pick import DEFAULT_TOLERANCE_M, FaceResolver
from kenforma.gpu.feature_bvh import (
    FEATURE_BVH_MIN_LEAVES, FeatureBvh, PAINT_BOX_PAD_M, _BODY_OP_KINDS,
    _FACE_MODIFYING_KINDS, _PICK_TOLERANCE_M, _clamp_union,
    _padded_tree_extents, invalidation_key, publishing_leaf_count,
    trusted_paint_boxes_si,
)
from kenforma.part import Material, Part, _PUBLIC_PART_METHODS
from kenforma.part.feature_names import face_stem, identifiers_for_stem
from kenforma.units import UnitSystem, degree, mm

from tests.dense_part_pick_fixture import (
    DENSE_PICK_NAME, assert_bvh_matches_linear, dense_counts,
    drafted_side_point_m, make_dense_pattern_pick_part, make_dense_pick_part,
    make_drafted_dense_pick_part, make_mixed_kind_pick_part,
    make_plate_plus_boss, placeable_entries, reason_class, sample_point_m,
)

from kenforma.features.registry import plugin_non_face_moving_methods as _plugin_non_face_moving_methods

#: Public Part methods that do not move an earlier leaf's faces past
#: the tree pad. A new face-moving kind (offset, move-face) must join
#: ``_FACE_MODIFYING_KINDS``, not this allowlist (GPU N-d).
#: Self-registering ``@register_feature`` plugins with ``modifies_faces=False``
#: join automatically.
_NON_FACE_MOVING_PUBLIC_METHODS = _plugin_non_face_moving_methods()


def test_fixture_is_dense_pick_plate_not_castle():
    part = make_dense_pick_part(64)
    n_feat, n_leaves, n_place = dense_counts(part)
    assert part.name == DENSE_PICK_NAME
    assert n_feat >= 130
    assert n_leaves == 65
    assert n_place == 70
    assert 'castle' not in part.name


def test_threshold_compares_leaf_count():
    assert FEATURE_BVH_MIN_LEAVES == 65
    below = make_dense_pick_part(63)
    on = make_dense_pick_part(64)
    assert publishing_leaf_count(below) == 64
    assert publishing_leaf_count(on) == 65
    assert FaceResolver(below).uses_feature_bvh is False
    assert FaceResolver(on).uses_feature_bvh is True


def test_resolver_cache_key_starts_with_part_id():
    from kenforma.ui.gl.viewport import KenformaGLViewport
    part = make_dense_pick_part(1)
    stub = type('V', (), {})()
    key = KenformaGLViewport._pick_resolver_key(stub, part)
    assert key[0] == id(part)


def test_pick_tolerance_literal_matches_face_pick():
    assert _PICK_TOLERANCE_M == DEFAULT_TOLERANCE_M


def test_trusted_box_rule_and_bucket():
    plate = make_dense_pick_part(1)
    tree = FeatureBvh(plate)
    assert tree.leaf('Plate').trusted and tree.leaf('Plate').box is not None
    assert tree.leaf('Cut_1').trusted and tree.leaf('Cut_1').box is not None
    assert tree.leaf('Plate').occ_box is None
    assert tree.leaf('Plate').raw_box is not None

    mixed = make_mixed_kind_pick_part()
    tree = FeatureBvh(mixed)
    for name in ('Pat', 'Mir', 'Drafted', 'ArcBoss', 'UpTo', 'TopRound',
                 'SideChamfer'):
        leaf = tree.leaf(name)
        assert leaf is not None, name
        assert leaf.trusted is False, name
        assert leaf.box is None, name  # no padded bbox_si fallback

    units = UnitSystem(length=mm, angle=degree)
    tiny = Part(name='bool_shell', units=units, material=Material.aluminum(),
                registry=ColorRegistry())
    z = 0.0 * mm

    @tiny.sketch(tiny.XY_plane, name='a')
    def a(sk):
        sk.polyline([(z, z), (10 * mm, z), (10 * mm, 10 * mm), (z, 10 * mm)])
        return sk

    @tiny.sketch(tiny.XY_plane, name='b')
    def b(sk):
        sk.polyline([(20 * mm, z), (30 * mm, z), (30 * mm, 10 * mm),
                     (20 * mm, 10 * mm)])
        return sk

    left = tiny.extrude(a, depth=8 * mm, name='Left')
    right = tiny.extrude(b, depth=8 * mm, name='Right')
    tiny.union(left, right, name='Join')
    tree = FeatureBvh(tiny)
    assert tree.leaf('Join').trusted is False and tree.leaf('Join').box is None
    assert tiny.feature_bbox_si(tiny.get_feature('Join')) is None

    boxed = Part(name='shell_box', units=units, material=Material.aluminum(),
                 registry=ColorRegistry())

    @boxed.sketch(boxed.XY_plane, name='box')
    def box(sk):
        sk.polyline([(z, z), (20 * mm, z), (20 * mm, 20 * mm), (z, 20 * mm)])
        return sk

    boxed.extrude(box, depth=20 * mm, name='Box')
    boxed.shell(2 * mm, openings='Box.top', name='Skin')
    tree = FeatureBvh(boxed)
    assert tree.leaf('Skin').trusted is False and tree.leaf('Skin').box is None


def test_product_bvh_build_does_not_evaluate_occ(monkeypatch):
    """GPU S1 / QA2 A2. Product FeatureBvh / pick must not evaluate OCC."""
    def _boom(*_a, **_k):
        raise AssertionError('OCC evaluator ran on the product BVH path')

    monkeypatch.setattr(
        'kenforma.geometry.face.NamedFace.occ_faces', _boom)
    monkeypatch.setattr(
        'kenforma.geometry.face.NamedFace._matched_occ_faces', _boom)
    try:
        from kenforma.export.step import FeatureEvaluator
    except ImportError:
        FeatureEvaluator = None
    else:
        monkeypatch.setattr(FeatureEvaluator, 'evaluate', _boom)

    part = make_dense_pick_part(64)
    tree = FeatureBvh(part)
    plate = tree.leaf('Plate')
    assert plate is not None and plate.trusted
    assert plate.occ_box is None
    _linear, bvh, checked, _skipped = assert_bvh_matches_linear(
        part, min_checked=65, max_skipped=0)
    assert bvh.uses_feature_bvh
    assert checked >= 65


def test_face_membership_is_identifiers_for_stem():
    part = make_mixed_kind_pick_part()
    ids = [face.identifier for face in part.named_faces()]
    tree = FeatureBvh(part)
    boss = tree.leaf('Boss')
    assert 'Boss.top' in boss.face_ids
    assert 'Pat.instance_1.Boss.top' not in boss.face_ids
    seed = tree.leaf('MirSeed')
    assert 'MirSeed.top' in seed.face_ids
    assert 'Mir.MirSeed.top' not in seed.face_ids
    assert 'Mir.MirSeed.top' in tree.leaf('Mir').face_ids
    rib = tree.leaf('Rib')
    assert 'Rib.top' in rib.face_ids
    assert 'Rib.occ_2.top' not in rib.face_ids
    assert any('.fillet' in ident for ident in tree.leaf('Plate').face_ids)
    for ident in tree.unclaimed_face_ids:
        assert ident in tree.bucket_face_ids
    for node in part.features:
        if node.kind == 'sketch':
            continue
        stem = face_stem(node)
        assert identifiers_for_stem(ids, stem) is not None


def test_identity_vs_linear_on_dense_pick_plate():
    part = make_dense_pick_part(64)
    n_feat, n_leaves, n_place = dense_counts(part)
    assert n_feat >= 130 and n_leaves == 65 and n_place == 70
    linear, tree, checked, skipped = assert_bvh_matches_linear(
        part, min_checked=65, max_skipped=0)
    walls = []
    for ident, attrs in placeable_entries(part):
        if not (ident.startswith('Cut_') and ident.endswith('.wall')):
            continue
        pt = sample_point_m(attrs)
        if pt is not None:
            walls.append((ident, pt))
    assert len(walls) == 64
    hits = 0
    for ident, pt in walls:
        got_l = linear.resolve(pt)[0]
        got_t = tree.resolve(pt)[0]
        assert got_l == ident
        assert got_t == ident
        hits += 1
    assert hits == 64
    empty = (5.0, 5.0, 5.0)
    got_l, why_l = linear.resolve(empty)
    got_t, why_t = tree.resolve(empty)
    assert got_l is None and got_t is None
    assert reason_class(why_l) == 'tolerance'
    assert why_t == 'no named face could be placed'


def test_rollback_to_plate_rebuilds_and_matches_linear():
    part = make_dense_pick_part(64)
    res = FaceResolver(part, use_bvh=True)
    before = res.invalidation_key
    part.rollback_to('Plate')
    res.resolve((0.02, 0.02, 0.008))
    assert res.invalidation_key != before
    assert_bvh_matches_linear(part)
    names = [face.identifier for face in part.named_faces()]
    assert len(names) == 70
    walls = [n for n in names if n.startswith('Cut_') and n.endswith('.wall')]
    assert len(walls) == 64

    pair = make_plate_plus_boss()
    pair.rollback_to('Plate')
    linear, tree, _checked, _skipped = assert_bvh_matches_linear(pair)
    from kenforma.drawing.binding.expected import expected_attrs
    boss_top = next(f for f in pair.named_faces() if f.identifier == 'Boss.top')
    pt = sample_point_m(expected_attrs(boss_top, pair))
    assert linear.resolve(pt)[0] == tree.resolve(pt)[0]


def test_mixed_kind_part_matches_linear():
    _linear, _tree, checked, skipped = assert_bvh_matches_linear(
        make_mixed_kind_pick_part(), min_checked=12, max_skipped=45)


def test_face_registry_token_and_key(monkeypatch):
    part = make_dense_pick_part(2)
    token0 = part.face_registry_token
    assert token0 > 0
    part._rebuild_face_registry()
    assert part.face_registry_token != token0
    part.suppress(part.get_feature('Cut_1'))
    token_sup = part.face_registry_token
    part.undo()
    token_undo = part.face_registry_token
    assert token_undo != token_sup
    part.redo()
    assert part.face_registry_token != token_undo

    res = FaceResolver(part, use_bvh=True)
    pt = (0.006, 0.006, 0.008)
    res.resolve(pt)
    key = invalidation_key(part)
    assert key[2] == tuple((n.name, bool(n.suppressed)) for n in part.features)
    hole = next(f for f in part.features if f.name == 'hole_1')
    circle = next(iter(hole.params['sketch']._circles.values()))
    circle._radius_si *= 1.25
    assert invalidation_key(part) != key

    def _boom(_self):
        raise AssertionError('geometry_hash was read on the per-query path')

    monkeypatch.setattr(type(part), 'geometry_hash', property(_boom))
    res.resolve(pt)


def test_token_bumps_when_datum_validation_raises(monkeypatch):
    part = make_dense_pick_part(1)
    token = part.face_registry_token

    def _boom(*_a, **_k):
        raise RuntimeError('datum')

    monkeypatch.setattr(
        'kenforma.geometry.datum.validate_datum_table', _boom)
    with pytest.raises(RuntimeError, match='datum'):
        part._rebuild_face_registry()
    assert part.face_registry_token != token


def test_ambiguous_rim_point_matches_linear_class():
    """Kernel N1. Shared Plate.side_0 / Plate.side_3 edge is ambiguous."""
    part = make_dense_pick_part(1)
    pt = (0.0, 0.0, 0.004)
    linear = FaceResolver(part, use_bvh=False)
    tree = FaceResolver(part, use_bvh=True)
    got_l, why_l = linear.resolve(pt)
    got_t, why_t = tree.resolve(pt)
    assert got_l is None and got_t is None
    assert reason_class(why_l) == reason_class(why_t) == 'ambiguous'


def test_edit_feature_drops_resolver_cache():
    """GPU N-a. Drive Edit Feature on a stub; ``_run_now_after_edit`` →
    ``load_part`` drops the viewport resolver cache.
    """
    pytest.importorskip('PyQt6')
    from kenforma.ui.feature_edit import ExtrudeEdit
    from kenforma.ui.gl.camera import OrbitCamera
    from kenforma.ui.gl.viewport import KenformaGLViewport
    from kenforma.ui.mainwindow import KenformaMainWindow

    source = (
        'from kenforma.units import mm\n'
        'from kenforma.part import Part\n'
        '\n'
        "part = Part(name='plate')\n"
        "part.extrude(profile, depth=12.0 * mm, name='Boss1')\n"
    )

    class _Compiler:
        def reset_assembly_state(self):
            return None

        def compile(self, _part):
            return ''

    class _Box:
        name = 'plate'
        features = ()

        def bbox_si(self):
            return (0.0, 0.0, 0.0), (0.02, 0.02, 0.02)

    class _Editor:
        def __init__(self):
            self._text = source

        def text(self):
            return self._text

        def setText(self, text):
            self._text = text

        def go_to_line(self, _n):
            return None

    class _Status:
        def __init__(self):
            self.error = None

        def show_error(self, msg):
            self.error = msg

        def show_message(self, _msg):
            return None

    class _Feat:
        name = 'Boss1'
        kind = 'extrude'
        params = {'depth_si': 0.012}

    view = KenformaGLViewport.__new__(KenformaGLViewport)
    view._camera = OrbitCamera()
    view._compiler = _Compiler()
    view._overlay = None
    view._rebuild_shader = lambda: None
    view.update = lambda: None
    stale = object()
    view._face_resolvers = {('stale',): stale}
    view._edge_resolvers = {('stale',): stale}

    feature = _Feat()
    host = type('W', (), {})()
    host._mate_result = type('R', (), {'assembly': None})()
    host._statusbar = _Status()
    host._selected_feature_name = 'Boss1'
    host._editor = _Editor()
    host._last_part = type('P', (), {
        'features': [feature],
        'active_features': [feature],
    })()
    host._dirty = False
    host._document_length_unit = lambda: 'mm'
    host._selected_feature = lambda: feature
    host._ask_extrude_edit = lambda edit, unit='mm': ExtrudeEdit(
        name=edit.name, depth=20.0, call_kind='extrude')
    host._update_title = lambda: None
    after_edit = []
    ran_now = []

    def _run_now():
        ran_now.append(True)

    def _run_now_after_edit():
        after_edit.append(True)
        view.load_part(_Box(), keep_camera=True)

    host._run_now = _run_now
    host._run_now_after_edit = _run_now_after_edit
    assert KenformaMainWindow._edit_feature(host, 'Boss1') is True
    assert host._statusbar.error is None
    assert after_edit == [True]
    assert ran_now == []
    assert 'depth=20.0 * mm' in host._editor.text()
    assert view._face_resolvers == {}
    assert view._edge_resolvers == {}


def test_live_resolver_matches_linear_after_product_edit():
    """GPU C1. A param change plus ``_rebuild_face_registry`` is the
    in-process token bump after Edit Feature rebuilds a new Part.
    """
    part = make_dense_pick_part(64)
    live = FaceResolver(part)
    assert live.uses_feature_bvh
    hole = next(f for f in part.features if f.name == 'hole_1')
    circle = next(iter(hole.params['sketch']._circles.values()))
    circle._radius_si *= 1.25
    part._rebuild_face_registry()
    linear = FaceResolver(part, use_bvh=False)
    samples = []
    for ident, attrs in placeable_entries(part):
        if attrs.get('kind') not in ('plane', 'cylinder'):
            continue
        pt = sample_point_m(attrs)
        if pt is not None:
            samples.append(pt)
    assert len(samples) >= 65
    for pt in samples:
        got_l, why_l = linear.resolve(pt)
        got_t, why_t = live.resolve(pt)
        if got_l is None and got_t is None:
            assert reason_class(why_l) == reason_class(why_t)
        else:
            assert got_l == got_t


def test_later_rotate_face_beyond_padding_demotes_trusted_leaf():
    """GPU HIGH. rotate_face names params['faces'] so the host demotes.

    atan(0.25) about the y=0 top edge lifts the 34 mm centroid by
    8.5 mm — past the 5.1 mm tree-box pad. Without a ``rotate_face``
    target the Plate leaf stays trusted and the tilted top is
    unpickable on a >=65-leaf part.
    """
    import math

    from kenforma.units import radian

    part = make_dense_pick_part(64)
    assert publishing_leaf_count(part) >= 65
    before = FeatureBvh(part)
    assert before.leaf('Plate') is not None
    assert before.leaf('Plate').trusted is True

    part.rotate_face(
        'Plate.top',
        ((0 * mm, 0 * mm, 8 * mm), (1.0, 0.0, 0.0)),
        math.atan(0.25) * radian,
        name='Tilt',
    )
    tree = FeatureBvh(part)
    plate = tree.leaf('Plate')
    assert plate is not None
    assert plate.trusted is False
    assert 'Plate.top' in tree.bucket_face_ids

    attrs = dict(placeable_entries(part))
    pt = sample_point_m(attrs['Plate.top'])
    assert pt is not None
    assert pt[2] == pytest.approx(0.0165, abs=1e-9)
    linear = FaceResolver(part, use_bvh=False)
    bvh = FaceResolver(part, use_bvh=True)
    assert bvh.uses_feature_bvh
    got_l, why_l = linear.resolve(pt)
    got_t, why_t = bvh.resolve(pt)
    assert got_l == 'Plate.top', (got_l, why_l)
    assert got_t == got_l, (got_t, why_t)


def test_later_move_face_beyond_padding_demotes_trusted_leaf():
    """GPU HIGH. move_face names params['faces'] so the host demotes.

    8 mm along +Z is past the 5.1 mm tree-box pad. Without a
    ``move_face`` target the Plate leaf stays trusted and the
    moved top is unpickable on a >=65-leaf part.
    """
    part = make_dense_pick_part(64)
    assert publishing_leaf_count(part) >= 65
    before = FeatureBvh(part)
    assert before.leaf('Plate') is not None
    assert before.leaf('Plate').trusted is True

    part.move_face(
        'Plate.top', (0 * mm, 0 * mm, 8 * mm), name='Raise')
    tree = FeatureBvh(part)
    plate = tree.leaf('Plate')
    assert plate is not None
    assert plate.trusted is False
    assert 'Plate.top' in tree.bucket_face_ids

    attrs = dict(placeable_entries(part))
    pt = sample_point_m(attrs['Plate.top'])
    assert pt is not None
    assert pt[2] == pytest.approx(0.016, abs=1e-9)
    linear = FaceResolver(part, use_bvh=False)
    bvh = FaceResolver(part, use_bvh=True)
    assert bvh.uses_feature_bvh
    got_l, why_l = linear.resolve(pt)
    got_t, why_t = bvh.resolve(pt)
    assert got_l == 'Plate.top', (got_l, why_l)
    assert got_t == got_l, (got_t, why_t)


def test_later_move_body_demotes_every_earlier_leaf():
    """GPU HIGH option (b). move_body has no face selector.

    20 mm along +X is past the 5.1 mm tree-box pad. Without a body-op
    demote the Plate leaf stays trusted and a pick on the moved top
    is culled. After demotion the leaf is untrusted, the clamp is
    off, and the bucket still scores the moved plane.
    """
    from kenforma.gpu.feature_bvh import publishing_leaf_nodes

    part = make_dense_pick_part(64)
    assert publishing_leaf_count(part) >= 65
    before = FeatureBvh(part)
    plate = before.leaf('Plate')
    assert plate is not None
    assert plate.trusted is True
    assert plate.box is not None
    stale_max_x = plate.box.max[0]

    part.move_body(
        'Plate', translate=(20 * mm, 0 * mm, 0 * mm), name='Shift')
    nodes = publishing_leaf_nodes(part)
    assert _clamp_union(part, nodes, {}) is None
    tree = FeatureBvh(part)
    plate = tree.leaf('Plate')
    assert plate is not None
    assert plate.trusted is False
    assert 'Plate.top' in tree.bucket_face_ids
    for leaf in tree.leaves:
        if leaf.kind in _BODY_OP_KINDS:
            continue
        if leaf.kind in ('extrude', 'cut_extrude'):
            assert leaf.trusted is False, leaf.name

    attrs = dict(placeable_entries(part))
    pt = sample_point_m(attrs['Plate.top'])
    assert pt is not None
    # On the moved top, just past the pre-move padded +X so a stale
    # tree box would cull. The predicted plane is unbounded in XY.
    query = (stale_max_x + 0.001, pt[1], pt[2])
    linear = FaceResolver(part, use_bvh=False)
    bvh = FaceResolver(part, use_bvh=True)
    assert bvh.uses_feature_bvh
    got_l, why_l = linear.resolve(query)
    got_t, why_t = bvh.resolve(query)
    assert got_l == 'Plate.top', (got_l, why_l, query)
    assert got_t == got_l, (got_t, why_t, query)


def test_later_wrap_beyond_padding_demotes_trusted_leaf():
    """GPU HIGH. wrap names params['faces'] so the host demotes.

    An 8 mm radial emboss is past the 5.1 mm tree-box pad. Without a
    ``wrap`` target the Boss leaf stays trusted and the emboss sits
    outside that box. The cylinder is offset from the 65-leaf plate
    so collect actually prunes.
    """
    depth_m = 8.0e-3
    assert depth_m > PAINT_BOX_PAD_M
    cx_m, r_m = 0.200, 0.020

    part = make_dense_pick_part(64)
    assert publishing_leaf_count(part) >= 65

    @part.sketch(part.XY_plane, name='blank')
    def blank(sk):
        sk.circle(sk.point(200 * mm, 0 * mm), 20 * mm)
        return sk

    part.extrude(blank, depth=40 * mm, name='Boss')
    before = FeatureBvh(part)
    host = before.leaf('Boss')
    assert host is not None
    assert host.trusted is True
    assert host.raw_box is not None
    assert 'Boss' in trusted_paint_boxes_si(part)
    padded = _padded_tree_extents(host.raw_box)
    emboss_pt = (cx_m + r_m + depth_m, 0.0, 0.010)
    assert not _box_contains_point(padded, emboss_pt)

    @part.sketch(part.XY_plane, name='stamp')
    def stamp(sk):
        sk.polyline([
            (2 * mm, 5 * mm), (12 * mm, 5 * mm),
            (12 * mm, 15 * mm), (2 * mm, 15 * mm),
        ])
        return sk

    part.wrap(
        stamp, 'Boss.lateral', mode='emboss', depth=8 * mm, name='Stamp')
    tree = FeatureBvh(part)
    boss = tree.leaf('Boss')
    assert boss is not None
    assert boss.trusted is False
    assert 'Boss.lateral' in tree.bucket_face_ids
    assert 'Boss' not in trusted_paint_boxes_si(part)
    assert 'Boss.lateral' in tree.collect(emboss_pt)


def test_later_draft_on_trusted_leaf_goes_to_bucket():
    """Kernel B1 / GPU C2 / QA2 A1. -40° at z=7.5 mm overhangs 6.29 mm."""
    part = make_drafted_dense_pick_part()
    tree = FeatureBvh(part)
    plate = tree.leaf('Plate')
    assert plate is not None
    assert plate.trusted is False
    assert 'Plate.side_0' in tree.bucket_face_ids
    linear = FaceResolver(part, use_bvh=False)
    bvh = FaceResolver(part, use_bvh=True)
    for z_mm in (1.0, 4.0, 7.5):
        pt = drafted_side_point_m(part, 'Plate.side_0', z_mm)
        assert pt is not None
        assert pt[2] == pytest.approx(z_mm / 1000.0, abs=1e-9)
        got_l, why_l = linear.resolve(pt)
        got_t, why_t = bvh.resolve(pt)
        assert got_l == 'Plate.side_0', (got_l, why_l, z_mm)
        assert got_t == got_l, (got_t, why_t, z_mm)


def test_public_feature_kinds_are_classified_for_face_modifiers():
    """GPU N-d. A new face-moving kind cannot skip ``_FACE_MODIFYING_KINDS``."""
    assert _FACE_MODIFYING_KINDS <= _PUBLIC_PART_METHODS
    unclassified = (
        _PUBLIC_PART_METHODS
        - _FACE_MODIFYING_KINDS
        - _NON_FACE_MOVING_PUBLIC_METHODS
    )
    assert unclassified == set(), (
        f'unclassified public Part method(s) {sorted(unclassified)}: '
        f'if the kind can move an earlier leaf face, add it to '
        f'_FACE_MODIFYING_KINDS; otherwise add it to '
        f'_NON_FACE_MOVING_PUBLIC_METHODS'
    )
    overlap = _FACE_MODIFYING_KINDS & _NON_FACE_MOVING_PUBLIC_METHODS
    assert overlap == set(), sorted(overlap)


def test_later_fillet_edge_selector_demotes_owner():
    """Kernel B1. Edge selector ``Plate.bottom.edge_0`` must hit Plate."""
    part = make_dense_pick_part(1)
    part.fillet('Plate.bottom.edge_0', radius=1.0 * mm, name='Corner')
    tree = FeatureBvh(part)
    assert tree.leaf('Plate').trusted is False
    assert 'Plate.bottom' in tree.bucket_face_ids
    fillet_ids = [face.identifier for face in part.named_faces()
                  if '.fillet' in face.identifier]
    ident = fillet_ids[0] if fillet_ids else 'Plate.bottom'
    attrs = dict(placeable_entries(part))
    pt = sample_point_m(attrs[ident])
    linear = FaceResolver(part, use_bvh=False)
    bvh = FaceResolver(part, use_bvh=True)
    assert linear.resolve(pt)[0] == bvh.resolve(pt)[0]


def test_compiler_disagreement_on_trusted_leaf_goes_to_bucket():
    part = make_plate_plus_boss()
    tree = FeatureBvh(part)
    leaf = tree.leaf('Boss')
    assert leaf is not None and leaf.trusted is True
    tree._apply_compiler_disagreement('Boss', (0.0, 0.0, 0.0, 1.0, 1.0, 1.0))
    assert set(leaf.face_ids) <= set(tree.bucket_face_ids)
    FaceResolver(part, use_bvh=True).resolve((0.02, 0.02, 0.014))


def test_distance_to_face_call_ratio():
    part = make_dense_pick_part(64)
    points = []
    for _ident, attrs in placeable_entries(part):
        if attrs.get('kind') not in ('plane', 'cylinder'):
            continue
        pt = sample_point_m(attrs)
        if pt is not None:
            points.append(pt)
    assert len(points) >= 65
    linear = FaceResolver(part, use_bvh=False)
    tree = FaceResolver(part, use_bvh=True)
    for pt in points:
        got_l, why_l = linear.resolve(pt)
        got_t, why_t = tree.resolve(pt)
        if got_l is None and got_t is None:
            assert reason_class(why_l) == reason_class(why_t)
        else:
            assert got_l == got_t

    import kenforma.gpu.face_pick as fp

    def _run(res):
        fp._distance_to_face_calls = 0
        t0 = time.perf_counter()
        for pt in points:
            res.resolve(pt)
        elapsed = time.perf_counter() - t0
        return fp._distance_to_face_calls / float(len(points)), elapsed

    _run(linear)
    _run(tree)
    lin_means, tree_means, lin_times, tree_times = [], [], [], []
    for _ in range(3):
        m, t = _run(linear)
        lin_means.append(m)
        lin_times.append(t)
        m, t = _run(tree)
        tree_means.append(m)
        tree_times.append(t)
    ratio = (sum(tree_means) / 3.0) / (sum(lin_means) / 3.0)
    med_time = sorted(a / b for a, b in zip(tree_times, lin_times))[1]
    print(f'distance_to_face call ratio={ratio:.4f} '
          f'median_time_ratio={med_time:.4f}', file=sys.stderr)
    assert ratio <= 0.25, ratio


def _box_contains_point(box, point) -> bool:
    lo, hi = box
    return all(lo[i] <= point[i] <= hi[i] for i in range(3))


def _assert_boxes_close(got, expected, *, abs=1e-12):
    assert got is not None and expected is not None
    for end in (0, 1):
        for i in range(3):
            assert got[end][i] == pytest.approx(expected[end][i], abs=abs), (
                got, expected)


def _assert_boxed_instance_samples_inside(part, tree):
    """GPU #3142: each boxed instance's placeable sample sits in leaf.box."""
    placeable = dict(placeable_entries(part))
    for leaf in tree.leaves:
        if not leaf.trusted or leaf.box is None:
            continue
        if '.instance_' not in leaf.name and not leaf.name.endswith('.mirrored'):
            continue
        for ident in leaf.face_ids:
            attrs = placeable.get(ident)
            if attrs is None:
                continue
            pt = sample_point_m(attrs)
            if pt is None:
                continue
            point = (float(pt[0]), float(pt[1]), float(pt[2]))
            assert leaf.box.distance_squared_to(point) == 0.0, (
                ident, point, leaf.box.min, leaf.box.max)


def _rotate_z_box(raw, theta):
    from kenforma.gpu.feature_bvh import _rotate_box
    return _rotate_box(raw, (0.0, 0.0, 1.0), theta)


def _blank(name='p'):
    return Part(name=name, units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum(), registry=ColorRegistry())


def test_pattern_instances_get_transformed_seed_boxes():
    part = make_dense_pattern_pick_part()
    tree = FeatureBvh(part)
    hole = tree.leaf('Hole')
    assert hole is not None and hole.trusted and hole.raw_box is not None
    step = 2.0 * __import__('math').pi / 64.0
    for i in range(1, 64):
        leaf = tree.leaf(f'BoltCircle.instance_{i}')
        assert leaf is not None and leaf.trusted, i
        assert leaf.box is not None and leaf.kind == 'pattern_circular'
        _assert_boxes_close(leaf.raw_box, _rotate_z_box(hole.raw_box, i * step))
        assert f'BoltCircle.instance_{i}.Hole.wall' in leaf.face_ids
        assert f'BoltCircle.instance_{i}.Hole.wall' not in tree.bucket_face_ids
        assert 'Hole.wall' not in leaf.face_ids
    assert tree.leaf('BoltCircle').trusted is False
    assert tree.leaf('BoltCircle').box is None

    boss = tree.leaf('Boss')
    assert boss is not None and boss.trusted and boss.raw_box is not None
    from kenforma.gpu.feature_bvh import _translate_box
    cells = ((1, (0.008, 0.0, 0.0)), (2, (0.016, 0.0, 0.0)),
             (3, (0.0, 0.008, 0.0)), (4, (0.008, 0.008, 0.0)),
             (5, (0.016, 0.008, 0.0)))
    for idx, trans in cells:
        leaf = tree.leaf(f'BossGrid.instance_{idx}')
        assert leaf is not None and leaf.trusted, idx
        _assert_boxes_close(leaf.raw_box, _translate_box(boss.raw_box, trans))
        assert f'BossGrid.instance_{idx}.Boss.top' in leaf.face_ids
        assert 'Boss.top' not in leaf.face_ids

    seed = tree.leaf('MirSeed')
    mirrored = tree.leaf('Mir.mirrored')
    assert seed is not None and seed.trusted and mirrored is not None
    assert mirrored.trusted and mirrored.kind == 'mirror'
    from kenforma.gpu.feature_bvh import _reflect_box
    _assert_boxes_close(mirrored.raw_box, _reflect_box(seed.raw_box, 'YZ', 0.0))
    assert 'Mir.MirSeed.top' in mirrored.face_ids
    assert 'Mir.MirSeed.top' not in seed.face_ids
    assert tree.leaf('Mir').trusted is False
    _assert_boxed_instance_samples_inside(part, tree)


def test_pattern_identity_vs_linear():
    patterned = make_dense_pattern_pick_part()
    assert FaceResolver(patterned).uses_feature_bvh
    assert_bvh_matches_linear(patterned, min_checked=65)
    assert_bvh_matches_linear(make_mixed_kind_pick_part(), min_checked=12)


def test_pattern_distance_to_face_call_ratio():
    part = make_dense_pattern_pick_part()
    linear, tree, checked, _skipped = assert_bvh_matches_linear(
        part, min_checked=65)
    assert tree.uses_feature_bvh and checked >= 65
    points = []
    for _ident, attrs in placeable_entries(part):
        if attrs.get('kind') not in ('plane', 'cylinder'):
            continue
        pt = sample_point_m(attrs)
        if pt is None:
            continue
        got_l, why_l = linear.resolve(pt)
        if got_l is None and reason_class(why_l) == 'ambiguous':
            continue
        points.append(pt)
    assert len(points) >= 65

    import kenforma.gpu.face_pick as fp

    def _run(res):
        fp._distance_to_face_calls = 0
        t0 = time.perf_counter()
        for pt in points:
            res.resolve(pt)
        return fp._distance_to_face_calls / float(len(points)), time.perf_counter() - t0

    _run(linear)
    _run(tree)
    lin_means, tree_means = [], []
    for _ in range(3):
        lin_means.append(_run(linear)[0])
        tree_means.append(_run(tree)[0])
    ratio = (sum(tree_means) / 3.0) / (sum(lin_means) / 3.0)
    print(f'pattern distance_to_face call ratio={ratio:.4f}', file=sys.stderr)
    assert ratio <= 0.25, ratio


def test_untrusted_seed_pattern_stays_in_bucket():
    part = _blank('untrusted_seed')
    z = 0.0 * mm

    @part.sketch(part.XY_plane, name='d')
    def d(sk):
        sk.polyline([(z, z), (8 * mm, z), (8 * mm, 8 * mm), (z, 8 * mm)])
        return sk

    drafted = part.extrude(d, depth=10 * mm, draft=20 * degree, name='Drafted')
    part.pattern_linear(drafted, direction='+X', spacing=12 * mm, count=3, name='Pat')
    tree = FeatureBvh(part)
    assert tree.leaf('Drafted').trusted is False
    assert tree.leaf('Pat').trusted is False and tree.leaf('Pat').box is None
    assert tree.leaf('Pat.instance_1') is None
    assert any(ident.startswith('Pat.instance_') for ident in tree.bucket_face_ids)


def test_skip_and_symmetric_circular_instances():
    part = _blank('skip_sym')
    z = 0.0 * mm

    @part.sketch(part.XY_plane, name='pl')
    def pl(sk):
        sk.polyline([(-40 * mm, -40 * mm), (40 * mm, -40 * mm),
                     (40 * mm, 40 * mm), (-40 * mm, 40 * mm)])
        return sk

    part.extrude(pl, depth=8 * mm, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=8 * mm)

    @part.sketch(top, name='h')
    def h(sk):
        sk.circle(sk.point(25 * mm, z, name='c'), 2 * mm, name='h')
        return sk

    hole = part.cut_extrude(h, depth=8 * mm, name='Hole')
    part.pattern_circular(
        hole, axis=part.axis.Z, count=8, skip=[3, 6], symmetric=True, name='Bolt')
    tree = FeatureBvh(part)
    present = {i for i in range(1, 8) if i not in (3, 6)}
    for i in present:
        leaf = tree.leaf(f'Bolt.instance_{i}')
        assert leaf is not None and leaf.trusted, i
        _assert_boxes_close(
            leaf.raw_box,
            _rotate_z_box(tree.leaf('Hole').raw_box, i * (2.0 * __import__('math').pi / 8.0)))
    assert tree.leaf('Bolt.instance_3') is None
    assert tree.leaf('Bolt.instance_6') is None
    names = [face.identifier for face in part.named_faces()]
    assert 'Bolt.instance_3.Hole.wall' not in names
    assert 'Bolt.instance_6.Hole.wall' not in names


def test_later_fillet_on_one_instance_demotes_only_that_instance():
    part = _blank('fillet_one')
    z = 0.0 * mm

    @part.sketch(part.XY_plane, name='pl')
    def pl(sk):
        sk.polyline([(z, z), (40 * mm, z), (40 * mm, 20 * mm), (z, 20 * mm)])
        return sk

    part.extrude(pl, depth=8 * mm, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=8 * mm)

    @part.sketch(top, name='b')
    def b(sk):
        sk.polyline([(2 * mm, 2 * mm), (8 * mm, 2 * mm),
                     (8 * mm, 8 * mm), (2 * mm, 8 * mm)])
        return sk

    boss = part.extrude(b, depth=6 * mm, name='Boss')
    part.pattern_linear(boss, direction='+X', spacing=12 * mm, count=3, name='Row')
    part.fillet('Row.instance_1.Boss.top', radius=0.4 * mm, name='RoundOne')
    tree = FeatureBvh(part)
    one = tree.leaf('Row.instance_1')
    two = tree.leaf('Row.instance_2')
    assert one is not None and one.trusted is False
    assert two is not None and two.trusted is True and two.box is not None
    assert 'Row.instance_1.Boss.top' in tree.bucket_face_ids
    assert 'Row.instance_2.Boss.top' not in tree.bucket_face_ids
    assert tree.leaf('Boss').trusted is True


def test_custom_axis_pattern_stays_in_bucket():
    part = _blank('custom_axis')
    z = 0.0 * mm

    @part.sketch(part.XY_plane, name='pl')
    def pl(sk):
        sk.polyline([(z, z), (30 * mm, z), (30 * mm, 30 * mm), (z, 30 * mm)])
        return sk

    part.extrude(pl, depth=8 * mm, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=8 * mm)

    @part.sketch(top, name='h')
    def h(sk):
        sk.circle(sk.point(10 * mm, 8 * mm, name='c'), 2 * mm, name='h')
        return sk

    hole = part.cut_extrude(h, depth=8 * mm, name='Hole')
    part.pattern_circular(hole, axis='diag', count=6, name='Custom')
    tree = FeatureBvh(part)
    assert tree.leaf('Custom').trusted is False and tree.leaf('Custom').box is None
    assert tree.leaf('Custom.instance_1') is None
    assert any(ident.startswith('Custom.instance_') for ident in tree.bucket_face_ids)


def test_rollback_and_undo_rebuild_pattern_tree():
    part = make_dense_pattern_pick_part()
    res = FaceResolver(part, use_bvh=True)
    before = res.invalidation_key
    assert res.feature_bvh.leaf('BoltCircle.instance_1').trusted
    part.rollback_to('Plate')
    res.resolve((0.0, 0.0, 0.008))
    assert res.invalidation_key != before
    assert_bvh_matches_linear(part)
    part.undo()
    res.resolve((0.035, 0.0, 0.008))
    assert res.feature_bvh is not None
    assert res.feature_bvh.leaf('BoltCircle.instance_1').trusted
    assert_bvh_matches_linear(part, min_checked=65)
