"""
tests/test_ui_insert_part_source.py
===================================
The source Insert part… writes, and the undo / Esc contract.

No Qt. ``replace_spans`` is exercised on a tiny buffer that matches
``KenformaEditor.replace_spans``: one batch, one undo step,
``setText`` is never the writer.
"""

from __future__ import annotations

import ast

from kenforma.ui.insert_part import (
    INSERT_LABEL, NEW_PART_LABEL, HostSlot, InsertPlan, NewPartPlan,
    apply_insert, apply_new_part, dest_exists_refusal,
    existing_instance_names, first_sketch_plane_expr, insert_assign,
    mint_instance_names, mint_part_stem, new_part_assign, plan_insert,
    planned_instance_name, sanitize_instance_stem, write_insert,
    write_new_part,
)
from kenforma.ui.picking import Refusal


ASSEMBLY = """\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem

units = UnitSystem('mm', 'degree')
assy = Assembly(name='stack', units=units)
housing_1 = assy.insert('housing.kenforma', name='housing_1')
"""

NO_INSERTS = """\
from kenforma.assembly import Assembly
assy = Assembly(name='empty')
"""

PART = """\
from kenforma.part import Part
part = Part(name='box')
"""

BROKEN = 'assembly = Assembly(\n'


class Buffer:
    """One-span writer with a single undo stack. Not QScintilla."""

    def __init__(self, text: str):
        self._text = text
        self.undo: list[tuple[str, str, str]] = []
        self.set_text_calls = 0
        self.replace_calls = 0

    def text(self) -> str:
        return self._text

    def setText(self, text: str) -> None:
        self.set_text_calls += 1
        self._text = text
        self.undo.clear()

    def replace_spans(self, edits, *, label, source_undo=None):
        self.replace_calls += 1
        before = self._text
        changing = []
        for start, end, expected, replacement in edits:
            if before[start:end] != expected:
                return 'The code at that span changed. Nothing was written.'
            if expected != replacement:
                changing.append((start, end, expected, replacement))
        if not changing:
            return None
        text = before
        for start, end, _expected, replacement in sorted(
                changing, key=lambda e: e[0], reverse=True):
            text = text[:start] + replacement + text[end:]
        self._text = text
        self.undo.append((label, before, text))
        if source_undo is not None:
            source_undo.append((label, before, text))
        return None

    def undo_once(self) -> None:
        _label, before, after = self.undo.pop()
        assert self._text == after
        self._text = before


def test_insert_two_existing_parts_round_trip():
    names = mint_instance_names(
        'bracket', 2, existing_instance_names(ASSEMBLY))
    got = apply_insert(
        ASSEMBLY, rel_path='bracket.kenforma', names=names)
    assert not isinstance(got, Refusal)
    assert got.names == ('bracket_1', 'bracket_2')
    assert got.label == INSERT_LABEL
    assert insert_assign('assy', 'bracket.kenforma', 'bracket_1') in got.text
    assert insert_assign('assy', 'bracket.kenforma', 'bracket_2') in got.text
    assert got.text.index('housing_1') < got.text.index('bracket_1')
    assert got.text.index('bracket_1') < got.text.index('bracket_2')
    expected = (
        ASSEMBLY.rstrip() + '\n'
        + "bracket_1 = assy.insert('bracket.kenforma', name='bracket_1')\n"
        + "bracket_2 = assy.insert('bracket.kenforma', name='bracket_2')\n"
    )
    assert got.text == expected
    assert 'set_pose' not in got.text
    assert 'translate' not in got.text.split('bracket_1')[-1]


def test_uses_the_authors_assembly_name():
    got = apply_insert(
        NO_INSERTS, rel_path='bracket.kenforma', names=['bracket_1'])
    assert not isinstance(got, Refusal)
    assert "bracket_1 = assy.insert('bracket.kenforma', name='bracket_1')" in (
        got.text)
    assert 'assembly.insert' not in got.text


def test_insert_sanitizes_stem_to_identifier():
    cases = (
        ('my-bracket', 'my_bracket_1'),
        ('2x4', 'part_2x4_1'),
        ('class', 'part_class_1'),
    )
    for stem, expected in cases:
        assert sanitize_instance_stem(stem) == expected.rsplit('_', 1)[0]
        names = mint_instance_names(stem, 1, [])
        assert names == [expected]
        got = apply_insert(
            NO_INSERTS, rel_path=f'{stem}.kenforma', names=names)
        assert not isinstance(got, Refusal)
        ast.parse(got.text)
        assert insert_assign('assy', f'{stem}.kenforma', expected) in got.text


def test_insert_skips_names_from_bare_insert_calls():
    source = (
        "from kenforma.assembly import Assembly\n"
        "assy = Assembly(name='stack')\n"
        "assy.insert('housing.kenforma', name='bracket_1')\n"
    )
    taken = existing_instance_names(source)
    assert 'bracket_1' in taken
    names = mint_instance_names('bracket', 1, taken)
    assert names == ['bracket_2']
    got = apply_insert(source, rel_path='bracket.kenforma', names=names)
    assert not isinstance(got, Refusal)
    assert got.names == ('bracket_2',)
    assert source.index("assy.insert('housing.kenforma'") < (
        got.text.index('bracket_2'))
    assert insert_assign(
        'assy', 'bracket.kenforma', 'bracket_2') in got.text
    ast.parse(got.text)


def test_skips_a_name_already_bound():
    source = ASSEMBLY + (
        "bracket_1 = assy.insert('bracket.kenforma', name='bracket_1')\n")
    names = mint_instance_names(
        'bracket', 1, existing_instance_names(source))
    got = apply_insert(source, rel_path='bracket.kenforma', names=names)
    assert got.names == ('bracket_2',)
    assert "name='bracket_2'" in got.text


def test_unparsed_file_refuses_and_writes_nothing():
    got = apply_insert(
        BROKEN, rel_path='bracket.kenforma', names=['bracket_1'])
    assert isinstance(got, Refusal)
    assert 'does not parse' in got.fix


def test_part_file_refuses():
    got = apply_insert(
        PART, rel_path='bracket.kenforma', names=['bracket_1'])
    assert isinstance(got, Refusal)
    assert got.message == 'This file has no Assembly to add a part to.'


def test_esc_leaves_the_file_byte_identical(tmp_path):
    asm = tmp_path / 'stack.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    buf = Buffer(ASSEMBLY)
    got = write_insert(buf, None, assembly_path=str(asm))
    assert got is None
    assert buf.text() == ASSEMBLY
    assert buf.replace_calls == 0
    assert buf.set_text_calls == 0
    assert buf.undo == []


def test_one_replace_spans_is_one_undo(tmp_path):
    asm = tmp_path / 'stack.kenforma'
    part = tmp_path / 'bracket.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    part.write_text("from kenforma.part import Part\npart = Part(name='b')\n", encoding='utf-8')
    buf = Buffer(ASSEMBLY)
    plan = InsertPlan(path=str(part), count=2)
    got = write_insert(buf, plan, assembly_path=str(asm))
    assert not isinstance(got, Refusal)
    assert got is not None
    assert buf.replace_calls == 1
    assert buf.set_text_calls == 0
    assert [label for label, _b, _a in buf.undo] == [INSERT_LABEL]
    after = buf.text()
    assert "bracket_1 = assy.insert('bracket.kenforma', name='bracket_1')" in after
    assert "bracket_2 = assy.insert('bracket.kenforma', name='bracket_2')" in after
    buf.undo_once()
    assert buf.text() == ASSEMBLY


def test_self_insert_refuses(tmp_path):
    asm = tmp_path / 'stack.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    buf = Buffer(ASSEMBLY)
    got = write_insert(
        buf, InsertPlan(path=str(asm), count=1),
        assembly_path=str(asm))
    assert isinstance(got, Refusal)
    assert got.message == 'That file is this assembly. Pick a part.'
    assert buf.text() == ASSEMBLY


def test_plan_insert_mints_relative_path(tmp_path):
    asm = tmp_path / 'stack.kenforma'
    part = tmp_path / 'bracket.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    part.write_text("from kenforma.part import Part\npart = Part(name='b')\n", encoding='utf-8')
    got = plan_insert(
        ASSEMBLY, InsertPlan(path=str(part), count=1),
        assembly_path=str(asm))
    assert not isinstance(got, Refusal)
    assert "assy.insert('bracket.kenforma', name='bracket_1')" in got.text


def test_count_out_of_range_refuses(tmp_path):
    asm = tmp_path / 'stack.kenforma'
    part = tmp_path / 'bracket.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    part.write_text("from kenforma.part import Part\npart = Part(name='b')\n", encoding='utf-8')
    got = plan_insert(
        ASSEMBLY, InsertPlan(path=str(part), count=100),
        assembly_path=str(asm))
    assert isinstance(got, Refusal)
    assert got.message == 'Insert between 1 and 99 instances.'


def test_new_part_face_round_trip():
    slot = HostSlot('housing_1', 'Boss1.top', 'face')
    got = apply_new_part(
        ASSEMBLY, rel_path='cover.kenforma', name='cover_1',
        context=slot.as_context())
    assert not isinstance(got, Refusal)
    assert got.label == NEW_PART_LABEL
    assert got.names == ('cover_1',)
    assert got.summary == 'Inserted cover_1 on housing_1 › Boss1.top.'
    expected = (
        "cover_1 = assy.insert(\n"
        "    'cover.kenforma',\n"
        "    name='cover_1',\n"
        "    context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},\n"
        ")"
    )
    assert expected in got.text
    assert got.text.index('housing_1 = assy.insert') < got.text.index(
        'cover_1 = assy.insert')
    assert first_sketch_plane_expr('part', slot) in (
        "part.plane_from_face(context['sketch_plane'], name='sketch_plane')")


def test_new_part_zero_slots_is_one_line():
    got = apply_new_part(
        ASSEMBLY, rel_path='cover.kenforma', name='cover_1')
    assert not isinstance(got, Refusal)
    assert new_part_assign(
        'assy', 'cover.kenforma', 'cover_1') in got.text
    assert 'context=' not in got.text
    assert got.summary == 'Inserted cover_1.'


def test_new_part_esc_and_undo_leave_file(tmp_path):
    asm = tmp_path / 'stack.kenforma'
    dest = tmp_path / 'cover.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    buf = Buffer(ASSEMBLY)
    assert write_new_part(buf, None, assembly_path=str(asm)) is None
    assert buf.text() == ASSEMBLY
    assert buf.replace_calls == 0
    assert not dest.exists()

    plan = NewPartPlan(name='cover', path=str(dest))
    got = write_new_part(buf, plan, assembly_path=str(asm))
    assert not isinstance(got, Refusal)
    assert buf.replace_calls == 1
    assert buf.set_text_calls == 0
    assert [label for label, _b, _a in buf.undo] == [NEW_PART_LABEL]
    assert dest.is_file()
    child = dest.read_text(encoding='utf-8')
    assert "name     = 'cover'" in child
    assert '# Classification: UNCONTROLLED' in child
    buf.undo_once()
    assert buf.text() == ASSEMBLY
    assert dest.is_file()


def test_new_part_refuses_non_template_overwrite(tmp_path):
    dest = tmp_path / 'cover.kenforma'
    dest.write_text(PART, encoding='utf-8')
    got = dest_exists_refusal(dest)
    assert isinstance(got, Refusal)
    assert got.message == 'cover.kenforma already exists. Pick another name.'


def test_new_part_datum_first_sketch_form():
    slot = HostSlot('housing_1', 'XY_plane', 'plane')
    assert first_sketch_plane_expr('part', slot) == (
        "part.XY_plane, name='sketch_plane'")


def test_first_sketch_emit_writes_context_form():
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui.new_document import blank_part_source
    from kenforma.ui.sketch_emit import open_sketch
    from kenforma.ui.sketch_on_plane import SketchOnPlane

    source = blank_part_source('cover')
    frame = sketch_plane_frame('XY')
    placed = SketchOnPlane(
        identifier='Boss1.top', frame=frame, kind='face',
        context_slot='sketch_plane')
    got = open_sketch(source, placed)
    assert not isinstance(got, Refusal)
    assert (
        "@part.sketch(part.plane_from_face(context['sketch_plane'], "
        "name='sketch_plane'))"
    ) in got.text
    assert 'def sketch(sk):' in got.text


def test_insert_undo_insert_again_reuses_Part_stem(tmp_path):
    asm = tmp_path / 'stack.kenforma'
    dest = tmp_path / 'Part.kenforma'
    asm.write_text(NO_INSERTS, encoding='utf-8')
    buf = Buffer(NO_INSERTS)
    plan = NewPartPlan(name='Part', path=str(dest))
    got = write_new_part(buf, plan, assembly_path=str(asm))
    assert not isinstance(got, Refusal)
    assert dest.is_file()
    assert "Part_1 = assy.insert('Part.kenforma'" in buf.text()
    buf.undo_once()
    assert buf.text() == NO_INSERTS
    assert dest.is_file()
    assert mint_part_stem(tmp_path) == 'Part'
    again = NewPartPlan(
        name=mint_part_stem(tmp_path), path=str(dest))
    got = write_new_part(buf, again, assembly_path=str(asm))
    assert not isinstance(got, Refusal)
    assert got.names == ('Part_1',)
    assert "Part_1 = assy.insert('Part.kenforma'" in buf.text()
    assert not (tmp_path / 'Part_2.kenforma').exists()


def test_write_new_part_uses_planned_instance_name(tmp_path):
    asm = tmp_path / 'stack.kenforma'
    dest = tmp_path / 'cover.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    buf = Buffer(ASSEMBLY)
    inst = planned_instance_name(
        dest.stem, buf.text(), existing_instance_names(ASSEMBLY))
    assert inst == 'cover_1'
    plan = NewPartPlan(
        name='cover', path=str(dest), instance=inst)
    got = write_new_part(buf, plan, assembly_path=str(asm))
    assert not isinstance(got, Refusal)
    assert got.names == ('cover_1',)
    assert "name='cover_1'" in buf.text()


def test_opening_the_child_commits_the_insert(tmp_path):
    """save + setText (open child) wipes undo; the insert stays on disk."""
    asm = tmp_path / 'stack.kenforma'
    dest = tmp_path / 'cover.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    buf = Buffer(ASSEMBLY)
    plan = NewPartPlan(name='cover', path=str(dest))
    got = write_new_part(buf, plan, assembly_path=str(asm))
    assert not isinstance(got, Refusal)
    asm.write_text(buf.text(), encoding='utf-8')
    buf.setText(dest.read_text(encoding='utf-8'))
    assert buf.undo == []
    buf.setText(asm.read_text(encoding='utf-8'))
    assert buf.undo == []
    assert "cover_1 = assy.insert('cover.kenforma'" in buf.text()
    assert dest.is_file()


SNAPSHOT_HOUSING = """\
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material

units = UnitSystem('mm', 'degree')
part = Part(name='Housing', units=units, material=Material.aluminum())
"""

SNAPSHOT_ASSEMBLY = """\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem

units = UnitSystem('mm', 'degree')
assy = Assembly(name='stack', units=units)
housing_1 = assy.insert('housing.kenforma', name='housing_1')
"""


def test_write_new_part_writes_no_pose_line(tmp_path):
    from kenforma.assembly import Assembly
    from kenforma.units import UnitSystem, degree, mm

    housing = tmp_path / 'housing.kenforma'
    asm_path = tmp_path / 'stack.kenforma'
    dest = tmp_path / 'cover.kenforma'
    housing.write_text(SNAPSHOT_HOUSING, encoding='utf-8')
    asm_path.write_text(SNAPSHOT_ASSEMBLY, encoding='utf-8')
    live = Assembly(
        name='stack', units=UnitSystem('mm', 'degree'), base_path=tmp_path)
    host = live.insert('housing.kenforma', name='housing_1')
    host.set_pose(12.0 * mm, 0.0 * mm, 0.0 * mm,
                  0.0 * degree, 0.0 * degree, 15.0 * degree)
    live.solve()
    buf = Buffer(SNAPSHOT_ASSEMBLY)
    plan = NewPartPlan(
        name='cover', path=str(dest),
        slot=HostSlot('housing_1', 'XY_plane', 'plane'),
        instance='cover_1')
    got = write_new_part(
        buf, plan, assembly_path=str(asm_path),
        assembly=live, dirty=False)
    assert not isinstance(got, Refusal)
    assert "cover_1 = assy.insert(" in got.text
    assert "context={'sketch_plane': ('housing_1', 'XY_plane', 'plane')}" in (
        got.text)
    assert 'set_pose' not in got.text
    assert 'host-snapshot' not in got.text


STANDALONE_REFUSAL = (
    'This part was authored in an assembly. '
    'Open the assembly to rebuild it.'
)


def test_insert_first_stroke_run_has_no_traceback(tmp_path):
    """Insert new part → first stroke → Run: no NameError traceback.

    The child either rebuilds from the host snapshot plane or refuses
    with the design-doc sentence. A raw traceback is never the product.
    """
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui.runner import run_editor_buffer
    from kenforma.ui.sketch_emit import apply_line
    from kenforma.ui.sketch_on_plane import SketchOnPlane

    asm = tmp_path / 'stack.kenforma'
    dest = tmp_path / 'cover.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    buf = Buffer(ASSEMBLY)
    slot = HostSlot('housing_1', 'Boss1.top', 'face')
    plan = NewPartPlan(
        name='cover', path=str(dest), slot=slot, instance='cover_1')
    got = write_new_part(buf, plan, assembly_path=str(asm))
    assert not isinstance(got, Refusal)
    assert dest.is_file()

    placed = SketchOnPlane(
        identifier='Boss1.top', frame=sketch_plane_frame('XY'),
        kind='face', context_slot='sketch_plane')
    stroked = apply_line(
        dest.read_text(encoding='utf-8'), placed,
        (0.01, 0.0), (0.03, 0.02))
    assert not isinstance(stroked, Refusal)
    assert (
        "part.plane_from_face(context['sketch_plane'], "
        "name='sketch_plane')"
    ) in stroked.text
    dest.write_text(stroked.text, encoding='utf-8')

    result = run_editor_buffer(stroked.text, file_path=str(dest))
    blob = '\n'.join([
        *(result.errors or ()),
        result.exception or '',
    ])
    assert 'Traceback' not in blob
    assert 'NameError' not in blob
    assert not result.exception
    resolved = bool(result.success and result.part is not None)
    refused = STANDALONE_REFUSAL in (result.errors or [])
    assert resolved or refused
    if refused:
        assert result.errors == [STANDALONE_REFUSAL]


def test_insert_first_snapped_stroke_run_has_no_traceback(tmp_path):
    """Insert new part → Snap-on first stroke → Run: context plane, no KeyError.

    The snap writer must honour ``placed.context_slot``. Writing
    ``plane_from_face('Boss1.top')`` is the merge regression.
    """
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui.runner import run_editor_buffer
    from kenforma.ui.sketch_draw import SketchStroke
    from kenforma.ui.sketch_on_plane import SketchOnPlane
    from kenforma.ui.sketch_snap import apply_snapped_stroke

    asm = tmp_path / 'stack.kenforma'
    dest = tmp_path / 'cover.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    buf = Buffer(ASSEMBLY)
    slot = HostSlot('housing_1', 'Boss1.top', 'face')
    plan = NewPartPlan(
        name='cover', path=str(dest), slot=slot, instance='cover_1')
    got = write_new_part(buf, plan, assembly_path=str(asm))
    assert not isinstance(got, Refusal)
    assert dest.is_file()

    placed = SketchOnPlane(
        identifier='Boss1.top', frame=sketch_plane_frame('XY'),
        kind='face', context_slot='sketch_plane')
    stroked = apply_snapped_stroke(
        dest.read_text(encoding='utf-8'), placed,
        SketchStroke('line', (0.01, 0.0), (0.03, 0.02)))
    assert not isinstance(stroked, Refusal)
    assert "plane_from_face('Boss1.top')" not in stroked.text
    assert (
        "part.plane_from_face(context['sketch_plane'], "
        "name='sketch_plane')"
    ) in stroked.text
    dest.write_text(stroked.text, encoding='utf-8')

    result = run_editor_buffer(stroked.text, file_path=str(dest))
    blob = '\n'.join([
        *(result.errors or ()),
        result.exception or '',
    ])
    assert 'Traceback' not in blob
    assert 'NameError' not in blob
    assert 'KeyError' not in blob
    assert not result.exception
    resolved = bool(result.success and result.part is not None)
    refused = STANDALONE_REFUSAL in (result.errors or [])
    assert resolved or refused
    if refused:
        assert result.errors == [STANDALONE_REFUSAL]


def test_insert_first_origin_snap_writes_coincident(tmp_path):
    """Snap on → Insert new part → first stroke snapped to the origin.

    The window keeps the coincident only when the link check defines
    ``context`` (a DOF-only stand-in; not the live host handle). A
    raw NameError used to land in the status bar and drop the relation.
    """
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui.sketch_draw import SketchStroke
    from kenforma.ui.sketch_on_plane import SketchOnPlane
    from kenforma.ui.sketch_snap import (
        KIND_ORIGIN, SnapTarget, apply_snapped_stroke, check_snap_link,
    )

    asm = tmp_path / 'stack.kenforma'
    dest = tmp_path / 'cover.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    buf = Buffer(ASSEMBLY)
    slot = HostSlot('housing_1', 'Boss1.top', 'face')
    plan = NewPartPlan(
        name='cover', path=str(dest), slot=slot, instance='cover_1')
    got = write_new_part(buf, plan, assembly_path=str(asm))
    assert not isinstance(got, Refusal)
    assert dest.is_file()

    placed = SketchOnPlane(
        identifier='Boss1.top', frame=sketch_plane_frame('XY'),
        kind='face', context_slot='sketch_plane')
    origin = SnapTarget(kind=KIND_ORIGIN, uv=(0.0, 0.0))
    linked = apply_snapped_stroke(
        dest.read_text(encoding='utf-8'), placed,
        SketchStroke('line', (0.0, 0.0), (0.03, 0.02)),
        origin, None, link=True)
    assert not isinstance(linked, Refusal)
    assert 'sk.constrain(sk.coincident(' in linked.text
    assert 'sk.origin)' in linked.text
    assert (
        "part.plane_from_face(context['sketch_plane'], "
        "name='sketch_plane')"
    ) in linked.text

    # Same path as ``_on_sketch_drawn``: an error status rewrites
    # the stroke unlinked and drops the coincident.
    verdict = check_snap_link(linked.text, placed, budget_s=5.0)
    assert verdict.error == ''
    assert "name 'context' is not defined" not in (verdict.error or '')
    assert verdict.linked is True
    assert verdict.overdefined is False
    edit = linked
    if verdict.error or not verdict.linked:
        edit = apply_snapped_stroke(
            dest.read_text(encoding='utf-8'), placed,
            SketchStroke('line', (0.0, 0.0), (0.03, 0.02)),
            origin, None, link=False)
    assert not isinstance(edit, Refusal)
    assert 'sk.constrain(sk.coincident(' in edit.text
    assert 'sk.origin)' in edit.text


def test_insert_datum_origin_snap_writes_coincident(tmp_path):
    """Custom datum bind: the DOF stand-in still keeps the coincident.

    A non-standard ``kind='plane'`` id has no ``<id>_plane`` on an
    empty Part. The stand-in sits on ``XY_plane`` so the check does
    not raise and drop the relation.
    """
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui.sketch_draw import SketchStroke
    from kenforma.ui.sketch_on_plane import SketchOnPlane
    from kenforma.ui.sketch_snap import (
        KIND_ORIGIN, SnapTarget, apply_snapped_stroke, check_snap_link,
    )

    asm = tmp_path / 'stack.kenforma'
    dest = tmp_path / 'cover.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    buf = Buffer(ASSEMBLY)
    slot = HostSlot('housing_1', 'Mount_plane', 'plane')
    plan = NewPartPlan(
        name='cover', path=str(dest), slot=slot, instance='cover_1')
    got = write_new_part(buf, plan, assembly_path=str(asm))
    assert not isinstance(got, Refusal)
    assert dest.is_file()

    # The first-stroke writer emits ``context['sketch_plane']`` only
    # for a face bind. The datum check still needs that form so the
    # stand-in is what ``plane_from_face`` resolves.
    seed = SketchOnPlane(
        identifier='Boss1.top', frame=sketch_plane_frame('XY'),
        kind='face', context_slot='sketch_plane')
    origin = SnapTarget(kind=KIND_ORIGIN, uv=(0.0, 0.0))
    linked = apply_snapped_stroke(
        dest.read_text(encoding='utf-8'), seed,
        SketchStroke('line', (0.0, 0.0), (0.03, 0.02)),
        origin, None, link=True)
    assert not isinstance(linked, Refusal)
    assert 'sk.constrain(sk.coincident(' in linked.text
    assert 'sk.origin)' in linked.text
    assert (
        "part.plane_from_face(context['sketch_plane'], "
        "name='sketch_plane')"
    ) in linked.text

    placed = SketchOnPlane(
        identifier='Mount_plane', frame=sketch_plane_frame('XY'),
        kind='plane', context_slot='sketch_plane')
    verdict = check_snap_link(linked.text, placed, budget_s=5.0)
    assert verdict.error == ''
    assert "name 'context' is not defined" not in (verdict.error or '')
    assert verdict.linked is True
    assert verdict.overdefined is False
    assert 'sk.constrain(sk.coincident(' in linked.text
    assert 'sk.origin)' in linked.text


def _context_face_placed():
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui.sketch_on_plane import SketchOnPlane

    return SketchOnPlane(
        identifier='Boss1.top', frame=sketch_plane_frame('XY'),
        kind='face', context_slot='sketch_plane')


def test_insert_second_stroke_reuses_the_child_sketch(tmp_path):
    """A second stroke in an in-context child appends to ``sketch``.

    Both ``apply_stroke`` and ``apply_snapped_stroke`` used to mint
    ``def sketch_2`` because the sitting matcher only saw
    ``plane_from_face('Boss1.top')``, not ``context['sketch_plane']``.
    """
    from kenforma.ui.sketch_draw import SketchStroke
    from kenforma.ui.sketch_emit import apply_line, apply_stroke
    from kenforma.ui.sketch_snap import apply_snapped_stroke, apply_spans

    asm = tmp_path / 'stack.kenforma'
    dest = tmp_path / 'cover.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    buf = Buffer(ASSEMBLY)
    slot = HostSlot('housing_1', 'Boss1.top', 'face')
    plan = NewPartPlan(
        name='cover', path=str(dest), slot=slot, instance='cover_1')
    got = write_new_part(buf, plan, assembly_path=str(asm))
    assert not isinstance(got, Refusal)
    placed = _context_face_placed()
    blank = dest.read_text(encoding='utf-8')

    first = apply_line(blank, placed, (0.01, 0.0), (0.03, 0.02))
    assert not isinstance(first, Refusal)
    second = apply_stroke(
        first.text, placed, SketchStroke('line', (0.04, 0.0), (0.06, 0.02)))
    assert not isinstance(second, Refusal)
    assert 'def sketch_2' not in second.text
    assert second.text.count('@part.sketch(') == 1
    assert second.text.count('def sketch(') == 1
    block = second.text.split('def sketch(sk):', 1)[1].split('return sk', 1)[0]
    assert block.count('sk.line(') == 2

    snapped_first = apply_snapped_stroke(
        blank, placed, SketchStroke('line', (0.01, 0.0), (0.03, 0.02)))
    assert not isinstance(snapped_first, Refusal)
    assert snapped_first.edits
    assert apply_spans(blank, snapped_first.edits) == snapped_first.text
    snapped_second = apply_snapped_stroke(
        snapped_first.text, placed,
        SketchStroke('line', (0.04, 0.0), (0.06, 0.02)))
    assert not isinstance(snapped_second, Refusal)
    assert snapped_second.edits
    assert apply_spans(snapped_first.text, snapped_second.edits) == (
        snapped_second.text)
    assert 'def sketch_2' not in snapped_second.text
    assert snapped_second.text.count('def sketch(') == 1
    snap_block = snapped_second.text.split(
        'def sketch(sk):', 1)[1].split('return sk', 1)[0]
    assert snap_block.count('sk.line(') == 2


def test_insert_context_overlay_offers_endpoint_snaps(tmp_path):
    """After the first stroke, the overlay names the child's endpoints.

    The overlay reads the file, not a standalone Run. A context-form
    sit must see those points so a second stroke can snap to them.
    """
    from kenforma.ui.sketch_constraint import OverlayLine, overlay_entities
    from kenforma.ui.sketch_draw import SketchStroke
    from kenforma.ui.sketch_entity_feedback import DEFAULT_PX_PER_M
    from kenforma.ui.sketch_snap import (
        KIND_ENDPOINT, KIND_POINT, apply_snapped_stroke, apply_spans,
        check_snap_link, snap_target_at,
    )

    asm = tmp_path / 'stack.kenforma'
    dest = tmp_path / 'cover.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    buf = Buffer(ASSEMBLY)
    slot = HostSlot('housing_1', 'Boss1.top', 'face')
    plan = NewPartPlan(
        name='cover', path=str(dest), slot=slot, instance='cover_1')
    got = write_new_part(buf, plan, assembly_path=str(asm))
    assert not isinstance(got, Refusal)
    placed = _context_face_placed()
    first = apply_snapped_stroke(
        dest.read_text(encoding='utf-8'), placed,
        SketchStroke('line', (0.01, 0.0), (0.03, 0.02)))
    assert not isinstance(first, Refusal)

    entities = overlay_entities(first.text, placed)
    assert not hasattr(entities, 'message'), entities
    line = next(item for item in entities if isinstance(item, OverlayLine))
    assert line.end_uv is not None
    target = snap_target_at(
        line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
    assert target is not None
    assert target.kind in (KIND_ENDPOINT, KIND_POINT)
    assert target.point_name == line.end_name

    linked = apply_snapped_stroke(
        first.text, placed,
        SketchStroke('line', line.end_uv, (0.05, 0.03)),
        target, None, link=True)
    assert not isinstance(linked, Refusal)
    assert linked.edits
    assert apply_spans(first.text, linked.edits) == linked.text
    assert 'def sketch_2' not in linked.text
    assert linked.text.count('def sketch(') == 1
    assert f'sk.line({line.end_name}, ' in linked.text
    verdict = check_snap_link(linked.text, placed, budget_s=5.0)
    assert verdict.error == ''
    assert verdict.linked is True
    assert verdict.overdefined is False


def test_context_form_is_not_the_sitting_sketch_without_a_slot(tmp_path):
    """No context_slot: a context-form sketch is not the sitting face."""
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui.sketch_constraint import overlay_entities
    from kenforma.ui.sketch_draw import SketchStroke
    from kenforma.ui.sketch_on_plane import SketchOnPlane
    from kenforma.ui.sketch_snap import apply_snapped_stroke

    asm = tmp_path / 'stack.kenforma'
    dest = tmp_path / 'cover.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    buf = Buffer(ASSEMBLY)
    slot = HostSlot('housing_1', 'Boss1.top', 'face')
    plan = NewPartPlan(
        name='cover', path=str(dest), slot=slot, instance='cover_1')
    got = write_new_part(buf, plan, assembly_path=str(asm))
    assert not isinstance(got, Refusal)
    first = apply_snapped_stroke(
        dest.read_text(encoding='utf-8'), _context_face_placed(),
        SketchStroke('line', (0.01, 0.0), (0.03, 0.02)))
    assert not isinstance(first, Refusal)
    ordinary = SketchOnPlane(
        identifier='Boss1.top', frame=sketch_plane_frame('XY'),
        kind='face')
    entities = overlay_entities(first.text, ordinary)
    assert hasattr(entities, 'message')
    assert 'no sketch' in str(entities).lower()


def _write_cover_child(tmp_path, slot=None):
    if slot is None:
        slot = HostSlot('housing_1', 'Boss1.top', 'face')
    dest = tmp_path / 'cover.kenforma'
    asm = tmp_path / 'stack.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    buf = Buffer(ASSEMBLY)
    plan = NewPartPlan(
        name='cover', path=str(dest), slot=slot, instance='cover_1')
    got = write_new_part(buf, plan, assembly_path=str(asm))
    assert not isinstance(got, Refusal)
    return dest


def test_insert_second_stroke_reuses_on_tilted_frame(tmp_path):
    """Face bind on a non-XY frame still reuses the context-form sketch."""
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui.sketch_draw import SketchStroke
    from kenforma.ui.sketch_emit import apply_stroke
    from kenforma.ui.sketch_on_plane import SketchOnPlane

    dest = _write_cover_child(tmp_path)
    placed = SketchOnPlane(
        identifier='Boss1.top', frame=sketch_plane_frame('XZ'),
        kind='face', context_slot='sketch_plane')
    first = apply_stroke(
        dest.read_text(encoding='utf-8'), placed,
        SketchStroke('line', (0.01, 0.0), (0.03, 0.02)))
    assert not isinstance(first, Refusal)
    second = apply_stroke(
        first.text, placed, SketchStroke('line', (0.04, 0.0), (0.06, 0.02)))
    assert not isinstance(second, Refusal)
    assert 'def sketch_2' not in second.text
    assert second.text.count('@part.sketch(') == 1
    assert second.text.count('def sketch(') == 1
    assert (
        "part.plane_from_face(context['sketch_plane'], "
        "name='sketch_plane')"
    ) in second.text
    block = second.text.split('def sketch(sk):', 1)[1].split('return sk', 1)[0]
    assert block.count('sk.line(') == 2


def test_insert_second_stroke_reuses_on_datum_bind(tmp_path):
    """A datum-bind child reuses ``part.XY_plane, name='sketch_plane'``."""
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui.sketch_draw import SketchStroke
    from kenforma.ui.sketch_emit import apply_stroke
    from kenforma.ui.sketch_on_plane import SketchOnPlane

    dest = _write_cover_child(
        tmp_path, HostSlot('housing_1', 'XY_plane', 'plane'))
    placed = SketchOnPlane(
        identifier='XY', frame=sketch_plane_frame('XY'),
        kind='plane', context_slot='sketch_plane')
    first = apply_stroke(
        dest.read_text(encoding='utf-8'), placed,
        SketchStroke('line', (0.01, 0.0), (0.03, 0.02)))
    assert not isinstance(first, Refusal)
    assert "@part.sketch(part.XY_plane, name='sketch_plane')" in first.text
    second = apply_stroke(
        first.text, placed, SketchStroke('line', (0.04, 0.0), (0.06, 0.02)))
    assert not isinstance(second, Refusal)
    assert 'def sketch_2' not in second.text
    assert second.text.count('def sketch(') == 1
    block = second.text.split('def sketch(sk):', 1)[1].split('return sk', 1)[0]
    assert block.count('sk.line(') == 2


def test_insert_context_last_sketch_on_a_slot_wins(tmp_path):
    """Two context sketches on one slot: last match, even if empty."""
    from kenforma.ui.sketch_constraint import OverlayLine, overlay_entities
    from kenforma.ui.sketch_draw import SketchStroke
    from kenforma.ui.sketch_emit import apply_stroke

    dest = _write_cover_child(tmp_path)
    placed = _context_face_placed()
    first = apply_stroke(
        dest.read_text(encoding='utf-8'), placed,
        SketchStroke('line', (0.01, 0.0), (0.03, 0.02)))
    assert not isinstance(first, Refusal)
    two = first.text.rstrip() + (
        "\n\n"
        "@part.sketch(part.plane_from_face(context['sketch_plane'], "
        "name='sketch_plane'))\n"
        "def sketch_2(sk):\n"
        "    return sk\n"
    )
    empty_overlay = overlay_entities(two, placed)
    assert not hasattr(empty_overlay, 'message'), empty_overlay
    assert not any(
        isinstance(item, OverlayLine) for item in empty_overlay)
    second = apply_stroke(
        two, placed, SketchStroke('line', (0.10, 0.0), (0.12, 0.02)))
    assert not isinstance(second, Refusal)
    first_block = second.text.split('def sketch(sk):', 1)[1].split(
        'def sketch_2', 1)[0]
    last_block = second.text.split('def sketch_2(sk):', 1)[1].split(
        'return sk', 1)[0]
    assert first_block.count('sk.line(') == 1
    assert last_block.count('sk.line(') == 1
    entities = overlay_entities(second.text, placed)
    lines = [item for item in entities if isinstance(item, OverlayLine)]
    assert len(lines) == 1


def test_insert_context_constraint_and_endpoint_drag(tmp_path):
    """``apply_constraint`` and ``apply_endpoint_drag`` sit on context form."""
    from kenforma.ui.sketch_constraint import (
        KIND_HORIZONTAL, OverlayLine, apply_constraint, overlay_entities,
    )
    from kenforma.ui.sketch_draw import SketchStroke
    from kenforma.ui.sketch_snap import (
        KIND_ORIGIN, EndpointDrag, SnapTarget, apply_endpoint_drag,
        apply_snapped_stroke,
    )

    dest = _write_cover_child(tmp_path)
    placed = _context_face_placed()
    first = apply_snapped_stroke(
        dest.read_text(encoding='utf-8'), placed,
        SketchStroke('line', (0.01, 0.0), (0.03, 0.02)))
    assert not isinstance(first, Refusal)
    entities = overlay_entities(first.text, placed)
    line = next(item for item in entities if isinstance(item, OverlayLine))
    constrained = apply_constraint(
        first.text, placed, KIND_HORIZONTAL, (line,))
    assert not isinstance(constrained, Refusal)
    assert 'def sketch_2' not in constrained.text
    assert constrained.text.count('def sketch(') == 1
    assert 'sk.constrain(sk.horizontal(' in constrained.text
    assert (
        "part.plane_from_face(context['sketch_plane'], "
        "name='sketch_plane')"
    ) in constrained.text

    entities = overlay_entities(constrained.text, placed)
    line = next(item for item in entities if isinstance(item, OverlayLine))
    origin = SnapTarget(kind=KIND_ORIGIN, uv=(0.0, 0.0))
    dragged = apply_endpoint_drag(
        constrained.text, placed,
        EndpointDrag(
            line=line, role='end', point_name=line.end_name,
            from_uv=line.end_uv, target=origin),
        link=True)
    assert not isinstance(dragged, Refusal)
    assert 'def sketch_2' not in dragged.text
    assert dragged.text.count('def sketch(') == 1
    assert 'sk.constrain(sk.coincident(' in dragged.text
    assert 'sk.origin)' in dragged.text


def test_insert_face_slot_overlay_and_write_agree_on_context(tmp_path):
    """Face + slot: leftover XY_plane is never the sitting sketch.

    A context miss used to fall through to plane_name. On a face
    whose identifier resolves (``'XY'``), the overlay could show
    the leftover ``part.XY_plane`` sketch while ``apply_stroke``
    wrote a new context-form one. Hit or miss, the face path now
    returns after the context lookup.
    """
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui.sketch_constraint import (
        KIND_HORIZONTAL, OverlayLine, apply_constraint, overlay_entities,
    )
    from kenforma.ui.sketch_draw import SketchStroke
    from kenforma.ui.sketch_emit import apply_stroke
    from kenforma.ui.new_document import blank_part_source
    from kenforma.ui.sketch_on_plane import SketchOnPlane
    from kenforma.ui.sketch_snap import apply_snapped_stroke

    dest = _write_cover_child(tmp_path)
    xy_block = (
        "\n@part.sketch(part.XY_plane)\n"
        "def sketch_xy(sk):\n"
        "    P = sk.point(0.0 * mm, 0.0 * mm, name='P')\n"
        "    Q = sk.point(99.0 * mm, 0.0 * mm, name='Q')\n"
        "    sk.line(P, Q)\n"
        "    return sk\n"
    )
    context_block = (
        "\n@part.sketch(part.plane_from_face(context['sketch_plane'], "
        "name='sketch_plane'))\n"
        "def sketch(sk):\n"
        "    A = sk.point(0.0 * mm, 0.0 * mm, name='A')\n"
        "    B = sk.point(10.0 * mm, 0.0 * mm, name='B')\n"
        "    sk.line(A, B)\n"
        "    return sk\n"
    )
    both = blank_part_source('cover') + xy_block + context_block
    dest.write_text(both, encoding='utf-8')
    placed = SketchOnPlane(
        identifier='XY', frame=sketch_plane_frame('XY'),
        kind='face', context_slot='sketch_plane')

    entities = overlay_entities(both, placed)
    assert not hasattr(entities, 'message'), entities
    lines = [item for item in entities if isinstance(item, OverlayLine)]
    assert len(lines) == 1
    assert {lines[0].start_name, lines[0].end_name} == {'A', 'B'}

    written = apply_stroke(
        both, placed, SketchStroke('line', (0.04, 0.0), (0.06, 0.02)))
    assert not isinstance(written, Refusal)
    xy_after = written.text.split('def sketch_xy(sk):', 1)[1].split(
        'return sk', 1)[0]
    context_after = written.text.split('def sketch(sk):', 1)[1].split(
        'return sk', 1)[0]
    assert xy_after.count('sk.line(') == 1
    assert context_after.count('sk.line(') == 2
    overlay_after = overlay_entities(written.text, placed)
    after_lines = [
        item for item in overlay_after if isinstance(item, OverlayLine)]
    assert len(after_lines) == 2
    names = {
        (item.start_name, item.end_name) for item in after_lines}
    assert ('P', 'Q') not in names and ('Q', 'P') not in names

    miss = blank_part_source('cover') + xy_block
    dest.write_text(miss, encoding='utf-8')
    empty = overlay_entities(miss, placed)
    assert hasattr(empty, 'message')
    assert 'no sketch' in str(empty).lower()
    minted = apply_stroke(
        miss, placed, SketchStroke('line', (0.04, 0.0), (0.06, 0.02)))
    assert not isinstance(minted, Refusal)
    assert (
        "part.plane_from_face(context['sketch_plane'], "
        "name='sketch_plane')"
    ) in minted.text
    leftover = minted.text.split('def sketch_xy(sk):', 1)[1].split(
        'return sk', 1)[0]
    assert leftover.count('sk.line(') == 1
    snapped = apply_snapped_stroke(
        miss, placed, SketchStroke('line', (0.04, 0.0), (0.06, 0.02)))
    assert not isinstance(snapped, Refusal)
    assert (
        "part.plane_from_face(context['sketch_plane'], "
        "name='sketch_plane')"
    ) in snapped.text
    snapped_xy = snapped.text.split('def sketch_xy(sk):', 1)[1].split(
        'return sk', 1)[0]
    assert snapped_xy.count('sk.line(') == 1
    leftover_line = OverlayLine(
        '', 'P', 'Q', (0.0, 0.0), (0.099, 0.0))
    constrained = apply_constraint(
        miss, placed, KIND_HORIZONTAL, (leftover_line,))
    assert isinstance(constrained, Refusal)
    assert 'no sketch' in str(constrained).lower()
    assert 'sk.constrain' not in miss


def test_insert_context_slot_skips_host_face_fallback(tmp_path):
    """A host-face sketch in the child is not the sitting context sketch."""
    from kenforma.ui.sketch_constraint import overlay_entities
    from kenforma.ui.sketch_draw import SketchStroke
    from kenforma.ui.sketch_emit import apply_stroke
    from kenforma.ui.new_document import blank_part_source

    dest = _write_cover_child(tmp_path)
    host_form = blank_part_source('cover') + (
        "\n@part.sketch(part.plane_from_face('Boss1.top'))\n"
        "def sketch(sk):\n"
        "    A = sk.point(0.0 * mm, 0.0 * mm, name='A')\n"
        "    B = sk.point(10.0 * mm, 0.0 * mm, name='B')\n"
        "    sk.line(A, B)\n"
        "    return sk\n"
    )
    dest.write_text(host_form, encoding='utf-8')
    placed = _context_face_placed()
    entities = overlay_entities(host_form, placed)
    assert hasattr(entities, 'message')
    assert 'no sketch' in str(entities).lower()
    written = apply_stroke(
        host_form, placed, SketchStroke('line', (0.04, 0.0), (0.06, 0.02)))
    assert not isinstance(written, Refusal)
    assert (
        "part.plane_from_face(context['sketch_plane'], "
        "name='sketch_plane')"
    ) in written.text
    assert "plane_from_face('Boss1.top')" in written.text
    host_block = written.text.split(
        "plane_from_face('Boss1.top')", 1)[1].split('return sk', 1)[0]
    assert host_block.count('sk.line(') == 1
    context_block = written.text.split(
        "context['sketch_plane']", 1)[1].split('return sk', 1)[0]
    assert context_block.count('sk.line(') == 1
