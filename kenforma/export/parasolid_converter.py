"""
kenforma.export.parasolid_converter
===================================
Optional user-installed Parasolid (``.x_t`` / ``.x_b``) converter,
run as a subprocess.

The converter is not bundled, linked, or downloaded. Detection is
``KENFORMA_PARASOLID_CONVERTER`` (a path override), then ``xt2step``
on ``PATH``. The CLI contract is three arguments:

    <converter> <src> <dest.step>

Andrew approved a public ``import_parasolid`` on 2026-11-01 and
chose the Open CASCADE Parasolid Import SDK plus a thin
``xt2step`` wrapper (2026-11-01 8:35 AM CT). See
``docs/parasolid-spike.md``. This module never opens a socket.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

FEATURE_LABEL = 'Import Parasolid'

PATH_CONVERTER = 'xt2step'

_USER_PATH: str | None = None
_USER_PATH_ENV = 'KENFORMA_PARASOLID_CONVERTER'
CONVERTER_TIMEOUT_S = 60.0

STEP_HEADER = 'ISO-10303-21'
_STEP_HEADER_PREFIX = 256

CODE_CONVERTER_MISSING = 'converter_missing'
CODE_CONVERTER_FAILED = 'converter_failed'
CODE_TIMEOUT = 'timeout'
CODE_BAD_OUTPUT = 'bad_output'
CODE_SRC_MISSING = 'src_missing'

NO_CONVERTER_MESSAGE = (
    "Parasolid import needs an external x_t-to-STEP converter, "
    "which wasn't found on PATH. "
    f'Install a converter as {PATH_CONVERTER}, or set '
    f'{_USER_PATH_ENV} to the executable. '
    'Kenforma does not bundle a Parasolid converter.'
)


class ParasolidConverterError(RuntimeError):
    """The converter was missing, refused, or produced no STEP file."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


def set_user_converter_path(path: str | os.PathLike | None) -> None:
    """Remember a user-supplied converter path. ``None`` clears it."""
    global _USER_PATH
    _USER_PATH = None if path is None else str(path)


def user_converter_path() -> str:
    if _USER_PATH:
        return _USER_PATH
    return os.environ.get(_USER_PATH_ENV, '')


def _which(name: str) -> str | None:
    return shutil.which(name)


def _user_executable() -> str | None:
    user = user_converter_path()
    if not user:
        return None
    path = Path(user)
    if path.is_file() and os.access(path, os.X_OK):
        return str(path)
    return _which(user)


def detect_converter() -> str | None:
    """Env / remembered path first, then ``xt2step`` on PATH."""
    user = _user_executable()
    if user is not None:
        return user
    return _which(PATH_CONVERTER)


def converter_available() -> bool:
    return detect_converter() is not None


def missing_converter_message() -> str:
    return NO_CONVERTER_MESSAGE


def converter_argv(cli: str, src: Path, dest: Path) -> list[str]:
    """Three-argument contract: ``<converter> <src> <dest>``."""
    return [cli, str(src), str(dest)]


def _run(argv: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            argv,
            check=False,
            cwd=None if cwd is None else str(cwd),
            capture_output=True,
            text=True,
            timeout=CONVERTER_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired as exc:
        raise ParasolidConverterError(
            f'converter timed out after {CONVERTER_TIMEOUT_S:.0f}s: '
            f'{" ".join(argv[:2])}',
            CODE_TIMEOUT,
        ) from exc


def _converter_failed(result: subprocess.CompletedProcess,
                      cli: str) -> ParasolidConverterError:
    text = (result.stderr or result.stdout or '').strip()
    if text:
        detail = text
    else:
        detail = f'exit {result.returncode} ({cli})'
    return ParasolidConverterError(
        f'{PATH_CONVERTER} failed: {detail}', CODE_CONVERTER_FAILED)


def _is_nonempty_step(path: Path) -> bool:
    """True when ``path`` is a non-empty ISO-10303-21 exchange file."""
    if not path.is_file():
        return False
    try:
        size = path.stat().st_size
    except OSError:
        return False
    if size <= 0:
        return False
    try:
        with path.open('rb') as handle:
            raw = handle.read(_STEP_HEADER_PREFIX)
    except OSError:
        return False
    text = raw.decode('ascii', errors='replace').lstrip()
    return text.startswith(STEP_HEADER)


def _unlink_quiet(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def convert_parasolid_to_step(
        src: 'str | Path', dest: 'str | Path') -> Path:
    """Convert a Parasolid file to STEP via the user-installed CLI.

    Raises :class:`ParasolidConverterError` when no converter is
    present, the process times out, ``src`` is missing, or ``dest``
    is not a non-empty ISO-10303-21 file. Never downloads a tool.
    """
    src = Path(src)
    dest = Path(dest)
    if not src.is_file():
        raise ParasolidConverterError(
            f'Parasolid file not found: {src}', CODE_SRC_MISSING)
    cli = detect_converter()
    if cli is None:
        raise ParasolidConverterError(
            missing_converter_message(), CODE_CONVERTER_MISSING)
    dest.parent.mkdir(parents=True, exist_ok=True)
    result = _run(converter_argv(cli, src, dest))
    if result.returncode != 0:
        raise _converter_failed(result, cli)
    if not _is_nonempty_step(dest):
        _unlink_quiet(dest)
        raise ParasolidConverterError(
            f'converter wrote no STEP file: {dest}', CODE_BAD_OUTPUT)
    return dest


def import_parasolid(part, path, name: str | None = None):
    """Bring a Parasolid file into ``part`` via temporary STEP.

    Public entry (Andrew, 2026-11-01). Converts ``path`` to a
    temporary STEP file, then runs the existing ``Part.import_step``
    only after the dest header is ``ISO-10303-21``. The converted
    STEP is left next to that import so a later evaluate can
    re-read it. A failure deletes the temporary directory.

    Parameters
    ----------
    part : kenforma.part.Part
        The part that will own the import feature.
    path : path-like
        The ``.x_t`` / ``.x_b`` file. Not a dimensional argument.
    name : str, optional
        Feature name forwarded to ``import_step``.
    """
    src = Path(path)
    if not src.is_file():
        raise ParasolidConverterError(
            f'Parasolid file not found: {src}', CODE_SRC_MISSING)
    if detect_converter() is None:
        raise ParasolidConverterError(
            missing_converter_message(), CODE_CONVERTER_MISSING)
    tmp = Path(tempfile.mkdtemp(prefix='kenforma-parasolid-'))
    dest = tmp / f'{src.stem}.step'
    try:
        convert_parasolid_to_step(src, dest)
        return part.import_step(dest, name=name)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
