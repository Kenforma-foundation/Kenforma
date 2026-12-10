"""
kenforma.ui.product_commands.cmd_02_revolve
===========================================
Ctrl+K Revolved Boss/Base… and Revolved Cut… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, and import no OpenCASCADE.
The trigger imports the property form on activation.
"""

from kenforma.ui.primary_chrome import CommandSpec
from kenforma.ui.product_command_loader import ProductCommand
from kenforma.ui.product_revolve import (
    KEY_REVOLVE_BOSS,
    KEY_REVOLVE_CUT,
    REVOLVE_BOSS_KEYWORDS,
    REVOLVE_CUT_KEYWORDS,
    TITLE_REVOLVE_BOSS,
    TITLE_REVOLVE_CUT,
    bind_revolve_boss,
    bind_revolve_cut,
    revolve_command_enabled,
    revolve_disabled_reason,
)


PRODUCT_COMMANDS = (
    ProductCommand(
        rank=10,
        spec=CommandSpec(
            KEY_REVOLVE_BOSS,
            TITLE_REVOLVE_BOSS,
            REVOLVE_BOSS_KEYWORDS,
            '',
            'Features',
            contexts=frozenset(('part',)),
            enabled=revolve_command_enabled,
        ),
        bind=bind_revolve_boss,
        disabled_reason=revolve_disabled_reason,
    ),
    ProductCommand(
        rank=20,
        spec=CommandSpec(
            KEY_REVOLVE_CUT,
            TITLE_REVOLVE_CUT,
            REVOLVE_CUT_KEYWORDS,
            '',
            'Features',
            contexts=frozenset(('part',)),
            enabled=revolve_command_enabled,
        ),
        bind=bind_revolve_cut,
        disabled_reason=revolve_disabled_reason,
    ),
)
