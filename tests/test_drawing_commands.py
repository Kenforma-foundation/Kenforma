"""
tests/test_drawing_commands.py
==============================
Drawing-context verbs, coverage, source spans, modifier routing,
and the DXF/DWG export entry points. Qt-free, and the build of a
verb does not project a part.
"""

from __future__ import annotations

import ast
import inspect
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

from kenforma.drawing.annotation.dimension import LinearDimension
from kenforma.drawing.commands import (
    BUCKETS,
    MAX_PER_TIER,
    MODIFIER_CATEGORIES,
    TIERS,
    _SHEET_SIZES,
    CallerField,
    DrawingVerb,
    DuplicateBalloonItems,
    Finding,
    UnballoonedItem,
    unballooned_items,
    ModifierSpec,
    Refusal,
    SourceEdit,
    SourceSpan,
    build,
    check,
    drawing_verbs,
    modifiers_for,
    source_span,
)
from kenforma.drawing.document import Drawing, PartRef
from kenforma.drawing.sheet import Sheet
from kenforma.drawing.view.orthographic import OrthographicView, ViewPoint

REPO = Path(__file__).resolve().parent.parent
DRAWINGS = REPO / 'drawings'
MAINWINDOW = REPO / 'kenforma' / 'ui' / 'mainwindow.py'
CONTEXT_MENU = REPO / 'kenforma' / 'ui' / 'context_menu.py'


def _shipped_kendraws():
    """Shipped ``.kendraw`` files, stable order.

    ``Path.glob`` matches a leading dot. A scratch file in ``drawings/``
    must not become a case.
    """
    return sorted(
        path for path in DRAWINGS.glob('*.kendraw')
        if not path.name.startswith('.'))

FIXTURE = """\
from kenforma.drawing import Drawing, Sheet


class _Part:
    def __init__(self):
        self._unposed_bbox_si = self.bbox_si

    def bbox_si(self):
        return ((0.0, 0.0, 0.0), (0.04, 0.03, 0.005))

    def _unposed_bbox_si(self):
        return self.bbox_si()


class _Assembly:
    instances = ()


part = _Part()
assembly = _Assembly()
d = Drawing(sheet=Sheet.B(scale='1:1'))
"""

SPAN_SOURCE = """\
from kenforma.drawing import Drawing, Sheet, OrthographicView, LinearDimension


class _Part:
    pass


part = _Part()
d = Drawing(sheet=Sheet.B())
top = d.view(OrthographicView(
    part=part,
    projection='top',
    pos=(200, 160),
))
d.annotate(LinearDimension(
    from_=top.endpoint(part, at='centroid'),
    to_=top.endpoint(part, at='centroid'),
    pos=(200, 220),
))
"""


def _cut(source: str, span: SourceSpan) -> str:
    """The source bytes the span's line/column range covers."""
    lines = source.splitlines()
    if span.start_line == span.end_line:
        return lines[span.start_line - 1][span.start_col:span.end_col]
    parts = [lines[span.start_line - 1][span.start_col:]]
    for line_no in range(span.start_line + 1, span.end_line):
        parts.append(lines[line_no - 1])
    parts.append(lines[span.end_line - 1][:span.end_col])
    return '\n'.join(parts)


class _ViewHit:
    def __init__(self, index):
        self.index = index
        self.x_min = self.y_min = 0.0
        self.x_max = self.y_max = 1.0


class _DimensionHit:
    def __init__(self, index):
        self.index = index
        self.text_pos = (0.0, 0.0)


class _Decl:
    def __init__(self, letter, face_id):
        self.letter = letter
        self.face_id = face_id


class _Char:
    def __init__(self, name):
        self.name = name


class _Tol:
    def __init__(self, name):
        self.characteristic = _Char(name)


class _NamedFace:
    def __init__(self, identifier, tolerances=()):
        self.identifier = identifier
        self.tolerances = tuple(tolerances)


class _DeclaredPart:
    def __init__(self, datums=None, faces=None):
        self.datums = datums or {}
        self._faces = faces or {}

    def named_face(self, identifier):
        return self._faces[identifier]


class _FaceTarget:
    """A view plus the face the caller chose, and the part that declares it."""

    def __init__(self, view, face_id, part=None, to_face=None, bom=None):
        self.view = view
        self.face_id = face_id
        self.part = part
        self.geom_ref = _NamedFace(face_id)
        self.to_face = to_face
        self.bom = bom


class _HoleTarget:
    def __init__(self, view, feature=None, identifier=None):
        self.view = view
        self.feature = feature
        self.geom_ref = _NamedFace(identifier) if identifier else None


class _Row:
    def __init__(self, item, instances):
        self.item = item
        self.instances = tuple(instances)


class _Bill:
    def __init__(self, rows):
        self.rows = tuple(rows)

    def row_for(self, name):
        for row in self.rows:
            if name in row.instances:
                return row
        return None


# ── Verbs ─────────────────────────────────────────────────────────────────────

def test_module_does_not_import_qt():
    tree = ast.parse((REPO / 'kenforma' / 'drawing' / 'commands.py').read_text(encoding='utf-8'))
    imported = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.append(node.module)
    assert not any(
        name == 'PyQt5' or name.startswith(('PyQt', 'PySide', 'kenforma.ui'))
        for name in imported
    )


def test_bucket_caps_and_tiers():
    verbs = drawing_verbs()
    assert verbs
    assert all(isinstance(verb, DrawingVerb) for verb in verbs)
    counts: dict = {}
    for verb in verbs:
        assert verb.bucket in BUCKETS
        assert verb.tier in TIERS
        bucket = counts.setdefault(verb.bucket, {})
        bucket[verb.tier] = bucket.get(verb.tier, 0) + 1
    for bucket, tiers in counts.items():
        assert tiers.get('primary', 0) <= MAX_PER_TIER, bucket
        assert tiers.get('overflow', 0) <= MAX_PER_TIER, bucket
    # Tables and Sheet are the groups that stay hidden until verbs exist.
    assert counts['tables']['primary'] >= 1
    assert counts['sheet']['primary'] >= 1
    ids = [verb.id for verb in verbs]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize(
    'verb',
    [verb for verb in drawing_verbs() if verb.kind == 'edit'],
    ids=lambda verb: verb.id,
)
def test_verb_emit_parses_and_builds(verb):
    """The stub defines ``part`` and ``assembly``. A refusal is enough.

    Verbs that need a target, an assembly load, or a caller-supplied
    sheet value refuse here. The ones that edit the stub still have to
    parse and build. Shipped drawings are the occ tests.
    """
    edit = verb.emit(FIXTURE)
    if isinstance(edit, Refusal):
        return
    ast.parse(edit.text)
    drawing = build(edit.text)
    assert isinstance(drawing, Drawing)
    assert edit.call_line >= 1
    assert edit.summary


def test_emit_refuses_a_buffer_that_does_not_parse():
    edit = drawing_verbs()[0].emit('def broke(:\n')
    assert isinstance(edit, Refusal)


_NEEDS_TARGET = {
    'dimension', 'gdt', 'datum_symbol', 'surface_finish', 'balloon',
    'hole_callout', 'weld', 'detail_callout',
}
_ADDS_VIEWS = {
    'base_view', 'section_view', 'detail_view', 'standard_layout',
    'assembly_view',
}

VIEW_FIXTURE = FIXTURE + """\
from kenforma.drawing.view.orthographic import OrthographicView as _OrthographicView
top = d.view(_OrthographicView(part=part, projection='front', pos=(180.0, 150.0)))
"""


def _emit_kwargs(verb, *, target=None):
    kwargs = {}
    if verb.id in _NEEDS_TARGET and target is not None:
        kwargs['target'] = target
    if verb.id == 'sheet':
        kwargs.update(size='C', scale='1:1')
    if verb.id == 'title_block':
        kwargs['title_block'] = str(
            REPO / 'kenforma' / 'drawing' / 'layout' / 'title_block_y14_1.svg.template')
    if verb.id == 'revise':
        kwargs['description'] = 'Recorded on the sheet'
    if verb.id == 'units':
        kwargs.update(primary='inch', secondary='mm')
    if verb.id == 'note':
        kwargs['text'] = 'Machine all over.'
    if verb.id == 'detail_view':
        kwargs['center_3d'] = (0.0, 0.0, 0.0)
        kwargs['radius_3d'] = 10.0
    return kwargs


def test_apply_each_edit_verb_twice_then_build():
    """Twice on one file, then one build. Duplicate letters and extra views fail it."""
    drawing = build(VIEW_FIXTURE)
    span = source_span(VIEW_FIXTURE, drawing, drawing.views[0])
    for verb in drawing_verbs():
        if verb.kind != 'edit':
            continue
        kwargs = _emit_kwargs(verb, target=span)
        first = verb.emit(VIEW_FIXTURE, **kwargs)
        if isinstance(first, Refusal):
            continue
        second = verb.emit(first.text, **kwargs)
        if verb.id in ('revision_block', 'parts_list'):
            assert isinstance(second, Refusal), (verb.id, second)
            continue
        assert isinstance(second, SourceEdit), (verb.id, second)
        built = build(second.text)
        if verb.id not in _ADDS_VIEWS:
            assert len(built.views) == 1, verb.id
        if verb.id == 'revise':
            assert [row.letter for row in built.revisions] == ['A', 'B']


def test_action_verbs_do_not_write_source(tmp_path):
    text = (REPO / 'kenforma' / 'drawing' / 'commands.py').read_text(encoding='utf-8')
    assert 'import tempfile' not in text
    assert 'mkdtemp' not in text
    source = FIXTURE
    drawing = build(source)
    drawing.source_path = tmp_path / 'sheet.kendraw'
    for verb in drawing_verbs():
        if verb.kind != 'action':
            continue
        assert verb.run is not None
        refused = verb.emit(source)
        assert isinstance(refused, Refusal)
        assert source == FIXTURE
        if verb.id == 'export_dxf':
            missing = verb.run(drawing)
            assert missing.refused
            written = verb.run(drawing, path=tmp_path / 'sheet.dxf')
            assert written.path is not None
            assert Path(written.path).is_file()
        elif verb.id == 'export_dxf_r2013':
            missing = verb.run(drawing)
            assert missing.refused
            written = verb.run(drawing, path=tmp_path / 'sheet-r2013.dxf')
            assert written.path is not None
            assert Path(written.path).is_file()
        elif verb.id == 'export_dwg_converter':
            import os
            from kenforma.export.dwg_converter import set_user_converter_path
            set_user_converter_path(None)
            os.environ.pop('KENFORMA_DWG_CONVERTER', None)
            missing = verb.run(drawing)
            assert missing.refused
            result = verb.run(drawing, path=tmp_path / 'sheet-vendor.dwg')
            assert result.refused
            assert 'LibreDWG' in result.refused.message
            assert not (tmp_path / 'sheet-vendor.dwg').exists()
        elif verb.id == 'export_dwg':
            missing = verb.run(drawing)
            assert missing.refused
            written = verb.run(drawing, path=tmp_path / 'sheet.dwg')
            assert Path(written.path).is_file()
        elif verb.id == 'check':
            result = verb.run(drawing)
            assert result.findings == tuple(check(drawing))
        elif verb.id == 'stale_part_refs':
            result = verb.run(drawing)
            assert all(item.kind == 'stale_part_refs' for item in result.findings)
        elif verb.id == 'release':
            from kenforma.drawing.document import ReleaseRefused
            seen = {}

            def _capture(path, **kwargs):
                seen['path'] = Path(path)
                return Path(path)

            drawing.release = _capture
            pdf = verb.run(drawing, path=tmp_path / 'ignored.pdf')
            assert isinstance(pdf.refused, Refusal)
            assert '.pdf' in pdf.refused.message or 'LaTeX' in pdf.refused.message
            assert seen == {}
            written = verb.run(drawing, path=tmp_path / 'ignored.tex')
            assert seen['path'] == tmp_path / 'ignored.tex'
            assert 'Wrote release LaTeX' in written.summary
            assert 'PDF' not in written.summary

            existing = tmp_path / 'sheet.tex'
            existing.write_text('already', encoding='utf-8')
            seen.clear()
            blocked = verb.run(drawing)
            assert isinstance(blocked.refused, Refusal)
            assert 'already exists' in blocked.refused.message
            assert seen == {}
            existing.unlink()

            def _refuse(path, **kwargs):
                raise ReleaseRefused('GD&T is not release-typeset')

            drawing.release = _refuse
            result = verb.run(drawing, path=tmp_path / 'fresh.tex')
            assert isinstance(result.refused, Refusal)
            assert 'GD&T is not release-typeset' in result.refused.message

            from kenforma.drawing.backend._backend_base import AnchorUnresolved

            def _unresolved(path, **kwargs):
                raise AnchorUnresolved('datum Z is not declared')

            drawing.release = _unresolved
            unresolved = verb.run(drawing, path=tmp_path / 'anchor.tex')
            assert isinstance(unresolved.refused, Refusal)
            assert 'datum Z' in unresolved.refused.message
            assert source == FIXTURE


def test_note_placeholder_is_flagged_and_caller_text_is_not():
    note = next(verb for verb in drawing_verbs() if verb.id == 'note')
    blank = note.emit(FIXTURE)
    assert isinstance(blank, SourceEdit)
    assert 'NOTE: See general notes.' not in blank.text
    assert '<note>' in blank.text
    flagged = build(blank.text)
    assert 'placeholder_note' in [item.kind for item in check(flagged)]
    written = note.emit(FIXTURE, text='Machine all over.')
    assert 'Machine all over.' in written.text
    assert '<note>' not in written.text
    assert 'placeholder_note' not in [
        item.kind for item in check(build(written.text))]


def test_sheet_and_title_block_come_from_the_caller():
    sheet = next(verb for verb in drawing_verbs() if verb.id == 'sheet')
    title = next(verb for verb in drawing_verbs() if verb.id == 'title_block')
    assert isinstance(sheet.emit(FIXTURE), Refusal)
    assert isinstance(title.emit(FIXTURE), Refusal)
    edit = sheet.emit(FIXTURE, size='A4', scale='1:2')
    assert isinstance(edit, SourceEdit)
    assert 'Sheet.A4' in edit.text
    assert "scale='1:2'" in edit.text or 'scale="1:2"' in edit.text
    assert '2:1' not in edit.text
    block = title.emit(FIXTURE, title_block='/tmp/custom.svg.template')
    assert 'custom.svg.template' in block.text
    assert 'DEFAULT_TITLE_BLOCK' not in block.text
    assert '_title_slots' not in block.text
    assert isinstance(build(edit.text), Drawing)
    assert isinstance(build(block.text), Drawing)


def test_assembly_and_parts_list_refuse_without_load_assembly():
    assembly = next(verb for verb in drawing_verbs() if verb.id == 'assembly_view')
    parts = next(verb for verb in drawing_verbs() if verb.id == 'parts_list')
    assert isinstance(assembly.emit(FIXTURE), Refusal)
    assert isinstance(parts.emit(FIXTURE), Refusal)
    assert 'bom' not in [verb.id for verb in drawing_verbs()]
    for path in _shipped_kendraws():
        source = path.read_text(encoding='utf-8')
        assert isinstance(assembly.emit(source), Refusal), path.name
        assert isinstance(parts.emit(source), Refusal), path.name


def test_revise_uses_the_next_letter_and_refuses_a_dynamic_one():
    revise = next(verb for verb in drawing_verbs() if verb.id == 'revise')
    first = revise.emit(FIXTURE, description='First')
    assert isinstance(first, SourceEdit)
    second = revise.emit(first.text, description='Second')
    built = build(second.text)
    assert [row.letter for row in built.revisions] == ['A', 'B']
    dynamic = FIXTURE + 'd.revise(letter, "x")\n'
    assert isinstance(revise.emit(dynamic), Refusal)
    shipped = (DRAWINGS / 'starfighter_wing.kendraw').read_text(encoding='utf-8')
    edit = revise.emit(shipped, description='Hole pattern moved')
    assert isinstance(edit, SourceEdit)
    assert "revise('B'" in edit.text or 'revise("B"' in edit.text
    assert edit.text.count("revise('A'") + edit.text.count('revise("A"') == shipped.count("revise('A'") + shipped.count('revise("A"')


def test_dimension_needs_two_chosen_faces():
    dimension = next(verb for verb in drawing_verbs() if verb.id == 'dimension')
    assert isinstance(dimension.emit(VIEW_FIXTURE), Refusal)
    drawing = build(VIEW_FIXTURE)
    span = source_span(VIEW_FIXTURE, drawing, drawing.views[0])
    assert isinstance(dimension.emit(VIEW_FIXTURE, target=span), Refusal)
    assert isinstance(dimension.emit(VIEW_FIXTURE, target=_ViewHit(0)), Refusal)
    edit = dimension.emit(
        VIEW_FIXTURE,
        target=_FaceTarget('top', 'Boss1.bottom', to_face='Boss1.top'),
    )
    assert isinstance(edit, SourceEdit), edit
    added = edit.text[len(VIEW_FIXTURE):]
    assert 'OrthographicView' not in added
    assert '.view(' not in added
    assert 'if ' not in added
    assert 'Boss1.bottom' in added and 'Boss1.top' in added
    assert '_faces[0]' not in added
    assert len(build(VIEW_FIXTURE).views) == 1


def test_datum_uses_the_letter_the_face_declares():
    """bracket_gdt's part declares A, B and C. A view hit must not invent D."""
    datum = next(verb for verb in drawing_verbs() if verb.id == 'datum_symbol')
    assert isinstance(datum.emit(VIEW_FIXTURE), Refusal)
    source = (DRAWINGS / 'bracket_gdt.kendraw').read_text(encoding='utf-8')
    refused = datum.emit(source, target=_ViewHit(0))
    assert isinstance(refused, Refusal)
    assert "datum='D'" not in getattr(refused, 'message', '')
    part = _DeclaredPart(datums={
        'A': _Decl('A', 'Boss1.bottom'),
        'B': _Decl('B', 'Boss1.side_3'),
        'C': _Decl('C', 'Boss1.side_0'),
    })
    bare = datum.emit(
        VIEW_FIXTURE, target=_FaceTarget('top', 'Boss1.top', part=part))
    assert isinstance(bare, Refusal)
    assert 'Mark as datum' in bare.hint
    first = datum.emit(
        VIEW_FIXTURE, target=_FaceTarget('top', 'Boss1.bottom', part=part))
    assert isinstance(first, SourceEdit), first
    assert "datum='A'" in first.text or 'datum="A"' in first.text
    assert 'Boss1.bottom' in first.text
    assert "datum='D'" not in first.text and 'datum="D"' not in first.text
    side = datum.emit(
        first.text, target=_FaceTarget('top', 'Boss1.side_0', part=part))
    assert isinstance(side, SourceEdit), side
    assert "datum='C'" in side.text or 'datum="C"' in side.text
    assert 'Boss1.side_0' in side.text
    again = datum.emit(
        side.text, target=_FaceTarget('top', 'Boss1.bottom', part=part))
    assert isinstance(again, Refusal)
    assert again.message.startswith('Datum A ')
    assert 'invent' in again.hint
    both = _DeclaredPart(datums={
        'A': _Decl('A', 'Boss1.top'),
        'D': _Decl('D', 'Boss1.top'),
    })
    several = datum.emit(
        VIEW_FIXTURE, target=_FaceTarget('top', 'Boss1.top', part=both))
    assert isinstance(several, Refusal)
    assert '2 datums' in several.message


def test_gdt_frame_and_leader_use_the_same_face():
    gdt = next(verb for verb in drawing_verbs() if verb.id == 'gdt')
    assert isinstance(gdt.emit(VIEW_FIXTURE, target=_ViewHit(0)), Refusal)
    one = _DeclaredPart(faces={
        'Boss1.top': _NamedFace('Boss1.top', (_Tol('FLATNESS'),)),
    })
    edit = gdt.emit(
        VIEW_FIXTURE, target=_FaceTarget('top', 'Boss1.top', part=one))
    assert isinstance(edit, SourceEdit), edit
    added = edit.text[len(VIEW_FIXTURE):]
    assert added.count("named_face('Boss1.top')") == 2
    assert 'FLATNESS' not in added
    assert 'for _face' not in added
    assert 'if ' not in added
    many = _DeclaredPart(faces={
        'Cut1.wall': _NamedFace('Cut1.wall', (_Tol('POSITION'), _Tol('PERPENDICULARITY'))),
    })
    missing = gdt.emit(
        VIEW_FIXTURE, target=_FaceTarget('top', 'Cut1.wall', part=many))
    assert isinstance(missing, Refusal)
    assert 'characteristic' in missing.hint
    chosen = gdt.emit(
        VIEW_FIXTURE,
        target=_FaceTarget('top', 'Cut1.wall', part=many),
        characteristic='POSITION',
    )
    assert isinstance(chosen, SourceEdit), chosen
    assert 'POSITION' in chosen.text
    assert chosen.text.count("named_face('Cut1.wall')") == 2
    assert 'PERPENDICULARITY' not in chosen.text
    sized = VIEW_FIXTURE + (
        "hole = d.annotate(LinearDimension(\n"
        "    to_=top.endpoint(part.named_face('Boss1.top'), at='centroid'),\n"
        "    from_=top.endpoint(part.named_face('Cut1.wall'), at='centroid'),\n"
        "    pos=(200, 220),\n"
        "))\n"
    )
    class _DimSpan:
        def __init__(self, text, part):
            self.text = text
            self.start_line = 1
            self.part = part

    followed = gdt.emit(sized, target=_DimSpan(
        "hole = d.annotate(LinearDimension(\n"
        "    to_=top.endpoint(part.named_face('Boss1.top'), at='centroid'),\n"
        "    from_=top.endpoint(part.named_face('Cut1.wall'), at='centroid'),\n"
        "    pos=(200, 220),\n"
        "))\n",
        _DeclaredPart(faces={
            'Cut1.wall': _NamedFace('Cut1.wall', (_Tol('POSITION'),)),
        }),
    ))
    assert isinstance(followed, SourceEdit), followed
    added = followed.text[len(sized):]
    assert "named_face('Cut1.wall')" in added
    assert 'applies_to=hole' in added
    assert 'Boss1.top' not in added
    assert "named_face('Cut1.wall')" in added


def test_surface_weld_and_balloon_come_from_the_caller():
    surface = next(verb for verb in drawing_verbs() if verb.id == 'surface_finish')
    weld = next(verb for verb in drawing_verbs() if verb.id == 'weld')
    balloon = next(verb for verb in drawing_verbs() if verb.id == 'balloon')
    hole = next(verb for verb in drawing_verbs() if verb.id == 'hole_callout')
    face = _FaceTarget('top', 'Boss1.top')
    assert isinstance(surface.emit(VIEW_FIXTURE, target=_ViewHit(0)), Refusal)
    assert isinstance(surface.emit(VIEW_FIXTURE, target=face), Refusal)
    finish = surface.emit(VIEW_FIXTURE, target=face, kind='NO_REMOVE')
    assert isinstance(finish, SourceEdit)
    assert '_SurfaceKind.NO_REMOVE' in finish.text
    assert '_SurfaceKind.REMOVE' not in finish.text
    assert isinstance(weld.emit(VIEW_FIXTURE, target=face), Refusal)
    symbol = weld.emit(VIEW_FIXTURE, target=face, weld='SQUARE', side='OTHER')
    assert isinstance(symbol, SourceEdit)
    assert 'SQUARE' in symbol.text and 'OTHER' in symbol.text
    assert 'FILLET' not in symbol.text
    assert isinstance(hole.emit(VIEW_FIXTURE, target=_ViewHit(0)), Refusal)
    callout = hole.emit(VIEW_FIXTURE, target=_HoleTarget('top', feature='Clearance'))
    assert isinstance(callout, SourceEdit)
    assert "'Clearance'" in callout.text
    assert 'for _node' not in callout.text
    circle = hole.emit(
        VIEW_FIXTURE, target=_HoleTarget('top', identifier='Tap.wall'))
    assert isinstance(circle, SourceEdit)
    assert "'Tap'" in circle.text
    assembly_only = (
        'from kenforma.drawing import Drawing, Sheet, AssemblyView\n'
        '\n'
        'd = Drawing(sheet=Sheet.D(scale="1:2"))\n'
        'assembly = d.load_assembly(__file__, "box.kenforma")\n'
        'av = d.view(AssemblyView(\n'
        '    assembly=assembly, projection="front", pos=(420.0, 300.0)))\n'
    )
    bill = _Bill((_Row(1, ('wing_0', 'wing_2')), _Row(2, ('wing_1',))))
    part_face = _FaceTarget('top', 'Boss1.top')
    assert isinstance(
        balloon.emit(assembly_only, target=part_face, instance='wing_0', bom=bill),
        Refusal,
    )
    assert isinstance(
        balloon.emit(VIEW_FIXTURE, target=_FaceTarget('top', 'Boss1.top'),
                     instance='wing_0', face='WingRoot', bom=bill),
        Refusal,
    )
    missing_bill = balloon.emit(
        assembly_only, target=_FaceTarget('av', 'WingRoot'), instance='wing_0')
    assert isinstance(missing_bill, SourceEdit), missing_bill
    assert '_bill_of_materials(assembly)' in missing_bill.text[len(assembly_only):]
    assert missing_bill.summary == "Inserted a balloon for 'wing_0'."
    first = balloon.emit(
        assembly_only, target=_FaceTarget('av', 'WingRoot'),
        instance='wing_0', bom=bill)
    assert isinstance(first, SourceEdit), first
    added = first.text[len(assembly_only):]
    assert 'for_instance' in added
    assert "av.named_face('wing_0', 'WingRoot')" in added
    assert 'part.named_face' not in added
    assert 'load_part' not in added
    assert 'item=1' not in added
    second = balloon.emit(
        first.text, target=_FaceTarget('av', 'Nacelle.lateral_0'),
        instance='wing_1', bom=bill)
    assert isinstance(second, SourceEdit), second
    assert 'wing_1' in second.text
    duplicate = balloon.emit(
        first.text, target=_FaceTarget('av', 'WingRoot'),
        instance='wing_2', bom=bill)
    assert isinstance(duplicate, Refusal)
    assert '1' in duplicate.message


def _assembly_only_source() -> str:
    return (
        'from kenforma.drawing import Drawing, Sheet, AssemblyView\n'
        '\n'
        'd = Drawing(sheet=Sheet.D(scale="1:2"))\n'
        'assembly = d.load_assembly(__file__, "box.kenforma")\n'
        'av = d.view(AssemblyView(\n'
        '    assembly=assembly, projection="front", pos=(420.0, 300.0)))\n'
    )


def _verb(verb_id):
    return next(verb for verb in drawing_verbs() if verb.id == verb_id)


def _fields_named_by_pass_hint(hint: str) -> tuple:
    """Identifiers in a ``Pass …`` hint, the split #2565 uses today."""
    text = hint.strip()
    if not text.casefold().startswith('pass '):
        return ()
    sentence = text.split('.', 1)[0][5:]
    fields = []
    for part in sentence.replace(' and ', ',').split(','):
        name = part.strip(' .')
        if name.isidentifier():
            fields.append(name)
    return tuple(fields)


def test_pass_hints_name_the_required_caller_fields():
    """A changed hint would break #2565, which still parses these words."""
    detail = _verb('detail_view')
    gdt = _verb('gdt')
    surface = _verb('surface_finish')
    balloon = _verb('balloon')
    hole = _verb('hole_callout')
    weld = _verb('weld')
    sheet = _verb('sheet')
    title = _verb('title_block')
    revise = _verb('revise')
    units = _verb('units')
    auxiliary = _verb('auxiliary_view')
    broken = _verb('break_view')
    cropped = _verb('crop_view')
    many = _DeclaredPart(faces={
        'Cut1.wall': _NamedFace(
            'Cut1.wall', (_Tol('POSITION'), _Tol('PERPENDICULARITY'))),
    })
    one = _DeclaredPart(faces={
        'Boss1.top': _NamedFace('Boss1.top', (_Tol('FLATNESS'),)),
    })
    assembly_only = _assembly_only_source()
    asked = {
        detail: detail.emit(FIXTURE),
        gdt: gdt.emit(
            VIEW_FIXTURE, target=_FaceTarget('top', 'Cut1.wall', part=many)),
        surface: surface.emit(VIEW_FIXTURE, target=_FaceTarget('top', 'Boss1.top')),
        balloon: balloon.emit(assembly_only, target=_FaceTarget('av', 'WingRoot')),
        hole: hole.emit(VIEW_FIXTURE, target=_ViewHit(0)),
        weld: weld.emit(VIEW_FIXTURE, target=_FaceTarget('top', 'Boss1.top')),
        sheet: sheet.emit(FIXTURE),
        title: title.emit(FIXTURE),
        revise: revise.emit(FIXTURE),
        units: units.emit(FIXTURE),
        auxiliary: auxiliary.emit(VIEW_FIXTURE, target='top'),
        broken: broken.emit(VIEW_FIXTURE, target='top'),
        cropped: cropped.emit(VIEW_FIXTURE, target='top'),
    }
    exact = {
        'auxiliary_view': 'Type the face name and a distance in mm.',
        'break_view':
            'Choose Horizontal or Vertical, then type start and end in mm.',
        'crop_view': 'Type all four edges in mm.',
        'detail_view':
            'Pass center_3d and radius_3d. The verb does not pick a region.',
        'gdt': 'Pass characteristic. The verb does not pick one.',
        'surface_finish': 'Pass kind. The verb does not assume REMOVE.',
        'balloon':
            "Pass instance and face. The leader is the assembly view's "
            "named face for that instance, not a part face.",
        'hole_callout':
            'Pass the feature name or the hole circle. '
            'A view hit does not choose a hole.',
        'weld':
            'Pass weld and side. The verb does not assume FILLET on the arrow side.',
        'sheet': 'Pass size and scale. The verb does not pick a sheet.',
        'title_block':
            'Pass title_block. The verb does not replace a custom block with the default.',
        'revise': 'Pass description. The verb does not write <revision> on its own.',
        'units': 'Choose millimetres, inches, or follow the sheet format.',
    }
    assert {verb.id for verb in asked} == {
        verb.id for verb in drawing_verbs() if verb.caller_fields
    }
    for verb, refusal in asked.items():
        required = tuple(
            field.name for field in verb.caller_fields if field.required)
        assert isinstance(refusal, Refusal), verb.id
        assert refusal.hint == exact[verb.id]
        if verb.id in ('auxiliary_view', 'break_view', 'crop_view', 'units'):
            assert not refusal.hint.casefold().startswith('pass ')
            continue
        assert refusal.hint.startswith('Pass ')
        assert _fields_named_by_pass_hint(refusal.hint) == required, verb.id
    radius = detail.emit(FIXTURE, center_3d=(0.0, 0.0, 0.0), radius_3d=0)
    assert radius.hint == 'Pass radius_3d. The verb does not pick a region.'
    part = gdt.emit(VIEW_FIXTURE, target=_FaceTarget('top', 'Boss1.top'))
    assert part.hint == (
        'Pass the part with the face. The verb does not search the other faces.')
    wrong = gdt.emit(
        VIEW_FIXTURE,
        target=_FaceTarget('top', 'Boss1.top', part=one),
        characteristic='POSITION',
    )
    assert wrong.hint == 'Pass a characteristic that face declares.'
    surfacing = weld.emit(
        VIEW_FIXTURE, target=_FaceTarget('top', 'Boss1.top'),
        weld='SURFACING', side='OTHER')
    assert surfacing.hint == 'Pass side=ARROW with weld=SURFACING.'
    not_a_bill = balloon.emit(
        assembly_only, target=_FaceTarget('av', 'WingRoot'),
        instance='wing_0', face='WingRoot', bom=object())
    assert not_a_bill.hint == (
        "Pass the parts list bill so the item number is that row's.")


def test_caller_field_choices_are_empty_when_the_drawing_cannot_answer():
    balloon = _verb('balloon')
    instance = next(field for field in balloon.caller_fields if field.name == 'instance')
    face = next(field for field in balloon.caller_fields if field.name == 'face')
    assert isinstance(instance, CallerField)
    assert instance.choices(None, {}) == ()
    assert instance.choices(Drawing(sheet=Sheet.A()), {}) == ()
    assert face.choices(None, {'instance': 'wing_0'}) == ()
    assert face.choices(Drawing(sheet=Sheet.A()), {'instance': 'wing_0'}) == ()

    class _Boom:
        @property
        def sheets(self):
            raise RuntimeError('no assembly')

    assert instance.choices(_Boom(), {}) == ()
    assert face.choices(_Boom(), {'instance': 'wing_0'}) == ()

    class _Face:
        def __init__(self, identifier, alias=None):
            self.identifier = identifier
            self.alias = alias

    class _Part:
        def named_faces(self):
            return [_Face('Panel.top', 'Root'), _Face('Panel.bottom')]

    class _Inst:
        def __init__(self, name, part=None):
            self.name = name
            self.part = part

    class _Asm:
        def __init__(self, instances):
            self.instances = tuple(instances)

    class AssemblyView:
        def __init__(self, instances):
            self.assembly = _Asm(instances)

    class _Sheet:
        def __init__(self, views):
            self.views = list(views)

    class _Draw:
        def __init__(self, views):
            self.views = list(views)
            self.sheets = (_Sheet(self.views),)

    wing = _Part()
    one = _Draw((AssemblyView((_Inst('wing_0', wing), _Inst('hull'))),))
    assert instance.choices(one, {}) == ('wing_0', 'hull')
    assert face.choices(one, {}) == ()
    assert face.choices(one, {'instance': 'wing_0'}) == (
        'Panel.top', 'Root', 'Panel.bottom')
    assert face.choices(one, {'instance': 'missing'}) == ()
    left = AssemblyView((_Inst('a'),))
    right = AssemblyView((_Inst('b'),))
    several = _Draw((left, right))
    assert instance.choices(several, {}) == ()
    assert instance.choices(several, {'view': right}) == ('b',)
    size = next(field for field in _verb('sheet').caller_fields if field.name == 'size')
    assert set(size.choices(None, {})) == set(_SHEET_SIZES)
    assert size.choices(_Boom(), {}) == tuple(sorted(_SHEET_SIZES))


def test_balloon_emit_uses_the_parts_list_or_the_fallback():
    balloon = _verb('balloon')
    assembly_only = _assembly_only_source()
    target = _FaceTarget('av', 'WingRoot')
    named = assembly_only + (
        'bom = bill_of_materials(assembly)\n'
        'd.annotate(PartsList(bom=bom, pos=(20.0, 40.0)))\n'
    )
    edit = balloon.emit(named, target=target, instance='wing_0', face='WingRoot')
    assert isinstance(edit, SourceEdit), edit
    added = edit.text[len(named):]
    assert 'for_instance(\n    bom,' in added
    assert '_bill_of_materials' not in added
    assert edit.summary == "Inserted a balloon for 'wing_0'."
    inline = assembly_only + (
        'd.annotate(PartsList('
        'bom=bill_of_materials( assembly ), pos=(20.0, 40.0)))\n'
    )
    inlined = balloon.emit(
        inline, target=target, instance='wing_0', face='WingRoot')
    assert isinstance(inlined, SourceEdit), inlined
    assert 'bill_of_materials( assembly )' in inlined.text[len(inline):]
    assert '_bill_of_materials' not in inlined.text[len(inline):]
    fallback = balloon.emit(
        assembly_only, target=target, instance='wing_0', face='WingRoot')
    assert isinstance(fallback, SourceEdit), fallback
    assert '_bill_of_materials(assembly)' in fallback.text[len(assembly_only):]
    assert fallback.summary == "Inserted a balloon for 'wing_0'."
    again = balloon.emit(
        fallback.text, target=target, instance='wing_0', face='WingRoot')
    assert isinstance(again, Refusal)
    assert again.message == "'wing_0' already has a balloon."
    assert 'Item ' not in again.message
    other = balloon.emit(
        fallback.text, target=target, instance='wing_1', face='WingRoot')
    assert isinstance(other, SourceEdit), other
    assert "Inserted a balloon for 'wing_1'." == other.summary


def test_explicit_bom_still_checks_the_row_and_the_item():
    balloon = _verb('balloon')
    assembly_only = _assembly_only_source()
    named = assembly_only + (
        'bom = bill_of_materials(assembly)\n'
        'd.annotate(PartsList(bom=bom, pos=(20.0, 40.0)))\n'
    )
    bill = _Bill((_Row(1, ('wing_0', 'wing_2')), _Row(2, ('wing_1',))))
    target = _FaceTarget('av', 'WingRoot')
    missing = balloon.emit(
        named, target=target, instance='nacelle', face='WingRoot', bom=bill)
    assert isinstance(missing, Refusal)
    assert missing.message == "No parts-list row contains 'nacelle'."
    assert missing.hint == 'The item number has to be a row that exists.'
    first = balloon.emit(
        named, target=target, instance='wing_0', face='WingRoot', bom=bill)
    assert isinstance(first, SourceEdit), first
    added = first.text[len(named):]
    assert '_bill_of_materials(assembly)' in added
    assert 'for_instance(\n    bom,' not in added
    assert first.summary == 'Inserted balloon item 1.'
    duplicate = balloon.emit(
        first.text, target=target, instance='wing_2', face='WingRoot', bom=bill)
    assert isinstance(duplicate, Refusal)
    assert duplicate.message == 'Item 1 is already ballooned.'
    assert duplicate.hint == (
        'Two clicks do not both take item 1. '
        'Each balloon is a different parts-list row.')


def test_shared_row_balloons_are_a_finding_and_an_export_warning(tmp_path, caplog):
    import logging

    from kenforma.drawing.annotation.balloon import Balloon

    class _Anchor:
        def __init__(self, pos):
            self.pos = pos

    class _Bom:
        def __init__(self, rows):
            self.rows = tuple(rows)

        def row_for(self, name):
            for row in self.rows:
                if name in row.instances:
                    return row
            return None

    bom = _Bom((_Row(4, ('wing_0', 'wing_1')), _Row(5, ('hull',))))
    drawing = Drawing(sheet=Sheet.A())
    wing_0 = Balloon.for_instance(
        bom, 'wing_0', applies_to=_Anchor((0.0, 0.0)), pos=(20.0, 20.0))
    wing_1 = Balloon.for_instance(
        bom, 'wing_1', applies_to=_Anchor((1.0, 1.0)), pos=(40.0, 40.0))
    hull = Balloon.for_instance(
        bom, 'hull', applies_to=_Anchor((2.0, 2.0)), pos=(60.0, 60.0))
    assert wing_0.item == wing_1.item == 4
    drawing.annotate(wing_0)
    drawing.annotate(hull)
    assert [item.kind for item in check(drawing)
            if item.kind == 'duplicate_balloon_items'] == []
    drawing.annotate(wing_1)
    found = [item for item in check(drawing)
             if item.kind == 'duplicate_balloon_items']
    assert len(found) == 1
    assert isinstance(found[0].item, DuplicateBalloonItems)
    assert found[0].item.item == '4'
    assert found[0].item.balloons == (wing_0, wing_1)
    other = drawing.add_sheet()
    other.annotate(Balloon.for_instance(
        bom, 'wing_0', applies_to=_Anchor((3.0, 3.0)), pos=(10.0, 10.0)))
    still = [item for item in check(drawing)
             if item.kind == 'duplicate_balloon_items']
    assert len(still) == 1
    assert still[0].item.balloons == (wing_0, wing_1)
    with caplog.at_level(logging.WARNING, logger='kenforma.drawing.document'):
        written = drawing.export(tmp_path / 'duplicates.svg')
    assert Path(written).is_file()
    warnings = [
        rec.message for rec in caplog.records
        if rec.levelno >= logging.WARNING and 'ballooned' in rec.message
    ]
    assert len(warnings) == 1
    assert 'Item 4 is ballooned 2 times' in warnings[0]
    from kenforma.drawing.document import ReleaseRefused
    try:
        drawing.release(tmp_path / 'duplicates.tex', compile=False)
    except ReleaseRefused as exc:
        assert 'balloon' not in str(exc).casefold()
        assert 'find number' not in str(exc).casefold()


def test_an_unballooned_parts_list_row_is_a_finding_and_an_export_warning(
        tmp_path, caplog):
    import logging

    from kenforma.drawing.annotation.balloon import Balloon
    from kenforma.drawing.annotation.parts_list import PartsList
    from kenforma.drawing.bom import BOMRow, BillOfMaterials
    from kenforma.drawing.document import ReleaseRefused

    class _Anchor:
        def __init__(self, pos):
            self.pos = pos

    bom = BillOfMaterials(rows=(
        BOMRow(item=1, quantity=1, name='rib', source='rib',
               instances=('rib_0',)),
        BOMRow(item=2, quantity=1, name='spar', source='spar',
               instances=('spar_0',)),
        BOMRow(item=3, quantity=1, name='skin', source='skin',
               instances=('skin_0',)),
    ))
    drawing = Drawing(sheet=Sheet.A())
    drawing.annotate(PartsList(bom=bom, pos=(20.0, 40.0)))
    drawing.annotate(Balloon(
        item='1', applies_to=_Anchor((0.0, 0.0)), pos=(20.0, 20.0)))
    drawing.annotate(Balloon(
        item='3', applies_to=_Anchor((2.0, 2.0)), pos=(60.0, 60.0)))
    found = [item for item in check(drawing)
             if item.kind == 'unballooned_items']
    assert len(found) == 1
    assert isinstance(found[0].item, UnballoonedItem)
    assert found[0].item.item == 2
    assert found[0].item.instances == ('spar_0',)
    assert unballooned_items(drawing) == (found[0].item,)
    with caplog.at_level(logging.WARNING, logger='kenforma.drawing.document'):
        written = drawing.export(tmp_path / 'unballooned.svg')
    assert Path(written).is_file()
    warnings = [
        rec.message for rec in caplog.records
        if rec.levelno >= logging.WARNING and 'no balloon' in rec.message
    ]
    assert len(warnings) == 1
    assert 'Item 2' in warnings[0]
    try:
        drawing.release(tmp_path / 'unballooned.tex', compile=False)
    except ReleaseRefused as exc:
        text = str(exc).casefold()
        assert 'unballooned' not in text
        assert 'parts list' not in text
        assert 'parts-list' not in text
    other = drawing.add_sheet()
    other.annotate(Balloon(
        item='2', applies_to=_Anchor((1.0, 1.0)), pos=(40.0, 40.0)))
    assert [item for item in check(drawing)
            if item.kind == 'unballooned_items'] == []


def test_a_drawing_with_no_parts_list_has_no_unballooned_findings():
    from kenforma.drawing.annotation.balloon import Balloon

    class _Anchor:
        def __init__(self, pos):
            self.pos = pos

    drawing = Drawing(sheet=Sheet.A())
    drawing.annotate(Balloon(
        item=1, applies_to=_Anchor((0.0, 0.0)), pos=(20.0, 20.0)))
    assert unballooned_items(drawing) == ()
    assert check(drawing) == []


def test_string_and_int_item_numbers_are_one_duplicate_group():
    from kenforma.drawing.annotation.balloon import Balloon

    class _Anchor:
        def __init__(self, pos):
            self.pos = pos

    drawing = Drawing(sheet=Sheet.A())
    text = Balloon(item='4', applies_to=_Anchor((0.0, 0.0)), pos=(20.0, 20.0))
    number = Balloon(item=4, applies_to=_Anchor((1.0, 1.0)), pos=(40.0, 40.0))
    drawing.annotate(text)
    assert [item for item in check(drawing)
            if item.kind == 'duplicate_balloon_items'] == []
    drawing.annotate(number)
    found = [item for item in check(drawing)
             if item.kind == 'duplicate_balloon_items']
    assert len(found) == 1
    assert isinstance(found[0].item, DuplicateBalloonItems)
    assert found[0].item.item == '4'
    assert found[0].item.balloons == (text, number)


def test_an_instance_in_no_row_raises_at_build():
    source = (
        'from kenforma.drawing import Drawing, Sheet\n'
        'from kenforma.drawing.annotation.balloon import Balloon\n'
        '\n'
        'class _Bom:\n'
        '    rows = ()\n'
        '    def row_for(self, name):\n'
        '        return None\n'
        '\n'
        'd = Drawing(sheet=Sheet.A())\n'
        'd.annotate(Balloon.for_instance(_Bom(), "wing_0", applies_to=object()))\n'
    )
    with pytest.raises(KeyError, match='wing_0'):
        build(source)


def test_hole_callout_accepts_a_feature_option():
    hole = _verb('hole_callout')
    edit = hole.emit(VIEW_FIXTURE, target=_ViewHit(0), feature='Clearance')
    assert isinstance(edit, SourceEdit), edit
    assert "'Clearance'" in edit.text


def test_revision_and_parts_list_do_not_duplicate():
    table = next(verb for verb in drawing_verbs() if verb.id == 'revision_block')
    parts = next(verb for verb in drawing_verbs() if verb.id == 'parts_list')
    first = table.emit(VIEW_FIXTURE)
    assert isinstance(first, SourceEdit)
    assert 'raise ' not in first.text
    assert isinstance(table.emit(first.text), Refusal)
    assert isinstance(build(first.text), Drawing)
    assembly = VIEW_FIXTURE + "assembly = d.load_assembly(__file__, 'box.kenforma')\n"
    listed = parts.emit(assembly)
    assert isinstance(listed, SourceEdit), listed
    assert isinstance(parts.emit(listed.text), Refusal)


def test_detail_region_comes_from_the_caller_and_callout_uses_the_parent():
    detail = next(verb for verb in drawing_verbs() if verb.id == 'detail_view')
    callout = next(verb for verb in drawing_verbs() if verb.id == 'detail_callout')
    assert isinstance(detail.emit(FIXTURE), Refusal)
    edit = detail.emit(FIXTURE, center_3d=(22.86, 6.985, 0.0), radius_3d=26.0)
    assert isinstance(edit, SourceEdit), edit
    added = edit.text[len(FIXTURE):]
    assert '22.86' in added and '26.0' in added
    assert '(0.0, 0.0, 0.0)' not in added
    source = (DRAWINGS / 'starfighter_wing_detail.kendraw').read_text(encoding='utf-8')
    assert isinstance(callout.emit(source, target=_ViewHit(0)), SourceEdit)
    on_detail = callout.emit(source, target=_ViewHit(1))
    assert isinstance(on_detail, SourceEdit), on_detail
    added = on_detail.text[len(source):]
    assert 'detail_view=detail' in added
    assert 'parent_view=plan' in added


def test_revision_placeholder_is_flagged_and_not_emitted():
    revise = next(verb for verb in drawing_verbs() if verb.id == 'revise')
    assert isinstance(revise.emit(FIXTURE), Refusal)
    assert isinstance(revise.emit(FIXTURE, description='<revision>'), Refusal)
    handwritten = build(FIXTURE + 'd.revise("A", "<revision>")\n')
    assert 'placeholder_revision' in [item.kind for item in check(handwritten)]
    written = revise.emit(FIXTURE, description='Hole pattern moved')
    assert '<revision>' not in written.text
    assert 'placeholder_revision' not in [
        item.kind for item in check(build(written.text))]


def test_verb_labels_are_the_strip_labels():
    labels = {verb.id: verb.label for verb in drawing_verbs()}
    assert labels == {
        'base_view': 'Base view',
        'section_view': 'Section',
        'detail_view': 'Detail',
        'standard_layout': 'Standard layout',
        'assembly_view': 'Assembly view',
        'auxiliary_view': 'Auxiliary view…',
        'break_view': 'Break view…',
        'crop_view': 'Crop view…',
        'dimension': 'Dimension',
        'note': 'Note',
        'gdt': 'GD&T',
        'datum_symbol': 'Datum',
        'surface_finish': 'Surface finish',
        'balloon': 'Balloon',
        'hole_callout': 'Hole callout',
        'weld': 'Weld',
        'detail_callout': 'Detail callout',
        'parts_list': 'Parts list',
        'revision_block': 'Revision table',
        'add_sheet': 'Add sheet',
        'sheet': 'Sheet size & scale',
        'title_block': 'Title block',
        'revise': 'Revise',
        'units': 'Units…',
        'release': 'Release',
        'check': 'Check',
        'export_dxf': 'Export DXF',
        'export_dxf_r2013': 'Export DXF (R2013)…',
        'export_dwg': 'Export Kenforma DWG (KF1)',
        'export_dwg_converter': 'Export DWG…',
        'stale_part_refs': 'Stale part references',
    }
    tips = {verb.id: verb.tooltip for verb in drawing_verbs()}
    assert 'AutoCAD' in tips['export_dwg']
    assert 'LibreDWG' in tips['export_dwg_converter']
    assert 'ODA' not in tips['export_dwg_converter']
    assert labels['export_dwg_converter'].endswith('…')
    assert '…' not in labels['export_dwg']


def test_descriptors_are_validated_and_available_greys_a_view_hit(tmp_path):
    with pytest.raises(ValueError):
        DrawingVerb('x', 'X', 'nope', 'primary', lambda *_a, **_k: None)
    with pytest.raises(ValueError):
        DrawingVerb('x', 'X', 'layout', 'no-such-tier', lambda *_a, **_k: None)
    with pytest.raises(ValueError):
        DrawingVerb('x', 'X', 'layout', 'primary', lambda *_a, **_k: None, kind='action')
    drawing = build(VIEW_FIXTURE)
    drawing.source_path = tmp_path / 'view.kendraw'
    drawing.source_path.write_text(VIEW_FIXTURE, encoding='utf-8')
    feature = {
        'dimension', 'gdt', 'datum_symbol', 'surface_finish', 'balloon',
        'hole_callout', 'weld',
    }
    for verb in drawing_verbs():
        answer = verb.available(drawing, _ViewHit(0))
        assert answer is True or isinstance(answer, Refusal)
        if verb.id in feature:
            assert isinstance(answer, Refusal), verb.id
        if verb.kind == 'action':
            assert answer is True
    datum = next(verb for verb in drawing_verbs() if verb.id == 'datum_symbol')
    face = _FaceTarget('top', 'Boss1.bottom')
    assert datum.available(drawing, face) is True


def _exec_beside(source: str, beside: Path, tmp_path: Path):
    """Execute ``source`` as a ``.kendraw`` under ``tmp_path``.

    Shipped sheets load parts as ``../examples/<file>`` from ``__file__``,
    and the title block walks up to ``kenforma.toml``. Those inputs are
    copied beside the temp file. The temp file is not written into the
    repository's ``drawings/``: ``Path.glob('*.kendraw')`` matches a
    leading dot, so a half-written scratch file there is collected by
    other tests under ``pytest -n``.
    """
    import os
    import runpy
    import shutil

    from kenforma.config import searching_from
    from kenforma.drawing.document import Drawing

    root = tmp_path / 'verb-sheet'
    sheet_dir = root / 'drawings'
    examples = root / 'examples'
    if not examples.exists():
        sheet_dir.mkdir(parents=True, exist_ok=True)
        shutil.copytree(REPO / 'examples', examples)
        shutil.copyfile(REPO / 'kenforma.toml', root / 'kenforma.toml')
    tmp = sheet_dir / f'{beside.stem}.{os.getpid()}.verb.kendraw'
    tmp.write_text(source, encoding='utf-8')
    try:
        with searching_from(tmp):
            namespace = runpy.run_path(str(tmp), run_name='__main__')
    finally:
        tmp.unlink(missing_ok=True)
    for key in ('__drawing__', 'd', 'drawing'):
        found = namespace.get(key)
        if isinstance(found, Drawing):
            return found
    drawings = [value for value in namespace.values() if isinstance(value, Drawing)]
    if len(drawings) == 1:
        return drawings[0]
    raise LookupError('the .kendraw did not build a Drawing')


# Verbs a view span can apply. A face or hole target is a different test;
# if one of these starts refusing, the count below fails instead of the
# loop skipping it.
_VIEW_SPAN_APPLIES = {
    'base_view', 'section_view', 'detail_view', 'standard_layout',
    'note', 'revision_block', 'add_sheet', 'sheet', 'title_block', 'revise',
    'units',
}


def _assert_view_span_applied(path_name: str, applied: list):
    expected = set(_VIEW_SPAN_APPLIES)
    if path_name == 'starfighter_wing.kendraw':
        expected.discard('revision_block')
    if path_name == 'starfighter_wing_detail.kendraw':
        expected.add('detail_callout')
    assert set(applied) == expected, (
        path_name, sorted(set(applied) ^ expected))


def _strict_svg(drawing, path: Path):
    """Strict SVG of every sheet. More than one sheet is ``<stem>-shN.svg``."""
    written = Path(drawing.export(path, backend='svg', strict=True))
    paths = [Path(item) for item in (getattr(drawing, 'last_export_paths', None) or (written,))]
    assert paths
    for item in paths:
        assert item.is_file() and item.stat().st_size > 0, item


@pytest.mark.occ
@pytest.mark.parametrize('path', _shipped_kendraws(), ids=lambda path: path.name)
def test_edit_verbs_on_shipped_drawings(path, tmp_path):
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    source = path.read_text(encoding='utf-8')
    drawing = _exec_beside(source, path, tmp_path)
    span = source_span(source, drawing, drawing.views[0]) if drawing.views else None
    applied = []
    for verb in drawing_verbs():
        if verb.kind != 'edit':
            continue
        kwargs = _emit_kwargs(verb, target=span)
        edit = verb.emit(source, **kwargs)
        if isinstance(edit, Refusal):
            continue
        applied.append(verb.id)
        try:
            built = _exec_beside(edit.text, path, tmp_path)
        except (NameError, ValueError) as exc:
            raise AssertionError(f'{verb.id} on {path.name}: {exc}') from exc
        _strict_svg(built, tmp_path / f'{path.stem}-{verb.id}.svg')
    _assert_view_span_applied(path.name, applied)


@pytest.mark.occ
@pytest.mark.parametrize('path', _shipped_kendraws(), ids=lambda path: path.name)
def test_edit_verbs_twice_on_shipped_drawings(path, tmp_path):
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    source = path.read_text(encoding='utf-8')
    drawing = _exec_beside(source, path, tmp_path)
    span = source_span(source, drawing, drawing.views[0]) if drawing.views else None
    before = len(drawing.views)
    applied = []
    for verb in drawing_verbs():
        if verb.kind != 'edit':
            continue
        kwargs = _emit_kwargs(verb, target=span)
        first = verb.emit(source, **kwargs)
        if isinstance(first, Refusal):
            continue
        applied.append(verb.id)
        second = verb.emit(first.text, **kwargs)
        if verb.id in ('revision_block', 'parts_list'):
            assert isinstance(second, Refusal), (verb.id, second)
            continue
        assert isinstance(second, SourceEdit), (verb.id, second)
        try:
            built = _exec_beside(second.text, path, tmp_path)
        except (NameError, ValueError) as exc:
            raise AssertionError(f'{verb.id} twice on {path.name}: {exc}') from exc
        if verb.id not in _ADDS_VIEWS:
            assert len(built.views) == before, verb.id
        _strict_svg(built, tmp_path / f'{path.stem}-{verb.id}-twice.svg')
    _assert_view_span_applied(path.name, applied)


def _drop_annotates(source: str, ctor: str) -> str:
    lines = source.splitlines(keepends=True)
    kept = []
    skipping = False
    depth = 0
    for line in lines:
        if not skipping and f'd.annotate({ctor}(' in line:
            skipping = True
            depth = line.count('(') - line.count(')')
            if depth <= 0:
                skipping = False
            continue
        if skipping:
            depth += line.count('(') - line.count(')')
            if depth <= 0:
                skipping = False
            continue
        kept.append(line)
    return ''.join(kept)


@pytest.mark.occ
def test_datum_on_a_declared_face_survives_strict_svg(tmp_path):
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    path = DRAWINGS / 'bracket_gdt.kendraw'
    original = path.read_text(encoding='utf-8')
    drawing = _exec_beside(original, path, tmp_path)
    part = drawing.views[0].part
    assert {letter: datum.face_id for letter, datum in part.datums.items()}['A'] == 'Boss1.bottom'
    source = _drop_annotates(original, 'DatumFeatureSymbol')
    datum = next(verb for verb in drawing_verbs() if verb.id == 'datum_symbol')
    edit = datum.emit(
        source, target=_FaceTarget('front', 'Boss1.bottom', part=part))
    assert isinstance(edit, SourceEdit), edit
    assert "datum='A'" in edit.text or 'datum="A"' in edit.text
    assert 'Boss1.bottom' in edit.text[len(source):]
    built = _exec_beside(edit.text, path, tmp_path)
    _strict_svg(built, tmp_path / 'datum-a.svg')


def _face_verbs():
    wanted = ('gdt', 'dimension', 'surface_finish', 'weld', 'hole_callout')
    verbs = {verb.id: verb for verb in drawing_verbs()}
    return [verbs[name] for name in wanted]


@pytest.mark.occ
def test_face_and_hole_verbs_survive_strict_svg(tmp_path):
    """A view span skips these. A real face or hole must strict-export."""
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    bracket = DRAWINGS / 'bracket_gdt.kendraw'
    source = bracket.read_text(encoding='utf-8')
    drawing = _exec_beside(source, bracket, tmp_path)
    part = drawing.views[0].part
    gdt, dimension, surface, weld, hole = _face_verbs()
    edits = []

    frame = gdt.emit(source, target=_FaceTarget('top', 'Boss1.top', part=part))
    assert isinstance(frame, SourceEdit), frame
    assert frame.text.count("named_face('Boss1.top')") >= 2
    edits.append(('gdt', bracket, frame))

    # Side faces are edge-on in the top view, so a linear endpoint
    # there has no projected polyline. The shipped bracket drawing
    # already dimensions these two hole walls in that view.
    span = dimension.emit(
        source,
        target=_FaceTarget(
            'top', 'Cut1.wall', to_face='HolePattern.instance_3.Cut1.wall'),
    )
    assert isinstance(span, SourceEdit), span
    added = span.text[len(source):]
    assert "named_face('Cut1.wall')" in added
    assert "named_face('HolePattern.instance_3.Cut1.wall')" in added
    edits.append(('dimension', bracket, span))

    finish = surface.emit(
        source, target=_FaceTarget('top', 'Boss1.top'), kind='ANY')
    assert isinstance(finish, SourceEdit), finish
    assert '_SurfaceKind.ANY' in finish.text
    edits.append(('surface_finish', bracket, finish))

    symbol = weld.emit(
        source, target=_FaceTarget('top', 'Boss1.top'),
        weld='FILLET', side='ARROW')
    assert isinstance(symbol, SourceEdit), symbol
    assert 'FILLET' in symbol.text and 'ARROW' in symbol.text
    edits.append(('weld', bracket, symbol))

    plate = DRAWINGS / 'hole_plate.kendraw'
    callout = hole.emit(
        plate.read_text(encoding='utf-8'), target=_HoleTarget('top', feature='Clearance'))
    assert isinstance(callout, SourceEdit), callout
    assert "'Clearance'" in callout.text
    edits.append(('hole_callout', plate, callout))

    assert len(edits) == 5
    for name, path, edit in edits:
        built = _exec_beside(edit.text, path, tmp_path)
        _strict_svg(built, tmp_path / f'{name}.svg')


@pytest.mark.occ
def test_balloon_on_an_assembly_only_drawing_survives_strict_svg(tmp_path, monkeypatch):
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from kenforma.drawing.document import Drawing
    from kenforma.runner import KenformaRunner

    def load_assembly(self, here, relative):
        path = Path(here).resolve().parent / relative
        return KenformaRunner().run(str(path)).assembly

    monkeypatch.setattr(Drawing, 'load_assembly', load_assembly, raising=False)
    beside = DRAWINGS / 'bracket_gdt.kendraw'
    source = (
        'from kenforma.drawing import Drawing, Sheet, AssemblyView\n'
        '\n'
        'd = Drawing(sheet=Sheet.D(scale="1:2"))\n'
        'assembly = d.load_assembly(__file__, "../examples/starfighter.kenforma")\n'
        'av = d.view(AssemblyView(\n'
        '    assembly=assembly, projection="front", pos=(420.0, 300.0), scale=0.5))\n'
    )
    balloon = next(verb for verb in drawing_verbs() if verb.id == 'balloon')
    bom_drawing = _exec_beside(source, beside, tmp_path)
    from kenforma.drawing.bom import bill_of_materials
    bom = bill_of_materials(bom_drawing.views[0].assembly)
    edit = balloon.emit(
        source, target=_FaceTarget('av', 'HullBarrel'),
        instance='hull', bom=bom)
    assert isinstance(edit, SourceEdit), edit
    added = edit.text[len(source):]
    assert "av.named_face('hull', 'HullBarrel')" in added
    assert 'part.named_face' not in edit.text
    assert 'load_part' not in edit.text
    built = _exec_beside(edit.text, beside, tmp_path)
    _strict_svg(built, tmp_path / 'balloon.svg')


@pytest.mark.occ
def test_balloon_ui_path_takes_the_parts_list_item(tmp_path, monkeypatch):
    """The dialog path: available, refuse, choices, emit, strict SVG.

    ``Drawing.load_assembly`` is not on this base (#2577), so the
    assembly is loaded the way the assembly-only balloon test loads it.
    """
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    import os

    from kenforma.drawing.annotation.balloon import Balloon
    from kenforma.drawing.annotation.parts_list import PartsList
    from kenforma.drawing.document import Drawing
    from kenforma.runner import KenformaRunner

    def load_assembly(self, here, relative):
        path = Path(here).resolve().parent / relative
        return KenformaRunner().run(str(path)).assembly

    monkeypatch.setattr(Drawing, 'load_assembly', load_assembly, raising=False)
    beside = DRAWINGS / 'bracket_gdt.kendraw'
    source = (
        'from kenforma.drawing import Drawing, Sheet, AssemblyView\n'
        'from kenforma.drawing.annotation.parts_list import PartsList\n'
        'from kenforma.drawing.bom import bill_of_materials\n'
        '\n'
        'd = Drawing(sheet=Sheet.D(scale="1:2"))\n'
        'assembly = d.load_assembly(__file__, "../examples/starfighter.kenforma")\n'
        'bom = bill_of_materials(assembly)\n'
        'av = d.view(AssemblyView(\n'
        '    assembly=assembly, projection="front", pos=(420.0, 300.0), scale=0.5))\n'
        'd.annotate(PartsList(bom=bom, pos=(20.0, 40.0)))\n'
    )
    drawing = _exec_beside(source, beside, tmp_path)
    # The scratch source lives under tmp_path, never in the repo's drawings/.
    kept = tmp_path / 'verb-sheet' / 'drawings' / f'balloon-ui.{os.getpid()}.kendraw'
    kept.write_text(source, encoding='utf-8')
    try:
        drawing.source_path = kept
        balloon = _verb('balloon')
        hit = _FaceTarget('av', 'pending')
        assert balloon.available(drawing, hit) is True
        refused = balloon.emit(source, target=hit)
        assert isinstance(refused, Refusal)
        assert refused.hint.startswith('Pass instance and face')
        fields = {field.name: field for field in balloon.caller_fields}
        instances = fields['instance'].choices(drawing, {})
        assert instances
        parts = next(
            item for item in drawing.annotations if isinstance(item, PartsList))
        picked = None
        for name in instances:
            row = parts.bom.row_for(name)
            if row is not None and len(tuple(row.instances)) > 1:
                picked = name
                break
        assert picked, instances
        faces = fields['face'].choices(drawing, {'instance': picked})
        assert faces
        # WingRoot is the alias the assembly view already resolves for a wing.
        if 'WingRoot' in faces:
            face = 'WingRoot'
        else:
            face = next(
                (name for name in faces if name.endswith('.top')), faces[0])
        edit = balloon.emit(source, target=hit, instance=picked, face=face)
        assert isinstance(edit, SourceEdit), edit
        added = edit.text[len(source):]
        assert 'for_instance(\n    bom,' in added
        assert f"named_face({picked!r}, {face!r})" in added
        built = _exec_beside(edit.text, beside, tmp_path)
        _strict_svg(built, tmp_path / 'balloon-ui.svg')
        built_parts = next(
            item for item in built.annotations if isinstance(item, PartsList))
        balloons = [item for item in built.annotations if isinstance(item, Balloon)]
        assert len(balloons) == 1
        assert balloons[0].item == built_parts.bom.row_for(picked).item
    finally:
        kept.unlink(missing_ok=True)


# ── Coverage ──────────────────────────────────────────────────────────────────

def _plate():
    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, mm

    part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                material=Material.steel(), registry=ColorRegistry())

    @part.sketch(part.XY_plane)
    def base(sk):
        A = sk.point(0.0 * mm, 0.0 * mm)
        B = sk.point(40.0 * mm, 0.0 * mm)
        C = sk.point(40.0 * mm, 40.0 * mm)
        D = sk.point(0.0 * mm, 40.0 * mm)
        L1, L2 = sk.line(A, B), sk.line(B, C)
        L3, L4 = sk.line(C, D), sk.line(D, A)
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.horizontal(L1), sk.horizontal(L3),
            sk.vertical(L2), sk.vertical(L4),
            sk.length(L1) == 40.0 * mm,
            sk.length(L2) == 40.0 * mm,
        )
        return sk

    part.extrude(base, depth=5.0 * mm, name='Boss1')
    return part


def _mbd_drawing():
    from kenforma.drawing.annotation.gdt import Characteristic, ToleranceZone
    from kenforma.geometry.dimension import DimensionKind
    from kenforma.units import mm

    part = _plate()
    part.named_face('Boss1.top').tolerance(
        Characteristic.FLATNESS, ToleranceZone(0.05))
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
    drawing = Drawing(sheet=Sheet.B())
    drawing.add_part_ref(PartRef(
        path=Path('plate.kenforma'),
        part=part,
        geometry_hash='sha256:' + 'b' * 64,
        pinned_geometry_hash='sha256:' + 'a' * 64,
        geometry_changed=True,
    ))
    return drawing


def _stale_only():
    drawing = Drawing(sheet=Sheet.B())
    drawing.part_refs.append(PartRef(
        path=Path('moved.kenforma'),
        geometry_hash='sha256:' + 'd' * 64,
        pinned_geometry_hash='sha256:' + 'c' * 64,
        geometry_changed=True,
    ))
    return drawing


def _assert_check_matches(drawing):
    from kenforma.drawing.layout.title_block import title_block_check_findings

    findings = check(drawing)
    assert all(isinstance(item, Finding) for item in findings)
    wrapped = (
        [('unshown_dimensions', item) for item in drawing.unshown_dimensions()]
        + [('uncovered_declarations', item)
           for item in drawing.uncovered_declarations()]
        + [('unshown_tolerances', item) for item in drawing.unshown_tolerances()]
        + [('stale_part_refs', item) for item in drawing.stale_part_refs()]
    )
    got = [(item.kind, item.item) for item in findings]
    assert got[:len(wrapped)] == wrapped
    tail = got[len(wrapped):]
    allowed = (
        'placeholder_note', 'placeholder_revision',
        'title_block_identifier', 'title_block_cage',
        'section_caption_mismatch', 'general_tolerance_blank',
        'projection_symbol_mismatch',
    )
    assert all(kind in allowed for kind, _item in tail)
    assert [
        (kind, item) for kind, item in tail
        if kind in ('title_block_identifier', 'title_block_cage')
    ] == list(title_block_check_findings(drawing))


def test_check_matches_the_four_queries_on_fixture_drawings():
    empty = Drawing(sheet=Sheet.B())
    _assert_check_matches(empty)
    _assert_check_matches(_stale_only())
    covered = _mbd_drawing()
    assert covered.unshown_dimensions()
    assert covered.uncovered_declarations()
    assert covered.unshown_tolerances()
    assert covered.stale_part_refs()
    _assert_check_matches(covered)


@pytest.mark.occ
def test_check_matches_on_shipped_drawings(tmp_path):
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from kenforma.drawing._runner import draw_kendraw_file

    for path in _shipped_kendraws():
        result = draw_kendraw_file(path, out=tmp_path / f'{path.stem}.svg')
        assert result.drawing is not None, result.errors
        _assert_check_matches(result.drawing)


# ── Spans ─────────────────────────────────────────────────────────────────────

def test_source_span_round_trip():
    drawing = build(SPAN_SOURCE)
    view_span = source_span(SPAN_SOURCE, drawing, drawing.views[0])
    dim_span = source_span(SPAN_SOURCE, drawing, drawing.annotations[0])

    assert _cut(SPAN_SOURCE, view_span) == view_span.text
    assert _cut(SPAN_SOURCE, dim_span) == dim_span.text
    ast.parse(view_span.text)
    ast.parse(dim_span.text)
    assert 'OrthographicView' in view_span.text
    assert 'LinearDimension' in dim_span.text

    # Hit-test boxes carry the same index view_at / dimension_at would.
    assert source_span(SPAN_SOURCE, drawing, _ViewHit(0)) == view_span
    assert source_span(SPAN_SOURCE, drawing, _DimensionHit(0)) == dim_span

    # Copy snippet, put back, build again: the same calls.
    again = build(SPAN_SOURCE)
    assert source_span(SPAN_SOURCE, again, again.views[0]).text == view_span.text
    assert len(again.views) == 1
    assert len(again.annotations) == 1


# ── Modifiers ─────────────────────────────────────────────────────────────────

def _mark_as_methods() -> list[str]:
    methods = []
    for path in (MAINWINDOW, MAINWINDOW.with_name('_mw_drawing_annotations.py')):
        tree = ast.parse(path.read_text(encoding='utf-8'))
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            for item in node.body:
                if (isinstance(item, ast.FunctionDef)
                        and item.name.startswith('_place_')
                        and item.name.endswith('_from_menu')):
                    methods.append(item.name)
    start = methods.index('_place_nts_from_menu')
    end = methods.index('_place_ors_from_menu')
    return methods[start:end + 1]


def _mark_as_keys() -> list[str]:
    import re
    keys = re.findall(r"^KEY_\w+ = '(mark_[^']+)'",
                      CONTEXT_MENU.read_text(encoding='utf-8'), re.M)
    return [key for key in keys if key != 'mark_datum']


def _dimension():
    face = object()
    other = object()
    view = OrthographicView.__new__(OrthographicView)
    return LinearDimension(
        from_=ViewPoint(view=view, geom_ref=face),
        to_=ViewPoint(view=view, geom_ref=other),
        pos=(0.0, 0.0),
    ), face


def test_modifiers_cover_the_81_emitters_once():
    dimension, face = _dimension()
    specs = modifiers_for(dimension)
    assert all(isinstance(spec, ModifierSpec) for spec in specs)
    assert len(specs) == 81
    assert [spec.emitter for spec in specs] == _mark_as_methods()
    assert [spec.key for spec in specs] == _mark_as_keys()
    assert len({spec.emitter for spec in specs}) == 81
    assert len({spec.key for spec in specs}) == 81
    assert {spec.category for spec in specs} == set(MODIFIER_CATEGORIES)
    assert all(spec.face is face for spec in specs)
    assert all(spec.label.startswith('Mark as ') for spec in specs)


# ── DXF / DWG entry points ────────────────────────────────────────────────────

def _sheet():
    from kenforma.drawing import DrawingMetadata
    return Drawing(
        sheet=Sheet.B(scale='1:1'),
        metadata=DrawingMetadata(title='Entry', drawing_number='DXF-1', author='tests'),
    )


def _freeze_ezdxf_clock():
    """ezdxf stamps the wall clock into a comment. Freeze it so two
    writes of one drawing are the same bytes."""
    import ezdxf.document as doc

    fixed_utc = datetime(2026, 9, 25, 12, 0, 0, tzinfo=timezone.utc)
    fixed_naive = datetime(2026, 9, 25, 12, 0, 0)

    class _DateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return fixed_naive
            return fixed_utc.astimezone(tz)

    return patch.object(doc, 'datetime', _DateTime)


def _same_bytes(write, suffix):
    import tempfile
    drawing = _sheet()
    directory = Path(tempfile.mkdtemp())
    first = directory / f'a{suffix}'
    second = directory / f'b{suffix}'
    with _freeze_ezdxf_clock():
        write(drawing, first)
        drawing.export(second, backend=suffix.lstrip('.'))
    assert first.read_bytes() == second.read_bytes()


def test_export_signatures_match_svg_and_pdf():
    from kenforma.drawing.backend import dxf, dwg, pdf, svg
    from kenforma.drawing import dwg as dwg_module

    expected = inspect.signature(svg.export)
    for fn in (pdf.export, dxf.export, dwg.export, dwg_module.export):
        assert inspect.signature(fn) == expected


def test_dxf_export_matches_backend_bytes(tmp_path):
    from kenforma.drawing.backend.dxf import export
    _same_bytes(lambda drawing, path: export(drawing, path), '.dxf')


def test_dwg_export_matches_backend_bytes():
    from kenforma.drawing.backend.dwg import export as backend_export
    from kenforma.drawing.dwg import export as module_export

    _same_bytes(lambda drawing, path: backend_export(drawing, path), '.kf1dwg')
    _same_bytes(lambda drawing, path: module_export(drawing, path), '.kf1dwg')


@pytest.mark.occ
def test_dxf_and_dwg_match_on_shipped_drawings(tmp_path):
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    pytest.importorskip('ezdxf', reason='ezdxf required')
    from kenforma.drawing._runner import draw_kendraw_file
    from kenforma.drawing.backend.dxf import export as export_dxf
    from kenforma.drawing.dwg import export as export_dwg

    for name in ('bracket', 'bracket_gdt', 'hole_plate'):
        result = draw_kendraw_file(
            DRAWINGS / f'{name}.kendraw', out=tmp_path / f'{name}-run.svg')
        assert result.drawing is not None, result.errors
        drawing = result.drawing
        with _freeze_ezdxf_clock():
            via = tmp_path / f'{name}.dxf'
            direct = tmp_path / f'{name}-direct.dxf'
            export_dxf(drawing, via)
            drawing.export(direct, backend='dxf')
            assert via.read_bytes() == direct.read_bytes()
            via_dwg = tmp_path / f'{name}.kf1dwg'
            direct_dwg = tmp_path / f'{name}-direct.kf1dwg'
            export_dwg(drawing, via_dwg)
            drawing.export(direct_dwg, backend='kf1dwg')
            assert via_dwg.read_bytes() == direct_dwg.read_bytes()
