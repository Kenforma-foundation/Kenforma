"""
Minimal ISO fastener catalogue (ISO 4762, ISO 7380, ISO 7089, ISO 7092).

Sizes M2–M12 (ISO 7380 to M6). ``Assembly.insert_fastener`` inserts a catalogue part and
auto-mates it to a named hole (concentric on the axes, coincident on
the under-head / washer-bottom face and the hole entry). A second
fastener on the same hole seats on the previous fastener's top face.
A washer whose outer diameter, or a screw whose head diameter, exceeds
the hole's counterbore diameter is refused.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, TYPE_CHECKING

from kenforma.fasteners._data import (
    CATALOG,
    CATALOG_FILES,
    SIZES,
    STANDARDS,
    canonical_standard,
    resolve,
)

if TYPE_CHECKING:
    from kenforma.assembly import PartInstance

__all__ = (
    'CATALOG',
    'SIZES',
    'STANDARDS',
    'fastener_path',
    'insert_fastener',
)

_CATALOG_DIR = Path(__file__).resolve().parent / 'catalog'


def fastener_path(standard) -> Path:
    """Absolute path of the catalogue ``.kenforma`` for ``standard``."""
    key = canonical_standard(standard)
    return _CATALOG_DIR / CATALOG_FILES[key]


def insert_fastener(
    assembly,
    standard,
    *,
    size,
    length=None,
    hole,
    name: Optional[str] = None,
) -> 'PartInstance':
    """Insert a catalogue fastener and mate it to ``hole``.

    ``hole`` is ``(host_instance, hole_name)``. The fastener axis is
    concentric with the hole axis. The under-head face (washer:
    ``bottom``) is coincident with the hole entry face, or with the
    previous fastener's ``top`` when that hole already has a seated
    fastener.
    """
    row = resolve(standard, size, length)
    host, hole_name = _hole_pair(hole)
    if row['kind'] == 'washer':
        _refuse_washer_wider_than_counterbore(row, host, hole_name)
    else:
        _refuse_head_wider_than_counterbore(row, host, hole_name)
    previous = _previous_fastener_on_hole(assembly, host, hole_name)
    params = {'size': row['size']}
    if row['kind'] == 'screw':
        params['length'] = row['length']
    inst = assembly.insert(fastener_path(row['standard']),
                           name=name, parameters=params)
    assembly.mate_concentric(
        inst.axis('axis'),
        host.hole_axis(hole_name),
        name=f'{inst.name}_concentric',
    )
    # Concentric and coincident are sign-agnostic: without this the
    # fastener keeps its insert seed (head up, +Z) and a hole entered
    # from below gets the shank outside the part. The hole axis points
    # into the material; the fastener axis points head-ward.
    from kenforma.units import degree
    assembly.mate_angle(
        inst.axis('axis'),
        host.hole_axis(hole_name),
        180 * degree,
        name=f'{inst.name}_sense',
    )
    seat = 'under_head' if row['kind'] == 'screw' else 'bottom'
    target = (_fastener_top_face(previous) if previous is not None
              else host.hole_entry_face(hole_name))
    drop_si = (_countersink_drop_si(row, host, hole_name)
               if previous is None else 0.0)
    if drop_si > 0.0:
        from kenforma.units import meter
        assembly.mate_distance(
            target,
            inst.face(seat),
            -drop_si * meter,
            name=f'{inst.name}_seated',
        )
    else:
        assembly.mate_coincident(
            inst.face(seat),
            target,
            name=f'{inst.name}_seated',
        )
    return inst


def _countersink_drop_si(row, host, hole_name) -> float:
    """Depth below the entry plane where a head of diameter dk meets the cone."""
    import math
    if row['kind'] != 'screw' or row.get('dk') is None:
        return 0.0
    part = getattr(host, 'part', None)
    try:
        node = part.get_feature(hole_name)
    except Exception:
        return 0.0
    params = getattr(node, 'params', None) or {}
    if params.get('hole_kind') != 'countersink':
        return 0.0
    dcsk = params.get('hole_countersink_dia_si')
    angle = params.get('hole_countersink_angle_deg')
    if dcsk is None or angle is None:
        return 0.0
    dk = float(row['dk']) * 1e-3
    if dk >= float(dcsk):
        return 0.0
    return (float(dcsk) - dk) / 2.0 / math.tan(math.radians(float(angle)) / 2.0)


def _hole_pair(hole):
    if not isinstance(hole, (tuple, list)) or len(hole) != 2:
        raise TypeError(
            'insert_fastener(hole=) takes (host_instance, hole_name), '
            f'got {type(hole).__name__}.'
        )
    return hole[0], hole[1]


#: Equal diameters fit; absorbs the mm->inch->SI round trip (1e-6 mm).
_FIT_TOL_MM = 1e-6


def _mm_label(value_mm: float) -> str:
    return f'{value_mm:.3f}'.rstrip('0').rstrip('.')


def _counterbore_dia_si(host, hole_name):
    """SI-metre counterbore diameter on ``host``'s named hole, or None."""
    part = getattr(host, 'part', None)
    if part is None:
        return None
    for name in (hole_name, f'{hole_name}_counterbore'):
        node = part.get_feature(name)
        if node is None:
            continue
        dia = (node.params or {}).get('hole_counterbore_dia_si')
        if dia is not None:
            return float(dia)
    return None


def _refuse_washer_wider_than_counterbore(row, host, hole_name) -> None:
    """Refuse a washer wider than the hole's counterbore.

    Only a counterbore bounds the washer: on a plain or countersink hole
    the washer sits on the surrounding face, so there is nothing to
    refuse (#4488 NIT K2).
    """
    dia_si = _counterbore_dia_si(host, hole_name)
    if dia_si is None:
        return
    d2 = float(row['d2'])
    dia_mm = dia_si * 1000.0
    if d2 <= dia_mm + _FIT_TOL_MM:
        return
    raise ValueError(
        f"{row['standard']} {row['size']} washer outer diameter "
        f"{_mm_label(d2)} mm exceeds {hole_name} counterbore diameter "
        f"{_mm_label(dia_mm)} mm."
    )


def _refuse_head_wider_than_counterbore(row, host, hole_name) -> None:
    """Refuse a screw head wider than the hole's counterbore.

    The head of a screw seated in a counterbore sits inside the pocket,
    so a head diameter ``dk`` above the counterbore diameter cannot fit
    (Andrew, 2026-11-28: an ISO 7380 M12 button head, dk 21 mm, in a
    20 mm counterbore). Plain and countersink holes are not bounded
    here; equal diameters fit.
    """
    dia_si = _counterbore_dia_si(host, hole_name)
    if dia_si is None or row.get('dk') is None:
        return
    dk = float(row['dk'])
    dia_mm = dia_si * 1000.0
    if dk <= dia_mm + _FIT_TOL_MM:
        return
    raise ValueError(
        f"{row['standard']} {row['size']} head diameter "
        f"{_mm_label(dk)} mm exceeds {hole_name} counterbore diameter "
        f"{_mm_label(dia_mm)} mm."
    )


def _is_host_hole_axis(entity, host, axis_name) -> bool:
    return (getattr(entity, 'instance', None) is host
            and getattr(entity, 'name', None) == axis_name)


def _previous_fastener_on_hole(assembly, host, hole_name):
    """Last fastener already concentric with this hole, or None."""
    from kenforma.assembly import MateType
    try:
        hole_axis = host.hole_axis(hole_name)
    except (TypeError, ValueError, AttributeError):
        return None
    axis_name = hole_axis.name
    found = None
    for mate in assembly.mates:
        if mate.kind != MateType.CONCENTRIC:
            continue
        a, b = mate.entity_a, mate.entity_b
        if _is_host_hole_axis(a, host, axis_name):
            inst = getattr(b, 'instance', None)
        elif _is_host_hole_axis(b, host, axis_name):
            inst = getattr(a, 'instance', None)
        else:
            continue
        if (inst is not None and inst is not host
                and _is_catalog_fastener(inst)):
            found = inst
    return found


def _is_catalog_fastener(inst) -> bool:
    """True when ``inst`` was inserted from the fastener catalogue.

    A user part mated concentric to the hole is not a seat (#4488 LOW K1).
    """
    source = getattr(inst, 'source_path', None)
    if source is None:
        return False
    try:
        return Path(source).resolve().parent == _CATALOG_DIR
    except (TypeError, OSError):
        return False


def _fastener_top_face(inst):
    """Seating plane on top of an already-inserted fastener."""
    try:
        return inst.face('top')
    except (ValueError, KeyError):
        return inst.face('+Z')
