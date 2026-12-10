"""
kenforma.ui.product_commands.cmd_38_curvature_analysis
======================================================
Ctrl+K Curvature Analysis / Gaussian Curvature Analysis —
feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, and do not call
``analyze_curvature``. The trigger imports the panel on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_curvature_analysis import (
    CURVATURE_CONTEXTS,
    CURVATURE_GROUP,
    CURVATURE_KEYWORDS,
    GAUSSIAN_KEYWORDS,
    KEY_CURVATURE_ANALYSIS,
    KEY_GAUSSIAN_CURVATURE,
    TITLE_CURVATURE_ANALYSIS,
    TITLE_GAUSSIAN_CURVATURE,
    bind_curvature_analysis,
    bind_gaussian_curvature_analysis,
    curvature_command_enabled,
    curvature_disabled_reason,
)


_PRODUCT_COMMANDS = None


def __getattr__(name):
    global _PRODUCT_COMMANDS
    if name != 'PRODUCT_COMMANDS':
        raise AttributeError(
            f'module {__name__!r} has no attribute {name!r}')
    if _PRODUCT_COMMANDS is None:
        from kenforma.ui.primary_chrome import CommandSpec
        from kenforma.ui.product_command_loader import ProductCommand
        _PRODUCT_COMMANDS = (
            ProductCommand(
                rank=10,
                spec=CommandSpec(
                    KEY_CURVATURE_ANALYSIS,
                    TITLE_CURVATURE_ANALYSIS,
                    CURVATURE_KEYWORDS,
                    '',
                    CURVATURE_GROUP,
                    contexts=CURVATURE_CONTEXTS,
                    enabled=curvature_command_enabled,
                ),
                bind=bind_curvature_analysis,
                disabled_reason=curvature_disabled_reason,
            ),
            ProductCommand(
                rank=20,
                spec=CommandSpec(
                    KEY_GAUSSIAN_CURVATURE,
                    TITLE_GAUSSIAN_CURVATURE,
                    GAUSSIAN_KEYWORDS,
                    '',
                    CURVATURE_GROUP,
                    contexts=CURVATURE_CONTEXTS,
                    enabled=curvature_command_enabled,
                ),
                bind=bind_gaussian_curvature_analysis,
                disabled_reason=curvature_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
