"""An instance pick never lights a same-named feature's faces (#4274 UI FU-1).

``_tint_tree_instance`` lights a feature's faces only for a feature-tree
pick (``feature and _light_feature_faces(...)``). Nothing pinned the
``feature and`` half: every instance-row test ran in an assembly run,
where ``_light_feature_faces`` refuses anyway. In a part run, an
instance row whose name equals a feature's ``created_by`` would light
that feature's faces if the gate were dropped. These pins run that
case with the name clash in place.

No Qt: the window is a bare host and the widget is a recorder, as
tests/test_ui_l39_feature_face_set.py does.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from kenforma.ui.tree_pick_selection import share_tree_pick


def _face(ident, created_by):
    return SimpleNamespace(identifier=ident, created_by=created_by)


class _Part:
    name = 'filleted_block'

    def named_faces(self):
        return [_face('Block.top', 'Block'),
                _face('Block.top.side_0.fillet', 'TopRound'),
                _face('Block.top.side_1.fillet', 'TopRound')]


class _GL:
    def __init__(self):
        self.calls, self._blocked = [], False

    def blockSignals(self, on):
        was, self._blocked = self._blocked, bool(on)
        return was

    def set_selected_instance(self, idx):
        self.calls.append(('select', idx, self._blocked))

    def set_highlight_faces(self, idx, faces):
        self.calls.append(('faces', idx, tuple(faces), self._blocked))
        return len(faces)


def _part_run_window(gl, said):
    w = SimpleNamespace(
        selection=None, instance_selection=None,
        _selected_instance_name='TopRound', _selected_face_identifier='',
        _last_part=_Part(), _mate_result=SimpleNamespace(assembly=None),
        _statusbar=SimpleNamespace(show_message=said.append))
    w._gl = lambda: gl
    return w


@pytest.mark.parametrize('feature', [False, None])
def test_an_instance_pick_named_like_a_feature_lights_no_faces(feature):
    # ``None`` infers an instance row: the name is the window's
    # ``_selected_instance_name``.
    gl, said = _GL(), []
    share_tree_pick(_part_run_window(gl, said), 'TopRound', feature=feature)
    assert not [c for c in gl.calls if c[0] == 'faces']
    assert gl.calls == [('select', -1, True)]
    assert gl._blocked is False


def test_an_instance_pick_named_like_a_feature_says_no_feature():
    gl, said = _GL(), []
    share_tree_pick(_part_run_window(gl, said), 'TopRound', feature=False)
    assert said == []


def test_the_same_name_as_a_feature_pick_still_lights_its_faces():
    # Control: the clash fixture does light faces for a feature pick, so
    # the instance pins above are not passing on an unlightable name.
    gl, said = _GL(), []
    share_tree_pick(_part_run_window(gl, said), 'TopRound', feature=True)
    assert gl.calls == [('faces', None, (
        'Block.top.side_0.fillet', 'Block.top.side_1.fillet'), True)]
