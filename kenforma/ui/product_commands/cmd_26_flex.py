"""
kenforma.ui.product_commands.cmd_26_flex
========================================
Ctrl+K Flex… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not call Part.flex. The trigger imports the dialog on activation.
"""

from kenforma.ui.primary_chrome import CommandSpec
from kenforma.ui.product_command_loader import ProductCommand
from kenforma.ui.product_flex import (
    FLEX_KEYWORDS,
    KEY_FLEX,
    TITLE_FLEX,
    bind_flex,
    flex_command_enabled,
    flex_disabled_reason,
)


PRODUCT_COMMANDS = (
    ProductCommand(
        rank=10,
        spec=CommandSpec(
            KEY_FLEX,
            TITLE_FLEX,
            FLEX_KEYWORDS,
            '',
            'Features',
            contexts=frozenset(('part',)),
            enabled=flex_command_enabled,
        ),
        bind=bind_flex,
        disabled_reason=flex_disabled_reason,
    ),
)
