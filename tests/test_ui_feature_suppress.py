"""File suppress / unsuppress. Plain tier. Display undo is marked."""

from __future__ import annotations

import ast
from types import SimpleNamespace

import pytest

from kenforma.ui.feature_suppress import (
    apply_suppress,
    apply_unsuppress,
    menu_label,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import (
    CHORD_SUPPRESS,
    HELP_CHORDS,
    PALETTE_COMMANDS,
)


_BOSS = '''\
part = Part()

@part.sketch(part.XY_plane)
def profile(sk):
    sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                 (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
    return sk

boss = part.extrude(profile, depth=1 * mm, name='Boss1')
'''

_BARE = '''\
part = Part()

@part.sketch(part.XY_plane)
def a(sk):
    sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                 (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
    return sk

part.extrude(a, depth=1 * mm)

@part.sketch(part.XY_plane)
def b(sk):
    sk.polyline([(20 * mm, 0 * mm), (30 * mm, 0 * mm),
                 (30 * mm, 10 * mm), (20 * mm, 10 * mm)])
    return sk

part.extrude(b, depth=1 * mm)

@part.sketch(part.XY_plane)
def c(sk):
    sk.polyline([(40 * mm, 0 * mm), (50 * mm, 0 * mm),
                 (50 * mm, 10 * mm), (40 * mm, 10 * mm)])
    return sk

part.extrude(c, depth=1 * mm)
'''


def _rows(part):
    from kenforma.ui.feature_name import features_in_use
    return features_in_use(part)


def _run(source, tmp_path, name):
    from kenforma.runner import KenformaRunner
    path = tmp_path / name
    path.write_text(source, encoding='utf-8')
    result = KenformaRunner().run(str(path))
    assert result.success, result.errors
    return result.part


class TestLiterals:
    def test_menu_labels(self):
        assert menu_label('Boss1', file_suppressed=False) == 'Suppress "Boss1"'
        assert menu_label('Boss1', file_suppressed=True) == 'Unsuppress "Boss1"'

    def test_palette_and_help_chord(self):
        row = next(cmd for cmd in PALETTE_COMMANDS if cmd.key == 'suppress_feature')
        assert row.title == 'Suppress feature'
        assert row.shortcut == CHORD_SUPPRESS
        assert CHORD_SUPPRESS == 'Ctrl+Shift+B'
        help_row = next(item for item in HELP_CHORDS if item.chord == CHORD_SUPPRESS)
        assert help_row.group == 'Model'
        assert help_row.action == 'Suppress or unsuppress the selected feature'

    def test_decision_5_refusals(self):
        edit = apply_suppress(
            'boss = parts[0].extrude(a, name="Boss1")\n', 'Boss1',
            taken_names=(('Boss1', 'extrude', 'Boss'),))
        assert isinstance(edit, Refusal)
        assert edit.message == (
            "Kenforma can't tell which part variable makes Boss1."
        )
        nested = (
            'def helper():\n'
            '    part.suppress("Boss1")\n'
            'part.suppress("Boss1")\n'
        )
        refused = apply_unsuppress(nested, 'Boss1')
        assert isinstance(refused, Refusal)
        assert refused.message == (
            "Kenforma can't remove the suppress of Boss1."
        )
        assert refused.fix == (
            'One of those lines is inside a block (a function, loop, '
            'if, try, with, or match). Move it out, then unsuppress.'
        )


class TestRewrite:
    def test_uses_the_real_receiver_and_one_edit_list(self):
        edit = apply_suppress(_BOSS, 'Boss1')
        assert not isinstance(edit, Refusal), getattr(edit, 'message', edit)
        assert edit.summary == 'Suppress Boss1'
        assert edit.text == _BOSS + "part.suppress('Boss1')\n"
        assert edit.edits
        written = _apply_edits(_BOSS, edit.edits)
        assert written == edit.text
        back = apply_unsuppress(edit.text, 'Boss1')
        assert not isinstance(back, Refusal), back
        assert back.summary == 'Unsuppress Boss1'
        assert back.text == _BOSS

    def test_unsuppress_deletes_a_moved_line(self):
        edit = apply_suppress(_BOSS, 'Boss1')
        assert not isinstance(edit, Refusal)
        moved = edit.text.replace(
            "part.suppress('Boss1')\n", '')
        # Put the line at the end, away from the definition.
        if not moved.endswith('\n'):
            moved += '\n'
        moved += "part.suppress('Boss1')\n"
        back = apply_unsuppress(moved, 'Boss1')
        assert not isinstance(back, Refusal), back
        assert "suppress" not in back.text
        assert len(back.edits) == 1

    def test_unsuppress_of_distant_lines_is_one_list(self):
        source = (
            _BOSS
            + "\npart.suppress('Boss1')\n\n"
            + "x = 1\n\n"
            + "part.suppress('Boss1')\n"
        )
        # The definition edit may already contain one suppress. Add
        # another far away by starting from a file that has two.
        source = (
            "boss = part.extrude(profile, depth=1 * mm, name='Boss1')\n"
            "part.suppress('Boss1')\n"
            "\n"
            "y = 2\n"
            "\n"
            "part.suppress(\"Boss1\")\n"
        )
        edit = apply_unsuppress(source, 'Boss1')
        assert not isinstance(edit, Refusal), edit
        assert 'suppress' not in edit.text
        assert len(edit.edits) == 2
        assert edit.edits[0][0] < edit.edits[1][0]

    def test_nested_suppress_leaves_the_buffer(self):
        source = (
            "boss = part.extrude(profile, name='Boss1')\n"
            "part.suppress('Boss1')\n"
            "def helper():\n"
            "    part.suppress('Boss1')\n"
        )
        edit = apply_unsuppress(source, 'Boss1')
        assert isinstance(edit, Refusal)
        assert edit.message == "Kenforma can't remove the suppress of Boss1."

    def test_receiver_that_is_not_a_plain_name(self):
        source = "boss = parts[0].extrude(profile, name='Boss1')\n"
        edit = apply_suppress(source, 'Boss1', taken_names=(
            ('Boss1', 'extrude', 'Boss'),))
        assert isinstance(edit, Refusal)
        assert edit.message == (
            "Kenforma can't tell which part variable makes Boss1."
        )

    def test_cant_tell_when_the_call_is_in_a_loop(self):
        source = (
            "for depth in (1, 2):\n"
            "    part.extrude(profile, depth=depth * mm, name='Boss1')\n"
        )
        edit = apply_suppress(
            source, 'Boss1',
            taken_names=(('Boss1', 'extrude', 'Boss'),))
        assert isinstance(edit, Refusal)
        assert edit.message == "Kenforma can't tell which call makes Boss1."
        assert edit.fix == (
            'It is made in a loop, an if, or a helper. '
            'Suppress it in the source.'
        )

    def test_bare_boss2_stays_suppressed_after_an_earlier_extrude(
            self, tmp_path):
        part = _run(_BARE, tmp_path, 'bare.kenforma')
        names = [node.name for node in part.features if node.kind == 'extrude']
        assert names == ['Boss1', 'Boss2', 'Boss3']
        edit = apply_suppress(
            _BARE, 'Boss2', taken_names=_rows(part))
        assert not isinstance(edit, Refusal), edit
        assert "name='Boss2'" in edit.text
        assert "part.suppress('Boss2')" in edit.text
        # The later sibling's number does not move, so it stays bare.
        assert "name='Boss3'" not in edit.text
        pinned = _run(edit.text, tmp_path, 'pinned.kenforma')
        assert pinned.get_feature('Boss2').suppressed is True
        assert pinned.get_feature('Boss3').suppressed is False
        assert pinned.get_feature('Boss3').name == 'Boss3'
        # An earlier bare extrude is named Boss2 as well: a later
        # literal is taken from that call onward, not before
        # (predict_auto_names). The string form then refuses the
        # duplicate instead of suppressing the wrong body.
        earlier = (
            "@part.sketch(part.XY_plane)\n"
            "def d(sk):\n"
            "    sk.polyline([(60 * mm, 0 * mm), (70 * mm, 0 * mm),\n"
            "                 (70 * mm, 10 * mm), (60 * mm, 10 * mm)])\n"
            "    return sk\n"
            "\n"
            "part.extrude(d, depth=1 * mm)\n\n"
        )
        inserted = edit.text.replace(
            'part = Part()\n\n', 'part = Part()\n\n' + earlier, 1)
        from kenforma.runner import KenformaRunner
        path = tmp_path / 'earlier.kenforma'
        path.write_text(inserted, encoding='utf-8')
        result = KenformaRunner().run(str(path))
        assert result.success is False
        assert result.errors == [
            "Feature name 'Boss2' is ambiguous. Name the occurrence: "
            "'Boss2' (extrude), 'Boss2.occ_2' (extrude)."
        ]


class TestCommentAndDuplicate:
    def test_a_trailing_comment_stays_on_its_line(self):
        source = (
            "boss = part.extrude(profile, depth=1 * mm, name='Boss1')  # main\n"
        )
        edit = apply_suppress(source, 'Boss1')
        assert not isinstance(edit, Refusal), getattr(edit, 'message', edit)
        assert edit.text == (
            "boss = part.extrude(profile, depth=1 * mm, name='Boss1')  # main\n"
            "part.suppress('Boss1')\n"
        )
        back = apply_unsuppress(edit.text, 'Boss1')
        assert not isinstance(back, Refusal), back
        assert back.text == source

    def test_a_second_suppress_makes_no_write(self):
        first = apply_suppress(_BOSS, 'Boss1')
        assert not isinstance(first, Refusal), first
        again = apply_suppress(first.text, 'Boss1')
        assert isinstance(again, Refusal)
        assert again.message == 'Boss1 is already suppressed in the file.'
        assert again.fix == 'Use Unsuppress.'


class TestNestedBlocks:
    def test_try_suppress_then_unsuppress_is_byte_identical(self):
        source = (
            "boss = part.extrude(profile, depth=1 * mm, name='Boss1')\n"
            "try:\n"
            "    kept = 1\n"
            "except Exception:\n"
            "    pass\n"
        )
        edit = apply_suppress(source, 'Boss1')
        assert not isinstance(edit, Refusal), getattr(edit, 'message', edit)
        assert edit.summary == 'Suppress Boss1'
        assert edit.text == (
            "boss = part.extrude(profile, depth=1 * mm, name='Boss1')\n"
            "part.suppress('Boss1')\n"
            "try:\n"
            "    kept = 1\n"
            "except Exception:\n"
            "    pass\n"
        )
        back = apply_unsuppress(edit.text, 'Boss1')
        assert not isinstance(back, Refusal), back
        assert back.summary == 'Unsuppress Boss1'
        assert back.text == source

    def test_with_and_match_round_trip(self):
        sources = (
            (
                "boss = part.extrude(profile, depth=1 * mm, name='Boss1')\n"
                "with context():\n"
                "    kept = 1\n"
            ),
            (
                "boss = part.extrude(profile, depth=1 * mm, name='Boss1')\n"
                "match kind:\n"
                "    case 'a':\n"
                "        kept = 1\n"
            ),
        )
        for source in sources:
            edit = apply_suppress(source, 'Boss1')
            assert not isinstance(edit, Refusal), getattr(edit, 'message', edit)
            back = apply_unsuppress(edit.text, 'Boss1')
            assert not isinstance(back, Refusal), back
            assert back.text == source

    def test_a_suppress_inside_try_with_or_match_is_left_alone(self):
        sources = (
            "try:\n"
            "    part.suppress('Boss1')\n"
            "except Exception:\n"
            "    pass\n",
            "with context():\n"
            "    part.suppress('Boss1')\n",
            "match kind:\n"
            "    case 'a':\n"
            "        part.suppress('Boss1')\n",
            "async with context():\n"
            "    part.suppress('Boss1')\n",
        )
        if hasattr(ast, 'TryStar'):
            sources = sources + (
                "try:\n"
                "    part.suppress('Boss1')\n"
                "except* Exception:\n"
                "    pass\n",
            )
        for source in sources:
            before = source
            edit = apply_unsuppress(source, 'Boss1')
            assert isinstance(edit, Refusal), source
            assert edit.message == "Kenforma can't remove the suppress of Boss1."
            assert edit.fix == (
                'One of those lines is inside a block (a function, loop, '
                'if, try, with, or match). Move it out, then unsuppress.'
            )
            assert source == before
            both = source + "part.suppress('Boss1')\n"
            kept = apply_unsuppress(both, 'Boss1')
            assert isinstance(kept, Refusal)
            assert kept.message == "Kenforma can't remove the suppress of Boss1."
            assert both == source + "part.suppress('Boss1')\n"
            assert 'no module-scope suppress' not in (kept.fix or '')


def _apply_edits(source, edits):
    text = source
    for start, end, expected, replacement in sorted(
            edits, key=lambda item: item[0], reverse=True):
        assert text[start:end] == expected
        text = text[:start] + replacement + text[end:]
    return text


@pytest.mark.display
def test_one_ctrl_z_restores_a_pin_and_distant_deletes():
    pytest.importorskip('PyQt6.Qsci')
    from PyQt6.QtWidgets import QApplication
    from kenforma.ui.editor import KenformaEditor

    # The application has to stay referenced. A bare
    # ``QApplication([])`` is collected before the editor exists.
    _app = QApplication.instance() or QApplication([])
    assert _app is not None
    editor = KenformaEditor()
    editor.setText(_BARE)
    before = editor.text()
    # A stand-in part is not required: the bare file's own simulation
    # names Boss2 when the analysis claims it. Fall back to a typed
    # row list matching three extrudes.
    edit = apply_suppress(_BARE, 'Boss2', taken_names=(
        ('Boss1', 'extrude', 'Boss'),
        ('Boss2', 'extrude', 'Boss'),
        ('Boss3', 'extrude', 'Boss'),
    ))
    if isinstance(edit, Refusal):
        edit = apply_suppress(_BARE, 'Boss2')
    assert not isinstance(edit, Refusal), edit
    assert editor.replace_spans(list(edit.edits), label='Suppress') is None
    assert editor.is_modified() is True
    assert editor.text() != before
    editor.undo()
    assert editor.text() == before

    distant = (
        "boss = part.extrude(profile, name='Boss1')\n"
        "part.suppress('Boss1')\n"
        "\n"
        "y = 2\n"
        "\n"
        "part.suppress('Boss1')\n"
    )
    editor.setText(distant)
    before = editor.text()
    edit = apply_unsuppress(distant, 'Boss1')
    assert not isinstance(edit, Refusal), edit
    assert editor.replace_spans(list(edit.edits), label='Unsuppress') is None
    editor.undo()
    assert editor.text() == before
    ast.parse(distant)


class _Status:
    def __init__(self):
        self.errors = []
        self.messages = []
        self.results = []

    def show_error(self, text):
        self.errors.append(text)

    def show_message(self, text):
        self.messages.append(text)

    def update_from_result(self, result):
        self.results.append(result)

    def show_result(self, result):
        self.results.append(result)


class _Editor:
    def __init__(self, text):
        self._text = text
        self.calls = []
        self.source_undos = []

    def text(self):
        return self._text

    def replace_spans(self, edits, *, label='Suppress feature', source_undo=None):
        self.calls.append((list(edits), label))
        self.source_undos.append(source_undo)
        return None


class _LegacyEditor:
    """The hardware-quick stub: ``replace_spans`` has no ``source_undo``."""

    def __init__(self, text):
        self._text = text
        self.calls = []

    def text(self):
        return self._text

    def replace_spans(self, edits, label='Suppress feature'):
        self.calls.append((list(edits), label))
        return None


class _SuppressHost:
    def __init__(self, source, *, name='Boss1', assembly=None, part=None,
                 editor=None):
        from kenforma.ui.source_undo import SourceUndoStack
        self._editor = editor if editor is not None else _Editor(source)
        self._statusbar = _Status()
        self._mate_result = type('Mate', (), {'assembly': assembly})()
        self._selected_feature_name = name
        self._last_part = part
        self._source_undo = SourceUndoStack()
        self._dirty = False
        self.after_edit = 0
        self.run_now = 0

    def _update_title(self):
        return None

    def _run_now(self):
        self.run_now += 1

    def _run_now_after_edit(self):
        self.after_edit += 1


def test_suppress_selected_feature_on_a_stub():
    """Plain tier. No window, no display. The method is unbound."""
    from ._qt import require_qt

    require_qt(allow_module_level=False)
    from kenforma.ui.feature_tree import FeatureTreePanel
    from kenforma.ui.mainwindow import KenformaMainWindow

    feature = SimpleNamespace(name='Boss1', kind='extrude', method='extrude')
    part = SimpleNamespace(features=[feature], _file_suppressed_ids=set())

    host = _SuppressHost(_BOSS, part=part)
    KenformaMainWindow._suppress_selected_feature(host)
    assert host._editor.calls and host._editor.calls[0][1] == 'Suppress feature'
    assert len(host._editor.calls) == 1
    wrapper = host._editor.source_undos[0]
    assert wrapper is not host._source_undo
    wrapper.push('Suppress feature', 'before', 'after')
    assert host._source_undo.peek_undo().feature is True
    assert host.after_edit == 1
    assert host.run_now == 0
    assert host._statusbar.messages == ['Suppress Boss1']
    assert host._statusbar.errors == []

    suppressed = SimpleNamespace(
        features=[feature], _file_suppressed_ids={id(feature)})
    source = _BOSS + "part.suppress('Boss1')\n"
    host = _SuppressHost(source, part=suppressed)
    KenformaMainWindow._suppress_selected_feature(host)
    assert len(host._editor.calls) == 1
    assert host._editor.calls[0][1] == 'Suppress feature'
    assert host.after_edit == 1
    assert host.run_now == 0
    assert host._statusbar.messages == ['Unsuppress Boss1']
    written = _apply_edits(source, host._editor.calls[0][0])
    assert "suppress" not in written

    assembly = _SuppressHost(_BOSS, assembly=object(), part=part)
    KenformaMainWindow._suppress_selected_feature(assembly)
    assert assembly._statusbar.errors == [
        'Suppress a feature in its part file, not in the assembly.',
    ]
    assert assembly._editor.calls == []
    assert assembly.after_edit == 0
    assert assembly.run_now == 0

    empty = _SuppressHost(_BOSS, name='', part=part)
    KenformaMainWindow._suppress_selected_feature(empty)
    assert empty._statusbar.errors == [
        'Select a feature in the feature tree first.',
    ]
    assert empty._editor.calls == []
    assert empty.after_edit == 0
    assert empty.run_now == 0

    duplicate = _SuppressHost(source, part=part)
    KenformaMainWindow._suppress_selected_feature(duplicate)
    assert duplicate._statusbar.errors == [
        'Boss1 is already suppressed in the file.',
    ]
    assert duplicate._editor.calls == []
    assert duplicate.after_edit == 0
    assert duplicate.run_now == 0

    class _Panel:
        _file_suppresses = FeatureTreePanel._file_suppresses

        def __init__(self, part):
            self._part = part
            self._skip_tips = {}
            self._rollback_name = None

    tree = _Panel(suppressed)
    assert FeatureTreePanel._row_tooltip(tree, feature) == (
        'Boss1 is suppressed.'
    )
    assert FeatureTreePanel._file_suppress_click_text(tree, feature) == (
        'Boss1 is suppressed in the file. Use Unsuppress.'
    )
    rows = dict(FeatureTreePanel._context_actions(tree, feature))
    assert rows['suppress'] == 'Unsuppress "Boss1"'


def test_suppress_on_a_legacy_replace_spans_without_source_undo():
    """Hardware quick: ``_Editor.replace_spans`` used to omit ``source_undo``."""
    from ._qt import require_qt

    require_qt(allow_module_level=False)
    from kenforma.ui.mainwindow import KenformaMainWindow

    feature = SimpleNamespace(name='Boss1', kind='extrude', method='extrude')
    part = SimpleNamespace(features=[feature], _file_suppressed_ids=set())
    editor = _LegacyEditor(_BOSS)
    host = _SuppressHost(_BOSS, part=part, editor=editor)
    KenformaMainWindow._suppress_selected_feature(host)
    assert editor.calls and editor.calls[0][1] == 'Suppress feature'
    assert host.after_edit == 1
    assert host._statusbar.errors == []


class _Viewport:
    def __init__(self):
        self.parts = []
        self.assemblies = []

    def load_part(self, part):
        self.parts.append(part)

    def load_assembly(self, *args, **kwargs):
        self.assemblies.append(args)


class _RunHost:
    def __init__(self, source, last_part):
        self._editor = _Editor(source)
        self._statusbar = _Status()
        self._error_panel = _Status()
        self._viewport = _Viewport()
        self._last_part = last_part
        self._run_in_progress = False
        self._file_path = None
        self._dirty = False
        self._shader_error_active = False
        self._mate_result = None
        self._drawing_context_on = False
        self._interference_deferred = False
        self.emitted = []
        self.run_result_ready = SimpleNamespace(emit=self.emitted.append)

    def _invalidate_interference(self):
        return None

    def _make_cancel_callback(self):
        return lambda: False

    def _update_interference(self, report, *, has_assembly):
        return None

    def _clear_highlight(self):
        return None

    def _update_named_faces(self, result):
        return None

    def _update_feature_dag(self, result):
        return None

    def _update_configurations(self, result):
        return None

    def _update_explode_views(self, result):
        return None

    def _update_pmi(self, result):
        return None

    def _update_presentation(self, result):
        return None

    def _reapply_sketch_entry_isolation(self):
        return False

    def _update_mate_distance(self, result):
        return None

    def _report_failed_feature(self, result):
        return None

    def _refresh_undo_redo_actions(self):
        return None

    def _refresh_insert_actions(self):
        return None


def _screen(host):
    return (
        host._last_part,
        tuple(host._viewport.parts),
        tuple(host._viewport.assemblies),
        bool(host.emitted),
        host._statusbar.errors,
    )


def test_a_name_error_leaves_the_viewport_as_any_failed_run():
    """FeatureNameError is a failed run, not an unhandled bug."""
    from ._qt import require_qt

    require_qt(allow_module_level=False)
    from kenforma.ui.mainwindow import KenformaMainWindow

    sentinel = object()

    def drive(source):
        host = _RunHost(source, sentinel)
        KenformaMainWindow._run(host)
        return host

    syntax = drive('this is not python(\n')
    missed = drive(
        'part = Part(name="pending")\n'
        'part.suppress("Nope")\n'
    )
    assert missed.emitted[0].success is False
    assert missed.emitted[0].errors == ["No feature is named 'Nope'."]
    assert _screen(missed) == _screen(syntax)
    assert missed._last_part is sentinel
    assert missed._viewport.parts == []

    earlier = (
        "@part.sketch(part.XY_plane)\n"
        "def d(sk):\n"
        "    sk.polyline([(60 * mm, 0 * mm), (70 * mm, 0 * mm),\n"
        "                 (70 * mm, 10 * mm), (60 * mm, 10 * mm)])\n"
        "    return sk\n"
        "\n"
        "part.extrude(d, depth=1 * mm)\n\n"
    )
    pinned = apply_suppress(_BARE, 'Boss2', taken_names=(
        ('Boss1', 'extrude', 'Boss'),
        ('Boss2', 'extrude', 'Boss'),
        ('Boss3', 'extrude', 'Boss'),
    ))
    assert not isinstance(pinned, Refusal), pinned
    inserted = pinned.text.replace(
        'part = Part()\n\n', 'part = Part()\n\n' + earlier, 1)
    ambiguous = drive(inserted)
    assert ambiguous.emitted[0].success is False
    assert ambiguous.emitted[0].errors == [
        "Feature name 'Boss2' is ambiguous. Name the occurrence: "
        "'Boss2' (extrude), 'Boss2.occ_2' (extrude)."
    ]
    assert _screen(ambiguous) == _screen(syntax)
    assert ambiguous._last_part is sentinel
    assert ambiguous._viewport.parts == []
