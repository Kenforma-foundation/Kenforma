"""Tests for kenforma.sae_port and Part.sae_port."""

import pytest

from kenforma.sae_port import sae_port_spec, SAEPortSpec
from kenforma.thread import thread_spec
from kenforma.units import UnitSystem, inch
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry


# ── Spec parsing ──────────────────────────────────────────────────────────────

class TestSAEPortSpecParsing:

    def test_full_form(self):
        s = sae_port_spec('SAE-08')
        assert s.name == 'SAE-08'
        assert s.dash == 8

    def test_dash_only(self):
        s = sae_port_spec('-08')
        assert s.dash == 8

    def test_no_leading_zeros(self):
        s = sae_port_spec('-8')
        assert s.dash == 8

    def test_integer(self):
        s = sae_port_spec(8)
        assert s.dash == 8

    def test_lowercase(self):
        s = sae_port_spec('sae-04')
        assert s.dash == 4

    def test_unknown_size_raises(self):
        with pytest.raises(ValueError, match='not in v1'):
            sae_port_spec('SAE-99')

    def test_garbage_raises(self):
        with pytest.raises(ValueError, match='Cannot parse'):
            sae_port_spec('not a port')


class TestSAEPortDimensions:
    """Verify computed dimensions against EPCO/Parker reference chart."""

    def test_sae04_dimensions(self):
        # EPCO chart row C: 7/16-20 UNF-2B, D=0.172, J=0.454, K=0.093,
        # O=0.563, P=0.547, Z=12
        s = sae_port_spec('SAE-04')
        assert s.thread_spec       == '7/16-20 UNF'
        assert s.tap_drill_dia     == pytest.approx(0.172, abs=1e-9)
        assert s.thread_depth      == pytest.approx(0.454, abs=1e-9)
        assert s.counterbore_depth == pytest.approx(0.093, abs=1e-9)
        assert s.counterbore_dia   == pytest.approx(0.563, abs=1e-9)
        assert s.bore_depth        == pytest.approx(0.547, abs=1e-9)
        assert s.chamfer_angle_deg == 12.0

    def test_sae08_dimensions(self):
        s = sae_port_spec('SAE-08')
        assert s.thread_spec       == '3/4-16 UNF'
        assert s.tap_drill_dia     == pytest.approx(0.391, abs=1e-9)
        assert s.counterbore_dia   == pytest.approx(0.875, abs=1e-9)
        assert s.bore_depth        == pytest.approx(0.688, abs=1e-9)

    def test_sae12_uses_uns_thread(self):
        # SAE-12 uses 1-1/16-12 UN (UNS — uniform national special)
        s = sae_port_spec('SAE-12')
        assert s.thread_spec == '1-1/16-12 UN'

    def test_sae32_largest(self):
        # SAE-32 — largest port size, 2" tube OD
        s = sae_port_spec('SAE-32')
        assert s.thread_spec == '2-1/2-12 UN'
        assert s.nominal_tube_od == 2.0

    def test_metric_conversions(self):
        # SAE-08: 0.875" counterbore = 22.225 mm
        s = sae_port_spec('SAE-08')
        assert s.counterbore_mm == pytest.approx(22.225, abs=0.001)
        assert s.bore_depth_mm == pytest.approx(17.475, abs=0.01)


class TestThreadCompatibility:
    """All SAE port thread strings must parse with kenforma.thread."""

    def test_all_sae_threads_parse(self):
        for dash in [2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 20, 24, 32]:
            p = sae_port_spec(dash)
            t = thread_spec(p.thread_spec)
            # Major dia from thread_spec should match the standard for the
            # nominal thread size implied by the SAE port.
            # For SAE-08 (3/4-16), major should be 0.75
            # For SAE-12 (1-1/16-12), major should be 1.0625
            # For SAE-32 (2-1/2-12), major should be 2.5
            assert t.major_dia > 0


# ── Part.sae_port ────────────────────────────────────────────────────────────

def _make_part():
    units = UnitSystem('inch', 'degree')
    return Part(name='t', units=units, material=Material.aluminum(),
                registry=ColorRegistry())


class TestPartSAEPort:

    def test_basic_port_builds(self):
        p = _make_part()
        @p.sketch(p.XY_plane)
        def base(sk):
            sk.polyline([(0*inch, 0*inch), (2*inch, 0*inch),
                         (2*inch, 2*inch), (0*inch, 2*inch)])
            return sk
        p.extrude(base, depth=1.0*inch, name='Block')
        top = p.offset_plane(p.XY_plane, offset=1.0*inch)
        bore = p.sae_port(plane=top, center=(1.0*inch, 1.0*inch), spec='SAE-08')
        assert bore.kind == 'cut_extrude'
        assert bore.params['port_spec'] == 'SAE-08'
        assert bore.params['port_role'] == 'bore'

    def test_counterbore_registered_separately(self):
        p = _make_part()
        @p.sketch(p.XY_plane)
        def base(sk):
            sk.polyline([(0*inch, 0*inch), (2*inch, 0*inch),
                         (2*inch, 2*inch), (0*inch, 2*inch)])
            return sk
        p.extrude(base, depth=1.0*inch, name='Block')
        p.sae_port(plane=p.offset_plane(p.XY_plane, offset=1.0*inch),
                   center=(1.0*inch, 1.0*inch), spec='SAE-08', name='Port1')
        # Should have a counterbore feature
        cb = next((f for f in p._features
                   if f.params.get('port_role') == 'counterbore'), None)
        assert cb is not None
        # And a separate bore feature
        bore = next((f for f in p._features
                     if f.params.get('port_role') == 'bore'), None)
        assert bore is not None

    def test_metadata_in_si(self):
        p = _make_part()
        bore = p.sae_port(plane=p.XY_plane, spec='SAE-08')
        # Counterbore dia 0.875" = 0.022225 m
        assert bore.params['port_counterbore_dia_si'] == pytest.approx(0.022225, abs=1e-6)
        # Tap drill 0.391" = 0.009931 m
        assert bore.params['port_tap_drill_si'] == pytest.approx(0.009931, abs=1e-6)

    def test_thread_metadata_attached(self):
        p = _make_part()
        bore = p.sae_port(plane=p.XY_plane, spec='SAE-08')
        # Should have thread metadata
        assert bore.params['thread_spec'] == '3/4-16'
        assert bore.params['thread_standard'] == 'UN'

    def test_int_spec_works(self):
        p = _make_part()
        bore = p.sae_port(plane=p.XY_plane, spec=8)
        assert bore.params['port_spec'] == 'SAE-08'

    def test_metric_units_consistent(self):
        # SAE port metadata should always be in SI metres
        p_in = _make_part()  # inch
        b_in = p_in.sae_port(plane=p_in.XY_plane, spec='SAE-08')
        units = UnitSystem('mm', 'degree')
        p_mm = Part(name='t', units=units, material=Material.aluminum(),
                    registry=ColorRegistry())
        b_mm = p_mm.sae_port(plane=p_mm.XY_plane, spec='SAE-08')
        for k in ('port_counterbore_dia_si', 'port_bore_depth_si',
                  'port_tap_drill_si', 'thread_major_si'):
            assert b_in.params[k] == pytest.approx(b_mm.params[k], abs=1e-6)
