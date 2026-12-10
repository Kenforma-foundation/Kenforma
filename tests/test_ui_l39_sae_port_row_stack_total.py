"""The SAE port collapse floor is the whole row stack, counted once.

#4289 UI FU-1: the per-row increment pin cannot see a constant
off-by-one in the spacing count (``spacing * (len(widgets) - 1)``).
Pin the absolute floor on the shipped dialog in every chrome cell: the
eight row hints, the button box, the root margins, and one root spacing
per row.

In-process cells like the row_stack pins in
tests/test_ui_l39_sae_port_fresh_rows.py; no display marker.
"""

from __future__ import annotations

import pytest

from .test_ui_l39_sae_port import (  # noqa: F401
    HOST,
    _chrome,
    _open_dialog,
    _patch_available,
    _require_api,
    _run,
    _settle,
    _teardown,
    qapp,
    window,
)

CELLS = ('13px', '14pt', '26px')


def _hint(widget) -> int:
    return max(int(widget.sizeHint().height()),
               int(widget.minimumHeight()),
               int(widget.fontMetrics().height()) + 6)


@pytest.mark.parametrize('cell', CELLS)
def test_row_stack_floor_is_the_whole_stack(window, qapp, monkeypatch, cell):
    _require_api()
    _patch_available(monkeypatch)
    _chrome(qapp, cell)
    dialog = _open_dialog(window, qapp, part=_run(HOST))
    try:
        _settle(qapp, 8)
        widgets = dialog._stack_widgets()
        assert len(widgets) == 8, cell
        root = dialog.layout()
        spacing = int(root.spacing())
        assert spacing > 0, f'{cell}: root spacing {spacing} hides the term'
        buttons = dialog._button_box()
        assert buttons is not None, cell
        margins = root.contentsMargins()
        want = (sum(_hint(w) for w in widgets)
                + max(int(buttons.sizeHint().height()), 32)
                + int(margins.top()) + int(margins.bottom())
                + spacing * len(widgets))
        assert dialog._row_stack_height() == want, cell
    finally:
        _teardown(dialog)
