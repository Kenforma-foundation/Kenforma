"""
kenforma.ui.product_commands.cmd_32_stl_export
==============================================
Ctrl+K Export STL… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, and do not call
``export_stl``. The trigger imports the dialog on activation.
"""

from kenforma.ui.primary_chrome import CommandSpec
from kenforma.ui.product_command_loader import ProductCommand
from kenforma.ui.product_stl_export import (
    KEY_EXPORT_STL,
    STL_CONTEXTS,
    STL_GROUP,
    STL_KEYWORDS,
    TITLE_EXPORT_STL,
    bind_stl_export,
    stl_command_enabled,
    stl_disabled_reason,
)


PRODUCT_COMMANDS = (
    ProductCommand(
        rank=10,
        spec=CommandSpec(
            KEY_EXPORT_STL,
            TITLE_EXPORT_STL,
            STL_KEYWORDS,
            '',
            STL_GROUP,
            contexts=STL_CONTEXTS,
            enabled=stl_command_enabled,
        ),
        bind=bind_stl_export,
        disabled_reason=stl_disabled_reason,
    ),
)
