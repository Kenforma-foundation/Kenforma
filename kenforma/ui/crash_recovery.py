"""
kenforma.ui.crash_recovery
==========================
Where an untitled document's crash-recovery file goes.

The designs folder (``~/kenforma-designs``, or whatever File → Set
Projects Directory points at) is where a document lands when the user
saves it. It is not a scratch directory. Writing an empty
``unsaved_YYYYMMDD_HHMMSS.kenforma`` there on startup, File → New, and
File → Close left one file behind per action — 13,524 of them on one
laptop, every one zero bytes (Andrew, 2026-09-25).

Recovery, when there is text worth keeping — including a blank Part
that already has source — goes to the platform cache (local app-data
on Windows). The window deletes that file on save, on File → New, and
on a clean close. Nothing here scans the designs folder, so files
already on disk stay where they are.
"""

from __future__ import annotations

from pathlib import Path
from typing import Mapping


def recovery_directory(
    *,
    home: Path,
    platform: str,
    environ: Mapping[str, str],
) -> Path:
    """Cache directory for untitled-document recovery.

    Not the designs folder.

    * macOS: ``~/Library/Caches/Kenforma/recovery``
    * Windows: ``%LOCALAPPDATA%/Kenforma/Kenforma/recovery``
      (local app-data; ``~/AppData/Local/...`` when the variable is unset)
    * Linux and other Unix: ``$XDG_CACHE_HOME/kenforma/recovery``
      or ``~/.cache/kenforma/recovery``
    """
    if platform == 'darwin':
        return home / 'Library' / 'Caches' / 'Kenforma' / 'recovery'
    if platform == 'win32':
        local = environ.get('LOCALAPPDATA')
        base = Path(local) if local else home / 'AppData' / 'Local'
        return base / 'Kenforma' / 'Kenforma' / 'recovery'
    xdg = environ.get('XDG_CACHE_HOME')
    base = Path(xdg) if xdg else home / '.cache'
    return base / 'kenforma' / 'recovery'
