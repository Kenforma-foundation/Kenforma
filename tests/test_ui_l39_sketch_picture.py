"""
Ctrl+K Sketch Picture\u2026 (l39_677) for the shipped ``Sketch.picture``
on a real KenformaMainWindow (no GL). Pins: discovery, palette leads and
the MOVED table, the origin seeded from the real
``viewport.selected_overlay_lines`` (first picked *point*, after a line),
plain refusals with OK off, the kernel\'s own image reader, one write /
one undo, Cancel / Esc, the ghost preview, import hygiene, unique
mnemonics, painted one-line captions and numeric cells at 13 / 26 px,
font refit and DPI 144 / 533x533 fit cells (relaunched via
``L39_677_CHILD`` with an explicit DejaVu-only FONTCONFIG_FILE).
"""

from __future__ import annotations

import os
import re
import struct
import subprocess
import sys
import zlib
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from kenforma.runner import KenformaRunner, build_idle_sketch_map  # noqa: E402
from kenforma.ui.primary_chrome import COMMAND_REGISTRY, filter_commands  # noqa: E402
from kenforma.ui.product_command_loader import (  # noqa: E402
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.sketch_on_plane import place_on_standard  # noqa: E402

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtCore import QEvent, QRect, Qt  # noqa: E402
from PyQt6.QtGui import (  # noqa: E402
    QFont,
    QFontMetricsF,
    QImage,
    QKeySequence,
    QPalette,
    QScreen,
)
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QAbstractButton,
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QLabel,
    QLineEdit,
)

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402

import kenforma.ui.product_sketch_picture as M  # noqa: E402
import kenforma.ui.product_sketch_picture_dialog as D  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
PROBE_FC = REPO / "ci/probe/dejavu-only.conf"
CMD_MODULE = "kenforma.ui.product_commands.cmd_98_sketch_picture"
CHILD = "L39_677_CHILD"
TITLE = "Sketch Picture\u2026"
LONG_TEXT = "x" * 36
LEADS = (
    "sketch picture",
    "picture",
    "png",
    "jpeg",
    "underlay",
    "tracing",
    "insert picture",
    "trace image",
)
KEEP = (("sketch", "Pick a Face"), ("exit", "Exit"), ("spline", "Style Spline\u2026"))
# Open sibling commands are left out of the sweep so MOVED is measured
# against main alone and does not change with merge order.
OPEN_SIBLINGS = ("cmd_91_", "cmd_94_", "cmd_95_", "cmd_96_", "cmd_97_")
MOVED = {
    "ch pi": "Pick a Face",
    "ch pic": "Pick a Face",
    "ctu": "1:1",
    "etch pi": "Pick a Face",
    "etch pic": "Pick a Face",
    "h pi": "Pick a Face",
    "h pic": "Pick a Face",
    "ketch pi": "Pick a Face",
    "ketch pic": "Pick a Face",
    "sketch p": "Linear Sketch Pattern\u2026",
    "sketch pi": "Pick a Face",
    "sketch pic": "Pick a Face",
    "tch pi": "Pick a Face",
    "tch pic": "Pick a Face",
}
MM = 0.001
IN = 0.0254
IMAGE = "refs/front.png"
JPEG = "refs/side.jpg"
SHORT = 360
SHORT_13 = 240
SOURCE = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(30.0 * mm, 0.0 * mm, name='B')
    C = sk.point(10.0 * mm, 5.0 * mm, name='C')
    L1 = sk.line(A, B)
    return sk
"""
INCH_SOURCE = SOURCE.replace("mm", "inch")
LINE = "    sk.picture('refs/front.png', (10 * mm, 5 * mm), 100 * mm)"
TYPICAL = dict(image=IMAGE, width="1250.75", angle="-12.5", ox="-1000.25", oy="1250.50", alpha="40")
NUMERIC = dict(
    image=IMAGE, width="1250.75", angle="-12.50", ox="-1000.25", oy="1250.50", alpha="12.50"
)


def _write_png(path: Path, width: int, height: int, rgb=(255, 0, 0)):
    row = bytes(rgb) * width
    raw = b"".join(b"\x00" + row for _ in range(height))

    def chunk(tag, data):
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def _write_jpeg(path: Path, width: int, height: int):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(0xFF3366CC)
    assert image.save(str(path), "JPG"), path


def _write_png_header(path: Path, width: int, height: int):
    def chunk(tag, data):
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr))


def _make_images(root):
    refs = Path(root) / "refs"
    refs.mkdir(parents=True, exist_ok=True)
    _write_png(refs / "front.png", 40, 20)
    _write_jpeg(refs / "side.jpg", 30, 60)
    (refs / "notes.txt").write_text("notes", encoding="utf-8")
    (refs / "fake.png").write_bytes(b"not an image")


def _plain(text: str) -> None:
    for bad in (
        "sk.",
        "Traceback",
        "Error:",
        "kenforma.",
        "parse_picture",
        "ValueError",
        "SketchPicture",
        "MAX_IMAGE",
        "byte limit",
        "pixel limit",
        "requires",
    ):
        assert bad not in (text or ""), text


def _settle(qapp, n: int = 5):
    for _ in range(n):
        qapp.processEvents()


def _chrome(qapp, font_spec, fonts="box"):
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme

    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A)
    assert "font-size: 13px;" in sheet
    family = qapp.font().family()
    if fonts in ("dejavu", "dejavu-only"):
        family = "DejaVu Sans"
    font = QFont(family)
    if font_spec.endswith("pt"):
        font.setPointSizeF(float(font_spec[:-2]))
    elif font_spec.endswith("px"):
        font.setPixelSize(int(font_spec[:-2]))
    else:
        raise AssertionError(font_spec)
    qapp.setFont(font)
    qapp.setStyleSheet(sheet.replace("font-size: 13px;", f"font-size: {font_spec};"))
    _settle(qapp)


def _dpi():
    return int(os.environ.get("QT_FONT_DPI") or "96")


def _dpi_env():
    raw = os.environ.get("QT_FONT_DPI")
    return int(raw) if raw else None


def _dejavu() -> bool:
    path = os.environ.get("FONTCONFIG_FILE") or ""
    return bool(path) and Path(path).resolve() == PROBE_FC.resolve()


def _wrong_cell(dpi, dejavu=False) -> bool:
    if _dpi_env() != dpi:
        return True
    if dpi == 144:
        return not _dejavu()
    return bool(dejavu) != _dejavu()


def _relaunch(nodeid, *, dpi=None, dejavu=False, timeout: int = 400):
    env = os.environ.copy()
    env.pop("QT_FONT_DPI", None)
    if dpi is not None:
        env["QT_FONT_DPI"] = str(dpi)
    env["QT_QPA_PLATFORM"] = os.environ.get("QT_QPA_PLATFORM") or "offscreen"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env[CHILD] = "1"
    env.pop("FONTCONFIG_FILE", None)
    use_fc = bool(dejavu) or dpi == 144
    if use_fc:
        Path("/tmp/kf-probe-fc-dejavu").mkdir(parents=True, exist_ok=True)
        env["FONTCONFIG_FILE"] = str(PROBE_FC)
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "--tb=short",
            "-p",
            "no:cacheprovider",
            "-p",
            "no:randomly",
            "-p",
            "no:xdist",
            "-p",
            "no:pytestqt",
            "-o",
            "addopts=",
            nodeid,
        ],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    out = (proc.stdout + proc.stderr)[-4000:]
    assert proc.returncode == 0, out
    assert re.search(r"^1 passed in [0-9.]+s", proc.stdout, re.M), out


def _teardown(dialog) -> None:
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        pass
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    QApplication.instance().processEvents()


def _count_writes(window):
    writes, real = [], window._apply_text_source_edit

    def wrapped(*a, **k):
        writes.append(a)
        return real(*a, **k)

    window._apply_text_source_edit = wrapped
    return writes


def _discovered():
    _clear_product_command_cache()
    return discover_product_commands(force=True)


def _rect(widget, host):
    return QRect(widget.mapTo(host, widget.rect().topLeft()), widget.size())


def _assert_buttons_clear(dialog):
    box = _rect(dialog.findChild(QDialogButtonBox), dialog)
    parts = list(dialog._body_fields())
    if int(dialog._note_scroll.height()) > 1:
        parts.append(dialog._note_scroll)
    honesty = getattr(dialog, "_honesty", None)
    if honesty is not None and honesty.isVisible():
        parts.append(honesty)
    body = getattr(dialog, "_body_scroll", None)
    for widget in [body] if body is not None else parts:
        r = _rect(widget, dialog)
        assert box.intersected(r).isEmpty(), (box.getRect(), r.getRect())
    if honesty is not None and honesty.isVisible():
        assert box.intersected(_rect(honesty, dialog)).isEmpty()


def _assert_on_screen(dialog):
    available = dialog.screen().availableGeometry()
    assert available.contains(dialog.frameGeometry()), (
        dialog.frameGeometry().getRect(),
        available.getRect(),
    )
    for button in (dialog._ok, dialog._cancel):
        corner = button.mapToGlobal(button.rect().topLeft())
        assert available.contains(QRect(corner, button.size()))
        assert button.isVisible()


def _assert_note_reaches_hfw(dialog):
    note = dialog._note
    assert note.text()
    hfw = int(note.heightForWidth(max(int(note.width()), 1)) or 0)
    inner = dialog._note_scroll.widget()
    content_h = max(int(inner.height()), int(inner.minimumHeight()))
    assert int(note.height()) >= hfw or content_h >= hfw, (
        note.height(),
        content_h,
        hfw,
        note.text(),
    )
    assert int(note.maximumHeight()) >= hfw


def _assert_one_painted_line(widget, shown=None):
    shown = shown if shown is not None else str(widget.text()).replace("&", "")
    assert shown
    if isinstance(widget, QLabel):
        assert not widget.wordWrap(), (shown, widget.wordWrap())
    try:
        widget.clearFocus()
    except RuntimeError:
        pass
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    grab = widget.grab(widget.rect())
    image = grab.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    assert image.width() > 0 and image.height() > 0, shown
    ratio = image.width() / max(int(widget.width()), 1) if int(widget.width()) else 1.0
    samples = [
        image.pixelColor(0, 0),
        image.pixelColor(image.width() - 1, 0),
        image.pixelColor(0, image.height() - 1),
        image.pixelColor(image.width() - 1, image.height() - 1),
    ]
    bg = samples[0]
    for colour in samples[1:]:
        if colour.alpha() >= bg.alpha():
            bg = colour

    def ink(colour):
        if colour.alpha() < 40:
            return False
        delta = (
            abs(colour.red() - bg.red())
            + abs(colour.green() - bg.green())
            + abs(colour.blue() - bg.blue())
        )
        return delta > 120

    xs, ys = [], []
    for y in range(image.height()):
        for x in range(image.width()):
            if ink(image.pixelColor(x, y)):
                xs.append(x)
                ys.append(y)
    assert xs and ys, (shown, image.width(), image.height(), widget.size())
    ink_h = max(ys) - min(ys) + 1
    ink_w = max(xs) - min(xs) + 1
    line = max(1.0, widget.fontMetrics().height() * ratio)
    assert ink_h <= 1.45 * line, (shown, ink_h, line, image.height())
    need = QFontMetricsF(widget.font()).horizontalAdvance(shown) * ratio
    assert ink_w >= 0.85 * need, (shown, ink_w, need, widget.width())


def _row_labels(dialog):
    return [lab for lab in dialog._captions if lab.text().replace("&", "")]


def _assert_row_labels_one_line(dialog):
    labels = _row_labels(dialog)
    texts = {lab.text().replace("&", "") for lab in labels}
    assert {"Image", "Width", "Angle", "Origin", "Transparency"} <= texts, texts
    assert texts & {"mm", "in"}, texts
    assert "\u00b0" in texts and "%" in texts, texts
    for lab in labels:
        if not lab.isVisible():
            continue
        shown = lab.text().replace("&", "")
        if shown in {"mm", "in", "\u00b0", "%"}:
            assert not lab.wordWrap(), shown
            continue
        _assert_one_painted_line(lab)


def _assert_numeric_cells_grabbed(dialog):
    for edit in (dialog._width, dialog._angle, dialog._origin_x, dialog._origin_y, dialog._alpha):
        shown = edit.text()
        assert sum(ch.isdigit() for ch in shown) >= 4, shown
        _assert_one_painted_line(edit, shown)


def _line_edit_room(edit) -> int:
    margins = edit.textMargins()
    return int(edit.contentsRect().width()) - margins.left() - margins.right() - 4


def _assert_fields_show_full_values(dialog, qapp, font_spec):
    _fill(dialog, qapp, **TYPICAL)
    _settle(qapp, 6)
    assert dialog._ok.isEnabled(), (font_spec, dialog._note.text())
    fields = [
        (dialog._image, TYPICAL["image"]),
        (dialog._width, TYPICAL["width"]),
        (dialog._angle, TYPICAL["angle"]),
        (dialog._origin_x, TYPICAL["ox"]),
        (dialog._origin_y, TYPICAL["oy"]),
        (dialog._alpha, TYPICAL["alpha"]),
    ]
    for edit, shown in fields:
        assert edit.text() == shown, (edit.text(), shown)
        need = edit.fontMetrics().horizontalAdvance(shown)
        assert need <= _line_edit_room(edit), (font_spec, shown, need, _line_edit_room(edit))
        if len(shown) >= 3:
            _assert_one_painted_line(edit, shown)


def _assert_fields_inside(dialog):
    body = getattr(dialog, "_body_scroll", None)
    host = body.viewport() if body is not None else dialog
    limit = int(host.width())
    for widget in dialog._body_fields():
        if not widget.isVisible():
            continue
        r = _rect(widget, host)
        assert r.left() >= 0 and r.right() < limit, (widget.objectName(), r.getRect(), limit)


def _assert_honesty_visible(dialog):
    lab = dialog._honesty
    assert lab.isVisible()
    assert lab.text() == (
        "A sketch picture is a reference underlay: it is not a profile, "
        "cannot be constrained and is not exported to STEP."
    )
    assert lab.text() == M.REFERENCE_ONLY
    _plain(lab.text())
    r = _rect(lab, dialog)
    box = dialog.findChild(QDialogButtonBox)
    assert box is not None
    box_r = _rect(box, dialog)
    assert r.intersected(box_r).isEmpty(), (r.getRect(), box_r.getRect())
    assert r.bottom() <= box_r.top() + 2, (r.getRect(), box_r.getRect())
    dlg = dialog.rect()
    assert r.intersected(dlg).height() >= max(1, r.height() - 2), (r.getRect(), dlg.getRect())


def _assert_fields_clear_scrollbar(dialog):
    body = getattr(dialog, "_body_scroll", None)
    if body is None:
        return False
    bar = body.verticalScrollBar()
    if bar is None or not bar.isVisible():
        return False
    vp = body.viewport()
    for edit in dialog._body_fields():
        r = _rect(edit, vp)
        assert r.right() <= int(vp.width()) + 1, (edit.objectName(), r.getRect(), vp.width())
        assert int(edit.minimumWidth()) <= int(vp.width()) + 1, (
            edit.objectName(),
            edit.minimumWidth(),
            vp.width(),
        )
    browse = getattr(dialog, "_browse", None)
    if browse is not None and browse.isVisible():
        clip = _visible_clip(browse, dialog)
        if clip is not None:
            r = _rect(browse, vp)
            assert r.right() <= int(vp.width()) + 1, r.getRect()
    return True


def _assert_browse_chrome(dialog):
    browse = dialog._browse
    assert browse.accessibleName() == "Browse for a picture"
    assert browse.toolTip() == "Choose a picture"
    r = _visible_clip(browse, dialog)
    if r is None:
        return
    assert not r.intersected(dialog.rect()).isEmpty(), r.getRect()


def _assert_note_above_honesty(dialog):
    note = dialog._note_scroll if dialog._note_scroll is not None else dialog._note
    hon = dialog._honesty
    nr = _visible_clip(note, dialog)
    hr = _visible_clip(hon, dialog)
    assert hr is not None
    if nr is not None:
        assert nr.intersected(hr).isEmpty(), (nr.getRect(), hr.getRect())
        assert nr.bottom() <= hr.top() + 2, (nr.getRect(), hr.getRect())


def _visible_clip(widget, dialog):
    if widget is None or not widget.isVisible():
        return None
    from PyQt6.QtWidgets import QScrollArea

    r = _rect(widget, dialog)
    node = widget.parentWidget()
    while node is not None and node is not dialog:
        if isinstance(node, QScrollArea) and node is not widget:
            view = node.viewport() or node
            r = r.intersected(_rect(view, dialog))
            if r.isEmpty():
                return None
        node = node.parentWidget()
    r = r.intersected(dialog.rect())
    return None if r.isEmpty() else r


def _assert_siblings_clear(dialog):
    """Pairwise visible form widgets + button box must not intersect."""
    items = []
    for cls in (QLabel, QLineEdit, QComboBox, QAbstractButton):
        for widget in dialog.findChildren(cls):
            if not widget.isVisible():
                continue
            if isinstance(widget, QLabel) and not str(widget.text()).strip():
                continue
            items.append(widget)
    for scroll in (getattr(dialog, "_note_scroll", None), getattr(dialog, "_body_scroll", None)):
        if scroll is not None and scroll.isVisible():
            items.append(scroll)
    box = dialog.findChild(QDialogButtonBox)
    if box is not None:
        items.append(box)
    seen = []
    for widget in items:
        r = _visible_clip(widget, dialog)
        if r is None:
            continue
        for other, or_ in seen:
            if widget is other or widget.isAncestorOf(other) or other.isAncestorOf(widget):
                continue
            inter = r.intersected(or_)
            assert inter.isEmpty(), (
                widget.objectName() or widget.__class__.__name__,
                r.getRect(),
                other.objectName() or other.__class__.__name__,
                or_.getRect(),
                inter.getRect(),
            )
        seen.append((widget, r))
    assert box is not None and box.isVisible()
    box_r = _rect(box, dialog)
    assert dialog.rect().contains(box_r) or not box_r.intersected(dialog.rect()).isEmpty(), (
        box_r.getRect()
    )
    _assert_browse_chrome(dialog)


def _assert_rows_not_below_hint(dialog):
    for widget in dialog._body_fields():
        hint = int(widget.sizeHint().height())
        assert int(widget.height()) >= hint - 1, (widget.objectName(), widget.height(), hint)
    for lab in _row_labels(dialog):
        hint = int(lab.sizeHint().height())
        assert int(lab.height()) >= hint - 1, (lab.text(), lab.height(), hint)


def _assert_typed_width_stable(dialog, qapp):
    """36-char typed value must not grow the dialog (sample-only floor)."""
    assert len(LONG_TEXT) == 36
    before = int(dialog.width())
    floor = int(dialog._image.minimumWidth())
    viewport = dialog.rect()
    dialog._image.setText(LONG_TEXT)
    _settle(qapp, 8)
    assert int(dialog.width()) == before, (before, int(dialog.width()))
    # The typed path scrolls inside the field: its floor never grows.
    assert int(dialog._image.minimumWidth()) <= floor
    need = dialog._image.fontMetrics().horizontalAdvance(LONG_TEXT)
    assert need > _line_edit_room(dialog._image)
    _assert_fields_inside(dialog)
    assert dialog._note.text() == M.NOT_FOUND.format(path=LONG_TEXT)
    for edit in dialog._body_fields():
        r = _rect(edit, dialog)
        assert r.right() <= viewport.right() + 1, (
            edit.objectName(),
            r.getRect(),
            viewport.getRect(),
        )
    _assert_siblings_clear(dialog)
    _assert_honesty_visible(dialog)


def _empty_fields(dialog, qapp):
    _fill(dialog, qapp, image="", width="", angle="", ox="", oy="", alpha="")


def _park_bottom(dialog, qapp):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    dialog.move(
        dialog.x(), dialog.y() + (available.y() + available.height()) - (frame.y() + frame.height())
    )
    _settle(qapp, 4)


class RecordingOverlay:
    def __init__(self):
        self.previews = []

    def set_offset_preview(self, chains):
        self.previews.append(tuple(chains or ()))

    def __getattr__(self, name):
        return lambda *a, **k: None


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / "l39-sketch-picture.ini"

    def _settings(self):
        from PyQt6.QtCore import QSettings

        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, "_settings", _settings)
    monkeypatch.setattr(QDialog, "exec", lambda self: (self.show(), 0)[1])
    saved = (qapp.styleSheet(), QPalette(qapp.palette()), QFont(qapp.font()))
    from kenforma.ui.theme import current_theme, set_current_theme

    theme = current_theme()
    with without_gl():
        built = KenformaMainWindow()
    built.resize(1400, 900)
    built.show()
    built._auto_run_cb.setChecked(False)
    qapp.processEvents()
    _make_images(tmp_path)
    built._l39_dir = tmp_path
    yield built
    closing(built, destroy=True)
    set_current_theme(theme, settings=None)
    qapp.setStyleSheet(saved[0])
    qapp.setPalette(saved[1])
    qapp.setFont(saved[2])
    qapp.processEvents()


def _save(window, source=SOURCE, name="plate.kenforma"):
    path = Path(window._l39_dir) / name
    path.write_text(source, encoding="utf-8")
    window._file_path = path
    return path


def _sketch(window, qapp, source=SOURCE, *, saved=True):
    if saved:
        _save(window, source)
    window._editor.setText(source)
    window._sketch_on_standard("xy")
    _settle(qapp, 6)
    assert window._viewport.sketch_plane is not None


def _pick(window, qapp, *names):
    ents = {getattr(e, "name", None): e for e in window._viewport._overlay_entities}
    window._viewport.set_selected_overlay_lines(tuple(ents[n] for n in names))
    _settle(qapp, 2)
    assert [e.name for e in window._viewport.selected_overlay_lines] == list(names)


def _open(window, qapp, picks=("L1", "C", "B"), source=SOURCE, image=IMAGE):
    _sketch(window, qapp, source)
    _pick(window, qapp, *picks)
    dialog = D.open_sketch_picture(window)
    assert dialog is not None
    _settle(qapp, 6)
    if image is not None:
        _fill(dialog, qapp, image=image)
    return dialog


def _fill(dialog, qapp, *, image=None, width=None, angle=None, ox=None, oy=None, alpha=None):
    for edit, text in (
        (dialog._image, image),
        (dialog._width, width),
        (dialog._angle, angle),
        (dialog._origin_x, ox),
        (dialog._origin_y, oy),
        (dialog._alpha, alpha),
    ):
        if text is not None:
            edit.setText(text)
    _settle(qapp, 4)


def _pictures(source, path):
    result = KenformaRunner().run_source(source, str(path))
    assert result.success, list(result.errors or [])
    sketches = build_idle_sketch_map(result.namespace, result.part)
    out = []
    for sk in sketches.values():
        out.extend(sk._pictures.values())
    return out


LIVE_REFUSALS = (
    (dict(image=""), M.NEED_IMAGE),
    (dict(image="refs/nope.png"), M.NOT_FOUND.format(path="refs/nope.png")),
    (dict(image="refs"), M.NOT_A_FILE.format(path="refs")),
    (dict(image="refs/notes.txt"), M.NOT_IMAGE.format(name="notes.txt")),
    (dict(image="refs/fake.png"), M.NOT_IMAGE.format(name="fake.png")),
    (dict(width=""), M.NEED_NUMBER.format(field="Width")),
    (dict(width="0"), M.WIDTH_POSITIVE),
    (dict(width="-5"), M.WIDTH_POSITIVE),
    (dict(width="1,5"), M.decimal_comma_hint("1,5")),
    (dict(angle="a"), M.NEED_NUMBER.format(field="Angle")),
    (dict(ox="x"), M.NEED_NUMBER.format(field="Origin X")),
    (dict(oy=""), M.NEED_NUMBER.format(field="Origin Y")),
    (dict(alpha="101"), M.TRANSPARENCY_RANGE),
    (dict(alpha="-1"), M.TRANSPARENCY_RANGE),
    (dict(alpha="half"), M.NEED_NUMBER.format(field="Transparency")),
    (dict(width="1e308"), M.NEED_NUMBER.format(field="Width")),
    (dict(ox="1e308"), M.NEED_NUMBER.format(field="Origin X")),
    (dict(angle="1e308"), M.NEED_NUMBER.format(field="Angle")),
)
BASE_FIELDS = dict(image=IMAGE, width="100", angle="", ox="10", oy="5", alpha="")


def every_refusal():
    return tuple(dict.fromkeys([text for _f, text in LIVE_REFUSALS] + list(M.refusal_strings())))


def _spec(image=IMAGE, width="100", angle="", ox="10", oy="5", alpha="", *, root, unit="mm"):
    spec, err = M.validate_sketch_picture(image, width, angle, ox, oy, alpha, root=root, unit=unit)
    assert err == "" and spec is not None, err
    return spec


def _folder(tmp_path):
    _make_images(tmp_path)
    return tmp_path


# -- discovery / hygiene -----------------------------------------------------


class TestDiscovery:
    def test_one_row(self):
        row = {c.spec.key: c for c in _discovered()}[M.KEY_SKETCH_PICTURE]
        assert row.spec.title == TITLE
        assert row.spec.group == "Sketch"
        assert row.spec.contexts == frozenset(("part",))
        assert row.origin.endswith(".cmd_98_sketch_picture")
        assert M.KEY_SKETCH_PICTURE not in {s.key for s in COMMAND_REGISTRY}

    def test_palette_leads_and_keeps(self):
        specs = [r.spec for r in _discovered()] + list(COMMAND_REGISTRY)
        for query in LEADS:
            top = [r.title for r in filter_commands(query, specs)]
            assert top[0] == TITLE, (query, top[:3])
        for query, keep in KEEP:
            top = [r.title for r in filter_commands(query, specs)]
            assert top[0] == keep, (query, top[:3])

    def test_palette_sweep_moves_exactly_the_moved_table(self):
        rows = [
            r for r in _discovered() if not r.origin.rsplit(".", 1)[-1].startswith(OPEN_SIBLINGS)
        ]
        new = [r.spec for r in rows] + list(COMMAND_REGISTRY)
        old = [s for s in new if s.key != M.KEY_SKETCH_PICTURE]
        title = TITLE.rstrip("\u2026").lower()
        queries = {title[:i].strip() for i in range(1, len(title) + 1)}
        for text in (title,) + M.SKETCH_PICTURE_KEYWORDS:
            queries |= {
                text[i:j].strip() for i in range(len(text)) for j in range(i + 1, len(text) + 1)
            }
        moved = {}
        for query in sorted(queries - {""}):
            before = filter_commands(query, old)
            after = filter_commands(query, new)
            if before and after[0].title != before[0].title:
                assert after[0].title == TITLE, (query, after[:3])
                assert after[1].title == before[0].title, (query, after[:3])
                moved[query] = before[0].title
        assert moved == MOVED

    def test_disabled_reasons(self, window, qapp):
        row = {c.spec.key: c for c in _discovered()}[M.KEY_SKETCH_PICTURE]
        window._file_path = None
        window._editor.setText(SOURCE)
        _settle(qapp)
        assert row.disabled_reason(window) == M.NO_SKETCH
        assert row.spec.enabled(window) is False
        writes = _count_writes(window)
        assert D.open_sketch_picture(window) is None
        _sketch(window, qapp, saved=False)
        window._file_path = None
        assert row.disabled_reason(window) == M.UNSAVED
        assert row.spec.enabled(window) is False
        assert D.open_sketch_picture(window) is None
        _save(window)
        assert row.disabled_reason(window) == ""
        assert row.spec.enabled(window) is True
        asm = SimpleNamespace(_mate_result=SimpleNamespace(assembly=object()))
        assert M.sketch_picture_disabled_reason(asm) == M.ASSEMBLY_REFUSAL
        assert M.sketch_picture_disabled_reason(None) == M.ASSEMBLY_REFUSAL
        assert writes == []

    def test_import_is_qt_and_occ_free(self):
        script = (
            "import sys\n"
            f"import {CMD_MODULE} as cmd\n"
            "assert 'PyQt6.QtWidgets' not in sys.modules\n"
            "assert len(cmd.PRODUCT_COMMANDS) == 1\n"
            f"assert {D.__name__!r} not in sys.modules\n"
            "assert not any(m.startswith('OCC') for m in sys.modules)\n"
            'print("ok")\n'
        )
        proc = subprocess.run(
            [sys.executable, "-c", script],
            cwd=str(REPO),
            capture_output=True,
            text=True,
            timeout=120,
            env={**os.environ, "PYTHONPATH": str(REPO)},
        )
        assert proc.returncode == 0 and proc.stdout.strip() == "ok", proc.stdout + proc.stderr


# -- model -------------------------------------------------------------------


class TestModel:
    def test_paths_inside_are_relative_outside_are_full(self, tmp_path):
        root = _folder(tmp_path / "design")
        assert M.resolve_image_path(IMAGE, root)[:3] == (
            IMAGE,
            str((root / IMAGE).resolve()),
            False,
        )
        assert M.resolve_image_path(str(root / IMAGE), root)[0] == IMAGE
        assert M.resolve_image_path('  "refs/front.png" ', root)[0] == (IMAGE)
        assert M.resolve_image_path("refs\\front.png", root)[0] == IMAGE
        outside = _folder(tmp_path / "elsewhere")
        stored, _disk, out, note = M.resolve_image_path(str(outside / IMAGE), root)
        assert (stored, out, note) == ((outside / IMAGE).resolve().as_posix(), True, "")
        stored, _disk, out, _n = M.resolve_image_path("../elsewhere/refs/front.png", root)
        assert out and stored == (outside / IMAGE).resolve().as_posix()
        assert M.resolve_image_path(IMAGE, None)[3] == M.UNSAVED
        assert M.resolve_image_path("", root)[3] == M.NEED_IMAGE

    def test_lines(self, tmp_path):
        root = _folder(tmp_path)
        assert M.format_picture_call(_spec(root=root)) == LINE.strip()
        spec = _spec(JPEG, "2.5", "30", "-1", "0.25", "40", root=root, unit="inch")
        assert M.format_picture_call(spec) == (
            "sk.picture('refs/side.jpg', (-1 * inch, 0.25 * inch), "
            "2.5 * inch, angle=30, transparency=0.4)"
        )
        assert M.format_picture_call(_spec(alpha="0", root=root)).endswith(
            "100 * mm, transparency=0)"
        )
        exact = _spec(width="12.3456", ox="-0.125", oy="1e-3", angle="7.25", root=root)
        assert M.format_picture_call(exact) == (
            "sk.picture('refs/front.png', (-0.125 * mm, 0.001 * mm), 12.3456 * mm, angle=7.25)"
        )

    def test_validate_checks_in_form_order(self, tmp_path):
        root = _folder(tmp_path)
        out = M.validate_sketch_picture("", "a", "b", "c", "d", "e", root=root)
        assert out == (None, M.NEED_IMAGE)
        out = M.validate_sketch_picture(IMAGE, "a", "b", "c", "d", "e", root=root)
        assert out == (None, M.NEED_NUMBER.format(field="Width"))
        out = M.validate_sketch_picture(IMAGE, "4", "b", "c", "d", "e", root=root)
        assert out == (None, M.NEED_NUMBER.format(field="Angle"))
        out = M.validate_sketch_picture(IMAGE, "4", "", "c", "d", "e", root=root)
        assert out == (None, M.NEED_NUMBER.format(field="Origin X"))

    def test_plain_checks_speak_before_the_kernel(self, tmp_path):
        """Form-order refusals come from the form's own checks, so a later
        bad field never hides them (the kernel would only see a spec)."""
        root = _folder(tmp_path)

        def check(**fields):
            args = dict(BASE_FIELDS, **fields)
            return M.validate_sketch_picture(
                args["image"],
                args["width"],
                args["angle"],
                args["ox"],
                args["oy"],
                args["alpha"],
                root=root,
            )

        assert check(image="refs/nope.png", width="x") == (
            None,
            M.NOT_FOUND.format(path="refs/nope.png"),
        )
        assert check(image="refs/notes.txt", width="x") == (
            None,
            M.NOT_IMAGE.format(name="notes.txt"),
        )
        assert check(width="0", ox="x") == (None, M.WIDTH_POSITIVE)
        assert check(width="-2", ox="x") == (None, M.WIDTH_POSITIVE)
        assert check(alpha="150") == (None, M.TRANSPARENCY_RANGE)
        assert check(alpha="-5") == (None, M.TRANSPARENCY_RANGE)
        spec, err = check(alpha="100")
        assert err == "" and spec.transparency == 1.0
        assert check(ox="nan") == (None, M.NEED_NUMBER.format(field="Origin X"))
        assert check(angle="inf") == (None, M.NEED_NUMBER.format(field="Angle"))

    def test_kernel_reads_the_image(self, tmp_path):
        root = _folder(tmp_path)
        spec = _spec(width="40", angle="90", ox="5", oy="6", alpha="25", root=root)
        check = M.check_picture(spec, root)
        assert check.refusal == "" and check.pixel_size == (40, 20)
        assert check.height == pytest.approx(20.0)
        assert check.corners[0] == pytest.approx((5 * MM, 6 * MM))
        assert check.corners[1] == pytest.approx((5 * MM, 46 * MM))
        assert check.corners[3] == pytest.approx((-15 * MM, 6 * MM))
        assert M.readback(spec, check) == (
            "front.png (40 \u00d7 20 px): 40 \u00d7 20 mm, lower-left "
            "corner at 5, 6 mm, turned 90\u00b0, 25% transparent."
        )
        tall = M.check_picture(_spec(JPEG, "15", root=root), root)
        assert tall.pixel_size == (30, 60)
        assert tall.height == pytest.approx(30.0)

    def test_kernel_size_limits_are_plain(self, tmp_path, monkeypatch):
        from kenforma.sketch import _entities_picture as P

        root = _folder(tmp_path)
        spec = _spec(root=root)
        monkeypatch.setattr(P, "MAX_IMAGE_PIXELS", 10)
        check = M.check_picture(spec, root)
        assert check.refusal == M.TOO_MANY_PIXELS.format(name="front.png")
        monkeypatch.undo()
        monkeypatch.setattr(P, "MAX_IMAGE_BYTES", 10)
        check = M.check_picture(spec, root)
        assert check.refusal == M.TOO_LARGE.format(name="front.png")

    def test_every_refusal_is_plain(self):
        for text in every_refusal() + (M.OUTSIDE, M.REFERENCE_ONLY):
            _plain(text)

    @pytest.mark.parametrize(
        "source,unit,scale",
        [
            (SOURCE, "mm", MM),
            (INCH_SOURCE, "inch", IN),
            (
                SOURCE.replace(
                    "Part(name='plate')", "Part(name='plate', units=UnitSystem('mm', 'degree'))"
                ).replace("import mm", "import UnitSystem, mm"),
                "mm",
                MM,
            ),
        ],
    )
    def test_written_picture_is_the_typed_placement_in_every_file(
        self, tmp_path, source, unit, scale
    ):
        root = _folder(tmp_path)
        path = root / "plate.kenforma"
        spec = _spec(JPEG, "15", "30", "2", "3", "40", root=root, unit=unit)
        edit = M.apply_sketch_picture(source, place_on_standard("xy"), spec, root)
        assert not isinstance(edit, M.Refusal), edit
        assert edit.summary == "Added a picture to XY."
        (pic,) = _pictures(edit.text, path)
        assert pic.path == JPEG
        assert pic.origin_si == pytest.approx((2 * scale, 3 * scale))
        assert pic.width_si == pytest.approx(15 * scale)
        assert pic.height_si == pytest.approx(30 * scale)
        assert pic.transparency == pytest.approx(0.4)
        got = [v for c in pic.corners_si() for v in c]
        want = [v for c in M.check_picture(spec, root).corners for v in c]
        assert got == pytest.approx(want, abs=1e-12)
        assert pic.asset_warnings == []

    def test_outside_image_is_written_full_and_warned(self, tmp_path):
        root = _folder(tmp_path / "design")
        other = _folder(tmp_path / "elsewhere")
        spec = _spec(str(other / IMAGE), root=root)
        assert spec.outside
        check = M.check_picture(spec, root)
        assert M.ready_note(spec, check).splitlines()[-1] == M.OUTSIDE
        edit = M.apply_sketch_picture(SOURCE, place_on_standard("xy"), spec, root)
        (pic,) = _pictures(edit.text, root / "plate.kenforma")
        assert pic.path == (other / IMAGE).resolve().as_posix()
        assert not pic.placeholder

    def test_unit_mismatch_refuses_instead_of_rescaling(self, tmp_path):
        """A spec typed in inches is never written into a mm sketch."""
        root = _folder(tmp_path)
        spec = _spec(width="4", root=root, unit="inch")
        out = M.apply_sketch_picture(SOURCE, place_on_standard("xy"), spec, root)
        assert isinstance(out, M.Refusal)
        assert str(out) == str(M.Refusal(M.NOT_CHANGED))

    def test_missing_at_write_time_refuses(self, tmp_path):
        root = _folder(tmp_path)
        spec = _spec(root=root)
        (root / IMAGE).unlink()
        out = M.apply_sketch_picture(SOURCE, place_on_standard("xy"), spec, root)
        assert isinstance(out, M.Refusal)
        assert str(out) == str(M.Refusal(M.NOT_FOUND.format(path=IMAGE), M.NOT_CHANGED))

    def test_reference_only_copy_is_true(self, tmp_path):
        root = _folder(tmp_path)
        bare = SOURCE.replace(
            "    A = sk.point(0.0 * mm, 0.0 * mm, name='A')\n"
            "    B = sk.point(30.0 * mm, 0.0 * mm, name='B')\n"
            "    C = sk.point(10.0 * mm, 5.0 * mm, name='C')\n"
            "    L1 = sk.line(A, B)\n",
            "",
        )
        edit = M.apply_sketch_picture(bare, place_on_standard("xy"), _spec(root=root), root)
        text = edit.text + "\npart.extrude(sketch, depth=5 * mm, name='Boss')\n"
        result = KenformaRunner().run_source(text, str(root / "p.kenforma"))
        assert not result.success


# -- seed / live -------------------------------------------------------------


class TestSeed:
    def test_first_picked_point_after_a_line_is_the_origin(self, window, qapp):
        dialog = _open(window, qapp, picks=("L1", "C", "B"))
        try:
            assert dialog._origin_x.text() == "10"
            assert dialog._origin_y.text() == "5"
            assert dialog._width.text() == "100"
            assert dialog._ok.isEnabled(), dialog._note.text()
            assert dialog._note.text().splitlines() == [
                "front.png (40 \u00d7 20 px): 100 \u00d7 50 mm, lower-left corner at C.",
                M.EXTRA_PICKS,
            ]
            _assert_honesty_visible(dialog)
        finally:
            _teardown(dialog)

    def test_no_point_starts_at_zero_and_typed_origin_drops_the_name(self, window, qapp):
        dialog = _open(window, qapp, picks=("L1",))
        try:
            assert (dialog._origin_x.text(), dialog._origin_y.text()) == ("0", "0")
            assert M.EXTRA_PICKS not in dialog._note.text()
        finally:
            _teardown(dialog)
        dialog = _open(window, qapp, picks=("C",))
        try:
            _fill(dialog, qapp, ox="12")
            assert "lower-left corner at 12, 5 mm." in dialog._note.text()
        finally:
            _teardown(dialog)

    def test_inch_file_seeds_and_defaults_in_inches(self, window, qapp):
        dialog = _open(window, qapp, picks=("C",), source=INCH_SOURCE)
        try:
            assert (dialog._origin_x.text(), dialog._origin_y.text(), dialog._width.text()) == (
                "10",
                "5",
                "4",
            )
            assert dialog._width_unit.text() == "in"
            assert dialog._ok.isEnabled(), dialog._note.text()
        finally:
            _teardown(dialog)


class TestLive:
    def test_fresh_open_without_image_says_choose(self, window, qapp):
        dialog = _open(window, qapp, image=None)
        try:
            assert dialog._image.text() == ""
            assert dialog._note.text() == M.NEED_IMAGE
            assert not dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_every_refusal_keeps_ok_off(self, window, qapp):
        dialog = _open(window, qapp)
        try:
            for fields, text in LIVE_REFUSALS:
                _fill(dialog, qapp, **BASE_FIELDS)
                _fill(dialog, qapp, **fields)
                assert dialog._note.text() == text, (fields, dialog._note.text())
                assert not dialog._ok.isEnabled(), fields
                _plain(dialog._note.text())
            _fill(dialog, qapp, **BASE_FIELDS)
            assert dialog._ok.isEnabled(), dialog._note.text()
        finally:
            _teardown(dialog)

    def test_outline_follows_the_spec_and_clears(self, window, qapp, monkeypatch):
        rec = RecordingOverlay()
        monkeypatch.setattr(D.SketchPictureDialog, "_overlay", lambda self: rec)
        dialog = _open(window, qapp)
        try:
            (chain,) = rec.previews[-1]
            corners = M.check_picture(dialog._selection(), dialog._root_dir).corners
            assert chain == tuple(corners) + (corners[0],)
            assert chain[2] == pytest.approx((110 * MM, 55 * MM))
            _fill(dialog, qapp, width="0")
            assert rec.previews[-1] == ()
            _fill(dialog, qapp, width="40", angle="90")
            assert rec.previews[-1][0][1] == pytest.approx((10 * MM, 45 * MM))
            QTest.keyClick(dialog, Qt.Key.Key_Escape)
            _settle(qapp)
            assert rec.previews[-1] == ()
        finally:
            _teardown(dialog)

    def test_kernel_reads_once_per_new_spec(self, window, qapp, monkeypatch):
        calls = []
        real = D.inspect_image
        monkeypatch.setattr(
            D, "inspect_image", lambda disk, shown="": calls.append(disk) or real(disk, shown=shown)
        )
        dialog = _open(window, qapp)
        try:
            n = len(calls)
            for _ in range(3):
                dialog._refresh_validity()
            assert len(calls) == n
            _fill(dialog, qapp, width="80")
            assert len(calls) == n
            _fill(dialog, qapp, image=JPEG)
            assert len(calls) == n + 1
        finally:
            _teardown(dialog)

    def test_browse_fills_a_relative_path(self, window, qapp, monkeypatch):
        seen = []

        def fake(parent, caption, start, filters):
            seen.append((caption, start, filters))
            return str(Path(window._l39_dir) / JPEG), filters

        monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(fake))
        dialog = _open(window, qapp, image=None)
        writes = _count_writes(window)
        try:
            dialog._browse.click()
            _settle(qapp, 4)
            assert seen == [
                ("Choose a picture", str(Path(window._l39_dir).resolve()), M.IMAGE_FILTER)
            ]
            assert dialog._image.text() == JPEG
            assert dialog._ok.isEnabled(), dialog._note.text()
            _assert_browse_chrome(dialog)
            assert writes == []
            monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a: ("", "")))
            dialog._browse.click()
            _settle(qapp, 4)
            assert dialog._image.text() == JPEG
        finally:
            _teardown(dialog)

    def test_outside_image_is_allowed_with_the_plain_warning(self, window, qapp, tmp_path_factory):
        other = tmp_path_factory.mktemp("elsewhere")
        _make_images(other)
        dialog = _open(window, qapp, image=str(other / IMAGE))
        try:
            assert dialog._ok.isEnabled(), dialog._note.text()
            assert dialog._note.text().splitlines()[1] == M.OUTSIDE
        finally:
            _teardown(dialog)


# -- commit ------------------------------------------------------------------


class TestCommit:
    def test_ok_one_write_round_trips_and_undoes(self, window, qapp):
        dialog = _open(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        try:
            assert dialog._ok.isEnabled(), dialog._note.text()
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1
            text = window._editor.text()
            assert text == before.replace("    return sk\n", LINE + "\n    return sk\n"), text
            (pic,) = _pictures(text, window._file_path)
            assert pic.corners_si()[2] == pytest.approx((110 * MM, 55 * MM))
            window._undo()
            _settle(qapp, 8)
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    def test_stale_or_closed_sketch_refuses_without_a_write(self, window, qapp):
        _sketch(window, qapp)
        writes = _count_writes(window)
        window._editor.setText("x = (\n")
        _settle(qapp)
        out = M.apply_sketch_picture_to_window(window, _spec(root=window._l39_dir))
        assert isinstance(out, M.Refusal) and writes == []

    def test_write_not_landed_is_refused(self, window, qapp, monkeypatch):
        _sketch(window, qapp)
        monkeypatch.setattr(window, "_apply_text_source_edit", lambda edit: None)
        before = window._editor.text()
        out = M.apply_sketch_picture_to_window(window, _spec(root=window._l39_dir))
        assert isinstance(out, M.Refusal)
        assert str(out) == str(M.Refusal(M.NOT_CHANGED))
        assert window._editor.text() == before

    @pytest.mark.parametrize("how", ["click", "escape"])
    def test_cancel_writes_nothing(self, window, qapp, how):
        dialog = _open(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        try:
            assert dialog._ok.isEnabled()
            if how == "click":
                dialog._cancel.click()
            else:
                QTest.keyClick(dialog, Qt.Key.Key_Escape)
            _settle(qapp)
            assert window._editor.text() == before and writes == []
            assert Path(window._file_path).read_text(encoding="utf-8") == SOURCE
        finally:
            _teardown(dialog)

    def test_mnemonics_unique_and_five_rows(self, window, qapp):
        dialog = _open(window, qapp)
        try:
            texts = [lb.text() for lb in dialog.findChildren(QLabel) if lb.buddy() is not None]
            texts += [b.text() for b in dialog.findChildren(QAbstractButton)]
            keys = [QKeySequence.mnemonic(t).toString() for t in texts]
            keys = [k for k in keys if k]
            assert len(keys) == len(set(keys)), texts
            assert {k.split("+")[-1] for k in keys} >= {"I", "W", "A", "G", "T"}, keys
            for lb in dialog.findChildren(QLabel):
                if lb.buddy() is not None:
                    assert lb.buddy().accessibleName()
            form = dialog.findChildren(QFormLayout)[0]
            assert form.rowCount() == 5
        finally:
            _teardown(dialog)

    def test_no_growable_list(self, window, qapp):
        from PyQt6.QtWidgets import QAbstractItemView, QTableWidget

        dialog = _open(window, qapp)
        try:
            assert not dialog.findChildren(QTableWidget)
            views = [v for v in dialog.findChildren(QAbstractItemView) if v.isVisible()]
            assert views == []
        finally:
            _teardown(dialog)


# -- typography / on-screen ----------------------------------------------------


def _live_equals_fresh(window, qapp):
    def fresh(font_spec, *, grab=False):
        _chrome(qapp, font_spec)
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            if grab:
                _assert_row_labels_one_line(dialog)
                _fill(dialog, qapp, **TYPICAL)
                _settle(qapp, 6)
                _assert_row_labels_one_line(dialog)
            return dialog.size()
        finally:
            _teardown(dialog)

    fresh("13px", grab=True)
    fresh("26px", grab=True)
    for font_spec in ("20px", "26px"):
        _chrome(qapp, font_spec)
        typical = _open(window, qapp)
        try:
            _settle(qapp, 8)
            _assert_fields_show_full_values(typical, qapp, font_spec)
        finally:
            _teardown(typical)
    fresh_13, fresh_26 = fresh("13px"), fresh("26px")
    _chrome(qapp, "26px")
    numeric = _open(window, qapp)
    try:
        _fill(numeric, qapp, **NUMERIC)
        _settle(qapp, 8)
        assert numeric._ok.isEnabled(), numeric._note.text()
        _assert_row_labels_one_line(numeric)
        _assert_numeric_cells_grabbed(numeric)
    finally:
        _teardown(numeric)
    _chrome(qapp, "13px")
    dialog = _open(window, qapp)
    try:
        _settle(qapp, 8)
        _chrome(qapp, "26px")
        _settle(qapp, 8)
        assert dialog.width() == fresh_26.width(), (dialog.size(), fresh_26)
        _chrome(qapp, "13px")
        _settle(qapp, 8)
        assert dialog.size() == fresh_13, (dialog.size(), fresh_13)
    finally:
        _teardown(dialog)
        _chrome(qapp, "13px")


class TestTypography:
    @pytest.mark.parametrize("dejavu", [False, True])
    def test_live_13_26_13(self, window, qapp, request, dejavu):
        dpi = _dpi_env()
        if _wrong_cell(dpi, dejavu):
            _relaunch(request.node.nodeid, dpi=dpi, dejavu=dejavu)
            return
        _live_equals_fresh(window, qapp)


def _on_533(window, qapp, monkeypatch, *, live_grow=False):
    monkeypatch.setattr(QScreen, "availableGeometry", lambda self: QRect(0, 0, 533, 533))
    _chrome(qapp, "26px")
    dialog = _open(window, qapp)
    try:
        _fill(dialog, qapp, **NUMERIC)
        _settle(qapp, 8)
        _park_bottom(dialog, qapp)
        _assert_note_reaches_hfw(dialog)
        _assert_buttons_clear(dialog)
        _assert_on_screen(dialog)
        _assert_fields_inside(dialog)
        _assert_honesty_visible(dialog)
        _assert_siblings_clear(dialog)
        _assert_rows_not_below_hint(dialog)
        if live_grow:
            available = dialog.screen().availableGeometry()
            frame = dialog.frameGeometry()
            margin = max(0, min(60, available.height() - frame.height() - 40))
            dialog.move(dialog.x(), dialog.y() - margin)
            _settle(qapp, 4)
            bottom = dialog.frameGeometry().bottom()
            ok_y = dialog._ok.mapToGlobal(dialog._ok.rect().topLeft()).y()
            _fill(dialog, qapp, image="refs/notes.txt")
            assert dialog._note.text() == M.NOT_IMAGE.format(name="notes.txt")
            assert not dialog._ok.isEnabled()
            assert dialog.frameGeometry().bottom() == bottom
            assert dialog._ok.mapToGlobal(dialog._ok.rect().topLeft()).y() == ok_y
            _assert_on_screen(dialog)
            _assert_buttons_clear(dialog)
            _assert_note_reaches_hfw(dialog)
            _assert_fields_inside(dialog)
            _assert_honesty_visible(dialog)
            _assert_siblings_clear(dialog)
            _assert_rows_not_below_hint(dialog)
            return
        long_note = " ".join([M.OUTSIDE] * 8)
        for text in every_refusal() + (long_note,):
            _park_bottom(dialog, qapp)
            dialog.set_status(text)
            _settle(qapp, 6)
            _assert_on_screen(dialog)
            _assert_note_reaches_hfw(dialog)
            _assert_buttons_clear(dialog)
            _assert_honesty_visible(dialog)
        _fill(dialog, qapp, **TYPICAL)
        _park_bottom(dialog, qapp)
        _assert_on_screen(dialog)
        _assert_buttons_clear(dialog)
        _assert_fields_inside(dialog)
        _assert_honesty_visible(dialog)
        _assert_siblings_clear(dialog)
        _assert_rows_not_below_hint(dialog)
    finally:
        _teardown(dialog)
        _chrome(qapp, "13px")


class TestOnScreen:
    @pytest.mark.parametrize("live_grow", [False, True])
    @pytest.mark.parametrize("dejavu", [False, True])
    def test_533_dpi144(self, window, qapp, monkeypatch, request, dejavu, live_grow):
        if _wrong_cell(144, dejavu):
            _relaunch(request.node.nodeid, dpi=144, dejavu=dejavu)
            return
        _on_533(window, qapp, monkeypatch, live_grow=live_grow)

    @pytest.mark.parametrize("dejavu", [False, True])
    def test_533_scrolled_body_keeps_fields_off_the_scrollbar(
        self, window, qapp, monkeypatch, request, dejavu
    ):
        if _wrong_cell(144, dejavu):
            _relaunch(request.node.nodeid, dpi=144, dejavu=dejavu)
            return
        # 533 wide and short enough that the BODY (not only the note)
        # scrolls at 26 px, so the vertical scrollbar takes viewport width.
        monkeypatch.setattr(QScreen, "availableGeometry", lambda self: QRect(0, 0, 533, SHORT))
        _chrome(qapp, "26px")
        dialog = _open(window, qapp)
        try:
            _fill(dialog, qapp, **TYPICAL)
            dialog.set_status(" ".join([M.OUTSIDE] * 6))
            _settle(qapp, 8)
            _park_bottom(dialog, qapp)
            assert _assert_fields_clear_scrollbar(dialog), "body did not scroll at 26 px on 533"
            _assert_fields_inside(dialog)
            _assert_honesty_visible(dialog)
            _assert_note_above_honesty(dialog)
            _assert_siblings_clear(dialog)
            _assert_on_screen(dialog)
        finally:
            _teardown(dialog)
            _chrome(qapp, "13px")

    @pytest.mark.parametrize("short", [False, True])
    def test_honesty_full_height_at_13px(self, window, qapp, monkeypatch, short):
        if short:  # squeezed: the layout must not shrink it to one line
            monkeypatch.setattr(
                QScreen, "availableGeometry", lambda self: QRect(0, 0, 533, SHORT_13)
            )
        _chrome(qapp, "13px")
        dialog = _open(window, qapp)
        try:
            dialog.set_status(" ".join([M.OUTSIDE] * 6))
            _settle(qapp, 8)
            _park_bottom(dialog, qapp)
            lab = dialog._honesty
            line = lab.fontMetrics().lineSpacing()
            hfw = int(lab.heightForWidth(int(lab.width())))
            assert hfw > line, (hfw, line)  # wraps: not a one-line clip
            assert int(lab.height()) >= hfw
            _assert_honesty_visible(dialog)
        finally:
            _teardown(dialog)


SIBLING_FONTS = ("13px", "14pt", "20px", "26px")


def _cell_dialog(window, qapp, monkeypatch, font_spec, screen_533):
    if screen_533:
        monkeypatch.setattr(QScreen, "availableGeometry", lambda self: QRect(0, 0, 533, 533))
    _chrome(qapp, font_spec)
    return _open(window, qapp)


class TestSiblingOverlap:
    """Pairwise sibling-rect intersection over form widgets + button box."""

    @pytest.mark.parametrize("font_spec", SIBLING_FONTS)
    @pytest.mark.parametrize("screen_533", [False, True])
    @pytest.mark.parametrize("dpi", [96, 144])
    def test_visible_widgets_do_not_intersect(
        self, window, qapp, monkeypatch, request, font_spec, screen_533, dpi
    ):
        if _wrong_cell(dpi):
            _relaunch(request.node.nodeid, dpi=dpi)
            return
        dialog = _cell_dialog(window, qapp, monkeypatch, font_spec, screen_533)
        try:
            _settle(qapp, 8)
            _assert_siblings_clear(dialog)
            _assert_honesty_visible(dialog)
            _empty_fields(dialog, qapp)
            _assert_siblings_clear(dialog)
            _assert_honesty_visible(dialog)
            _fill(dialog, qapp, **TYPICAL)
            _settle(qapp, 8)
            _assert_siblings_clear(dialog)
            _assert_honesty_visible(dialog)
            if screen_533:
                _assert_on_screen(dialog)
                _assert_rows_not_below_hint(dialog)
        finally:
            _teardown(dialog)
            _chrome(qapp, "13px")


class TestTypedWidth:
    """Sample-only floor: a 36-char typed value must not grow the dialog."""

    @pytest.mark.parametrize("font_spec", SIBLING_FONTS)
    @pytest.mark.parametrize("screen_533", [False, True])
    @pytest.mark.parametrize("dpi", [96, 144])
    def test_long_text_does_not_widen(
        self, window, qapp, monkeypatch, request, font_spec, screen_533, dpi
    ):
        if _wrong_cell(dpi):
            _relaunch(request.node.nodeid, dpi=dpi)
            return
        dialog = _cell_dialog(window, qapp, monkeypatch, font_spec, screen_533)
        try:
            _settle(qapp, 8)
            _assert_typed_width_stable(dialog, qapp)
            if screen_533:
                _assert_on_screen(dialog)
                _assert_rows_not_below_hint(dialog)
        finally:
            _teardown(dialog)
            _chrome(qapp, "13px")


# -- r1702 pins (owner review r1) --------------------------------------------

BAD_PATHS = ("refs/a\x00b.png", "refs/" + "y" * 300 + ".png", "z/" * 3000 + "a.png")


class TestBadPathIsPlain:
    """A NUL byte or a name past NAME_MAX must not raise out of the
    textChanged slot (PyQt6 aborts the app, exit 134)."""

    @pytest.mark.parametrize("text", BAD_PATHS, ids=["nul", "name_max", "deep"])
    def test_model_refuses_plainly(self, tmp_path, text):
        root = _folder(tmp_path)
        spec, note = M.validate_sketch_picture(text, "100", "", "10", "5", "", root=root)
        assert spec is None
        shown = text.replace("\x00", "")
        assert note == M.NOT_FOUND.format(path=shown), note
        assert note == f"There is no file at {shown}."
        _plain(note)

    @pytest.mark.parametrize("text", BAD_PATHS, ids=["nul", "name_max", "deep"])
    def test_dialog_turns_ok_off(self, window, qapp, text):
        _chrome(qapp, "13px")
        dialog = _open(window, qapp)
        try:
            assert dialog._ok.isEnabled()
            _fill(dialog, qapp, image=text)
            assert not dialog._ok.isEnabled()
            shown = text.replace("\x00", "")
            assert dialog._note.text() == f"There is no file at {shown}."
        finally:
            _teardown(dialog)


class TestWholeNoteOnRoomyScreen:
    """The 3-line note floor must not cap the note when the screen has room
    (same chrome bug as #4676 r2)."""

    @pytest.mark.parametrize("font_spec", ["13px", "20px", "26px"])
    def test_fresh_and_live_note_unscrolled(self, window, qapp, monkeypatch, font_spec):
        monkeypatch.setattr(QScreen, "availableGeometry", lambda self: QRect(0, 0, 1920, 1600))
        outside = Path(window._l39_dir).parent / "r1702_outside.png"
        _write_png(outside, 40, 20)
        for live in (False, True):
            _chrome(qapp, "13px" if live else font_spec)
            dialog = _open(window, qapp, image=None)
            try:
                _fill(dialog, qapp, image=str(outside))
                if live:
                    _settle(qapp, 8)
                    _chrome(qapp, font_spec)
                _settle(qapp, 8)
                note, scroll = dialog._note, dialog._note_scroll
                assert dialog._ok.isEnabled(), note.text()
                assert (
                    "This image is outside the design folder, so the file "
                    "stores its full path and the picture will not travel "
                    "with the design."
                ) in note.text()
                assert note.text().endswith("Only the first picked point is used as the origin.")
                hfw = int(note.heightForWidth(max(1, int(note.width()))))
                assert int(scroll.viewport().height()) >= hfw, (
                    font_spec,
                    live,
                    scroll.viewport().height(),
                    hfw,
                )
                assert scroll.verticalScrollBar().maximum() == 0, (
                    font_spec,
                    live,
                    scroll.verticalScrollBar().maximum(),
                )
                _assert_note_above_honesty(dialog)
                _assert_honesty_visible(dialog)
            finally:
                _teardown(dialog)
                _chrome(qapp, "13px")


class TestLiteralCopy:
    """Each honesty / refusal string is pinned as a literal (F2)."""

    def test_honesty_and_refusals_are_the_proto_sentences(self):
        assert M.REFERENCE_ONLY == (
            "A sketch picture is a reference underlay: it is not a profile, "
            "cannot be constrained and is not exported to STEP."
        )
        assert M.UNSAVED == (
            "Save the design first: the picture is stored by its path next to the design file."
        )
        assert M.OUTSIDE == (
            "This image is outside the design folder, so the file stores "
            "its full path and the picture will not travel with the design."
        )
        assert M.TOO_LARGE.format(name="scan.png") == (
            "scan.png is larger than 32 MB. Use a smaller image."
        )
        assert M.TOO_MANY_PIXELS.format(name="scan.png") == (
            "scan.png has more pixels than a sketch picture can hold. Use a smaller image."
        )
        assert M.UNREADABLE.format(name="scan.png") == ("scan.png could not be read.")
        assert M.NOT_A_FILE.format(path="references") == ("references is a folder, not an image.")
        assert M.NOT_FOUND.format(path="refs/nope.png") == ("There is no file at refs/nope.png.")
        assert M.NOT_IMAGE.format(name="notes.txt") == ("notes.txt is not a PNG or JPEG image.")
        assert M.NEED_IMAGE == "Choose a PNG or JPEG image."
        assert M.ASSEMBLY_REFUSAL == ("Sketch Picture places an image in a part sketch.")
        assert M.WIDTH_POSITIVE == "The width must be more than 0."
        assert M.TRANSPARENCY_RANGE == ("Transparency is a percentage from 0 to 100.")
        assert M.EXTRA_PICKS == ("Only the first picked point is used as the origin.")
        for text in (
            M.REFERENCE_ONLY,
            M.UNSAVED,
            M.OUTSIDE,
            M.TOO_LARGE.format(name="scan.png"),
            M.TOO_MANY_PIXELS.format(name="scan.png"),
            M.UNREADABLE.format(name="scan.png"),
            M.NOT_A_FILE.format(path="references"),
            M.NOT_FOUND.format(path="refs/nope.png"),
            M.NOT_IMAGE.format(name="notes.txt"),
            M.NEED_IMAGE,
            M.ASSEMBLY_REFUSAL,
            M.WIDTH_POSITIVE,
            M.TRANSPARENCY_RANGE,
            M.EXTRA_PICKS,
        ):
            _plain(text)


class TestKernelLimitsBeforeDecode:
    """Size, pixels, permission and is-a-file speak before a decode (D3)."""

    def test_oversize_file_is_too_large(self, tmp_path):
        root = _folder(tmp_path)
        fat = root / "refs" / "fat.png"
        _write_png(fat, 4, 2)
        os.truncate(fat, 33 * 1024 * 1024)
        spec = _spec(image="refs/fat.png", root=root)
        check = M.check_picture(spec, root)
        assert check.refusal == ("fat.png is larger than 32 MB. Use a smaller image.")

    def test_huge_header_is_too_many_pixels(self, tmp_path):
        root = _folder(tmp_path)
        huge = root / "refs" / "huge.png"
        _write_png_header(huge, 100000, 100000)
        spec = _spec(image="refs/huge.png", root=root)
        check = M.check_picture(spec, root)
        assert check.refusal == (
            "huge.png has more pixels than a sketch picture can hold. Use a smaller image."
        )

    def test_unreadable_permission(self, tmp_path):
        if os.geteuid() == 0:
            pytest.skip("root can read chmod-000 files")
        root = _folder(tmp_path)
        locked = root / "refs" / "locked.png"
        _write_png(locked, 4, 2)
        locked.chmod(0)
        try:
            spec = _spec(image="refs/locked.png", root=root)
            check = M.check_picture(spec, root)
            assert check.refusal == "locked.png could not be read."
        finally:
            locked.chmod(0o644)

    def test_device_is_not_a_file(self):
        zero = Path("/dev/zero")
        if not zero.exists():
            pytest.skip("no /dev/zero")
        spec, note = M.validate_sketch_picture(
            str(zero), "100", "", "0", "0", "", root=Path("/tmp")
        )
        assert spec is None
        assert note == M.NOT_FOUND.format(path=str(zero))
        assert "folder" not in note
        assert "PNG or JPEG" not in note
        _plain(note)
