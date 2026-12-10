"""Tests for kenforma.flange and Part.flange."""

import pytest

from kenforma.flange import flange_spec, FlangeSpec, _normalize_nps
from kenforma.units import UnitSystem
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry


# ── NPS parser ────────────────────────────────────────────────────────────────

class TestNPSParser:
    def test_integer(self):
        assert _normalize_nps(4) == '4'

    def test_string_integer(self):
        assert _normalize_nps('4') == '4'

    def test_with_quote(self):
        assert _normalize_nps('4"') == '4'

    def test_decimal_half(self):
        assert _normalize_nps(1.5) == '1-1/2'

    def test_fraction_with_dash(self):
        assert _normalize_nps('1-1/2') == '1-1/2'

    def test_fraction_with_space(self):
        assert _normalize_nps('1 1/2') == '1-1/2'

    def test_simple_fraction(self):
        assert _normalize_nps('1/2') == '1/2'

    def test_garbage_raises(self):
        with pytest.raises(ValueError):
            _normalize_nps('garbage')


# ── Spec lookup ───────────────────────────────────────────────────────────────

class TestFlangeSpecLookup:

    def test_nps4_class150_dimensions(self):
        # Reference: NPS 4, Class 150 RF
        # OD=9.00, thk=0.94, BC=7.50, n=8, chart hole=0.75, G=6.19
        f = flange_spec(4, 150)
        assert f.flange_od     == pytest.approx(9.0,    abs=1e-9)
        assert f.thickness     == pytest.approx(0.94,   abs=1e-9)
        assert f.bolt_circle   == pytest.approx(7.5,    abs=1e-9)
        assert f.n_bolts       == 8
        assert f.bolt_hole_dia == pytest.approx(0.75,   abs=1e-9)
        assert f.face_type     == 'RF'

    def test_nps8_class150(self):
        f = flange_spec(8, 150)
        assert f.flange_od     == 13.5
        assert f.bolt_circle   == 11.75
        assert f.n_bolts       == 8

    def test_nps8_class300_more_bolts_thicker(self):
        # Class 300 has more bolts and thicker disc than Class 150 at same NPS
        f150 = flange_spec(8, 150)
        f300 = flange_spec(8, 300)
        assert f300.thickness > f150.thickness
        assert f300.flange_od > f150.flange_od
        assert f300.n_bolts == 12   # vs 8 for Class 150

    def test_nps_2pt5_string_form(self):
        f = flange_spec('2-1/2', 150)
        assert f.nps_label == '2-1/2'

    def test_nps_decimal_form(self):
        f = flange_spec(1.5, 150)
        assert f.nps_label == '1-1/2'

    def test_class_150_rf_height(self):
        f = flange_spec(4, 150, 'RF')
        assert f.raised_face_height == pytest.approx(0.0625, abs=1e-9)

    def test_class_150_ff_no_raised_face(self):
        f = flange_spec(4, 150, 'FF')
        assert f.raised_face_height == 0.0

    def test_class_150_disc_thickness_excludes_rf(self):
        # Class 150/300 thickness INCLUDES RF height per spec
        f = flange_spec(4, 150, 'RF')
        assert f.disc_thickness == pytest.approx(f.thickness - 0.0625, abs=1e-9)

    def test_unknown_class_raises(self):
        with pytest.raises(ValueError, match='not in v1 table'):
            flange_spec(4, 999)

    def test_unknown_nps_raises(self):
        with pytest.raises(ValueError, match='not in v1 Class'):
            flange_spec(99, 150)

    def test_invalid_face_type_raises(self):
        with pytest.raises(ValueError, match='RF'):
            flange_spec(4, 150, 'invalid')

    def test_metric_conversions(self):
        # NPS 4, Class 150 OD = 9.0" = 228.6 mm
        f = flange_spec(4, 150)
        assert f.flange_od_mm == pytest.approx(228.6, abs=0.1)
        assert f.bolt_circle_mm == pytest.approx(190.5, abs=0.1)


# ── Part.flange ───────────────────────────────────────────────────────────────

def _make_part():
    units = UnitSystem('inch', 'degree')
    return Part(name='t', units=units, material=Material.steel(),
                registry=ColorRegistry())


class TestPartFlange:

    def test_basic_flange_builds(self):
        p = _make_part()
        body = p.flange(nps=4, pressure_class=150)
        assert body.kind == 'revolve'
        # Body, bore, bolt seed, bolt pattern features should all exist
        names = [f.name for f in p._features]
        assert any('bore' in n for n in names)
        assert any('bolt_seed' in n for n in names)
        assert any('bolt_pattern' in n for n in names)

    def test_metadata_attached(self):
        p = _make_part()
        body = p.flange(nps=8, pressure_class=300, face_type='RF', name='F1')
        assert body.params['flange_nps'] == '8'
        assert body.params['flange_class'] == 300
        assert body.params['flange_face_type'] == 'RF'
        assert body.params['flange_n_bolts'] == 12

    def test_metadata_si_units(self):
        # All metadata stored in SI metres
        p = _make_part()
        body = p.flange(nps=4, pressure_class=150)
        # NPS 4 OD = 9" = 0.2286 m
        assert body.params['flange_od_si'] == pytest.approx(0.2286, abs=1e-4)
        # Bolt circle = 7.5" = 0.1905 m
        assert body.params['flange_bolt_circle_si'] == pytest.approx(0.1905, abs=1e-4)

    def test_bolt_count_pattern(self):
        # Verify the n_bolts produces the right pattern count
        p = _make_part()
        p.flange(nps=8, pressure_class=300)  # n=12
        pat = next(f for f in p._features if f.kind == 'pattern_circular')
        assert pat.params.get('count') == 12

    def test_flat_face_no_raised_face(self):
        p = _make_part()
        body = p.flange(nps=4, pressure_class=150, face_type='FF')
        assert body.params['flange_face_type'] == 'FF'
        assert body.params['flange_rf_height_si'] == 0.0

    def test_metric_units_consistent(self):
        # Same flange, two unit systems → identical SI metadata
        p_in = _make_part()
        b_in = p_in.flange(nps=4, pressure_class=150)
        units = UnitSystem('mm', 'degree')
        p_mm = Part(name='t', units=units, material=Material.steel(),
                    registry=ColorRegistry())
        b_mm = p_mm.flange(nps=4, pressure_class=150)
        for k in ('flange_od_si', 'flange_bolt_circle_si',
                  'flange_thickness_si', 'flange_bore_si'):
            assert b_in.params[k] == pytest.approx(b_mm.params[k], abs=1e-6)

    def test_renders_with_correct_bbox(self):
        # Build and check the part.bbox_si matches the spec
        from kenforma.runner import KenformaRunner
        import tempfile
        import os
        with tempfile.NamedTemporaryFile(suffix='.kenforma', delete=False, mode='w') as f:
            f.write("""
from kenforma.units import UnitSystem
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry
units = UnitSystem('inch', 'degree')
part = Part(name='f', units=units, material=Material.steel(), registry=ColorRegistry())
part.flange(nps=4, pressure_class=150, face_type='RF')
""")
            path = f.name
        try:
            r = KenformaRunner(verbose=False).run(path)
            assert r.success
            lo, hi = r.part.bbox_si()
            # OD = 9" = 0.2286 m
            assert (hi[0] - lo[0]) == pytest.approx(0.2286, abs=1e-3)
            assert (hi[1] - lo[1]) == pytest.approx(0.2286, abs=1e-3)
        finally:
            os.unlink(path)


# Independent ASME B36.10 / B16.5 pipe OD (in). Not imported from
# kenforma.flange production tables.
_PIPE_OD_IN = {
    '1/2': 0.840, '3/4': 1.050, '1': 1.315, '1-1/4': 1.660,
    '1-1/2': 1.900, '2': 2.375, '2-1/2': 2.875, '3': 3.500,
    '3-1/2': 4.000, '4': 4.500, '5': 5.563, '6': 6.625,
    '8': 8.625, '10': 10.75, '12': 12.75, '14': 14.00,
    '16': 16.00, '18': 18.00, '20': 20.00, '24': 24.00,
}

_NPS_LABELS = tuple(_PIPE_OD_IN.keys())

# Independent slip-on B, X, Y pins (in) for a representative set covering
# both classes and small / medium / large NPS, including the reported
# NPS 4 Class 150 row. Literals are written from the Piping Designer and
# Texas Flange charts cited in kenforma/flange.py, not imported from
# production.
_SLIP_ON_BXY = {
    (150, '1/2'): (0.88, 1.19, 0.62),
    (150, '4'):   (4.57, 5.31, 1.31),
    (150, '8'):   (8.72, 9.69, 1.75),
    (150, '24'):  (24.25, 26.12, 3.25),
    (300, '1/2'): (0.88, 1.50, 0.88),
    (300, '2'):   (2.44, 3.31, 1.31),
    (300, '4'):   (4.57, 5.75, 1.88),
    (300, '8'):   (8.72, 10.25, 2.44),
    (300, '24'):  (24.25, 27.62, 4.19),
}

# Class 300 rows where both charts list hub X ≥ raised-face G (small
# NPS and NPS ≥ 14). Class 150 has X < G on every row; that is the
# invariant that catches the copy-from-G table bug.
_CLASS_300_HUB_GE_RF = frozenset({
    '1/2', '3/4', '1', '1-1/4', '14', '16', '18', '20', '24',
})


class TestSlipOnChartPins:
    """B16.5 slip-on B / X / Y and default cut-hole pins (Decision 5)."""

    def test_representative_b_x_y_literals(self):
        for (cls, nps), (bore, hub_x, hub_y) in _SLIP_ON_BXY.items():
            f = flange_spec(nps, cls)
            assert f.bore_dia == pytest.approx(bore, abs=1e-9)
            assert f.hub_dia == pytest.approx(hub_x, abs=1e-9)
            assert f.hub_length == pytest.approx(hub_y, abs=1e-9)

    def test_nps4_class150_reported_row(self):
        f = flange_spec(4, 150)
        assert f.bore_dia == pytest.approx(4.57, abs=1e-9)
        assert f.hub_dia == pytest.approx(5.31, abs=1e-9)
        assert f.hub_length == pytest.approx(1.31, abs=1e-9)
        assert f.bolt_hole_dia == pytest.approx(0.75, abs=1e-9)
        assert f.cut_bolt_hole_dia == pytest.approx(0.8125, abs=1e-9)

    def test_cut_hole_is_chart_plus_documented_clearance(self):
        # Part.flange documents default bolt_clearance = 1/16 in oversize.
        samples = (
            (150, '4', 0.75, 0.8125),
            (150, '1/2', 0.625, 0.6875),
            (300, '8', 1.000, 1.0625),
        )
        for cls, nps, chart, cut in samples:
            f = flange_spec(nps, cls)
            assert f.bolt_hole_dia == pytest.approx(chart, abs=1e-9)
            assert f.cut_bolt_hole_dia == pytest.approx(cut, abs=1e-9)
            assert f.cut_bolt_hole_dia == pytest.approx(
                f.bolt_hole_dia + 0.0625, abs=1e-9,
            )

    def test_bore_greater_than_pipe_od_every_row(self):
        for nps, pipe_od in _PIPE_OD_IN.items():
            for cls in (150, 300):
                f = flange_spec(nps, cls)
                assert f.bore_dia > pipe_od

    def test_hub_x_versus_raised_face_every_row(self):
        for nps in _NPS_LABELS:
            f150 = flange_spec(nps, 150)
            assert f150.hub_dia < f150.raised_face_dia
            f300 = flange_spec(nps, 300)
            if nps in _CLASS_300_HUB_GE_RF:
                assert f300.hub_dia >= f300.raised_face_dia
            else:
                assert f300.hub_dia < f300.raised_face_dia
