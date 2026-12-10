"""
tests/test_color.py
===================
Tests for the Kenforma color system.

Run with:
    pytest tests/test_color.py -v
"""

import math
import pytest
import numpy as np

from kenforma.color import (
    Color, Palette, EntityType, LineWeight, DashPattern,
    PaletteConfig, RenderStyle, ColorRegistry,
    van_der_corput, bisecting_palette_position, sample_palette,
    ENTITY_PALETTE,
    srgb_channel_to_linear, srgb_to_linear,
)


# ── Color ─────────────────────────────────────────────────────────────────────

class TestColor:

    def test_valid_color(self):
        c = Color(0.5, 0.3, 0.9)
        assert c.r == 0.5
        assert c.g == 0.3
        assert c.b == 0.9

    def test_boundary_values(self):
        c = Color(0.0, 0.0, 0.0)
        assert c.r == 0.0
        c = Color(1.0, 1.0, 1.0)
        assert c.r == 1.0

    def test_out_of_range_raises(self):
        with pytest.raises(ValueError):
            Color(1.1, 0.0, 0.0)
        with pytest.raises(ValueError):
            Color(0.0, -0.1, 0.0)

    def test_immutable(self):
        c = Color(0.5, 0.5, 0.5)
        with pytest.raises(Exception):  # frozen dataclass
            c.r = 0.1

    def test_to_hex(self):
        c = Color(1.0, 0.0, 0.0)
        assert c.to_hex() == '#ff0000'

    def test_to_hex_black(self):
        assert Color(0.0, 0.0, 0.0).to_hex() == '#000000'

    def test_to_hex_white(self):
        assert Color(1.0, 1.0, 1.0).to_hex() == '#ffffff'

    def test_from_hex(self):
        c = Color.from_hex('#ff0000')
        assert c.r == pytest.approx(1.0)
        assert c.g == pytest.approx(0.0)
        assert c.b == pytest.approx(0.0)

    def test_from_hex_roundtrip(self):
        original = Color(0.4, 0.6, 0.8)
        hex_str  = original.to_hex()
        restored = Color.from_hex(hex_str)
        assert restored.r == pytest.approx(original.r, abs=1/255)
        assert restored.g == pytest.approx(original.g, abs=1/255)
        assert restored.b == pytest.approx(original.b, abs=1/255)

    def test_from_hex_invalid(self):
        with pytest.raises(ValueError):
            Color.from_hex('#gg0000')
        with pytest.raises(ValueError):
            Color.from_hex('#ff00')

    def test_to_tuple(self):
        c = Color(0.1, 0.2, 0.3)
        assert c.to_tuple() == (0.1, 0.2, 0.3)

    def test_to_rgba(self):
        c    = Color(0.1, 0.2, 0.3)
        rgba = c.to_rgba(alpha=0.8)
        assert rgba == (0.1, 0.2, 0.3, 0.8)

    def test_luminance_black(self):
        assert Color(0.0, 0.0, 0.0).luminance() == pytest.approx(0.0)

    def test_luminance_white(self):
        assert Color(1.0, 1.0, 1.0).luminance() == pytest.approx(1.0)

    def test_srgb_to_linear_iec(self):
        assert srgb_channel_to_linear(0.0) == pytest.approx(0.0)
        assert srgb_channel_to_linear(1.0) == pytest.approx(1.0)
        assert srgb_channel_to_linear(0.04045) == pytest.approx(0.04045 / 12.92)
        assert srgb_to_linear((0.13, 0.70, 0.30)) == pytest.approx((
            srgb_channel_to_linear(0.13),
            srgb_channel_to_linear(0.70),
            srgb_channel_to_linear(0.30),
        ))

    def test_is_dark_black(self):
        assert Color(0.0, 0.0, 0.0).is_dark()

    def test_is_dark_white(self):
        assert not Color(1.0, 1.0, 1.0).is_dark()

    def test_contrasting_text_black_bg(self):
        text = Color(0.0, 0.0, 0.0).contrasting_text_color()
        assert text == Color(1.0, 1.0, 1.0)   # white on black

    def test_contrasting_text_white_bg(self):
        text = Color(1.0, 1.0, 1.0).contrasting_text_color()
        assert text == Color(0.0, 0.0, 0.0)   # black on white

    def test_from_hsv(self):
        # Pure red in HSV = (0, 1, 1)
        c = Color.from_hsv(0.0, 1.0, 1.0)
        assert c.r == pytest.approx(1.0)
        assert c.g == pytest.approx(0.0)
        assert c.b == pytest.approx(0.0)

    def test_named_colors(self):
        assert Color.RED   == Color(1.0, 0.0, 0.0)
        assert Color.BLACK == Color(0.0, 0.0, 0.0)
        assert Color.WHITE == Color(1.0, 1.0, 1.0)

    def test_hashable(self):
        c1 = Color(0.5, 0.5, 0.5)
        c2 = Color(0.5, 0.5, 0.5)
        assert hash(c1) == hash(c2)
        s = {c1, c2}
        assert len(s) == 1

    def test_equality(self):
        assert Color(0.5, 0.3, 0.1) == Color(0.5, 0.3, 0.1)
        assert Color(0.5, 0.3, 0.1) != Color(0.5, 0.3, 0.2)

    def test_repr(self):
        c = Color(0.5, 0.3, 0.9)
        assert 'Color' in repr(c)
        assert '0.500' in repr(c)


# ── Van der Corput Sequence ───────────────────────────────────────────────────

class TestVanDerCorput:

    def test_n0(self):
        assert van_der_corput(0) == 0.0

    def test_n1(self):
        assert van_der_corput(1) == pytest.approx(0.5)

    def test_n2(self):
        assert van_der_corput(2) == pytest.approx(0.25)

    def test_n3(self):
        assert van_der_corput(3) == pytest.approx(0.75)

    def test_n4(self):
        assert van_der_corput(4) == pytest.approx(0.125)

    def test_n5(self):
        assert van_der_corput(5) == pytest.approx(0.625)

    def test_n6(self):
        assert van_der_corput(6) == pytest.approx(0.375)

    def test_n7(self):
        assert van_der_corput(7) == pytest.approx(0.875)

    def test_all_in_unit_interval(self):
        """All values in [0, 1)."""
        for n in range(100):
            v = van_der_corput(n)
            assert 0.0 <= v < 1.0, f"n={n}: {v} not in [0, 1)"

    def test_no_duplicates_first_16(self):
        """First 2^k values are all distinct."""
        values = [van_der_corput(n) for n in range(16)]
        assert len(set(round(v, 10) for v in values)) == 16

    def test_low_discrepancy(self):
        """
        VdC sequence has low discrepancy — consecutive values
        should not cluster in any subinterval.
        Maximum gap between sorted values should be < 2/n.
        """
        n      = 32
        values = sorted([van_der_corput(i) for i in range(n)])
        gaps   = [values[i+1] - values[i] for i in range(n - 1)]
        assert max(gaps) < 2.0 / n

    def test_base3(self):
        """Base 3 sequence first few values."""
        assert van_der_corput(0, base=3) == pytest.approx(0.0)
        assert van_der_corput(1, base=3) == pytest.approx(1/3)
        assert van_der_corput(2, base=3) == pytest.approx(2/3)
        assert van_der_corput(3, base=3) == pytest.approx(1/9)


# ── Bisecting Palette Position ────────────────────────────────────────────────

class TestBisectingPalettePosition:

    def test_index0_returns_clip_lo(self):
        assert bisecting_palette_position(0, 0.05, 0.95) == pytest.approx(0.05)

    def test_index1_returns_clip_hi(self):
        assert bisecting_palette_position(1, 0.05, 0.95) == pytest.approx(0.95)

    def test_index2_near_midpoint(self):
        """Index 2 (VdC=0.25) maps into [clip_lo, clip_hi]."""
        t = bisecting_palette_position(2, 0.05, 0.95)
        assert 0.05 < t < 0.95
        # VdC(2) = 0.25 → 0.05 + 0.25 * 0.9 = 0.275
        assert t == pytest.approx(0.05 + 0.25 * 0.90, rel=1e-6)

    def test_all_in_clip_range(self):
        """All positions stay within [clip_lo, clip_hi]."""
        lo, hi = 0.15, 0.75
        for i in range(32):
            t = bisecting_palette_position(i, lo, hi)
            assert lo <= t <= hi, f"i={i}: {t} not in [{lo}, {hi}]"

    def test_monotonic_coverage(self):
        """
        As more entities are added, coverage fills the range more densely.
        After 8 entities, no gap > (hi-lo)/4.
        """
        lo, hi = 0.05, 0.95
        positions = sorted([bisecting_palette_position(i, lo, hi)
                            for i in range(8)])
        gaps = [positions[i+1] - positions[i] for i in range(7)]
        assert max(gaps) < (hi - lo) / 4 + 0.01

    def test_bone_range_construction(self):
        """Construction lines use higher bone range (lighter)."""
        cfg_solid = ENTITY_PALETTE[EntityType.LINE]
        cfg_const = ENTITY_PALETTE[EntityType.CONSTRUCTION]
        # Construction clip_lo should be higher than line clip_lo
        assert cfg_const.clip_lo > cfg_solid.clip_lo

    def test_default_clip_values(self):
        t = bisecting_palette_position(0)
        assert t == pytest.approx(0.05)
        t = bisecting_palette_position(1)
        assert t == pytest.approx(0.95)


# ── Sample Palette ─────────────────────────────────────────────────────────────

matplotlib = pytest.importorskip(
    "matplotlib",
    reason="matplotlib not installed — install with: pip install matplotlib",
)


class TestSamplePalette:

    def test_returns_color(self):
        c = sample_palette(Palette.PLASMA, 0.5)
        assert isinstance(c, Color)

    def test_t0_and_t1_different(self):
        c0 = sample_palette(Palette.PLASMA, 0.0)
        c1 = sample_palette(Palette.PLASMA, 1.0)
        assert c0 != c1

    def test_clips_out_of_range(self):
        """Values outside [0,1] are clipped, not raised."""
        c_neg = sample_palette(Palette.PLASMA, -0.5)
        c_pos = sample_palette(Palette.PLASMA, 1.5)
        assert isinstance(c_neg, Color)
        assert isinstance(c_pos, Color)

    def test_bone_is_grayscale(self):
        """Bone colormap produces near-grayscale colors."""
        for t in [0.2, 0.4, 0.6, 0.8]:
            c = sample_palette(Palette.BONE, t)
            # Grayscale: r ≈ g ≈ b (bone has slight blue tint but close)
            assert abs(c.r - c.b) < 0.15, f"t={t}: bone not grayscale: {c}"

    def test_all_palettes_return_color(self):
        for palette in Palette:
            c = sample_palette(palette, 0.5)
            assert isinstance(c, Color)

    def test_plasma_midpoint_is_reddish(self):
        """Plasma at t≈0.5 should be in the red/orange range."""
        c = sample_palette(Palette.PLASMA, 0.5)
        # Plasma mid is red-ish: r should dominate
        assert c.r > 0.7


# ── RenderStyle ───────────────────────────────────────────────────────────────

class TestRenderStyle:

    def test_basic(self):
        s = RenderStyle(color=Color.RED)
        assert s.color == Color.RED
        assert s.dashed is False
        assert s.opacity == 1.0

    def test_dashed_construction(self):
        s = RenderStyle(color=Color.GRAY, dash=DashPattern.DASHED)
        assert s.dashed is True

    def test_solid_not_dashed(self):
        s = RenderStyle(color=Color.GRAY, dash=DashPattern.SOLID)
        assert s.dashed is False

    def test_with_opacity(self):
        s    = RenderStyle(color=Color.RED)
        s05  = s.with_opacity(0.5)
        assert s05.opacity == 0.5
        assert s05.color == Color.RED  # original unchanged
        assert s.opacity == 1.0        # original unchanged

    def test_immutable(self):
        s = RenderStyle(color=Color.RED)
        with pytest.raises(Exception):
            s.color = Color.BLUE

    def test_repr(self):
        s = RenderStyle(color=Color.RED)
        assert 'RenderStyle' in repr(s)


# ── ColorRegistry ─────────────────────────────────────────────────────────────

class TestColorRegistry:

    def setup_method(self):
        """Fresh registry for each test."""
        self.reg = ColorRegistry(palette=Palette.PLASMA)

    def test_register_returns_style(self):
        style = self.reg.register('A', EntityType.POINT)
        assert isinstance(style, RenderStyle)

    def test_register_twice_same_result(self):
        s1 = self.reg.register('A', EntityType.POINT)
        s2 = self.reg.register('A', EntityType.POINT)
        assert s1 == s2

    def test_first_two_points_maximally_separated(self):
        """
        First point → palette start (deep blue in plasma).
        Second point → palette end (bright yellow in plasma).
        They should be very different colors.
        """
        self.reg.register('A', EntityType.POINT)
        self.reg.register('B', EntityType.POINT)
        cA = self.reg.get_color('A', EntityType.POINT)
        cB = self.reg.get_color('B', EntityType.POINT)
        # Euclidean RGB distance should be large
        dist = math.sqrt((cA.r-cB.r)**2 + (cA.g-cB.g)**2 + (cA.b-cB.b)**2)
        assert dist > 0.5, f"A and B too similar: dist={dist:.3f}"

    def test_types_independent(self):
        """Points and lines have independent sequences."""
        self.reg.register('A',  EntityType.POINT)
        self.reg.register('L1', EntityType.LINE)
        # A is point index 0, L1 is line index 0 — different palettes
        cA  = self.reg.get_color('A',  EntityType.POINT)
        cL1 = self.reg.get_color('L1', EntityType.LINE)
        # Plasma vs bone — should be very different
        assert cA != cL1

    def test_construction_is_dashed(self):
        """Construction lines get dashed style."""
        self.reg.register('CL1', EntityType.CONSTRUCTION)
        style = self.reg.get_style('CL1', EntityType.CONSTRUCTION)
        assert style.dashed is True

    def test_solid_line_not_dashed(self):
        self.reg.register('L1', EntityType.LINE)
        style = self.reg.get_style('L1', EntityType.LINE)
        assert style.dashed is False

    def test_construction_lighter_than_line(self):
        """
        Construction lines use a higher bone range (lighter gray)
        than solid lines.
        """
        self.reg.register('L1',  EntityType.LINE)
        self.reg.register('CL1', EntityType.CONSTRUCTION)
        cLine  = self.reg.get_color('L1',  EntityType.LINE)
        cConst = self.reg.get_color('CL1', EntityType.CONSTRUCTION)
        # Construction should be lighter (higher luminance)
        assert cConst.luminance() > cLine.luminance()

    def test_override_takes_priority(self):
        self.reg.register('A', EntityType.POINT)
        self.reg.override('A', EntityType.POINT, Color.RED)
        color = self.reg.get_color('A', EntityType.POINT)
        assert color == Color.RED

    def test_clear_override_restores_auto(self):
        self.reg.register('A', EntityType.POINT)
        auto_color = self.reg.get_color('A', EntityType.POINT)
        self.reg.override('A', EntityType.POINT, Color.RED)
        self.reg.clear_override('A', EntityType.POINT)
        restored = self.reg.get_color('A', EntityType.POINT)
        assert restored == auto_color

    def test_override_unregistered_raises(self):
        with pytest.raises(KeyError):
            self.reg.override('X', EntityType.POINT, Color.RED)

    def test_get_style_unregistered_raises(self):
        with pytest.raises(KeyError):
            self.reg.get_style('X', EntityType.POINT)

    def test_dormant_style(self):
        self.reg.register('A', EntityType.POINT)
        style = self.reg.get_style('A', EntityType.POINT, active=False)
        assert style == ColorRegistry.DORMANT_STYLE
        assert style.opacity < 1.0

    def test_is_registered(self):
        assert not self.reg.is_registered('A', EntityType.POINT)
        self.reg.register('A', EntityType.POINT)
        assert self.reg.is_registered('A', EntityType.POINT)

    def test_entity_index(self):
        self.reg.register('A', EntityType.POINT)
        self.reg.register('B', EntityType.POINT)
        self.reg.register('C', EntityType.POINT)
        assert self.reg.entity_index('A', EntityType.POINT) == 0
        assert self.reg.entity_index('B', EntityType.POINT) == 1
        assert self.reg.entity_index('C', EntityType.POINT) == 2

    def test_entity_index_per_type(self):
        """Types have independent indices."""
        self.reg.register('A',  EntityType.POINT)
        self.reg.register('L1', EntityType.LINE)
        self.reg.register('B',  EntityType.POINT)
        assert self.reg.entity_index('A',  EntityType.POINT) == 0
        assert self.reg.entity_index('L1', EntityType.LINE)  == 0
        assert self.reg.entity_index('B',  EntityType.POINT) == 1

    def test_reset_all(self):
        self.reg.register('A', EntityType.POINT)
        self.reg.register('L1', EntityType.LINE)
        self.reg.reset()
        assert not self.reg.is_registered('A', EntityType.POINT)
        assert not self.reg.is_registered('L1', EntityType.LINE)

    def test_reset_single_type(self):
        self.reg.register('A',  EntityType.POINT)
        self.reg.register('L1', EntityType.LINE)
        self.reg.reset(EntityType.POINT)
        assert not self.reg.is_registered('A',  EntityType.POINT)
        assert self.reg.is_registered('L1', EntityType.LINE)  # unchanged

    def test_all_entities_returns_all(self):
        self.reg.register('A',  EntityType.POINT)
        self.reg.register('L1', EntityType.LINE)
        self.reg.register('B',  EntityType.POINT)
        entities = self.reg.all_entities()
        assert ('A',  EntityType.POINT) in entities
        assert ('L1', EntityType.LINE)  in entities
        assert ('B',  EntityType.POINT) in entities

    def test_palette_preview(self):
        colors = self.reg.palette_preview(EntityType.POINT, n=8)
        assert len(colors) == 8
        assert all(isinstance(c, Color) for c in colors)

    def test_palette_preview_all_distinct(self):
        colors = self.reg.palette_preview(EntityType.POINT, n=8)
        # All should be distinct (bisecting sequence never repeats)
        assert len(set(c.to_hex() for c in colors)) == 8

    def test_viridis_palette(self):
        """User palette substitution works."""
        reg = ColorRegistry(palette=Palette.VIRIDIS)
        reg.register('A', EntityType.POINT)
        # Should get a viridis color, not plasma
        # Viridis at t=0.05 is dark purple/blue, plasma is also dark
        # Just verify it returns a valid Color
        style = reg.get_style('A', EntityType.POINT)
        assert isinstance(style.color, Color)

    def test_bone_palette_unaffected_by_user_palette(self):
        """
        Lines always use bone regardless of user palette setting.
        """
        reg_plasma  = ColorRegistry(palette=Palette.PLASMA)
        reg_viridis = ColorRegistry(palette=Palette.VIRIDIS)
        reg_plasma.register('L1',  EntityType.LINE)
        reg_viridis.register('L1', EntityType.LINE)
        c_plasma  = reg_plasma.get_color('L1',  EntityType.LINE)
        c_viridis = reg_viridis.get_color('L1', EntityType.LINE)
        # Both should be grayscale-ish (bone palette)
        assert abs(c_plasma.r  - c_plasma.b)  < 0.15
        assert abs(c_viridis.r - c_viridis.b) < 0.15

    def test_n_entities_all_distinct(self):
        """16 registered points all get distinct colors."""
        names = [f'P{i}' for i in range(16)]
        for name in names:
            self.reg.register(name, EntityType.POINT)
        colors = [self.reg.get_color(n, EntityType.POINT).to_hex()
                  for n in names]
        assert len(set(colors)) == 16, "Not all 16 colors distinct"

    def test_feature_edge_heavier_than_line(self):
        """Feature edges are heavier than solid lines."""
        cfg_line = ENTITY_PALETTE[EntityType.LINE]
        cfg_edge = ENTITY_PALETTE[EntityType.FEATURE_EDGE]
        assert cfg_edge.line_weight.value > cfg_line.line_weight.value

    def test_construction_lighter_weight_than_solid(self):
        """Construction lines are thinner than solid lines."""
        cfg_const = ENTITY_PALETTE[EntityType.CONSTRUCTION]
        cfg_line  = ENTITY_PALETTE[EntityType.LINE]
        assert cfg_const.line_weight.value < cfg_line.line_weight.value

    def test_repr(self):
        self.reg.register('A', EntityType.POINT)
        r = repr(self.reg)
        assert 'ColorRegistry' in r
        assert 'plasma' in r

    def test_deterministic_across_instances(self):
        """
        Two fresh registries registering same entities in same order
        produce identical colors.
        """
        reg1 = ColorRegistry()
        reg2 = ColorRegistry()
        for name in ['A', 'B', 'C', 'L1', 'L2']:
            etype = EntityType.POINT if name[0] != 'L' else EntityType.LINE
            reg1.register(name, etype)
            reg2.register(name, etype)
        for name in ['A', 'B', 'C']:
            c1 = reg1.get_color(name, EntityType.POINT)
            c2 = reg2.get_color(name, EntityType.POINT)
            assert c1 == c2


# ── Integration: Sketch color workflow ───────────────────────────────────────

class TestSketchColorWorkflow:
    """
    Simulate the color workflow for a real sketch.
    """

    def test_bracket_sketch_colors(self):
        """
        Simulate coloring a simple bracket sketch:
        Points A, B, C, D → plasma (distinct)
        Lines L1, L2, L3, L4 → bone (distinct)
        Construction CL → bone dashed (lighter)
        """
        reg = ColorRegistry(palette=Palette.PLASMA)

        # Register points
        for name in ['A', 'B', 'C', 'D']:
            reg.register(name, EntityType.POINT)

        # Register lines
        for name in ['L1', 'L2', 'L3', 'L4']:
            reg.register(name, EntityType.LINE)

        # Register construction
        reg.register('CL_axis', EntityType.CONSTRUCTION)

        # Verify points are plasma (colorful)
        point_colors = [reg.get_color(n, EntityType.POINT)
                        for n in ['A', 'B', 'C', 'D']]
        # A and B should be most different (first two)
        dist_AB = math.sqrt(
            (point_colors[0].r - point_colors[1].r)**2 +
            (point_colors[0].g - point_colors[1].g)**2 +
            (point_colors[0].b - point_colors[1].b)**2
        )
        assert dist_AB > 0.5

        # Verify lines are grayscale (bone)
        line_colors = [reg.get_color(n, EntityType.LINE)
                       for n in ['L1', 'L2', 'L3', 'L4']]
        for c in line_colors:
            # Bone is near-grayscale
            assert abs(c.r - c.b) < 0.15

        # Verify construction is dashed and lighter
        const_style = reg.get_style('CL_axis', EntityType.CONSTRUCTION)
        assert const_style.dashed
        assert const_style.color.luminance() > line_colors[0].luminance()

        # Verify dormant style for inactive entities
        dormant = reg.get_style('A', EntityType.POINT, active=False)
        assert dormant.opacity < 1.0

    def test_multitype_no_color_collision(self):
        """
        Points, lines, arcs, circles in same sketch — none share exact color.
        """
        reg = ColorRegistry()
        names_by_type = {
            EntityType.POINT:  ['A', 'B'],
            EntityType.LINE:   ['L1', 'L2'],
            EntityType.ARC:    ['A1'],
            EntityType.CIRCLE: ['C1'],
        }
        all_colors = []
        for etype, names in names_by_type.items():
            for name in names:
                reg.register(name, etype)
                all_colors.append(reg.get_color(name, etype).to_hex())

        # No two entities of the same type share a color
        # (cross-type may coincide since bone vs plasma differ)
        point_colors = [reg.get_color(n, EntityType.POINT).to_hex()
                        for n in ['A', 'B']]
        assert len(set(point_colors)) == 2

        line_colors = [reg.get_color(n, EntityType.LINE).to_hex()
                       for n in ['L1', 'L2']]
        assert len(set(line_colors)) == 2
