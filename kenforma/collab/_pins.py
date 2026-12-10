"""
kenforma.collab._pins
=====================
Reading and rewriting ``RemotePart(...)`` pins in an assembly file,
without executing it.

``kenforma pull`` parses rather than imports on purpose: the file it is
reading may reference parts that have not been pulled yet, so running it
is exactly the thing that cannot be relied on. A static read also means
a malformed pin is reported before any network call.

The cost of parsing is that every pin argument must be a literal. That
is a real constraint and a deliberate one — a pin computed at runtime is
a pin nobody can read in a diff, which defeats the point of keeping them
in the file.

Rewriting (``kenforma pull --update``) edits the individual keyword
values in place rather than regenerating the call, so comments,
alignment and argument order survive.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import Optional

from kenforma.collab._errors import RemotePartSpecError
from kenforma.collab._remote import RemotePart

#: The call this module looks for. Matched on the attribute name, so
#: ``RemotePart(...)``, ``collab.RemotePart(...)`` and
#: ``kenforma.collab.RemotePart(...)`` all read the same.
CALL_NAME: str = 'RemotePart'

_FIELDS = (
    'url', 'path', 'ref', 'commit', 'file_hash',
    'classification', 'geometry_hash', 'name',
)
_REQUIRED = ('url', 'path', 'ref')

#: Fields kenforma may write back into a pin, in this order when they
#: have to be added. Everything else — the url, the path, the ref — is
#: the user's stated intent, and a tool that edits intent is a tool
#: nobody can review by reading a diff.
#:
#: ``geometry_hash`` is the odd one: `--update` never writes it, because
#: knowing it means building the part and pulling never executes
#: anything. `--record-geometry` writes it, from a run that did.
WRITABLE_FIELDS = ('commit', 'file_hash', 'classification',
                   'geometry_hash')


@dataclass
class PinRecord:
    """One ``RemotePart(...)`` call found in a source file.

    Carries the parsed pin plus enough source geometry to rewrite
    individual keyword values byte-accurately.
    """

    part:      RemotePart
    lineno:    int
    #: field name → (start offset, end offset) of its *value* in the source
    spans:     dict
    #: offset just past the last keyword argument, where a new one goes
    insert_at: int
    #: the text to put before an inserted keyword (', ' or ',\n<indent>')
    insert_sep: str


def _offsets(source: str) -> list:
    """Character offset of the start of each line (1-indexed lines)."""
    offsets = [0, 0]
    total = 0
    for line in source.splitlines(keepends=True):
        total += len(line)
        offsets.append(total)
    return offsets


def _node_span(node, line_offsets) -> tuple:
    start = line_offsets[node.lineno] + node.col_offset
    end = line_offsets[node.end_lineno] + node.end_col_offset
    return start, end


def _call_name(node: ast.Call) -> Optional[str]:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def parse_pins(source: str, *, filename: str = '<assembly>') -> list:
    """Every ``RemotePart(...)`` pin in ``source``, in file order.

    File order is not what ``ast.walk`` gives — it is breadth-first, so
    a pin written inline inside ``assembly.insert(...)`` is one level
    deeper than one assigned to a name and comes out after it whatever
    the line numbers say. The docstring has claimed file order since
    C1.a; the sort at the end is what makes it true. Nothing depended on
    the old order — indices are used within one call — but a report that
    lists line 12 before line 7 is a report a reader distrusts.

    Raises
    ------
    RemotePartSpecError
        The file does not parse, a pin has a non-literal or positional
        argument, an unknown keyword, or a missing required field.
        Validation of the values themselves is ``RemotePart``'s.
    """
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as e:
        raise RemotePartSpecError(
            f'{filename} does not parse, so its pins cannot be read: {e}'
        ) from e

    line_offsets = _offsets(source)
    records = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or _call_name(node) != CALL_NAME:
            continue

        if node.args:
            raise RemotePartSpecError(
                f'{filename}:{node.lineno}: RemotePart takes keyword '
                f'arguments only, so every pin reads the same in a diff.'
            )

        values: dict = {}
        spans:  dict = {}
        for kw in node.keywords:
            if kw.arg is None:
                raise RemotePartSpecError(
                    f'{filename}:{node.lineno}: RemotePart does not accept '
                    f'**kwargs in a pin — every field must be written out.'
                )
            if kw.arg not in _FIELDS:
                raise RemotePartSpecError(
                    f'{filename}:{node.lineno}: unknown RemotePart field '
                    f'{kw.arg!r}. Known fields: {", ".join(_FIELDS)}.'
                )
            try:
                values[kw.arg] = ast.literal_eval(kw.value)
            except (ValueError, SyntaxError) as e:
                raise RemotePartSpecError(
                    f'{filename}:{node.lineno}: RemotePart {kw.arg}= must be '
                    f'a literal so the pin can be read without running the '
                    f'file ({e}).'
                ) from e
            spans[kw.arg] = _node_span(kw.value, line_offsets)

        missing = [f for f in _REQUIRED if not values.get(f)]
        if missing:
            raise RemotePartSpecError(
                f'{filename}:{node.lineno}: RemotePart is missing '
                f'{", ".join(missing)}. Every pin needs a url, a path and '
                f'an explicit ref.'
            )

        last_kw = node.keywords[-1]
        insert_at = _node_span(last_kw.value, line_offsets)[1]
        insert_sep = _insert_separator(source, node, last_kw, line_offsets)

        records.append(PinRecord(
            part       = RemotePart(**values),
            lineno     = node.lineno,
            spans      = spans,
            insert_at  = insert_at,
            insert_sep = insert_sep,
        ))

    records.sort(key=lambda record: (record.lineno, record.insert_at))
    return records


def _insert_separator(source, call, last_kw, line_offsets) -> str:
    """How a newly added keyword should be joined to the previous one.

    A call written across several lines gets a new line with the same
    indentation as the last keyword; a one-liner gets ``, ``.
    """
    if call.lineno == call.end_lineno:
        return ', '
    line_start = line_offsets[last_kw.value.lineno]
    line = source[line_start:line_offsets[last_kw.value.lineno + 1]]
    indent = line[:len(line) - len(line.lstrip())]
    return ',\n' + indent


def rewrite_pins(source: str, updates: dict, *, filename: str = '<assembly>') -> str:
    """Return ``source`` with the named pins' fields updated.

    ``updates`` maps a pin's index (its position in ``parse_pins``) to a
    ``{field: value}`` dict. Only ``WRITABLE_FIELDS`` may be written:
    kenforma records what it observed — what ``--update`` pulled, what
    ``--record-geometry`` built — and never edits the user's stated
    intent (the url, path or ref).

    Existing keywords are replaced value-for-value; absent ones are
    inserted after the last keyword. Everything else in the file — every
    comment, every blank line, every alignment choice — is untouched.
    """
    records = parse_pins(source, filename=filename)
    edits = []          # (start, end, replacement, rank)

    for index, fields in updates.items():
        if index >= len(records):
            raise RemotePartSpecError(
                f'{filename}: no RemotePart pin at index {index}.'
            )
        record = records[index]
        unknown = [f for f in fields if f not in WRITABLE_FIELDS]
        if unknown:
            raise RemotePartSpecError(
                f'{filename}: refusing to rewrite {", ".join(sorted(unknown))}. '
                f'kenforma records what it observed '
                f'({", ".join(WRITABLE_FIELDS)}), not what you asked for '
                f'(url, path, ref).'
            )
        for rank, field in enumerate(WRITABLE_FIELDS):
            if field not in fields or fields[field] is None:
                continue
            value = fields[field]
            if field in record.spans:
                start, end = record.spans[field]
                edits.append((start, end, repr(value), rank))
            else:
                edits.append((
                    record.insert_at, record.insert_at,
                    f'{record.insert_sep}{field} = {value!r}', rank,
                ))

    # Right to left, so earlier offsets stay valid. Several insertions
    # can share one offset (a pin that records nothing yet gains every
    # field at once); the last one applied ends up leftmost, so applying
    # them in reverse field order writes them in field order.
    out = source
    for start, end, replacement, _rank in sorted(
        edits, key=lambda e: (-e[0], -e[3]),
    ):
        out = out[:start] + replacement + out[end:]
    return out
