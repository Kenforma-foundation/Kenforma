"""
kenforma.ui.product_commands.cmd_36_pipe_flange
===============================================
Ctrl+K Pipe Flange… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not build a Part. The trigger imports the form on activation.
"""

from kenforma.ui.primary_chrome import CommandSpec
from kenforma.ui.product_command_loader import ProductCommand
from kenforma.ui.product_pipe_flange import (
    PIPE_FLANGE_KEYWORDS,
    KEY_PIPE_FLANGE,
    TITLE_PIPE_FLANGE,
    bind_pipe_flange,
    pipe_flange_command_enabled,
    pipe_flange_disabled_reason,
)


PRODUCT_COMMANDS = (
    ProductCommand(
        rank=10,
        spec=CommandSpec(
            KEY_PIPE_FLANGE,
            TITLE_PIPE_FLANGE,
            PIPE_FLANGE_KEYWORDS,
            '',
            'Features',
            contexts=frozenset(('part',)),
            enabled=pipe_flange_command_enabled,
        ),
        bind=bind_pipe_flange,
        disabled_reason=pipe_flange_disabled_reason,
    ),
)
