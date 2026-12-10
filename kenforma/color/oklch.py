"""
kenforma.color.oklch
====================
Oklch color space utilities for perceptually uniform part colors.

Oklch is a polar form of Oklab — perceptually uniform, so equal
steps in L/C/h look equally different to human vision.

Coordinates:
    L  — lightness  0..1  (0=black, 1=white)
    C  — chroma     0..~0.4  (0=gray, higher=more saturated)
    h  — hue        0..360°  (red=30°, yellow=90°, green=140°,
                               cyan=195°, blue=265°, purple=315°)

For CAD part colors, we use:
    L = 0.68   — bright enough to see detail, not washed out
    C = 0.12   — saturated but reads as a real material
    h = random — varied per part, stable per name (hash-based)
"""

from __future__ import annotations
import hashlib
import math
import random


def oklch_to_linear_rgb(L: float, C: float, h_deg: float) -> tuple[float,float,float]:
    """Convert Oklch → linear sRGB (before gamma correction)."""
    h = math.radians(h_deg)
    # Oklch → Oklab
    a = C * math.cos(h)
    b = C * math.sin(h)
    # Oklab → linear sRGB
    l_ = L + 0.3963377774*a + 0.2158037573*b
    m_ = L - 0.1055613458*a - 0.0638541728*b
    s_ = L - 0.0894841775*a - 1.2914855480*b
    l3 = l_**3; m3 = m_**3; s3 = s_**3
    r =  4.0767416621*l3 - 3.3077115913*m3 + 0.2309699292*s3
    g = -1.2684380046*l3 + 2.6097574011*m3 - 0.3413193965*s3
    bv = -0.0041960863*l3 - 0.7034186147*m3 + 1.7076147010*s3
    return (
        max(0.0, min(1.0, r)),
        max(0.0, min(1.0, g)),
        max(0.0, min(1.0, bv)),
    )


def _gamma(c: float) -> float:
    """Linear → sRGB gamma correction."""
    if c <= 0.0031308:
        return 12.92 * c
    return 1.055 * (c ** (1.0/2.4)) - 0.055


def oklch_to_srgb(L: float, C: float, h_deg: float) -> tuple[float,float,float]:
    """Convert Oklch → sRGB [0,1]. Safe for use as PBR albedo."""
    r, g, b = oklch_to_linear_rgb(L, C, h_deg)
    return _gamma(r), _gamma(g), _gamma(b)


def part_color_from_hue(h_deg: float,
                        L: float = 0.68,
                        C: float = 0.12) -> tuple[float,float,float]:
    """
    Generate a PBR albedo from a hue angle.

    Default L=0.68, C=0.12 gives muted material-like colors that
    work well under the 3-light studio rig:
      - High enough lightness to show shadows and specular highlights
      - Low enough chroma to not look like plastic toy colors
    """
    return oklch_to_srgb(L, C, h_deg)


def random_part_hue(seed: str | None = None) -> float:
    """
    Return a hue angle in [0, 360).

    With a seed, the hue is deterministic for that string and stable
    across processes, machines and Python versions — which is what a part
    colour has to be, since ``Part.__init__`` calls this with the part's
    name for every part that does not set a hue explicitly. Without a
    seed, the hue is genuinely random.

    Why not ``hash()``
    ------------------
    This used to be ``(abs(hash(seed)) * 137.508) % 360.0``, and its
    docstring promised the same stability this one does. It did not have
    it, for two independent reasons, and both were visible to users:

    1. **CPython randomises ``hash()`` for str per process** (PEP 456),
       unless ``PYTHONHASHSEED`` is set, which Kenforma never sets. So
       every part changed colour on every run. Measured: three runs of
       ``random_part_hue('bracket')`` gave 0.0, 224.0, 0.0.

    2. **The golden-angle multiply destroyed what precision was left.**
       137.508 is the right constant for spreading a *sequence* — index i
       at ``i * 137.508`` — and does nothing for a hash, which is already
       uniform. Multiplying a 63-bit integer by a float64 loses the low
       bits, so the results quantised onto a coarse grid: with
       ``PYTHONHASHSEED=0``, forty distinct part names produced 24
       distinct hues, every one a multiple of 8°, one value shared by
       five names. That is the opposite of the visual separation the
       docstring claimed.

    blake2b is stable by construction and its digest is uniform, so
    scaling it onto the circle needs no help from the golden angle.
    """
    if seed is None:
        return random.uniform(0, 360)
    digest = hashlib.blake2b(str(seed).encode('utf-8'), digest_size=8).digest()
    return int.from_bytes(digest, 'big') / 2.0 ** 64 * 360.0


def _to_8bit(c: float) -> int:
    """
    Quantise one sRGB channel in [0, 1] to 0..255.

    Rounds, and does not truncate. `int(c * 255)` biases every channel down
    by up to one level, and on white it is visibly wrong: `_gamma(1.0)`
    comes back as 0.9999999999999999 rather than 1.0, so `int(254.99…)` is
    254 and pure white rendered as `#fefefe`.
    """
    return min(255, max(0, round(c * 255)))


def hue_to_css_hex(h_deg: float, L: float = 0.68, C: float = 0.12) -> str:
    """Convert hue to #rrggbb hex string for display."""
    r, g, b = oklch_to_srgb(L, C, h_deg)
    return '#{:02x}{:02x}{:02x}'.format(_to_8bit(r), _to_8bit(g), _to_8bit(b))
