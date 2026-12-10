"""Section-cap look. One frozen config, uploaded as uniforms.

The UX seat owns these numbers. SOLID and shaded-with-edges both use
``SECTION_STYLE_SHADED`` (fill, hatch, one outline). Wireframe and
hidden-line use ``SECTION_STYLE_EDGES`` (outline only).

The 3D shader does not draw a separate silhouette stroke on ordinary
faces — the silhouette is the shaded surface against the background —
so the cap outline uses ``edge_rgb`` at ``outline_px`` device pixels.
That is the one edge colour and weight for the cut loop.
"""

from __future__ import annotations

from dataclasses import dataclass

from kenforma.ui.theme import EDGE_STROKE_PX


@dataclass(frozen=True)
class SectionCap:
    """Look knobs for a section cap. Fed to the shader as uniforms."""

    darken: float = 0.20
    """Mix this fraction of the body colour toward black, in linear RGB."""

    dark_lstar: float = 25.0
    """Below this CIELAB L*, lighten instead of darkening."""

    lighten: float = 0.15
    """Mix this fraction toward white when the dark-body guard fires."""

    hatch: bool = True
    pitch_px: float = 8.0
    """Screen pixels at 1x. The shader multiplies by devicePixelRatio."""

    line_px: float = 1.0
    line_darken: float = 0.35
    """Further mix of the cap colour toward black, for the hatch line."""

    line_alpha: float = 0.6
    alternate_angle: bool = True
    outline_px: float = EDGE_STROKE_PX
    alpha_boost: float = 0.4
    """Hatch and outline alpha = min(1, body alpha + this)."""

    edge_rgb: tuple[float, float, float] = (0.10, 0.10, 0.12)
    """sRGB edge colour. Same stroke for the cap loop in every style."""


SECTION_CAP = SectionCap()

#: SOLID and shaded-with-edges.
SECTION_STYLE_SHADED = 0
#: Wireframe and hidden-line: no fill, no hatch, perimeter only.
SECTION_STYLE_EDGES = 1


def _srgb_channel_to_linear(c: float) -> float:
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def _lab_f(t: float) -> float:
    d = 6.0 / 29.0
    if t > d * d * d:
        return t ** (1.0 / 3.0)
    return t / (3.0 * d * d) + 4.0 / 29.0


def lstar(rgb: tuple[float, float, float]) -> float:
    """CIELAB L* of an sRGB colour. The shader's ``lStarOfLinear`` matches."""
    lin = tuple(_srgb_channel_to_linear(c) for c in rgb)
    y = (0.2126729 * lin[0] + 0.7151522 * lin[1] + 0.0721750 * lin[2])
    return 116.0 * _lab_f(y) - 16.0


def cap_fill_linear(
    rgb: tuple[float, float, float],
    cap: SectionCap = SECTION_CAP,
) -> tuple[float, float, float]:
    """Body sRGB → linear cap fill. Darken 20%, or lighten 15% if L* < 25."""
    lin = tuple(_srgb_channel_to_linear(c) for c in rgb)
    if lstar(rgb) < cap.dark_lstar:
        return tuple(c + (1.0 - c) * cap.lighten for c in lin)
    return tuple(c * (1.0 - cap.darken) for c in lin)


def shader_gamma(
    lin: tuple[float, float, float],
) -> tuple[float, float, float]:
    """The fragment shader's ``pow(c, 1/2.2)``, not the sRGB OETF."""
    return tuple(max(c, 0.0) ** (1.0 / 2.2) for c in lin)


def cap_mark_alpha(body_alpha: float, cap: SectionCap = SECTION_CAP) -> float:
    """Hatch and perimeter alpha. The fill keeps ``body_alpha``."""
    return min(1.0, body_alpha + cap.alpha_boost)


def hatch_angle_deg(body_index: int, cap: SectionCap = SECTION_CAP) -> float:
    """Even bodies 45°, odd bodies 135°, unless alternation is off."""
    if not cap.alternate_angle:
        return 45.0
    if body_index < 0:
        body_index = 0
    return 45.0 if (body_index % 2) == 0 else 135.0


def hatch_distance_px(
    frag_xy: tuple[float, float],
    origin_xy: tuple[float, float],
    angle_deg: float,
    pitch_px: float,
) -> float:
    """Pixels from ``frag`` to the nearest hatch line.

    The origin is the projected section-plane origin. Shifting the
    fragment and the origin by the same screen delta (a pan) leaves
    the distance unchanged. A screen-corner origin does not.
    """
    import math
    # Line direction is ``angle``; spacing is measured perpendicular.
    perp = math.radians(angle_deg + 90.0)
    px, py = math.cos(perp), math.sin(perp)
    coord = (frag_xy[0] - origin_xy[0]) * px + (frag_xy[1] - origin_xy[1]) * py
    pitch = max(pitch_px, 1e-6)
    m = coord % pitch
    if m < 0.0:
        m += pitch
    return min(m, pitch - m)
