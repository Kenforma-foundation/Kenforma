"""
tests/test_ui_rounding_variants_panel.py
=======================================
ui_03 existing-dialog slice: Full Round, Face Fillet, Vertex Chamfer
on the Place Fillet / Place Chamfer forms.

Offscreen Qt. Type labels, SI anchors, and factory argument lists are
literals in this file — not strings copied back from the emitter.
"""

from __future__ import annotations

import math
import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from kenforma.ui.picking import Refusal
from kenforma.ui.rounding_emit import apply_placement, call_text, document_length_unit
from kenforma.ui.rounding_place import (
    FULL_ROUND_EXTRA_TOKEN,
    MAGNITUDE_NOT_WRITABLE,
    MIXED_INVALID_FACES,
    RoundingPlacement,
    UNITS_UNRESOLVED,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.source_undo import SourceUndoStack, apply_replace_spans


BOX = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='box',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='box_sk')
def box_sk(sk):
    sk.polyline([
        (0 * mm, 0 * mm),
        (40 * mm, 0 * mm),
        (40 * mm, 40 * mm),
        (0 * mm, 40 * mm),
    ])
    return sk

part.extrude(box_sk, depth=40 * mm, name='Box')
'''

RIB = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='rib',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='rib_sk')
def rib_sk(sk):
    sk.polyline([
        (0 * mm, 0 * mm),
        (40 * mm, 0 * mm),
        (40 * mm, 4 * mm),
        (0 * mm, 4 * mm),
    ])
    return sk

part.extrude(rib_sk, depth=20 * mm, name='Rib')
'''

INCH = BOX.replace('mm', 'inch').replace("UnitSystem('inch', 'degree')",
                                         "UnitSystem('inch', 'degree')")

U_INCH = '''\
import kenforma.units as u
from kenforma.part import Material, Part

part = Part(
    name='box',
    units=u.UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='box_sk')
def box_sk(sk):
    sk.polyline([
        (0 * u.inch, 0 * u.inch),
        (40 * u.inch, 0 * u.inch),
        (40 * u.inch, 40 * u.inch),
        (0 * u.inch, 40 * u.inch),
    ])
    return sk

part.extrude(box_sk, depth=40 * u.inch, name='Box')
'''

U_INCH_RIB = '''\
import kenforma.units as u
from kenforma.part import Material, Part

part = Part(
    name='rib',
    units=u.UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='rib_sk')
def rib_sk(sk):
    sk.polyline([
        (0 * u.inch, 0 * u.inch),
        (40 * u.inch, 0 * u.inch),
        (40 * u.inch, 4 * u.inch),
        (0 * u.inch, 4 * u.inch),
    ])
    return sk

part.extrude(rib_sk, depth=20 * u.inch, name='Rib')
'''

INCH_RIB = RIB.replace('mm', 'inch')

INCH_RADIAN_MM = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch, radian, mm

part = Part(
    name='box',
    units=UnitSystem('inch', 'radian'),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='box_sk')
def box_sk(sk):
    sk.polyline([
        (0 * mm, 0 * mm),
        (40 * mm, 0 * mm),
        (40 * mm, 40 * mm),
        (0 * mm, 40 * mm),
    ])
    return sk

part.extrude(box_sk, depth=40 * mm, name='Box')
'''

INCH_RADIAN_MM_RIB = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch, radian, mm

part = Part(
    name='rib',
    units=UnitSystem('inch', 'radian'),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='rib_sk')
def rib_sk(sk):
    sk.polyline([
        (0 * mm, 0 * mm),
        (40 * mm, 0 * mm),
        (40 * mm, 4 * mm),
        (0 * mm, 4 * mm),
    ])
    return sk

part.extrude(rib_sk, depth=20 * mm, name='Rib')
'''

U_METER = '''\
import kenforma.units as u
from kenforma.part import Material, Part

part = Part(
    name='box',
    units=u.UnitSystem('m', 'degree'),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='box_sk')
def box_sk(sk):
    sk.polyline([
        (0 * u.meter, 0 * u.meter),
        (0.04 * u.meter, 0 * u.meter),
        (0.04 * u.meter, 0.04 * u.meter),
        (0 * u.meter, 0.04 * u.meter),
    ])
    return sk

part.extrude(box_sk, depth=0.04 * u.meter, name='Box')
'''

U_METER_RIB = '''\
import kenforma.units as u
from kenforma.part import Material, Part

part = Part(
    name='rib',
    units=u.UnitSystem('m', 'degree'),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='rib_sk')
def rib_sk(sk):
    sk.polyline([
        (0 * u.meter, 0 * u.meter),
        (0.04 * u.meter, 0 * u.meter),
        (0.04 * u.meter, 0.004 * u.meter),
        (0 * u.meter, 0.004 * u.meter),
    ])
    return sk

part.extrude(rib_sk, depth=0.02 * u.meter, name='Rib')
'''

ADVANCED_FULL = RIB + (
    "part.fillet_full_round('Rib.side_0', 'Rib.top', 'Rib.side_2', "
    "name='RibRound')\n"
)
ADVANCED_FACES = BOX + (
    "part.fillet_faces(['Box.top'], ['Box.side_0'], 3.0 * mm, "
    "name='FaceBlend')\n"
)
ADVANCED_VERTEX = BOX + (
    "part.chamfer_vertex('Box.top.vertex_0', 3.0 * mm, 4.0 * mm, "
    "5.0 * mm, name='Corner')\n"
)


class _Editor:
    def __init__(self, text: str):
        self._text = text
        self.replace_calls = 0
        self.line = None

    def text(self) -> str:
        return self._text

    def setText(self, text: str) -> None:
        raise AssertionError('setText')

    def go_to_line(self, line: int) -> None:
        self.line = line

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
                changing, key=lambda row: row[0], reverse=True):
            text = text[:start] + replacement + text[end:]
        self._text = text
        if source_undo is not None:
            source_undo.push(label, before, text)
        return None


class RecordingHost:
    """Production ``_commit_rounding_placement`` on a recording duck.

    Copied from ``KenformaMainWindow._commit_rounding_placement`` so
    this module does not construct the window.
    """

    def __init__(self, source: str, *, token='doc-1'):
        self._editor = _Editor(source)
        self._source_undo = SourceUndoStack()
        self._document_token = token
        self.errors = []
        self.messages = []
        self._statusbar = SimpleNamespace(
            show_error=self.errors.append,
            show_message=self.messages.append,
        )
        self._dirty = False
        self._auto = False
        self.ran = 0

    def _blocks_new_feature_name(self, name: str) -> bool:
        return False

    def _apply_replace_spans(self, edits, *, label, source_undo=None):
        return apply_replace_spans(
            self._editor.replace_spans, edits, label=label,
            source_undo=source_undo)

    def _feature_source_undo(self):
        mark = getattr(self._source_undo, 'as_feature', None)
        return mark() if callable(mark) else self._source_undo

    def _update_title(self) -> None:
        return None

    def _auto_is_on(self) -> bool:
        return self._auto

    def _run_now_after_edit(self) -> None:
        self.ran += 1

    def _commit_rounding_placement(self, placement) -> None:
        from kenforma.ui.picking import Refusal
        from kenforma.ui.rounding_emit import apply_placement, replacement_span

        if placement is None:
            return
        if self._blocks_new_feature_name(getattr(placement, 'name', '') or ''):
            return
        before = self._editor.text()
        edit = apply_placement(before, placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        span = replacement_span(before, edit.text)
        if span is None:
            return
        message = self._apply_replace_spans(
            [span],
            label=edit.summary or f'Place {placement.kind}',
            source_undo=self._feature_source_undo(),
        )
        if message:
            self._statusbar.show_error(message)
            return
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        if not self._auto_is_on():
            self._run_now_after_edit()


def _run(source: str):
    from kenforma.runner import KenformaRunner
    result = KenformaRunner().run_source(source)
    assert result.success, result.errors or result.exception
    return result.part


# ── Qt-free placement / emit ──────────────────────────────────────────────────


def test_ordinary_fillet_record_still_has_blank_variant():
    got = RoundingPlacement(
        kind='fillet', edge='Box.top.edge_0', magnitude=2.0)
    assert got.kind == 'fillet'
    assert got.edge == 'Box.top.edge_0'
    assert got.magnitude == pytest.approx(2.0)
    assert got.variant == ''
    assert got.is_ordinary
    assert call_text('part', got, 'mm') == (
        "part.fillet('Box.top.edge_0', radius=2.0 * mm, tangent_chain=True)")


def test_ordinary_chamfer_record_omits_advanced_kwargs():
    got = RoundingPlacement(
        kind='chamfer', edge='Box.top.edge_2', magnitude=0.5)
    text = call_text('part', got, 'mm')
    assert text == "part.chamfer('Box.top.edge_2', distance=0.5 * mm)"
    assert 'chamfer_vertex' not in text
    assert 'distance3' not in text


def test_full_round_emits_the_shipped_positional_factory():
    got = RoundingPlacement(
        kind='fillet', edge='Rib.top', variant='full_round',
        side1='Rib.side_0', center='Rib.top', side2='Rib.side_2',
        name='RibRound')
    text = call_text('part', got, 'mm')
    assert text == (
        "part.fillet_full_round('Rib.side_0', 'Rib.top', 'Rib.side_2', "
        "name='RibRound')")
    assert 'radius' not in text
    assert 'blend_radius' not in text


def test_face_fillet_emits_two_sets_and_a_quantity():
    got = RoundingPlacement(
        kind='fillet', edge='Box.top', magnitude=3.0, variant='faces',
        set1=('Box.top',), set2=('Box.side_0',), name='FaceBlend')
    text = call_text('part', got, 'mm')
    assert text == (
        "part.fillet_faces(['Box.top'], ['Box.side_0'], 3.0 * mm, "
        "name='FaceBlend')")


def test_vertex_chamfer_named_and_xyz_forms():
    named = RoundingPlacement(
        kind='chamfer', edge='Box.top.vertex_0', magnitude=3.0,
        variant='vertex', vertex='Box.top.vertex_0',
        distance2=4.0, distance3=5.0, name='Corner')
    assert call_text('part', named, 'mm') == (
        "part.chamfer_vertex('Box.top.vertex_0', 3.0 * mm, 4.0 * mm, "
        "5.0 * mm, name='Corner')")
    xyz = RoundingPlacement(
        kind='chamfer', edge='vertex', magnitude=3.0, variant='vertex',
        vertex_xyz=(0.0, 0.0, 40.0), distance2=4.0, distance3=5.0)
    assert call_text('part', xyz, 'mm') == (
        "part.chamfer_vertex((0.0 * mm, 0.0 * mm, 40.0 * mm), "
        "3.0 * mm, 4.0 * mm, 5.0 * mm)")


def test_inch_file_keeps_the_inch_alias():
    got = apply_placement(INCH, RoundingPlacement(
        kind='fillet', edge='Box.top', magnitude=0.125, variant='faces',
        set1=('Box.top',), set2=('Box.side_0',)))
    assert isinstance(got, SourceEdit)
    assert '0.125 * inch' in got.text
    assert ' * mm' not in got.text.split('fillet_faces')[1]


def test_qualified_u_inch_doc_emits_inch_for_each_mode():
    faces = apply_placement(U_INCH, RoundingPlacement(
        kind='fillet', edge='Box.top', magnitude=0.125, variant='faces',
        set1=('Box.top',), set2=('Box.side_0',)))
    assert isinstance(faces, SourceEdit)
    assert "part.fillet_faces(['Box.top'], ['Box.side_0'], 0.125 * u.inch)" in (
        faces.text)
    assert 'from kenforma.units import mm' not in faces.text
    assert ' * mm' not in faces.text.split('fillet_faces')[1]

    vertex = apply_placement(U_INCH, RoundingPlacement(
        kind='chamfer', edge='Box.top.vertex_0', magnitude=0.125,
        variant='vertex', vertex='Box.top.vertex_0',
        distance2=0.15, distance3=0.2))
    assert isinstance(vertex, SourceEdit)
    assert (
        "part.chamfer_vertex('Box.top.vertex_0', "
        "0.125 * u.inch, 0.15 * u.inch, 0.2 * u.inch)"
    ) in vertex.text
    assert ' * mm' not in vertex.text.split('chamfer_vertex')[1]

    xyz = apply_placement(U_INCH, RoundingPlacement(
        kind='chamfer', edge='vertex', magnitude=0.125, variant='vertex',
        vertex_xyz=(0.0, 0.0, 1.5), distance2=0.15, distance3=0.2))
    assert isinstance(xyz, SourceEdit)
    assert (
        "part.chamfer_vertex((0.0 * u.inch, 0.0 * u.inch, 1.5 * u.inch), "
        "0.125 * u.inch, 0.15 * u.inch, 0.2 * u.inch)"
    ) in xyz.text
    assert ' * mm' not in xyz.text.split('chamfer_vertex')[1]

    full = apply_placement(U_INCH_RIB, RoundingPlacement(
        kind='fillet', edge='Rib.top', variant='full_round',
        side1='Rib.side_0', center='Rib.top', side2='Rib.side_2'))
    assert isinstance(full, SourceEdit)
    assert (
        "part.fillet_full_round('Rib.side_0', 'Rib.top', 'Rib.side_2')"
    ) in full.text
    assert 'from kenforma.units import mm' not in full.text


def test_document_length_unit_matches_each_doc_spelling():
    assert document_length_unit(BOX) == 'mm'
    assert document_length_unit(INCH) == 'inch'
    assert document_length_unit(U_INCH) == 'u.inch'
    assert document_length_unit(INCH_RADIAN_MM) == 'mm'
    assert document_length_unit(U_METER) == 'u.meter'
    import kenforma.units as units_mod
    assert hasattr(units_mod, 'meter')
    assert not hasattr(units_mod, 'm')


def test_metre_doc_emits_exported_meter_not_u_m():
    got = apply_placement(U_METER, RoundingPlacement(
        kind='fillet', edge='Box.top', magnitude=0.003, variant='faces',
        set1=('Box.top',), set2=('Box.side_0',)))
    assert isinstance(got, SourceEdit)
    assert (
        "part.fillet_faces(['Box.top'], ['Box.side_0'], 0.003 * u.meter)"
    ) in got.text
    assert '* u.m)' not in got.text
    assert 'u.m,' not in got.text
    vertex = apply_placement(U_METER, RoundingPlacement(
        kind='chamfer', edge='Box.top.vertex_0', magnitude=0.003,
        variant='vertex', vertex='Box.top.vertex_0',
        distance2=0.004, distance3=0.005))
    assert isinstance(vertex, SourceEdit)
    assert '0.003 * u.meter' in vertex.text
    assert '* u.m)' not in vertex.text


def test_tiny_face_fillet_radius_round_trips():
    tiny = 0.00001
    got = apply_placement(BOX, RoundingPlacement(
        kind='fillet', edge='Box.top', magnitude=tiny, variant='faces',
        set1=('Box.top',), set2=('Box.side_0',)))
    assert isinstance(got, SourceEdit)
    written = f'{repr(tiny)} * mm'
    assert written in got.text
    assert '0 * mm' not in got.text.split('fillet_faces')[1]
    assert float(repr(tiny)) == tiny
    vertex = apply_placement(BOX, RoundingPlacement(
        kind='chamfer', edge='Box.top.vertex_0', magnitude=tiny,
        variant='vertex', vertex='Box.top.vertex_0',
        distance2=tiny, distance3=tiny,
        vertex_xyz=None))
    assert isinstance(vertex, SourceEdit)
    assert vertex.text.count(written) == 3


def test_non_round_trippable_magnitude_refuses_before_a_write():
    host = RecordingHost(BOX)
    before = host._editor.text()
    got = apply_placement(BOX, RoundingPlacement(
        kind='fillet', edge='Box.top', magnitude=3.0, variant='faces',
        set1=('Box.top',), set2=('Box.side_0',)))
    assert isinstance(got, SourceEdit)
    bypass = SimpleNamespace(
        kind='fillet', edge='Box.top', magnitude=float('nan'),
        variant='faces', set1=('Box.top',), set2=('Box.side_0',),
        side1='', center='', side2='', vertex='', vertex_xyz=None,
        distance2=None, distance3=None, name='',
    )
    refused = apply_placement(BOX, bypass)
    assert isinstance(refused, Refusal)
    assert refused.message == MAGNITUDE_NOT_WRITABLE
    host._commit_rounding_placement(bypass)
    assert host._editor.text() == before
    assert host._editor.replace_calls == 0


def test_ambiguous_length_units_refuse_with_the_pinned_message():
    source = (
        'from kenforma.units import mm, inch\n'
        'from kenforma.part import Part\n'
        'part = Part(name=\'box\')\n'
        'THICK = 10.0 * mm\n'
        'WIDE = 1.0 * inch\n'
        'part.extrude(profile, depth=THICK, name=\'Box\')\n'
    )
    got = apply_placement(source, RoundingPlacement(
        kind='fillet', edge='Box.top', magnitude=0.125, variant='faces',
        set1=('Box.top',), set2=('Box.side_0',)))
    assert isinstance(got, Refusal)
    assert got.message == UNITS_UNRESOLVED
    assert 'fillet_faces' not in source


def test_full_round_duplicate_faces_refuse_before_a_write():
    with pytest.raises(ValueError, match='same named face'):
        RoundingPlacement(
            kind='fillet', edge='Rib.top', variant='full_round',
            side1='Rib.top', center='Rib.top', side2='Rib.side_2')


def test_full_round_extra_tokens_refuse_and_are_not_written():
    with pytest.raises(ValueError) as caught:
        RoundingPlacement(
            kind='fillet', edge='Rib.top', variant='full_round',
            side1='Rib.side_0, Rib.side_1', center='Rib.top',
            side2='Rib.side_2')
    assert str(caught.value) == FULL_ROUND_EXTRA_TOKEN
    with pytest.raises(ValueError) as caught:
        RoundingPlacement(
            kind='fillet', edge='Rib.top', variant='full_round',
            side1='Rib.side_0 extra', center='Rib.top', side2='Rib.side_2')
    assert str(caught.value) == FULL_ROUND_EXTRA_TOKEN
    host = RecordingHost(RIB)
    before = host._editor.text()
    try:
        host._commit_rounding_placement(RoundingPlacement(
            kind='fillet', edge='Rib.top', variant='full_round',
            side1='Rib.side_0, Rib.side_1', center='Rib.top',
            side2='Rib.side_2'))
    except ValueError as exc:
        assert str(exc) == FULL_ROUND_EXTRA_TOKEN
    assert host._editor.text() == before
    assert host._editor.replace_calls == 0


def test_face_fillet_mixed_invalid_refuses_instead_of_truncating():
    with pytest.raises(ValueError) as caught:
        RoundingPlacement(
            kind='fillet', edge='Box.top', magnitude=3.0, variant='faces',
            set1='Box.top, not-a-face', set2=('Box.side_0',))
    assert str(caught.value) == MIXED_INVALID_FACES
    with pytest.raises(ValueError) as caught:
        RoundingPlacement(
            kind='fillet', edge='Box.top', magnitude=3.0, variant='faces',
            set1=('Box.top', 'Box.side_0.edge_0'), set2=('Box.side_1',))
    assert str(caught.value) == MIXED_INVALID_FACES


def test_nan_inf_vertex_distances_refuse():
    for bad in (math.nan, math.inf, -math.inf, 0.0, -1.0):
        with pytest.raises(ValueError, match='three positive distances'):
            RoundingPlacement(
                kind='chamfer', edge='Box.top.vertex_0', magnitude=bad,
                variant='vertex', vertex='Box.top.vertex_0',
                distance2=4.0, distance3=5.0)


def test_unknown_vertex_token_refuses():
    with pytest.raises(ValueError, match='vertex_N'):
        RoundingPlacement(
            kind='chamfer', edge='Box.top', magnitude=3.0,
            variant='vertex', vertex='Box.top',
            distance2=4.0, distance3=5.0)


def test_apply_placement_does_not_write_on_a_missing_part():
    got = apply_placement('x = 1\n', RoundingPlacement(
        kind='fillet', edge='Rib.top', variant='full_round',
        side1='Rib.side_0', center='Rib.top', side2='Rib.side_2'))
    assert isinstance(got, Refusal)
    assert 'no Part' in str(got)


def test_advanced_call_detection_reads_the_source_name():
    from kenforma.ui.rounding_place import advanced_rounding_call
    assert advanced_rounding_call(ADVANCED_FULL, 'RibRound') == (
        'fillet_full_round')
    assert advanced_rounding_call(ADVANCED_FACES, 'FaceBlend') == (
        'fillet_faces')
    assert advanced_rounding_call(ADVANCED_VERTEX, 'Corner') == (
        'chamfer_vertex')
    assert advanced_rounding_call(BOX, 'Box') is None


def test_host_commit_writes_one_span_and_one_feature_undo():
    host = RecordingHost(RIB)
    before = host._editor.text()
    host._commit_rounding_placement(RoundingPlacement(
        kind='fillet', edge='Rib.top', variant='full_round',
        side1='Rib.side_0', center='Rib.top', side2='Rib.side_2',
        name='RibRound'))
    assert host._editor.replace_calls == 1
    assert host.ran == 1
    text = host._editor.text()
    assert (
        "part.fillet_full_round('Rib.side_0', 'Rib.top', 'Rib.side_2', "
        "name='RibRound')"
    ) in text
    command = host._source_undo.peek_undo()
    assert command is not None
    assert command.feature is True
    assert command.before == before
    assert 'roll' not in (command.label or '').lower()
    host._editor._text = command.before
    assert 'fillet_full_round' not in host._editor.text()


def test_emitted_full_round_records_feature_params():
    host = RecordingHost(RIB)
    host._commit_rounding_placement(RoundingPlacement(
        kind='fillet', edge='Rib.top', variant='full_round',
        side1='Rib.side_0', center='Rib.top', side2='Rib.side_2',
        name='RibRound'))
    part = _run(host._editor.text())
    node = part.get_feature('RibRound')
    assert node.kind == 'fillet'
    assert node.params['fillet_kind'] == 'full_round'
    assert node.params['f1'] == 'Rib.side_0'
    assert node.params['center'] == 'Rib.top'
    assert node.params['f2'] == 'Rib.side_2'


def test_emitted_face_fillet_stores_si_radius():
    host = RecordingHost(BOX)
    host._commit_rounding_placement(RoundingPlacement(
        kind='fillet', edge='Box.top', magnitude=3.0, variant='faces',
        set1=('Box.top',), set2=('Box.side_0',), name='FaceBlend'))
    part = _run(host._editor.text())
    node = part.get_feature('FaceBlend')
    assert node.params['fillet_kind'] == 'faces'
    assert node.params['set1'] == ['Box.top']
    assert node.params['set2'] == ['Box.side_0']
    assert node.params['radius_si'] == pytest.approx(0.003)


def test_emitted_vertex_chamfer_stores_three_si_distances():
    host = RecordingHost(BOX)
    host._commit_rounding_placement(RoundingPlacement(
        kind='chamfer', edge='Box.top.vertex_0', magnitude=3.0,
        variant='vertex', vertex='Box.top.vertex_0',
        distance2=4.0, distance3=5.0, name='Corner'))
    part = _run(host._editor.text())
    node = part.get_feature('Corner')
    assert node.params['chamfer_kind'] == 'vertex'
    assert node.params['vertex'] == 'Box.top.vertex_0'
    assert node.params['distance_si'] == pytest.approx(0.003)
    assert node.params['distance2_si'] == pytest.approx(0.004)
    assert node.params['distance3_si'] == pytest.approx(0.005)


def test_xyz_vertex_keeps_the_quantity_triple():
    host = RecordingHost(BOX)
    host._commit_rounding_placement(RoundingPlacement(
        kind='chamfer', edge='vertex', magnitude=3.0, variant='vertex',
        vertex_xyz=(0.0, 0.0, 40.0), distance2=4.0, distance3=5.0,
        name='AtOrigin'))
    text = host._editor.text()
    assert '(0.0 * mm, 0.0 * mm, 40.0 * mm)' in text
    part = _run(text)
    node = part.get_feature('AtOrigin')
    assert node.params['vertex_point_si'][2] == pytest.approx(0.04)


# ── Qt dialogs ────────────────────────────────────────────────────────────────

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog, QWidget  # noqa: E402

from kenforma.ui.chamfer_dialog import (  # noqa: E402
    ChamferDialog, ask_chamfer_edit, ask_chamfer_place, open_chamfer_place,
)
from kenforma.ui.feature_edit import ChamferEdit, FilletEdit  # noqa: E402
from kenforma.ui.fillet_dialog import (  # noqa: E402
    FilletDialog, ask_fillet_edit, ask_fillet_place, open_fillet_place,
)
from kenforma.ui.pick_session import close_for_run, offer_pick  # noqa: E402
from kenforma.ui.theme import PALETTE_A, contrast_ratio  # noqa: E402


class PlaceHost(QWidget):
    """QWidget parent with an editor buffer, for stale-source checks."""

    def __init__(self, source: str, *, token='doc-1', selection='Box.top'):
        super().__init__()
        self._editor = _Editor(source)
        self._document_token = token
        self._selected_face_identifier = selection
        self._selected_edge_identifier = ''


def _shot(widget, name: str) -> str:
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    widget.updateGeometry()
    widget.repaint()
    if app is not None:
        app.processEvents()
    path = f'/tmp/ui_03_x_{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull()
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path


def _close(dialog) -> None:
    close_for_run()
    dialog.close()
    dialog.deleteLater()


def test_place_fillet_type_labels_and_ordinary_default(qtbot):
    dialog = open_fillet_place(None, 'Box.top.edge_0', unit='mm')
    qtbot.addWidget(dialog)
    try:
        labels = [dialog._type.itemText(i) for i in range(dialog._type.count())]
        assert labels == ['Edge Fillet', 'Full Round', 'Face Fillet']
        assert dialog._type.currentText() == 'Edge Fillet'
        assert dialog._radius.isVisible()
        assert not dialog._side1.isVisible()
        assert dialog._setback.isEnabled() is False
        assert 'setback' in dialog._setback.toolTip().lower()
        dialog._radius.setText('2')
        got = dialog.modeless_ordinary_placement()
        assert got.kind == 'fillet'
        assert got.edge == 'Box.top.edge_0'
        assert got.magnitude == pytest.approx(2.0)
        assert got.variant == ''
        assert got.tangent_chain is True
    finally:
        _close(dialog)


def test_place_chamfer_type_labels_and_ordinary_default(qtbot):
    dialog = open_chamfer_place(None, 'Box.top', unit='mm')
    qtbot.addWidget(dialog)
    try:
        labels = [dialog._type.itemText(i) for i in range(dialog._type.count())]
        assert labels == ['Edge Chamfer', 'Vertex Chamfer']
        assert dialog._type.currentText() == 'Edge Chamfer'
        dialog._distance.setText('0.5')
        got = dialog.modeless_ordinary_placement('Box.top')
        assert got.kind == 'chamfer'
        assert got.edge == 'Box.top'
        assert got.magnitude == pytest.approx(0.5)
        assert got.variant == ''
        assert got.distance2 is None
    finally:
        _close(dialog)


def test_ask_fillet_place_ordinary_record_matches_pre_type_fields(
        qtbot, monkeypatch):
    def fake_exec(self):
        assert self._type.currentText() == 'Edge Fillet'
        self._radius.setText('1.5')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(FilletDialog, 'exec', fake_exec)
    got = ask_fillet_place(None, 'Box.top.edge_0', unit='mm')
    assert got.kind == 'fillet'
    assert got.edge == 'Box.top.edge_0'
    assert got.magnitude == pytest.approx(1.5)
    assert got.variant == ''
    assert got.radius_end is None
    assert got.tangent_chain is True


def test_full_round_roles_picks_units_and_no_fake_radius(qtbot):
    host = RecordingHost(RIB)
    writes = []
    dialog = open_fillet_place(
        None, 'Rib.top', unit='mm', on_commit=writes.append)
    qtbot.addWidget(dialog)
    try:
        dialog._type.setCurrentText('Full Round')
        assert dialog.windowTitle() == 'Full Round'
        assert not dialog._radius.isVisible()
        assert 'no typed radius' in dialog._preview.text().lower()
        assert 'not OCC' in dialog._preview.text()
        assert dialog._side1.isVisible()
        offer_pick('Rib.side_0')
        dialog._center.setFocus()
        QApplication.instance().processEvents()
        offer_pick('Rib.top')
        dialog._side2.setFocus()
        QApplication.instance().processEvents()
        offer_pick('Rib.side_2')
        assert writes == []
        assert host._editor.text() == RIB
        dialog.accept()
        assert len(writes) == 1
        placement = writes[0]
        assert placement.kind == 'fillet'
        assert placement.variant == 'full_round'
        assert placement.side1 == 'Rib.side_0'
        assert placement.center == 'Rib.top'
        assert placement.side2 == 'Rib.side_2'
        assert placement.magnitude is None
        host._commit_rounding_placement(placement)
        assert host._editor.replace_calls == 1
        assert 'radius' not in host._editor.text().split('fillet_full_round')[1]
    finally:
        _close(dialog)


def test_face_fillet_sets_radius_and_duplicate_role(qtbot):
    writes = []
    dialog = open_fillet_place(
        None, 'Box.top', unit='mm', on_commit=writes.append)
    qtbot.addWidget(dialog)
    try:
        dialog._type.setCurrentText('Face Fillet')
        dialog._set1.setText('Box.top')
        dialog._set2.setText('Box.top')
        dialog._radius.setText('3')
        dialog.accept()
        assert writes == []
        assert dialog._note.text() == (
            'The same named face cannot fill two different roles.')
        dialog._set2.setText('Box.side_0')
        dialog._radius.setText('nan')
        dialog.accept()
        assert writes == []
        assert dialog._note.text() == (
            'NaN and infinity are not valid magnitudes.')
        dialog._set1.setText('Box.top, not-a-face')
        dialog._radius.setText('3')
        dialog.accept()
        assert writes == []
        assert dialog._note.text() == (
            'Face Fillet needs every token to be a named face; mixed '
            'selections are not written.')
        dialog._set1.setText('Box.top')
        dialog.accept()
        assert len(writes) == 1
        assert writes[0].set1 == ('Box.top',)
        assert writes[0].set2 == ('Box.side_0',)
        assert writes[0].magnitude == pytest.approx(3.0)
    finally:
        _close(dialog)


def test_vertex_named_xyz_nan_and_no_viewport_pick(qtbot):
    writes = []
    dialog = open_chamfer_place(
        None, 'Box.top', unit='mm', on_commit=writes.append)
    qtbot.addWidget(dialog)
    try:
        dialog._type.setCurrentText('Vertex Chamfer')
        assert 'no vertex-pick' in dialog._vertex.toolTip().lower()
        offer_pick('Box.top')
        assert writes == []
        assert dialog._vertex.text() == ''
        dialog._vertex.setText('Box.top')
        dialog._d1.setText('3')
        dialog._d2.setText('4')
        dialog._d3.setText('5')
        dialog.accept()
        assert writes == []
        assert dialog._note.text() == (
            'Vertex Chamfer needs a <face>.vertex_N identifier, or XYZ.')
        dialog._vertex.setText('Box.top.vertex_0')
        dialog._d1.setText('inf')
        dialog.accept()
        assert writes == []
        assert dialog._note.text() == (
            'NaN and infinity are not valid magnitudes.')
        dialog._d1.setText('3')
        dialog.accept()
        assert len(writes) == 1
        assert writes[0].vertex == 'Box.top.vertex_0'
    finally:
        _close(dialog)
    writes = []
    dialog = open_chamfer_place(
        None, 'Box.top', unit='mm', on_commit=writes.append)
    qtbot.addWidget(dialog)
    try:
        dialog._type.setCurrentText('Vertex Chamfer')
        dialog._x.setText('0')
        dialog._y.setText('0')
        dialog._z.setText('40')
        dialog._d1.setText('3')
        dialog._d2.setText('4')
        dialog._d3.setText('5')
        dialog.accept()
        assert len(writes) == 1
        assert writes[0].vertex_xyz == (0.0, 0.0, 40.0)
    finally:
        _close(dialog)


def test_cancel_and_esc_write_nothing(qtbot):
    writes = []
    dialog = open_fillet_place(
        None, 'Box.top', unit='mm', on_commit=writes.append)
    qtbot.addWidget(dialog)
    try:
        dialog._type.setCurrentText('Full Round')
        dialog._side1.setText('Box.side_0')
        dialog._center.setText('Box.top')
        dialog._side2.setText('Box.side_2')
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
        assert writes == []
    finally:
        _close(dialog)
    writes = []
    dialog = open_chamfer_place(
        None, 'Box.top', unit='mm', on_commit=writes.append)
    qtbot.addWidget(dialog)
    try:
        dialog._type.setCurrentText('Vertex Chamfer')
        dialog.reject()
        assert writes == []
        assert dialog.result() == QDialog.DialogCode.Rejected
    finally:
        _close(dialog)


def test_stale_source_and_document_refuse_modeless_commit(qtbot):
    host = PlaceHost(BOX, token='doc-1')
    qtbot.addWidget(host)
    writes = []
    dialog = open_fillet_place(
        host, 'Box.top', unit='mm', on_commit=writes.append)
    qtbot.addWidget(dialog)
    try:
        dialog._type.setCurrentText('Face Fillet')
        dialog._set1.setText('Box.top')
        dialog._set2.setText('Box.side_0')
        dialog._radius.setText('3')
        host._editor._text = BOX + '# edited\n'
        dialog.accept()
        assert writes == []
        assert dialog._note.text() == (
            'The file changed while this dialog was open.')
        host._editor._text = BOX
        host._document_token = 'doc-2'
        dialog.accept()
        assert writes == []
        assert dialog._note.text() == (
            'The document this dialog opened on is no longer current.')
    finally:
        _close(dialog)


def test_stale_selection_refuses_when_the_handle_left_the_file(qtbot):
    host = PlaceHost(BOX)
    qtbot.addWidget(host)
    writes = []
    dialog = open_chamfer_place(
        host, 'Box.top', unit='mm', on_commit=writes.append)
    qtbot.addWidget(dialog)
    try:
        dialog._type.setCurrentText('Vertex Chamfer')
        dialog._vertex.setText('Box.top.vertex_0')
        dialog._d1.setText('3')
        dialog._d2.setText('4')
        dialog._d3.setText('5')
        host._selected_face_identifier = 'Pad.top'
        host._selected_edge_identifier = ''
        dialog.accept()
        assert writes == []
        assert dialog._note.text() == (
            'The selection this dialog opened on is no longer current.')
    finally:
        _close(dialog)


def test_double_commit_and_no_write_before_apply(qtbot):
    host = RecordingHost(RIB)
    writes = []

    def _on_commit(placement):
        writes.append(placement)
        host._commit_rounding_placement(placement)

    dialog = open_fillet_place(
        None, 'Rib.top', unit='mm', on_commit=_on_commit)
    qtbot.addWidget(dialog)
    try:
        dialog._type.setCurrentText('Full Round')
        dialog._side1.setText('Rib.side_0')
        dialog._center.setText('Rib.top')
        dialog._side2.setText('Rib.side_2')
        assert host._editor.replace_calls == 0
        dialog.accept()
        dialog.accept()
        assert len(writes) == 1
        assert host._editor.replace_calls == 1
        assert not any('roll' in msg.lower() for msg in host.messages)
    finally:
        _close(dialog)


def test_unknown_role_on_full_round_stays_open(qtbot):
    writes = []
    dialog = open_fillet_place(
        None, 'Box.top', unit='mm', on_commit=writes.append)
    qtbot.addWidget(dialog)
    try:
        dialog._type.setCurrentText('Full Round')
        dialog._side1.setText('not-a-face')
        dialog._center.setText('Box.top')
        dialog._side2.setText('Box.side_2')
        dialog.accept()
        assert writes == []
        assert dialog._note.text() == (
            'That slot needs a named face, not an edge or vertex.')
        dialog._side1.setText('Box.side_0, Box.side_1')
        dialog.accept()
        assert writes == []
        assert dialog._note.text() == (
            'Each Full Round slot takes one named face; extra tokens '
            'are not written.')
        dialog._side1.setText('Box.side_0 extra')
        dialog.accept()
        assert writes == []
        assert dialog._note.text() == (
            'Each Full Round slot takes one named face; extra tokens '
            'are not written.')
    finally:
        _close(dialog)


def test_read_only_edit_refuses_ordinary_rewrite_of_full_round(
        qtbot, monkeypatch):
    parent = SimpleNamespace(
        _editor=SimpleNamespace(text=lambda: ADVANCED_FULL),
        _last_part=None,
    )
    seen = {}

    def fake_exec(self):
        seen['reason'] = self._read_only_reason
        seen['ok'] = self._ok is not None and self._ok.isEnabled()
        seen['note'] = self._note.text()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(FilletDialog, 'exec', fake_exec)
    got = ask_fillet_edit(
        parent,
        FilletEdit(name='RibRound', radius=None, selector=('Rib.top',)),
        unit='mm',
    )
    assert got is None
    assert seen['reason'] == (
        'This feature is a Full Round (part.fillet_full_round). '
        'This slice cannot rewrite it as an ordinary edge fillet. '
        'Close the dialog and edit the call in the file.')
    assert seen['ok'] is False
    assert seen['note'] == (
        'This feature is a Full Round (part.fillet_full_round). '
        'This slice cannot rewrite it as an ordinary edge fillet. '
        'Close the dialog and edit the call in the file.')


def test_read_only_edit_refuses_face_fillet_and_vertex(qtbot, monkeypatch):
    monkeypatch.setattr(
        FilletDialog, 'exec', lambda self: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(
        ChamferDialog, 'exec', lambda self: QDialog.DialogCode.Accepted)
    fillet_parent = SimpleNamespace(
        _editor=SimpleNamespace(text=lambda: ADVANCED_FACES),
        _last_part=None,
    )
    assert ask_fillet_edit(
        fillet_parent,
        FilletEdit(name='FaceBlend', radius=3.0, selector=('Box.top',)),
        unit='mm',
    ) is None
    chamfer_parent = SimpleNamespace(
        _editor=SimpleNamespace(text=lambda: ADVANCED_VERTEX),
        _last_part=None,
    )
    assert ask_chamfer_edit(
        chamfer_parent,
        ChamferEdit(name='Corner', distance=3.0, selector=('Box.top.vertex_0',)),
        unit='mm',
    ) is None


def test_ordinary_edit_is_unchanged_without_an_advanced_call(
        qtbot, monkeypatch):
    def fake_exec(self):
        self._radius.setText('4')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(FilletDialog, 'exec', fake_exec)
    parent = SimpleNamespace(
        _editor=SimpleNamespace(text=lambda: BOX),
        _last_part=None,
    )
    got = ask_fillet_edit(
        parent,
        FilletEdit(name='TopRound', radius=2.0, selector=('Box.top',)),
        unit='mm',
    )
    assert got.name == 'TopRound'
    assert got.radius == pytest.approx(4.0)


@pytest.mark.parametrize('mode', ['full_round', 'faces', 'vertex'])
@pytest.mark.parametrize(
    'source,rib,unit,magnitude,wrong_unit',
    [
        (BOX, RIB, 'mm', 3.0, 'inch'),
        (INCH, INCH_RIB, 'inch', 0.125, 'mm'),
        (U_INCH, U_INCH_RIB, 'u.inch', 0.125, 'mm'),
        (INCH_RADIAN_MM, INCH_RADIAN_MM_RIB, 'mm', 3.0, 'inch'),
        (U_METER, U_METER_RIB, 'u.meter', 0.003, 'mm'),
    ],
    ids=['mm', 'bare-inch', 'u.inch', 'inch-radian-mm', 'u.meter'],
)
def test_display_unit_equals_emitted_unit(
        qtbot, mode, source, rib, unit, magnitude, wrong_unit):
    """Labels and emit share document_length_unit, even if the host lies."""
    text = rib if mode == 'full_round' else source
    host = RecordingHost(text)
    if mode == 'vertex':
        dialog = open_chamfer_place(
            host, 'Box.top', unit=wrong_unit,
            on_commit=host._commit_rounding_placement)
    else:
        seed = 'Rib.top' if mode == 'full_round' else 'Box.top'
        dialog = open_fillet_place(
            host, seed, unit=wrong_unit,
            on_commit=host._commit_rounding_placement)
    qtbot.addWidget(dialog)
    try:
        assert dialog._unit == unit
        assert document_length_unit(text) == unit
        if mode == 'full_round':
            dialog._type.setCurrentText('Full Round')
            assert f'({unit})' in dialog._preview.text()
            dialog._side1.setText('Rib.side_0')
            dialog._center.setText('Rib.top')
            dialog._side2.setText('Rib.side_2')
            dialog.accept()
            assert host._editor.replace_calls == 1
            call = host._editor.text().split('fillet_full_round', 1)[1]
            assert f' * {unit}' not in call
            assert '* u.m)' not in call
        elif mode == 'faces':
            dialog._type.setCurrentText('Face Fillet')
            assert dialog._radius_label.text() == f'Radius ({unit})'
            dialog._set1.setText('Box.top')
            dialog._set2.setText('Box.side_0')
            dialog._radius.setText(f'{magnitude:g}')
            dialog.accept()
            written = f'{repr(float(magnitude))} * {unit}'
            assert written in host._editor.text()
            assert dialog._unit == unit
            assert '* u.m)' not in host._editor.text()
        else:
            dialog._type.setCurrentText('Vertex Chamfer')
            assert dialog._d1_label.text() == f'Distance 1 ({unit})'
            dialog._vertex.setText('Box.top.vertex_0')
            dialog._d1.setText(f'{magnitude:g}')
            dialog._d2.setText(f'{magnitude:g}')
            dialog._d3.setText(f'{magnitude:g}')
            dialog.accept()
            written = f'{repr(float(magnitude))} * {unit}'
            assert host._editor.text().count(written) == 3
            assert dialog._unit == unit
            assert '* u.m)' not in host._editor.text()
    finally:
        _close(dialog)


def test_keyboard_tab_shift_tab_and_esc(qtbot):
    dialog = open_fillet_place(None, 'Box.top', unit='mm')
    qtbot.addWidget(dialog)
    try:
        dialog._type.setCurrentText('Full Round')
        dialog._type.setFocus()
        QApplication.instance().processEvents()
        QTest.keyClick(dialog, Qt.Key.Key_Tab)
        QApplication.instance().processEvents()
        focused = QApplication.focusWidget()
        assert focused in (dialog._side1, dialog._center, dialog._side2,
                           dialog._type)
        QTest.keyClick(dialog, Qt.Key.Key_Backtab)
        QApplication.instance().processEvents()
        _shot(dialog, 'keyboard_focus')
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
        assert dialog.result() == QDialog.DialogCode.Rejected
    finally:
        _close(dialog)


def test_offscreen_screenshots_and_contrast(qtbot):
    assert contrast_ratio(PALETTE_A.panel_text, PALETTE_A.panels) >= 4.5
    fillet = open_fillet_place(None, 'Rib.top', unit='mm')
    qtbot.addWidget(fillet)
    try:
        fillet.resize(420, 520)
        fillet.show()
        _shot(fillet, 'edge_fillet')
        fillet._type.setCurrentText('Full Round')
        fillet._side1.setText('Rib.side_0')
        fillet._center.setText('Rib.top')
        fillet._side2.setText('Rib.side_2')
        _shot(fillet, 'full_round')
        fillet._type.setCurrentText('Face Fillet')
        fillet._set1.setText('Box.top')
        fillet._set2.setText('Box.side_0')
        fillet._radius.setText('3')
        _shot(fillet, 'face_fillet')
        fillet._set2.clear()
        fillet.accept()
        _shot(fillet, 'validation')
        fillet.resize(260, 640)
        _shot(fillet, 'narrow')
    finally:
        _close(fillet)
    chamfer = open_chamfer_place(None, 'Box.top', unit='mm')
    qtbot.addWidget(chamfer)
    try:
        chamfer.resize(420, 560)
        chamfer._type.setCurrentText('Vertex Chamfer')
        chamfer._vertex.setText('Box.top.vertex_0')
        chamfer._d1.setText('3')
        chamfer._d2.setText('4')
        chamfer._d3.setText('5')
        _shot(chamfer, 'vertex_chamfer')
    finally:
        _close(chamfer)


@pytest.mark.occ
def test_emitted_full_round_cylinder_is_half_the_rib():
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from kenforma.export.step import FeatureEvaluator

    host = RecordingHost(RIB)
    host._commit_rounding_placement(RoundingPlacement(
        kind='fillet', edge='Rib.top', variant='full_round',
        side1='Rib.side_0', center='Rib.top', side2='Rib.side_2',
        name='RibRound'))
    part = _run(host._editor.text())
    shape, _ = FeatureEvaluator(part).evaluate()
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Cylinder
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    radii = []
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        surf = BRepAdaptor_Surface(face, True)
        if surf.GetType() == GeomAbs_Cylinder:
            radii.append(float(surf.Cylinder().Radius()))
        walk.Next()
    assert radii
    assert min(abs(radius - 2.0) for radius in radii) == pytest.approx(
        0.0, abs=1e-4)


@pytest.mark.occ
def test_emitted_face_fillet_drops_volume():
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from kenforma.export.step import FeatureEvaluator
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    def volume(part):
        shape, _ = FeatureEvaluator(part).evaluate()
        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)
        return props.Mass()

    plain = _run(BOX)
    host = RecordingHost(BOX)
    host._commit_rounding_placement(RoundingPlacement(
        kind='fillet', edge='Box.top', magnitude=3.0, variant='faces',
        set1=('Box.top',), set2=('Box.side_0',), name='FaceBlend'))
    rounded = _run(host._editor.text())
    removed = volume(plain) - volume(rounded)
    expected = 40.0 * (1.0 - math.pi / 4.0) * 3.0 ** 2
    assert removed == pytest.approx(expected, rel=0.05)


@pytest.mark.occ
def test_emitted_vertex_chamfer_cuts_the_tetrahedron():
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from kenforma.export.step import FeatureEvaluator
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    host = RecordingHost(BOX)
    host._commit_rounding_placement(RoundingPlacement(
        kind='chamfer', edge='Box.top.vertex_0', magnitude=3.0,
        variant='vertex', vertex='Box.top.vertex_0',
        distance2=4.0, distance3=5.0, name='Corner'))
    part = _run(host._editor.text())
    shape, _ = FeatureEvaluator(part).evaluate()
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    expected = 40.0 ** 3 - (3.0 * 4.0 * 5.0 / 6.0)
    assert props.Mass() == pytest.approx(expected, rel=1e-4, abs=1e-3)
