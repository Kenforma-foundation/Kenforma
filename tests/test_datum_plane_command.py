"""Palette row for an angled datum plane. Plain tier: no Qt widget."""

from __future__ import annotations

import ast
from pathlib import Path

from kenforma.ui.command_palette import _trigger_for
from kenforma.ui.datum_plane_emit import (
    DATUM_PLANE_LINE,
    PART_REFUSAL,
    insert_datum_plane_line,
)
from kenforma.ui.new_document import BLANK_PART_SOURCE
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import PALETTE_COMMANDS
from kenforma.ui.sketch_emit import SourceEdit


def _edit(source: str) -> SourceEdit:
    got = insert_datum_plane_line(source)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


def test_palette_row_inserts_the_through_axis_call():
    row = next(cmd for cmd in PALETTE_COMMANDS if cmd.key == 'datum_plane')
    assert row.title == 'Datum plane'
    assert row.group == 'Features'
    assert DATUM_PLANE_LINE == (
        "part.plane_through_axis(part.axis.Z, 30 * degree, name='Datum_1')"
    )

    class _Window:
        def _insert_datum_plane(self):
            return None

    trigger = _trigger_for(_Window(), row)
    assert trigger.__func__.__name__ == '_insert_datum_plane'
    source = Path('kenforma/ui/mainwindow.py').read_text(encoding='utf-8')
    assert 'def _insert_datum_plane' in source
    assert 'insert_datum_plane_line' in source


def test_default_document_is_the_spec_line():
    got = _edit(BLANK_PART_SOURCE)
    expected = BLANK_PART_SOURCE.replace(
        'from kenforma.units import UnitSystem\n',
        'from kenforma.units import UnitSystem, degree\n',
    )
    expected += (
        "\npart.plane_through_axis(part.axis.Z, 30 * degree, name='Datum_1')\n"
    )
    assert got.text == expected
    assert got.summary == 'Placed datum plane Datum_1'


def test_a_part_named_bracket_uses_that_name():
    source = (
        'from kenforma.units import degree\n'
        'from kenforma.part import Part\n'
        '\n'
        "bracket = Part('Bracket')\n"
    )
    got = _edit(source)
    assert got.text == (
        'from kenforma.units import degree\n'
        'from kenforma.part import Part\n'
        '\n'
        "bracket = Part('Bracket')\n"
        '\n'
        "bracket.plane_through_axis(bracket.axis.Z, 30 * degree, "
        "name='Datum_1')\n"
    )


def test_a_deg_file_keeps_deg():
    source = (
        'from kenforma.units import deg\n'
        'from kenforma.part import Part\n'
        '\n'
        "part = Part('Part')\n"
    )
    got = _edit(source)
    assert got.text == (
        'from kenforma.units import deg\n'
        'from kenforma.part import Part\n'
        '\n'
        "part = Part('Part')\n"
        '\n'
        "part.plane_through_axis(part.axis.Z, 30 * deg, name='Datum_1')\n"
    )


def test_a_radian_file_keeps_radian():
    source = (
        'from kenforma.units import radian\n'
        'from kenforma.part import Part\n'
        '\n'
        "part = Part('Part')\n"
    )
    got = _edit(source)
    assert got.text == (
        'from kenforma.units import radian\n'
        'from kenforma.part import Part\n'
        '\n'
        "part = Part('Part')\n"
        '\n'
        "part.plane_through_axis(part.axis.Z, 30 * radian, name='Datum_1')\n"
    )


def test_a_second_insert_writes_datum_2():
    first = _edit(BLANK_PART_SOURCE)
    second = _edit(first.text)
    assert second.text == (
        first.text
        + "\npart.plane_through_axis(part.axis.Z, 30 * degree, "
        "name='Datum_2')\n"
    )


def test_a_main_block_stays_after_the_call():
    source = (
        'from kenforma.units import degree\n'
        'from kenforma.part import Part\n'
        '\n'
        "part = Part('Part')\n"
        '\n'
        "if __name__ == '__main__':\n"
        "    print('run')\n"
    )
    got = _edit(source)
    assert got.text == (
        'from kenforma.units import degree\n'
        'from kenforma.part import Part\n'
        '\n'
        "part = Part('Part')\n"
        '\n'
        "part.plane_through_axis(part.axis.Z, 30 * degree, name='Datum_1')\n"
        '\n'
        "if __name__ == '__main__':\n"
        "    print('run')\n"
    )


def test_no_part_refuses_and_the_buffer_stays():
    source = (
        'from kenforma.assembly import Assembly\n'
        '\n'
        "asm = Assembly('Asm')\n"
    )
    got = insert_datum_plane_line(source)
    assert isinstance(got, Refusal)
    assert PART_REFUSAL == (
        'Datum planes belong on a part. Open the part, then place one.'
    )
    assert str(got) == (
        'Datum planes belong on a part. Open the part, then place one.'
    )
    written = source if isinstance(got, Refusal) else got.text
    assert written == source
