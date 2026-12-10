"""
tests/test_color_oklch.py
=========================
Tests for kenforma/color/oklch.py — the Oklch → sRGB conversion behind
every part's viewport colour.

Listed in docs/coverage-2026-09-06.md §4 item 1 as one of the two cheapest
real coverage gaps in the repo (32 statements, `math` and `random` only, no
hardware). It is arithmetic, so it is testable against published numbers
rather than against itself, and that is what most of this file does: the
sRGB primaries have known Oklch coordinates, and a conversion that gets
them right is right.

Three defects turned up while writing it, all fixed in the same commit and
each pinned by the test that found it:

  - `random_part_hue` was not stable across processes, so every part changed
    colour on every run (TestSeededHueIsStable);
  - its hash-times-golden-angle arithmetic quantised 40 names onto 24 hues
    (TestSeededHueIsWellSpread);
  - `hue_to_css_hex` truncated instead of rounding, so white came out
    `#fefefe` (TestCssHex.test_black_and_white_ends).

Run with:
    pytest tests/test_color_oklch.py -v
"""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.color.oklch import (
    oklch_to_linear_rgb,
    oklch_to_srgb,
    part_color_from_hue,
    random_part_hue,
    hue_to_css_hex,
    _gamma,
)


# ── Known values ─────────────────────────────────────────────────────────────
#
# The three sRGB primaries, in Oklch, from Björn Ottosson's published
# conversion (the same source the matrix in oklch.py comes from). These are
# the anchors: an implementation that maps them back to (1,0,0), (0,1,0) and
# (0,0,1) has its matrix, its cube roots and its hue convention all right at
# once.

SRGB_PRIMARIES = [
    ('red',   0.62790, 0.25768,  29.2338, (1.0, 0.0, 0.0)),
    ('green', 0.86644, 0.29483, 142.4953, (0.0, 1.0, 0.0)),
    ('blue',  0.45201, 0.31321, 264.0520, (0.0, 0.0, 1.0)),
]


class TestKnownValues:

    @pytest.mark.parametrize('name,L,C,h,expected', SRGB_PRIMARIES)
    def test_srgb_primaries_round_trip(self, name, L, C, h, expected):
        got = oklch_to_srgb(L, C, h)
        for channel, (g, e) in enumerate(zip(got, expected)):
            assert abs(g - e) < 2e-3, (
                f'{name}: channel {channel} is {g:.4f}, expected {e}'
            )

    def test_black(self):
        assert oklch_to_linear_rgb(0.0, 0.0, 0.0) == (0.0, 0.0, 0.0)

    def test_white(self):
        r, g, b = oklch_to_linear_rgb(1.0, 0.0, 0.0)
        assert abs(r - 1.0) < 1e-9
        assert abs(g - 1.0) < 1e-9
        assert abs(b - 1.0) < 1e-9

    def test_lightness_cubes_into_linear_light(self):
        """At zero chroma the three Oklab channels are all L, so linear RGB
        is L³ — the one place the cube in the transform is visible on its
        own."""
        for L in (0.25, 0.5, 0.75):
            r, g, b = oklch_to_linear_rgb(L, 0.0, 0.0)
            assert abs(r - L ** 3) < 1e-12
            assert r == g == b

    def test_mid_grey_lands_on_half(self):
        """sRGB 0.5 is linear 0.214 — the standard sanity check on the gamma
        curve, and the reason a naive sqrt is wrong."""
        assert abs(_gamma(0.2140) - 0.5) < 1e-3


class TestAchromatic:

    @pytest.mark.parametrize('h', [0.0, 45.0, 137.5, 210.0, 359.9])
    def test_zero_chroma_is_grey_at_any_hue(self, h):
        r, g, b = oklch_to_srgb(0.68, 0.0, h)
        assert r == g == b

    @pytest.mark.parametrize('L', [0.0, 0.2, 0.5, 0.9, 1.0])
    def test_grey_is_monotonic_in_lightness(self, L):
        r, _, _ = oklch_to_srgb(L, 0.0, 0.0)
        r_up, _, _ = oklch_to_srgb(min(L + 0.05, 1.0), 0.0, 0.0)
        assert r_up >= r


class TestHuePeriodicity:

    @pytest.mark.parametrize('h', [0.0, 30.0, 137.5, 264.0])
    def test_hue_is_periodic_in_360(self, h):
        a = oklch_to_srgb(0.68, 0.12, h)
        b = oklch_to_srgb(0.68, 0.12, h + 360.0)
        c = oklch_to_srgb(0.68, 0.12, h - 360.0)
        for x, y, z in zip(a, b, c):
            assert abs(x - y) < 1e-12
            assert abs(x - z) < 1e-12

    def test_opposite_hues_differ(self):
        """A hue and its complement must not collapse to the same colour —
        they would if the polar → cartesian step dropped the sine."""
        a = oklch_to_srgb(0.68, 0.12, 30.0)
        b = oklch_to_srgb(0.68, 0.12, 210.0)
        assert max(abs(x - y) for x, y in zip(a, b)) > 0.1


class TestGamma:

    def test_endpoints(self):
        assert _gamma(0.0) == 0.0
        assert abs(_gamma(1.0) - 1.0) < 1e-12

    def test_linear_segment_below_the_knee(self):
        """Below 0.0031308 the curve is exactly 12.92·c, which is what keeps
        it differentiable at the origin instead of vertical."""
        for c in (0.0, 0.001, 0.003, 0.0031308):
            assert abs(_gamma(c) - 12.92 * c) < 1e-15

    def test_continuous_across_the_knee(self):
        knee = 0.0031308
        below = _gamma(knee)
        above = 1.055 * ((knee + 1e-12) ** (1 / 2.4)) - 0.055
        assert abs(below - above) < 1e-6

    def test_monotonic(self):
        xs = [i / 200.0 for i in range(201)]
        ys = [_gamma(x) for x in xs]
        assert all(b >= a for a, b in zip(ys, ys[1:]))

    def test_gamma_brightens_the_midtones(self):
        """The whole point of the curve: linear 0.2 must map well above 0.2."""
        assert _gamma(0.2) > 0.4


class TestClamping:
    """Out-of-gamut Oklch coordinates are common — most of the Oklch cylinder
    is outside sRGB — so the conversion clamps rather than returning
    nonsense. These pin that it clamps, and that it clamps to the right
    interval."""

    def test_high_chroma_stays_in_gamut(self):
        for h in range(0, 360, 15):
            r, g, b = oklch_to_linear_rgb(0.68, 0.9, float(h))
            for c in (r, g, b):
                assert 0.0 <= c <= 1.0

    def test_lightness_above_one_clamps(self):
        assert oklch_to_linear_rgb(2.0, 0.0, 0.0) == (1.0, 1.0, 1.0)

    def test_negative_lightness_clamps(self):
        assert oklch_to_linear_rgb(-1.0, 0.0, 0.0) == (0.0, 0.0, 0.0)

    def test_srgb_output_is_in_the_unit_interval(self):
        for L in (0.0, 0.3, 0.68, 1.0):
            for h in range(0, 360, 30):
                for c in oklch_to_srgb(L, 0.4, float(h)):
                    assert 0.0 <= c <= 1.0


# ── part_color_from_hue ──────────────────────────────────────────────────────

class TestPartColour:

    def test_defaults_match_the_documented_material_look(self):
        # L=0.68, C=0.12 — the values the module docstring commits to for
        # CAD part colours.
        assert part_color_from_hue(30.0) == oklch_to_srgb(0.68, 0.12, 30.0)

    def test_overrides_reach_the_conversion(self):
        assert part_color_from_hue(30.0, L=0.4, C=0.05) == oklch_to_srgb(0.4, 0.05, 30.0)

    @pytest.mark.parametrize('h', range(0, 360, 20))
    def test_every_hue_gives_a_usable_albedo(self, h):
        """A PBR albedo outside [0,1] is a rendering bug that only shows up
        on one part at one angle, so it is worth checking the whole circle."""
        r, g, b = part_color_from_hue(float(h))
        for c in (r, g, b):
            assert 0.0 <= c <= 1.0
        assert max(r, g, b) > 0.1, 'default lightness should not be near-black'

    def test_distinct_hues_give_distinct_colours(self):
        seen = {part_color_from_hue(float(h)) for h in range(0, 360, 10)}
        assert len(seen) == 36


# ── hue_to_css_hex ───────────────────────────────────────────────────────────

class TestCssHex:

    @pytest.mark.parametrize('h', range(0, 360, 15))
    def test_shape_is_a_css_colour(self, h):
        s = hue_to_css_hex(float(h))
        assert len(s) == 7
        assert s[0] == '#'
        int(s[1:], 16)          # raises if not hex

    def test_matches_the_conversion_it_wraps(self):
        r, g, b = oklch_to_srgb(0.68, 0.12, 200.0)
        assert hue_to_css_hex(200.0) == '#{:02x}{:02x}{:02x}'.format(
            round(r * 255), round(g * 255), round(b * 255))

    def test_black_and_white_ends(self):
        """White is the case that caught the third defect in this module:
        `_gamma(1.0)` is 0.9999999999999999, so the old `int(c * 255)`
        truncated 254.99… to 254 and pure white came out `#fefefe`."""
        assert hue_to_css_hex(0.0, L=0.0, C=0.0) == '#000000'
        assert hue_to_css_hex(0.0, L=1.0, C=0.0) == '#ffffff'

    def test_quantisation_rounds_rather_than_truncating(self):
        """Truncation biases every channel down by up to one level. Checked
        on the channel value, not just on white, so a partial fix fails."""
        for h in range(0, 360, 7):
            expected = tuple(round(c * 255) for c in oklch_to_srgb(0.68, 0.12, float(h)))
            got = tuple(int(hue_to_css_hex(float(h))[i:i + 2], 16)
                        for i in (1, 3, 5))
            assert got == expected, f'hue {h}: {got} != {expected}'


# ── random_part_hue: the two defects this file found ─────────────────────────

class TestSeededHueIsStable:
    """`Part.__init__` calls `random_part_hue(seed=name)` for every part
    that does not set a hue, so an unstable seeded hue means every part in
    the viewport changes colour on every run.

    It did. `hash()` on a str is randomised per process (PEP 456) unless
    PYTHONHASHSEED is set, which Kenforma never sets — three runs of
    `random_part_hue('bracket')` gave 0.0, 224.0, 0.0. The in-process test
    below cannot catch that on its own, which is why the subprocess one
    exists.
    """

    def test_stable_within_a_process(self):
        assert random_part_hue('bracket') == random_part_hue('bracket')

    def test_stable_across_processes(self):
        """The test that would have caught the original bug. Two fresh
        interpreters, each with its own hash seed."""
        code = (
            'from kenforma.color.oklch import random_part_hue;'
            "print(repr(random_part_hue('bracket')))"
        )
        runs = [
            subprocess.run([sys.executable, '-c', code],
                           capture_output=True, text=True, check=True,
                           cwd=str(_repo_root())).stdout.strip()
            for _ in range(3)
        ]
        assert len(set(runs)) == 1, f'hue differs between processes: {runs}'
        assert runs[0] == repr(random_part_hue('bracket'))

    def test_different_seeds_give_different_hues(self):
        assert random_part_hue('bracket') != random_part_hue('flange')

    def test_seedless_is_random(self):
        """Without a seed the caller asked for random, and should get it."""
        assert len({random_part_hue() for _ in range(20)}) > 1

    @pytest.mark.parametrize('seed', ['', 'a', 'bracket', 'a much longer part name',
                                      'unicode: Ø ström', '123'])
    def test_in_range_for_any_seed(self, seed):
        h = random_part_hue(seed)
        assert 0.0 <= h < 360.0


class TestSeededHueIsWellSpread:
    """The second defect. The old implementation multiplied a 63-bit hash by
    137.508 in float64, which threw away the low bits: with PYTHONHASHSEED=0,
    forty distinct part names produced 24 distinct hues, every one a multiple
    of 8°, one value shared by five names — the opposite of the separation
    the docstring claimed the golden angle was providing."""

    def test_forty_names_give_forty_hues(self):
        names = [f'part_{i}' for i in range(40)]
        hues = [random_part_hue(n) for n in names]
        assert len(set(hues)) == 40

    def test_hues_are_not_quantised_onto_a_grid(self):
        """The old values were all multiples of 8. Any grid coarse enough to
        collide names is worth failing on."""
        hues = [random_part_hue(f'part_{i}') for i in range(60)]
        assert sum(1 for h in hues if abs(h - round(h)) < 1e-9) < 5

    def test_spread_over_the_whole_circle(self):
        """Not a uniformity proof — a smoke test that no quadrant is empty,
        which is what a broken hash-to-hue map looks like."""
        hues = [random_part_hue(f'part_{i}') for i in range(200)]
        quadrants = {int(h // 90) for h in hues}
        assert quadrants == {0, 1, 2, 3}

    def test_a_part_keeps_its_colour(self):
        """The property the whole fix is for, stated at the level a user
        would notice it."""
        from kenforma.part import Part
        from kenforma.units import UnitSystem

        units = UnitSystem()
        a = Part(units=units, name='rocker')
        b = Part(units=units, name='rocker')
        assert a.material.color_hue == b.material.color_hue


def _repo_root():
    from pathlib import Path
    return Path(__file__).resolve().parent.parent


# ── Consistency between the two entry points ─────────────────────────────────

class TestLayering:

    @pytest.mark.parametrize('h', [0.0, 90.0, 180.0, 270.0])
    def test_srgb_is_gamma_of_linear(self, h):
        lin = oklch_to_linear_rgb(0.68, 0.12, h)
        srgb = oklch_to_srgb(0.68, 0.12, h)
        for a, b in zip(srgb, (_gamma(c) for c in lin)):
            assert abs(a - b) < 1e-15

    def test_srgb_is_brighter_than_linear(self):
        """Gamma only ever brightens in [0,1], so this holds channel-wise and
        catches the two being swapped at a call site."""
        lin = oklch_to_linear_rgb(0.5, 0.1, 200.0)
        srgb = oklch_to_srgb(0.5, 0.1, 200.0)
        assert all(s >= lv - 1e-15 for s, lv in zip(srgb, lin))

    def test_hue_angle_convention_matches_the_docstring(self):
        """The module docstring says red≈30°, green≈140°, blue≈265°. If the
        sine and cosine were swapped these would rotate and nobody would
        notice until a part came out the wrong colour."""
        red = oklch_to_srgb(0.68, 0.15, 30.0)
        green = oklch_to_srgb(0.68, 0.15, 140.0)
        blue = oklch_to_srgb(0.68, 0.15, 265.0)
        assert red.index(max(red)) == 0
        assert green.index(max(green)) == 1
        assert blue.index(max(blue)) == 2


class TestRegressionOnMath:
    """Guards against a well-meaning refactor of the transform constants."""

    def test_hue_zero_is_warmer_than_hue_180(self):
        r0, _, b0 = oklch_to_srgb(0.68, 0.12, 0.0)
        r180, _, b180 = oklch_to_srgb(0.68, 0.12, 180.0)
        assert r0 > r180
        assert b180 > b0

    def test_chroma_moves_away_from_grey(self):
        grey = oklch_to_srgb(0.68, 0.0, 30.0)
        for C in (0.04, 0.08, 0.12):
            col = oklch_to_srgb(0.68, C, 30.0)
            spread = max(col) - min(col)
            assert spread > max(grey) - min(grey)

    def test_math_module_is_the_only_trig_dependency(self):
        """oklch.py is on the cheap side of the coverage list precisely
        because it has no heavy imports; keep it that way."""
        import kenforma.color.oklch as mod
        assert mod.math is math
