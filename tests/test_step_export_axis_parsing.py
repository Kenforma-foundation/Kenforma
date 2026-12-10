"""
tests/test_step_export_axis_parsing.py
=========================================
Unit tests for the axis-string parser used by pattern propagation in
the STEP exporter (Phase D1 Commit 4b).

Pattern features in kenforma store their direction/axis as strings.
Two shapes are common:
  '+X' / '-Y' / '+Z' (pattern_linear default)
  "ReferenceAxis('Z')" (stringified pattern_circular axis)

The exporter needs to turn either into a unit vector for OCC
transforms. Pure-Python function, no OCC dependency, so these tests
work without pythonocc-core installed.
"""

from __future__ import annotations

import pytest

from kenforma.export.step import _parse_axis_string


class TestSignedAxisStrings:

    @pytest.mark.parametrize('s,expected', [
        ('+X', (1.0, 0.0, 0.0)),
        ('+Y', (0.0, 1.0, 0.0)),
        ('+Z', (0.0, 0.0, 1.0)),
        ('-X', (-1.0, 0.0, 0.0)),
        ('-Y', (0.0, -1.0, 0.0)),
        ('-Z', (0.0, 0.0, -1.0)),
    ])
    def test_parses(self, s, expected):
        assert _parse_axis_string(s) == expected


class TestUnsignedAxisStrings:

    @pytest.mark.parametrize('s,expected', [
        ('X', (1.0, 0.0, 0.0)),
        ('Y', (0.0, 1.0, 0.0)),
        ('Z', (0.0, 0.0, 1.0)),
    ])
    def test_treated_as_positive(self, s, expected):
        assert _parse_axis_string(s) == expected

    def test_lowercase_works(self):
        assert _parse_axis_string('x') == (1.0, 0.0, 0.0)
        assert _parse_axis_string('-z') == (0.0, 0.0, -1.0)


class TestReferenceAxisStringForm:
    """``str(part.axis.Z)`` returns ``"ReferenceAxis('Z')"`` — the
    pattern_circular feature stores axes that way. Parser must strip
    the wrapper."""

    def test_reference_axis_z(self):
        assert _parse_axis_string("ReferenceAxis('Z')") == (0.0, 0.0, 1.0)

    def test_reference_axis_positive(self):
        assert _parse_axis_string("ReferenceAxis('+Y')") == (0.0, 1.0, 0.0)

    def test_reference_axis_negative(self):
        assert _parse_axis_string("ReferenceAxis('-X')") == (-1.0, 0.0, 0.0)

    def test_short_axis_wrapper(self):
        """Shorter ``Axis('X')`` form also works."""
        assert _parse_axis_string("Axis('+X')") == (1.0, 0.0, 0.0)


class TestVectorPassthrough:
    """3-tuple / 3-list inputs get unit-normalized."""

    def test_unit_tuple(self):
        assert _parse_axis_string((1, 0, 0)) == (1.0, 0.0, 0.0)

    def test_non_unit_tuple_gets_normalized(self):
        # (0, 0, 2.0) → (0, 0, 1)
        assert _parse_axis_string((0, 0, 2.0)) == (0.0, 0.0, 1.0)

    def test_3_4_5_triangle_vector(self):
        # (3, 4, 0) has magnitude 5; normalized = (0.6, 0.8, 0)
        result = _parse_axis_string([3, 4, 0])
        assert result[0] == pytest.approx(0.6)
        assert result[1] == pytest.approx(0.8)
        assert result[2] == pytest.approx(0.0)


class TestErrorCases:

    def test_empty_string_raises(self):
        with pytest.raises(ValueError):
            _parse_axis_string('')

    def test_unrecognized_axis_raises(self):
        with pytest.raises(ValueError):
            _parse_axis_string('+W')

    def test_zero_vector_raises(self):
        with pytest.raises(ValueError, match='zero magnitude'):
            _parse_axis_string((0, 0, 0))

    def test_short_sequence_raises(self):
        with pytest.raises(ValueError):
            _parse_axis_string([1, 0])   # only 2 elements

    def test_random_string_raises(self):
        with pytest.raises(ValueError):
            _parse_axis_string('horizontal')
