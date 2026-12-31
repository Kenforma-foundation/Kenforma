"""Optional OpenGL ``glGetProgramBinary`` / ``glProgramBinary`` disk cache.

Keyed on ``(sha256(vert + frag), GL_VENDOR, GL_RENDERER, GL_VERSION)`` with
SHA-256 integrity verification and graceful fallback whenever the driver
reports ``GL_NUM_PROGRAM_BINARY_FORMATS == 0`` (e.g. Mesa llvmpipe) or
``glProgramBinary`` fails link status.

Env controls:
- ``KENFORMA_SHADER_BINARY_CACHE=0`` disables caching.
- ``KENFORMA_SHADER_BINARY_CACHE_DIR`` overrides the cache directory (default
  ``${XDG_CACHE_HOME:-~/.cache}/kenforma/shader_bin``).

Zero eager OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import struct
from typing import Any, Optional
import uuid

SHADER_BINARY_CACHE_ENV = 'KENFORMA_SHADER_BINARY_CACHE'
SHADER_BINARY_CACHE_DIR_ENV = 'KENFORMA_SHADER_BINARY_CACHE_DIR'
_SCHEMA_VERSION = 1
_MAGIC = b'KFSB1\x00'
_GL_VENDOR = 0x1F00
_GL_RENDERER = 0x1F01
_GL_VERSION = 0x1F02
_GL_NUM_PROGRAM_BINARY_FORMATS = 0x87FE
_GL_PROGRAM_BINARY_LENGTH = 0x8741


def shader_binary_cache_enabled() -> bool:
    """True unless disabled via ``KENFORMA_SHADER_BINARY_CACHE=0/false/no/off``."""
    raw = os.environ.get(SHADER_BINARY_CACHE_ENV, '').strip().lower()
    return raw not in {'0', 'false', 'no', 'off'}


def shader_binary_cache_dir() -> Path:
    """Directory for on-disk compiled GL program binaries."""
    override = os.environ.get(SHADER_BINARY_CACHE_DIR_ENV, '').strip()
    if override:
        return Path(override)
    xdg = os.environ.get('XDG_CACHE_HOME', '').strip()
    return (Path(xdg) if xdg else (Path.home() / '.cache')) / 'kenforma' / 'shader_bin'


def shader_binary_key(
    vert_src: str, frag_src: str, vendor: str, renderer: str, version: str,
) -> str:
    """Deterministic SHA-256 key for a GLSL program + GL driver identity."""
    src_hash = hashlib.sha256((vert_src + '\0' + frag_src).encode('utf-8')).hexdigest()
    payload = json.dumps(
        {'v': _SCHEMA_VERSION, 'src': src_hash, 'vendor': vendor, 'renderer': renderer, 'version': version},
        separators=(',', ':'), sort_keys=True,
    ).encode('utf-8')
    return hashlib.sha256(payload).hexdigest()


def _gl_string(gl: Any, enum_val: int) -> str:
    fn = getattr(gl, 'glGetString', None)
    if not callable(fn):
        return ''
    try:
        raw = fn(enum_val)
    except Exception:
        return ''
    if isinstance(raw, (bytes, bytearray)):
        return raw.decode('utf-8', errors='replace')
    return str(raw or '')


def gl_driver_identity(gl: Any) -> tuple[str, str, str]:
    """Return ``(GL_VENDOR, GL_RENDERER, GL_VERSION)`` strings."""
    return (
        _gl_string(gl, getattr(gl, 'GL_VENDOR', _GL_VENDOR)),
        _gl_string(gl, getattr(gl, 'GL_RENDERER', _GL_RENDERER)),
        _gl_string(gl, getattr(gl, 'GL_VERSION', _GL_VERSION)),
    )


def gl_program_binary_supported(gl: Any) -> bool:
    """True when ``gl`` supports ``glProgramBinary`` with >= 1 binary format."""
    if not shader_binary_cache_enabled():
        return False
    if not (callable(getattr(gl, 'glProgramBinary', None))
            and callable(getattr(gl, 'glGetProgramBinary', None))):
        return False
    get_int = getattr(gl, 'glGetIntegerv', None)
    if not callable(get_int):
        return False
    try:
        n_fmt = get_int(getattr(gl, 'GL_NUM_PROGRAM_BINARY_FORMATS', _GL_NUM_PROGRAM_BINARY_FORMATS))
        if hasattr(n_fmt, '__len__'):
            n_fmt = n_fmt[0] if len(n_fmt) > 0 else 0
        return int(n_fmt) > 0
    except Exception:
        return False


def try_load_program_binary(gl: Any, program: int, vert_src: str, frag_src: str) -> bool:
    """Load a cached GL program binary into ``program``; return True iff linked cleanly."""
    if not gl_program_binary_supported(gl):
        return False
    vendor, renderer, version = gl_driver_identity(gl)
    key = shader_binary_key(vert_src, frag_src, vendor, renderer, version)
    path = shader_binary_cache_dir() / f'{key}.kfsb'
    if not path.is_file():
        return False
    try:
        raw = path.read_bytes()
    except OSError:
        return False
    hdr = len(_MAGIC) + 32 + 4
    if len(raw) <= hdr or not raw.startswith(_MAGIC):
        return False
    stored_sha = raw[len(_MAGIC):len(_MAGIC) + 32]
    fmt_and_bin = raw[len(_MAGIC) + 32:]
    if hashlib.sha256(fmt_and_bin).digest() != stored_sha:
        return False
    (binary_format,) = struct.unpack('<I', fmt_and_bin[:4])
    binary_bytes = fmt_and_bin[4:]
    try:
        gl.glProgramBinary(program, int(binary_format), binary_bytes, len(binary_bytes))
        link_ok = bool(gl.glGetProgramiv(program, getattr(gl, 'GL_LINK_STATUS', 0x8B82)))
        return link_ok
    except Exception:
        return False


def try_save_program_binary(gl: Any, program: int, vert_src: str, frag_src: str) -> bool:
    """Save a linked GL program binary to disk atomically; return True on success."""
    if not gl_program_binary_supported(gl):
        return False
    try:
        buf_len = int(gl.glGetProgramiv(program, getattr(gl, 'GL_PROGRAM_BINARY_LENGTH', _GL_PROGRAM_BINARY_LENGTH)))
        if buf_len <= 0:
            return False
        res = gl.glGetProgramBinary(program, buf_len)
        if not isinstance(res, tuple) or len(res) < 2:
            return False
        if len(res) == 3:
            _length, binary_format, binary_bytes = res
        else:
            binary_format, binary_bytes = res[0], res[1]
        if isinstance(binary_bytes, memoryview):
            binary_bytes = binary_bytes.tobytes()
        elif not isinstance(binary_bytes, (bytes, bytearray)):
            binary_bytes = bytes(binary_bytes)
        if not binary_bytes:
            return False
        vendor, renderer, version = gl_driver_identity(gl)
        key = shader_binary_key(vert_src, frag_src, vendor, renderer, version)
        fmt_and_bin = struct.pack('<I', int(binary_format)) + bytes(binary_bytes)
        digest = hashlib.sha256(fmt_and_bin).digest()
        cdir = shader_binary_cache_dir()
        cdir.mkdir(parents=True, exist_ok=True)
        tmp = cdir / f'{key}.{os.getpid()}.{uuid.uuid4().hex}.tmp'
        tmp.write_bytes(_MAGIC + digest + fmt_and_bin)
        os.replace(tmp, cdir / f'{key}.kfsb')
        return True
    except Exception:
        return False
