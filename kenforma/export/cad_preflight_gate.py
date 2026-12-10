"""Export v8: Multi-CAD Neutral-Format Preflight Quality Gate (STL/OBJ/DXF/STEP).

Pure-Python + NumPy neutral-format hygiene & topology auditor covering:
- Triangle-mesh preflight (ASCII/Binary STL & Wavefront OBJ): vertex welding,
  edge-manifold / watertightness check (open & non-manifold edges), degenerate
  zero-area triangles, signed volume (outward orientation) & 3D bounding box.
- DXF preflight: SECTION/ENDSEC/EOF structure, ``$ACADVER`` / ``$INSUNITS``,
  and ENTITIES count.
- STEP ISO-10303-21 preflight: header/data/trailer syntax, ``FILE_SCHEMA``,
  entity instance count, duplicate ID check & B-Rep solid presence.
- Unified single-file & batch gate producing JSON ``.to_dict()`` and Markdown.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import re
import struct
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import numpy as np


@dataclass(frozen=True)
class MeshPreflightMetrics:
    """Topological & geometric preflight metrics for a triangle mesh."""

    n_triangles: int
    n_unique_vertices: int
    n_edges: int
    open_boundary_edges: int
    non_manifold_edges: int
    degenerate_triangles: int
    is_watertight: bool
    signed_volume: float
    surface_area: float
    bbox_min: tuple[float, float, float]
    bbox_max: tuple[float, float, float]

    def to_dict(self) -> dict[str, Any]:
        return {
            'n_triangles': self.n_triangles, 'n_unique_vertices': self.n_unique_vertices,
            'n_edges': self.n_edges, 'open_boundary_edges': self.open_boundary_edges,
            'non_manifold_edges': self.non_manifold_edges,
            'degenerate_triangles': self.degenerate_triangles,
            'is_watertight': self.is_watertight, 'signed_volume': round(self.signed_volume, 6),
            'surface_area': round(self.surface_area, 6),
            'bbox_min': tuple(round(v, 4) for v in self.bbox_min),
            'bbox_max': tuple(round(v, 4) for v in self.bbox_max),
        }


@dataclass(frozen=True)
class PreflightFileResult:
    """Pass/fail preflight audit result for one neutral CAD file."""

    path: str
    format_name: str
    size_bytes: int
    passed: bool
    errors: tuple[str, ...]
    warnings: tuple[str, ...]
    metrics: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            'path': self.path, 'format_name': self.format_name, 'size_bytes': self.size_bytes,
            'passed': self.passed, 'errors': list(self.errors),
            'warnings': list(self.warnings), 'metrics': self.metrics,
        }


@dataclass(frozen=True)
class PreflightBatchReport:
    """Aggregated multi-file neutral CAD preflight gate report."""

    n_files: int
    n_passed: int
    n_failed: int
    all_passed: bool
    results: tuple[PreflightFileResult, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'n_files': self.n_files, 'n_passed': self.n_passed, 'n_failed': self.n_failed,
            'all_passed': self.all_passed, 'results': [r.to_dict() for r in self.results],
        }

    def to_markdown(self) -> str:
        lines = [
            '# Neutral CAD Preflight Quality Gate Report',
            '',
            f'- **Files audited:** {self.n_files} | **Passed:** {self.n_passed} | **Failed:** {self.n_failed}',
            f'- **Overall status:** {"PASS" if self.all_passed else "FAIL"}',
            '',
            '| File | Format | Size (B) | Status | Errors | Warnings |',
            '|---|---|---:|---|---:|---:|',
        ]
        for r in self.results:
            st = 'PASS' if r.passed else 'FAIL'
            lines.append(f'| `{Path(r.path).name}` | {r.format_name} | {r.size_bytes} | **{st}** | {len(r.errors)} | {len(r.warnings)} |')
        return '\n'.join(lines) + '\n'


def preflight_triangle_mesh(
    triangles: np.ndarray,
    *,
    weld_tol: float = 1e-6,
    area_tol: float = 1e-12,
) -> MeshPreflightMetrics:
    """Audit triangle array of shape (T, 3, 3) for watertightness, degeneracy & volume."""
    tris = np.asarray(triangles, dtype=float)
    if tris.ndim != 3 or tris.shape[1:] != (3, 3):
        raise ValueError(f'triangles must have shape (T, 3, 3), got {tris.shape}.')
    n_tri = int(tris.shape[0])
    if n_tri == 0:
        raise ValueError('Mesh contains zero triangles.')
    if not np.all(np.isfinite(tris)):
        raise ValueError('Mesh contains non-finite vertex coordinates.')

    v0, v1, v2 = tris[:, 0, :], tris[:, 1, :], tris[:, 2, :]
    cross = np.cross(v1 - v0, v2 - v0)
    areas = 0.5 * np.linalg.norm(cross, axis=1)
    degen = int(np.sum(areas <= area_tol))
    surf_area = float(np.sum(areas))
    signed_vol = float(np.sum(np.einsum('ij,ij->i', v0, cross)) / 6.0)

    # Quantized vertex welding & undirected edge incidence count
    inv_tol = 1.0 / weld_tol
    q = np.rint(tris.reshape(-1, 3) * inv_tol).astype(np.int64)
    vert_map: dict[tuple[int, int, int], int] = {}
    vid = np.empty(q.shape[0], dtype=np.int64)
    for idx in range(q.shape[0]):
        key = (int(q[idx, 0]), int(q[idx, 1]), int(q[idx, 2]))
        found = vert_map.get(key)
        if found is None:
            found = len(vert_map)
            vert_map[key] = found
        vid[idx] = found

    tri_idx = vid.reshape(n_tri, 3)
    edge_counts: Counter[tuple[int, int]] = Counter()
    for a, b, c in tri_idx:
        ia, ib, ic = int(a), int(b), int(c)
        for u, v in ((ia, ib), (ib, ic), (ic, ia)):
            if u != v:
                edge_counts[(u, v) if u < v else (v, u)] += 1

    open_edges = sum(1 for cnt in edge_counts.values() if cnt == 1)
    non_manifold = sum(1 for cnt in edge_counts.values() if cnt > 2)
    watertight = (open_edges == 0 and non_manifold == 0 and n_tri >= 4)

    flat = tris.reshape(-1, 3)
    bmin = tuple(float(x) for x in np.min(flat, axis=0))
    bmax = tuple(float(x) for x in np.max(flat, axis=0))

    return MeshPreflightMetrics(
        n_triangles=n_tri, n_unique_vertices=len(vert_map), n_edges=len(edge_counts),
        open_boundary_edges=open_edges, non_manifold_edges=non_manifold,
        degenerate_triangles=degen, is_watertight=watertight,
        signed_volume=signed_vol, surface_area=surf_area,
        bbox_min=(bmin[0], bmin[1], bmin[2]), bbox_max=(bmax[0], bmax[1], bmax[2]),
    )


def _parse_stl_bytes(data: bytes) -> tuple[np.ndarray, str]:
    if len(data) >= 84:
        n_tri = struct.unpack('<I', data[80:84])[0]
        if 84 + 50 * n_tri == len(data) and n_tri > 0:
            tris = np.empty((n_tri, 3, 3), dtype=float)
            offset = 84
            for i in range(n_tri):
                vals = struct.unpack_from('<12fH', data, offset)
                tris[i, 0] = vals[3:6]
                tris[i, 1] = vals[6:9]
                tris[i, 2] = vals[9:12]
                offset += 50
            return tris, 'stl_binary'

    text = data.decode('utf-8', errors='replace')
    verts: list[tuple[float, float, float]] = []
    for line in text.splitlines():
        s = line.strip()
        if s.lower().startswith('vertex '):
            parts = s.split()
            if len(parts) >= 4:
                verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
    if len(verts) < 3 or (len(verts) % 3) != 0:
        raise ValueError('Invalid or empty STL file (neither valid binary nor ASCII vertex triples).')
    return np.asarray(verts, dtype=float).reshape(-1, 3, 3), 'stl_ascii'


def _parse_obj_text(text: str) -> np.ndarray:
    vertices: list[tuple[float, float, float]] = []
    tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith('#'):
            continue
        if s.startswith('v '):
            parts = s.split()
            if len(parts) >= 4:
                vertices.append((float(parts[1]), float(parts[2]), float(parts[3])))
        elif s.startswith('f '):
            tokens = s.split()[1:]
            idxs = []
            for tok in tokens:
                raw_idx = int(tok.split('/')[0])
                idxs.append(raw_idx - 1 if raw_idx > 0 else len(vertices) + raw_idx)
            for k in range(1, len(idxs) - 1):
                tris.append((vertices[idxs[0]], vertices[idxs[k]], vertices[idxs[k + 1]]))
    if not tris:
        raise ValueError('OBJ file contains no faces.')
    return np.asarray(tris, dtype=float)


def _evaluate_mesh_file(
    path: Path, tris: np.ndarray, fmt: str, size_bytes: int, *, require_watertight: bool
) -> PreflightFileResult:
    m = preflight_triangle_mesh(tris)
    errors: list[str] = []
    warnings: list[str] = []
    if require_watertight and not m.is_watertight:
        errors.append(f'Mesh is not watertight (open_edges={m.open_boundary_edges}, non_manifold={m.non_manifold_edges}).')
    if m.degenerate_triangles > 0:
        errors.append(f'Mesh contains {m.degenerate_triangles} degenerate zero-area triangle(s).')
    if m.is_watertight and m.signed_volume <= 0.0:
        errors.append(f'Closed mesh has non-positive signed volume ({m.signed_volume:.6f}); inverted normals.')
    if not require_watertight and not m.is_watertight:
        warnings.append(f'Open mesh ({m.open_boundary_edges} boundary edges).')
    return PreflightFileResult(
        path=str(path), format_name=fmt, size_bytes=size_bytes,
        passed=(len(errors) == 0), errors=tuple(errors), warnings=tuple(warnings),
        metrics=m.to_dict(),
    )


def preflight_stl_file(path: str | Path, *, require_watertight: bool = True) -> PreflightFileResult:
    """Run topology & orientation preflight on an ASCII or Binary STL file."""
    p = Path(path)
    data = p.read_bytes()
    tris, fmt = _parse_stl_bytes(data)
    return _evaluate_mesh_file(p, tris, fmt, len(data), require_watertight=require_watertight)


def preflight_obj_file(path: str | Path, *, require_watertight: bool = True) -> PreflightFileResult:
    """Run topology & orientation preflight on a Wavefront OBJ file."""
    p = Path(path)
    data = p.read_bytes()
    tris = _parse_obj_text(data.decode('utf-8', errors='replace'))
    return _evaluate_mesh_file(p, tris, 'obj', len(data), require_watertight=require_watertight)


def preflight_dxf_file(path: str | Path) -> PreflightFileResult:
    """Run structure, version, units & entity-count preflight on a DXF file."""
    p = Path(path)
    data = p.read_bytes()
    lines = [ln.strip() for ln in data.decode('utf-8', errors='replace').splitlines()]
    errors: list[str] = []
    warnings: list[str] = []

    has_eof = any(ln == 'EOF' for ln in lines[-4:]) if lines else False
    if not has_eof:
        errors.append('DXF file missing trailing EOF marker.')

    acadver = ''
    insunits: int | None = None
    in_entities = False
    entity_counts: Counter[str] = Counter()
    i = 0
    while i + 1 < len(lines):
        code, val = lines[i], lines[i + 1]
        if code == '9' and val == '$ACADVER' and i + 3 < len(lines):
            acadver = lines[i + 3]
        elif code == '9' and val == '$INSUNITS' and i + 3 < len(lines):
            try:
                insunits = int(lines[i + 3])
            except ValueError:
                pass
        elif code == '0' and val == 'SECTION' and i + 3 < len(lines) and lines[i + 3] == 'ENTITIES':
            in_entities = True
        elif code == '0' and val == 'ENDSEC':
            in_entities = False
        elif in_entities and code == '0' and val not in ('SECTION', 'ENDSEC', 'EOF', 'SEQEND', 'VERTEX'):
            entity_counts[val] += 1
        i += 2

    total_ents = sum(entity_counts.values())
    if total_ents == 0:
        errors.append('DXF ENTITIES section contains zero drawing entities.')
    if insunits is None:
        warnings.append('DXF missing $INSUNITS header (typical of R12); verify unit convention.')

    return PreflightFileResult(
        path=str(p), format_name='dxf', size_bytes=len(data),
        passed=(len(errors) == 0), errors=tuple(errors), warnings=tuple(warnings),
        metrics={'acadver': acadver, 'insunits': insunits, 'n_entities': total_ents, 'entity_types': dict(entity_counts)},
    )


_STEP_ENTITY_RE = re.compile(r'^\s*#(\d+)\s*=\s*([A-Z0-9_]+)\s*\(', re.MULTILINE)
_STEP_SCHEMA_RE = re.compile(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'")


def preflight_step_file(path: str | Path) -> PreflightFileResult:
    """Run ISO-10303-21 STEP syntax, schema, entity-count & solid-presence preflight."""
    p = Path(path)
    data = p.read_bytes()
    text = data.decode('utf-8', errors='replace')
    errors: list[str] = []
    warnings: list[str] = []

    if not text.lstrip().startswith('ISO-10303-21;'):
        errors.append('STEP file missing ISO-10303-21; header.')
    if 'HEADER;' not in text or 'DATA;' not in text:
        errors.append('STEP file missing HEADER; or DATA; section.')
    if 'END-ISO-10303-21;' not in text:
        errors.append('STEP file missing END-ISO-10303-21; trailer.')

    schema_match = _STEP_SCHEMA_RE.search(text)
    schema = schema_match.group(1) if schema_match else ''
    if not schema:
        warnings.append('FILE_SCHEMA not detected in STEP header.')

    matches = _STEP_ENTITY_RE.findall(text)
    ids = [int(m[0]) for m in matches]
    types = Counter(m[1] for m in matches)
    dup_ids = len(ids) - len(set(ids))
    if not matches:
        errors.append('STEP DATA section contains zero entity instances.')
    if dup_ids > 0:
        errors.append(f'STEP DATA section contains {dup_ids} duplicate entity ID(s).')

    n_solids = types.get('MANIFOLD_SOLID_BREP', 0) + types.get('BREP_WITH_VOIDS', 0)
    if n_solids == 0:
        warnings.append('No MANIFOLD_SOLID_BREP entity detected (may be wireframe/surface-only STEP).')

    return PreflightFileResult(
        path=str(p), format_name='step', size_bytes=len(data),
        passed=(len(errors) == 0), errors=tuple(errors), warnings=tuple(warnings),
        metrics={'schema': schema, 'n_entities': len(matches), 'duplicate_ids': dup_ids, 'n_solids': n_solids},
    )


def run_cad_preflight(path: str | Path, *, require_watertight: bool = True) -> PreflightFileResult:
    """Auto-dispatch neutral CAD preflight by file extension."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f'CAD file not found: {p}')
    ext = p.suffix.lower()
    if ext == '.stl':
        return preflight_stl_file(p, require_watertight=require_watertight)
    if ext == '.obj':
        return preflight_obj_file(p, require_watertight=require_watertight)
    if ext == '.dxf':
        return preflight_dxf_file(p)
    if ext in ('.step', '.stp'):
        return preflight_step_file(p)
    raise ValueError(f'Unsupported CAD format {ext!r}; expected .stl, .obj, .dxf, .step, or .stp.')


def run_preflight_gate_batch(
    paths: Sequence[str | Path],
    *,
    require_watertight: bool = True,
) -> PreflightBatchReport:
    """Run neutral CAD preflight across a batch of files and return aggregated report."""
    if not paths:
        raise ValueError('paths must be non-empty.')
    results = tuple(run_cad_preflight(p, require_watertight=require_watertight) for p in paths)
    n_pass = sum(1 for r in results if r.passed)
    return PreflightBatchReport(
        n_files=len(results), n_passed=n_pass, n_failed=len(results) - n_pass,
        all_passed=(n_pass == len(results)), results=results,
    )


__all__ = [
    'MeshPreflightMetrics', 'PreflightBatchReport', 'PreflightFileResult',
    'preflight_dxf_file', 'preflight_obj_file', 'preflight_step_file',
    'preflight_stl_file', 'preflight_triangle_mesh',
    'run_cad_preflight', 'run_preflight_gate_batch',
]
