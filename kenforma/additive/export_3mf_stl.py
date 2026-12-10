"""Binary STL & 3MF mesh exporter + lazy OCC ``TopoDS_Shape`` tessellation bridge.

Provides:
1. :func:`export_binary_stl` & :func:`read_binary_stl` — IEEE-754 little-endian binary
   STL writer/reader with outward unit normals and exact byte-count verification.
2. :func:`export_3mf` & :func:`read_3mf_summary` — valid OPC/ZIP ``.3mf`` writer/reader
   (``[Content_Types].xml``, ``_rels/.rels``, ``3D/3dmodel.model``).
3. :func:`tessellate_occ_shape` — lazy OCC ``BRepMesh_IncrementalMesh`` tessellator
   returning ``(vertices_mm, triangles)`` directly usable by STL/3MF export and
   :func:`kenforma.additive.estimate_am_build`.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import struct
from typing import Any, Mapping, Sequence
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape as _xml_escape
import zipfile

import numpy as np

_VALID_3MF_UNITS = frozenset({'micron', 'millimeter', 'centimeter', 'inch', 'foot', 'meter'})
_3MF_NS = 'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'

_CONTENT_TYPES_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
    '  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
    '  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n'
    '</Types>\n'
)

_RELS_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
    '  <Relationship Target="/3D/3dmodel.model" Id="rel0" '
    'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n'
    '</Relationships>\n'
)


def _validate_mesh(
    vertices: Sequence[Sequence[float]] | np.ndarray,
    triangles: Sequence[Sequence[int]] | np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    verts = np.asarray(vertices, dtype=np.float64)
    tris = np.asarray(triangles, dtype=np.int64)
    if verts.ndim != 2 or verts.shape[1] != 3 or verts.shape[0] < 3:
        raise ValueError(f'vertices must have shape (V, 3) with V >= 3, got {verts.shape}.')
    if not np.all(np.isfinite(verts)):
        raise ValueError('vertices contains non-finite coordinates.')
    if tris.ndim != 2 or tris.shape[1] != 3 or tris.shape[0] < 1:
        raise ValueError(f'triangles must have shape (T, 3) with T >= 1, got {tris.shape}.')
    if np.any(tris < 0) or np.any(tris >= verts.shape[0]):
        raise ValueError(f'triangles index out of bounds for {verts.shape[0]} vertices.')
    return verts, tris


def _triangle_normals(verts: np.ndarray, tris: np.ndarray) -> np.ndarray:
    v0 = verts[tris[:, 0]]
    v1 = verts[tris[:, 1]]
    v2 = verts[tris[:, 2]]
    cross = np.cross(v1 - v0, v2 - v0)
    norms = np.linalg.norm(cross, axis=1, keepdims=True)
    safe = np.where(norms > 1e-15, norms, 1.0)
    return np.where(norms > 1e-15, cross / safe, 0.0)


@dataclass(frozen=True)
class STLExportResult:
    """Summary of a binary STL export or read operation."""

    path: str
    header_text: str
    triangle_count: int
    byte_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            'path': self.path,
            'header_text': self.header_text,
            'triangle_count': self.triangle_count,
            'byte_count': self.byte_count,
        }


def export_binary_stl(
    vertices: Sequence[Sequence[float]] | np.ndarray,
    triangles: Sequence[Sequence[int]] | np.ndarray,
    out_path: str | Path,
    header_text: str = 'Kenforma CAD',
) -> STLExportResult:
    """Write an IEEE-754 little-endian binary STL file with outward unit normals."""
    verts, tris = _validate_mesh(vertices, triangles)
    normals = _triangle_normals(verts, tris)

    header_bytes = str(header_text).encode('ascii', errors='replace')[:80].ljust(80, b'\x00')
    n_tri = int(tris.shape[0])

    # Pack all 50-byte triangle records in one vectorized structured numpy buffer
    rec_dtype = np.dtype([
        ('normal', '<f4', (3,)),
        ('v0', '<f4', (3,)),
        ('v1', '<f4', (3,)),
        ('v2', '<f4', (3,)),
        ('attr', '<u2'),
    ])
    records = np.empty(n_tri, dtype=rec_dtype)
    records['normal'] = normals.astype('<f4')
    records['v0'] = verts[tris[:, 0]].astype('<f4')
    records['v1'] = verts[tris[:, 1]].astype('<f4')
    records['v2'] = verts[tris[:, 2]].astype('<f4')
    records['attr'] = 0

    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    payload = header_bytes + struct.pack('<I', n_tri) + records.tobytes()
    dest.write_bytes(payload)

    expected = 84 + 50 * n_tri
    if len(payload) != expected:
        raise RuntimeError(f'Binary STL byte-count mismatch: wrote {len(payload)}, expected {expected}.')

    return STLExportResult(
        path=str(dest),
        header_text=header_bytes.rstrip(b'\x00').decode('ascii', errors='replace'),
        triangle_count=n_tri,
        byte_count=len(payload),
    )


def read_binary_stl(path: str | Path) -> dict[str, Any]:
    """Read and validate an IEEE-754 little-endian binary STL file."""
    src = Path(path)
    raw = src.read_bytes()
    if len(raw) < 84:
        raise ValueError(f'Binary STL file too short ({len(raw)} bytes < 84).')

    header = raw[:80].rstrip(b'\x00').decode('ascii', errors='replace')
    (n_tri,) = struct.unpack('<I', raw[80:84])
    expected = 84 + 50 * n_tri
    if len(raw) != expected:
        raise ValueError(f'Binary STL byte-count mismatch: file has {len(raw)} bytes, expected {expected} for {n_tri} triangles.')

    rec_dtype = np.dtype([
        ('normal', '<f4', (3,)),
        ('v0', '<f4', (3,)),
        ('v1', '<f4', (3,)),
        ('v2', '<f4', (3,)),
        ('attr', '<u2'),
    ])
    records = np.frombuffer(raw, dtype=rec_dtype, offset=84, count=n_tri)
    normals = records['normal'].astype(np.float64)
    tri_verts = np.stack([records['v0'], records['v1'], records['v2']], axis=1).astype(np.float64)

    return {
        'path': str(src),
        'header_text': header,
        'triangle_count': int(n_tri),
        'byte_count': len(raw),
        'normals': normals,
        'triangle_vertices': tri_verts,
    }


@dataclass(frozen=True)
class ThreeMFExportResult:
    """Summary of a 3MF OPC/ZIP export or parsed archive."""

    path: str
    part_name: str
    unit: str
    vertex_count: int
    triangle_count: int
    metadata: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        return {
            'path': self.path,
            'part_name': self.part_name,
            'unit': self.unit,
            'vertex_count': self.vertex_count,
            'triangle_count': self.triangle_count,
            'metadata': dict(self.metadata),
        }


def export_3mf(
    vertices: Sequence[Sequence[float]] | np.ndarray,
    triangles: Sequence[Sequence[int]] | np.ndarray,
    out_path: str | Path,
    part_name: str = 'KenformaPart',
    unit: str = 'millimeter',
    metadata: Mapping[str, Any] | None = None,
) -> ThreeMFExportResult:
    """Write a standards-compliant OPC/ZIP ``.3mf`` archive."""
    verts, tris = _validate_mesh(vertices, triangles)
    unit_norm = str(unit).strip().lower()
    if unit_norm not in _VALID_3MF_UNITS:
        raise ValueError(f'Unsupported 3MF unit {unit!r}. Valid: {sorted(_VALID_3MF_UNITS)}.')
    pname = str(part_name).strip() or 'KenformaPart'
    meta_dict = {str(k): str(v) for k, v in (metadata or {}).items()}

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<model unit="{_xml_escape(unit_norm)}" xml:lang="en-US" xmlns="{_3MF_NS}">',
    ]
    for k, v in sorted(meta_dict.items()):
        lines.append(f'  <metadata name="{_xml_escape(k)}">{_xml_escape(v)}</metadata>')
    lines.extend([
        '  <resources>',
        f'    <object id="1" type="model" name="{_xml_escape(pname)}">',
        '      <mesh>',
        '        <vertices>',
    ])
    for v in verts:
        lines.append(f'          <vertex x="{v[0]:.6f}" y="{v[1]:.6f}" z="{v[2]:.6f}"/>')
    lines.append('        </vertices>')
    lines.append('        <triangles>')
    for t in tris:
        lines.append(f'          <triangle v1="{int(t[0])}" v2="{int(t[1])}" v3="{int(t[2])}"/>')
    lines.extend([
        '        </triangles>',
        '      </mesh>',
        '    </object>',
        '  </resources>',
        '  <build>',
        '    <item objectid="1"/>',
        '  </build>',
        '</model>',
    ])
    model_xml = '\n'.join(lines) + '\n'

    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('[Content_Types].xml', _CONTENT_TYPES_XML)
        zf.writestr('_rels/.rels', _RELS_XML)
        zf.writestr('3D/3dmodel.model', model_xml)

    return ThreeMFExportResult(
        path=str(dest),
        part_name=pname,
        unit=unit_norm,
        vertex_count=int(verts.shape[0]),
        triangle_count=int(tris.shape[0]),
        metadata=meta_dict,
    )


def read_3mf_summary(path: str | Path) -> ThreeMFExportResult:
    """Validate and parse a ``.3mf`` OPC/ZIP archive, verifying XML & mesh counts."""
    src = Path(path)
    with zipfile.ZipFile(src, 'r') as zf:
        names = set(zf.namelist())
        for req in ('[Content_Types].xml', '_rels/.rels', '3D/3dmodel.model'):
            if req not in names:
                raise ValueError(f'Invalid 3MF archive {src}: missing {req!r}.')
        ET.fromstring(zf.read('[Content_Types].xml'))
        ET.fromstring(zf.read('_rels/.rels'))
        root = ET.fromstring(zf.read('3D/3dmodel.model'))

    ns = {'m': _3MF_NS}
    unit = root.attrib.get('unit', 'millimeter')
    meta = {el.attrib.get('name', ''): (el.text or '') for el in root.findall('m:metadata', ns)}
    obj = root.find('m:resources/m:object', ns)
    if obj is None:
        raise ValueError(f'3MF model in {src} contains no <object> element.')
    pname = obj.attrib.get('name', '')
    verts = obj.findall('m:mesh/m:vertices/m:vertex', ns)
    tris = obj.findall('m:mesh/m:triangles/m:triangle', ns)

    return ThreeMFExportResult(
        path=str(src),
        part_name=pname,
        unit=unit,
        vertex_count=len(verts),
        triangle_count=len(tris),
        metadata=meta,
    )


def tessellate_occ_shape(
    shape: Any,
    linear_deflection_mm: float = 0.1,
) -> tuple[np.ndarray, np.ndarray]:
    """Lazily tessellate an OCC ``TopoDS_Shape`` into ``(vertices_mm, triangles)``."""
    if shape is None:
        raise ValueError('shape must not be None.')
    defl = float(linear_deflection_mm)
    if not math.isfinite(defl) or defl <= 0.0:
        raise ValueError(f'linear_deflection_mm must be finite and > 0, got {linear_deflection_mm!r}')

    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopLoc import TopLoc_Location
    from OCC.Core.TopoDS import topods

    if hasattr(shape, 'IsNull') and shape.IsNull():
        raise ValueError('OCC TopoDS_Shape is null.')

    BRepMesh_IncrementalMesh(shape, defl, False, 0.5, True).Perform()

    all_verts: list[tuple[float, float, float]] = []
    all_tris: list[tuple[int, int, int]] = []
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation(face, loc)
        if tri is not None:
            trsf = loc.Transformation()
            base_idx = len(all_verts)
            for i in range(1, tri.NbNodes() + 1):
                pt = tri.Node(i).Transformed(trsf)
                all_verts.append((float(pt.X()), float(pt.Y()), float(pt.Z())))
            rev = face.Orientation() == TopAbs_REVERSED
            for i in range(1, tri.NbTriangles() + 1):
                n1, n2, n3 = tri.Triangle(i).Get()
                if rev:
                    all_tris.append((base_idx + n1 - 1, base_idx + n3 - 1, base_idx + n2 - 1))
                else:
                    all_tris.append((base_idx + n1 - 1, base_idx + n2 - 1, base_idx + n3 - 1))
        exp.Next()

    if not all_verts or not all_tris:
        raise ValueError('OCC shape produced empty triangulation.')

    return np.asarray(all_verts, dtype=np.float64), np.asarray(all_tris, dtype=np.int64)
