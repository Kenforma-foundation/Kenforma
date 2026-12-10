"""
kenforma.rtj
============
ASME B16.20 ring-joint groove spec database.

Looks up the ring number and groove dimensions for an RTJ flange given
its NPS and pressure class. Used by ``Part.flange()`` when building
RTJ-faced flanges.

Geometry of an RTJ groove
-------------------------
The groove is a trapezoidal-section circular trough cut into the
flange face. The groove walls slope at 23° (per ASME B16.20). Cross-
section dimensions:

    P  = pitch diameter (centerline of the groove ring)
    E  = depth of groove (from raised-face top down to groove bottom)
    F  = width of groove at top (measured perpendicular to ring)
    R  = corner radius at bottom of groove

The groove sits inside a circular raised portion of diameter K. The
height of the raised portion equals E.

Usage
-----
    from kenforma.rtj import rtj_spec

    s = rtj_spec(nps=4, pressure_class=300)
    print(s.ring_number)        # 'R37'
    print(s.pitch_dia_mm)       # 149.23 mm
    print(s.groove_depth_mm)    # 7.92 mm
    print(s.groove_width_mm)    # 11.91 mm
    print(s.bottom_radius_mm)   # 0.8 mm
    print(s.raised_dia_mm)      # 175.0 mm

References
----------
- ASME B16.20-2017, Metallic Gaskets for Pipe Flanges
- ASME B16.5 Mandatory Appendix II (ring-joint facing dimensions)
- Cross-checked against multiple distributor reference tables (Wermac,
  Flexitallic, Munaco).
"""

from __future__ import annotations

from typing import NamedTuple, Union


# ── Ring spec record ─────────────────────────────────────────────────────────

class RTJSpec(NamedTuple):
    """Resolved RTJ groove spec, dimensions in millimeters (per ASME B16.20)."""
    ring_number:       str    # 'R15', 'R37', etc.
    nps_label:         str    # canonical NPS label
    pressure_class:    int
    pitch_dia_mm:      float  # P, mm
    groove_depth_mm:   float  # E, mm
    groove_width_mm:   float  # F, mm
    bottom_radius_mm:  float  # R, mm
    raised_dia_mm:     float  # K, OD of raised circular boss containing the groove

    @property
    def pitch_dia_in(self) -> float:        return self.pitch_dia_mm / 25.4
    @property
    def groove_depth_in(self) -> float:     return self.groove_depth_mm / 25.4
    @property
    def groove_width_in(self) -> float:     return self.groove_width_mm / 25.4
    @property
    def bottom_radius_in(self) -> float:    return self.bottom_radius_mm / 25.4
    @property
    def raised_dia_in(self) -> float:       return self.raised_dia_mm / 25.4


# ── Ring number → groove dimensions table ────────────────────────────────────
# Per ASME B16.20-2017, Table 5.1.
# Format: ring_number → (P_mm, E_mm, F_mm, R_mm)

_RING_TABLE: dict[str, tuple[float, float, float, float]] = {
    'R11': (34.14,  5.54,  7.14,  0.8),
    'R12': (39.67,  6.35,  8.74,  0.8),
    'R13': (42.88,  6.35,  8.74,  0.8),
    'R14': (44.45,  6.35,  8.74,  0.8),
    'R15': (47.63,  6.35,  8.74,  0.8),
    'R16': (50.80,  6.35,  8.74,  0.8),
    'R17': (57.15,  6.35,  8.74,  0.8),
    'R18': (60.33,  6.35,  8.74,  0.8),
    'R19': (65.07,  6.35,  8.74,  0.8),
    'R20': (68.27,  6.35,  8.74,  0.8),
    'R21': (72.23,  7.92, 11.91,  0.8),
    'R22': (82.55,  6.35,  8.74,  0.8),
    'R23': (82.55,  7.92, 11.91,  0.8),
    'R24': (95.25,  7.92, 11.91,  0.8),
    'R25': (101.60, 6.35,  8.74,  0.8),
    'R26': (101.60, 7.92, 11.91,  0.8),
    'R27': (107.95, 7.92, 11.91,  0.8),
    'R28': (111.13, 9.53, 13.49,  1.5),
    'R29': (114.30, 6.35,  8.74,  0.8),
    'R30': (117.48, 7.92, 11.91,  0.8),
    'R31': (123.83, 7.92, 11.91,  0.8),
    'R32': (127.00, 9.53, 13.49,  1.5),
    'R33': (131.78, 6.35,  8.74,  0.8),
    'R34': (131.78, 7.92, 11.91,  0.8),
    'R35': (136.53, 7.92, 11.91,  0.8),
    'R36': (149.23, 6.35,  8.74,  0.8),
    'R37': (149.23, 7.92, 11.91,  0.8),
    'R38': (157.18, 11.13, 16.66, 1.5),
    'R39': (161.93, 7.92, 11.91,  0.8),
    'R40': (171.45, 6.35,  8.74,  0.8),
    'R41': (180.98, 7.92, 11.91,  0.8),
    'R42': (190.50, 12.70, 19.84, 1.5),
    'R43': (193.68, 6.35,  8.74,  0.8),
    'R44': (193.68, 7.92, 11.91,  0.8),
    'R45': (211.12, 7.92, 11.91,  0.8),
    'R46': (211.14, 9.53, 13.49,  1.5),
    'R47': (228.60, 12.70, 19.84, 1.5),
    'R48': (247.65, 6.35,  8.74,  0.8),
    'R49': (269.88, 7.92, 11.91,  0.8),
    'R50': (269.88, 11.13, 16.66, 1.5),
    'R51': (279.40, 14.27, 23.01, 1.5),
    'R52': (304.80, 6.35,  8.74,  0.8),
    'R53': (323.85, 7.92, 11.91,  0.8),
    'R54': (323.85, 11.13, 16.66, 1.5),
    'R55': (342.90, 17.48, 30.18, 2.4),
    'R56': (381.00, 6.35,  8.74,  0.8),
    'R57': (381.00, 7.92, 11.91,  0.8),
    'R58': (381.00, 14.27, 23.01, 1.5),
    'R59': (396.88, 6.35,  8.74,  0.8),
    'R60': (406.40, 17.48, 33.32, 2.4),
    'R61': (419.10, 7.92, 11.91,  0.8),
    'R62': (419.10, 11.13, 16.66, 1.5),
    'R63': (419.10, 15.88, 26.97, 2.4),
    'R64': (454.03, 6.35,  8.74,  0.8),
    'R65': (469.90, 7.92, 11.91,  0.8),
    'R66': (469.90, 11.13, 16.66, 1.5),
    'R67': (469.90, 17.48, 30.18, 2.4),
    'R68': (517.53, 6.35,  8.74,  0.8),
    'R69': (533.40, 7.92, 11.91,  0.8),
    'R70': (533.40, 12.70, 19.84, 1.5),
    'R71': (533.40, 17.48, 30.18, 2.4),
    'R72': (558.80, 6.35,  8.74,  0.8),
    'R73': (584.20, 9.53, 13.49,  1.5),
    'R74': (584.20, 12.70, 19.84, 1.5),
    'R75': (584.20, 17.48, 33.32, 2.4),
    'R76': (673.10, 6.35,  8.74,  0.8),
    'R77': (692.15, 11.13, 16.66, 1.5),
    'R78': (692.15, 15.88, 26.97, 2.4),
    'R79': (692.15, 20.62, 36.53, 2.4),
}


# ── (NPS, pressure_class) → ring number map ──────────────────────────────────
# Per ASME B16.5 Mandatory Appendix II, Table 5 (which NPS+class uses each ring).
# Format: pressure_class → {nps_label → ring_number}
# Class 150 RTJ doesn't include the smallest sizes (NPS 1/2 and 3/4).
# Class 300 includes all sizes.

_RING_FOR_CLASS_NPS: dict[int, dict[str, str]] = {
    150: {
        '1':       'R15',
        '1-1/4':   'R17',
        '1-1/2':   'R19',
        '2':       'R22',
        '2-1/2':   'R25',
        '3':       'R29',
        '3-1/2':   'R33',
        '4':       'R36',
        '5':       'R40',
        '6':       'R43',
        '8':       'R48',
        '10':      'R52',
        '12':      'R56',
        '14':      'R59',
        '16':      'R64',
        '18':      'R68',
        '20':      'R72',
        '24':      'R76',
    },
    300: {
        '1/2':     'R11',
        '3/4':     'R13',
        '1':       'R16',
        '1-1/4':   'R18',
        '1-1/2':   'R20',
        '2':       'R23',
        '2-1/2':   'R26',
        '3':       'R31',     # R30 for lapped flanges only (note 2)
        '3-1/2':   'R34',
        '4':       'R37',
        '5':       'R41',
        '6':       'R45',
        '8':       'R49',
        '10':      'R53',
        '12':      'R57',
        '14':      'R61',
        '16':      'R65',
        '18':      'R69',
        '20':      'R73',
        '24':      'R77',
    },
}

# Raised-portion (K) diameter per (NPS, class), in mm
# Per ASME B16.5 Mandatory Appendix II
_K_FOR_CLASS_NPS: dict[int, dict[str, float]] = {
    150: {
        '1':      63.5,
        '1-1/4':  73.0,
        '1-1/2':  82.5,
        '2':      102.0,
        '2-1/2':  121.0,
        '3':      133.0,
        '3-1/2':  154.0,
        '4':      171.0,
        '5':      194.0,
        '6':      219.0,
        '8':      273.0,
        '10':     330.0,
        '12':     406.0,
        '14':     425.0,
        '16':     483.0,
        '18':     546.0,
        '20':     597.0,
        '24':     711.0,
    },
    300: {
        '1/2':     51.0,
        '3/4':     63.5,
        '1':       70.0,
        '1-1/4':   79.5,
        '1-1/2':   90.5,
        '2':       108.0,
        '2-1/2':   127.0,
        '3':       146.0,
        '3-1/2':   159.0,
        '4':       175.0,
        '5':       210.0,
        '6':       241.0,
        '8':       302.0,
        '10':      356.0,
        '12':      413.0,
        '14':      457.0,
        '16':      508.0,
        '18':      575.0,
        '20':      635.0,
        '24':      749.0,
    },
}


def rtj_spec(
    nps:            Union[int, float, str],
    pressure_class: int = 300,
) -> RTJSpec:
    """
    Resolve the RTJ ring-groove spec for an ASME B16.5 flange.

    Parameters
    ----------
    nps : int | float | str
        Nominal pipe size. Accepts 4, '4', '4"', 1.5, '1-1/2', '1 1/2'.
    pressure_class : int
        Pressure class. v1 supports 150 and 300.

    Returns
    -------
    RTJSpec
    """
    from kenforma.flange import _normalize_nps

    if pressure_class not in _RING_FOR_CLASS_NPS:
        raise ValueError(
            f"RTJ class {pressure_class} not in v1 table. "
            f"Supported: {sorted(_RING_FOR_CLASS_NPS.keys())}"
        )

    label = _normalize_nps(nps)
    class_map = _RING_FOR_CLASS_NPS[pressure_class]
    if label not in class_map:
        valid = sorted(class_map.keys())
        raise ValueError(
            f"NPS {label} not available with RTJ for Class "
            f"{pressure_class}. Supported: {valid}"
        )

    ring_no = class_map[label]
    P, E, F, R = _RING_TABLE[ring_no]
    K = _K_FOR_CLASS_NPS[pressure_class][label]

    return RTJSpec(
        ring_number       = ring_no,
        nps_label         = label,
        pressure_class    = pressure_class,
        pitch_dia_mm      = P,
        groove_depth_mm   = E,
        groove_width_mm   = F,
        bottom_radius_mm  = R,
        raised_dia_mm     = K,
    )
