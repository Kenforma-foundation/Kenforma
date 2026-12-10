"""
kenforma.ui.product_commands.cmd_14_derived_sketch
==================================================
Ctrl+K Derived Sketch… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not call ``Part.derived_sketch``. The trigger imports the form
on activation.
"""

from kenforma.ui.primary_chrome import CommandSpec
from kenforma.ui.product_command_loader import ProductCommand
from kenforma.ui.product_derived_sketch import (
    DERIVED_SKETCH_KEYWORDS,
    KEY_DERIVED_SKETCH,
    TITLE_DERIVED_SKETCH,
    bind_derived_sketch,
    derived_sketch_command_enabled,
    derived_sketch_disabled_reason,
)


PRODUCT_COMMANDS = (
    ProductCommand(
        rank=10,
        spec=CommandSpec(
            KEY_DERIVED_SKETCH,
            TITLE_DERIVED_SKETCH,
            DERIVED_SKETCH_KEYWORDS,
            '',
            'Features',
            contexts=frozenset(('part',)),
            enabled=derived_sketch_command_enabled,
        ),
        bind=bind_derived_sketch,
        disabled_reason=derived_sketch_disabled_reason,
    ),
)
