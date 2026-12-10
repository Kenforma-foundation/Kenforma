"""
tests/test_repr.py
==================
``repr()`` must never raise.

A unit system built the documented way — ``UnitSystem('inch', 'degree')``,
which is what every shipped .kenforma file writes — stored plain ``str``
in fields the type hints call ``pint.Unit``. Anything that then formatted
one with pint's short-form spec blew up:

    >>> repr(UnitSystem('inch', 'degree'))
    ValueError: Unknown format code '~' for object of type 'str'

That took out ``UnitSystem.__repr__`` and ``SketchPoint.__repr__``, which
meant a debugger, a logging call or a failing assertion's error message
could crash on an object whose only job was to describe itself. The
planner found it (STATUS.md §4 item 9).

``UnitSystem.__post_init__`` now normalises every field to ``pint.Unit``,
so both spellings converge on the same object. These tests cover the
normalisation and then walk every sketch entity, because a repr that only
one construction path exercises is a repr nobody has actually run.

Run with:
    pytest tests/test_repr.py -v
"""

from __future__ import annotations

import math

import pint
import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch
from kenforma.sketch._base import SketchPlane
from kenforma.units import (
    UnitSystem, Q_,
    inch, mm, meter, degree, radian, kg, lbm, N, lbf, Pa, psi, kelvin,
)


# ── UnitSystem ────────────────────────────────────────────────────────────────

UNIT_FIELDS = ('length', 'angle', 'mass', 'force', 'pressure', 'temp')


class TestUnitSystemNormalisation:

    def test_string_construction_yields_pint_units(self):
        u = UnitSystem('inch', 'degree')
        for name in UNIT_FIELDS:
            assert isinstance(getattr(u, name), pint.Unit), name

    def test_unit_construction_yields_pint_units(self):
        u = UnitSystem(length=inch, angle=degree)
        for name in UNIT_FIELDS:
            assert isinstance(getattr(u, name), pint.Unit), name

    def test_defaults_are_pint_units(self):
        u = UnitSystem()
        for name in UNIT_FIELDS:
            assert isinstance(getattr(u, name), pint.Unit), name

    def test_both_spellings_are_equal(self):
        assert UnitSystem('inch', 'degree') == UnitSystem(length=inch,
                                                          angle=degree)

    def test_every_field_accepts_a_string(self):
        u = UnitSystem('mm', 'radian', 'pound', 'force_pound', 'psi', 'kelvin')
        assert u.length == mm
        assert u.angle == radian
        assert u.mass == lbm
        assert u.force == lbf
        assert u.pressure == psi
        assert u.temp == kelvin

    def test_strings_are_pint_names_not_kenforma_aliases(self):
        """The string form goes to pint, so it wants pint's spelling.

        kenforma re-exports some units under engineering aliases —
        ``lbm`` is ``pint``'s ``pound``, ``lbf`` its ``force_pound`` — and
        those alias *names* are not units pint can parse. Pass the object
        for those, or pint's own name. Pinned because the alternative is
        someone reading `lbm` in kenforma.units and reasonably assuming
        `UnitSystem(mass='lbm')` works.
        """
        assert UnitSystem(mass=lbm).mass == lbm            # the object
        assert UnitSystem(mass='pound').mass == lbm        # pint's name
        with pytest.raises(pint.UndefinedUnitError):
            UnitSystem(mass='lbm')                          # kenforma's alias

    def test_mixed_strings_and_units(self):
        u = UnitSystem('inch', degree, kg, 'N', Pa, 'kelvin')
        for name in UNIT_FIELDS:
            assert isinstance(getattr(u, name), pint.Unit), name

    def test_unknown_unit_name_raises_at_construction(self):
        """Better here, where the traceback points at the UnitSystem line."""
        with pytest.raises(pint.UndefinedUnitError):
            UnitSystem('furlong_per_fortnight', 'degree')


class TestUnitSystemRepr:

    @pytest.mark.parametrize('units', [
        UnitSystem('inch', 'degree'),
        UnitSystem('mm', 'degree'),
        UnitSystem('mm', 'radian'),
        UnitSystem(length=inch, angle=degree),
        UnitSystem(length=meter, angle=radian),
        UnitSystem(),
    ], ids=['inch-str', 'mm-str', 'mm-rad-str', 'inch-unit', 'si-unit',
            'defaults'])
    def test_repr_does_not_raise(self, units):
        assert isinstance(repr(units), str)

    def test_repr_names_the_units(self):
        text = repr(UnitSystem('inch', 'degree'))
        assert text.startswith('UnitSystem(')
        assert 'length=in' in text
        assert 'angle=deg' in text

    def test_repr_is_identical_for_both_spellings(self):
        assert repr(UnitSystem('inch', 'degree')) == \
               repr(UnitSystem(length=inch, angle=degree))

    def test_repr_reflects_a_metric_system(self):
        text = repr(UnitSystem('mm', 'radian'))
        assert 'length=mm' in text
        assert 'angle=rad' in text

    def test_conversion_still_works_after_normalisation(self):
        u = UnitSystem('inch', 'degree')
        assert u.display(Q_(0.0254, meter)).magnitude == pytest.approx(1.0)
        assert u.wrap_float(2.0).magnitude == pytest.approx(2.0)


# ── Sketch entities ───────────────────────────────────────────────────────────

def _sketch(units_str: str = 'inch') -> Sketch:
    return Sketch(plane=SketchPlane.XY,
                  units=UnitSystem(units_str, 'degree'),
                  registry=ColorRegistry(),
                  name='repr_sk')


def _every_entity(sk: Sketch) -> dict:
    """One of each entity kind the Sketch API can build."""
    L = inch
    o  = sk.point(0 * L, 0 * L, name='O')
    p1 = sk.point(1 * L, 2 * L, name='P1')
    entities = {
        'point':       o,
        'line':        sk.line(o, p1, name='L1'),
        'arc':         sk.arc(o, 1 * L, 0.0 * degree, 90.0 * degree, name='A1'),
        'circle':      sk.circle(o, 1 * L, name='C1'),
        'ellipse':     sk.ellipse(o, 2 * L, 1 * L, name='E1'),
        'polyline':    sk.polyline([(0 * L, 0 * L), (1 * L, 0 * L),
                                    (1 * L, 1 * L)], name='PL1'),
        'curve':       sk.curve_parametric(x=math.cos, y=math.sin,
                                           t=(0.0, math.pi), n=16, name='CV1'),
    }
    entities['construction'] = sk.construction(entities['line'], name='X1')
    return entities


ENTITY_KINDS = ['point', 'line', 'arc', 'circle', 'ellipse', 'polyline',
                'curve', 'construction']


class TestSketchEntityRepr:

    @pytest.mark.parametrize('kind', ENTITY_KINDS)
    @pytest.mark.parametrize('units_str', ['inch', 'mm'])
    def test_repr_does_not_raise(self, kind, units_str):
        sk = _sketch(units_str)
        entity = _every_entity(sk)[kind]
        assert isinstance(repr(entity), str)

    @pytest.mark.parametrize('kind', ENTITY_KINDS)
    def test_repr_names_its_class_and_name(self, kind):
        sk = _sketch()
        entity = _every_entity(sk)[kind]
        text = repr(entity)
        assert type(entity).__name__ in text
        assert entity.name in text

    def test_point_repr_carries_coordinates_and_unit(self):
        sk = _sketch()
        pt = sk.point(1.5 * inch, -2.25 * inch, name='P')
        text = repr(pt)
        assert '1.5' in text
        assert '-2.25' in text
        assert 'in' in text

    def test_point_repr_in_millimetres(self):
        sk = _sketch('mm')
        pt = sk.point(10.0 * mm, 20.0 * mm, name='P')
        text = repr(pt)
        assert '10' in text
        assert '20' in text
        assert 'mm' in text

    def test_point_repr_survives_a_unit_built_system(self):
        """The path that always worked must keep working."""
        sk = Sketch(plane=SketchPlane.XY,
                    units=UnitSystem(length=inch, angle=degree),
                    registry=ColorRegistry(), name='sk')
        assert isinstance(repr(sk.point(1 * inch, 1 * inch, name='P')), str)

    def test_sketch_itself_reprs(self):
        sk = _sketch()
        _every_entity(sk)
        assert isinstance(repr(sk), str)

    def test_every_entity_in_the_sketch_reprs(self):
        """Whatever ends up on _entities has to survive being printed."""
        sk = _sketch()
        _every_entity(sk)
        for entity in sk._entities:
            assert isinstance(repr(entity), str), type(entity).__name__
