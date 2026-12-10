"""Class 150/300 RF flanges match ASME B16.5 overall length (l39_565).

kenforma/flange.py stores Class 150/300 tf and Y in the pre-2003 B16.5
convention, which includes the 0.06 in (1/16 in) raised face.
B16.5-2003 and later (B16.5-2020 Table 8C) tabulate tf and Y without the
raised face and add the RF on top, so overall length = Y(2020) + RF =
stored Y (NPS 4 Class 150: 1.25 + 0.06 = 1.31). Part.flange used to stack
the raised face on top of the stored Y, so an RF flange came out 1/16 in
long. Andrew ruling 18:34 CT Nov 28 (as relayed by Lead 2): make Class
150/300 RF flanges match B16.5.

Literals below are the stored pre-2003 values from the slip-on charts
cited in kenforma/flange.py (tf, Y, O, G, chart hole), not imported from
it.
"""
import math

import pytest

from kenforma.color import ColorRegistry
from kenforma.constants import BOUNDARY_EPS_SI
from kenforma.part import Material, Part
from kenforma.units import UnitSystem

IN = 0.0254

# (class, nps): (tf, Y) in inches, pre-2003 B16.5 convention (both include
# the 0.06 in RF). B16.5-2020 values are each 0.06 lower, to rounding.
_TF_Y = {
    (150, '1/2'): (0.44, 0.62),
    (150, '4'): (0.94, 1.31),
    (300, '4'): (1.25, 1.88),
    (300, '24'): (2.75, 4.19),
}


def _flange(nps, cls, face='RF'):
    p = Part(name='f', units=UnitSystem('inch', 'degree'),
             material=Material.steel(), registry=ColorRegistry())
    p.flange(nps=nps, pressure_class=cls, face_type=face)
    return p


class TestRfOverallLength:

    @pytest.mark.parametrize('cls,nps', sorted(_TF_Y))
    def test_rf_total_length_is_y2020_plus_rf(self, cls, nps):
        tf, y = _TF_Y[(cls, nps)]
        lo, hi = _flange(nps, cls).bbox_si()
        assert (hi[2] - lo[2]) / IN == pytest.approx(y, abs=1e-6)

    @pytest.mark.parametrize('cls,nps', sorted(_TF_Y))
    def test_rf_gasket_face_at_tf_and_hub_back_at_tf_minus_y(self, cls, nps):
        tf, y = _TF_Y[(cls, nps)]
        lo, hi = _flange(nps, cls).bbox_si()
        assert hi[2] / IN == pytest.approx(tf, abs=1e-6)
        assert lo[2] / IN == pytest.approx(tf - y, abs=1e-6)

    def test_ff_unchanged_total_y(self):
        lo, hi = _flange('4', 150, 'FF').bbox_si()
        assert lo[2] / IN == pytest.approx(-0.37, abs=1e-6)
        assert hi[2] / IN == pytest.approx(0.94, abs=1e-6)

    def test_rtj_unchanged(self):
        # RTJ has no RF height here; its hub back stays at -(Y - tf).
        lo, hi = _flange('4', 150, 'RTJ').bbox_si()
        assert lo[2] / IN == pytest.approx(-0.37, abs=1e-6)
        assert (hi[2] - lo[2]) / IN == pytest.approx(1.56, abs=1e-6)

    @pytest.mark.parametrize('cls,nps', [(150, '4'), (300, '4')])
    def test_bore_exits_hub_back_by_boundary_eps(self, cls, nps):
        """F1_bore zmin is BOUNDARY_EPS_SI below F1 (hub back) zmin.

        A mutant that reverts bore_total_length to hub + face + eps (no
        -rf_h) overshoots by an extra RF height and fails this pin.
        Meter ambient so BOUNDARY_EPS_SI is added in SI, matching bbox_si.
        """
        p = Part(name='f', units=UnitSystem('meter', 'degree'),
                 material=Material.steel(), registry=ColorRegistry())
        p.flange(nps=nps, pressure_class=cls, face_type='RF', name='F1')
        f1_lo, _ = p.feature_bbox_si(
            p.get_feature('F1'), include_subtractive=True)
        bore_lo, _ = p.feature_bbox_si(
            p.get_feature('F1_bore'), include_subtractive=True)
        assert f1_lo[2] - bore_lo[2] == pytest.approx(BOUNDARY_EPS_SI)


@pytest.mark.occ
class TestRfSolid:

    def test_rf_volume_is_ff_minus_outer_face_ring(self):
        """V(FF) - V(RF) is the 1/16 in ring outside the raised face.

        Both share the hub back plane and bore, so the only difference is
        the O-to-G annulus 1/16 in deep, less the 8 bolt-hole plugs in it
        (chart hole 0.75 in + 1/16 in default clearance). A bore that no
        longer reaches the hub back face, or a hub of another length,
        breaks the equality.
        """
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.geometry.measure import mass_properties
        o, g, rf, n, hole = 9.00, 6.19, 0.0625, 8, 0.75 + 0.0625
        ring = math.pi * ((o / 2) ** 2 - (g / 2) ** 2) * rf
        plugs = n * math.pi * (hole / 2) ** 2 * rf
        mm3_per_in3 = 25.4 ** 3
        v_rf = mass_properties(_flange('4', 150, 'RF')).volume / mm3_per_in3
        v_ff = mass_properties(_flange('4', 150, 'FF')).volume / mm3_per_in3
        assert v_ff - v_rf == pytest.approx(ring - plugs, abs=1e-3)
