"""Content-keyed in-memory LRU + HMAC-SHA256-signed on-disk GLSL SDF cache.

Accelerates repeated ``GlslSdfCompiler.update_assembly()`` and ``compile()`` /
``update_part()`` calls on unchanged parts/assemblies with byte-identical GLSL
and restored compiler metadata (``last_undrawn``, ``last_bvh_nodes``,
``last_instance_transforms``, BLAS bodies).

Env controls:
- ``KENFORMA_SDF_CACHE=0`` disables both in-memory and on-disk caching.
- ``KENFORMA_SDF_CACHE_DIR`` overrides the on-disk directory (default
  ``${XDG_CACHE_HOME:-~/.cache}/kenforma/sdf_glsl``).

Zero eager OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from collections import OrderedDict
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import threading
from typing import Any, Optional
import uuid

import numpy as np

SDF_CACHE_ENV = 'KENFORMA_SDF_CACHE'
SDF_CACHE_DIR_ENV = 'KENFORMA_SDF_CACHE_DIR'
_SCHEMA_VERSION = 1
_ENVELOPE_MAGIC = b'KFSDF1\x00'
_MAC_LEN = 32
_MEM_MAX_ENTRIES = 128

_MEM_LOCK = threading.Lock()
_MEM_CACHE: OrderedDict[str, dict[str, Any]] = OrderedDict()
_KEY_CACHE: dict[Path, bytes] = {}
_COMPILER_SIG_CACHE: Optional[str] = None


def sdf_cache_enabled() -> bool:
    """True unless disabled via ``KENFORMA_SDF_CACHE=0/false/no/off``."""
    raw = os.environ.get(SDF_CACHE_ENV, '').strip().lower()
    return raw not in {'0', 'false', 'no', 'off'}


def sdf_cache_dir() -> Path:
    """Directory for HMAC-signed on-disk GLSL SDF cache entries."""
    override = os.environ.get(SDF_CACHE_DIR_ENV, '').strip()
    if override:
        return Path(override)
    xdg = os.environ.get('XDG_CACHE_HOME', '').strip()
    return (Path(xdg) if xdg else (Path.home() / '.cache')) / 'kenforma' / 'sdf_glsl'


def clear_sdf_glsl_cache() -> None:
    """Clear the in-memory GLSL SDF LRU cache (tests and cache resets)."""
    with _MEM_LOCK:
        _MEM_CACHE.clear()


def _compiler_signature() -> str:
    global _COMPILER_SIG_CACHE
    if _COMPILER_SIG_CACHE is None:
        comp_path = Path(__file__).with_name('compiler.py')
        try:
            st = comp_path.stat()
            _COMPILER_SIG_CACHE = f'{st.st_size}:{st.st_mtime_ns}'
        except OSError:
            _COMPILER_SIG_CACHE = 'unknown'
    return _COMPILER_SIG_CACHE


def _get_or_create_hmac_key(*, create: bool) -> Optional[bytes]:
    key_path = sdf_cache_dir().parent / '.sdf_cache_key'
    cached = _KEY_CACHE.get(key_path)
    if cached is not None and key_path.is_file():
        return cached
    if key_path.is_file():
        try:
            raw = key_path.read_bytes()
            if len(raw) >= _MAC_LEN:
                _KEY_CACHE[key_path] = raw
                return raw
        except OSError:
            return None
    if not create:
        return None
    key = secrets.token_bytes(_MAC_LEN)
    try:
        key_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = key_path.parent / f'.sdf_cache_key.{os.getpid()}.{uuid.uuid4().hex}.tmp'
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(fd, key)
        finally:
            os.close(fd)
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, key_path)
        _KEY_CACHE[key_path] = key
        return key
    except OSError:
        return None


def _hash_payload(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, separators=(',', ':'), sort_keys=True).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def _mat_repr(mat: Any) -> Optional[list[str]]:
    if mat is None:
        return None
    arr = np.asarray(mat, dtype=np.float64).reshape(-1)
    return [repr(float(x)) for x in arr]


def _part_visual_sig(part: Any) -> dict[str, Any]:
    mat = getattr(part, 'material', None)
    mat_sig = None
    if mat is not None:
        col = getattr(mat, 'color', None)
        mat_sig = [
            str(getattr(mat, 'name', '')),
            None if col is None else [repr(float(c)) for c in col],
        ]
    face_colors = []
    store = getattr(part, '_face_registry_store', None)
    if store is not None and callable(getattr(store, 'colors', None)):
        try:
            face_colors = [
                [str(k), [repr(float(c)) for c in v]]
                for k, v in sorted(store.colors().items())
            ]
        except Exception:
            face_colors = []
    return {
        'pose': _mat_repr(getattr(part, '_pose', None)),
        'material': mat_sig,
        'face_colors': face_colors,
    }


def part_sdf_cache_key(compiler: Any, part: Any, *, orbit_vertices=None) -> Optional[str]:
    """Compute a content-addressed SHA-256 key for ``GlslSdfCompiler.compile(part)``."""
    if not sdf_cache_enabled():
        return None
    if (getattr(compiler, 'draft_overlay', None) is not None
            or getattr(compiler, 'curvature_overlay', None) is not None
            or getattr(compiler, '_occ_fallback', False)
            or getattr(compiler, 'skip_viewport_omit_names', None)):
        return None
    try:
        from kenforma.gpu.hybrid_bvh import _live_shape_key
        shape_key = _live_shape_key(part)
        if not shape_key or not shape_key[0]:
            return None
        payload = {
            'v': _SCHEMA_VERSION,
            'kind': 'part',
            'comp': _compiler_signature(),
            'bool_cull': str(compiler._bool_cull_token()),
            'orbit_vertices': None if orbit_vertices is None else int(orbit_vertices),
            'shape_key': str(shape_key[0]),
            'vis': _part_visual_sig(part),
        }
        return _hash_payload(payload)
    except Exception:
        return None


def assembly_sdf_cache_key(
    compiler: Any, assembly: Any, keys: tuple, xforms: list,
    *, skip_sdf_instances=None,
) -> Optional[str]:
    """Compute a content-addressed SHA-256 key for ``GlslSdfCompiler.update_assembly``."""
    if not sdf_cache_enabled():
        return None
    try:
        from kenforma.bvh import child_order as _child_order
        from kenforma.gpu import transform_texture as _tt
        from kenforma.ui.gl.compiler import assembly_viewport_leaves, dispatch

        leaves_meta = []
        for idx, inst in enumerate(assembly_viewport_leaves(assembly)):
            part = getattr(inst, 'part', None)
            leaves_meta.append([
                str(getattr(inst, 'name', '')),
                bool(getattr(inst, 'visible', True)),
                bool(getattr(inst, 'hidden', False)),
                bool(getattr(inst, 'suppressed', False)),
                None if part is None else _part_visual_sig(part),
                str(keys[idx]) if idx < len(keys) else '',
                _mat_repr(xforms[idx]) if idx < len(xforms) else None,
            ])
        skip_sorted = sorted(str(x) for x in (skip_sdf_instances or ()))
        payload = {
            'v': _SCHEMA_VERSION,
            'kind': 'assembly',
            'comp': _compiler_signature(),
            'dispatch': str(dispatch()),
            'child_order': str(_child_order()),
            'xform_tex': [
                int(getattr(_tt, 'MAX_INSTANCES', 0)),
                int(getattr(_tt, 'INSTANCES_PER_TILE', 0)),
                int(getattr(_tt, 'MAX_TEXTURE_EDGE', 0)),
                int(getattr(_tt, 'INSTANCES_PER_ROW', 0)),
            ],
            'lod_cut': compiler._lod_cut_for_keys(keys),
            'bool_cull': str(compiler._bool_cull_token()),
            'skip': skip_sorted,
            'leaves': leaves_meta,
        }
        return _hash_payload(payload)
    except Exception:
        return None


def load_sdf_cache_entry(key: str) -> Optional[dict[str, Any]]:
    """Load an HMAC-verified SDF GLSL cache entry from memory LRU or disk."""
    if not key or not sdf_cache_enabled():
        return None
    with _MEM_LOCK:
        hit = _MEM_CACHE.get(key)
        if hit is not None:
            _MEM_CACHE.move_to_end(key)
            return hit
    path = sdf_cache_dir() / f'{key}.kfsdf'
    if not path.is_file():
        return None
    hmac_key = _get_or_create_hmac_key(create=False)
    if hmac_key is None:
        return None
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    header_len = len(_ENVELOPE_MAGIC) + _MAC_LEN
    if len(raw) <= header_len or not raw.startswith(_ENVELOPE_MAGIC):
        return None
    stored_mac = raw[len(_ENVELOPE_MAGIC):header_len]
    body = raw[header_len:]
    expected_mac = hmac.new(hmac_key, body, hashlib.sha256).digest()
    if not hmac.compare_digest(stored_mac, expected_mac):
        return None
    try:
        data = json.loads(body.decode('utf-8'))
    except (UnicodeDecodeError, ValueError, TypeError):
        return None
    if not isinstance(data, dict) or data.get('v') != _SCHEMA_VERSION or not isinstance(data.get('glsl'), str):
        return None
    with _MEM_LOCK:
        _MEM_CACHE[key] = data
        _MEM_CACHE.move_to_end(key)
        while len(_MEM_CACHE) > _MEM_MAX_ENTRIES:
            _MEM_CACHE.popitem(last=False)
    return data


def save_sdf_cache_entry(key: str, data: dict[str, Any]) -> bool:
    """Persist an SDF GLSL cache entry to memory LRU and HMAC-signed disk file."""
    if not key or not sdf_cache_enabled():
        return False
    record = dict(data)
    record['v'] = _SCHEMA_VERSION
    with _MEM_LOCK:
        _MEM_CACHE[key] = record
        _MEM_CACHE.move_to_end(key)
        while len(_MEM_CACHE) > _MEM_MAX_ENTRIES:
            _MEM_CACHE.popitem(last=False)
    hmac_key = _get_or_create_hmac_key(create=True)
    if hmac_key is None:
        return False
    try:
        body = json.dumps(record, separators=(',', ':')).encode('utf-8')
        mac = hmac.new(hmac_key, body, hashlib.sha256).digest()
        cdir = sdf_cache_dir()
        cdir.mkdir(parents=True, exist_ok=True)
        tmp = cdir / f'{key}.{os.getpid()}.{uuid.uuid4().hex}.tmp'
        tmp.write_bytes(_ENVELOPE_MAGIC + mac + body)
        os.replace(tmp, cdir / f'{key}.kfsdf')
        return True
    except (OSError, TypeError, ValueError):
        return False


def serialize_bvh_nodes(nodes: Any) -> Optional[list[dict[str, Any]]]:
    if nodes is None:
        return None
    return [
        {
            'min': [float(x) for x in n.bbox.min],
            'max': [float(x) for x in n.bbox.max],
            'left': int(n.left),
            'right': int(n.right),
            'part_idx': int(n.part_idx),
        }
        for n in nodes
    ]


def deserialize_bvh_nodes(raw: Any):
    if raw is None:
        return None
    from kenforma.bvh import AABB, BVHNode
    return [
        BVHNode(
            bbox=AABB(min=list(item['min']), max=list(item['max'])),
            left=int(item['left']),
            right=int(item['right']),
            part_idx=int(item['part_idx']),
        )
        for item in raw
    ]


def serialize_instance_transforms(rows: Any) -> Optional[list[Any]]:
    if rows is None:
        return None
    out = []
    for row in rows:
        if row is None:
            out.append(None)
        else:
            Ri, ti, shape_k = row
            out.append([
                [[float(v) for v in r] for r in np.asarray(Ri, dtype=np.float64)],
                [float(v) for v in np.asarray(ti, dtype=np.float64)],
                int(shape_k),
            ])
    return out


def deserialize_instance_transforms(raw: Any):
    if raw is None:
        return None
    out = []
    for item in raw:
        if item is None:
            out.append(None)
        else:
            out.append((
                np.asarray(item[0], dtype=np.float64),
                np.asarray(item[1], dtype=np.float64),
                int(item[2]),
            ))
    return out
