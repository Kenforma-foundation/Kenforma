"""
tests/test_ui_hole_wiring.py
============================
Place hole, wired to the window. Display tier.

The dialog is stubbed: this file checks that choosing the row writes
``part.hole`` on the face under the cursor, and that Features ▸ Hole
uses the same path.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.context_menu import KEY_PLACE_HOLE, FACE_IN_PART, Target
from kenforma.ui.hole_place import HolePlacement
from kenforma.ui.mainwindow import KenformaMainWindow
from ._ui_window import closing

pytestmark = pytest.mark.display


class Chosen:
    def __init__(self, key):
        self.key = key


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    win = KenformaMainWindow()
    yield win
    closing(win, destroy=True)


class TestPlaceHoleWritesTheCall:

    def test_the_context_row_writes_part_hole(self, window):
        window._editor.setText(
            'from kenforma.units import mm\n'
            'from kenforma.part import Part\n'
            "part = Part(name='plate')\n"
        )
        window._ask_hole_placement = lambda ident: HolePlacement(
            face=ident, kind='simple', size='M8', through=True)
        window._face_is_sectionable = lambda ident: True
        window._run_now = lambda: None
        window._act_on_viewport_entry(
            Chosen(KEY_PLACE_HOLE),
            Target(FACE_IN_PART, None, 'Slab.top'))
        text = window._editor.text()
        assert 'part.hole(' in text
        assert "plane_from_face('Slab.top')" in text
        assert 'hand=' not in text.split('part.hole(')[1]
        assert 'Placed simple M8 hole' in window._statusbar._msg_label.text()

    def test_a_tapped_left_writes_hand(self, window):
        window._editor.setText(
            'from kenforma.units import mm\n'
            'from kenforma.part import Part\n'
            "part = Part(name='plate')\n"
        )
        window._ask_hole_placement = lambda ident: HolePlacement(
            face=ident, kind='tapped', size='M8', through=False,
            depth=12.0, thread='M8x1', hand='left')
        window._face_is_sectionable = lambda ident: True
        window._run_now = lambda: None
        window._act_on_viewport_entry(
            Chosen(KEY_PLACE_HOLE),
            Target(FACE_IN_PART, None, 'Slab.top'))
        text = window._editor.text()
        assert "kind='tapped'" in text
        assert "hand='left'" in text
        assert 'Placed tapped M8 hole' in window._statusbar._msg_label.text()

    def test_features_menu_uses_the_selected_face(self, window):
        asked = []
        window._selected_face_identifier = 'Boss.top'
        window._place_hole_on_face = asked.append
        window._place_hole_from_menu()
        assert asked == ['Boss.top']

    def test_no_face_says_so(self, window):
        window._selected_face_identifier = ''
        window._place_hole_on_face()
        assert 'planar face' in window._statusbar._msg_label.text()

    def test_the_shared_keys_stay_and_the_labels_say_wizard(self, window):
        from kenforma.ui.primary_chrome import PALETTE_COMMANDS

        hole = next(spec for spec in PALETTE_COMMANDS if spec.key == 'hole')
        assert hole.title == 'Hole Wizard'
        assert 'wizard' in hole.keywords
        assert window._hole_action.text().replace('&', '') == 'Hole Wizard'
        assert window._hole_action.toolTip() == 'Hole Wizard'
        assert KEY_PLACE_HOLE == 'place_hole'

    @pytest.mark.xdist_group('real_display_focus')
    def test_esc_cancel_and_close_uninstall_the_pick_session(self, window):
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        from PyQt6.QtWidgets import QDialogButtonBox

        from kenforma.ui.pick_session import active
        from kenforma.ui.picking import FacePick

        window._editor.setText(
            'from kenforma.units import mm\n'
            'from kenforma.part import Part\n'
            "part = Part(name='plate')\n"
        )
        reported = []
        window._report_face_identifier = reported.append

        def open_and_leave(leave):
            reported.clear()
            window._ask_hole_placement('Slab.top')
            dialog = active().owner
            leave(dialog)
            assert active() is None
            window._on_face_selected(FacePick('plate', 'Slab.top'))
            assert reported == [FacePick('plate', 'Slab.top')]

        def by_escape(dialog):
            QTest.keyClick(dialog, Qt.Key.Key_Escape)

        def by_cancel(dialog):
            box = dialog.findChild(QDialogButtonBox)
            box.button(QDialogButtonBox.StandardButton.Cancel).click()

        def by_close(dialog):
            dialog.close()

        open_and_leave(by_escape)
        open_and_leave(by_cancel)
        open_and_leave(by_close)

    def test_a_live_session_adds_the_clicked_point_in_file_units(self, window):
        from kenforma.color import ColorRegistry
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.gpu.face_pick import PickResult
        from kenforma.part import Material, Part
        from kenforma.ui.hole_place import world_on_face
        from kenforma.ui.pick_session import active, close_for_run
        from kenforma.ui.picking import FacePick
        from kenforma.ui.sketch_on_plane import frame_from_face
        from kenforma.units import UnitSystem, mm

        part = Part(name='box', units=UnitSystem('mm', 'degree'),
                    material=Material.aluminum(), registry=ColorRegistry())

        @part.sketch(part.XY_plane, name='rect')
        def rect(sk):
            a = sk.point(-20 * mm, -15 * mm, name='a')
            b = sk.point(20 * mm, -15 * mm, name='b')
            c = sk.point(20 * mm, 15 * mm, name='c')
            d = sk.point(-20 * mm, 15 * mm, name='d')
            sk.line(a, b, name='ab')
            sk.line(b, c, name='bc')
            sk.line(c, d, name='cd')
            sk.line(d, a, name='da')
            return sk

        part.extrude(rect, depth=10 * mm, name='Slab')
        window._editor.setText(
            'from kenforma.units import mm\n'
            'from kenforma.part import Part\n'
            "part = Part(name='box')\n"
        )
        window._last_part = part
        window._run_now = lambda: None
        frame = frame_from_face(named_face_frame(part, 'Slab.top'))
        world = world_on_face(frame, 0.004, 0.002)
        window._ask_hole_placement('Slab.top')
        dialog = active().owner
        window._viewport._last_pick_result = PickResult(
            instance_index=0, instance_name='box', face='Slab.top',
            point=world)
        window._on_face_selected(FacePick('box', 'Slab.top', point=world))
        assert dialog._points == [(4.0, 2.0)]
        window._on_face_selected(FacePick('box', 'Slab.top'))
        assert dialog._points == [(4.0, 2.0)]
        close_for_run()

    def test_a_side_face_frame_agrees_and_the_hole_axis_hits_the_point(
            self, window):
        from kenforma.color import ColorRegistry
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.gpu.face_pick import PickResult
        from kenforma.part import Material, Part
        from kenforma.ui.hole_emit import apply_placement
        from kenforma.ui.hole_place import world_on_face
        from kenforma.ui.pick_session import active, close_for_run
        from kenforma.ui.picking import FacePick
        from kenforma.ui.sketch_on_plane import frame_from_face
        from kenforma.units import UnitSystem, execute_kenforma_source, mm

        part = Part(name='box', units=UnitSystem('mm', 'degree'),
                    material=Material.aluminum(), registry=ColorRegistry())

        @part.sketch(part.XY_plane, name='rect')
        def rect(sk):
            a = sk.point(-20 * mm, -15 * mm, name='a')
            b = sk.point(20 * mm, -15 * mm, name='b')
            c = sk.point(20 * mm, 15 * mm, name='c')
            d = sk.point(-20 * mm, 15 * mm, name='d')
            sk.line(a, b, name='ab')
            sk.line(b, c, name='bc')
            sk.line(c, d, name='cd')
            sk.line(d, a, name='da')
            return sk

        part.extrude(rect, depth=10 * mm, name='Slab')
        face = named_face_frame(part, 'Slab.side_0')
        sketch = frame_from_face(face)
        plane_frame = sketch_plane_frame(part.plane_from_face('Slab.side_0'))
        for index in range(3):
            assert abs(sketch.origin[index] - plane_frame.origin[index]) < 1e-9
            assert abs(sketch.ax_x[index] - plane_frame.ax_x[index]) < 1e-9
            assert abs(sketch.ax_y[index] - plane_frame.ax_y[index]) < 1e-9
            assert abs(sketch.normal[index] - plane_frame.normal[index]) < 1e-9
        assert sketch.normal[1] < 0
        window._last_part = part
        window._editor.setText(
            'from kenforma.units import UnitSystem, mm\n'
            'from kenforma.part import Part, Material\n'
            'from kenforma.color import ColorRegistry\n'
            "part = Part(name='box', units=UnitSystem('mm', 'degree'), "
            'material=Material.aluminum(), registry=ColorRegistry())\n'
            '@part.sketch(part.XY_plane, name="rect")\n'
            'def rect(sk):\n'
            '    a = sk.point(-20 * mm, -15 * mm, name="a")\n'
            '    b = sk.point(20 * mm, -15 * mm, name="b")\n'
            '    c = sk.point(20 * mm, 15 * mm, name="c")\n'
            '    d = sk.point(-20 * mm, 15 * mm, name="d")\n'
            '    sk.line(a, b, name="ab")\n'
            '    sk.line(b, c, name="bc")\n'
            '    sk.line(c, d, name="cd")\n'
            '    sk.line(d, a, name="da")\n'
            '    return sk\n'
            "part.extrude(rect, depth=10 * mm, name='Slab')\n"
        )
        world = world_on_face(sketch, -0.004, 0.003)
        window._ask_hole_placement('Slab.side_0')
        dialog = active().owner
        window._viewport._last_pick_result = PickResult(
            instance_index=0, instance_name='box', face='Slab.side_0',
            point=world)
        hit = window._hole_wizard_hit(FacePick(
            'box', 'Slab.side_0', point=world))
        dialog.preview_hit(hit)
        placement = dialog.placement()
        close_for_run()
        written = apply_placement(window._editor.text(), placement)
        ran = execute_kenforma_source(written.text)
        built = ran['part']
        node = next(
            feature for feature in built._features
            if feature.kind == 'cut_extrude' and feature.params.get('hole_kind'))
        sketch_node = next(
            feature for feature in built._features
            if feature.kind == 'sketch' and feature.name == f'{node.name}_sk')
        point = next(
            entity for entity in sketch_node.params['sketch']._entities
            if entity.name.endswith('_ctr'))
        landed = world_on_face(
            sketch_plane_frame(built.plane_from_face('Slab.side_0')),
            point.x, point.y)
        assert all(abs(landed[i] - world[i]) < 1e-6 for i in range(3))

    def test_cancel_writes_nothing(self, window):
        window._editor.setText('from kenforma.part import Part\npart = Part()\n')
        window._ask_hole_placement = lambda ident: None
        window._face_is_sectionable = lambda ident: True
        window._place_hole_on_face('Slab.top')
        assert 'part.hole(' not in window._editor.text()
