"""
kenforma.ui.primary_icons
=========================
Minimal geometric glyphs for the icon+stem primary toolbar.

No external icon pack. Each glyph is a few strokes on a 20×20
pixmap in Catppuccin Mocha ink, so the set stays coherent and
localizable stems can change without the pictures moving.

Qt required. :mod:`kenforma.ui.primary_chrome` stays Qt-free.
"""

from __future__ import annotations

from functools import lru_cache

try:
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygon
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


_INK = '#cdd6f4'
_ACCENT = '#89b4fa'
_SIZE = 20


def _pen(color: str, width: float = 1.6) -> QPen:
    pen = QPen(QColor(color))
    pen.setWidthF(width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def _pixmap(key: str, size: int, ink: str) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    # Scale from the 20×20 design space.
    if size != _SIZE:
        p.scale(size / _SIZE, size / _SIZE)
    _draw(p, key, ink)
    p.end()
    return pm


def _draw(p: QPainter, key: str, ink_color: str = _INK) -> None:
    ink = _pen(ink_color)
    accent_color = _ACCENT if ink_color == _INK else ink_color
    accent = _pen(accent_color)
    if key == 'new':
        p.setPen(ink)
        p.drawRect(5, 3, 10, 14)
        p.drawLine(9, 3, 9, 8)
        p.drawLine(9, 8, 15, 8)
    elif key == 'open':
        p.setPen(ink)
        p.drawLine(3, 7, 3, 16)
        p.drawLine(3, 16, 17, 16)
        p.drawLine(17, 16, 17, 8)
        p.drawLine(17, 8, 10, 8)
        p.drawLine(10, 8, 8, 6)
        p.drawLine(8, 6, 3, 6)
        p.drawLine(3, 6, 3, 7)
    elif key == 'save':
        p.setPen(ink)
        p.drawRect(4, 3, 12, 14)
        p.drawRect(7, 3, 6, 5)
        p.drawRect(6, 12, 8, 5)
    elif key == 'run':
        p.setPen(accent)
        p.setBrush(QColor(accent_color))
        p.drawPolygon(QPolygon([
            QPoint(6, 4), QPoint(16, 10), QPoint(6, 16),
        ]))
        p.setBrush(Qt.BrushStyle.NoBrush)
    elif key == 'sketch':
        p.setPen(ink)
        p.drawLine(4, 15, 9, 5)
        p.drawLine(9, 5, 16, 14)
        p.drawEllipse(8, 3, 3, 3)
    elif key == 'extrude':
        p.setPen(ink)
        p.drawRect(4, 9, 9, 7)
        p.drawLine(4, 9, 8, 5)
        p.drawLine(13, 9, 17, 5)
        p.drawLine(13, 16, 17, 12)
        p.drawLine(8, 5, 17, 5)
        p.drawLine(17, 5, 17, 12)
    elif key == 'rib':
        p.setPen(ink)
        p.drawLine(4, 16, 16, 16)
        p.drawLine(4, 16, 4, 5)
        p.setPen(accent)
        p.drawLine(4, 10, 12, 16)
    elif key == 'mate':
        p.setPen(ink)
        p.drawRect(3, 5, 8, 8)
        p.setPen(accent)
        p.drawRect(9, 7, 8, 8)
    elif key == 'hole':
        p.setPen(ink)
        p.drawEllipse(4, 4, 12, 12)
        p.drawEllipse(8, 8, 4, 4)
    elif key == 'fillet':
        p.setPen(ink)
        p.drawLine(4, 16, 4, 10)
        p.drawArc(4, 4, 12, 12, 90 * 16, 90 * 16)
        p.drawLine(10, 4, 16, 4)
    elif key == 'shell':
        p.setPen(ink)
        p.drawRect(4, 5, 12, 10)
        p.setPen(accent)
        p.drawRect(7, 8, 6, 4)
    elif key == 'thicken':
        p.setPen(ink)
        p.drawRect(4, 8, 12, 4)
        p.setPen(accent)
        p.drawRect(4, 4, 12, 4)
    elif key == 'offset_face':
        p.setPen(ink)
        p.drawRect(4, 10, 12, 6)
        p.setPen(accent)
        p.drawLine(4, 6, 16, 6)
        p.drawLine(10, 6, 10, 10)
    elif key == 'delete_face':
        p.setPen(ink)
        p.drawRect(4, 5, 12, 10)
        p.setPen(accent)
        p.drawLine(6, 7, 14, 13)
        p.drawLine(14, 7, 6, 13)
    elif key == 'draw':
        p.setPen(ink)
        p.drawLine(4, 14, 16, 6)
        p.drawLine(4, 14, 4, 11)
        p.drawLine(4, 14, 7, 14)
        p.drawLine(16, 6, 16, 9)
        p.drawLine(16, 6, 13, 6)
    elif key == 'search':
        p.setPen(ink)
        p.drawEllipse(4, 4, 9, 9)
        p.drawLine(12, 12, 16, 16)
    elif key == 'undo':
        p.setPen(ink)
        p.drawArc(4, 4, 12, 12, 45 * 16, 240 * 16)
        p.drawLine(4, 6, 4, 11)
        p.drawLine(4, 6, 8, 6)
    elif key == 'redo':
        p.setPen(ink)
        p.drawArc(4, 4, 12, 12, 255 * 16, 240 * 16)
        p.drawLine(16, 6, 16, 11)
        p.drawLine(16, 6, 12, 6)
    elif key == 'home':
        p.setPen(ink)
        p.drawLine(4, 10, 10, 4)
        p.drawLine(10, 4, 16, 10)
        p.drawLine(6, 10, 6, 16)
        p.drawLine(6, 16, 14, 16)
        p.drawLine(14, 16, 14, 10)
        p.drawRect(8, 12, 4, 4)
    elif key == 'fit':
        p.setPen(ink)
        p.drawRect(5, 5, 10, 10)
        p.setPen(accent)
        p.drawLine(3, 8, 3, 3)
        p.drawLine(3, 3, 8, 3)
        p.drawLine(17, 12, 17, 17)
        p.drawLine(17, 17, 12, 17)
    elif key == 'sketch_line':
        p.setPen(ink)
        p.drawLine(4, 16, 16, 4)
    elif key == 'sketch_rectangle':
        p.setPen(ink)
        p.drawRect(4, 5, 12, 10)
    elif key == 'sketch_center_rectangle':
        p.setPen(ink)
        p.drawRect(4, 5, 12, 10)
        p.drawLine(8, 10, 12, 10)
        p.drawLine(10, 8, 10, 12)
    elif key == 'sketch_midpoint_line':
        p.setPen(ink)
        p.drawLine(3, 16, 17, 4)
        p.drawLine(9, 9, 11, 11)
        p.drawLine(9, 11, 11, 9)
    elif key == 'sketch_jog_line':
        p.setPen(ink)
        p.drawLine(3, 14, 8, 14)
        p.drawLine(8, 14, 8, 7)
        p.drawLine(8, 7, 13, 7)
        p.drawLine(13, 7, 13, 14)
        p.drawLine(13, 14, 17, 14)
    elif key in ('sketch_three_point_corner_rectangle',
                 'sketch_three_point_center_rectangle',
                 'sketch_parallelogram'):
        p.setPen(ink)
        box = ((3, 15), (13, 15), (17, 6), (7, 6)) if 'para' in key else (
            (4, 14), (12, 16), (16, 8), (8, 6))
        for i, a in enumerate(box):
            b = box[(i + 1) % 4]
            p.drawLine(*a, *b)
        if 'center_rectangle' in key:
            p.drawLine(9, 10, 11, 12)
            p.drawLine(9, 12, 11, 10)
    elif key == 'sketch_circle':
        p.setPen(ink)
        p.drawEllipse(4, 4, 12, 12)
    elif key == 'sketch_perimeter_circle':
        p.setPen(ink)
        p.drawEllipse(4, 4, 12, 12)
        p.setBrush(QColor(ink_color))
        p.drawEllipse(4, 9, 3, 3)
        p.drawEllipse(9, 4, 3, 3)
        p.drawEllipse(14, 9, 3, 3)
        p.setBrush(Qt.BrushStyle.NoBrush)
    elif key == 'sketch_arc':
        p.setPen(ink)
        p.drawArc(3, 4, 14, 14, 30 * 16, 120 * 16)
    elif key == 'sketch_three_point_arc':
        p.setPen(ink)
        p.drawArc(3, 4, 14, 14, 30 * 16, 120 * 16)
        p.setBrush(QColor(ink_color))
        p.drawEllipse(4, 12, 3, 3)
        p.drawEllipse(8, 4, 3, 3)
        p.drawEllipse(14, 12, 3, 3)
        p.setBrush(Qt.BrushStyle.NoBrush)
    elif key == 'sketch_tangent_arc':
        p.setPen(ink)
        p.drawLine(3, 16, 8, 16)
        p.drawArc(6, 4, 12, 12, 180 * 16, 140 * 16)
    elif key == 'sketch_polygon':
        p.setPen(ink)
        p.drawLine(10, 3, 16, 8)
        p.drawLine(16, 8, 14, 16)
        p.drawLine(14, 16, 6, 16)
        p.drawLine(6, 16, 4, 8)
        p.drawLine(4, 8, 10, 3)
    elif key == 'sketch_regular_polygon':
        p.setPen(ink)
        p.drawLine(10, 3, 16, 7)
        p.drawLine(16, 7, 16, 13)
        p.drawLine(16, 13, 10, 17)
        p.drawLine(10, 17, 4, 13)
        p.drawLine(4, 13, 4, 7)
        p.drawLine(4, 7, 10, 3)
    elif key == 'sketch_slot':
        p.setPen(ink)
        p.drawArc(3, 6, 8, 8, 90 * 16, 180 * 16)
        p.drawLine(7, 6, 13, 6)
        p.drawLine(7, 14, 13, 14)
        p.drawArc(9, 6, 8, 8, 270 * 16, 180 * 16)
    elif key == 'sketch_center_slot':
        p.setPen(ink)
        p.drawArc(3, 6, 8, 8, 90 * 16, 180 * 16)
        p.drawLine(7, 6, 13, 6)
        p.drawLine(7, 14, 13, 14)
        p.drawArc(9, 6, 8, 8, 270 * 16, 180 * 16)
        p.drawLine(9, 8, 11, 12)
        p.drawLine(9, 12, 11, 8)
    elif key == 'sketch_spline':
        p.setPen(ink)
        p.drawLine(3, 14, 7, 6)
        p.drawLine(7, 6, 13, 14)
        p.drawLine(13, 14, 17, 6)
    elif key == 'sketch_ellipse':
        p.setPen(ink)
        p.drawEllipse(3, 6, 14, 8)
    elif key == 'sketch_centerline':
        p.setPen(ink)
        p.drawLine(3, 10, 6, 10)
        p.drawLine(9, 10, 11, 10)
        p.drawLine(14, 10, 17, 10)
    elif key == 'sketch_point':
        p.setPen(ink)
        p.setBrush(QColor(ink_color))
        p.drawEllipse(8, 8, 4, 4)
        p.setBrush(Qt.BrushStyle.NoBrush)
    elif key == 'sketch_dimension':
        p.setPen(ink)
        p.drawLine(4, 14, 16, 6)
        p.drawLine(4, 14, 4, 11)
        p.drawLine(16, 6, 16, 9)
    elif key == 'sketch_trim':
        p.setPen(ink)
        p.drawLine(3, 16, 10, 6)
        p.drawLine(10, 6, 17, 14)
        p.drawLine(8, 9, 12, 9)
    elif key == 'sketch_exit':
        p.setPen(ink)
        p.drawLine(6, 4, 6, 10)
        p.drawLine(6, 4, 14, 4)
        p.drawLine(14, 4, 14, 16)
        p.drawLine(14, 16, 6, 16)
        p.drawLine(6, 16, 6, 12)
        p.drawLine(6, 10, 11, 10)
    elif key == 'sketch_end_chain':
        p.setPen(ink)
        p.drawLine(4, 10, 14, 10)
        p.drawLine(11, 6, 15, 10)
        p.drawLine(11, 14, 15, 10)
    elif key == 'sketch_relation':
        p.setPen(ink)
        p.drawLine(4, 15, 9, 6)
        p.drawLine(11, 6, 16, 15)
    elif key == 'display_delete_relations':
        # Relation glyph with a small x (Display/Delete Relations).
        p.setPen(ink)
        p.drawLine(3, 16, 8, 7)
        p.drawLine(10, 7, 15, 16)
        p.setPen(accent)
        p.drawLine(12, 3, 17, 8)
        p.drawLine(17, 3, 12, 8)
    elif key == 'add_relations_automatically':
        # Relation glyph plus a tick (Add Relations Automatically).
        p.setPen(ink)
        p.drawLine(3, 16, 8, 7)
        p.drawLine(10, 7, 15, 16)
        p.setPen(accent)
        p.drawLine(11, 11, 13, 15)
        p.drawLine(13, 15, 18, 6)
    elif key == 'repair_sketch':
        # Gapped profile with a stitch (Repair Sketch).
        p.setPen(ink)
        p.drawLine(3, 14, 8, 14)
        p.drawLine(12, 14, 17, 14)
        p.setPen(accent)
        p.drawLine(8, 14, 12, 14)
        p.drawLine(10, 11, 10, 17)
    elif key == 'sketch_construction':
        p.setPen(ink)
        p.drawLine(4, 10, 16, 10)
        p.drawLine(10, 4, 10, 16)
    elif key == 'sketch_offset':
        p.setPen(ink)
        p.drawLine(3, 14, 17, 14)
        p.drawLine(5, 8, 15, 8)
        p.drawLine(10, 8, 10, 14)
    elif key == 'sketch_convert':
        # Model edge (solid) plus the projected sketch line (dashed).
        p.setPen(ink)
        p.drawLine(4, 15, 16, 5)
        p.setPen(accent)
        p.drawLine(4, 17, 8, 17)
        p.drawLine(10, 17, 14, 17)
    elif key == 'sketch_move':
        p.setPen(ink)
        p.drawLine(4, 10, 16, 10)
        p.setPen(accent)
        p.drawLine(12, 7, 16, 10)
        p.drawLine(12, 13, 16, 10)
    elif key == 'sketch_copy':
        p.setPen(ink)
        p.drawRect(3, 5, 8, 8)
        p.setPen(accent)
        p.drawRect(9, 8, 8, 8)
    elif key == 'sketch_rotate':
        p.setPen(ink)
        p.drawArc(4, 4, 12, 12, 20 * 16, 280 * 16)
        p.setPen(accent)
        p.drawLine(16, 8, 16, 4)
        p.drawLine(16, 4, 12, 4)
    elif key == 'sketch_scale':
        p.setPen(ink)
        p.drawRect(4, 10, 6, 6)
        p.setPen(accent)
        p.drawRect(8, 4, 8, 8)
    elif key == 'sketch_stretch':
        p.setPen(ink)
        p.drawRect(4, 6, 5, 8)
        p.setPen(accent)
        p.drawRect(11, 6, 5, 8)
        p.drawLine(9, 10, 11, 10)
    elif key == 'sketch_text':
        p.setPen(ink)
        p.drawLine(5, 5, 15, 5)
        p.drawLine(10, 5, 10, 16)
        p.setPen(accent)
        p.drawLine(6, 5, 6, 7)
        p.drawLine(14, 5, 14, 7)
    elif key == 'sketch_mirror':
        p.setPen(ink)
        p.drawLine(10, 3, 10, 5)
        p.drawLine(10, 8, 10, 12)
        p.drawLine(10, 15, 10, 17)
        p.drawLine(4, 14, 8, 6)
        p.drawLine(16, 14, 12, 6)
    elif key == 'sketch_dynamic_mirror':
        # Axis with hatch ticks, plus a live mirrored pair.
        p.setPen(ink)
        p.drawLine(10, 2, 10, 18)
        p.drawLine(8, 5, 12, 5)
        p.drawLine(8, 10, 12, 10)
        p.drawLine(8, 15, 12, 15)
        p.setPen(accent)
        p.drawLine(4, 14, 7, 6)
        p.drawLine(16, 14, 13, 6)
    elif key == 'sketch_replace':
        p.setPen(ink)
        p.drawLine(3, 16, 9, 6)
        p.setPen(accent)
        p.drawLine(11, 16, 17, 6)
        p.drawLine(8, 11, 12, 11)
    elif key == 'sketch_fillet':
        p.setPen(ink)
        p.drawLine(4, 16, 4, 10); p.drawLine(10, 4, 16, 4)
        p.drawArc(4, 4, 12, 12, 0, 90 * 16)
    elif key == 'sketch_chamfer':
        p.setPen(ink)
        p.drawLine(4, 16, 4, 10); p.drawLine(10, 4, 16, 4); p.drawLine(4, 10, 10, 4)
    elif key == 'sketch_delete':
        p.setPen(ink)
        p.drawLine(5, 6, 15, 6)
        p.drawLine(7, 6, 8, 15)
        p.drawLine(13, 6, 12, 15)
        p.drawLine(8, 15, 12, 15)
    elif key == 'sketch_edit_value':
        p.setPen(ink)
        p.drawRect(4, 5, 12, 10)
        p.drawLine(6, 10, 14, 10)
    elif key == 'sketch_driving':
        p.setPen(ink)
        p.drawLine(4, 14, 16, 14)
        p.drawLine(4, 14, 8, 6)
        p.drawLine(16, 14, 12, 6)
    elif key == 'sketch_snap':
        # Magnet: a U-horseshoe. Sketch toolbar Snap toggle.
        p.setPen(ink)
        p.drawArc(4, 4, 12, 12, 0, 180 * 16)
        p.drawLine(4, 10, 4, 15)
        p.drawLine(16, 10, 16, 15)
        p.drawLine(3, 15, 7, 15)
        p.drawLine(13, 15, 17, 15)
    elif key == 'insert_part':
        p.setPen(ink)
        p.drawRect(7, 5, 10, 10)
        p.setPen(accent)
        p.drawLine(3, 10, 8, 10)
        p.drawLine(6, 7, 9, 10)
        p.drawLine(6, 13, 9, 10)
    elif key == 'insert_new_part':
        p.setPen(ink)
        p.drawRect(6, 5, 10, 10)
        p.setPen(accent)
        p.drawLine(11, 3, 11, 9)
        p.drawLine(8, 6, 14, 6)
    else:                                          # pragma: no cover
        p.setPen(ink)
        p.drawRect(5, 5, 10, 10)


@lru_cache(maxsize=64)
def icon_for(key: str, size: int = _SIZE, ink: str = _INK) -> QIcon:
    """A cached :class:`QIcon` for a primary-toolbar or sketch-menu key."""
    if not _QT:                                    # pragma: no cover
        raise ImportError('PyQt6 required')
    icon = QIcon()
    icon.addPixmap(_pixmap(key, size, ink))
    return icon


__all__ = ('icon_for',)
