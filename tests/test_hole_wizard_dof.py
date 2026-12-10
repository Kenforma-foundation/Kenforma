"""
tests/test_hole_wizard_dof.py
=============================
Hole Wizard and tapped-hole sketches must be fully constrained (#2711).

``HoleMixin._cut_hole_circle`` and ``thread_hole``'s ``_bore_sk`` used
to place a circle at a stated centre with no ``fixed_point`` and no
radius residual. ``kenforma check`` then warned
``5 degree(s) of freedom remaining — sketch is underconstrained``.
``entity_dof`` on that free circle is 3 (centre + radius). Pinning
the centre alone drives the runner's ``dof_after`` to 0 but leaves
``entity_dof(...).total_dof == 1``; the radius column is still free.
Both residuals are the same pair ``cut_plate.kenforma`` already uses.

Pure Python for the DOF, bbox, CSG-volume, and hash pins. A B-rep
volume comparison is marked ``occ`` and skipped without
pythonocc-core.

Run with:
    pytest tests/test_hole_wizard_dof.py -v
"""

from __future__ import annotations

import math

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry import part_geometry_hash
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.solver import entity_dof
from kenforma.units import UnitSystem, mm


#: Plate used for every case: Ø60 mm × 10 mm disc, hole on the top face.
_THICK_MM = 10.0
_RADIUS_M = 0.030
_HEIGHT_M = 0.010

#: ``part.bbox_si()`` on main ``e2e9ed59`` for that plate. Subtractive
#: holes do not shrink the box; the pin still catches a moved body.
_MAIN_BBOX = ((-0.03, -0.03, 0.0), (0.03, 0.03, 0.01))

#: Cut-tool boxes on the same main tip (``feature_bbox_si`` with
#: ``include_subtractive=True``), keyed by feature name.
_MAIN_CUT_BOXES = {
    'counterbore': {
        'H_counterbore': (
            (-0.007, -0.007, 0.0014000000000000002),
            (0.007, 0.007, 0.01),
        ),
        'H': (
            (-0.0045000000000000005, -0.0045000000000000005,
             -0.0009999999999999992),
            (0.0045000000000000005, 0.0045000000000000005, 0.01),
        ),
    },
    'simple': {
        'H': (
            (-0.0045000000000000005, -0.0045000000000000005,
             -0.0009999999999999992),
            (0.0045000000000000005, 0.0045000000000000005, 0.01),
        ),
    },
    'countersink': {
        'H_countersink': (
            (-0.007999999999999998, -0.007999999999999998,
             0.006500000000000001),
            (0.007999999999999998, 0.007999999999999998, 0.01),
        ),
        'H': (
            (-0.0045000000000000005, -0.0045000000000000005,
             -0.0009999999999999992),
            (0.0045000000000000005, 0.0045000000000000005, 0.01),
        ),
    },
    'tapped': {
        'H': (  # re-pinned for ISO tap drill D-P
            (-0.0034, -0.0034, 0.0009999999999999992),
            (0.0034, 0.0034, 0.01),
        ),
    },
}

#: ``part_geometry_hash`` of the same four parts on main ``e2e9ed59``.
#: Constraints are not in the hash; a move here means the pin moved
#: geometry (or the hash started reading constraints — stop, do not re-pin).
_MAIN_HASHES = {
    'counterbore': (
        'sha256:88a2e80081ef851100311c63e051ed451b078abb03a77ab12c8f2d0fef7b110e'
    ),
    'simple': (
        'sha256:b2eed2eeb34c1d02a40171fb223e6f351d3f35d7937470bd0315c0ce9458e0c0'
    ),
    'countersink': (
        'sha256:3448e5282bf966644c5db04f5311a29a59bdf9f5f3d2f715a45ee598d3578fd5'
    ),
    'tapped': (  # re-pinned for ISO tap drill D-P
        'sha256:a5a7bdeefa985673ac99d70d5b617becb8652e5fe48526557079711b427a0547'
    ),
}


def _plate(thickness_mm: float = _THICK_MM, name: str = 'p') -> Part:
    part = Part(name=name, units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        centre = sk.point(0 * mm, 0 * mm, name='o')
        outline = sk.circle(centre, 30 * mm, name='c')
        sk.constrain(sk.fixed_point(centre), sk.radius(outline) == 30 * mm)
        return sk

    part.extrude(disc, depth=thickness_mm * mm, name='Slab')
    return part


def _top(part: Part, thickness_mm: float = _THICK_MM):
    return part.offset_plane(part.XY_plane, offset=thickness_mm * mm)


def _wizard(kind: str) -> Part:
    part = _plate()
    kwargs = dict(plane=_top(part), kind=kind, size='M8', name='H')
    if kind == 'tapped':
        kwargs.update(through=True, depth=8 * mm)
    else:
        kwargs['through'] = True
    part.hole(**kwargs)
    return part


def _hole_sketches(part: Part):
    """Wizard / tap-drill sketches. The disc outline is not one."""
    out = []
    for node in part._features:
        if node.kind != 'sketch':
            continue
        name = node.name
        if name.endswith('_sk') or name.endswith('_bore_sk'):
            out.append(node)
    return out


def _assert_no_underconstrained(part: Part) -> None:
    runner = KenformaRunner(solve_sketches=True)
    for node in part._features:
        if node.kind != 'sketch':
            continue
        result = runner._check_sketch(node.params['sketch'])
        text = ' '.join(result.warnings)
        assert 'underconstrained' not in text, (node.name, result.warnings)
        assert result.dof == 0, (node.name, result.dof, result.warnings)


def _rel_close(got, expected, *, rel=1e-12, path='root'):
    if isinstance(expected, (tuple, list)):
        assert len(got) == len(expected), (path, got, expected)
        for i, (g, e) in enumerate(zip(got, expected)):
            _rel_close(g, e, rel=rel, path=f'{path}[{i}]')
        return
    assert got == pytest.approx(expected, rel=rel, abs=0.0), (path, got, expected)


def _csg_volume_from_boxes(boxes) -> float:
    """Slab cylinder minus each subtractive tool cylinder (π r² h)."""
    volume = math.pi * _RADIUS_M * _RADIUS_M * _HEIGHT_M
    for lo, hi in boxes.values():
        radius = 0.5 * (hi[0] - lo[0])
        height = hi[2] - lo[2]
        volume -= math.pi * radius * radius * height
    return volume


def _csg_volume_m3(part: Part) -> float:
    """Live CSG volume from the part's current cut-tool boxes."""
    boxes = {}
    for node in part._features:
        if node.kind != 'cut_extrude':
            continue
        box = part.feature_bbox_si(node, include_subtractive=True)
        if box is not None:
            boxes[node.name] = box
    return _csg_volume_from_boxes(boxes)


def _brep_volume_mm3(part: Part) -> float:
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for solid volume')
    from kenforma.export.step import FeatureEvaluator

    shape, _ = FeatureEvaluator(part).evaluate()
    return FeatureEvaluator._solid_volume(shape)


class TestWizardHoleIsFullyConstrained:

    def test_counterbore_and_simple_have_zero_dof(self):
        for kind in ('counterbore', 'simple'):
            part = _wizard(kind)
            _assert_no_underconstrained(part)
            sketches = _hole_sketches(part)
            assert sketches, kind
            for node in sketches:
                report = entity_dof(node.params['sketch'])
                assert report.fully_defined, (kind, node.name, report.total_dof)

    def test_countersink_has_zero_dof(self):
        part = _wizard('countersink')
        _assert_no_underconstrained(part)
        for node in _hole_sketches(part):
            report = entity_dof(node.params['sketch'])
            assert report.fully_defined, (node.name, report.total_dof)


class TestTappedHoleIsFullyConstrained:

    def test_thread_hole_bore_has_zero_dof(self):
        part = _wizard('tapped')
        _assert_no_underconstrained(part)
        sketches = _hole_sketches(part)
        assert [n.name for n in sketches] == ['H_bore_sk']
        report = entity_dof(sketches[0].params['sketch'])
        assert report.fully_defined


class TestGeometryMatchesMain:

    @pytest.mark.parametrize('kind', ('counterbore', 'simple', 'countersink',
                                      'tapped'))
    def test_bbox_and_csg_volume_match_main(self, kind):
        part = _wizard(kind)
        _rel_close(part.bbox_si(), _MAIN_BBOX, path=f'{kind}.bbox')
        got_boxes = {}
        for node in part._features:
            if node.kind != 'cut_extrude':
                continue
            got_boxes[node.name] = part.feature_bbox_si(
                node, include_subtractive=True)
        assert set(got_boxes) == set(_MAIN_CUT_BOXES[kind])
        for name, expected in _MAIN_CUT_BOXES[kind].items():
            _rel_close(got_boxes[name], expected, path=f'{kind}.{name}')
        _rel_close(
            _csg_volume_m3(part),
            _csg_volume_from_boxes(_MAIN_CUT_BOXES[kind]),
            path=f'{kind}.csg_volume')
        assert part_geometry_hash(part) == _MAIN_HASHES[kind]

    @pytest.mark.occ
    @pytest.mark.parametrize('kind', ('counterbore', 'simple', 'countersink',
                                      'tapped'))
    def test_brep_volume_is_positive(self, kind):
        """B-rep volume needs pythonocc-core; skipped when it is absent.

        Main's solid volume was not measured here (no OCC on this
        agent). The bbox / CSG / hash pins above are the 1e-12 check.
        """
        volume_mm3 = _brep_volume_mm3(_wizard(kind))
        assert volume_mm3 > 0.0
