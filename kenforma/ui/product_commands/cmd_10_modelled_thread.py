"""
kenforma.ui.product_commands.cmd_10_modelled_thread
===================================================
Ctrl+K Modelled Thread… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not call ``Part.thread``. The trigger imports the dialog on
activation.
"""

from kenforma.ui.primary_chrome import CommandSpec
from kenforma.ui.product_command_loader import ProductCommand
from kenforma.ui.product_modelled_thread import (
    KEY_MODELLED_THREAD,
    MODELLED_THREAD_KEYWORDS,
    TITLE_MODELLED_THREAD,
    bind_modelled_thread,
    modelled_thread_command_enabled,
    modelled_thread_disabled_reason,
)


PRODUCT_COMMANDS = (
    ProductCommand(
        rank=10,
        spec=CommandSpec(
            KEY_MODELLED_THREAD,
            TITLE_MODELLED_THREAD,
            MODELLED_THREAD_KEYWORDS,
            '',
            'Features',
            contexts=frozenset(('part',)),
            enabled=modelled_thread_command_enabled,
        ),
        bind=bind_modelled_thread,
        disabled_reason=modelled_thread_disabled_reason,
    ),
)
