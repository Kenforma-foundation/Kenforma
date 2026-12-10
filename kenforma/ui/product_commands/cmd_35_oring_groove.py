"""
kenforma.ui.product_commands.cmd_35_oring_groove
================================================
Ctrl+K O-Ring Groove… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not cut a Part. The trigger imports the form on activation.
"""

from kenforma.ui.primary_chrome import CommandSpec
from kenforma.ui.product_command_loader import ProductCommand
from kenforma.ui.product_oring_groove import (
    KEY_ORING_GROOVE,
    ORING_GROOVE_KEYWORDS,
    TITLE_ORING_GROOVE,
    bind_oring_groove,
    oring_groove_command_enabled,
    oring_groove_disabled_reason,
)


PRODUCT_COMMANDS = (
    ProductCommand(
        rank=10,
        spec=CommandSpec(
            KEY_ORING_GROOVE,
            TITLE_ORING_GROOVE,
            ORING_GROOVE_KEYWORDS,
            '',
            'Features',
            contexts=frozenset(('part',)),
            enabled=oring_groove_command_enabled,
        ),
        bind=bind_oring_groove,
        disabled_reason=oring_groove_disabled_reason,
    ),
)
