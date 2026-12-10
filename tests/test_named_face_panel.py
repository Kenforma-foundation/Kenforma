"""
tests/test_named_face_panel.py
==============================
Widget-tier tests for the Named faces inspector.

Everything here needs a Qt6 stack, so the whole file carries the
``display`` marker and the ``require_qt()`` guard — the cloud python
jobs deselect it, the hardware runner (QT_QPA_PLATFORM=offscreen on
Andrew's laptop) runs it. The list logic itself is tested without Qt in
``tests/test_named_face_model.py``.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt, require_qt

# Guards the submodules, not just the PyQt6 package: the C extensions are
# what dlopen the system Qt libraries, and a pip PyQt6 without libEGL
# imports at the top level and then fails right here. See tests/_qt.py.
require_qt()

from PyQt6.QtCore import Qt                                  # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.units import UnitSystem, inch, degree          # noqa: E402
from kenforma.part import Part, Material                     # noqa: E402
from kenforma.ui.named_face_model import COLUMNS             # noqa: E402
from kenforma.ui.named_face_panel import NamedFacePanel      # noqa: E402

#: Qt widgets, no OpenGL context needed.
pytestmark = pytest.mark.display

_ALIAS_COL = COLUMNS.index('alias')
_ID_COL    = COLUMNS.index('id')


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(scope='module')
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def boxed_part():
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='panel_fixture', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='boss_sk')
    def boss_sk(sk):
        sk.polyline([
            (0 * inch, 0 * inch),
            (2 * inch, 0 * inch),
            (2 * inch, 1 * inch),
            (0 * inch, 1 * inch),
        ])
        return sk
    part.extrude(boss_sk, depth=0.5 * inch, name='Boss1')
    return part


@pytest.fixture
def panel(qapp):
    p = NamedFacePanel()
    yield p
    p.deleteLater()


@pytest.fixture
def loaded(panel, boxed_part):
    panel.load_part(boxed_part)
    return panel


def _items(panel):
    tree = panel._tree
    return [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]


def _ids(panel):
    return [it.text(_ID_COL) for it in _items(panel)]


def _item_for(panel, identifier):
    return next(it for it in _items(panel) if it.text(_ID_COL) == identifier)


# ── Listing ───────────────────────────────────────────────────────────────────

class TestListing:

    def test_empty_panel_lists_nothing(self, panel):
        assert _ids(panel) == []
        assert 'no named faces' in panel._header.text()

    def test_load_part_lists_every_named_face(self, loaded, boxed_part):
        assert set(_ids(loaded)) == \
            {f.identifier for f in boxed_part.all_named_faces()}

    def test_columns_carry_id_kind_feature_and_status(self, loaded):
        item = _item_for(loaded, 'Boss1.top')
        assert item.text(_ID_COL) == 'Boss1.top'
        assert item.text(COLUMNS.index('kind')) == 'planar'
        assert item.text(COLUMNS.index('feature')) == 'Boss1'
        assert item.text(COLUMNS.index('status')) == 'active'

    def test_header_reports_the_count(self, loaded, boxed_part):
        assert f'{len(boxed_part.all_named_faces())} faces' in \
            loaded._header.text()

    def test_clear_empties_the_tree(self, loaded):
        loaded.clear()
        assert _ids(loaded) == []
        assert 'no named faces' in loaded._header.text()

    def test_reload_after_a_rebuild_replaces_the_rows(self, loaded, boxed_part):
        before = len(_ids(loaded))

        @boxed_part.sketch(boxed_part.XY_plane, name='second_sk')
        def second_sk(sk):
            sk.polyline([
                (3 * inch, 0 * inch),
                (4 * inch, 0 * inch),
                (4 * inch, 1 * inch),
                (3 * inch, 1 * inch),
            ])
            return sk
        boxed_part.extrude(second_sk, depth=0.25 * inch, name='Boss2')

        loaded.load_part(boxed_part)
        assert len(_ids(loaded)) > before
        assert any(i.startswith('Boss2.') for i in _ids(loaded))


# ── Filtering ─────────────────────────────────────────────────────────────────

class TestFilterBox:

    def test_typing_in_the_filter_box_narrows_the_tree(self, loaded):
        loaded._filter_box.setText('top')
        assert _ids(loaded) == ['Boss1.top']

    def test_clearing_the_filter_restores_every_row(self, loaded):
        full = len(_ids(loaded))
        loaded._filter_box.setText('top')
        loaded._filter_box.setText('')
        assert len(_ids(loaded)) == full

    def test_filter_survives_a_reload(self, loaded, boxed_part):
        loaded._filter_box.setText('top')
        loaded.load_part(boxed_part)
        assert _ids(loaded) == ['Boss1.top']

    def test_header_reports_the_filtered_count(self, loaded, boxed_part):
        loaded._filter_box.setText('top')
        total = len(boxed_part.all_named_faces())
        assert f'1 of {total} faces' in loaded._header.text()


# ── Sorting ───────────────────────────────────────────────────────────────────

class TestHeaderSorting:

    def test_clicking_a_header_sorts_by_that_column(self, loaded):
        loaded._on_header_clicked(COLUMNS.index('kind'))
        assert loaded.model.sort_column == 'kind'
        assert _ids(loaded)[0] in ('Boss1.bottom', 'Boss1.top')

    def test_clicking_the_same_header_twice_reverses(self, loaded):
        loaded._on_header_clicked(_ID_COL)
        first = _ids(loaded)
        loaded._on_header_clicked(_ID_COL)
        assert _ids(loaded) == list(reversed(first))

    def test_out_of_range_sections_are_ignored(self, loaded):
        loaded._on_header_clicked(99)
        assert loaded.model.sort_column == 'id'


# ── Copying the face id ───────────────────────────────────────────────────────

class TestCopy:

    def test_double_click_copies_the_id_to_the_clipboard(self, loaded, qapp):
        item = _item_for(loaded, 'Boss1.top')
        loaded._on_item_double_clicked(item, _ID_COL)
        assert QApplication.clipboard().text() == 'Boss1.top'

    def test_double_click_emits_face_id_copied(self, loaded):
        seen = []
        loaded.face_id_copied.connect(seen.append)
        loaded._on_item_double_clicked(_item_for(loaded, 'Boss1.bottom'), _ID_COL)
        assert seen == ['Boss1.bottom']

    def test_copy_announces_itself_on_the_status_bar(self, loaded):
        messages = []
        loaded.status_message.connect(messages.append)
        loaded.copy_identifier('Boss1.top')
        assert messages and 'Boss1.top' in messages[0]

    def test_double_click_on_the_alias_cell_does_not_copy(self, loaded, qapp):
        QApplication.clipboard().setText('untouched')
        loaded._on_item_double_clicked(_item_for(loaded, 'Boss1.top'), _ALIAS_COL)
        assert QApplication.clipboard().text() == 'untouched'

    def test_copying_nothing_is_a_no_op(self, loaded):
        seen = []
        loaded.face_id_copied.connect(seen.append)
        loaded.copy_identifier(None)
        loaded.copy_identifier('')
        assert seen == []


# ── Inline rename ─────────────────────────────────────────────────────────────

class TestRename:

    def test_editing_the_alias_cell_calls_rename_face(self, loaded, boxed_part):
        item = _item_for(loaded, 'Boss1.top')
        item.setText(_ALIAS_COL, 'mounting_face')
        assert boxed_part.aliases().get('mounting_face') == 'Boss1.top'

    def test_rename_re_lists_with_the_new_alias(self, loaded):
        _item_for(loaded, 'Boss1.top').setText(_ALIAS_COL, 'mounting_face')
        assert _item_for(loaded, 'Boss1.top').text(_ALIAS_COL) == 'mounting_face'

    def test_rename_reports_the_persistence_caveat(self, loaded):
        messages = []
        loaded.status_message.connect(messages.append)
        _item_for(loaded, 'Boss1.top').setText(_ALIAS_COL, 'mounting_face')
        assert messages and 'rename_face' in messages[0]

    def test_rename_uses_the_shared_scratchpad_wording(self, loaded):
        """Round seven: all three scratchpad panels say the same thing.
        See kenforma.ui.scratchpad and tests/test_ui_scratchpad.py."""
        from kenforma.ui.scratchpad import session_only
        messages = []
        loaded.status_message.connect(messages.append)
        _item_for(loaded, 'Boss1.top').setText(_ALIAS_COL, 'mounting_face')
        assert session_only() in messages[0]

    def test_clearing_an_alias_says_it_is_session_only(self, loaded):
        """Clearing is a scratchpad edit too -- the next run brings the
        alias back if the file sets it -- and used to say nothing."""
        from kenforma.ui.scratchpad import session_only
        _item_for(loaded, 'Boss1.top').setText(_ALIAS_COL, 'mounting_face')
        messages = []
        loaded.status_message.connect(messages.append)
        _item_for(loaded, 'Boss1.top').setText(_ALIAS_COL, '')
        assert messages and session_only() in messages[0]

    def test_rename_emits_alias_changed(self, loaded):
        seen = []
        loaded.alias_changed.connect(lambda i, a: seen.append((i, a)))
        _item_for(loaded, 'Boss1.top').setText(_ALIAS_COL, 'mounting_face')
        assert seen == [('Boss1.top', 'mounting_face')]

    def test_clearing_the_alias_cell_clears_the_alias(self, loaded, boxed_part):
        _item_for(loaded, 'Boss1.top').setText(_ALIAS_COL, 'mounting_face')
        _item_for(loaded, 'Boss1.top').setText(_ALIAS_COL, '')
        assert boxed_part.aliases() == {}

    def test_setting_the_same_alias_again_is_a_no_op(self, loaded):
        _item_for(loaded, 'Boss1.top').setText(_ALIAS_COL, 'mounting_face')
        messages = []
        loaded.status_message.connect(messages.append)
        _item_for(loaded, 'Boss1.top').setText(_ALIAS_COL, 'mounting_face')
        assert messages == []

    def test_a_filtered_list_still_renames_the_right_face(self, loaded, boxed_part):
        loaded._filter_box.setText('bottom')
        _item_for(loaded, 'Boss1.bottom').setText(_ALIAS_COL, 'base')
        assert boxed_part.aliases().get('base') == 'Boss1.bottom'


class TestRenameValidation:

    def _reject(self, panel, identifier, alias):
        errors = []
        panel.error_message.connect(errors.append)
        _item_for(panel, identifier).setText(_ALIAS_COL, alias)
        return errors

    def test_a_dotted_alias_is_rejected_to_the_status_bar(self, loaded, boxed_part):
        errors = self._reject(loaded, 'Boss1.top', 'has.dots')
        assert errors, 'the registry error must reach the status bar'
        assert 'has.dots' in errors[0]
        assert boxed_part.aliases() == {}

    def test_a_reserved_identifier_shape_is_rejected(self, loaded, boxed_part):
        errors = self._reject(loaded, 'Boss1.top', 'extrude_0')
        assert errors
        assert boxed_part.aliases() == {}

    def test_an_alias_already_in_use_is_rejected(self, loaded, boxed_part):
        _item_for(loaded, 'Boss1.top').setText(_ALIAS_COL, 'seat')
        errors = self._reject(loaded, 'Boss1.bottom', 'seat')
        assert errors
        assert boxed_part.aliases() == {'seat': 'Boss1.top'}

    def test_a_rejected_rename_reverts_the_cell(self, loaded):
        self._reject(loaded, 'Boss1.top', 'has.dots')
        assert _item_for(loaded, 'Boss1.top').text(_ALIAS_COL) == ''

    def test_a_rejected_rename_keeps_the_previous_alias_in_the_cell(self, loaded):
        _item_for(loaded, 'Boss1.top').setText(_ALIAS_COL, 'seat')
        self._reject(loaded, 'Boss1.top', 'has.dots')
        assert _item_for(loaded, 'Boss1.top').text(_ALIAS_COL) == 'seat'

    def test_renaming_with_no_part_reports_rather_than_crashes(self, loaded):
        # Defensive: a stale panel whose Part went away must complain to
        # the status bar, not raise inside a Qt signal handler.
        loaded._part = None
        errors = []
        loaded.error_message.connect(errors.append)
        _item_for(loaded, 'Boss1.top').setText(_ALIAS_COL, 'seat')
        assert errors and 'No part loaded' in errors[0]
        assert _item_for(loaded, 'Boss1.top').text(_ALIAS_COL) == ''


# ── Non-active faces ──────────────────────────────────────────────────────────

class TestNonActiveFaces:

    def test_an_interior_face_is_shown_with_its_status(self, panel,
                                                       boxed_part):
        # INTERIOR rather than the retired SPLIT (2026-09-09): the claim
        # is that a non-ACTIVE face still shows its real status in the
        # panel, and INTERIOR is one the propagators actually assign.
        from kenforma.geometry import FaceStatus
        boxed_part._face_registry.transition('Boss1.top',
                                             FaceStatus.INTERIOR, 'Cut1')
        panel.load_part(boxed_part)
        item = _item_for(panel, 'Boss1.top')
        assert item.text(COLUMNS.index('status')) == 'interior'

    def test_a_removed_face_is_not_hidden(self, panel, boxed_part):
        from kenforma.geometry import FaceStatus
        boxed_part._face_registry.transition('Boss1.bottom',
                                             FaceStatus.REMOVED, 'Cut1')
        panel.load_part(boxed_part)
        assert 'Boss1.bottom' in _ids(panel)


# ── Widget plumbing ───────────────────────────────────────────────────────────

class TestPlumbing:

    def test_only_the_alias_column_can_be_edited(self, loaded):
        item = _item_for(loaded, 'Boss1.top')
        assert bool(item.flags() & Qt.ItemFlag.ItemIsEditable)
        # Edits are driven from an explicit gesture, never from selection.
        from PyQt6.QtWidgets import QAbstractItemView
        triggers = loaded._tree.editTriggers()
        assert triggers & QAbstractItemView.EditTrigger.DoubleClicked
        assert not (triggers & QAbstractItemView.EditTrigger.SelectedClicked)

    def test_selected_identifier_reflects_the_current_row(self, loaded):
        loaded._tree.setCurrentItem(_item_for(loaded, 'Boss1.top'))
        assert loaded.selected_identifier() == 'Boss1.top'

    def test_selected_identifier_is_none_when_empty(self, panel):
        assert panel.selected_identifier() is None

    def test_the_model_is_exposed_for_callers(self, loaded):
        assert loaded.model.sort_column == 'id'
        assert len(loaded.model) > 0


# ── Main-window wiring ────────────────────────────────────────────────────────

class TestMainWindowWiring:
    """The dock, its View-menu toggle, and the refresh/clear rules are
    contract, so assert the symbols exist. Constructing the window needs
    the full editor + OpenGL stack, so these stay structural."""

    def test_mainwindow_declares_the_dock_hooks(self):
        # KenformaMainWindow builds the editor, which needs
        # PyQt6-QScintilla -- a separate distribution. See tests/_qt.py.
        require_editor_qt(allow_module_level=False)
        from kenforma.ui.mainwindow import KenformaMainWindow
        for name in ('_setup_named_face_dock', '_update_named_faces',
                     '_reload_named_faces',
                     '_remember_named_face_visibility'):
            assert callable(getattr(KenformaMainWindow, name, None)), name

    def test_update_named_faces_clears_on_failure_and_assembly(self):
        """A failed run or an assembly result must empty the list — neither
        has a single Part whose registry the panel could describe."""
        # KenformaMainWindow builds the editor, which needs
        # PyQt6-QScintilla -- a separate distribution. See tests/_qt.py.
        require_editor_qt(allow_module_level=False)
        from kenforma.ui.mainwindow import KenformaMainWindow

        class FakeResult:
            def __init__(self, part=None, assembly=None, success=True):
                self.part = part
                self.assembly = assembly
                self.success = success

        class FakePanel:
            def __init__(self):
                self.loaded = None
                self.cleared = 0
            def load_part(self, part):
                self.loaded = part
            def clear(self):
                self.cleared += 1

        class Stub:
            _update_named_faces = KenformaMainWindow._update_named_faces

            def __init__(self):
                self.draft_refreshed = 0

            def _refresh_draft_analysis(self):
                # #3759 left this call on _update_named_faces; the
                # structural Stub has no overlay to rebuild.
                self.draft_refreshed += 1

        stub = Stub()
        stub._named_face_panel = FakePanel()

        stub._update_named_faces(FakeResult(part='PART'))
        assert stub._named_face_panel.loaded == 'PART'
        assert stub.draft_refreshed == 1

        stub._update_named_faces(FakeResult(part='PART', success=False))
        assert stub._named_face_panel.cleared == 1
        assert stub.draft_refreshed == 2

        stub._update_named_faces(FakeResult(part='PART', assembly='ASM'))
        assert stub._named_face_panel.cleared == 2
        assert stub.draft_refreshed == 3

        stub._update_named_faces(FakeResult(part=None))
        assert stub._named_face_panel.cleared == 3
        assert stub.draft_refreshed == 4
