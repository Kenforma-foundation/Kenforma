"""``scripts/check_color_hue_damage.py`` — the laptop scan for Lead.

Flags a ``.kenforma`` whose ``color_hue`` line is the old writer's
output: deleting it and running that writer again rebuilds the file.
Prints the delete-fix. It does not write. A keyword inside a call that
round-trips is optional, not damage.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import check_color_hue_damage as damage  # noqa: E402
from .test_runner_source_readonly import (  # noqa: E402
    LUG,
    LUG_DAMAGED,
    _inject_color_hue_at_b9035b4,
)


INSIDE = (
    "part = Part(\n"
    "    name='widget',\n"
    "    material=Material(color_hue=30.0),\n"
    "    color_hue=180.0,\n"
    ")\n"
)

STRAY_STATEMENT = (
    "color_hue = 180.0,\n"
    "part = Part(\n"
    "    name='widget',\n"
    ")\n"
)

INDENTED_OUTSIDE = (
    "    color_hue = 26.7,\n"
    "part = Part(name='widget')\n"
)

COMMENT_ONLY = (
    "# color_hue = 180.0 was the old insert\n"
    "part = Part(name='widget', color_hue=180.0)\n"
)

OTHER_SYNTAX = (
    "part = Part(\n"
    "    name='widget',\n"
    ")\n"
    "def (\n"
)


def test_a_hue_inside_part_is_clean(tmp_path):
    path = tmp_path / 'ok.kenforma'
    path.write_text(INSIDE, encoding='utf-8')
    finding = damage.inspect_file(path)
    assert not finding.damaged
    assert damage.fix_lines(finding) == []


def test_a_comment_mentioning_color_hue_is_clean(tmp_path):
    path = tmp_path / 'comment.kenforma'
    path.write_text(COMMENT_ONLY, encoding='utf-8')
    finding = damage.inspect_file(path)
    assert not finding.damaged


def test_an_unindented_assignment_is_not_the_writer(tmp_path):
    """The writer always indented. A column-0 ``color_hue = 180.0,``
    is not its output, and deleting it is not the fix."""
    path = tmp_path / 'stray.kenforma'
    path.write_text(STRAY_STATEMENT, encoding='utf-8')
    finding = damage.inspect_file(path)
    assert finding.syntax == ''
    assert finding.stray == []
    assert finding.optional == []
    assert not finding.damaged
    assert damage.fix_lines(finding) == []


def test_decision_5_the_fix_is_the_exact_words(tmp_path):
    """Decision 5: the words a user acts on, pinned exactly.

    A concrete action. The line number is the only identifier in the
    sentence. The file path is the line above the fix, not a name
    inside it.
    """
    path = tmp_path / 'lug-damaged.kenforma'
    path.write_text(LUG_DAMAGED, encoding='utf-8')
    finding = damage.inspect_file(path)
    assert damage.fix_lines(finding) == [
        'Delete line 4.',
        'The colour follows the part name, so the file does not need that line.',
        'The file will not run until that line is gone.',
    ]
    report = damage.format_finding(finding)
    assert report.splitlines()[0] == str(path)
    for line in damage.fix_lines(finding):
        assert f'  {line}' in report.splitlines()


def test_the_kernel_lug_file_is_flagged(tmp_path):
    """The real damage: ``    color_hue = 180.0,`` on its own line
    before a one-line ``Part(...)``, with the sketches still after it."""
    clean = tmp_path / 'lug.kenforma'
    clean.write_text(LUG, encoding='utf-8')
    assert not damage.inspect_file(clean).damaged

    broken = tmp_path / 'lug-damaged.kenforma'
    broken.write_text(LUG_DAMAGED, encoding='utf-8')
    finding = damage.inspect_file(broken)
    assert finding.syntax.startswith('IndentationError')
    assert finding.syntax_line == 4
    assert finding.stray == [(4, '    color_hue = 180.0,')]
    text = damage.format_finding(finding)
    assert 'color_hue outside Part(...) at line 4: color_hue = 180.0,' in text
    assert 'Delete line 4.' in text
    assert 'part name' in text


def test_the_indented_stray_line_does_not_parse(tmp_path):
    path = tmp_path / 'broken.kenforma'
    path.write_text(INDENTED_OUTSIDE, encoding='utf-8')
    finding = damage.inspect_file(path)
    assert finding.syntax.startswith('IndentationError')
    assert finding.stray[0][0] == 1
    text = damage.format_finding(finding)
    assert 'does not parse' in text
    assert 'Delete line 1.' in text
    assert 'will not run' in text


def test_a_syntax_error_without_the_writer_line_is_not_damage(tmp_path):
    """An unrelated syntax error is ``could not check``, not damaged."""
    path = tmp_path / 'other.kenforma'
    path.write_text(OTHER_SYNTAX, encoding='utf-8')
    finding = damage.inspect_file(path)
    assert finding.syntax
    assert finding.stray == []
    assert not finding.damaged
    assert finding.unchecked
    assert damage.fix_lines(finding) == []
    text = damage.format_finding(finding)
    assert 'could not check' in text
    assert 'line 4: def (' in text
    assert 'damaged' not in text

    status, report = damage.check_directory(tmp_path)
    assert status == 0
    assert 'could not check' in report
    assert '0 damaged, 1 could not check' in report


def test_directory_report_and_exit_status(tmp_path):
    (tmp_path / 'ok.kenforma').write_text(INSIDE, encoding='utf-8')
    nested = tmp_path / 'parts'
    nested.mkdir()
    (nested / 'broken.kenforma').write_text(INDENTED_OUTSIDE, encoding='utf-8')
    (tmp_path / 'notes.txt').write_text('color_hue = 1\n', encoding='utf-8')

    status, report = damage.check_directory(tmp_path)
    assert status == 1
    assert 'broken.kenforma' in report
    assert 'ok.kenforma' not in report
    assert 'checked 2 .kenforma file(s), 1 damaged' in report

    clean = tmp_path / 'clean'
    clean.mkdir()
    (clean / 'ok.kenforma').write_text(INSIDE, encoding='utf-8')
    status, report = damage.check_directory(clean)
    assert status == 0
    assert report == 'checked 1 .kenforma file(s), 0 damaged'

    status, report = damage.check_directory(tmp_path / 'missing')
    assert status == 2
    assert 'not a directory' in report


def test_main_accepts_files_and_directories(tmp_path, capsys):
    """Several paths: a file, a directory walked for ``*.kenforma``.

    The same file named twice is checked once. A ``.txt`` inside a
    directory is ignored. A missing path is named, and damage still
    sets the status to 1.
    """
    designs = tmp_path / 'designs'
    nested = designs / 'parts'
    nested.mkdir(parents=True)
    broken = nested / 'broken.kenforma'
    broken.write_text(INDENTED_OUTSIDE, encoding='utf-8')
    (designs / 'notes.txt').write_text('color_hue = 1\n', encoding='utf-8')
    clean = tmp_path / 'ok.kenforma'
    clean.write_text(INSIDE, encoding='utf-8')

    status = damage.main([
        str(broken),
        str(clean),
        str(designs),
        str(tmp_path / 'missing'),
    ])
    out = capsys.readouterr().out
    assert status == 1
    assert 'broken.kenforma' in out
    assert 'notes.txt' not in out
    assert 'not a file or directory' in out
    assert 'checked 2 .kenforma file(s), 1 damaged' in out

    status = damage.main([str(designs / 'notes.txt')])
    out = capsys.readouterr().out
    assert status == 2
    assert 'not a .kenforma file' in out

    status = damage.main([str(tmp_path / 'missing')])
    out = capsys.readouterr().out
    assert status == 2
    assert 'not a file or directory' in out
    assert 'checked 0 .kenforma file(s), 0 damaged' in out


def test_main_prints_the_report(tmp_path, capsys):
    (tmp_path / 'broken.kenforma').write_text(INDENTED_OUTSIDE, encoding='utf-8')
    status = damage.main([str(tmp_path)])
    captured = capsys.readouterr()
    assert status == 1
    assert 'Delete line 1.' in captured.out
    assert captured.err == ''


# The seven shapes the old writer damaged, and the five clean files
# Kernel ran. The damaged text is the writer's own output.

_PAD = 'from kenforma.part import Part\n\n\n'


def _damaged(source: str, hue: float = 180.0) -> str:
    return _inject_color_hue_at_b9035b4(source, hue)


ONE_LINE = _PAD + "part = Part(name='lug')\n"
COMMENTED_ABOVE = _PAD + (
    "# part = Part(name='decoy')\n"
    "part = Part(\n"
    "    name='lug',\n"
    ")\n"
)
IN_STRING = _PAD + (
    'NOTE = "part = Part(name=\'lug\')"\n'
    "part = Part(\n"
    "    name='real',\n"
    ")\n"
)
TWO_PARTS = _PAD + (
    "helper = Part(name='helper')\n"
    "part = Part(\n"
    "    name='lug',\n"
    ")\n"
)
IN_FUNCTION = _PAD + (
    "def build():\n"
    "    part = Part(name='lug')\n"
    "    return part\n"
)
MULTI_LINE = (
    "part = Part(\n"
    "    name='lug',\n"
    "    material=Material.aluminum(),\n"
    ")\n"
)
IN_DOCSTRING = (
    '"""Module.\n'
    "\n"
    "part = Part(name='lug')\n"
    '"""\n'
    "part = Part(\n"
    "    name='real',\n"
    ")\n"
)

CLEAN_MATERIAL = (
    "from kenforma.part import Material, Part\n"
    "\n"
    "\n"
    "mat = Material(name='al', density=2700, color_hue=300.0)\n"
    "part = Part(name='lug', material=mat)\n"
)
CLEAN_VARIABLE = (
    "from kenforma.part import Part\n"
    "\n"
    "\n"
    "color_hue = 200.0\n"
    "part = Part(name='lug', color_hue=color_hue)\n"
)
CLEAN_DICT = (
    "from kenforma.part import Part\n"
    "\n"
    "\n"
    "kw = dict(color_hue=10.0)\n"
    "part = Part(name='lug', **kw)\n"
)
CLEAN_ATTRIBUTE = (
    "from kenforma.part import Part\n"
    "\n"
    "\n"
    "part = Part(name='lug')\n"
    "part.material.color_hue = 10.0\n"
)
CLEAN_COMPARE = (
    "from kenforma.part import Part\n"
    "\n"
    "\n"
    "part = Part(name='lug')\n"
    "assert part.material.color_hue == 42.0\n"
)


def test_the_five_clean_shapes_are_not_flagged(tmp_path):
    """Kernel's false positives. Deleting the flagged line would break
    the file or drop the colour. None of them is the writer's line."""
    shapes = {
        'material.kenforma': CLEAN_MATERIAL,
        'variable.kenforma': CLEAN_VARIABLE,
        'dict.kenforma': CLEAN_DICT,
        'attribute.kenforma': CLEAN_ATTRIBUTE,
        'compare.kenforma': CLEAN_COMPARE,
    }
    for name, source in shapes.items():
        path = tmp_path / name
        path.write_text(source, encoding='utf-8')
        finding = damage.inspect_file(path)
        assert finding.stray == [], name
        assert not finding.damaged, name
        assert damage.fix_lines(finding) == [], name
    status, report = damage.check_paths(list(tmp_path.glob('*.kenforma')))
    assert status == 0
    assert report == 'checked 5 .kenforma file(s), 0 damaged'


def test_the_seven_damaged_shapes(tmp_path):
    """The old writer's output, including the line it put in a docstring.

    one_line, commented_above, in_string and two_parts land on line 4
    and do not parse. in_function lands on line 5 and still parses.
    A multi-line ``Part(...)`` keeps the line inside the call. That
    parses and pins the hue, so it is optional, not damage. A docstring
    that received the line is flagged.
    """
    expect_line_4 = {
        'one_line.kenforma': ONE_LINE,
        'commented_above.kenforma': COMMENTED_ABOVE,
        'in_string.kenforma': IN_STRING,
        'two_parts.kenforma': TWO_PARTS,
    }
    for name, source in expect_line_4.items():
        damaged = _damaged(source)
        path = tmp_path / name
        path.write_text(damaged, encoding='utf-8')
        finding = damage.inspect_file(path)
        assert finding.stray == [(4, '    color_hue = 180.0,')], (
            name, finding.stray, damaged
        )
        assert finding.damaged
        assert 'Delete line 4.' in damage.fix_lines(finding)

    function = _damaged(IN_FUNCTION)
    path = tmp_path / 'in_function.kenforma'
    path.write_text(function, encoding='utf-8')
    finding = damage.inspect_file(path)
    assert finding.syntax == ''
    assert finding.stray == [(5, '    color_hue = 180.0,')], function
    assert 'Delete line 5.' in damage.fix_lines(finding)

    multi = _damaged(MULTI_LINE)
    path = tmp_path / 'multi_line.kenforma'
    path.write_text(multi, encoding='utf-8')
    finding = damage.inspect_file(path)
    assert finding.stray == [], multi
    assert not finding.damaged
    assert finding.optional, multi
    assert damage.fix_lines(finding) == []
    assert 'Delete line' not in damage.format_finding(finding)
    assert (
        'Line 4 is an old automatic colour line. '
        'Deleting it does not change the colour.'
        in damage.format_finding(finding)
    )

    docstring = _damaged(IN_DOCSTRING)
    path = tmp_path / 'in_docstring.kenforma'
    path.write_text(docstring, encoding='utf-8')
    finding = damage.inspect_file(path)
    assert any(text.strip() == 'color_hue = 180.0,' for _, text in finding.stray), (
        docstring, finding.stray
    )
    assert finding.damaged
    assert damage.fix_lines(finding)[0].startswith('Delete line ')
    assert (
        'The colour follows the part name, so the file does not need that line.'
        in damage.fix_lines(finding)
    )


def test_shipped_examples_are_clean():
    """Every example is the author's colour. 70 files, 0 damaged, 0 optional.

    A keyword in the writer's spacing is still the author's hue unless
    it equals the part name's hue. None of the shipped files do.
    The count includes ``examples/micro_turbojet/`` and
    ``examples/gas_turbine_v2/``.
    """
    status, report = damage.check_directory(ROOT / 'examples')
    assert status == 0, report
    assert report == 'checked 70 .kenforma file(s), 0 damaged'
    assert 'optional' not in report
    assert 'Delete line' not in report


# Kernel's must-not-flag files. Each used to match the writer's line
# text. Deleting that line would drop the user's colour.

A1_MATERIAL = """\
from kenforma.part import Material, Part


mat = Material(
    name='al',
    density=2700,
    color_hue = 300.0,
)
part = Part(name='lug', material=mat)
"""

A2_DICT = """\
from kenforma.part import Part


kw = dict(
    color_hue = 10.0,
)
part = Part(name='lug', **kw)
"""

A3_HELPER = """\
from kenforma.part import Part


def make(name, **kw):
    return Part(name=name, **kw)
part = make(
    'lug',
    color_hue = 120.0,
)
"""

TEMPLATE_STRING = """\
TEMPLATE = '''
    color_hue = 180.0,
'''
part = Part(name='lug')
"""

UNRELATED_PARSE = """\
from kenforma.part import Part


kw = dict(
    color_hue = 10.0,
)
part = Part(name='lug', **kw)
def (
"""

EXPLICIT_HUE = (
    "from kenforma.part import Part\n"
    "\n"
    "\n"
    "part = Part(name='lug', color_hue=42.0)\n"
)

OPTIONAL_AT_8 = """\
from kenforma.part import Part


part = Part(
    name='lug',
    units=units,
    material=Material.aluminum(),
)
"""

NESTED_DEF = """\
from kenforma.part import Part


def outer():
    def inner():
        part = Part(name='lug')
        return part
"""

MY_PART = """\
from kenforma.part import Part



part = MyPart(name='lug')
"""

TABBED = """\
from kenforma.part import Part


def build():
\tpart = Part(name='lug')
\treturn part
"""

DOCSTRING_MULTILINE = '''\
"""Example.

part = Part(
    name='lug',
    color_hue = 180.0,
)
"""
part = Part(
    name='real',
)
'''


def _assert_clean(path: Path, source: str) -> None:
    path.write_text(source, encoding='utf-8')
    finding = damage.inspect_file(path)
    assert finding.stray == [], (path.name, finding.stray, source)
    assert finding.optional == [], (path.name, finding.optional)
    assert not finding.damaged, path.name
    assert damage.fix_lines(finding) == [], path.name


def test_keyword_per_line_calls_are_not_flagged(tmp_path):
    """Material, dict and a helper, each with its own ``color_hue = N,``.

    These parse and run. The old line scan said delete them. Doing so
    would replace the user's colour with the name's colour.
    """
    shapes = {
        'material.kenforma': (A1_MATERIAL, 7),
        'dict.kenforma': (A2_DICT, 5),
        'helper.kenforma': (A3_HELPER, 8),
    }
    for name, (source, number) in shapes.items():
        assert source.splitlines()[number - 1].strip().startswith('color_hue =')
        _assert_clean(tmp_path / name, source)
    status, report = damage.check_paths(list(tmp_path.glob('*.kenforma')))
    assert status == 0
    assert report == 'checked 3 .kenforma file(s), 0 damaged'


def test_a_string_constant_holding_the_line_is_not_flagged(tmp_path):
    path = tmp_path / 'template.kenforma'
    _assert_clean(path, TEMPLATE_STRING)
    assert damage.inspect_file(path).syntax == ''


def test_an_unrelated_parse_error_with_the_dict_line_is_not_damage(tmp_path):
    """The dict keyword is not the writer's insert. The syntax error
    stays ``could not check``, not ``Delete line 5``."""
    path = tmp_path / 'broken.kenforma'
    path.write_text(UNRELATED_PARSE, encoding='utf-8')
    assert UNRELATED_PARSE.splitlines()[4].strip().startswith('color_hue =')
    finding = damage.inspect_file(path)
    assert finding.syntax
    assert finding.stray == []
    assert finding.optional == []
    assert not finding.damaged
    assert finding.unchecked
    text = damage.format_finding(finding)
    assert 'could not check' in text
    assert f'line {finding.syntax_line}: ' in text
    line = UNRELATED_PARSE.splitlines()[finding.syntax_line - 1]
    assert line in text
    assert 'Delete line' not in text
    assert 'will not run' not in text
    status, report = damage.check_directory(tmp_path)
    assert status == 0
    assert '0 damaged, 1 could not check' in report


def test_round_one_fixtures_and_clean_originals_are_not_flagged(tmp_path):
    """The 5 false positives, the other round-one fixtures, and the 8
    clean originals the writer was given. None of them is damage."""
    nine = {
        'material.kenforma': CLEAN_MATERIAL,
        'variable.kenforma': CLEAN_VARIABLE,
        'dict.kenforma': CLEAN_DICT,
        'attribute.kenforma': CLEAN_ATTRIBUTE,
        'compare.kenforma': CLEAN_COMPARE,
        'inside.kenforma': INSIDE,
        'comment.kenforma': COMMENT_ONLY,
        'lug.kenforma': LUG,
        'explicit.kenforma': EXPLICIT_HUE,
    }
    eight = {
        'one_line.kenforma': ONE_LINE,
        'commented_above.kenforma': COMMENTED_ABOVE,
        'in_string.kenforma': IN_STRING,
        'two_parts.kenforma': TWO_PARTS,
        'in_function.kenforma': IN_FUNCTION,
        'multi_line.kenforma': MULTI_LINE,
        'in_docstring.kenforma': IN_DOCSTRING,
        'explicit_original.kenforma': EXPLICIT_HUE,
    }
    for name, source in {**nine, **eight}.items():
        _assert_clean(tmp_path / name, source)


def test_writer_variants_tabs_crlf_hues_nested_and_mypart(tmp_path):
    """Tabs, CRLF, other hues, an 8-space nested def and ``MyPart(``.

    Each file is the old writer's own output.
    """
    for hue in (0.0, 5.0, 123.4, 359.9):
        text = _damaged(ONE_LINE, hue)
        path = tmp_path / f'hue-{hue}.kenforma'
        path.write_text(text, encoding='utf-8')
        finding = damage.inspect_file(path)
        assert finding.stray == [(4, f'    color_hue = {hue:.1f},')], (
            hue, finding.stray, text
        )
        assert 'Delete line 4.' in damage.fix_lines(finding)

    crlf = _damaged(ONE_LINE).replace('\n', '\r\n')
    path = tmp_path / 'crlf.kenforma'
    path.write_bytes(crlf.encode('utf-8'))
    finding = damage.inspect_file(path)
    assert finding.stray == [(4, '    color_hue = 180.0,')], finding.stray
    assert finding.damaged

    nested = _damaged(NESTED_DEF)
    path = tmp_path / 'nested.kenforma'
    path.write_text(nested, encoding='utf-8')
    finding = damage.inspect_file(path)
    assert finding.stray == [(6, '    color_hue = 180.0,')], (finding.stray, nested)
    assert 'Delete line 6.' in damage.fix_lines(finding)

    wrapped = _damaged(MY_PART)
    path = tmp_path / 'mypart.kenforma'
    path.write_text(wrapped, encoding='utf-8')
    finding = damage.inspect_file(path)
    assert finding.stray == [(5, '    color_hue = 180.0,')], (finding.stray, wrapped)
    assert 'Delete line 5.' in damage.fix_lines(finding)

    tabbed = _damaged(TABBED)
    path = tmp_path / 'tabs.kenforma'
    path.write_text(tabbed, encoding='utf-8')
    finding = damage.inspect_file(path)
    assert finding.damaged, tabbed
    assert finding.stray, tabbed
    assert any(text.strip() == 'color_hue = 180.0,' for _, text in finding.stray)
    assert damage.fix_lines(finding)[0].startswith('Delete line ')


def test_an_in_call_insert_at_line_8_is_optional(tmp_path):
    """The harmless multi-line insert. It parses and pins the hue."""
    text = _damaged(OPTIONAL_AT_8)
    path = tmp_path / 'optional.kenforma'
    path.write_text(text, encoding='utf-8')
    finding = damage.inspect_file(path)
    assert finding.syntax == ''
    assert finding.stray == []
    assert finding.optional == [(8, '    color_hue = 180.0,')], (finding.optional, text)
    assert not finding.damaged
    report = damage.format_finding(finding)
    assert (
        'Line 8 is an old automatic colour line. '
        'Deleting it does not change the colour.'
        in report
    )
    assert 'Delete line' not in report
    status, summary = damage.check_directory(tmp_path)
    assert status == 0
    assert '0 damaged' in summary
    assert '1 optional' in summary


def test_in_call_line_is_optional_only_for_the_name_hue(tmp_path):
    """The writer's value for the part name is optional. Another value
    in the same place is the author's colour and is not reported."""
    from kenforma.color.oklch import random_part_hue

    name = 'bolt_3_8_16'
    hue = f'{random_part_hue(name):.1f}'
    assert hue == '51.3'
    source = (
        'from kenforma.part import Part\n'
        '\n'
        '\n'
        'part = Part(\n'
        f"    name='{name}',\n"
        '    units=units,\n'
        '    material=Material.aluminum(),\n'
        ')\n'
    )
    matching = _damaged(source, float(hue))
    path = tmp_path / 'name-hue.kenforma'
    path.write_text(matching, encoding='utf-8')
    finding = damage.inspect_file(path)
    assert finding.stray == []
    assert finding.optional == [(8, f'    color_hue = {hue},')], matching
    report = damage.format_finding(finding)
    assert (
        'Line 8 is an old automatic colour line. '
        'Deleting it does not change the colour.'
        in report
    )
    assert 'Delete line' not in report

    authored = _damaged(source, 220.0)
    path = tmp_path / 'authored.kenforma'
    path.write_text(authored, encoding='utf-8')
    finding = damage.inspect_file(path)
    assert finding.stray == []
    assert finding.optional == []
    assert not finding.damaged
    report = damage.format_finding(finding)
    assert damage.optional_lines(finding) == []
    assert 'automatic colour' not in report
    assert 'Delete line' not in report
    status, summary = damage.check_paths([path])
    assert status == 0
    assert summary == 'checked 1 .kenforma file(s), 0 damaged'


def test_vendored_hue_matches_the_runner():
    """The script's blake2b copy is ``random_part_hue`` for a part name.

    A few hundred names, plus empty-ish, unicode and long ones. Drift
    here means the checker and the runner disagree about the colour.
    """
    from kenforma.color.oklch import random_part_hue

    names = [
        '',
        ' ',
        '  ',
        'a',
        'f',
        'lug',
        'bolt_3_8_16',
        'oring_piston',
        'mount_plate',
        'turbine_vane',
        'M8x30_hex_bolt',
        'starfighter_fuselage',
        '名前',
        'café',
        'Δ',
        'emoji-🔧',
        "quote'name",
        'name with spaces',
        'a\n',
        'x' * 10_000,
    ]
    names.extend(f'part-{i}' for i in range(200))
    names.extend(f'n{i:04d}-α' for i in range(100))
    for name in names:
        copied = damage._random_part_hue_b9035b4(name)
        live = random_part_hue(name)
        assert copied == live, (name, copied, live)
        assert f'{copied:.1f}' == f'{live:.1f}'
    script = (ROOT / 'scripts' / 'check_color_hue_damage.py').read_text(
        encoding='utf-8',
    )
    assert 'import kenforma' not in script
    assert 'from kenforma' not in script


def test_the_script_runs_when_kenforma_is_not_importable(tmp_path):
    """No repo on ``PYTHONPATH``, no site-packages, cwd outside the tree.

    A clean example exits 0. A damaged file exits 1 with the delete
    line, and neither prints a traceback.
    """
    script = ROOT / 'scripts' / 'check_color_hue_damage.py'
    clean = tmp_path / 'bolt.kenforma'
    clean.write_text(
        (ROOT / 'examples' / 'bolt.kenforma').read_text(encoding='utf-8'),
        encoding='utf-8',
    )
    broken = tmp_path / 'lug-damaged.kenforma'
    broken.write_text(LUG_DAMAGED, encoding='utf-8')
    env = os.environ.copy()
    env.pop('PYTHONPATH', None)
    env.pop('PYTHONSAFEPATH', None)
    cmd = [sys.executable, '-I', '-S', str(script)]

    clean_run = subprocess.run(
        [*cmd, str(clean)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )
    assert clean_run.returncode == 0, clean_run.stderr
    assert 'Traceback' not in clean_run.stdout
    assert 'Traceback' not in clean_run.stderr
    assert 'ModuleNotFoundError' not in clean_run.stderr
    assert clean_run.stdout.strip() == 'checked 1 .kenforma file(s), 0 damaged'

    broken_run = subprocess.run(
        [*cmd, str(broken)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )
    assert broken_run.returncode == 1, broken_run.stderr
    assert 'Traceback' not in broken_run.stdout
    assert 'Traceback' not in broken_run.stderr
    assert 'ModuleNotFoundError' not in broken_run.stdout
    assert 'ModuleNotFoundError' not in broken_run.stderr
    assert 'Delete line 4.' in broken_run.stdout
    assert (
        'The colour follows the part name, so the file does not need that line.'
        in broken_run.stdout
    )


def test_a_docstring_part_example_is_the_accepted_limit(tmp_path):
    """A docstring ``Part(`` example with the writer's line in place is
    indistinguishable from damage. The module docstring says so."""
    path = tmp_path / 'doc.kenforma'
    path.write_text(DOCSTRING_MULTILINE, encoding='utf-8')
    finding = damage.inspect_file(path)
    assert finding.damaged, DOCSTRING_MULTILINE
    assert finding.stray
    assert 'Delete line' in damage.format_finding(finding)
    script = (ROOT / 'scripts' / 'check_color_hue_damage.py').read_text(encoding='utf-8')
    assert 'indistinguishable' in script
    assert 'renaming a part changes its colour' in script


def test_shipped_drawings_parse():
    """Drawings are not .kenforma; the runner did not inject into them.

    Confirmed here so a later syntax error in ``drawings/`` is still
    a test failure. A module-level ``color_hue`` assignment would be
    one too.
    """
    drawings = sorted((ROOT / 'drawings').glob('*'))
    assert drawings
    for path in drawings:
        if path.suffix not in {'.kendraw', '.kenforma'}:
            continue
        source = path.read_text(encoding='utf-8')
        ast.parse(source)
        assert damage.stray_color_hue_lines(source) == []
