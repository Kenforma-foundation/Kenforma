"""
kenforma.ui.product_commands.cmd_27_freeze
==========================================
Ctrl+K Freeze Features… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not freeze or unfreeze a Part. The trigger imports the manager
on activation.
"""

from kenforma.ui.primary_chrome import CommandSpec
from kenforma.ui.product_command_loader import ProductCommand
from kenforma.ui.product_freeze import (
    FREEZE_KEYWORDS,
    KEY_FREEZE_FEATURES,
    TITLE_FREEZE_FEATURES,
    bind_freeze_features,
    freeze_command_enabled,
    freeze_disabled_reason,
)


PRODUCT_COMMANDS = (
    ProductCommand(
        rank=10,
        spec=CommandSpec(
            KEY_FREEZE_FEATURES,
            TITLE_FREEZE_FEATURES,
            FREEZE_KEYWORDS,
            '',
            'Features',
            contexts=frozenset(('part',)),
            enabled=freeze_command_enabled,
        ),
        bind=bind_freeze_features,
        disabled_reason=freeze_disabled_reason,
    ),
)
