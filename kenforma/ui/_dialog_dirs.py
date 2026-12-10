"""
kenforma.ui._dialog_dirs
========================
Where file dialogs should open. Pure functions, no Qt — same rationale
as ``_assembly_data.py``, so the rules are testable headlessly.

Two dialogs, two memories
-------------------------
Open and Save track ``lastOpenDir``: the folder your ``.kenforma`` and
``.kendraw`` sources live in. Export tracks ``lastExportDir``
separately, because STEP output rarely belongs beside the source that
produced it — sending an export to the same folder as your parts is
usually wrong, and having the export dialog reset the *document*
memory is worse.

Both settle to the same first-run answer, so a fresh install opens the
export dialog somewhere sensible rather than at the process's working
directory, which is what it did before.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Union

PathLike = Union[str, Path, None]


def is_usable_dir(candidate: PathLike) -> bool:
    """True if ``candidate`` names a directory that exists right now.

    A remembered directory can vanish between sessions — an unplugged
    drive, a deleted project folder — so every stored value is checked
    before it is used rather than trusted.
    """
    if not candidate:
        return False
    try:
        return Path(candidate).is_dir()
    except (OSError, ValueError):
        # Malformed paths (embedded NULs, over-long names) raise rather
        # than returning False on some platforms.
        return False


def document_start_dir(
    *,
    current_file: PathLike = None,
    stored:       PathLike = None,
    projects_dir: PathLike = None,
) -> str:
    """Start directory for the Open and Save dialogs.

    Priority:
      1. the folder of the file currently open, if there is one;
      2. the folder last used in an Open/Save dialog, if it still exists;
      3. the projects directory.

    Returns ``''`` only when every candidate is unusable, which leaves
    Qt at its own default rather than pointing the user somewhere wrong.
    """
    if current_file:
        try:
            return str(Path(current_file).parent)
        except (OSError, ValueError):
            pass
    if is_usable_dir(stored):
        return str(stored)
    if projects_dir:
        return str(projects_dir)
    return ''


def export_start_dir(
    *,
    stored_export: PathLike = None,
    document_dir:  PathLike = None,
) -> str:
    """Start directory for the STEP export dialog.

    The remembered export folder wins whenever it still exists. Before
    there is one — a first export — fall back to wherever the document
    dialogs would have opened, so the dialog starts near the user's work
    instead of at the process's working directory.
    """
    if is_usable_dir(stored_export):
        return str(stored_export)
    return str(document_dir) if document_dir else ''


def dir_to_remember(path: PathLike) -> Optional[str]:
    """The directory to store for ``path``, or None if it cannot be read.

    Returns the resolved parent folder of a *file* path. None means
    "do not touch the stored value" — resolving can fail on broken
    symlinks and odd filesystems, and that is never worth failing a save
    or an export over.
    """
    if not path:
        return None
    try:
        return str(Path(path).parent.resolve())
    except (OSError, ValueError):
        return None
