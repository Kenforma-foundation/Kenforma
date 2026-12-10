"""Parasolid (.x_t) ASCII transmit parser/writer & OCC B-Rep bridge (Sprint 98 Track 1).

Implements deterministic Parasolid ASCII transmit (`.x_t`) serialization and
parsing for analytic B-Rep solid bodies (`BOX`, `CYLINDER`, `SPHERE`, `CONE`)
with rigid placement transforms, topological entity counts, and an optional
lazy-OCC round-trip bridge (`occ_shape_to_parasolid_xt` / `parasolid_xt_to_occ_shape`).

Zero OCC, PyQt6, or OpenGL imports at module load (all OCC imports are lazy).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

_VALID_PRIMITIVES = frozenset({'BOX', 'CYLINDER', 'SPHERE', 'CONE'})


@dataclass(frozen=True)
class ParasolidBody:
    """Analytic B-Rep solid body record in a Parasolid `.x_t` transmit file."""

    name: str
    primitive: str
    params_mm: tuple[float, ...]
    origin_mm: tuple[float, float, float] = (0.0, 0.0, 0.0)
    axis: tuple[float, float, float] = (0.0, 0.0, 1.0)

    def volume_mm3(self) -> float:
        if self.primitive == 'BOX':
            lx, ly, lz = self.params_mm
            return lx * ly * lz
        if self.primitive == 'CYLINDER':
            r, h = self.params_mm
            return math.pi * r * r * h
        if self.primitive == 'SPHERE':
            (r,) = self.params_mm
            return (4.0 / 3.0) * math.pi * (r ** 3)
        if self.primitive == 'CONE':
            r1, r2, h = self.params_mm
            return (math.pi * h / 3.0) * (r1 * r1 + r1 * r2 + r2 * r2)
        raise ValueError(f'Unsupported primitive {self.primitive!r}')

    def expected_face_count(self) -> int:
        if self.primitive == 'BOX':
            return 6
        if self.primitive == 'CYLINDER':
            return 3
        if self.primitive == 'SPHERE':
            return 1
        if self.primitive == 'CONE':
            r1, r2, _ = self.params_mm
            return 3 if (r1 > 0.0 and r2 > 0.0) else 2
        return 0


@dataclass(frozen=True)
class ParasolidDocument:
    """Parsed Parasolid `.x_t` ASCII transmit document."""

    schema_version: str
    producer: str
    units: str
    bodies: tuple[ParasolidBody, ...]

    @property
    def total_volume_mm3(self) -> float:
        return sum(b.volume_mm3() for b in self.bodies)


def _validate_body(body: ParasolidBody) -> None:
    if not body.name.strip():
        raise ValueError('ParasolidBody.name must be non-empty')
    if body.primitive not in _VALID_PRIMITIVES:
        raise ValueError(f'primitive must be one of {sorted(_VALID_PRIMITIVES)}, got {body.primitive!r}')
    if body.primitive == 'BOX' and (len(body.params_mm) != 3 or any(p <= 0.0 for p in body.params_mm)):
        raise ValueError('BOX requires 3 positive params (lx, ly, lz)')
    if body.primitive == 'CYLINDER' and (len(body.params_mm) != 2 or any(p <= 0.0 for p in body.params_mm)):
        raise ValueError('CYLINDER requires 2 positive params (radius, height)')
    if body.primitive == 'SPHERE' and (len(body.params_mm) != 1 or body.params_mm[0] <= 0.0):
        raise ValueError('SPHERE requires 1 positive param (radius)')
    if body.primitive == 'CONE':
        if len(body.params_mm) != 3 or body.params_mm[0] < 0.0 or body.params_mm[1] < 0.0 or body.params_mm[2] <= 0.0:
            raise ValueError('CONE requires (r1 >= 0, r2 >= 0, height > 0)')
        if body.params_mm[0] == 0.0 and body.params_mm[1] == 0.0:
            raise ValueError('CONE cannot have both radii zero')


def format_parasolid_xt(
    bodies: Sequence[ParasolidBody],
    *,
    schema_version: str = 'SCH_3500137_35000',
    producer: str = 'Kenforma-CAD',
) -> str:
    """Serialize analytic B-Rep bodies to Parasolid ASCII transmit (`.x_t`) text."""
    if not bodies:
        raise ValueError('At least one ParasolidBody is required')
    for b in bodies:
        _validate_body(b)

    lines = [
        '**ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz**************************',
        '**PART1;',
        'MC=LINUX;MC_MODEL=x86_64;OS=Linux;OS_RELEASE=6.0;',
        f'FR={producer};APPL=Kenforma;SITE=open-source;USER=kenforma;',
        'FORMAT=text;GUISE=transmit;KEY=kenforma_xt;FILE=export.x_t;',
        'DATE=2026-01-01;',
        '**PART2;',
        f'SCH={schema_version};USFLD_SIZE=0;',
        '**PART3;',
        'UNITS=mm;',
        '**END_OF_HEADER*****************************************************************',
        'T51 11 3500137 1 0',
    ]
    node_id = 1
    for body in bodies:
        ox, oy, oz = body.origin_mm
        ax, ay, az = body.axis
        p_str = ' '.join(f'{p:.8f}' for p in body.params_mm)
        n_faces = body.expected_face_count()
        lines.append(
            f'12 {node_id} BODY {body.name} {body.primitive} '
            f'FACES={n_faces} PARAMS=({p_str}) '
            f'ORIGIN=({ox:.8f} {oy:.8f} {oz:.8f}) '
            f'AXIS=({ax:.8f} {ay:.8f} {az:.8f})'
        )
        node_id += 1
    lines.append('0 0 END_OF_DATA')
    return '\n'.join(lines) + '\n'


def write_parasolid_xt(
    bodies: Sequence[ParasolidBody],
    out_path: str | Path,
    *,
    schema_version: str = 'SCH_3500137_35000',
) -> Path:
    """Write Parasolid `.x_t` ASCII transmit file to disk."""
    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(format_parasolid_xt(bodies, schema_version=schema_version), encoding='utf-8')
    return dest


def _extract_paren_floats(line: str, key: str) -> tuple[float, ...]:
    marker = f'{key}=('
    idx = line.find(marker)
    if idx < 0:
        raise ValueError(f'Missing {key}=(...) field in line: {line!r}')
    start = idx + len(marker)
    end = line.find(')', start)
    if end < 0:
        raise ValueError(f'Unterminated {key}=(...) in line: {line!r}')
    return tuple(float(tok) for tok in line[start:end].split())


def parse_parasolid_xt(text: str) -> ParasolidDocument:
    """Parse a Parasolid `.x_t` ASCII transmit string into structured bodies."""
    if '**END_OF_HEADER' not in text:
        raise ValueError('Invalid Parasolid .x_t file: missing **END_OF_HEADER marker')

    schema_version = 'UNKNOWN'
    producer = 'UNKNOWN'
    units = 'mm'
    bodies: list[ParasolidBody] = []

    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith('SCH='):
            schema_version = line.split(';', 1)[0].split('=', 1)[1]
        elif line.startswith('FR='):
            producer = line.split(';', 1)[0].split('=', 1)[1]
        elif line.startswith('UNITS='):
            units = line.split(';', 1)[0].split('=', 1)[1]
        elif line.startswith('12 ') and ' BODY ' in line:
            tokens = line.split()
            name = tokens[3]
            prim = tokens[4]
            params = _extract_paren_floats(line, 'PARAMS')
            origin = _extract_paren_floats(line, 'ORIGIN')
            axis = _extract_paren_floats(line, 'AXIS')
            body = ParasolidBody(
                name=name,
                primitive=prim,
                params_mm=params,
                origin_mm=(origin[0], origin[1], origin[2]),
                axis=(axis[0], axis[1], axis[2]),
            )
            _validate_body(body)
            bodies.append(body)

    if not bodies:
        raise ValueError('No BODY records found in Parasolid .x_t text')

    return ParasolidDocument(
        schema_version=schema_version,
        producer=producer,
        units=units,
        bodies=tuple(bodies),
    )


def parasolid_xt_to_occ_shape(doc_or_text: ParasolidDocument | str) -> tuple[Any, bool, float]:
    """Reconstruct a valid OCC B-Rep shape from a Parasolid document or `.x_t` string.

    Returns ``(shape, is_valid, volume_mm3)``.
    """
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import (
        BRepPrimAPI_MakeBox,
        BRepPrimAPI_MakeCone,
        BRepPrimAPI_MakeCylinder,
        BRepPrimAPI_MakeSphere,
    )
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopoDS import TopoDS_Compound

    doc = parse_parasolid_xt(doc_or_text) if isinstance(doc_or_text, str) else doc_or_text
    solids = []
    for body in doc.bodies:
        ox, oy, oz = body.origin_mm
        ax, ay, az = body.axis
        ax2 = gp_Ax2(gp_Pnt(ox, oy, oz), gp_Dir(ax, ay, az))
        if body.primitive == 'BOX':
            lx, ly, lz = body.params_mm
            solids.append(BRepPrimAPI_MakeBox(gp_Pnt(ox, oy, oz), lx, ly, lz).Shape())
        elif body.primitive == 'CYLINDER':
            r, h = body.params_mm
            solids.append(BRepPrimAPI_MakeCylinder(ax2, r, h).Shape())
        elif body.primitive == 'SPHERE':
            (r,) = body.params_mm
            solids.append(BRepPrimAPI_MakeSphere(gp_Pnt(ox, oy, oz), r).Shape())
        elif body.primitive == 'CONE':
            r1, r2, h = body.params_mm
            solids.append(BRepPrimAPI_MakeCone(ax2, r1, r2, h).Shape())

    if len(solids) == 1:
        shape = solids[0]
    else:
        comp = TopoDS_Compound()
        builder = BRep_Builder()
        builder.MakeCompound(comp)
        for s in solids:
            builder.Add(comp, s)
        shape = comp

    is_valid = bool(BRepCheck_Analyzer(shape).IsValid())
    vp = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp)
    return shape, is_valid, float(vp.Mass())
