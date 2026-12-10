"""Tests for kenforma.oring spec database and Part.oring_groove."""

import math

import pytest

from kenforma.oring import (
    oring_spec, oring_groove_spec, ORingSpec, GrooveSpec, _GROOVE_TABLE
)
from kenforma.units import UnitSystem, mm, inch
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry


# ── Spec parsing ──────────────────────────────────────────────────────────────

class TestORingSpecParsing:

    def test_full_form(self):
        s = oring_spec('AS568-214')
        assert s.name == 'AS568-214'
        assert s.cs  == pytest.approx(0.139, abs=1e-9)
        assert s.id  == pytest.approx(0.984, abs=1e-9)

    def test_dash_only(self):
        s = oring_spec('-214')
        assert s.cs == pytest.approx(0.139, abs=1e-9)

    def test_number_only(self):
        s = oring_spec('214')
        assert s.cs == pytest.approx(0.139, abs=1e-9)

    def test_with_spaces(self):
        s = oring_spec('  AS 568 - 214  ')
        assert s.name == 'AS568-214'

    def test_lowercase(self):
        s = oring_spec('as568-214')
        assert s.name == 'AS568-214'

    def test_unknown_size_raises(self):
        with pytest.raises(ValueError, match='not in v1 table'):
            oring_spec('999')

    def test_garbage_raises(self):
        with pytest.raises(ValueError, match='Cannot parse'):
            oring_spec('not a spec')


class TestORingDimensions:
    """Verify computed dimensions against published reference values."""

    def test_214_dimensions(self):
        # Reference: AS568-214 has CS=0.139, ID=0.984, OD=1.262
        s = oring_spec('AS568-214')
        assert s.cs == pytest.approx(0.139, abs=1e-9)
        assert s.id == pytest.approx(0.984, abs=1e-9)
        assert s.od == pytest.approx(1.262, abs=1e-3)

    def test_010_small_size(self):
        # Reference: AS568-010 has CS=0.070, ID=0.239
        s = oring_spec('AS568-010')
        assert s.cs == pytest.approx(0.070, abs=1e-9)
        assert s.id == pytest.approx(0.239, abs=1e-9)
        assert s.series == '0xx'

    def test_325_three_series(self):
        # Reference: AS568-325 has CS=0.210, ID=1.475
        s = oring_spec('325')
        assert s.cs == pytest.approx(0.210, abs=1e-9)
        assert s.id == pytest.approx(1.475, abs=1e-9)
        assert s.series == '3xx'

    def test_440_four_series(self):
        # Reference: AS568-440 has CS=0.275, ID=6.725
        s = oring_spec('440')
        assert s.cs == pytest.approx(0.275, abs=1e-9)
        assert s.id == pytest.approx(6.725, abs=1e-9)
        assert s.series == '4xx'

    def test_metric_conversion(self):
        # 0.984 in = 24.99 mm (per Trelleborg AS568 chart)
        s = oring_spec('AS568-214')
        assert s.id_mm == pytest.approx(24.99, abs=0.01)
        # 0.139 in = 3.53 mm
        assert s.cs_mm == pytest.approx(3.53, abs=0.01)


# ── Groove spec ──────────────────────────────────────────────────────────────

class TestGrooveSpec:

    def test_face_seal_214_matches_parker(self):
        # Parker handbook face seal table for 201-284 series:
        #   gland depth 0.101-0.107  (midpoint 0.104)
        #   groove width 0.177-0.187 (midpoint 0.182)
        g = oring_groove_spec('AS568-214', 'static_axial')
        assert g.gland_depth == pytest.approx(0.104, abs=0.005)
        assert g.groove_width == pytest.approx(0.182, abs=0.005)
        # Groove width must be wider than CS (room for o-ring deformation)
        assert g.groove_width > g.cs

    def test_face_depth_less_than_cs(self):
        # Face seal must squeeze the o-ring → depth < CS
        g = oring_groove_spec('AS568-214', 'static_axial')
        assert g.gland_depth < g.cs

    def test_radial_seal_214(self):
        # Parker ORD 5700 Design Chart 4-2 p. 4-9, 201-284:
        #   gland depth 0.111-0.113  (midpoint 0.112)
        g = oring_groove_spec('AS568-214', 'static_radial')
        assert g.gland_depth == pytest.approx(0.112, abs=0.005)

    def test_invalid_seal_type(self):
        with pytest.raises(ValueError, match='static_axial'):
            oring_groove_spec('AS568-214', 'dynamic')

    def test_face_seal_all_series(self):
        # All five series should produce valid grooves
        for size in ['010', '120', '214', '325', '440']:
            g = oring_groove_spec(size, 'static_axial')
            assert 0 < g.gland_depth < g.cs
            assert g.groove_width > g.cs


# Independent Parker ORD 5700 chart pins. Transcribed here from Design
# Chart 4-2 (p. 4-9, industrial static radial, no-Parbak G) and Design
# Chart 4-3 (p. 4-18, face seal, Liquids G). Do NOT import these from
# kenforma.oring — a production typo must not pin itself.
#
# Each value is (depth_min, depth_max), (width_min, width_max) in inches.
_CHART_4_2_STATIC_RADIAL = {
    '0xx': ((0.050, 0.052), (0.093, 0.098)),
    '1xx': ((0.081, 0.083), (0.140, 0.145)),
    '2xx': ((0.111, 0.113), (0.187, 0.192)),
    '3xx': ((0.170, 0.173), (0.281, 0.286)),
    '4xx': ((0.226, 0.229), (0.375, 0.380)),
}
_CHART_4_3_FACE_LIQUIDS = {
    '0xx': ((0.050, 0.054), (0.101, 0.107)),
    '1xx': ((0.074, 0.080), (0.136, 0.142)),
    '2xx': ((0.101, 0.107), (0.177, 0.187)),
    '3xx': ((0.152, 0.162), (0.270, 0.290)),
    '4xx': ((0.201, 0.211), (0.342, 0.362)),
}
# One dash number per AS568 series. Literals, not produced from the table.
_SERIES_DASH = {
    '0xx': '010',
    '1xx': '120',
    '2xx': '214',
    '3xx': '325',
    '4xx': '440',
}
# Literal pin of every _GROOVE_TABLE row. Depth, width, squeeze_pct, and
# the other 9 edge_radius cells match main f5ec3cf0 (#3911). 4xx radial
# edge_radius is Chart 4-2 max 0.035 (Andrew 2026-11-11). squeeze_pct is
# 100 * (CS − L) / CS to one decimal. Do not import these tuples from
# kenforma.oring — a production typo must not pin itself. Dash '110' is
# the 1xx CS pin named in the Decision 5 literals (same CS as '120').
_GROOVE_ROW_PINS = (
    # dash, seal_type, cs, gland_depth, groove_width, edge_radius, squeeze_pct
    ('010', 'static_axial',  0.070, 0.052,  0.104,  0.010, 25.7),
    ('010', 'static_radial', 0.070, 0.051,  0.094,  0.010, 27.1),
    ('110', 'static_axial',  0.103, 0.077,  0.139,  0.010, 25.2),
    ('110', 'static_radial', 0.103, 0.082,  0.1425, 0.015, 20.4),
    ('214', 'static_axial',  0.139, 0.104,  0.182,  0.018, 25.2),
    ('214', 'static_radial', 0.139, 0.112,  0.1895, 0.020, 19.4),
    ('325', 'static_axial',  0.210, 0.157,  0.280,  0.028, 25.2),
    ('325', 'static_radial', 0.210, 0.172,  0.2835, 0.030, 18.1),
    ('440', 'static_axial',  0.275, 0.207,  0.352,  0.030, 24.7),
    ('440', 'static_radial', 0.275, 0.2275, 0.3775, 0.035, 17.3),
)
# Parker ORD 5700 §3.7 p. 3-9: gland fill 60% to 85%, optimum 75%;
# "at least a 10% void" is the essential floor (90% fill). The tests
# use the 85% recommended-range ceiling as the fill limit.
_PARKER_GLAND_FILL_LIMIT = 0.85


def _gland_fill(g):
    oring_area = math.pi * (g.cs / 2.0) ** 2
    gland_area = g.gland_depth * g.groove_width
    return oring_area / gland_area


class TestParkerGlandTablePins:
    """Literal Chart 4-2 / 4-3 pins per CS series (Kenforma Decision 5)."""

    @pytest.mark.parametrize('series', ['0xx', '1xx', '2xx', '3xx', '4xx'])
    def test_static_radial_depth_and_width_in_chart_4_2(self, series):
        g = oring_groove_spec(_SERIES_DASH[series], 'static_radial')
        (d_lo, d_hi), (w_lo, w_hi) = _CHART_4_2_STATIC_RADIAL[series]
        assert d_lo <= g.gland_depth <= d_hi
        assert w_lo <= g.groove_width <= w_hi
        assert _gland_fill(g) < _PARKER_GLAND_FILL_LIMIT

    @pytest.mark.parametrize('series', ['0xx', '1xx', '2xx', '3xx', '4xx'])
    def test_face_depth_and_width_in_chart_4_3(self, series):
        g = oring_groove_spec(_SERIES_DASH[series], 'static_axial')
        (d_lo, d_hi), (w_lo, w_hi) = _CHART_4_3_FACE_LIQUIDS[series]
        assert d_lo <= g.gland_depth <= d_hi
        assert w_lo <= g.groove_width <= w_hi
        assert _gland_fill(g) < _PARKER_GLAND_FILL_LIMIT

    def test_as568_214_static_radial_is_chart_4_2_2xx_not_shifted_row(self):
        # Regression: shipped G was 0.140 in (Chart 4-2 1xx no-Parbak min).
        # Chart 4-2 201-284 no-Parbak G is 0.187-0.192; old fill was 96.8%.
        g = oring_groove_spec('AS568-214', 'static_radial')
        assert g.cs == pytest.approx(0.139, abs=1e-12)
        assert 0.187 <= g.groove_width <= 0.192
        assert g.groove_width == pytest.approx(0.1895, abs=1e-12)
        assert 0.111 <= g.gland_depth <= 0.113
        assert g.gland_depth == pytest.approx(0.112, abs=1e-12)
        fill = _gland_fill(g)
        assert fill < _PARKER_GLAND_FILL_LIMIT
        assert fill == pytest.approx(
            math.pi * (0.139 / 2.0) ** 2 / (0.112 * 0.1895), abs=1e-12,
        )

    def test_squeeze_pct_table_wide_literals(self):
        # squeeze_pct = 100 * (CS − L) / CS, one decimal. Every
        # _GROOVE_TABLE cell must match that formula; oring_groove_spec
        # must return the Decision 5 literals in _GROOVE_ROW_PINS.
        n_rows = 0
        for cs, by_type in _GROOVE_TABLE.items():
            for seal_type, (gland_depth, _w, _r, squeeze_pct) in by_type.items():
                n_rows += 1
                assert squeeze_pct == round(100.0 * (cs - gland_depth) / cs, 1)
        assert n_rows == len(_GROOVE_ROW_PINS)

        for dash, seal_type, cs, depth, width, edge_r, squeeze in _GROOVE_ROW_PINS:
            g = oring_groove_spec(dash, seal_type)
            assert g.cs == cs
            assert g.gland_depth == depth
            assert g.groove_width == width
            assert g.edge_radius == edge_r
            assert g.squeeze_pct == squeeze

        p_rad = _make_part()
        n_rad = p_rad.oring_groove_radial(
            spec='214', seal_dia=1.0 * inch, z_center=0.5 * inch,
            gland_type='male',
        )
        p_face = _make_part()
        n_face = p_face.oring_groove(plane=p_face.XY_plane, spec='214')
        assert n_rad.params['groove_squeeze_pct'] == 19.4
        assert n_face.params['groove_squeeze_pct'] == 25.2

    def test_4xx_static_radial_edge_radius_is_chart_4_2_max(self):
        # Parker Chart 4-2 4xx corner R is 0.020-0.035; shipped 0.040
        # was out of range. Andrew 2026-11-11: pin Chart 4-2 max 0.035.
        g = oring_groove_spec('440', 'static_radial')
        assert g.edge_radius == 0.035
        p = _make_part()
        groove = p.oring_groove_radial(
            spec='440', seal_dia=8.0 * inch, z_center=0.5 * inch,
            gland_type='male',
        )
        assert groove.params['groove_edge_r_si'] == pytest.approx(
            0.035 * 0.0254, abs=1e-12,
        )


# ── Part.oring_groove ────────────────────────────────────────────────────────

def _make_part():
    units = UnitSystem('inch', 'degree')
    return Part(name='t', units=units, material=Material.steel(),
                registry=ColorRegistry())


class TestPartORingGroove:

    def test_basic_face_groove_builds(self):
        p = _make_part()
        @p.sketch(p.XY_plane)
        def disc(sk):
            sk.circle(sk.point(0*inch, 0*inch), 1.5*inch, name='outer')
            return sk
        p.extrude(disc, depth=0.5*inch, name='Disc')

        groove = p.oring_groove(
            plane = p.offset_plane(p.XY_plane, offset=0.5*inch),
            spec  = 'AS568-214',
        )
        # cut_revolve uses kind='revolve' with hollow=True (existing infra)
        assert groove.kind == 'revolve'
        assert groove.params.get('hollow') is True

    def test_metadata_recorded(self):
        p = _make_part()
        groove = p.oring_groove(
            plane = p.XY_plane,
            spec  = 'AS568-214',
        )
        assert groove.params['oring_spec'] == 'AS568-214'
        # Cross-section in SI metres: 0.139 in = 0.003531 m
        assert groove.params['oring_cs_si'] == pytest.approx(0.003531, abs=1e-6)
        # Groove depth recorded
        assert 0.002 < groove.params['groove_depth_si'] < 0.003

    def test_default_bore_dia_uses_oring_midline(self):
        # Default bore_dia = ID + CS (midline). For -214 that's 0.984 + 0.139 = 1.123"
        p = _make_part()
        groove = p.oring_groove(plane=p.XY_plane, spec='AS568-214')
        # Stored as SI metres: 1.123 in = 0.02852 m
        assert groove.params['groove_bore_dia_si'] == pytest.approx(0.02852, abs=1e-4)

    def test_explicit_bore_dia(self):
        p = _make_part()
        # User wants groove at a specific diameter (e.g. 2.5 in to fit a port)
        groove = p.oring_groove(
            plane    = p.XY_plane,
            spec     = 'AS568-214',
            bore_dia = 2.5 * inch,
        )
        # 2.5 in = 0.0635 m
        assert groove.params['groove_bore_dia_si'] == pytest.approx(0.0635, abs=1e-4)

    def test_bore_dia_too_small_raises(self):
        # Default for -325 (CS=0.210, ID=1.475) is bore_dia ~1.685.
        # Override with 0.05 (smaller than groove width).
        p = _make_part()
        with pytest.raises(ValueError, match='extend through the part axis'):
            p.oring_groove(
                plane    = p.XY_plane,
                spec     = 'AS568-325',
                bore_dia = 0.05 * inch,
            )

    def test_offcenter_raises(self):
        p = _make_part()
        with pytest.raises(NotImplementedError, match='only supports.*at the part axis'):
            p.oring_groove(
                plane  = p.XY_plane,
                center = (0.5*inch, 0.0*inch),
                spec   = 'AS568-214',
            )

    def test_radial_seal_warns(self):
        p = _make_part()
        with pytest.warns(UserWarning, match='static_radial'):
            p.oring_groove(plane=p.XY_plane, spec='AS568-214',
                           seal_type='static_radial')

    def test_metric_units(self):
        # In a metric system, depth=15mm should produce same SI as 0.591" inch system
        units = UnitSystem('mm', 'degree')
        p = Part(name='t', units=units, material=Material.steel(),
                 registry=ColorRegistry())
        @p.sketch(p.XY_plane)
        def disc(sk):
            sk.circle(sk.point(0*mm, 0*mm), 40.0*mm, name='o')
            return sk
        p.extrude(disc, depth=10.0*mm, name='Disc')
        # Groove for -214 should still reference the 0.139" CS regardless
        groove = p.oring_groove(
            plane = p.offset_plane(p.XY_plane, offset=10.0*mm),
            spec  = 'AS568-214',
        )
        # Cross-section should be in SI metres (same regardless of file units)
        assert groove.params['oring_cs_si'] == pytest.approx(0.003531, abs=1e-6)


class TestPartORingGrooveRadial:

    def test_male_gland_basic(self):
        p = _make_part()
        groove = p.oring_groove_radial(
            spec       = 'AS568-214',
            seal_dia   = 1.0 * inch,
            z_center   = 0.5 * inch,
            gland_type = 'male',
        )
        # Stored as 'revolve' kind with hollow=True (existing infra)
        assert groove.kind == 'revolve'
        assert groove.params.get('hollow') is True
        assert groove.params['groove_gland_type'] == 'male'
        assert groove.params['oring_seal_type'] == 'static_radial_male'

    def test_male_gland_dimensions(self):
        # For -214 male gland: shaft_dia=1.0, gland_depth=0.112,
        # groove_width=0.1895 (Chart 4-2 midpoint of 0.187-0.192).
        #   r: 0.388 to 0.500
        #   z: z_center ± 0.09475 → 0.40525 to 0.59475
        p = _make_part()
        p.oring_groove_radial(
            spec='AS568-214', seal_dia=1.0*inch, z_center=0.5*inch,
            gland_type='male',
        )
        # Find the sketch and verify
        sk_feat = next(f for f in p._features if f.kind == 'sketch'
                       and 'RadGroove' in f.name)
        pl = list(sk_feat.params.get('sketch')._polylines.values())[0]
        pts = [(p[0]/0.0254, p[1]/0.0254) for p in pl.points_si]   # to inches
        rs = [pt[0] for pt in pts]
        zs = [pt[1] for pt in pts]
        assert min(rs) == pytest.approx(0.388, abs=0.005)
        assert max(rs) == pytest.approx(0.500, abs=0.005)
        assert min(zs) == pytest.approx(0.40525, abs=1e-9)
        assert max(zs) == pytest.approx(0.59475, abs=1e-9)

    def test_female_gland_dimensions(self):
        # For -214 female gland: bore_dia=1.5, gland_depth=0.112.
        # Groove cuts OUTWARD: r 0.75 to 0.862, z=0.4±0.09475
        p = _make_part()
        p.oring_groove_radial(
            spec='AS568-214', seal_dia=1.5*inch, z_center=0.4*inch,
            gland_type='female',
        )
        sk_feat = next(f for f in p._features if f.kind == 'sketch'
                       and 'RadGroove' in f.name)
        pl = list(sk_feat.params.get('sketch')._polylines.values())[0]
        pts = [(p[0]/0.0254, p[1]/0.0254) for p in pl.points_si]
        rs = [pt[0] for pt in pts]
        # Inner = bore radius 0.75, outer = 0.75 + 0.112 = 0.862
        assert min(rs) == pytest.approx(0.750, abs=0.005)
        assert max(rs) == pytest.approx(0.862, abs=0.005)

    def test_male_gland_too_small_shaft_raises(self):
        # Shaft 0.1" with -325 (gland_depth=0.157) would have negative root
        p = _make_part()
        with pytest.raises(ValueError, match='through the shaft axis'):
            p.oring_groove_radial(
                spec='AS568-325', seal_dia=0.1*inch, z_center=0.5*inch,
                gland_type='male',
            )

    def test_invalid_gland_type(self):
        p = _make_part()
        with pytest.raises(ValueError, match="must be 'male' or 'female'"):
            p.oring_groove_radial(
                spec='AS568-214', seal_dia=1.0, z_center=0.5,
                gland_type='intersex',
            )

    def test_requires_seal_dia(self):
        p = _make_part()
        with pytest.raises(ValueError, match='requires seal_dia'):
            p.oring_groove_radial(spec='AS568-214', z_center=0.5)

    def test_requires_z_center(self):
        p = _make_part()
        with pytest.raises(ValueError, match='requires z_center'):
            p.oring_groove_radial(spec='AS568-214', seal_dia=1.0)

    def test_metadata_si_units(self):
        # SI metadata should be unit-system-independent
        p_in = _make_part()  # inches
        g_in = p_in.oring_groove_radial(spec='AS568-214', seal_dia=1.0*inch,
                                         z_center=0.5*inch)
        # Same dimensions in mm:
        units = UnitSystem('mm', 'degree')
        p_mm = Part(name='t', units=units, material=Material.steel(),
                    registry=ColorRegistry())
        g_mm = p_mm.oring_groove_radial(spec='AS568-214', seal_dia=25.4*mm,
                                         z_center=12.7*mm)
        # Should produce identical SI values
        for k in ('oring_cs_si', 'groove_seal_dia_si', 'groove_z_center_si'):
            assert g_in.params[k] == pytest.approx(g_mm.params[k], abs=1e-6)
