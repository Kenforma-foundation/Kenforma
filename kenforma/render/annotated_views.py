"""Headless shaded multi-view renderer with 2D named-face callout annotations.

Pure-Python + NumPy + stdlib ``zlib`` PNG encoder (works in plain tier without
OpenCASCADE or Pillow, and automatically upgrades to live OCC B-Rep
triangulation when ``use_occ=True`` and ``pythonocc-core`` is installed).

Zero eager OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
import math
import struct
from typing import Any, Sequence
import zlib

import numpy as np

DEFAULT_VIEWS: tuple[str, ...] = ('iso', 'front', 'top', 'right')

# 3x5 bitmap glyphs packed into 15-bit ints (row-major, MSB = top-left).
_FONT_3X5: dict[str, int] = {
    'A': 0x2BE5, 'B': 0x6BA6, 'C': 0x3923, 'D': 0x6B66, 'E': 0x79C7, 'F': 0x79C4,
    'G': 0x3963, 'H': 0x5BE5, 'I': 0x7497, 'J': 0x1252, 'K': 0x5BA5, 'L': 0x4927,
    'M': 0x5FE5, 'N': 0x6B65, 'O': 0x2B62, 'P': 0x6BA4, 'Q': 0x2B73, 'R': 0x6BA5,
    'S': 0x3896, 'T': 0x7492, 'U': 0x5B62, 'V': 0x5B52, 'W': 0x5BF5, 'X': 0x5A95,
    'Y': 0x5A92, 'Z': 0x72A7, '0': 0x7B6F, '1': 0x2C97, '2': 0x62A7, '3': 0x6296,
    '4': 0x5BC9, '5': 0x7996, '6': 0x39E3, '7': 0x7292, '8': 0x7BEF, '9': 0x7BC6,
    '.': 0x0002, '_': 0x0007, '-': 0x01C0, ':': 0x0410, ' ': 0x0000,
}


@dataclass(frozen=True)
class VisualInspectionReport:
    """Structured visual + geometric inspection summary for a Kenforma ``Part``."""

    views_base64: dict[str, str]
    face_labels_2d: dict[str, list[dict[str, Any]]]
    bbox_mm: dict[str, list[float]]
    volume_mm3: float | None
    mass_kg: float | None
    n_features: int
    named_faces: list[str]
    brep_valid: bool | None
    warnings: list[str]
    errors: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            'views_base64': dict(self.views_base64),
            'face_labels_2d': {k: list(v) for k, v in self.face_labels_2d.items()},
            'bbox_mm': {k: list(v) for k, v in self.bbox_mm.items()},
            'volume_mm3': self.volume_mm3,
            'mass_kg': self.mass_kg,
            'n_features': self.n_features,
            'named_faces': list(self.named_faces),
            'brep_valid': self.brep_valid,
            'warnings': list(self.warnings),
            'errors': list(self.errors),
        }


def _png_chunk(tag: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
    return struct.pack('>I', len(payload)) + tag + payload + struct.pack('>I', crc)


def encode_png_rgb(rgb: np.ndarray) -> bytes:
    """Encode an ``(H, W, 3)`` uint8 RGB array into a valid PNG byte stream."""
    arr = np.ascontiguousarray(rgb, dtype=np.uint8)
    h, w, c = arr.shape
    if c != 3:
        raise ValueError(f'Expected (H, W, 3) RGB array, got shape {arr.shape}')
    raw_rows = b''.join(b'\x00' + arr[y].tobytes() for y in range(h))
    ihdr = struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)
    return (
        b'\x89PNG\r\n\x1a\n'
        + _png_chunk(b'IHDR', ihdr)
        + _png_chunk(b'IDAT', zlib.compress(raw_rows, level=6))
        + _png_chunk(b'IEND', b'')
    )


def _part_bbox_mm(part: Any) -> tuple[np.ndarray, np.ndarray]:
    bbox_fn = getattr(part, 'bbox_si', None)
    if callable(bbox_fn):
        try:
            bb = bbox_fn()
            if bb is not None and len(bb) == 2 and len(bb[0]) == 3 and len(bb[1]) == 3:
                lo = np.array(bb[0], dtype=np.float64) * 1000.0
                hi = np.array(bb[1], dtype=np.float64) * 1000.0
                if np.all(np.isfinite(lo)) and np.all(np.isfinite(hi)):
                    return lo, np.maximum(hi, lo + 1e-3)
        except Exception:
            pass
    return np.array([0.0, 0.0, 0.0]), np.array([40.0, 40.0, 20.0])


def _box_mesh_from_bbox(lo: np.ndarray, hi: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    x0, y0, z0, x1, y1, z1 = float(lo[0]), float(lo[1]), float(lo[2]), float(hi[0]), float(hi[1]), float(hi[2])
    verts = np.array([
        [x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
        [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1],
    ], dtype=np.float64)
    tris = np.array([
        [0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4],
        [2, 3, 7], [2, 7, 6], [0, 4, 7], [0, 7, 3], [1, 2, 6], [1, 6, 5],
    ], dtype=np.int32)
    return verts, tris


def _extract_part_mesh_mm(
    part: Any,
    *,
    use_occ: bool = True,
    linear_deflection_mm: float = 0.5,
) -> tuple[np.ndarray, np.ndarray, bool]:
    if use_occ:
        try:
            from kenforma.export.glb_multimaterial import tessellate_part_occ_mm

            tess = tessellate_part_occ_mm(part, linear_deflection_mm=linear_deflection_mm)
            if tess is not None and tess[0] and tess[1]:
                return np.asarray(tess[0], dtype=np.float64), np.asarray(tess[1], dtype=np.int32), True
        except Exception:
            pass
    lo, hi = _part_bbox_mm(part)
    verts, tris = _box_mesh_from_bbox(lo, hi)
    return verts, tris, False


def _named_face_names(part: Any) -> list[str]:
    fn = getattr(part, 'named_faces', None)
    if not callable(fn):
        return []
    try:
        raw = fn()
    except Exception:
        return []
    if isinstance(raw, dict):
        return [str(k) for k in raw.keys()]
    return [
        str(getattr(item, 'identifier', None) or getattr(item, 'display_name', None) or item)
        for item in (raw or ())
    ]


def _named_face_anchors_mm(
    part: Any,
    lo: np.ndarray,
    hi: np.ndarray,
    face_names: Sequence[str],
) -> list[tuple[str, np.ndarray]]:
    cx, cy, cz = 0.5 * (lo + hi)
    x0, y0, z0 = float(lo[0]), float(lo[1]), float(lo[2])
    x1, y1, z1 = float(hi[0]), float(hi[1]), float(hi[2])
    anchors: list[tuple[str, np.ndarray]] = []
    nf_fn = getattr(part, 'named_face', None)
    for idx, fname in enumerate(face_names):
        pt: np.ndarray | None = None
        if callable(nf_fn):
            try:
                fobj = nf_fn(fname)
                for attr in ('center_si', 'centroid_si', 'point_si', 'origin_si'):
                    val = getattr(fobj, attr, None)
                    if val is not None and len(val) == 3:
                        pt = np.array(val, dtype=np.float64) * 1000.0
                        break
            except Exception:
                pass
        if pt is None:
            low = fname.lower()
            suffix_map = (
                ('.top', (cx, cy, z1)), ('.bottom', (cx, cy, z0)),
                ('.side_0', (cx, y0, cz)), ('.side_1', (x1, cy, cz)),
                ('.side_2', (cx, y1, cz)), ('.side_3', (x0, cy, cz)),
            )
            for suf, coords in suffix_map:
                if suf in low:
                    pt = np.array(coords, dtype=np.float64)
                    break
            if pt is None:
                ang = (idx * 2.399963) % (2.0 * math.pi)
                pt = np.array([
                    cx + max(0.35 * (x1 - x0), 1e-3) * math.cos(ang),
                    cy + max(0.35 * (y1 - y0), 1e-3) * math.sin(ang),
                    cz,
                ])
        anchors.append((fname, pt))
    return anchors


def _camera_basis(view: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    v = view.strip().lower()
    if v == 'front':
        fwd, world_up = np.array([0.0, -1.0, 0.0]), np.array([0.0, 0.0, 1.0])
    elif v in ('top', 'section_z'):
        fwd, world_up = np.array([0.0, 0.0, 1.0]), np.array([0.0, 1.0, 0.0])
    elif v == 'right':
        fwd, world_up = np.array([1.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0])
    else:
        fwd = np.array([1.0, -1.0, 0.85])
        fwd = fwd / np.linalg.norm(fwd)
        world_up = np.array([0.0, 0.0, 1.0])
    right = np.cross(world_up, fwd)
    r_norm = float(np.linalg.norm(right))
    right = np.array([1.0, 0.0, 0.0]) if r_norm < 1e-9 else right / r_norm
    up = np.cross(fwd, right)
    return right, up / max(float(np.linalg.norm(up)), 1e-9), fwd


def _draw_text_3x5(
    img: np.ndarray,
    x0: int,
    y0: int,
    text: str,
    fg: tuple[int, int, int] = (248, 250, 252),
    bg: tuple[int, int, int] = (18, 22, 28),
) -> None:
    h, w, _ = img.shape
    clean = text.upper()[:18]
    tw, th = len(clean) * 4 + 2, 7
    bx0 = max(0, min(w - tw - 1, x0))
    by0 = max(0, min(h - th - 1, y0))
    img[by0 : by0 + th, bx0 : bx0 + tw] = bg
    cx, cy = bx0 + 1, by0 + 1
    for ch in clean:
        bits = _FONT_3X5.get(ch, 0)
        for idx in range(15):
            if bits & (1 << (14 - idx)):
                px, py = cx + (idx % 3), cy + (idx // 3)
                if 0 <= px < w and 0 <= py < h:
                    img[py, px] = fg
        cx += 4


def _rasterize_shaded_view(
    verts: np.ndarray,
    tris: np.ndarray,
    view: str,
    *,
    width: int = 320,
    height: int = 240,
    anchors: Sequence[tuple[str, np.ndarray]] = (),
    section_z_mm: float | None = None,
    max_labels: int = 8,
) -> tuple[bytes, list[dict[str, Any]]]:
    v_use, t_use = verts, tris
    is_section = view.strip().lower() == 'section_z'
    if is_section and v_use.shape[0] > 0:
        z_cut = (
            float(section_z_mm)
            if section_z_mm is not None
            else 0.5 * (float(np.min(v_use[:, 2])) + float(np.max(v_use[:, 2])))
        )
        keep = np.min(v_use[t_use, 2], axis=1) <= z_cut + 1e-6
        if np.any(keep):
            t_use = t_use[keep]
            v_use = v_use.copy()
            v_use[:, 2] = np.minimum(v_use[:, 2], z_cut)

    lo, hi = np.min(verts, axis=0), np.max(verts, axis=0)
    center = 0.5 * (lo + hi)
    right, up, fwd = _camera_basis(view)

    box_v, _ = _box_mesh_from_bbox(lo, hi)
    box_rel = box_v - center
    half_u = max(float(np.max(np.abs(box_rel @ right))), 1e-3)
    half_v = max(float(np.max(np.abs(box_rel @ up))), 1e-3)
    scale = min((width * 0.72) / (2.0 * half_u), (height * 0.72) / (2.0 * half_v))

    rel = v_use - center
    sx = 0.5 * width + (rel @ right) * scale
    sy = 0.5 * height - (rel @ up) * scale
    d_coords = rel @ fwd

    img = np.full((height, width, 3), (28, 32, 38), dtype=np.uint8)
    zbuf = np.full((height, width), -np.inf, dtype=np.float64)

    light_key = 0.45 * right + 0.65 * up + 0.60 * fwd
    light_key /= max(float(np.linalg.norm(light_key)), 1e-9)
    light_fill = -0.55 * right + 0.25 * up + 0.80 * fwd
    light_fill /= max(float(np.linalg.norm(light_fill)), 1e-9)
    base_rgb = np.array([150.0, 190.0, 210.0]) if is_section else np.array([175.0, 190.0, 206.0])

    fnorms = np.cross(v_use[t_use[:, 1]] - v_use[t_use[:, 0]], v_use[t_use[:, 2]] - v_use[t_use[:, 0]])
    flens = np.linalg.norm(fnorms, axis=1, keepdims=True)
    fnorms = np.where(flens > 1e-12, fnorms / np.where(flens > 1e-12, flens, 1.0), fwd)

    for ti in range(t_use.shape[0]):
        i0, i1, i2 = int(t_use[ti, 0]), int(t_use[ti, 1]), int(t_use[ti, 2])
        x0, y0, z0 = sx[i0], sy[i0], d_coords[i0]
        x1, y1, z1 = sx[i1], sy[i1], d_coords[i1]
        x2, y2, z2 = sx[i2], sy[i2], d_coords[i2]
        area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if abs(area) < 1e-4:
            continue
        min_x, max_x = max(0, int(math.floor(min(x0, x1, x2)))), min(width - 1, int(math.ceil(max(x0, x1, x2))))
        min_y, max_y = max(0, int(math.floor(min(y0, y1, y2)))), min(height - 1, int(math.ceil(max(y0, y1, y2))))
        if min_x > max_x or min_y > max_y:
            continue
        xs = np.arange(min_x, max_x + 1, dtype=np.float64)[None, :] + 0.5
        ys = np.arange(min_y, max_y + 1, dtype=np.float64)[:, None] + 0.5
        inv_a = 1.0 / area
        w0 = ((x1 - xs) * (y2 - ys) - (x2 - xs) * (y1 - ys)) * inv_a
        w1 = ((x2 - xs) * (y0 - ys) - (x0 - xs) * (y2 - ys)) * inv_a
        w2 = 1.0 - w0 - w1
        mask = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
        if not np.any(mask):
            continue
        z_interp = w0 * z0 + w1 * z1 + w2 * z2
        sub_z = zbuf[min_y : max_y + 1, min_x : max_x + 1]
        hit = mask & (z_interp > sub_z)
        if not np.any(hit):
            continue
        sub_z[hit] = z_interp[hit]
        n = -fnorms[ti] if float(np.dot(fnorms[ti], fwd)) < 0.0 else fnorms[ti]
        shade = 0.28 + 0.58 * max(0.0, float(np.dot(n, light_key))) + 0.18 * max(0.0, float(np.dot(n, light_fill)))
        img[min_y : max_y + 1, min_x : max_x + 1][hit] = np.clip(base_rgb * min(shade, 1.15), 0.0, 255.0).astype(np.uint8)

    labels_2d: list[dict[str, Any]] = []
    for idx, (fname, pt3) in enumerate(anchors):
        d = pt3 - center
        px = float(0.5 * width + float(np.dot(d, right)) * scale)
        py = float(0.5 * height - float(np.dot(d, up)) * scale)
        in_frame = 0.0 <= px < width and 0.0 <= py < height
        labels_2d.append({'name': fname, 'x': round(px, 1), 'y': round(py, 1), 'in_frame': in_frame})
        if in_frame and idx < max_labels:
            ix, iy = int(round(px)), int(round(py))
            img[max(0, iy - 1) : min(height, iy + 2), max(0, ix - 1) : min(width, ix + 2)] = (250, 190, 60)
            _draw_text_3x5(img, ix + 4, iy - 3 + (idx % 3) * 8 - 8, fname)

    _draw_text_3x5(img, 4, 4, view, fg=(160, 215, 255), bg=(18, 22, 28))
    return encode_png_rgb(img), labels_2d


def render_annotated_views(
    part: Any, *, views: Sequence[str] = DEFAULT_VIEWS, width: int = 320, height: int = 240,
    use_occ: bool = True, linear_deflection_mm: float = 0.5, section_z_mm: float | None = None,
    max_labels: int = 8,
) -> tuple[dict[str, bytes], dict[str, list[dict[str, Any]]], dict[str, list[float]], bool]:
    """Render shaded multi-view PNGs with projected named-face callouts."""
    verts, tris, used_occ = _extract_part_mesh_mm(part, use_occ=use_occ, linear_deflection_mm=linear_deflection_mm)
    lo, hi = np.min(verts, axis=0), np.max(verts, axis=0)
    anchors = _named_face_anchors_mm(part, lo, hi, _named_face_names(part))
    png_by_view, labels_by_view = {}, {}
    for view_name in views:
        vkey = str(view_name).strip().lower() or 'iso'
        png_by_view[vkey], labels_by_view[vkey] = _rasterize_shaded_view(
            verts, tris, vkey, width=int(width), height=int(height),
            anchors=anchors, section_z_mm=section_z_mm, max_labels=max_labels,
        )
    bbox_mm = {
        'min': [round(float(c), 4) for c in lo],
        'max': [round(float(c), 4) for c in hi],
        'size': [round(float(hi[i] - lo[i]), 4) for i in range(3)],
    }
    return png_by_view, labels_by_view, bbox_mm, used_occ


def inspect_part_visual(
    part: Any, *, views: Sequence[str] = DEFAULT_VIEWS, width: int = 320, height: int = 240,
    use_occ: bool = True, linear_deflection_mm: float = 0.5, section_z_mm: float | None = None,
    warnings: Sequence[str] = (), errors: Sequence[str] = (),
) -> VisualInspectionReport:
    """Build a complete :class:`VisualInspectionReport` (base64 PNGs + geometry summary)."""
    png_map, labels_map, bbox_mm, used_occ = render_annotated_views(
        part, views=views, width=width, height=height,
        use_occ=use_occ, linear_deflection_mm=linear_deflection_mm, section_z_mm=section_z_mm,
    )
    views_b64 = {k: base64.b64encode(v).decode('ascii') for k, v in png_map.items()}
    face_names = _named_face_names(part)
    features = list(getattr(part, '_features', ()) or getattr(part, 'features', ()) or ())

    volume_mm3: float | None = None
    brep_valid: bool | None = None
    if used_occ:
        try:
            from OCC.Core.BRepCheck import BRepCheck_Analyzer
            from OCC.Core.BRepGProp import brepgprop
            from OCC.Core.GProp import GProp_GProps
            from kenforma.export._step.evaluator import FeatureEvaluator

            comp, shapes = FeatureEvaluator(part).evaluate()
            target = comp if comp is not None else (shapes[0] if shapes else None)
            if target is not None:
                props = GProp_GProps()
                vol_fn = getattr(brepgprop, 'VolumeProperties', None) or brepgprop.VolumeProperties_s
                vol_fn(target, props)
                volume_mm3 = round(float(abs(props.Mass())), 4)
                brep_valid = bool(BRepCheck_Analyzer(target).IsValid())
        except Exception:
            pass
    if volume_mm3 is None:
        sz = bbox_mm['size']
        volume_mm3 = round(float(sz[0] * sz[1] * sz[2]), 4)

    mass_kg: float | None = None
    mat = getattr(part, 'material', None)
    density = getattr(mat, 'density_kg_m3', None) or getattr(mat, 'density', None)
    if density is not None:
        try:
            rho = float(getattr(density, 'magnitude', density))
            if rho > 0.0 and volume_mm3 is not None:
                mass_kg = round(volume_mm3 * 1e-9 * rho, 6)
        except (TypeError, ValueError):
            pass

    return VisualInspectionReport(
        views_base64=views_b64, face_labels_2d=labels_map, bbox_mm=bbox_mm,
        volume_mm3=volume_mm3, mass_kg=mass_kg, n_features=len(features),
        named_faces=face_names, brep_valid=brep_valid,
        warnings=list(warnings), errors=list(errors),
    )
