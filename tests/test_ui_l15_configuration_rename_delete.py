"""
Batch L15 #2 — Configurations dock Rename… / Delete.

``apply_rename`` / ``apply_remove`` rewrite the shipped public
calls. The dock live menu offers Rename… and Delete after Design
Table… and Part Properties…. ``context_menu()`` stays Activate /
Add….
"""

from __future__ import annotations

import os

import pytest

from kenforma.part.configuration import (
    CONFIGURATION_ACTIVE_LOCKED,
    CONFIGURATION_DEFAULT_LOCKED,
    CONFIGURATION_EMPTY_NAME,
    CONFIGURATION_EXISTS,
    DEFAULT_CONFIGURATION_NAME,
)
from kenforma.runner import KenformaRunner
from kenforma.ui.configuration_emit import (
    REMOVE_COPIED,
    REMOVE_TABLE,
    RENAME_ATTRS,
    RENAME_DEFAULT,
    RENAME_NOT_FOUND,
    RENAME_NOT_LITERAL_FIX,
    RENAME_TABLE,
    SET_OVERRIDE_ATTR,
    apply_remove,
    apply_rename,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')


_BODY = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='boss_profile')
def boss_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(boss_profile, depth=10.0 * mm, name='Boss')
part.fillet(part.named_face('Boss.top'), radius=1.0 * mm, name='Fillet1')
"""

_HOST = _BODY + """\
part.add_configuration('Thin')
part.set_override('Thin', 'Boss', 'depth', 2 * mm)
part.configure('Thin', suppress=['Fillet1'])
part.set_active_configuration('Thin')
"""

_HOST_RENAMED = _BODY + """\
part.add_configuration('Slim')
part.set_override('Slim', 'Boss', 'depth', 2 * mm)
part.configure('Slim', suppress=['Fillet1'])
part.set_active_configuration('Slim')
"""

_HOST_DEFAULT_ACTIVE = _HOST + "part.set_active_configuration('Default')\n"

_HOST_REMOVED = _BODY + "part.set_active_configuration('Default')\n"

_COPIED = _BODY + """\
part.add_configuration('Thin')
part.add_configuration('Wide', copy_from='Thin')
"""

_COPIED_TWO = _BODY + """\
part.add_configuration('Thin')
part.add_configuration('Wide', copy_from='Thin')
part.add_configuration('Extra', copy_from='Thin')
"""

_COPIED_BASE = _BODY + """\
part.add_configuration('Base')
part.add_configuration('Wide', copy_from='Base')
"""

_COPIED_APOSTROPHE = _BODY + """\
part.add_configuration("O'Brien")
part.add_configuration('Wide', copy_from="O'Brien")
"""

_COPIED_APOSTROPHE_TWO = _BODY + """\
part.add_configuration('Base')
part.add_configuration("O'Brien", copy_from='Base')
part.add_configuration('Wide', copy_from='Base')
"""

_COPIED_DOUBLE_QUOTE = _BODY + """\
part.add_configuration('Base')
part.add_configuration('say "hi"', copy_from='Base')
"""

REMOVE_COPIED_WIDE = (
    "Configuration 'Wide' is copied from 'Thin'. "
    "Delete 'Wide' first."
)
REMOVE_COPIED_TWO = (
    "Configurations 'Wide' and 'Extra' are copied from 'Thin'. "
    "Delete 'Wide' and 'Extra' first."
)
REMOVE_COPIED_BASE_WIDE = (
    "Configuration 'Wide' is copied from 'Base'. "
    "Delete 'Wide' first."
)

_TABLE = _BODY + """\
part.add_configuration('Thin')
part.design_table([])
"""

_NESTED = _BODY + """\
part.add_configuration('Thin')
if True:
    part.set_override('Thin', 'Boss', 'depth', 2 * mm)
"""

_NOT_LITERAL = _BODY + """\
part.add_configuration('Thin')
cfg = 'Thin'
part.set_override(cfg, 'Boss', 'depth', 2 * mm)
"""

_NO_ADD = _BODY + """\
part.set_override('Thin', 'Boss', 'depth', 2 * mm)
"""

_EXISTS = _BODY + """\
part.add_configuration('Thin')
part.add_configuration('Slim')
"""


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def test_apply_rename_rewrites_every_thin_literal():
    before = _HOST
    edit = apply_rename(_HOST, 'Thin', 'Slim')
    assert isinstance(edit, SourceEdit)
    assert edit.text == _HOST_RENAMED
    assert edit.summary == 'Renamed configuration Thin to Slim.'
    assert _HOST == before
    part = _run(edit.text)
    names = tuple(part.configurations)
    assert 'Slim' in names
    assert 'Thin' not in names
    assert names == (DEFAULT_CONFIGURATION_NAME, 'Slim')


def test_apply_remove_drops_four_statements_when_default_is_active():
    before = _HOST_DEFAULT_ACTIVE
    edit = apply_remove(_HOST_DEFAULT_ACTIVE, 'Thin')
    assert isinstance(edit, SourceEdit)
    assert edit.text == _HOST_REMOVED
    assert edit.summary == 'Deleted configuration Thin.'
    assert _HOST_DEFAULT_ACTIVE == before
    part = _run(edit.text)
    assert 'Thin' not in part.configurations
    assert part.active_configuration == DEFAULT_CONFIGURATION_NAME


def test_apply_rename_refusals_are_exact_and_byte_equal():
    before = _HOST
    refused = apply_rename(_HOST, 'Default', 'Slim')
    assert isinstance(refused, Refusal)
    assert refused.message == RENAME_DEFAULT
    assert refused.message == (
        "The 'Default' configuration cannot be renamed. Add… a copy instead."
    )
    assert _HOST == before

    refused = apply_rename(_HOST, 'Thin', '')
    assert isinstance(refused, Refusal)
    assert refused.message == CONFIGURATION_EMPTY_NAME
    assert refused.message == 'Configuration name must be non-empty.'
    assert _HOST == before

    refused = apply_rename(_HOST, 'Thin', '   ')
    assert isinstance(refused, Refusal)
    assert refused.message == CONFIGURATION_EMPTY_NAME
    assert _HOST == before

    refused = apply_rename(_EXISTS, 'Thin', 'Slim')
    assert isinstance(refused, Refusal)
    assert refused.message == CONFIGURATION_EXISTS.format(name='Slim')
    assert refused.message == "Configuration 'Slim' already exists."
    assert _EXISTS == _BODY + (
        "part.add_configuration('Thin')\n"
        "part.add_configuration('Slim')\n"
    )

    no_add = _NO_ADD
    refused = apply_rename(no_add, 'Thin', 'Slim')
    assert isinstance(refused, Refusal)
    assert refused.message == RENAME_NOT_FOUND.format(name='Thin')
    assert refused.message == (
        "No add_configuration('Thin') line was found to rename."
    )
    assert no_add == _NO_ADD

    nested_before = _NESTED
    refused = apply_rename(_NESTED, 'Thin', 'Slim')
    assert isinstance(refused, Refusal)
    assert refused.fix == RENAME_NOT_LITERAL_FIX
    assert refused.fix == (
        'Write the configuration name as a string literal so the dock '
        'can rename it.'
    )
    assert refused.message.startswith('Line ')
    assert _NESTED == nested_before

    literal_before = _NOT_LITERAL
    refused = apply_rename(_NOT_LITERAL, 'Thin', 'Slim')
    assert isinstance(refused, Refusal)
    assert refused.fix == RENAME_NOT_LITERAL_FIX
    assert _NOT_LITERAL == literal_before

    table_before = _TABLE
    refused = apply_rename(_TABLE, 'Thin', 'Slim')
    assert isinstance(refused, Refusal)
    assert refused.message == RENAME_TABLE
    assert refused.message == (
        'This file has a design table. Rename the row in Design Table….'
    )
    assert _TABLE == table_before


def test_apply_remove_refusals_are_exact_and_byte_equal():
    before = _HOST
    refused = apply_remove(_HOST, 'Default')
    assert isinstance(refused, Refusal)
    assert refused.message == CONFIGURATION_DEFAULT_LOCKED
    assert refused.message == "The 'Default' configuration cannot be removed."
    assert _HOST == before

    refused = apply_remove(_HOST, 'Thin')
    assert isinstance(refused, Refusal)
    assert refused.message == CONFIGURATION_ACTIVE_LOCKED.format(name='Thin')
    assert refused.message == (
        "Cannot remove the active configuration 'Thin'; "
        'activate another first.'
    )
    assert _HOST == before

    assert REMOVE_COPIED == (
        'Configuration {other!r} is copied from {name!r}. '
        'Delete {other!r} first.')
    copied_before = _COPIED
    refused = apply_remove(_COPIED, 'Thin')
    assert isinstance(refused, Refusal)
    assert refused.message == REMOVE_COPIED.format(other='Wide', name='Thin')
    assert refused.message == REMOVE_COPIED_WIDE
    assert refused.message == (
        "Configuration 'Wide' is copied from 'Thin'. "
        "Delete 'Wide' first."
    )
    assert _COPIED == copied_before

    table_before = _TABLE
    refused = apply_remove(_TABLE, 'Thin')
    assert isinstance(refused, Refusal)
    assert refused.message == REMOVE_TABLE
    assert refused.message == (
        'This file has a design table. Delete the row in Design Table….'
    )
    assert _TABLE == table_before

    nested_before = _NESTED
    refused = apply_remove(_NESTED, 'Thin')
    assert isinstance(refused, Refusal)
    assert refused.fix == RENAME_NOT_LITERAL_FIX
    assert _NESTED == nested_before

    literal_before = _NOT_LITERAL
    refused = apply_remove(_NOT_LITERAL, 'Thin')
    assert isinstance(refused, Refusal)
    assert refused.fix == RENAME_NOT_LITERAL_FIX
    assert _NOT_LITERAL == literal_before


def test_mutation_evidence_rename_attr_active_and_copy_from():
    import kenforma.ui.configuration_emit as emit

    counts = {'set_override': 0, 'active': 0, 'copy_from': 0}
    original_attrs = emit.RENAME_ATTRS
    assert SET_OVERRIDE_ATTR in original_attrs
    assert SET_OVERRIDE_ATTR in RENAME_ATTRS

    emit.RENAME_ATTRS = frozenset(
        attr for attr in original_attrs if attr != SET_OVERRIDE_ATTR)
    try:
        edit = emit.apply_rename(_HOST, 'Thin', 'Slim')
        try:
            assert isinstance(edit, SourceEdit)
            assert edit.text == _HOST_RENAMED
        except AssertionError:
            counts['set_override'] += 1
        else:
            raise AssertionError(
                'rename pin must fail when set_override is skipped')
    finally:
        emit.RENAME_ATTRS = original_attrs

    restored = emit.apply_rename(_HOST, 'Thin', 'Slim')
    assert isinstance(restored, SourceEdit)
    assert restored.text == _HOST_RENAMED

    original_active = emit._refuse_remove_active
    emit._refuse_remove_active = lambda name, active: False
    try:
        result = emit.apply_remove(_HOST, 'Thin')
        try:
            assert isinstance(result, Refusal)
            assert result.message == CONFIGURATION_ACTIVE_LOCKED.format(
                name='Thin')
        except AssertionError:
            counts['active'] += 1
        else:
            raise AssertionError(
                'active-row refusal pin must fail when the check is dropped')
    finally:
        emit._refuse_remove_active = original_active

    refused = emit.apply_remove(_HOST, 'Thin')
    assert isinstance(refused, Refusal)
    assert refused.message == CONFIGURATION_ACTIVE_LOCKED.format(name='Thin')

    original_copy = emit._copied_configurations_using
    emit._copied_configurations_using = lambda *_a, **_k: ()
    try:
        result = emit.apply_remove(_COPIED, 'Thin')
        try:
            assert isinstance(result, Refusal)
            assert result.message == REMOVE_COPIED_WIDE
        except AssertionError:
            counts['copy_from'] += 1
        else:
            raise AssertionError(
                'REMOVE_COPIED pin must fail when copy_from is ignored')
    finally:
        emit._copied_configurations_using = original_copy

    refused = emit.apply_remove(_COPIED, 'Thin')
    assert isinstance(refused, Refusal)
    assert refused.message == REMOVE_COPIED_WIDE

    assert counts == {'set_override': 1, 'active': 1, 'copy_from': 1}


def test_delete_copied_from_succeeds_after_deleting_dependents():
    refused = apply_remove(_COPIED, 'Thin')
    assert isinstance(refused, Refusal)
    assert refused.message == REMOVE_COPIED_WIDE
    dropped = apply_remove(_COPIED, 'Wide')
    assert isinstance(dropped, SourceEdit)
    assert "add_configuration('Wide'" not in dropped.text
    second = apply_remove(dropped.text, 'Thin')
    assert isinstance(second, SourceEdit)
    assert "add_configuration('Thin')" not in second.text
    part = _run(second.text)
    assert 'Thin' not in part.configurations
    assert 'Wide' not in part.configurations

    two = apply_remove(_COPIED_TWO, 'Thin')
    assert isinstance(two, Refusal)
    assert two.message == REMOVE_COPIED_TWO
    assert two.message == (
        "Configurations 'Wide' and 'Extra' are copied from 'Thin'. "
        "Delete 'Wide' and 'Extra' first."
    )
    after_wide = apply_remove(_COPIED_TWO, 'Wide')
    assert isinstance(after_wide, SourceEdit)
    still = apply_remove(after_wide.text, 'Thin')
    assert isinstance(still, Refusal)
    assert still.message == (
        "Configuration 'Extra' is copied from 'Thin'. "
        "Delete 'Extra' first."
    )
    after_extra = apply_remove(after_wide.text, 'Extra')
    assert isinstance(after_extra, SourceEdit)
    done = apply_remove(after_extra.text, 'Thin')
    assert isinstance(done, SourceEdit)
    part = _run(done.text)
    assert 'Thin' not in part.configurations
    assert 'Wide' not in part.configurations
    assert 'Extra' not in part.configurations


def test_remove_copied_repr_quotes_apostrophe_and_double_quote():
    apo = apply_remove(_COPIED_APOSTROPHE, "O'Brien")
    assert isinstance(apo, Refusal)
    assert apo.message == REMOVE_COPIED.format(
        other='Wide', name="O'Brien")
    assert apo.message == (
        "Configuration 'Wide' is copied from \"O'Brien\". "
        "Delete 'Wide' first.")

    quoted = apply_remove(_COPIED_DOUBLE_QUOTE, 'Base')
    assert isinstance(quoted, Refusal)
    assert quoted.message == REMOVE_COPIED.format(
        other='say "hi"', name='Base')
    assert quoted.message == (
        "Configuration 'say \"hi\"' is copied from 'Base'. "
        "Delete 'say \"hi\"' first.")

    two = apply_remove(_COPIED_APOSTROPHE_TWO, 'Base')
    assert isinstance(two, Refusal)
    assert two.message == (
        'Configurations "O\'Brien" and \'Wide\' are copied from \'Base\'. '
        'Delete "O\'Brien" and \'Wide\' first.')


from ._qt import require_qt                                  # noqa: E402

require_qt()

from PyQt6.QtCore import QEvent, Qt                          # noqa: E402
from PyQt6.QtGui import QPalette                             # noqa: E402
from PyQt6.QtTest import QTest                               # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.part import Material, Part                     # noqa: E402
from kenforma.ui.configuration_panel import (                # noqa: E402
    ACTIVATE_LABEL,
    ADD_LABEL,
    DELETE_LABEL,
    DESIGN_TABLE_LABEL,
    DUPLICATE_NAME_REMEDY,
    EMPTY_NAME_REMEDY,
    PROPERTIES_LABEL,
    RENAME_LABEL,
    STATUS_DELETE,
    STATUS_RENAME,
    ConfigurationPanel,
)
from kenforma.ui.theme import (                              # noqa: E402
    PALETTE_A,
    PALETTE_B,
    current_theme,
    set_current_theme,
)
from kenforma.units import UnitSystem, degree, mm            # noqa: E402


SHOT_PREFIX = '/tmp/l15_02_config_rename'


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = ConfigurationPanel()
    yield p
    p.close()
    p.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def _cube():
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='config_block',
        material=Material.aluminum(),
    )
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane, name='pad_profile')
    def pad_profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
    part.add_configuration('Thin')
    return part


def _bind_source_run(panel, held):
    def apply_edit(edit):
        held['apply_calls'].append(edit)
        held['undo'].append(held['text'])
        held['text'] = edit.text
        held['writes'] = held.get('writes', 0) + 1
        part = _run(edit.text)
        held['part'] = part
        panel.load(part)
        return True

    panel.bind_source(lambda: held['text'])
    panel.bind_apply(apply_edit)
    return apply_edit


def _show(panel, width=280, height=360) -> None:
    panel.setFixedWidth(width)
    panel.resize(width, height)
    panel.show()
    panel.raise_()
    QApplication.processEvents()
    panel._sync_action_layout(force=True)
    QApplication.processEvents()


def _undo_source(panel, held) -> bool:
    stack = held.get('undo') or []
    if not stack:
        return False
    prev = stack.pop()
    part = _run(prev)
    held['text'] = prev
    held['part'] = part
    panel.load(part)
    return True


def test_live_context_menu_appends_rename_and_delete(panel):
    part = _cube()
    panel.load(part)
    assert panel.context_menu_labels() == (ACTIVATE_LABEL, ADD_LABEL)
    thin = panel.row_item('Thin')
    assert thin is not None
    menu = panel.context_menu(thin)
    assert [act.text() for act in menu.actions()] == [
        ACTIVATE_LABEL, ADD_LABEL,
    ]
    live = [act.text() for act in panel.live_context_menu(thin).actions()]
    assert live == [
        ACTIVATE_LABEL,
        ADD_LABEL,
        DESIGN_TABLE_LABEL,
        PROPERTIES_LABEL,
        RENAME_LABEL,
        DELETE_LABEL,
    ]
    assert live == [
        'Activate', 'Add…', 'Design Table…', 'Part Properties…',
        'Rename…', 'Delete',
    ]


def test_rename_and_delete_disabled_on_default_and_active(panel):
    part = _cube()
    panel.load(part)
    default = panel.row_item(DEFAULT_CONFIGURATION_NAME)
    thin = panel.row_item('Thin')
    assert default is not None and thin is not None
    default_live = panel.live_context_menu(default)
    by_text = {act.text(): act for act in default_live.actions()}
    assert by_text[RENAME_LABEL].isEnabled() is False
    assert by_text[DELETE_LABEL].isEnabled() is False
    assert by_text[RENAME_LABEL].toolTip() == RENAME_DEFAULT
    assert by_text[RENAME_LABEL].toolTip() == (
        "The 'Default' configuration cannot be renamed. Add… a copy instead."
    )
    assert by_text[RENAME_LABEL].statusTip() == RENAME_DEFAULT
    assert by_text[DELETE_LABEL].toolTip() == CONFIGURATION_DEFAULT_LOCKED
    assert by_text[DELETE_LABEL].toolTip() == (
        "The 'Default' configuration cannot be removed."
    )
    assert by_text[DELETE_LABEL].statusTip() == CONFIGURATION_DEFAULT_LOCKED

    thin_live = panel.live_context_menu(thin)
    by_text = {act.text(): act for act in thin_live.actions()}
    assert by_text[RENAME_LABEL].isEnabled() is True
    assert by_text[DELETE_LABEL].isEnabled() is True

    panel.activate('Thin')
    thin_active = panel.live_context_menu(panel.row_item('Thin'))
    by_text = {act.text(): act for act in thin_active.actions()}
    assert by_text[RENAME_LABEL].isEnabled() is True
    assert by_text[DELETE_LABEL].isEnabled() is False
    assert by_text[DELETE_LABEL].toolTip() == (
        CONFIGURATION_ACTIVE_LOCKED.format(name='Thin'))
    assert by_text[DELETE_LABEL].toolTip() == (
        "Cannot remove the active configuration 'Thin'; "
        'activate another first.'
    )
    assert by_text[DELETE_LABEL].statusTip() == (
        CONFIGURATION_ACTIVE_LOCKED.format(name='Thin'))

    panel.mark_last_good()
    stale = panel.live_context_menu(panel.row_item('Thin'))
    by_text = {act.text(): act for act in stale.actions()}
    assert by_text[RENAME_LABEL].isEnabled() is False
    assert by_text[DELETE_LABEL].isEnabled() is False


def test_rename_inline_field_one_write_and_undo(panel):
    held = {
        'text': _HOST,
        'apply_calls': [],
        'undo': [],
        'writes': 0,
        'part': _run(_HOST),
    }
    _bind_source_run(panel, held)
    panel.load(held['part'])
    _show(panel)
    seen = []
    panel.status_message.connect(seen.append)
    thin = panel.row_item('Thin')
    assert thin is not None
    panel.begin_rename('Thin')
    assert panel._name_edit.isVisible() is True
    assert panel._name_edit.text() == 'Thin'
    panel._name_edit.setText('Slim')
    assert panel.commit_rename() is True
    assert held['writes'] == 1
    assert len(held['apply_calls']) == 1
    assert held['text'] == _HOST_RENAMED
    assert 'Slim' in panel.row_names()
    assert 'Thin' not in panel.row_names()
    assert seen[-1] == STATUS_RENAME.format(old='Thin', new='Slim')
    assert seen[-1] == (
        "Renamed configuration Thin to Slim. "
        "Drawings that load 'Thin' by name keep the old name."
    )
    assert _undo_source(panel, held) is True
    assert held['text'] == _HOST
    assert 'Thin' in panel.row_names()
    assert 'Slim' not in panel.row_names()


def test_rename_naming_refusals_keep_field_and_esc_is_byte_equal(panel):
    held = {
        'text': _EXISTS,
        'apply_calls': [],
        'undo': [],
        'writes': 0,
        'part': _run(_EXISTS),
    }
    _bind_source_run(panel, held)
    panel.load(held['part'])
    _show(panel)
    before = held['text']
    panel.begin_rename('Thin')
    panel._name_edit.setText('   ')
    assert panel.commit_rename() is False
    assert panel._renaming is True
    assert panel._name_edit.isVisible() is True
    assert panel._name_edit.text() == '   '
    assert panel._caption.text() == CONFIGURATION_EMPTY_NAME
    assert panel._guidance.text() == EMPTY_NAME_REMEDY
    assert held['text'] == before
    assert held['writes'] == 0

    panel._name_edit.setText('Slim')
    panel._name_edit.textEdited.emit('Slim')
    assert panel.commit_rename() is False
    assert panel._renaming is True
    assert panel._name_edit.text() == 'Slim'
    assert panel._caption.text() == CONFIGURATION_EXISTS.format(name='Slim')
    assert panel._guidance.text() == DUPLICATE_NAME_REMEDY
    assert held['text'] == before

    QTest.keyClick(panel._name_edit, Qt.Key.Key_Escape)
    assert panel._renaming is False
    assert panel._name_edit.isHidden()
    assert held['text'] == before == _EXISTS


def test_delete_source_apply_and_live_target(panel):
    held = {
        'text': _HOST_DEFAULT_ACTIVE,
        'apply_calls': [],
        'undo': [],
        'writes': 0,
        'part': _run(_HOST_DEFAULT_ACTIVE),
    }
    _bind_source_run(panel, held)
    panel.load(held['part'])
    seen = []
    panel.status_message.connect(seen.append)
    assert panel.delete_configuration('Thin') is True
    assert held['writes'] == 1
    assert held['text'] == _HOST_REMOVED
    assert 'Thin' not in panel.row_names()
    assert seen[-1] == STATUS_DELETE.format(name='Thin')
    assert seen[-1] == (
        'Deleted configuration Thin. Undo (Ctrl+Z) restores it.'
    )
    assert _undo_source(panel, held) is True
    assert held['text'] == _HOST_DEFAULT_ACTIVE

    live = _cube()
    panel.bind_source(None)
    panel.bind_apply(None)
    panel.load(live)
    assert panel.uses_source_apply is False
    assert panel.delete_configuration('Thin') is True
    assert 'Thin' not in live.configurations
    assert panel.delete_configuration(DEFAULT_CONFIGURATION_NAME) is False
    live.add_configuration('Wide')
    live.activate_configuration('Wide')
    assert panel.delete_configuration('Wide') is False


def test_live_target_rename_calls_api(panel):
    part = _cube()
    panel.load(part)
    seen = []
    panel.status_message.connect(seen.append)
    panel.begin_rename('Thin')
    panel._name_edit.setText('Slim')
    assert panel.commit_rename() is True
    assert tuple(part.configurations) == (
        DEFAULT_CONFIGURATION_NAME, 'Slim')
    assert 'Slim' in panel.row_names()
    assert seen[-1] == STATUS_RENAME.format(old='Thin', new='Slim')


def _shot(widget, name: str) -> str:
    widget.show()
    widget.raise_()
    QApplication.processEvents()
    path = f'{SHOT_PREFIX}_{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull(), name
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 100
    return path


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('theme', [PALETTE_A, PALETTE_B])
def test_rename_field_shots_no_leak(qapp, theme):
    app = qapp
    app.setPalette(app.style().standardPalette())
    app.processEvents()
    previous_sheet = app.styleSheet()
    previous_palette = QPalette(app.palette())
    previous_theme = current_theme()
    extra = None
    shots = []
    try:
        set_current_theme(theme, settings=None)
        extra = ConfigurationPanel()
        extra.load(_cube())
        extra.show()
        extra.resize(280, 360)
        QApplication.processEvents()
        extra.begin_rename('Thin')
        QApplication.processEvents()
        tag = 'a' if theme is PALETTE_A else 'b'
        shots.append(_shot(extra, f'rename-field-{tag}'))
        extra._name_edit.setText('Slim')
        extra.commit_rename()
        QApplication.processEvents()
        shots.append(_shot(extra, f'rename-done-{tag}'))
        assert extra.row_names()[-1] == 'Slim'
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        app.processEvents()
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
    finally:
        if extra is not None:
            extra.close()
            extra.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
    assert len(shots) == 2


def _trigger_live_delete(panel, name: str) -> None:
    """Right-click Delete on a configuration row (live menu)."""
    item = panel.row_item(name)
    assert item is not None, name
    menu = panel.live_context_menu(item)
    try:
        by_text = {act.text(): act for act in menu.actions()}
        delete = by_text[DELETE_LABEL]
        assert delete.isEnabled() is True, name
        delete.trigger()
        QApplication.processEvents()
    finally:
        menu.close()
        menu.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def _open_real_window(tmp_path, monkeypatch, source):
    """KenformaMainWindow, unstubbed load_part, real runner. No buffer stub."""
    from tests._qt import require_editor_qt
    require_editor_qt(allow_module_level=False)
    from PyQt6.QtCore import QSettings
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.viewport import KenformaViewport
    from tests._ui_window import without_gl

    settings_file = tmp_path / 'l15-config-real-window.ini'

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    with without_gl():
        window = KenformaMainWindow()
    window._refresh_overlay_lines = lambda: None
    window._refresh_sketch_on_plane_actions = lambda: None
    window._render_drawing_preview = lambda *a, **k: None
    viewport = window._viewport
    viewport.load_part = KenformaViewport.load_part.__get__(
        viewport, KenformaViewport)
    viewport.note_dof_stroke = lambda: None
    viewport.note_dof_constraint = lambda: None
    window._auto_run_cb.setChecked(False)
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    window._editor.setText(source)
    window._last_part = result.part
    window._dirty = False
    window._update_title()
    panel = window._configuration_panel
    panel.load(result.part)
    return window, panel, result.part, window._editor.text()


@pytest.mark.xdist_group('app_chrome')
def test_real_window_rename_one_undo(qapp, tmp_path, monkeypatch):
    from kenforma.ui.viewport import KenformaViewport
    from tests._ui_window import closing

    window, panel, _part, before = _open_real_window(
        tmp_path, monkeypatch, _HOST)
    try:
        assert window._viewport.load_part.__func__ is KenformaViewport.load_part
        panel.begin_rename('Thin')
        panel._name_edit.setText('Slim')
        assert panel.commit_rename() is True
        text = window._editor.text()
        assert text == _HOST_RENAMED
        assert text.count("add_configuration('Slim')") == 1
        assert text.count("add_configuration('Thin')") == 0
        assert text.count("set_active_configuration('Slim')") == 1
        assert 'Thin' not in window._last_part.configurations
        assert 'Slim' in window._last_part.configurations
        window._undo()
        assert window._editor.text() == before
        assert window._editor.text().encode() == before.encode()
    finally:
        closing(window, destroy=True)


@pytest.mark.xdist_group('app_chrome')
def test_real_window_delete_one_undo(qapp, tmp_path, monkeypatch):
    from tests._ui_window import closing

    window, panel, _part, before = _open_real_window(
        tmp_path, monkeypatch, _HOST_DEFAULT_ACTIVE)
    try:
        assert panel.delete_configuration('Thin') is True
        text = window._editor.text()
        assert text == _HOST_REMOVED
        assert text.count('add_configuration') == 0
        assert 'Thin' not in window._last_part.configurations
        window._undo()
        assert window._editor.text() == before
        assert window._editor.text().encode() == before.encode()
    finally:
        closing(window, destroy=True)


@pytest.mark.xdist_group('app_chrome')
def test_real_window_refusals_leave_buffer(qapp, tmp_path, monkeypatch):
    from tests._ui_window import closing

    window, panel, _part, before = _open_real_window(
        tmp_path, monkeypatch, _HOST)
    try:
        panel.begin_rename('Default')
        assert panel._renaming is False
        refused = apply_rename(before, 'Default', 'Slim')
        assert isinstance(refused, Refusal)
        assert refused.message == RENAME_DEFAULT
        assert window._editor.text() == before

        assert panel.delete_configuration('Thin') is False
        refused = apply_remove(before, 'Thin')
        assert isinstance(refused, Refusal)
        assert refused.message == CONFIGURATION_ACTIVE_LOCKED.format(
            name='Thin')
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)

    window, panel, _part, before = _open_real_window(
        tmp_path, monkeypatch, _COPIED)
    try:
        assert panel.delete_configuration('Thin') is False
        refused = apply_remove(before, 'Thin')
        assert isinstance(refused, Refusal)
        assert refused.message == REMOVE_COPIED_WIDE
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)

    window, panel, _part, before = _open_real_window(
        tmp_path, monkeypatch, _NOT_LITERAL)
    try:
        panel.begin_rename('Thin')
        panel._name_edit.setText('Slim')
        assert panel.commit_rename() is False
        refused = apply_rename(before, 'Thin', 'Slim')
        assert isinstance(refused, Refusal)
        assert refused.fix == RENAME_NOT_LITERAL_FIX
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)


@pytest.mark.xdist_group('app_chrome')
def test_real_window_delete_base_while_wide_copied(
        qapp, tmp_path, monkeypatch):
    from tests._ui_window import closing

    window, panel, _part, before = _open_real_window(
        tmp_path, monkeypatch, _COPIED_BASE)
    try:
        window.show()
        panel.show()
        QApplication.processEvents()
        expected = REMOVE_COPIED_BASE_WIDE
        assert expected == (
            "Configuration 'Wide' is copied from 'Base'. "
            "Delete 'Wide' first.")
        assert REMOVE_COPIED.format(other='Wide', name='Base') == expected
        _trigger_live_delete(panel, 'Base')
        refused = apply_remove(before, 'Base')
        assert isinstance(refused, Refusal)
        assert refused.message == expected
        assert str(refused) == expected
        assert panel._caption.text() == expected
        assert window._editor.text() == before
        assert 'Base' in window._last_part.configurations
        assert 'Wide' in window._last_part.configurations
        _shot(panel, 'delete-base-copied-wide')

        _trigger_live_delete(panel, 'Wide')
        assert 'Wide' not in window._last_part.configurations
        assert 'Base' in window._last_part.configurations

        _trigger_live_delete(panel, 'Base')
        assert 'Base' not in window._last_part.configurations
        assert 'Wide' not in window._last_part.configurations
        assert tuple(window._last_part.configurations) == (
            DEFAULT_CONFIGURATION_NAME,)
        assert "add_configuration('Base')" not in window._editor.text()
        assert "add_configuration('Wide'" not in window._editor.text()
    finally:
        closing(window, destroy=True)


@pytest.mark.xdist_group('app_chrome')
def test_mutation_real_window_undo_required(qapp, tmp_path, monkeypatch):
    import inspect
    from tests._ui_window import closing

    src = inspect.getsource(test_real_window_rename_one_undo)
    assert 'window._undo()' in src
    assert '_undo_source' not in src
    open_src = inspect.getsource(_open_real_window)
    assert 'KenformaViewport.load_part.__get__' in open_src
    assert 'run_editor_buffer' not in open_src

    window, panel, _part, before = _open_real_window(
        tmp_path, monkeypatch, _HOST)
    try:
        panel.begin_rename('Thin')
        panel._name_edit.setText('Slim')
        assert panel.commit_rename() is True
        assert window._editor.text() == _HOST_RENAMED
        killed = 0
        try:
            assert window._editor.text() == before
        except AssertionError:
            killed += 1
        else:
            raise AssertionError(
                'restore pin must fail without window._undo()')
        window._undo()
        assert window._editor.text() == before
        assert killed == 1
    finally:
        closing(window, destroy=True)
