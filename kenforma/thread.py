"""
kenforma.thread
===============
Fastener thread specifications.

Looks up standard thread specs by name and returns the dimensions a CAD
feature needs:

    - major_dia   outer thread diameter (nominal D)
    - minor_dia   thread root diameter (used for visual rendering of
                  threaded portions)
    - pitch       distance between adjacent thread crests
    - tap_drill   recommended pre-drill diameter for cutting a tapped hole
                  (75 percent thread engagement). ISO metric at the
                  default engagement returns the stocked shop drill
                  (D - P rule, e.g. M8x1.25 6.8 mm). UN/BSP and
                  non-default engagement remain Machinery's Handbook
                  formula values — NOT rounded to standard drill sizes.
    - tpi         threads per inch (UN/BSP) or None (metric)
    - standard    'UN' | 'ISO' | 'BSP' | 'PIPE_PARALLEL'
    - profile     'V60' | 'V55' (60 deg for UN/ISO, 55 deg for BSP)

All dimensions are returned as plain floats in inches. Convert to mm with
``* 25.4`` if needed; pint Quantities are not used here so values can be
fed straight into ``math.fabs(...)`` constants in .kenforma files.

Usage
-----
    from kenforma.thread import thread_spec

    s = thread_spec('M8x1.25')
    print(s.major_dia, s.minor_dia, s.tap_drill, s.pitch)

    s = thread_spec('1/4-20')      # UNC
    s = thread_spec('1/4-28')      # UNF
    s = thread_spec('3/8-16 UNC')  # explicit
    s = thread_spec('G1/2')        # BSP parallel (1/2" pipe)

The recognised names cover:
    UN coarse:  #0-80 .. 4-4 (full B1.1 standard list)
    UN fine:    #0-80 .. 1-1/2-12
    Metric:     M1 .. M52 in coarse and common fine pitches
    BSP/G:      G1/16 .. G6 (parallel pipe)

Tap drill diameters are computed by the Machinery's Handbook formula:
    UN:    drill = major - 1.299 * pitch * (engagement / 100)
    ISO:   drill = major - 1.299 * pitch * (engagement / 100)
           (equivalently D - %·P/76.98; default 75% uses the shop table)
    BSP:   drill = major - 1.281 * pitch * (engagement / 100)   (55 deg)
The default engagement is 75 percent. Override via thread_spec(..., engagement=)
if the user has a specific spec.

Thread hand (``thread_hand(hand=..., left_handed=...)``) is authoring
metadata: ``'right'`` (default) or ``'left'``. Helical geometry is not
modelled; the stamp sits beside ``thread_spec`` on ``thread_hole`` /
``thread_bolt`` / tapped ``hole`` features.
"""

from __future__ import annotations

from typing import NamedTuple, Optional
import math
import re


# ── Spec record ───────────────────────────────────────────────────────────────

class ThreadSpec(NamedTuple):
    """Resolved thread spec, all dimensions in inches unless noted."""
    name:        str        # canonical form, e.g. 'M8x1.25' or '1/4-20'
    standard:    str        # 'UN' | 'ISO' | 'BSP' | 'PIPE_PARALLEL'
    profile:     str        # 'V60' | 'V55'
    major_dia:   float      # nominal outer diameter (in)
    minor_dia:   float      # root diameter (in)
    pitch:       float      # axial distance per turn (in)
    tap_drill:   float      # recommended drill diameter (in)
    tpi:         Optional[float]   # threads per inch, or None for metric

    @property
    def major_mm(self) -> float:
        return self.major_dia * 25.4

    @property
    def minor_mm(self) -> float:
        return self.minor_dia * 25.4

    @property
    def pitch_mm(self) -> float:
        return self.pitch * 25.4

    @property
    def tap_drill_mm(self) -> float:
        return self.tap_drill * 25.4


# ── UN coarse / fine TPI tables (ASME B1.1) ───────────────────────────────────
# major diameter in inches : (TPI_coarse, TPI_fine)
# Sizes #0..#12 are number sizes with major diameter = 0.060 + n * 0.013
# Larger sizes are fractional inches.
# Source: Machinery's Handbook 30th ed., ASME B1.1-2003.

_UN_TABLE: dict[float, tuple[Optional[int], Optional[int]]] = {
    # number-size threads
    0.0600: (None,   80),    # #0-80 (UNF only)
    0.0730: (64,     72),    # #1
    0.0860: (56,     64),    # #2
    0.0990: (48,     56),    # #3
    0.1120: (40,     48),    # #4
    0.1250: (40,     44),    # #5
    0.1380: (32,     40),    # #6
    0.1640: (32,     36),    # #8
    0.1900: (24,     32),    # #10
    0.2160: (24,     28),    # #12
    # fractional-inch threads
    0.2500: (20,     28),    # 1/4
    0.3125: (18,     24),    # 5/16
    0.3750: (16,     24),    # 3/8
    0.4375: (14,     20),    # 7/16
    0.5000: (13,     20),    # 1/2
    0.5625: (12,     18),    # 9/16
    0.6250: (11,     18),    # 5/8
    0.7500: (10,     16),    # 3/4
    0.8750: (9,      14),    # 7/8
    1.0000: (8,      12),    # 1
    1.0625: (None,   12),    # 1-1/16  (UNS — used in SAE J1926 ports)
    1.1250: (7,      12),    # 1-1/8
    1.1875: (None,   12),    # 1-3/16  (UNS — used in SAE J1926 ports)
    1.2500: (7,      12),    # 1-1/4
    1.3125: (None,   12),    # 1-5/16  (UNS — used in SAE J1926 ports)
    1.3750: (6,      12),    # 1-3/8
    1.5000: (6,      12),    # 1-1/2
    1.6250: (None,   12),    # 1-5/8   (UNS — used in SAE J1926 ports)
    1.7500: (5,      None),  # 1-3/4
    1.8750: (None,   12),    # 1-7/8   (UNS — used in SAE J1926 ports)
    2.0000: (4.5,    None),  # 2
    2.2500: (4.5,    None),  # 2-1/4
    2.5000: (4,      12),    # 2-1/2 (UNC + UNS 12-TPI for SAE J1926)
    2.7500: (4,      None),  # 2-3/4
    3.0000: (4,      None),  # 3
    3.2500: (4,      None),  # 3-1/4
    3.5000: (4,      None),  # 3-1/2
    3.7500: (4,      None),  # 3-3/4
    4.0000: (4,      None),  # 4
}


def _number_size_to_dia(n: int) -> float:
    """Convert a UN number size (#0..#12) to its major diameter in inches."""
    return round(0.060 + n * 0.013, 4)


# ── ISO 261 (metric) coarse + fine pitches ────────────────────────────────────
# Major diameter in mm : (pitch_coarse, [pitch_fine_1, pitch_fine_2, ...]) in mm
# Source: ISO 261:1998 General purpose metric screw threads.
# Only the first-choice diameters from ISO 261 Table 1 are listed; second- and
# third-choice diameters can be added later.

_ISO_TABLE: dict[float, tuple[float, list[float]]] = {
    1.0:  (0.25,  []),
    1.2:  (0.25,  []),
    1.6:  (0.35,  [0.20]),
    2.0:  (0.40,  [0.25]),
    2.5:  (0.45,  [0.35]),
    3.0:  (0.50,  [0.35]),
    4.0:  (0.70,  [0.50]),
    5.0:  (0.80,  [0.50]),
    6.0:  (1.00,  [0.75, 0.50]),
    8.0:  (1.25,  [1.00, 0.75]),
    10.0: (1.50,  [1.25, 1.00, 0.75]),
    12.0: (1.75,  [1.50, 1.25, 1.00]),
    14.0: (2.00,  [1.50, 1.25, 1.00]),
    16.0: (2.00,  [1.50, 1.00]),
    18.0: (2.50,  [2.00, 1.50, 1.00]),
    20.0: (2.50,  [2.00, 1.50, 1.00]),
    22.0: (2.50,  [2.00, 1.50, 1.00]),
    24.0: (3.00,  [2.00, 1.50, 1.00]),
    27.0: (3.00,  [2.00, 1.50, 1.00]),
    30.0: (3.50,  [2.00, 1.50, 1.00]),
    33.0: (3.50,  [2.00, 1.50]),
    36.0: (4.00,  [3.00, 2.00, 1.50]),
    39.0: (4.00,  [3.00, 2.00, 1.50]),
    42.0: (4.50,  [3.00, 2.00, 1.50]),
    45.0: (4.50,  [3.00, 2.00, 1.50]),
    48.0: (5.00,  [3.00, 2.00, 1.50]),
    52.0: (5.00,  [4.00, 3.00, 2.00, 1.50]),
}


# ── BSP parallel (ISO 228) — pipe-thread sizes ────────────────────────────────
# Designation : (OD_in_inches, TPI)
# Source: ISO 228-1, BS EN ISO 228-1.
# These are 55 deg Whitworth profile, parallel (not tapered like NPT).
# Designation is e.g. 'G1/2' for 1/2-inch BSP parallel.

_BSP_TABLE: dict[str, tuple[float, int]] = {
    '1/16':  (0.3041, 28),
    '1/8':   (0.3830, 28),
    '1/4':   (0.5180, 19),
    '3/8':   (0.6560, 19),
    '1/2':   (0.8250, 14),
    '5/8':   (0.9020, 14),
    '3/4':   (1.0410, 14),
    '7/8':   (1.1890, 14),
    '1':     (1.3090, 11),
    '1-1/4': (1.6500, 11),
    '1-1/2': (1.8820, 11),
    '2':     (2.3470, 11),
    '2-1/2': (2.9600, 11),
    '3':     (3.4600, 11),
    '4':     (4.4500, 11),
    '5':     (5.4500, 11),
    '6':     (6.4500, 11),
}


# ── ISO metric shop tap drills at 75% engagement (mm) ─────────────────────────
# Keyed on (major_mm, pitch_mm). Covers every combo in _ISO_TABLE (87 rows).
# Sources, all read 2026-11-11:
# - Coarse pitches: threadspec.org/metric (ISO 261 coarse chart, tap drill
#   column); Allied Machine "Tap Drill Charts | ISO Metric"
#   (alliedmachine.com tdc-iso-metric.pdf); CSQ "Metric Thread Chart ISO 724"
#   (csqsteel.com Metric_Thread_Chart.pdf).
# - Fine pitches: engineerutility.com/threadMetF.php; the CSQ chart; Allied;
#   Standard Tools Industries threadcutting.pdf.
# Rule: use the published value. Where sources disagree, take the majority:
# M2.5 2.05 (CSQ alone says 2.0); M12 10.2 (Standard Tools alone says 10.3);
# M3x0.35 2.6 and M6x0.75 5.2 (Standard Tools says 2.65 / 5.25); M10x0.75 9.3
# (only Standard Tools lists it). Where no source lists the combo, use the
# ISO 2306 rule D - P (M6x0.5, M14x1.25, M14x1, the M27-M52 fines not listed).
# Sanity: every value is within 0.05 mm of D - P.

_ISO_TAP_DRILL_MM: dict[tuple[float, float], float] = {
    (1.0, 0.25): 0.75,
    (1.2, 0.25): 0.95,
    (1.6, 0.35): 1.25, (1.6, 0.20): 1.4,
    (2.0, 0.40): 1.6, (2.0, 0.25): 1.75,
    (2.5, 0.45): 2.05, (2.5, 0.35): 2.1,
    (3.0, 0.50): 2.5, (3.0, 0.35): 2.6,
    (4.0, 0.70): 3.3, (4.0, 0.50): 3.5,
    (5.0, 0.80): 4.2, (5.0, 0.50): 4.5,
    (6.0, 1.00): 5, (6.0, 0.75): 5.2, (6.0, 0.50): 5.5,
    (8.0, 1.25): 6.8, (8.0, 1.00): 7, (8.0, 0.75): 7.2,
    (10.0, 1.50): 8.5, (10.0, 1.25): 8.8, (10.0, 1.00): 9, (10.0, 0.75): 9.3,
    (12.0, 1.75): 10.2, (12.0, 1.50): 10.5, (12.0, 1.25): 10.8, (12.0, 1.00): 11,
    (14.0, 2.00): 12, (14.0, 1.50): 12.5, (14.0, 1.25): 12.75, (14.0, 1.00): 13,
    (16.0, 2.00): 14, (16.0, 1.50): 14.5, (16.0, 1.00): 15,
    (18.0, 2.50): 15.5, (18.0, 2.00): 16, (18.0, 1.50): 16.5, (18.0, 1.00): 17,
    (20.0, 2.50): 17.5, (20.0, 2.00): 18, (20.0, 1.50): 18.5, (20.0, 1.00): 19,
    (22.0, 2.50): 19.5, (22.0, 2.00): 20, (22.0, 1.50): 20.5, (22.0, 1.00): 21,
    (24.0, 3.00): 21, (24.0, 2.00): 22, (24.0, 1.50): 22.5, (24.0, 1.00): 23,
    (27.0, 3.00): 24, (27.0, 2.00): 25, (27.0, 1.50): 25.5, (27.0, 1.00): 26,
    (30.0, 3.50): 26.5, (30.0, 2.00): 28, (30.0, 1.50): 28.5, (30.0, 1.00): 29,
    (33.0, 3.50): 29.5, (33.0, 2.00): 31, (33.0, 1.50): 31.5,
    (36.0, 4.00): 32, (36.0, 3.00): 33, (36.0, 2.00): 34, (36.0, 1.50): 34.5,
    (39.0, 4.00): 35, (39.0, 3.00): 36, (39.0, 2.00): 37, (39.0, 1.50): 37.5,
    (42.0, 4.50): 37.5, (42.0, 3.00): 39, (42.0, 2.00): 40, (42.0, 1.50): 40.5,
    (45.0, 4.50): 40.5, (45.0, 3.00): 42, (45.0, 2.00): 43, (45.0, 1.50): 43.5,
    (48.0, 5.00): 43, (48.0, 3.00): 45, (48.0, 2.00): 46, (48.0, 1.50): 46.5,
    (52.0, 5.00): 47, (52.0, 4.00): 48, (52.0, 3.00): 49, (52.0, 2.00): 50,
    (52.0, 1.50): 50.5,
}


# ── Tap-drill formulas (Machinery's Handbook) ─────────────────────────────────

def _tap_drill_un(major_in: float, pitch_in: float, engagement: float = 75.0) -> float:
    """ASME B1.1 (60 deg V): drill = major - 1.299 * pitch * (engagement/100)."""
    return major_in - 1.299 * pitch_in * (engagement / 100.0)


def _tap_drill_iso(major_mm: float, pitch_mm: float, engagement: float = 75.0) -> float:
    """ISO 724 (60 deg V): drill = major - 1.299 * pitch * (engagement/100).

    Returns millimetres. Default 75% engagement uses ``_ISO_TAP_DRILL_MM``
    (stocked shop drills) rather than this formula.
    """
    return major_mm - 1.299 * pitch_mm * (engagement / 100.0)


def _tap_drill_bsp(major_in: float, pitch_in: float, engagement: float = 75.0) -> float:
    """BSP (55 deg Whitworth): drill = major - 1.281 * pitch * (engagement/100)."""
    return major_in - 1.281 * pitch_in * (engagement / 100.0)


def _minor_dia_un(major_in: float, pitch_in: float) -> float:
    """UN/V60 minor dia at thread root: major - (5/4) * (sqrt(3)/2) * pitch.

    For a sharp 60 deg V thread the depth is sqrt(3)/2 * pitch (~0.866p).
    UN flats off the root by 1/8 of pitch on each side, leaving a working
    depth of 5/8 * sqrt(3)/2 * p = 0.541 * p. Minor diameter = major - 2 * depth.
    """
    return major_in - 2.0 * (5.0 / 8.0) * (math.sqrt(3) / 2.0) * pitch_in


def _minor_dia_iso(major_mm: float, pitch_mm: float) -> float:
    """ISO M-profile minor dia = major - 2 * (5/8) * H, where H = sqrt(3)/2 * pitch.

    Same geometry as UN — both are 60 deg with rounded/flatted root.
    Returns mm.
    """
    return major_mm - 2.0 * (5.0 / 8.0) * (math.sqrt(3) / 2.0) * pitch_mm


def _minor_dia_bsp(major_in: float, pitch_in: float) -> float:
    """BSP (Whitworth, 55 deg) minor dia. Depth h = 0.640327 * pitch (BS 84)."""
    return major_in - 2.0 * 0.640327 * pitch_in


# ── Spec name parser + lookup ─────────────────────────────────────────────────

# Matches: M8, M8x1.25, M8X1.25, M8 x 1.25
_RE_METRIC = re.compile(
    r'^\s*M\s*(\d+(?:\.\d+)?)\s*(?:[xX]\s*(\d+(?:\.\d+)?))?\s*$'
)
# Matches: 1/4-20, #6-32, 1/4-20 UNC, 1/4-28 UNF, 3/8-16 UNC-2A
_RE_UN_FRACTIONAL = re.compile(
    r'^\s*(\d+(?:[\-/]\d+)*(?:/\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*(?:UN[CFR]?(?:-\d[AB])?)?\s*$'
)
_RE_UN_NUMBER = re.compile(
    r'^\s*#\s*(\d+)\s*-\s*(\d+(?:\.\d+)?)\s*(?:UN[CFR]?(?:-\d[AB])?)?\s*$'
)
# Matches: G1/2, G 1/2, G1, BSP 1/2
_RE_BSP = re.compile(
    r'^\s*(?:G|BSP)\s*(\d+(?:[\-/]\d+)*)\s*$',
    re.IGNORECASE,
)


def _parse_fraction(s: str) -> float:
    """'1/4' -> 0.25, '1-1/2' -> 1.5, '3' -> 3.0."""
    s = s.strip()
    if '-' in s:
        whole, frac = s.split('-', 1)
        return float(whole) + _parse_fraction(frac)
    if '/' in s:
        num, den = s.split('/')
        return float(num) / float(den)
    return float(s)


def thread_spec(name: str, engagement: float = 75.0) -> ThreadSpec:
    """
    Resolve a thread name to its standard dimensions.

    Examples
    --------
    >>> thread_spec('M8x1.25').tap_drill_mm   # 6.8 mm
    6.8...
    >>> thread_spec('1/4-20').tap_drill        # ~0.201 in (#7 drill)
    0.201...
    >>> thread_spec('G1/2').major_dia          # 0.825 in
    0.825

    Parameters
    ----------
    name : str
        Thread designation. See module docstring for accepted forms.
    engagement : float
        Thread engagement percent for tap-drill calculation (default 75).

    Returns
    -------
    ThreadSpec
        Named tuple of resolved dimensions.

    Raises
    ------
    ValueError
        If the name cannot be parsed or is not a known standard size.
    """
    raw = name.strip()

    # Metric — M8, M8x1.25, etc.
    m = _RE_METRIC.match(raw)
    if m:
        major_mm = float(m.group(1))
        pitch_mm = float(m.group(2)) if m.group(2) else None
        if major_mm not in _ISO_TABLE:
            raise ValueError(
                f"Metric size M{major_mm:g} not in ISO 261 first-choice "
                f"table. Known: {sorted(_ISO_TABLE.keys())}"
            )
        coarse, fines = _ISO_TABLE[major_mm]
        if pitch_mm is None:
            pitch_mm = coarse
        elif pitch_mm != coarse and pitch_mm not in fines:
            raise ValueError(
                f"Pitch {pitch_mm} mm not standard for M{major_mm:g}. "
                f"Known: coarse={coarse}, fine={fines}"
            )
        major_in   = major_mm / 25.4
        pitch_in   = pitch_mm / 25.4
        minor_mm   = _minor_dia_iso(major_mm, pitch_mm)
        if engagement == 75.0:
            tap_mm = _ISO_TAP_DRILL_MM[(major_mm, pitch_mm)]
        else:
            tap_mm = _tap_drill_iso(major_mm, pitch_mm, engagement)
        canonical  = f'M{major_mm:g}x{pitch_mm:g}' if pitch_mm != coarse else f'M{major_mm:g}'
        return ThreadSpec(
            name      = canonical,
            standard  = 'ISO',
            profile   = 'V60',
            major_dia = major_in,
            minor_dia = minor_mm / 25.4,
            pitch     = pitch_in,
            tap_drill = tap_mm / 25.4,
            tpi       = None,
        )

    # UN number-size — #6-32, #10-24, etc.
    m = _RE_UN_NUMBER.match(raw)
    if m:
        n = int(m.group(1))
        tpi = float(m.group(2))
        major_in = _number_size_to_dia(n)
        if major_in not in _UN_TABLE:
            raise ValueError(
                f"Number size #{n} not in UN table. "
                f"Known: #0..#12 (excl. #7,#9,#11)."
            )
        coarse, fine = _UN_TABLE[major_in]
        if tpi != coarse and tpi != fine:
            raise ValueError(
                f"TPI {tpi:g} not standard for #{n} (major dia {major_in}). "
                f"Known: coarse={coarse}, fine={fine}"
            )
        pitch_in = 1.0 / tpi
        minor_in = _minor_dia_un(major_in, pitch_in)
        tap_in   = _tap_drill_un(major_in, pitch_in, engagement)
        return ThreadSpec(
            name      = f'#{n}-{tpi:g}',
            standard  = 'UN',
            profile   = 'V60',
            major_dia = major_in,
            minor_dia = minor_in,
            pitch     = pitch_in,
            tap_drill = tap_in,
            tpi       = tpi,
        )

    # UN fractional — 1/4-20, 3/8-16, 1-1/2-12
    m = _RE_UN_FRACTIONAL.match(raw)
    if m:
        major_in = round(_parse_fraction(m.group(1)), 4)
        tpi      = float(m.group(2))
        if major_in not in _UN_TABLE:
            raise ValueError(
                f"Fractional size {m.group(1)} (major dia {major_in}) not in UN table. "
                f"Known: {[k for k in _UN_TABLE if k >= 0.25]}"
            )
        coarse, fine = _UN_TABLE[major_in]
        if tpi != coarse and tpi != fine:
            raise ValueError(
                f"TPI {tpi:g} not standard for {m.group(1)}. "
                f"Known: coarse={coarse}, fine={fine}"
            )
        pitch_in = 1.0 / tpi
        minor_in = _minor_dia_un(major_in, pitch_in)
        tap_in   = _tap_drill_un(major_in, pitch_in, engagement)
        return ThreadSpec(
            name      = f'{m.group(1)}-{tpi:g}',
            standard  = 'UN',
            profile   = 'V60',
            major_dia = major_in,
            minor_dia = minor_in,
            pitch     = pitch_in,
            tap_drill = tap_in,
            tpi       = tpi,
        )

    # BSP parallel — G1/2, G1, BSP 3/4
    m = _RE_BSP.match(raw)
    if m:
        designation = m.group(1)
        if designation not in _BSP_TABLE:
            raise ValueError(
                f"BSP size G{designation} not in ISO 228 table. "
                f"Known: {sorted(_BSP_TABLE.keys())}"
            )
        major_in, tpi = _BSP_TABLE[designation]
        pitch_in = 1.0 / tpi
        minor_in = _minor_dia_bsp(major_in, pitch_in)
        tap_in   = _tap_drill_bsp(major_in, pitch_in, engagement)
        return ThreadSpec(
            name      = f'G{designation}',
            standard  = 'BSP',
            profile   = 'V55',
            major_dia = major_in,
            minor_dia = minor_in,
            pitch     = pitch_in,
            tap_drill = tap_in,
            tpi       = float(tpi),
        )

    raise ValueError(
        f"Cannot parse thread spec '{name}'. Recognised forms: "
        f"M8, M8x1.25, 1/4-20, 1/4-28 UNF, #6-32, G1/2, BSP 3/4."
    )


# ── Thread hand (authoring / export / callout truth) ──────────────────────────
# Helical geometry is not modelled. The bore stays a tap-drill cylinder
# (bolt shaft at minor diameter). Hand is stamped on the feature so a
# drawing callout or STEP cosmetic-thread writer can tell RH from LH.

THREAD_HANDS = ('right', 'left')
DEFAULT_THREAD_HAND = 'right'


def thread_hand(hand=None, left_handed=None) -> str:
    """
    Resolve ``hand='right'|'left'`` / ``left_handed=True`` to a stamp.

    Default is ``'right'`` when neither argument is given. The two
    forms must agree when both are given. Invalid values raise
    ``ValueError`` — authoring truth, not a second solid.

    >>> thread_hand()
    'right'
    >>> thread_hand(hand='left')
    'left'
    >>> thread_hand(left_handed=True)
    'left'
    """
    resolved = None
    if hand is not None:
        if not isinstance(hand, str):
            raise ValueError(
                f"Unknown thread hand {hand!r}. Use 'right' or 'left'."
            )
        resolved = hand.strip().lower()
        if resolved not in THREAD_HANDS:
            raise ValueError(
                f"Unknown thread hand {hand!r}. Use 'right' or 'left'."
            )

    if left_handed is not None:
        if left_handed is not True and left_handed is not False:
            raise ValueError(
                f"left_handed must be True or False, got {left_handed!r}."
            )
        from_flag = 'left' if left_handed else 'right'
        if resolved is not None and resolved != from_flag:
            raise ValueError(
                f"hand={hand!r} and left_handed={left_handed!r} disagree."
            )
        return from_flag

    return resolved if resolved is not None else DEFAULT_THREAD_HAND
