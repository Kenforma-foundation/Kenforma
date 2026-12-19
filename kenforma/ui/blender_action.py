"""Reusable Qt toolbar/menu action helper for 'View in Blender'.

Designed to attach to any QMainWindow/QToolBar without modifying locked UI
monoliths. Imports PyQt6 lazily inside ``make_open_in_blender_action``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Optional

from kenforma.blender.launcher import BlenderNotFoundError, launch_blender


def make_open_in_blender_action(
    parent: Any,
    get_current_path: Callable[[], Optional[str | Path]],
    *,
    show_message: Optional[Callable[[str, str], None]] = None,
) -> Any:
    """Create a ``QAction`` that exports the active ``.kenforma`` file and opens Blender.

    Parameters
    ----------
    parent:
        Parent QObject / QWidget owning the action.
    get_current_path:
        Zero-arg callable returning the currently active ``.kenforma`` path (or ``None``).
    show_message:
        Optional ``(title, body)`` callback overriding ``QMessageBox.information``
        for headless tests or custom notifications.
    """
    from PyQt6.QtGui import QAction
    from PyQt6.QtWidgets import QMessageBox

    def _notify(title: str, body: str) -> None:
        if show_message is not None:
            show_message(title, body)
        else:
            QMessageBox.information(parent, title, body)

    action = QAction('View in Blender…', parent)
    action.setObjectName('actionViewInBlender')
    action.setToolTip(
        'Export active part/assembly to .kenforma_cache/<name>.glb and open in Blender with live sync'
    )

    def _on_triggered() -> None:
        current = get_current_path()
        if not current:
            _notify(
                'View in Blender',
                'Open or save a .kenforma file before launching Blender.',
            )
            return
        try:
            launch_blender(current, render=False, watch=True)
        except BlenderNotFoundError as exc:
            _notify(
                'Blender Not Found',
                f'{exc}\n\nDownload Blender 4.x/5.x from https://www.blender.org/download/ '
                'or set KENFORMA_BLENDER_BIN to your Blender executable.',
            )
        except Exception as exc:
            _notify('View in Blender Error', f'Failed to launch Blender:\n{exc}')

    action.triggered.connect(_on_triggered)
    return action
