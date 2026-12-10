"""
ISO fastener dimension tables for the minimal M2–M12 catalogue.

Lengths are millimetres. Each row cites the table it was taken from.
Sizes are M2, M2.5, M3, M4, M5, M6, M8, M10, M12. Lengths are the ISO
888 preferred series clipped to each size's product range in the cited
standard (ISO 7380 M2 / M2.5 are a commercial extension; see those
rows). ISO 7380 stops at M6: the ISO 7380-1 Table 2 length ranges for
M8–M12 were not available, so those rows are left out rather than
filled from another part's chart (ISO 7380-2 is the flanged screw).
"""

from __future__ import annotations

from typing import Optional, Union


STANDARDS = ('ISO4762', 'ISO7380', 'ISO7089', 'ISO7092')
SCREW_STANDARDS = ('ISO4762', 'ISO7380')
WASHER_STANDARDS = ('ISO7089', 'ISO7092')
SIZES = ('M2', 'M2.5', 'M3', 'M4', 'M5', 'M6', 'M8', 'M10', 'M12')

#: Sizes each standard lists. ISO 7380 has no sourced M8–M12 lengths.
SIZES_BY_STANDARD = {
    'ISO4762': SIZES,
    'ISO7380': SIZES[:6],
    'ISO7089': SIZES,
    'ISO7092': SIZES,
}

CATALOG_FILES = {
    'ISO4762': 'iso4762.kenforma',
    'ISO7380': 'iso7380.kenforma',
    'ISO7089': 'iso7089.kenforma',
    'ISO7092': 'iso7092.kenforma',
}

#: ISO 888:2012 preferred lengths used by ISO 4762 / ISO 7380.
PREFERRED_LENGTHS = (
    2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 25, 30, 35, 40, 45, 50, 55, 60,
    65, 70, 80, 90, 100, 110, 120,
)

_STANDARD_ALIASES = {
    'ISO4762': 'ISO4762',
    'ISO7380': 'ISO7380',
    'ISO73801': 'ISO7380',
    'ISO7089': 'ISO7089',
    'ISO7092': 'ISO7092',
}

_SIZE_ALIASES = {
    'M2': 'M2',
    'M2.5': 'M2.5',
    'M2,5': 'M2.5',
    'M3': 'M3',
    'M4': 'M4',
    'M5': 'M5',
    'M6': 'M6',
    'M8': 'M8',
    'M10': 'M10',
    'M12': 'M12',
}


def _preferred_in(lo: int, hi: int) -> tuple[int, ...]:
    return tuple(n for n in PREFERRED_LENGTHS if lo <= n <= hi)


# ISO 4762:2004 Table 1 — hexagon socket head cap screws, product grade A.
# dk / k are the tabulated maxima (plain head); s is the nominal socket
# across-flats; b is the reference thread length for l ≤ 125 mm.
# Lengths: ISO 888 preferred series within the Table 1 product range
# (CaliCAD / ISO 4762:2004 length columns; M6 includes 8 mm).
ISO_4762: dict[str, dict] = {
    'M2': {
        'd': 2.0, 'dk': 3.8, 'k': 2.0, 's': 1.5, 'b': 16.0,
        'lengths': _preferred_in(3, 20),
        'cited': 'ISO 4762:2004 Table 1',
    },
    'M2.5': {
        'd': 2.5, 'dk': 4.5, 'k': 2.5, 's': 2.0, 'b': 17.0,
        'lengths': _preferred_in(4, 25),
        'cited': 'ISO 4762:2004 Table 1',
    },
    'M3': {
        'd': 3.0, 'dk': 5.5, 'k': 3.0, 's': 2.5, 'b': 18.0,
        'lengths': _preferred_in(5, 30),
        'cited': 'ISO 4762:2004 Table 1',
    },
    'M4': {
        'd': 4.0, 'dk': 7.0, 'k': 4.0, 's': 3.0, 'b': 20.0,
        'lengths': _preferred_in(6, 40),
        'cited': 'ISO 4762:2004 Table 1',
    },
    'M5': {
        'd': 5.0, 'dk': 8.5, 'k': 5.0, 's': 4.0, 'b': 22.0,
        'lengths': _preferred_in(8, 50),
        'cited': 'ISO 4762:2004 Table 1',
    },
    'M6': {
        'd': 6.0, 'dk': 10.0, 'k': 6.0, 's': 5.0, 'b': 24.0,
        'lengths': _preferred_in(8, 60),
        'cited': 'ISO 4762:2004 Table 1',
    },
    'M8': {
        'd': 8.0, 'dk': 13.0, 'k': 8.0, 's': 6.0, 'b': 28.0,
        'lengths': _preferred_in(12, 80),
        'cited': 'ISO 4762:2004 Table 1',
    },
    'M10': {
        'd': 10.0, 'dk': 16.0, 'k': 10.0, 's': 8.0, 'b': 32.0,
        'lengths': _preferred_in(16, 100),
        'cited': 'ISO 4762:2004 Table 1',
    },
    'M12': {
        'd': 12.0, 'dk': 18.0, 'k': 12.0, 's': 10.0, 'b': 36.0,
        'lengths': _preferred_in(20, 120),
        'cited': 'ISO 4762:2004 Table 1',
    },
}

# ISO 7380-1:2011 Table 1 — hexagon socket button head screws (M3–M16).
# dk / k are the tabulated maxima. M2 and M2.5 are not in that table;
# those two rows are the commercial extension Bossard BN 8699 publishes
# as "not included in ISO 7380-1".
ISO_7380: dict[str, dict] = {
    'M2': {
        'd': 2.0, 'dk': 3.5, 'k': 1.3, 's': 1.3, 'b': None,
        'lengths': _preferred_in(3, 20),
        'cited': 'Bossard BN 8699 (M2 not in ISO 7380-1:2011 Table 1)',
    },
    'M2.5': {
        'd': 2.5, 'dk': 4.7, 'k': 1.5, 's': 1.5, 'b': None,
        'lengths': _preferred_in(4, 20),
        'cited': 'Bossard BN 8699 (M2.5 not in ISO 7380-1:2011 Table 1)',
    },
    'M3': {
        'd': 3.0, 'dk': 5.70, 'k': 1.65, 's': 2.0, 'b': 18.0,
        'lengths': _preferred_in(5, 30),
        'cited': 'ISO 7380-1:2011 Table 1',
    },
    'M4': {
        'd': 4.0, 'dk': 7.60, 'k': 2.20, 's': 2.5, 'b': 20.0,
        'lengths': _preferred_in(6, 40),
        'cited': 'ISO 7380-1:2011 Table 1',
    },
    'M5': {
        'd': 5.0, 'dk': 9.50, 'k': 2.75, 's': 3.0, 'b': 22.0,
        'lengths': _preferred_in(8, 50),
        'cited': 'ISO 7380-1:2011 Table 1',
    },
    'M6': {
        'd': 6.0, 'dk': 10.50, 'k': 3.30, 's': 4.0, 'b': 24.0,
        'lengths': _preferred_in(8, 60),
        'cited': 'ISO 7380-1:2011 Table 1',
    },
}

# ISO 7089:2000 — plain washers, normal series, product grade A.
# d1 nom. = min. clearance hole; d2 nom. = max. outside diameter;
# h = nominal thickness. Same numbers as ISO 887:2000 Table 3
# (normal series, grade A) for these sizes.
ISO_7089: dict[str, dict] = {
    'M2':   {'d1': 2.2, 'd2': 5.0,  'h': 0.3, 'cited': 'ISO 7089:2000 Table 1'},
    'M2.5': {'d1': 2.7, 'd2': 6.0,  'h': 0.5, 'cited': 'ISO 7089:2000 Table 1'},
    'M3':   {'d1': 3.2, 'd2': 7.0,  'h': 0.5, 'cited': 'ISO 7089:2000 Table 1'},
    'M4':   {'d1': 4.3, 'd2': 9.0,  'h': 0.8, 'cited': 'ISO 7089:2000 Table 1'},
    'M5':   {'d1': 5.3, 'd2': 10.0, 'h': 1.0, 'cited': 'ISO 7089:2000 Table 1'},
    'M6':   {'d1': 6.4, 'd2': 12.0, 'h': 1.6, 'cited': 'ISO 7089:2000 Table 1'},
    'M8':   {'d1': 8.4, 'd2': 16.0, 'h': 1.6, 'cited': 'ISO 7089:2000 Table 1'},
    'M10':  {'d1': 10.5, 'd2': 20.0, 'h': 2.0, 'cited': 'ISO 7089:2000 Table 1'},
    'M12':  {'d1': 13.0, 'd2': 24.0, 'h': 2.5, 'cited': 'ISO 7089:2000 Table 1'},
}

# ISO 7092:2000 Table 1 — plain washers, small series, product grade A.
# d1 nom. (min.), d2 nom. (max.), h nominal.
ISO_7092: dict[str, dict] = {
    'M2':   {'d1': 2.2, 'd2': 4.5,  'h': 0.3, 'cited': 'ISO 7092:2000 Table 1'},
    'M2.5': {'d1': 2.7, 'd2': 5.0,  'h': 0.5, 'cited': 'ISO 7092:2000 Table 1'},
    'M3':   {'d1': 3.2, 'd2': 6.0,  'h': 0.5, 'cited': 'ISO 7092:2000 Table 1'},
    'M4':   {'d1': 4.3, 'd2': 8.0,  'h': 0.5, 'cited': 'ISO 7092:2000 Table 1'},
    'M5':   {'d1': 5.3, 'd2': 9.0,  'h': 1.0, 'cited': 'ISO 7092:2000 Table 1'},
    'M6':   {'d1': 6.4, 'd2': 11.0, 'h': 1.6, 'cited': 'ISO 7092:2000 Table 1'},
    'M8':   {'d1': 8.4, 'd2': 15.0, 'h': 1.6, 'cited': 'ISO 7092:2000 Table 1'},
    'M10':  {'d1': 10.5, 'd2': 18.0, 'h': 1.6, 'cited': 'ISO 7092:2000 Table 1'},
    'M12':  {'d1': 13.0, 'd2': 20.0, 'h': 2.0, 'cited': 'ISO 7092:2000 Table 1'},
}

CATALOG: dict[str, dict[str, dict]] = {
    'ISO4762': ISO_4762,
    'ISO7380': ISO_7380,
    'ISO7089': ISO_7089,
    'ISO7092': ISO_7092,
}


def _listed(values) -> str:
    return ', '.join(str(v) for v in values)


def canonical_standard(standard) -> str:
    """Return a CATALOG key, or raise listing the valid standards."""
    raw = '' if standard is None else str(standard).strip()
    key = raw.upper().replace(' ', '').replace('-', '').replace('_', '')
    got = _STANDARD_ALIASES.get(key)
    if got is None:
        raise ValueError(
            f'Unknown fastener standard {standard!r}. '
            f'Valid values: {_listed(STANDARDS)}.'
        )
    return got


def canonical_size(size, *, standard: Optional[str] = None) -> str:
    """Return a size token, or raise listing the valid sizes.

    With ``standard`` (a CATALOG key) the token must be one that
    standard lists, and the error lists that standard's sizes.
    """
    raw = '' if size is None else str(size).strip().upper().replace(' ', '')
    got = _SIZE_ALIASES.get(raw)
    valid = SIZES_BY_STANDARD.get(standard, SIZES)
    if got is None or got not in valid:
        where = f' for {standard}' if standard else ''
        raise ValueError(
            f'Unknown size {size!r}{where}. '
            f'Valid values: {_listed(valid)}.'
        )
    return got


def length_mm(length) -> Union[int, float]:
    """Nominal length in millimetres. Accepts a Quantity or a number."""
    if hasattr(length, 'to'):
        value = float(length.to('mm').magnitude)
    else:
        value = float(length)
    rounded = round(value)
    if abs(value - rounded) < 1e-9:
        return int(rounded)
    return value


def resolve(standard, size, length=None) -> dict:
    """Look up one catalogue row.

    Screws require ``length=`` (ISO 888 preferred, millimetres).
    Washers take ``size=`` only; a length raises.
    """
    key = canonical_standard(standard)
    token = canonical_size(size, standard=key)
    table = CATALOG[key]
    row = table[token]
    out = dict(row)
    out['standard'] = key
    out['size'] = token
    if key in WASHER_STANDARDS:
        out['kind'] = 'washer'
        if length is not None:
            raise ValueError(
                f'Unknown length {length!r} for {key} {token}. '
                f'Valid values: (none).'
            )
        return out
    out['kind'] = 'screw'
    if length is None:
        raise ValueError(
            f'Unknown length {length!r} for {key} {token}. '
            f'Valid values: {_listed(row["lengths"])}.'
        )
    nom = length_mm(length)
    if nom not in row['lengths']:
        raise ValueError(
            f'Unknown length {length!r} for {key} {token}. '
            f'Valid values: {_listed(row["lengths"])}.'
        )
    out['length'] = nom
    return out
