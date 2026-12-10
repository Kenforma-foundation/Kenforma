# SPDX-License-Identifier: AGPL-3.0-only
"""Model-driven P&ID emitter: whole-system source, detail sheets, overview, set PDF.

Every SVG this package writes carries the attribute vocabulary in
:mod:`kenforma.pid.emit.p0`, so the layout checks and the label placer read
owners, lines and flags from the drawing instead of guessing them.

Owner: KP-2. Frozen interface: see docs/pid-multisheet-interfaces.md.
"""

from __future__ import annotations

from kenforma.pid.emit.overview import emit_overview
from kenforma.pid.emit.pdf import write_set_pdf
from kenforma.pid.emit.sheet import emit_sheet, sheet_filename
from kenforma.pid.emit.source import emit_source
from kenforma.pid.emit.types import EmitStyle, SourceDrawing

__all__ = [
    'EmitStyle',
    'SourceDrawing',
    'emit_overview',
    'emit_sheet',
    'emit_source',
    'sheet_filename',
    'write_set_pdf',
]
