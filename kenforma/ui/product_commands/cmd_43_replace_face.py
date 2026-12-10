"""
kenforma.ui.product_commands.cmd_43_replace_face
================================================
Ctrl+K Replace Face… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not call Part.replace_face. The trigger imports the form on
activation.
"""

from kenforma.ui.primary_chrome import CommandSpec
from kenforma.ui.product_command_loader import ProductCommand
from kenforma.ui.product_replace_face import (
    KEY_REPLACE_FACE,
    REPLACE_FACE_KEYWORDS,
    TITLE_REPLACE_FACE,
    bind_replace_face,
    replace_face_command_enabled,
    replace_face_disabled_reason,
)


PRODUCT_COMMANDS = (
    ProductCommand(
        rank=10,
        spec=CommandSpec(
            KEY_REPLACE_FACE,
            TITLE_REPLACE_FACE,
            REPLACE_FACE_KEYWORDS,
            '',
            'Features',
            contexts=frozenset(('part',)),
            enabled=replace_face_command_enabled,
        ),
        bind=bind_replace_face,
        disabled_reason=replace_face_disabled_reason,
    ),
)
