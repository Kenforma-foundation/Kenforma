"""Tests for RFC-2 two-layer BRepTools_History topological naming.

Covers:
- Plain-tier unit tests (no OCC required): import guard, FaceLineageMap
  queries, Layer 1 exact O(1) binding in ``assign_matches`` /
  ``assign_matches_multi``, retired-face suppression, and Layer 2 fallback
  for untracked / foreign / ``alongside`` faces.
- Real OCC 8.0.1.2 tests (``@pytest.mark.occ``): ``FeatureEvaluator``
  with ``track_history=True`` across ``extrude``, ``cut_extrude`` (blind
  and through), ``union`` (``INTERIOR`` retirement), ``difference`` and
  ``intersection`` (``REMOVED`` retirement), ``fillet`` / ``chamfer``
  generated faces, and end-to-end Layer 1 vs Layer 2 binding.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from kenforma.drawing.binding.match import assign_matches, assign_matches_multi
from kenforma.export._step.history import FaceLineageMap
from kenforma.geometry.face import FaceStatus


@dataclass(frozen=True)
class _StubNamedFace:
    identifier: str
    status: FaceStatus = FaceStatus.ACTIVE


def _stub_named_face(
    identifier: str, status: FaceStatus = FaceStatus.ACTIVE
) -> _StubNamedFace:
    return _StubNamedFace(identifier=identifier, status=status)


def _plane_attrs(
    normal: tuple[float, float, float],
    point: tuple[float, float, float],
    bbox: tuple[float, float, float, float, float, float],
) -> dict:
    return {
        'kind': 'plane',
        'normal': normal,
        'point': point,
        'bbox': bbox,
        'area': 100.0,
    }


# ---------------------------------------------------------------------------
# Plain-tier unit tests
# ---------------------------------------------------------------------------


def test_lineage_map_queries_and_candidate_resolution() -> None:
    f_top = object()
    f_bot = object()
    f_side = object()
    lineage = FaceLineageMap.from_mapping(
        {'Pad.top': (f_top,), 'Pad.bottom': (f_bot,)},
        retired={'Old.top': (FaceStatus.INTERIOR, 'Boss')},
        use_occ=False,
    )

    assert lineage.faces_for_id('Pad.top') == (f_top,)
    assert lineage.ids_for_face(f_top) == frozenset({'Pad.top'})
    assert lineage.ids_for_face(f_side) == frozenset()
    assert lineage.is_retired('Old.top') is True
    assert lineage.is_retired('Pad.top') is False
    assert lineage.retirement('Old.top') == (FaceStatus.INTERIOR, 'Boss')
    assert lineage.has_id('Pad.top') is True
    assert lineage.has_id('Old.top') is True
    assert lineage.has_id('Missing.face') is False
    assert lineage.active_ids() == frozenset({'Pad.top', 'Pad.bottom'})
    assert lineage.retired_ids() == {'Old.top': (FaceStatus.INTERIOR, 'Boss')}
    assert lineage.resolve_in_candidates('Pad.top', [f_bot, f_top, f_side]) == (f_top,)
    assert lineage.resolve_in_candidates('Missing.face', [f_top]) == ()


def test_layer1_assign_matches_binds_exact_without_geometric_scoring(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Layer 1 binds directly at score 0.0 without invoking ``score_match``."""
    import kenforma.drawing.binding.match as match_mod

    def _boom(*_args, **_kwargs):
        raise AssertionError('Layer 2 score_match should not run for Layer 1 match')

    monkeypatch.setattr(match_mod, 'score_match', _boom)

    nf_top = _stub_named_face('Pad.top')
    nf_split = _stub_named_face('Pad.side_0')
    f1, f2, f3 = object(), object(), object()
    lineage = FaceLineageMap.from_mapping(
        {'Pad.top': (f1,), 'Pad.side_0': (f2, f3)},
        use_occ=False,
    )

    # Even with kind='unknown' (which Layer 2 skips), Layer 1 resolves exact faces.
    named_with_expected = [
        (nf_top, {'kind': 'unknown'}),
        (nf_split, {'kind': 'unknown'}),
    ]
    occ_with_attrs = [(f1, {}), (f2, {}), (f3, {})]

    multi = assign_matches_multi(
        named_with_expected, occ_with_attrs, lineage=lineage
    )
    assert multi[nf_top] == (f1,)
    assert multi[nf_split] == (f2, f3)

    single = assign_matches(
        named_with_expected, occ_with_attrs, lineage=lineage
    )
    assert single[nf_top] is f1
    assert single[nf_split] is f2


def test_layer1_skips_retired_and_falls_back_to_layer2() -> None:
    """Retired names are skipped; foreign and alongside roles use Layer 2."""
    nf_native = _stub_named_face('Pad.top')
    nf_retired = _stub_named_face('Welded.top')
    nf_foreign = _stub_named_face('Imported.top')
    nf_role = _stub_named_face('Pad.top_role')

    f_native = object()
    f_foreign = object()
    lineage = FaceLineageMap.from_mapping(
        {'Pad.top': (f_native,)},
        retired={'Welded.top': (FaceStatus.INTERIOR, 'Boss')},
        use_occ=False,
    )

    native_attrs = _plane_attrs((0.0, 0.0, 1.0), (0.0, 0.0, 10.0), (-5, -5, 10, 5, 5, 10))
    foreign_attrs = _plane_attrs((0.0, 0.0, 1.0), (0.0, 0.0, 50.0), (-5, -5, 50, 5, 5, 50))
    role_expected = dict(native_attrs, alongside=True)

    result = assign_matches(
        [
            (nf_native, {'kind': 'unknown'}),
            (nf_retired, native_attrs),
            (nf_foreign, foreign_attrs),
            (nf_role, role_expected),
        ],
        [(f_native, native_attrs), (f_foreign, foreign_attrs)],
        lineage=lineage,
    )

    assert result[nf_native] is f_native
    assert nf_retired not in result
    assert result[nf_foreign] is f_foreign
    assert result[nf_role] is f_native


# ---------------------------------------------------------------------------
# Real OpenCASCADE 8.0.1.2 tests (@pytest.mark.occ)
# ---------------------------------------------------------------------------


def _make_rect_part(
    name: str,
    width_mm: float,
    height_mm: float,
    depth_mm: float,
    *,
    x0_mm: float = 0.0,
    y0_mm: float = 0.0,
):
    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, mm

    part = Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def pad_profile(sk):
        sk.polyline(
            [
                (x0_mm * mm, y0_mm * mm),
                ((x0_mm + width_mm) * mm, y0_mm * mm),
                ((x0_mm + width_mm) * mm, (y0_mm + height_mm) * mm),
                (x0_mm * mm, (y0_mm + height_mm) * mm),
            ],
            name='pad_outline',
        )
        return sk

    part.extrude(pad_profile, depth=depth_mm * mm, name='Pad')
    return part


@pytest.mark.occ
def test_occ_extrude_seed_lineage_and_default_off() -> None:
    from kenforma.export._step.evaluator import FeatureEvaluator

    part = _make_rect_part('box_part', 20.0, 20.0, 10.0)

    ev_default = FeatureEvaluator(part)
    ev_default.evaluate(use_cache=False)
    assert ev_default.lineage is None

    ev = FeatureEvaluator(part, track_history=True)
    ev.evaluate(use_cache=False)
    lineage = ev.lineage
    assert lineage is not None
    expected_ids = {
        'Pad.top', 'Pad.bottom',
        'Pad.side_0', 'Pad.side_1', 'Pad.side_2', 'Pad.side_3',
    }
    assert expected_ids <= lineage.active_ids()
    for fid in expected_ids:
        assert len(lineage.faces_for_id(fid)) == 1
    assert lineage.retired_ids() == {}


@pytest.mark.occ
def test_occ_cut_extrude_blind_and_through_lineage() -> None:
    from kenforma.export._step.evaluator import FeatureEvaluator
    from kenforma.units import mm

    part = _make_rect_part('cut_part', 40.0, 40.0, 10.0)

    @part.sketch(part.plane_from_face('Pad.top'))
    def blind_sketch(sk):
        sk.circle(sk.point(-8.0 * mm, 0.0 * mm), 3.0 * mm, name='blind_c')
        return sk

    part.cut_extrude(blind_sketch, depth=4.0 * mm, direction='-Z', name='BlindHole')

    @part.sketch(part.plane_from_face('Pad.top'))
    def thru_sketch(sk):
        sk.circle(sk.point(8.0 * mm, 0.0 * mm), 3.0 * mm, name='thru_c')
        return sk

    part.cut_extrude(thru_sketch, depth=15.0 * mm, direction='-Z', name='ThruHole')

    ev = FeatureEvaluator(part, track_history=True)
    ev.evaluate(use_cache=False)
    lineage = ev.lineage
    assert lineage is not None

    assert len(lineage.faces_for_id('BlindHole.wall')) >= 1
    assert len(lineage.faces_for_id('BlindHole.bottom')) == 1
    assert len(lineage.faces_for_id('ThruHole.wall')) >= 1
    assert lineage.is_retired('ThruHole.bottom') is True
    assert lineage.retirement('ThruHole.bottom') == (FaceStatus.REMOVED, 'ThruHole')
    assert len(lineage.faces_for_id('Pad.top')) >= 1


@pytest.mark.occ
def test_occ_union_interior_retirement() -> None:
    from kenforma.export._step.evaluator import FeatureEvaluator
    from kenforma.units import mm

    part = _make_rect_part('union_part', 40.0, 40.0, 10.0)

    @part.sketch(part.plane_from_face('Pad.top'))
    def boss_profile(sk):
        sk.polyline(
            [
                (-10.0 * mm, -10.0 * mm),
                (10.0 * mm, -10.0 * mm),
                (10.0 * mm, 10.0 * mm),
                (-10.0 * mm, 10.0 * mm),
            ],
            name='boss_outline',
        )
        return sk

    boss = part.extrude(boss_profile, depth=10.0 * mm, name='Boss')
    part.union(part.get_feature('Pad'), boss, name='Joined')

    ev = FeatureEvaluator(part, track_history=True)
    ev.evaluate(use_cache=False)
    lineage = ev.lineage
    assert lineage is not None

    # Boss.bottom is completely welded inside the solid -> INTERIOR.
    assert lineage.is_retired('Boss.bottom') is True
    status, by_feat = lineage.retirement('Boss.bottom')
    assert status == FaceStatus.INTERIOR
    assert by_feat in ('Boss', 'Joined')

    # Outer faces survive.
    assert len(lineage.faces_for_id('Boss.top')) == 1
    assert len(lineage.faces_for_id('Pad.top')) >= 1
    assert len(lineage.faces_for_id('Pad.bottom')) == 1


@pytest.mark.occ
def test_occ_difference_and_intersection_removed_retirement() -> None:
    from kenforma.export._step.evaluator import FeatureEvaluator
    from kenforma.units import mm

    # Difference: subtract a full-height overlapping block B from A.
    diff_part = _make_rect_part('diff_part', 20.0, 20.0, 10.0)

    @diff_part.sketch(diff_part.XY_plane)
    def tool_profile(sk):
        sk.polyline(
            [
                (10.0 * mm, -2.0 * mm),
                (25.0 * mm, -2.0 * mm),
                (25.0 * mm, 22.0 * mm),
                (10.0 * mm, 22.0 * mm),
            ],
            name='tool_outline',
        )
        return sk

    tool = diff_part.extrude(tool_profile, depth=10.0 * mm, name='Tool')
    diff_part.difference(diff_part.get_feature('Pad'), tool, name='Trimmed')

    ev_diff = FeatureEvaluator(diff_part, track_history=True)
    ev_diff.evaluate(use_cache=False)
    diff_lineage = ev_diff.lineage
    assert diff_lineage is not None
    assert len(diff_lineage.faces_for_id('Pad.top')) >= 1
    assert len(diff_lineage.faces_for_id('Pad.bottom')) >= 1
    # Pad.side_1 (at x=20) was completely removed by Tool (x in [10, 25]).
    assert diff_lineage.is_retired('Pad.side_1') is True
    assert diff_lineage.retirement('Pad.side_1') == (FaceStatus.REMOVED, 'Trimmed')

    # Intersection: A (x in [0, 20]) ∩ B (x in [10, 30]) -> Pad.side_0 (x=0) removed.
    inter_part = _make_rect_part('inter_part', 20.0, 20.0, 10.0)

    @inter_part.sketch(inter_part.XY_plane)
    def second_profile(sk):
        sk.polyline(
            [
                (10.0 * mm, 0.0 * mm),
                (30.0 * mm, 0.0 * mm),
                (30.0 * mm, 20.0 * mm),
                (10.0 * mm, 20.0 * mm),
            ],
            name='second_outline',
        )
        return sk

    second = inter_part.extrude(second_profile, depth=10.0 * mm, name='Second')
    inter_part.intersection(inter_part.get_feature('Pad'), second, name='Overlap')

    ev_inter = FeatureEvaluator(inter_part, track_history=True)
    ev_inter.evaluate(use_cache=False)
    inter_lineage = ev_inter.lineage
    assert inter_lineage is not None
    assert inter_lineage.is_retired('Pad.side_3') is True
    assert inter_lineage.retirement('Pad.side_3') == (FaceStatus.REMOVED, 'Overlap')
    assert len(inter_lineage.faces_for_id('Pad.top')) >= 1


@pytest.mark.occ
def test_occ_fillet_and_chamfer_generated_faces() -> None:
    from kenforma.export._step.evaluator import FeatureEvaluator
    from kenforma.units import mm

    fil_part = _make_rect_part('fillet_part', 30.0, 30.0, 20.0)
    fil_part.fillet(fil_part.named_face('Pad.top'), radius=2.0 * mm, name='TopFillet')

    ev_fil = FeatureEvaluator(fil_part, track_history=True)
    ev_fil.evaluate(use_cache=False)
    fil_lineage = ev_fil.lineage
    assert fil_lineage is not None
    assert len(fil_lineage.faces_for_id('Pad.top')) == 1
    assert len(fil_lineage.faces_for_id('Pad.bottom')) == 1
    assert len(fil_lineage.faces_for_id('Pad.top.fillet')) >= 4
    for i in range(4):
        assert len(fil_lineage.faces_for_id(f'Pad.top.side_{i}.fillet')) == 1

    cham_part = _make_rect_part('chamfer_part', 30.0, 30.0, 20.0)
    cham_part.chamfer(cham_part.named_face('Pad.top'), distance=2.0 * mm, name='TopChamfer')

    ev_cham = FeatureEvaluator(cham_part, track_history=True)
    ev_cham.evaluate(use_cache=False)
    cham_lineage = ev_cham.lineage
    assert cham_lineage is not None
    assert len(cham_lineage.faces_for_id('Pad.top')) == 1
    assert len(cham_lineage.faces_for_id('Pad.top.chamfer')) >= 4
    for i in range(4):
        assert len(cham_lineage.faces_for_id(f'Pad.top.side_{i}.chamfer')) == 1


@pytest.mark.occ
def test_occ_layer1_assign_matches_agrees_with_layer2() -> None:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    from kenforma.drawing.binding.expected import expected_attrs
    from kenforma.drawing.binding.occ_attrs import occ_face_attrs
    from kenforma.export._step.evaluator import FeatureEvaluator
    from kenforma.units import mm

    part = _make_rect_part('bind_part', 40.0, 40.0, 10.0)
    part.fillet(part.named_face('Pad.top'), radius=2.0 * mm, name='TopRound')

    ev = FeatureEvaluator(part, track_history=True)
    compound, _solids = ev.evaluate(use_cache=False)
    lineage = ev.lineage
    assert lineage is not None

    occ_faces_with_attrs = []
    walk = TopExp_Explorer(compound, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        occ_faces_with_attrs.append((face, occ_face_attrs(face)))
        walk.Next()

    named_with_expected = [
        (nf, expected_attrs(nf, part)) for nf in part.named_faces()
    ]

    layer2 = assign_matches(named_with_expected, occ_faces_with_attrs)
    layer1 = assign_matches(named_with_expected, occ_faces_with_attrs, lineage=lineage)

    # Every face bound by Layer 2 must match the exact same OCC face in Layer 1.
    assert len(layer1) >= len(layer2) >= 6
    for nf, l2_face in layer2.items():
        assert nf in layer1, f'{nf.identifier} missing from Layer 1 binding'
        assert layer1[nf].IsSame(l2_face), (
            f'{nf.identifier} Layer 1 face disagrees with Layer 2'
        )
