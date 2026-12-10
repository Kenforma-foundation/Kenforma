"""
tests/test_analysis.py
======================
Clearance analysis refusals that do not need a solid.

A face, a string, a sketch-only part, and fewer than two bodies each
raise a stable code. Missing pythonocc is ``occ_unavailable``. The
geometry pins — two boxes at a known gap, touching, overlapping, a
sphere against a box — live in ``tests/test_analysis_occ.py``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.analysis import (
    NOT_A_SOLID,
    OCC_UNAVAILABLE,
    TOO_FEW_BODIES,
    AnalysisError,
    AnalysisUnavailableError,
    analyze,
    clearance,
    interference,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _units():
    return UnitSystem('mm', 'degree')


def _sketch_part(name: str = 'empty') -> Part:
    """A rectangle on XY. No extrude — not a solid."""
    part = Part(name=name, units=_units(), material=Material.aluminum())

    @part.sketch(part.XY_plane, name=f'{name}_sk')
    def outline(sk):
        side = 10.0 * mm
        zero = 0.0 * mm
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name=f'{name}_outline',
        )
        return sk

    return part


def _box_part(name: str = 'box') -> Part:
    part = Part(name=name, units=_units(), material=Material.aluminum())
    side = 10.0 * mm
    zero = 0.0 * mm

    @part.sketch(part.XY_plane, name=f'{name}_sk')
    def outline(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name=f'{name}_outline',
        )
        return sk

    part.extrude(outline, depth=side, name=name.title())
    return part


def _occ_ready() -> bool:
    try:
        import OCC.Core.BRepExtrema  # noqa: F401
    except ImportError:
        return False
    return True


class TestRefusals:
    def test_no_bodies_is_too_few(self):
        with pytest.raises(AnalysisError) as caught:
            analyze()
        assert caught.value.code == 'too_few_bodies'
        assert str(caught.value) == TOO_FEW_BODIES

    def test_one_body_is_too_few(self):
        with pytest.raises(AnalysisError) as caught:
            analyze(_sketch_part('only'))
        assert caught.value.code == 'too_few_bodies'
        assert str(caught.value) == TOO_FEW_BODIES

    def test_a_string_is_not_a_solid(self):
        with pytest.raises(AnalysisError) as caught:
            analyze('face', 'wire')
        assert caught.value.code == 'not_a_solid'
        assert str(caught.value) == (
            "Clearance analysis needs a solid body; 'face' is not a solid."
        )

    def test_none_is_not_a_solid(self):
        with pytest.raises(AnalysisError) as caught:
            analyze(None, None)
        assert caught.value.code == 'not_a_solid'

    def test_a_number_is_not_a_solid(self):
        with pytest.raises(AnalysisError) as caught:
            analyze(1, 2)
        assert caught.value.code == 'not_a_solid'

    def test_a_sketch_only_part_is_not_a_solid(self):
        with pytest.raises(AnalysisError) as caught:
            analyze(_sketch_part('left'), _sketch_part('right'))
        assert caught.value.code == 'not_a_solid'
        assert str(caught.value) == (
            "Clearance analysis needs a solid body; 'left' is not a solid."
        )

    def test_one_solid_part_and_one_sketch_refuses_the_sketch(self):
        with pytest.raises(AnalysisError) as caught:
            analyze(_box_part('block'), _sketch_part('lid'))
        assert caught.value.code == 'not_a_solid'
        assert 'lid' in str(caught.value)

    def test_an_empty_assembly_has_no_pairs(self):
        from kenforma.assembly import Assembly

        asm = Assembly(name='empty', units=_units())
        report = analyze(asm)
        assert report.pairs == ()
        assert report.interfering == ()

    def test_one_instance_assembly_has_no_pairs(self):
        from kenforma.assembly import Assembly, PartInstance

        inst = PartInstance(
            name='only',
            source_path=Path('only.kenforma'),
            part=_sketch_part('only'),
            units=_units(),
        )
        asm = Assembly(name='single', units=_units())
        asm._instances.append(inst)
        report = analyze(asm)
        assert report.pairs == ()

    def test_a_suppressed_instance_is_dropped(self):
        from kenforma.assembly import Assembly, PartInstance

        left = PartInstance(
            name='left',
            source_path=Path('left.kenforma'),
            part=_box_part('left'),
            units=_units(),
        )
        right = PartInstance(
            name='right',
            source_path=Path('right.kenforma'),
            part=_box_part('right'),
            units=_units(),
        )
        right.suppressed = True
        asm = Assembly(name='pair', units=_units())
        asm._instances.extend((left, right))
        report = analyze(asm)
        assert report.pairs == ()
        assert report.interfering == ()
        assert report.contacting == ()


class TestMissingOcc:
    def test_two_solid_parts_name_the_missing_kernel(self):
        if _occ_ready():
            pytest.skip('pythonocc-core is installed')
        with pytest.raises(AnalysisUnavailableError) as caught:
            analyze(_box_part('a'), _box_part('b'))
        assert caught.value.code == 'occ_unavailable'
        assert OCC_UNAVAILABLE in str(caught.value)

    def test_clearance_and_interference_share_the_refusal(self):
        if _occ_ready():
            pytest.skip('pythonocc-core is installed')
        left = _box_part('a')
        right = _box_part('b')
        with pytest.raises(AnalysisUnavailableError) as caught:
            clearance(left, right)
        assert caught.value.code == 'occ_unavailable'
        with pytest.raises(AnalysisUnavailableError) as caught:
            interference(left, right)
        assert caught.value.code == 'occ_unavailable'


class TestPublicApi:
    def test_package_exports_the_analysis_names(self):
        import kenforma.analysis as analysis

        assert analysis.analyze is analyze
        assert analysis.AnalysisError is AnalysisError
        assert analysis.NOT_A_SOLID == NOT_A_SOLID
        assert analysis.BOOLEAN_FAILED.startswith('BRepAlgoAPI_Common failed')
        assert 'not_a_solid' in AnalysisError('not_a_solid', 'x').code
