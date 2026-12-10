"""
tests/test_sketch_curve_units.py
================================
``sk.curve_points`` reads a Quantity as a Quantity, not as a bare number.

The defect, measured on the tree before the fix: ``curve_points`` called
``np.asarray(points, dtype=float)`` straight through, and
``SketchCurve.evaluate`` reads what it stores as *ambient* units. So

    sk.curve_points(np.array([[1.0, 0.0]]) * inch)

in a **millimetre** sketch had its units stripped by ``asarray`` and the
bare ``1.0`` read back as one millimetre — **wrong by 25.4x**, with
nothing but pint's generic ``UnitStrippedWarning`` to say so. The call
that looks like the careful one was the wrong one.

Same shape as the 1000x mate trap in ``geometry/face_frame.py``, and
worth the same kind of test: a wrong answer that still builds surfaces as
a picture rather than an exception, so the assertion has to be on the
number.

``Sketch.polyline`` already converted both Quantity spellings correctly,
which is why ``TestTheTwoPointTakingConstructorsAgree`` is the
load-bearing class here — it pins the two against each other rather than
against a literal, so neither can drift alone.

Checking that also turned up a second, wider divergence, pinned then but
deliberately not fixed: ``polyline`` *refused* a bare float under Tier
1.5's strict-units rule, while ``curve_points`` accepted one as ambient
units. **Andrew has since ruled**, and this file now pins the answer
rather than the question: the data-taking constructor requires
Quantities the way ``polyline`` does, and the callable forms
(``curve_parametric``, ``curve_explicit``, ``curve_implicit``) are the
documented exemption, because ``x(t)`` returns a float and a function
cannot carry a unit. ``docs/tier-1.5-strict-units-design.md`` records it.

So the classes below moved with the ruling. The three that encoded the
old contract — bare numbers being legal, and the family being uniform in
accepting them — are rewritten, not deleted: what they asserted is now
asserted in the negative, because "a bare number raises" is a contract
that needs a test exactly as much as "a bare number means inches" did.
"""

from __future__ import annotations

import warnings

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane
from kenforma.units import UnitSystem, degree, inch, mm


ONE_INCH_IN_METRES = 0.0254
ONE_MM_IN_METRES = 0.001


def _sketch(length_unit):
    return Sketch(plane=SketchPlane.XY,
                  units=UnitSystem(length=length_unit, angle=degree),
                  registry=ColorRegistry())


class TestAQuantityIsReadAsAQuantity:
    """The defect itself, asserted on the number."""

    def test_inches_in_a_millimetre_sketch_stay_inches(self):
        sk = _sketch(mm)
        curve = sk.curve_points(np.array([[1.0, 0.0]]) * inch, name='c')
        assert curve.evaluate()[0][0] == pytest.approx(ONE_INCH_IN_METRES)

    def test_it_was_wrong_by_exactly_the_unit_ratio(self):
        """Names the size of the old error, so a partial fix cannot pass.

        Before the fix this returned 0.001 — one millimetre — for a value
        the caller spelled as one inch. The ratio is the whole point.
        """
        sk = _sketch(mm)
        curve = sk.curve_points(np.array([[1.0, 0.0]]) * inch, name='c')
        got = curve.evaluate()[0][0]
        assert got / ONE_MM_IN_METRES == pytest.approx(25.4)

    def test_millimetres_in_an_inch_sketch_stay_millimetres(self):
        """The other direction, so the test cannot pass by ignoring units."""
        sk = _sketch(inch)
        curve = sk.curve_points(np.array([[1.0, 0.0]]) * mm, name='c')
        assert curve.evaluate()[0][0] == pytest.approx(ONE_MM_IN_METRES)

    def test_no_unit_stripped_warning_is_raised(self):
        """The only signal the defect ever gave, and it was pint's, not ours."""
        sk = _sketch(mm)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            sk.curve_points(np.array([[1.0, 0.0], [2.0, 0.0]]) * inch, name='c')
        stripped = [w for w in caught
                    if 'stripped' in str(w.message).lower()]
        assert stripped == []


class TestBothQuantitySpellingsWork:
    """The two forms ``Sketch.polyline`` documents."""

    def test_an_array_times_a_unit(self):
        sk = _sketch(mm)
        curve = sk.curve_points(np.array([[1.0, 0.0], [2.0, 0.0]]) * inch,
                                name='c')
        assert curve.evaluate()[1][0] == pytest.approx(2 * ONE_INCH_IN_METRES)

    def test_a_sequence_of_pairs_of_quantities(self):
        sk = _sketch(mm)
        curve = sk.curve_points([(1.0 * inch, 0.0 * inch),
                                 (2.0 * inch, 0.0 * inch)], name='c')
        assert curve.evaluate()[1][0] == pytest.approx(2 * ONE_INCH_IN_METRES)

    def test_the_two_spellings_agree(self):
        array_form = _sketch(mm).curve_points(
            np.array([[1.0, 2.0], [3.0, 4.0]]) * inch, name='c')
        pair_form = _sketch(mm).curve_points(
            [(1.0 * inch, 2.0 * inch), (3.0 * inch, 4.0 * inch)], name='c')
        np.testing.assert_allclose(array_form.evaluate(), pair_form.evaluate())


class TestBareNumbersAreRefused:
    """The class here used to assert bare numbers *meant* ambient units.

    The ruling inverted it, so both spellings that were silently read as
    ambient units now raise. Kept as separate tests rather than one
    because they reach the refusal by different routes — a whole bare
    array, and a list of bare pairs — and only the second passes through
    the per-coordinate check.
    """

    @pytest.mark.parametrize('unit', [
        pytest.param(inch, id='inch'),
        pytest.param(mm, id='mm'),
    ])
    def test_a_bare_array_raises(self, unit):
        with pytest.raises(TypeError, match='length Quantities'):
            _sketch(unit).curve_points(np.array([[1.0, 0.0]]), name='c')

    def test_a_bare_list_of_pairs_raises(self):
        with pytest.raises(TypeError, match='length Quantities'):
            _sketch(inch).curve_points([(1.0, 0.0), (2.0, 0.0)], name='c')

    def test_a_partly_bare_point_raises(self):
        """The mixed spelling used to convert one coordinate and pass the
        other through, which is the worst of both: half the point in
        metres, half in whatever the sketch happened to be.
        """
        with pytest.raises(TypeError, match='length Quantities'):
            _sketch(inch).curve_points([(1.0 * inch, 0.0)], name='c')

    def test_the_message_points_at_the_callable_exemption(self):
        """Someone hitting this is often mid-way through building a curve
        and needs to know the lambda forms are *not* about to complain.
        """
        with pytest.raises(TypeError, match='curve_parametric'):
            _sketch(inch).curve_points([(1.0, 0.0)], name='c')

    def test_a_scalar_is_refused_as_a_shape_error_not_a_units_error(self):
        """A non-sequence never reaches the per-coordinate check, so it
        gets the message that actually describes what is wrong with it.
        """
        with pytest.raises(TypeError, match='sequence of'):
            _sketch(inch).curve_points(3.0, name='c')


class TestTheTwoPointTakingConstructorsAgree:
    """The load-bearing one: ``curve_points`` against ``polyline``.

    ``polyline`` already converted both Quantity spellings correctly, so
    the defect was really a disagreement between two constructors that
    take the same data. Pinning them against each other — rather than
    each against a literal — is what stops either drifting alone, and it
    is the assertion that would have failed before the fix.
    """

    POINTS = [(1.0, 2.0), (3.0, 4.0), (5.0, 0.0)]

    @staticmethod
    def _polyline_si(sk, points):
        polyline = sk.polyline(points, name='pl')
        return np.asarray(polyline.points_si, dtype=float)

    @pytest.mark.parametrize('ambient', [
        pytest.param(inch, id='inch-sketch'),
        pytest.param(mm, id='mm-sketch'),
    ])
    def test_a_quantity_array_lands_in_the_same_place_either_way(self, ambient):
        quantity = np.array(self.POINTS) * inch

        curve = _sketch(ambient).curve_points(quantity, name='c')
        polyline = self._polyline_si(_sketch(ambient), quantity)

        # Three nodes are a spline, so evaluate() is the sampled law.
        # The unit pin is the stored nodes, and the samples still sit
        # on the first and last of them.
        scale = curve._length_to_si(1.0)
        nodes = np.asarray(curve._points, dtype=float) * scale
        np.testing.assert_allclose(nodes, polyline, atol=1e-12)
        samples = curve.evaluate()
        np.testing.assert_allclose(samples[0], polyline[0], atol=1e-12)
        np.testing.assert_allclose(samples[-1], polyline[-1], atol=1e-12)

    def test_bare_numbers_are_refused_by_both(self):
        """This test used to pin the two as diverging; they no longer do.

        It is the assertion the ruling actually bought. The two
        data-taking constructors agreed on Quantities already; now they
        agree on the refusal too, so there is no spelling of a profile
        point whose unit depends on which constructor you reached for.
        Asserted together, in one test, because the property worth
        keeping is the *sameness* — two passing tests in separate classes
        would not fail if only one of them drifted.
        """
        for label, construct in (
                ('polyline', lambda sk: sk.polyline(self.POINTS, name='pl')),
                ('curve_points',
                 lambda sk: sk.curve_points(self.POINTS, name='c')),
        ):
            try:
                construct(_sketch(inch))
            except TypeError as exc:
                assert 'length Quantities' in str(exc), label
            else:
                pytest.fail(f'{label} accepted bare numbers')


class TestTheCallableFormsAreTheExemption:
    """The class here used to argue the three forms must read units alike.

    It had the conclusion backwards: it argued the family must stay
    uniform, so bare numbers had to stay legal for the points form to
    avoid splitting it. The ruling went the other way: the
    family is deliberately **split**, because the split falls exactly
    where the language forces it. ``x(t)``, ``f(x)`` and ``f(x, y)``
    return plain floats, so their outputs are read as ambient units and
    there is nowhere to write a unit down; the points form takes data,
    where a unit can be written and therefore must be.

    So the two halves are pinned separately: that the callables still
    take and return bare numbers (an accidental strictness there would
    break every lambda in the tree), and that they land on the same SI
    number as the points form given the same length. The family still
    *agrees on meaning* — one ambient unit is one ambient unit — it just
    no longer agrees on spelling.
    """

    @pytest.mark.parametrize('ambient,expected', [
        pytest.param(inch, ONE_INCH_IN_METRES, id='inch'),
        pytest.param(mm, ONE_MM_IN_METRES, id='mm'),
    ])
    def test_one_ambient_unit_is_one_ambient_unit(self, ambient, expected):
        """The points form spells its unit; the callables inherit it.

        All three still describe a point one ambient unit along x, and
        all three still evaluate to the same metres — which is the
        property that made the old class worth having, and survives the
        ruling intact.
        """
        sk = _sketch(ambient)
        forms = {
            'points': sk.curve_points(
                np.array([[1.0, 0.0]]) * ambient, name='p'),
            'parametric': sk.curve_parametric(
                x=lambda t: 1.0, y=lambda t: 0.0, t=(0.0, 1.0), n=2, name='q'),
            'explicit': sk.curve_explicit(
                f=lambda x: 0.0, x=(1.0, 1.0), n=2, name='e'),
        }
        for label, curve in forms.items():
            assert curve.evaluate()[0][0] == pytest.approx(expected), label

    def test_the_callable_forms_take_bare_numbers_and_keep_taking_them(self):
        """The exemption, asserted rather than assumed.

        A future strictness pass that reached these would break every
        curve lambda in the tree, and would do it at *call* time inside
        ``evaluate`` rather than at construction — so this is pinned
        where it is cheap to notice.
        """
        sk = _sketch(inch)
        parametric = sk.curve_parametric(
            x=lambda t: t, y=lambda t: 0.0, t=(0.0, 1.0), n=4, name='q')
        explicit = sk.curve_explicit(
            f=lambda x: x ** 2, x=(0.0, 1.0), n=4, name='e')
        implicit = sk.curve_implicit(
            f=lambda x, y: x ** 2 + y ** 2 - 1.0, n=8, name='i')

        for label, curve in (('parametric', parametric),
                             ('explicit', explicit),
                             ('implicit', implicit)):
            points = curve.evaluate()
            assert len(points) > 0, label
            assert np.isfinite(np.asarray(points, dtype=float)).all(), label
