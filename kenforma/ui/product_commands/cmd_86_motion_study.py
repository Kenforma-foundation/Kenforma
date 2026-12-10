"""
kenforma.ui.product_commands.cmd_86_motion_study
================================================
Ctrl+K Motion Study… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not sample a study. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_motion_study import (
    KEY_MOTION_STUDY,
    MOTION_STUDY_KEYWORDS,
    TITLE_MOTION_STUDY,
    bind_motion_study,
    motion_study_command_enabled,
    motion_study_disabled_reason,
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
                    KEY_MOTION_STUDY,
                    TITLE_MOTION_STUDY,
                    MOTION_STUDY_KEYWORDS,
                    '',
                    'Assembly',
                    contexts=frozenset(('assembly',)),
                    enabled=motion_study_command_enabled,
                ),
                bind=bind_motion_study,
                disabled_reason=motion_study_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
