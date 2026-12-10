"""
kenforma.ui._source_rewrite
===========================
Private shared quantity + reference emitter for every editing dialog.

No Qt. No public API. Part Properties, pattern / loft options, and the
hole / rounding emitters all go through this helper so an Apply cannot
silently change a value, a unit, or a name.

A part file is ordinary Python. Offsets come from CPython as UTF-8
byte columns; splices use character offsets so a comment or string
before the call site cannot swallow the write. Magnitudes emit with
``repr(float)``. Display labels are the canonical unit kind, never a
local alias. Named references resolve against the document's feature,
sketch, and point display names — not Python bindings — and string
references stay quoted.
"""

from __future__ import annotations

import ast
import math
import re
from dataclasses import dataclass, field
from typing import Iterable, Optional

from kenforma.ui.picking import Refusal


# ── Pins ──────────────────────────────────────────────────────────────────────

LENGTH_EXPORTS = ('mm', 'cm', 'meter', 'inch', 'ft', 'yard', 'um')
ANGLE_EXPORTS = ('degree', 'deg', 'radian')
QUANTITY_EXPORTS = frozenset(LENGTH_EXPORTS + ANGLE_EXPORTS)
STANDARD_UNIT_NAMES = QUANTITY_EXPORTS | frozenset({
    'in', 'm', 'rad', 'millimeter', 'millimetre', 'centimeter',
    'metre', 'foot',
})

UNIT_ALIASES = {
    'in': 'inch',
    'deg': 'degree',
    'rad': 'radian',
    'm': 'meter',
    'millimeter': 'mm',
    'millimetre': 'mm',
    'centimeter': 'cm',
    'metre': 'meter',
    'foot': 'ft',
}

STYLE_BARE = 'bare'
STYLE_QUALIFIED = 'qualified'
UNCHANGED = 'UNCHANGED'
KIND_FEATURE = 'feature'
KIND_SKETCH = 'sketch'
KIND_POINT = 'point'
REFERENCE_KINDS = (KIND_FEATURE, KIND_SKETCH, KIND_POINT)

_NUMBER = re.compile(
    r'^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$'
)
_MAX_LITERAL_CHARS = 64

REWRITE_FAILED = 'Could not rewrite this file ({reason}).'
REWRITE_FAILED_FIX = 'Nothing was written. Fix the file and try again.'
EMITTED_SOURCE_INVALID = 'Will not write source that does not parse.'
EMITTED_SOURCE_INVALID_FIX = (
    'Nothing was written. Type a number such as 1 or 1.0.'
)
PARSE_FAILED = '{msg} on line {line} of this file.'
PARSE_FAILED_FIX = (
    'Nothing was written. The file must parse before a dialog can edit it.'
)
NONFINITE_LITERAL = (
    'Value {raw!r} is not a finite number. NaN and infinity are refused.'
)
NONFINITE_LITERAL_FIX = (
    'Type a finite number. NaN and infinity are refused.'
)
OVERFLOW_LITERAL = 'Value {raw!r} overflows a Python float.'
OVERFLOW_LITERAL_FIX = (
    'Type a finite number. Overflowing literals are refused.'
)
UNDERFLOW_LITERAL = (
    'Value {raw!r} underflows a Python float to zero.'
)
UNDERFLOW_LITERAL_FIX = (
    'Type a finite number that round-trips through Python float repr.'
)
HUGE_LITERAL = (
    'Value {raw!r} is too large to emit as a finite Python float.'
)
HUGE_LITERAL_FIX = (
    'Type a finite number that round-trips through Python float repr.'
)
EMPTY_VALUE = 'Value is empty. Type a finite number in the Value cell.'
EMPTY_VALUE_FIX = 'Type a finite number such as 20.'
BAD_VALUE = (
    'Value {raw!r} is not a finite number. Type a number such as 20 or 20.0.'
)
BAD_VALUE_FIX = (
    'Do not type an expression. The Value cell is a number only.'
)
UNEXPORTED_UNIT = 'kenforma.units does not export {name!r}.'
UNEXPORTED_UNIT_FIX = (
    'Use a name kenforma.units actually exports '
    '(meter, not m; inch; mm; degree; radian).'
)
UNBOUND_UNIT = (
    'Unit {name!r} is not bound in this file, so nothing was written.'
)
UNBOUND_UNIT_FIX = (
    'Import that unit the same way the rest of the file does, then try again.'
)
AMBIGUOUS_LENGTH = (
    "This file's length unit is ambiguous, so nothing was written."
)
AMBIGUOUS_LENGTH_FIX = (
    'Use one length unit the same way the rest of the file does, '
    'then try again.'
)
UNIT_ALIASED = (
    'Unit name {local!r} is an alias of {original!r} '
    '(line {line}: {snippet}).'
)
UNIT_ALIASED_FIX = (
    'Import the unit under its own name. Misleading aliases such as '
    '`inch as mm` are refused.'
)
UNIT_REBOUND = (
    'Unit name {name!r} is rebound before the insertion point '
    '(line {line}: {snippet}).'
)
UNIT_REBOUND_FIX = (
    'Leave imported units bound to themselves. A rebound such as '
    '`inch = 3` or `L=2*L` cannot be written.'
)
UNIT_SHADOWED = (
    'Unit name {name!r} is shadowed in a local scope '
    '(line {line}: {snippet}).'
)
UNIT_SHADOWED_FIX = (
    'A local binding of a unit name is a conservative refusal. '
    'Rename the local, or import the unit under its own name.'
)
UNIT_MISLEADING = (
    'Misleading unit alias {original!r} as {local!r} '
    '(line {line}: {snippet}).'
)
UNIT_MISLEADING_FIX = (
    'The display label is the canonical unit. Import the unit under '
    'its own name, not as another unit.'
)
UNIT_CONFLICT = (
    'Unit name {local!r} is bound to {first!r} and later to {second!r} '
    '(line {line}: {snippet}).'
)
UNIT_CONFLICT_FIX = (
    'A rebound or second alias before the insertion point is refused. '
    'Nothing was written. Edit the source by hand.'
)
UNIT_CONFLICT_UNTRUSTED = (
    'This file mutates kenforma.units through an untrusted route '
    '(line {line}: {snippet}).'
)
UNIT_ALIAS_TAKEN = (
    'Import alias {alias!r} is already bound in this file '
    '(line {line}: {snippet}).'
)
UNIT_ALIAS_TAKEN_FIX = (
    'Nothing was written. Edit the source by hand.'
)
UNIT_STAR = (
    'Star-import of kenforma.units is refused (line {line}: {snippet}).'
)
UNIT_STAR_FIX = 'Import each unit under its own name.'
UNBOUND_REFERENCE = 'Name {name!r} is not a {kind} in this document.'
UNBOUND_REFERENCE_FIX = (
    'Pick a named {kind} from the document, or keep the existing '
    'quoted reference.'
)
WRONG_KIND_REFERENCE = 'Name {name!r} is a {actual}, not a {expected}.'
WRONG_KIND_REFERENCE_FIX = (
    'Pick a {expected} display name. Quoted string references are preserved.'
)
OFFSET_FAILED = 'Could not rewrite this file (offset).'
OFFSET_FAILED_FIX = REWRITE_FAILED_FIX


# ── Records ───────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class UnitConflict:
    """One illegal unit binding. ``kind`` is a stable token tests pin."""

    kind: str
    lineno: int
    name: str
    original: str = ''
    second: str = ''
    is_alias: bool = False

    def refusal(self, source: str) -> Refusal:
        snippet = line_snippet(source, self.lineno)
        if self.kind == 'misleading':
            return Refusal(
                UNIT_MISLEADING.format(
                    original=self.original or self.name,
                    local=self.name, line=self.lineno, snippet=snippet),
                UNIT_MISLEADING_FIX,
            )
        if self.kind == 'aliased':
            return Refusal(
                UNIT_ALIASED.format(
                    local=self.name,
                    original=self.original or self.name,
                    line=self.lineno, snippet=snippet),
                UNIT_ALIASED_FIX,
            )
        if self.kind == 'untrusted':
            return Refusal(
                UNIT_CONFLICT_UNTRUSTED.format(
                    line=self.lineno, snippet=snippet),
                UNIT_CONFLICT_FIX,
            )
        if self.kind == 'conflict':
            return Refusal(
                UNIT_CONFLICT.format(
                    local=self.name, first=self.original,
                    second=self.second, line=self.lineno, snippet=snippet),
                UNIT_CONFLICT_FIX,
            )
        if self.kind == 'star':
            return Refusal(
                UNIT_STAR.format(line=self.lineno, snippet=snippet),
                UNIT_STAR_FIX,
            )
        if self.kind == 'shadowed':
            return Refusal(
                UNIT_SHADOWED.format(
                    name=self.name, line=self.lineno, snippet=snippet),
                UNIT_SHADOWED_FIX,
            )
        return Refusal(
            UNIT_REBOUND.format(
                name=self.name, line=self.lineno, snippet=snippet),
            UNIT_REBOUND_FIX,
        )


@dataclass(frozen=True)
class DocumentUnits:
    """Canonical kinds for labels; bound spellings for emission.

    ``length_label`` / ``angle_label`` are always the canonical export
    (inch, mm, degree, radian), never a local alias. ``length_spelling``
    is what the file actually binds (``mm``, ``u.inch``, ``L``).
    """

    length_kind: str = ''
    length_spelling: str = ''
    length_label: str = ''
    angle_kind: str = ''
    angle_spelling: str = ''
    angle_label: str = ''
    units_alias: str = ''
    style: str = STYLE_BARE
    ambiguous: bool = False
    length_conflict: Optional[Refusal] = None
    angle_conflict: Optional[Refusal] = None
    parse_error: Optional[Refusal] = None
    bindings: tuple = ()

    @property
    def refusal(self) -> Optional[Refusal]:
        return (
            self.parse_error
            or self.length_conflict
            or self.angle_conflict
        )


@dataclass(frozen=True)
class NamedEntity:
    name: str
    kind: str
    origin: str = ''


@dataclass(frozen=True)
class RewriteResult:
    """Candidate source after a splice. ``unchanged`` means a no-op Apply."""

    text: str
    unchanged: bool
    call_line: int = 1
    summary: str = ''
    base: str = ''

    def as_source_edit(self, source_edit_cls):
        return source_edit_cls(
            text=self.text,
            call_line=self.call_line,
            summary=UNCHANGED if self.unchanged else self.summary,
            base=self.base or self.text,
        )


@dataclass
class _UnitState:
    locals_to_kind: dict = field(default_factory=dict)
    kind_to_spelling: dict = field(default_factory=dict)
    alias: str = ''
    aliases: set = field(default_factory=set)
    style: str = STYLE_BARE
    conflicts: list = field(default_factory=list)


# ── Never raise into Qt ───────────────────────────────────────────────────────

def refuse_exception(exc: BaseException) -> Refusal:
    if isinstance(exc, SyntaxError):
        return Refusal(
            REWRITE_FAILED.format(reason=exc.msg or type(exc).__name__),
            REWRITE_FAILED_FIX,
        )
    return Refusal(
        REWRITE_FAILED.format(reason=type(exc).__name__),
        REWRITE_FAILED_FIX,
    )


def safe_rewrite(fn, *args, **kwargs):
    """Run ``fn`` and turn every exception into a Refusal."""
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        return refuse_exception(exc)


# ── Parse / offsets ───────────────────────────────────────────────────────────

def parse_source(source: str):
    """``ast.parse`` of the whole candidate. Refuse rather than raise."""
    try:
        return ast.parse(source)
    except SyntaxError as exc:
        return Refusal(
            PARSE_FAILED.format(
                msg=exc.msg or 'invalid syntax',
                line=exc.lineno or 1),
            PARSE_FAILED_FIX,
        )
    except Exception as exc:
        return refuse_exception(exc)


def require_parses(source: str):
    """Parse the finished candidate before a write. Refuse rather than raise."""
    tree = parse_source(source)
    if isinstance(tree, Refusal):
        if 'invalid syntax' in tree.message or 'on line' in tree.message:
            return Refusal(EMITTED_SOURCE_INVALID, EMITTED_SOURCE_INVALID_FIX)
        return tree
    return tree


def char_offset(source: str, lineno: int, byte_col: int) -> int | None:
    """Python index of a UTF-8 byte column on a 1-based line.

    Comments and strings before the column are part of the prefix: the
    decode covers the whole line slice, so a café in a trailing comment
    or a string cannot shift the splice onto the wrong side of the call.
    """
    if lineno < 1:
        return 0
    lines = source.splitlines(keepends=True)
    if lineno > len(lines):
        return len(source)
    base = sum(len(row) for row in lines[:lineno - 1])
    raw = lines[lineno - 1].encode('utf-8')
    if byte_col < 0:
        return None
    if byte_col > len(raw):
        byte_col = len(raw)
    try:
        return base + len(raw[:byte_col].decode('utf-8'))
    except UnicodeDecodeError:
        return None


def node_source(source: str, node) -> str | None:
    end_col = getattr(node, 'end_col_offset', None)
    if end_col is None:
        return None
    start = char_offset(source, node.lineno, node.col_offset)
    end = char_offset(
        source, node.end_lineno or node.lineno, end_col)
    if start is None or end is None or end < start or end > len(source):
        return None
    return source[start:end]


def node_span(source: str, node) -> tuple[int, int] | None:
    end_col = getattr(node, 'end_col_offset', None)
    if end_col is None:
        return None
    start = char_offset(source, node.lineno, node.col_offset)
    end = char_offset(
        source, node.end_lineno or node.lineno, end_col)
    if start is None or end is None or end < start or end > len(source):
        return None
    return start, end


def replace_span(source: str, start: int, end: int, fragment: str) -> str:
    return source[:start] + fragment + source[end:]


def replace_node(source: str, node, fragment: str):
    span = node_span(source, node)
    if span is None:
        return Refusal(OFFSET_FAILED, OFFSET_FAILED_FIX)
    return replace_span(source, span[0], span[1], fragment)


def insert_before_end(source: str, node, fragment: str):
    """Insert ``fragment`` just before ``node``'s end (the closing paren).

    A trailing comment after the call is past ``end_col_offset``, so a
    guide cannot land inside ``# café ...``.
    """
    end_col = getattr(node, 'end_col_offset', None)
    if end_col is None:
        return Refusal(OFFSET_FAILED, OFFSET_FAILED_FIX)
    end = char_offset(source, node.end_lineno or node.lineno, end_col)
    if end is None:
        return Refusal(OFFSET_FAILED, OFFSET_FAILED_FIX)
    # The Call node's end is *after* the closing paren. Step back one
    # character when that character is ')' so the insert stays inside
    # the argument list and out of a trailing comment.
    insert_at = end
    if insert_at > 0 and source[insert_at - 1] == ')':
        insert_at -= 1
    return replace_span(source, insert_at, insert_at, fragment)


def insert_after_node(source: str, node, fragment: str):
    """Insert ``fragment`` immediately after ``node``'s span.

    A trailing comment or the next statement stays past the splice.
    Missing column offsets refuse rather than guessing a physical line.
    """
    span = node_span(source, node)
    if span is None:
        return Refusal(OFFSET_FAILED, OFFSET_FAILED_FIX)
    return replace_span(source, span[1], span[1], fragment)


def insert_before_node(source: str, node, fragment: str):
    """Insert ``fragment`` immediately before ``node``'s span."""
    span = node_span(source, node)
    if span is None:
        return Refusal(OFFSET_FAILED, OFFSET_FAILED_FIX)
    return replace_span(source, span[0], span[0], fragment)


def apply_node_replacements(source: str, replacements):
    """``replacements`` is ``[(node, fragment), ...]``. Later spans first."""
    spans = []
    for node, fragment in replacements:
        span = node_span(source, node)
        if span is None:
            return Refusal(OFFSET_FAILED, OFFSET_FAILED_FIX)
        spans.append((span[0], span[1], fragment))
    spans.sort(key=lambda item: item[0], reverse=True)
    text = source
    for start, end, fragment in spans:
        text = replace_span(text, start, end, fragment)
    return text


def rewrite_result(base: str, text: str, *, call_line: int = 1,
                   summary: str = '') -> RewriteResult:
    unchanged = base == text
    return RewriteResult(
        text=base if unchanged else text,
        unchanged=unchanged,
        call_line=call_line,
        summary=UNCHANGED if unchanged else summary,
        base=base,
    )


def is_noop(base: str, text: str) -> bool:
    """True when Apply must not write, undo, rerun, or set dirty."""
    return base == text


def line_snippet(source: str, lineno: int) -> str:
    lines = source.splitlines()
    if 1 <= (lineno or 0) <= len(lines):
        return lines[lineno - 1].strip()
    return ''


# ── Magnitudes ────────────────────────────────────────────────────────────────

def python_magnitude_literal(value, value_text: str | None = None) -> str:
    """A Python float literal. ``001`` and ``+2`` become ``1.0`` / ``2.0``."""
    if isinstance(value_text, str) and value_text.strip():
        parsed = parse_finite_number(value_text)
        if not isinstance(parsed, Refusal):
            return repr(float(parsed))
    return repr(float(value))


def display_magnitude(value, authored: str | None = None) -> str:
    """Cell text. Authored spelling wins; never 4-decimal / 8-sig truncation."""
    if isinstance(authored, str) and authored.strip():
        return authored.strip()
    number = float(value)
    if not math.isfinite(number):
        return str(number)
    return repr(number)


def parse_finite_number(raw: str):
    """Return a finite float, or a Refusal. No Python eval."""
    try:
        return _parse_finite_number(raw)
    except Exception as exc:
        return refuse_exception(exc)


def _parse_finite_number(raw: str):
    text = (raw or '').strip()
    if not text:
        return Refusal(EMPTY_VALUE, EMPTY_VALUE_FIX)
    folded = text.casefold().lstrip('+')
    if folded in ('nan', 'inf', 'infinity') or folded.startswith('inf'):
        return Refusal(
            NONFINITE_LITERAL.format(raw=raw),
            NONFINITE_LITERAL_FIX,
        )
    body = text.lstrip('+-')
    if len(body) > _MAX_LITERAL_CHARS:
        return Refusal(HUGE_LITERAL.format(raw=raw), HUGE_LITERAL_FIX)
    if not _NUMBER.fullmatch(text):
        return Refusal(BAD_VALUE.format(raw=raw), BAD_VALUE_FIX)
    try:
        value = float(text)
    except OverflowError:
        return Refusal(OVERFLOW_LITERAL.format(raw=raw), OVERFLOW_LITERAL_FIX)
    except ValueError:
        return Refusal(BAD_VALUE.format(raw=raw), BAD_VALUE_FIX)
    if not math.isfinite(value):
        if math.isinf(value):
            return Refusal(
                OVERFLOW_LITERAL.format(raw=raw), OVERFLOW_LITERAL_FIX)
        return Refusal(
            NONFINITE_LITERAL.format(raw=raw), NONFINITE_LITERAL_FIX)
    if value == 0.0 and not _is_zero_literal(text):
        return Refusal(
            UNDERFLOW_LITERAL.format(raw=raw), UNDERFLOW_LITERAL_FIX)
    spelled = repr(value)
    try:
        if float(spelled) != value:
            return Refusal(HUGE_LITERAL.format(raw=raw), HUGE_LITERAL_FIX)
    except OverflowError:
        return Refusal(OVERFLOW_LITERAL.format(raw=raw), OVERFLOW_LITERAL_FIX)
    return value


def _is_zero_literal(text: str) -> bool:
    """True when the authored token is an explicit zero, not an underflow."""
    body = (text or '').strip().lstrip('+-')
    if not body:
        return False
    lowered = body.lower()
    mantissa = lowered.partition('e')[0]
    digits = mantissa.replace('.', '')
    return bool(digits) and set(digits) <= {'0'}


def parse_quantity_node(node, source: str | None = None):
    """``{magnitude, unit_name}`` for ``20.0 * mm``, ``+2 * mm``, ``u.inch``.

    A unary plus or minus on the numeric operand is accepted so authored
    ``+2 * mm`` round-trips rather than refusing as a dynamic quantity.
    Overflow, underflow, and ``10**400`` are a Refusal, never a raise.
    """
    try:
        return _parse_quantity_node(node, source)
    except Exception as exc:
        return refuse_exception(exc)


def _parse_quantity_node(node, source: str | None):
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = _parse_quantity_node(node.operand, source)
        if inner is None or isinstance(inner, Refusal):
            return inner
        copied = dict(inner)
        copied['magnitude'] = -copied['magnitude']
        return copied
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd):
        return _parse_quantity_node(node.operand, source)
    if not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult)):
        return None
    left, right = node.left, node.right
    mag_left = _const_number(left, source)
    if isinstance(mag_left, Refusal):
        return mag_left
    mag_right = _const_number(right, source)
    if isinstance(mag_right, Refusal):
        return mag_right
    number, unit_node = None, None
    if mag_left is not None:
        number, unit_node = mag_left, right
    elif mag_right is not None:
        number, unit_node = mag_right, left
    if number is None:
        return None
    spelling = unit_spelling_from_node(unit_node)
    if not spelling:
        return None
    return {'magnitude': number, 'unit_name': spelling}


def _peel_unaries(node):
    sign = 1
    depth = 0
    current = node
    while isinstance(current, ast.UnaryOp) and isinstance(
            current.op, (ast.UAdd, ast.USub)):
        depth += 1
        if isinstance(current.op, ast.USub):
            sign *= -1
        current = current.operand
    return current, sign, depth


def _node_raw(node, source: str | None) -> str:
    if source:
        text = node_source(source, node)
        if text:
            return text
    try:
        return ast.unparse(node)
    except Exception:
        return '<overflow>'


def _finish_float(value, raw: str):
    try:
        number = float(value)
    except OverflowError:
        return Refusal(
            OVERFLOW_LITERAL.format(raw=raw), OVERFLOW_LITERAL_FIX)
    if not math.isfinite(number):
        if math.isinf(number):
            return Refusal(
                OVERFLOW_LITERAL.format(raw=raw), OVERFLOW_LITERAL_FIX)
        return Refusal(
            NONFINITE_LITERAL.format(raw=raw), NONFINITE_LITERAL_FIX)
    if number == 0.0 and raw and not _is_zero_literal(str(raw)):
        return Refusal(
            UNDERFLOW_LITERAL.format(raw=raw), UNDERFLOW_LITERAL_FIX)
    return number


def _pow_finite(base, exp, raw: str):
    try:
        if (float(base).is_integer() and float(exp).is_integer()
                and float(exp) >= 0):
            if abs(int(exp)) > 10_000:
                return Refusal(
                    OVERFLOW_LITERAL.format(raw=raw), OVERFLOW_LITERAL_FIX)
            value = int(base) ** int(exp)
        else:
            value = float(base) ** float(exp)
        return _finish_float(value, raw)
    except OverflowError:
        return Refusal(
            OVERFLOW_LITERAL.format(raw=raw), OVERFLOW_LITERAL_FIX)


def _const_number(node, source: str | None = None):
    """Finite float, Refusal, or None. Never raises on ``10**400``."""
    current, sign, _depth = _peel_unaries(node)
    if isinstance(current, ast.BinOp) and isinstance(current.op, ast.Pow):
        base = _const_number(current.left, source)
        if isinstance(base, Refusal):
            return base
        exp = _const_number(current.right, source)
        if isinstance(exp, Refusal):
            return exp
        if base is None or exp is None:
            return None
        raw = _node_raw(current, source)
        powered = _pow_finite(base, exp, raw)
        if isinstance(powered, Refusal):
            return powered
        return _finish_float(sign * powered, raw)
    if isinstance(current, ast.Constant) and isinstance(
            current.value, (int, float)) and not isinstance(
            current.value, bool):
        raw = _node_raw(current, source)
        try:
            value = sign * float(current.value)
        except OverflowError:
            return Refusal(
                OVERFLOW_LITERAL.format(raw=raw), OVERFLOW_LITERAL_FIX)
        return _finish_float(value, raw)
    return None


def _signed_constant(node) -> float | None:
    """Back-compat: finite float or None. Overflow becomes None here."""
    got = _const_number(node)
    if isinstance(got, Refusal) or got is None:
        return None
    return got


def unit_spelling_from_node(node) -> str | None:
    if isinstance(node, ast.Name) and node.id:
        return node.id
    if isinstance(node, ast.Attribute) and node.attr:
        base = unit_spelling_from_node(node.value)
        if base:
            return f'{base}.{node.attr}'
        return node.attr
    return None


def magnitude_source_text(source: str, value_node) -> str | None:
    """Authored numeric spelling, including a leading ``+`` or ``-``.

    Nested signs such as ``-(-2*mm)`` display the net magnitude (``+2``)
    rather than a leftover inner minus.
    """
    node, outer_sign, outer_depth = _peel_unaries(value_node)
    if not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult)):
        return None
    left_n = _const_number(node.left, source)
    right_n = _const_number(node.right, source)
    if isinstance(left_n, Refusal) or isinstance(right_n, Refusal):
        return None
    if left_n is not None:
        mag = left_n
        number = node.left
        _core, _sign, inner_depth = _peel_unaries(node.left)
    elif right_n is not None:
        mag = right_n
        number = node.right
        _core, _sign, inner_depth = _peel_unaries(node.right)
    else:
        return None
    net = outer_sign * mag
    nested = outer_depth > 0 or inner_depth >= 2
    if nested:
        if net == 0:
            return '0.0'
        if net == int(net) and abs(net) < 1e12:
            whole = int(net)
            return f'+{whole}' if whole > 0 else str(whole)
        text = python_magnitude_literal(net)
        if net > 0 and not text.startswith('+'):
            return '+' + text
        return text
    return node_source(source, number)


# ── Units: canonical vs bound ─────────────────────────────────────────────────

def exported_unit_attr(token: str | None) -> str | None:
    """The ``kenforma.units`` export to emit, or None (never emit ``u.m``)."""
    if not token:
        return None
    name = token.rsplit('.', 1)[-1]
    if name in QUANTITY_EXPORTS:
        return name
    return None


def canonical_unit_kind(token, *, default: str | None = None) -> str | None:
    """Physical kind for labels and conversion. ``m`` → ``meter``.

    Unknown tokens return ``None``. They never fall back to ``mm``.
    """
    if token is None or token == '':
        if default in ('length',):
            return 'mm'
        if default in ('angle',):
            return 'degree'
        if default in QUANTITY_EXPORTS:
            return default
        return None
    if not isinstance(token, str):
        try:
            pretty = f'{token:~P}'
        except Exception:
            pretty = str(token)
        token = pretty
    key = token.strip().lstrip('[').rstrip(']')
    if '.' in key:
        key = key.rsplit('.', 1)[-1]
    mapped = UNIT_ALIASES.get(key) or UNIT_ALIASES.get(key.lower())
    if mapped:
        return mapped
    exported = exported_unit_attr(key)
    if exported:
        return 'degree' if exported == 'deg' else exported
    lower = key.lower()
    mapped = UNIT_ALIASES.get(lower)
    if mapped:
        return mapped
    exported = exported_unit_attr(lower)
    if exported:
        return 'degree' if exported == 'deg' else exported
    return None


def unit_dimension(kind: str | None) -> str | None:
    if kind in LENGTH_EXPORTS or kind in ('m', 'in', 'millimeter',
                                          'millimetre', 'centimeter',
                                          'metre', 'foot'):
        return 'length'
    if kind in ANGLE_EXPORTS or kind in ('deg', 'rad'):
        return 'angle'
    canon = canonical_unit_kind(kind)
    if canon in LENGTH_EXPORTS:
        return 'length'
    if canon in ANGLE_EXPORTS:
        return 'angle'
    return None


def _watch_names() -> frozenset[str]:
    return STANDARD_UNIT_NAMES | QUANTITY_EXPORTS


def inspect_unit_bindings(
    source: str,
    *,
    tree=None,
    before_line: int | None = None,
    identity_only: bool = False,
):
    """Walk the whole AST for aliased / rebound / shadowed / match bindings."""
    try:
        return _inspect_unit_bindings(
            source, tree=tree, before_line=before_line,
            identity_only=identity_only)
    except Exception as exc:
        return refuse_exception(exc)


def _inspect_unit_bindings(
    source: str,
    *,
    tree=None,
    before_line: int | None = None,
    identity_only: bool = False,
):
    if tree is None:
        tree = parse_source(source)
        if isinstance(tree, Refusal):
            return tree
    state = _UnitState()
    watch = _watch_names()
    top_unit_imports = []
    for node in getattr(tree, 'body', ()) or ():
        if _is_units_importfrom(node):
            top_unit_imports.append(node)
            _record_importfrom(
                source, node, state, watch, identity_only, before_line)
        elif isinstance(node, ast.Import):
            _record_module_import(node, state)
        elif (isinstance(node, ast.ImportFrom)
                and node.module == 'kenforma'
                and (node.level or 0) == 0):
            for alias in node.names:
                if alias.name == 'units':
                    _note_units_alias(
                        state, alias.asname or 'units', node.lineno)
    untrusted = _untrusted_units_conflict(source, tree, state.aliases)
    if untrusted is not None:
        state.conflicts.append(untrusted)
    watch_plus = set(watch) | set(state.locals_to_kind)
    for alias in state.aliases:
        watch_plus.add(alias)
        watch_plus.add(alias.split('.')[0])
    seen: set[tuple] = set()
    for node in ast.walk(tree):
        extra = extra_unit_binding(
            node, top_unit_imports, watch_plus,
            created_aliases=state.aliases)
        if extra is None:
            continue
        lineno, kind, name, original = extra
        if before_line is not None and (lineno or 0) >= before_line:
            if kind != 'shadowed':
                continue
        key = (lineno, kind, name, original)
        if key in seen:
            continue
        seen.add(key)
        conflict_kind = kind
        if kind == 'aliased' and _is_misleading(original, name):
            conflict_kind = 'misleading'
        state.conflicts.append(UnitConflict(
            kind=conflict_kind,
            lineno=lineno,
            name=name,
            original=original,
            is_alias=kind in ('aliased', 'misleading'),
        ))
    return state


def _is_units_importfrom(node) -> bool:
    return (
        isinstance(node, ast.ImportFrom)
        and node.module == 'kenforma.units'
        and (node.level or 0) == 0
    )


def _record_module_import(node, state: _UnitState) -> None:
    lineno = node.lineno or 0
    for alias in node.names:
        if alias.name == 'kenforma.units':
            _note_units_alias(
                state, alias.asname or 'kenforma.units', lineno)
        elif alias.name == 'kenforma' and alias.asname is None:
            _note_units_alias(
                state, 'kenforma.units', lineno, related=('kenforma',))
        elif alias.name == 'kenforma' and alias.asname:
            _note_units_alias(
                state, f'{alias.asname}.units', lineno,
                related=(alias.asname,))


def _note_units_alias(state: _UnitState, spelling: str, lineno: int,
                      related: tuple[str, ...] = ()) -> None:
    """Record one units-module alias. A second distinct alias is a conflict."""
    if not spelling:
        return
    group = {spelling, *related, spelling.split('.')[0]}
    others = state.aliases - group
    if others and spelling not in state.aliases:
        prior = state.alias or next(iter(others))
        state.conflicts.append(UnitConflict(
            kind='conflict',
            lineno=lineno,
            name='kenforma.units',
            original=prior,
            second=spelling,
            is_alias=False,
        ))
    state.aliases.update(group)
    state.alias = spelling
    state.style = STYLE_QUALIFIED


def _is_misleading(original: str, local: str) -> bool:
    orig_kind = canonical_unit_kind(original)
    local_kind = canonical_unit_kind(local)
    if local in QUANTITY_EXPORTS or local in STANDARD_UNIT_NAMES:
        if orig_kind is None:
            return True
        if orig_kind != (local_kind or local):
            return True
    if orig_kind and local_kind and orig_kind != local_kind:
        return True
    return False


def _record_importfrom(
    source, node, state: _UnitState, watch, identity_only, before_line,
) -> None:
    lineno = node.lineno or 0
    if before_line is not None and lineno >= before_line:
        return
    for alias in node.names:
        if alias.name == '*':
            state.conflicts.append(UnitConflict(
                kind='star', lineno=lineno, name='*', is_alias=False))
            continue
        original = alias.name
        local = alias.asname if alias.asname is not None else alias.name
        if original not in watch and local not in watch:
            continue
        if alias.asname is not None:
            if identity_only or _is_misleading(original, local):
                kind = (
                    'misleading' if _is_misleading(original, local)
                    else 'aliased')
                state.conflicts.append(UnitConflict(
                    kind=kind, lineno=lineno, name=local,
                    original=original, is_alias=True))
                continue
            if local in state.locals_to_kind:
                prior = state.locals_to_kind[local]
                kind = canonical_unit_kind(original) or original
                if prior != kind:
                    state.conflicts.append(UnitConflict(
                        kind='conflict', lineno=lineno, name=local,
                        original=prior, second=kind, is_alias=True))
                    continue
            kind = canonical_unit_kind(original) or original
            if exported_unit_attr(original) is None and original not in QUANTITY_EXPORTS:
                state.conflicts.append(UnitConflict(
                    kind='misleading', lineno=lineno, name=local,
                    original=original, is_alias=True))
                continue
            state.locals_to_kind[local] = kind
            if kind and kind not in state.kind_to_spelling:
                state.kind_to_spelling[kind] = local
            continue
        kind = canonical_unit_kind(original) or original
        if local in state.locals_to_kind and state.locals_to_kind[local] != kind:
            state.conflicts.append(UnitConflict(
                kind='conflict', lineno=lineno, name=local,
                original=state.locals_to_kind[local], second=kind))
            continue
        state.locals_to_kind[local] = kind
        if kind:
            state.kind_to_spelling.setdefault(kind, local)


def extra_unit_binding(node, top_unit_imports, watch, created_aliases=None):
    """``(lineno, kind, name, original)`` when ``node`` binds a unit extra-legally.

    Match-case captures count: ``MatchAs.name``, ``MatchStar.name``, and
    ``MatchMapping.rest`` are bindings, same as Store/Del. Every units
    module alias and its members are watched, including ``setattr`` /
    ``delattr`` / ``vars()`` / ``__dict__`` writes. Imports that created
    those aliases are skipped.
    """
    created_aliases = created_aliases or set()
    if isinstance(node, ast.ImportFrom):
        if node.module == 'kenforma.units':
            if node in top_unit_imports:
                return None
            for alias in node.names:
                if alias.name == '*':
                    return (node.lineno, 'star', '*', '*')
                bound_name = alias.asname or alias.name
                if alias.name in watch or bound_name in watch:
                    if alias.asname is not None:
                        kind = (
                            'misleading'
                            if _is_misleading(alias.name, bound_name)
                            else 'aliased')
                        return (node.lineno, kind, bound_name, alias.name)
                    return (node.lineno, 'rebound', bound_name, alias.name)
            return None
        if _import_establishes_alias(node, created_aliases):
            for alias in node.names:
                bound_name = alias.asname or alias.name
                if alias.name == 'units':
                    continue
                if bound_name in watch or alias.name in watch:
                    return (node.lineno, 'rebound', bound_name, alias.name)
            return None
        for alias in node.names:
            bound_name = alias.asname or alias.name
            if bound_name in watch or alias.name in watch:
                return (node.lineno, 'rebound', bound_name, alias.name)
        return None
    if isinstance(node, ast.Import):
        for alias in node.names:
            bound_name = alias.asname or alias.name.split('.')[0]
            if _alias_name_establishes(alias, created_aliases):
                continue
            if bound_name in watch:
                return (node.lineno, 'rebound', bound_name, alias.name)
        return None
    mutated = _units_mutation(node, created_aliases, watch)
    if mutated is not None:
        return mutated
    if isinstance(node, ast.ExceptHandler) and node.name in watch:
        return (node.lineno, 'shadowed', node.name, node.name)
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        if node.name in watch:
            return (node.lineno, 'shadowed', node.name, node.name)
        for arg_name in _def_arg_names(node):
            if arg_name in watch:
                return (node.lineno, 'shadowed', arg_name, arg_name)
        return None
    if isinstance(node, ast.Lambda):
        for arg_name in _def_arg_names(node):
            if arg_name in watch:
                return (node.lineno, 'shadowed', arg_name, arg_name)
        return None
    if isinstance(node, (ast.Global, ast.Nonlocal)):
        for name in node.names:
            if name in watch:
                return (node.lineno, 'rebound', name, name)
        return None
    if (isinstance(node, ast.Name)
            and isinstance(node.ctx, (ast.Store, ast.Del))
            and node.id in watch):
        return (node.lineno, 'rebound', node.id, node.id)
    if isinstance(node, ast.MatchAs) and node.name in watch:
        return (node.lineno, 'rebound', node.name, node.name)
    if isinstance(node, ast.MatchStar) and node.name in watch:
        return (node.lineno, 'rebound', node.name, node.name)
    if isinstance(node, ast.MatchMapping) and node.rest in watch:
        return (node.lineno, 'rebound', node.rest, node.rest)
    return None


def _alias_hit(spelling: str | None, aliases) -> bool:
    if not spelling:
        return False
    aliases = aliases or set()
    if spelling in aliases:
        return True
    root = spelling.split('.')[0]
    if root in aliases:
        return True
    for alias in aliases:
        if spelling == alias or spelling.startswith(alias + '.'):
            return True
    return False


def _call_name(func) -> str | None:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


_UNTRUSTED_CALLS = frozenset({
    'globals', 'locals', 'exec', 'eval', 'compile', '__import__',
})
_UNTRUSTED_MUTATORS = frozenset({
    'setattr', 'delattr', '__setattr__', '__delattr__',
})
_BUILTIN_MODULES = frozenset({'builtins', '__builtin__'})
_UNTRUSTED_BUILTIN_NAMES = _UNTRUSTED_CALLS | _UNTRUSTED_MUTATORS | frozenset({
    'vars',
})


def _is_kenforma_units_import(node) -> bool:
    if isinstance(node, ast.Import):
        return any(
            alias.name == 'kenforma.units'
            or alias.name.startswith('kenforma.units.')
            or alias.name == 'kenforma'
            for alias in node.names
        )
    if isinstance(node, ast.ImportFrom):
        if node.module == 'kenforma.units':
            return True
        if (node.module == 'kenforma'
                and any(alias.name == 'units' for alias in node.names)):
            return True
    return False


def _explicit_untrusted_aliases(tree) -> dict[str, str]:
    """Bound name → original untrusted builtin (``eval``, ``setattr``, …).

    ``from builtins import setattr as set_attr`` / ``run_eval = eval``
    must not bypass the unit-binding walk. Unrelated names stay out.
    """
    mapping = {name: name for name in _UNTRUSTED_BUILTIN_NAMES}
    for node in ast.walk(tree):
        if (isinstance(node, ast.ImportFrom)
                and node.module in _BUILTIN_MODULES
                and (node.level or 0) == 0):
            for alias in node.names:
                if alias.name == '*':
                    continue
                if alias.name in _UNTRUSTED_BUILTIN_NAMES:
                    mapping[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.Assign):
            value = node.value
            original = None
            if isinstance(value, ast.Name) and value.id in mapping:
                original = mapping[value.id]
            elif (isinstance(value, ast.Attribute)
                    and value.attr in _UNTRUSTED_BUILTIN_NAMES):
                original = mapping.get(value.attr, value.attr)
            if original is None:
                continue
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id:
                    mapping[target.id] = original
    return mapping


_UNITS_MAPPING_MUTATORS = frozenset({
    'update', 'setdefault', 'pop', 'clear', 'popitem',
})


def _call_carries_units_mapping(node, aliases, mapping_names) -> bool:
    """True when a call's args/keywords include a units module or mapping."""
    if not isinstance(node, ast.Call):
        return False
    for arg in node.args:
        if _is_units_mapping_expr(arg, aliases, mapping_names):
            return True
    for kw in node.keywords:
        if _is_units_mapping_expr(kw.value, aliases, mapping_names):
            return True
    return False


def _is_units_mapping_expr(node, aliases, mapping_names=None) -> bool:
    """True for the units module, its ``__dict__`` / ``vars(u)``, or aliases.

    ``v = u`` and ``SimpleNamespace(units=u)`` taint the bound name.
    Any attribute of a tainted name (``v.__dict__``, ``v.units``) is
    the units module for refusal purposes. Fail closed.
    """
    mapping_names = mapping_names or set()
    if node is None:
        return False
    if isinstance(node, ast.Name):
        if node.id in mapping_names:
            return True
        return bool(_alias_hit(node.id, aliases))
    if isinstance(node, ast.Call) and _call_name(node.func) == 'vars':
        if not node.args:
            return True
        return _is_units_mapping_expr(node.args[0], aliases, mapping_names)
    if isinstance(node, ast.Attribute):
        return _is_units_mapping_expr(node.value, aliases, mapping_names)
    if _call_carries_units_mapping(node, aliases, mapping_names):
        return True
    return False


def _add_mapping_targets(target, names: set[str]) -> bool:
    added = False
    if isinstance(target, ast.Name) and target.id and target.id not in names:
        names.add(target.id)
        return True
    if isinstance(target, (ast.Tuple, ast.List)):
        for elt in target.elts:
            added = _add_mapping_targets(elt, names) or added
    return added


def _units_mapping_names(tree, aliases) -> set[str]:
    """Names bound to the units module, a mapping of it, or a container of it.

    ``v = u``, ``d = vars(u); e = d``, and
    ``v = SimpleNamespace(units=u)`` all taint the target. Fail closed.
    """
    names: set[str] = set()
    changed = True
    nodes = list(ast.walk(tree))
    while changed:
        changed = False
        for node in nodes:
            value = None
            targets = ()
            if isinstance(node, ast.Assign):
                value, targets = node.value, node.targets
            elif isinstance(node, ast.AnnAssign) and node.value is not None:
                value, targets = node.value, (node.target,)
            else:
                continue
            if not _is_units_mapping_expr(value, aliases, names):
                continue
            for target in targets:
                if _add_mapping_targets(target, names):
                    changed = True
    return names


def _is_units_dict_owner(node, aliases, mapping_names=None) -> bool:
    """True for ``u.__dict__`` / ``vars(u)`` / a bound units mapping name."""
    return _is_units_mapping_expr(node, aliases, mapping_names)


def _is_units_mapping_update(node, aliases, mapping_names=None) -> bool:
    """True when ``.update`` mutates a units-module mapping.

    Direct ``u.__dict__.update`` / ``vars(u).update``,
    ``dict.update(vars(u)/u.__dict__, …)``, updates through a name
    bound from those reads (``d = vars(u); d.update``), and updates
    through a module alias or container (``v = u``,
    ``SimpleNamespace(units=u)``) refuse.
    """
    func = node.func
    if isinstance(func, ast.Attribute) and func.attr == 'update':
        if _is_units_mapping_expr(func.value, aliases, mapping_names):
            return True
        if node.args and _is_units_mapping_expr(
                node.args[0], aliases, mapping_names):
            return True
    return False


def _untrusted_units_conflict(source: str, tree, aliases) -> UnitConflict | None:
    """One-shot conservative refusal. Edit the source by hand.

    Fires before no-op or emit when the tree has globals/locals/exec/eval/
    compile/__import__, vars() (including ``vars(u)``), setattr/delattr
    that could touch a units alias (including explicit builtin aliases),
    a nested kenforma.units import, a Load of a units-module ``__dict__``,
    or a units-module mapping write (``u.__dict__.update``,
    ``vars(u).update``, a name bound from those reads, a module-object
    alias, a container of the module, globals/locals/vars item
    assignment). Every ``.update`` is also untrusted, matching main.
    """
    del source
    aliases = aliases or set()
    untrusted = _explicit_untrusted_aliases(tree)
    mapping_names = _units_mapping_names(tree, aliases)
    top_units = {
        id(node) for node in getattr(tree, 'body', ()) or ()
        if _is_kenforma_units_import(node)
    }
    for node in ast.walk(tree):
        if _is_kenforma_units_import(node) and id(node) not in top_units:
            return UnitConflict(
                kind='untrusted', lineno=node.lineno or 1,
                name='kenforma.units')
        if isinstance(node, ast.Call):
            name = _call_name(node.func)
            raw_id = node.func.id if isinstance(node.func, ast.Name) else name
            original = untrusted.get(raw_id) or untrusted.get(name or '')
            if original == 'vars':
                # Fail closed: ``vars(u)`` is a units mapping read.
                return UnitConflict(
                    kind='untrusted', lineno=node.lineno or 1,
                    name=raw_id or 'vars')
            if original in _UNTRUSTED_CALLS or original in _UNTRUSTED_MUTATORS:
                return UnitConflict(
                    kind='untrusted', lineno=node.lineno or 1,
                    name=raw_id or original or 'setattr')
            # Main's original check: every ``.update`` is untrusted.
            # OR'd with the mapping-owner walk so this PR is a superset.
            if name == 'update' or raw_id == 'update':
                return UnitConflict(
                    kind='untrusted', lineno=node.lineno or 1, name='update')
            if name in _UNITS_MAPPING_MUTATORS or raw_id in _UNITS_MAPPING_MUTATORS:
                owner = (
                    node.func.value
                    if isinstance(node.func, ast.Attribute) else None)
                via_owner = _is_units_mapping_expr(
                    owner, aliases, mapping_names)
                via_update = (
                    (name == 'update' or raw_id == 'update')
                    and _is_units_mapping_update(
                        node, aliases, mapping_names)
                )
                if via_owner or via_update:
                    return UnitConflict(
                        kind='untrusted', lineno=node.lineno or 1,
                        name=name or raw_id or 'update')
        if isinstance(node, ast.Attribute) and node.attr == '__dict__':
            if isinstance(node.ctx, (ast.Store, ast.Del)):
                return UnitConflict(
                    kind='untrusted', lineno=node.lineno or 1, name='__dict__')
            if _is_units_mapping_expr(node.value, aliases, mapping_names):
                return UnitConflict(
                    kind='untrusted', lineno=node.lineno or 1, name='__dict__')
        if isinstance(node, ast.Subscript) and isinstance(
                node.ctx, (ast.Store, ast.Del)):
            value = node.value
            if _is_units_mapping_expr(value, aliases, mapping_names):
                shown = 'update'
                if isinstance(value, ast.Attribute) and value.attr == '__dict__':
                    shown = '__dict__'
                elif isinstance(value, ast.Call):
                    shown = _call_name(value.func) or 'vars'
                elif isinstance(value, ast.Name):
                    shown = value.id
                return UnitConflict(
                    kind='untrusted', lineno=node.lineno or 1, name=shown)
            if isinstance(value, ast.Attribute) and value.attr == '__dict__':
                return UnitConflict(
                    kind='untrusted', lineno=node.lineno or 1, name='__dict__')
            if isinstance(value, ast.Call) and _call_name(value.func) in (
                    'globals', 'locals', 'vars'):
                return UnitConflict(
                    kind='untrusted', lineno=node.lineno or 1,
                    name=_call_name(value.func) or 'vars')
        if (isinstance(node, ast.AugAssign)
                and isinstance(node.op, ast.BitOr)
                and _is_units_mapping_expr(
                    node.target, aliases, mapping_names)):
            return UnitConflict(
                kind='untrusted', lineno=node.lineno or 1,
                name=getattr(node.target, 'id', None) or 'update')
        if (isinstance(node, ast.Delete)):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in mapping_names:
                    return UnitConflict(
                        kind='untrusted', lineno=node.lineno or 1,
                        name=target.id)
    return None


def _units_mutation(node, created_aliases, watch):
    """setattr / delattr / __dict__ / vars() / attribute Store on a units alias."""
    del watch
    if (isinstance(node, ast.Attribute)
            and isinstance(node.ctx, (ast.Store, ast.Del))):
        base = unit_spelling_from_node(node.value)
        if _alias_hit(base, created_aliases):
            shown = f'{base}.{node.attr}'
            return (node.lineno, 'rebound', shown, shown)
        return None
    if isinstance(node, ast.Call):
        name = _call_name(node.func)
        if name in ('__setattr__', '__delattr__') and isinstance(
                node.func, ast.Attribute):
            owner = unit_spelling_from_node(node.func.value)
            if _alias_hit(owner, created_aliases):
                attr = None
                if node.args and isinstance(node.args[0], ast.Constant):
                    attr = node.args[0].value
                shown = f'{owner}.{attr}' if attr else owner
                return (node.lineno, 'rebound', shown, shown)
            return None
        if name in ('setattr', 'delattr') and node.args:
            target = unit_spelling_from_node(node.args[0])
            if _alias_hit(target, created_aliases):
                attr = None
                if len(node.args) >= 2 and isinstance(
                        node.args[1], ast.Constant):
                    attr = node.args[1].value
                shown = f'{target}.{attr}' if attr else target
                return (node.lineno, 'rebound', shown, shown)
            return None
        return None
    if isinstance(node, ast.Subscript) and isinstance(
            node.ctx, (ast.Store, ast.Del)):
        value = node.value
        target = None
        if isinstance(value, ast.Attribute) and value.attr == '__dict__':
            target = unit_spelling_from_node(value.value)
        elif (isinstance(value, ast.Call)
                and _call_name(value.func) == 'vars' and value.args):
            target = unit_spelling_from_node(value.args[0])
        if _alias_hit(target, created_aliases):
            attr = None
            slice_node = node.slice
            if isinstance(slice_node, ast.Constant):
                attr = slice_node.value
            shown = f'{target}.{attr}' if attr else target
            return (node.lineno, 'rebound', shown, shown)
        return None
    return None


def _alias_name_establishes(alias, created_aliases) -> bool:
    created_aliases = created_aliases or set()
    if not created_aliases:
        return False
    bound = alias.asname or alias.name.split('.')[0]
    if alias.name == 'kenforma.units':
        candidate = alias.asname or 'kenforma.units'
        return bool({candidate, bound} & created_aliases)
    if alias.name == 'kenforma' and alias.asname is None:
        return bool({'kenforma', 'kenforma.units'} & created_aliases)
    if alias.name == 'kenforma' and alias.asname:
        return bool({alias.asname, f'{alias.asname}.units'} & created_aliases)
    return False


def _import_establishes_alias(node, created_aliases) -> bool:
    created_aliases = created_aliases or set()
    if not created_aliases:
        return False
    if isinstance(node, ast.Import):
        return any(_alias_name_establishes(alias, created_aliases)
                   for alias in node.names)
    if (isinstance(node, ast.ImportFrom)
            and node.module == 'kenforma'
            and (node.level or 0) == 0):
        for alias in node.names:
            if alias.name != 'units':
                continue
            bound = alias.asname or 'units'
            if bound in created_aliases or f'kenforma.{bound}' in created_aliases:
                return True
    return False


def _def_arg_names(node) -> list[str]:
    args = getattr(node, 'args', None)
    if args is None:
        return []
    names = []
    for group in (args.posonlyargs, args.args, args.kwonlyargs):
        for arg in group or ():
            names.append(arg.arg)
    if getattr(args, 'vararg', None) is not None:
        names.append(args.vararg.arg)
    if getattr(args, 'kwarg', None) is not None:
        names.append(args.kwarg.arg)
    return names


def first_unit_conflict(source: str, *, tree=None, before_line=None,
                        identity_only: bool = False):
    state = inspect_unit_bindings(
        source, tree=tree, before_line=before_line,
        identity_only=identity_only)
    if isinstance(state, Refusal):
        return state
    if state.conflicts:
        return state.conflicts[0].refusal(source)
    return None


def detect_document_units(source: str) -> DocumentUnits:
    """Single detector for dialog labels and emitters. Never raises."""
    try:
        return _detect_document_units(source)
    except Exception as exc:
        return DocumentUnits(parse_error=refuse_exception(exc))


def _detect_document_units(source: str) -> DocumentUnits:
    tree = parse_source(source)
    if isinstance(tree, Refusal):
        return DocumentUnits(parse_error=tree)
    state = inspect_unit_bindings(source, tree=tree, identity_only=False)
    if isinstance(state, Refusal):
        return DocumentUnits(parse_error=state)
    length_conflict = None
    angle_conflict = None
    for conflict in state.conflicts:
        refusal = conflict.refusal(source)
        dim = unit_dimension(conflict.name) or unit_dimension(conflict.original)
        if conflict.kind in ('misleading', 'conflict', 'star', 'aliased',
                             'rebound', 'shadowed'):
            if dim == 'angle' and length_conflict is None:
                angle_conflict = angle_conflict or refusal
            else:
                length_conflict = length_conflict or refusal
    length_hits: dict[str, str] = {}
    angle_hits: dict[str, str] = {}
    for kind, spelling in state.kind_to_spelling.items():
        dim = unit_dimension(kind)
        if dim == 'length':
            length_hits[kind] = spelling
        elif dim == 'angle':
            angle_hits[kind] = spelling
    alias = state.alias
    if alias:
        for node in ast.walk(tree):
            if not isinstance(node, ast.Attribute):
                continue
            base = unit_spelling_from_node(node.value)
            if base != alias and base != f'{alias}.units':
                continue
            attr = node.attr
            if exported_unit_attr(attr) is None:
                continue
            kind = canonical_unit_kind(attr)
            spelling = f'{base}.{attr}'
            dim = unit_dimension(kind)
            if dim == 'length' and kind:
                length_hits.setdefault(kind, spelling)
            elif dim == 'angle' and kind:
                angle_hits.setdefault(kind, spelling)
    if len(length_hits) > 1:
        shown = ', '.join(sorted(length_hits))
        length_conflict = length_conflict or Refusal(
            f'{AMBIGUOUS_LENGTH} Bound: {shown}.',
            AMBIGUOUS_LENGTH_FIX,
        )
        return DocumentUnits(
            units_alias=alias,
            style=STYLE_QUALIFIED if alias else STYLE_BARE,
            ambiguous=True,
            length_conflict=length_conflict,
            angle_conflict=angle_conflict,
            bindings=tuple(state.conflicts),
        )
    hint_length, hint_angle = _unitsystem_hints(tree)
    length_kind, length_spelling = '', ''
    if length_hits:
        length_kind, length_spelling = next(iter(length_hits.items()))
    elif hint_length:
        length_kind = hint_length
        length_spelling = state.kind_to_spelling.get(hint_length, '')
        if not length_spelling and alias:
            attr = exported_unit_attr(hint_length) or hint_length
            if exported_unit_attr(attr):
                length_spelling = f'{alias}.{attr}'
    angle_kind, angle_spelling = '', ''
    if 'degree' in angle_hits:
        angle_kind, angle_spelling = 'degree', angle_hits['degree']
    elif 'radian' in angle_hits:
        angle_kind, angle_spelling = 'radian', angle_hits['radian']
    elif 'deg' in angle_hits:
        angle_kind, angle_spelling = 'degree', angle_hits['deg']
    elif alias:
        if hint_angle == 'radian':
            angle_kind, angle_spelling = 'radian', f'{alias}.radian'
        else:
            angle_kind, angle_spelling = 'degree', f'{alias}.degree'
    elif hint_angle:
        angle_kind = hint_angle
        angle_spelling = state.kind_to_spelling.get(hint_angle, hint_angle)
    style = STYLE_QUALIFIED if alias else STYLE_BARE
    return DocumentUnits(
        length_kind=length_kind,
        length_spelling=length_spelling,
        length_label=length_kind,
        angle_kind=angle_kind,
        angle_spelling=angle_spelling,
        angle_label=angle_kind if angle_kind != 'deg' else 'degree',
        units_alias=alias,
        style=style,
        ambiguous=bool(length_conflict),
        length_conflict=length_conflict,
        angle_conflict=angle_conflict,
        bindings=tuple(state.conflicts),
    )


def _unitsystem_hints(tree) -> tuple[str, str]:
    length, angle = '', ''
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        is_us = (
            (isinstance(func, ast.Name) and func.id == 'UnitSystem')
            or (isinstance(func, ast.Attribute) and func.attr == 'UnitSystem')
        )
        if not is_us:
            continue
        if node.args:
            arg0 = node.args[0]
            if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                length = canonical_unit_kind(arg0.value) or length
            if len(node.args) > 1:
                arg1 = node.args[1]
                if isinstance(arg1, ast.Constant) and isinstance(arg1.value, str):
                    angle = canonical_unit_kind(arg1.value) or angle
        for kw in node.keywords:
            if not isinstance(kw.value, ast.Constant):
                continue
            if not isinstance(kw.value.value, str):
                continue
            if kw.arg == 'length':
                length = canonical_unit_kind(kw.value.value) or length
            elif kw.arg == 'angle':
                angle = canonical_unit_kind(kw.value.value) or angle
    return length, angle


def length_unit_refusal(detected: DocumentUnits, *, unitless: bool = False):
    """Ambiguous-length preflight. Unitless inputs skip it; remedy text stays."""
    if detected.parse_error is not None:
        return detected.parse_error
    if unitless:
        return None
    if detected.length_conflict is not None:
        return detected.length_conflict
    return None


def refusal_text(refusal: Refusal) -> str:
    """Message plus remedy. Dialogs must not drop ``Refusal.fix``."""
    return str(refusal)


# ── Emit ──────────────────────────────────────────────────────────────────────

def format_quantity(value, unit, style, *, alias: str = 'u',
                    value_text: str | None = None):
    """``repr(float) * unit``. Never a fixed 4 decimals. Never raises."""
    try:
        return _format_quantity(
            value, unit, style, alias=alias, value_text=value_text)
    except Exception as exc:
        return refuse_exception(exc)


def _format_quantity(value, unit, style, *, alias: str = 'u',
                     value_text: str | None = None) -> str | Refusal:
    parsed = value
    if isinstance(value, str):
        parsed = parse_finite_number(value)
        if isinstance(parsed, Refusal):
            return parsed
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            parsed = float(value)
        except OverflowError:
            return Refusal(
                OVERFLOW_LITERAL.format(raw=value),
                OVERFLOW_LITERAL_FIX,
            )
        if not math.isfinite(parsed):
            return Refusal(
                NONFINITE_LITERAL.format(raw=value),
                NONFINITE_LITERAL_FIX,
            )
    else:
        return Refusal(
            BAD_VALUE.format(raw=value),
            BAD_VALUE_FIX,
        )
    spelling = _emit_spelling(unit, style, alias)
    if isinstance(spelling, Refusal):
        return spelling
    return f'{python_magnitude_literal(parsed, value_text)} * {spelling}'


def _emit_spelling(unit, style, alias: str):
    token = (unit or '').strip()
    if not token:
        return Refusal(UNEXPORTED_UNIT.format(name=unit), UNEXPORTED_UNIT_FIX)
    if '.' in token:
        prefix, attr = token.rsplit('.', 1)
        exported = exported_unit_attr(attr)
        if exported is None:
            return Refusal(UNEXPORTED_UNIT.format(name=attr), UNEXPORTED_UNIT_FIX)
        if attr != exported:
            return Refusal(UNEXPORTED_UNIT.format(name=attr), UNEXPORTED_UNIT_FIX)
        return f'{prefix}.{exported}'
    exported = exported_unit_attr(token)
    if exported is None:
        if style == STYLE_QUALIFIED:
            return Refusal(
                UNEXPORTED_UNIT.format(name=token), UNEXPORTED_UNIT_FIX)
        # Bare local alias (`degree as rad`, `inch as L`). Qualified
        # `u.m` / `u.rad` already refused above: those names are not
        # kenforma.units exports.
        if token.isidentifier():
            return token
        return Refusal(
            UNEXPORTED_UNIT.format(name=token), UNEXPORTED_UNIT_FIX)
    if style == STYLE_QUALIFIED:
        prefix = alias or 'u'
        return f'{prefix}.{exported}'
    return exported


def format_edited_quantity(magnitude, new_unit, style, *, alias: str = 'u',
                           old_unit: str | None = None,
                           value_text: str | None = None):
    """Emit the entered magnitude with the *new* unit. Never keep ``old_unit``."""
    del old_unit
    return format_quantity(
        magnitude, new_unit, style, alias=alias, value_text=value_text)


def _conversion_underflow(src, dst, raw):
    """Refuse a zero/subnormal-to-zero result from a nonzero finite input."""
    try:
        src_f = float(src)
        dst_f = float(dst)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(src_f) or src_f == 0.0:
        return None
    if dst_f == 0.0 or not math.isfinite(dst_f):
        return Refusal(
            UNDERFLOW_LITERAL.format(raw=raw),
            UNDERFLOW_LITERAL_FIX,
        )
    return None


def resolve_unit_kind(token, source: str | None = None, *, state=None):
    """Canonical kind for a spelling, local alias, or ``u.inch`` token."""
    if not token:
        return None
    text = str(token)
    kind = canonical_unit_kind(text) or exported_unit_attr(text)
    if kind:
        return kind
    if '.' in text:
        attr = text.rsplit('.', 1)[-1]
        kind = canonical_unit_kind(attr) or exported_unit_attr(attr)
        if kind:
            return kind
    if state is None and source:
        state = inspect_unit_bindings(source, identity_only=False)
    if state is None or isinstance(state, Refusal):
        return None
    return state.locals_to_kind.get(text)


def resolve_bound_spelling(source: str, unit) -> str | None:
    """The name actually bound in ``source`` for ``unit``, or None."""
    token = str(unit or '')
    if not token:
        return None
    names = python_bound_names(source)
    state = inspect_unit_bindings(source, identity_only=False)
    if isinstance(state, Refusal):
        return None
    kind = resolve_unit_kind(token, source, state=state)
    if '.' in token:
        prefix = token.split('.', 1)[0]
        if prefix in names or prefix in state.aliases:
            return token
    if token in names:
        return token
    if kind and kind in state.kind_to_spelling:
        return state.kind_to_spelling[kind]
    if kind and kind in names:
        return kind
    exported = exported_unit_attr(kind) if kind else None
    if exported and state.alias:
        prefix = state.alias
        if prefix in names or prefix in state.aliases:
            return f'{prefix}.{exported}'
    return None


def convert_magnitude(magnitude: float, src: str, dst: str, *,
                      source: str | None = None):
    """Explicit conversion when displayed unit != emitted unit."""
    try:
        from kenforma.units import Q_
        src_kind = resolve_unit_kind(src, source)
        dst_kind = resolve_unit_kind(dst, source)
        if src_kind is None or dst_kind is None:
            return Refusal(
                UNEXPORTED_UNIT.format(name=src if src_kind is None else dst),
                UNEXPORTED_UNIT_FIX,
            )
        src_value = float(magnitude)
        qty = Q_(src_value, src_kind).to(dst_kind)
        value = float(qty.magnitude)
        if not math.isfinite(value):
            return Refusal(
                NONFINITE_LITERAL.format(raw=magnitude),
                NONFINITE_LITERAL_FIX,
            )
        under = _conversion_underflow(src_value, value, magnitude)
        if under is not None:
            return under
        return value
    except Exception as exc:
        return Refusal(str(exc), UNEXPORTED_UNIT_FIX)


def format_angle_degrees(degrees_value, *, kind: str, spelling: str,
                         style: str = STYLE_BARE, alias: str = 'u'):
    """Convert 30° using canonical ``kind``, emit with bound ``spelling``.

    ``radian as a`` converts to radians and writes ``* a``.
    ``degree as rad`` is a misleading alias and is refused.
    Conversion applies only when the bound spelling matches its
    canonical kind (or is a non-unit alias such as ``a``).
    """
    try:
        value = float(degrees_value)
        if not math.isfinite(value):
            return Refusal(
                NONFINITE_LITERAL.format(raw=degrees_value),
                NONFINITE_LITERAL_FIX,
            )
        emit_kind = canonical_unit_kind(kind) or kind
        spell_kind = canonical_unit_kind(spelling)
        if spell_kind is not None and emit_kind and spell_kind != emit_kind:
            return Refusal(
                UNIT_MISLEADING.format(
                    original=kind, local=spelling, line=1,
                    snippet=f'{kind} as {spelling}'),
                UNIT_MISLEADING_FIX,
            )
        original = value
        if emit_kind == 'radian':
            value = math.radians(value)
        under = _conversion_underflow(original, value, degrees_value)
        if under is not None:
            return under
        return format_quantity(value, spelling, style, alias=alias)
    except Exception as exc:
        return refuse_exception(exc)


def ensure_unit_import(source: str, unit: str, *, style: str | None = None,
                       alias: str | None = None):
    """Add any unit import this emit needs. Returns ``(source, spelling)``."""
    try:
        return _ensure_unit_import(source, unit, style=style, alias=alias)
    except Exception as exc:
        return refuse_exception(exc)


def _ensure_unit_import(source: str, unit: str, *, style: str | None = None,
                        alias: str | None = None):
    detected = detect_document_units(source)
    if detected.parse_error is not None:
        return detected.parse_error
    conflict = first_unit_conflict(source, identity_only=False)
    if isinstance(conflict, Refusal):
        # Misleading / rebound / shadowed / star — never write.
        return conflict
    kind = canonical_unit_kind(unit) or exported_unit_attr(unit)
    exported = exported_unit_attr(kind or unit)
    if exported is None and '.' in (unit or ''):
        exported = exported_unit_attr(unit.rsplit('.', 1)[-1])
    if exported is None:
        # Local alias already bound?
        if unit in (detected.length_spelling, detected.angle_spelling):
            return source, unit
        return Refusal(UNEXPORTED_UNIT.format(name=unit), UNEXPORTED_UNIT_FIX)
    use_style = style or detected.style or STYLE_BARE
    use_alias = alias if alias is not None else (detected.units_alias or 'u')
    if use_style == STYLE_QUALIFIED:
        if detected.units_alias:
            use_alias = detected.units_alias
            spelling = f'{use_alias}.{exported}'
            return source, spelling
        # No module alias yet: add ``import kenforma.units as u`` (or
        # ``_ku`` / ``_ku2``…) only when that name is free in the file.
        tree = parse_source(source)
        if isinstance(tree, Refusal):
            return tree
        bound = _module_bound_names(tree)
        chosen = _fresh_units_alias(bound, requested=use_alias)
        if chosen is None:
            node = _first_binding_of(tree, use_alias)
            lineno = getattr(node, 'lineno', 1) or 1
            return Refusal(
                UNIT_ALIAS_TAKEN.format(
                    alias=use_alias, line=lineno,
                    snippet=line_snippet(source, lineno)),
                UNIT_ALIAS_TAKEN_FIX,
            )
        text = _add_qualified_import(source, chosen)
        if isinstance(text, Refusal):
            return text
        parsed = require_parses(text)
        if isinstance(parsed, Refusal):
            return parsed
        after = first_unit_conflict(text, identity_only=False)
        if isinstance(after, Refusal):
            return after
        return text, f'{chosen}.{exported}'
    # Bare: reuse an existing identity / trusted alias spelling.
    if exported == detected.length_kind and detected.length_spelling:
        if ('.' not in detected.length_spelling
                and resolve_bound_spelling(source, detected.length_spelling)):
            return source, detected.length_spelling
    if exported == detected.angle_kind and detected.angle_spelling:
        if ('.' not in detected.angle_spelling
                and resolve_bound_spelling(source, detected.angle_spelling)):
            return source, detected.angle_spelling
    tree = parse_source(source)
    if isinstance(tree, Refusal):
        return tree
    state = inspect_unit_bindings(source, tree=tree, identity_only=False)
    if isinstance(state, Refusal):
        return state
    for local, bound_kind in state.locals_to_kind.items():
        if bound_kind == exported or bound_kind == kind:
            return source, local
    taken = _imported_and_assigned(tree)
    if exported in taken and exported not in state.locals_to_kind:
        return Refusal(
            UNIT_REBOUND.format(
                name=exported, line=1, snippet=line_snippet(source, 1)),
            UNIT_REBOUND_FIX,
        )
    text = _add_bare_unit_import(source, tree, exported)
    parsed = require_parses(text)
    if isinstance(parsed, Refusal):
        return parsed
    return text, exported


def _imported_and_assigned(tree) -> set[str]:
    names: set[str] = set()
    for node in getattr(tree, 'body', ()) or ():
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                names.add(alias.asname or alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.asname or alias.name.split('.')[0])
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                names.update(_assign_target_names(target))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                               ast.ClassDef)):
            names.add(node.name)
    return names


def _module_bound_names(tree) -> set[str]:
    """Every name bound anywhere in the module (not only top-level).

    Explicit ``from builtins import … as …`` aliases are bindings too,
    so ``ensure_unit_import`` cannot pick them as a fresh units alias.
    """
    names: set[str] = set()
    for node in ast.walk(tree):
        if (isinstance(node, ast.Name)
                and isinstance(node.ctx, (ast.Store, ast.Del))):
            names.add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                               ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.alias):
            names.add(node.asname or node.name.split('.')[0])
        elif isinstance(node, ast.ExceptHandler) and node.name:
            names.add(node.name)
        elif isinstance(node, ast.MatchAs) and node.name:
            names.add(node.name)
        elif isinstance(node, ast.MatchStar) and node.name:
            names.add(node.name)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            names.add(node.rest)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            names.update(node.names)
        elif (isinstance(node, ast.ImportFrom)
                and node.module in _BUILTIN_MODULES
                and (node.level or 0) == 0):
            for alias in node.names:
                if alias.name == '*':
                    continue
                names.add(alias.asname or alias.name)
                names.add(alias.name)
    return names


def _first_binding_of(tree, name: str):
    for node in ast.walk(tree):
        if (isinstance(node, ast.Name)
                and isinstance(node.ctx, (ast.Store, ast.Del))
                and node.id == name):
            return node
        if (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                              ast.ClassDef))
                and node.name == name):
            return node
        if isinstance(node, ast.arg) and node.arg == name:
            return node
        if isinstance(node, ast.alias):
            bound = node.asname or node.name.split('.')[0]
            if bound == name:
                return node
        if isinstance(node, ast.ExceptHandler) and node.name == name:
            return node
        if isinstance(node, ast.MatchAs) and node.name == name:
            return node
        if isinstance(node, ast.MatchStar) and node.name == name:
            return node
        if isinstance(node, ast.MatchMapping) and node.rest == name:
            return node
        if isinstance(node, (ast.Global, ast.Nonlocal)) and name in node.names:
            return node
    return None


def _python_builtin_names() -> frozenset[str]:
    """Names that must not become ``import kenforma.units as <name>``."""
    import builtins
    names = set(dir(builtins))
    names.update({
        '__builtins__', '__name__', '__doc__', '__package__',
        '__loader__', '__spec__', '__annotations__',
    })
    return frozenset(names)


_BUILTIN_NAMES = _python_builtin_names()


def _fresh_units_alias(bound, *, requested: str | None = None) -> str | None:
    """First unused alias among ``requested``, ``u``, ``_ku``, ``_ku2``…

    Python builtins (``id``, ``list``, ``str``, …) are never chosen, even
    when the file does not bind them. ``_module_bound_names`` still
    records explicit bindings of those names.
    """
    bound = bound or set()
    seen: set[str] = set()
    taken = bound | _BUILTIN_NAMES

    def candidates():
        if requested:
            yield requested
        yield 'u'
        yield '_ku'
        n = 2
        while n <= 10000:
            yield f'_ku{n}'
            n += 1

    for name in candidates():
        if not name or name in seen:
            continue
        seen.add(name)
        if name not in taken:
            return name
    return None


def _assign_target_names(target) -> list[str]:
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, (ast.Tuple, ast.List)):
        found = []
        for elt in target.elts:
            found.extend(_assign_target_names(elt))
        return found
    return []


def _join(source: str, lines: list[str]) -> str:
    text = '\n'.join(lines)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    return text


def _last_import_line(tree) -> int:
    line = 0
    for node in getattr(tree, 'body', ()) or ():
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            line = max(line, node.end_lineno or node.lineno)
    return line


def _units_import_line_takes_name(node, line: str) -> bool:
    end = node.end_lineno or node.lineno
    if end != node.lineno:
        return False
    return not any(mark in line for mark in ('#', '(', ';'))


def _add_bare_unit_import(source: str, tree, name: str) -> str:
    if not name or '.' in name:
        return source
    lines = source.splitlines()
    for node in getattr(tree, 'body', ()) or ():
        if not _is_units_importfrom(node):
            continue
        if any(alias.name == '*' for alias in node.names):
            continue
        if node.end_lineno and node.end_lineno != node.lineno:
            continue
        line = lines[node.lineno - 1]
        if not _units_import_line_takes_name(node, line):
            continue
        lines[node.lineno - 1] = line.rstrip() + ', ' + name
        return _join(source, lines)
    after = _last_import_line(tree)
    block = f'from kenforma.units import {name}'
    if after <= 0:
        new = [block, ''] + lines
    else:
        insert = [block]
        if after <= len(lines) and lines[after - 1].strip():
            insert = [''] + insert
        new = lines[:after] + insert + lines[after:]
    return _join(source, new)


def _add_qualified_import(source: str, alias: str):
    tree = parse_source(source)
    if isinstance(tree, Refusal):
        return tree
    lines = source.splitlines()
    after = _last_import_line(tree)
    block = f'import kenforma.units as {alias}'
    if after <= 0:
        new = [block, ''] + lines
    else:
        insert = [block]
        if after <= len(lines) and lines[after - 1].strip():
            insert = [''] + insert
        new = lines[:after] + insert + lines[after:]
    return _join(source, new)


def emit_quantity(source: str, value, unit, *, style: str | None = None,
                  alias: str | None = None, value_text: str | None = None,
                  old_unit: str | None = None):
    """Format ``value * unit`` and add any import the fragment needs.

    Mixed-unit edits pass ``old_unit`` only so callers remember it;
    the emitted unit is always ``unit`` with the entered magnitude.
    """
    try:
        prepared = ensure_unit_import(
            source, unit, style=style, alias=alias)
        if isinstance(prepared, Refusal):
            return prepared
        text, spelling = prepared
        use_style = style or detect_document_units(text).style
        fragment = format_edited_quantity(
            value, spelling, use_style,
            alias=alias or detect_document_units(text).units_alias or 'u',
            old_unit=old_unit, value_text=value_text)
        if isinstance(fragment, Refusal):
            return fragment
        parsed = require_parses(text)
        if isinstance(parsed, Refusal):
            return parsed
        return text, fragment
    except Exception as exc:
        return refuse_exception(exc)


def emit_bound_quantity(source: str, value, unit, *,
                        value_text: str | None = None,
                        add_import: bool = True):
    """``(source, fragment)`` using a spelling bound in ``source``.

    Misleading aliases refuse. Valid aliases (``meter as m``, ``mm as L``)
    emit the bound local. Unbound canonical names either add the import
    (``add_import=True``) or refuse.
    """
    try:
        refused = misleading_unit_refusal(source)
        if isinstance(refused, Refusal):
            return refused
        spelling = resolve_bound_spelling(source, unit)
        if spelling is None:
            kind = resolve_unit_kind(unit, source)
            if kind is None:
                return Refusal(
                    UNEXPORTED_UNIT.format(name=unit), UNEXPORTED_UNIT_FIX)
            if add_import:
                return emit_quantity(
                    source, value, kind, value_text=value_text)
            return Refusal(
                UNBOUND_UNIT.format(name=unit), UNBOUND_UNIT_FIX)
        style = STYLE_QUALIFIED if '.' in spelling else STYLE_BARE
        alias = spelling.split('.', 1)[0] if '.' in spelling else 'u'
        fragment = format_quantity(
            value, spelling, style, alias=alias, value_text=value_text)
        if isinstance(fragment, Refusal):
            return fragment
        return source, fragment
    except Exception as exc:
        return refuse_exception(exc)


def quantity_text(value, unit, *, source: str | None = None,
                  value_text: str | None = None):
    """Authoritative ``repr(float) * spelling``. Never 4-decimal drag rounding.

    With ``source``, the fragment uses a name that is actually bound —
    ``meter as m`` emits ``* m``, never an unbound ``meter``.
    """
    try:
        if source:
            prepared = emit_bound_quantity(
                source, value, unit, value_text=value_text, add_import=False)
            if isinstance(prepared, Refusal):
                return prepared
            return prepared[1]
        token = unit or ''
        style = STYLE_QUALIFIED if '.' in str(token) else STYLE_BARE
        alias = str(token).split('.', 1)[0] if '.' in str(token) else 'u'
        return format_quantity(
            value, token, style, alias=alias, value_text=value_text)
    except Exception as exc:
        return refuse_exception(exc)


def display_length_unit(source: str, *, default: str = 'mm') -> str:
    """Canonical length kind for dialog labels. Inch-first when mixed.

    Misleading aliases (``inch as mm``) label the canonical original.
    ``from kenforma import mm, inch`` has no ``kenforma.units`` identity
    binding, so imported names still pick inch the way the Place/Edit
    forms already do.
    """
    try:
        detected = detect_document_units(source)
        if detected.parse_error is not None:
            return default
        if detected.length_label:
            return detected.length_label
        for binding in detected.bindings:
            if binding.kind != 'misleading':
                continue
            kind = canonical_unit_kind(binding.original)
            if unit_dimension(kind) == 'length' and kind:
                return kind
        tree = parse_source(source)
        if isinstance(tree, Refusal):
            return default
        names: set[str] = set()
        for node in getattr(tree, 'body', ()) or ():
            if isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    names.add(alias.asname or alias.name)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    names.add(alias.asname or alias.name.split('.')[0])
        for candidate in ('inch', 'in', 'mm', 'cm', 'm', 'meter'):
            if candidate in names:
                return canonical_unit_kind(candidate) or candidate
        state = inspect_unit_bindings(source, tree=tree, identity_only=False)
        if isinstance(state, Refusal):
            return default
        kinds = [
            kind for kind in state.kind_to_spelling
            if unit_dimension(kind) == 'length'
        ]
        for preferred in ('inch', 'mm', 'cm', 'meter', 'ft', 'yard', 'um'):
            if preferred in kinds:
                return preferred
        return default
    except Exception:
        return default


def display_angle_unit(source: str, *, default: str = 'degree') -> str:
    """Canonical angle kind for dialog labels."""
    try:
        detected = detect_document_units(source)
        if detected.parse_error is not None:
            return default
        if detected.angle_label:
            return detected.angle_label
        if detected.angle_kind:
            return detected.angle_kind
        return default
    except Exception:
        return default


def misleading_unit_refusal(source: str):
    """Refuse ``inch as mm`` / ``mm as inch`` and other misleading aliases."""
    try:
        state = inspect_unit_bindings(source, identity_only=False)
        if isinstance(state, Refusal):
            return state
        for conflict in state.conflicts:
            if conflict.kind in ('misleading', 'aliased'):
                return conflict.refusal(source)
        return None
    except Exception as exc:
        return refuse_exception(exc)


def converted_mm(magnitude, unit, *, source: str | None = None):
    """Magnitude in millimetres after conversion, or a Refusal."""
    return convert_magnitude(magnitude, unit, 'mm', source=source)


def refuse_nonfinite_lengths(*pairs, include_sum: bool = False,
                             source: str | None = None):
    """Refuse when any ``(magnitude, unit)`` is non-finite in millimetres.

    ``include_sum=True`` also refuses when the millimetre sum overflows
    even though each operand was finite (Thicken T + T2).
    """
    mm_vals = []
    for magnitude, unit in pairs:
        if magnitude is None:
            continue
        got = convert_magnitude(magnitude, unit, 'mm', source=source)
        if isinstance(got, Refusal):
            return got
        if not math.isfinite(got):
            return Refusal(
                NONFINITE_LITERAL.format(raw=magnitude),
                NONFINITE_LITERAL_FIX,
            )
        mm_vals.append(got)
    if include_sum and len(mm_vals) >= 2:
        total = 0.0
        for item in mm_vals:
            total = total + item
        if not math.isfinite(total):
            return Refusal(
                NONFINITE_LITERAL.format(raw=total),
                NONFINITE_LITERAL_FIX,
            )
    return None


def finish_candidate(base: str, text: str, *, call_line: int = 1,
                     summary: str = ''):
    """Parse-gate the finished candidate, then record unchanged/text.

    ``rewrite_result`` is not a parse gate; callers must go through
    this (or ``require_parses`` themselves) before a write.
    """
    parsed = require_parses(text)
    if isinstance(parsed, Refusal):
        return parsed
    return rewrite_result(base, text, call_line=call_line, summary=summary)


def si_length_text(si_meters, unit, *, source: str | None = None,
                   kind: str | None = None):
    """Convert SI metres to ``unit`` and emit with full float repr."""
    try:
        emit_kind = (
            canonical_unit_kind(kind)
            or canonical_unit_kind(unit)
        )
        if emit_kind is None and source:
            state = inspect_unit_bindings(source, identity_only=False)
            if not isinstance(state, Refusal):
                emit_kind = state.locals_to_kind.get(unit)
        if emit_kind is None:
            emit_kind = unit
        magnitude = convert_magnitude(si_meters, 'meter', emit_kind)
        if isinstance(magnitude, Refusal):
            return magnitude
        return quantity_text(magnitude, unit, source=source)
    except Exception as exc:
        return refuse_exception(exc)


def si_angle_text(si_radians, unit, *, source: str | None = None,
                  kind: str | None = None):
    """Convert SI radians to ``unit`` and emit with full float repr."""
    try:
        emit_kind = (
            canonical_unit_kind(kind)
            or canonical_unit_kind(unit)
        )
        if emit_kind is None and source:
            state = inspect_unit_bindings(source, identity_only=False)
            if not isinstance(state, Refusal):
                emit_kind = state.locals_to_kind.get(unit)
        if emit_kind is None:
            emit_kind = unit
        magnitude = convert_magnitude(si_radians, 'radian', emit_kind)
        if isinstance(magnitude, Refusal):
            return magnitude
        return quantity_text(magnitude, unit, source=source)
    except Exception as exc:
        return refuse_exception(exc)


# ── References ────────────────────────────────────────────────────────────────

def collect_named_entities(part=None, source: str | None = None
                           ) -> tuple[NamedEntity, ...]:
    """Feature, sketch, and point *display* names from the live catalog.

    ``source`` is accepted for caller compatibility and is not scanned.
    Function names, dead-branch ``name=`` keywords, and plain assignments
    such as ``Rail = 42`` never become catalog entities.
    """
    del source
    try:
        found: list[NamedEntity] = []
        seen: set[tuple[str, str]] = set()

        def add(name, kind, origin=''):
            if not name or (name, kind) in seen:
                return
            seen.add((name, kind))
            found.append(NamedEntity(name=name, kind=kind, origin=origin))

        if part is not None:
            features = getattr(part, 'features', None)
            nodes = features() if callable(features) else (features or ())
            for node in nodes:
                name = getattr(node, 'name', None)
                kind = getattr(node, 'kind', None)
                if not name:
                    continue
                if kind == KIND_SKETCH or kind == 'sketch_3d':
                    add(name, KIND_SKETCH, 'feature')
                    sketch = (getattr(node, 'params', None) or {}).get('sketch')
                    points = getattr(sketch, '_points', None) or {}
                    for point_name in points:
                        if point_name and point_name != 'origin':
                            add(point_name, KIND_POINT, name)
                else:
                    add(name, KIND_FEATURE, kind or KIND_FEATURE)
        return tuple(found)
    except Exception:
        return ()


def python_bound_names(source: str) -> set[str]:
    tree = parse_source(source)
    if isinstance(tree, Refusal):
        return set()
    names: set[str] = set()
    for node in getattr(tree, 'body', ()) or ():
        if isinstance(node, ast.Assign):
            for target in node.targets:
                names.update(_assign_target_names(target))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                               ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                names.add(alias.asname or alias.name.split('.')[0])
    return names


def format_reference(
    name: str,
    *,
    expected_kind: str,
    entities: Iterable[NamedEntity] = (),
    original=None,
    source: str | None = None,
    python_bound: set[str] | None = None,
):
    """Quote / preserve string references. Never emit an unbound name."""
    try:
        return _format_reference(
            name, expected_kind=expected_kind, entities=entities,
            original=original, source=source, python_bound=python_bound)
    except Exception as exc:
        return refuse_exception(exc)


def _format_reference(
    name: str,
    *,
    expected_kind: str,
    entities: Iterable[NamedEntity],
    original,
    source: str | None,
    python_bound: set[str] | None,
):
    wanted = (name or '').strip()
    if not wanted:
        return Refusal(
            UNBOUND_REFERENCE.format(name=name, kind=expected_kind),
            UNBOUND_REFERENCE_FIX.format(kind=expected_kind),
        )
    catalog = tuple(entities)
    by_name: dict[str, list[NamedEntity]] = {}
    for entity in catalog:
        by_name.setdefault(entity.name, []).append(entity)
    hits = by_name.get(wanted) or []
    kinds = {entity.kind for entity in hits}
    if expected_kind and hits and expected_kind not in kinds:
        actual = sorted(kinds)[0]
        return Refusal(
            WRONG_KIND_REFERENCE.format(
                name=wanted, actual=actual, expected=expected_kind),
            WRONG_KIND_REFERENCE_FIX.format(expected=expected_kind),
        )
    if expected_kind and not hits:
        return Refusal(
            UNBOUND_REFERENCE.format(name=wanted, kind=expected_kind),
            UNBOUND_REFERENCE_FIX.format(kind=expected_kind),
        )
    # Preserve an authored string literal.
    if isinstance(original, ast.Constant) and isinstance(original.value, str):
        return repr(wanted)
    if isinstance(original, str):
        return repr(wanted)
    del python_bound, source
    # Display names are quoted. Never preserve a Python binding that is
    # not a catalog entity (``Rail = 42``, ``def rail_fn``, ...).
    return repr(wanted)


def resolve_reference(
    name: str,
    *,
    expected_kind: str,
    part=None,
    source: str | None = None,
    original=None,
):
    entities = collect_named_entities(part=part)
    return format_reference(
        name, expected_kind=expected_kind, entities=entities,
        original=original,
    )
