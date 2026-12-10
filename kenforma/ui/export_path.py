"""
kenforma.ui.export_path
=======================
Qt-free helpers for Export ▸ STEP / IGES file names.

The native save dialog's overwrite prompt sees the name the user
typed. When we append ``.step`` / ``.igs`` after the dialog, that
prompt never saw the final name — so the caller must confirm on
the path this module returns.

A versioned stem (``housing.v2``) is not a CAD suffix. A name
typed for the other format (``a.step`` in the IGES dialog) is
replaced. A trailing dot (``housing.``) is stripped so the file
does not become ``housing..igs``.
"""

from __future__ import annotations

from pathlib import Path


_IGES_SUFFIXES = {'.igs', '.iges'}
_STEP_SUFFIXES = {'.step', '.stp'}
_CAD_SUFFIXES = _IGES_SUFFIXES | _STEP_SUFFIXES


def _canonical_suffix(suffix: str) -> str:
    token = str(suffix or '').strip()
    if token and not token.startswith('.'):
        token = f'.{token}'
    return token


def _suffix_family(suffix: str) -> set[str]:
    token = _canonical_suffix(suffix).lower()
    if token in _IGES_SUFFIXES:
        return set(_IGES_SUFFIXES)
    if token in _STEP_SUFFIXES:
        return set(_STEP_SUFFIXES)
    return {token} if token else set()


def with_export_suffix(path, suffix: str) -> Path:
    """Attach ``suffix`` unless ``path`` already has that family.

    ``suffix`` may be ``.igs`` or ``igs``. A trailing-dot name is
    treated as having no suffix. An unknown suffix such as
    ``.v2`` is kept and ``suffix`` is appended. A known suffix
    from the other family (``.step`` in the IGES dialog) is
    replaced.
    """
    out = Path(path)
    token = _canonical_suffix(suffix)
    if not token:
        return out

    name = out.name
    trimmed = name.rstrip('.')
    if trimmed != name:
        out = out.with_name(trimmed if trimmed else 'part')

    ext = out.suffix.lower()
    family = _suffix_family(token)
    if ext in family:
        return out
    if ext in _CAD_SUFFIXES:
        return out.with_suffix(token)
    if ext in ('', '.'):
        return out.with_suffix(token)
    return Path(str(out) + token)


def default_export_path(directory, name, suffix: str) -> Path:
    """``directory / <name><suffix>``. A blank name becomes ``part``."""
    stem = str(name or '').strip() or 'part'
    stem = stem.replace('/', '_').replace('\\', '_')
    token = _canonical_suffix(suffix)
    return Path(directory) / f'{stem}{token}'


def suffix_was_added(original, final) -> bool:
    """True when the path we will write is not the name the dialog saw."""
    return Path(original) != Path(final)


def export_written_message(path, size_bytes) -> str:
    """Success text that names the file actually written.

    The basename comes first so an ``a.step`` → ``a.igs`` rewrite
    is visible in the dialog.
    """
    out = Path(path)
    return f'Wrote {out.name}\n{out}\n{int(size_bytes):,} bytes'
