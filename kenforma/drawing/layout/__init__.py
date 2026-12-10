"""
kenforma.drawing.layout
=======================
Layout primitives that backends share: title block templating,
view placement helpers (D3+), leader-line routing (D3+).
"""

from kenforma.drawing.layout.title_block import (
    render,
    load_template,
    slots_for_drawing,
)
from kenforma.drawing.layout.auto import (
    standard_layout,
    LayoutError,
    SUPPORTED_LAYOUTS,
)

__all__ = [
    'render',
    'load_template',
    'slots_for_drawing',
    'standard_layout',
    'LayoutError',
    'SUPPORTED_LAYOUTS',
]
