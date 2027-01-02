"""HMAC-SHA256-signed on-disk binary mesh cache (``~/.cache/kenforma/meshes/``).

Stores tessellated mesh buffers (``positions`` float32, ``normals`` float32,
``indices`` uint32, ``bbox_si`` float64[6], ``n_roots`` uint64) in a compact
zero-zlib binary envelope authenticated with a per-user 32-byte HMAC-SHA256
key (mode ``0o600``). Atomic temp-file ``os.replace`` prevents partial reads
under concurrent writers.

Zero eager OCC, PyQt6, OpenGL, or SymPy imports at module load.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import struct
import threading
import uuid
from pathlib import Path
from typing import Any, Optional

import numpy as np

MESH_CACHE_ENV = 'KENFORMA_MESH_CACHE'
MESH_CACHE_DIR_ENV = 'KENFORMA_MESH_CACHE_DIR'

_ENVELOPE_MAGIC = b'KFMESH01'
_MAC_LEN = 32
_HEADER_FMT = '<IIIQ6dI'
_HEADER_SIZE = struct.calcsize(_HEADER_FMT)
_KEY_LOCK = threading.Lock()
_CACHED_KEYS: dict[str, bytes] = {}


def mesh_cache_enabled() -> bool:
    """Return False when ``KENFORMA_MESH_CACHE=0`` disables disk mesh caching."""
    raw = os.environ.get(MESH_CACHE_ENV, '1').strip().lower()
    return raw not in ('0', 'false', 'no', 'off')


def mesh_cache_dir() -> Path:
    """Return directory for HMAC-signed binary ``.kfmesh`` cache entries."""
    override = os.environ.get(MESH_CACHE_DIR_ENV, '').strip()
    if override:
        return Path(override)
    xdg = os.environ.get('XDG_CACHE_HOME', '').strip()
    base = Path(xdg) if xdg else (Path.home() / '.cache')
    return base / 'kenforma' / 'meshes'


def clear_mesh_cache_key_memo() -> None:
    """Clear in-process HMAC key memo (for tests using distinct tmp dirs)."""
    with _KEY_LOCK:
        _CACHED_KEYS.clear()


def _get_or_create_hmac_key(cache_dir: Path, *, create: bool) -> Optional[bytes]:
    key_path = cache_dir / '.mesh_cache_key'
    cache_id = str(key_path)
    with _KEY_LOCK:
        memo = _CACHED_KEYS.get(cache_id)
        if memo is not None and key_path.is_file():
            return memo
        if key_path.is_file():
            try:
                raw = key_path.read_bytes()
                if len(raw) == _MAC_LEN:
                    _CACHED_KEYS[cache_id] = raw
                    return raw
            except OSError:
                return None
        if not create:
            return None
        key = secrets.token_bytes(_MAC_LEN)
        try:
            cache_dir.mkdir(parents=True, exist_ok=True)
            tmp = cache_dir / f'.mesh_cache_key.{os.getpid()}.{uuid.uuid4().hex}.tmp'
            fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                os.write(fd, key)
            finally:
                os.close(fd)
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            try:
                os.replace(tmp, key_path)
            except OSError:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
                if key_path.is_file():
                    existing = key_path.read_bytes()
                    if len(existing) == _MAC_LEN:
                        _CACHED_KEYS[cache_id] = existing
                        return existing
                return None
            # Re-read in case another process raced and won os.replace
            final_key = key_path.read_bytes()
            if len(final_key) == _MAC_LEN:
                _CACHED_KEYS[cache_id] = final_key
                return final_key
            return None
        except OSError:
            return None


def mesh_cache_key(content_key: str, deflection_mm: float) -> str:
    """Return deterministic SHA-256 hex digest for ``(content_key, deflection_mm)``."""
    token = f'kfmesh-v1|{content_key}|{round(float(deflection_mm), 4):.4f}'
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def _entry_path(content_key: str, deflection_mm: float) -> Path:
    return mesh_cache_dir() / f'{mesh_cache_key(content_key, deflection_mm)}.kfmesh'


def save_mesh_to_disk(
    content_key: str,
    deflection_mm: float,
    *,
    positions: np.ndarray,
    normals: np.ndarray,
    indices: np.ndarray,
    bbox_si: tuple[tuple[float, float, float], tuple[float, float, float]],
    n_roots: int = 1,
    part_name: str = 'Part',
    source: str = 'occ',
    albedo: Optional[tuple[float, float, float]] = None,
) -> Optional[Path]:
    """Atomically write an HMAC-SHA256-signed binary mesh entry to disk."""
    if not mesh_cache_enabled():
        return None
    pos = np.ascontiguousarray(positions, dtype=np.float32).reshape(-1, 3)
    nrm = np.ascontiguousarray(normals, dtype=np.float32).reshape(-1, 3)
    idx = np.ascontiguousarray(indices, dtype=np.uint32).reshape(-1, 3)
    if pos.shape[0] == 0 or idx.shape[0] == 0:
        return None

    cdir = mesh_cache_dir()
    hmac_key = _get_or_create_hmac_key(cdir, create=True)
    if hmac_key is None:
        return None

    meta = {
        'part_name': str(part_name),
        'source': str(source),
        'albedo': [float(albedo[0]), float(albedo[1]), float(albedo[2])] if albedo is not None else None,
    }
    meta_bytes = json.dumps(meta, separators=(',', ':')).encode('utf-8')
    bmin, bmax = bbox_si
    header = struct.pack(
        _HEADER_FMT,
        int(pos.shape[0]),
        int(idx.shape[0]),
        int(nrm.shape[0]),
        int(max(0, n_roots)),
        float(bmin[0]), float(bmin[1]), float(bmin[2]),
        float(bmax[0]), float(bmax[1]), float(bmax[2]),
        len(meta_bytes),
    )
    body = header + meta_bytes + pos.tobytes() + nrm.tobytes() + idx.tobytes()
    mac = hmac.new(hmac_key, body, hashlib.sha256).digest()
    payload = _ENVELOPE_MAGIC + mac + body

    target = _entry_path(content_key, deflection_mm)
    tmp = target.with_name(f'{target.stem}.{os.getpid()}.{uuid.uuid4().hex}.tmp')
    try:
        cdir.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(payload)
        os.replace(tmp, target)
        return target
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return None


def load_mesh_from_disk(
    content_key: str,
    deflection_mm: float,
) -> Optional[dict[str, Any]]:
    """Load and HMAC-verify a binary mesh entry from disk, returning None on miss/tamper."""
    if not mesh_cache_enabled():
        return None
    target = _entry_path(content_key, deflection_mm)
    if not target.is_file():
        return None
    hmac_key = _get_or_create_hmac_key(target.parent, create=False)
    if hmac_key is None:
        return None
    try:
        raw = target.read_bytes()
    except OSError:
        return None

    prefix_len = len(_ENVELOPE_MAGIC) + _MAC_LEN
    if len(raw) < prefix_len + _HEADER_SIZE or not raw.startswith(_ENVELOPE_MAGIC):
        return None
    stored_mac = raw[len(_ENVELOPE_MAGIC):prefix_len]
    body = raw[prefix_len:]
    expected_mac = hmac.new(hmac_key, body, hashlib.sha256).digest()
    if not hmac.compare_digest(stored_mac, expected_mac):
        return None

    try:
        (
            n_verts, n_tris, n_normals, n_roots,
            bx0, by0, bz0, bx1, by1, bz1, meta_len,
        ) = struct.unpack_from(_HEADER_FMT, body, 0)
        offset = _HEADER_SIZE
        meta_end = offset + meta_len
        if meta_end > len(body):
            return None
        meta = json.loads(body[offset:meta_end].decode('utf-8'))
        offset = meta_end

        pos_bytes = n_verts * 3 * 4
        nrm_bytes = n_normals * 3 * 4
        idx_bytes = n_tris * 3 * 4
        if offset + pos_bytes + nrm_bytes + idx_bytes != len(body):
            return None

        positions = np.frombuffer(body, dtype=np.float32, count=n_verts * 3, offset=offset).reshape(n_verts, 3).copy()
        offset += pos_bytes
        normals = np.frombuffer(body, dtype=np.float32, count=n_normals * 3, offset=offset).reshape(n_normals, 3).copy()
        offset += nrm_bytes
        indices = np.frombuffer(body, dtype=np.uint32, count=n_tris * 3, offset=offset).reshape(n_tris, 3).copy()
    except (struct.error, UnicodeDecodeError, ValueError, TypeError):
        return None

    albedo_raw = meta.get('albedo')
    albedo = (
        (float(albedo_raw[0]), float(albedo_raw[1]), float(albedo_raw[2]))
        if isinstance(albedo_raw, list) and len(albedo_raw) == 3
        else None
    )
    return {
        'positions': positions,
        'normals': normals,
        'indices': indices,
        'bbox_si': ((float(bx0), float(by0), float(bz0)), (float(bx1), float(by1), float(bz1))),
        'n_roots': int(n_roots),
        'part_name': str(meta.get('part_name', 'Part')),
        'source': str(meta.get('source', 'occ')),
        'albedo': albedo,
    }


def save_tessellation_mesh(
    mesh: Any,
    deflection_mm: float,
    *,
    content_key: Optional[str] = None,
    n_roots: int = 1,
) -> Optional[Path]:
    """Convenience wrapper saving a ``TessellationMesh`` or ``ViewportOccMesh``."""
    if mesh is None:
        return None
    ckey = str(content_key or getattr(mesh, 'prototype_key', None) or getattr(mesh, 'content_key', '') or '')
    if not ckey:
        return None
    positions = getattr(mesh, 'vertices_m', None)
    if positions is None:
        positions = getattr(mesh, 'positions', None)
    normals = getattr(mesh, 'normals', None)
    indices = getattr(mesh, 'indices', None)
    bbox_si = getattr(mesh, 'bbox_si', None)
    if positions is None or normals is None or indices is None or bbox_si is None:
        return None
    return save_mesh_to_disk(
        ckey,
        deflection_mm,
        positions=positions,
        normals=normals,
        indices=indices,
        bbox_si=bbox_si,
        n_roots=n_roots,
        part_name=str(getattr(mesh, 'part_name', None) or getattr(mesh, 'feature_name', 'Part')),
        source=str(getattr(mesh, 'source', 'occ')),
        albedo=getattr(mesh, 'albedo', None),
    )


def load_tessellation_mesh(
    content_key: str,
    deflection_mm: float,
    *,
    feature_name: str = 'Part',
    albedo: Optional[tuple[float, float, float]] = None,
) -> Any:
    """Load an HMAC-verified ``TessellationMesh`` from disk, or return ``None``."""
    rec = load_mesh_from_disk(content_key, deflection_mm)
    if rec is None:
        return None
    from kenforma.geometry.step_tessellate import TessellationMesh

    pos = rec['positions']
    nrm = rec['normals']
    idx = rec['indices'].astype(np.int32, copy=False)
    return TessellationMesh(
        feature_name=feature_name or rec['part_name'],
        positions=pos,
        indices=idx,
        normals=nrm,
        bbox_si=rec['bbox_si'],
        albedo=albedo if albedo is not None else rec['albedo'],
        prototype_key=content_key,
        instance_transform=np.eye(4, dtype=np.float32),
        prototype_positions=pos,
        prototype_normals=nrm,
    )


def load_viewport_occ_mesh(
    content_key: str,
    deflection_mm: float,
    *,
    mesh_cls: type,
    part_name: str = 'Part',
    albedo: Optional[tuple[float, float, float]] = None,
) -> Any:
    """Load an HMAC-verified ``ViewportOccMesh`` from disk, or return ``None``."""
    rec = load_mesh_from_disk(content_key, deflection_mm)
    if rec is None:
        return None
    return mesh_cls(
        part_name=rec['part_name'] or part_name,
        content_key=content_key,
        vertices_m=rec['positions'],
        indices=rec['indices'].astype(np.int32, copy=False),
        normals=rec['normals'],
        bbox_si=rec['bbox_si'],
        source=rec['source'],
        albedo=albedo if albedo is not None else rec['albedo'],
    )


__all__ = [
    'MESH_CACHE_DIR_ENV',
    'MESH_CACHE_ENV',
    'clear_mesh_cache_key_memo',
    'load_mesh_from_disk',
    'load_tessellation_mesh',
    'load_viewport_occ_mesh',
    'mesh_cache_dir',
    'mesh_cache_enabled',
    'mesh_cache_key',
    'save_mesh_to_disk',
    'save_tessellation_mesh',
]
