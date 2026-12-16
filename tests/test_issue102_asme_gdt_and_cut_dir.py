"""Regression tests for CyberCar Round 2 Issue #102.

1. ASME Y14.5-2018 §9.3.2.1: FeatureControlFrame accepts diametral (⌀) tolerance
   zones for PERPENDICULARITY, PARALLELISM, and ANGULARITY (while still refusing
   meaningless form tolerances such as FLATNESS).
2. Part.cut_extrude(..., direction=-1) (and 1 / '+1' / '-1' / '+normal' / '-normal')
   cuts in the negative/positive plane-normal direction instead of silently
   cutting in +Z, and invalid direction values raise ValueError.
"""
from __future__ import annotations

import pytest

from kenforma.color import ColorRegistry
from kenforma.drawing.annotation.gdt import (
    Characteristic,
    DIAMETRAL_ZONE_CHARACTERISTICS,
    DatumReference,
    FeatureControlFrame,
    ToleranceZone,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


@pytest.mark.parametrize(
    'characteristic',
    [
        Characteristic.PERPENDICULARITY,
        Characteristic.PARALLELISM,
        Characteristic.ANGULARITY,
        Characteristic.POSITION,
        Characteristic.CONCENTRICITY,
    ],
)
def test_issue102_diametral_zone_allowed_for_orientation_characteristics(characteristic):
    assert characteristic in DIAMETRAL_ZONE_CHARACTERISTICS
    fcf = FeatureControlFrame(
        characteristic=characteristic,
        zone=ToleranceZone(0.05, diametral=True),
        datums=(DatumReference('A'),),
    )
    assert fcf.zone.diametral is True
    assert fcf.characteristic is characteristic


def test_issue102_diametral_zone_still_rejected_for_flatness():
    with pytest.raises(ValueError, match='diametral'):
        FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05, diametral=True),
        )


def test_issue102_cut_extrude_direction_normalization_and_validation():
    part = Part(
        name='dir_norm',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    z = 0.0 * mm

    @part.sketch(part.XY_plane)
    def base_sk(sk):
        sk.polyline([(z, z), (60.0 * mm, z), (60.0 * mm, 60.0 * mm), (z, 60.0 * mm)], name='b')
        return sk

    part.extrude(base_sk, depth=40.0 * mm, name='Base')

    @part.sketch(part.offset_plane(part.XY_plane, offset=40.0 * mm))
    def pkt_sk(sk):
        sk.polyline([(15.0 * mm, 15.0 * mm), (45.0 * mm, 15.0 * mm), (45.0 * mm, 45.0 * mm), (15.0 * mm, 45.0 * mm)], name='p')
        return sk

    c_neg = part.cut_extrude(pkt_sk, depth=15.0 * mm, direction=-1, name='CutNeg')
    assert c_neg.params['direction'] == '-normal'

    c_pos = part.cut_extrude(pkt_sk, depth=15.0 * mm, direction=1, name='CutPos')
    assert c_pos.params['direction'] == '+normal'

    c_str_neg = part.cut_extrude(pkt_sk, depth=15.0 * mm, direction='-normal', name='CutStrNeg')
    assert c_str_neg.params['direction'] == '-normal'

    for bad_dir in (0, 2, -2, True, False, 'sideways', 'bad_axis'):
        with pytest.raises(ValueError, match='direction'):
            part.cut_extrude(pkt_sk, depth=10.0 * mm, direction=bad_dir, name='BadCut')


@pytest.mark.occ
def test_issue102_cut_extrude_direction_minus_one_cuts_into_solid_occ():
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    from kenforma.export._step.evaluator import FeatureEvaluator

    def _build(direction) -> float:
        part = Part(
            name='pocket_dir_test',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )
        z = 0.0 * mm

        @part.sketch(part.XY_plane)
        def base_sk(sk):
            sk.polyline([(z, z), (80.0 * mm, z), (80.0 * mm, 80.0 * mm), (z, 80.0 * mm)], name='b')
            return sk

        part.extrude(base_sk, depth=38.0 * mm, name='Billet')

        @part.sketch(part.offset_plane(part.XY_plane, offset=38.0 * mm))
        def upper_pkt(sk):
            sk.polyline(
                [(20.0 * mm, 20.0 * mm), (60.0 * mm, 20.0 * mm), (60.0 * mm, 60.0 * mm), (20.0 * mm, 60.0 * mm)],
                name='pkt',
            )
            return sk

        part.cut_extrude(upper_pkt, depth=24.0 * mm, direction=direction, name='UpperPocket')
        ev = FeatureEvaluator(part)
        _comp, shapes = ev.evaluate(use_cache=False)
        assert len(shapes) == 1
        assert BRepCheck_Analyzer(shapes[0]).IsValid()
        props = GProp_GProps()
        brepgprop.VolumeProperties(shapes[0], props)
        return float(props.Mass())

    expected_vol = 80.0 * 80.0 * 38.0 - 40.0 * 40.0 * 24.0
    vol_minus_one = _build(-1)
    vol_minus_z = _build('-Z')
    vol_minus_normal = _build('-normal')

    assert vol_minus_one == pytest.approx(expected_vol, rel=1e-5)
    assert vol_minus_one == pytest.approx(vol_minus_z, rel=1e-6)
    assert vol_minus_normal == pytest.approx(expected_vol, rel=1e-5)
