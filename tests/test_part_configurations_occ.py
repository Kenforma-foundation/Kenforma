"""Two configurations of one part produce different B-rep volumes.

Requires pythonocc-core. The plain-tier table, undo, and save/load
tests live in ``tests/test_part_configurations.py``.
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


def _block():
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='config_block',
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
    # Default cut is −Z from the sketch plane. XY would fire under the
    # pad and leave the cube intact (pr-tier 41170204774: 1000 mm³).
    top = part.offset_plane(part.XY_plane, offset=10.0 * mm)

    @part.sketch(top, name='hole_profile')
    def hole_profile(sk):
        o = sk.point(5.0 * mm, 5.0 * mm, name='O')
        sk.circle(o, radius=2.0 * mm, name='C')
        return sk

    part.cut_extrude(hole_profile, depth=11.0 * mm, name='Hole')
    return part


class TestBrepHonoursTheActiveConfiguration:
    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for the B-rep')

    def test_two_configs_have_different_volumes(self):
        part = _block()
        full = _volume_mm3(part)
        # 10 mm cube minus a 4 mm-diameter through hole.
        hole = 3.141592653589793 * (2.0 ** 2) * 10.0
        assert full == pytest.approx(1000.0 - hole, rel=1e-6)

        part.add_configuration('Thin')
        part.configure(
            'Thin',
            overrides={'Pad': {'depth': 4.0 * mm}},
            suppress=['Hole'],
        )
        part.set_active_configuration('Thin')
        thin = _volume_mm3(part)
        assert thin == pytest.approx(10.0 * 10.0 * 4.0, rel=1e-6)
        assert thin != pytest.approx(full, rel=1e-6)

        part.set_active_configuration('Default')
        assert _volume_mm3(part) == pytest.approx(full, rel=1e-6)

    def test_volume_rebuild_is_deterministic(self):
        part = _block()
        part.add_configuration('Thin')
        part.set_override('Thin', 'Pad', 'depth', 4.0 * mm)
        part.set_configuration_suppressed('Thin', 'Hole', True)
        seen = []
        for _ in range(3):
            part.set_active_configuration('Thin')
            seen.append(_volume_mm3(part))
            part.set_active_configuration('Default')
            seen.append(_volume_mm3(part))
        thin = seen[0]
        full = seen[1]
        assert thin == pytest.approx(400.0, rel=1e-6)
        assert full != pytest.approx(thin, rel=1e-6)
        assert seen[::2] == [pytest.approx(thin)] * 3
        assert seen[1::2] == [pytest.approx(full)] * 3

    def test_apply_configuration_table_rebuilds_thin_volume(self):
        part = _block()
        hole = 3.141592653589793 * (2.0 ** 2) * 10.0
        part.apply_configuration_table({
            'active': 'Thin',
            'rows': [
                {'name': 'Default'},
                {
                    'name': 'Thin',
                    'params': {'Pad': {'depth': 4.0 * mm}},
                    'suppress': ['Hole'],
                },
            ],
        })
        assert _volume_mm3(part) == pytest.approx(400.0, rel=1e-6)
        part.set_active_configuration('Default')
        assert _volume_mm3(part) == pytest.approx(1000.0 - hole, rel=1e-6)

    def test_apply_design_table_rebuilds_thin_volume(self):
        part = _block()
        hole = 3.141592653589793 * (2.0 ** 2) * 10.0
        part.design_table([
            ['$CONFIGURATION', 'Pad.depth', '$STATE@Hole'],
            ['Default', 10.0 * mm, 'U'],
            ['Thin', 4.0 * mm, 'S'],
        ], active='Thin')
        assert _volume_mm3(part) == pytest.approx(400.0, rel=1e-6)
        part.set_active_configuration('Default')
        assert _volume_mm3(part) == pytest.approx(1000.0 - hole, rel=1e-6)
