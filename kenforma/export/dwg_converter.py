"""
kenforma.export.dwg_converter
=============================
Optional user-installed DWG converter, run as a subprocess.

LibreDWG CLI (``dxf2dwg`` / ``dwg2dxf``) is the only converter.
There is no ODA File Converter fallback. The CLI is not bundled,
linked, or downloaded. Detection is ``PATH``, then
``KENFORMA_DWG_CONVERTER`` as a path override for that LibreDWG
executable.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

FEATURE_LABEL = 'Export DWG'

LIBREDWG_EXPORT = 'dxf2dwg'
LIBREDWG_IMPORT = 'dwg2dxf'

LIBREDWG_DOWNLOAD = 'https://www.gnu.org/software/libredwg/'

_USER_PATH: str | None = None
_USER_PATH_ENV = 'KENFORMA_DWG_CONVERTER'
CONVERTER_TIMEOUT_S = 60.0

NO_CONVERTER_MESSAGE = (
    "DWG export needs LibreDWG's dxf2dwg, which wasn't found on PATH. "
    f'Install LibreDWG ({LIBREDWG_DOWNLOAD}), or set '
    f'{_USER_PATH_ENV} to the dxf2dwg executable. '
    'To skip DWG, use Export DXF (R2013).'
)

UNKNOWN_CONVERTER_MESSAGE = (
    '{path} is not LibreDWG dxf2dwg'
)


class DwgConverterError(RuntimeError):
    """The converter was missing, refused, or produced no file."""


def set_user_converter_path(path: str | os.PathLike | None) -> None:
    """Remember a user-supplied LibreDWG executable path. ``None`` clears it."""
    global _USER_PATH
    _USER_PATH = None if path is None else str(path)


def user_converter_path() -> str:
    if _USER_PATH:
        return _USER_PATH
    return os.environ.get(_USER_PATH_ENV, '')


def _which(name: str) -> str | None:
    found = shutil.which(name)
    return found


def _user_executable() -> str | None:
    user = user_converter_path()
    if not user:
        return None
    path = Path(user)
    if path.is_file() and os.access(path, os.X_OK):
        return str(path)
    return None


def _basename(path: str) -> str:
    return Path(path).name.lower()


def detect_libredwg_export() -> str | None:
    found = _which(LIBREDWG_EXPORT)
    if found:
        return found
    user = _user_executable()
    if user and _basename(user) in (LIBREDWG_EXPORT.lower(),
                                    f'{LIBREDWG_EXPORT}.exe'.lower()):
        return user
    return None


def detect_libredwg_import() -> str | None:
    found = _which(LIBREDWG_IMPORT)
    if found:
        return found
    user = _user_executable()
    if user and _basename(user) in (LIBREDWG_IMPORT.lower(),
                                    f'{LIBREDWG_IMPORT}.exe'.lower()):
        return user
    return None


def converter_available(*, for_export: bool = True) -> bool:
    if for_export:
        return detect_libredwg_export() is not None
    return detect_libredwg_import() is not None


def _libredwg_basenames() -> set[str]:
    return {
        LIBREDWG_EXPORT.lower(), f'{LIBREDWG_EXPORT}.exe'.lower(),
        LIBREDWG_IMPORT.lower(), f'{LIBREDWG_IMPORT}.exe'.lower(),
    }


def unknown_converter_message(path: str) -> str:
    return UNKNOWN_CONVERTER_MESSAGE.format(path=path)


def missing_converter_message() -> str:
    user = _user_executable()
    if user is not None and _basename(user) not in _libredwg_basenames():
        return unknown_converter_message(user)
    return NO_CONVERTER_MESSAGE


def libredwg_argv(cli: str, src: Path, dest: Path) -> list[str]:
    """LibreDWG ``dxf2dwg`` / ``dwg2dxf``: ``-y -o <out> <in>``.

    Documented usage is unverified here — the CLI is not installed.
    """
    return [cli, '-y', '-o', str(dest), str(src)]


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
        raise DwgConverterError(
            f'converter timed out after {CONVERTER_TIMEOUT_S:.0f}s: '
            f'{" ".join(argv[:2])}'
        ) from exc


def _mtime(path: Path) -> float | None:
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def _converter_failed(name: str, result: subprocess.CompletedProcess,
                      cli: str) -> DwgConverterError:
    """Error for a non-zero converter. Empty stderr still names rc and path."""
    text = (result.stderr or result.stdout or '').strip()
    if text:
        detail = text
    else:
        detail = f'exit {result.returncode} ({cli})'
    return DwgConverterError(f'{name} failed: {detail}')


def _paths_under(paths, root: Path) -> list[Path]:
    """Keep only existing files that resolve under ``root``."""
    try:
        base = root.resolve()
    except OSError:
        return []
    kept = []
    for item in paths:
        path = Path(item)
        try:
            resolved = path.resolve()
        except OSError:
            continue
        if not resolved.is_file():
            continue
        try:
            resolved.relative_to(base)
        except ValueError:
            continue
        kept.append(path)
    return kept


def _unlink_written(paths) -> None:
    for path in paths:
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            pass


def _accept_output(path: Path, *, returncode: int, prior_mtime: float | None,
                   started: float) -> bool:
    """True when ``path`` is the converter's output, not a stale sibling.

    Accept a file that existed before the call only when the process
    succeeded, or when its mtime is newer than the call.
    """
    if not path.is_file():
        return False
    if returncode == 0:
        return True
    current = _mtime(path)
    if current is None:
        return False
    if prior_mtime is None:
        return current >= started
    return current > prior_mtime


def export_drawing_to_dwg(drawing, path, *, strict: bool = False) -> list[Path]:
    """Write ``drawing`` as vendor DWG via R2013 DXF plus LibreDWG.

    This is the U12 drawing-to-DWG route: Kenforma writes R2013 DXF,
    then runs the user-installed LibreDWG CLI (``dxf2dwg``). There is
    no ODA File Converter fallback. No file is written when
    ``dxf2dwg`` is not present. Never downloads a tool.

    ``Drawing.export(..., backend='dwg')`` still raises — that key is
    reserved for the refusal that names ``kf1dwg`` and this path.

    A two-sheet drawing writes ``name-sh1.dwg`` and ``name-sh2.dwg``
    next to ``path``. Returns every ``.dwg`` this call wrote, and
    stores the same list on ``drawing.last_export_paths``.
    """
    dest = Path(path)
    if dest.suffix.lower() != '.dwg':
        dest = dest.with_suffix('.dwg')
    if not converter_available(for_export=True):
        raise DwgConverterError(missing_converter_message())
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix='kenforma-dwg-export-'))
    written: list[Path] = []
    try:
        dxf = tmp / f'{dest.stem}.dxf'
        drawing.export(dxf, backend='dxf2013', strict=strict)
        produced = _paths_under(
            getattr(drawing, 'last_export_paths', None) or (), tmp)
        if not produced:
            produced = [dxf] if dxf.is_file() else sorted(tmp.glob('*.dxf'))
        if not produced:
            raise DwgConverterError(
                'R2013 DXF export wrote no file for the DWG converter.')
        multi = len(produced) > 1
        for index, src in enumerate(produced, start=1):
            src = Path(src)
            if multi:
                out = dest.parent / f'{src.stem}.dwg'
            else:
                out = dest
            try:
                written.append(export_dxf_to_dwg(src, out))
            except DwgConverterError as exc:
                _unlink_written(written)
                written = []
                raise DwgConverterError(
                    f'{src.stem} (sheet {index}): {exc}'
                ) from exc
        if hasattr(drawing, 'last_export_paths'):
            drawing.last_export_paths = tuple(written)
        return written
    except Exception:
        if hasattr(drawing, 'last_export_paths'):
            drawing.last_export_paths = ()
        raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def export_dxf_to_dwg(dxf_path: 'str | Path', dwg_path: 'str | Path') -> Path:
    """Convert a DXF file to DWG via user-installed LibreDWG ``dxf2dwg``.

    Raises :class:`DwgConverterError` when ``dxf2dwg`` is not present.
    Never downloads a tool. There is no ODA fallback.
    """
    dxf_path = Path(dxf_path)
    dwg_path = Path(dwg_path)
    cli = detect_libredwg_export()
    if cli is not None:
        sibling = dxf_path.with_suffix('.dwg')
        dest_prior = _mtime(dwg_path)
        sibling_prior = _mtime(sibling)
        started = time.time()
        result = _run(libredwg_argv(cli, dxf_path, dwg_path))
        if _accept_output(
                dwg_path, returncode=result.returncode,
                prior_mtime=dest_prior, started=started):
            return dwg_path
        if sibling != dwg_path and _accept_output(
                sibling, returncode=result.returncode,
                prior_mtime=sibling_prior, started=started):
            sibling.replace(dwg_path)
            return dwg_path
        raise _converter_failed(LIBREDWG_EXPORT, result, cli)
    user = _user_executable()
    if user is not None:
        raise DwgConverterError(unknown_converter_message(user))
    raise DwgConverterError(missing_converter_message())


def import_dwg_to_dxf(dwg_path: 'str | Path', dxf_path: 'str | Path') -> Path:
    """Convert a vendor DWG to DXF via user-installed LibreDWG ``dwg2dxf``."""
    dwg_path = Path(dwg_path)
    dxf_path = Path(dxf_path)
    cli = detect_libredwg_import()
    if cli is not None:
        sibling = dwg_path.with_suffix('.dxf')
        dest_prior = _mtime(dxf_path)
        sibling_prior = _mtime(sibling)
        started = time.time()
        result = _run(libredwg_argv(cli, dwg_path, dxf_path))
        if _accept_output(
                dxf_path, returncode=result.returncode,
                prior_mtime=dest_prior, started=started):
            return dxf_path
        if sibling != dxf_path and _accept_output(
                sibling, returncode=result.returncode,
                prior_mtime=sibling_prior, started=started):
            sibling.replace(dxf_path)
            return dxf_path
        raise _converter_failed(LIBREDWG_IMPORT, result, cli)
    user = _user_executable()
    if user is not None:
        raise DwgConverterError(unknown_converter_message(user))
    raise DwgConverterError(missing_converter_message())
