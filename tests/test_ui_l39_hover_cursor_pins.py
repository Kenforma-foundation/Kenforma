"""Hover-badge cursor pins that run in every tier (no display mark).

#4608 QA2 LOW: at DPI 96 the viewport pixel ratio is 1.0, so the CI
tiers could not see the cursor applied at ratio 1.0 or pixels that
ignore the ratio. Here the viewport ratio is forced to 2.0.

#4608 QA2 LOW: the display-marked got/expected checks compare the
product's cached pixmap with itself. Here each badge is compared with
the test's own render of its SVG asset, so the image is pinned, not
only the cache key.
"""
from __future__ import annotations

import hashlib

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QByteArray, QPoint, QRectF, Qt     # noqa: E402
from PyQt6.QtGui import QPainter, QPixmap                    # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from ._ui_window import closing                              # noqa: E402

KINDS = ('line', 'arc', 'point', 'midpoint', 'centre')
LOGICAL = 32

LINE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    return sk
'''


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _digest(pixmap):
    image = pixmap.toImage()
    payload = bytes(image.constBits().asarray(image.sizeInBytes()))
    return hashlib.sha1(payload).hexdigest()


def _reference(kind, dpr):
    """The test's own render of cursors/hover_<kind>.svg."""
    from importlib.resources import files

    from PyQt6.QtSvg import QSvgRenderer

    svg = files('kenforma.ui').joinpath(
        'cursors', f'hover_{kind}.svg').read_text(encoding='utf-8')
    pixels = int(round(LOGICAL * dpr))
    pixmap = QPixmap(pixels, pixels)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    QSvgRenderer(QByteArray(svg.encode('utf-8'))).render(
        painter, QRectF(0, 0, pixels, pixels))
    painter.end()
    return pixmap


def _opaque_fraction(pixmap):
    image = pixmap.toImage()
    w, h = image.width(), image.height()
    inked = sum(1 for y in range(h) for x in range(w)
                if image.pixelColor(x, y).alpha() > 0)
    return inked / float(w * h)


@pytest.mark.parametrize('dpr', (1.0, 1.5, 2.0))
@pytest.mark.parametrize('kind', KINDS)
def test_badge_matches_an_independent_render_of_its_svg(qapp, kind, dpr):
    from kenforma.ui.viewport import _entity_hover_cursor

    got = _entity_hover_cursor(kind, dpr=dpr)
    assert got.width() == got.height() == int(round(LOGICAL * dpr))
    assert got.devicePixelRatio() == dpr
    assert round(got.width() / got.devicePixelRatio()) == LOGICAL
    assert _digest(got) == _digest(_reference(kind, dpr))


@pytest.mark.parametrize('dpr', (0.5, 0.0))
@pytest.mark.parametrize('kind', KINDS)
def test_ratio_below_one_floors_to_one(qapp, kind, dpr):
    """#4615 QA2 P12: a ratio under 1.0 (or 0) draws the 1x badge."""
    from kenforma.ui.viewport import _entity_hover_cursor

    got = _entity_hover_cursor(kind, dpr=dpr)
    assert got.width() == got.height() == LOGICAL
    assert got.devicePixelRatio() == 1.0
    assert _digest(got) == _digest(_reference(kind, 1.0))


def test_badges_are_inked_and_distinct(qapp):
    from kenforma.ui.viewport import _entity_hover_cursor

    pixmaps = {kind: _entity_hover_cursor(kind, dpr=2.0) for kind in KINDS}
    for kind, pixmap in pixmaps.items():
        assert 0.02 < _opaque_fraction(pixmap) < 0.8, kind
    assert len({_digest(p) for p in pixmaps.values()}) == len(KINDS)


@pytest.fixture
def window(qapp):
    from kenforma.ui.mainwindow import KenformaMainWindow

    built = KenformaMainWindow()
    built.resize(800, 600)
    try:
        yield built
    finally:
        closing(built, destroy=True)


@pytest.mark.parametrize('kind', KINDS)
def test_hover_cursor_follows_a_forced_viewport_ratio(
        window, monkeypatch, kind):
    from kenforma.ui.sketch_constraint import OverlayLine, overlay_entities
    from kenforma.ui.sketch_entity_feedback import EntityHover
    from kenforma.ui.sketch_on_plane import place_on_standard

    window._editor.setText(LINE)
    window._sketch_on_standard('xy')
    viewport = window._viewport
    assert viewport.sketch_plane is not None
    line = next(item for item in overlay_entities(
        LINE, place_on_standard('xy')) if isinstance(item, OverlayLine))
    monkeypatch.setattr(
        type(viewport), 'devicePixelRatioF', lambda self: 2.0)
    assert viewport.devicePixelRatioF() == 2.0

    viewport._apply_entity_hover_cursor(
        EntityHover(entity=line, badge=kind, kind=kind))
    cursor = viewport.cursor()
    assert cursor.shape() == Qt.CursorShape.BitmapCursor
    assert cursor.hotSpot() == QPoint(1, 1)
    got = cursor.pixmap()
    assert (got.width(), got.height()) == (64, 64)
    assert got.devicePixelRatio() == viewport.devicePixelRatioF() == 2.0
    assert round(got.width() / got.devicePixelRatio()) == LOGICAL
    assert _digest(got) == _digest(_reference(kind, 2.0))

    viewport._apply_entity_hover_cursor(None)
    assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
