"""Persistent content-addressed on-disk cache for STEP metadata (bbox & face suffixes).

Stores ``sha256 -> {"v": 1, "bbox_si": [...], "face_suffixes": [...],
"face_suffixes_by_ver": {"1": [...], "2": [...]}}`` atomically under
``${XDG_CACHE_HOME:-~/.cache}/kenforma/step_meta/<sha256>.json`` so fresh
process launches skip ``STEPControl_Reader`` during ``imported_node_bbox_si()``
and ``propagate_import_faces()``.

Zero eager OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Sequence
import uuid

_CACHE_VERSION: int = 1


def step_meta_cache_enabled() -> bool:
    """False when ``KENFORMA_DISABLE_STEP_IMPORT_CACHE`` disables caching."""
    raw = os.environ.get('KENFORMA_DISABLE_STEP_IMPORT_CACHE', '').strip().lower()
    return raw not in ('1', 'true', 'yes', 'on')


def step_meta_cache_dir() -> Path:
    """Return directory for persistent STEP metadata ``.json`` entries."""
    override = os.environ.get('KENFORMA_STEP_META_CACHE_DIR', '').strip()
    if override:
        return Path(override)
    xdg = os.environ.get('XDG_CACHE_HOME', '').strip()
    base = Path(xdg) if xdg else (Path.home() / '.cache')
    return base / 'kenforma' / 'step_meta'


def _hex_key(content_hash: str) -> str:
    raw = str(content_hash).strip()
    if raw.startswith('sha256:'):
        raw = raw[7:]
    if len(raw) == 64 and all(c in '0123456789abcdefABCDEF' for c in raw):
        return raw.lower()
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def step_reader_is_monkeypatched() -> bool:
    """True if ``STEPControl_Reader.ReadFile`` or ``TransferRoot`` was monkeypatched."""
    try:
        from OCC.Core.STEPControl import STEPControl_Reader
    except Exception:
        return False
    for attr in ('ReadFile', 'TransferRoot'):
        if not str(getattr(getattr(STEPControl_Reader, attr, None), '__module__', '') or '').startswith('OCC.'):
            return True
    return False


def load_step_meta_from_disk(content_hash: str) -> dict[str, Any] | None:
    """Load cached STEP metadata JSON for *content_hash*, or ``None`` on miss."""
    if not step_meta_cache_enabled() or not content_hash:
        return None
    path = step_meta_cache_dir() / f'{_hex_key(content_hash)}.json'
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) and data.get('v') == _CACHE_VERSION else None
    except Exception:
        return None


def parse_cached_bbox_si(data: dict[str, Any] | None):
    """Extract ``((x0, y0, z0), (x1, y1, z1))`` from cached dict, or ``None``."""
    bb = data.get('bbox_si') if isinstance(data, dict) else None
    if isinstance(bb, (list, tuple)) and len(bb) == 2 and len(bb[0]) == 3 and len(bb[1]) == 3:
        return (tuple(float(c) for c in bb[0]), tuple(float(c) for c in bb[1]))
    return None


def parse_cached_face_suffixes(data: dict[str, Any] | None, s1_ver: int) -> tuple[str, ...] | None:
    """Extract cached face suffixes for *s1_ver*, or ``None`` on miss."""
    by_ver = data.get('face_suffixes_by_ver') if isinstance(data, dict) else None
    if isinstance(by_ver, dict) and isinstance(by_ver.get(str(s1_ver)), list):
        return tuple(str(s) for s in by_ver[str(s1_ver)])
    return None


def parse_cached_bool(data: dict[str, Any] | None, key: str) -> bool | None:
    """Extract an optional boolean flag (``validated``/``has_pmi``/``has_colors``)."""
    if not isinstance(data, dict) or key not in data:
        return None
    val = data[key]
    return bool(val) if isinstance(val, bool) else None


def save_step_meta_to_disk(
    content_hash: str,
    *,
    bbox_si: Any = None,
    s1_ver: int | None = None,
    face_suffixes: Sequence[str] | None = None,
    validated: bool | None = None,
    validated_fast: bool | None = None,
    has_pmi: bool | None = None,
    has_colors: bool | None = None,
) -> Path | None:
    """Atomically merge and write STEP metadata JSON for *content_hash*."""
    if not step_meta_cache_enabled() or not content_hash:
        return None
    target = step_meta_cache_dir() / f'{_hex_key(content_hash)}.json'
    existing = load_step_meta_from_disk(content_hash) or {'v': _CACHE_VERSION}
    payload: dict[str, Any] = {'v': _CACHE_VERSION}
    if 'bbox_si' in existing:
        payload['bbox_si'] = existing['bbox_si']
    if bbox_si is not None and len(bbox_si) == 2:
        payload['bbox_si'] = [[float(c) for c in bbox_si[0]], [float(c) for c in bbox_si[1]]]
    by_ver = dict(existing.get('face_suffixes_by_ver') or {})
    if s1_ver is not None and face_suffixes is not None:
        slist = [str(s) for s in face_suffixes]
        by_ver[str(s1_ver)] = slist
        payload['face_suffixes'] = slist
    elif 'face_suffixes' in existing:
        payload['face_suffixes'] = existing['face_suffixes']
    if by_ver:
        payload['face_suffixes_by_ver'] = by_ver
    for flag_key, flag_val in (
        ('validated', validated),
        ('validated_fast', validated_fast),
        ('has_pmi', has_pmi),
        ('has_colors', has_colors),
    ):
        if flag_val is not None:
            payload[flag_key] = bool(flag_val)
        elif isinstance(existing.get(flag_key), bool):
            payload[flag_key] = existing[flag_key]
    tmp_path = target.with_name(f'{target.stem}.tmp.{os.getpid()}.{uuid.uuid4().hex}.json')
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_path.write_text(json.dumps(payload, separators=(',', ':')), encoding='utf-8')
        os.replace(tmp_path, target)
        return target
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        return None
