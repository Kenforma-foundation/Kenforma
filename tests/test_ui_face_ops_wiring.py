"""
tests/test_ui_face_ops_wiring.py
================================
Place thicken / offset face / delete face, wired to the window.
Display tier — dialogs are stubbed.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QSettings  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.context_menu import (  # noqa: E402
    FACE_IN_PART, KEY_DELETE_FACE, KEY_OFFSET_FACE, KEY_THICKEN, Target,
)
from kenforma.ui.delete_face_place import DeleteFacePlacement  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.offset_face_place import OffsetFacePlacement  # noqa: E402
from kenforma.part.face_ops import (  # noqa: E402
    DELETE_FACE_VIEWPORT_UNAVAILABLE, DELETE_WOULD_OPEN,
    FACE_OP_EDIT_NO_SPAN, FACE_THICKEN_OUTWARD_ONLY,
)
from kenforma.ui.thicken_place import ThickenPlacement  # noqa: E402
from ._ui_window import closing  # noqa: E402


class Chosen:
    def __init__(self, key):
        self.key = key


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'kenforma.ini'
    store = QSettings(str(settings_file), QSettings.Format.IniFormat)
    monkeypatch.setattr(
        KenformaMainWindow, '_settings', lambda self: store)
    win = KenformaMainWindow()
    yield win
    closing(win, destroy=True)


PART = (
    "from kenforma.units import mm\n"
    "from kenforma.part import Part\n"
    "part = Part(name='box')\n"
)


class TestPlaceThickenWritesTheCall:

    def test_the_context_row_writes_part_thicken(self, window):
        window._editor.setText(PART)
        window._ask_thicken_place = lambda ident: ThickenPlacement(
            face=ident, thickness=2.0)
        window._run_now = lambda: None
        window._act_on_viewport_entry(
            Chosen(KEY_THICKEN),
            Target(FACE_IN_PART, None, 'Box.top'))
        text = window._editor.text()
        assert "part.thicken('Box.top', 2.0 * mm)" in text
        assert 'Placed thicken 2.0 mm on Box.top' in (
            window._statusbar._msg_label.text())

    def test_features_menu_uses_the_selected_face(self, window):
        asked = []
        window._selected_face_identifier = 'Boss.top'
        window._place_thicken_on_face = asked.append
        window._place_thicken_from_menu()
        assert asked == ['Boss.top']

    def test_no_face_says_so(self, window):
        window._selected_face_identifier = ''
        window._place_thicken_on_face()
        assert 'named face' in window._statusbar._msg_label.text()

    def test_cancel_writes_nothing(self, window):
        window._editor.setText(PART)
        window._ask_thicken_place = lambda ident: None
        window._place_thicken_on_face('Box.top')
        assert 'part.thicken(' not in window._editor.text()

    def test_an_assembly_run_refuses(self, window):
        window._editor.setText(PART)
        window._mate_result = type('R', (), {'assembly': object()})()
        window._ask_thicken_place = lambda ident: ThickenPlacement(
            face=ident, thickness=1.0)
        window._place_thicken_on_face('Box.top')
        assert 'part.thicken(' not in window._editor.text()
        assert 'part' in window._statusbar._msg_label.text().lower()


class TestPlaceOffsetFaceWritesTheCall:

    def test_the_context_row_writes_part_offset_face(self, window):
        window._editor.setText(PART)
        window._ask_offset_face_place = lambda ident: OffsetFacePlacement(
            face=ident, distance=2.0)
        window._run_now = lambda: None
        window._act_on_viewport_entry(
            Chosen(KEY_OFFSET_FACE),
            Target(FACE_IN_PART, None, 'Box.top'))
        text = window._editor.text()
        assert "part.offset_face('Box.top', 2.0 * mm)" in text


class TestPlaceDeleteFaceWritesTheCall:

    def test_the_context_row_writes_part_delete_face(self, window):
        window._editor.setText(PART)
        window._ask_delete_face_place = lambda ident: DeleteFacePlacement(
            face=ident)
        window._run_now = lambda: None
        window._act_on_viewport_entry(
            Chosen(KEY_DELETE_FACE),
            Target(FACE_IN_PART, None, 'Box.top'))
        text = window._editor.text()
        assert "part.delete_face('Box.top')" in text

    def test_a_box_cap_delete_shows_the_refusal_and_not_built(self, window):
        window._editor.setText(PART)
        window._ask_delete_face_place = lambda ident: DeleteFacePlacement(
            face=ident)
        refusal = DELETE_WOULD_OPEN.format(face='Box.top')

        def fake_run():
            window._statusbar.show_error(refusal)
            window._mate_result = type('R', (), {
                'success': False, 'part': None, 'assembly': None,
            })()
            gl = getattr(window._viewport, '_gl_widget', None)
            compiler = getattr(gl, '_compiler', None)
            if compiler is not None:
                compiler.last_undrawn = [
                    ('DeleteFace1', 'delete_face',
                     DELETE_FACE_VIEWPORT_UNAVAILABLE),
                ]

        window._run_now = fake_run
        window._place_delete_face_on_face('Box.top')
        text = window._statusbar._msg_label.text()
        assert text == f'✗ {refusal}'
        assert 'built' not in text.lower()
        assert refusal == (
            'Deleting Box.top would open the body; Delete Face only '
            'removes faces its neighbours can close over — use Shell '
            'to open a face.')

    def test_edit_refuses_when_the_replacement_span_is_missing(
            self, window, monkeypatch):
        from kenforma.part import Material, Part
        from kenforma.ui.feature_edit import ThickenEdit
        from kenforma.units import UnitSystem, degree, mm

        part = Part(
            name='box',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        part.extrude(outline, depth=10 * mm, name='Boss')
        part.thicken('Boss.top', 2 * mm, name='Coat')
        source = (
            PART
            + "part.thicken('Boss.top', 2.0 * mm, name='Coat')\n"
        )
        window._editor.setText(source)
        window._last_part = part
        window._selected_feature_name = 'Coat'
        window._ask_thicken_edit = lambda current, unit='mm': ThickenEdit(
            name='Coat', thickness=3.0, unit='mm', faces=('Boss.top',))
        monkeypatch.setattr(
            'kenforma.ui.hole_emit.replacement_span',
            lambda *args, **kwargs: None,
        )
        said = []
        window._statusbar.show_error = said.append
        assert window._edit_feature('Coat') is False
        assert said == [FACE_OP_EDIT_NO_SPAN]
        assert FACE_OP_EDIT_NO_SPAN == (
            'Could not replace the feature call in the source.')
        assert "3.0 * mm" not in window._editor.text()

    def test_flip_is_disabled_for_midplane(self, window):
        from kenforma.ui.thicken_dialog import ThickenDialog

        dialog = ThickenDialog(window, side='midplane')
        assert dialog.side() == 'midplane'
        assert not dialog._flip.isEnabled()
        assert not dialog.flip()
        one = next(i for i in range(dialog._side.count())
                   if dialog._side.itemData(i) == 'one')
        dialog._side.setCurrentIndex(one)
        assert dialog._flip.isEnabled()
        mid = next(i for i in range(dialog._side.count())
                   if dialog._side.itemData(i) == 'midplane')
        dialog._flip.setChecked(True)
        dialog._side.setCurrentIndex(mid)
        assert not dialog._flip.isEnabled()
        assert not dialog.flip()
        dialog.close()

    def test_a_solid_face_disables_midplane_both_and_flip(self, window):
        from PyQt6.QtGui import QStandardItemModel
        from kenforma.ui.thicken_dialog import ThickenDialog

        dialog = ThickenDialog(
            window, face='Boss.top', side='midplane', flip=True,
            host_is_solid_face=True)
        tip = FACE_THICKEN_OUTWARD_ONLY.format(name='Thicken')
        assert dialog.side() == 'one'
        assert not dialog.flip()
        assert not dialog._flip.isEnabled()
        assert dialog._flip.toolTip() == tip
        assert dialog._note.text() == tip
        model = dialog._side.model()
        assert isinstance(model, QStandardItemModel)
        for i in range(dialog._side.count()):
            item = model.item(i)
            key = dialog._side.itemData(i)
            if key in ('midplane', 'both'):
                assert not item.isEnabled()
                assert item.toolTip() == tip
            else:
                assert item.isEnabled()
        dialog.close()

    def test_hover_does_not_show_built_after_a_refused_run(self, window):
        window._mate_result = type('R', (), {
            'success': False, 'part': None, 'assembly': None,
        })()
        window._statusbar.show_error('Deleting Box.top would open the body')
        gl = getattr(window._viewport, '_gl_widget', None)
        compiler = getattr(gl, '_compiler', None)
        if compiler is not None:
            compiler.last_undrawn = [
                ('Open', 'delete_face', DELETE_FACE_VIEWPORT_UNAVAILABLE),
            ]
        window._note_viewport_omit('Open')
        text = window._statusbar._msg_label.text()
        assert 'built' not in text.lower()
        assert 'would open' in text
