"""HMAC-SHA256-signed on-disk subassembly snapshot cache.

Persists solved child ``Assembly`` objects in a single signed pickle envelope
under ``${XDG_CACHE_HOME:-~/.cache}/kenforma/assembly_cache/<key>.kfasm``,
paired with a ``(path, mtime_ns, size)`` manifest covering the subassembly
file, every referenced child ``.kenforma`` part, every nested subassembly,
and every ``import_step`` / ``import_iges`` asset.

Zero eager OCC, PyQt6, OpenGL, or SymPy imports at module load.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import pickle
import secrets
import sys
import threading
import uuid
from pathlib import Path
from typing import Any, Optional

from kenforma.assembly._part_disk_cache import (
    _FACE_TRANSIENT_ATTRS,
    _PART_TRANSIENT_ATTRS,
    _REG_TRANSIENT_ATTRS,
    _restore_part_links,
)
from kenforma.assembly.insert_memo import memo_enabled

ASSEMBLY_CACHE_DISABLE_ENV = 'KENFORMA_DISABLE_ASSEMBLY_CACHE'
ASSEMBLY_CACHE_DIR_ENV = 'KENFORMA_ASSEMBLY_CACHE_DIR'

_SCHEMA_VERSION = 6
_ENVELOPE_MAGIC = b'KFASM1\x00'
_MAC_LEN = 32
_KEY_LOCK = threading.Lock()
_KEY_CACHE: dict[Path, bytes] = {}


def assembly_disk_cache_enabled() -> bool:
    """True unless disabled via ``KENFORMA_DISABLE_ASSEMBLY_CACHE=1`` or ``KENFORMA_INSERT_MEMO=0``."""
    if not memo_enabled():
        return False
    raw = os.environ.get(ASSEMBLY_CACHE_DISABLE_ENV, '').strip().lower()
    return raw not in {'1', 'true', 'yes', 'on'}


def assembly_disk_cache_dir() -> Path:
    """Return directory for HMAC-signed ``.kfasm`` subassembly snapshots."""
    override = os.environ.get(ASSEMBLY_CACHE_DIR_ENV, '').strip()
    if override:
        return Path(override)
    xdg = os.environ.get('XDG_CACHE_HOME', '').strip()
    return (Path(xdg) if xdg else (Path.home() / '.cache')) / 'kenforma' / 'assembly_cache'


def clear_assembly_cache_key_memo() -> None:
    """Clear in-process HMAC key memo (for tests using distinct tmp dirs)."""
    with _KEY_LOCK:
        _KEY_CACHE.clear()


def _code_version_salt() -> str:
    try:
        from kenforma import __version__
        return str(__version__)
    except Exception:
        return 'dev'


def _get_or_create_hmac_key(*, create: bool) -> Optional[bytes]:
    key_path = assembly_disk_cache_dir().parent / '.assembly_cache_key'
    with _KEY_LOCK:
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
            tmp = key_path.parent / f'.assembly_cache_key.{os.getpid()}.{uuid.uuid4().hex}.tmp'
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
            final = key_path.read_bytes()
            if len(final) >= _MAC_LEN:
                _KEY_CACHE[key_path] = final
                return final
            return None
        except OSError:
            return None


def _stat_tuple(path: Path) -> Optional[tuple[str, int, int]]:
    try:
        resolved = path.resolve()
        st = resolved.stat()
        return (str(resolved), int(st.st_mtime_ns), int(st.st_size))
    except OSError:
        return None


def compute_assembly_cache_key(path: str | Path) -> Optional[str]:
    """Compute cache key from ``(resolved_path, mtime_ns, size, python_ver, code_salt)``."""
    st = _stat_tuple(Path(path))
    if st is None:
        return None
    token = (_SCHEMA_VERSION, st[0], st[1], st[2], sys.version_info[:2], _code_version_salt())
    return hashlib.sha256(repr(token).encode('utf-8')).hexdigest()


def _collect_assembly_manifest(assembly: Any, root_path: Path) -> Optional[list[tuple[str, int, int]]]:
    """Collect ``(resolved_path, mtime_ns, size)`` for every file referenced by ``assembly``."""
    seen: dict[str, tuple[str, int, int]] = {}

    def _add_path(p: Path) -> bool:
        st = _stat_tuple(p)
        if st is None:
            return False
        seen[st[0]] = st
        return True

    if not _add_path(root_path):
        return None

    def _walk(asm: Any, asm_dir: Path) -> bool:
        for inst in getattr(asm, 'instances', ()) or ():
            part = getattr(inst, 'part', None)
            src = getattr(inst, 'source_path', None) or getattr(part, '_source_path', None)
            part_dir = asm_dir
            if src:
                sp = Path(str(src))
                if not sp.is_absolute():
                    sp = asm_dir / sp
                if not _add_path(sp):
                    return False
                part_dir = sp.resolve().parent
            if part is not None:
                for feat in getattr(part, '_features', None) or getattr(part, 'features', ()) or ():
                    if str(getattr(feat, 'kind', '') or '') not in ('import_step', 'import_iges'):
                        continue
                    params = getattr(feat, 'params', None) or {}
                    raw_p = params.get('path') or params.get('file_path') or params.get('filepath')
                    if not raw_p:
                        continue
                    fp = Path(str(raw_p))
                    if not fp.is_absolute():
                        fp = part_dir / fp
                    if not _add_path(fp):
                        return False
        for sub in getattr(asm, 'subassemblies', ()) or ():
            sub_src = getattr(sub, 'source_path', None)
            sub_dir = asm_dir
            if sub_src:
                sp = Path(str(sub_src))
                if not sp.is_absolute():
                    sp = asm_dir / sp
                if not _add_path(sp):
                    return False
                sub_dir = sp.resolve().parent
            child = getattr(sub, 'assembly', None)
            if child is not None and not _walk(child, sub_dir):
                return False
        return True

    if not _walk(assembly, root_path.resolve().parent):
        return None
    return sorted(seen.values())


def _manifest_is_valid(manifest: Any) -> bool:
    if not isinstance(manifest, list) or not manifest:
        return False
    for entry in manifest:
        if not isinstance(entry, (list, tuple)) or len(entry) != 3:
            return False
        p_str, mtime_ns, size = entry
        try:
            st = os.stat(str(p_str))
        except OSError:
            return False
        if int(st.st_mtime_ns) != int(mtime_ns) or int(st.st_size) != int(size):
            return False
    return True


def _iter_assembly_parts(assembly: Any):
    seen_ids: set[int] = set()

    def _walk(asm: Any):
        for inst in getattr(asm, 'instances', ()) or ():
            part = getattr(inst, 'part', None)
            if part is not None and id(part) not in seen_ids:
                seen_ids.add(id(part))
                yield part
        for sub in getattr(asm, 'subassemblies', ()) or ():
            child = getattr(sub, 'assembly', None)
            if child is not None:
                yield from _walk(child)

    yield from _walk(assembly)


_ASM_TRANSIENT_ATTRS = ('_part_memo', '_host_assembly')


def _strip_and_pickle_assembly(payload: dict[str, Any], assembly: Any) -> bytes:
    """Temporarily strip transient memo/host/OCC caches on ``assembly`` and its Parts."""
    saved: list[tuple[Any, str, Any]] = []

    def _clear(obj: Any, attrs: tuple[str, ...]) -> None:
        if obj is None or not hasattr(obj, '__dict__'):
            return
        d = obj.__dict__
        for attr in attrs:
            if attr in d and d[attr] is not None:
                saved.append((obj, attr, d[attr]))
                d[attr] = None

    def _walk_asm(asm: Any) -> None:
        _clear(asm, _ASM_TRANSIENT_ATTRS)
        for sub in getattr(asm, 'subassemblies', ()) or ():
            child = getattr(sub, 'assembly', None)
            if child is not None:
                _walk_asm(child)

    _walk_asm(assembly)
    for part in _iter_assembly_parts(assembly):
        _clear(part, _PART_TRANSIENT_ATTRS)
        d = part.__dict__ if hasattr(part, '__dict__') else None
        if d is not None:
            if '_registration_registry_store' in d and d['_registration_registry_store'] is not None:
                saved.append((part, '_registration_registry_store', d['_registration_registry_store']))
                d['_registration_registry_store'] = None
            for reg_attr in ('_face_registry', '_registration_registry', '_face_registry_store'):
                reg = d.get(reg_attr)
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


def load_assembly_snapshot(path: str | Path) -> Optional[tuple[Any, tuple[str, ...]]]:
    """Verify HMAC-SHA256 & dependency manifest, then return ``(assembly, warnings)``."""
    if not assembly_disk_cache_enabled():
        return None
    cache_key = compute_assembly_cache_key(path)
    if not cache_key:
        return None
    target = assembly_disk_cache_dir() / f'{cache_key}.kfasm'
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
    if not _manifest_is_valid(payload.get('manifest')):
        return None
    assembly = payload.get('assembly')
    if assembly is None:
        return None
    for part in _iter_assembly_parts(assembly):
        _restore_part_links(part)
    warnings = tuple(str(w) for w in (payload.get('warnings') or ()))
    return assembly, warnings


def save_assembly_snapshot(
    path: str | Path,
    assembly: Any,
    *,
    warnings: tuple[str, ...] = (),
) -> bool:
    """Atomically sign (HMAC-SHA256) and persist a solved ``Assembly`` snapshot."""
    if assembly is None or not assembly_disk_cache_enabled():
        return False
    p = Path(path)
    cache_key = compute_assembly_cache_key(p)
    if not cache_key:
        return False
    manifest = _collect_assembly_manifest(assembly, p)
    hmac_key = _get_or_create_hmac_key(create=True) if manifest is not None else None
    if manifest is None or hmac_key is None:
        return False
    try:
        from kenforma.assembly._part_eval_cache import part_content_key
        ck_by_feats: dict[tuple[int, int, str], str] = {}
        for part in _iter_assembly_parts(assembly):
            feats = getattr(part, '_features', None)
            if feats is None or not hasattr(part, '__dict__'):
                continue
            nf = len(feats)
            ps = str(getattr(part, '_kenforma_pose', None))
            fk = (id(feats), nf, ps)
            ck = ck_by_feats.get(fk)
            if ck is None:
                ck = str(part_content_key(part))
                ck_by_feats[fk] = ck
            part.__dict__['_cached_viewport_content_key'] = (nf, ps, ck)
    except Exception:
        pass
    payload: dict[str, Any] = {
        'schema_version': _SCHEMA_VERSION,
        'manifest': manifest,
        'assembly': assembly,
        'warnings': tuple(warnings),
    }
    try:
        blob = _strip_and_pickle_assembly(payload, assembly)
    except (pickle.PicklingError, TypeError, AttributeError):
        return False
    signed = _ENVELOPE_MAGIC + hmac.new(hmac_key, blob, hashlib.sha256).digest() + blob
    cache_dir = assembly_disk_cache_dir()
    tmp_path = cache_dir / f'{cache_key}.{os.getpid()}.{uuid.uuid4().hex}.tmp'
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp_path.write_bytes(signed)
        os.replace(tmp_path, cache_dir / f'{cache_key}.kfasm')
        return True
    except OSError:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        return False


__all__ = [
    'ASSEMBLY_CACHE_DIR_ENV',
    'ASSEMBLY_CACHE_DISABLE_ENV',
    'assembly_disk_cache_dir',
    'assembly_disk_cache_enabled',
    'clear_assembly_cache_key_memo',
    'compute_assembly_cache_key',
    'load_assembly_snapshot',
    'save_assembly_snapshot',
]
