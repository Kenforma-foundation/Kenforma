"""
tests/test_u3_fillet_chamfer_ui.py
==================================
Call text, palette, and edit rewrite. No display.
"""

from __future__ import annotations

import pytest

from kenforma.ui.feature_edit import (
    ChamferEdit, FilletEdit, Refusal, apply_edit,
)
from kenforma.ui.primary_chrome import (
    PALETTE_COMMANDS, PRIMARY_TOOLBAR, PRIMARY_TOOLBAR_LIMIT,
    primary_keys,
)
from kenforma.ui.rounding_emit import apply_placement, call_text
from kenforma.ui.rounding_place import RoundingPlacement
from kenforma.ui.sketch_emit import SourceEdit


def test_a_new_fillet_writes_tangent_chain():
    text = call_text('part', RoundingPlacement(
        kind='fillet', edge='Box.top.edge_0', magnitude=2.0,
        tangent_chain=True, name='Rim'), 'mm')
    assert text == (
        "part.fillet('Box.top.edge_0', radius=2.0 * mm, "
        "tangent_chain=True, name='Rim')"
    )


def test_two_sets_emit_sets_and_a_chamfer_omits_the_chain():
    fillet = call_text('part', RoundingPlacement(
        kind='fillet', edge='Box.top.edge_0', magnitude=2.0,
        tangent_chain=True, name='Breaks',
        sets=((2.0, ('Box.top.edge_0',)), (4.0, ('Box.top.edge_2',)))),
        'mm')
    assert 'sets=[' in fillet
    assert 'tangent_chain=True' in fillet
    assert "name='Breaks'" in fillet
    chamfer = call_text('part', RoundingPlacement(
        kind='chamfer', edge='Box.top.edge_0', magnitude=1.0, name='Lead'),
        'mm')
    assert chamfer == "part.chamfer('Box.top.edge_0', distance=1.0 * mm, name='Lead')"
    assert 'tangent_chain' not in chamfer
    assert 'distance2' not in chamfer
    assert 'flip' not in chamfer


def test_an_asymmetric_chamfer_writes_only_the_mode_it_uses():
    text = call_text('part', RoundingPlacement(
        kind='chamfer', edge='Box.top.edge_0', magnitude=1.0,
        distance2=2.0, name='Lead'), 'mm')
    assert 'distance2=2.0 * mm' in text
    assert 'angle' not in text
    assert 'flip' not in text
    flipped = call_text('part', RoundingPlacement(
        kind='chamfer', edge='Box.top.edge_0', magnitude=1.0,
        angle=30.0, flip=True, name='Lead'), 'mm')
    assert 'angle=30.0 * degree' in flipped
    assert 'flip=True' in flipped
    assert 'distance2' not in flipped


def test_chamfer_is_not_a_toolbar_key():
    assert 'chamfer' not in primary_keys()
    assert len(PRIMARY_TOOLBAR) <= PRIMARY_TOOLBAR_LIMIT
    keys = {row.key: row for row in PALETTE_COMMANDS}
    assert 'fillet' in keys
    assert 'chamfer' in keys
    assert keys['chamfer'].action_attr == '_chamfer_action'
    assert not any(item.key == 'chamfer' for item in PRIMARY_TOOLBAR)


def test_one_set_of_two_edges_is_a_positional_list():
    text = call_text('part', RoundingPlacement(
        kind='fillet', edge='Box.top.edge_0', magnitude=2.0,
        tangent_chain=True,
        sets=((2.0, ('Box.top.edge_0', 'Box.top.edge_1')),),
    ), 'mm')
    assert text == (
        "part.fillet(['Box.top.edge_0', 'Box.top.edge_1'], "
        "radius=2.0 * mm, tangent_chain=True)"
    )


def test_an_edge_edit_waits_and_a_bare_call_stays_bare():
    """Whole-call edge rewrites wait for the post-#2629 rebase."""
    source = (
        "from kenforma.units import mm\n"
        "from kenforma.part import Part\n"
        "part = Part(name='plate')\n"
        "part.fillet('Box.top.edge_0', radius=2.0 * mm, name='Rim')\n"
    )
    got = apply_edit(source, FilletEdit(
        name='Rim', radius=4.0, radius_changed=True,
        sets=((2.0, ('Box.top.edge_2',)), (4.0, ('Box.top.edge_0',))),
        chain_changed=False,
    ))
    assert got.text == source.replace('radius=2.0 * mm', 'radius=4.0 * mm')
    assert 'sets=' not in got.text
    assert 'Box.top.edge_2' not in got.text
    bare = (
        "from kenforma.units import mm\n"
        "from kenforma.part import Part\n"
        "part = Part(name='plate')\n"
        "part.fillet('Box.top.edge_0', radius=2.0 * mm)\n"
    )
    edited = apply_edit(bare, FilletEdit(
        name='Fillet1', radius=4.0, chain_changed=False))
    assert 'name=' not in edited.text.split('part.fillet')[-1]
    assert 'tangent_chain' not in edited.text
    assert 'radius=4.0 * mm' in edited.text


def test_an_old_fillet_gains_tangent_chain_only_when_the_checkbox_changes():
    source = (
        "from kenforma.units import mm\n"
        "from kenforma.part import Part\n"
        "part = Part(name='plate')\n"
        "part.fillet('Box.top', radius=2.0 * mm, name='Rim')\n"
    )
    same = apply_edit(source, FilletEdit(
        name='Rim', radius=3.0, tangent_chain=True, chain_changed=False))
    assert 'tangent_chain' not in same.text
    changed = apply_edit(source, FilletEdit(
        name='Rim', radius=3.0, tangent_chain=True, chain_changed=True))
    assert 'tangent_chain=True' in changed.text
    assert "name='Rim'" in changed.text


def test_edit_chamfer_returns_the_mode_and_can_rewrite_it():
    source = (
        "from kenforma.units import mm, degree\n"
        "from kenforma.part import Part\n"
        "part = Part(name='plate')\n"
        "part.chamfer('Box.top.edge_0', distance=1.0 * mm, "
        "angle=30.0 * degree, flip=True, name='Lead')\n"
    )
    from kenforma.ui.feature_edit import chamfer_edit_from_source
    read = chamfer_edit_from_source(source, 'Lead')
    assert read.mode == 'distance-angle'
    assert read.flip is True
    assert read.angle == 30.0
    got = apply_edit(source, ChamferEdit(
        name='Lead', distance=1.0, mode='distance-distance',
        distance2=2.0, flip=False))
    assert 'distance2=2.0 * mm' in got.text
    assert "name='Lead'" in got.text
    assert 'angle' not in got.text
    assert 'flip' not in got.text


def test_a_span_keeps_an_expression_and_a_comment():
    source = (
        "from kenforma.units import mm, degree\n"
        "from kenforma.part import Part\n"
        "part = Part(name='plate')\n"
        "part.chamfer(face='Box.top', distance=d, angle=30 * degree, "
        "flip=True, name='Lead')  # keep\n"
    )
    same = apply_edit(source, ChamferEdit(
        name='Lead', distance=1.0, mode='distance-angle',
        angle=30.0, flip=True))
    assert same.text == source
    flipped = apply_edit(source, ChamferEdit(
        name='Lead', distance=1.0, mode='distance-angle',
        angle=30.0, flip=False))
    assert 'distance=d' in flipped.text
    assert "face='Box.top'" in flipped.text
    assert '# keep' in flipped.text
    assert 'flip' not in flipped.text.split('part.chamfer')[-1]
    radius = (
        "from kenforma.units import mm\n"
        "w = 8 * mm\n"
        "part.fillet('Box.top', radius=w/4, tangent_chain=False, name='Rim')\n"
    )
    kept = apply_edit(radius, FilletEdit(
        name='Rim', radius=2.0, tangent_chain=False, chain_changed=False))
    assert 'radius=w/4' in kept.text
    assert kept.text == radius
    refused = apply_edit(radius, FilletEdit(
        name='Rim', radius=3.0, tangent_chain=False,
        chain_changed=False, radius_changed=True))
    assert isinstance(refused, Refusal)


def test_one_set_without_a_radius_keyword_takes_the_dialog_radius():
    """A raw ``(2.0 * mm, edges)`` tuple has no ``radius=`` keyword.

    The parsed set radius may be None. The dialog radius is still
    written into that tuple, and the rest of the call stays put.
    """
    from kenforma.ui.feature_edit import fillet_edit_from_source

    source = (
        "from kenforma.units import mm\n"
        "edges = ['Box.top.edge_0']\n"
        "part.fillet(sets=[(2.0 * mm, edges)], name='Rim')\n"
    )
    read = fillet_edit_from_source(source, 'Rim')
    assert read.sets == ((2.0, ()),)
    assert read.radius == 2.0
    got = apply_edit(source, FilletEdit(
        name='Rim', radius=4.0, radius_changed=True,
        sets=((None, ()),),
    ))
    assert got.text == (
        "from kenforma.units import mm\n"
        "edges = ['Box.top.edge_0']\n"
        "part.fillet(sets=[(4.0 * mm, edges)], name='Rim')\n"
    )


def test_a_two_radius_edit_rewrites_the_pair_and_not_just_r0():
    source = (
        "from kenforma.units import mm\n"
        "from kenforma.part import Part\n"
        "part = Part(name='plate')\n"
        "part.fillet('Box.top.edge_0', radius=(1.0 * mm, 3.0 * mm), "
        "name='VarRail')\n"
    )
    from kenforma.ui.feature_edit import fillet_edit_from_source
    read = fillet_edit_from_source(source, 'VarRail')
    assert read.radius == pytest.approx(1.0)
    assert read.radius_end == pytest.approx(3.0)
    got = apply_edit(source, FilletEdit(
        name='VarRail', radius=2.0, radius_end=4.0,
        radius_changed=True, radius_end_changed=True,
    ))
    assert 'radius=(2.0 * mm, 4.0 * mm)' in got.text
    assert 'radius=2.0 * mm,' not in got.text.replace('radius=(2.0 * mm, 4.0 * mm)', '')


def test_place_two_radius_omits_tangent_chain():
    text = call_text('part', RoundingPlacement(
        kind='fillet', edge='Box.top.edge_0', magnitude=1.0,
        radius_end=3.0, tangent_chain=True, name='VarRail'), 'mm')
    assert text == (
        "part.fillet('Box.top.edge_0', "
        "radius=(1.0 * mm, 3.0 * mm), name='VarRail')"
    )
    assert 'tangent_chain' not in text


def test_two_sets_refuse_a_radius_change():
    source = (
        "from kenforma.units import mm\n"
        "part.fillet(sets=[(2.0 * mm, ['Box.top.edge_0']), "
        "(4.0 * mm, ['Box.top.edge_2'])], name='Rim')\n"
    )
    got = apply_edit(source, FilletEdit(
        name='Rim', radius=9.0, radius_changed=True,
        sets=((2.0, ('Box.top.edge_0',)), (4.0, ('Box.top.edge_2',))),
    ))
    assert got == Refusal(
        'Rim has more than one radius.',
        'Change each one in its sets= entry in the file.')


def test_variable_sets_stay_byte_identical_and_a_chain_toggle_is_one_token():
    from kenforma.ui.feature_edit import fillet_edit_from_source

    source = (
        "from kenforma.units import mm\n"
        "part.fillet(sets=[(r_small, ['Box.top.edge_0']), "
        "(r_big, ['Box.top.edge_2'])], name='Rim')  # note\n"
    )
    read = fillet_edit_from_source(source, 'Rim')
    assert read.sets == (
        (None, ('Box.top.edge_0',)),
        (None, ('Box.top.edge_2',)),
    )
    same = apply_edit(source, FilletEdit(
        name='Rim', radius=2.0, radius_changed=False,
        sets=read.sets, tangent_chain=False, chain_changed=False,
    ))
    assert same.text == source
    toggled = apply_edit(source, FilletEdit(
        name='Rim', radius=2.0, radius_changed=False,
        sets=read.sets, tangent_chain=True, chain_changed=True,
    ))
    assert toggled.text == source.replace(
        "name='Rim')",
        "name='Rim', tangent_chain=True)",
    )


def _fillet_app():
    try:
        from PyQt6.QtWidgets import QApplication
    except ImportError:
        pytest.skip('PyQt6 widgets unavailable')
    return QApplication.instance() or QApplication([])


def test_a_prefilled_end_radius_stays_visible_without_a_selector():
    """QA A2 #2: Edit Feature does not hide r1 when chrome is empty."""
    app = _fillet_app()
    assert app is not None
    from kenforma.ui.fillet_dialog import FilletDialog

    dialog = FilletDialog(
        None, unit='mm', radius=1.0, radius_end=3.0,
        selector=(), title='Edit VarRail')
    try:
        assert dialog._radius_end.text() == '3'
        assert not dialog._radius_end.isHidden()
        assert dialog._radius_end.isEnabled()
        assert dialog.radius_end_magnitude() == pytest.approx(3.0)
    finally:
        dialog.close()


def test_an_end_radius_disables_the_tangent_chain_box():
    """QA A2 #3: the chain box is not offered next to an end radius."""
    app = _fillet_app()
    assert app is not None
    from kenforma.ui.fillet_dialog import (
        TANGENT_CHAIN_OFF_NOTE, FilletDialog,
    )

    dialog = FilletDialog(
        None, unit='mm', radius=1.0, radius_end=3.0,
        selector=('Box.top.edge_0',), title='Edit Rim',
        tangent_chain=True)
    try:
        assert not dialog._chain.isEnabled()
        assert not dialog._chain.isChecked()
        assert TANGENT_CHAIN_OFF_NOTE == 'Tangent chain is off for a two-radius fillet.'
        assert dialog._note.text() == TANGENT_CHAIN_OFF_NOTE
    finally:
        dialog.close()


def test_an_invalid_end_radius_blocks_ok_and_shows_the_error():
    """QA A2 #5: accept() refuses a non-positive end and stays open."""
    app = _fillet_app()
    assert app is not None
    from PyQt6.QtWidgets import QDialog
    from kenforma.ui.fillet_dialog import FilletDialog

    dialog = FilletDialog(
        None, unit='mm', radius=1.0, radius_end=3.0,
        selector=('Box.top.edge_0',), title='Edit VarRail')
    try:
        for bad in ('0', '-3', 'nan', 'inf', '-inf'):
            dialog._radius.setText('1')
            dialog._radius_end.setText(bad)
            dialog.accept()
            assert dialog.result() != QDialog.DialogCode.Accepted
            assert dialog._note.text() == 'Fillet needs an end radius in mm.'
        dialog._radius_end.setText('4')
        dialog.accept()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.radius_end_magnitude() == pytest.approx(4.0)
    finally:
        dialog.close()


def test_ask_fillet_edit_keeps_the_entered_end_on_the_merged_record(
        monkeypatch):
    """QA A2 #6: dialog end survives merge into FilletEdit + rewrite."""
    app = _fillet_app()
    assert app is not None
    from PyQt6.QtWidgets import QDialog
    from kenforma.ui.fillet_dialog import FilletDialog, ask_fillet_edit

    def fake_exec(self):
        self._radius.setText('1')
        self._radius_end.setText('5')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(FilletDialog, 'exec', fake_exec)
    got = ask_fillet_edit(
        None,
        FilletEdit(
            name='VarRail', radius=1.0, radius_end=3.0,
            selector=('Box.top.edge_0',)),
        unit='mm',
    )
    assert got.radius == pytest.approx(1.0)
    assert got.radius_end == pytest.approx(5.0)
    assert got.radius_end_changed is True
    source = (
        "from kenforma.units import mm\n"
        "from kenforma.part import Part\n"
        "part = Part(name='plate')\n"
        "part.fillet('Box.top.edge_0', radius=(1.0 * mm, 3.0 * mm), "
        "name='VarRail')\n"
    )
    written = apply_edit(source, got)
    assert isinstance(written, SourceEdit)
    assert 'radius=(1.0 * mm, 5.0 * mm)' in written.text
    assert '3.0 * mm' not in written.text


def test_ask_fillet_place_passes_the_entered_end_radius(monkeypatch):
    """QA A2 #7: the placed feature's end is the entered value."""
    app = _fillet_app()
    assert app is not None
    from PyQt6.QtWidgets import QDialog
    from kenforma.ui.fillet_dialog import FilletDialog, ask_fillet_place

    def fake_exec(self):
        self._radius.setText('1')
        self._radius_end.setText('3')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(FilletDialog, 'exec', fake_exec)
    got = ask_fillet_place(None, 'Box.top.edge_0', unit='mm')
    assert got.magnitude == pytest.approx(1.0)
    assert got.radius_end == pytest.approx(3.0)
    assert got.radius_end != got.magnitude
    written = apply_placement(
        "from kenforma.units import mm\n"
        "from kenforma.part import Part\n"
        "part = Part(name='plate')\n",
        got,
    )
    assert isinstance(written, SourceEdit)
    assert (
        "part.fillet('Box.top.edge_0', radius=(1.0 * mm, 3.0 * mm))"
    ) in written.text
    assert 'tangent_chain' not in written.text.split('part.fillet(')[1]


def test_open_fillet_place_commit_keeps_the_entered_end_radius():
    """QA1 A3: non-modal Place-fillet commit keeps r1, same as ask_fillet_place."""
    try:
        from PyQt6.QtWidgets import QApplication
    except ImportError:
        pytest.skip('PyQt6 widgets unavailable')

    from kenforma.ui.fillet_dialog import open_fillet_place
    from kenforma.ui.pick_session import close_for_run

    app = QApplication.instance() or QApplication([])
    assert app is not None
    writes = []
    dialog = open_fillet_place(
        None, 'Box.top.edge_0', on_commit=writes.append)
    try:
        dialog._radius.setText('1')
        dialog._radius_end.setText('3')
        dialog.accept()
        assert len(writes) == 1
        assert writes[0].magnitude == pytest.approx(1.0)
        assert writes[0].radius_end == pytest.approx(3.0)
        assert writes[0].radius_end != writes[0].magnitude
    finally:
        close_for_run()
        dialog.close()


def test_offer_pick_adds_an_edge_to_the_open_fillet_and_writes_nothing():
    """U1 API: start() plus offer_pick updates the dialog, writes nothing."""
    try:
        from PyQt6.QtWidgets import QApplication
    except ImportError:
        pytest.skip('PyQt6 widgets unavailable')

    from kenforma.ui.fillet_dialog import open_fillet_place
    from kenforma.ui.pick_session import active, close_for_run, offer_pick, start

    app = QApplication.instance() or QApplication([])
    assert app is not None
    writes = []
    dialog = open_fillet_place(
        None, 'Box.top.edge_0', on_commit=writes.append)
    try:
        assert start.__module__ == 'kenforma.ui.pick_session'
        session = active()
        assert session is not None
        assert session.owner is dialog
        offer_pick('Box.top.edge_1')
        assert dialog._edges == ['Box.top.edge_0', 'Box.top.edge_1']
        assert writes == []
    finally:
        close_for_run()
        dialog.close()


def test_accept_after_toggling_off_the_only_edge_writes_nothing():
    """C1: toggling off the last edge must not write the menu edge."""
    try:
        from PyQt6.QtWidgets import QApplication
    except ImportError:
        pytest.skip('PyQt6 widgets unavailable')

    from kenforma.ui.fillet_dialog import open_fillet_place
    from kenforma.ui.pick_session import active, close_for_run, offer_pick

    app = QApplication.instance() or QApplication([])
    assert app is not None
    writes = []
    dialog = open_fillet_place(
        None, 'Box.top.edge_0', on_commit=writes.append)
    try:
        offer_pick('Box.top.edge_0')
        dialog._radius.setText('2')
        dialog.accept()
        assert writes == []
        assert dialog._note.text() == (
            'Fillet needs a named edge or a named face.')
        session = active()
        assert session is not None
        assert session.owner is dialog
    finally:
        close_for_run()
        dialog.close()


def test_sets_come_from_the_source_call_not_the_stamps():
    from types import SimpleNamespace

    from kenforma.ui.feature_edit import fillet_edit_from_source

    source = (
        "from kenforma.units import mm\n"
        "part.fillet(sets=[(r_small, ['Box.top.edge_0']), "
        "(r_big, ['Box.top.edge_2'])], name='Rim')\n"
    )
    feature = SimpleNamespace(name='Rim', kind='fillet', params={
        'radius_si': 0.002,
        'sets': (
            {'radius_si': 0.002, 'edges': ('Box.top.edge_0',)},
            {'radius_si': 0.004, 'edges': ('Box.top.edge_2',)},
        ),
    })
    read = fillet_edit_from_source(source, 'Rim', feature, unit='mm')
    assert read.sets == (
        (None, ('Box.top.edge_0',)),
        (None, ('Box.top.edge_2',)),
    )
