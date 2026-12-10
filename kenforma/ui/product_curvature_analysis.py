"""
kenforma.ui.product_curvature_analysis
======================================
Ctrl+K Curvature Analysis / Gaussian Curvature Analysis — opens
View ▸ Draft Analysis in Curvature mode.

No Qt. Discovery and ``bind(window)`` import no panel, construct no
widgets, touch no settings or documents, and do not call
``analyze_curvature``. The trigger sets Curvature mode on activation.
The Curvature Analysis row sets kind ``mean``; the Gaussian row
sets kind ``gaussian`` before that open path.
The commands are read-only: they never write source, never mark the
document dirty, and add no new analysis.
"""

from __future__ import annotations


KEY_CURVATURE_ANALYSIS = 'curvature_analysis'
TITLE_CURVATURE_ANALYSIS = 'Curvature Analysis'
KEY_GAUSSIAN_CURVATURE = 'gaussian_curvature_analysis'
TITLE_GAUSSIAN_CURVATURE = 'Gaussian Curvature Analysis'
CURVATURE_GROUP = 'View'
CURVATURE_CONTEXTS = frozenset(('part',))
CURVATURE_KEYWORDS = (
    'curvature', 'mean curvature', 'surface curvature',
    'analysis',
)
GAUSSIAN_KEYWORDS = ('gaussian', 'gaussian curvature', '|k|')
NEED_HOST = 'This window cannot show curvature analysis.'
ASSEMBLY_REFUSAL = 'Open a part document first.'
NEED_PART = 'Run the part first.'


def window_is_assembly(window) -> bool:
    result = getattr(window, '_mate_result', None)
    return getattr(result, 'assembly', None) is not None


def curvature_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NEED_HOST
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    if getattr(window, '_last_part', None) is None:
        return NEED_PART
    if getattr(window, '_draft_analysis_panel', None) is None:
        return NEED_HOST
    if getattr(window, '_draft_analysis_action', None) is None:
        return NEED_HOST
    return ''


def curvature_command_enabled(window) -> bool:
    return not curvature_disabled_reason(window)


def _show_refusal(window, reason: str) -> None:
    statusbar = getattr(window, '_statusbar', None)
    show_error = getattr(statusbar, 'show_error', None)
    if callable(show_error):
        show_error(reason)


def _open_curvature_panel(window) -> None:
    from kenforma.ui.draft_analysis_panel import MODE_CURVATURE
    panel = window._draft_analysis_panel
    panel.set_mode(MODE_CURVATURE, emit=False)
    if window._draft_analysis_action.isChecked():
        window._toggle_draft_analysis(True)
    else:
        window._draft_analysis_action.setChecked(True)


def _bind_curvature_kind(window, kind: str):
    """Zero-arg trigger: set ``kind``, then open Curvature mode."""

    def _run():
        reason = curvature_disabled_reason(window)
        if reason:
            _show_refusal(window, reason)
            return
        window._draft_analysis_panel.set_curvature_kind(kind, emit=False)
        _open_curvature_panel(window)

    return _run


def bind_curvature_analysis(window):
    """Zero-arg palette trigger. Opens Curvature with kind mean."""
    return _bind_curvature_kind(window, 'mean')


def bind_gaussian_curvature_analysis(window):
    """Zero-arg palette trigger. Opens Curvature with kind Gaussian."""
    return _bind_curvature_kind(window, 'gaussian')


__all__ = (
    'ASSEMBLY_REFUSAL',
    'CURVATURE_CONTEXTS',
    'CURVATURE_GROUP',
    'CURVATURE_KEYWORDS',
    'GAUSSIAN_KEYWORDS',
    'KEY_CURVATURE_ANALYSIS',
    'KEY_GAUSSIAN_CURVATURE',
    'NEED_HOST',
    'NEED_PART',
    'TITLE_CURVATURE_ANALYSIS',
    'TITLE_GAUSSIAN_CURVATURE',
    'bind_curvature_analysis',
    'bind_gaussian_curvature_analysis',
    'curvature_command_enabled',
    'curvature_disabled_reason',
    'window_is_assembly',
)
