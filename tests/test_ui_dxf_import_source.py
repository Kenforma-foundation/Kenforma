"""DXF import writes ``sk.*`` calls through ``replace_spans``. No Qt."""
from __future__ import annotations

import math

import ezdxf
import pytest

from kenforma.runner import KenformaRunner
from kenforma.sketch import SketchArc, SketchLine
from kenforma.sketch._entities_curve import SketchEllipse
from kenforma.sketch.dxf_import import DxfImportError
from kenforma.ui.dxf_import_source import (
    DXF_IMPORT_ENTITY_LIMIT, IMPORT_LABEL, NEED_A_FACE, NEEDS_SKETCH,
    POS_CENTRE, POS_ORIGIN, POS_PICK, TARGET_NEW_FACE, TARGET_NEW_XY,
    apply_dxf_import, dxf_file_info, dxf_import_edits,
    dxf_populated_layers, limit_sentence, malformed_file_sentence,
    missing_file_sentence, sketch_func_names, sketch_used_by_feature,
    sole_sketch_func, used_by_feature_sentence,
)
from kenforma.ui.picking import Refusal

PART = (
    "from kenforma.units import mm, degree\n"
    "from kenforma.part import Part\n\n"
    "part = Part(name='plate')\n\n"
    "@part.sketch(part.XY_plane)\n"
    "def profile(sk):\n"
    "    return sk\n"
)
COMMENTED = PART.replace('    return sk', '    # keep this\n    return sk')


class Buffer:
    def __init__(self, text: str):
        self._text = text
        self.undo = []
        self.set_text_calls = self.replace_calls = 0

    def text(self) -> str:
        return self._text

    def setText(self, text: str) -> None:
        self.set_text_calls += 1
        self._text = text

    def replace_spans(self, edits, *, label, source_undo=None):
        self.replace_calls += 1
        before = self._text
        changing = [
            e for e in edits if before[e[0]:e[1]] == e[2] and e[2] != e[3]]
        if len(changing) != len(edits):
            if any(before[e[0]:e[1]] != e[2] for e in edits):
                return 'The code at that span changed. Nothing was written.'
            return None
        text = before
        for start, end, _e, repl in sorted(
                changing, key=lambda item: item[0], reverse=True):
            text = text[:start] + repl + text[end:]
        self._text = text
        self.undo.append((label, before, text))
        return None

    def undo_once(self) -> None:
        _label, before, after = self.undo.pop()
        assert self._text == after
        self._text = before


def _save(doc, tmp_path, name='in.dxf'):
    path = tmp_path / name
    doc.saveas(path)
    return path


def _doc(insunits=4):
    doc = ezdxf.new('R2010')
    doc.header['$INSUNITS'] = insunits
    return doc


def _two_layer(tmp_path):
    doc = _doc()
    doc.layers.add('OUTLINE')
    doc.layers.add('CUT')
    doc.modelspace().add_line((0, 0), (10, 0), dxfattribs={'layer': 'OUTLINE'})
    doc.modelspace().add_line((0, 0), (0, 5), dxfattribs={'layer': 'CUT'})
    return _save(doc, tmp_path)


def _lines(sketch):
    return [e for e in sketch.entities if isinstance(e, SketchLine)]


def _idle_sketch(source, name='profile'):
    result = KenformaRunner(build_idle_sketches=True).run_source(source)
    assert result.success, result.errors
    for (func, _plane), sketch in result.idle_sketches.items():
        if func == name:
            return sketch
    raise AssertionError(f'no idle sketch {name!r}')


def _ok(got):
    assert not isinstance(got, Refusal), got
    return got


def test_two_layer_round_trip_within_1e_6_mm(tmp_path):
    got = _ok(dxf_import_edits(
        PART, 'profile', _two_layer(tmp_path), units='mm', layer=None))
    segs = []
    for line in _lines(_idle_sketch(got.text)):
        a = (round(line.start.x / 1e-3, 6), round(line.start.y / 1e-3, 6))
        b = (round(line.end.x / 1e-3, 6), round(line.end.y / 1e-3, 6))
        segs.append(tuple(sorted((a, b))))
    assert sorted(segs) == [
        ((0.0, 0.0), (0.0, 5.0)), ((0.0, 0.0), (10.0, 0.0))]


def test_one_undo_restores_the_buffer_byte_for_byte(tmp_path):
    buf = Buffer(PART)
    got = apply_dxf_import(
        buf, PART, 'profile', _two_layer(tmp_path), units='mm', layer=None)
    _ok(got)
    assert buf.replace_calls == 1 and buf.set_text_calls == 0
    assert buf.text() != PART
    buf.undo_once()
    assert buf.text() == PART


def test_comment_above_return_stays_above_the_calls(tmp_path):
    got = _ok(dxf_import_edits(
        COMMENTED, 'profile', _two_layer(tmp_path), units='mm', layer=None))
    body = got.text[got.text.index('def profile(sk):'):]
    lines = [ln for ln in body.splitlines() if ln.strip()]
    assert lines[0] == 'def profile(sk):'
    assert lines[1].lstrip() == '# keep this'
    assert lines[-1].lstrip() == 'return sk'
    calls = lines[2:-1]
    assert calls and all(
        ln.startswith('    ') and not ln.startswith('        ') for ln in calls)


def test_401_calls_refuse_without_writing(tmp_path, monkeypatch):
    doc = _doc()
    for i in range(401):
        doc.modelspace().add_line((i, 0), (i, 1))
    buf = Buffer(PART)
    monkeypatch.setattr(
        'kenforma.ui.dxf_import_source._emit_calls',
        lambda *_a, **_k: (_ for _ in ()).throw(
            AssertionError('_emit_calls must not run past the limit')))
    got = apply_dxf_import(
        buf, PART, 'profile', _save(doc, tmp_path, 'many.dxf'),
        units='mm', layer=None)
    assert isinstance(got, Refusal)
    assert str(got) == limit_sentence(401) == (
        'This DXF would add 401 sketch entities. The limit is 400.')
    assert buf.text() == PART and buf.replace_calls == 0 and buf.undo == []
    assert DXF_IMPORT_ENTITY_LIMIT == 400


def test_auto_off_calls_run_now_once_auto_on_does_not(tmp_path):
    path, runs = _two_layer(tmp_path), []
    _ok(apply_dxf_import(
        Buffer(PART), PART, 'profile', path, units='mm', layer=None,
        auto_on=False, run_now=lambda: runs.append('off')))
    _ok(apply_dxf_import(
        Buffer(PART), PART, 'profile', path, units='mm', layer=None,
        auto_on=True, run_now=lambda: runs.append('on')))
    assert runs == ['off']


def test_call_site_uses_replace_spans_never_settext():
    from pathlib import Path as P
    root = P(__file__).resolve().parents[1] / 'kenforma' / 'ui'
    src = (root / 'dxf_import_source.py').read_text(encoding='utf-8')
    assert 'replace_spans' in src
    assert 'setText' not in src.split('def apply_dxf_import')[1]
    block = (root / 'mainwindow.py').read_text(encoding='utf-8').split(
        'def _import_dxf(')[1].split('def _dxf_import_sketch_func')[0]
    assert 'dxf_import_edits' in block
    assert 'apply_replace_spans' in block
    assert '_feature_source_undo' in block
    # DXF is a B7 feature write (as_feature), not a sketch-stroke write.
    assert '_write_sketch_source_edit' not in block
    assert 'setText' not in block


def test_refusals_write_nothing(tmp_path):
    path = _two_layer(tmp_path)
    doc = ezdxf.new('R12')
    doc.modelspace().add_line((0, 0), (10, 0))
    buf = Buffer(PART)
    got = apply_dxf_import(
        buf, PART, 'profile', _save(doc, tmp_path, 'unitless.dxf'),
        units=None, layer=None)
    assert isinstance(got, Refusal) and got.error_code == 'units_required'
    assert buf.text() == PART and buf.replace_calls == 0
    empty = dxf_import_edits(PART, 'profile', path, units='mm', layer=())
    assert isinstance(empty, Refusal) and empty.error_code == 'empty'
    assert str(empty) == 'DXF import produced no sketch geometry.'
    missing = dxf_import_edits(
        PART, 'profile', path, units='mm', layer=['missing'])
    assert str(missing) == "DXF layer 'missing' is not in the file."
    none = dxf_import_edits(
        PART.replace('def profile', 'def other'), '', None,
        units='mm', layer=None)
    assert str(none) == NEEDS_SKETCH == 'Import DXF needs a sketch.'
    assert IMPORT_LABEL == 'Import DXF'


def test_layer_filter_imports_only_those_layers(tmp_path):
    got = _ok(dxf_import_edits(
        PART, 'profile', _two_layer(tmp_path), units='mm', layer=['cut']))
    line = _lines(_idle_sketch(got.text))[0]
    ys = sorted((line.start.y / 1e-3, line.end.y / 1e-3))
    assert ys[0] == 0.0 and abs(ys[1] - 5.0) < 1e-6


def test_blank_part_import_binds_mm_and_degree(tmp_path):
    from kenforma.ui.new_document import blank_part_source
    from kenforma.ui.sketch_emit import open_sketch
    from kenforma.ui.sketch_on_plane import place_on_standard
    opened = open_sketch(blank_part_source(), place_on_standard('xy'))
    _ok(opened)
    src, name = opened.text, sole_sketch_func(opened.text)
    doc = _doc()
    doc.modelspace().add_line((0, 0), (10, 0))
    doc.modelspace().add_arc((0, 0), 5, 0, 90)
    doc.modelspace().add_ellipse((20, 0), major_axis=(4, 0), ratio=0.5)
    buf = Buffer(src)
    got = apply_dxf_import(
        buf, src, name, _save(doc, tmp_path, 'geom.dxf'),
        units='mm', layer=None)
    _ok(got)
    assert 'mm' in got.text and 'degree' in got.text
    assert (
        'from kenforma.units import mm' in got.text
        or 'from kenforma.units import UnitSystem, mm' in got.text
    )
    assert KenformaRunner().run_source(got.text).errors == []
    buf.undo_once()
    assert buf.text() == src


def test_radian_source_ellipse_angle_stays_30_deg(tmp_path):
    src = PART.replace('mm, degree', 'mm, radian')
    doc = _doc()
    ang = math.radians(30)
    doc.modelspace().add_ellipse(
        (0, 0), major_axis=(10 * math.cos(ang), 10 * math.sin(ang)), ratio=0.5)
    got = _ok(dxf_import_edits(
        src, 'profile', _save(doc, tmp_path, 'ell.dxf'),
        units='mm', layer=None))
    assert ' * degree)' in got.text
    ell = [e for e in _idle_sketch(got.text).entities
           if isinstance(e, SketchEllipse)][0]
    assert math.degrees(ell.angle_rad) == pytest.approx(30.0, abs=1e-6)


def _rect_source(*, extra='', bind_lines=False) -> str:
    lines = (
        "    L0 = sk.line(A, B)\n"
        "    L1 = sk.line(B, C)\n"
        "    L2 = sk.line(C, D)\n"
        "    L3 = sk.line(D, A)\n"
        if bind_lines else
        "    sk.line(A, B)\n"
        "    sk.line(B, C)\n"
        "    sk.line(C, D)\n"
        "    sk.line(D, A)\n"
    )
    return (
        "from kenforma.units import mm, degree\n"
        "from kenforma.part import Part\n\n"
        "part = Part(name='plate')\n\n"
        "@part.sketch(part.XY_plane)\n"
        "def profile(sk):\n"
        "    A = sk.point(0.0 * mm, 0.0 * mm)\n"
        "    B = sk.point(40.0 * mm, 0.0 * mm)\n"
        "    C = sk.point(40.0 * mm, 20.0 * mm)\n"
        "    D = sk.point(0.0 * mm, 20.0 * mm)\n"
        + lines
        + extra
        + "    return sk\n"
    )


def _import_line_and_circle(tmp_path, src, name='more.dxf'):
    doc = _doc()
    doc.modelspace().add_line((50, 0), (60, 0))
    doc.modelspace().add_circle((55, 10), 3)
    return _ok(dxf_import_edits(
        src, 'profile', _save(doc, tmp_path, name),
        units='mm', layer=None))


def _import_line(tmp_path, src, name='one.dxf'):
    doc = _doc()
    doc.modelspace().add_line((50, 0), (60, 0))
    return _ok(dxf_import_edits(
        src, 'profile', _save(doc, tmp_path, name),
        units='mm', layer=None))


def _runs(text):
    result = KenformaRunner().run_source(text)
    assert result.success, result.errors
    assert result.errors == []
    from kenforma.units import execute_kenforma_source
    execute_kenforma_source(text)['profile']()
    return result


def test_import_into_occupied_sketch_skips_kernel_auto_names(tmp_path):
    src = (
        "from kenforma.units import mm, degree\n"
        "from kenforma.part import Part\n\n"
        "part = Part(name='plate')\n\n"
        "@part.sketch(part.XY_plane)\n"
        "def profile(sk):\n"
        "    A = sk.point(0.0 * mm, 0.0 * mm, name='A')\n"
        "    B = sk.point(10.0 * mm, 0.0 * mm, name='B')\n"
        "    D = sk.point(10.0 * mm, 10.0 * mm, name='D')\n"
        "    sk.line(A, B)\n"
        "    sk.line(B, D)\n"
        "    sk.circle(A, 2.0 * mm)\n"
        "    return sk\n"
    )
    got = _import_line_and_circle(tmp_path, src)
    inserted = got.text.split('sk.circle(A, 2.0 * mm)')[1].split('return sk')[0]
    assert 'name=' not in inserted
    _runs(got.text)


def test_import_into_rect_and_two_circles_runs(tmp_path):
    src = _rect_source(extra=(
        "    sk.circle(A, 3.0 * mm)\n"
        "    sk.circle(C, 3.0 * mm)\n"
    ))
    got = _import_line_and_circle(tmp_path, src, 'rect2c.dxf')
    _runs(got.text)


def test_import_after_fillet_runs(tmp_path):
    src = _rect_source(
        extra="    sk.fillet(L0, L1, 2 * mm)\n",
        bind_lines=True,
    )
    got = _import_line(tmp_path, src, 'after_fillet.dxf')
    _runs(got.text)


def test_import_after_chamfer_runs(tmp_path):
    src = _rect_source(
        extra="    sk.chamfer(L0, L1, 2 * mm)\n",
        bind_lines=True,
    )
    got = _import_line(tmp_path, src, 'after_chamfer.dxf')
    _runs(got.text)


def test_bare_line_after_import_runs(tmp_path):
    src = (
        "from kenforma.units import mm, degree\n"
        "from kenforma.part import Part\n\n"
        "part = Part(name='plate')\n\n"
        "@part.sketch(part.XY_plane)\n"
        "def profile(sk):\n"
        "    A = sk.point(0.0 * mm, 0.0 * mm)\n"
        "    B = sk.point(10.0 * mm, 0.0 * mm)\n"
        "    C = sk.point(10.0 * mm, 10.0 * mm)\n"
        "    sk.line(A, B)\n"
        "    sk.line(B, C)\n"
        "    return sk\n"
    )
    got = _import_line(tmp_path, src, 'then_line.dxf')
    text = got.text.replace(
        '    return sk\n',
        '    sk.line(sk.point(70.0 * mm, 0.0 * mm), '
        'sk.point(80.0 * mm, 0.0 * mm))\n'
        '    return sk\n',
        1,
    )
    _runs(text)


def test_units_source_parenthesized_import_and_trailing_comment(tmp_path):
    doc = _doc()
    doc.modelspace().add_ellipse((0, 0), major_axis=(10, 0), ratio=0.5)
    path = _save(doc, tmp_path, 'ell.dxf')
    body = (
        "from kenforma.part import Part\n\n"
        "part = Part(name='plate')\n\n"
        "@part.sketch(part.XY_plane)\n"
        "def profile(sk):\n"
        "    return sk\n"
    )
    paren = (
        "from kenforma.units import (\n"
        "    mm,\n"
        "    radian,\n"
        ")\n"
        + body
    )
    one_line = "from kenforma.units import (mm, radian)\n" + body
    comment = "from kenforma.units import mm, radian  # display\n" + body
    mm_comment = "from kenforma.units import mm  # display\n" + body
    mm_paren = "from kenforma.units import (mm)\n" + body
    arc = _doc()
    arc.modelspace().add_arc((0, 0), 5, 0, 90)
    arc_path = _save(arc, tmp_path, 'arc.dxf')

    def _pin(src, dxf, first_line):
        got = _ok(dxf_import_edits(src, 'profile', dxf, units='mm', layer=None))
        compile(got.text, '<dxf-import>', 'exec')
        assert got.text.splitlines()[0] == first_line
        assert 'from kenforma.units import degree' in got.text
        assert 'import (, degree' not in got.text
        assert '# display, degree' not in got.text
        assert '(mm, radian), degree' not in got.text
        assert '(mm), degree' not in got.text
        assert KenformaRunner().run_source(got.text).errors == []
        return got

    _pin(paren, path, 'from kenforma.units import (')
    _pin(one_line, path, 'from kenforma.units import (mm, radian)')
    _pin(comment, path, 'from kenforma.units import mm, radian  # display')
    _pin(mm_comment, arc_path, 'from kenforma.units import mm  # display')
    _pin(mm_paren, arc_path, 'from kenforma.units import (mm)')


def test_layer_filter_missing_file_is_mapped(tmp_path):
    gone = tmp_path / 'gone.dxf'
    got = dxf_import_edits(PART, 'profile', gone, units='mm', layer=['cut'])
    assert isinstance(got, Refusal)
    assert got.error_code == 'unreadable'
    assert str(got) == f'DXF file {gone} could not be read.'
    doc = _doc()
    doc.modelspace().add_line((0, 0), (1, 0))
    bad = _save(doc, tmp_path, 'bad.dxf')
    data = bad.read_bytes()
    bad.write_bytes(data[: max(80, len(data) // 3)])
    with pytest.raises(DxfImportError) as excinfo:
        dxf_file_info(bad)
    assert str(excinfo.value) == f'DXF file {bad} is malformed.'
    malformed = dxf_import_edits(
        PART, 'profile', bad, units='mm', layer=None)
    assert isinstance(malformed, Refusal)
    assert malformed.error_code == 'malformed'
    assert str(malformed) == f'DXF file {bad} is malformed.'
    assert malformed_file_sentence(bad) == 'DXF file bad.dxf is malformed.'
    assert missing_file_sentence(gone) == 'DXF file gone.dxf could not be found.'


def test_inch_bulged_square_is_closed_and_scaled(tmp_path):
    from kenforma.export.sketch_loops import closed_profile_loops
    line_doc = _doc(1)
    line_doc.modelspace().add_line((0, 0), (1, 0))
    line_path = _save(line_doc, tmp_path, 'inch_line.dxf')
    assert '25.4 * mm' in _ok(dxf_import_edits(
        PART, 'profile', line_path, units=None, layer=None)).text
    inch = PART.replace('mm, degree', 'inch, degree')
    assert '1.0 * inch' in _ok(dxf_import_edits(
        inch, 'profile', line_path, units=None, layer=None)).text
    doc = _doc(1)
    doc.modelspace().add_lwpolyline(
        [(0, 0, 1), (10, 0, 0), (10, 10, 0), (0, 10, 0)],
        format='xyb', close=True)
    got = _ok(dxf_import_edits(
        PART, 'profile', _save(doc, tmp_path, 'square.dxf'),
        units=None, layer=None))
    assert '127.0 * mm' in got.text
    sk = _idle_sketch(got.text)
    arcs = [e for e in sk.entities if isinstance(e, SketchArc)]
    assert len(arcs) == 1 and len(_lines(sk)) == 3
    arc = arcs[0]
    assert arc.center.x / 1e-3 == pytest.approx(5 * 25.4, abs=1e-6)
    assert arc.center.y / 1e-3 == pytest.approx(0.0, abs=1e-6)
    assert arc.radius / 1e-3 == pytest.approx(5 * 25.4, abs=1e-6)
    assert arc.sweep_angle == pytest.approx(math.pi, abs=1e-9)
    assert len(closed_profile_loops(sk, feature='Pad')) == 1


def test_centre_position_moves_the_bbox_to_the_origin(tmp_path):
    doc = _doc()
    doc.modelspace().add_line((200, 150), (210, 150))
    path = _save(doc, tmp_path, 'offset.dxf')
    origin = _ok(dxf_import_edits(
        PART, 'profile', path, units='mm', layer=None,
        position=POS_ORIGIN))
    assert '200.0 * mm' in origin.text
    centre = _ok(dxf_import_edits(
        PART, 'profile', path, units='mm', layer=None,
        position=POS_CENTRE))
    assert '200.0 * mm' not in centre.text
    segs = []
    for line in _lines(_idle_sketch(centre.text)):
        a = (round(line.start.x / 1e-3, 6), round(line.start.y / 1e-3, 6))
        b = (round(line.end.x / 1e-3, 6), round(line.end.y / 1e-3, 6))
        segs.append(tuple(sorted((a, b))))
    assert segs == [((-5.0, 0.0), (5.0, 0.0))]
    pick = _ok(dxf_import_edits(
        PART, 'profile', path, units='mm', layer=None,
        position=POS_PICK, pick=(-0.2, -0.15)))
    assert 'sk.origin' in pick.text


def test_populated_layers_and_used_by_sentence(tmp_path):
    from types import SimpleNamespace

    doc = _doc()
    doc.layers.add('OUTLINE')
    doc.layers.add('EMPTY')
    doc.modelspace().add_line((0, 0), (10, 0), dxfattribs={'layer': 'OUTLINE'})
    doc.modelspace().add_line((0, 0), (0, 5), dxfattribs={'layer': 'OUTLINE'})
    path = _save(doc, tmp_path, 'layers.dxf')
    rows = dxf_populated_layers(path)
    assert rows == [('OUTLINE', 2)]
    assert POS_ORIGIN == 'DXF origin'
    assert POS_CENTRE == 'Centre'
    assert POS_PICK == 'Pick point'
    assert TARGET_NEW_XY == 'New sketch on XY'
    assert TARGET_NEW_FACE == 'New sketch on face…'
    assert NEED_A_FACE == (
        'Select a face first — New sketch on face… needs one.')
    assert used_by_feature_sentence('plate_profile') == (
        "Sketch 'plate_profile' is used by a feature. "
        'Importing adds geometry to that profile.')
    assert sketch_func_names(PART) == ('profile',)
    extrude = SimpleNamespace(
        kind='extrude', params={'sketch': SimpleNamespace(__name__='profile')})
    sketch = SimpleNamespace(kind='sketch', params={'function': 'profile'})
    part = SimpleNamespace(features=(sketch, extrude))
    assert sketch_used_by_feature(part, 'profile') is True
    assert sketch_used_by_feature(part, 'other') is False
    named = SimpleNamespace(
        kind='sketch', name='plate_profile',
        params={'function': 'outline'})
    slab = SimpleNamespace(
        kind='extrude', name='Slab', params={'sketch': 'plate_profile'})
    loft = SimpleNamespace(
        kind='loft', name='Body',
        params={'sketches': ('outline', 'guide')})
    named_part = SimpleNamespace(features=(named, slab, loft))
    assert sketch_used_by_feature(named_part, 'outline') is True
    assert sketch_used_by_feature(named_part, 'plate_profile') is True


def test_centre_position_uses_circle_radius(tmp_path):
    """Line + R50 circle at x=100 mm. Origin x is 75 mm; cfa18cbf used the
    centre only and gave 50 mm (placed centre at 50 mm)."""
    doc = _doc()
    doc.modelspace().add_line((0, 0), (100, 0))
    doc.modelspace().add_circle((100, 0), 50)
    path = _save(doc, tmp_path, 'offset_circle.dxf')
    centre = _ok(dxf_import_edits(
        PART, 'profile', path, units='mm', layer=None,
        position=POS_CENTRE))
    sk = _idle_sketch(centre.text)
    from kenforma.sketch import SketchCircle
    circles = [e for e in sk.entities if isinstance(e, SketchCircle)]
    assert len(circles) == 1
    # Bbox [0, 150] mm → origin 75 mm → circle at 100 mm lands at 25 mm.
    assert circles[0].center.x / 1e-3 == pytest.approx(25.0, abs=1e-6)
    assert circles[0].center.y / 1e-3 == pytest.approx(0.0, abs=1e-6)


def test_pick_in_document_unit_is_metres():
    from kenforma.ui.dxf_import_source import pick_in_metres
    assert pick_in_metres(200, 150, 'mm') == (0.2, 0.15)
    assert pick_in_metres(1, 2, 'inch') == (0.0254, 0.0508)
