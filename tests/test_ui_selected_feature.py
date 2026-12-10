"""
tests/test_ui_selected_feature.py
=================================
``KenformaMainWindow._selected_feature`` on a stub, and the
``NoActiveSolid`` text.

An empty active list is a real answer: everything is suppressed or
past the rollback bar. The method returns None, and every caller
already handles that. It must not fall through to the whole tree and
hand back a feature the rebuild does not contain.

Constructing the window needs the editor and an OpenGL stack. This
file never does. The method is unbound; the stub only has the two
attributes it reads.

The empty-solid message is the kernel string. UI pins it here.
Plain-words mapping is a UI follow-up and is not part of this row.
The rollback-bar sentence is still the ``4c01bc7b`` text. The no-bar
sentence names the suppressed features.
"""

from __future__ import annotations

from types import SimpleNamespace


#: Bracket rolled back to ``flange_profile``: the sketch, then four
#: features past the bar, none suppressed. The text at ``4c01bc7b``.
_NO_ACTIVE_SOLID_AT_BAR = (
    "no solid at this rollback position: bar after 'flange_profile'; "
    "4 features past the bar, 0 suppressed"
)

#: Same tree, no bar, every node suppressed. Five names, capped at
#: three. This sentence does not mention a bar.
_NO_ACTIVE_SOLID_NO_BAR = (
    "no active solid: 'flange_profile', 'Boss1', 'hole_profile' "
    "and 2 more are suppressed"
)


def _bracket_nodes(*, suppressed):
    return [
        SimpleNamespace(name='flange_profile', kind='sketch', suppressed=suppressed),
        SimpleNamespace(name='Boss1', kind='extrude', suppressed=suppressed),
        SimpleNamespace(name='hole_profile', kind='sketch', suppressed=suppressed),
        SimpleNamespace(name='Cut1', kind='cut_extrude', suppressed=suppressed),
        SimpleNamespace(
            name='HolePattern', kind='pattern_linear', suppressed=suppressed),
    ]


def test_no_active_solid_message_names_suppressed_features():
    from kenforma.part import NoActiveSolid
    from kenforma.part.active import no_active_solid_error

    parked = SimpleNamespace(
        _features=_bracket_nodes(suppressed=False), _rollback_index=0)
    err = no_active_solid_error(parked)
    assert type(err) is NoActiveSolid
    assert str(err) == _NO_ACTIVE_SOLID_AT_BAR

    blanked = SimpleNamespace(
        _features=_bracket_nodes(suppressed=True), _rollback_index=None)
    assert str(no_active_solid_error(blanked)) == _NO_ACTIVE_SOLID_NO_BAR
    assert 'bar' not in str(no_active_solid_error(blanked))


def test_selected_feature_is_none_when_the_active_list_is_empty():
    from ._qt import require_qt

    require_qt(allow_module_level=False)
    from kenforma.ui.mainwindow import KenformaMainWindow

    boss = SimpleNamespace(name='Boss1')
    part = SimpleNamespace(active_features=[], features=[boss])
    stub = SimpleNamespace(_selected_feature_name='Boss1', _last_part=part)

    assert KenformaMainWindow._selected_feature(stub) is None

    part.active_features = [boss]
    assert KenformaMainWindow._selected_feature(stub) is boss
