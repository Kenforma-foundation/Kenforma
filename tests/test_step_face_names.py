"""
tests/test_step_face_names.py
=============================
#2799: STEP export keeps every bound face name.

CAF ``AddSubShape`` returns the same label for the same
``TopoDS_Face``. Before this slice, ``_set_tdf_name`` overwrote the
first name — so a standards-helper hole lost ``.bore`` and kept only
``.wall``. The writer now joins unique names with
``FACE_NAME_SEPARATOR`` after a lexicographic sort and refuses a
feature name that contains that separator.

What is pinned, and why each one is a way this could go wrong
without anything failing:

- **The countersink repro.** A 60 mm disc, 10 mm thick, M8
  countersink through the top. The ``ADVANCED_FACE`` name is exactly
  ``CSink_M81.bore | CSink_M81.wall``. A ``STEPCAFControl_Reader``
  round trip splits that string back to the same two names.
- **Two names on one face.** A second identifier bound to the same
  OCC face must reach the file as ``Box.top | Box.top_twin``.
- **A name that cannot be written refuses.** A null CAF label is a
  one-sentence ``ExportError``, not a silent skip. A feature name
  containing ``' | '`` is an ``ExportError`` that names the feature
  and the ``'|'`` character. The lower-level helper still raises;
  ``export()`` / ``export_step`` return ``success=False`` carrying
  that message so the desktop Export menu does not abort.
- **Dedupe, then lexicographic sort.** First-seen order is not the
  contract; ``join_face_names`` sorts after unique.
- **Single-name faces stay byte-identical.** One name is written
  without the separator.

The join/split helpers and the refuse path are pure Python. The
export assertions need pythonocc-core and skip where it is not
installed.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.export.step import (
    FACE_NAME_ATTRIBUTE,
    FACE_NAME_SEPARATOR,
    ExportError,
    StepExporter,
    _attach_named_face_labels,
    _set_tdf_comment,
    _tdf_comment_of,
    _tdf_entry,
    _tdf_name_of,
    export_step,
    join_face_names,
    split_face_names,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm


REPO_ROOT = Path(__file__).resolve().parent.parent
from kenforma.geometry.format_spec import step_export_source
FORMAT_SPEC = REPO_ROOT / 'docs' / 'format-spec-v0.1.md'
D1_DOC = REPO_ROOT / 'docs' / 'phase-d1-named-faces-design.md'

CSINK_SHARED = 'CSink_M81.bore | CSink_M81.wall'
BOX_SHARED = 'Box.top | Box.top_twin'


def _box_part(name='face_name_box'):
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name=name, material=Material.aluminum())

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                     (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
        return sk

    part.extrude(sk_, depth=1.0 * inch, name='Box')
    return part


def _separator_named_part(name='sep'):
    """A box whose feature name contains ``' | '`` — refused at STEP export."""
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name=name, material=Material.aluminum())

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                     (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
        return sk

    part.extrude(sk_, depth=1.0 * inch, name='Hole | A')
    return part


def _disc_part(name='csink_disc'):
    """60 mm diameter, 10 mm thick — the #2799 countersink repro body."""
    part = Part(name=name, units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        sk.circle(sk.point(0 * mm, 0 * mm), 30 * mm, name='rim')
        return sk

    part.extrude(disc, depth=10.0 * mm, name='Disc')
    return part


def _unfold_step_quotes(path: Path) -> str:
    """ISO-10303-21 may fold a long quoted string across a newline."""
    return re.sub(r"'\s*\n\s*", "'", path.read_text(errors='replace', encoding='utf-8'))


def _advanced_face_names(path: Path) -> list[str]:
    """Quoted names on ``ADVANCED_FACE`` entities, unfolded."""
    return re.findall(r"ADVANCED_FACE\('([^']*)'", _unfold_step_quotes(path))


def _enable_read_subshape_names() -> None:
    from OCC.Core.Interface import Interface_Static

    # OCC registers the read.stepcaf.* statics only once a STEP reader
    # exists: before that, SetIVal/SetCVal silently return False and the
    # subshape names are not read. Callers construct the reader first.
    ok = False
    if hasattr(Interface_Static, 'SetIVal'):
        try:
            ok = Interface_Static.SetIVal('read.stepcaf.subshapes.name', 1)
        except Exception:                          # noqa: BLE001
            pass
    if not ok:
        ok = Interface_Static.SetCVal('read.stepcaf.subshapes.name', 'On')
    assert ok, (
        "setting 'read.stepcaf.subshapes.name' returned False: OCC "
        'registers read.stepcaf.* only once a reader exists'
    )


def _caf_face_name_lists(path: Path) -> list[list[str]]:
    """``split_face_names`` of every CAF face-label name after a read.

    Uses ``STEPCAFControl_Reader`` with name mode and
    ``read.stepcaf.subshapes.name``. The writer helpers
    ``_tdf_name_of`` / ``_tdf_comment_of`` are the read-back.
    pythonocc 7.9's ``TDataStd_Name`` has no ``Get``; ``_tdf_name_of``
    reads ``Dump()``.
    """
    from OCC.Core.STEPCAFControl import STEPCAFControl_Reader
    from OCC.Core.TDF import TDF_ChildIterator, TDF_LabelSequence
    from OCC.Core.TDocStd import TDocStd_Document
    from OCC.Core.XCAFApp import XCAFApp_Application
    from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool

    reader = STEPCAFControl_Reader()
    _enable_read_subshape_names()
    app = XCAFApp_Application.GetApplication()
    doc = TDocStd_Document('MDTV-XCAF')
    app.NewDocument('MDTV-XCAF', doc)
    if hasattr(reader, 'SetNameMode'):
        reader.SetNameMode(True)
    status = reader.ReadFile(str(path))
    if status is False or (isinstance(status, int) and int(status) == 0):
        pytest.skip('STEPCAFControl_Reader refused the file')
    transferred = reader.Transfer(doc)
    if transferred is False:
        pytest.skip('STEPCAFControl_Reader.Transfer refused')
    labels = []
    shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    free = TDF_LabelSequence()
    shape_tool.GetFreeShapes(free)
    for i in range(1, free.Length() + 1):
        labels.append(free.Value(i))
        subs = TDF_LabelSequence()
        shape_tool.GetSubShapes(free.Value(i), subs)
        for j in range(1, subs.Length() + 1):
            labels.append(subs.Value(j))
    if not labels:
        it = TDF_ChildIterator(doc.Main(), True)
        while it.More():
            labels.append(it.Value())
            it.Next()
    names: list[list[str]] = []
    for label in labels:
        text = _tdf_name_of(label)
        comment = _tdf_comment_of(label)
        if FACE_NAME_SEPARATOR in text or (text and '.' in text):
            names.append(split_face_names(text))
        elif FACE_NAME_ATTRIBUTE in comment:
            names.append([
                piece.split('=', 1)[-1]
                for piece in split_face_names(comment)
                if '=' in piece
            ])
    return names


class TestTheMultiNameSchemeWithoutOcc:
    def test_separator_is_documented_on_the_writer_and_the_specs(self):
        assert FACE_NAME_SEPARATOR == ' | '
        source = step_export_source()
        assert "FACE_NAME_SEPARATOR = ' | '" in source
        assert '_append_tdf_name' in source
        assert 'Cannot write face name' in source
        assert 'CAF kept only' not in source
        assert "f'id:{id(label)}'" not in source
        assert 'id:{id(label)}' not in source
        assert 'except ExportError as e:' in source
        assert 'except (PMIUnavailable, PMIUnbound):' in source
        spec = FORMAT_SPEC.read_text(encoding='utf-8')
        d1 = D1_DOC.read_text(encoding='utf-8')
        for doc in (spec, d1):
            assert "FACE_NAME_SEPARATOR" in doc
            assert "' | '" in doc
            assert 'byte-identical' in doc
            assert 'split_face_names' in doc
            assert 'lexicographic' in doc
        assert "A feature name containing `' | '` is refused at STEP export." in d1

    def test_join_dedupes_then_sorts_lexicographically(self):
        assert split_face_names('A | B') == ['A', 'B']
        assert join_face_names(['H1.wall', 'H1.bore', 'H1.wall']) == (
            'H1.bore' + FACE_NAME_SEPARATOR + 'H1.wall')
        assert join_face_names(['Z', 'A', 'Z']) == 'A | Z'
        assert join_face_names(['Box.top_twin', 'Box.top']) == BOX_SHARED
        assert join_face_names(['CSink_M81.wall', 'CSink_M81.bore']) == (
            CSINK_SHARED)

    def test_single_name_join_is_byte_identical(self):
        assert join_face_names(['Box.top']) == 'Box.top'
        assert FACE_NAME_SEPARATOR not in join_face_names(['Box.top'])

    def test_a_null_label_refuses_instead_of_dropping(self, monkeypatch):
        import kenforma.export.step as step_mod

        monkeypatch.setattr(step_mod, '_add_subshape_label',
                            lambda *args, **kwargs: None)

        class _Part:
            _face_registry = None

        with pytest.raises(ExportError, match='Cannot write face name'):
            _attach_named_face_labels(
                None, None, None, _Part(),
                bindings={'Pin.bore': ('face',)},
            )

    def test_feature_name_with_separator_refuses(self):
        class _Part:
            _face_registry = None

        with pytest.raises(ExportError, match=r"feature 'Hole \| A' contains '\|'"):
            _attach_named_face_labels(
                None, None, None, _Part(),
                bindings={'Hole | A.top': ('face',)},
            )

    def test_tdf_entry_without_entry_or_tag_refuses(self):
        class _Label:
            pass

        with pytest.raises(ExportError, match='no entry and no Tag'):
            _tdf_entry(_Label())

    def test_set_tdf_comment_refuses_when_write_fails(self):
        with pytest.raises(ExportError, match='face name comment'):
            _set_tdf_comment(object(), f'{FACE_NAME_ATTRIBUTE}=Box.top')


class TestEveryBoundNameReachesTheStepFile:
    pytestmark = pytest.mark.occ

    def test_countersink_repro_keeps_bore_and_wall(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        part = _disc_part()
        part.hole(
            plane=part.offset_plane(part.XY_plane, offset=10.0 * mm),
            center=(0 * mm, 0 * mm),
            kind='countersink', size='M8', through=True,
        )
        ids = [face.identifier for face in part.named_faces()]
        assert 'CSink_M81.bore' in ids
        assert 'CSink_M81.wall' in ids
        path = tmp_path / 'csink.step'
        result = export_step(part, path)
        assert result.success, result.errors
        text = path.read_text(errors='replace', encoding='utf-8')
        assert 'Swig Object' not in text
        names = _advanced_face_names(path)
        assert CSINK_SHARED in names, names
        caf = _caf_face_name_lists(path)
        assert ['CSink_M81.bore', 'CSink_M81.wall'] in caf, caf

    def test_two_names_on_one_face_both_reach_step(self, tmp_path, monkeypatch):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        import kenforma.export.step as step_mod

        part = _box_part()
        real_bind = step_mod._bind_active_faces

        def bind_with_twin(shape, bound_part):
            bindings = dict(real_bind(shape, bound_part))
            bindings['Box.top_twin'] = bindings['Box.top']
            return bindings

        monkeypatch.setattr(step_mod, '_bind_active_faces', bind_with_twin)
        path = tmp_path / 'twin.step'
        result = export_step(part, path)
        assert result.success, result.errors
        text = path.read_text(errors='replace', encoding='utf-8')
        assert 'Swig Object' not in text
        names = _advanced_face_names(path)
        assert BOX_SHARED in names, names
        caf = _caf_face_name_lists(path)
        assert ['Box.top', 'Box.top_twin'] in caf, caf

    def test_feature_name_with_separator_raises_at_export_step(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        part = _separator_named_part()
        result = StepExporter().export(part, tmp_path / 'sep.step')
        assert result.success is False
        joined = '\n'.join(result.errors)
        assert "feature 'Hole | A'" in joined
        assert "'|'" in joined

    def test_ui_facing_export_step_does_not_raise_on_separator(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        part = _separator_named_part()
        # ui/mainwindow.py _export_step calls export_step and has no
        # ExportError arm. A raise here would abort the Qt slot.
        result = export_step(part, tmp_path / 'sep_ui.step')
        assert result.success is False
        joined = '\n'.join(result.errors)
        assert "feature 'Hole | A'" in joined
        assert "'|'" in joined
