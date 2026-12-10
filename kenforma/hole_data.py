"""
kenforma.hole_data
==================
Clearance, counterbore, and size lists for the Hole Wizard chart.

Stdlib only. Importing this module must not import ``kenforma.part``
or ``kenforma.geometry``. ``kenforma.hole`` is the lookup
``Part.hole`` and the dialog call; the dialog does not embed these
diameters.

ISO 273:1979 fine / medium / coarse, millimetres. ASME B18.2.8-1999
close / normal / loose, inches, the tabulated minimum. #12 and 9/16
are kenforma legacy, no B18.2.8 row.
"""

from __future__ import annotations


ISO_FITS = ('fine', 'medium', 'coarse')
UN_FITS = ('close', 'normal', 'loose')

#: First-choice metric sizes the dialog and tests offer.
METRIC_SIZES = ('M3', 'M4', 'M5', 'M6', 'M8', 'M10', 'M12', 'M16', 'M20')

#: Common UN designations (coarse), offered next to the metric list.
#: #12 and 9/16 are not here: they have no B18.2.8 row.
UN_SIZES = (
    '#6-32', '#8-32', '#10-24', '#10-32',
    '1/4-20', '5/16-18', '3/8-16', '1/2-13', '5/8-11', '3/4-10',
)

# ISO 273:1979 fine / medium / coarse clearance, millimetres.
# Keyed by metric major mm. The model cuts the tabulated minimum.
ISO_CLEARANCE_MM = {
    3.0:  (3.2,  3.4,  3.6),
    4.0:  (4.3,  4.5,  4.8),
    5.0:  (5.3,  5.5,  5.8),
    6.0:  (6.4,  6.6,  7.0),
    8.0:  (8.4,  9.0,  10.0),
    10.0: (10.5, 11.0, 12.0),
    12.0: (13.0, 13.5, 14.5),
    14.0: (15.0, 15.5, 16.5),
    16.0: (17.0, 17.5, 18.5),
    18.0: (19.0, 20.0, 21.0),
    20.0: (21.0, 22.0, 24.0),
    22.0: (23.0, 24.0, 26.0),
    24.0: (25.0, 26.0, 28.0),
    27.0: (28.0, 30.0, 32.0),
    30.0: (31.0, 33.0, 35.0),
}

# ISO 4762 socket-head counterbore: (dia_mm, depth_mm) by major mm.
ISO_CBORE_MM = {
    3.0:  (6.5,  3.4),
    4.0:  (8.0,  4.4),
    5.0:  (10.0, 5.4),
    6.0:  (11.0, 6.5),
    8.0:  (14.0, 8.6),
    10.0: (17.5, 10.6),
    12.0: (20.0, 13.0),
    14.0: (23.0, 15.0),
    16.0: (26.0, 17.5),
    18.0: (29.0, 19.5),
    20.0: (33.0, 21.5),
    22.0: (36.0, 23.5),
    24.0: (40.0, 25.5),
    27.0: (45.0, 29.0),
    30.0: (50.0, 32.0),
}

# ASME B18.2.8-1999 Table 2, close / normal / loose minimum hole
# diameter, inches. Keyed by major inches. Pitch does not change the
# clearance. A None close or loose means kenforma legacy, no B18.2.8
# row: only normal is defined.
UN_CLEARANCE_IN = {
    0.1380: (0.154, 0.170, 0.185),   # #6
    0.1640: (0.180, 0.196, 0.213),   # #8
    0.1900: (0.206, 0.221, 0.238),   # #10
    0.2160: (None,  0.221, None),    # #12 kenforma legacy, no B18.2.8 row
    0.2500: (0.266, 0.281, 0.297),   # 1/4
    0.3125: (0.328, 0.344, 0.359),   # 5/16
    0.3750: (0.391, 0.406, 0.422),   # 3/8
    0.4375: (0.453, 0.469, 0.484),   # 7/16
    0.5000: (0.531, 0.562, 0.609),   # 1/2
    0.5625: (None,  0.594, None),    # 9/16 kenforma legacy, no B18.2.8 row
    0.6250: (0.656, 0.688, 0.734),   # 5/8
    0.7500: (0.781, 0.812, 0.906),   # 3/4
    0.8750: (0.906, 0.938, 1.031),   # 7/8
    1.0000: (1.031, 1.094, 1.156),   # 1
}

#: Majors whose close and loose cells are not in B18.2.8.
LEGACY_UN_MAJORS = frozenset({0.2160, 0.5625})

# ASME B18.3 socket-head counterbore: (dia_in, depth_in) by major inches.
UN_CBORE_IN = {
    0.1380: (0.270, 0.164),
    0.1640: (0.332, 0.190),
    0.1900: (0.385, 0.216),
    0.2500: (0.438, 0.281),
    0.3125: (0.531, 0.344),
    0.3750: (0.625, 0.406),
    0.4375: (0.719, 0.469),
    0.5000: (0.812, 0.531),
    0.6250: (1.000, 0.656),
    0.7500: (1.188, 0.781),
    1.0000: (1.625, 1.031),
}
