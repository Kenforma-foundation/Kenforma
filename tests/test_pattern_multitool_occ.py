"""Product-path multi-tool pattern fuse and cut (T7 step 2 / plan PR2+PR3)."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.export._pattern_boolean import (
    cut_pattern_copies,
    tool_aabbs_pairwise_disjoint,
    try_multitool_boolean,
)
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, mm
from tests.bladerow_benchmark import ngv_proxy_part, turbine_proxy_part
from tests.test_bladerow_perf import (
    _bound_name_keys,
    _bound_name_keys_match,
    _geoms_match,
    _sequential_pattern_fuse,
    _sorted_face_geom,
    solid_report,
)
from tests.turbojet_fixture import TURBOJET_DIR

REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / 'examples'


def _box_part():
    return Part(
        name='pattern_multitool',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )


def _rect(sk, x0, y0, x1, y1):
    sk.polyline([
        (x0 * mm, y0 * mm),
        (x1 * mm, y0 * mm),
        (x1 * mm, y1 * mm),
        (x0 * mm, y1 * mm),
    ])
    return sk


def _evaluator(part=None):
    from kenforma.export.step import FeatureEvaluator

    return FeatureEvaluator(part if part is not None else _box_part())


def _volume(solid):
    from kenforma.export.step import FeatureEvaluator

    return FeatureEvaluator._solid_volume(solid)


def _occ_box(x, y, z, dx, dy, dz):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    return BRepPrimAPI_MakeBox(gp_Pnt(x, y, z), dx, dy, dz).Shape()


def _load_example(name):
    result = KenformaRunner().run(str(EXAMPLES / name))
    assert result.part is not None, name
    return result.part


def _load_turbojet(name):
    result = KenformaRunner(verbose=False).run(str(TURBOJET_DIR / name))
    assert result.success and result.part is not None, getattr(
        result, 'errors', None)
    return result.part


def _evaluate(part):
    from kenforma.export.step import FeatureEvaluator

    ev = FeatureEvaluator(part)
    solid = ev.evaluate()[1][0]
    return part, solid, ev


def test_tool_aabbs_pairwise_disjoint_on_boxes():
    left = _occ_box(0.0, 0.0, 0.0, 1.0, 1.0, 1.0)
    right = _occ_box(3.0, 0.0, 0.0, 1.0, 1.0, 1.0)
    overlap = _occ_box(0.5, 0.0, 0.0, 1.0, 1.0, 1.0)
    assert tool_aabbs_pairwise_disjoint([left, right])
    assert not tool_aabbs_pairwise_disjoint([left, overlap])
    assert tool_aabbs_pairwise_disjoint([left])


def test_overlapping_cut_tools_stay_sequential(monkeypatch):
    """Two overlapping cut pads: the AABB gate must not take multi-tool."""
    from kenforma.export.step import FeatureEvaluator

    part = _box_part()

    @part.sketch(part.XY_plane, name='plate_sk')
    def plate_sk(sk):
        return _rect(sk, 0.0, 0.0, 20.0, 10.0)

    part.extrude(plate_sk, depth=4.0 * mm, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=4.0 * mm, name='plate_top')

    @part.sketch(top, name='slot_sk')
    def slot_sk(sk):
        return _rect(sk, 2.0, 3.0, 8.0, 7.0)

    slot = part.cut_extrude(slot_sk, depth=4.0 * mm, name='Slot')
    part.pattern_linear(
        slot, direction='+X', spacing=4.0 * mm, count=3, name='Slots')

    seen = {'cut': 0, 'try': 0}
    real_try = try_multitool_boolean
    real_cut = FeatureEvaluator._cut

    def counted_try(evaluator, op_name, base, tools):
        seen['try'] += 1
        return real_try(evaluator, op_name, base, tools)

    def counted_cut(self, base, tool):
        seen['cut'] += 1
        return real_cut(self, base, tool)

    monkeypatch.setattr(
        'kenforma.export._pattern_boolean.try_multitool_boolean',
        counted_try)
    monkeypatch.setattr(FeatureEvaluator, '_cut', counted_cut)
    _part, solid, ev = _evaluate(part)
    assert ev.warnings == []
    assert seen['try'] == 0
    assert seen['cut'] == 3
    volume, faces, solids = solid_report(solid)
    assert solids == 1
    assert volume > 0
    assert faces >= 8


def test_disjoint_cut_tools_use_one_multitool_cut(monkeypatch):
    """Three spaced holes: one multi-tool Cut, not three sequential cuts."""
    from kenforma.export.step import FeatureEvaluator

    part = _box_part()

    @part.sketch(part.XY_plane, name='plate_sk')
    def plate_sk(sk):
        return _rect(sk, 0.0, 0.0, 40.0, 12.0)

    part.extrude(plate_sk, depth=4.0 * mm, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=4.0 * mm, name='plate_top')

    @part.sketch(top, name='hole_sk')
    def hole_sk(sk):
        return _rect(sk, 2.0, 4.0, 6.0, 8.0)

    hole = part.cut_extrude(hole_sk, depth=4.0 * mm, name='Hole')
    part.pattern_linear(
        hole, direction='+X', spacing=12.0 * mm, count=3, name='Holes')

    seen = {'cut': 0, 'try': 0}
    real_try = try_multitool_boolean
    real_cut = FeatureEvaluator._cut

    def counted_try(evaluator, op_name, base, tools):
        seen['try'] += 1
        assert op_name == 'cut'
        assert len(tools) == 2
        assert tool_aabbs_pairwise_disjoint(tools)
        return real_try(evaluator, op_name, base, tools)

    def counted_cut(self, base, tool):
        seen['cut'] += 1
        return real_cut(self, base, tool)

    monkeypatch.setattr(
        'kenforma.export._pattern_boolean.try_multitool_boolean',
        counted_try)
    monkeypatch.setattr(FeatureEvaluator, '_cut', counted_cut)
    _part, solid, ev = _evaluate(part)
    assert ev.warnings == []
    assert seen['try'] == 1
    assert seen['cut'] == 1
    volume, _faces, solids = solid_report(solid)
    assert solids == 1
    assert volume == pytest.approx(40.0 * 12.0 * 4.0 - 3 * 4.0 * 4.0 * 4.0, abs=1e-3)


def test_invalid_multitool_falls_back_to_pairwise(monkeypatch):
    """A failed multi-tool Fuse still builds the 4-pad ring pairwise."""
    from kenforma.export.step import FeatureEvaluator
    from tests.test_boolean_validate_occ import _ring_of_pads

    seen = {'try': 0}

    def boom(*_args, **_kwargs):
        seen['try'] += 1
        return None

    monkeypatch.setattr(
        'kenforma.export._pattern_boolean.try_multitool_boolean', boom)
    part = _ring_of_pads(4)
    solid = FeatureEvaluator(part).evaluate()[1][0]
    assert seen['try'] >= 1
    assert _volume(solid) == pytest.approx(2400.0, abs=1e-3)


def test_cut_pattern_copies_helper_uses_sequential_when_boxes_overlap():
    ev = _evaluator()
    base = _occ_box(0.0, 0.0, 0.0, 10.0, 10.0, 4.0)
    t1 = _occ_box(1.0, 1.0, 0.0, 3.0, 3.0, 4.0)
    t2 = _occ_box(2.0, 2.0, 0.0, 3.0, 3.0, 4.0)
    assert not tool_aabbs_pairwise_disjoint([t1, t2])
    result = cut_pattern_copies(ev, base, [t1, t2])
    assert ev._shape_is_valid(result)
    assert _volume(result) < _volume(base)


def _name_parity_cases():
    return (
        ('turbine_proxy', turbine_proxy_part),
        ('ngv_proxy', ngv_proxy_part),
        ('transparency_inner', lambda: _load_example('transparency_inner.kenforma')),
        ('turbine_vane', lambda: _load_example('turbine_vane.kenforma')),
        ('turbopump_impeller', lambda: _load_example('turbopump_impeller.kenforma')),
        ('starfighter_fuselage', lambda: _load_example('starfighter_fuselage.kenforma')),
        ('gearbox_flange', lambda: _load_example('gearbox_flange.kenforma')),
        ('patterned_plate', lambda: _load_example('patterned_plate.kenforma')),
        ('bracket', lambda: _load_example('bracket.kenforma')),
        ('tj_compressor', lambda: _load_turbojet('micro_turbojet_compressor.kenforma')),
        ('tj_diffuser', lambda: _load_turbojet('micro_turbojet_diffuser.kenforma')),
        ('tj_ngv', lambda: _load_turbojet('micro_turbojet_ngv.kenforma')),
        ('tj_turbine', lambda: _load_turbojet('micro_turbojet_turbine.kenforma')),
    )


@contextmanager
def _pairwise_pattern_ops():
    """Sequential ``_fuse`` fold and sequential cuts (no multi-tool)."""
    from kenforma.export import _pattern_boolean as pb

    original_cut = pb.cut_pattern_copies
    pb.cut_pattern_copies = pb.sequential_cut_copies
    try:
        with _sequential_pattern_fuse():
            yield
    finally:
        pb.cut_pattern_copies = original_cut


@pytest.mark.timeout(1200)
def test_pattern_face_names_equal_pairwise():
    """Bound-face geometry on the product path equals the pairwise fold.

    Turbojet rows and the T7 pattern fixtures. Explorer order may
    move; each bound name's rounded (area, centroid) pieces and
    the order-free face-set must match within 1e-3.
    """
    from kenforma.export.step import FeatureEvaluator

    mismatches = []
    for label, builder in _name_parity_cases():
        product_part = builder()
        product = FeatureEvaluator(product_part).evaluate()[1][0]
        with _pairwise_pattern_ops():
            base_part = builder()
            base = FeatureEvaluator(base_part).evaluate()[1][0]
        product_names = _bound_name_keys(product_part, product)
        base_names = _bound_name_keys(base_part, base)
        if not _bound_name_keys_match(product_names, base_names):
            mismatches.append(
                f'{label}: {len(product_names)} product keys vs '
                f'{len(base_names)} pairwise keys')
        if not _geoms_match(_sorted_face_geom(product), _sorted_face_geom(base)):
            mismatches.append(f'{label}: order-free face geom differs')
        product_faces = solid_report(product)[1]
        base_faces = solid_report(base)[1]
        if product_faces != base_faces:
            mismatches.append(
                f'{label}: faces {product_faces} vs pairwise {base_faces}')
    assert mismatches == []


def _drop_last_multitool_tools(real):
    """Mutant: a multi-tool op sees every tool except the last."""
    from kenforma.export.step import _as_boolean_tools

    def drop_last(kind, a, b, **kwargs):
        tools = list(_as_boolean_tools(b))
        if len(tools) >= 2:
            b = tools[:-1]
        return real(kind, a, b, **kwargs)

    return drop_last


def test_multitool_fuse_dropped_copy_falls_back_to_pairwise(monkeypatch):
    """Multi-tool Fuse of N−1 pads must fall back; volume is the full ring."""
    from kenforma.export.step import FeatureEvaluator
    from tests.test_boolean_validate_occ import _ring_of_pads

    monkeypatch.setattr(
        FeatureEvaluator, '_boolean_op',
        staticmethod(_drop_last_multitool_tools(FeatureEvaluator._boolean_op)))
    part = _ring_of_pads(4)
    solid = FeatureEvaluator(part).evaluate()[1][0]
    assert _volume(solid) == pytest.approx(2400.0, abs=1e-3)


def test_multitool_cut_n_minus_one_mutant_falls_back(monkeypatch):
    """A multi-tool Cut that skips one hole must not keep the N−1 solid."""
    from kenforma.export.step import FeatureEvaluator

    part = _box_part()

    @part.sketch(part.XY_plane, name='plate_sk')
    def plate_sk(sk):
        return _rect(sk, 0.0, 0.0, 52.0, 12.0)

    part.extrude(plate_sk, depth=4.0 * mm, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=4.0 * mm, name='plate_top')

    @part.sketch(top, name='hole_sk')
    def hole_sk(sk):
        return _rect(sk, 2.0, 4.0, 6.0, 8.0)

    hole = part.cut_extrude(hole_sk, depth=4.0 * mm, name='Hole')
    part.pattern_linear(
        hole, direction='+X', spacing=12.0 * mm, count=4, name='Holes')

    # Four 4×4×4 holes at x=2, 14, 26, 38 on a 52 mm plate.
    full = 52.0 * 12.0 * 4.0 - 4 * 4.0 * 4.0 * 4.0
    n_minus_one = 52.0 * 12.0 * 4.0 - 3 * 4.0 * 4.0 * 4.0
    monkeypatch.setattr(
        FeatureEvaluator, '_boolean_op',
        staticmethod(_drop_last_multitool_tools(FeatureEvaluator._boolean_op)))
    _part, solid, ev = _evaluate(part)
    volume = _volume(solid)
    assert volume != pytest.approx(n_minus_one, abs=1e-2)
    assert volume == pytest.approx(full, abs=1e-3)
    assert ev.warnings == []


def _enlarge_multitool_cut_tools(real):
    """Mutant: a multi-tool Cut also sees a larger extra tool."""
    from kenforma.export.step import _as_boolean_tools

    def enlarge(kind, a, b, **kwargs):
        tools = list(_as_boolean_tools(b))
        if kind == 'difference' and len(tools) >= 2:
            extra = _occ_box(44.0, 2.0, -1.0, 6.0, 8.0, 6.0)
            b = tools + [extra]
        return real(kind, a, b, **kwargs)

    return enlarge


def test_multitool_cut_over_removal_falls_back_to_sequential(monkeypatch):
    """A multi-tool Cut that eats extra material must not keep that solid.

    ``_cut_removed_tool_material`` is a lower bound only. The extra
    6×8×4 box (192 mm³) is inside the plate and outside the holes, so
    history and the lower bound still pass. ``_validate_boolean_result``
    must refuse the overshoot and sequential ``_cut`` restore the
    four-hole volume.
    """
    from kenforma.export.step import FeatureEvaluator

    part = _box_part()

    @part.sketch(part.XY_plane, name='plate_sk')
    def plate_sk(sk):
        return _rect(sk, 0.0, 0.0, 52.0, 12.0)

    part.extrude(plate_sk, depth=4.0 * mm, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=4.0 * mm, name='plate_top')

    @part.sketch(top, name='hole_sk')
    def hole_sk(sk):
        return _rect(sk, 2.0, 4.0, 6.0, 8.0)

    hole = part.cut_extrude(hole_sk, depth=4.0 * mm, name='Hole')
    part.pattern_linear(
        hole, direction='+X', spacing=12.0 * mm, count=4, name='Holes')

    full = 52.0 * 12.0 * 4.0 - 4 * 4.0 * 4.0 * 4.0
    overshot = full - 6.0 * 8.0 * 4.0
    monkeypatch.setattr(
        FeatureEvaluator, '_boolean_op',
        staticmethod(_enlarge_multitool_cut_tools(FeatureEvaluator._boolean_op)))
    _part, solid, ev = _evaluate(part)
    volume = _volume(solid)
    assert volume != pytest.approx(overshot, abs=1e-2)
    assert volume == pytest.approx(full, abs=1e-3)
    assert ev.warnings == []


def test_multitool_cut_small_hole_n_minus_one_falls_back(monkeypatch):
    """A dropped 1×1 hole on a large plate still falls back.

    One 8 mm³ hole is small next to the 25 600 mm³ plate. The
    aggregate volume gate can hide that drop inside
    ``_boolean_volume_tol``; the per-tool trace must still refuse
    and sequential ``_cut`` restore all four holes.
    """
    from kenforma.export.step import FeatureEvaluator

    part = _box_part()

    @part.sketch(part.XY_plane, name='plate_sk')
    def plate_sk(sk):
        return _rect(sk, 0.0, 0.0, 80.0, 40.0)

    part.extrude(plate_sk, depth=8.0 * mm, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=8.0 * mm, name='plate_top')

    @part.sketch(top, name='hole_sk')
    def hole_sk(sk):
        return _rect(sk, 4.0, 19.5, 5.0, 20.5)

    hole = part.cut_extrude(hole_sk, depth=8.0 * mm, name='Hole')
    part.pattern_linear(
        hole, direction='+X', spacing=16.0 * mm, count=4, name='Holes')

    full = 80.0 * 40.0 * 8.0 - 4 * 1.0 * 1.0 * 8.0
    n_minus_one = 80.0 * 40.0 * 8.0 - 3 * 1.0 * 1.0 * 8.0
    monkeypatch.setattr(
        FeatureEvaluator, '_boolean_op',
        staticmethod(_drop_last_multitool_tools(FeatureEvaluator._boolean_op)))
    _part, solid, ev = _evaluate(part)
    volume = _volume(solid)
    assert volume != pytest.approx(n_minus_one, abs=1e-2)
    assert volume == pytest.approx(full, abs=1e-3)
    assert ev.warnings == []


def test_multitool_cut_off_copy_falls_back_to_sequential(monkeypatch):
    """One hole off the disk: no history trace, sequential ``_cut`` runs.

    Disk r=20, four holes at r=10. The last clone is translated off
    the disk. Multi-tool Cut must not accept that copy; sequential
    ``_cut`` keeps the existing miss path.
    """
    from kenforma.export.step import FeatureBuildError, FeatureEvaluator

    part = _box_part()

    @part.sketch(part.XY_plane, name='disk_sk')
    def disk_sk(sk):
        sk.circle(sk.point(0.0 * mm, 0.0 * mm), radius=20.0 * mm)
        return sk

    part.extrude(disk_sk, depth=4.0 * mm, name='Disk')
    top = part.offset_plane(part.XY_plane, offset=4.0 * mm, name='disk_top')

    @part.sketch(top, name='hole_sk')
    def hole_sk(sk):
        sk.circle(sk.point(10.0 * mm, 0.0 * mm), radius=2.0 * mm)
        return sk

    hole = part.cut_extrude(hole_sk, depth=4.0 * mm, name='Hole')
    part.pattern_circular(
        hole, axis=part.axis.Z, count=4, name='Holes')

    real_apply = FeatureEvaluator._apply_transform
    seen = {'clones': 0, 'cuts': 0}
    real_cut = FeatureEvaluator._cut

    def shift_last_clone(self, shape, trsf, copy=True):
        placed = real_apply(self, shape, trsf, copy=copy)
        building = getattr(self._part, '_building_feature', None)
        if building == 'Holes':
            seen['clones'] += 1
            if seen['clones'] == 3:
                from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
                from OCC.Core.gp import gp_Trsf, gp_Vec

                extra = gp_Trsf()
                extra.SetTranslation(gp_Vec(80.0, 0.0, 0.0))
                return BRepBuilderAPI_Transform(placed, extra, True).Shape()
        return placed

    def counted_cut(self, base, tool):
        seen['cuts'] += 1
        return real_cut(self, base, tool)

    monkeypatch.setattr(FeatureEvaluator, '_apply_transform', shift_last_clone)
    monkeypatch.setattr(FeatureEvaluator, '_cut', counted_cut)
    try:
        FeatureEvaluator(part).evaluate()
    except FeatureBuildError as exc:
        assert seen['clones'] >= 3, seen
        assert 'removed no material' in str(exc)
        return
    assert seen['clones'] >= 3, seen
    assert seen['cuts'] >= 3, seen
