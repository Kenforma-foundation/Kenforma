"""
kenforma.sae_port
=================
SAE J1926-1 (ISO 11926-1) Straight Thread O-Ring Port spec database.

These are hydraulic boss ports — a threaded blind hole with a counterbore
at the top where a fitting's o-ring face seal seats against the flat
bottom of the counterbore. The seal happens at the port's entry face;
the threads hold the fitting in place.

Looks up port dimensions by SAE dash size and returns the geometry a
machinist would actually cut: tap-drill bore, thread spec, counterbore
diameter and depth.

Usage
-----
    from kenforma.sae_port import sae_port_spec

    p = sae_port_spec('SAE-08')      # also: '-08', '08', '8'
    print(p.thread_spec)               # '3/4-16 UNF'
    print(p.tap_drill_dia)             # 0.391 in (Ø D in EPCO chart)
    print(p.counterbore_dia)           # 0.875 in (Ø O)
    print(p.counterbore_depth)         # 0.100 in (K)
    print(p.thread_depth)              # 0.562 in (J)
    print(p.bore_depth)                # 0.688 in (P)

References
----------
- SAE J1926-1 (ISO 11926-1) — UN/UNF threaded ports for hydraulic
  fluid power. Sizes -2 through -32 cover nominal tube ODs from 1/8"
  to 2".
- EPCO/Parker port reference dimensions chart (2/12/14 revision).
- Each port's o-ring is part of the FITTING, not the port. The port
  itself doesn't have an o-ring groove.

Supported dash sizes
--------------------
    -2  through -32 covering tube ODs 1/8" through 2"
    SAE-2  = 5/16-24    SAE-12 = 1-1/16-12
    SAE-3  = 3/8-24     SAE-14 = 1-3/16-12
    SAE-4  = 7/16-20    SAE-16 = 1-5/16-12
    SAE-5  = 1/2-20     SAE-20 = 1-5/8-12
    SAE-6  = 9/16-18    SAE-24 = 1-7/8-12
    SAE-8  = 3/4-16     SAE-32 = 2-1/2-12
    SAE-10 = 7/8-14
"""

from __future__ import annotations

from typing import NamedTuple, Optional
import re


# ── Spec record ───────────────────────────────────────────────────────────────

class SAEPortSpec(NamedTuple):
    """Resolved SAE J1926-1 port spec, dimensions in inches."""
    name:               str    # canonical, e.g. 'SAE-08'
    dash:               int    # numeric dash, e.g. 8
    nominal_tube_od:    float  # for reference only (in)
    thread_spec:        str    # UN thread spec parseable by kenforma.thread
    tap_drill_dia:      float  # Ø D in chart — minor port bore (in)
    thread_depth:       float  # J — full thread depth, min (in)
    counterbore_depth:  float  # K — top counterbore depth (in)
    counterbore_dia:    float  # Ø O — top counterbore diameter (in)
    bore_depth:         float  # P — total tap drill depth (in)
    chamfer_angle_deg:  float  # Z — entry chamfer half-angle (deg)

    @property
    def tap_drill_mm(self) -> float:    return self.tap_drill_dia * 25.4
    @property
    def counterbore_mm(self) -> float:  return self.counterbore_dia * 25.4
    @property
    def bore_depth_mm(self) -> float:   return self.bore_depth * 25.4


# ── Port table ────────────────────────────────────────────────────────────────
# dash : (tube_od, thread_spec, D, J, K, O, P, Z_deg)
# Source: EPCO/Parker SAE J1926 reference chart (2/12/14 revision).

_PORT_TABLE: dict[int, tuple[float, str, float, float, float, float, float, float]] = {
    #  dash, tube_OD, thread,           D,     J,     K,     O,     P,     Z
       2: (0.125,  '5/16-24 UNF',     0.062, 0.390, 0.074, 0.438, 0.468, 12.0),
       3: (0.1875, '3/8-24 UNF',      0.125, 0.390, 0.074, 0.500, 0.468, 12.0),
       4: (0.250,  '7/16-20 UNF',     0.172, 0.454, 0.093, 0.563, 0.547, 12.0),
       5: (0.3125, '1/2-20 UNF',      0.234, 0.454, 0.093, 0.625, 0.547, 12.0),
       6: (0.375,  '9/16-18 UNF',     0.297, 0.500, 0.097, 0.688, 0.609, 12.0),
       8: (0.500,  '3/4-16 UNF',      0.391, 0.562, 0.100, 0.875, 0.688, 15.0),
      10: (0.625,  '7/8-14 UNF',      0.484, 0.656, 0.100, 1.000, 0.781, 15.0),
      12: (0.750,  '1-1/16-12 UN',    0.609, 0.750, 0.130, 1.250, 0.906, 15.0),
      14: (0.875,  '1-3/16-12 UN',    0.719, 0.750, 0.130, 1.375, 0.906, 15.0),
      16: (1.000,  '1-5/16-12 UN',    0.844, 0.750, 0.130, 1.500, 0.906, 15.0),
      20: (1.250,  '1-5/8-12 UN',     1.078, 0.750, 0.132, 1.875, 0.906, 15.0),
      24: (1.500,  '1-7/8-12 UN',     1.312, 0.750, 0.132, 2.125, 0.906, 15.0),
      32: (2.000,  '2-1/2-12 UN',     1.781, 0.750, 0.132, 2.750, 0.906, 15.0),
}


# ── Spec name parser ──────────────────────────────────────────────────────────

# Matches: 'SAE-08', 'SAE 08', '-8', '8', 'SAE08'
_RE_SAE = re.compile(r'^\s*(?:SAE\s*)?(?:[-]\s*)?0*(\d+)\s*$', re.IGNORECASE)


def sae_port_spec(name) -> SAEPortSpec:
    """
    Resolve an SAE J1926 dash size to its port dimensions.

    Examples
    --------
    >>> sae_port_spec('SAE-08').thread_spec
    '3/4-16 UNF'
    >>> sae_port_spec('-04').counterbore_dia
    0.563
    >>> sae_port_spec(8).tap_drill_dia
    0.391

    Parameters
    ----------
    name : str or int
        Dash size in any of the accepted forms, or the bare integer.

    Returns
    -------
    SAEPortSpec

    Raises
    ------
    ValueError if the name cannot be parsed or is not in the v1 table.
    """
    if isinstance(name, int):
        n = name
    else:
        raw = str(name).strip()
        m = _RE_SAE.match(raw)
        if not m:
            raise ValueError(
                f"Cannot parse SAE port spec '{name}'. Recognized forms: "
                f"'SAE-08', '-8', '8', or integer 8."
            )
        n = int(m.group(1))

    if n not in _PORT_TABLE:
        raise ValueError(
            f"SAE dash {n} not in v1 port table. Supported: "
            f"{sorted(_PORT_TABLE.keys())}"
        )
    tube_od, thread, D, J, K, O, P, Z = _PORT_TABLE[n]
    return SAEPortSpec(
        name              = f'SAE-{n:02d}',
        dash              = n,
        nominal_tube_od   = tube_od,
        thread_spec       = thread,
        tap_drill_dia     = D,
        thread_depth      = J,
        counterbore_depth = K,
        counterbore_dia   = O,
        bore_depth        = P,
        chamfer_angle_deg = Z,
    )
