"""l39_307 e2e: Ctrl+K on a sketch a cut or join already consumes.

Real dialog, real preview, real verify (no stubs): OK writes exactly
once, and the edited script runs.
"""
from __future__ import annotations

import pytest

pytest.importorskip('OCC.Core')

from .test_ui_l39_linked_curves import (  # noqa: E402,F401
    USED, _count_writes, _open, _require_api, _run_part, _settle,
    _sit_used, _teardown, window,
)

# USED less its own XZ cut sketch: one sketch on XZ, the one we sit.
BASE = USED.split('@part.sketch(part.XZ_plane)')[0]

CONSUMERS = {
    'cut': "part.cut_extrude(link_profile, depth=5.0 * mm, name='Cut2')",
    'join': "part.extrude(link_profile, depth=5.0 * mm, name='Rib')",
}

KINDS = {
    # kind -> (face picked in 3D, call the OK must write)
    'intersection_curve': ('Pad.top', "sk.intersection_curve('Pad')"),
    'silhouette': ('Boss.top', "sk.silhouette('Boss')"),
}


def _source(consumer: str) -> str:
    return (BASE + '\n@part.sketch(part.XZ_plane)\n'
            'def link_profile(sk):\n'
            '    sk.polyline([(60.0 * mm, z), (70.0 * mm, z), '
            '(70.0 * mm, 5.0 * mm), (60.0 * mm, 5.0 * mm)], name=\'own\')\n'
            '    return sk\n\n' + consumer + '\n')


@pytest.fixture(autouse=True)
def _no_disk_cache(monkeypatch):
    monkeypatch.setenv('KENFORMA_NO_CACHE', '1')


@pytest.mark.parametrize('consumer', sorted(CONSUMERS))
@pytest.mark.parametrize('kind', sorted(KINDS))
def test_ok_on_a_consumed_sketch_writes_once_and_runs(
        window, qapp, kind, consumer):
    _require_api()
    source = _source(CONSUMERS[consumer])
    _sit_used(window, qapp, source=source, name='link_profile')
    face, call = KINDS[kind]
    window.selection.replace(None, face)
    before = window._editor.text()
    writes = _count_writes(window)
    dialog = _open(window, qapp, kind)
    try:
        assert dialog._ok.isEnabled(), dialog._note.text()
        dialog._ok.click()
        _settle(qapp, 6)
        note = dialog._note.text()
    finally:
        _teardown(dialog)
    after = window._editor.text()
    assert len(writes) == 1, note
    assert after != before
    assert after.count(call) == 1
    _run_part(after)
