"""
tests/test_ui_source_rewrite.py
===============================
Private shared quantity + reference emitter. No Qt.

The #3819 Part Properties probes live here as helper-level pins, plus
the pieces #3824 / #3826 / #3823 / #3825 reuse. Other PRs call
:func:`tests.source_rewrite_corpus.source_rewrite_corpus`,
:func:`assert_quantity_emitter`, :func:`assert_conflict_refuses`, and
the ``source_rewrite_cases`` fixture in tests/conftest.py.
"""

from __future__ import annotations

import ast
import math

import pytest

from kenforma.ui.picking import Refusal
from kenforma.ui._source_rewrite import (
    KIND_POINT,
    KIND_SKETCH,
    STYLE_BARE,
    STYLE_QUALIFIED,
    UNCHANGED,
    NamedEntity,
    canonical_unit_kind,
    char_offset,
    collect_named_entities,
    convert_magnitude,
    detect_document_units,
    display_magnitude,
    emit_quantity,
    ensure_unit_import,
    exported_unit_attr,
    first_unit_conflict,
    format_angle_degrees,
    format_edited_quantity,
    format_quantity,
    format_reference,
    insert_after_node,
    insert_before_end,
    insert_before_node,
    is_noop,
    length_unit_refusal,
    magnitude_source_text,
    parse_finite_number,
    parse_quantity_node,
    parse_source,
    python_magnitude_literal,
    require_parses,
    resolve_reference,
    rewrite_result,
    replace_node,
    safe_rewrite,
)
from tests.source_rewrite_corpus import (
    SourceRewriteCase,
    assert_conflict_refuses,
    assert_quantity_emitter,
    source_rewrite_corpus,
)


# ── Corpus other PRs call ─────────────────────────────────────────────────────

def test_quantity_emit_corpus_pins_tiny_inch_and_degree():
    assert_quantity_emitter(lambda source, value, unit: emit_quantity(
        source, value, unit))


def test_conflict_corpus_pins_exact_messages():
    assert_conflict_refuses()


def test_corpus_covers_required_groups(source_rewrite_cases):
    groups = {case.group for case in source_rewrite_cases}
    required = {
        'quantity_emit', 'conflict', 'shadow', 'reference', 'catalog',
        'overflow', 'underflow', 'nonfinite', 'nested_sign', 'unexported',
        'unitless',
        'noop', 'mixed_unit', 'unicode', 'exception', 'display_label',
        'conversion', 'truncation', 'qualified_edit',
    }
    missing = required - groups
    assert not missing, missing
    names = {case.name for case in source_rewrite_cases}
    assert 'tiny_mm_bare' in names
    assert 'thirty_deg_qualified_radian_doc' in names
    assert 'degree_as_a_then_radian_as_a' in names
    assert 'inch_as_mm' in names
    assert 'bogus_as_radian' in names
    assert 'degree_as_rad' in names
    assert 'alias_rebind_simple_namespace' in names
    assert 'alias_attr_u_mm' in names
    assert 'from_other_import_mm' in names
    assert 'dual_alias_u_v' in names
    assert 'sixteen_mm_two_aliases' in names
    assert 'setattr_rebind_u_mm' in names
    assert 'dialog_unchanged_u_mm_to_mm' in names
    assert 'globals_rebind_u' in names
    assert 'nested_class_import' in names
    assert 'nested_function_import' in names
    assert 'dict_update_bypass' in names
    assert 'unrelated_dict_update' in names
    assert 'module_alias_dict_update' in names
    assert 'namespace_container_dict_update' in names
    assert 'indirect_vars_update' in names
    assert 'indirect_dict_update' in names
    assert 'indirect_vars_subscript' in names
    assert 'builtin_alias_setattr' in names
    assert 'builtin_alias_eval' in names
    assert 'vars_u_update' in names
    assert 'dict_update_vars_u' in names
    assert 'match_as_mm' in names
    assert 'neg_two_mm_bare' in names
    assert 'conversion_underflow_mm_to_meter' in names
    assert 'nan_literal' in names
    assert 'rail_fn_not_catalog' in names
    assert 'dead_branch_ghost' in names
    assert 'plain_assign_rail' in names
    assert 'pow_400' in names
    assert 'dead_branch_pow_400' in names
    assert 'underflow_1e_400' in names
    assert 'nested_minus_minus_two' in names
    assert 'quantities_mm_authored' in names


def test_source_rewrite_corpus_is_tuple_of_cases():
    corpus = source_rewrite_corpus()
    assert corpus
    assert all(isinstance(case, SourceRewriteCase) for case in corpus)


# ── #3819 probes ──────────────────────────────────────────────────────────────

_SMALL = 'part.set_prop("Width", 0.00001 * mm)\n'
_PLUS = 'part.set_prop("Width", +2 * mm)\n'
_ALIASED = 'from kenforma.units import inch as mm\npart.set_prop("W", 1.0 * mm)\n'
_REBOUND = 'from kenforma.units import inch, mm\nmm = inch\n'
_NON_ASCII = (
    "from kenforma.units import mm\n"
    "Café.set_prop('Width', 20.0 * mm)\n"
)


def test_untouched_tiny_magnitude_is_byte_identical():
    tree = ast.parse(_SMALL)
    call = tree.body[0].value
    parsed = parse_quantity_node(call.args[1], _SMALL)
    assert parsed['magnitude'] == 0.00001
    assert magnitude_source_text(_SMALL, call.args[1]) == '0.00001'
    fragment = format_quantity(0.00001, 'mm', STYLE_BARE)
    assert fragment == '1e-05 * mm'
    assert '0.0 * mm' not in fragment
    assert is_noop(_SMALL, _SMALL)
    result = rewrite_result(_SMALL, _SMALL, summary='edit Width')
    assert result.unchanged is True
    assert result.summary == UNCHANGED
    assert result.text == _SMALL


def test_authored_plus_two_round_trips_rather_than_refusing():
    tree = ast.parse(_PLUS)
    call = tree.body[0].value
    parsed = parse_quantity_node(call.args[1], _PLUS)
    assert parsed is not None
    assert parsed['magnitude'] == 2.0
    assert magnitude_source_text(_PLUS, call.args[1]) == '+2'
    assert rewrite_result(_PLUS, _PLUS).unchanged is True


def test_leading_zero_emits_valid_python_float():
    assert python_magnitude_literal(1.0, '001') == '1.0'
    fragment = format_quantity(1, 'mm', STYLE_BARE, value_text='001')
    assert fragment == '1.0 * mm'
    ast.parse(f'x = {fragment}')


def test_aliased_unit_import_refused_exact_message():
    got = first_unit_conflict(_ALIASED)
    assert isinstance(got, Refusal)
    assert got == first_unit_conflict(_ALIASED)
    assert str(got) == (
        "Misleading unit alias 'inch' as 'mm' "
        '(line 1: from kenforma.units import inch as mm). '
        'The display label is the canonical unit. Import the unit under '
        'its own name, not as another unit.'
    )


def test_rebound_unit_name_refused_exact_message():
    got = first_unit_conflict(_REBOUND)
    assert isinstance(got, Refusal)
    assert str(got) == (
        "Unit name 'mm' is rebound before the insertion point "
        '(line 2: mm = inch). Leave imported units bound to themselves. '
        'A rebound such as `inch = 3` or `L=2*L` cannot be written.'
    )


def test_match_as_star_and_mapping_rest_are_bindings():
    match_as = (
        'from kenforma.units import mm\n'
        'match x:\n'
        '    case mm:\n'
        '        pass\n'
    )
    match_star = (
        'from kenforma.units import mm\n'
        'match x:\n'
        '    case [*mm]:\n'
        '        pass\n'
    )
    match_mapping = (
        'from kenforma.units import mm\n'
        'match x:\n'
        '    case {**mm}:\n'
        '        pass\n'
    )
    expected = {
        match_as: (
            "Unit name 'mm' is rebound before the insertion point "
            '(line 3: case mm:). Leave imported units bound to '
            'themselves. A rebound such as `inch = 3` or `L=2*L` '
            'cannot be written.'
        ),
        match_star: (
            "Unit name 'mm' is rebound before the insertion point "
            '(line 3: case [*mm]:). Leave imported units bound to '
            'themselves. A rebound such as `inch = 3` or `L=2*L` '
            'cannot be written.'
        ),
        match_mapping: (
            "Unit name 'mm' is rebound before the insertion point "
            '(line 3: case {**mm}:). Leave imported units bound to '
            'themselves. A rebound such as `inch = 3` or `L=2*L` '
            'cannot be written.'
        ),
    }
    for source, message in expected.items():
        got = first_unit_conflict(source)
        assert isinstance(got, Refusal), source
        assert str(got) == message


def test_utf8_byte_offset_covers_comment_and_string_before_call():
    source = "Café.loft(s1, s2)  # café guides='old'\n"
    tree = ast.parse(source)
    call = tree.body[0].value
    start = char_offset(source, call.lineno, call.col_offset)
    assert source[start:start + 4] == 'Café'
    end = char_offset(source, call.end_lineno, call.end_col_offset)
    assert source[end:] == "  # café guides='old'\n"
    rewritten = insert_before_end(source, call, ", guides='C1'")
    assert rewritten == "Café.loft(s1, s2, guides='C1')  # café guides='old'\n"
    assert "guides='old', guides" not in rewritten
    after = insert_after_node(source, call, "\nkeep")
    assert after == "Café.loft(s1, s2)\nkeep  # café guides='old'\n"
    before = insert_before_node(source, call, "pre\n")
    assert before == "pre\nCafé.loft(s1, s2)  # café guides='old'\n"
    assert "  # café guides='old'\n" in after
    assert "  # café guides='old'\n" in before


def test_non_ascii_replace_node_exact_text():
    tree = ast.parse(_NON_ASCII)
    call = tree.body[1].value
    qty = call.args[1]
    got = replace_node(_NON_ASCII, qty, '35.0 * mm')
    assert got == (
        "from kenforma.units import mm\n"
        "Café.set_prop('Width', 35.0 * mm)\n"
    )


def test_whole_candidate_must_parse_before_write():
    got = require_parses('part.set_prop("W", 001 * mm)\n')
    assert isinstance(got, Refusal)
    assert got.message == 'Will not write source that does not parse.'


def test_shadowed_unit_in_local_scope_has_exact_message():
    source = (
        'from kenforma.units import mm\n'
        'def helper(mm):\n'
        '    return mm\n'
    )
    got = first_unit_conflict(source)
    assert isinstance(got, Refusal)
    assert str(got) == (
        "Unit name 'mm' is shadowed in a local scope "
        '(line 2: def helper(mm):). '
        'A local binding of a unit name is a conservative refusal. '
        'Rename the local, or import the unit under its own name.'
    )


# ── Detect / format ───────────────────────────────────────────────────────────

def test_detect_bare_and_qualified_import_styles():
    bare = detect_document_units(
        'from kenforma.units import mm, radian\n')
    assert bare.style == STYLE_BARE
    assert bare.length_kind == 'mm'
    assert bare.length_label == 'mm'
    assert bare.length_spelling == 'mm'
    assert bare.angle_kind == 'radian'
    assert bare.angle_label == 'radian'
    qualified = detect_document_units(
        'import kenforma.units as u\n'
        'x = 1 * u.inch\n')
    assert qualified.style == STYLE_QUALIFIED
    assert qualified.units_alias == 'u'
    assert qualified.length_kind == 'inch'
    assert qualified.length_label == 'inch'
    assert qualified.length_spelling == 'u.inch'


def test_display_label_is_canonical_not_local_spelling():
    source = 'from kenforma.units import inch as L, radian as a\n'
    detected = detect_document_units(source)
    assert first_unit_conflict(source) is None
    assert detected.length_conflict is None
    assert detected.length_label == 'inch'
    assert detected.length_spelling == 'L'
    assert detected.angle_label == 'radian'
    assert detected.angle_spelling == 'a'


def test_format_quantity_never_rounds_tiny_to_zero():
    assert format_quantity(0.00001, 'mm', STYLE_BARE) == '1e-05 * mm'
    assert format_quantity(0.00001, 'mm', STYLE_QUALIFIED) == '1e-05 * u.mm'
    assert format_quantity(0.5, 'inch', STYLE_BARE) == '0.5 * inch'
    assert format_quantity(0.5, 'inch', STYLE_QUALIFIED) == '0.5 * u.inch'


def test_in_token_emits_exported_inch_not_in():
    assert exported_unit_attr('in') is None
    assert exported_unit_attr('m') is None
    assert exported_unit_attr('meter') == 'meter'
    assert exported_unit_attr('u.m') is None
    assert exported_unit_attr('u.meter') == 'meter'
    assert canonical_unit_kind('in') == 'inch'
    assert canonical_unit_kind('m') == 'meter'
    refused = format_quantity(1, 'm', STYLE_QUALIFIED)
    assert isinstance(refused, Refusal)
    assert str(refused) == (
        "kenforma.units does not export 'm'. "
        'Use a name kenforma.units actually exports '
        '(meter, not m; inch; mm; degree; radian).'
    )


def test_mixed_unit_edit_emits_new_unit_not_old():
    fragment = format_edited_quantity(
        10, 'mm', STYLE_BARE, old_unit='inch')
    assert fragment == '10.0 * mm'
    assert 'inch' not in fragment


def test_radian_as_a_converts_thirty_degrees():
    fragment = format_angle_degrees(
        30, kind='radian', spelling='a', style=STYLE_BARE)
    assert fragment == f'{repr(math.radians(30))} * a'


def test_degree_as_rad_is_misleading_and_refused():
    source = 'from kenforma.units import degree as rad\n'
    got = first_unit_conflict(source)
    assert isinstance(got, Refusal)
    assert str(got) == (
        "Misleading unit alias 'degree' as 'rad' "
        '(line 1: from kenforma.units import degree as rad). '
        'The display label is the canonical unit. Import the unit under '
        'its own name, not as another unit.'
    )
    kept = format_angle_degrees(
        30, kind='degree', spelling='rad', style=STYLE_BARE)
    assert isinstance(kept, Refusal)
    assert str(kept) == (
        "Misleading unit alias 'degree' as 'rad' "
        '(line 1: degree as rad). '
        'The display label is the canonical unit. Import the unit under '
        'its own name, not as another unit.'
    )


def test_degree_import_added_to_radian_only_document():
    source = 'from kenforma.units import radian\n'
    got = emit_quantity(source, 30, 'degree')
    assert not isinstance(got, Refusal), got
    text, fragment = got
    assert fragment == '30.0 * degree'
    assert 'degree' in text
    ast.parse(text)


def test_ensure_unit_import_qualified_uses_existing_alias():
    source = 'import kenforma.units as u\n'
    got = ensure_unit_import(source, 'degree')
    assert got == (source, 'u.degree')


_STAR_PLAIN = 'from kenforma.units import *\n'
_STAR_REFUSAL_MSG = (
    'Star-import of kenforma.units is refused '
    '(line 1: from kenforma.units import *).'
)
_STAR_REFUSAL_FIX = 'Import each unit under its own name.'


def test_star_import_refused_by_emit_quantity_like_offset_face():
    original = _STAR_PLAIN
    got = emit_quantity(original, 10.0, 'mm')
    assert isinstance(got, Refusal)
    assert got.message == _STAR_REFUSAL_MSG
    assert got.fix == _STAR_REFUSAL_FIX
    assert original == _STAR_PLAIN
    bound = ensure_unit_import(original, 'mm')
    assert isinstance(bound, Refusal)
    assert bound.message == _STAR_REFUSAL_MSG
    assert bound.fix == _STAR_REFUSAL_FIX
    assert original == _STAR_PLAIN


def _assert_fragment_is_16_mm(text, fragment):
    from kenforma.units import mm

    ns = {}
    exec(text, ns)
    qty = eval(fragment, ns)
    assert qty == 16 * mm


def test_qualified_occupied_default_alias_picks_fresh_and_round_trips():
    got = emit_quantity('u = 3\n', 16, 'mm', style='qualified')
    assert not isinstance(got, Refusal), got
    text, fragment = got
    assert fragment == '16.0 * _ku.mm'
    assert 'import kenforma.units as _ku' in text
    assert 'import kenforma.units as u\n' not in text
    assert text.endswith('u = 3\n') or 'u = 3\n' in text
    ast.parse(text)
    _assert_fragment_is_16_mm(text, fragment)


def test_qualified_alias_bound_after_insertion_point_picks_fresh():
    source = (
        'from kenforma.part import Part\n'
        'u = 3\n'
    )
    got = emit_quantity(source, 16, 'mm', style='qualified')
    assert not isinstance(got, Refusal), got
    text, fragment = got
    assert fragment == '16.0 * _ku.mm'
    assert text.index('import kenforma.units as _ku') < text.index('u = 3')
    assert '16.0 * u.mm' not in fragment
    _assert_fragment_is_16_mm(text, fragment)


def test_qualified_namespace_inch_semantics_does_not_change_units():
    source = (
        'from types import SimpleNamespace\n'
        'from kenforma.units import inch\n'
        'u = SimpleNamespace(mm=inch)\n'
    )
    got = emit_quantity(source, 16, 'mm', style='qualified')
    assert not isinstance(got, Refusal), got
    text, fragment = got
    assert fragment == '16.0 * _ku.mm'
    assert '16.0 * u.mm' not in fragment
    _assert_fragment_is_16_mm(text, fragment)


def test_qualified_explicit_occupied_alias_picks_fresh():
    source = 'v = 3\n'
    got = emit_quantity(source, 16, 'mm', style='qualified', alias='v')
    assert not isinstance(got, Refusal), got
    text, fragment = got
    assert fragment == '16.0 * u.mm'
    assert 'import kenforma.units as u\n' in text
    assert 'import kenforma.units as v' not in text
    _assert_fragment_is_16_mm(text, fragment)


def test_qualified_u_and_ku_occupied_uses_ku2():
    source = 'u = 1\n_ku = 2\n'
    got = emit_quantity(source, 16, 'mm', style='qualified')
    assert not isinstance(got, Refusal), got
    text, fragment = got
    assert fragment == '16.0 * _ku2.mm'
    assert 'import kenforma.units as _ku2' in text
    _assert_fragment_is_16_mm(text, fragment)


def test_qualified_whole_module_bindings_of_u_pick_fresh():
    cases = (
        'def helper(u):\n    return u\n',
        'class u:\n    pass\n',
        'for u in (1,):\n    pass\n',
        'with x as u:\n    pass\n',
        'try:\n    pass\nexcept Exception as u:\n    pass\n',
        'xs = [u for u in (1,)]\n',
        'match x:\n    case u:\n        pass\n',
        'def helper():\n    global u\n',
        'def helper():\n    nonlocal u\n',
        'import u\n',
    )
    for source in cases:
        got = emit_quantity(source, 16, 'mm', style='qualified')
        assert not isinstance(got, Refusal), (source, got)
        text, fragment = got
        assert fragment == '16.0 * _ku.mm', source
        assert 'import kenforma.units as u\n' not in text
        assert '16.0 * u.mm' not in fragment


# ── HIGH 1: module alias rebound (incl. UXC 16 mm → 32 mm) ─────────────────────

_ALIAS_DOUBLE = (
    'import kenforma.units as u\n'
    'from types import SimpleNamespace\n'
    'u = SimpleNamespace(mm=2 * u.mm)\n'
)


def test_rebound_alias_refuses_and_does_not_emit_u_mm():
    got = emit_quantity(_ALIAS_DOUBLE, 2, 'mm')
    assert isinstance(got, Refusal)
    assert '2.0 * u.mm' not in str(got)
    assert str(got) == (
        "Unit name 'u' is rebound before the insertion point "
        '(line 3: u = SimpleNamespace(mm=2 * u.mm)). Leave imported '
        'units bound to themselves. A rebound such as `inch = 3` or '
        '`L=2*L` cannot be written.'
    )


def test_qualified_rebind_does_not_emit_sixteen_as_thirty_two():
    """UXC HIGH-1: entered 16 mm must not become 32 mm via u = SimpleNamespace."""
    source = (
        _ALIAS_DOUBLE
        + 'from kenforma.part import Part\n'
        + "part = Part(name='p')\n"
        + "part.set_prop('Width', 16.0 * u.mm)\n"
    )
    conflict = first_unit_conflict(source)
    assert isinstance(conflict, Refusal)
    emitted = emit_quantity(source, 16, 'mm')
    assert isinstance(emitted, Refusal)
    assert '16.0 * u.mm' not in str(emitted)
    from kenforma.ui.product_properties import apply_part_properties_source

    rows = [{
        'name': 'Width', 'kind': 'length', 'value': '16', 'unit': 'mm',
        'origin_name': 'Width',
    }]
    applied = apply_part_properties_source(
        source, rows, original_names=('Width',), base=source)
    assert isinstance(applied, Refusal)
    assert '16.0 * u.mm' not in getattr(applied, 'text', '')
    assert '16.0 * u.mm' not in str(applied)


def test_alias_none_del_and_attribute_rebind_refuse():
    none_src = 'import kenforma.units as u\nu = None\n'
    del_src = 'import kenforma.units as u\ndel u\n'
    attr_src = 'import kenforma.units as u\nu.mm = u.inch\n'
    none_got = first_unit_conflict(none_src)
    assert isinstance(none_got, Refusal)
    assert str(none_got) == (
        "Unit name 'u' is rebound before the insertion point "
        '(line 2: u = None). Leave imported units bound to themselves. '
        'A rebound such as `inch = 3` or `L=2*L` cannot be written.'
    )
    del_got = emit_quantity(del_src, 16, 'mm')
    assert isinstance(del_got, Refusal)
    assert '16.0 * u.mm' not in str(del_got)
    attr_got = emit_quantity(attr_src, 16, 'mm')
    assert isinstance(attr_got, Refusal)
    assert '16.0 * u.mm' not in str(attr_got)
    assert str(attr_got) == (
        "Unit name 'u.mm' is rebound before the insertion point "
        '(line 2: u.mm = u.inch). Leave imported units bound to '
        'themselves. A rebound such as `inch = 3` or `L=2*L` '
        'cannot be written.'
    )


def test_dual_alias_and_setattr_refuse_sixteen_mm():
    dual = (
        'import kenforma.units as u\n'
        'import kenforma.units as v\n'
        'u.mm = 2 * u.mm\n'
    )
    got = emit_quantity(dual, 16, 'mm')
    assert isinstance(got, Refusal)
    assert '16.0 * v.mm' not in str(got)
    assert '16.0 * u.mm' not in str(got)
    assert str(got) == (
        "Unit name 'kenforma.units' is bound to 'u' and later to 'v' "
        '(line 2: import kenforma.units as v). A rebound or second alias '
        'before the insertion point is refused. Nothing was written. '
        'Edit the source by hand.'
    )
    setattr_src = 'import kenforma.units as u\nsetattr(u, "mm", 2 * u.mm)\n'
    setattr_got = emit_quantity(setattr_src, 16, 'mm')
    assert isinstance(setattr_got, Refusal)
    assert '16.0 * u.mm' not in str(setattr_got)
    assert str(setattr_got) == (
        'This file mutates kenforma.units through an untrusted route '
        '(line 2: setattr(u, "mm", 2 * u.mm)). A rebound or second alias '
        'before the insertion point is refused. Nothing was written. '
        'Edit the source by hand.'
    )


def test_dialog_unit_change_u_mm_to_mm_refuses_not_unchanged():
    from kenforma.ui.product_properties import apply_part_properties_source

    source = '''\
import kenforma.units as u
u.mm = u.inch
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part

part = Part(
    name='block',
    units=u.UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
part.set_prop('Width', 1 * u.mm)
'''
    rows = [{
        'name': 'Width', 'kind': 'length', 'value': '1', 'unit': 'mm',
        'origin_name': 'Width',
    }]
    got = apply_part_properties_source(
        source, rows, original_names=('Width',), base=source)
    assert isinstance(got, Refusal)
    assert getattr(got, 'summary', None) != UNCHANGED
    assert str(got) == (
        'Line 2: u.mm = u.inch Part Properties… will not follow a '
        'rebound unit name (for example `mm = inch`). Leave imported '
        'units bound to themselves.'
    )


_UNTRUSTED_REMEDY = (
    'A rebound or second alias before the insertion point is refused. '
    'Nothing was written. Edit the source by hand.'
)


def _untrusted_message(line, snippet):
    return (
        'This file mutates kenforma.units through an untrusted route '
        f'(line {line}: {snippet}). {_UNTRUSTED_REMEDY}'
    )


def test_module_namespace_rebinding_single_alias_refuses():
    cases = (
        (
            "import kenforma.units as u\nglobals()['u'] = None\n",
            2, "globals()['u'] = None",
        ),
        (
            "import kenforma.units as u\ndel globals()['u']\n",
            2, "del globals()['u']",
        ),
        (
            "import kenforma.units as u\nlocals()['u'] = None\n",
            2, "locals()['u'] = None",
        ),
        (
            'import kenforma.units as u\nglobals().update(u=None)\n',
            2, 'globals().update(u=None)',
        ),
    )
    for source, line, snippet in cases:
        got = first_unit_conflict(source)
        assert isinstance(got, Refusal), source
        assert str(got) == _untrusted_message(line, snippet)
        emitted = emit_quantity(source, 2, 'mm')
        assert isinstance(emitted, Refusal)
        assert '2.0 * u.mm' not in str(emitted)


def test_globals_rebinding_cannot_return_unchanged():
    from kenforma.ui.product_properties import apply_part_properties_source

    source = '''\
from types import SimpleNamespace
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import inch
import kenforma.units as u
globals()['u'] = SimpleNamespace(mm=inch)
part = Part(
    name='p',
    units=u.UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
part.set_prop('W', 1 * u.mm)
'''
    rows = [{
        'name': 'W', 'kind': 'length', 'value': '1', 'unit': 'u.mm',
        'origin_name': 'W',
    }]
    got = apply_part_properties_source(
        source, rows, original_names=('W',), base=source)
    assert isinstance(got, Refusal)
    assert getattr(got, 'summary', None) != UNCHANGED
    assert str(got) == _untrusted_message(
        6, "globals()['u'] = SimpleNamespace(mm=inch)")


def test_globals_rebinding_real_dialog_never_writes_wrong_units():
    from kenforma.ui.product_properties import apply_part_properties_source

    source = '''\
from types import SimpleNamespace
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import inch
import kenforma.units as u
globals()['u'] = SimpleNamespace(mm=inch)
part = Part(
    name='p',
    units=u.UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
part.set_prop('W', 1 * u.mm)
'''
    rows = [{
        'name': 'W', 'kind': 'length', 'value': '2', 'unit': 'mm',
        'origin_name': 'W',
    }]
    got = apply_part_properties_source(
        source, rows, original_names=('W',), base=source)
    assert isinstance(got, Refusal)
    assert '2.0 * u.mm' not in str(got)
    assert '2.0 * mm' not in getattr(got, 'text', '')
    assert str(got) == _untrusted_message(
        6, "globals()['u'] = SimpleNamespace(mm=inch)")


def test_nested_units_import_mutations_refuse():
    cases = (
        (
            'import kenforma.units as u\n'
            'class Holder:\n'
            '    import kenforma.units as inner\n'
            '    inner.mm = inner.inch\n',
            3, 'import kenforma.units as inner',
        ),
        (
            'import kenforma.units as u\n'
            'def load():\n'
            '    import kenforma.units as inner\n'
            '    inner.mm = inner.inch\n',
            3, 'import kenforma.units as inner',
        ),
        (
            'import kenforma.units as u\n'
            'def load():\n'
            '    import kenforma.units as inner\n'
            '    setattr(inner, "mm", inner.inch)\n',
            3, 'import kenforma.units as inner',
        ),
        (
            'import kenforma.units as u\n'
            'class Holder:\n'
            '    import kenforma.units as inner\n'
            '    setattr(inner, "mm", inner.inch)\n',
            3, 'import kenforma.units as inner',
        ),
        (
            'import kenforma.units as u\n'
            'def load():\n'
            '    import kenforma.units as inner\n'
            '    vars(inner)["mm"] = inner.inch\n',
            3, 'import kenforma.units as inner',
        ),
        (
            'import kenforma.units as u\n'
            'class Holder:\n'
            '    import kenforma.units as inner\n'
            '    vars(inner)["mm"] = inner.inch\n',
            3, 'import kenforma.units as inner',
        ),
        (
            'def load():\n'
            '    import kenforma.units as inner\n'
            '    inner.mm = inner.inch\n',
            2, 'import kenforma.units as inner',
        ),
        (
            'class Holder:\n'
            '    import kenforma.units as inner\n'
            '    inner.mm = inner.inch\n',
            2, 'import kenforma.units as inner',
        ),
    )
    for source, line, snippet in cases:
        got = emit_quantity(source, 2, 'mm')
        assert isinstance(got, Refusal), source
        assert '2.0 * u.mm' not in str(got)
        assert str(got) == _untrusted_message(line, snippet)


def test_dict_update_bypass_refuses():
    source = 'import kenforma.units as u\nu.__dict__.update(mm=u.inch)\n'
    got = emit_quantity(source, 16, 'mm')
    assert isinstance(got, Refusal)
    assert '16.0 * u.mm' not in str(got)
    assert str(got) == _untrusted_message(
        2, 'u.__dict__.update(mm=u.inch)')


def test_unrelated_dict_update_refuses_like_main():
    source = (
        'import kenforma.units as u\n'
        'from kenforma.part import Part\n'
        'part = Part(name="p", units=u.UnitSystem("mm", "radian"))\n'
        'd = {}\n'
        'd.update(a=1)\n'
    )
    original = source
    got = emit_quantity(source, 0.00001, 'mm')
    assert source == original
    assert isinstance(got, Refusal)
    assert '1e-05 * u.mm' not in str(got)
    assert str(got) == _untrusted_message(5, 'd.update(a=1)')


def _assert_indirect_mapping_refuses(source, line, snippet):
    original = source
    got = emit_quantity(source, 5.0, 'mm')
    assert source == original
    assert isinstance(got, Refusal)
    assert '5.0 * u.mm' not in str(got)
    assert str(got) == _untrusted_message(line, snippet)
    inspect = first_unit_conflict(source)
    assert isinstance(inspect, Refusal)
    assert str(inspect) == _untrusted_message(line, snippet)


def test_indirect_vars_update_refuses():
    _assert_indirect_mapping_refuses(
        'import kenforma.units as u\nd = vars(u)\nd.update(mm=u.inch)\n',
        2, 'd = vars(u)')


def test_indirect_dict_update_refuses():
    _assert_indirect_mapping_refuses(
        'import kenforma.units as u\nd = u.__dict__\nd.update(mm=u.inch)\n',
        2, 'd = u.__dict__')


def test_indirect_vars_subscript_refuses():
    _assert_indirect_mapping_refuses(
        "import kenforma.units as u\nd = vars(u)\nd['mm'] = u.inch\n",
        2, 'd = vars(u)')


def test_module_object_alias_dict_update_refuses_exact_message():
    source = (
        'import kenforma.units as u\n'
        'v=u\n'
        'v.__dict__.update(mm=u.inch)\n'
    )
    original = source
    got = emit_quantity(source, 16, 'mm')
    assert source == original
    assert isinstance(got, Refusal)
    assert '16.0 * u.mm' not in str(got)
    assert str(got) == _untrusted_message(
        3, 'v.__dict__.update(mm=u.inch)')
    inspect = first_unit_conflict(source)
    assert isinstance(inspect, Refusal)
    assert str(inspect) == _untrusted_message(
        3, 'v.__dict__.update(mm=u.inch)')


def test_namespace_container_dict_update_refuses_exact_message():
    source = (
        'import kenforma.units as u\n'
        'from types import SimpleNamespace\n'
        'v=SimpleNamespace(units=u)\n'
        'v.units.__dict__.update(mm=u.inch)\n'
    )
    original = source
    got = emit_quantity(source, 16, 'mm')
    assert source == original
    assert isinstance(got, Refusal)
    assert '16.0 * u.mm' not in str(got)
    assert str(got) == _untrusted_message(
        4, 'v.units.__dict__.update(mm=u.inch)')
    inspect = first_unit_conflict(source)
    assert isinstance(inspect, Refusal)
    assert str(inspect) == _untrusted_message(
        4, 'v.units.__dict__.update(mm=u.inch)')


_MAIN_REFUSING_EIGHT = (
    ('f=vars\nf(u).update(mm=u.inch)\n',
     3, 'f(u).update(mm=u.inch)'),
    ('f=vars\ndict.update(f(u),mm=u.inch)\n',
     3, 'dict.update(f(u),mm=u.inch)'),
    ('v=u\nv.__dict__.update(mm=u.inch)\n',
     3, 'v.__dict__.update(mm=u.inch)'),
    (
        'f=vars\n'
        'def change():\n'
        '    f(u).update(mm=u.inch)\n'
        'change()\n',
        4, 'f(u).update(mm=u.inch)',
    ),
    ('f=vars\nif True:\n    f(u).update(mm=u.inch)\n',
     4, 'f(u).update(mm=u.inch)'),
    (
        'from types import SimpleNamespace\n'
        'v=SimpleNamespace(units=u)\n'
        'v.units.__dict__.update(mm=u.inch)\n',
        4, 'v.units.__dict__.update(mm=u.inch)',
    ),
    ('f=vars\nf(u).update(mm=u.inch)\nimport kenforma.units as u\n',
     3, 'f(u).update(mm=u.inch)'),
    ('d=vars(u)\nd.update(mm=u.inch)\n',
     2, 'd=vars(u)'),
)


@pytest.mark.parametrize('body, line, snippet', _MAIN_REFUSING_EIGHT)
def test_main_refusing_eight_variant_matrix_still_refuses(body, line, snippet):
    source = 'import kenforma.units as u\n' + body
    original = source
    inspect = first_unit_conflict(source)
    emitted = emit_quantity(source, 16, 'mm')
    expected = _untrusted_message(line, snippet)
    assert source == original
    assert isinstance(inspect, Refusal), body
    assert str(inspect) == expected
    assert isinstance(emitted, Refusal), body
    assert str(emitted) == expected
    assert '16.0 * u.mm' not in str(emitted)
    assert '406.4' not in str(emitted)
    assert source == original


def test_builtin_alias_setattr_refuses():
    source = (
        'import kenforma.units as u\n'
        'from builtins import setattr as set_attr\n'
        'set_attr(u, "mm", u.inch)\n'
    )
    got = emit_quantity(source, 16, 'mm')
    assert isinstance(got, Refusal)
    assert '16.0 * u.mm' not in str(got)
    assert str(got) == _untrusted_message(
        3, 'set_attr(u, "mm", u.inch)')


def test_vars_u_update_refuses_and_does_not_scale_25_4():
    source = 'import kenforma.units as u\nvars(u).update(mm=u.inch)\n'
    conflict = first_unit_conflict(source)
    assert isinstance(conflict, Refusal)
    assert str(conflict) == _untrusted_message(
        2, 'vars(u).update(mm=u.inch)')
    got = emit_quantity(source, 16, 'mm')
    assert isinstance(got, Refusal)
    assert '16.0 * u.mm' not in str(got)
    assert '406.4' not in str(got)


def test_dict_update_vars_u_refuses():
    source = 'import kenforma.units as u\ndict.update(vars(u), mm=u.inch)\n'
    conflict = first_unit_conflict(source)
    assert isinstance(conflict, Refusal)
    assert str(conflict) == _untrusted_message(
        2, 'dict.update(vars(u), mm=u.inch)')
    got = emit_quantity(source, 16, 'mm')
    assert isinstance(got, Refusal)
    assert '16.0 * u.mm' not in str(got)


def test_units_mapping_update_guard_cannot_be_narrowed():
    import inspect

    from kenforma.ui._source_rewrite import (
        _is_units_mapping_update, _untrusted_units_conflict,
    )

    src = inspect.getsource(_untrusted_units_conflict)
    assert 'vars' in src
    assert '__dict__' in src
    assert 'update' in src
    update_src = inspect.getsource(_is_units_mapping_update)
    assert 'vars' in update_src or 'mapping' in update_src
    cases = (
        'import kenforma.units as u\nvars(u).update(mm=u.inch)\n',
        'import kenforma.units as u\ndict.update(vars(u), mm=u.inch)\n',
        'import kenforma.units as u\ndict.update(u.__dict__, mm=u.inch)\n',
    )
    for source in cases:
        conflict = first_unit_conflict(source)
        assert isinstance(conflict, Refusal), source
        got = emit_quantity(source, 16, 'mm')
        assert isinstance(got, Refusal), source
        assert '16.0 * u.mm' not in str(got)


def test_fresh_units_alias_skips_python_builtins():
    from kenforma.ui._source_rewrite import STYLE_QUALIFIED, ensure_unit_import

    source = 'from kenforma.part import Part\n'
    got = ensure_unit_import(
        source, 'mm', style=STYLE_QUALIFIED, alias='id')
    assert not isinstance(got, Refusal)
    text, spelling = got
    assert 'as id' not in text
    assert spelling != 'id.mm'
    assert spelling.endswith('.mm')
    prefix = spelling.rsplit('.', 1)[0]
    assert prefix not in dir(__import__('builtins'))


def test_from_other_import_mm_refuses_qualified_emit():
    source = 'import kenforma.units as u\nfrom other import mm\n'
    got = emit_quantity(source, 2, 'mm')
    assert isinstance(got, Refusal)
    assert '2.0 * u.mm' not in str(got)
    assert str(got) == (
        "Unit name 'mm' is rebound before the insertion point "
        '(line 2: from other import mm). Leave imported units bound to '
        'themselves. A rebound such as `inch = 3` or `L=2*L` cannot be '
        'written.'
    )


# ── HIGH 2: catalog only ──────────────────────────────────────────────────────

class _Sketch:
    _points = {'A': object(), 'origin': object()}


class _Node:
    def __init__(self, name, kind, params=None):
        self.name = name
        self.kind = kind
        self.params = params or {}


class _Part:
    features = (
        _Node('Rail', 'sketch', {'sketch': _Sketch()}),
        _Node('Pad', 'extrude'),
    )


_CATALOG_SRC = (
    'rail = "not-the-sketch"\n'
    'Rail = 42\n'
    '@part.sketch(part.XY_plane, name="Rail")\n'
    'def rail_fn(sk):\n'
    "    sk.point(0 * mm, 0 * mm, name='A')\n"
    '    return sk\n'
    'if False:\n'
    "    part.extrude(rail_fn, depth=1 * mm, name='Ghost')\n"
    "part.extrude(rail_fn, depth=1 * mm, name='Pad')\n"
)


def test_function_name_is_not_a_catalog_sketch():
    entities = collect_named_entities(source=_CATALOG_SRC)
    names = {(e.name, e.kind) for e in entities}
    assert ('rail_fn', KIND_SKETCH) not in names
    unbound = resolve_reference(
        'rail_fn', expected_kind=KIND_SKETCH, source=_CATALOG_SRC)
    assert isinstance(unbound, Refusal)
    assert str(unbound) == (
        "Name 'rail_fn' is not a sketch in this document. "
        'Pick a named sketch from the document, or keep the existing '
        'quoted reference.'
    )


def test_dead_branch_name_is_not_a_catalog_feature():
    entities = collect_named_entities(part=_Part(), source=_CATALOG_SRC)
    names = {(e.name, e.kind) for e in entities}
    assert ('Ghost', 'feature') not in names
    unbound = format_reference(
        'Ghost', expected_kind='feature', entities=entities)
    assert isinstance(unbound, Refusal)
    assert str(unbound) == (
        "Name 'Ghost' is not a feature in this document. "
        'Pick a named feature from the document, or keep the existing '
        'quoted reference.'
    )


def test_plain_assignment_rail_is_not_preserved_as_a_reference():
    entities = collect_named_entities(part=_Part(), source=_CATALOG_SRC)
    names = {(e.name, e.kind) for e in entities}
    assert ('Rail', KIND_SKETCH) in names
    assert ('A', KIND_POINT) in names
    assert ('Pad', 'feature') in names
    quoted = format_reference(
        'Rail', expected_kind=KIND_SKETCH, entities=entities,
        original=ast.Name(id='Rail', ctx=ast.Load()), source=_CATALOG_SRC)
    assert quoted == "'Rail'"
    without_part = collect_named_entities(source='Rail = 42\n')
    assert without_part == ()
    unbound = resolve_reference(
        'Rail', expected_kind=KIND_SKETCH, source='Rail = 42\n')
    assert isinstance(unbound, Refusal)
    assert str(unbound) == (
        "Name 'Rail' is not a sketch in this document. "
        'Pick a named sketch from the document, or keep the existing '
        'quoted reference.'
    )


# ── HIGH 3: overflow / underflow ──────────────────────────────────────────────

_POW400 = (
    'from kenforma.units import mm\n'
    'from kenforma.part import Part\n'
    "part = Part(name='p')\n"
    'if False:\n'
    "    part.set_prop('Width', 10**400 * mm)\n"
    "part.set_prop('Len', 20.0 * mm)\n"
)


def test_huge_int_including_dead_branch_refuses_and_never_raises():
    from kenforma.ui.product_properties import (
        apply_part_properties_source,
        authored_set_prop_literals,
    )

    tree = ast.parse("part.set_prop('Width', 10**400 * mm)\n")
    call = tree.body[0].value
    parsed = parse_quantity_node(
        call.args[1], "part.set_prop('Width', 10**400 * mm)\n")
    assert isinstance(parsed, Refusal)
    assert str(parsed) == (
        "Value '10**400' overflows a Python float. "
        'Type a finite number. Overflowing literals are refused.'
    )
    authored = authored_set_prop_literals(_POW400)
    assert isinstance(authored, Refusal)
    assert 'overflows a Python float' in str(authored)
    assert 'Type a finite number. Overflowing literals are refused.' in str(
        authored)
    applied = apply_part_properties_source(
        _POW400,
        [{'name': 'Len', 'kind': 'length', 'value': '20.0', 'unit': 'mm',
          'origin_name': 'Len'}],
        original_names=('Len',),
        base=_POW400,
    )
    assert isinstance(applied, Refusal)
    assert 'overflows a Python float' in str(applied)


def test_conversion_underflow_refuses_zero_from_nonzero_input():
    got = convert_magnitude(5e-324, 'mm', 'meter')
    assert isinstance(got, Refusal)
    assert str(got) == (
        'Value 5e-324 underflows a Python float to zero. '
        'Type a finite number that round-trips through Python float repr.'
    )
    angle = format_angle_degrees(
        5e-324, kind='radian', spelling='radian', style=STYLE_BARE)
    assert isinstance(angle, Refusal)
    assert '0.0 * radian' not in str(angle)
    assert str(angle) == (
        'Value 5e-324 underflows a Python float to zero. '
        'Type a finite number that round-trips through Python float repr.'
    )
    control = convert_magnitude(1e-320, 'mm', 'meter')
    assert control == 1e-323


def test_textual_underflow_refuses_rather_than_emitting_zero():
    got = parse_finite_number('1e-400')
    assert isinstance(got, Refusal)
    assert str(got) == (
        "Value '1e-400' underflows a Python float to zero. "
        'Type a finite number that round-trips through Python float repr.'
    )
    fragment = format_quantity('1e-400', 'mm', STYLE_BARE)
    assert isinstance(fragment, Refusal)
    assert '0.0 * mm' not in str(fragment)
    from kenforma.ui.product_properties import parse_finite_number as pp_parse

    cell = pp_parse('1e-400')
    assert isinstance(cell, Refusal)
    assert str(cell) == (
        "Value '1e-400' underflows a Python float to zero. "
        'Type a finite number that round-trips through Python float repr.'
    )


def test_nested_unary_minus_displays_plus_two():
    source = "part.set_prop('Width', -(-2 * mm))\n"
    tree = ast.parse(source)
    call = tree.body[0].value
    parsed = parse_quantity_node(call.args[1], source)
    assert not isinstance(parsed, Refusal)
    assert parsed['magnitude'] == 2.0
    assert magnitude_source_text(source, call.args[1]) == '+2'
    from kenforma.ui.product_properties import authored_set_prop_literals

    authored = authored_set_prop_literals(source)
    assert authored['Width']['magnitude'] == 2.0
    assert authored['Width']['magnitude_text'] == '+2'


# ── Literals / no-op / exceptions ─────────────────────────────────────────────

def test_nonfinite_overflow_and_huge_literals_exact_messages():
    nan = parse_finite_number('nan')
    assert isinstance(nan, Refusal)
    assert str(nan) == (
        "Value 'nan' is not a finite number. NaN and infinity are refused. "
        'Type a finite number. NaN and infinity are refused.'
    )
    inf = parse_finite_number('inf')
    assert str(inf) == (
        "Value 'inf' is not a finite number. NaN and infinity are refused. "
        'Type a finite number. NaN and infinity are refused.'
    )
    overflow = parse_finite_number('1e400')
    assert isinstance(overflow, Refusal)
    assert str(overflow) == (
        "Value '1e400' overflows a Python float. "
        'Type a finite number. Overflowing literals are refused.'
    )
    huge = parse_finite_number('1' + '0' * 80)
    assert isinstance(huge, Refusal)
    assert str(huge) == (
        "Value '" + '1' + '0' * 80 + "' is too large to emit as a finite "
        'Python float. Type a finite number that round-trips through '
        'Python float repr.'
    )
    assert parse_finite_number('1e-20') == 1e-20
    assert format_quantity(1e-20, 'mm', STYLE_BARE) == '1e-20 * mm'


def test_dialog_cells_do_not_round_prefilled_values():
    authored = '1.23456789123'
    assert display_magnitude(1.23456789123, authored) == authored
    assert display_magnitude(1.23456789123) == repr(1.23456789123)
    assert '1.2346' != display_magnitude(1.23456789123)
    assert display_magnitude(0.00001, '0.00001') == '0.00001'


def test_noop_means_no_write():
    base = 'part.fillet("Box.top", radius=1.0 * mm)\n'
    result = rewrite_result(base, base)
    assert result.unchanged is True
    assert is_noop(base, base) is True
    assert is_noop(base, base + '\n# x\n') is False


def test_preview_and_commit_catch_every_exception():
    def boom(*_a, **_k):
        raise RuntimeError('qt must not see this')

    got = safe_rewrite(boom)
    assert isinstance(got, Refusal)
    assert 'RuntimeError' in got.message
    assert 'Nothing was written' in str(got)


def test_parse_source_refuses_rather_than_raises():
    got = parse_source('def (\n')
    assert isinstance(got, Refusal)


# ── References ────────────────────────────────────────────────────────────────

def test_string_reference_stays_quoted_and_unbound_is_refused():
    entities = (
        NamedEntity('C1', KIND_SKETCH, 'source'),
        NamedEntity('A', KIND_POINT, 'profile'),
        NamedEntity('Pad', 'feature', 'extrude'),
    )
    original = ast.parse("part.loft(centerline='C1')").body[0].value.keywords[0].value
    assert format_reference(
        'C1', expected_kind=KIND_SKETCH, entities=entities,
        original=original) == "'C1'"
    unbound = format_reference(
        'Missing', expected_kind=KIND_SKETCH, entities=entities)
    assert isinstance(unbound, Refusal)
    assert str(unbound) == (
        "Name 'Missing' is not a sketch in this document. "
        'Pick a named sketch from the document, or keep the existing '
        'quoted reference.'
    )
    wrong = format_reference(
        'A', expected_kind=KIND_SKETCH, entities=entities)
    assert isinstance(wrong, Refusal)
    assert str(wrong) == (
        "Name 'A' is a point, not a sketch. "
        'Pick a sketch display name. Quoted string references are preserved.'
    )


# ── Unitless / remedy text ────────────────────────────────────────────────────

def test_unitless_skips_ambiguous_length_preflight_keeps_remedy():
    source = (
        'from kenforma.units import mm, inch\n'
        'a = 1 * mm\n'
        'b = 1 * inch\n'
    )
    detected = detect_document_units(source)
    blocked = length_unit_refusal(detected, unitless=False)
    assert isinstance(blocked, Refusal)
    assert str(blocked) == (
        "This file's length unit is ambiguous, so nothing was written. "
        'Bound: inch, mm. '
        'Use one length unit the same way the rest of the file does, '
        'then try again.')
    assert length_unit_refusal(detected, unitless=True) is None


def test_misleading_alias_refuses_with_remedy_text():
    source = 'from kenforma.units import mm as inch\n'
    got = first_unit_conflict(source)
    assert isinstance(got, Refusal)
    assert str(got) == (
        "Misleading unit alias 'mm' as 'inch' "
        '(line 1: from kenforma.units import mm as inch). '
        'The display label is the canonical unit. Import the unit under '
        'its own name, not as another unit.'
    )


# ── Hypothesis / table-driven magnitudes ──────────────────────────────────────

@pytest.mark.parametrize('raw, ok', [
    ('0.00001', True),
    ('-1.25', True),
    ('+2', True),
    ('1e-20', True),
    ('nan', False),
    ('inf', False),
    ('1e400', False),
    ('1e-400', False),
])
def test_magnitude_table(raw, ok):
    got = parse_finite_number(raw)
    if ok:
        assert not isinstance(got, Refusal)
        assert math.isfinite(got)
    else:
        assert isinstance(got, Refusal)


# ── Part Properties still goes through the helper ─────────────────────────────

_PROP_SRC = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
part.set_prop('Width', 0.00001 * mm)
"""


def _width_row(value, unit='mm'):
    return [{
        'name': 'Width', 'kind': 'length', 'value': value, 'unit': unit,
        'origin_name': 'Width',
    }]


def test_part_properties_noop_and_mixed_unit_use_the_helper():
    from kenforma.ui.product_properties import apply_part_properties_source

    noop = apply_part_properties_source(
        _PROP_SRC, _width_row('0.00001'), original_names=('Width',),
        base=_PROP_SRC)
    assert not isinstance(noop, Refusal)
    assert noop.summary == UNCHANGED
    assert noop.text == _PROP_SRC

    plus_src = _PROP_SRC.replace('0.00001 * mm', '+2 * mm')
    plus = apply_part_properties_source(
        plus_src, _width_row('+2'), original_names=('Width',), base=plus_src)
    assert not isinstance(plus, Refusal)
    assert plus.summary == UNCHANGED
    assert plus.text == plus_src

    mixed = apply_part_properties_source(
        _PROP_SRC, _width_row('10', 'inch'), original_names=('Width',),
        base=_PROP_SRC)
    assert not isinstance(mixed, Refusal)
    assert "set_prop('Width', 10.0 * inch)" in mixed.text
    assert '0.00001 * mm' not in mixed.text
    assert 'from kenforma.units import UnitSystem, mm, inch' in mixed.text

    aliased = _PROP_SRC.replace('UnitSystem, mm', 'UnitSystem, inch as mm')
    refused = apply_part_properties_source(
        aliased, _width_row('2'), original_names=('Width',), base=aliased)
    assert isinstance(refused, Refusal)
    assert str(refused) == (
        'Line 3: from kenforma.units import UnitSystem, inch as mm '
        'Part Properties… will not follow an aliased unit import '
        '(for example `inch as mm`). Import the unit under its own name.'
    )

    qualified = '''\
import kenforma.units as u
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part

part = Part(
    name='block',
    units=u.UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
part.set_prop('Width', 20.0 * u.mm)
'''
    qedit = apply_part_properties_source(
        qualified, _width_row('35'), original_names=('Width',),
        base=qualified)
    assert not isinstance(qedit, Refusal), qedit
    assert "set_prop('Width', 35.0 * u.mm)" in qedit.text
    assert 'from kenforma.units import' not in qedit.text


def test_part_properties_qualified_authored_rows_mm_inch_radian():
    from kenforma.ui.product_properties import apply_part_properties_source

    header = '''\
import kenforma.units as quantities
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part

part = Part(
    name='block',
    units=quantities.UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
'''
    mm_src = header + "part.set_prop('Width', 1 * quantities.mm)\n"
    mm_edit = apply_part_properties_source(
        mm_src, _width_row('0.00001', 'quantities.mm'),
        original_names=('Width',), base=mm_src)
    assert not isinstance(mm_edit, Refusal), mm_edit
    assert "1e-05 * quantities.mm" in mm_edit.text
    assert 'from kenforma.units import quantities.mm' not in mm_edit.text
    ast.parse(mm_edit.text)

    inch_src = header + "part.set_prop('Width', 1 * quantities.inch)\n"
    inch_edit = apply_part_properties_source(
        inch_src, _width_row('0.00001', 'quantities.inch'),
        original_names=('Width',), base=inch_src)
    assert not isinstance(inch_edit, Refusal), inch_edit
    assert "1e-05 * quantities.inch" in inch_edit.text
    assert 'from kenforma.units import quantities.inch' not in inch_edit.text
    ast.parse(inch_edit.text)

    rad_src = header + "part.set_prop('Angle', 1 * quantities.radian)\n"
    rad_edit = apply_part_properties_source(
        rad_src,
        [{
            'name': 'Angle', 'kind': 'angle', 'value': '0.00001',
            'unit': 'quantities.radian', 'origin_name': 'Angle',
        }],
        original_names=('Angle',), base=rad_src)
    assert not isinstance(rad_edit, Refusal), rad_edit
    assert "1e-05 * quantities.radian" in rad_edit.text
    assert 'from kenforma.units import quantities.radian' not in rad_edit.text
    ast.parse(rad_edit.text)


def test_part_properties_preview_and_commit_swallow_exceptions():
    from kenforma.ui import product_properties as pp

    def boom(*_a, **_k):
        raise UnicodeDecodeError('utf-8', b'\xff', 0, 1, 'bad')

    original = pp._apply_part_properties_source
    pp._apply_part_properties_source = boom
    try:
        got = pp.apply_part_properties_source(
            _PROP_SRC, _width_row('1'), original_names=('Width',),
            base=_PROP_SRC)
    finally:
        pp._apply_part_properties_source = original
    assert isinstance(got, Refusal)
    assert got.message == (
        'Part Properties… could not rewrite this file (UnicodeDecodeError).')


def test_hypothesis_magnitudes_round_trip_or_refuse():
    pytest.importorskip('hypothesis')
    from hypothesis import given, settings, strategies as st

    @given(st.floats(allow_nan=False, allow_infinity=False,
                     min_value=-1e12, max_value=1e12))
    @settings(max_examples=40, deadline=None)
    def _round_trip(value):
        if value == 0:
            value = 0.0
        fragment = format_quantity(value, 'mm', STYLE_BARE)
        assert not isinstance(fragment, Refusal)
        mag, _, unit = fragment.partition(' * ')
        assert unit == 'mm'
        assert float(mag) == float(value)

    _round_trip()
