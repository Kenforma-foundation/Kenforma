"""Rewrite ``configuration=`` on a ``.kendraw`` ``load_part`` call.

No Qt. Thin writes the keyword; ``(active)`` removes it. One
:class:`SourceEdit` is one undo step. A refusal leaves the source
unchanged.
"""

from __future__ import annotations

import ast
from pathlib import Path

from kenforma.part.configuration import (
    CONFIGURATION_EMPTY_NAME,
    CONFIGURATION_UNKNOWN,
)
from kenforma.ui.hole_emit import replacement_span
from kenforma.ui._source_rewrite import char_offset
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse


LOAD_PART = 'load_part'
CONFIGURATION_KW = 'configuration'

NO_LOAD_PART = 'This drawing has no load_part call.'
NO_LOAD_PART_FIX = 'Load a part with d.load_part(__file__, path).'
MULTI_LOAD_PART = 'This drawing has more than one matching load_part.'
MULTI_LOAD_PART_FIX = (
    'The combo will not guess which part to pin. '
    'Give each load_part its own path.'
)
NO_MATCH = 'No load_part call matches this part.'
NO_MATCH_FIX = 'The combo will not invent a load_part.'
NOT_LITERAL = 'Line {line}: configuration= is not a string literal.'
NOT_LITERAL_FIX = (
    'The combo will not rewrite a computed configuration name. '
    'Use a string, or edit the file.'
)
UNKNOWN_FIX = 'Pick a configuration the part has, or (active).'
PIN_SUMMARY = 'Drawing configuration: {name}.'
ACTIVE_SUMMARY = 'Drawing configuration: (active).'
ACTIVE_NAME = '(active)'
MISSING_SUFFIX = ' (missing)'
MISSING_TIP = (
    "This drawing pins configuration '{name}', which its part does not "
    'have. Pick (active) to unpin it, or edit configuration= in the file.'
)
MISSING_TIP_WITH_NAMES = (
    "This drawing pins configuration '{name}', which its part does not "
    'have. Pick one of its configurations to re-pin, or (active) to unpin.'
)


def apply_configuration(
    source: str,
    name: str | None,
    *,
    path: str | None = None,
    names=None,
) -> 'SourceEdit | Refusal':
    """Rewrite ``configuration=`` on the matching ``load_part``.

    ``name is None`` (or ``'(active)'``) removes the keyword. A string
    writes ``configuration='<name>'``. ``path`` selects among several
    ``load_part`` calls by the path argument (basename or exact).
    ``names`` is the part's configuration table; an unknown name
    refuses.
    """
    if name == ACTIVE_NAME:
        name = None
    if name is not None:
        if not isinstance(name, str):
            return Refusal(
                CONFIGURATION_UNKNOWN.format(name=name),
                UNKNOWN_FIX,
            )
        if not name.strip():
            return Refusal(CONFIGURATION_EMPTY_NAME, UNKNOWN_FIX)
        if names is not None and name not in tuple(names):
            return Refusal(
                CONFIGURATION_UNKNOWN.format(name=name),
                UNKNOWN_FIX,
            )

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    calls = _load_part_calls(tree)
    if not calls:
        return Refusal(NO_LOAD_PART, NO_LOAD_PART_FIX)

    matched = _matching_calls(calls, path)
    if len(matched) > 1:
        return Refusal(MULTI_LOAD_PART, MULTI_LOAD_PART_FIX)
    if not matched:
        return Refusal(NO_MATCH, NO_MATCH_FIX)

    call = matched[0]
    keyword = _configuration_keyword(call)
    if keyword is None:
        if name is None:
            return _unchanged(source, call)
        text = _insert_keyword(source, call, name)
        if text is None:
            return Refusal(NO_LOAD_PART, NO_LOAD_PART_FIX)
        return _edit(source, text, call, PIN_SUMMARY.format(name=name))

    if _keyword_is_not_literal(keyword):
        return Refusal(
            NOT_LITERAL.format(line=keyword.lineno),
            NOT_LITERAL_FIX,
        )

    if name is None:
        text = _remove_keyword(source, keyword)
        return _edit(source, text, call, ACTIVE_SUMMARY)

    current = keyword.value.value
    if current == name:
        return _unchanged(source, call)
    text = _replace_keyword_value(source, keyword, name)
    if text is None:
        return Refusal(
            NOT_LITERAL.format(line=keyword.lineno),
            NOT_LITERAL_FIX,
        )
    return _edit(source, text, call, PIN_SUMMARY.format(name=name))


def _edit(source: str, text: str, call, summary: str) -> SourceEdit:
    if text == source:
        return _unchanged(source, call)
    span = replacement_span(source, text)
    edits = (span,) if span is not None else ()
    return SourceEdit(
        text=text,
        call_line=call.lineno,
        summary=summary,
        base=source,
        edits=edits,
    )


def _unchanged(source: str, call) -> SourceEdit:
    return SourceEdit(
        text=source,
        call_line=call.lineno,
        summary='',
        base=source,
        edits=(),
    )


def _is_load_part(node) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Attribute) and func.attr == LOAD_PART:
        return True
    return isinstance(func, ast.Name) and func.id == LOAD_PART


def source_configuration_pin(source) -> str | None:
    """The literal ``configuration=`` on the one ``load_part`` in ``source``.

    ``None`` when the source does not parse, has no or several
    ``load_part`` calls, or the keyword is absent, computed or blank.
    """
    if not isinstance(source, str):
        return None
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return None
    calls = _load_part_calls(tree)
    if len(calls) != 1:
        return None
    keyword = _configuration_keyword(calls[0])
    if keyword is None or _keyword_is_not_literal(keyword):
        return None
    value = keyword.value.value
    return value if value.strip() else None


def missing_configuration_pin(source, error) -> str | None:
    """The source's pin when the failed render names it as unknown.

    Only the exact :data:`CONFIGURATION_UNKNOWN` sentence for that pin
    counts, so a drawing that failed for another reason is never told
    its pin is missing.
    """
    pin = source_configuration_pin(source)
    if pin is None or not isinstance(error, str):
        return None
    if CONFIGURATION_UNKNOWN.format(name=pin) not in error:
        return None
    return pin


def available_configuration_names(source, pin) -> tuple[str, ...]:
    """Exact configuration names recovered from a failed load.

    Reads ``available`` on a render result or ``PartLoadError``.
    Returns ``()`` when the attribute is missing or empty. ``pin``
    is never returned. Does not parse the error text.
    """
    raw = getattr(source, 'available', None)
    if not raw:
        return ()
    drop = pin if isinstance(pin, str) and pin else None
    seen: set[str] = set()
    names: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item or item != item.strip():
            continue
        if item == drop or item in seen:
            continue
        seen.add(item)
        names.append(item)
    return tuple(names)


def apply_recovered_configuration(window, name, names) -> bool:
    """Rewrite ``configuration=`` using names recovered from a load error.

    ``MainWindow._apply_drawing_configuration`` can only validate
    against a loaded part. This helper exists because mainwindow.py
    is never-touch and can only validate against a loaded part.
    """
    from kenforma.ui.drawing_context import refresh_drawing_configuration_combo
    from kenforma.ui.drawing_preview_controller import (
        drawing_configuration_path,
    )
    from kenforma.ui.picking import Refusal

    editor = getattr(window, '_editor', None)
    if editor is None or not callable(getattr(editor, 'text', None)):
        return False
    replace = getattr(window, '_replace_feature_source', None)
    if not callable(replace):
        return False
    source = editor.text()
    preview = getattr(
        getattr(window, '_viewport', None), 'drawing_preview', None)
    drawing = getattr(getattr(preview, 'result', None), 'drawing', None)
    path = drawing_configuration_path(drawing)
    edit = apply_configuration(source, name, path=path, names=names)
    if isinstance(edit, Refusal):
        bar = getattr(window, '_statusbar', None)
        if bar is not None and hasattr(bar, 'show_error'):
            bar.show_error(str(edit))
        refresh_drawing_configuration_combo(window)
        return False
    if edit.text == source:
        return True
    label = getattr(edit, 'summary', '') or 'Configuration'
    if not replace(edit.text, label=label):
        refresh_drawing_configuration_combo(window)
        return False
    window._dirty = True
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    run = getattr(window, '_run_now_after_edit', None)
    if callable(run):
        run()
    return True


def _load_part_calls(tree) -> list:
    return [node for node in ast.walk(tree) if _is_load_part(node)]


def _call_path(call) -> str | None:
    if len(call.args) >= 2:
        node = call.args[1]
    else:
        keyword = next(
            (item for item in call.keywords if item.arg == 'path'),
            None,
        )
        node = keyword.value if keyword is not None else None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _paths_match(written: str | None, wanted: str | None) -> bool:
    if wanted is None:
        return True
    if written is None:
        return False
    if written == wanted:
        return True
    return Path(written).name == Path(wanted).name


def _matching_calls(calls, path: str | None) -> list:
    if path is None:
        return list(calls)
    return [call for call in calls if _paths_match(_call_path(call), path)]


def _configuration_keyword(call):
    for keyword in call.keywords:
        if keyword.arg == CONFIGURATION_KW:
            return keyword
    return None


def _keyword_is_not_literal(keyword) -> bool:
    value = keyword.value
    return not (
        isinstance(value, ast.Constant) and isinstance(value.value, str)
    )


def _abs_offset(source: str, lineno: int, col: int) -> int:
    # ast columns are UTF-8 byte offsets; a non-ASCII name earlier on
    # the line must not shift the splice (char_offset decodes them).
    offset = char_offset(source, lineno, col)
    return len(source) if offset is None else offset


def _last_arg_node(call):
    nodes = list(call.args)
    for keyword in call.keywords:
        nodes.append(keyword)
    if not nodes:
        return None
    return max(
        nodes,
        key=lambda node: (
            getattr(node, 'end_lineno', None) or node.lineno,
            getattr(node, 'end_col_offset', None) or 0,
        ),
    )


def _line_indent(source: str, lineno: int) -> str:
    lines = source.splitlines()
    if not (1 <= lineno <= len(lines)):
        return '    '
    line = lines[lineno - 1]
    return line[:len(line) - len(line.lstrip())]


def _insert_keyword(source: str, call, name: str) -> str | None:
    end_line = call.end_lineno or call.lineno
    end_col = call.end_col_offset
    if end_col is None:
        return None
    end = _abs_offset(source, end_line, end_col)
    if end < 1 or source[end - 1] != ')':
        return None
    paren = end - 1
    last = _last_arg_node(call)
    piece = f'configuration={name!r}'
    if last is None:
        return source[:paren] + piece + source[paren:]
    last_end_line = last.end_lineno or last.lineno
    last_end_col = last.end_col_offset
    if last_end_col is None:
        return None
    last_end = _abs_offset(source, last_end_line, last_end_col)
    between = source[last_end:paren]
    if '\n' in between or last_end_line != end_line:
        indent = _line_indent(source, last.lineno)
        if between.rstrip().endswith(','):
            return source[:paren] + f'{indent}{piece},\n' + source[paren:]
        return source[:last_end] + f',\n{indent}{piece}' + source[last_end:]
    return source[:paren] + f', {piece}' + source[paren:]


def _replace_keyword_value(source: str, keyword, name: str) -> str | None:
    value = keyword.value
    start = _abs_offset(source, value.lineno, value.col_offset)
    end_line = value.end_lineno or value.lineno
    end_col = value.end_col_offset
    if end_col is None:
        return None
    end = _abs_offset(source, end_line, end_col)
    return source[:start] + repr(name) + source[end:]


def _remove_keyword(source: str, keyword) -> str:
    start = _abs_offset(source, keyword.lineno, keyword.col_offset)
    end_line = keyword.end_lineno or keyword.lineno
    end_col = keyword.end_col_offset
    if end_col is None:
        return source
    end = _abs_offset(source, end_line, end_col)

    i = end
    while i < len(source) and source[i] in ' \t':
        i += 1
    following_comma = i < len(source) and source[i] == ','
    if following_comma:
        end = i + 1
        while end < len(source) and source[end] in ' \t':
            end += 1
    else:
        i = start
        while i > 0 and source[i - 1] in ' \t':
            i -= 1
        if i > 0 and source[i - 1] == ',':
            start = i - 1
            while start > 0 and source[start - 1] in ' \t':
                start -= 1

    line_start = source.rfind('\n', 0, start) + 1
    newline = source.find('\n', end)
    line_end = len(source) if newline < 0 else newline + 1
    left = source[line_start:start]
    right = source[end:line_end]
    if left.strip() == '' and right.strip() == '':
        start = line_start
        end = line_end
    return source[:start] + source[end:]
