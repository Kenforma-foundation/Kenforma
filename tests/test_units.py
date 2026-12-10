"""
tests/test_units.py
===================
Tests for the Kenforma unit system.

Run with:
    pytest tests/test_units.py -v
"""

import math
import pytest
import pint

from kenforma.units import (
    UnitSystem, fixed, free, dimensionless,
    execute_kenforma_source,
    mm, cm, meter, inch, ft, yard,
    degree, radian, kg, g, lbm,
    N, kN, lbf, Pa, kPa, MPa, GPa, psi, bar,
    kelvin, celsius, fahrenheit, Q_,
)


# ── UnitSystem ────────────────────────────────────────────────────────────────

class TestUnitSystem:

    def test_default_units(self):
        """Default UnitSystem uses SI base units."""
        u = UnitSystem()
        assert u.length   == meter
        assert u.angle    == degree  # degrees default, not radians
        assert u.mass     == kg
        assert u.force    == N
        assert u.pressure == Pa

    def test_inch_system(self):
        u = UnitSystem(length=inch, angle=degree, mass=lbm,
                       force=lbf, pressure=psi)
        assert u.length   == inch
        assert u.angle    == degree
        assert u.force    == lbf
        assert u.pressure == psi

    def test_wrap_float(self):
        """Bare float wraps with ambient length unit."""
        u = UnitSystem(length=inch)
        qty = u.wrap_float(6.0)
        assert qty.magnitude == pytest.approx(6.0)
        assert qty.units == inch

    def test_wrap_float_mm(self):
        u = UnitSystem(length=mm)
        qty = u.wrap_float(25.0)
        assert qty.magnitude == pytest.approx(25.0)
        assert qty.units == mm

    def test_to_si_length(self):
        """Converts inch quantity to meters."""
        u   = UnitSystem(length=inch)
        qty = Q_(1.0, inch)
        si  = u.to_si(qty)
        assert si.magnitude == pytest.approx(0.0254, rel=1e-6)
        assert str(si.units) in ('meter', 'meters', 'm')

    def test_to_si_angle(self):
        """Converts degrees to radians."""
        u   = UnitSystem(angle=degree)
        qty = Q_(180.0, degree)
        si  = u.to_si(qty)
        assert si.magnitude == pytest.approx(math.pi, rel=1e-6)

    def test_to_si_force(self):
        """Converts lbf to Newtons."""
        u   = UnitSystem(force=lbf)
        qty = Q_(1.0, lbf)
        si  = u.to_si(qty)
        assert si.magnitude == pytest.approx(4.44822, rel=1e-4)

    def test_to_si_pressure(self):
        """Converts psi to Pa."""
        u   = UnitSystem(pressure=psi)
        qty = Q_(1.0, psi)
        si  = u.to_si(qty)
        assert si.magnitude == pytest.approx(6894.76, rel=1e-4)

    def test_display_round_trip(self):
        """SI value converts back to ambient for display."""
        u     = UnitSystem(length=inch)
        orig  = Q_(6.0, inch)
        si    = u.to_si(orig)
        back  = u.display(si)
        assert back.magnitude == pytest.approx(6.0, rel=1e-6)

    def test_repr(self):
        u = UnitSystem(length=inch)
        assert 'UnitSystem' in repr(u)
        # pint abbreviates inch as 'in'
        assert 'in' in repr(u)


# ── Fixed Parameters ──────────────────────────────────────────────────────────

class TestFixedParameter:

    def test_basic(self):
        R = fixed(25.0 * mm)
        assert R.value.magnitude == pytest.approx(25.0)
        assert R.value.units == mm

    def test_si_value(self):
        """si_value returns scalar in SI base units."""
        R = fixed(25.0 * mm)
        assert R.si_value == pytest.approx(0.025, rel=1e-6)

    def test_si_value_inch(self):
        R = fixed(1.0 * inch)
        assert R.si_value == pytest.approx(0.0254, rel=1e-6)

    def test_dimensionless_fixed(self):
        n = fixed(4.0)
        assert n.si_value == pytest.approx(4.0)

    def test_repr(self):
        R = fixed(25.0 * mm)
        assert 'fixed' in repr(R)

    def test_name(self):
        R = fixed(25.0 * mm, name='shaft_radius')
        assert R.name == 'shaft_radius'


# ── Free Parameters ───────────────────────────────────────────────────────────

class TestFreeParameter:

    def test_basic(self):
        R = free(25.0 * mm)
        assert R.value.magnitude == pytest.approx(25.0)
        assert R.bounds is None

    def test_with_bounds(self):
        R = free(25.0 * mm, bounds=(5 * mm, 50 * mm))
        assert R.bounds is not None
        lo, hi = R.bounds
        assert lo.magnitude == pytest.approx(5.0)
        assert hi.magnitude == pytest.approx(50.0)

    def test_si_value(self):
        R = free(25.0 * mm)
        assert R.si_value == pytest.approx(0.025, rel=1e-6)

    def test_si_bounds(self):
        R = free(25.0 * mm, bounds=(5 * mm, 50 * mm))
        lo, hi = R.si_bounds
        assert lo == pytest.approx(0.005, rel=1e-6)
        assert hi == pytest.approx(0.050, rel=1e-6)

    def test_no_bounds_returns_none(self):
        R = free(25.0 * mm)
        assert R.si_bounds is None

    def test_update(self):
        """update() returns new FreeParameter with new SI value."""
        R     = free(25.0 * mm)
        new_R = R.update(0.030)   # 30mm in SI
        assert new_R.si_value == pytest.approx(0.030, rel=1e-6)
        # Original unchanged
        assert R.si_value == pytest.approx(0.025, rel=1e-6)

    def test_scalar_bounds_inherit_units(self):
        """Scalar bounds inherit value units."""
        R = free(25.0 * mm, bounds=(5.0, 50.0))
        lo, hi = R.bounds
        assert lo.units == mm
        assert hi.units == mm

    def test_repr(self):
        R = free(25.0 * mm, bounds=(5 * mm, 50 * mm))
        assert 'free' in repr(R)

    def test_name(self):
        R = free(25.0 * mm, name='bore_radius')
        assert R.name == 'bore_radius'


# ── Dimensionless ─────────────────────────────────────────────────────────────

class TestDimensionless:

    def test_basic(self):
        ratio = dimensionless(0.75)
        assert ratio.magnitude == pytest.approx(0.75)

    def test_is_quantity(self):
        ratio = dimensionless(0.75)
        assert isinstance(ratio, pint.Quantity)

    def test_dimensionless_arithmetic(self):
        a = dimensionless(2.0)
        b = dimensionless(3.0)
        assert (a * b).magnitude == pytest.approx(6.0)


import textwrap


# ── execute_kenforma_source ───────────────────────────────────────────────────

class TestExecuteKenformaSource:

    def test_explicit_unit_override(self):
        """Explicit unit annotation overrides ambient."""
        source = textwrap.dedent("""
            from kenforma.units import *
            units = UnitSystem(length=inch)
            radius = 0.5 * ft
        """)
        ns = execute_kenforma_source(source)
        qty = ns['radius']
        assert isinstance(qty, pint.Quantity)
        # Should be in feet (explicit override)
        assert qty.to(ft).magnitude == pytest.approx(0.5, rel=1e-6)

    def test_integer_unchanged(self):
        """Integers are not wrapped."""
        source = textwrap.dedent("""
            from kenforma.units import *
            units = UnitSystem(length=inch)
            n_holes = 4
        """)
        ns = execute_kenforma_source(source)
        assert ns['n_holes'] == 4
        assert isinstance(ns['n_holes'], int)

    def test_fixed_parameter_in_source(self):
        """fixed() parameters work correctly in source."""
        source = textwrap.dedent("""
            from kenforma.units import *
            units = UnitSystem(length=inch)
            R = fixed(1.0 * inch)
        """)
        ns = execute_kenforma_source(source)
        from kenforma.units import FixedParameter
        assert isinstance(ns['R'], FixedParameter)
        assert ns['R'].si_value == pytest.approx(0.0254, rel=1e-6)

    def test_free_parameter_in_source(self):
        """free() parameters work correctly in source."""
        source = textwrap.dedent("""
            from kenforma.units import *
            units = UnitSystem(length=inch)
            R = free(1.0 * inch, bounds=(0.5 * inch, 2.0 * inch))
        """)
        ns = execute_kenforma_source(source)
        from kenforma.units import FreeParameter
        assert isinstance(ns['R'], FreeParameter)
        lo, hi = ns['R'].si_bounds
        assert lo == pytest.approx(0.0127, rel=1e-5)
        assert hi == pytest.approx(0.0508, rel=1e-5)

    def test_dimensionless_in_source(self):
        """dimensionless() values not wrapped with length units."""
        source = textwrap.dedent("""
            from kenforma.units import *
            units = UnitSystem(length=inch)
            ratio = dimensionless(0.75)
        """)
        ns = execute_kenforma_source(source)
        assert ns['ratio'].magnitude == pytest.approx(0.75)

    def test_numpy_expressions_work(self):
        """numpy expressions execute correctly without wrapping."""
        source = textwrap.dedent("""
            from kenforma.units import *
            import numpy as np
            units  = UnitSystem(length=inch)
            t      = np.linspace(0.0, 1.0, 5)
            result = float(np.sum(t))
        """)
        ns = execute_kenforma_source(source)
        # linspace(0, 1, 5) = [0, 0.25, 0.5, 0.75, 1.0] → sum = 2.5
        assert ns['result'] == pytest.approx(2.5)
