"""
tests/test_sae_flange_dof.py
============================
SAE-port and flange circle sketches must be fully constrained (#2834).

``Part.sae_port``'s counterbore / tap-drill circles and ``Part.flange``'s
bore / bolt-seed circles used to place a circle at a stated centre with
no ``fixed_point`` and no radius residual. ``kenforma check`` then warned
``5 degree(s) of freedom remaining — sketch is underconstrained``.
``entity_dof`` on that free circle is 3 (centre + radius). Pinning the
centre alone drives the runner's ``dof_after`` to 0 but leaves
``entity_dof(...).total_dof == 1``; the radius column is still free.
Both residuals are the same pair ``cut_plate.kenforma`` already uses.

Pure Python for the DOF, bbox, CSG-volume, and hash pins. A B-rep
volume comparison is marked ``occ`` and skipped without
pythonocc-core.

Run with:
    pytest tests/test_sae_flange_dof.py -v
"""

from __future__ import annotations

import math

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry import part_geometry_hash
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.solver import entity_dof
from kenforma.units import UnitSystem, inch


#: 2 in × 2 in × 1 in block used for the SAE-08 port case.
_BLOCK_XYZ_M = (0.0508, 0.0508, 0.0254)

#: ``part.bbox_si()`` on main ``e2e9ed59`` for that block. Subtractive
#: ports do not shrink the box; the pin still catches a moved body.
_SAE_BBOX = ((0.0, 0.0, 0.0), (0.0508, 0.0508, 0.0254))

#: Cut-tool boxes on the same main tip (``feature_bbox_si`` with
#: ``include_subtractive=True``), keyed by feature name.
_SAE_CUT_BOXES = {
    'Port1_counterbore': (
        (0.0142875, 0.0142875, 0.02286),
        (0.036512499999999996, 0.036512499999999996, 0.0254),
    ),
    'Port1': (
        (0.0204343, 0.0204343, 0.0079248),
        (0.0303657, 0.0303657, 0.02286),
    ),
}

#: ``part.bbox_si()`` for NPS 4 Class 150. Zmin and bore moved with
#: slip-on B / Y (#3908); RF Zmin and bore moved again for l39_565 (total
#: length = Y); OD and bolt-seed boxes did not.
_FLANGE_BBOX = {
    'RF': (  # re-pinned for l39_565: Class 150/300 RF overall length = B16.5-2020 Y + RF
        (-0.1143, -0.1143, -0.009398000000000002),
        (0.1143, 0.1143, 0.023875999999999998),
    ),
    'FF': (  # re-pinned for #3908: slip-on bore B per B16.5
        (-0.1143, -0.1143, -0.009398000000000002),
        (0.1143, 0.1143, 0.023875999999999998),
    ),
    'RTJ': (  # re-pinned for #3908: slip-on bore B per B16.5
        (-0.1143, -0.1143, -0.009398000000000002),
        (0.1143, 0.1143, 0.030225999999999996),
    ),
}

#: Cut / body boxes on the same live run as ``_FLANGE_BBOX``.
_FLANGE_FEATURE_BOXES = {
    'RF': {
        'F1': (  # re-pinned for l39_565: Class 150/300 RF overall length = B16.5-2020 Y + RF
            (-0.1143, -0.1143, -0.009398000000000002),
            (0.1143, 0.1143, 0.023875999999999998),
        ),
        'F1_bore': (  # re-pinned for l39_565: Class 150/300 RF overall length = B16.5-2020 Y + RF
            (-0.058039, -0.058039, -0.009430258000000007),
            (0.058039, 0.058039, 0.023875999999999998),
        ),
        'F1_bolt_seed': (
            (0.08493125, -0.01031875, -0.002539999999999997),
            (0.10556875, 0.01031875, 0.0222885),
        ),
    },
    'FF': {
        'F1': (  # re-pinned for #3908: slip-on bore B per B16.5
            (-0.1143, -0.1143, -0.009398000000000002),
            (0.1143, 0.1143, 0.023875999999999998),
        ),
        'F1_bore': (  # re-pinned for #3908: slip-on bore B per B16.5
            (-0.058039, -0.058039, -0.009430258000000007),
            (0.058039, 0.058039, 0.023875999999999998),
        ),
        'F1_bolt_seed': (
            (0.08493125, -0.01031875, -0.0025400000000000006),
            (0.10556875, 0.01031875, 0.023875999999999998),
        ),
    },
    'RTJ': {
        'F1': (  # re-pinned for #3908: slip-on bore B per B16.5
            (-0.1143, -0.1143, -0.009398000000000002),
            (0.1143, 0.1143, 0.030225999999999996),
        ),
        'F1_groove': (
            (-0.078985, -0.078985, 0.023875999999999998),
            (0.078985, 0.078985, 0.03022632258),
        ),
        'F1_bore': (  # re-pinned for #3908: slip-on bore B per B16.5
            (-0.058039, -0.058039, -0.009430258000000004),
            (0.058039, 0.058039, 0.030225999999999996),
        ),
        'F1_bolt_seed': (
            (0.08493125, -0.01031875, -0.0025400000000000006),
            (0.10556875, 0.01031875, 0.023875999999999998),
        ),
    },
}

#: ``part_geometry_hash`` of the same parts. Constraints are not in the
#: hash; a move here means the pin moved geometry (or the hash started
#: reading constraints — stop, do not re-pin). RF/FF/RTJ re-pinned for
#: #3908: slip-on bore B per B16.5; RF again for l39_565 (total length Y).
_MAIN_HASHES = {
    'sae_port': (
        'sha256:eb9f12b655b79eb68e79833518c05023c16bd0d11d6016d5b6d13b814f7c88b9'
    ),
    'RF': (  # re-pinned for l39_565: Class 150/300 RF overall length = B16.5-2020 Y + RF
        'sha256:f325dc81289382fabe9e9ff0daaa9d1e380953e2b991bc8c5b3647eefd34fad9'
    ),
    'FF': (  # re-pinned for #3908: slip-on bore B per B16.5
        'sha256:cbdbf17590b6af5cf24ba8a08a729aa758682e3d2a84b50c899f7440b2789d65'
    ),
    'RTJ': (  # re-pinned for #3908: slip-on bore B per B16.5
        'sha256:7ca314d3756a5045c811874619659e3ab19b2f90d5f499e4829df427bfda4b92'
    ),
}


def _block() -> Part:
    part = Part(name='sae', units=UnitSystem('inch', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane)
    def base(sk):
        sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                     (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
        return sk

    part.extrude(base, depth=1.0 * inch, name='Block')
    return part


def _sae_port() -> Part:
    part = _block()
    part.sae_port(
        plane=part.offset_plane(part.XY_plane, offset=1.0 * inch),
        center=(1.0 * inch, 1.0 * inch),
        spec='SAE-08',
        name='Port1',
    )
    return part


def _flange(face_type: str) -> Part:
    part = Part(name=f'flange_{face_type}', units=UnitSystem('inch', 'degree'),
                material=Material.steel(), registry=ColorRegistry())
    part.flange(nps=4, pressure_class=150, face_type=face_type, name='F1')
    return part


def _circle_sketches(part: Part):
    """SAE-port / flange circle sketches. Polyline body/groove are not."""
    out = []
    for node in part._features:
        if node.kind != 'sketch':
            continue
        name = node.name
        if name.endswith('_cb_sk') or name.endswith('_bore_sk') or name.endswith('_bolt_sk'):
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
    """Block volume minus each subtractive tool cylinder (π r² h)."""
    volume = _BLOCK_XYZ_M[0] * _BLOCK_XYZ_M[1] * _BLOCK_XYZ_M[2]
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


def _feature_boxes(part: Part):
    boxes = {}
    for node in part._features:
        if node.kind not in ('cut_extrude', 'revolve', 'cut_revolve'):
            continue
        box = part.feature_bbox_si(node, include_subtractive=True)
        if box is not None:
            boxes[node.name] = box
    return boxes


class TestSaePortIsFullyConstrained:

    def test_sae_port_circles_have_zero_dof(self):
        part = _sae_port()
        _assert_no_underconstrained(part)
        sketches = _circle_sketches(part)
        assert [n.name for n in sketches] == ['Port1_cb_sk', 'Port1_bore_sk']
        for node in sketches:
            report = entity_dof(node.params['sketch'])
            assert report.fully_defined, (node.name, report.total_dof)


class TestFlangeIsFullyConstrained:

    @pytest.mark.parametrize('face_type', ('RF', 'FF', 'RTJ'))
    def test_flange_circles_have_zero_dof(self, face_type):
        part = _flange(face_type)
        _assert_no_underconstrained(part)
        sketches = _circle_sketches(part)
        assert [n.name for n in sketches] == ['F1_bore_sk', 'F1_bolt_sk']
        for node in sketches:
            report = entity_dof(node.params['sketch'])
            assert report.fully_defined, (face_type, node.name, report.total_dof)


class TestGeometryMatchesMain:

    def test_sae_port_bbox_and_csg_volume_match_main(self):
        part = _sae_port()
        _rel_close(part.bbox_si(), _SAE_BBOX, path='sae_port.bbox')
        got_boxes = {}
        for node in part._features:
            if node.kind != 'cut_extrude':
                continue
            got_boxes[node.name] = part.feature_bbox_si(
                node, include_subtractive=True)
        assert set(got_boxes) == set(_SAE_CUT_BOXES)
        for name, expected in _SAE_CUT_BOXES.items():
            _rel_close(got_boxes[name], expected, path=f'sae_port.{name}')
        _rel_close(
            _csg_volume_m3(part),
            _csg_volume_from_boxes(_SAE_CUT_BOXES),
            path='sae_port.csg_volume')
        assert part_geometry_hash(part) == _MAIN_HASHES['sae_port']

    @pytest.mark.parametrize('face_type', ('RF', 'FF', 'RTJ'))
    def test_flange_bbox_matches_main(self, face_type):
        part = _flange(face_type)
        _rel_close(part.bbox_si(), _FLANGE_BBOX[face_type],
                   path=f'flange_{face_type}.bbox')
        got_boxes = _feature_boxes(part)
        expected = _FLANGE_FEATURE_BOXES[face_type]
        assert set(got_boxes) == set(expected)
        for name, box in expected.items():
            _rel_close(got_boxes[name], box, path=f'flange_{face_type}.{name}')
        assert part_geometry_hash(part) == _MAIN_HASHES[face_type]

    @pytest.mark.occ
    def test_sae_port_brep_volume_is_positive(self):
        """B-rep volume needs pythonocc-core; skipped when it is absent.

        Main's solid volume was not measured here (no OCC on this
        agent). The bbox / CSG / hash pins above are the 1e-12 check.
        """
        volume_mm3 = _brep_volume_mm3(_sae_port())
        assert volume_mm3 > 0.0

    @pytest.mark.occ
    @pytest.mark.parametrize('face_type', ('RF', 'FF', 'RTJ'))
    def test_flange_brep_volume_is_positive(self, face_type):
        volume_mm3 = _brep_volume_mm3(_flange(face_type))
        assert volume_mm3 > 0.0
