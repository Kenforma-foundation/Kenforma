"""A feature pick that drops only 3D instance picks repaints the chrome (#4262 UI FU-2).

``share_tree_pick`` runs the selection-chrome hooks when a tree pick
dropped a 3D face pick *or*, for a feature row, dropped box-selected
instance picks (``if dropped or instances:``). Every existing pin that
drops instances also drops a face, so the ``or instances`` half was
unpinned: with it gone, a feature pick after a multi-instance box
select would leave the stale multi-instance tint and toolbar in place.
These pins drop instances with no face pick.

No Qt: the window is a bare host and the hooks are recorders.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from kenforma.ui.tree_pick_selection import share_tree_pick

_HOOKS = ('_clear_highlight', '_push_multi_tint',
          '_refresh_selection_toolbar')


class _Picks:
    """``selection`` / ``instance_selection``: clear() says if it had any."""

    def __init__(self, held):
        self.held = held

    def clear(self):
        had, self.held = self.held, False
        return had


def _window(*, faces, instances):
    calls = []
    w = SimpleNamespace(
        selection=_Picks(faces), instance_selection=_Picks(instances),
        _selected_instance_name='B', _selected_face_identifier='',
        _selected_edge_identifier='', _selected_edge_identifiers=(),
        _multi_edge_gesture=False,
        _statusbar=SimpleNamespace(show_message=lambda *_a: None))
    for hook in _HOOKS:
        setattr(w, hook, (lambda h: lambda: calls.append(h))(hook))
    return w, calls


def test_a_feature_pick_that_drops_only_instance_picks_repaints():
    w, calls = _window(faces=False, instances=True)
    assert share_tree_pick(w, 'TapA', feature=True) is False
    assert calls == list(_HOOKS)
    assert w.instance_selection.held is False
    assert w._selected_instance_name == ''


@pytest.mark.parametrize('feature', [True, False])
def test_a_pick_that_drops_nothing_repaints_nothing(feature):
    # Control: with no face and no instance pick held, no hook runs, so
    # the pin above is the ``or instances`` half and not an
    # always-repaint.
    w, calls = _window(faces=False, instances=False)
    share_tree_pick(w, 'TapA' if feature else 'B', feature=feature)
    assert calls == []


def test_an_instance_pick_keeps_box_picks_and_repaints_nothing():
    # An assembly-tree pick does not drop instance picks, so nothing
    # was dropped and nothing repaints.
    w, calls = _window(faces=False, instances=True)
    share_tree_pick(w, 'B', feature=False)
    assert calls == []
    assert w.instance_selection.held is True
