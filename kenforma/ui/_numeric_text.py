"""
kenforma.ui._numeric_text
=========================
Private numeric-field normaliser for Qt-free product parsers.

No Qt. No public API. Full-width digits/sign/point, Arabic-Indic
decimal digits, Unicode minus, the Arabic decimal separator, and
NBSP-class spaces are folded to ASCII before a parser runs.
ASCII LOW LINE (U+005F) next to a digit is mapped to FULLWIDTH LOW
LINE (U+FF3F) so it is unparseable: Python float() accepts '1_0' as
10.0. The mapping is only for parse; '_' in unit names such as
'my_mm' is left alone so refusals echo the typed text. U+FF3F input
is left as is. Superscripts, circled numbers, fractions, and similar
compatibility characters are left unchanged so the parser can refuse
them. Dialogs keep their own refusal copy.
"""

from __future__ import annotations

import math
import re
import unicodedata

GROUPING_COMMA = re.compile(r'^[+-]?\d{1,3}(,\d{3})+$', re.ASCII)
DECIMAL_COMMA = re.compile(r'^[+-]?\d+,\d+$', re.ASCII)
DECIMAL_COMMA_HINT = 'Use a point for decimals: {pointed}, not {text}.'
UNIT_SUFFIX_HINT = (
    'Enter a number ({unit}) without the unit. Type {number}, not {text}.'
)
# UXC copy ruling for another unit (uxc-4349-a49298f9.md:131-139).
OTHER_UNIT_HINT = '{field} is in {unit}. Type {value} for {text}.'
NO_UNIT_HINT = '{field} is in {unit}. Type a number with no unit.'
# UXC r830_ ruling (c): a refused conversion says what the typed value is.
# UXC r839_ ruling (b): the converted value carries the unit symbol
# ('-1 in', '401.07°'), so there is no number agreement to get wrong.
CONVERTED_PREFIX = '{text} is {value}. '
_UNIT_SUFFIX_TOKENS = (
    'inches',
    'inch',
    'degrees',
    'degree',
    'radians',
    'radian',
    'mm',
    'cm',
    'um',
    'µm',
    'ft',
    'deg',
    'rad',
    'in',
    'm',
    '"',
    '°',
)
_UNIT_KIND = {
    'mm': 'mm', 'cm': 'cm', 'm': 'm', 'meter': 'm', 'um': 'um', 'µm': 'um',
    # UXC r839_ follow-up: Greek mu (U+03BC) and 'micron' are micrometres.
    '\u03bcm': 'um', 'micron': 'um', 'microns': 'um',
    # UXC r867_ LOW: the spelled-out SI name, as 'meter' is for m.
    'micrometer': 'um', 'micrometers': 'um',
    # #4369 UXC LOWs: the SI 'metre' spellings and the spelled-out
    # plurals, so '25 millimetres' in a mm field drops the unit and
    # '5 meters' in a mm field gets the converted offer.
    'micrometre': 'um', 'micrometres': 'um',
    'millimeter': 'mm', 'millimeters': 'mm',
    'millimetre': 'mm', 'millimetres': 'mm',
    'meters': 'm', 'metre': 'm', 'metres': 'm',
    # #4373 UI FU / UXC LOW (D2): the words of the cm and ft symbols
    # already recognised, so '10 centimetres' and '3 feet' read as
    # those units instead of getting the no-unit sentence.
    'centimeter': 'cm', 'centimeters': 'cm',
    'centimetre': 'cm', 'centimetres': 'cm',
    'foot': 'ft', 'feet': 'ft',
    'in': 'inch', 'inch': 'inch', 'inches': 'inch', '"': 'inch', 'ft': 'ft',
    'deg': 'degree', 'degree': 'degree', 'degrees': 'degree', '°': 'degree',
    'rad': 'radian', 'radian': 'radian', 'radians': 'radian',
}
# Size of one unit in its dimension's base (mm, degree).
_UNIT_SIZE = {
    'mm': 1.0, 'cm': 10.0, 'm': 1000.0, 'um': 0.001, 'inch': 25.4,
    'ft': 304.8, 'degree': 1.0, 'radian': 180.0 / math.pi,
}
_UNIT_DIMENSION = {
    'mm': 'length', 'cm': 'length', 'm': 'length', 'um': 'length',
    'inch': 'length', 'ft': 'length', 'degree': 'angle', 'radian': 'angle',
}
_UNIT_WORD = {
    'mm': 'mm', 'cm': 'cm', 'm': 'm', 'um': 'µm', 'inch': 'inches',
    'ft': 'feet', 'degree': 'degrees', 'radian': 'radians',
}
# Symbol after a converted number; '°' sits on the number.
_UNIT_SYMBOL = {
    'mm': ' mm', 'cm': ' cm', 'm': ' m', 'um': ' µm', 'inch': ' in',
    'ft': ' ft', 'degree': '°', 'radian': ' rad',
}
_UNIT_DECIMALS = {
    'mm': 3, 'cm': 4, 'm': 6, 'um': 0, 'inch': 4, 'ft': 5, 'degree': 3,
    'radian': 5,
}
_ANY_SUFFIX_RE = re.compile(
    r'^(?P<number>[+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*'
    r'(?P<unit>[^\W\d_]+|"|°)$'
)
_UNIT_SUFFIX_RE = re.compile(
    r'^(?P<number>[+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*'
    r'(?P<unit>'
    + '|'.join(re.escape(token) for token in _UNIT_SUFFIX_TOKENS)
    + r')$',
    re.IGNORECASE,
)

_MINUS_FORMS = {
    '\u2212': '-',  # MINUS SIGN
    '\ufe63': '-',  # SMALL HYPHEN-MINUS
    '\uff0d': '-',  # FULLWIDTH HYPHEN-MINUS
}
_SPACE_FORMS = {
    '\u00a0': ' ',  # NBSP
    '\u2009': ' ',  # THIN SPACE
    '\u202f': ' ',  # NARROW NBSP
}


def normalize_numeric_text(text) -> str:
    """Targeted ASCII fold. Does not run NFKC."""
    if text is None:
        return ''
    chars = []
    for ch in str(text):
        if ch in _MINUS_FORMS:
            chars.append(_MINUS_FORMS[ch])
            continue
        if ch == '\uff0b':  # FULLWIDTH PLUS SIGN
            chars.append('+')
            continue
        if ch == '\uff0e' or ch == '\u066b':
            chars.append('.')
            continue
        if ch in _SPACE_FORMS:
            chars.append(' ')
            continue
        code = ord(ch)
        if 0xFF10 <= code <= 0xFF19:
            chars.append(chr(ord('0') + (code - 0xFF10)))
            continue
        digit = unicodedata.decimal(ch, None)
        if digit is not None and not ch.isascii():
            chars.append(str(digit))
            continue
        chars.append(ch)
    return _map_digit_underscores(''.join(chars).strip())


def _map_digit_underscores(text: str) -> str:
    """Map ASCII '_' next to a digit to U+FF3F. Leave unit-name '_'."""
    chars = list(text)
    out = []
    for i, ch in enumerate(chars):
        if ch == '_':
            prev_digit = i > 0 and chars[i - 1].isdigit()
            next_digit = i + 1 < len(chars) and chars[i + 1].isdigit()
            if prev_digit or next_digit:
                out.append('\uff3f')
                continue
        out.append(ch)
    return ''.join(out)


def decimal_comma_pointed(text) -> str | None:
    """ASCII ``2.5`` when ``text`` is a decimal comma, else ``None``.

    ``1,000`` is a grouping comma and is not rewritten (#3891).
    U+066C (Arabic thousands separator) is not a decimal comma.
    """
    folded = normalize_numeric_text(text)
    if DECIMAL_COMMA.match(folded) and not GROUPING_COMMA.match(folded):
        return folded.replace(',', '.')
    return None


def decimal_comma_hint(text) -> str | None:
    """Exact Cosmetic Thread decimal-comma copy, or ``None``."""
    pointed = decimal_comma_pointed(text)
    if pointed is None:
        return None
    original = ('' if text is None else str(text)).strip()
    return DECIMAL_COMMA_HINT.format(pointed=pointed, text=original)


def unit_suffix_hint(
    text, unit, *, same_unit_only=False, refusal=None,
) -> str | None:
    """Hint when ``text`` is one number plus a unit token, else ``None``.

    Folds through ``normalize_numeric_text``, then matches one plain
    number (ASCII digits, optional sign, optional single point; no
    exponent, no comma, no U+FF3F) plus optional spaces and one known
    unit token. Does not convert. Does not return a value. Rule (a)
    stands: the field still refuses.
    """
    folded = normalize_numeric_text(text)
    if not folded:
        return None
    matched = _UNIT_SUFFIX_RE.match(folded)
    if matched is None:
        matched = _own_unit_alias(folded, unit)
    if matched is None:
        return None
    if same_unit_only:
        typed = _UNIT_KIND.get(matched.group('unit').lower())
        field = _UNIT_KIND.get(str(unit or '').strip().lower())
        if typed is None or typed != field:
            # A different unit: the bare number would be the wrong size.
            return None
    if refusal is not None:
        refused = refusal(float(matched.group('number')))
        if refused:
            return refused
    original = ('' if text is None else str(text)).strip()
    if _UNIT_KIND.get(str(unit or '').strip().lower()) == 'um':
        # #4406 UXC: a micrometre field reads as µm. The word after
        # 'not' is the typed token, as mm/cm/m/inch already behave.
        unit = _ECHO_SYMBOL['um']
    return UNIT_SUFFIX_HINT.format(
        unit=unit,
        number=matched.group('number'),
        text=original,
    )


def _own_unit_alias(folded: str, unit):
    """Match for another spelling of the field's own unit, else ``None``.

    UI r866_ LOW: '5 microns' in a µm field drops the unit like '5 um'.
    Only the field's own unit: a word of another unit is left to
    ``other_unit_hint``, so the bare number is never the wrong size.
    """
    matched = _ANY_SUFFIX_RE.match(folded)
    if matched is None:
        return None
    field = _UNIT_KIND.get(str(unit or '').strip().lower())
    if field is None or _UNIT_KIND.get(matched.group('unit').lower()) != field:
        return None
    return matched


def _converted_words(value: float, kind: str) -> str:
    """Rounded per unit, trailing zeros trimmed; 'about' when inexact."""
    decimals = _UNIT_DECIMALS[kind]
    rounded = round(value, decimals)
    if rounded == 0.0 and value != 0.0:
        # UXC r830_ amendment: one significant figure, never an exponent.
        one = float(f'{value:.1g}')
        places = max(0, -math.floor(math.log10(abs(one))))
        return f'about {one:.{places}f}'
    words = f'{rounded:.{decimals}f}'
    if decimals:
        words = words.rstrip('0').rstrip('.')
    if words in ('-0', ''):
        words = '0'
    if abs(rounded - value) <= 1e-9 * max(1.0, abs(value)):
        return words
    return f'about {words}'


# Symbol a spelled-out length word echoes as in a converted offer or
# refusal prefix (#4373 UXC r876_ D1 LOW): '25 millimetres' reads back
# as '25 mm', as micrometre words already read back as 'µm'.
_ECHO_SYMBOL = {'mm': 'mm', 'cm': 'cm', 'm': 'm', 'um': 'µm', 'ft': 'ft'}


def _typed_echo(text, token: str) -> str:
    """The typed text with a spelled-out length word shown as its symbol.

    UXC r830_ ruling (a), the r839_ Greek-mu follow-up, and UXC r867_:
    ``um``, Greek ``μm``, ``micron(s)`` and ``micrometer(s)`` all echo
    as the canonical ``µm``. #4373 UXC r876_ D1: millimetre, centimetre,
    metre and foot words echo as ``mm``, ``cm``, ``m`` and ``ft`` the
    same way. A typed symbol (``mm``, ``M``, ``ft``), inch and angle
    words echo as typed.
    """
    original = ('' if text is None else str(text)).strip()
    symbol = _ECHO_SYMBOL.get(_UNIT_KIND.get(token.lower()))
    if (symbol is not None
            and (token.lower() not in _ECHO_SYMBOL or symbol == 'µm')
            and original[-len(token):] == token):
        return original[:-len(token)] + symbol
    return original


def other_unit_hint(text, field, unit, *, refusal=None) -> str | None:
    """Copy for one number plus a unit the field is not in, else ``None``.

    ``None`` for the field's own unit (``unit_suffix_hint`` covers it)
    and for text that is not one number plus one word. A known unit of
    the same dimension shows the converted number but never accepts it
    (OK stays off); ``refusal(converted)`` wins when the field would
    refuse that number. Any other unit says to type a bare number.
    """
    folded = normalize_numeric_text(text)
    if not folded:
        return None
    matched = _ANY_SUFFIX_RE.match(folded)
    if matched is None:
        return None
    token = matched.group('unit')
    if token not in ('"', '°') and not token.isalpha():
        return None  # '10²' is not a unit: keep the field's refusal.
    field_kind = _UNIT_KIND.get(str(unit or '').strip().lower())
    if field_kind is None:
        return None
    typed_kind = _UNIT_KIND.get(token.lower())
    if typed_kind == field_kind:
        return None
    word = _UNIT_WORD[field_kind]
    if (typed_kind is None
            or _UNIT_DIMENSION[typed_kind] != _UNIT_DIMENSION[field_kind]):
        return NO_UNIT_HINT.format(field=field, unit=word)
    converted = (float(matched.group('number')) * _UNIT_SIZE[typed_kind]
                 / _UNIT_SIZE[field_kind])
    typed = _typed_echo(text, token)
    words = _converted_words(converted, field_kind)
    if refusal is not None:
        refused = refusal(converted)
        if refused:
            return CONVERTED_PREFIX.format(
                text=typed,
                value=words + _UNIT_SYMBOL[field_kind]) + refused
    return OTHER_UNIT_HINT.format(
        field=field, unit=word, value=words, text=typed,
    )


def decimal_comma_message(text) -> str:
    """Hint, else echo-safe fallback that never contains mapped U+FF3F."""
    hint = decimal_comma_hint(text)
    if hint is not None:
        return hint
    original = '' if text is None else str(text)
    pointed = original.replace(',', '.')
    return DECIMAL_COMMA_HINT.format(pointed=pointed, text=original)
