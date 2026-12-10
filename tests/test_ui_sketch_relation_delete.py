"""
tests/test_ui_sketch_relation_delete.py
=======================================
Qt-free writer for deleting one sketch relation from source.
"""

from __future__ import annotations

from kenforma.runner import KenformaRunner
from kenforma.solver.solver import entity_dof
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_relation_delete import (
    MSG_CHANGED, MSG_LOOP, MSG_NOT_FOUND, MSG_PARSE, delete_relation,
)
from kenforma.ui.sketch_relations import (
    DELETE_RELATION_LABEL, RelationGlyph, collect_relations,
)
from kenforma.units import execute_kenforma_source


def _placed():
    return place_on_standard('xy')


def _glyph(kind, names, lineno, title='', arg_index=0, column=-1, call_index=-1):
    return RelationGlyph(
        relation_id=0,
        kind=kind,
        entity_name=names[0],
        entity_names=names,
        lineno=lineno,
        warning=False,
        letter=kind[:1].upper(),
        title=title or kind.replace('_', ' ').title(),
        anchor_uv=(0.0, 0.0),
        role='line',
        stack_uv=(1.0, 0.0),
        offset_uv=(0.0, 1.0),
        arg_index=arg_index,
        column=column,
        call_index=call_index,
    )


def _source(body: str) -> str:
    return (
        "from kenforma.units import mm\n"
        "from kenforma.part import Part\n"
        "\n"
        "part = Part(name='plate')\n"
        "\n"
        "@part.sketch(part.XY_plane)\n"
        "def profile(sk):\n"
        "    A = sk.point(0.0 * mm, 0.0 * mm, name='A')\n"
        "    B = sk.point(10.0 * mm, 0.0 * mm, name='B')\n"
        "    C = sk.point(0.0 * mm, 4.0 * mm, name='C')\n"
        "    D = sk.point(10.0 * mm, 4.0 * mm, name='D')\n"
        "    L1 = sk.line(A, B, name='L1')\n"
        "    L2 = sk.line(C, D, name='L2')\n"
        f"{body}"
        "    return sk\n"
    )


def _count_kind(source: str, kind: str) -> int:
    ns = execute_kenforma_source(source)
    sketch = ns['profile']()
    return sum(1 for expr in sketch.constraints if expr.kind == kind)


def test_single_arg_removes_the_statement():
    source = _source("    sk.constrain(sk.horizontal(L1))\n")
    lineno = source.splitlines().index('    sk.constrain(sk.horizontal(L1))') + 1
    before = _count_kind(source, 'horizontal')
    assert before == 1
    edit = delete_relation(source, _placed(), _glyph('horizontal', ('L1',), lineno,
                                                    title='Horizontal'))
    assert not isinstance(edit, Refusal), edit
    assert edit.text == _source('')
    assert edit.summary == 'Deleted Horizontal (L1)'
    assert _count_kind(edit.text, 'horizontal') == 0
    assert len(edit.edits) == 1


def test_multi_arg_removes_only_that_argument():
    source = _source(
        "    sk.constrain(sk.horizontal(L1), sk.vertical(L2))\n")
    lineno = source.splitlines().index(
        '    sk.constrain(sk.horizontal(L1), sk.vertical(L2))') + 1
    edit = delete_relation(
        source, _placed(),
        _glyph('horizontal', ('L1',), lineno, title='Horizontal'))
    assert not isinstance(edit, Refusal), edit
    assert edit.text == _source("    sk.constrain(sk.vertical(L2))\n")
    assert edit.summary == 'Deleted Horizontal (L1)'
    assert _count_kind(edit.text, 'horizontal') == 0
    assert _count_kind(edit.text, 'vertical') == 1


def test_multi_arg_index_greater_than_zero_removes_that_argument():
    source = _source(
        "    sk.constrain(sk.horizontal(L1), sk.vertical(L2))\n")
    lineno = source.splitlines().index(
        '    sk.constrain(sk.horizontal(L1), sk.vertical(L2))') + 1
    edit = delete_relation(
        source, _placed(),
        _glyph('vertical', ('L2',), lineno, title='Vertical', arg_index=1))
    assert not isinstance(edit, Refusal), edit
    assert edit.text == _source("    sk.constrain(sk.horizontal(L1))\n")
    assert _count_kind(edit.text, 'vertical') == 0
    assert _count_kind(edit.text, 'horizontal') == 1


def test_multi_line_call_removes_one_argument():
    source = _source(
        "    sk.constrain(\n"
        "        sk.horizontal(L1),\n"
        "        sk.vertical(L2),\n"
        "    )\n")
    lineno = source.splitlines().index('    sk.constrain(') + 1
    edit = delete_relation(
        source, _placed(),
        _glyph('vertical', ('L2',), lineno, title='Vertical', arg_index=1))
    assert not isinstance(edit, Refusal), edit
    assert edit.text == _source(
        "    sk.constrain(\n"
        "        sk.horizontal(L1),\n"
        "    )\n")
    assert _count_kind(edit.text, 'vertical') == 0
    assert _count_kind(edit.text, 'horizontal') == 1


def test_same_kind_args_use_arg_index():
    source = _source(
        "    sk.constrain(sk.horizontal(L1), sk.horizontal(L2))\n")
    lineno = source.splitlines().index(
        '    sk.constrain(sk.horizontal(L1), sk.horizontal(L2))') + 1
    edit = delete_relation(
        source, _placed(),
        _glyph('horizontal', ('L1',), lineno, title='Horizontal', arg_index=0))
    assert not isinstance(edit, Refusal), edit
    assert edit.text == _source(
        "    sk.constrain(sk.horizontal(L2))\n")
    assert _count_kind(edit.text, 'horizontal') == 1


def test_loop_generated_refuses():
    source = _source(
        "    for line in (L1,):\n"
        "        sk.constrain(sk.horizontal(line))\n")
    lineno = source.splitlines().index(
        '        sk.constrain(sk.horizontal(line))') + 1
    edit = delete_relation(
        source, _placed(), _glyph('horizontal', ('L1',), lineno))
    assert isinstance(edit, Refusal)
    assert 'loop' in str(edit).lower()
    assert 'sk.constrain(sk.horizontal(line))' in source


def test_changed_line_refuses():
    source = _source("    sk.constrain(sk.horizontal(L1))\n")
    edit = delete_relation(
        source, _placed(), _glyph('horizontal', ('L1',), lineno=3))
    assert isinstance(edit, Refusal)
    assert 'no longer matches' in str(edit) or 'not in the file' in str(edit)


def _live_source(setup: str, body: str) -> str:
    return (
        "from kenforma.units import mm\n"
        "from kenforma.part import Part\n"
        "\n"
        "part = Part(name='plate')\n"
        "\n"
        "@part.sketch(part.XY_plane)\n"
        "def profile(sk):\n"
        f"{setup}"
        f"{body}"
        "    return sk\n"
    )


def _runnable(source: str) -> str:
    """Call the sketch while the executed-source map still holds the file."""
    if source.rstrip().endswith('profile()'):
        return source
    return source.rstrip() + '\n\nprofile()\n'


def _executed_sketch(source: str):
    ns = execute_kenforma_source(source)
    return ns['part'].get_feature('profile').params['sketch']


def _live_glyphs(source: str):
    source = _runnable(source)
    sketch = _executed_sketch(source)
    return source, sketch, collect_relations(sketch)


def _assert_runs_clean(source: str):
    """F1: the rewritten file builds, with no errors or redundant extras."""
    res = KenformaRunner().run_source(_runnable(source))
    assert res.success
    assert res.errors == []
    sketch = getattr(res.namespace.get('profile'), '_last_sketch', None)
    assert sketch is not None
    report = entity_dof(sketch)
    codes = [
        getattr(item, 'code', '')
        for item in getattr(report, 'findings', ()) or ()
    ]
    assert 'redundant' not in codes


def test_multi_arg_delete_targets_the_selected_operand_when_variable_differs_from_kernel_name():
    source = _live_source(
        "    A = sk.point(0.0 * mm, 0.0 * mm)\n"
        "    B = sk.point(10.0 * mm, 0.0 * mm)\n"
        "    C = sk.point(0.0 * mm, 4.0 * mm)\n"
        "    D = sk.point(10.0 * mm, 4.0 * mm)\n"
        "    top = sk.line(A, B)\n"
        "    L1 = sk.line(C, D)\n",
        "    sk.constrain(sk.horizontal(top), sk.horizontal(L1))\n",
    )
    source, sketch, glyphs = _live_glyphs(source)
    before = len(sketch.constraints)
    # ``top`` is the first line (Kernel L0); source variable ``L1`` is L1.
    on_top = [item for item in glyphs
              if item.kind == 'horizontal' and item.arg_index == 0]
    assert on_top
    assert on_top[0].lineno > 0
    edit = delete_relation(source, _placed(), on_top[0])
    assert not isinstance(edit, Refusal), edit
    after = _executed_sketch(_runnable(edit.text))
    remaining = [expr for expr in after.constraints if expr.kind == 'horizontal']
    assert len(remaining) == 1
    assert remaining[0].lhs.name == 'L1'
    assert len(after.constraints) == before - 1
    assert edit.text == source.replace(
        'sk.constrain(sk.horizontal(top), sk.horizontal(L1))',
        'sk.constrain(sk.horizontal(L1))')
    _assert_runs_clean(edit.text)


def test_multi_arg_delete_after_auto_name_renumber():
    source = _live_source(
        "    A = sk.point(0.0 * mm, 0.0 * mm)\n"
        "    B = sk.point(10.0 * mm, 0.0 * mm)\n"
        "    C = sk.point(0.0 * mm, 4.0 * mm)\n"
        "    D = sk.point(10.0 * mm, 4.0 * mm)\n"
        "    L2 = sk.line(A, B)\n"
        "    L3 = sk.line(C, D)\n",
        "    sk.constrain(sk.vertical(L2), sk.vertical(L3))\n",
    )
    source, sketch, glyphs = _live_glyphs(source)
    before = len(sketch.constraints)
    # UI-style L2/L3 with no L1: Kernel names are L0 then L1. The second
    # line is the one the review called Kernel L2 (variable L3).
    on_second = [item for item in glyphs
                 if item.kind == 'vertical' and item.arg_index == 1]
    assert on_second
    assert on_second[0].lineno > 0
    edit = delete_relation(source, _placed(), on_second[0])
    assert not isinstance(edit, Refusal), edit
    after = _executed_sketch(_runnable(edit.text))
    remaining = [expr for expr in after.constraints if expr.kind == 'vertical']
    assert len(remaining) == 1
    assert remaining[0].lhs.name == 'L0'
    assert len(after.constraints) == before - 1
    assert edit.text == source.replace(
        'sk.constrain(sk.vertical(L2), sk.vertical(L3))',
        'sk.constrain(sk.vertical(L2))')
    _assert_runs_clean(edit.text)


def test_delete_uses_live_origin_line():
    single, sketch, glyphs = _live_glyphs(
        _source("    sk.constrain(sk.horizontal(L1))\n"))
    before = len(sketch.constraints)
    hit = [item for item in glyphs if item.kind == 'horizontal']
    assert hit and hit[0].lineno > 0
    edit = delete_relation(single, _placed(), hit[0])
    assert not isinstance(edit, Refusal), edit
    after = _executed_sketch(_runnable(edit.text))
    assert 'sk.constrain' not in edit.text
    assert len(after.constraints) == before - 1
    _assert_runs_clean(edit.text)

    multi, sketch, glyphs = _live_glyphs(
        _source("    sk.constrain(sk.horizontal(L1), sk.vertical(L2))\n"))
    before = len(sketch.constraints)
    hit = [item for item in glyphs if item.kind == 'horizontal']
    assert hit and hit[0].lineno > 0
    edit = delete_relation(multi, _placed(), hit[0])
    assert not isinstance(edit, Refusal), edit
    after = _executed_sketch(_runnable(edit.text))
    assert 'sk.horizontal' not in edit.text
    assert 'sk.vertical(L2)' in edit.text
    assert len(after.constraints) == before - 1
    _assert_runs_clean(edit.text)

    wrapped, sketch, glyphs = _live_glyphs(_source(
        "    sk.constrain(\n"
        "        sk.horizontal(L1),\n"
        "        sk.vertical(L2),\n"
        "    )\n"))
    before = len(sketch.constraints)
    hit = [item for item in glyphs if item.kind == 'vertical']
    assert hit and hit[0].lineno > 0
    edit = delete_relation(wrapped, _placed(), hit[0])
    assert not isinstance(edit, Refusal), edit
    after = _executed_sketch(_runnable(edit.text))
    assert 'sk.vertical' not in edit.text
    assert 'sk.horizontal(L1)' in edit.text
    assert len(after.constraints) == before - 1
    _assert_runs_clean(edit.text)


def test_parenthesised_argument_refuses():
    source, _sketch, glyphs = _live_glyphs(_source(
        "    sk.constrain((sk.horizontal(L1)), sk.vertical(L2))\n"))
    hit = [item for item in glyphs if item.kind == 'horizontal']
    assert hit
    edit = delete_relation(source, _placed(), hit[0])
    assert isinstance(edit, Refusal)
    assert 'parse' in str(edit).lower()
    assert 'sk.constrain((sk.horizontal(L1)), sk.vertical(L2))' in source


def test_one_constrain_argument_registers_one_expr():
    """arg_index invariant: each constrain() argument is one ConstraintExpr."""
    source, sketch, glyphs = _live_glyphs(_source(
        "    sk.constrain(sk.horizontal(L1), sk.vertical(L2))\n"))
    assert len(sketch.constraints) == 2
    assert sketch.constraints[0].origin == sketch.constraints[1].origin
    by_kind = {item.kind: item.arg_index for item in glyphs}
    assert by_kind['horizontal'] == 0
    assert by_kind['vertical'] == 1


def test_lineno_zero_refuses_without_scanning():
    source = _source(
        "    sk.constrain(sk.horizontal(L1))\n"
        "    sk.constrain(sk.vertical(L2))\n")
    edit = delete_relation(
        source, _placed(),
        _glyph('horizontal', ('L1',), lineno=0, title='Horizontal'))
    assert isinstance(edit, Refusal)
    assert 'not in the file' in str(edit)
    assert source.count('sk.constrain') == 2


def test_semicolon_joined_same_kind_deletes_the_selected_call():
    source, sketch, glyphs = _live_glyphs(_source(
        "    sk.constrain(sk.horizontal(L1)); sk.constrain(sk.horizontal(L2))\n"))
    before = len(sketch.constraints)
    hit = [item for item in glyphs if item.entity_names == ('L2',)]
    assert hit
    edit = delete_relation(source, _placed(), hit[0])
    assert not isinstance(edit, Refusal), edit
    assert edit.text == source.replace(
        '    sk.constrain(sk.horizontal(L1)); sk.constrain(sk.horizontal(L2))\n',
        '    sk.constrain(sk.horizontal(L1))\n')
    after = _executed_sketch(_runnable(edit.text))
    remaining = [expr for expr in after.constraints if expr.kind == 'horizontal']
    assert len(remaining) == 1
    assert remaining[0].lhs.name == 'L1'
    assert len(after.constraints) == before - 1
    _assert_runs_clean(edit.text)


def test_semicolon_joined_first_call_keeps_the_second():
    source, sketch, glyphs = _live_glyphs(_source(
        "    sk.constrain(sk.horizontal(L1)); sk.constrain(sk.horizontal(L2))\n"))
    before = len(sketch.constraints)
    hit = [item for item in glyphs if item.entity_names == ('L1',)]
    assert hit
    edit = delete_relation(source, _placed(), hit[0])
    assert not isinstance(edit, Refusal), edit
    assert edit.text == source.replace(
        '    sk.constrain(sk.horizontal(L1)); sk.constrain(sk.horizontal(L2))\n',
        '    sk.constrain(sk.horizontal(L2))\n')
    after = _executed_sketch(_runnable(edit.text))
    remaining = [expr for expr in after.constraints if expr.kind == 'horizontal']
    assert len(remaining) == 1
    assert remaining[0].lhs.name == 'L2'
    assert len(after.constraints) == before - 1
    _assert_runs_clean(edit.text)


_SEMICOLON_LINE = (
    '    sk.constrain(sk.horizontal(L1)); sk.constrain(sk.horizontal(L2))\n'
)
_SECOND_CALL_COLUMN = _SEMICOLON_LINE.index('sk.constrain(sk.horizontal(L2))')


def test_stale_column_on_a_semicolon_line_refuses():
    source = _source(_SEMICOLON_LINE)
    lineno = source.splitlines().index(_SEMICOLON_LINE.rstrip('\n')) + 1
    before = source
    edit = delete_relation(
        source, _placed(),
        _glyph(
            'horizontal', ('L1',), lineno, title='Horizontal',
            column=0, call_index=0,
        ),
    )
    assert isinstance(edit, Refusal)
    assert edit.message == MSG_CHANGED
    assert source == before


def test_valid_column_still_deletes_the_selected_call():
    source = _source(_SEMICOLON_LINE)
    lineno = source.splitlines().index(_SEMICOLON_LINE.rstrip('\n')) + 1
    edit = delete_relation(
        source, _placed(),
        _glyph(
            'horizontal', ('L2',), lineno, title='Horizontal',
            column=_SECOND_CALL_COLUMN, call_index=1,
        ),
    )
    assert not isinstance(edit, Refusal), edit
    assert edit.text == source.replace(
        _SEMICOLON_LINE, '    sk.constrain(sk.horizontal(L1))\n')
    remaining = [expr for expr in _executed_sketch(_runnable(edit.text)).constraints
                 if expr.kind == 'horizontal']
    assert len(remaining) == 1
    assert remaining[0].lhs.name == 'L1'


def test_missing_column_still_uses_call_index():
    source = _source(_SEMICOLON_LINE)
    lineno = source.splitlines().index(_SEMICOLON_LINE.rstrip('\n')) + 1
    edit = delete_relation(
        source, _placed(),
        _glyph(
            'horizontal', ('L2',), lineno, title='Horizontal',
            column=-1, call_index=1,
        ),
    )
    assert not isinstance(edit, Refusal), edit
    assert edit.text == source.replace(
        _SEMICOLON_LINE, '    sk.constrain(sk.horizontal(L1))\n')


def test_refusal_and_menu_copy_is_literal():
    assert MSG_LOOP == (
        'That relation was generated in a loop; nothing was deleted.')
    assert MSG_NOT_FOUND == 'That relation is not in the file.'
    assert MSG_PARSE == (
        'The edited file would not parse; nothing was deleted.')
    assert MSG_CHANGED == (
        'The constrain() line no longer matches; nothing was deleted.')
    assert DELETE_RELATION_LABEL == 'Delete relation'
