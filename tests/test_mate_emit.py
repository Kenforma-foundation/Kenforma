"""Writing a picked mate into the .kenforma source — kenforma.ui.mate_emit.

The viewport is an editor for the file, so the test of a gesture is what
the file says afterwards: these check the text, and that it still parses.
Pure Python — no Qt, no OpenCASCADE.
"""

import ast
from pathlib import Path

import pytest

from kenforma.ui.mate_controller import (
    KIND_ALIGNED,
    KIND_ANGLE,
    KIND_COINCIDENT,
    KIND_DISTANCE,
    KIND_FIXED,
    KIND_PARALLEL,
    KIND_PERPENDICULAR,
    KIND_TANGENT,
    MateSession,
)
from kenforma.ui.mate_emit import (
    SourceEdit,
    apply_request,
    instance_variables,
)
from kenforma.ui.picking import FacePick, Refusal

EXAMPLES = Path(__file__).resolve().parent.parent / 'examples'
BOLT_STACK = (EXAMPLES / 'bolt_stack.kenforma').read_text(encoding='utf-8')


def request(kind, a=('plate_bottom', 'Plate.top'),
            b=('plate_top', 'Plate.bottom'), **kw):
    s = MateSession()
    assert s.pick(FacePick(*a)) is None
    assert s.pick(FacePick(*b)) is None
    got = s.choose(kind, **kw)
    assert isinstance(got, type(got)) and not isinstance(got, Refusal), got
    return got


def edit(source=BOLT_STACK, kind=KIND_COINCIDENT, **kw):
    got = apply_request(source, request(kind, **kw))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)          # whatever we wrote is still Python
    return got


# ── Where the text goes ───────────────────────────────────────────────────────

def test_the_call_lands_after_the_last_existing_mate():
    """Andrew's answer: beside the existing mates, not at the end."""
    got = edit()
    lines = got.text.split('\n')
    assert lines[got.call_line - 1] == 'assembly.mate_coincident('
    before = '\n'.join(lines[:got.call_line - 1])
    assert before.rstrip().endswith(')')          # the y_align mate's close
    assert 'y_align' in before


def test_the_call_is_written_in_the_shipped_examples_spelling():
    got = edit()
    assert got.text.rstrip('\n').endswith(
        "assembly.mate_coincident(\n"
        "    plate_bottom.face('Plate.top'),\n"
        "    plate_top.face('Plate.bottom'),\n"
        "    name='plate_bottom_plate_top',\n"
        ")")


def test_an_axis_mate_is_written_with_axis_not_face():
    """mate_aligned takes an AxisRef; the spelling follows the API."""
    got = edit(kind=KIND_ALIGNED)
    assert "plate_bottom.axis('Plate.top')" in got.text
    assert '.face(' not in got.text.split('mate_aligned')[1]


def test_a_parallel_mate_is_written_with_face_and_no_constant():
    """Orientation only — no distance=, no angle=."""
    got = edit(kind=KIND_PARALLEL)
    assert got.text.rstrip('\n').endswith(
        "assembly.mate_parallel(\n"
        "    plate_bottom.face('Plate.top'),\n"
        "    plate_top.face('Plate.bottom'),\n"
        "    name='plate_bottom_plate_top',\n"
        ")")
    assert got.constant_line == 0


def test_a_perpendicular_mate_is_written_with_face_and_no_constant():
    got = edit(kind=KIND_PERPENDICULAR)
    assert 'assembly.mate_perpendicular(' in got.text
    assert "plate_bottom.face('Plate.top')" in got.text
    assert 'distance=' not in got.text.split('mate_perpendicular')[1]
    assert got.constant_line == 0


PAIR = """from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, inch, mm

units = UnitSystem('inch', 'degree')
assembly = Assembly(name='pair', units=units)
plate = assembly.insert('mount_plate.kenforma', name='plate')
shaft = assembly.insert('mount_plate.kenforma', name='shaft')
"""


def test_a_tangent_mate_writes_face_then_axis_and_a_radius_constant():
    """Kernel API is mate_tangent(face, axis, radius). The radius is a
    named constant, same rule as distance — never a literal at the
    call site."""
    got = apply_request(PAIR, request(
        KIND_TANGENT, a=('plate', 'Plate.top'), b=('shaft', 'Shank.wall'),
        value='0.25 * inch'))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    assert got.text.rstrip('\n').endswith(
        "assembly.mate_tangent(\n"
        "    plate.face('Plate.top'),\n"
        "    shaft.axis('Shank.wall'),\n"
        "    radius=RADIUS,\n"
        "    name='plate_shaft',\n"
        ")")
    lines = got.text.split('\n')
    assert lines[got.constant_line - 1] == 'RADIUS = 0.25 * inch'


def test_file_length_unit_prefers_inch_when_both_are_imported():
    from kenforma.ui.mate_emit import file_length_unit
    assert file_length_unit(PAIR) == 'inch'
    assert file_length_unit('from kenforma.units import mm\n') == 'mm'
    assert file_length_unit('def (:\n') == 'mm'


def test_a_fixed_mate_names_the_instance_itself_on_one_line():
    got = edit(kind=KIND_FIXED)
    assert got.text.rstrip('\n').endswith(
        "assembly.mate_fixed(plate_bottom, name='plate_bottom_fixed')")


def test_a_distance_mate_refers_to_its_constant_by_name():
    got = edit(kind=KIND_DISTANCE, value='0.05 * inch')
    assert '    distance=GAP,' in got.text
    assert '0.05 * inch' not in got.text.split('mate_distance')[1]


def test_an_angle_mate_uses_the_angle_keyword():
    got = edit(kind=KIND_ANGLE, value='90 * degree')
    assert '    angle=MATE_ANGLE,' in got.text


def test_the_constant_lands_with_the_other_constants():
    got = edit(kind=KIND_DISTANCE, value='0.05 * inch')
    lines = got.text.split('\n')
    assert lines[got.constant_line - 1] == 'GAP = 0.05 * inch'
    assert lines[got.constant_line - 2] == 'THICK = 0.375 * inch'


def test_the_reported_lines_are_where_the_text_actually_is():
    got = edit(kind=KIND_DISTANCE, value='0.05 * inch')
    lines = got.text.split('\n')
    assert lines[got.constant_line - 1].startswith('GAP =')
    assert lines[got.call_line - 1] == 'assembly.mate_distance('


def test_a_mate_with_no_parameter_reports_no_constant_line():
    assert edit().constant_line == 0


def test_the_summary_says_what_happened_and_where():
    got = edit(kind=KIND_DISTANCE, value='0.05 * inch')
    assert 'beside the existing mates' in got.summary
    assert 'GAP = 0.05 * inch' in got.summary


def test_inserted_shows_only_the_new_lines():
    got = edit(kind=KIND_DISTANCE, value='0.05 * inch')
    assert got.inserted.startswith('GAP = 0.05 * inch')
    assert 'mate_distance' in got.inserted
    assert 'mate_coincident' not in got.inserted     # the file's own mates


def test_the_source_handed_in_is_not_touched():
    before = BOLT_STACK
    edit()
    assert BOLT_STACK == before


# ── Files that are not bolt_stack ─────────────────────────────────────────────

NO_MATES = """from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, inch

units = UnitSystem('inch', 'degree')
asm = Assembly(name='pair', units=units)

a = asm.insert('mount_plate.kenforma', name='a')
b = asm.insert('mount_plate.kenforma', name='b')
"""


def test_a_file_with_no_mates_yet_gets_its_first_at_the_end():
    got = apply_request(NO_MATES, request(KIND_COINCIDENT,
                                          a=('a', 'Plate.top'),
                                          b=('b', 'Plate.bottom')))
    assert isinstance(got, SourceEdit)
    ast.parse(got.text)
    assert 'at the end of the file' in got.summary
    assert got.text.rstrip().endswith(')')
    assert got.text.split('\n')[got.call_line - 1] == 'asm.mate_coincident('


def test_the_receiver_is_the_variable_the_file_uses_not_assembly():
    got = apply_request(NO_MATES, request(KIND_COINCIDENT,
                                          a=('a', 'Plate.top'),
                                          b=('b', 'Plate.bottom')))
    assert 'asm.mate_coincident(' in got.text
    assert 'assembly.mate_coincident(' not in got.text


def test_the_constant_lands_after_the_imports_when_there_are_none():
    got = apply_request(NO_MATES, request(KIND_DISTANCE, a=('a', 'Plate.top'),
                                          b=('b', 'Plate.bottom'),
                                          value='0.05 * inch'))
    assert isinstance(got, SourceEdit)
    ast.parse(got.text)
    lines = got.text.split('\n')
    assert lines[got.constant_line - 1] == 'GAP = 0.05 * inch'
    assert lines[got.constant_line - 2] == ''      # a blank line, not jammed on
    assert 'import' in lines[got.constant_line - 3]


def test_the_variable_the_author_chose_is_used_not_the_instance_name():
    """insert(name='plate_top') into a variable called `top` writes `top`."""
    source = NO_MATES.replace("b = asm.insert('mount_plate.kenforma', "
                              "name='b')",
                              "top = asm.insert('mount_plate.kenforma', "
                              "name='b')")
    got = apply_request(source, request(KIND_COINCIDENT, a=('a', 'Plate.top'),
                                        b=('b', 'Plate.bottom')))
    assert "top.face('Plate.bottom')" in got.text


# ── Refusals ──────────────────────────────────────────────────────────────────

def test_source_that_does_not_parse_is_refused_with_the_line():
    got = apply_request('def (:\n', request(KIND_COINCIDENT))
    assert isinstance(got, Refusal)
    assert 'line 1' in got.message
    assert 'does not parse' in got.fix


def test_a_file_with_no_assembly_is_refused():
    part = "from kenforma.part import Part\npart = Part(name='p')\n"
    got = apply_request(part, request(KIND_COINCIDENT))
    assert isinstance(got, Refusal)
    assert 'no Assembly' in got.message


def test_an_instance_made_in_a_loop_is_refused_and_says_why():
    """bolt_stack really does this: four bolts from f'bolt_{i+1}', with
    the variable rebound each turn. Writing a mate against it would name
    whichever instance the loop finished on."""
    got = apply_request(BOLT_STACK, request(KIND_COINCIDENT,
                                            b=('bolt_1', 'Shank.wall')))
    assert isinstance(got, Refusal)
    assert 'bolt_1' in got.message
    assert 'made in a loop' in got.fix


def test_a_loop_instance_is_not_silently_mapped_to_its_loop_variable():
    assert instance_variables(ast.parse(BOLT_STACK)) == {
        'plate_bottom': 'plate_bottom', 'plate_top': 'plate_top'}


def test_a_value_using_an_unimported_name_is_refused_before_it_is_written():
    """bolt_stack imports degree, so use a name nothing imports: writing
    it would put a NameError in the user's file."""
    got = apply_request(BOLT_STACK, request(KIND_DISTANCE,
                                            value='0.05 * furlong'))
    assert isinstance(got, Refusal)
    assert 'does not import furlong' in got.message
    assert 'kenforma.units' in got.fix


def test_a_constant_name_already_in_the_file_is_refused_not_overwritten():
    got = apply_request(BOLT_STACK, request(KIND_DISTANCE,
                                            value='0.05 * inch',
                                            constant_name='THICK'))
    assert isinstance(got, Refusal)
    assert 'THICK is already used' in got.message


def test_a_value_that_is_not_an_expression_is_refused():
    got = apply_request(BOLT_STACK, request(KIND_DISTANCE, value='0.05 *'))
    assert isinstance(got, Refusal)
    assert 'is not a value' in got.message


def test_a_refusal_writes_nothing():
    for bad in ('def (:\n', "part = 1\n"):
        assert isinstance(apply_request(bad, request(KIND_COINCIDENT)),
                          Refusal)


# ── Every shipped assembly ────────────────────────────────────────────────────

def shipped_assemblies():
    out = []
    for path in sorted(EXAMPLES.glob('*.kenforma')):
        source = path.read_text(encoding='utf-8')
        if 'mate_' not in source:
            continue
        variables = instance_variables(ast.parse(source))
        if len(variables) >= 2:
            out.append((path.name, source, sorted(variables)[:2]))
    return out


@pytest.mark.parametrize('name,source,pair', shipped_assemblies(),
                         ids=lambda v: v if isinstance(v, str) else '')
def test_a_mate_written_into_any_shipped_assembly_still_parses(
        name, source, pair):
    """The placement rules have to survive files this seat did not write."""
    got = apply_request(source, request(
        KIND_DISTANCE, a=(pair[0], 'A.top'), b=(pair[1], 'B.top'),
        value='0.05 * inch'))
    if isinstance(got, Refusal):
        # The only acceptable refusal here is a unit the file lacks.
        assert 'does not import' in got.message, f'{name}: {got}'
        return
    ast.parse(got.text)
    assert got.text.count('mate_distance') == source.count('mate_distance') + 1


def test_the_sweep_actually_covers_the_shipped_assemblies():
    """A parametrisation that silently found nothing proves nothing."""
    assert len(shipped_assemblies()) >= 3
