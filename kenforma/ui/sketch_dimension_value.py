"""
kenforma.ui.sketch_dimension_value
===================================
The Smart Dimension value box: units, fractions, and module constants.

No Qt. A string becomes the expression Enter would write, or a reason
it cannot. Nothing here touches a sketch or a file.
"""

from __future__ import annotations

import ast
import math
import re
from dataclasses import dataclass
from typing import Optional, Sequence


MSG_NUMBER = 'Not a number or a known name'
MSG_ANGLE = 'An angle must be between 0° and 180°'
MSG_ANGLE_PARALLEL = MSG_ANGLE + '. Use Parallel'
MSG_LENGTH = 'A length must be more than 0'
# #4423 UXC MED: a number plus a word that is not a unit says what to type.
MSG_UNIT = 'Type {number} {unit}, not {number} {token}.'
# #4427 FUs: a unit word after a number that is also a name in the file.
MSG_NAME_CLASH = ('`{token}` is a name in this file. Type {number} * {token} '
                  'for the name, or {number} {unit} for the unit.')
MSG_UNIT_SHADOWED = ('`{name}` is a name in this file, so {number} {token} '
                     'would use it. Rename `{name}` to type {token}.')
MSG_FOLD_NOTE = 'Read {token} as {unit}.'
# #4452 FU-2: a case-folded unit word names what was typed and the file name.
MSG_NAME_CLASH_FOLD = ('`{typed}` reads as `{name}`, a name in this file. '
                       'Type {number} * {name} for the name, or {number} '
                       '{unit} for the unit.')
# #4452 FU-1/FU-3: an exact unit spelling beside a same-letters name commits
# as the unit and says so, instead of leaving the name silently unread.
MSG_UNIT_NOT_NAME = ('Read {number} {token} as the unit, not `{name}`. '
                     'Type {number} * {name} for the name.')
# #4457 UXC LOW-2 (#4452 FU-4): drop a name offer Enter would refuse
# (``45 * deg`` is 450° when ``deg = 10 * degree``) and say why.
MSG_NAME_CLASH_DEAD = ('`{token}` is a name in this file, but {number} * '
                       '{token} {why}. Type {number} {unit} for the unit.')
MSG_NAME_CLASH_FOLD_DEAD = ('`{typed}` reads as `{name}`, a name in this '
                            'file, but {number} * {name} {why}. Type '
                            '{number} {unit} for the unit.')
MSG_UNIT_NOT_NAME_DEAD = 'Read {number} {token} as the unit, not `{name}`.'
# #4459 MED FU: the kept unit offer is dropped too when Enter would refuse
# it (a length unit in an angle field, 0, an angle out of range), and says why.
MSG_NAME_CLASH_UNIT_DEAD = ('`{token}` is a name in this file. Type {number} '
                            '* {token} for the name; {number} {unit} '
                            '{unit_why}.')
MSG_NAME_CLASH_BOTH_DEAD = ('`{token}` is a name in this file. {detail}. '
                            'Type {next}.')
MSG_NAME_CLASH_FOLD_UNIT_DEAD = ('`{typed}` reads as `{name}`, a name in this '
                                 'file. Type {number} * {name} for the name; '
                                 '{number} {unit} {unit_why}.')
MSG_NAME_CLASH_FOLD_BOTH_DEAD = ('`{typed}` reads as `{name}`, a name in this '
                                 'file. {detail}. Type {next}.')
_SHOWN_UNIT = {'meter': 'm', 'um': '\u00b5m', 'inch': 'in',
               'degree': '\u00b0', 'radian': 'rad'}
_TOKEN_ECHO_MAX = 40

_LINEAR_CYCLE = ('aligned', 'horizontal', 'vertical')
_ANGLE_CYCLE = ('q0', 'q1', 'q2', 'q3')
_CIRCLE_CYCLE = ('radius', 'diameter')

_UNIT_CANON = {
    'mm': 'mm', 'cm': 'cm', 'm': 'meter', 'meter': 'meter', 'um': 'um',
    # #4423 UXC MED: the micro sign (U+00B5), Greek mu (U+03BC) and the
    # micrometre words read as um, as the dialogs' _numeric_text does.
    '\u00b5m': 'um', '\u03bcm': 'um', 'micron': 'um', 'microns': 'um',
    'micrometer': 'um', 'micrometers': 'um',
    'micrometre': 'um', 'micrometres': 'um',
    'in': 'inch', 'inch': 'inch', '"': 'inch',
    'ft': 'ft', 'foot': 'ft', "'": 'ft',
    'deg': 'degree', 'degree': 'degree', '°': 'degree',
    'rad': 'radian', 'radian': 'radian',
}
_LENGTH_CANON = frozenset({'mm', 'cm', 'meter', 'inch', 'ft'})
_ANGLE_CANON = frozenset({'degree', 'radian'})
_TOKEN = re.compile(
    r'\s+'
    r'|(?P<num>\d+(?:\.\d*)?|\.\d+)'
    r'|(?P<op>[+\-*/])'
    r'|(?P<name>[A-Za-z_][A-Za-z0-9_]*)'
    r'|(?P<sym>°|"|\'|\u00b5m|\u03bcm)'
)
_NUMBER_WORD = re.compile(
    r'^(?P<num>\d+(?:\.\d*)?|\.\d+)\s*(?P<word>[^\W\d_]+)$')


@dataclass(frozen=True)
class ModuleConstant:
    """A module-scope name. Names inside a function are not offered."""

    name: str
    dimension: str
    value: object


@dataclass(frozen=True)
class ParsedValue:
    """What a value-box string means, and the text Enter would write."""

    written: str = ''
    quantity: object = None
    reason: str = ''
    completions: tuple = ()
    note: str = ''


def module_constants(source: str) -> tuple:
    """Module-scope length and angle names. Function bodies are skipped."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return ()
    env = _unit_env()
    _bind_import_aliases(tree, env)
    found = []
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        try:
            value = _eval_node(node.value, env)
        except (KeyError, ValueError, TypeError):
            continue
        dimension = _dimension_of(value)
        if dimension is None:
            continue
        env[target.id] = value
        found.append(ModuleConstant(target.id, dimension, value))
    return tuple(found)


def parse_dimension_value(text: str, *, kind: str, file_unit: str,
                          angle_unit: str,
                          constants: Sequence[ModuleConstant] = (),
                          bare_name: str = '',
                          imported: Sequence[str] = ()) -> ParsedValue:
    """Section 4.1. ``kind`` is ``length`` or ``angle``.

    ``arc_length`` is a length quantity (radius × |sweep|).
    """
    if kind == 'arc_length':
        kind = 'length'
    raw = (text or '').strip()
    if raw.startswith('='):
        raw = raw[1:].strip()
    completions = _completions(raw, kind, constants)
    if not raw:
        return ParsedValue(reason=MSG_NUMBER, completions=completions)
    info = {}
    written, saw_unit, saw_name, names = _rewrite(
        raw, kind, file_unit, angle_unit, imported=imported,
        file_names=frozenset(item.name for item in constants), info=info,
        file_values={item.name: item.value for item in constants},
        constants=constants)
    if info.get('clash'):
        return ParsedValue(reason=info['clash'], completions=completions)
    if written is None:
        unit = angle_unit if kind == 'angle' else file_unit
        return ParsedValue(reason=_unknown_unit(raw, constants, unit),
                           completions=completions)
    env = _unit_env()
    known = {item.name: item for item in constants}
    for item in constants:
        env[item.name] = item.value
    try:
        tree = ast.parse(written, mode='eval')
        quantity = _eval_node(tree.body, env)
    except (SyntaxError, KeyError, ValueError, TypeError):
        return ParsedValue(
            written=written, reason=MSG_NUMBER, completions=completions)
    mismatch = _mismatch(names, known, kind, quantity)
    if mismatch:
        return ParsedValue(reason=mismatch, completions=completions)
    reason = _range_reason(quantity, kind)
    if reason:
        return ParsedValue(
            written=written, quantity=quantity, reason=reason,
            completions=completions)
    return ParsedValue(
        written=written, quantity=quantity, completions=completions,
        note=info.get('note', ''))


def _canon_for(token: str, *, fold: bool = True) -> Optional[str]:
    """Canonical unit for ``token``. ASCII names match case-insensitively.

    ``fold`` is True only when the token directly follows a number. With
    ``fold`` False the token is not a unit, so a module constant such as
    ``M``, ``IN`` or ``micron`` typed alone stays a name. After a number,
    ``75 M`` is metre and ``75 MM`` / ``75 Mm`` are millimetre — never
    mega.

    The micro sign (U+00B5) and Greek mu (U+03BC) stay exact: ``.lower()``
    is not applied to a non-ASCII token, so a capital Greek Mu is not um.
    """
    if not fold:
        return None
    found = _UNIT_CANON.get(token)
    if found is not None:
        return found
    if token.isascii():
        return _UNIT_CANON.get(token.lower())
    return None


def _after_number(parts) -> bool:
    """True when the next token directly follows a number (``75 MM``)."""
    return bool(parts) and parts[-1][0] == 'num'


def _shown_file_unit(file_unit: str) -> str:
    """File unit as the user reads it: ``µm`` (U+00B5) for ``um``."""
    return '\u00b5m' if file_unit == 'um' else file_unit


def _token_echo(token: str) -> str:
    """Cut ``token`` to ``_TOKEN_ECHO_MAX`` with U+2026, as ``_name_echo``.

    A token that fits is unchanged. A longer one is shortened until its
    ``repr`` (quotes and escapes included) fits ``_TOKEN_ECHO_MAX + 2``.
    The tooltip is not quoted, so the cut form is the characters plus
    the ellipsis, not a ``repr``.
    """
    limit = _TOKEN_ECHO_MAX + 2
    if len(token) <= _TOKEN_ECHO_MAX and len(repr(token)) <= limit:
        return token
    keep = min(len(token), _TOKEN_ECHO_MAX - 1)
    while keep > 0 and len(repr(token[:keep] + '\u2026')) > limit:
        keep -= 1
    return token[:keep] + '\u2026'


def _unknown_unit(raw: str, constants, file_unit: str) -> str:
    """MSG_UNIT for one number plus an unknown word, else MSG_NUMBER."""
    matched = _NUMBER_WORD.match(raw)
    if matched is None:
        return MSG_NUMBER
    word = matched.group('word')
    if _canon_for(word) is not None or any(
            item.name == word for item in constants):
        return MSG_NUMBER
    return MSG_UNIT.format(
        number=matched.group('num'),
        unit=_shown_file_unit(file_unit),
        token=_token_echo(word),
    )


def _completions(raw: str, kind: str, constants) -> tuple:
    token = ''
    for piece in reversed((raw or '').replace('=', ' ').split()):
        if piece[:1].isalpha() or piece[:1] == '_':
            token = ''.join(ch for ch in piece if ch.isalnum() or ch == '_')
            break
    if not token:
        return ()
    return tuple(
        item.name for item in constants
        if item.dimension == kind and item.name.startswith(token)
        and item.name != token
    )


def _fold_name(token: str, file_names) -> str:
    """A file name that is ``token`` up to ASCII case, else ``''``.

    Only a case-folded unit word asks: an exact unit spelling is the
    shadow / clash checks' job. Several matches pick the sorted first,
    so the refusal text does not depend on set order.
    """
    low = token.lower()
    found = sorted(name for name in file_names
                   if name != token and name.lower() == low)
    return found[0] if found else ''


def _dead_offer(number: str, name: str, kind: str, file_values) -> str:
    """Why Enter would refuse ``{number} * {name}`` here, else ``''``.

    The clash / fold / twin sentences offer that formula for the name. When
    the name's value makes it the wrong dimension or out of range, the
    offer is a dead end, so the sentence drops it and says why.
    """
    value = (file_values or {}).get(name)
    if value is None:
        return ''
    return _dead_value(number, value, kind)


def _dead_unit(number: str, canon: str, kind: str) -> str:
    """Why Enter would refuse ``{number} {unit}`` here, else ``''``."""
    value = _unit_env().get(canon)
    if value is None:
        return ''
    return _dead_value(number, value, kind)


def _signed_start(parts) -> int:
    """Index of the unary-minus run, or the trailing number, at the end."""
    if not parts or parts[-1][0] != 'num':
        return len(parts)
    i = len(parts) - 2
    while i >= 0 and parts[i] == ('op', '-'):
        if i > 0 and parts[i - 1][0] != 'op':
            break
        i -= 1
    return i + 1


def _signed_number(parts) -> str:
    """The number before a unit, with unary minus parity folded.

    A run of minuses immediately before the number is a sign only when
    nothing, or an operator, sits to the left (``-3 m``, ``2 * -5``). An
    even run is plus, matching ``_join_terms`` (``--5 m`` writes
    ``- - 5 * meter`` and commits +5). ``---5`` is minus. A binary minus
    is not a sign (``5 - 2 m`` stays ``2``).
    """
    if not parts or parts[-1][0] != 'num':
        return ''
    number = parts[-1][1]
    n_minus = len(parts) - 1 - _signed_start(parts)
    if n_minus % 2:
        return '-' + number
    return number


def _in_sum(parts) -> bool:
    """True when the trailing number is a term after a binary + or -.

    ``5 -- 2 m`` reads ``5 - (-2 m)``: the term's own range is not the
    entry's value, so a clash note must not say ``-2 meter`` is not more
    than 0 (#4465 UXC NIT-3). A leading sign run (``-3 m``, ``--5 m``) and
    a sign after ``*`` / ``/`` (``2 * -5``) are not a sum. A sum clash
    offers the whole stitched box and judges each path on that result
    (#4472 HIGH-1).
    """
    for i, part in enumerate(parts[:-1]):
        if part[0] == 'op' and part[1] in '+-' and i > 0 \
                and parts[i - 1][0] != 'op':
            return True
    return False


def _sum_number(parts, echo) -> str:
    """The whole box minus the trailing unit: prefix plus signed number.

    ``5 mm -- 2 m`` is ``5 mm - -2`` (binary minus, then the unary term).
    Text after the clash word is not this prefix; callers append it
    after the name or unit (#4472 HIGH-2).
    """
    prefix = ' '.join(echo[:_signed_start(parts)])
    signed = _signed_number(parts)
    if prefix:
        return f'{prefix} {signed}'
    return signed


def _rest_of_box(raw: str, end: int) -> str:
    """The typed text after the clash word, else ``''``.

    ``5 mm -- 2 m + 1 mm`` keeps `` + 1 mm`` so the Type line is the
    whole box, not the prefix up to the first clash (#4472 HIGH-2).
    """
    rest = raw[end:]
    if not rest or rest.isspace():
        return ''
    return rest.rstrip()


def _rest_forms(suffix: str, typed: str, name: str, unit: str,
                file_names=()):
    """``(name_rest, unit_rest)``: ``suffix`` with each later ``N typed``
    (or ``N name``) written the way that offer writes the clash term.

    ``5 mm -- 2 m + 1 m`` offers ``... + 1 * m`` for the name and
    ``... + 1 meter`` for the unit, so neither Type line still clashes.
    A later case-folded clash (``+ 1 M`` for ``m``) is rewritten the
    same way. When that later word is itself a file name (``m`` and
    ``M`` both names), the name offer keeps that word (``+ 3 * M``).
    An exact unit that does not clash (``+ 1 MM``) is left alone.
    """
    if not suffix or not name or not unit:
        return suffix, suffix
    words = {typed or name, name}
    names = frozenset(file_names or ())
    later = re.compile(
        r'(?<![\w.])(\d+(?:\.\d*)?(?:[eE][-+]?\d+)?|\.\d+)\s+('
        r'[A-Za-z_]\w*)(?!\w)')

    def offered_name(word):
        # The clash word, or its ASCII-case fold (``1 M`` for ``m``).
        fold = word in words or (
            word.lower() == name.lower() and word not in _UNIT_CANON)
        # A different file-name word that clashes with the same unit
        # (``3 m`` when both ``m`` and ``M`` are names).
        other = (word in names
                 and _canon_for(word) is not None
                 and _canon_for(word) == _canon_for(name))
        if not fold and not other:
            return ''
        return word if word in names else name

    def form(match, as_name):
        own = offered_name(match.group(2))
        if not own:
            return match.group(0)
        if as_name:
            return f'{match.group(1)} * {own}'
        return f'{match.group(1)} {unit}'
    return (later.sub(lambda m: form(m, True), suffix),
            later.sub(lambda m: form(m, False), suffix))


def _with_offer_suffix(text: str, suffix: str, number: str, name_word: str,
                       unit_word: str, read_token: str = '',
                       typed: str = '', file_names=()) -> str:
    """Append ``suffix`` to each clash-term offer in ``text``.

    Each stem gets the rest rewritten in that offer's form, via a
    placeholder so a later replace cannot restitch or nest a note.
    """
    if not suffix or not number:
        return text
    name_rest, unit_rest = _rest_forms(
        suffix, typed, name_word, unit_word, file_names=file_names)
    stems = []
    if name_word:
        stems.append((f'{number} * {name_word}', name_rest))
    if unit_word:
        stems.append((f'{number} {unit_word}', unit_rest))
    if read_token:
        stems.append((f'{number} {read_token}', suffix))
    marks = {}
    for i, (stem, rest) in enumerate(
            sorted(stems, key=lambda st: len(st[0]), reverse=True)):
        mark = f'\x00{i}\x00'
        marks[mark] = f'{stem}{rest}'
        text = text.replace(stem, mark)
    for mark, full in marks.items():
        text = text.replace(mark, full)
    return text


def _entry_why(entry: str, kind: str, file_unit: str, angle_unit: str,
               constants, imported) -> str:
    """Why Enter would refuse ``entry`` as the whole box, else ``''``.

    Same reasons as ``_dead_value`` (#4459). ``MSG_NUMBER`` when the
    stitch is not a quantity (a bare number minus a length).
    """
    result = parse_dimension_value(
        entry, kind=kind, file_unit=file_unit, angle_unit=angle_unit,
        constants=constants, imported=imported)
    if not result.reason:
        return ''
    if result.reason == MSG_NUMBER:
        return MSG_NUMBER
    if result.reason == MSG_LENGTH:
        return 'is not more than 0'
    if result.reason in (MSG_ANGLE, MSG_ANGLE_PARALLEL):
        deg = 0.0
        if result.quantity is not None:
            try:
                deg = float(result.quantity.to('degree').magnitude)
            except (AttributeError, TypeError, ValueError):
                deg = 0.0
        return f'is {deg:g}\u00b0, not between 0\u00b0 and 180\u00b0'
    got = _dimension_of(result.quantity) if result.quantity is not None else None
    if got is not None and got != kind:
        return 'is a length' if got == 'length' else 'is an angle'
    if result.reason.endswith('is an angle'):
        return 'is an angle'
    if result.reason.endswith('is a length'):
        return 'is a length'
    return result.reason


def _offer_whys(parts, echo, name: str, shown: str, canon: str, kind: str,
                file_values, file_unit: str, angle_unit: str, constants,
                imported, suffix='', typed=''):
    """``(number, why, unit_why)`` for a clash / fold Type line.

    A term in a sum is offered as the whole stitched box and judged on
    that result, including text after the clash word (#4472 HIGH-2).
    Later ``N`` plus the clash word (or its ASCII-case fold, or another
    file-name word that clashes with the same unit) in that rest is
    rewritten in each offer's form so ``_entry_why`` does not nest
    (#4472 r4 / r5). A leftover nested clash sentence — including fold
    copy (``, a name in this file``) — is dropped, not a term-only Type
    line. A stitch that is not a quantity falls back to the term-as-box
    offers when those commit and there is no rest (#4465 ``5 - 2 m``);
    a rest makes that fallback ``MSG_NUMBER`` (``5 - 2 m + 1``).
    """
    signed = _signed_number(parts)
    in_sum = _in_sum(parts)
    if not in_sum and not suffix:
        return (signed,
                _dead_offer(signed, name, kind, file_values),
                _dead_unit(signed, canon, kind))
    stitched = _sum_number(parts, echo) if in_sum else signed
    name_rest, unit_rest = _rest_forms(
        suffix, typed, name, shown, file_names=(file_values or ()))
    why = _entry_why(
        f'{stitched} * {name}{name_rest}', kind, file_unit, angle_unit,
        constants, imported)
    unit_why = _entry_why(
        f'{stitched} {shown}{unit_rest}', kind, file_unit, angle_unit,
        constants, imported)
    if 'is a name in this file' in why \
            or 'is a name in this file' in unit_why \
            or ', a name in this file' in why + unit_why:
        return stitched, MSG_NUMBER, MSG_NUMBER
    if why == MSG_NUMBER and unit_why == MSG_NUMBER:
        term_why = _dead_offer(signed, name, kind, file_values)
        term_unit = _dead_unit(signed, canon, kind)
        if not suffix and not term_why and not term_unit:
            return signed, '', ''
        return stitched, MSG_NUMBER, MSG_NUMBER
    if why == MSG_NUMBER:
        why = 'is not a number or a known name'
    if unit_why == MSG_NUMBER:
        unit_why = 'is not a number or a known name'
    return stitched, why, unit_why


def _both_dead_next(kind: str) -> str:
    """The next step when both clash offers are refused."""
    if kind == 'angle':
        return 'an angle between 0\u00b0 and 180\u00b0'
    return 'a length more than 0'


def _both_dead_detail(number: str, name: str, unit: str, why: str,
                      unit_why: str) -> str:
    """House middle clause for a both-dead clash / fold sentence."""
    left = f'{number} * {name}'
    right = f'{number} {unit}'
    if why == unit_why:
        if why in ('is a length', 'is an angle'):
            return f'{left} and {right} are {why.split()[-1]}s'
        if why.startswith('is '):
            return f'{left} and {right} are {why[3:]}'
        return f'{left} and {right} {why}'
    suffix = ', not between 0\u00b0 and 180\u00b0'
    if why.endswith(suffix) and unit_why.endswith(suffix):
        return f'{left} {why[:-len(suffix)]}, and {right} {unit_why}'
    return f'{left} {why}, and {right} {unit_why}'


def _dead_value(number: str, value, kind: str) -> str:
    """Why ``{number} * value`` is refused for ``kind``, else ``''``."""
    try:
        quantity = float(number) * value
    except (TypeError, ValueError):
        return ''
    got = _dimension_of(quantity)
    if got is not None and got != kind:
        return 'is a length' if got == 'length' else 'is an angle'
    if got is None or not _range_reason(quantity, kind):
        return ''
    if kind == 'angle':
        deg = float(quantity.to('degree').magnitude)
        return f'is {deg:g}\u00b0, not between 0\u00b0 and 180\u00b0'
    return 'is not more than 0'


def _twin_key(match, token: str) -> str:
    """The spelling a same-letters name is folded against, else ``''``.

    ASCII unit words fold as typed. #4457 UXC LOW-1: the micro sign and
    Greek mu (``75 µm``) fold as ``um``, so ``UM`` / ``Um`` are named too.
    """
    if match.group('name'):
        return token if token in _UNIT_CANON else ''
    if token in ('\u00b5m', '\u03bcm'):
        return 'um'
    return ''


def _rewrite(raw: str, kind: str, file_unit: str, angle_unit: str,
             imported=(), file_names=frozenset(), info=None,
             file_values=None, constants=()):
    """``(written, saw_unit, saw_name, names)`` or ``(None, ...)``.

    ``info`` (a dict) gets ``clash`` when a unit word after a number is
    also a module name (typed as is, or as the unit name Enter would
    write), and ``note`` when ASCII case-fold read it (``75 MM``).
    """
    if info is None:
        info = {}
    parts = []
    echo = []
    saw_unit = False
    saw_name = False
    names = []
    index = 0
    for match in _TOKEN.finditer(raw):
        if match.start() != index:
            return None, False, False, ()
        index = match.end()
        if match.group(0).isspace():
            continue
        if match.group('num'):
            parts.append(('num', match.group('num')))
            echo.append(match.group('num'))
        elif match.group('op'):
            parts.append(('op', match.group('op')))
            echo.append(match.group('op'))
        elif match.group('sym') or (
                match.group('name') and (
                    _canon_for(match.group('name'),
                               fold=_after_number(parts)) is not None
                    or match.group('sym'))):
            token = match.group('sym') or match.group('name')
            canon = _canon_for(token, fold=_after_number(parts))
            if canon is None and match.group('name'):
                parts.append(('name', match.group('name')))
                echo.append(match.group('name'))
                saw_name = True
                names.append(match.group('name'))
                continue
            if canon is None:
                return None, False, False, ()
            unit_name = _written_unit(canon, imported)
            number = _signed_number(parts)
            suffix = _rest_of_box(raw, match.end())
            if number and unit_name in file_names:
                info['clash'] = MSG_UNIT_SHADOWED.format(
                    name=unit_name, number=number, token=_token_echo(token))
                return None, False, False, ()
            if number and match.group('name') and token in file_names:
                shown = _SHOWN_UNIT.get(canon, canon)
                if shown == token or shown in file_names:
                    # ``m`` / ``rad`` are the clashing name: offer the
                    # long unit name, which the shadow check above cleared.
                    shown = unit_name
                echo_name = _token_echo(token)
                number, why, unit_why = _offer_whys(
                    parts, echo, token, shown, canon, kind, file_values,
                    file_unit, angle_unit, constants, imported,
                    suffix, token)
                if why == MSG_NUMBER and unit_why == MSG_NUMBER:
                    info['clash'] = MSG_NUMBER
                    return None, False, False, ()
                if why or unit_why:
                    message = (MSG_NAME_CLASH_BOTH_DEAD if why and unit_why
                               else MSG_NAME_CLASH_DEAD if why
                               else MSG_NAME_CLASH_UNIT_DEAD)
                    info['clash'] = _with_offer_suffix(
                        message.format(
                            token=echo_name, number=number, unit=shown,
                            why=why, unit_why=unit_why,
                            detail=_both_dead_detail(
                                number, echo_name, shown, why, unit_why),
                            next=_both_dead_next(kind)),
                        suffix, number, echo_name, shown,
                        typed=_token_echo(token), file_names=file_names)
                    return None, False, False, ()
                info['clash'] = _with_offer_suffix(
                    MSG_NAME_CLASH.format(
                        token=echo_name, number=number, unit=shown),
                    suffix, number, echo_name, shown,
                    typed=_token_echo(token), file_names=file_names)
                return None, False, False, ()
            folded = _fold_name(token, file_names) if (
                number and match.group('name')
                and token not in _UNIT_CANON) else ''
            if folded:
                # #4447 UXC LOW: the name check was case-sensitive, so
                # ``75 M`` beside ``m = 11 * mm`` folded to metre and left
                # ``m`` unread. A same-letters name refuses, both paths named.
                shown = _SHOWN_UNIT.get(canon, canon)
                if shown == folded or shown in file_names:
                    # #4459 MED FU: ``0.5 Rad`` beside ``RAD`` and ``rad``
                    # offered ``0.5 rad``, itself a name; offer ``radian``.
                    shown = unit_name
                echo_name = _token_echo(folded)
                number, why, unit_why = _offer_whys(
                    parts, echo, folded, shown, canon, kind, file_values,
                    file_unit, angle_unit, constants, imported,
                    suffix, token)
                if why == MSG_NUMBER and unit_why == MSG_NUMBER:
                    info['clash'] = MSG_NUMBER
                    return None, False, False, ()
                if why or unit_why:
                    message = (MSG_NAME_CLASH_FOLD_BOTH_DEAD
                               if why and unit_why
                               else MSG_NAME_CLASH_FOLD_DEAD if why
                               else MSG_NAME_CLASH_FOLD_UNIT_DEAD)
                    info['clash'] = _with_offer_suffix(
                        message.format(
                            typed=_token_echo(token), name=echo_name,
                            number=number, unit=shown, why=why,
                            unit_why=unit_why,
                            detail=_both_dead_detail(
                                number, echo_name, shown, why, unit_why),
                            next=_both_dead_next(kind)),
                        suffix, number, echo_name, shown,
                        typed=_token_echo(token), file_names=file_names)
                    return None, False, False, ()
                info['clash'] = _with_offer_suffix(
                    MSG_NAME_CLASH_FOLD.format(
                        typed=_token_echo(token), name=echo_name,
                        number=number, unit=shown),
                    suffix, number, echo_name, shown,
                    typed=_token_echo(token), file_names=file_names)
                return None, False, False, ()
            key = _twin_key(match, token) if number else ''
            twin = _fold_name(key, file_names) if key else ''
            if twin and not info.get('note'):
                if _in_sum(parts) or suffix:
                    if _in_sum(parts):
                        number = _sum_number(parts, echo)
                    dead = _entry_why(
                        f'{number} * {twin}{suffix}', kind, file_unit,
                        angle_unit, constants, imported)
                else:
                    dead = _dead_offer(number, twin, kind, file_values)
                message = (MSG_UNIT_NOT_NAME_DEAD if dead
                           else MSG_UNIT_NOT_NAME)
                info['note'] = _with_offer_suffix(
                    message.format(
                        number=number, token=_token_echo(token),
                        name=_token_echo(twin)),
                    suffix, number, _token_echo(twin), '',
                    _token_echo(token), file_names=file_names)
            if (match.group('name') and token not in _UNIT_CANON
                    and not info.get('note')):
                info['note'] = MSG_FOLD_NOTE.format(
                    token=_token_echo(token), unit=token.lower())
            parts.append(('unit', unit_name))
            echo.append(token)
            saw_unit = True
        elif match.group('name'):
            parts.append(('name', match.group('name')))
            echo.append(match.group('name'))
            saw_name = True
            names.append(match.group('name'))
        else:
            return None, False, False, ()
    if index != len(raw):
        return None, False, False, ()
    if not parts:
        return None, False, False, ()
    body = _join_terms(parts)
    if body is None:
        return None, False, False, ()
    if not saw_unit and not saw_name:
        unit = angle_unit if kind == 'angle' else file_unit
        if any(kind == 'op' for kind, _text in parts):
            body = f'({body}) * {unit}'
        else:
            body = f'{body} * {unit}'
    return body, saw_unit, saw_name, tuple(names)


def _join_terms(parts) -> Optional[str]:
    out = []
    for kind, text in parts:
        if kind == 'unit':
            if not out:
                return None
            out.append('*')
            out.append(text)
            continue
        if kind == 'op':
            out.append(text)
            continue
        if out and out[-1] not in ('+', '-', '*', '/'):
            return None
        out.append(text)
    if not out or out[-1] in ('+', '-', '*', '/'):
        return None
    return ' '.join(out)


def _mismatch(names, known, kind, quantity) -> str:
    got = _dimension_of(quantity)
    if got == kind:
        return ''
    for name in names:
        item = known.get(name)
        if item is None:
            return MSG_NUMBER
        if item.dimension != kind:
            word = 'a length' if item.dimension == 'length' else 'an angle'
            other = 'an angle' if kind == 'angle' else 'a length'
            return f'`{name}` is {word}; this is {other}'
    if got is None:
        return MSG_NUMBER
    return MSG_NUMBER


def _range_reason(quantity, kind) -> str:
    if kind == 'length':
        try:
            mm = float(quantity.to('mm').magnitude)
        except (AttributeError, TypeError, ValueError):
            return MSG_NUMBER
        if not math.isfinite(mm) or mm <= 0.0:
            return MSG_LENGTH
        return ''
    try:
        deg = float(quantity.to('degree').magnitude)
    except (AttributeError, TypeError, ValueError):
        return MSG_NUMBER
    if not math.isfinite(deg):
        return MSG_ANGLE
    if abs(deg) <= 1e-9 or abs(abs(deg) - 180.0) <= 1e-6:
        return MSG_ANGLE_PARALLEL
    if deg <= 0.0 or deg >= 180.0:
        return MSG_ANGLE
    return ''


def _dimension_of(value) -> Optional[str]:
    dim = getattr(value, 'dimensionality', None)
    if dim is None:
        return None
    env = _unit_env()
    if dim == env['mm'].dimensionality:
        return 'length'
    if dim == env['degree'].dimensionality:
        return 'angle'
    return None


def _written_unit(canon: str, imported) -> str:
    """The unit spelling the file already imports, else the canonical name."""
    have = set(imported or ())
    if canon in have:
        return canon
    for alias, target in (('m', 'meter'), ('in', 'inch'),
                          ('deg', 'degree'), ('rad', 'radian')):
        if target == canon and alias in have:
            return alias
    return canon


def units_to_import(expr: str, imported) -> tuple:
    """Canonical unit names ``expr`` uses that the file does not import."""
    have = set(imported or ())
    missing = []
    for name in re.findall(r'[A-Za-z_][A-Za-z0-9_]*', expr or ''):
        canon = _UNIT_CANON.get(name)
        if canon is None:
            continue
        if name in have or canon in have:
            continue
        if any(_UNIT_CANON.get(item) == canon for item in have):
            continue
        if canon not in missing:
            missing.append(canon)
    return tuple(missing)


def _bind_import_aliases(tree, env: dict) -> None:
    """``from kenforma.units import meter as m`` binds ``m`` in ``env``."""
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom) or node.module != 'kenforma.units':
            continue
        if node.level:
            continue
        for alias in node.names:
            src = alias.name
            bound = alias.asname or alias.name
            if src in env:
                env[bound] = env[src]


def _unit_env() -> dict:
    from kenforma.units import cm, degree, ft, inch, meter, mm, radian, um
    return {
        'mm': mm, 'cm': cm, 'meter': meter, 'inch': inch, 'ft': ft, 'um': um,
        'degree': degree, 'radian': radian,
        # File aliases. ``_file_units`` can name these; the box evaluates them.
        'm': meter, 'in': inch, 'deg': degree, 'rad': radian,
    }


def _eval_node(node, env):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
            and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.Name):
        if node.id not in env:
            raise KeyError(node.id)
        return env[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_eval_node(node.operand, env)
    if isinstance(node, ast.BinOp):
        left = _eval_node(node.left, env)
        right = _eval_node(node.right, env)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
    raise ValueError(MSG_NUMBER)



__all__ = [
    'MSG_ANGLE', 'MSG_ANGLE_PARALLEL', 'MSG_LENGTH', 'MSG_NUMBER', 'MSG_UNIT',
    'ModuleConstant', 'ParsedValue', 'module_constants',
    'parse_dimension_value', 'units_to_import',
]
