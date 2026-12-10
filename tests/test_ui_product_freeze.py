"""
tests/test_ui_product_freeze.py
==============================
Ctrl+K Freeze Features… — discovery, manager, and source contracts.

Transformation tests run authored source through KenformaRunner and
inspect freeze_after / freeze_table. Qt tests drive the manager
widget. Screenshots are ``widget.grab()`` under
``/tmp/batch-h-freeze-*.png``. The live Part is never frozen only to
preview. Fixtures are ordinary CAD source.
"""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace

import pytest

from kenforma.part import FeatureStatus, Material, Part
from kenforma.runner import KenformaRunner
from kenforma.ui.picking import Refusal
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_freeze import (
    ASSEMBLY_REFUSAL,
    KEY_FREEZE_FEATURES,
    MULTI_FREEZE,
    MULTI_PART,
    NEED_HOST,
    NEED_PART,
    NEED_PART_FIX,
    REBOUND_PART,
    REBOUND_PART_FIX,
    REBUILD_FAILED,
    REBUILD_FAILED_FIX,
    REPLACE_FAILED_FIX,
    SKETCH_MODE,
    STALE_DOCUMENT,
    STALE_DOCUMENT_FIX,
    STALE_MODEL,
    STALE_MODEL_FIX,
    STALE_SOURCE,
    STALE_SOURCE_FIX,
    TITLE_FREEZE_FEATURES,
    UNCHANGED,
    UNSUPPORTED_FREEZE_FIX,
    apply_freeze_boundary,
    apply_freeze_to_window,
    capture_session,
    freeze_command_enabled,
    freeze_disabled_reason,
    inspect_freeze_source,
    preview_boundary,
    validate_freeze_target,
)
from kenforma.ui.source_undo import SourceUndoStack
from kenforma.units import UnitSystem, mm


HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 40.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=8.0 * mm, name='Pad')
part.fillet(part.named_face('Pad.top'), radius=3.0 * mm, name='TopRound')
"""

HOST_B = HOST.replace("name='block'", "name='other'")

DIALOG = 'kenforma.ui.product_freeze_dialog'
SHOT_PREFIX = '/tmp/batch-h-freeze'


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _require_qt():
    from ._qt import require_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)


@pytest.fixture
def qapp():
    _require_qt()
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


def _teardown(dialog) -> None:
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        pass
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


class FreezeHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str = HOST, *, document_id='doc-a'):
        self._source = source
        self._part = _run(source)
        self._warm_document_id = document_id
        self._last_part = self._part
        self.stack = SourceUndoStack()
        self.rebuilds = 0
        self.ran_now = 0
        self.writes: list[str] = []
        self.replace_ok = True
        self._last_source_replace_error = None
        self._editor = SimpleNamespace(text=lambda: self._source)
        self._statusbar = SimpleNamespace(
            errors=[],
            show_error=lambda m: self._statusbar.errors.append(m),
        )
        self._mate_result = None
        self._dirty = False

    def _replace_feature_source(self, after, *, label):
        if not self.replace_ok:
            self._last_source_replace_error = 'replace refused'
            return False
        if after == self._source:
            return True
        self.stack.as_feature().push(label, self._source, after)
        self._source = after
        self.writes.append(label)
        self._dirty = True
        return True

    def _run_now_after_edit(self):
        self.rebuilds += 1
        self._part = _run(self._source)
        self._last_part = self._part

    def _run_now(self):
        self.ran_now += 1

    def _feature_source_undo(self):
        return self.stack

    def undo(self):
        command = self.stack.undo()
        if command is None:
            return None
        self._source = command.before
        self._part = _run(self._source)
        self._last_part = self._part
        return command

    def redo(self):
        command = self.stack.redo()
        if command is None:
            return None
        self._source = command.after
        self._part = _run(self._source)
        self._last_part = self._part
        return command

    def restore_document(self, source, document_id, part):
        self._source = source
        self._warm_document_id = document_id
        self._part = part
        self._last_part = part


class TestDiscovery:
    def test_provider_is_discovered_once_and_bind_is_lazy(self):
        _clear_product_command_cache()
        sys.modules.pop(DIALOG, None)
        occ_before = {
            name for name in sys.modules
            if name == 'OCC' or name.startswith('OCC.')
        }
        first = discover_product_commands(force=True)
        freeze = [cmd for cmd in first if cmd.spec.key == KEY_FREEZE_FEATURES]
        assert len(freeze) == 1
        cmd = freeze[0]
        assert cmd.origin.endswith('cmd_27_freeze')
        assert cmd.spec.title == TITLE_FREEZE_FEATURES
        assert cmd.spec.contexts == frozenset(('part',))
        assert discover_product_commands() is first
        second = discover_product_commands(force=True)
        keys_first = [row.spec.key for row in first]
        keys_second = [row.spec.key for row in second]
        assert keys_first == keys_second
        assert keys_first.count(KEY_FREEZE_FEATURES) == 1
        window = SimpleNamespace(
            _last_part=object(),
            _replace_feature_source=lambda *a, **k: True,
            _run_now_after_edit=lambda: None,
        )
        trigger = cmd.bind(window)
        assert callable(trigger)
        assert DIALOG not in sys.modules
        occ_after = {
            name for name in sys.modules
            if name == 'OCC' or name.startswith('OCC.')
        }
        assert occ_after == occ_before

    def test_part_context_and_disabled_reason(self):
        missing = SimpleNamespace()
        assert freeze_disabled_reason(missing) == NEED_PART
        assert freeze_command_enabled(missing) is False
        assert freeze_disabled_reason(None) == NEED_HOST
        no_part = SimpleNamespace(
            _last_part=None,
            _replace_feature_source=lambda *a, **k: True,
            _run_now_after_edit=lambda: None,
        )
        assert freeze_disabled_reason(no_part) == NEED_PART
        part = SimpleNamespace(
            _last_part=object(),
            _replace_feature_source=lambda *a, **k: True,
            _run_now_after_edit=lambda: None,
        )
        assert freeze_disabled_reason(part) == ''
        assembly = SimpleNamespace(
            _last_part=object(),
            _mate_result=SimpleNamespace(assembly=object()),
            _replace_feature_source=lambda *a, **k: True,
            _run_now_after_edit=lambda: None,
        )
        assert freeze_disabled_reason(assembly) == ASSEMBLY_REFUSAL
        sketching = SimpleNamespace(
            _last_part=object(),
            _replace_feature_source=lambda *a, **k: True,
            _run_now_after_edit=lambda: None,
            _viewport=SimpleNamespace(sketch_draw_mode=True),
        )
        assert freeze_disabled_reason(sketching) == (
            'Freeze Features… is a part command. Finish or exit the sketch first.')
        assert freeze_command_enabled(sketching) is False
        sketching._viewport.sketch_draw_mode = False
        assert freeze_disabled_reason(sketching) == ''
        assert freeze_command_enabled(sketching) is True


class TestSourceTransform:
    def test_freeze_unfreeze_round_trip_preserves_bytes(self):
        comment = HOST + '# café — 冻结 Δ\n'
        part = _run(comment)
        assert part.freeze_after is None
        assert part.freeze_table() == {}
        edited = apply_freeze_boundary(comment, 'Pad', part=part)
        assert not isinstance(edited, Refusal), edited
        assert "part.freeze(after='Pad')" in edited.text
        assert '# café — 冻结 Δ' in edited.text
        frozen = _run(edited.text)
        assert frozen.freeze_after == 'Pad'
        assert frozen.freeze_table() == {'version': 1, 'after': 'Pad'}
        cleared = apply_freeze_boundary(edited.text, None, part=frozen)
        assert not isinstance(cleared, Refusal), cleared
        assert 'unfreeze()' in cleared.text
        assert 'freeze(after=' not in cleared.text
        assert '# café — 冻结 Δ' in cleared.text
        thawed = _run(cleared.text)
        assert thawed.freeze_after is None
        assert thawed.freeze_table() == {}

    def test_crlf_and_noop_preserve_source(self):
        crlf = HOST.replace('\n', '\r\n')
        part = _run(HOST)
        edited = apply_freeze_boundary(crlf, 'TopRound', part=part)
        assert not isinstance(edited, Refusal), edited
        assert '\r\n' in edited.text
        assert crlf.split('\r\n')[0] == edited.text.split('\r\n')[0]
        again = apply_freeze_boundary(edited.text, 'TopRound', part=part)
        assert again.text == edited.text
        assert again.summary == UNCHANGED
        none = apply_freeze_boundary(HOST, None, part=part)
        assert none.text == HOST
        assert none.summary == UNCHANGED

    def test_positional_freeze_is_owned_and_not_rewritten_on_noop(self):
        source = HOST + "part.freeze('Pad')\n"
        part = _run(source)
        owned = inspect_freeze_source(source)
        assert not isinstance(owned, Refusal)
        assert owned.action == 'freeze' and owned.after == 'Pad'
        edit = apply_freeze_boundary(source, 'Pad', part=part)
        assert edit.text == source

    def test_refuses_ambiguous_and_dynamic_source(self):
        rebound = HOST + 'part = other\n'
        refused = inspect_freeze_source(rebound)
        assert isinstance(refused, Refusal)
        assert refused.message.startswith('Line ')
        assert 'rebound' in refused.message
        multi = HOST.replace(
            "part = Part(",
            "block = Part(\n    name='spare',\n    units=UnitSystem('mm', 'degree'),\n"
            "    material=Material.aluminum(),\n    registry=ColorRegistry(),\n)\n"
            "part = Part(",
            1,
        )
        refused = inspect_freeze_source(multi)
        assert isinstance(refused, Refusal)
        assert refused.message == MULTI_PART
        dynamic = HOST + "name = 'Pad'\npart.freeze(after=name)\n"
        refused = inspect_freeze_source(dynamic)
        assert isinstance(refused, Refusal)
        none_call = HOST + 'part.freeze(None)\n'
        refused = inspect_freeze_source(none_call)
        assert isinstance(refused, Refusal)
        nested = HOST + 'def helper():\n    part.freeze(after=\'Pad\')\n'
        refused = inspect_freeze_source(nested)
        assert isinstance(refused, Refusal)
        both = HOST + "part.freeze(after='Pad')\npart.unfreeze()\n"
        refused = inspect_freeze_source(both)
        assert isinstance(refused, Refusal)
        assert refused.message == MULTI_FREEZE
        other = HOST + "other.freeze(after='Pad')\n"
        refused = inspect_freeze_source(other)
        assert isinstance(refused, Refusal)

    def test_unknown_and_broken_prefix_do_not_mutate_part(self):
        part = _run(HOST)
        before = part.freeze_after
        refused = validate_freeze_target(part, 'NoSuchFeature')
        assert isinstance(refused, Refusal)
        assert 'was not found' in refused.message
        assert part.freeze_after is before
        pad = part.get_feature('Pad')
        pad.status = FeatureStatus.ERROR
        refused = validate_freeze_target(part, 'TopRound')
        assert isinstance(refused, Refusal)
        assert "Cannot freeze after 'TopRound'" in refused.message
        assert part.freeze_after is before
        edit = apply_freeze_boundary(HOST, 'TopRound', part=part)
        assert isinstance(edit, Refusal)
        assert part.freeze_after is before


class TestUserVisibleStrings:
    def test_decision_5_literals_are_independent_pins(self):
        # Each pin is a source literal, not `imported_const == imported_const`.
        assert NEED_PART == 'Freeze Features… needs an evaluated Part.'
        assert NEED_PART_FIX == (
            'Open a part file and Run (F5) so the feature tree exists.')
        assert REBOUND_PART == 'Line {line}: the Part variable is rebound.'
        assert REBOUND_PART_FIX == (
            'Freeze Features… will not rewrite a file that reassigns the Part.')
        assert STALE_DOCUMENT == (
            'The document changed while Freeze Features… was open.')
        assert STALE_DOCUMENT_FIX == (
            'Cancel, then open Freeze Features… on this document.')
        assert STALE_MODEL == (
            'The evaluated Part changed while Freeze Features… was open.')
        assert STALE_MODEL_FIX == (
            'Cancel, then open Freeze Features… again.')
        assert STALE_SOURCE == (
            'The file changed while Freeze Features… was open.')
        assert STALE_SOURCE_FIX == (
            'Cancel, then open Freeze Features… again.')
        assert REPLACE_FAILED_FIX == 'The feature tree is unchanged.'
        assert REBUILD_FAILED == (
            'The freeze boundary was written, but rebuild did not run.')
        assert REBUILD_FAILED_FIX == (
            'Run (F5) to rebuild. Undo restores the authored source.')
        assert UNSUPPORTED_FREEZE_FIX == (
            "Author part.freeze(after='Name') or part.unfreeze() at module "
            'scope. freeze(None) does not unfreeze.')
        assert SKETCH_MODE == (
            'Freeze Features… is a part command. Finish or exit the sketch first.')
        assert str(Refusal(STALE_SOURCE, STALE_SOURCE_FIX)) == (
            'The file changed while Freeze Features… was open. '
            'Cancel, then open Freeze Features… again.')
        assert str(Refusal(STALE_MODEL, STALE_MODEL_FIX)) == (
            'The evaluated Part changed while Freeze Features… was open. '
            'Cancel, then open Freeze Features… again.')
        assert str(Refusal(STALE_DOCUMENT, STALE_DOCUMENT_FIX)) == (
            'The document changed while Freeze Features… was open. '
            'Cancel, then open Freeze Features… on this document.')


def _rebind_source(extra: str) -> str:
    return HOST + 'keep = part\n' + extra


def _assert_source_refused(source: str) -> None:
    host = FreezeHost()
    host._source = source
    session = capture_session(host)
    before = source.encode('utf-8')
    result = apply_freeze_to_window(host, 'Pad', session=session)
    assert isinstance(result, Refusal), source
    assert 'rebound' in result.message
    assert result.fix == (
        'Freeze Features… will not rewrite a file that reassigns the Part.')
    assert host._source.encode('utf-8') == before
    assert host.writes == []
    assert host.rebuilds == 0
    assert host.stack.peek_undo() is None


def _assert_rebind_refused(extra: str) -> None:
    _assert_source_refused(_rebind_source(extra))


def _assert_rebind_allowed(extra: str) -> None:
    source = _rebind_source(extra)
    host = FreezeHost()
    host._source = source
    session = capture_session(host)
    result = apply_freeze_to_window(host, 'Pad', session=session)
    assert not isinstance(result, Refusal), result
    assert "part.freeze(after='Pad')" in host._source
    assert host.writes == ['Freeze through Pad']
    assert host.rebuilds == 1
    assert host.stack.peek_undo() is not None


class TestReceiverBindPreflight:
    def test_assign(self):
        _assert_rebind_refused('part = keep\n')

    def test_augassign(self):
        _assert_rebind_refused('part += keep\n')

    def test_annassign(self):
        _assert_rebind_refused('part: object = keep\n')

    def test_named_expr(self):
        _assert_rebind_refused('if (part := keep):\n    pass\n')

    def test_delete(self):
        _assert_rebind_refused('del part\n')

    def test_function_def(self):
        _assert_rebind_refused('def part():\n    return None\n')

    def test_async_function_def(self):
        _assert_rebind_refused('async def part():\n    return None\n')

    def test_class_def(self):
        _assert_rebind_refused('class part:\n    pass\n')

    def test_import_as(self):
        _assert_rebind_refused('import kenforma as part\n')

    def test_import_from_as(self):
        _assert_rebind_refused('from kenforma.units import inch as part\n')

    def test_for_target(self):
        _assert_rebind_refused('for part in (None,):\n    pass\n')

    def test_async_for_target(self):
        _assert_rebind_allowed(
            'async def _ago():\n    async for part in (None,):\n        pass\n')

    def test_with_as(self):
        _assert_rebind_refused('with nullcontext(None) as part:\n    pass\n')

    def test_async_with_as(self):
        _assert_rebind_allowed(
            'async def _ago():\n'
            '    async with nullcontext(None) as part:\n'
            '        pass\n')

    def test_except_as(self):
        _assert_rebind_refused(
            'try:\n    x = 1\nexcept Exception as part:\n    pass\n')

    def test_match_as(self):
        _assert_rebind_refused('match 0:\n    case part:\n        pass\n')

    def test_match_star(self):
        _assert_rebind_refused('match []:\n    case [*part]:\n        pass\n')

    def test_match_mapping(self):
        _assert_rebind_refused('match {}:\n    case {**part}:\n        pass\n')

    def test_global_declaration(self):
        _assert_rebind_allowed(
            'def _inner():\n    global part\n    return part\n')

    def test_nonlocal_declaration(self):
        _assert_rebind_allowed(
            'def _outer():\n'
            '    part = None\n'
            '    def _inner():\n'
            '        nonlocal part\n'
            '        part = 1\n'
            '    return _inner\n')

    def test_tuple_unpack(self):
        _assert_rebind_refused('part, unused = (None, 1)\n')

    def test_nested_if_assign(self):
        _assert_rebind_refused('if True:\n    part = None\n')

    def test_wrong_object_for_loop_does_not_write(self):
        extra = (
            'class Decoy:\n'
            '    def freeze(self, **kw):\n'
            '        return None\n'
            'for part in (Decoy(),):\n'
            '    pass\n'
        )
        _assert_rebind_refused(extra)

    def test_local_assign_in_uncalled_def_is_allowed(self):
        _assert_rebind_allowed('def helper():\n    part = None\n')

    def test_local_walrus_in_uncalled_def_is_allowed(self):
        _assert_rebind_allowed('def helper():\n    (part := None)\n')

    def test_local_walrus_in_uncalled_def_comprehension_is_allowed(self):
        _assert_rebind_allowed(
            'def helper():\n    [(part := x) for x in range(2)]\n')

    def test_local_walrus_in_lambda_is_allowed(self):
        _assert_rebind_allowed('f = lambda: (part := None)\n')

    def test_global_walrus_in_uncalled_def_is_refused(self):
        _assert_rebind_refused(
            'def helper():\n    global part\n    (part := None)\n')

    def test_read_only_global_is_allowed(self):
        _assert_rebind_allowed(
            'def helper():\n    global part\n    return part\n')

    def test_nonlocal_namesake_is_allowed(self):
        _assert_rebind_allowed(
            'def outer():\n'
            '    part = 0\n'
            '    def inner():\n'
            '        nonlocal part\n'
            '        part = 1\n'
            '    inner()\n'
            '    return part\n')

    def test_comprehension_target_is_allowed(self):
        _assert_rebind_allowed('values = [0 for part in (None,)]\n')

    def test_global_bind_after_constructor(self):
        _assert_rebind_refused(
            'def reset():\n    global part\n    part = None\n')

    def test_global_bind_before_constructor(self):
        prefix = (
            'def reset():\n'
            '    global part\n'
            '    part = None\n'
        )
        _assert_source_refused(prefix + HOST + 'keep = part\nreset()\n')

    def test_globals_subscript_assignment(self):
        _assert_rebind_refused('globals()["part"] = None\n')

    def test_locals_subscript_assignment(self):
        _assert_rebind_refused('locals()["part"] = None\n')

    def test_vars_call(self):
        _assert_rebind_refused('vars()\n')

    def test_globals_inside_function(self):
        _assert_rebind_refused(
            'def reset():\n    globals()["part"] = None\n')

    def test_same_line_del(self):
        source = HOST.replace(
            '    registry=ColorRegistry(),\n)',
            '    registry=ColorRegistry(),\n); keep=part; del part',
            1,
        )
        _assert_source_refused(source)

    def test_same_line_walrus(self):
        source = HOST.replace(
            '    registry=ColorRegistry(),\n)',
            '    registry=ColorRegistry(),\n); keep=part; (part := None)',
            1,
        )
        _assert_source_refused(source)

    def test_same_line_import_from_as(self):
        source = HOST.replace(
            '    registry=ColorRegistry(),\n)',
            '    registry=ColorRegistry(),\n'
            '); keep=part; from kenforma.units import inch as part',
            1,
        )
        _assert_source_refused(source)

    def test_default_expression_walrus(self):
        _assert_rebind_refused(
            'def helper(arg=(part := None)):\n    pass\n')

    def test_global_nested_default_walrus_after(self):
        _assert_rebind_refused(
            'def reset():\n'
            '    global part\n'
            '    def inner(arg=(part := None)):\n'
            '        pass\n'
        )

    def test_global_nested_default_walrus_before(self):
        prefix = (
            'def reset():\n'
            '    global part\n'
            '    def inner(arg=(part := None)):\n'
            '        pass\n'
        )
        _assert_source_refused(prefix + HOST + 'keep = part\nreset()\n')

    def test_class_if_global_method(self):
        _assert_rebind_refused(
            'class Mutator:\n'
            '    if True:\n'
            '        def reset():\n'
            '            global part\n'
            '            part = None\n'
            'Mutator.reset()\n'
        )

    def test_class_body_global(self):
        _assert_rebind_refused(
            'class Mutator:\n'
            '    global part\n'
            '    part = None\n'
        )

    def test_class_base_walrus(self):
        _assert_rebind_refused(
            'class Mutator(object if (part := None) is None else object):\n'
            '    pass\n'
        )

    def test_class_body_walrus_is_refused(self):
        extra = 'class C:\n    (part := None)\n'
        source = _rebind_source(extra)
        host = FreezeHost()
        host._source = source
        session = capture_session(host)
        before = source.encode('utf-8')
        result = apply_freeze_to_window(host, 'Pad', session=session)
        assert isinstance(result, Refusal), source
        assert result.message == 'Line 26: the Part variable is rebound.'
        assert result.message == REBOUND_PART.format(line=26)
        assert result.fix == (
            'Freeze Features… will not rewrite a file that reassigns the Part.')
        assert result.fix == REBOUND_PART_FIX
        assert host._source.encode('utf-8') == before
        assert host.writes == []
        assert host.rebuilds == 0
        assert host.stack.peek_undo() is None

    def test_class_attribute_named_part_is_allowed(self):
        _assert_rebind_allowed(
            'class Holder:\n'
            '    part = None\n'
        )


class TestUnicodeOffsets:
    def test_unfreeze_after_non_ascii_literal_rewrites_the_call(self):
        source = HOST + 'note="é"; part.freeze(after="Pad"); # keep\n'
        part = _run(source)
        result = apply_freeze_boundary(source, None, part=part)
        assert not isinstance(result, Refusal), result
        expected = HOST + 'note="é"; part.unfreeze(); # keep\n'
        assert result.text == expected
        assert result.text.encode('utf-8') == expected.encode('utf-8')
        assert 'ppart.unfreeze' not in result.text

    def test_freeze_after_non_ascii_literal_rewrites_the_call(self):
        source = HOST + 'note="é"; part.freeze(after="Pad"); # keep\n'
        part = _run(source)
        result = apply_freeze_boundary(source, 'TopRound', part=part)
        assert not isinstance(result, Refusal), result
        expected = HOST + "note=\"é\"; part.freeze(after='TopRound'); # keep\n"
        assert result.text == expected
        assert result.text.encode('utf-8') == expected.encode('utf-8')


class TestReplaceExceptionContainment:
    def test_raising_replace_does_not_escape_apply_or_dialog(self, qapp):
        from kenforma.ui.product_freeze_dialog import FreezeFeaturesDialog

        host = FreezeHost()

        def _boom(after, *, label):
            raise RuntimeError('disk full')

        host._replace_feature_source = _boom
        session = capture_session(host)
        result = apply_freeze_to_window(host, 'Pad', session=session)
        assert isinstance(result, Refusal)
        assert result.message == 'disk full'
        assert result.fix == 'The feature tree is unchanged.'
        assert host.writes == []
        assert host.stack.peek_undo() is None
        dlg = FreezeFeaturesDialog(window=host)
        assert dlg.commit_freeze() is False
        assert dlg.last_error == (
            'disk full The feature tree is unchanged.')
        assert host._source == HOST
        _teardown(dlg)


class TestStyleChangeRestyle:
    def test_open_dialog_restyles_on_style_change(self, qapp):
        from PyQt6.QtCore import QEvent
        from PyQt6.QtWidgets import QApplication

        from kenforma.ui.product_freeze_dialog import FreezeFeaturesDialog
        from kenforma.ui.theme import (
            PALETTE_A_NAME, PALETTE_B_NAME, chrome_tokens, set_current_theme,
        )

        dlg = None
        try:
            set_current_theme(PALETTE_A_NAME, settings=None)
            host = FreezeHost()
            dlg = FreezeFeaturesDialog(window=host)
            before = dlg.styleSheet()
            assert chrome_tokens()['window'] in before
            set_current_theme(PALETTE_B_NAME, settings=None)
            QApplication.sendEvent(dlg, QEvent(QEvent.Type.StyleChange))
            qapp.processEvents()
            after = dlg.styleSheet()
            assert before != after
            assert chrome_tokens()['window'] in after
            assert chrome_tokens()['accent'] in after
        finally:
            set_current_theme(PALETTE_A_NAME, settings=None)
            _teardown(dlg)


class TestHostUndo:
    def test_apply_undo_redo_and_noops(self):
        host = FreezeHost()
        session = capture_session(host)
        preview = preview_boundary(host._last_part, 'Pad')
        assert preview.current_after is None
        assert 'Pad' in preview.prefix
        assert host._last_part.freeze_after is None
        edit = apply_freeze_to_window(host, 'Pad', session=session)
        assert not isinstance(edit, Refusal), edit
        assert host.rebuilds == 1
        assert host.ran_now == 0
        assert len(host.writes) == 1
        undo = host.stack.peek_undo()
        assert undo is not None
        assert undo.label == 'Freeze through Pad'
        assert host._last_part.freeze_after == 'Pad'
        assert "part.freeze(after='Pad')" in host._source
        taken = host.undo()
        assert taken is not None
        assert host._source == HOST
        assert host._last_part.freeze_after is None
        host.redo()
        assert host._last_part.freeze_after == 'Pad'
        session = capture_session(host)
        noop = apply_freeze_to_window(host, 'Pad', session=session)
        assert noop.text == host._source
        assert host.rebuilds == 1
        assert len(host.writes) == 1
        session = capture_session(host)
        moved = apply_freeze_to_window(host, 'TopRound', session=session)
        assert not isinstance(moved, Refusal), moved
        assert host._last_part.freeze_after == 'TopRound'
        assert host.rebuilds == 2
        session = capture_session(host)
        cleared = apply_freeze_to_window(host, None, session=session)
        assert not isinstance(cleared, Refusal), cleared
        assert host._last_part.freeze_after is None
        assert 'unfreeze()' in host._source
        assert host.rebuilds == 3

    def test_stale_and_failed_replace_do_not_write(self):
        host = FreezeHost()
        session = capture_session(host)
        host._source = HOST + '# edited\n'
        refused = apply_freeze_to_window(host, 'Pad', session=session)
        assert isinstance(refused, Refusal)
        assert refused.message == STALE_SOURCE
        assert str(refused) == (
            'The file changed while Freeze Features… was open. '
            'Cancel, then open Freeze Features… again.')
        assert host.writes == []
        assert host.rebuilds == 0
        assert host.stack.peek_undo() is None
        host._source = HOST
        other = Part(
            name='other',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
        )
        host._last_part = other
        refused = apply_freeze_to_window(host, 'Pad', session=session)
        assert isinstance(refused, Refusal)
        assert refused.message == STALE_MODEL
        assert str(refused) == (
            'The evaluated Part changed while Freeze Features… was open. '
            'Cancel, then open Freeze Features… again.')
        host._last_part = host._part
        host.replace_ok = False
        refused = apply_freeze_to_window(host, 'Pad', session=session)
        assert isinstance(refused, Refusal)
        assert host.rebuilds == 0
        assert host.stack.peek_undo() is None
        assert host._source == HOST


def test_palette_opens_manager(qapp, monkeypatch):
    from PyQt6.QtWidgets import QDialog

    from kenforma.ui.command_palette import bind_catalog

    host = FreezeHost()
    opened = []

    def fake_exec(self):
        opened.append(self)
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(QDialog, 'exec', fake_exec)
    sys.modules.pop(DIALOG, None)
    bound = bind_catalog(host, context='part')
    drawing = bind_catalog(host, context='drawing')
    assert all(row.spec.key != KEY_FREEZE_FEATURES for row in drawing)
    row = next(item for item in bound if item.spec.key == KEY_FREEZE_FEATURES)
    assert row.spec.title == TITLE_FREEZE_FEATURES
    assert DIALOG not in sys.modules
    row.trigger()
    assert len(opened) == 1
    assert opened[0].objectName() == 'freezeFeaturesDialog'
    assert opened[0].windowTitle() == TITLE_FREEZE_FEATURES
    _teardown(opened[0])


def test_manager_preview_keyboard_cancel(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from kenforma.ui.product_freeze_dialog import (
        CANCEL_LABEL, FREEZE_THROUGH_LABEL, UNFREEZE_LABEL,
        FreezeFeaturesDialog,
    )

    host = FreezeHost()
    dlg = FreezeFeaturesDialog(window=host)
    dlg.show()
    qapp.processEvents()
    assert 'not suppression' in dlg._explain.text()
    assert dlg.current_boundary() is None
    assert dlg.select_name('Pad')
    assert 'freeze through Pad' in dlg.preview_text()
    assert dlg.affected_count() >= 1
    assert dlg._freeze_btn.text() == FREEZE_THROUGH_LABEL
    assert dlg._unfreeze_btn.text() == UNFREEZE_LABEL
    assert dlg._cancel_btn.text() == CANCEL_LABEL
    assert dlg._unfreeze_btn.isEnabled() is False
    assert dlg._list.accessibleName() == 'Feature history'
    before = host._source
    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert dlg.committed is False
    assert host._source == before
    assert host.rebuilds == 0
    assert host.stack.peek_undo() is None
    _teardown(dlg)

    dlg = FreezeFeaturesDialog(window=host)
    dlg.select_name('Pad')
    dlg.reject()
    assert host._source == before
    assert host.rebuilds == 0
    _teardown(dlg)


def test_manager_freeze_move_unfreeze(qapp):
    from kenforma.ui.product_freeze_dialog import FreezeFeaturesDialog

    host = FreezeHost()
    dlg = FreezeFeaturesDialog(window=host)
    dlg.select_name('Pad')
    assert dlg.commit_freeze() is True, dlg.last_error
    assert host._last_part.freeze_after == 'Pad'
    assert host.rebuilds == 1
    assert host.ran_now == 0
    dlg.select_name('TopRound')
    assert 'freeze through TopRound' in dlg.preview_text()
    assert dlg.commit_freeze() is True, dlg.last_error
    assert host._last_part.freeze_after == 'TopRound'
    assert dlg.commit_unfreeze() is True, dlg.last_error
    assert host._last_part.freeze_after is None
    assert 'unfreeze()' in host._source
    taken = host.undo()
    assert taken is not None
    assert host._last_part.freeze_after == 'TopRound'
    _teardown(dlg)


def test_manager_refusals(qapp):
    from kenforma.ui.product_freeze_dialog import FreezeFeaturesDialog

    host = FreezeHost()
    dlg = FreezeFeaturesDialog(window=host)
    host._source = HOST + '# stale\n'
    dlg.select_name('Pad')
    assert dlg.commit_freeze() is False
    assert dlg.last_error == (
        'The file changed while Freeze Features… was open. '
        'Cancel, then open Freeze Features… again.')
    assert host.writes == []
    assert host.rebuilds == 0
    _teardown(dlg)

    host = FreezeHost()
    dlg = FreezeFeaturesDialog(window=host)
    other = Part(
        name='other',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    host._last_part = other
    dlg.select_name('Pad')
    assert dlg.commit_freeze() is False
    assert dlg.last_error == (
        'The evaluated Part changed while Freeze Features… was open. '
        'Cancel, then open Freeze Features… again.')
    assert host.writes == []
    host._last_part = host._part
    _teardown(dlg)

    host = FreezeHost()
    dlg = FreezeFeaturesDialog(window=host)
    source_a = host._source
    part_a = host._last_part
    host.restore_document(HOST_B, 'doc-b', _run(HOST_B))
    dlg.select_name('Pad')
    assert dlg.commit_freeze() is False
    assert dlg.last_error == (
        'The document changed while Freeze Features… was open. '
        'Cancel, then open Freeze Features… on this document.')
    assert host._source == HOST_B
    assert host.writes == []
    host.restore_document(source_a, 'doc-a', part_a)
    assert dlg.commit_freeze() is True, dlg.last_error
    assert host._last_part.freeze_after == 'Pad'
    _teardown(dlg)

    host = FreezeHost()
    dlg = FreezeFeaturesDialog(window=host)
    pad = host._last_part.get_feature('Pad')
    pad.status = FeatureStatus.ERROR
    dlg.select_name('TopRound')
    assert dlg.commit_freeze() is False
    assert "Cannot freeze after 'TopRound'" in dlg.last_error
    assert host.writes == []
    assert host._last_part.freeze_after is None
    _teardown(dlg)

    host = FreezeHost()
    dlg = FreezeFeaturesDialog(window=host)
    assert dlg.select_name('NoSuchFeature') is False
    refused = apply_freeze_boundary(
        host._source, 'NoSuchFeature', part=host._last_part)
    assert isinstance(refused, Refusal)
    assert 'was not found' in refused.message
    _teardown(dlg)


def test_unsupported_source_refuses_apply(qapp):
    from kenforma.ui.product_freeze_dialog import FreezeFeaturesDialog

    source = HOST + "name = 'Pad'\npart.freeze(after=name)\n"
    part = _run(HOST)
    host = FreezeHost()
    host._source = source
    host._part = part
    host._last_part = part
    dlg = FreezeFeaturesDialog(window=host)
    dlg.select_name('Pad')
    assert dlg.commit_freeze() is False
    assert dlg.last_error
    assert host.writes == []
    _teardown(dlg)


@pytest.mark.xdist_group('real_display_focus')
def test_tab_order_and_focus(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from kenforma.ui.product_freeze_dialog import FreezeFeaturesDialog

    host = FreezeHost(HOST + "part.freeze(after='Pad')\n")
    dlg = FreezeFeaturesDialog(window=host)
    dlg.show()
    qapp.processEvents()
    dlg._list.setFocus()
    qapp.processEvents()
    assert dlg.focusWidget() is not None
    assert dlg.focusWidget().objectName() == 'freezeHistory'
    QTest.keyClick(dlg, Qt.Key.Key_Tab)
    qapp.processEvents()
    assert dlg.focusWidget().objectName() == 'freezeThroughSelected'
    QTest.keyClick(dlg, Qt.Key.Key_Tab)
    qapp.processEvents()
    assert dlg.focusWidget().objectName() == 'freezeUnfreeze'
    QTest.keyClick(dlg, Qt.Key.Key_Tab)
    qapp.processEvents()
    assert dlg.focusWidget().objectName() == 'freezeCancel'
    _teardown(dlg)


def _shot(widget, name: str) -> str:
    from PyQt6.QtWidgets import QApplication

    widget.show()
    widget.raise_()
    QApplication.processEvents()
    path = f'{SHOT_PREFIX}-{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull(), name
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path


def test_offscreen_screenshots_light_dark(qapp):
    from kenforma.ui.product_freeze_dialog import FreezeFeaturesDialog
    from kenforma.ui.theme import PALETTE_A_NAME, PALETTE_B_NAME, set_current_theme

    host = FreezeHost()
    shots = []
    try:
        for theme, tag in ((PALETTE_A_NAME, 'dark'), (PALETTE_B_NAME, 'light')):
            set_current_theme(theme, settings=None)
            dlg = FreezeFeaturesDialog(window=host)
            dlg.show()
            qapp.processEvents()
            dlg.select_name('TopRound')
            qapp.processEvents()
            shots.append(_shot(dlg, f'before-preview-{tag}'))
            dlg.select_name('Pad')
            qapp.processEvents()
            shots.append(_shot(dlg, f'after-preview-{tag}'))
            dlg._list.setFocus()
            qapp.processEvents()
            shots.append(_shot(dlg, f'focus-{tag}'))
            host._source = HOST + '# stale\n'
            dlg.select_name('Pad')
            assert dlg.commit_freeze() is False
            qapp.processEvents()
            shots.append(_shot(dlg, f'stale-{tag}'))
            host._source = HOST
            _teardown(dlg)
    finally:
        set_current_theme(PALETTE_A_NAME, settings=None)
    assert len(shots) == 8
