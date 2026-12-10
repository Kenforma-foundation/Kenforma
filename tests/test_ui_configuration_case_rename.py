"""Configurations dock: a case-only rename (Thin -> THIN) goes through.

``apply_rename`` checked the new name case-insensitively against every
row, including the row being renamed, so Thin -> THIN was refused with
"Configuration 'Thin' already exists." -- false copy, since no other
row has that name (#4542 UI LOW 1 / UXC LOW, pre-existing). The row
being renamed is now left out of the collision check; a case-only
clash with a DIFFERENT row still refuses. No widget grabs.

r2 (Andrew 2026-11-29 20:41 CT: "fix round to refuse case-twin
collisions in both directions, then merge"): the collision set holds
every configuration name, case twins included, minus only the row
being renamed, so with rows 'Thin' and 'thin' both Thin -> THIN and
thin -> THIN refuse (QA2 F1). Also pins apply_rename's own Default
refusal (F2) and a unicode case-fold clash (F3).
"""

from __future__ import annotations

from kenforma.part.configuration import (
    CONFIGURATION_EXISTS,
    DEFAULT_CONFIGURATION_NAME,
)
from kenforma.ui.configuration_emit import RENAME_SUMMARY, apply_rename
from kenforma.ui.configuration_panel import (
    DUPLICATE_NAME_REMEDY,
    STATUS_RENAME,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit

from tests.test_ui_l15_configuration_rename_delete import (  # noqa: F401
    _EXISTS,
    _HOST,
    _bind_source_run,
    _cube,
    _run,
    _show,
    _undo_source,
    panel,
    qapp,
)

_HOST_UPPER = _HOST.replace("'Thin'", "'THIN'")


def test_apply_rename_case_only_rewrites_every_literal():
    got = apply_rename(_HOST, 'Thin', 'THIN')
    assert isinstance(got, SourceEdit), got
    assert got.text == _HOST_UPPER
    assert got.text.count("'THIN'") == 4
    assert "'Thin'" not in got.text
    assert got.summary == RENAME_SUMMARY.format(old='Thin', new='THIN')
    assert got.summary == 'Renamed configuration Thin to THIN.'
    _run(got.text)


def test_apply_rename_case_clash_with_another_row_still_refuses():
    before = _EXISTS
    refused = apply_rename(_EXISTS, 'Thin', 'SLIM')
    assert isinstance(refused, Refusal)
    assert refused.message == CONFIGURATION_EXISTS.format(name='Slim')
    assert refused.message == "Configuration 'Slim' already exists."
    assert _EXISTS == before


def test_panel_case_only_rename_one_write_and_undo(panel):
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
    panel.begin_rename('Thin')
    panel._name_edit.setText('THIN')
    assert panel.commit_rename() is True
    assert held['writes'] == 1
    assert held['text'] == _HOST_UPPER
    assert 'THIN' in panel.row_names()
    assert 'Thin' not in panel.row_names()
    assert panel._name_edit.isHidden()
    assert seen[-1] == STATUS_RENAME.format(old='Thin', new='THIN')
    assert _undo_source(panel, held) is True
    assert held['text'] == _HOST
    assert 'Thin' in panel.row_names()


def test_panel_case_clash_with_another_row_keeps_field(panel):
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
    panel.begin_rename('Thin')
    panel._name_edit.setText('SLIM')
    assert panel.commit_rename() is False
    assert panel._renaming is True
    assert panel._caption.text() == CONFIGURATION_EXISTS.format(name='Slim')
    assert panel._guidance.text() == DUPLICATE_NAME_REMEDY
    assert held['writes'] == 0
    assert held['text'] == _EXISTS


def test_live_target_case_only_rename_calls_api(panel):
    part = _cube()
    panel.load(part)
    seen = []
    panel.status_message.connect(seen.append)
    panel.begin_rename('Thin')
    panel._name_edit.setText('THIN')
    assert panel.commit_rename() is True
    assert tuple(part.configurations) == (DEFAULT_CONFIGURATION_NAME, 'THIN')
    assert seen[-1] == STATUS_RENAME.format(old='Thin', new='THIN')


def test_apply_rename_skips_only_the_exact_row_being_renamed():
    # Only the row being renamed is skipped, not every case variant of
    # it: with rows 'Thin' and 'thin', thin -> THIN still clashes.
    source = _EXISTS.replace(
        "part.add_configuration('Slim')", "part.add_configuration('thin')")
    _run(source)
    refused = apply_rename(source, 'thin', 'THIN')
    assert isinstance(refused, Refusal)
    assert refused.message == "Configuration 'Thin' already exists."


_TWINS = _EXISTS.replace(
    "part.add_configuration('Slim')", "part.add_configuration('thin')")


def test_case_twins_refuse_in_both_directions():
    _run(_TWINS)
    first = apply_rename(_TWINS, 'Thin', 'THIN')
    assert isinstance(first, Refusal), first
    assert first.message == "Configuration 'thin' already exists."
    second = apply_rename(_TWINS, 'thin', 'THIN')
    assert isinstance(second, Refusal), second
    assert second.message == "Configuration 'Thin' already exists."
    for old, new, taken in (('Thin', 'tHIN', 'thin'),
                            ('thin', 'Thin ', 'Thin'),
                            ('thin', 'tHiN', 'Thin')):
        got = apply_rename(_TWINS, old, new)
        assert isinstance(got, Refusal), (old, new, got)
        assert got.message == f"Configuration '{taken}' already exists."


def test_case_twins_still_rename_to_a_free_name():
    got = apply_rename(_TWINS, 'Thin', 'Slim')
    assert isinstance(got, SourceEdit), got
    assert got.text == _TWINS.replace(
        "part.add_configuration('Thin')", "part.add_configuration('Slim')")
    assert "'thin'" in got.text and "'Thin'" not in got.text
    _run(got.text)


def test_panel_case_twin_rename_keeps_field_and_writes_nothing(panel):
    held = {
        'text': _TWINS,
        'apply_calls': [],
        'undo': [],
        'writes': 0,
        'part': _run(_TWINS),
    }
    _bind_source_run(panel, held)
    panel.load(held['part'])
    _show(panel)
    panel.begin_rename('Thin')
    panel._name_edit.setText('THIN')
    assert panel.commit_rename() is False
    assert panel._renaming is True
    assert panel._caption.text() == "Configuration 'thin' already exists."
    assert held['writes'] == 0
    assert held['text'] == _TWINS


def test_apply_rename_itself_refuses_default_in_any_case():
    for new in ('DEFAULT', 'default', 'Default', ' Default '):
        got = apply_rename(_HOST, 'Thin', new)
        assert isinstance(got, Refusal), (new, got)
        assert got.message == CONFIGURATION_EXISTS.format(
            name=DEFAULT_CONFIGURATION_NAME)
        assert got.message == "Configuration 'Default' already exists."


_STRASSE = _EXISTS.replace(
    "part.add_configuration('Slim')", "part.add_configuration('Stra\u00dfe')")


def test_unicode_case_fold_clash_refuses():
    # casefold, not lower: 'Stra\u00dfe'.lower() != 'strasse'.
    _run(_STRASSE)
    for new in ('strasse', 'STRASSE', 'Strasse'):
        got = apply_rename(_STRASSE, 'Thin', new)
        assert isinstance(got, Refusal), (new, got)
        assert got.message == "Configuration 'Stra\u00dfe' already exists."
