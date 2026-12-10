"""
kenforma.pipe
=============
ASME B36.10M / B36.19M pipe dimension lookup.

Usage
-----
    from kenforma.pipe import pipe_size

    p = pipe_size(2, 40)          # NPS 2", Schedule 40
    print(p.OD, p.ID, p.wall)    # plain floats in inches

    # Unpack directly
    OD, ID = pipe_size(2, 40).OD, pipe_size(2, 40).ID

    # Use in a sketch
    @part.sketch(part.XY_plane)
    def pipe_profile(sk):
        p = pipe_size(2, 40)
        O = sk.point(0, 0, name='O')
        sk.circle(O, radius=p.OD / 2, name='outer')
        sk.circle(O, radius=p.ID / 2, name='inner')
        sk.constrain(sk.fixed_point(O))
        return sk

Supported
---------
NPS sizes (inches): 1/8, 1/4, 3/8, 1/2, 3/4, 1, 1-1/4, 1-1/2,
    2, 2-1/2, 3, 3-1/2, 4, 5, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24
    (from NPS 14 the OD equals the NPS).
ASME B36.10M schedules (carbon/alloy steel, welded and seamless):
    10, 20, 30, 40, 60, 80, 100, 120, 140, 160 where tabulated below
    (NPS 22 has no Sch 40; Sch 10 is 0.250" at NPS 14-24).
    STD, XS and XXS are identification walls, not schedule numbers, and
    each has its own row: STD equals Sch 40 through NPS 10 and is 0.375"
    from NPS 12; XS equals Sch 80 through NPS 8 and is 0.500" from
    NPS 10; XXS is NPS 1/8 to 12 except 3-1/2.
    Sch 160 and XXS at NPS 1/8, 1/4 and 3/8 are the rows the 2018
    edition added (adapted from ASME B16.11-2011).
ASME B36.19M schedules (stainless steel): 5S (NPS 1/2 to 24),
    10S (NPS 1/8 to 24), 40S, 80S (NPS 1/8 to 24 except 22).
    Pass them as strings: '10S'.

Standards: ASME B36.10M-2018 and ASME B36.19M-2018, Table 2.1 of each
(values in inches).
"""

from __future__ import annotations
from typing import NamedTuple


# ── Pipe dimension table — ASME B36.10M ───────────────────────────────────────
# Key: (NPS_float, schedule) — schedule is an int for B36.10M schedule
# numbers, or a str for 'XXS' and the B36.19M 'nS' schedules (below).
# Value: (OD_inches, wall_inches)
# NPS stored as float: 0.125, 0.25, 0.375, 0.5, 0.75, 1, 1.25, 1.5, 2 ...

_TABLE: dict[tuple[float, object], tuple[float, float]] = {
    # ── NPS 1/8 ────────────────────────────────────────────────────────────────
    (0.125, 10):  (0.405, 0.049), (0.125, 40):  (0.405, 0.068),
    (0.125, 80):  (0.405, 0.095), (0.125, 160): (0.405, 0.124),
    # ── NPS 1/4 ────────────────────────────────────────────────────────────────
    (0.25,  10):  (0.540, 0.065), (0.25,  40):  (0.540, 0.088),
    (0.25,  80):  (0.540, 0.119), (0.25,  160): (0.540, 0.145),
    # ── NPS 3/8 ────────────────────────────────────────────────────────────────
    (0.375, 10):  (0.675, 0.065), (0.375, 40):  (0.675, 0.091),
    (0.375, 80):  (0.675, 0.126), (0.375, 160): (0.675, 0.158),
    # ── NPS 1/2 ────────────────────────────────────────────────────────────────
    (0.5,   10):  (0.840, 0.083), (0.5,   40):  (0.840, 0.109),
    (0.5,   80):  (0.840, 0.147), (0.5,   160): (0.840, 0.188),
    # ── NPS 3/4 ────────────────────────────────────────────────────────────────
    (0.75,  10):  (1.050, 0.083), (0.75,  40):  (1.050, 0.113),
    (0.75,  80):  (1.050, 0.154), (0.75,  160): (1.050, 0.219),
    # ── NPS 1 ──────────────────────────────────────────────────────────────────
    (1,     10):  (1.315, 0.109), (1,     40):  (1.315, 0.133),
    (1,     80):  (1.315, 0.179), (1,     160): (1.315, 0.250),
    # ── NPS 1-1/4 ──────────────────────────────────────────────────────────────
    (1.25,  10):  (1.660, 0.109), (1.25,  40):  (1.660, 0.140),
    (1.25,  80):  (1.660, 0.191), (1.25,  160): (1.660, 0.250),
    # ── NPS 1-1/2 ──────────────────────────────────────────────────────────────
    (1.5,   10):  (1.900, 0.109), (1.5,   40):  (1.900, 0.145),
    (1.5,   80):  (1.900, 0.200), (1.5,   160): (1.900, 0.281),
    # ── NPS 2 ──────────────────────────────────────────────────────────────────
    (2,     10):  (2.375, 0.109), (2,     40):  (2.375, 0.154),
    (2,     80):  (2.375, 0.218), (2,     160): (2.375, 0.344),
    # ── NPS 2-1/2 ──────────────────────────────────────────────────────────────
    (2.5,   10):  (2.875, 0.120), (2.5,   40):  (2.875, 0.203),
    (2.5,   80):  (2.875, 0.276), (2.5,   160): (2.875, 0.375),
    # ── NPS 3 ──────────────────────────────────────────────────────────────────
    (3,     10):  (3.500, 0.120), (3,     40):  (3.500, 0.216),
    (3,     80):  (3.500, 0.300), (3,     160): (3.500, 0.438),
    # ── NPS 3-1/2 ──────────────────────────────────────────────────────────────
    (3.5,   10):  (4.000, 0.120), (3.5,   40):  (4.000, 0.226),
    (3.5,   80):  (4.000, 0.318),
    # ── NPS 4 ──────────────────────────────────────────────────────────────────
    (4,     10):  (4.500, 0.120), (4,     40):  (4.500, 0.237),
    (4,     80):  (4.500, 0.337), (4,     120): (4.500, 0.438),
    (4,     160): (4.500, 0.531),
    # ── NPS 5 ──────────────────────────────────────────────────────────────────
    (5,     10):  (5.563, 0.134), (5,     40):  (5.563, 0.258),
    (5,     80):  (5.563, 0.375), (5,     120): (5.563, 0.500),
    (5,     160): (5.563, 0.625),
    # ── NPS 6 ──────────────────────────────────────────────────────────────────
    (6,     10):  (6.625, 0.134), (6,     40):  (6.625, 0.280),
    (6,     80):  (6.625, 0.432), (6,     120): (6.625, 0.562),
    (6,     160): (6.625, 0.719),
    # ── NPS 8 ──────────────────────────────────────────────────────────────────
    (8,     10):  (8.625, 0.148), (8,     20):  (8.625, 0.250),
    (8,     30):  (8.625, 0.277), (8,     40):  (8.625, 0.322),
    (8,     60):  (8.625, 0.406), (8,     80):  (8.625, 0.500),
    (8,     100): (8.625, 0.594), (8,     120): (8.625, 0.719),
    (8,     140): (8.625, 0.812), (8,     160): (8.625, 0.906),
    # ── NPS 10 ─────────────────────────────────────────────────────────────────
    (10,    10):  (10.750, 0.165), (10,   20):  (10.750, 0.250),
    (10,    30):  (10.750, 0.307), (10,   40):  (10.750, 0.365),
    (10,    60):  (10.750, 0.500), (10,   80):  (10.750, 0.594),
    (10,    100): (10.750, 0.719), (10,   120): (10.750, 0.844),
    (10,    140): (10.750, 1.000), (10,   160): (10.750, 1.125),
    # ── NPS 12 ─────────────────────────────────────────────────────────────────
    (12,    10):  (12.750, 0.180), (12,   20):  (12.750, 0.250),
    (12,    30):  (12.750, 0.330), (12,   40):  (12.750, 0.406),
    (12,    60):  (12.750, 0.562), (12,   80):  (12.750, 0.688),
    (12,    100): (12.750, 0.844), (12,   120): (12.750, 1.000),
    (12,    140): (12.750, 1.125), (12,   160): (12.750, 1.312),
}

# ── ASME B36.10M XXS (double extra strong) walls, inches ──────────────────────
# B36.10M-2018 Table 2.1; XXS is not a schedule number and is not Sch 160
# (NPS 8 XXS 0.875 is thinner than Sch 160 0.906). NPS 1/8-3/8 XXS (and
# Sch 160) were added in the 2018 edition. No XXS for NPS 3-1/2.
_XXS_WALL_IN: dict[float, float] = {
    0.125: 0.190, 0.25: 0.238, 0.375: 0.252,
    0.5: 0.294, 0.75: 0.308, 1: 0.358, 1.25: 0.382, 1.5: 0.400,
    2: 0.436, 2.5: 0.552, 3: 0.600, 4: 0.674, 5: 0.750, 6: 0.864,
    8: 0.875, 10: 1.000, 12: 1.000,
}

# ── ASME B36.19M stainless walls, inches (5S, 10S, 40S, 80S) ──────────────────
# B36.19M-2018 Table 2.1. None = not listed (5S starts at NPS 1/2). OD is
# the B36.10M OD for the same NPS. 40S/80S equal Sch 40/80 except NPS 12
# 40S (0.375) and NPS 10/12 80S (0.500).
_B36_19M_WALL_IN: dict[float, tuple] = {
    #        5S     10S    40S    80S
    0.125: (None,  0.049, 0.068, 0.095),
    0.25:  (None,  0.065, 0.088, 0.119),
    0.375: (None,  0.065, 0.091, 0.126),
    0.5:   (0.065, 0.083, 0.109, 0.147),
    0.75:  (0.065, 0.083, 0.113, 0.154),
    1:     (0.065, 0.109, 0.133, 0.179),
    1.25:  (0.065, 0.109, 0.140, 0.191),
    1.5:   (0.065, 0.109, 0.145, 0.200),
    2:     (0.065, 0.109, 0.154, 0.218),
    2.5:   (0.083, 0.120, 0.203, 0.276),
    3:     (0.083, 0.120, 0.216, 0.300),
    3.5:   (0.083, 0.120, 0.226, 0.318),
    4:     (0.083, 0.120, 0.237, 0.337),
    5:     (0.109, 0.134, 0.258, 0.375),
    6:     (0.109, 0.134, 0.280, 0.432),
    8:     (0.109, 0.148, 0.322, 0.500),
    10:    (0.134, 0.165, 0.365, 0.500),
    12:    (0.156, 0.180, 0.375, 0.500),
    14:    (0.156, 0.188, 0.375, 0.500),
    16:    (0.165, 0.188, 0.375, 0.500),
    18:    (0.165, 0.188, 0.375, 0.500),
    20:    (0.188, 0.218, 0.375, 0.500),
    22:    (0.188, 0.218, None,  None),
    24:    (0.218, 0.250, 0.375, 0.500),
}

# ── ASME B36.10M NPS 14-24 schedule walls, inches ─────────────────────────────
# B36.10M-2018 Table 2.1. OD = NPS from NPS 14. Sch 10 is 0.250 at NPS
# 14-24 (one chart's Sch 10 column repeats the 10S wall; B36.19M itself
# notes 10S differs from B36.10M Sch 10 at NPS 14-22). No Sch 40 at NPS 22
# (not in the standard). No XXS from NPS 14.
_B36_10M_14_24_WALL_IN: dict[float, dict[int, float]] = {
    14: {10: 0.250, 20: 0.312, 30: 0.375, 40: 0.438, 60: 0.594, 80: 0.750,
         100: 0.938, 120: 1.094, 140: 1.250, 160: 1.406},
    16: {10: 0.250, 20: 0.312, 30: 0.375, 40: 0.500, 60: 0.656, 80: 0.844,
         100: 1.031, 120: 1.219, 140: 1.438, 160: 1.594},
    18: {10: 0.250, 20: 0.312, 30: 0.438, 40: 0.562, 60: 0.750, 80: 0.938,
         100: 1.156, 120: 1.375, 140: 1.562, 160: 1.781},
    20: {10: 0.250, 20: 0.375, 30: 0.500, 40: 0.594, 60: 0.812, 80: 1.031,
         100: 1.281, 120: 1.500, 140: 1.750, 160: 1.969},
    22: {10: 0.250, 20: 0.375, 30: 0.500, 60: 0.875, 80: 1.125,
         100: 1.375, 120: 1.625, 140: 1.875, 160: 2.125},
    24: {10: 0.250, 20: 0.375, 30: 0.562, 40: 0.688, 60: 0.969,
         80: 1.219, 100: 1.531, 120: 1.812, 140: 2.062, 160: 2.344},
}
for _nps, _row in _B36_10M_14_24_WALL_IN.items():
    for _sch, _wall in _row.items():
        _TABLE[(float(_nps), _sch)] = (float(_nps), _wall)

# ── ASME B36.10M STD / XS identification walls, inches ────────────────────────
# B36.10M-2018 Table 2.1: STD = Sch 40 through NPS 10, then 0.375; XS =
# Sch 80 through NPS 8, then 0.500 (NPS 14 included: one chart tags
# 0.469 as XS there; four others give 0.500).
_STD_WALL_IN: dict[float, float] = {}
_XS_WALL_IN: dict[float, float] = {}
for (_nps, _sch), (_od, _wall) in list(_TABLE.items()):
    if _sch == 40 and _nps <= 10:
        _STD_WALL_IN[_nps] = _wall
    if _sch == 80 and _nps <= 8:
        _XS_WALL_IN[_nps] = _wall
for _nps in (12, 14, 16, 18, 20, 22, 24):
    _STD_WALL_IN[float(_nps)] = 0.375
for _nps in (10, 12, 14, 16, 18, 20, 22, 24):
    _XS_WALL_IN[float(_nps)] = 0.500
del _row, _od
_OD_IN: dict[float, float] = {n: od for (n, _), (od, _) in _TABLE.items()}
for _nps, _wall in _XXS_WALL_IN.items():
    _TABLE[(float(_nps), 'XXS')] = (_OD_IN[_nps], _wall)
for _nps, _walls in _B36_19M_WALL_IN.items():
    for _sch, _wall in zip(('5S', '10S', '40S', '80S'), _walls):
        if _wall is not None:
            _TABLE[(float(_nps), _sch)] = (_OD_IN[_nps], _wall)
for _nps, _wall in _STD_WALL_IN.items():
    _TABLE[(float(_nps), 'STD')] = (_OD_IN[_nps], _wall)
for _nps, _wall in _XS_WALL_IN.items():
    _TABLE[(float(_nps), 'XS')] = (_OD_IN[_nps], _wall)
del _nps, _wall, _walls, _sch

# Named schedule aliases → schedule key
_SCH_ALIAS: dict[str, object] = {
    'std': 'STD', 'standard': 'STD',
    'xs':  'XS', 'extra strong': 'XS', 'extra-strong': 'XS',
    'xxs': 'XXS', 'double extra strong': 'XXS',
}
_STAINLESS_SCH = ('5s', '10s', '40s', '80s')


def _sch_sort_key(sch):
    if isinstance(sch, str):
        num = sch[:-1] if sch.endswith('S') else ''
        return (1, int(num) if num.isdigit() else 10**6, sch)
    return (0, sch, '')


class PipeSize(NamedTuple):
    """
    ASME B36.10M / B36.19M pipe dimensions.

    All values are plain Python floats in inches.
    Use with UnitSystem('inch', ...) or multiply by your unit registry.

    Attributes
    ----------
    nominal   : float  — NPS nominal size in inches (e.g. 2.0)
    schedule  : int or str — schedule number (e.g. 40), or 'STD',
                'XS', 'XXS', '5S', '10S', '40S', '80S'
    OD        : float  — outside diameter, inches
    ID        : float  — inside diameter, inches
    wall      : float  — wall thickness, inches
    """
    nominal:  float
    schedule: object
    OD:       float
    ID:       float
    wall:     float

    def __repr__(self):
        return (f"PipeSize(NPS {self.nominal}\", Sch {self.schedule}: "
                f"OD={self.OD:.3f}\" ID={self.ID:.3f}\" wall={self.wall:.3f}\")")


def pipe_size(nps, schedule=40) -> PipeSize:
    """
    Look up ASME B36.10M / B36.19M pipe dimensions.

    Parameters
    ----------
    nps : float or int or str
        Nominal pipe size in inches. Accepts:
            2        → NPS 2"
            1.5      → NPS 1-1/2"
            '2 in'   → NPS 2"
            '1-1/2'  → NPS 1-1/2"
    schedule : int or str
        Pipe schedule. Accepts:
            40       → Schedule 40
            'Sch 40' → Schedule 40
            'schedule 40' → Schedule 40
            '80'     → Schedule 80
            'STD'    → standard wall (Sch 40 through NPS 10)
            'XS'     → extra strong wall (Sch 80 through NPS 8)
            'XXS'    → double extra strong (its own wall, not Sch 160)
            '10S'    → B36.19M stainless Schedule 10S (also 5S, 40S, 80S)

    Returns
    -------
    PipeSize
        Named tuple with .OD, .ID, .wall, .nominal, .schedule
        All dimensions in inches as plain Python floats.

    Raises
    ------
    KeyError
        If the NPS / schedule combination is not in the table (for
        example NPS 1/8 Sch 160 or XXS, or 5S below NPS 1/2).

    Examples
    --------
    >>> p = pipe_size(2, 40)
    >>> p.OD
    2.375
    >>> p.ID
    2.067

    >>> OD = pipe_size(3, 80).OD   # 3.500"
    >>> ID = pipe_size(3, 80).ID   # 2.900"
    """
    # ── Strip pint quantities ────────────────────────────────────────────────
    # NPS and schedule are catalogue *labels*, not dimensions — NPS 1.5 is a
    # name, not an inch and a half. Authors reasonably write them either way,
    # so accept a Quantity and take its magnitude.
    # (This used to say the AST transformer wrapped the literals. That
    # transformer was deleted in Tier 1.5 Phase E; the tolerance is for
    # callers, not for it.)
    if hasattr(nps, 'magnitude'):
        nps = float(nps.magnitude)
    if hasattr(schedule, 'magnitude'):
        schedule = int(float(schedule.magnitude))

    # ── Parse NPS ─────────────────────────────────────────────────────────────
    if isinstance(nps, str):
        nps = nps.strip().lower().replace(' in', '').replace('"', '').strip()
        if '-' in nps and '/' in nps:
            # '1-1/2' → 1.5
            whole, frac = nps.split('-', 1)
            num, den = frac.split('/')
            nps = float(whole) + float(num) / float(den)
        elif '/' in nps:
            # '1/2' → 0.5
            num, den = nps.split('/')
            nps = float(num) / float(den)
        else:
            nps = float(nps)
    nps = float(nps)

    # ── Parse schedule ─────────────────────────────────────────────────────────
    if isinstance(schedule, str):
        s = schedule.strip().lower().replace('schedule', '').replace('sch', '').strip()
        if s in _SCH_ALIAS:
            schedule = _SCH_ALIAS[s]
        elif s.replace(' ', '') in _STAINLESS_SCH:
            schedule = s.replace(' ', '').upper()
        else:
            schedule = int(s)
    if not isinstance(schedule, str):
        schedule = int(schedule)

    # ── Look up ────────────────────────────────────────────────────────────────
    key = (nps, schedule)
    if key not in _TABLE:
        available_sch = sorted(set(k[1] for k in _TABLE if k[0] == nps),
                               key=_sch_sort_key)
        available_nps = sorted(set(k[0] for k in _TABLE))
        if nps not in [k[0] for k in _TABLE]:
            raise KeyError(
                f"NPS {nps}\" not in the B36.10M / B36.19M table. "
                f"Available NPS: {available_nps}"
            )
        raise KeyError(
            f"Schedule {schedule} not available for NPS {nps}\" in the "
            f"B36.10M / B36.19M table. "
            f"Available schedules for this NPS: {available_sch}"
        )

    od, wall = _TABLE[key]
    id_ = round(od - 2 * wall, 6)
    return PipeSize(nominal=nps, schedule=schedule, OD=od, ID=id_, wall=wall)
