"""B-rep evaluation uses the same active-feature rule as the viewport.

On main ``fb2f245c`` ``FeatureEvaluator.evaluate`` walked every node in
``Part._features``. Suppressing ``HolePattern`` on ``bracket.kenforma``
and ``rollback_to('Boss1')`` left the solid at 96512.488 mm³ — the
volume of the part with every hole still cut. The viewport, which
reads ``Part.active_features``, had already dropped those features.

The rule lives in ``kenforma.part.active``. ``Part.active_features``,
the evaluator and the viewport compiler all call it. A pattern or
mirror whose source chain contains any inactive feature is skipped,
with one warning. A rebuild with no solid is ``NoActiveSolid``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.part.active import (
    NoActiveSolid,
    active_feature_nodes,
    has_active_solid,
    no_active_solid_error,
    skipped_dependents,
)
from kenforma.runner import KenformaRunner


EXAMPLES = Path(__file__).parent.parent / 'examples'

# Geometry hashes of every example that builds a Part. Taken on main
# fb2f245c, except ``lifting_eye``, which is the #2563 rebuild then
# the #3316 name-only move (Bolt1–4 / HoistBore drop phantom
# ``.bottom``; volume unchanged), and ``first_hour``, which moves
# because ``Boss.bottom`` is now INTERIOR (union weld). Status
# only; the solid is unchanged.
# ``oring_endcap`` / ``oring_housing`` / ``oring_piston`` hashes from
# a real run on #3911 (stored groove_squeeze_pct, still in the hash).
# Volumes stay on the #3907 Chart 4-2 radial G pins: gland depth,
# width and edge radius did not move. ``part_geometry_hash`` does not
# include the rollback bar (that is the approved v2 of the hash) and
# must not move when nothing is suppressed and no bar is set.
EXAMPLE_GEOMETRY_HASHES = {
    'b165_flange.kenforma': 'sha256:1cd0728e3c2c84b000dba7869bded7e96e90d51928d568e66749cc063cafcd79',  # re-pinned for l39_565: Class 150/300 RF overall length = B16.5-2020 Y + RF
    'b165_rtj_flange.kenforma': 'sha256:188b3ba9a1cbac3f4ce9853aeba6f01dff5ca37928ca7b098215f1229a49e6d5',  # re-pinned for #3908: slip-on bore B per B16.5
    'bolt.kenforma': 'sha256:60fe7c35fed2a2fcdb6917360b999fc13ad5f505104f5ba2e77709fafe934ecf',
    'bracket.kenforma': 'sha256:977fd2741f884512b4f488d0e049ae4093455fdc5692aa6b4bff3a44b0d7f739',
    'castle_dice_tower.kenforma': 'sha256:8ed55c3431685b743d839b453c4109b9c7b4cd9c31e4b02ed8713df52fa832f8',
    'chamfered_block.kenforma': 'sha256:58a15461f2d6b18e6c4d326de0205d5377218072aeb80ead715ced783d84b86c',
    'coffee_mug.kenforma': 'sha256:b1099713fb7d9ff1c40f3897349f7f99a832e6ae440bbee80920b8077e79c0ac',
    'cut_plate.kenforma': 'sha256:b5d9b3935483e0c51cd62ed2ab9dbb7e1b292f25b36eeef28d55a4f2d8af2c45',
    'drilled_block.kenforma': 'sha256:56410b5c4401ecb814d2c977d9b19faea014ef6d0c8cbc1808f364aebd98fc8e',
    'eccentric_reducer.kenforma': 'sha256:a5b41f9ee80bea8313a68fa22fa842f2bf4259cb1375de82275f8b9fc1728047',
    'filleted_block.kenforma': 'sha256:13add38db0dd1e9705be4ea89378816b1cda5730c748d081d87b0eb3472945a1',
    'first_hour.kenforma': 'sha256:d6fbb661f0a677241576fd0de0f81ebca9fecd072df37f8d806fb1ea3d038f9a',
    'gdt_pad.kenforma': 'sha256:eb25d2f995a32b6b9ce241f5d454625338c641c9265da3d045ac642d49545045',
    'gearbox_flange.kenforma': 'sha256:9dc5b783b2f66c0f0464bcf38ed87f42800f241169331ce325e93b9279fdf8af',
    'gusset_weldment.kenforma': 'sha256:4a243e1b4566a0f3c6bdab7d12419407627688781dd2f15cbfc33107612edebe',
    'hole_plate.kenforma': 'sha256:1b9aa0a0593edd2263c5c74f20eb1b1fadcba97d691b8a7239694c04b3037900',  # re-pinned for ISO tap drill D-P
    'lifting_eye.kenforma': 'sha256:f06c7c5d34c875a3cb02ab9bf679ed3efd82b8ae58064ea981d49e0a1b274331',
    'm8_hex_bolt.kenforma': 'sha256:5e2066d75e9fab7c0324d2daf9fd4f48f121acb62b027f1395e6649533aab4ad',
    'mount_plate.kenforma': 'sha256:387f5fb56d483d4bf93983a1da335c2db9b8b37282d4c94305f525c17836ab8a',
    'nozzle.kenforma': 'sha256:8065f4d318740dc3e151f3755c736db971eda1c72d810162dfc075a634d8d50e',
    'open_box.kenforma': 'sha256:6267b925c503cf8d5ee88b60cf867b8ad4a7e6224016549e643310bb0edb89fd',
    'oring_endcap.kenforma': 'sha256:5bc84467bdfeb0d335282caa761294e4f3adf02e1ecb7cdf952121f5ab7be428',  # #3911 squeeze_pct
    'oring_housing.kenforma': 'sha256:82d8ff2a18794316a5ef725e20e207e2b5951d35a01c5fe57d207267bc2661dd',  # #3911 squeeze_pct
    'oring_piston.kenforma': 'sha256:57be3dda8e26f53a6c2673b2423b593f1962128c74ef096c1ab077292a9ebf2b',  # #3911 squeeze_pct
    'patterned_plate.kenforma': 'sha256:b97d82c525327aa4956d403465864df6a057e30383cfbf83a69c4f32ac7b40da',
    'pipe_expansion_loop.kenforma': 'sha256:d01dc26aa2a04d38309595ebb50ccb798965e767a8d0c836b5949d7634a2f55c',
    'pipe_reducer.kenforma': 'sha256:9abc8321178665574a069885ec1a919bf786ab0ce6509de686df3b2af1f6dcfd',
    'sae_manifold.kenforma': 'sha256:018025f674701cbde9943bcd32048dd157a46121c5313cef1262113b1fd86919',
    'shelled_block.kenforma': 'sha256:34de907c983b04935a48209e41492c3819184af412aee429f6a857b37003af18',
    'spur_gear.kenforma': 'sha256:ea032a7b018414c8baeaddb1bf3072c4d814632a502921f2789738caa167efc8',
    'starfighter_cannon.kenforma': 'sha256:7659169c2db0503869728ffed4917dad08fec456ad75afe2eb32428ddd222b64',
    'starfighter_engine.kenforma': 'sha256:a3b388bea693a43a50edbad521e5ade9fb72d99f4d376806088d02b71c0a2c82',
    'starfighter_fuselage.kenforma': 'sha256:974cac1d9f4a3f54607baf44d1b400aeaeb452be5ae57b8e988a47a297fca89b',
    'starfighter_wing.kenforma': 'sha256:855aa032715cda4b72e09a7cc1a86850292833621899de53c074a0d9f03330a6',
    'tapped_flange.kenforma': 'sha256:bfad25205671534391ddd3c9744308d94bcc6e2efd365448544d059cf897cb24',  # re-pinned for ISO tap drill D-P
    'transparency_inner.kenforma': 'sha256:52f43903fa1da55d0f937e34834c4578eb7a8db8d9a5304173b7531914134d04',
    'transparency_shell.kenforma': 'sha256:318c65bf286b112ed011c8b7d6f49763d30998ccfbb201d62d8bcc38bdbb5337',
    'turbine_vane.kenforma': 'sha256:93a73eda30314bbd266af9c33c91b0a7833751d2decaafa368a1965f3ad37f97',
    'turbopump_impeller.kenforma': 'sha256:9c00ef382f0adf8aa97bf358c913296f216b4dbdd9ff435c1d506c9a4d724e55',
    'volute_casing.kenforma': 'sha256:25ed381d643a11197ce429567b332f221f75d1d4cd9ff2a5802fe4ee8f856546',
}

# Volumes (mm³) of the same parts, pythonocc 8.0.1. ``coffee_mug``
# was re-measured on 8.0.1 when ``_extrude`` started honouring
# ``symmetric``; the digits match the earlier 7.9.0 reading. The
# finger hole now clears the handle, and the solid is smaller by
# the half that used to stay (1087.55 mm³, ``π·r²·t/2``).
# ``lifting_eye`` is the rebuilt pad eye from #2563.
# ``pipe_expansion_loop`` is the 7.9 measurement once the bore
# sweep finishes. The loop used to raise FeatureBuildError:
# pythonocc 7.9 ``MakePipeShell`` did not finish a second profile
# on the line+arc centerline. That sweep now builds, so the
# volume is pinned with the others. An unmodified part must still
# measure this, because nothing suppressed and no rollback means
# the active list is the whole tree.
EXAMPLE_VOLUMES_MM3 = {
    'b165_flange.kenforma': 668117.6027909971,  # re-pinned for l39_565: Class 150/300 RF overall length = B16.5-2020 Y + RF
    'b165_rtj_flange.kenforma': 1320884.4910820536,  # re-pinned for #3908: slip-on bore B per B16.5
    'bolt.kenforma': 2675.3477175094577,
    'bracket.kenforma': 96512.48822309863,
    'castle_dice_tower.kenforma': 548886.5417679943,
    'chamfered_block.kenforma': 49610.666666666664,
    'coffee_mug.kenforma': 181531.3333897674,
    'cut_plate.kenforma': 30391.504561362028,
    'drilled_block.kenforma': 37193.62842102152,
    'eccentric_reducer.kenforma': 60061.72666330257,
    'filleted_block.kenforma': 63701.32735140102,
    'first_hour.kenforma': 19199.999999999996,
    'gdt_pad.kenforma': 3600.0,
    'gearbox_flange.kenforma': 503314.1712198847,
    'gusset_weldment.kenforma': 383559.71674999996,
    'hole_plate.kenforma': 24800.527501514465,  # re-pinned for ISO tap drill D-P
    'lifting_eye.kenforma': 120740.75553209553,
    'm8_hex_bolt.kenforma': 2021.5630874814206,
    'mount_plate.kenforma': 144768.73233464785,
    'nozzle.kenforma': 495616.40232898184,
    'open_box.kenforma': 21160.094374962282,
    'oring_endcap.kenforma': 24646.44218856903,
    'oring_housing.kenforma': 101201.61935123328,  # #3907 Chart 4-2 radial G
    'oring_piston.kenforma': 150318.61992941084,  # #3907 Chart 4-2 radial G
    'patterned_plate.kenforma': 11695.221315766143,
    'pipe_expansion_loop.kenforma': 965813.824848978,
    'pipe_reducer.kenforma': 85263.851801268,
    'sae_manifold.kenforma': 144804.00915550292,
    'shelled_block.kenforma': 14562.499999999993,
    'spur_gear.kenforma': 33527.960010901756,
    'starfighter_cannon.kenforma': 203575.27513407092,
    'starfighter_engine.kenforma': 793321.28218006,
    'starfighter_fuselage.kenforma': 8983993.322617602,
    'starfighter_wing.kenforma': 651418.7517667792,
    'tapped_flange.kenforma': 21991.14857512855,  # re-pinned for ISO tap drill D-P
    'transparency_inner.kenforma': 17533.500809884215,
    'transparency_shell.kenforma': 67858.40131753958,
    'turbine_vane.kenforma': 314152.34576038783,
    'turbopump_impeller.kenforma': 140522.53403164152,
    'volute_casing.kenforma': 1234976.4110666213,
}

# What the pre-fix evaluator reported for bracket in every state,
# because it applied HolePattern and Cut1 even after they had left
# the active set.
STALE_BRACKET_MM3 = EXAMPLE_VOLUMES_MM3['bracket.kenforma']


def _load(name: str):
    result = KenformaRunner().run(str(EXAMPLES / name))
    assert result.part is not None, name
    return result.part


def _bracket():
    return _load('bracket.kenforma')


# ── The rule, without a solid ─────────────────────────────────────────────────


class TestActiveFeatureNodes:

    def test_the_property_is_the_helper(self):
        part = _bracket()
        assert part.active_features == active_feature_nodes(part)
        assert [n.name for n in part.active_features] == [
            n.name for n in part.features]

    def test_suppress_and_rollback_filter_the_same_list(self):
        part = _bracket()
        pattern = part.get_feature('HolePattern')
        part.suppress(pattern)
        active = active_feature_nodes(part)
        assert pattern not in active
        assert pattern in part._features
        assert part.active_features == active

        part.rollback_to('Boss1')
        active = active_feature_nodes(part)
        assert [n.name for n in active] == ['flange_profile', 'Boss1']
        assert part.active_features == active
        # The old evaluator walked this list, pattern included.
        assert any(n.name == 'HolePattern' for n in part._features)
        assert any(n.name == 'Cut1' for n in part._features)

    def test_viewport_compiler_emits_the_helper_list(self):
        """Suppressing the pattern leaves the seed hole and drops the copies.

        ``GlslSdfCompiler`` is what the viewport compiles. One cylinder
        is Cut1; the three patterned copies are gone. Rolling back to
        Boss1 drops the seed as well.
        """
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        part = _bracket()
        full = GlslSdfCompiler().compile(part)
        assert full.count('sdf_cylinder_z(') == 4

        part.suppress(part.get_feature('HolePattern'))
        assert [n.name for n in active_feature_nodes(part)] == [
            n.name for n in part.active_features]
        suppressed = GlslSdfCompiler().compile(part)
        assert suppressed.count('sdf_cylinder_z(') == 1

        part.unsuppress(part.get_feature('HolePattern'))
        part.rollback_to('Boss1')
        rolled = GlslSdfCompiler().compile(part)
        assert rolled.count('sdf_cylinder_z(') == 0

    def test_import_helpers_use_the_active_set(self):
        from kenforma.geometry.step_import import (
            has_native_solid, import_has_native_edits, imported_feature_nodes,
        )

        class Node:
            def __init__(self, name, kind, suppressed=False, params=None):
                self.name = name
                self.kind = kind
                self.suppressed = suppressed
                self.params = {} if params is None else params

        class Fake:
            def __init__(self, nodes, rollback=None):
                self._features = nodes
                self._rollback_index = rollback
                self._face_registry = None

        imported = Node('Housing', 'import_step')
        cut = Node('Pocket', 'cut_extrude')
        native = Node('Boss', 'extrude')
        part = Fake([imported, cut, native])
        assert [n.name for n in imported_feature_nodes(part)] == ['Housing']
        assert has_native_solid(part) is True
        assert import_has_native_edits(part) is True

        cut.suppressed = True
        assert import_has_native_edits(part) is False
        cut.suppressed = False

        # Bar parked on the import: the cut and the extrude are past it.
        part._rollback_index = 0
        assert imported_feature_nodes(part) == [imported]
        assert has_native_solid(part) is False
        assert import_has_native_edits(part) is False

    def test_a_rolled_back_or_suppressed_draft_is_not_predicted(self, monkeypatch):
        from kenforma.drawing.binding import expected as mod

        class Node:
            def __init__(self, name, kind, suppressed=False):
                self.name = name
                self.kind = kind
                self.suppressed = suppressed
                self.params = {'faces': ['Boss.lateral']}

        class Fake:
            def __init__(self, nodes, rollback=None):
                self._features = nodes
                self._rollback_index = rollback
                self._building_feature = None

        calls = []

        def spy(attrs, node, part):
            calls.append(node.name)
            return {'kind': 'cone'}

        monkeypatch.setattr(mod, '_apply_one_draft', spy)
        boss = Node('Boss', 'extrude')
        taper = Node('Taper', 'draft')
        attrs = {'kind': 'cylinder'}

        parked = Fake([boss, taper], rollback=0)
        assert mod._apply_drafts_to_attrs(attrs, parked, 'Boss.lateral') is attrs
        assert calls == []

        taper.suppressed = True
        live = Fake([boss, taper], rollback=None)
        assert mod._apply_drafts_to_attrs(attrs, live, 'Boss.lateral') is attrs
        assert calls == []

        taper.suppressed = False
        got = mod._apply_drafts_to_attrs(attrs, live, 'Boss.lateral')
        assert calls == ['Taper']
        assert got['kind'] == 'cone'

    def test_an_inactive_middle_link_drops_the_rest_of_the_chain(self):
        """One forward pass. A suppressed pattern is not live, so the
        pattern and the mirror that copy it are skipped, not applied.
        """

        class Node:
            def __init__(self, name, kind, suppressed=False, params=None):
                self.name = name
                self.kind = kind
                self.suppressed = suppressed
                self.params = {} if params is None else params

        class Fake:
            def __init__(self, nodes, rollback=None):
                self._features = nodes
                self._rollback_index = rollback

        cut = Node('Cut1', 'cut_extrude')
        row = Node('Row', 'pattern_linear', suppressed=True,
                   params={'feature': 'Cut1'})
        bolt = Node('Bolt', 'pattern_linear', params={'feature': 'Row'})
        mir = Node('Mir', 'mirror', params={'feature': 'Bolt'})
        part = Fake([Node('Plate', 'extrude'), cut, row, bolt, mir])
        assert [n.name for n in active_feature_nodes(part)] == [
            'Plate', 'Cut1']
        dropped = skipped_dependents(part)
        assert [n.name for n, _why in dropped] == ['Bolt', 'Mir']
        assert all('skipped' in why or 'source' in why for _n, why in dropped)
        assert 'Row' not in [n.name for n, _why in dropped]

        # Unknown source name stays, so the evaluator can name it.
        missing = Node('Pat', 'pattern_linear', params={'feature': 'Nope'})
        lone = Fake([Node('Plate', 'extrude'), missing])
        assert [n.name for n in active_feature_nodes(lone)] == ['Plate', 'Pat']
        assert skipped_dependents(lone) == []

    def test_a_feature_node_object_ref_is_read_by_name(self):
        """``params['feature']`` may be the node, not its name.

        ``FeatureNode`` is an unhashable dataclass. Membership on the
        object itself raises ``TypeError``.
        """
        from kenforma.part import FeatureNode

        cut = FeatureNode(
            name='Cut1', kind='cut_extrude', params={}, suppressed=True)
        pattern = FeatureNode(
            name='Pat', kind='pattern_linear', params={'feature': cut})
        plate = FeatureNode(name='Plate', kind='extrude', params={})

        class Fake:
            def __init__(self, nodes):
                self._features = nodes
                self._rollback_index = None

        part = Fake([plate, cut, pattern])
        with pytest.raises(TypeError):
            hash(cut)
        assert [n.name for n in active_feature_nodes(part)] == ['Plate']
        dropped = skipped_dependents(part)
        assert [n.name for n, _why in dropped] == ['Pat']
        assert dropped[0][1] == "its source 'Cut1' is suppressed"

    def test_a_sketch_only_rebuild_has_no_solid(self):
        part = _bracket()
        assert has_active_solid(part) is True
        part.rollback_to('flange_profile')
        assert has_active_solid(part) is False
        err = no_active_solid_error(part)
        assert isinstance(err, NoActiveSolid)
        assert str(err) == (
            "no solid at this rollback position: bar after 'flange_profile'; "
            "4 features past the bar, 0 suppressed"
        )

        cleared = _bracket()
        for node in cleared.features:
            node.suppressed = True
        assert active_feature_nodes(cleared) == []
        assert has_active_solid(cleared) is False
        assert str(no_active_solid_error(cleared)) == (
            "no active solid: 'flange_profile', 'Boss1', 'hole_profile' "
            "and 2 more are suppressed"
        )

    def test_example_geometry_hashes_match_main(self):
        from kenforma.geometry.hashing import (
            GEOMETRY_HASH_VERSION, part_geometry_hash,
        )

        assert GEOMETRY_HASH_VERSION == 1
        mismatches = []
        for name, expected in EXAMPLE_GEOMETRY_HASHES.items():
            got = part_geometry_hash(_load(name))
            if got != expected:
                mismatches.append(f'{name}: {got} != {expected}')
        assert mismatches == []


# ── The solid ─────────────────────────────────────────────────────────────────


def _shapes(part):
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from kenforma.export.step import FeatureEvaluator

    _compound, shapes = FeatureEvaluator(part).evaluate()
    return shapes


def _eval_warnings(part) -> list:
    from kenforma.export.step import FeatureEvaluator

    evaluator = FeatureEvaluator(part)
    evaluator.evaluate()
    return list(evaluator.warnings)


def _cylinders(part) -> int:
    from kenforma.ui.gl.compiler import GlslSdfCompiler

    return GlslSdfCompiler().compile(part).count('sdf_cylinder_z(')


def _volume_mm3(part) -> float:
    from kenforma.export.step import FeatureEvaluator

    shapes = _shapes(part)
    if not shapes:
        return 0.0
    return FeatureEvaluator._solid_volume(shapes[0])


def _bbox_mm(part):
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.Bnd import Bnd_Box

    shapes = _shapes(part)
    assert shapes, 'expected a solid'
    box = Bnd_Box()
    brepbndlib.Add(shapes[0], box)
    return box.Get()


def _tree_of_active(source):
    """A fresh bracket whose tree is exactly ``source``'s active features.

    Flags are clear, so the only way this solid matches ``source`` is
    if evaluation itself skipped the inactive nodes.
    """
    twin = _bracket()
    want = {n.name for n in active_feature_nodes(source)}
    kept = []
    for node in twin._features:
        if node.name in want:
            node.suppressed = False
            kept.append(node)
    twin._features = kept
    twin._feature_index = {n.name: n for n in kept}
    twin._rollback_index = None
    return twin


def _view_polylines(part) -> int:
    from kenforma.drawing.view import OrthographicView

    view = OrthographicView(part=part, projection='top', pos=(0.0, 0.0))
    return view.hidden_line_data().n_polylines()


@pytest.mark.occ
class TestBrepHonoursTheActiveSet:
    """OpenCASCADE solids for suppression, rollback, export, clash, drawings."""

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for the B-rep')

    def test_bracket_volume_tracks_suppression_and_rollback(self):
        full = _volume_mm3(_bracket())
        assert full == pytest.approx(96512.48822309863, rel=1e-6)
        assert full == pytest.approx(STALE_BRACKET_MM3, rel=1e-6)

        suppressed = _bracket()
        suppressed.suppress(suppressed.get_feature('HolePattern'))
        suppressed_volume = _volume_mm3(suppressed)
        # Three patterned holes come back. The seed hole (Cut1) stays.
        assert suppressed_volume == pytest.approx(97869.91005577463, rel=1e-6)

        suppressed.unsuppress(suppressed.get_feature('HolePattern'))
        assert _volume_mm3(suppressed) == pytest.approx(full, rel=1e-6)

        rolled = _bracket()
        rolled.rollback_to('Boss1')
        rolled_volume = _volume_mm3(rolled)
        # The seed hole is past the bar too, so the plate is solid.
        assert rolled_volume == pytest.approx(98322.38399999998, rel=1e-6)

        rolled.clear_rollback()
        assert _volume_mm3(rolled) == pytest.approx(full, rel=1e-6)

    def test_the_old_all_features_walk_is_the_stale_volume(self):
        """Negative control for the pre-fix loop.

        That loop iterated ``Part._features``. After suppression the
        pattern is still on that list, and a solid built from every
        node (a twin with the flag clear, which is what the old loop
        applied) still measures the stale volume. The live solid must
        not.
        """
        part = _bracket()
        pattern = part.get_feature('HolePattern')
        part.suppress(pattern)
        walked = [n.name for n in part._features]
        assert 'HolePattern' in walked
        assert 'HolePattern' not in [n.name for n in active_feature_nodes(part)]

        live = _volume_mm3(part)
        stale = _volume_mm3(_bracket())
        assert stale == pytest.approx(STALE_BRACKET_MM3, rel=1e-6)
        assert live != pytest.approx(stale, rel=1e-6)
        assert live > stale

    def test_brep_matches_the_viewport_active_set(self):
        part = _bracket()
        part.suppress(part.get_feature('HolePattern'))
        part.rollback_to('Boss1')
        only = _tree_of_active(part)
        assert [n.name for n in only.features] == [
            n.name for n in active_feature_nodes(part)]
        assert _volume_mm3(part) == pytest.approx(_volume_mm3(only), rel=1e-9)
        assert _bbox_mm(part) == pytest.approx(_bbox_mm(only), rel=1e-6, abs=1e-4)

        # Suppression alone, bar clear: same agreement, and the bbox
        # of a plate does not shrink when interior holes return, so
        # the volume is the check that actually moves.
        suppressed = _bracket()
        suppressed.suppress(suppressed.get_feature('HolePattern'))
        only_suppressed = _tree_of_active(suppressed)
        assert _volume_mm3(suppressed) == pytest.approx(
            _volume_mm3(only_suppressed), rel=1e-9)
        assert _bbox_mm(suppressed) == pytest.approx(
            _bbox_mm(only_suppressed), rel=1e-6, abs=1e-4)

    def test_suppressing_the_seed_drops_the_pattern_too(self):
        """A pattern whose cut is inactive is itself inactive.

        ``HolePattern`` leaves the active list, the evaluator warns,
        and the solid is the plate. The absolute volume is what makes
        this fail on main ``fb2f245c``: there both sides stay at
        96512.488, so comparing them to each other passes.
        """
        from kenforma.drawing.annotation import Characteristic

        part = _bracket()
        part.clear_tolerance('Cut1.wall', Characteristic.POSITION)
        part.suppress(part.get_feature('Cut1'))
        pattern = part.get_feature('HolePattern')
        assert pattern not in active_feature_nodes(part)
        assert pattern not in part.active_features
        _assert_one_skip(part, 'HolePattern', 'Cut1', 'suppressed')
        plate = _bracket()
        plate.rollback_to('Boss1')
        volume = _volume_mm3(part)
        assert volume == pytest.approx(_volume_mm3(plate), rel=1e-6)
        assert volume == pytest.approx(98322.38399999998, rel=1e-6)
        assert _cylinders(part) == _cylinders(plate) == 0

    def test_step_export_matches_the_active_solid(self, tmp_path):
        from kenforma.export.step import export_step
        from kenforma.geometry.step_import import read_step_compound
        from kenforma.export.step import FeatureEvaluator

        def written(part, name):
            path = tmp_path / name
            result = export_step(part, path)
            assert result.success, result.errors
            shape, _n = read_step_compound(path)
            return FeatureEvaluator._solid_volume(shape)

        full = _bracket()
        suppressed = _bracket()
        suppressed.suppress(suppressed.get_feature('HolePattern'))
        rolled = _bracket()
        rolled.rollback_to('Boss1')

        assert written(full, 'full.step') == pytest.approx(
            _volume_mm3(full), rel=1e-6)
        assert written(suppressed, 'suppressed.step') == pytest.approx(
            _volume_mm3(suppressed), rel=1e-6)
        assert written(rolled, 'rolled.step') == pytest.approx(
            _volume_mm3(rolled), rel=1e-6)
        assert written(suppressed, 'suppressed_again.step') != pytest.approx(
            STALE_BRACKET_MM3, rel=1e-6)

    def test_bracket_drawing_loses_the_pattern_edges(self):
        full = _bracket()
        suppressed = _bracket()
        suppressed.suppress(suppressed.get_feature('HolePattern'))
        rolled = _bracket()
        rolled.rollback_to('Boss1')

        full_edges = _view_polylines(full)
        suppressed_edges = _view_polylines(suppressed)
        rolled_edges = _view_polylines(rolled)
        assert (full_edges, suppressed_edges, rolled_edges) == (8, 5, 4)
        assert suppressed_edges == _view_polylines(_tree_of_active(suppressed))
        assert rolled_edges == _view_polylines(_tree_of_active(rolled))
        rolled.clear_rollback()
        assert _view_polylines(rolled) == 8

    def test_a_suppressed_boss_stops_clashing_and_drops_its_edges(self):
        from kenforma.assembly import Assembly, PartInstance
        from kenforma.assembly.clash import find_clashes
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, inch

        units = UnitSystem(length=inch, angle=degree)

        def boss_part():
            part = Part(units=units, name='lug', material=Material.aluminum())

            @part.sketch(part.XY_plane, name='plate_sk')
            def plate_sk(sk):
                sk.polyline([
                    (0 * inch, 0 * inch), (2 * inch, 0 * inch),
                    (2 * inch, 2 * inch), (0 * inch, 2 * inch),
                ])
                return sk

            part.extrude(plate_sk, depth=0.5 * inch, name='Plate')

            @part.sketch(part.XY_plane, name='boss_sk')
            def boss_sk(sk):
                # Cantilever past the plate's +X face, so a neighbour
                # can hit the boss without hitting the plate.
                sk.polyline([
                    (2 * inch, 0.5 * inch), (3 * inch, 0.5 * inch),
                    (3 * inch, 1.5 * inch), (2 * inch, 1.5 * inch),
                ])
                return sk

            part.extrude(boss_sk, depth=1.0 * inch, name='Boss')
            return part

        def inst(name, part, tx=0.0):
            item = PartInstance(
                name=name, source_path=Path(f'{name}.kenforma'),
                part=part, units=units,
            )
            if tx:
                item.translate(tx * inch, 0 * inch, 0 * inch)
            return item

        lug = boss_part()
        # Neighbour plate occupies x [2.5, 4.5]. It meets the boss
        # (x [2, 3]) and misses the lug plate (x [0, 2]).
        neighbour = inst('neighbour', boss_part(), tx=2.5)
        # Use only the neighbour's plate by suppressing its boss, so
        # the overlap is the lug's boss against a plate.
        neighbour.part.suppress(neighbour.part.get_feature('Boss'))

        asm = Assembly(name='boss_clash', units=units)
        asm._instances.extend([inst('lug', lug), neighbour])

        def pairs():
            return [(c.a, c.b) for c in find_clashes(asm)]

        assert pairs() == [('lug', 'neighbour')]
        assert [(c.a, c.b) for c in asm.clashes()] == [('lug', 'neighbour')]

        full_edges = _view_polylines(lug)
        full_volume = _volume_mm3(lug)
        lug.suppress(lug.get_feature('Boss'))
        assert find_clashes(asm) == []
        assert asm.clashes() == []
        assert _volume_mm3(lug) < full_volume
        assert _view_polylines(lug) < full_edges
        assert _bbox_mm(lug)[3] < _bbox_mm(boss_part())[3]

        lug.unsuppress(lug.get_feature('Boss'))
        assert pairs() == [('lug', 'neighbour')]
        assert _volume_mm3(lug) == pytest.approx(full_volume, rel=1e-6)

        lug.rollback_to('Plate')
        assert find_clashes(asm) == []
        assert _view_polylines(lug) < full_edges
        lug.clear_rollback()
        assert pairs() == [('lug', 'neighbour')]

    def test_rollback_does_not_leak_between_inserts_of_one_source(
            self, tmp_path):
        from kenforma.assembly import Assembly
        from kenforma.assembly.clash import find_clashes
        from kenforma.units import UnitSystem, degree, inch

        source = tmp_path / 'lug.kenforma'
        source.write_text(
            'from kenforma.units import UnitSystem, inch, degree\n'
            'from kenforma.part import Part, Material\n'
            'units = UnitSystem(length=inch, angle=degree)\n'
            'part = Part(name="lug", units=units, material=Material.aluminum())\n'
            '@part.sketch(part.XY_plane, name="plate_sk")\n'
            'def plate_sk(sk):\n'
            '    sk.polyline([(0*inch, 0*inch), (2*inch, 0*inch),\n'
            '                 (2*inch, 2*inch), (0*inch, 2*inch)])\n'
            '    return sk\n'
            'part.extrude(plate_sk, depth=0.5*inch, name="Plate")\n'
            '@part.sketch(part.XY_plane, name="boss_sk")\n'
            'def boss_sk(sk):\n'
            '    sk.polyline([(2*inch, 0.5*inch), (3*inch, 0.5*inch),\n'
            '                 (3*inch, 1.5*inch), (2*inch, 1.5*inch)])\n'
            '    return sk\n'
            'part.extrude(boss_sk, depth=1.0*inch, name="Boss")\n'
        , encoding='utf-8')
        units = UnitSystem(length=inch, angle=degree)
        asm = Assembly(name='two_lugs', units=units, base_path=tmp_path)
        first = asm.insert('lug.kenforma', name='first')
        second = asm.insert('lug.kenforma', name='second')
        assert first.part is not second.part
        # second's plate starts at x=2.5 in and meets first's boss only.
        second.translate(2.5 * inch, 0 * inch, 0 * inch)
        second.part.suppress(second.part.get_feature('Boss'))

        assert [(c.a, c.b) for c in find_clashes(asm)] == [('first', 'second')]
        # second is the plate alone. first still has the boss, which is
        # the only reason the pair clashes. A shared Part, or a B-rep
        # cache keyed on the source path, would have moved both.
        plate = _volume_mm3(second.part)
        assert _volume_mm3(first.part) > plate
        assert second.part.get_feature('Boss').suppressed
        assert not first.part.get_feature('Boss').suppressed

        first.part.rollback_to('Plate')
        assert _volume_mm3(first.part) == pytest.approx(plate, rel=1e-6)
        assert _volume_mm3(second.part) == pytest.approx(plate, rel=1e-9)
        assert first.part.rollback_feature_name == 'Plate'
        assert second.part.rollback_index is None
        assert second.part.get_feature('Boss').suppressed
        assert find_clashes(asm) == []
        assert asm.clashes() == []

        first.part.clear_rollback()
        assert [(c.a, c.b) for c in asm.clashes()] == [('first', 'second')]
        assert _volume_mm3(second.part) == pytest.approx(plate, rel=1e-9)
        assert second.part.rollback_index is None

    def test_unmodified_examples_keep_main_volumes(self):
        mismatches = []
        for name, expected in EXAMPLE_VOLUMES_MM3.items():
            got = _volume_mm3(_load(name))
            tol = max(1e-3, abs(expected) * 1e-4)
            if abs(got - expected) > tol:
                mismatches.append(f'{name}: {got} != {expected}')
        assert mismatches == []

    def test_transparency_inner_is_one_valid_positive_solid(self):
        """The impeller is one BRepCheck-valid solid with positive volume.

        Each vane root intersects the hub. A profile flush with the hub
        OD only grazes the cylinder, and that fuse is not one solid.
        """
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.TopAbs import TopAbs_SOLID
        from OCC.Core.TopExp import topexp
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape
        from kenforma.export.step import FeatureEvaluator

        shape = _shapes(_load('transparency_inner.kenforma'))[0]
        assert BRepCheck_Analyzer(shape).IsValid()
        solids = TopTools_IndexedMapOfShape()
        topexp.MapShapes(shape, TopAbs_SOLID, solids)
        assert solids.Size() == 1
        volume = FeatureEvaluator._solid_volume(shape)
        assert volume > 0
        assert volume == pytest.approx(
            EXAMPLE_VOLUMES_MM3['transparency_inner.kenforma'], rel=1e-9)

def _circle_plate():
    """A plate with one circular hole. Callers add pattern and mirror."""
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, degree, inch

    units = UnitSystem(length=inch, angle=degree)
    part = Part(units=units, name='plate', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='plate_sk')
    def plate_sk(sk):
        sk.polyline([
            (0 * inch, 0 * inch), (4 * inch, 0 * inch),
            (4 * inch, 3 * inch), (0 * inch, 3 * inch),
        ])
        return sk

    part.extrude(plate_sk, depth=0.25 * inch, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=0.25 * inch)

    @part.sketch(top, name='hole_sk')
    def hole_sk(sk):
        centre = sk.point(0.5 * inch, 0.5 * inch)
        sk.circle(centre, radius=0.2 * inch, name='Hole')
        return sk

    cut = part.cut_extrude(hole_sk, depth=0.25 * inch, name='Cut1')
    return part, cut


def _assert_one_skip(part, name, source, cause):
    """Exactly one skip warning, and it names that dependency."""
    node = part.get_feature(name)
    expected = (
        f"Feature '{name}' (kind={node.kind}) skipped: "
        f"its source '{source}' is {cause}"
    )
    found = [
        w for w in _eval_warnings(part)
        if w.startswith(f"Feature '{name}' ") and ' skipped:' in w
    ]
    assert found == [expected]


def _assert_skipped(part, absent_name, source, cause, rollback_to, cylinders):
    """Volume, active list, one warning and viewport count, one case."""
    node = part.get_feature(absent_name)
    assert node not in active_feature_nodes(part)
    assert node not in part.active_features
    _assert_one_skip(part, absent_name, source, cause)
    twin = _circle_plate()[0]
    # The twin is only the plate and Cut1. Roll it to the named feature
    # when the case's equivalent rebuild stops earlier than Cut1.
    if rollback_to != 'Cut1':
        twin.rollback_to(rollback_to)
    assert _volume_mm3(part) == pytest.approx(_volume_mm3(twin), rel=1e-9)
    assert _cylinders(part) == _cylinders(twin) == cylinders


@pytest.mark.occ
class TestInactiveSourceChain:
    """A copy whose source chain is inactive is skipped entirely."""

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for the B-rep')

    def test_nested_pattern_of_a_suppressed_pattern(self):
        """mount_plate, RowPattern suppressed.

        BoltPattern copies RowPattern, so both leave the solid.
        ``rollback_to('Cut1')`` is one hole, 146804.865 mm³.
        """
        part = _load('mount_plate.kenforma')
        part.suppress(part.get_feature('RowPattern'))
        bolt = part.get_feature('BoltPattern')
        assert bolt not in active_feature_nodes(part)
        assert bolt not in part.active_features
        assert 'RowPattern' not in [
            n.name for n in active_feature_nodes(part)]
        _assert_one_skip(part, 'BoltPattern', 'RowPattern', 'suppressed')
        rolled = _load('mount_plate.kenforma')
        rolled.rollback_to('Cut1')
        volume = _volume_mm3(part)
        assert volume == pytest.approx(_volume_mm3(rolled), rel=1e-9)
        assert volume == pytest.approx(146804.865, rel=1e-6)
        assert _cylinders(part) == _cylinders(rolled) == 1

    def test_mirror_of_a_suppressed_pattern_is_one_hole(self):
        """The mirror plane is x = 2 in, so the reflected holes sit
        on the 0..4 in plate. Building them removes material the
        skipped mirror leaves behind."""
        part, cut = _circle_plate()
        row = part.pattern_linear(
            cut, direction='+X', spacing=1.0 * _inch(), count=2, name='Row')
        part.mirror(
            row, plane=part.offset_plane(part.YZ_plane, 2.0 * _inch()),
            name='Mir')
        built = _volume_mm3(part)
        part.suppress(row)
        _assert_skipped(part, 'Mir', 'Row', 'suppressed', 'Cut1', 1)
        skipped = _volume_mm3(part)
        assert skipped != pytest.approx(built, rel=1e-6)
        assert skipped > built
        assert part.get_feature('Row') not in active_feature_nodes(part)

    def test_mirror_of_a_pattern_with_a_suppressed_seed_is_the_plate(self):
        """Same plane, x = 2 in. The built mirror cuts the plate;
        skipping it, because the seed is suppressed, leaves the plate."""
        part, cut = _circle_plate()
        row = part.pattern_linear(
            cut, direction='+X', spacing=1.0 * _inch(), count=2, name='Row')
        part.mirror(
            row, plane=part.offset_plane(part.YZ_plane, 2.0 * _inch()),
            name='Mir')
        built = _volume_mm3(part)
        part.suppress(cut)
        _assert_skipped(part, 'Mir', 'Row', 'skipped', 'Plate', 0)
        _assert_one_skip(part, 'Row', 'Cut1', 'suppressed')
        skipped = _volume_mm3(part)
        assert skipped != pytest.approx(built, rel=1e-6)
        assert skipped > built
        assert part.get_feature('Row') not in active_feature_nodes(part)

    def test_pattern_of_a_suppressed_mirror_builds(self):
        """Base built this solid. Head used to raise FeatureBuildError
        because the pattern's seed was a mirror the rebuild had not
        cached. The pattern is skipped, and the seed hole remains.
        """
        from kenforma.export.step import FeatureBuildError

        part, cut = _circle_plate()
        mir = part.mirror(cut, plane=part.YZ_plane, name='Mir')
        part.pattern_linear(
            mir, direction='+X', spacing=1.0 * _inch(), count=2, name='Col')
        part.suppress(mir)
        try:
            _assert_skipped(part, 'Col', 'Mir', 'suppressed', 'Cut1', 1)
        except FeatureBuildError as exc:
            raise AssertionError(
                f'pattern of a suppressed mirror must not raise: {exc}'
            ) from exc


def _inch():
    from kenforma.units import inch
    return inch


@pytest.mark.occ
class TestNoActiveSolid:
    """A bar on a sketch, and an all-suppressed tree, are an empty solid."""

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for the B-rep')

    def test_export_names_no_active_solid(self, tmp_path):
        from kenforma.export.step import export_step

        part = _bracket()
        part.rollback_to('flange_profile')
        result = export_step(part, tmp_path / 'sketch_bar.step')
        assert result.success is False
        assert len(result.errors) == 1
        err = no_active_solid_error(part)
        assert result.error_kind == 'NoActiveSolid'
        assert result.errors == [f'NoActiveSolid: {err}']
        assert isinstance(err, NoActiveSolid)
        assert str(err) == (
            "no solid at this rollback position: bar after 'flange_profile'; "
            "4 features past the bar, 0 suppressed"
        )
        assert 'at least one extrude' not in result.errors[0]
        assert not (tmp_path / 'sketch_bar.step').exists()

        blanked = _bracket()
        for node in list(blanked.features):
            blanked.suppress(node)
        result = export_step(blanked, tmp_path / 'all_suppressed.step')
        assert result.success is False
        blank_err = no_active_solid_error(blanked)
        assert result.error_kind == 'NoActiveSolid'
        assert result.errors == [f'NoActiveSolid: {blank_err}']
        assert str(blank_err) == (
            "no active solid: 'flange_profile', 'Boss1', 'hole_profile' "
            "and 2 more are suppressed"
        )
        assert 'bar' not in result.errors[0]
        assert 'at least one extrude' not in result.errors[0]

    def test_clash_treats_the_part_as_empty(self):
        from kenforma.assembly import Assembly, PartInstance
        from kenforma.assembly.clash import find_clashes
        from kenforma.units import UnitSystem, degree, inch

        units = UnitSystem(length=inch, angle=degree)
        parked = _bracket()
        parked.rollback_to('flange_profile')
        other = _bracket()

        def inst(name, part):
            return PartInstance(
                name=name, source_path=Path(f'{name}.kenforma'),
                part=part, units=units,
            )

        asm = Assembly(name='sketch_bar', units=units)
        asm._instances.extend([inst('a', parked), inst('b', other)])
        assert find_clashes(asm) == []
        assert asm.clashes() == []

        for node in list(parked.features):
            parked.suppress(node)
        parked.clear_rollback()
        assert has_active_solid(parked) is False
        assert find_clashes(asm) == []
        assert asm.clashes() == []

    def test_drawing_and_viewport_are_empty(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        part = _bracket()
        part.rollback_to('flange_profile')
        assert _view_polylines(part) == 0
        glsl = GlslSdfCompiler().compile(part)
        assert 'float d1 = 1e9;' in glsl
        assert 'sdf_box(p, vec3(0.05, 0.05, 0.05))' not in glsl
        assert _cylinders(part) == 0

        for node in list(part.features):
            part.suppress(node)
        part.clear_rollback()
        assert _view_polylines(part) == 0
        glsl = GlslSdfCompiler().compile(part)
        assert 'float d1 = 1e9;' in glsl
        assert 'sdf_box(p, vec3(0.05, 0.05, 0.05))' not in glsl


def _mm_part(name):
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, degree, mm
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name, material=Material.aluminum()), mm


def _mm_box(part, mm, sketch_name, feature_name, origin, size, depth):
    x0, y0 = origin
    w, h = size

    @part.sketch(part.XY_plane, name=sketch_name)
    def profile(sk, x0=x0, y0=y0, w=w, h=h):
        sk.polyline([
            (x0 * mm, y0 * mm),
            ((x0 + w) * mm, y0 * mm),
            ((x0 + w) * mm, (y0 + h) * mm),
            (x0 * mm, (y0 + h) * mm),
        ])
        return sk

    return part.extrude(profile, depth=depth * mm, name=feature_name)


@pytest.mark.occ
class TestSuppressBooleanVolumes:
    """One volume per boolean row. The derivation sits on the assert."""

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for the B-rep')

    def test_keep_after_the_boolean_is_the_baseline(self):
        part, mm = _mm_part('inter_base')
        # A is 30*20*10 = 6000 at the origin. B is 30*20*10 = 6000,
        # shifted +10 in x. Overlap is 20*20*10 = 4000, equal to neither.
        # Keep is 10*10*10 = 1000, last.
        a = _mm_box(part, mm, 'sa', 'A', (0, 0), (30, 20), 10)
        b = _mm_box(part, mm, 'sb', 'B', (10, 0), (30, 20), 10)
        part.intersection(a, b, name='Inter1')
        _mm_box(part, mm, 'sk', 'Keep', (80, 0), (10, 10), 10)
        # 4000 + 1000 = 5000. Not 4000: Keep is after the boolean.
        assert _volume_mm3(part) == pytest.approx(5000, abs=0.05)

        part, mm = _mm_part('diff_base')
        # Base is 40*20*10 = 8000. Tool is a Ø10×10 cylinder,
        # pi*5*5*10 = 785.398, sitting inside the base.
        # Difference is 8000 - 785.398 = 7214.602. Keep last adds 1000.
        base = _mm_box(part, mm, 'sbase', 'Base', (0, 0), (40, 20), 10)

        @part.sketch(part.XY_plane, name='toolsk')
        def toolsk(sk):
            o = sk.point(10 * mm, 10 * mm, name='O')
            sk.circle(o, radius=5 * mm, name='C')
            return sk

        tool = part.extrude(toolsk, depth=10 * mm, name='Tool')
        part.difference(base, tool, name='Diff1')
        _mm_box(part, mm, 'skeep', 'Keep', (80, 0), (10, 10), 10)
        # 7214.602 + 1000 = 8214.602. Not 7214.602: Keep is after.
        assert _volume_mm3(part) == pytest.approx(8214.602, abs=0.05)

    def test_difference_tool_suppressed_leaves_the_base(self):
        part, mm = _mm_part('diff_tool')
        base = _mm_box(part, mm, 'sbase', 'Base', (0, 0), (40, 20), 10)
        tool = _mm_box(part, mm, 'stool', 'Tool', (5, 5), (10, 10), 10)
        diff = part.difference(base, tool, name='Diff1')
        part.suppress(tool)
        # Base is 40*20*10 = 8000.
        assert _volume_mm3(part) == pytest.approx(8000, abs=0.05)
        assert diff not in active_feature_nodes(part)
        assert base in active_feature_nodes(part)
        from kenforma.part.active import rebuild_notices
        assert rebuild_notices(part) == [
            "Feature 'Diff1' skipped: its tool 'Tool' is suppressed",
        ]

    def test_difference_base_suppressed_drops_the_tool(self):
        part, mm = _mm_part('diff_base_only')
        base = _mm_box(part, mm, 'sbase', 'Base', (0, 0), (40, 20), 10)

        @part.sketch(part.XY_plane, name='toolsk')
        def toolsk(sk):
            o = sk.point(10 * mm, 10 * mm, name='O')
            sk.circle(o, radius=5 * mm, name='C')
            return sk

        tool = part.extrude(toolsk, depth=10 * mm, name='Tool')
        part.difference(base, tool, name='Diff1')
        part.suppress(base)
        assert tool not in active_feature_nodes(part)
        assert has_active_solid(part) is False
        assert str(no_active_solid_error(part)) == (
            "no active solid: 'Base' is suppressed"
        )
        from kenforma.part.active import rebuild_notices
        assert rebuild_notices(part) == [
            "Feature 'Diff1' skipped: its base 'Base' is suppressed, "
            "so 'Tool' is consumed with it",
            "Feature 'Tool' skipped: consumed by 'Diff1', whose base "
            "'Base' is suppressed",
        ]

        part, mm = _mm_part('diff_keep')
        base = _mm_box(part, mm, 'sbase', 'Base', (0, 0), (40, 20), 10)

        @part.sketch(part.XY_plane, name='toolsk')
        def toolsk2(sk):
            o = sk.point(10 * mm, 10 * mm, name='O')
            sk.circle(o, radius=5 * mm, name='C')
            return sk

        tool = part.extrude(toolsk2, depth=10 * mm, name='Tool')
        part.difference(base, tool, name='Diff1')
        _mm_box(part, mm, 'skeep', 'Keep', (80, 0), (10, 10), 10)
        part.suppress(base)
        # Keep is 10*10*10 = 1000. Not 8000, not pi*5*5*10,
        # and not 8000 - pi*5*5*10.
        assert _volume_mm3(part) == pytest.approx(1000, abs=0.05)

    def test_union_omits_one_body_when_two_remain(self):
        part, mm = _mm_part('union_omit')
        a = _mm_box(part, mm, 'sa', 'A', (0, 0), (10, 10), 10)
        b = _mm_box(part, mm, 'sb', 'B', (10, 0), (10, 10), 10)
        c = _mm_box(part, mm, 'sc', 'C', (40, 0), (10, 10), 10)
        union = part.union(a, b, c, name='Union1')
        part.suppress(c)
        # 10*10*10 + 10*10*10 = 2000.
        assert _volume_mm3(part) == pytest.approx(2000, abs=0.05)
        assert union in active_feature_nodes(part)
        from kenforma.part.active import rebuild_notices
        assert (
            "Feature 'Union1' omits body 'C': it is suppressed"
            in rebuild_notices(part)
        )

    def test_union_with_one_body_left_is_skipped(self):
        part, mm = _mm_part('union_skip')
        a = _mm_box(part, mm, 'sa', 'A', (0, 0), (10, 10), 10)
        b = _mm_box(part, mm, 'sb', 'B', (10, 0), (10, 10), 10)
        c = _mm_box(part, mm, 'sc', 'C', (40, 0), (10, 10), 10)
        union = part.union(a, b, c, name='Union1')
        part.suppress(a)
        part.suppress(b)
        # 10*10*10 = 1000.
        assert _volume_mm3(part) == pytest.approx(1000, abs=0.05)
        assert union not in active_feature_nodes(part)
        assert c in active_feature_nodes(part)
        from kenforma.part.active import rebuild_notices
        assert any(
            line == "Feature 'Union1' skipped: its body 'A' is suppressed"
            or line == "Feature 'Union1' skipped: its body 'B' is suppressed"
            for line in rebuild_notices(part)
        )

    def test_intersection_consumes_both_operands(self):
        part, mm = _mm_part('inter')
        # A is 30*20*10 = 6000 at the origin. B is 30*20*10 = 6000,
        # shifted +10 in x. Overlap is 20*20*10 = 4000, equal to neither.
        # Keep is 10*10*10 = 1000.
        a = _mm_box(part, mm, 'sa', 'A', (0, 0), (30, 20), 10)
        b = _mm_box(part, mm, 'sb', 'B', (10, 0), (30, 20), 10)
        part.intersection(a, b, name='Inter1')
        _mm_box(part, mm, 'sk', 'Keep', (80, 0), (10, 10), 10)
        part.suppress(a)
        assert b not in active_feature_nodes(part)
        assert _volume_mm3(part) == pytest.approx(1000, abs=0.05)
        from kenforma.part.active import rebuild_notices
        assert rebuild_notices(part) == [
            "Feature 'Inter1' skipped: its operand 'A' is suppressed, "
            "so 'B' is consumed with it",
            "Feature 'B' skipped: consumed by 'Inter1', whose operand "
            "'A' is suppressed",
        ]

        part, mm = _mm_part('inter_empty')
        a = _mm_box(part, mm, 'sa', 'A', (0, 0), (30, 20), 10)
        b = _mm_box(part, mm, 'sb', 'B', (10, 0), (30, 20), 10)
        part.intersection(a, b, name='Inter1')
        part.suppress(a)
        assert has_active_solid(part) is False
        assert str(no_active_solid_error(part)) == (
            "no active solid: 'A' is suppressed"
        )

    def test_suppressing_only_boss1_is_no_active_solid(self, tmp_path):
        from kenforma.export.step import export_step

        part = _bracket()
        part.suppress(part.get_feature('Boss1'))
        assert has_active_solid(part) is False
        result = export_step(part, tmp_path / 'boss.step')
        assert result.error_kind == 'NoActiveSolid'
        assert result.errors == [
            "NoActiveSolid: no active solid: 'Boss1' is suppressed",
        ]
