"""A live font step down from a scrolled 26 px open grows the dialog.

#4249 UI FU-1: the grow branch of ``_settle_wrapped_rows`` (rows need
more than the dialog's height but still fit on screen) ran in no test.
It is reached on the shipped DejaVu-only / DPI 144 / 533 x 533 cell: a
fresh 26 px open wraps and scrolls; a live step to 14 pt then unwraps
to rows that fit on screen but not in the collapsed height, so the
settle must grow the dialog to the rows' real height.

Relaunched per cell like tests/test_ui_l39_sae_port_fresh_rows.py; no
display marker.
"""

from __future__ import annotations

import os

import pytest

from .test_ui_l39_sae_port import (  # noqa: F401
    HOST,
    _chrome,
    _open_dialog,
    _patch_available,
    _process_dpi,
    _require_api,
    _run,
    _settle,
    _teardown,
    qapp,
    window,
)
from .test_ui_l39_sae_port_fresh_rows import (
    CHILD,
    _check_cell,
    _dejavu,
    _relaunch,
)


def test_a_live_step_down_from_a_scrolled_26px_open_grows_to_the_rows(
        window, qapp, monkeypatch, request):
    if not os.environ.get(CHILD):
        _relaunch(request.node.nodeid, 144, True)
        return
    assert _process_dpi() == 144
    assert _dejavu()
    _require_api()
    _patch_available(monkeypatch)
    _chrome(qapp, '26px')
    dialog = _open_dialog(window, qapp, part=_run(HOST))
    try:
        _settle(qapp, 8)
        _chrome(qapp, '14pt')
        _settle(qapp, 8)
        assert getattr(dialog, '_body_scroll', None) is None
        _cap_w, cap_h = dialog._available_client_size()
        rows = dialog._form_rows_height(int(dialog.width()))
        assert rows <= cap_h, (rows, cap_h)
        assert dialog.height() >= rows, (
            f'14 pt after a 26 px open: dialog {dialog.height()} px, '
            f'rows need {rows}')
        _check_cell(dialog, 'live 26px -> 14pt / dejavu / DPI 144', True)
    finally:
        _teardown(dialog)
