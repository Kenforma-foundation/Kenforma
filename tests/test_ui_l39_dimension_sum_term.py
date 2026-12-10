"""#4465 UXC NIT-3 / #4472: a signed term after a binary + / - is not the entry.

``5 mm -- 2 m`` reads ``5 mm - (-2 m)``, 2005 mm, which Enter accepts once
the clash is resolved. The clash note offers the whole stitched box and
judges each path on that result, the same way #4459 / #4465 judge a
term-as-box offer. Text after the clash word stays on the offer
(``5 mm -- 2 m + 1 mm`` → ``5 mm - -2 * m + 1 mm`` / ``5 mm - -2 meter
+ 1 mm``). A second name/unit clash in that rest is rewritten in each
offer's form (``5 mm -- 2 m + 1 m`` → ``5 mm - -2 * m + 1 * m`` /
``5 mm - -2 meter + 1 meter``). A later case-folded clash (``+ 1 M``
for ``m``) is rewritten the same way; a later word that is itself a
file name (``m`` and ``M`` both names) keeps that name on the name
offer. A leading sign (``-2 m``) and a sign after ``*`` / ``/``
(``2 * -5 m``) are judged as before. No Qt.
"""

from __future__ import annotations

import inspect

import pytest

from kenforma.ui.sketch_dimension_value import (
    MSG_NUMBER, MSG_UNIT_NOT_NAME, _offer_whys, module_constants,
    parse_dimension_value)

SOURCE = (
    'from kenforma.units import mm, degree\n'
    'm = 5 * mm\n'
    'deg = 10 * degree\n'
)
CONSTANTS = module_constants(SOURCE)
TWIN_CONSTANTS = module_constants(
    'from kenforma.units import mm\n'
    'M = 5 * mm\n'
)
TWO_NAMES = module_constants(
    'from kenforma.units import mm, degree\n'
    'm = 5 * mm\n'
    'M = 3 * mm\n'
)


def _parse(text, kind, constants=CONSTANTS):
    return parse_dimension_value(
        text, kind=kind, file_unit='mm', angle_unit='degree',
        constants=constants, imported=('mm', 'degree'))


def _type_offers(reason: str):
    """Formulae after ``Type `` that Enter should accept (not a next-step)."""
    if 'Type ' not in reason:
        return
    offer = reason.split('Type ', 1)[1]
    for piece in offer.replace(', or ', ';').split(';'):
        piece = piece.split(' for the ')[0].strip().rstrip('.')
        if not piece or ' is ' in piece:
            continue
        if piece[:1] not in '0123456789.' and not (
                piece.startswith('-') and piece[1:2].isdigit()):
            continue
        yield piece


LIVE = [
    # (typed, kind, note, [(exact Type string, value in mm or degrees)])
    ('5 mm -- 2 m', 'length',
     '`m` is a name in this file. Type 5 mm - -2 * m for the name, or '
     '5 mm - -2 meter for the unit.',
     [('5 mm - -2 * m', 15.0), ('5 mm - -2 meter', 2005.0)]),
    ('5 mm - -2 m', 'length',
     '`m` is a name in this file. Type 5 mm - -2 * m for the name, or '
     '5 mm - -2 meter for the unit.',
     [('5 mm - -2 * m', 15.0), ('5 mm - -2 meter', 2005.0)]),
    ('10 \u00b0 -- 5 deg', 'angle',
     '`deg` is a name in this file. Type 10 \u00b0 - -5 * deg for the '
     'name, or 10 \u00b0 - -5 \u00b0 for the unit.',
     [('10 \u00b0 - -5 * deg', 60.0),
      ('10 \u00b0 - -5 \u00b0', 15.0)]),
    # HIGH-2: terms after the clash stay on the Type line.
    ('5 mm -- 2 m + 1 mm', 'length',
     '`m` is a name in this file. Type 5 mm - -2 * m + 1 mm for the '
     'name, or 5 mm - -2 meter + 1 mm for the unit.',
     [('5 mm - -2 * m + 1 mm', 16.0),
      ('5 mm - -2 meter + 1 mm', 2006.0)]),
    ('10 \u00b0 -- 5 deg + 1 \u00b0', 'angle',
     '`deg` is a name in this file. Type 10 \u00b0 - -5 * deg + 1 \u00b0 '
     'for the name, or 10 \u00b0 - -5 \u00b0 + 1 \u00b0 for the unit.',
     [('10 \u00b0 - -5 * deg + 1 \u00b0', 61.0),
      ('10 \u00b0 - -5 \u00b0 + 1 \u00b0', 16.0)]),
]


@pytest.mark.parametrize('typed, kind, note, offers', LIVE,
                         ids=[c[0] for c in LIVE])
def test_a_term_in_a_sum_offers_the_whole_stitched_box(typed, kind, note,
                                                       offers):
    result = _parse(typed, kind)
    assert result.reason == note
    assert list(_type_offers(note)) == [entry for entry, _value in offers]
    for entry, value in offers:
        again = _parse(entry, kind)
        assert again.written and not again.reason, (entry, again.reason)
        unit = 'mm' if kind == 'length' else 'degree'
        assert again.quantity.to(unit).magnitude == pytest.approx(value)


@pytest.mark.parametrize('typed', ['5 -- 2 m', '5 - -2 m', '5 + -2 m',
                                   '10 --2 m'])
def test_a_bare_sum_stitch_is_not_a_number(typed):
    # UXC NIT-3's input: the stitch ``5 - -2 meter`` is MSG_NUMBER (a bare
    # number minus a length). Do not offer the term as the box, and do
    # not say the term is not more than 0.
    reason = _parse(typed, 'length').reason
    assert 'not more than 0' not in reason
    assert reason == MSG_NUMBER
    assert list(_type_offers(reason)) == []


def test_a_bare_positive_term_keeps_the_4465_offers():
    # e1c2a4c3 pinned MSG_NUMBER here; the stitch ``5 - 2 * m`` is mixed
    # dimension. The #4465 CASES pin still expects the term-as-box Type
    # (those paths commit), and that file is outside this write set.
    reason = _parse('5 - 2 m', 'length').reason
    assert reason == (
        '`m` is a name in this file. Type 2 * m for the name, or 2 meter '
        'for the unit.')
    for entry, value in (('2 * m', 10.0), ('2 meter', 2000.0)):
        again = _parse(entry, 'length')
        assert again.written and not again.reason, (entry, again.reason)
        assert again.quantity.to('mm').magnitude == pytest.approx(value)


SECOND_CLASH = [
    # typed, kind, exact Type sentence, [(whole-box offer, mm or degrees)]
    ('5 mm -- 2 m + 1 m', 'length',
     '`m` is a name in this file. Type 5 mm - -2 * m + 1 * m for the '
     'name, or 5 mm - -2 meter + 1 meter for the unit.',
     [('5 mm - -2 * m + 1 * m', 20.0),
      ('5 mm - -2 meter + 1 meter', 3005.0)]),
    ('5 mm -- 2 m + 3 m', 'length',
     '`m` is a name in this file. Type 5 mm - -2 * m + 3 * m for the '
     'name, or 5 mm - -2 meter + 3 meter for the unit.',
     [('5 mm - -2 * m + 3 * m', 30.0),
      ('5 mm - -2 meter + 3 meter', 5005.0)]),
    ('5 mm - 20 m + 30 m', 'length',
     '`m` is a name in this file. Type 5 mm - 20 * m + 30 * m for the '
     'name, or 5 mm - 20 meter + 30 meter for the unit.',
     [('5 mm - 20 * m + 30 * m', 55.0),
      ('5 mm - 20 meter + 30 meter', 10005.0)]),
    ('5 mm -- 2 m + 1 m', 'arc_length',
     '`m` is a name in this file. Type 5 mm - -2 * m + 1 * m for the '
     'name, or 5 mm - -2 meter + 1 meter for the unit.',
     [('5 mm - -2 * m + 1 * m', 20.0),
      ('5 mm - -2 meter + 1 meter', 3005.0)]),
    ('5 mm -- 2 M + 1 M', 'length',
     '`M` reads as `m`, a name in this file. Type 5 mm - -2 * m + 1 * m '
     'for the name, or 5 mm - -2 meter + 1 meter for the unit.',
     [('5 mm - -2 * m + 1 * m', 20.0),
      ('5 mm - -2 meter + 1 meter', 3005.0)]),
    ('10 \u00b0 -- 5 deg + 1 deg', 'angle',
     '`deg` is a name in this file. Type 10 \u00b0 - -5 * deg + 1 * deg '
     'for the name, or 10 \u00b0 - -5 \u00b0 + 1 \u00b0 for the unit.',
     [('10 \u00b0 - -5 * deg + 1 * deg', 70.0),
      ('10 \u00b0 - -5 \u00b0 + 1 \u00b0', 16.0)]),
    # UI r4 HIGH: a later case-folded clash word (``1 M`` for ``m``).
    ('5 mm -- 2 m + 1 M', 'length',
     '`m` is a name in this file. Type 5 mm - -2 * m + 1 * m for the '
     'name, or 5 mm - -2 meter + 1 meter for the unit.',
     [('5 mm - -2 * m + 1 * m', 20.0),
      ('5 mm - -2 meter + 1 meter', 3005.0)]),
    ('5 mm + 2 m + 1 M', 'length',
     '`m` is a name in this file. Type 5 mm + 2 * m + 1 * m for the '
     'name, or 5 mm + 2 meter + 1 meter for the unit.',
     [('5 mm + 2 * m + 1 * m', 20.0),
      ('5 mm + 2 meter + 1 meter', 3005.0)]),
    ('10 \u00b0 -- 5 deg + 1 DEG', 'angle',
     '`deg` is a name in this file. Type 10 \u00b0 - -5 * deg + 1 * deg '
     'for the name, or 10 \u00b0 - -5 \u00b0 + 1 \u00b0 for the unit.',
     [('10 \u00b0 - -5 * deg + 1 * deg', 70.0),
      ('10 \u00b0 - -5 \u00b0 + 1 \u00b0', 16.0)]),
    ('5 mm -- 2 m + 3 M', 'length',
     '`m` is a name in this file. Type 5 mm - -2 * m + 3 * m for the '
     'name, or 5 mm - -2 meter + 3 meter for the unit.',
     [('5 mm - -2 * m + 3 * m', 30.0),
      ('5 mm - -2 meter + 3 meter', 5005.0)]),
    ('10 \u00b0 -- 5 deg + 1 Deg', 'angle',
     '`deg` is a name in this file. Type 10 \u00b0 - -5 * deg + 1 * deg '
     'for the name, or 10 \u00b0 - -5 \u00b0 + 1 \u00b0 for the unit.',
     [('10 \u00b0 - -5 * deg + 1 * deg', 70.0),
      ('10 \u00b0 - -5 \u00b0 + 1 \u00b0', 16.0)]),
    ('5 mm -- 2 m + 1 mm + 1 M', 'length',
     '`m` is a name in this file. Type 5 mm - -2 * m + 1 mm + 1 * m for '
     'the name, or 5 mm - -2 meter + 1 mm + 1 meter for the unit.',
     [('5 mm - -2 * m + 1 mm + 1 * m', 21.0),
      ('5 mm - -2 meter + 1 mm + 1 meter', 3006.0)]),
    # Exact unit spelling that does not clash is left on the rest.
    ('5 mm -- 2 m + 1 MM', 'length',
     '`m` is a name in this file. Type 5 mm - -2 * m + 1 MM for the '
     'name, or 5 mm - -2 meter + 1 MM for the unit.',
     [('5 mm - -2 * m + 1 MM', 16.0),
      ('5 mm - -2 meter + 1 MM', 2006.0)]),
]


@pytest.mark.parametrize(
    'typed, kind, note, offers', SECOND_CLASH,
    ids=[f'{c[1]}:{c[0]}' for c in SECOND_CLASH])
def test_a_second_clash_in_the_rest_is_written_the_same_way(
        typed, kind, note, offers):
    """#4472 r4 / r5 HIGH: a later ``N m`` (or ``N M``) takes the offer's form.

    It must not nest a second clash note, say "more than 0" for a
    positive box, or offer a Type line Enter refuses. Type each offer
    back as the whole box.
    """
    result = _parse(typed, kind)
    assert result.reason == note
    assert list(_type_offers(note)) == [entry for entry, _ in offers]
    assert result.reason.count('a name in this file') == 1
    assert 'not more than 0' not in result.reason
    assert 'more than 0' not in result.reason
    assert 'between 0' not in result.reason
    unit = 'degree' if kind == 'angle' else 'mm'
    for entry, value in offers:
        again = _parse(entry, kind)
        assert again.written and not again.reason, (entry, again.reason)
        assert again.quantity.to(unit).magnitude == pytest.approx(value)


def test_offer_whys_keeps_the_nested_clash_guard():
    """Mutant: turning off the 'is a name in this file' guard in `_offer_whys`.

    Without it, a leftover nested clash sentence from ``_entry_why`` is
    stitched into BOTH_DEAD. The guard must stay as a real ``if``, and
    must also catch fold copy (``, a name in this file``).
    """
    src = inspect.getsource(_offer_whys)
    assert "if 'is a name in this file' in why" in src
    assert 'in unit_why' in src
    assert "', a name in this file'" in src
    guard = src.split("if 'is a name in this file' in why", 1)[1]
    next_if = guard.split('if why == MSG_NUMBER', 1)[0]
    assert 'return signed' not in next_if
    assert 'MSG_NUMBER' in next_if
    assert "', a name in this file'" in next_if


TWO_NAME_CLASH = [
    # UXC r4 HIGH: both ``m`` and ``M`` are names. The later word keeps
    # its own name on the name offer; the unit offer is still meter.
    ('5 mm -- 2 m + 3 M',
     '`m` is a name in this file. Type 5 mm - -2 * m + 3 * M for the '
     'name, or 5 mm - -2 meter + 3 meter for the unit.',
     [('5 mm - -2 * m + 3 * M', 24.0),
      ('5 mm - -2 meter + 3 meter', 5005.0)]),
    ('5 mm -- 2 M + 3 m',
     '`M` is a name in this file. Type 5 mm - -2 * M + 3 * m for the '
     'name, or 5 mm - -2 meter + 3 meter for the unit.',
     [('5 mm - -2 * M + 3 * m', 26.0),
      ('5 mm - -2 meter + 3 meter', 5005.0)]),
]


@pytest.mark.parametrize(
    'typed, note, offers', TWO_NAME_CLASH, ids=[c[0] for c in TWO_NAME_CLASH])
def test_a_later_file_name_clash_keeps_its_own_name(typed, note, offers):
    """#4472 r5 UXC HIGH: ``3 M`` beside ``m`` and ``M`` is ``3 * M``.

    Without the two-name rest rewrite this is MSG_NUMBER with no Type
    line. The all-name reading is 24 mm / 26 mm; the plain writer is
    5005 mm. Type each offer back as the whole box.
    """
    result = _parse(typed, 'length', constants=TWO_NAMES)
    assert result.reason == note
    assert list(_type_offers(note)) == [entry for entry, _ in offers]
    assert result.reason.count('a name in this file') == 1
    assert 'not more than 0' not in result.reason
    assert 'more than 0' not in result.reason
    for entry, value in offers:
        again = _parse(entry, 'length', constants=TWO_NAMES)
        assert again.written and not again.reason, (entry, again.reason)
        assert again.quantity.to('mm').magnitude == pytest.approx(value)
    plain = parse_dimension_value(
        typed, kind='length', file_unit='mm', angle_unit='degree',
        constants=(), imported=('mm',))
    assert not plain.reason
    assert plain.quantity.to('mm').magnitude == pytest.approx(5005.0)


def test_a_leftover_fold_copy_does_not_nest():
    """No-space ``1M`` is not a ``N word`` rest form, so ``_entry_why``
    still returns fold copy. The leftover guard must catch
    ``, a name in this file`` and drop to MSG_NUMBER, not nest BOTH_DEAD.
    """
    reason = _parse('5 mm -- 2 m + 1M', 'length').reason
    assert reason == MSG_NUMBER
    assert list(_type_offers(reason)) == []
    assert 'a name in this file' not in reason
    assert 'more than 0' not in reason
    assert 'between 0' not in reason


def test_a_bare_sum_with_a_rest_is_not_a_number():
    # MED-1: ``5 - 2 m + 1`` must not reuse the #4465 term-as-box fallback.
    # Those offers with the rest (``2 * m + 1`` / ``2 meter + 1``) refuse.
    reason = _parse('5 - 2 m + 1', 'length').reason
    assert reason == MSG_NUMBER
    assert list(_type_offers(reason)) == []


def test_a_rest_without_a_sum_stays_on_the_offer():
    """LOW: ``not in_sum and not suffix`` — a rest after a lone term is kept."""
    typed = '2 m + 1 mm'
    note = ('`m` is a name in this file. Type 2 * m + 1 mm for the name, '
            'or 2 meter + 1 mm for the unit.')
    result = _parse(typed, 'length')
    assert result.reason == note
    offers = [('2 * m + 1 mm', 11.0), ('2 meter + 1 mm', 2001.0)]
    assert list(_type_offers(note)) == [entry for entry, _value in offers]
    for entry, value in offers:
        again = _parse(entry, 'length')
        assert again.written and not again.reason, (entry, again.reason)
        assert again.quantity.to('mm').magnitude == pytest.approx(value)


def test_a_twin_rest_without_a_sum_stays_on_the_note():
    """LOW: twin ``or suffix`` — ``2 m + 1 mm`` beside ``M`` keeps the rest."""
    result = _parse('2 m + 1 mm', 'length', constants=TWIN_CONSTANTS)
    note = ('Read 2 m + 1 mm as the unit, not `M`. Type 2 * M + 1 mm '
            'for the name.')
    assert result.reason == ''
    assert result.note == note
    assert list(_type_offers(note)) == ['2 * M + 1 mm']
    again = _parse('2 * M + 1 mm', 'length', constants=TWIN_CONSTANTS)
    assert again.written and not again.reason, again.reason
    assert again.quantity.to('mm').magnitude == pytest.approx(11.0)
    assert result.quantity.to('mm').magnitude == pytest.approx(2001.0)


def test_a_suffix_after_the_clash_stays_on_the_offer():
    """HIGH-2: type back ``5 mm -- 2 m + 1 mm``; the suffix is not dropped."""
    typed = '5 mm -- 2 m + 1 mm'
    result = _parse(typed, 'length')
    assert '+ 1 mm' in result.reason
    offers = [
        ('5 mm - -2 * m + 1 mm', 16.0),
        ('5 mm - -2 meter + 1 mm', 2006.0),
    ]
    assert list(_type_offers(result.reason)) == [entry for entry, _ in offers]
    for entry, value in offers:
        again = _parse(entry, 'length')
        assert again.written and not again.reason, (entry, again.reason)
        assert again.quantity.to('mm').magnitude == pytest.approx(value)
    plain = parse_dimension_value(
        typed, kind='length', file_unit='mm', angle_unit='degree',
        constants=(), imported=('mm',))
    assert not plain.reason
    assert plain.quantity.to('mm').magnitude == pytest.approx(2006.0)


BOTH_DEAD = [
    ('5 mm + -2 m',
     '`m` is a name in this file. 5 mm + -2 * m and 5 mm + -2 meter are '
     'not more than 0. Type a length more than 0.',
     ('5 mm + -2 * m', '5 mm + -2 meter')),
    ('5 mm - 2 m',
     '`m` is a name in this file. 5 mm - 2 * m and 5 mm - 2 meter are '
     'not more than 0. Type a length more than 0.',
     ('5 mm - 2 * m', '5 mm - 2 meter')),
    ('5 mm --- 2 m',
     '`m` is a name in this file. 5 mm - 2 * m and 5 mm - 2 meter are '
     'not more than 0. Type a length more than 0.',
     ('5 mm - 2 * m', '5 mm - 2 meter')),
]


@pytest.mark.parametrize('typed, note, dead', BOTH_DEAD,
                         ids=[c[0] for c in BOTH_DEAD])
def test_a_sum_out_of_range_uses_both_dead_wording(typed, note, dead):
    reason = _parse(typed, 'length').reason
    assert reason == note
    assert list(_type_offers(reason)) == []
    for entry in dead:
        again = _parse(entry, 'length')
        assert again.reason == 'A length must be more than 0', (entry, again.reason)


@pytest.mark.parametrize('typed, number', [('-2 m', '-2'),
                                           ('2 * -5 m', '-5'),
                                           ('2 / -5 m', '-5')])
def test_a_leading_or_multiplied_sign_is_still_judged(typed, number):
    reason = _parse(typed, 'length').reason
    assert reason == (f'`m` is a name in this file. {number} * m and '
                      f'{number} meter are not more than 0. Type a length '
                      'more than 0.')


def test_without_a_clash_the_sum_commits():
    result = parse_dimension_value(
        '5 mm -- 2 m', kind='length', file_unit='mm', angle_unit='degree',
        constants=(), imported=('mm',))
    assert result.written == '5 * mm - - 2 * meter'
    assert not result.reason
    assert result.quantity.to('mm').magnitude == pytest.approx(2005.0)


def test_a_sum_fold_gets_the_plain_note():
    """Fold-site ``_in_sum`` guard: ``5 mm -- 2 M`` beside ``m`` is live."""
    note = ('`M` reads as `m`, a name in this file. Type 5 mm - -2 * m '
            'for the name, or 5 mm - -2 meter for the unit.')
    result = _parse('5 mm -- 2 M', 'length')
    assert result.reason == note
    offers = [('5 mm - -2 * m', 15.0), ('5 mm - -2 meter', 2005.0)]
    assert list(_type_offers(note)) == [entry for entry, _value in offers]
    for entry, value in offers:
        again = _parse(entry, 'length')
        assert again.written and not again.reason, (entry, again.reason)
        assert again.quantity.to('mm').magnitude == pytest.approx(value)


def test_a_sum_twin_gets_the_plain_note():
    """Unit-not-name ``_in_sum`` guard: ``5 mm -- 2 m`` beside ``M`` is live."""
    result = _parse('5 mm -- 2 m', 'length', constants=TWIN_CONSTANTS)
    note = ('Read 5 mm - -2 m as the unit, not `M`. Type 5 mm - -2 * M '
            'for the name.')
    assert result.reason == ''
    assert result.note == note
    assert result.note == MSG_UNIT_NOT_NAME.format(
        number='5 mm - -2', token='m', name='M')
    assert list(_type_offers(note)) == ['5 mm - -2 * M']
    again = _parse('5 mm - -2 * M', 'length', constants=TWIN_CONSTANTS)
    assert again.written and not again.reason, again.reason
    assert again.quantity.to('mm').magnitude == pytest.approx(15.0)
    assert result.quantity.to('mm').magnitude == pytest.approx(2005.0)
