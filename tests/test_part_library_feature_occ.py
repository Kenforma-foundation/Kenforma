"""Library-feature insert changes B-rep volume.

Requires pythonocc-core. Plain-tier refusals live in
``tests/test_part_library_feature.py``.
"""

from __future__ import annotations

import pytest

from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

pytestmark = pytest.mark.occ


def _volume_mm3(part) -> float:
    pytest.importorskip('OCC.Core', reason='pythonocc-core required for the B-rep')
    from kenforma.export.step import FeatureEvaluator

    _compound, shapes = FeatureEvaluator(part).evaluate()
    if not shapes:
        return 0.0
    return FeatureEvaluator._solid_volume(shapes[0])


def _host():
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='host',
        material=Material.aluminum(),
    )
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane, name='pad_profile')
    def pad_profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
    return part


def _library_source():
    return """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='lib_boss',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 5.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='boss_profile')
def boss_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='boss_outline',
    )
    return sk

part.extrude(boss_profile, depth=5.0 * mm, name='LibBoss')
"""


class TestLibraryInsertVolume:
    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for the B-rep')

    def test_insert_increases_volume(self, tmp_path):
        part = _host()
        before = _volume_mm3(part)
        assert before == pytest.approx(1000.0, rel=1e-6)
        lib = tmp_path / 'boss.kenforma'
        lib.write_text(_library_source(), encoding='utf-8')
        part.insert_library_feature(lib, at='Pad.top')
        after = _volume_mm3(part)
        assert after == pytest.approx(before + 125.0, rel=1e-5)
        assert after > before
