"""
tests/test_ui_l39_feature_edit_names_plain.py
=============================================
L39 #50: the feature-edit and face-operation forms show typed sketch,
feature, face, edge and guide names with ``<`` or ``&`` as typed. Feature
and sketch names are typed text (``Part.sketch(..., name='Sk<b>&1')``,
``extrude(..., name='Pad<A>&B')``), and face identifiers carry the
feature name (``Pad<A>&B.top``). A label left on AutoText reads ``<b>`` or
``<A>`` as a tag. Offscreen; literal pins only (no grab, no pixels).
"""

from __future__ import annotations

import importlib
import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt                                  # noqa: E402

require_qt()

from PyQt6.QtCore import Qt                                  # noqa: E402
from PyQt6.QtGui import QTextDocument                        # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.ui.product_library import (                    # noqa: E402
    SCHEMATIC_CAPTION, STALE_FACE, UVN_LEGEND,
)
from kenforma.ui.rounding_place import (                     # noqa: E402
    VARIANT_FULL_ROUND, VARIANT_VERTEX,
)

SKETCH = 'Sk<b>&1'
FEATURE = 'Pad<A>&B'
FACE = 'Pad<A>&B.top'
SIDE = 'Pad<A>&B.side_0'

# (module, dialog class, constructor kwargs, label attribute, shown text)
SITES = [
    ('delete_face_dialog', 'DeleteFaceDialog', {'face': FACE}, '_face', FACE),
    ('offset_face_dialog', 'OffsetFaceDialog', {'face': FACE}, '_face', FACE),
    ('thicken_dialog', 'ThickenDialog', {'face': FACE}, '_face', FACE),
    ('draft_dialog', 'DraftDialog', {'faces': (FACE, SIDE)}, '_faces',
     f'{FACE}, {SIDE}'),
    ('draft_dialog', 'DraftDialog', {'direction': SIDE}, '_direction', SIDE),
    ('draft_dialog', 'DraftDialog', {'neutral': FACE}, '_neutral', FACE),
    ('pattern_dialog', 'PatternLinearDialog', {'feature': FEATURE},
     '_feature', FEATURE),
    ('pattern_dialog', 'PatternLinearDialog', {'direction': SIDE},
     '_direction', SIDE),
    ('pattern_dialog', 'PatternCircularDialog', {'feature': FEATURE},
     '_feature', FEATURE),
    ('pattern_dialog', 'PatternCircularDialog', {'axis': SIDE}, '_axis', SIDE),
    ('pattern_dialog', 'PatternCurveDialog', {'feature': FEATURE},
     '_feature', FEATURE),
    ('pattern_dialog', 'PatternCurveDialog', {'curve': SKETCH}, '_curve',
     SKETCH),
    ('pattern_dialog', 'PatternSketchDialog', {'feature': FEATURE},
     '_feature', FEATURE),
    ('pattern_dialog', 'PatternSketchDialog', {'sketch': SKETCH}, '_sketch',
     SKETCH),
    ('pattern_dialog', 'PatternFillDialog', {'feature': FEATURE},
     '_feature', FEATURE),
    ('pattern_dialog', 'PatternFillDialog', {'sketch': SKETCH}, '_sketch',
     SKETCH),
    ('mirror_dialog', 'MirrorDialog', {'feature': FEATURE}, '_feature',
     FEATURE),
    ('mirror_dialog', 'MirrorDialog', {'plane': FACE}, '_plane', FACE),
    ('revolve_dialog', 'RevolveDialog', {'sketch': SKETCH}, '_sketch', SKETCH),
    ('revolve_dialog', 'RevolveDialog', {'axis': SIDE}, '_axis', SIDE),
    ('loft_dialog', 'LoftDialog', {'guides': (SKETCH, 'Rail<i>')}, '_guides',
     f'{SKETCH}, Rail<i>'),
    ('chamfer_dialog', 'ChamferDialog', {'selector': (FACE,)}, '_selector',
     FACE),
    ('fillet_dialog', 'FilletDialog', {'selector': (FACE, SIDE)},
     '_selector', f'{FACE}, {SIDE}'),
    ('product_library_dialog', 'ProductLibraryDialog', {'face': FACE},
     '_target', FACE),
]


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def opened(qapp):
    made = []

    def _open(module, cls, **kwargs):
        mod = importlib.import_module(f'kenforma.ui.{module}')
        dlg = getattr(mod, cls)(**kwargs)
        dlg.show()
        QApplication.processEvents()
        made.append(dlg)
        return dlg

    yield _open
    for dlg in made:
        dlg.close()
        dlg.deleteLater()
    QApplication.processEvents()


@pytest.mark.parametrize(
    ('module', 'cls', 'kwargs', 'attr', 'shown'), SITES,
    ids=[f'{cls}.{attr}' for _m, cls, _k, attr, _s in SITES])
def test_typed_name_label_shows_the_name_as_typed(
        opened, module, cls, kwargs, attr, shown):
    dlg = opened(module, cls, **kwargs)
    label = getattr(dlg, attr)
    assert Qt.mightBeRichText(shown)
    assert label.textFormat() == Qt.TextFormat.PlainText
    assert label.text() == shown


def test_edge_pick_keeps_plain_text_on_the_chamfer_selector(opened):
    dlg = opened('chamfer_dialog', 'ChamferDialog', selector=('edge_1',))
    dlg._selector.setText(SIDE)
    assert dlg._selector.textFormat() == Qt.TextFormat.PlainText
    assert dlg._selector.text() == SIDE


def test_plain_names_read_the_same(opened):
    dlg = opened('mirror_dialog', 'MirrorDialog', feature='Boss1',
                 plane='Front')
    assert dlg._feature.text() == 'Boss1'
    assert dlg._plane.text() == 'Front'
    assert dlg._feature.textFormat() == Qt.TextFormat.PlainText


def _shown(text: str, fmt=Qt.TextFormat.AutoText) -> str:
    if not text:
        return text
    if fmt == Qt.TextFormat.PlainText:
        return text
    if fmt == Qt.TextFormat.RichText or (
            fmt == Qt.TextFormat.AutoText and Qt.mightBeRichText(text)):
        doc = QTextDocument()
        doc.setHtml(text)
        return doc.toPlainText()
    return text


def _target_tip_sentence(face: str) -> str:
    return (
        f'Target face {face}. {SCHEMATIC_CAPTION}. {UVN_LEGEND}'
    )


def test_library_target_tooltip_shows_the_face_as_typed(opened):
    dlg = opened('product_library_dialog', 'ProductLibraryDialog', face=FACE)
    sentence = _target_tip_sentence(FACE)
    assert Qt.mightBeRichText(sentence)
    assert _shown(dlg._target.toolTip()) == sentence
    assert _shown(dlg._schematic.toolTip()) == sentence


def test_library_target_tooltip_without_markup_stays_literal(opened):
    dlg = opened('product_library_dialog', 'ProductLibraryDialog', face='Front')
    sentence = _target_tip_sentence('Front')
    assert not Qt.mightBeRichText(sentence)
    assert dlg._target.toolTip() == sentence
    assert dlg._schematic.toolTip() == sentence


def test_library_error_shows_the_face_name_as_typed(opened):
    dlg = opened('product_library_dialog', 'ProductLibraryDialog', face=FACE)
    message = STALE_FACE.format(face=FACE, status='removed')
    dlg._show_error(message)
    assert dlg._error_label.textFormat() == Qt.TextFormat.PlainText
    assert dlg._error_label.text() == message
    assert _shown(dlg._error_label.text(), dlg._error_label.textFormat()) == message


def test_loft_error_shows_typed_section_names_as_typed(opened):
    dlg = opened(
        'loft_dialog', 'LoftDialog',
        sketches=(SKETCH, 'profile'),
        live_sketches=('profile', 'other'))
    dlg.accept()
    expected = (
        "Section 'Sk<b>&1' is not a sketch name. "
        "Use comma-separated identifiers (or quoted names).")
    assert dlg._error.textFormat() == Qt.TextFormat.PlainText
    assert dlg._error.text() == expected
    assert _shown(dlg._error.text(), dlg._error.textFormat()) == expected
    assert dlg._error.height() >= dlg._error.heightForWidth(dlg._error.width())


def test_loft_error_lists_existing_sketch_names_as_typed(opened):
    dlg = opened(
        'loft_dialog', 'LoftDialog',
        sketches=('aaaa', 'bbbb'),
        live_sketches=(SKETCH, 'profile'))
    dlg.accept()
    expected = "'aaaa' is not a sketch. Sketches that exist: Sk<b>&1, profile."
    assert dlg._error.textFormat() == Qt.TextFormat.PlainText
    assert dlg._error.text() == expected
    assert _shown(dlg._error.text(), dlg._error.textFormat()) == expected
    assert dlg._error.height() >= dlg._error.heightForWidth(dlg._error.width())


def test_fillet_place_preview_shows_face_names_as_typed(opened):
    dlg = opened('fillet_dialog', 'FilletDialog', for_place=True, selector=(FACE,))
    dlg._type.setCurrentIndex(dlg._type.findData(VARIANT_FULL_ROUND))
    dlg._side1.setText(FACE)
    dlg._center.setText(SIDE)
    dlg._side2.setText('<b>Bold</b>')
    dlg._refresh_preview()
    expected = (
        'Schematic — not OCC geometry. Full Round has no typed '
        'radius; the blend is half the Side 1–Side 2 spacing '
        '(mm). '
        'Side 1 Pad<A>&B.top; '
        'Center Pad<A>&B.side_0; '
        'Side 2 <b>Bold</b>.')
    assert dlg._preview.textFormat() == Qt.TextFormat.PlainText
    assert dlg._preview.text() == expected
    assert _shown(dlg._preview.text(), dlg._preview.textFormat()) == expected


def test_chamfer_place_preview_shows_the_vertex_name_as_typed(opened):
    dlg = opened(
        'chamfer_dialog', 'ChamferDialog', for_place=True, selector=(FACE,))
    dlg._type.setCurrentIndex(dlg._type.findData(VARIANT_VERTEX))
    dlg._vertex.setText(FACE)
    dlg._refresh_preview()
    expected = (
        'Schematic — not OCC geometry. Vertex Chamfer at Pad<A>&B.top: '
        '? / ? / ? mm. No vertex picking in this viewport.')
    assert dlg._preview.textFormat() == Qt.TextFormat.PlainText
    assert dlg._preview.text() == expected
    assert _shown(dlg._preview.text(), dlg._preview.textFormat()) == expected
