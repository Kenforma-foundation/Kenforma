"""
tests/test_drawing_sheet.py
============================
Tests for ``kenforma.drawing.sheet`` (Phase D2 Commit 1).

Covers Sheet construction via every factory, the inch→mm conversion,
projection-convention validation, scale string parsing, and the
derived properties.
"""

from __future__ import annotations

import math

import pytest

from kenforma.drawing.sheet import (
    Sheet,
    INCH_TO_MM,
    parse_scale_ratio,
    DEFAULT_TITLE_BLOCK,
    VALID_PROJECTIONS,
)


# ── Inch factories ────────────────────────────────────────────────────────────

class TestInchFactories:
    """ANSI Y14.1 sheet sizes — A through E. Values converted from
    inches at construction; subsequent code sees only mm."""

    def test_a_size(self):
        s = Sheet.A()
        # 8.5 × 11 inch portrait
        assert math.isclose(s.width_mm, 8.5 * INCH_TO_MM)
        assert math.isclose(s.height_mm, 11 * INCH_TO_MM)
        assert not s.is_landscape

    def test_b_size_is_landscape_and_default_friendly(self):
        s = Sheet.B()
        # 17 × 11 inch landscape (the D2 default-friendly choice)
        assert math.isclose(s.width_mm, 17 * INCH_TO_MM)
        assert math.isclose(s.height_mm, 11 * INCH_TO_MM)
        assert s.is_landscape

    def test_c_size(self):
        s = Sheet.C()
        assert math.isclose(s.width_mm, 22 * INCH_TO_MM)
        assert math.isclose(s.height_mm, 17 * INCH_TO_MM)
        assert s.is_landscape

    def test_d_size(self):
        s = Sheet.D()
        assert math.isclose(s.width_mm, 34 * INCH_TO_MM)
        assert math.isclose(s.height_mm, 22 * INCH_TO_MM)
        assert s.is_landscape

    def test_e_size(self):
        s = Sheet.E()
        assert math.isclose(s.width_mm, 44 * INCH_TO_MM)
        assert math.isclose(s.height_mm, 34 * INCH_TO_MM)
        assert s.is_landscape


# ── Metric factories ──────────────────────────────────────────────────────────

class TestMetricFactories:
    """ANSI Y14.1M / ISO 216 sheet sizes — A4 through A0."""

    def test_a4(self):
        s = Sheet.A4()
        # ISO A4 landscape: 297 × 210
        assert s.width_mm == 297
        assert s.height_mm == 210

    def test_a3(self):
        s = Sheet.A3()
        assert s.width_mm == 420
        assert s.height_mm == 297

    def test_a2(self):
        s = Sheet.A2()
        assert s.width_mm == 594
        assert s.height_mm == 420

    def test_a1(self):
        s = Sheet.A1()
        assert s.width_mm == 841
        assert s.height_mm == 594

    def test_a0(self):
        s = Sheet.A0()
        assert s.width_mm == 1189
        assert s.height_mm == 841


# ── Custom ────────────────────────────────────────────────────────────────────

class TestCustomSheet:
    def test_custom_arbitrary_mm(self):
        s = Sheet.custom(width_mm=500, height_mm=750)
        assert s.width_mm == 500
        assert s.height_mm == 750
        assert not s.is_landscape

    def test_custom_rejects_zero_or_negative(self):
        with pytest.raises(ValueError, match='positive'):
            Sheet.custom(width_mm=0, height_mm=100)
        with pytest.raises(ValueError, match='positive'):
            Sheet.custom(width_mm=100, height_mm=-1)


# ── Validation ────────────────────────────────────────────────────────────────

class TestSheetValidation:
    def test_rejects_non_positive_dimensions_via_constructor(self):
        with pytest.raises(ValueError, match='positive'):
            Sheet(width_mm=-1, height_mm=100)

    def test_rejects_unknown_projection(self):
        with pytest.raises(ValueError, match='third_angle|first_angle'):
            Sheet.B(projection='isometric')

    def test_accepts_third_angle(self):
        s = Sheet.B(projection='third_angle')
        assert s.projection == 'third_angle'

    def test_accepts_first_angle(self):
        s = Sheet.B(projection='first_angle')
        assert s.projection == 'first_angle'

    def test_valid_projections_set_documented(self):
        # The frozen set is part of the public contract.
        assert VALID_PROJECTIONS == frozenset({'third_angle', 'first_angle'})

    def test_rejects_malformed_scale_at_construction(self):
        # Malformed scale should bite at construction, not at render time.
        with pytest.raises(ValueError):
            Sheet.B(scale='one-to-one')
        with pytest.raises(ValueError):
            Sheet.B(scale='1:0')
        with pytest.raises(ValueError):
            Sheet.B(scale='0:1')


# ── Derived properties ───────────────────────────────────────────────────────

class TestDerivedProperties:
    def test_aspect_landscape(self):
        s = Sheet.B()
        assert s.aspect > 1

    def test_aspect_portrait(self):
        s = Sheet.A()
        assert s.aspect < 1

    def test_aspect_square(self):
        s = Sheet.custom(100, 100)
        assert s.aspect == 1.0
        assert s.is_landscape   # tie goes to landscape

    def test_scale_ratio_default(self):
        s = Sheet.B()
        assert s.scale_ratio == 1.0

    def test_scale_ratio_half(self):
        s = Sheet.B(scale='1:2')
        assert s.scale_ratio == 0.5

    def test_scale_ratio_double(self):
        s = Sheet.B(scale='2:1')
        assert s.scale_ratio == 2.0

    def test_default_title_block_path_set(self):
        s = Sheet.B()
        assert s.title_block == DEFAULT_TITLE_BLOCK

    def test_custom_title_block_path(self, tmp_path):
        custom = tmp_path / 'mine.svg.template'
        s = Sheet.B(title_block=custom)
        assert s.title_block == custom


# ── Frozenness ────────────────────────────────────────────────────────────────

class TestSheetIsFrozen:
    def test_cannot_mutate_dimensions(self):
        s = Sheet.B()
        with pytest.raises(Exception):   # dataclasses raises FrozenInstanceError
            s.width_mm = 999

    def test_can_replace_for_a_new_sheet(self):
        # dataclasses.replace gives the mutate-by-copy escape hatch.
        from dataclasses import replace
        s1 = Sheet.B()
        s2 = replace(s1, scale='1:2')
        assert s1.scale == '1:1'
        assert s2.scale == '1:2'


# ── parse_scale_ratio ─────────────────────────────────────────────────────────

class TestParseScaleRatio:
    @pytest.mark.parametrize('s, expected', [
        ('1:1',     1.0),
        ('1:2',     0.5),
        ('2:1',     2.0),
        ('1:50',    0.02),
        ('5:1',     5.0),
        ('10:1',    10.0),
        ('1.5:1',   1.5),    # decimals OK
    ])
    def test_string_forms(self, s, expected):
        assert parse_scale_ratio(s) == pytest.approx(expected)

    def test_numeric_passthrough(self):
        assert parse_scale_ratio(0.5) == 0.5
        assert parse_scale_ratio(2) == 2.0
        assert parse_scale_ratio(1.75) == 1.75

    def test_numeric_string_no_colon(self):
        # "0.5" without a colon — numeric fallback.
        assert parse_scale_ratio('0.5') == 0.5
        assert parse_scale_ratio('2') == 2.0

    def test_rejects_non_positive_numeric(self):
        with pytest.raises(ValueError, match='positive'):
            parse_scale_ratio(0)
        with pytest.raises(ValueError, match='positive'):
            parse_scale_ratio(-1.5)

    def test_rejects_non_positive_in_ratio(self):
        with pytest.raises(ValueError, match='positive'):
            parse_scale_ratio('1:0')
        with pytest.raises(ValueError, match='positive'):
            parse_scale_ratio('0:1')
        with pytest.raises(ValueError, match='positive'):
            parse_scale_ratio('-1:1')

    def test_rejects_malformed(self):
        with pytest.raises(ValueError):
            parse_scale_ratio('one-to-one')
        with pytest.raises(ValueError):
            parse_scale_ratio('1:2:3')
        with pytest.raises(ValueError):
            parse_scale_ratio('1:abc')

    def test_rejects_wrong_type(self):
        with pytest.raises(TypeError):
            parse_scale_ratio(None)
        with pytest.raises(TypeError):
            parse_scale_ratio([1, 2])
