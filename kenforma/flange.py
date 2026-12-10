"""
kenforma.flange
===============
ASME B16.5 pipe flange spec database for slip-on raised-face / flat-face
flanges, NPS 1/2 through NPS 24, Classes 150 and 300.

Looks up flange dimensions by nominal pipe size (NPS) and pressure class.
Geometry is built by ``Part.flange()`` from the resolved spec.

Usage
-----
    from kenforma.flange import flange_spec

    f = flange_spec(nps=4, pressure_class=150)
    print(f.flange_od)         # 9.00 in
    print(f.bolt_circle)       # 7.50 in
    print(f.n_bolts)           # 8
    print(f.bolt_hole_dia)     # 0.75 in (B16.5 chart hole)
    print(f.cut_bolt_hole_dia) # 0.8125 in (default cut: chart + 1/16 in, non-standard)
    print(f.thickness)         # 0.94 in (pre-2003 convention; includes 1/16" RF)
    print(f.raised_face_dia)   # 6.19 in
    print(f.bore_dia)          # 4.57 in (slip-on bore B, not pipe OD)

References
----------
- ASME B16.5-2020, Pipe Flanges and Flanged Fittings: NPS 1/2 through
  NPS 24 Metric/Inch Standard. The standard itself is paywalled; slip-on
  bore B, hub diameter X, and length through hub Y below are taken from
  two independent published distributor charts (see the spec-table
  comment). Those charts, and this table, store Class 150/300 tf and Y
  in the pre-2003 convention, which includes the 0.06 in raised face.
  B16.5-2003 and later (Table 8C in B16.5-2020) tabulate tf and Y
  excluding the raised face (NPS 4 Class 150: tf 0.88 / Y 1.25 versus
  0.94 / 1.31 stored). Overall length is stored Y = Y(2020) + RF.

Class 150 and 300 are covered in v1. Higher pressure classes (400+) and
larger sizes (NPS > 24, covered by ASME B16.47) are deferred. Face types
RF (raised face, default) and FF (flat face — same dimensions, different
geometry) are supported. RTJ (ring-type joint) requires an additional
groove per B16.20 and is deferred.

Important spec note
-------------------
For Class 150 and 300, this table stores flange thickness in the
pre-2003 ASME B16.5 convention, which INCLUDES the 1/16" (1.6 mm)
raised face height. B16.5-2003 and later (Table 8C in B16.5-2020)
tabulate tf EXCLUDING the raised face at every class (B16.5-2020
para. 6.4.1: the 0.06 in RF on Classes 150/300 and the 0.25 in RF on
Classes 400-2500 are "in addition to the minimum flange thickness, tf").
The pre-2003 tables excluded the RF only from Class 400 up.
The spec record below records nominal thickness (the stored pre-2003
value) and exposes a `disc_thickness` property that subtracts RF height
when needed to find the flange disk thickness alone.
"""

from __future__ import annotations

from typing import NamedTuple, Union
import re


# Raised face heights per ASME B16.5
_RF_HEIGHT_LOW = 0.0625   # 1/16" — Classes 150, 300
_RF_HEIGHT_HIGH = 0.250   # 1/4"  — Classes 400, 600, 900, 1500, 2500

# Part.flange default extra on the B16.5 chart hole (1/16 in). Non-standard
# oversize: the chart hole already includes bolt clearance. cut_bolt_hole_dia
# reports that default cut; bolt_clearance=0 * inch cuts the chart hole.
_DEFAULT_BOLT_CLEARANCE_IN = 0.0625


class FlangeSpec(NamedTuple):
    """Resolved ASME B16.5 flange spec, dimensions in inches."""
    nps:                Union[int, float, str]   # nominal pipe size (e.g. 4, 1.5, '1-1/2')
    nps_label:          str                       # canonical label, e.g. '4', '1-1/2'
    pressure_class:     int                       # 150 or 300 in v1
    face_type:          str                       # 'RF' (raised face) or 'FF' (flat face)
    bore_dia:           float                     # slip-on bore B, in (larger than pipe OD)
    flange_od:          float                     # disk outside diameter, in (O in chart)
    thickness:          float                     # nominal flange thickness, in (tf in chart)
    hub_dia:            float                     # hub OD at base, in (X in chart)
    hub_length:         float                     # length through hub, in (Y in chart)
    bolt_circle:        float                     # bolt circle diameter, in (W)
    n_bolts:            int                       # number of bolts
    bolt_hole_dia:      float                     # B16.5 chart bolt-hole diameter, in
    raised_face_dia:    float                     # diameter of raised face, in (G)
    raised_face_height: float                     # height of raised face above disk, in

    @property
    def disc_thickness(self) -> float:
        """Flange disk thickness (the cylindrical disc part).

        For Class 150/300, stored thickness is the pre-2003 convention
        (includes the raised face); return the disk-only thickness so
        geometry can stack the RF on top.
        """
        if self.pressure_class in (150, 300):
            return self.thickness - self.raised_face_height
        return self.thickness

    @property
    def cut_bolt_hole_dia(self) -> float:
        """Bolt-hole diameter ``Part.flange`` cuts when ``bolt_clearance`` is omitted.

        Equal to the B16.5 chart hole (``bolt_hole_dia``) plus 1/16 in.
        That default is non-standard and oversize versus B16.5: the chart
        hole already includes bolt clearance (e.g. 0.75 in for 5/8 bolts).
        ``Part.flange(..., bolt_clearance=0 * inch)`` cuts the chart hole.
        This property is read-only and always reports the default cut; it
        is not a parameter. An explicit ``bolt_clearance=`` on
        ``Part.flange`` still wins at build time.
        """
        return self.bolt_hole_dia + _DEFAULT_BOLT_CLEARANCE_IN

    @property
    def flange_od_mm(self) -> float:    return self.flange_od * 25.4
    @property
    def bolt_circle_mm(self) -> float:  return self.bolt_circle * 25.4
    @property
    def thickness_mm(self) -> float:    return self.thickness * 25.4


# ── Spec table ────────────────────────────────────────────────────────────────
# nps_label : (bore_B, flange_O, thickness_tf, hub_X, hub_Y,
#              bolt_circle, n_bolts, bolt_hole_dia, raised_face_dia)
# All in inches.
#
# Slip-on bore B, hub diameter X, and length through hub Y are ASME B16.5
# slip-on dimensions. B16.5 itself is paywalled; values were cross-checked
# against two independent published distributor charts:
#
# 1. Piping Designer, "Flange - Slip-on, ANSI Class 150, B16.5 (in)"
#    https://www.piping-designer.com/index.php/datasheets/flange-datasheets/237-slip-on-flange-datasheet/1424-flange-slip-on-ansi-class-150-b16-5-in
#    and "Flange - Slip-on, ANSI Class 300, B16.5 (in)"
#    https://www.piping-designer.com/datasheets/flange-datasheets/slip-on-flange-datasheets/1425-flange-slip-on-ansi-class-300-b16-5-in
#    (inch-fraction dedicated slip-on datasheets: bore E, hub at base J,
#    length of hub L).
#
# 2. Texas Flange, "ASME B16.5 Class 150 Flange Dimensions"
#    https://texasflange.com/products/flange-dims-weights/ansi-b16-5-forged-flanges/class-150/
#    and "ASME B16.5 Class 300 Flange Dimensions"
#    https://texasflange.com/products/flange-dims-weights/ansi-b16-5-forged-flanges/class-300/
#    (two-decimal reprint: slip-on bore B, hub X; Class 150 length through
#    hub is column Thr; Class 300 L3 is the lap-joint length on NPS ≥ 10,
#    so Class 300 Y follows the dedicated slip-on charts in (1)).
#
# Two-decimal inch values follow Texas Flange's ASME reprint. Piping
# Designer publishes the same sizes as fractions (Class 300 NPS 6 hub X
# is 8 1/8 in). Where those fractions land on x.x25, Texas Flange lists
# 2.12 / 4.62 / 8.12 / 12.62 / 23.12 / 27.62; some dedicated slip-on
# catalogs round the same fractions half-up by 0.01. This table stores
# the Texas Flange two-decimal reprint. Class 150 has hub X < raised-face
# G on every row. Class 300 has X ≥ G on NPS 1/2, 3/4, 1, 1-1/4 and on
# NPS ≥ 14 (chart fact, not the Class 150 copy-from-G defect).

# Class 150
_CLASS_150: dict[str, tuple] = {
    #              B      O    tf     X     Y     W    n   hole   G
    '1/2':     (0.88,  3.50, 0.44, 1.19, 0.62, 2.38, 4, 0.625, 1.38),
    '3/4':     (1.09,  3.88, 0.50, 1.50, 0.62, 2.75, 4, 0.625, 1.69),
    '1':       (1.36,  4.25, 0.56, 1.94, 0.69, 3.12, 4, 0.625, 2.00),
    '1-1/4':   (1.70,  4.62, 0.62, 2.31, 0.81, 3.50, 4, 0.625, 2.50),
    '1-1/2':   (1.95,  5.00, 0.69, 2.56, 0.88, 3.88, 4, 0.625, 2.88),
    '2':       (2.44,  6.00, 0.75, 3.06, 1.00, 4.75, 4, 0.750, 3.62),
    '2-1/2':   (2.94,  7.00, 0.88, 3.56, 1.12, 5.50, 4, 0.750, 4.12),
    '3':       (3.57,  7.50, 0.94, 4.25, 1.19, 6.00, 4, 0.750, 5.00),
    '3-1/2':   (4.07,  8.50, 0.94, 4.81, 1.25, 7.00, 8, 0.750, 5.50),
    '4':       (4.57,  9.00, 0.94, 5.31, 1.31, 7.50, 8, 0.750, 6.19),
    '5':       (5.66,  10.0, 0.94, 6.44, 1.44, 8.50, 8, 0.875, 7.31),
    '6':       (6.72,  11.0, 1.00, 7.56, 1.56, 9.50, 8, 0.875, 8.50),
    '8':       (8.72,  13.5, 1.12, 9.69, 1.75, 11.75, 8, 0.875, 10.62),
    '10':      (10.88, 16.0, 1.19, 12.00, 1.94, 14.25, 12, 1.000, 12.75),
    '12':      (12.88, 19.0, 1.25, 14.38, 2.19, 17.00, 12, 1.000, 15.00),
    '14':      (14.14, 21.0, 1.38, 15.75, 2.25, 18.75, 12, 1.125, 16.25),
    '16':      (16.16, 23.5, 1.44, 18.00, 2.50, 21.25, 16, 1.125, 18.50),
    '18':      (18.18, 25.0, 1.56, 19.88, 2.69, 22.75, 16, 1.250, 21.00),
    '20':      (20.20, 27.5, 1.69, 22.00, 2.88, 25.00, 20, 1.250, 23.00),
    '24':      (24.25, 32.0, 1.88, 26.12, 3.25, 29.50, 20, 1.375, 27.25),
}

# Class 300
_CLASS_300: dict[str, tuple] = {
    #              B      O    tf     X     Y     W    n   hole   G
    '1/2':     (0.88,  3.75, 0.56, 1.50, 0.88, 2.62, 4, 0.625, 1.38),
    '3/4':     (1.09,  4.62, 0.62, 1.88, 1.00, 3.25, 4, 0.750, 1.69),
    '1':       (1.36,  4.88, 0.69, 2.12, 1.06, 3.50, 4, 0.750, 2.00),
    '1-1/4':   (1.70,  5.25, 0.75, 2.50, 1.06, 3.88, 4, 0.750, 2.50),
    '1-1/2':   (1.95,  6.12, 0.81, 2.75, 1.19, 4.50, 4, 0.875, 2.88),
    '2':       (2.44,  6.50, 0.88, 3.31, 1.31, 5.00, 8, 0.750, 3.62),
    '2-1/2':   (2.94,  7.50, 1.00, 3.94, 1.50, 5.88, 8, 0.875, 4.12),
    '3':       (3.57,  8.25, 1.12, 4.62, 1.69, 6.62, 8, 0.875, 5.00),
    '3-1/2':   (4.07,  9.00, 1.19, 5.25, 1.75, 7.25, 8, 0.875, 5.50),
    '4':       (4.57,  10.0, 1.25, 5.75, 1.88, 7.88, 8, 0.875, 6.19),
    '5':       (5.66,  11.0, 1.38, 7.00, 2.00, 9.25, 8, 0.875, 7.31),
    '6':       (6.72,  12.5, 1.44, 8.12, 2.06, 10.62, 12, 0.875, 8.50),
    '8':       (8.72,  15.0, 1.62, 10.25, 2.44, 13.00, 12, 1.000, 10.62),
    '10':      (10.88, 17.5, 1.88, 12.62, 2.62, 15.25, 16, 1.125, 12.75),
    '12':      (12.88, 20.5, 2.00, 14.75, 2.88, 17.75, 16, 1.250, 15.00),
    '14':      (14.14, 23.0, 2.12, 16.75, 3.00, 20.25, 20, 1.250, 16.25),
    '16':      (16.16, 25.5, 2.25, 19.00, 3.25, 22.50, 20, 1.375, 18.50),
    '18':      (18.18, 28.0, 2.38, 21.00, 3.50, 24.75, 24, 1.375, 21.00),
    '20':      (20.20, 30.5, 2.50, 23.12, 3.75, 27.00, 24, 1.375, 23.00),
    '24':      (24.25, 36.0, 2.75, 27.62, 4.19, 32.00, 24, 1.625, 27.25),
}


_TABLES = {150: _CLASS_150, 300: _CLASS_300}


# ── Spec parsing ──────────────────────────────────────────────────────────────

# Accepts: 4, '4', '4"', '1.5', '1-1/2', '1 1/2', '11/2'
_RE_SIMPLE = re.compile(r'^\s*(\d+)\s*(?:["\']?)?\s*$')
_RE_DECIMAL = re.compile(r'^\s*(\d+\.\d+)\s*(?:["\']?)?\s*$')
_RE_FRACTION = re.compile(
    r'^\s*(\d+)?\s*[-\s]*(\d+)\s*/\s*(\d+)\s*(?:["\']?)?\s*$'
)


def _normalize_nps(nps: Union[int, float, str]) -> str:
    """Convert any accepted NPS form to canonical label like '4' or '1-1/2'."""
    if isinstance(nps, int):
        return str(nps)
    if isinstance(nps, float):
        if nps.is_integer():
            return str(int(nps))
        # Convert decimal to fraction (only common ones)
        for label, val in [
            ('1/2', 0.5), ('3/4', 0.75),
            ('1-1/4', 1.25), ('1-1/2', 1.5),
            ('2-1/2', 2.5), ('3-1/2', 3.5),
        ]:
            if abs(nps - val) < 0.01:
                return label
        raise ValueError(f"Cannot convert NPS {nps} to a standard size label")
    raw = str(nps).strip().rstrip('"').rstrip("'").strip()
    # Try simple integer
    m = _RE_SIMPLE.match(raw)
    if m:
        return m.group(1)
    # Try decimal
    m = _RE_DECIMAL.match(raw)
    if m:
        return _normalize_nps(float(m.group(1)))
    # Try fraction
    m = _RE_FRACTION.match(raw)
    if m:
        whole = m.group(1)
        num   = m.group(2)
        den   = m.group(3)
        if whole:
            return f'{whole}-{num}/{den}'
        return f'{num}/{den}'
    raise ValueError(
        f"Cannot parse NPS '{nps}'. Recognized forms: 4, '4', '4\"', "
        f"1.5, '1-1/2', '1 1/2'."
    )


def flange_spec(
    nps:            Union[int, float, str],
    pressure_class: int = 150,
    face_type:      str = 'RF',
) -> FlangeSpec:
    """
    Resolve an ASME B16.5 flange spec by nominal pipe size and class.

    Parameters
    ----------
    nps : int | float | str
        Nominal pipe size. Accepts 4, '4', '4"', 1.5, '1-1/2', '1 1/2'.
    pressure_class : int
        Pressure class. v1 supports 150 and 300.
    face_type : str
        'RF' (raised face, default) or 'FF' (flat face). Same dimensions,
        different geometry — flat face has no raised seating boss.

    Returns
    -------
    FlangeSpec
    """
    if pressure_class not in _TABLES:
        raise ValueError(
            f"Pressure class {pressure_class} not in v1 table. "
            f"Supported: {sorted(_TABLES.keys())}"
        )
    if face_type not in ('RF', 'FF', 'RTJ'):
        raise ValueError(f"face_type must be 'RF', 'FF', or 'RTJ', got '{face_type}'")

    label = _normalize_nps(nps)
    if label not in _TABLES[pressure_class]:
        raise ValueError(
            f"NPS {label} not in v1 Class {pressure_class} table. "
            f"Supported: {list(_TABLES[pressure_class].keys())}"
        )
    bore, D, tf, X, Y, K, n, hole, G = _TABLES[pressure_class][label]

    # Raised face height: 1/16" for Class 150/300 RF, 1/4" for higher.
    # FF has no raised face. RTJ has its own raised portion (diameter K
    # from B16.20) — handled by Part.flange separately, so keep RF height
    # at 0 here for RTJ. The K-portion comes from kenforma.rtj.
    rf_h = _RF_HEIGHT_LOW if pressure_class <= 300 else _RF_HEIGHT_HIGH
    if face_type in ('FF', 'RTJ'):
        rf_h = 0.0   # FF has no raised face; RTJ uses its own raised portion

    return FlangeSpec(
        nps                = nps,
        nps_label          = label,
        pressure_class     = pressure_class,
        face_type          = face_type,
        bore_dia           = bore,
        flange_od          = D,
        thickness          = tf,
        hub_dia            = X,
        hub_length         = Y,
        bolt_circle        = K,
        n_bolts            = n,
        bolt_hole_dia      = hole,
        raised_face_dia    = G,
        raised_face_height = rf_h,
    )
