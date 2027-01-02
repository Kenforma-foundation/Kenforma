"""On-disk HMAC-SHA256-signed content-addressed ``Part`` pickle snapshot cache.

Eliminates redundant Python/sketch/extrude execution for unchanged child
``.kenforma`` parts across repeated assembly loads. Zero eager OCC imports.
"""

from __future__ import annotations

import hashlib
import hmac
import os
from pathlib import Path
import pickle
import re
import secrets
import sys
from typing import Any, Optional
import uuid

from kenforma.assembly.insert_memo import UNCACHEABLE, freeze_parameters, memo_enabled

PART_DISK_CACHE_DISABLE_ENV = 'KENFORMA_DISABLE_PART_DISK_CACHE'
PART_DISK_CACHE_DIR_ENV = 'KENFORMA_PART_CACHE_DIR'
_SCHEMA_VERSION = 1
_ENVELOPE_MAGIC = b'KFPK1\x00'
_MAC_LEN = 32
_KEY_CACHE: dict[Path, bytes] = {}

_REL_IMPORT_RE = re.compile(r'^\s*from\s+\.', re.MULTILINE)
_IMPORT_MOD_RE = re.compile(
    r'^\s*(?:from\s+([A-Za-z_][A-Za-z0-9_]*)\s+import|import\s+([A-Za-z_][A-Za-z0-9_]*))',
    re.MULTILINE,
)

_PART_TRANSIENT_ATTRS = ('_occ_cache', '_cached_sketch_map', '_cached_stem_map')
_REG_TRANSIENT_ATTRS = (
    '_cached_compound', '_cached_compound_error',
    '_cached_match_bundle', '_cached_given_bundle',
)
_FACE_TRANSIENT_ATTRS = ('_cached_edges', '_cached_matched_occ_faces')


def part_disk_cache_enabled() -> bool:
    """True unless disabled via ``KENFORMA_DISABLE_PART_DISK_CACHE=1`` or ``KENFORMA_INSERT_MEMO=0``."""
    if not memo_enabled():
        return False
    return os.environ.get(PART_DISK_CACHE_DISABLE_ENV, '').strip().lower() not in {'1', 'true', 'yes', 'on'}


def part_disk_cache_dir() -> Path:
    """Return directory for on-disk ``.kfpkl`` part snapshots."""
    override = os.environ.get(PART_DISK_CACHE_DIR_ENV, '').strip()
    if override:
        return Path(override)
    xdg = os.environ.get('XDG_CACHE_HOME', '').strip()
    return (Path(xdg) if xdg else (Path.home() / '.cache')) / 'kenforma' / 'part_cache'


def _get_or_create_hmac_key(*, create: bool) -> Optional[bytes]:
    key_path = part_disk_cache_dir().parent / '.part_cache_key'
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
        tmp = key_path.parent / f'.part_cache_key.{os.getpid()}.{uuid.uuid4().hex}.tmp'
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


def sha256_file(path: Path) -> Optional[str]:
    try:
        resolved = path.resolve()
        st = resolved.stat()
    except OSError:
        return None
    if st.st_size > 65536:
        try:
            from kenforma.geometry.step_import import hash_step_file
            raw = hash_step_file(resolved)
            return raw.split(':', 1)[1] if ':' in raw else raw
        except OSError:
            return None
    try:
        return hashlib.sha256(resolved.read_bytes()).hexdigest()
    except OSError:
        return None


def source_has_local_imports(source_text: str, part_path: Path) -> bool:
    """True when ``source_text`` uses relative imports or imports a sibling ``.py`` module."""
    if _REL_IMPORT_RE.search(source_text):
        return True
    parent = part_path.parent
    for m in _IMPORT_MOD_RE.finditer(source_text):
        mod = m.group(1) or m.group(2)
        if mod and mod != 'kenforma' and (
            (parent / f'{mod}.py').is_file() or (parent / mod / '__init__.py').is_file()
        ):
            return True
    return False


def compute_part_disk_cache_key(
    path: str | Path, *, source_sha256: Optional[str], parameters: Any,
    params: Any, configuration: Optional[str], runner_fp: tuple,
) -> Optional[str]:
    """Compute SHA-256 disk-cache key, or ``None`` if inputs are uncacheable."""
    if not source_sha256:
        return None
    f_parameters, f_params = freeze_parameters(parameters), freeze_parameters(params)
    if f_parameters is UNCACHEABLE or f_params is UNCACHEABLE:
        return None
    try:
        resolved = str(Path(path).resolve())
    except OSError:
        return None
    key_tuple = (
        _SCHEMA_VERSION, resolved, source_sha256, f_parameters,
        f_params, configuration, runner_fp, sys.version_info[:2],
    )
    return hashlib.sha256(repr(key_tuple).encode('utf-8')).hexdigest()


def _collect_dep_hashes(part: Any, part_dir: Path) -> Optional[dict[str, str]]:
    deps: dict[str, str] = {}
    for feat in getattr(part, '_features', None) or getattr(part, 'features', ()) or ():
        if str(getattr(feat, 'kind', '') or '') not in ('import_step', 'import_iges'):
            continue
        params = getattr(feat, 'params', None) or {}
        raw_p = params.get('path') or params.get('file_path') or params.get('filepath')
        if not raw_p:
            continue
        p = Path(str(raw_p))
        if not p.is_absolute():
            p = part_dir / p
        try:
            resolved = p.resolve()
        except OSError:
            return None
        digest = sha256_file(resolved)
        if digest is None:
            return None
        deps[str(resolved)] = digest
    return deps


def _strip_and_pickle(payload: dict[str, Any], part: Any) -> bytes:
    """Temporarily strip transient OCC/lookup caches on ``part`` while pickling."""
    saved: list[tuple[Any, str, Any]] = []

    def _clear(obj: Any, attrs: tuple[str, ...]) -> None:
        if obj is None or not hasattr(obj, '__dict__'):
            return
        d = obj.__dict__
        for attr in attrs:
            if attr in d:
                saved.append((obj, attr, d[attr]))
                d[attr] = None

    _clear(part, _PART_TRANSIENT_ATTRS)
    for reg_attr in ('_face_registry', '_registration_registry', '_face_registry_store', '_registration_registry_store'):
        reg = part.__dict__.get(reg_attr) if hasattr(part, '__dict__') else None
        if reg is not None:
            _clear(reg, _REG_TRANSIENT_ATTRS)
            faces = getattr(reg, '_faces', None)
            if isinstance(faces, dict):
                for face in faces.values():
                    _clear(face, _FACE_TRANSIENT_ATTRS)
    try:
        return pickle.dumps(payload, protocol=pickle.HIGHEST_PROTOCOL)
    finally:
        for obj, attr, old_val in reversed(saved):
            obj.__dict__[attr] = old_val


def _restore_part_links(part: Any) -> None:
    for reg_attr in ('_face_registry', '_registration_registry'):
        reg = part.__dict__.get(reg_attr) if hasattr(part, '__dict__') else None
        if reg is not None and hasattr(reg, '__dict__'):
            reg.__dict__['_part'] = part
    if hasattr(part, '__dict__') and '_owning_part_ref' in part.__dict__:
        part.__dict__['_owning_part_ref'] = part


def load_part_snapshot(cache_key: Optional[str]) -> Optional[dict[str, Any]]:
    """Verify HMAC-SHA256 signature, then load and validate a cached ``Part`` snapshot."""
    if not cache_key or not part_disk_cache_enabled():
        return None
    target = part_disk_cache_dir() / f'{cache_key}.kfpkl'
    if not target.is_file():
        return None
    hmac_key = _get_or_create_hmac_key(create=False)
    if hmac_key is None:
        return None
    try:
        raw = target.read_bytes()
    except OSError:
        return None
    mlen = len(_ENVELOPE_MAGIC)
    hlen = mlen + _MAC_LEN
    if len(raw) <= hlen or raw[:mlen] != _ENVELOPE_MAGIC:
        return None
    if not hmac.compare_digest(raw[mlen:hlen], hmac.new(hmac_key, raw[hlen:], hashlib.sha256).digest()):
        return None
    try:
        payload = pickle.loads(raw[hlen:])
    except Exception:
        return None
    if not isinstance(payload, dict) or payload.get('schema_version') != _SCHEMA_VERSION:
        return None
    dep_hashes = payload.get('dep_hashes')
    if not isinstance(dep_hashes, dict) or any(sha256_file(Path(dp)) != exp for dp, exp in dep_hashes.items()):
        return None
    part = payload.get('part')
    if part is None:
        return None
    _restore_part_links(part)
    return payload


def save_part_snapshot(
    cache_key: Optional[str], part: Any, part_path: str | Path, *,
    errors: tuple[str, ...] = (), warnings: tuple[str, ...] = (),
    classification: Any = None, sketch_results: tuple[Any, ...] = (),
    idle_sketches: Optional[dict[Any, Any]] = None,
) -> bool:
    """Atomically sign (HMAC-SHA256) and persist a ``Part`` snapshot to disk."""
    if not cache_key or part is None or not part_disk_cache_enabled():
        return False
    p = Path(part_path)
    try:
        src_text = p.read_text(encoding='utf-8')
    except OSError:
        return False
    if source_has_local_imports(src_text, p):
        return False
    dep_hashes = _collect_dep_hashes(part, p.parent)
    hmac_key = _get_or_create_hmac_key(create=True) if dep_hashes is not None else None
    if dep_hashes is None or hmac_key is None:
        return False
    payload: dict[str, Any] = {
        'schema_version': _SCHEMA_VERSION, 'dep_hashes': dep_hashes, 'part': part,
        'errors': tuple(errors), 'warnings': tuple(warnings), 'classification': classification,
        'sketch_results': tuple(sketch_results), 'idle_sketches': dict(idle_sketches or {}),
    }
    try:
        blob = _strip_and_pickle(payload, part)
    except (pickle.PicklingError, TypeError, AttributeError):
        return False
    signed = _ENVELOPE_MAGIC + hmac.new(hmac_key, blob, hashlib.sha256).digest() + blob
    cache_dir = part_disk_cache_dir()
    tmp_path = cache_dir / f'{cache_key}.{os.getpid()}.{uuid.uuid4().hex}.tmp'
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp_path.write_bytes(signed)
        os.replace(tmp_path, cache_dir / f'{cache_key}.kfpkl')
        return True
    except OSError:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        return False
