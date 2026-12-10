"""
tests/test_ui_feature_edit_dialog.py
====================================
Edit-hole reuses the Place-hole form; Edit-extrude / fillet /
revolve / chamfer / draft / shell / sweep / linear pattern are
a single magnitude each (shell also collects openings when they
are literals; circular pattern collects count). Edit-loft /
Edit-mirror confirm — those kinds have no depth literal. Loft /
draft / shell / sweep / mirror / pattern name the selectors
they leave put. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog, QLineEdit  # noqa: E402

from kenforma.ui.chamfer_dialog import (  # noqa: E402
    ChamferDialog, ask_chamfer_edit, ask_chamfer_place,
)
from kenforma.ui.draft_dialog import (  # noqa: E402
    DraftDialog, ask_draft_edit, ask_draft_place,
)
from kenforma.ui.extrude_dialog import ExtrudeDialog, ask_extrude_edit  # noqa: E402
from kenforma.ui.feature_edit import (  # noqa: E402
    LOFT_NEED_TWO_SECTIONS,
    ChamferEdit, DraftEdit, ExtrudeEdit, FilletEdit, HoleEdit,
    LoftEdit, MirrorEdit, PatternCircularEdit, PatternLinearEdit,
    RevolveEdit, ShellEdit, SweepEdit,
    loft_unknown_section_message,
)
from kenforma.ui.picking import Refusal  # noqa: E402
from kenforma.ui.fillet_dialog import (  # noqa: E402
    FilletDialog, ask_fillet_edit, ask_fillet_place,
)
from kenforma.ui.hole_dialog import HoleDialog, ask_hole_edit  # noqa: E402
from kenforma.ui.loft_dialog import LoftDialog, ask_loft_edit  # noqa: E402
from kenforma.ui.mirror_dialog import MirrorDialog, ask_mirror_edit  # noqa: E402
from kenforma.ui.pattern_dialog import (  # noqa: E402
    PatternCircularDialog, PatternLinearDialog,
    ask_pattern_circular_edit, ask_pattern_linear_edit,
)
from kenforma.ui.revolve_dialog import RevolveDialog, ask_revolve_edit  # noqa: E402
from kenforma.ui.shell_dialog import (  # noqa: E402
    CLICK_TO_OVERRIDE,
    NAMED_FACE_REQUIRED,
    OPENING_HAS_NO_THICKNESS,
    OPENINGS_ARE_COMPUTED,
    OVERRIDE_EMPTY,
    OVERRIDE_NEEDS_UNIT,
    OVERRIDE_NOT_A_NUMBER,
    OVERRIDE_NOT_POSITIVE,
    ShellDialog, ask_shell_edit, ask_shell_place,
)
from kenforma.ui.sweep_dialog import SweepDialog, ask_sweep_edit  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_opens_on_the_existing_hole(qapp):
    dialog = HoleDialog(
        None, face='Slab.top', unit='mm',
        kind='tapped', size='M6', through=False, depth=12.0,
        title='Edit Clearance')
    assert dialog.windowTitle() == 'Hole Wizard'
    placement = dialog.placement()
    assert placement.kind == 'tapped'
    assert placement.size == 'M6'
    assert placement.through is False
    assert placement.depth == pytest.approx(12.0)
    assert placement.hand == 'right'
    dialog.show()
    assert dialog._hand.isVisible() is True
    dialog.close()


def test_the_form_opens_on_a_left_hand_tap(qapp):
    dialog = HoleDialog(
        None, face='Slab.top', unit='mm',
        kind='tapped', size='M6', through=False, depth=12.0,
        hand='left', title='Edit Tap')
    dialog.show()
    assert dialog._left.isChecked()
    assert dialog.placement().hand == 'left'
    dialog.close()


def test_changing_size_is_what_write_back_will_see(qapp):
    dialog = HoleDialog(
        None, face='Slab.top', kind='simple', size='M8',
        title='Edit Clearance')
    dialog._size.setCurrentText('M10')
    assert dialog.placement().size == 'M10'
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = HoleDialog(None, face='Slab.top', title='Edit Clearance')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()


def test_ask_hole_edit_keeps_the_feature_name(qapp, monkeypatch):
    """The modal helper is the open seam; exec is stubbed."""
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['size'] = self._size.currentText()
        self._size.setCurrentText('M10')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(HoleDialog, 'exec', fake_exec)
    got = ask_hole_edit(
        None,
        HoleEdit(name='Clearance', kind='simple', size='M8',
                 through=True, face='Slab.top'),
        unit='mm',
    )
    assert seen['title'] == 'Hole Wizard'
    assert seen['size'] == 'M8'
    assert got.name == 'Clearance'
    assert got.size == 'M10'
    assert got.face == 'Slab.top'
    assert got.hand == 'right'


def test_ask_hole_edit_keeps_left_hand(qapp, monkeypatch):
    monkeypatch.setattr(
        HoleDialog, 'exec', lambda self: QDialog.DialogCode.Accepted)
    got = ask_hole_edit(
        None,
        HoleEdit(name='Tap', kind='tapped', size='M8',
                 through=False, depth=12.0, hand='left', face='Slab.top'),
        unit='mm',
    )
    assert got.name == 'Tap'
    assert got.kind == 'tapped'
    assert got.hand == 'left'


def test_the_extrude_form_opens_on_the_existing_depth(qapp):
    dialog = ExtrudeDialog(
        None, unit='mm', depth=12.0, title='Edit Boss1')
    assert dialog.windowTitle() == 'Edit Boss1'
    assert dialog.depth_magnitude() == pytest.approx(12.0)
    dialog.close()


def test_changing_extrude_depth_is_what_write_back_will_see(qapp):
    dialog = ExtrudeDialog(None, unit='mm', depth=12.0, title='Edit Boss1')
    dialog._depth.setText('20')
    assert dialog.depth_magnitude() == pytest.approx(20.0)
    dialog.close()


def test_extrude_without_depth_does_not_accept(qapp):
    dialog = ExtrudeDialog(None, unit='mm', title='Edit Boss1')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog._depth.setText('20')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.depth_magnitude() == pytest.approx(20.0)
    dialog.close()


def test_extrude_cancel_is_rejected(qapp):
    dialog = ExtrudeDialog(None, title='Edit Boss1')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()


def test_ask_extrude_edit_keeps_the_feature_name(qapp, monkeypatch):
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['depth'] = self._depth.text()
        self._depth.setText('20')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ExtrudeDialog, 'exec', fake_exec)
    got = ask_extrude_edit(
        None,
        ExtrudeEdit(name='Boss1', depth=12.0, call_kind='extrude'),
        unit='mm',
    )
    assert seen['title'] == 'Edit Boss1'
    assert seen['depth'] == '12'
    assert got.name == 'Boss1'
    assert got.depth == pytest.approx(20.0)
    assert got.call_kind == 'extrude'


def test_the_fillet_form_opens_on_the_existing_radius(qapp):
    dialog = FilletDialog(
        None, unit='mm', radius=2.0, selector=('Boss1.top',),
        title='Edit Round1')
    assert dialog.windowTitle() == 'Edit Round1'
    assert dialog.radius_magnitude() == pytest.approx(2.0)
    assert dialog._selector.text() == 'Boss1.top'
    dialog.close()


def test_the_fillet_form_names_an_edge_list(qapp):
    dialog = FilletDialog(
        None, unit='mm', radius=2.0,
        selector=('Box.top.edge_0', 'Box.top.edge_2'),
        title='Edit Round1')
    assert 'Box.top.edge_0' in dialog._selector.text()
    assert 'Box.top.edge_2' in dialog._selector.text()
    dialog.close()


def test_the_fillet_form_says_when_the_selector_stays_put(qapp):
    dialog = FilletDialog(None, unit='mm', radius=2.0, title='Edit Round1')
    assert 'stay put' in dialog._selector.text()
    dialog.close()


def test_changing_fillet_radius_is_what_write_back_will_see(qapp):
    dialog = FilletDialog(None, unit='mm', radius=2.0, title='Edit Round1')
    dialog._radius.setText('4')
    assert dialog.radius_magnitude() == pytest.approx(4.0)
    dialog.close()


def test_fillet_without_radius_does_not_accept(qapp):
    dialog = FilletDialog(None, unit='mm', title='Edit Round1')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog._radius.setText('4')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.radius_magnitude() == pytest.approx(4.0)
    dialog.close()


def test_fillet_cancel_is_rejected(qapp):
    dialog = FilletDialog(None, title='Edit Round1')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()


def test_ask_fillet_place_names_the_edge(qapp, monkeypatch):
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['selector'] = self._selector.text()
        self._radius.setText('1.5')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(FilletDialog, 'exec', fake_exec)
    got = ask_fillet_place(None, 'Box.top.edge_0', unit='mm')
    assert seen['title'] == 'Fillet edge'
    assert seen['selector'] == 'Box.top.edge_0'
    assert got.kind == 'fillet'
    assert got.edge == 'Box.top.edge_0'
    assert got.magnitude == pytest.approx(1.5)


def test_ask_fillet_place_names_the_face(qapp, monkeypatch):
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['selector'] = self._selector.text()
        self._radius.setText('2')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(FilletDialog, 'exec', fake_exec)
    got = ask_fillet_place(None, 'Box.top', unit='mm')
    assert seen['title'] == 'Fillet face'
    assert seen['selector'] == 'Box.top'
    assert got.kind == 'fillet'
    assert got.edge == 'Box.top'
    assert got.is_whole_face
    assert got.magnitude == pytest.approx(2.0)


def test_ask_fillet_place_cancel_is_none(qapp, monkeypatch):
    monkeypatch.setattr(
        FilletDialog, 'exec', lambda self: QDialog.DialogCode.Rejected)
    assert ask_fillet_place(None, 'Box.top.edge_0') is None


def test_ask_fillet_edit_keeps_the_feature_name(qapp, monkeypatch):
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['radius'] = self._radius.text()
        seen['selector'] = self._selector.text()
        self._radius.setText('4')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(FilletDialog, 'exec', fake_exec)
    got = ask_fillet_edit(
        None,
        FilletEdit(name='Round1', radius=2.0, selector=('Boss1.top',)),
        unit='mm',
    )
    assert seen['title'] == 'Edit Round1'
    assert seen['radius'] == '2'
    assert seen['selector'] == 'Boss1.top'
    assert got.name == 'Round1'
    assert got.radius == pytest.approx(4.0)
    assert got.selector == ('Boss1.top',)


def test_the_fillet_form_shows_both_radii_on_a_named_edge(qapp):
    dialog = FilletDialog(
        None, unit='mm', radius=1.0, radius_end=3.0,
        selector=('Box.top.edge_0',), title='Edit VarRail')
    assert dialog._radius.text() == '1'
    assert dialog._radius_end.text() == '3'
    assert dialog._radius_end.objectName() == 'filletEndRadius'
    assert not dialog._radius_end.isHidden()
    assert dialog._radius_end.isEnabled()
    assert dialog._setback.objectName() == 'filletSetback'
    assert not dialog._setback.isEnabled()
    assert 'setback' in dialog._setback.toolTip().lower()
    assert dialog.radius_magnitude() == pytest.approx(1.0)
    assert dialog.radius_end_magnitude() == pytest.approx(3.0)
    dialog.close()


def test_a_prefilled_end_stays_visible_when_the_selector_is_empty(qapp):
    """QA A2 #2 (display twin)."""
    dialog = FilletDialog(
        None, unit='mm', radius=1.0, radius_end=3.0,
        selector=(), title='Edit VarRail')
    assert dialog._radius_end.text() == '3'
    assert not dialog._radius_end.isHidden()
    assert dialog._radius_end.isEnabled()
    dialog.close()


def test_an_end_radius_disables_tangent_chain_on_the_form(qapp):
    """QA A2 #3 + #3001 N1 note (display twin)."""
    from kenforma.ui.fillet_dialog import TANGENT_CHAIN_OFF_NOTE

    dialog = FilletDialog(
        None, unit='mm', radius=1.0, radius_end=3.0,
        selector=('Box.top.edge_0',), title='Edit Rim',
        tangent_chain=True)
    assert not dialog._chain.isEnabled()
    assert not dialog._chain.isChecked()
    assert TANGENT_CHAIN_OFF_NOTE == 'Tangent chain is off for a two-radius fillet.'
    assert dialog._note.text() == TANGENT_CHAIN_OFF_NOTE
    dialog.close()


def test_accept_refuses_a_non_positive_end_radius(qapp):
    """QA A2 #5 (display twin)."""
    dialog = FilletDialog(
        None, unit='mm', radius=1.0, radius_end=3.0,
        selector=('Box.top.edge_0',), title='Edit VarRail')
    for bad in ('0', '-3', 'nan', 'inf', '-inf'):
        dialog._radius.setText('1')
        dialog._radius_end.setText(bad)
        dialog.accept()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._note.text() == 'Fillet needs an end radius in mm.'
    dialog.close()


def test_ask_fillet_place_keeps_the_entered_end_radius(qapp, monkeypatch):
    """QA A2 #7 (display twin)."""
    def fake_exec(self):
        self._radius.setText('1')
        self._radius_end.setText('3')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(FilletDialog, 'exec', fake_exec)
    got = ask_fillet_place(None, 'Box.top.edge_0', unit='mm')
    assert got.magnitude == pytest.approx(1.0)
    assert got.radius_end == pytest.approx(3.0)
    assert got.radius_end != got.magnitude


def test_the_fillet_form_hides_the_end_radius_on_a_whole_face(qapp):
    dialog = FilletDialog(
        None, unit='mm', radius=2.0, selector=('Box.top',),
        title='Edit Round1')
    assert dialog._radius_end.isHidden()
    assert not dialog._radius_end.isEnabled()
    assert dialog._radius_end.text() == ''
    dialog.close()


def test_ask_fillet_edit_returns_both_radii(qapp, monkeypatch):
    def fake_exec(self):
        self._radius.setText('2')
        self._radius_end.setText('4')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(FilletDialog, 'exec', fake_exec)
    got = ask_fillet_edit(
        None,
        FilletEdit(
            name='VarRail', radius=1.0, radius_end=3.0,
            selector=('Box.top.edge_0',)),
        unit='mm',
    )
    assert got.radius == pytest.approx(2.0)
    assert got.radius_end == pytest.approx(4.0)
    assert got.radius_changed is True
    assert got.radius_end_changed is True
    assert got.selector == ('Box.top.edge_0',)


def test_ask_fillet_edit_applies_the_dialog_radius_to_one_set(qapp, monkeypatch):
    """One set takes the dialog radius even when the parse stored None."""

    def fake_exec(self):
        self._radius.setText('4')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(FilletDialog, 'exec', fake_exec)
    got = ask_fillet_edit(
        None,
        FilletEdit(
            name='Rim', radius=None,
            sets=((None, ('Box.top.edge_0',)),),
        ),
        unit='mm',
    )
    assert got.radius == pytest.approx(4.0)
    assert got.sets == ((4.0, ('Box.top.edge_0',)),)
    assert got.radius_changed is True


def test_the_revolve_form_opens_on_the_existing_angle(qapp):
    dialog = RevolveDialog(
        None, unit='degree', angle=360.0,
        sketch='hub_profile', axis='part.axis.Z', title='Edit Hub')
    assert dialog.windowTitle() == 'Edit Hub'
    assert dialog.angle_magnitude() == pytest.approx(360.0)
    assert dialog._sketch.text() == 'hub_profile'
    assert dialog._axis.text() == 'part.axis.Z'
    dialog.close()


def test_the_revolve_form_names_a_missing_sketch(qapp):
    dialog = RevolveDialog(
        None, unit='degree', angle=360.0, title='Edit Hub')
    assert 'stays put' in dialog._sketch.text()
    assert 'stays put' in dialog._axis.text()
    dialog.close()


def test_changing_revolve_angle_is_what_write_back_will_see(qapp):
    dialog = RevolveDialog(
        None, unit='degree', angle=360.0, title='Edit Hub')
    dialog._angle.setText('180')
    assert dialog.angle_magnitude() == pytest.approx(180.0)
    dialog.close()


def test_revolve_without_angle_does_not_accept(qapp):
    dialog = RevolveDialog(None, unit='degree', title='Edit Hub')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog._angle.setText('180')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.angle_magnitude() == pytest.approx(180.0)
    dialog.close()


def test_revolve_cancel_is_rejected(qapp):
    dialog = RevolveDialog(None, title='Edit Hub')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()


def test_ask_revolve_edit_keeps_the_feature_name(qapp, monkeypatch):
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['angle'] = self._angle.text()
        seen['sketch'] = self._sketch.text()
        seen['axis'] = self._axis.text()
        self._angle.setText('180')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(RevolveDialog, 'exec', fake_exec)
    got = ask_revolve_edit(
        None,
        RevolveEdit(name='Hub', angle=360.0, call_kind='revolve',
                    sketch='hub_profile', axis='part.axis.Z'),
        unit='degree',
    )
    assert seen['title'] == 'Edit Hub'
    assert seen['angle'] == '360'
    assert seen['sketch'] == 'hub_profile'
    assert seen['axis'] == 'part.axis.Z'
    assert got.name == 'Hub'
    assert got.angle == pytest.approx(180.0)
    assert got.call_kind == 'revolve'
    assert got.sketch == 'hub_profile'
    assert got.axis == 'part.axis.Z'


def test_the_chamfer_form_opens_on_the_existing_distance(qapp):
    dialog = ChamferDialog(
        None, unit='mm', distance=1.0, selector=('Boss1.top',),
        title='Edit Break1')
    assert dialog.windowTitle() == 'Edit Break1'
    assert dialog.distance_magnitude() == pytest.approx(1.0)
    assert dialog._selector.text() == 'Boss1.top'
    dialog.close()


def test_the_chamfer_form_names_an_edge_list(qapp):
    dialog = ChamferDialog(
        None, unit='mm', distance=1.0,
        selector=('Box.top.edge_0', 'Box.top.edge_2'),
        title='Edit Break1')
    assert 'Box.top.edge_0' in dialog._selector.text()
    assert 'Box.top.edge_2' in dialog._selector.text()
    dialog.close()


def test_changing_chamfer_distance_is_what_write_back_will_see(qapp):
    dialog = ChamferDialog(None, unit='mm', distance=1.0, title='Edit Break1')
    dialog._distance.setText('2')
    assert dialog.distance_magnitude() == pytest.approx(2.0)
    dialog.close()


def test_chamfer_without_distance_does_not_accept(qapp):
    dialog = ChamferDialog(None, unit='mm', title='Edit Break1')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog._distance.setText('2')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.distance_magnitude() == pytest.approx(2.0)
    dialog.close()


def test_chamfer_cancel_is_rejected(qapp):
    dialog = ChamferDialog(None, title='Edit Break1')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()


def test_ask_chamfer_place_names_the_edge(qapp, monkeypatch):
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['selector'] = self._selector.text()
        self._distance.setText('0.8')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ChamferDialog, 'exec', fake_exec)
    got = ask_chamfer_place(None, 'Box.top.edge_2', unit='mm')
    assert seen['title'] == 'Chamfer edge'
    assert seen['selector'] == 'Box.top.edge_2'
    assert got.kind == 'chamfer'
    assert got.edge == 'Box.top.edge_2'
    assert got.magnitude == pytest.approx(0.8)


def test_ask_chamfer_place_names_the_face(qapp, monkeypatch):
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['selector'] = self._selector.text()
        self._distance.setText('0.5')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ChamferDialog, 'exec', fake_exec)
    got = ask_chamfer_place(None, 'Box.top', unit='mm')
    assert seen['title'] == 'Chamfer face'
    assert seen['selector'] == 'Box.top'
    assert got.kind == 'chamfer'
    assert got.edge == 'Box.top'
    assert got.is_whole_face
    assert got.magnitude == pytest.approx(0.5)


def test_ask_chamfer_edit_keeps_the_feature_name(qapp, monkeypatch):
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['distance'] = self._distance.text()
        seen['selector'] = self._selector.text()
        self._distance.setText('2')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ChamferDialog, 'exec', fake_exec)
    got = ask_chamfer_edit(
        None,
        ChamferEdit(name='Break1', distance=1.0,
                    selector=('Box.top.edge_0', 'Box.top.edge_2')),
        unit='mm',
    )
    assert seen['title'] == 'Edit Break1'
    assert seen['distance'] == '1'
    assert 'Box.top.edge_0' in seen['selector']
    assert got.name == 'Break1'
    assert got.distance == pytest.approx(2.0)
    assert got.selector == ('Box.top.edge_0', 'Box.top.edge_2')


def test_the_loft_form_opens_on_the_existing_sections(qapp):
    dialog = LoftDialog(
        None, sketches=('inlet', 'outlet'), title='Edit Loft')
    assert dialog.windowTitle() == 'Edit Loft'
    assert dialog._sections.text() == 'inlet, outlet'
    assert 'stay put' in dialog._guides.text()
    assert isinstance(dialog._sections, QLineEdit)
    dialog.close()


def test_the_loft_form_names_a_guide(qapp):
    dialog = LoftDialog(
        None, sketches=('inlet', 'outlet'), guides=('rail',),
        title='Edit Loft')
    assert dialog._guides.text() == 'rail'
    dialog.close()


def test_the_loft_form_names_a_missing_section(qapp):
    dialog = LoftDialog(None, title='Edit Loft')
    assert dialog._sections.text() == ''
    assert dialog._sections.placeholderText() == 'start, end'
    assert 'stay put' in dialog._guides.text()
    dialog.close()


def test_loft_cancel_is_rejected(qapp):
    dialog = LoftDialog(None, title='Edit Loft')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()


def test_ask_loft_edit_keeps_the_feature_name(qapp, monkeypatch):
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['sections'] = self._sections.text()
        seen['guides'] = self._guides.text()
        seen['inputs'] = [
            w.objectName() for w in self.findChildren(QLineEdit)
            if w.isEnabled() and not w.isReadOnly()]
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(LoftDialog, 'exec', fake_exec)
    got = ask_loft_edit(
        None,
        LoftEdit(name='Duct', sketches=('inlet', 'outlet'),
                 guides=('rail',)),
    )
    assert seen['title'] == 'Edit Loft: Duct'
    assert seen['sections'] == 'inlet, outlet'
    assert seen['guides'] == 'rail'
    assert 'loftSectionsEdit' in seen['inputs']
    assert got.name == 'Duct'
    assert got.sketches == ('inlet', 'outlet')
    assert got.guides == ('rail',)


def test_ask_cut_loft_edit_title_and_inputs(qapp, monkeypatch):
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['sections'] = self._sections.text()
        seen['guides'] = self._guides.text()
        seen['inputs'] = [
            w.objectName() for w in self.findChildren(QLineEdit)
            if w.isEnabled() and not w.isReadOnly()]
        self._sections.setText('square, circle')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(LoftDialog, 'exec', fake_exec)
    got = ask_loft_edit(
        None,
        LoftEdit(
            name='Bore', sketches=('square', 'circle'),
            call_kind='cut_loft'),
    )
    assert seen['title'] == 'Edit Cut Loft: Bore'
    assert seen['title'] != 'Edit Bore'
    assert seen['sections'] == 'square, circle'
    assert 'stay put' in seen['guides']
    assert seen['inputs'] == ['loftSectionsEdit']
    assert got.name == 'Bore'
    assert got.sketches == ('square', 'circle')
    assert got.call_kind == 'cut_loft'


def test_loft_invalid_sections_do_not_accept(qapp):
    dialog = LoftDialog(
        None, sketches=('inlet', 'outlet'),
        title='Edit Cut Loft: Bore', call_kind='cut_loft')
    hint = dialog._note.text()
    dialog._sections.setText('start end')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.text() == hint
    assert 'not a sketch name' in dialog._error.text()
    assert not dialog._error.isHidden()
    assert 'color' in dialog._error.styleSheet()
    dialog.close()


def test_loft_one_section_does_not_accept(qapp):
    dialog = LoftDialog(
        None, sketches=('inlet', 'outlet'),
        title='Edit Cut Loft: Bore', call_kind='cut_loft',
        live_sketches=('inlet', 'outlet'))
    hint = dialog._note.text()
    dialog._sections.setText('inlet')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.text() == hint
    assert dialog._error.text() == LOFT_NEED_TWO_SECTIONS
    assert not dialog._error.isHidden()
    got = dialog.section_names()
    assert isinstance(got, Refusal)
    assert str(got) == LOFT_NEED_TWO_SECTIONS
    dialog.close()


def test_loft_unknown_section_does_not_accept(qapp):
    sketches = ('inlet', 'outlet')
    dialog = LoftDialog(
        None, sketches=sketches,
        title='Edit Cut Loft: Bore', call_kind='cut_loft',
        live_sketches=sketches)
    hint = dialog._note.text()
    dialog._sections.setText('foo, bar')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.text() == hint
    expected = loft_unknown_section_message('foo', sketches)
    assert dialog._error.text() == expected
    assert not dialog._error.isHidden()
    got = dialog.section_names()
    assert isinstance(got, Refusal)
    assert str(got) == expected
    dialog.close()


def test_the_draft_form_opens_on_the_existing_angle(qapp):
    dialog = DraftDialog(
        None, unit='degree', angle=5.0,
        faces=('Boss.side_0',), direction='+Z',
        neutral='Boss.bottom', title='Edit Taper')
    assert dialog.windowTitle() == 'Edit Taper'
    assert dialog.angle_magnitude() == pytest.approx(5.0)
    assert dialog._faces.text() == 'Boss.side_0'
    assert dialog._direction.text() == '+Z'
    assert dialog._neutral.text() == 'Boss.bottom'
    dialog.close()


def test_the_draft_form_names_a_missing_face(qapp):
    dialog = DraftDialog(None, unit='degree', angle=5.0, title='Edit Taper')
    assert 'stay put' in dialog._faces.text()
    assert 'stays put' in dialog._direction.text()
    assert 'stays put' in dialog._neutral.text()
    dialog.close()


def test_changing_draft_angle_is_what_write_back_will_see(qapp):
    dialog = DraftDialog(
        None, unit='degree', angle=5.0, title='Edit Taper')
    dialog._angle.setText('2')
    assert dialog.angle_magnitude() == pytest.approx(2.0)
    dialog.close()


def test_draft_without_angle_does_not_accept(qapp):
    dialog = DraftDialog(None, unit='degree', title='Edit Taper')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog._angle.setText('2')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.angle_magnitude() == pytest.approx(2.0)
    dialog.close()


def test_a_right_angle_does_not_accept(qapp):
    dialog = DraftDialog(None, unit='degree', title='Edit Taper')
    dialog._angle.setText('90')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog.close()


def test_a_negative_draft_angle_is_accepted(qapp):
    dialog = DraftDialog(
        None, unit='degree', angle=-3.0, title='Edit Taper')
    assert dialog.angle_magnitude() == pytest.approx(-3.0)
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_draft_cancel_is_rejected(qapp):
    dialog = DraftDialog(None, title='Edit Taper')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()


def test_ask_draft_edit_keeps_the_feature_name(qapp, monkeypatch):
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['angle'] = self._angle.text()
        seen['faces'] = self._faces.text()
        seen['direction'] = self._direction.text()
        seen['neutral'] = self._neutral.text()
        self._angle.setText('2')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(DraftDialog, 'exec', fake_exec)
    got = ask_draft_edit(
        None,
        DraftEdit(name='Taper', angle=5.0, angle_unit='degree',
                  faces=('Boss.side_0',), direction='+Z',
                  neutral='Boss.bottom'),
        unit='degree',
    )
    assert seen['title'] == 'Edit Taper'
    assert seen['angle'] == '5.0'
    assert seen['faces'] == 'Boss.side_0'
    assert seen['direction'] == '+Z'
    assert seen['neutral'] == 'Boss.bottom'
    assert got.name == 'Taper'
    assert got.angle == pytest.approx(2.0)
    assert got.angle_unit == 'degree'
    assert got.faces == ('Boss.side_0',)
    assert got.direction == '+Z'
    assert got.neutral == 'Boss.bottom'


def test_ask_draft_place_names_the_face(qapp, monkeypatch):
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['faces'] = self._faces.text()
        seen['direction'] = self._direction.text()
        self._angle.setText('2')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(DraftDialog, 'exec', fake_exec)
    got = ask_draft_place(None, 'Box.side_0', unit='degree')
    assert seen['title'] == 'Draft face'
    assert seen['faces'] == 'Box.side_0'
    assert seen['direction'] == '+Z'
    assert got.face == 'Box.side_0'
    assert got.angle == pytest.approx(2.0)
    assert not got.writes_direction


def test_ask_draft_place_cancel_is_none(qapp, monkeypatch):
    monkeypatch.setattr(
        DraftDialog, 'exec', lambda self: QDialog.DialogCode.Rejected)
    assert ask_draft_place(None, 'Box.side_0') is None


def test_the_shell_form_opens_on_the_existing_thickness(qapp):
    dialog = ShellDialog(
        None, unit='mm', thickness=2.0, openings=('Box.top',),
        title='Edit Skin')
    assert dialog.windowTitle() == 'Edit Skin'
    assert dialog.thickness_magnitude() == pytest.approx(2.0)
    assert dialog.openings() == ('Box.top',)
    dialog.close()


def test_changing_shell_thickness_is_what_write_back_will_see(qapp):
    dialog = ShellDialog(
        None, unit='mm', thickness=2.0, openings=('Box.top',),
        title='Edit Skin')
    dialog._thickness.setText('4')
    assert dialog.thickness_magnitude() == pytest.approx(4.0)
    dialog.close()


def test_changing_shell_openings_is_what_write_back_will_see(qapp):
    dialog = ShellDialog(
        None, unit='mm', thickness=2.0, openings=('Box.top',),
        title='Edit Skin')
    dialog._openings.setText('Box.bottom, Box.side_0')
    assert dialog.openings() == ('Box.bottom', 'Box.side_0')
    dialog.close()


def test_shell_without_thickness_does_not_accept(qapp):
    dialog = ShellDialog(None, unit='mm', title='Edit Skin')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog._thickness.setText('4')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.thickness_magnitude() == pytest.approx(4.0)
    dialog.close()


def test_shell_cancel_is_rejected(qapp):
    dialog = ShellDialog(None, title='Edit Skin')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()


def test_computed_openings_are_disabled(qapp):
    dialog = ShellDialog(
        None, unit='mm', thickness=2.0, openings=('FACES',),
        openings_writable=False, title='Edit Skin')
    assert dialog._openings.isEnabled() is False
    assert dialog.openings() == ()
    assert dialog._openings_note.text() == 'FACES'
    dialog.close()


def test_the_shell_form_names_a_missing_opening(qapp):
    dialog = ShellDialog(
        None, unit='mm', thickness=2.0, openings_writable=False,
        title='Edit Skin')
    assert 'stay put' in dialog._openings_note.text()
    dialog.close()


def test_ask_shell_edit_keeps_the_feature_name(qapp, monkeypatch):
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['thickness'] = self._thickness.text()
        seen['openings'] = self._openings.text()
        self._thickness.setText('4')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ShellDialog, 'exec', fake_exec)
    got = ask_shell_edit(
        None,
        ShellEdit(name='Skin', thickness=2.0, openings=('Box.top',)),
        unit='mm',
    )
    assert seen['title'] == 'Edit Skin'
    assert seen['thickness'] == '2.0'
    assert seen['openings'] == 'Box.top'
    assert got.name == 'Skin'
    assert got.thickness == pytest.approx(4.0)
    assert got.openings == ('Box.top',)
    assert got.face_thickness == ()


def test_ask_shell_place_names_the_face(qapp, monkeypatch):
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['openings'] = self._openings.text()
        seen['writable'] = self._openings.isEnabled()
        self._thickness.setText('2')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ShellDialog, 'exec', fake_exec)
    got = ask_shell_place(None, 'Box.top', unit='mm')
    assert seen['title'] == 'Shell face'
    assert seen['openings'] == 'Box.top'
    assert seen['writable'] is False
    assert got.face == 'Box.top'
    assert got.thickness == pytest.approx(2.0)


def test_ask_shell_place_cancel_is_none(qapp, monkeypatch):
    monkeypatch.setattr(
        ShellDialog, 'exec', lambda self: QDialog.DialogCode.Rejected)
    assert ask_shell_place(None, 'Box.top') is None


def test_shell_accept_empty_thickness_pins_the_sentence(qapp):
    dialog = ShellDialog(None, unit='mm', title='Edit Skin')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.text() == 'Shell needs a thickness in mm.'
    dialog.close()


def test_shell_accept_invalid_thickness_pins_the_sentence(qapp):
    dialog = ShellDialog(None, unit='mm', title='Edit Skin')
    dialog._thickness.setText('0')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.text() == 'Shell needs a thickness in mm.'
    dialog._thickness.setText('nope')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.text() == 'Shell needs a thickness in mm.'
    dialog.close()


def test_override_empty_is_refused(qapp):
    dialog = ShellDialog(None, unit='mm', thickness=2.0)
    dialog._override_thickness.setText('')
    assert dialog.override_thickness_row() is None
    assert dialog._note.text() == OVERRIDE_EMPTY
    assert dialog._note.text() == 'Override thickness is empty.'
    dialog.close()


def test_override_non_numeric_is_refused(qapp):
    dialog = ShellDialog(None, unit='mm', thickness=2.0)
    dialog._override_thickness.setText('thick')
    assert dialog.override_thickness_row() is None
    assert dialog._note.text() == OVERRIDE_NOT_A_NUMBER
    assert dialog._note.text() == 'Override thickness is not a number.'
    dialog.close()


def test_override_zero_or_negative_is_refused(qapp):
    dialog = ShellDialog(None, unit='mm', thickness=2.0)
    dialog._override_thickness.setText('0 mm')
    assert dialog.override_thickness_row() is None
    assert dialog._note.text() == OVERRIDE_NOT_POSITIVE
    assert dialog._note.text() == 'Override thickness must be positive.'
    dialog._override_thickness.setText('-1 mm')
    assert dialog.override_thickness_row() is None
    assert dialog._note.text() == 'Override thickness must be positive.'
    dialog.close()


def test_override_missing_unit_is_refused(qapp):
    dialog = ShellDialog(None, unit='mm', thickness=2.0)
    dialog._override_thickness.setText('3')
    assert dialog.override_thickness_row() is None
    assert dialog._note.text() == OVERRIDE_NEEDS_UNIT
    assert dialog._note.text() == 'Override needs a unit (mm or inch).'
    dialog.close()


def test_three_in_parses_to_inch(qapp):
    dialog = ShellDialog(None, unit='mm', thickness=2.0)
    dialog._override_thickness.setText('3 in')
    dialog.arm_override()
    dialog.preview_hit('Box.bottom')
    assert dialog.face_thickness() == (('Box.bottom', 3.0, 'inch'),)
    dialog._override_thickness.setText('3 m')
    dialog.arm_override()
    dialog.preview_hit('Box.side_0')
    assert dialog.face_thickness() == (
        ('Box.bottom', 3.0, 'inch'),
        ('Box.side_0', 3.0, 'meter'),
    )
    dialog.close()


def test_shell_dialog_literal_pins(qapp):
    dialog = ShellDialog(
        None, unit='mm', thickness=2.0, openings=('Box.top',),
        face_thickness=(('Box.bottom', 0.125, 'inch'),),
        title='Edit Skin')
    assert dialog._add_override.text() == 'Add override'
    assert dialog._remove_override.text() == 'Remove'
    assert dialog._override_list.item(0).text() == 'Box.bottom = 0.125 inch'
    assert dialog.filter_hit('xyz') == NAMED_FACE_REQUIRED
    assert dialog.filter_hit('xyz') == 'Shell takes a named face.'
    dialog.arm_override()
    assert dialog._note.text() == CLICK_TO_OVERRIDE
    assert dialog._note.text() == 'Click a face to add an override.'
    dialog.preview_hit('Box.top')
    assert dialog._note.text() == OPENING_HAS_NO_THICKNESS.format(
        face='Box.top')
    assert dialog._note.text() == (
        "'Box.top' is an opening, so it has no wall thickness.")
    computed = ShellDialog(
        None, unit='mm', thickness=2.0, openings=('FACES',),
        openings_writable=False, title='Edit Skin')
    computed.preview_hit('Box.top')
    assert computed._note.text() == OPENINGS_ARE_COMPUTED
    assert computed._note.text() == (
        'Openings are computed in the file — edit them there.')
    dialog.close()
    computed.close()


def test_the_sweep_form_opens_on_the_existing_length(qapp):
    dialog = SweepDialog(
        None, unit='mm', length=12.0,
        sketch_start='large_end', sketch_end='small_end',
        title='Edit Reducer')
    assert dialog.windowTitle() == 'Edit Reducer'
    assert dialog.length_magnitude() == pytest.approx(12.0)
    assert dialog._start.text() == 'large_end'
    assert dialog._end.text() == 'small_end'
    assert 'stays put' in dialog._spine.text()
    dialog.close()


def test_the_sweep_form_names_a_spine(qapp):
    dialog = SweepDialog(
        None, unit='mm', length=12.0,
        sketch_start='large_end', sketch_end='small_end', spine='elbow',
        title='Edit Elbow')
    assert dialog._spine.text() == 'elbow'
    dialog.close()


def test_the_sweep_form_names_a_missing_section(qapp):
    dialog = SweepDialog(
        None, unit='mm', length=12.0, title='Edit Reducer')
    assert 'stays put' in dialog._start.text()
    assert 'stays put' in dialog._end.text()
    assert 'stays put' in dialog._spine.text()
    dialog.close()


def test_changing_sweep_length_is_what_write_back_will_see(qapp):
    dialog = SweepDialog(
        None, unit='mm', length=12.0, title='Edit Reducer')
    dialog._length.setText('20')
    assert dialog.length_magnitude() == pytest.approx(20.0)
    dialog.close()


def test_sweep_without_length_does_not_accept(qapp):
    dialog = SweepDialog(None, unit='mm', title='Edit Reducer')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog._length.setText('20')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.length_magnitude() == pytest.approx(20.0)
    dialog.close()


def test_sweep_cancel_is_rejected(qapp):
    dialog = SweepDialog(None, title='Edit Reducer')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()


def test_ask_sweep_edit_keeps_the_feature_name(qapp, monkeypatch):
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['length'] = self._length.text()
        seen['start'] = self._start.text()
        seen['end'] = self._end.text()
        seen['spine'] = self._spine.text()
        self._length.setText('20')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(SweepDialog, 'exec', fake_exec)
    got = ask_sweep_edit(
        None,
        SweepEdit(name='Reducer', length=12.0, call_kind='sweep',
                  sketch_start='large_end', sketch_end='small_end',
                  spine='elbow'),
        unit='mm',
    )
    assert seen['title'] == 'Edit Reducer'
    assert seen['length'] == '12'
    assert seen['start'] == 'large_end'
    assert seen['end'] == 'small_end'
    assert seen['spine'] == 'elbow'
    assert got.name == 'Reducer'
    assert got.length == pytest.approx(20.0)
    assert got.call_kind == 'sweep'
    assert got.sketch_start == 'large_end'
    assert got.sketch_end == 'small_end'
    assert got.spine == 'elbow'


def test_the_mirror_form_names_the_seed_and_plane(qapp):
    dialog = MirrorDialog(
        None, feature='Boss1', plane='part.YZ_plane', title='Edit Flip1')
    assert dialog.windowTitle() == 'Edit Flip1'
    assert dialog._feature.text() == 'Boss1'
    assert dialog._plane.text() == 'part.YZ_plane'
    dialog.close()


def test_the_mirror_form_names_a_missing_seed(qapp):
    dialog = MirrorDialog(None, title='Edit Flip1')
    assert 'stays put' in dialog._feature.text()
    assert 'stays put' in dialog._plane.text()
    dialog.close()


def test_mirror_cancel_is_rejected(qapp):
    dialog = MirrorDialog(None, title='Edit Flip1')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()


def test_ask_mirror_edit_keeps_the_feature_name(qapp, monkeypatch):
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['feature'] = self._feature.text()
        seen['plane'] = self._plane.text()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(MirrorDialog, 'exec', fake_exec)
    got = ask_mirror_edit(
        None,
        MirrorEdit(name='Flip1', feature='Boss1', plane='part.YZ_plane'),
    )
    assert seen['title'] == 'Edit Flip1'
    assert seen['feature'] == 'Boss1'
    assert seen['plane'] == 'part.YZ_plane'
    assert got.name == 'Flip1'
    assert got.feature == 'Boss1'
    assert got.plane == 'part.YZ_plane'


def test_the_linear_form_opens_on_the_existing_spacing(qapp):
    dialog = PatternLinearDialog(
        None, unit='mm', spacing=20.0, feature='Cut1',
        direction='+X', count=4, title='Edit HolePattern')
    assert dialog.windowTitle() == 'Edit HolePattern'
    assert dialog.spacing_magnitude() == pytest.approx(20.0)
    assert dialog._feature.text() == 'Cut1'
    assert dialog._direction.text() == '+X'
    assert dialog._count.text() == '4'
    dialog.close()


def test_the_linear_form_names_a_missing_seed(qapp):
    dialog = PatternLinearDialog(
        None, unit='mm', spacing=20.0, title='Edit HolePattern')
    assert 'stays put' in dialog._feature.text()
    assert 'stays put' in dialog._direction.text()
    assert 'stays put' in dialog._count.text()
    dialog.close()


def test_changing_spacing_is_what_write_back_will_see(qapp):
    dialog = PatternLinearDialog(
        None, unit='mm', spacing=20.0, title='Edit HolePattern')
    dialog._spacing.setText('12')
    assert dialog.spacing_magnitude() == pytest.approx(12.0)
    dialog.close()


def test_empty_linear_spacing_refuses_ok(qapp):
    dialog = PatternLinearDialog(
        None, unit='mm', title='Edit HolePattern')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert 'spacing' in dialog._note.text()
    dialog.close()


def test_ask_pattern_linear_edit_keeps_the_feature_name(qapp, monkeypatch):
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['spacing'] = self._spacing.text()
        seen['feature'] = self._feature.text()
        seen['direction'] = self._direction.text()
        seen['count'] = self._count.text()
        self._spacing.setText('12')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(PatternLinearDialog, 'exec', fake_exec)
    got = ask_pattern_linear_edit(
        None,
        PatternLinearEdit(
            name='HolePattern', spacing=20.0, feature='Cut1',
            direction='+X', count=4),
        unit='mm',
    )
    assert seen['title'] == 'Edit HolePattern'
    assert seen['spacing'] == '20'
    assert seen['feature'] == 'Cut1'
    assert seen['direction'] == '+X'
    assert seen['count'] == '4'
    assert got.name == 'HolePattern'
    assert got.spacing == pytest.approx(12.0)
    assert got.feature == 'Cut1'
    assert got.count == 4


def test_the_circular_form_opens_on_the_existing_count(qapp):
    dialog = PatternCircularDialog(
        None, count=6, feature='BoltCut', axis='part.axis.Z',
        angle=360.0, angle_unit='degree', title='Edit BoltPattern')
    assert dialog.windowTitle() == 'Edit BoltPattern'
    assert dialog.count_value() == 6
    assert dialog._feature.text() == 'BoltCut'
    assert dialog._axis.text() == 'part.axis.Z'
    assert '360' in dialog._angle.text()
    dialog.close()


def test_the_circular_form_names_a_missing_seed(qapp):
    dialog = PatternCircularDialog(None, count=6, title='Edit BoltPattern')
    assert 'stays put' in dialog._feature.text()
    assert 'stays put' in dialog._axis.text()
    assert 'stays put' in dialog._angle.text()
    dialog.close()


def test_changing_count_is_what_write_back_will_see(qapp):
    dialog = PatternCircularDialog(
        None, count=6, title='Edit BoltPattern')
    dialog._count.setText('8')
    assert dialog.count_value() == 8
    dialog.close()


def test_count_below_two_refuses_ok(qapp):
    dialog = PatternCircularDialog(
        None, count=6, title='Edit BoltPattern')
    dialog._count.setText('1')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert 'count' in dialog._note.text()
    dialog.close()


def test_ask_pattern_circular_edit_keeps_the_feature_name(qapp, monkeypatch):
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['count'] = self._count.text()
        seen['feature'] = self._feature.text()
        seen['axis'] = self._axis.text()
        self._count.setText('8')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(PatternCircularDialog, 'exec', fake_exec)
    got = ask_pattern_circular_edit(
        None,
        PatternCircularEdit(
            name='BoltPattern', count=6, feature='BoltCut',
            axis='part.axis.Z', angle=360.0),
    )
    assert seen['title'] == 'Edit BoltPattern'
    assert seen['count'] == '6'
    assert seen['feature'] == 'BoltCut'
    assert seen['axis'] == 'part.axis.Z'
    assert got.name == 'BoltPattern'
    assert got.count == 8
    assert got.feature == 'BoltCut'
    assert got.axis == 'part.axis.Z'
