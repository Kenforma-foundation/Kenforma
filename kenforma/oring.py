"""
kenforma.oring
==============
AS568 O-ring spec database and groove geometry per Parker O-Ring Handbook.

Looks up standard o-ring specs by AS568 dash number and returns:

    - cs              cross-section diameter (inches, the "thickness" of the ring)
    - id              inside diameter (inches)
    - od              outside diameter = id + 2*cs (inches)
    - series          '0xx' | '1xx' | '2xx' | '3xx' | '4xx' (AS568 series)

Groove dimensions for static seals are looked up via ``oring_groove_spec()``
which returns Parker handbook table values for the appropriate gland type:

    - 'static_axial'    face seal (axial compression, e.g. flange face)
    - 'static_radial'   piston/rod seal (radial compression, e.g. plug or bore)

All dimensions are returned as plain floats in inches (multiply by 25.4 for mm).

Usage
-----
    from kenforma.oring import oring_spec, oring_groove_spec

    s = oring_spec('AS568-214')
    print(s.cs, s.id, s.od)         # 0.139, 0.984, 1.262 (in)

    g = oring_groove_spec('AS568-214', seal_type='static_axial')
    print(g.gland_depth)             # 0.104   midpoint of 0.101-0.107
    print(g.groove_width)            # 0.182   midpoint of 0.177-0.187

References
----------
- AS568D (SAE Aerospace Standard) for o-ring sizes
- ISO 3601-1A for tolerance equivalents
- Parker O-Ring Handbook ORD 5700 (Design Charts 4-2 and 4-3) for groove
  dimensions. The groove dimensions used here are MIDPOINTS of Parker's
  recommended ranges, which is what most CAD models use.

The 600 included sizes cover the 5 standard AS568 series:
    0xx (CS=0.070")    sizes 004 - 050
    1xx (CS=0.103")    sizes 102 - 178
    2xx (CS=0.139")    sizes 201 - 284
    3xx (CS=0.210")    sizes 309 - 395
    4xx (CS=0.275")    sizes 425 - 475

The 600 series (large CS) and uncommon 100/200 number sizes outside the
ranges above are not in v1; if you need one, look it up on a Parker chart
or AS568D and pass dimensions to ``cut_revolve`` manually.
"""

from __future__ import annotations

from typing import NamedTuple, Optional
import re


# ── Spec records ─────────────────────────────────────────────────────────────

class ORingSpec(NamedTuple):
    """Resolved AS568 o-ring spec, dimensions in inches."""
    name:    str    # canonical, e.g. 'AS568-214'
    series:  str    # '0xx', '1xx', '2xx', '3xx', '4xx'
    cs:      float  # cross-section diameter (in)
    id:      float  # inside diameter (in)
    od:      float  # outside diameter (in) = id + 2*cs

    @property
    def cs_mm(self) -> float:
        return self.cs * 25.4

    @property
    def id_mm(self) -> float:
        return self.id * 25.4

    @property
    def od_mm(self) -> float:
        return self.od * 25.4


class GrooveSpec(NamedTuple):
    """Static-seal groove dimensions per Parker handbook, dimensions in inches."""
    seal_type:     str    # 'static_axial' | 'static_radial'
    gland_depth:   float  # depth of groove from sealing face (in)
    groove_width:  float  # width of groove perpendicular to seal direction (in)
    edge_radius:   float  # corner break / fillet at groove edges (in)
    squeeze_pct:   float  # nominal squeeze percentage (informational only)
    cs:            float  # o-ring CS this groove fits (in)

    @property
    def gland_depth_mm(self) -> float:
        return self.gland_depth * 25.4

    @property
    def groove_width_mm(self) -> float:
        return self.groove_width * 25.4

    @property
    def edge_radius_mm(self) -> float:
        return self.edge_radius * 25.4


# ── AS568 size table ─────────────────────────────────────────────────────────
# dash_number : (cs, id) in inches
# Reference: AS568D, ISO 3601-1A. CS values are nominal (each series shares
# the same CS); ID values are per-size from the standard table.

_AS568_TABLE: dict[int, tuple[float, float]] = {
    # ── 0xx series, CS=0.070" (1/16") ──
    # ID values ramp from 0.029 to 9.737
      4: (0.070, 0.070),
      5: (0.070, 0.101),
      6: (0.070, 0.114),
      7: (0.070, 0.145),
      8: (0.070, 0.176),
      9: (0.070, 0.208),
     10: (0.070, 0.239),
     11: (0.070, 0.301),
     12: (0.070, 0.364),
     13: (0.070, 0.426),
     14: (0.070, 0.489),
     15: (0.070, 0.551),
     16: (0.070, 0.614),
     17: (0.070, 0.676),
     18: (0.070, 0.739),
     19: (0.070, 0.801),
     20: (0.070, 0.864),
     21: (0.070, 0.926),
     22: (0.070, 0.989),
     23: (0.070, 1.051),
     24: (0.070, 1.114),
     25: (0.070, 1.176),
     26: (0.070, 1.239),
     27: (0.070, 1.301),
     28: (0.070, 1.364),
     29: (0.070, 1.489),
     30: (0.070, 1.614),
     31: (0.070, 1.739),
     32: (0.070, 1.864),
     33: (0.070, 1.989),
     34: (0.070, 2.114),
     35: (0.070, 2.239),
     36: (0.070, 2.364),
     37: (0.070, 2.489),
     38: (0.070, 2.614),
     39: (0.070, 2.739),
     40: (0.070, 2.864),
     41: (0.070, 2.989),
     42: (0.070, 3.239),
     43: (0.070, 3.489),
     44: (0.070, 3.739),
     45: (0.070, 3.989),
     46: (0.070, 4.239),
     47: (0.070, 4.489),
     48: (0.070, 4.739),
     49: (0.070, 4.989),
     50: (0.070, 5.239),
    # ── 1xx series, CS=0.103" (3/32") ──
    102: (0.103, 0.049),
    103: (0.103, 0.081),
    104: (0.103, 0.112),
    105: (0.103, 0.143),
    106: (0.103, 0.174),
    107: (0.103, 0.206),
    108: (0.103, 0.237),
    109: (0.103, 0.299),
    110: (0.103, 0.362),
    111: (0.103, 0.424),
    112: (0.103, 0.487),
    113: (0.103, 0.549),
    114: (0.103, 0.612),
    115: (0.103, 0.674),
    116: (0.103, 0.737),
    117: (0.103, 0.799),
    118: (0.103, 0.862),
    119: (0.103, 0.924),
    120: (0.103, 0.987),
    121: (0.103, 1.049),
    122: (0.103, 1.112),
    123: (0.103, 1.174),
    124: (0.103, 1.237),
    125: (0.103, 1.299),
    126: (0.103, 1.362),
    127: (0.103, 1.424),
    128: (0.103, 1.487),
    129: (0.103, 1.549),
    130: (0.103, 1.612),
    131: (0.103, 1.674),
    132: (0.103, 1.737),
    133: (0.103, 1.799),
    134: (0.103, 1.862),
    135: (0.103, 1.925),
    136: (0.103, 1.987),
    137: (0.103, 2.050),
    138: (0.103, 2.112),
    139: (0.103, 2.175),
    140: (0.103, 2.237),
    141: (0.103, 2.300),
    142: (0.103, 2.362),
    143: (0.103, 2.425),
    144: (0.103, 2.487),
    145: (0.103, 2.550),
    146: (0.103, 2.612),
    147: (0.103, 2.675),
    148: (0.103, 2.737),
    149: (0.103, 2.800),
    150: (0.103, 2.862),
    151: (0.103, 2.987),
    152: (0.103, 3.237),
    153: (0.103, 3.487),
    154: (0.103, 3.737),
    155: (0.103, 3.987),
    156: (0.103, 4.237),
    157: (0.103, 4.487),
    158: (0.103, 4.737),
    159: (0.103, 4.987),
    160: (0.103, 5.237),
    161: (0.103, 5.487),
    162: (0.103, 5.737),
    163: (0.103, 5.987),
    164: (0.103, 6.237),
    165: (0.103, 6.487),
    166: (0.103, 6.737),
    167: (0.103, 6.987),
    168: (0.103, 7.237),
    169: (0.103, 7.487),
    170: (0.103, 7.737),
    171: (0.103, 7.987),
    172: (0.103, 8.237),
    173: (0.103, 8.487),
    174: (0.103, 8.737),
    175: (0.103, 8.987),
    176: (0.103, 9.237),
    177: (0.103, 9.487),
    178: (0.103, 9.737),
    # ── 2xx series, CS=0.139" (1/8") ──
    201: (0.139, 0.171),
    202: (0.139, 0.234),
    203: (0.139, 0.296),
    204: (0.139, 0.359),
    205: (0.139, 0.421),
    206: (0.139, 0.484),
    207: (0.139, 0.546),
    208: (0.139, 0.609),
    209: (0.139, 0.671),
    210: (0.139, 0.734),
    211: (0.139, 0.796),
    212: (0.139, 0.859),
    213: (0.139, 0.921),
    214: (0.139, 0.984),
    215: (0.139, 1.046),
    216: (0.139, 1.109),
    217: (0.139, 1.171),
    218: (0.139, 1.234),
    219: (0.139, 1.296),
    220: (0.139, 1.359),
    221: (0.139, 1.421),
    222: (0.139, 1.484),
    223: (0.139, 1.609),
    224: (0.139, 1.734),
    225: (0.139, 1.859),
    226: (0.139, 1.984),
    227: (0.139, 2.109),
    228: (0.139, 2.234),
    229: (0.139, 2.359),
    230: (0.139, 2.484),
    231: (0.139, 2.609),
    232: (0.139, 2.734),
    233: (0.139, 2.859),
    234: (0.139, 2.984),
    235: (0.139, 3.109),
    236: (0.139, 3.234),
    237: (0.139, 3.359),
    238: (0.139, 3.484),
    239: (0.139, 3.609),
    240: (0.139, 3.734),
    241: (0.139, 3.859),
    242: (0.139, 3.984),
    243: (0.139, 4.109),
    244: (0.139, 4.234),
    245: (0.139, 4.359),
    246: (0.139, 4.484),
    247: (0.139, 4.609),
    248: (0.139, 4.734),
    249: (0.139, 4.859),
    250: (0.139, 4.984),
    251: (0.139, 5.109),
    252: (0.139, 5.234),
    253: (0.139, 5.359),
    254: (0.139, 5.484),
    255: (0.139, 5.609),
    256: (0.139, 5.734),
    257: (0.139, 5.859),
    258: (0.139, 5.984),
    259: (0.139, 6.234),
    260: (0.139, 6.484),
    261: (0.139, 6.734),
    262: (0.139, 6.984),
    263: (0.139, 7.234),
    264: (0.139, 7.484),
    265: (0.139, 7.734),
    266: (0.139, 7.984),
    267: (0.139, 8.484),
    268: (0.139, 8.984),
    269: (0.139, 9.484),
    270: (0.139, 9.984),
    271: (0.139, 10.484),
    272: (0.139, 10.984),
    273: (0.139, 11.484),
    274: (0.139, 11.984),
    275: (0.139, 12.984),
    276: (0.139, 13.984),
    277: (0.139, 14.984),
    278: (0.139, 15.955),
    279: (0.139, 16.955),
    280: (0.139, 17.955),
    281: (0.139, 18.955),
    282: (0.139, 19.955),
    283: (0.139, 20.940),
    284: (0.139, 21.940),
    # ── 3xx series, CS=0.210" (3/16") ──
    309: (0.210, 0.412),
    310: (0.210, 0.475),
    311: (0.210, 0.537),
    312: (0.210, 0.600),
    313: (0.210, 0.662),
    314: (0.210, 0.725),
    315: (0.210, 0.787),
    316: (0.210, 0.850),
    317: (0.210, 0.912),
    318: (0.210, 0.975),
    319: (0.210, 1.037),
    320: (0.210, 1.100),
    321: (0.210, 1.162),
    322: (0.210, 1.225),
    323: (0.210, 1.287),
    324: (0.210, 1.350),
    325: (0.210, 1.475),
    326: (0.210, 1.600),
    327: (0.210, 1.725),
    328: (0.210, 1.850),
    329: (0.210, 1.975),
    330: (0.210, 2.100),
    331: (0.210, 2.225),
    332: (0.210, 2.350),
    333: (0.210, 2.475),
    334: (0.210, 2.600),
    335: (0.210, 2.725),
    336: (0.210, 2.850),
    337: (0.210, 2.975),
    338: (0.210, 3.100),
    339: (0.210, 3.225),
    340: (0.210, 3.350),
    341: (0.210, 3.475),
    342: (0.210, 3.600),
    343: (0.210, 3.725),
    344: (0.210, 3.850),
    345: (0.210, 3.975),
    346: (0.210, 4.100),
    347: (0.210, 4.225),
    348: (0.210, 4.350),
    349: (0.210, 4.475),
    350: (0.210, 4.600),
    351: (0.210, 4.725),
    352: (0.210, 4.850),
    353: (0.210, 4.975),
    354: (0.210, 5.100),
    355: (0.210, 5.225),
    356: (0.210, 5.350),
    357: (0.210, 5.475),
    358: (0.210, 5.600),
    359: (0.210, 5.725),
    360: (0.210, 5.850),
    361: (0.210, 5.975),
    362: (0.210, 6.225),
    363: (0.210, 6.475),
    364: (0.210, 6.725),
    365: (0.210, 6.975),
    366: (0.210, 7.225),
    367: (0.210, 7.475),
    368: (0.210, 7.725),
    369: (0.210, 7.975),
    370: (0.210, 8.475),
    371: (0.210, 8.975),
    372: (0.210, 9.475),
    373: (0.210, 9.975),
    374: (0.210, 10.475),
    375: (0.210, 10.975),
    376: (0.210, 11.475),
    377: (0.210, 11.975),
    378: (0.210, 12.975),
    379: (0.210, 13.975),
    380: (0.210, 14.975),
    381: (0.210, 15.955),
    382: (0.210, 16.955),
    383: (0.210, 17.955),
    384: (0.210, 18.955),
    385: (0.210, 19.955),
    386: (0.210, 20.940),
    387: (0.210, 21.940),
    388: (0.210, 22.940),
    389: (0.210, 23.940),
    390: (0.210, 24.940),
    391: (0.210, 25.940),
    392: (0.210, 26.940),
    393: (0.210, 27.940),
    394: (0.210, 28.940),
    395: (0.210, 29.940),
    # ── 4xx series, CS=0.275" (1/4") ──
    425: (0.275, 4.475),
    426: (0.275, 4.600),
    427: (0.275, 4.725),
    428: (0.275, 4.850),
    429: (0.275, 4.975),
    430: (0.275, 5.100),
    431: (0.275, 5.225),
    432: (0.275, 5.350),
    433: (0.275, 5.475),
    434: (0.275, 5.600),
    435: (0.275, 5.725),
    436: (0.275, 5.850),
    437: (0.275, 5.975),
    438: (0.275, 6.225),
    439: (0.275, 6.475),
    440: (0.275, 6.725),
    441: (0.275, 6.975),
    442: (0.275, 7.225),
    443: (0.275, 7.475),
    444: (0.275, 7.725),
    445: (0.275, 7.975),
    446: (0.275, 8.475),
    447: (0.275, 8.975),
    448: (0.275, 9.475),
    449: (0.275, 9.975),
    450: (0.275, 10.475),
    451: (0.275, 10.975),
    452: (0.275, 11.475),
    453: (0.275, 11.975),
    454: (0.275, 12.475),
    455: (0.275, 12.975),
    456: (0.275, 13.475),
    457: (0.275, 13.975),
    458: (0.275, 14.975),
    459: (0.275, 15.955),
    460: (0.275, 16.955),
    461: (0.275, 17.955),
    462: (0.275, 18.955),
    463: (0.275, 19.955),
    464: (0.275, 20.940),
    465: (0.275, 21.940),
    466: (0.275, 22.940),
    467: (0.275, 23.940),
    468: (0.275, 24.940),
    469: (0.275, 25.940),
    470: (0.275, 26.940),
    471: (0.275, 27.940),
    472: (0.275, 28.940),
    473: (0.275, 29.940),
    474: (0.275, 30.940),
    475: (0.275, 31.940),
}


def _series_for_dash(n: int) -> str:
    """Return the AS568 series tag for a dash number."""
    if   4   <= n <= 50:  return '0xx'
    elif 102 <= n <= 178: return '1xx'
    elif 201 <= n <= 284: return '2xx'
    elif 309 <= n <= 395: return '3xx'
    elif 425 <= n <= 475: return '4xx'
    raise ValueError(f"Dash number {n} is outside standard AS568 series in v1")


# ── Groove dimensions (Parker handbook) ──────────────────────────────────────
# Series CS : (face-seal axial dims, radial-static dims)
# Each tuple: (gland_depth_in, groove_width_in, edge_radius_in, squeeze_pct)
# Out-of-range depth/width cells are MIDPOINTS of the Parker ranges,
# (min+max)/2. Three in-range cells were left as shipped and are not
# midpoints: 3xx radial L 0.172 (Chart 4-2 0.170–0.173), 4xx face L
# 0.207 (Chart 4-3 0.201–0.211), 0xx radial G 0.094 (Chart 4-2 0.093–0.098).
# squeeze_pct is 100 * (CS − L) / CS, one decimal.
#
# Source: Parker O-Ring Handbook ORD 5700
#   Design Chart 4-2 p. 4-9  — industrial static radial (no-Parbak G)
#   Design Chart 4-3 p. 4-18 — face seal, Liquids G
#   §3.7 p. 3-9              — gland fill 60–85% (optimum 75%; ≥10% void)
#
# Chart 4-2 (L depth, G no-Parbak): 0xx 0.050–0.052 / 0.093–0.098;
#   1xx 0.081–0.083 / 0.140–0.145; 2xx 0.111–0.113 / 0.187–0.192;
#   3xx 0.170–0.173 / 0.281–0.286; 4xx 0.226–0.229 / 0.375–0.380.
# Chart 4-3 Liquids (L, G): 0xx 0.050–0.054 / 0.101–0.107;
#   1xx 0.074–0.080 / 0.136–0.142; 2xx 0.101–0.107 / 0.177–0.187;
#   3xx 0.152–0.162 / 0.270–0.290; 4xx 0.201–0.211 / 0.342–0.362.

_GROOVE_TABLE: dict[float, dict[str, tuple[float, float, float, float]]] = {
    # CS = 0.070"  (0xx)
    0.070: {
        'static_axial':  (0.052, 0.104, 0.010, 25.7),  # face: Chart 4-3 mid of 0.050-0.054, 0.101-0.107
        'static_radial': (0.051, 0.094, 0.010, 27.1),  # radial L mid of Chart 4-2 0.050-0.052; G in-range
    },
    # CS = 0.103"  (1xx)
    0.103: {
        'static_axial':  (0.077, 0.139, 0.010, 25.2),  # face: Chart 4-3 mid of 0.074-0.080, 0.136-0.142
        'static_radial': (0.082, 0.1425, 0.015, 20.4),  # radial G mid of Chart 4-2 0.140-0.145
    },
    # CS = 0.139"  (2xx)
    0.139: {
        'static_axial':  (0.104, 0.182, 0.018, 25.2),  # face: Chart 4-3 mid of 0.101-0.107, 0.177-0.187
        'static_radial': (0.112, 0.1895, 0.020, 19.4),  # radial G mid of Chart 4-2 0.187-0.192
    },
    # CS = 0.210"  (3xx)
    0.210: {
        'static_axial':  (0.157, 0.280, 0.028, 25.2),  # face: Chart 4-3 mid of 0.152-0.162, 0.270-0.290
        'static_radial': (0.172, 0.2835, 0.030, 18.1),  # radial G mid of Chart 4-2 0.281-0.286
    },
    # CS = 0.275"  (4xx)
    0.275: {
        'static_axial':  (0.207, 0.352, 0.030, 24.7),  # face G mid of Chart 4-3 0.342-0.362
        'static_radial': (0.2275, 0.3775, 0.035, 17.3),  # Chart 4-2 R 0.020-0.035
    },
}


# ── Spec name parser + lookup ────────────────────────────────────────────────

# Matches: 'AS568-214', 'AS568 214', '-214', '214'
_RE_AS568 = re.compile(r'^\s*(?:AS\s*568\s*[-]?\s*)?(?:[-]\s*)?(\d{3,4})\s*$',
                       re.IGNORECASE)


def oring_spec(name: str) -> ORingSpec:
    """
    Resolve an AS568 dash number to its standard dimensions.

    Examples
    --------
    >>> oring_spec('AS568-214').cs
    0.139
    >>> oring_spec('-214').id
    0.984
    >>> oring_spec('214').od
    1.262

    Parameters
    ----------
    name : str
        AS568 dash number in any of the accepted forms.

    Returns
    -------
    ORingSpec

    Raises
    ------
    ValueError if the name cannot be parsed or is not in the v1 size table.
    """
    raw = name.strip()
    m = _RE_AS568.match(raw)
    if not m:
        raise ValueError(
            f"Cannot parse o-ring spec '{name}'. Recognized forms: "
            f"'AS568-214', '-214', '214'."
        )
    n = int(m.group(1))
    if n not in _AS568_TABLE:
        raise ValueError(
            f"AS568 dash {n} not in v1 table. Supported: 4-50, 102-178, "
            f"201-284, 309-395, 425-475."
        )
    cs, ident = _AS568_TABLE[n]
    return ORingSpec(
        name   = f'AS568-{n:03d}',
        series = _series_for_dash(n),
        cs     = cs,
        id     = ident,
        od     = ident + 2.0 * cs,
    )


def oring_groove_spec(
    name:      str,
    seal_type: str = 'static_axial',
) -> GrooveSpec:
    """
    Resolve groove dimensions for the given o-ring and seal type.

    Returns Parker handbook midpoint values for the gland depth, groove
    width, and edge radius. These are recommended values for typical
    static seals at low to moderate pressures.

    Parameters
    ----------
    name : str
        AS568 dash number.
    seal_type : str
        'static_axial' for face seals, 'static_radial' for piston/rod seals.

    Returns
    -------
    GrooveSpec
    """
    s = oring_spec(name)
    if seal_type not in ('static_axial', 'static_radial'):
        raise ValueError(
            f"seal_type must be 'static_axial' or 'static_radial', got "
            f"'{seal_type}'."
        )
    if s.cs not in _GROOVE_TABLE:
        raise ValueError(
            f"No groove data for CS={s.cs} (size {s.name}). Supported "
            f"cross sections: {sorted(_GROOVE_TABLE.keys())}"
        )
    gland_depth, groove_width, edge_radius, squeeze_pct = _GROOVE_TABLE[s.cs][seal_type]
    return GrooveSpec(
        seal_type    = seal_type,
        gland_depth  = gland_depth,
        groove_width = groove_width,
        edge_radius  = edge_radius,
        squeeze_pct  = squeeze_pct,
        cs           = s.cs,
    )
