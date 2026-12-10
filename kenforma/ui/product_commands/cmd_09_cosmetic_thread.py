"""
kenforma.ui.product_commands.cmd_09_cosmetic_thread
===================================================
Ctrl+K Cosmetic Thread… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not tag a Part. The trigger imports the form on activation.
"""

from kenforma.ui.primary_chrome import CommandSpec
from kenforma.ui.product_command_loader import ProductCommand
from kenforma.ui.product_cosmetic_thread import (
    COSMETIC_THREAD_KEYWORDS,
    KEY_COSMETIC_THREAD,
    TITLE_COSMETIC_THREAD,
    bind_cosmetic_thread,
    cosmetic_thread_command_enabled,
    cosmetic_thread_disabled_reason,
)


PRODUCT_COMMANDS = (
    ProductCommand(
        rank=10,
        spec=CommandSpec(
            KEY_COSMETIC_THREAD,
            TITLE_COSMETIC_THREAD,
            COSMETIC_THREAD_KEYWORDS,
            '',
            'Features',
            contexts=frozenset(('part',)),
            enabled=cosmetic_thread_command_enabled,
        ),
        bind=bind_cosmetic_thread,
        disabled_reason=cosmetic_thread_disabled_reason,
    ),
)
