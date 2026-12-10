"""
kenforma.ui.product_sketch_picture
==================================
Ctrl+K Sketch Picture… — a typed form over the shipped
``Sketch.picture`` API (no API change).

SolidWorks' Sketch Picture: a PNG or JPEG traced under the open sketch,
placed by its lower-left corner (Origin), its width (the height follows
the image's aspect ratio), a rotation angle in degrees about the origin
and an optional transparency. The picture is reference only: not a
profile, not a solver unknown, not exported to STEP.

The image path is stored relative to the design file's folder when the
image sits inside it, otherwise as a full path (the kernel warns about
that, and so does the note). An unsaved design has no folder, so the
command refuses until the design is saved. A missing file is refused
here (the kernel would place an empty outline labelled ``missing``).

Every keystroke runs the plain checks, then the kernel's own image
header reader checks size and pixel limits (once per path + mtime +
size, cached), so OK is enabled only for a picture that would load.
The first picked sketch point (real pick order on
``viewport.selected_overlay_lines``) is the origin; more picks are named
as not used. OK writes one ``sk.picture(...)`` line through the window's
one-undo-step sketch write.

Qt-free: discovery and ``bind_*`` import no dialog and build no widget.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, replace
from pathlib import Path

from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text
from kenforma.ui.picking import Refusal
from kenforma.ui.product_conic import (
    length_unit,
    si_per_unit,
    sketch_disabled_reason as _conic_disabled_reason,
    unit_label,
)
from kenforma.ui.product_extrude_conditions import current_source

KEY_SKETCH_PICTURE = "sketch_picture"
TITLE_SKETCH_PICTURE = "Sketch Picture\u2026"
SKETCH_PICTURE_KEYWORDS = (
    "sketch picture",
    "picture",
    "insert picture",
    "trace image",
    "image",
    "png",
    "jpeg",
    "jpg",
    "underlay",
    "trace",
    "tracing",
)
OBJECT_NAME = "KenformaSketchPictureDialog"
OK_TOOLTIP = "Add the picture to the open sketch (one undo step)."
BROWSE_TOOLTIP = "Choose a picture"

IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg")
IMAGE_FILTER = "Images (*.png *.jpg *.jpeg)"
IMAGE_SAMPLE = "refs/front.png"
NUMBER_SAMPLE = "-1000.25"

NO_SKETCH = "Open a sketch first."
ASSEMBLY_REFUSAL = "Sketch Picture places an image in a part sketch."
UNSAVED = "Save the design first: the picture is stored by its path next to the design file."
NOT_CHANGED = "The sketch was not changed."
NEED_IMAGE = "Choose a PNG or JPEG image."
NOT_FOUND = "There is no file at {path}."
NOT_A_FILE = "{path} is a folder, not an image."
NOT_IMAGE = "{name} is not a PNG or JPEG image."
TOO_LARGE = "{name} is larger than 32 MB. Use a smaller image."
TOO_MANY_PIXELS = "{name} has more pixels than a sketch picture can hold. Use a smaller image."
UNREADABLE = "{name} could not be read."
NEED_NUMBER = "Enter a number for {field}."
WIDTH_POSITIVE = "The width must be more than 0."
TRANSPARENCY_RANGE = "Transparency is a percentage from 0 to 100."
EXTRA_PICKS = "Only the first picked point is used as the origin."
OUTSIDE = (
    "This image is outside the design folder, so the file stores its full "
    "path and the picture will not travel with the design."
)
REFERENCE_ONLY = (
    "A sketch picture is a reference underlay: it is not a profile, "
    "cannot be constrained and is not exported to STEP."
)

DEFAULT_WIDTH = {
    "um": 100000.0,
    "mm": 100.0,
    "cm": 10.0,
    "m": 0.1,
    "meter": 0.1,
    "inch": 4.0,
    "in": 4.0,
}

# Finite but absurd: 1e308 is finite and would overflow a length Quantity.
_ABSURD = 1e15


@dataclass(frozen=True)
class SeedPoint:
    name: str
    uv: tuple  # SI metres


@dataclass(frozen=True)
class SketchPictureSpec:
    """What OK writes. Width / origin are in ``unit``; angle is degrees."""

    path: str
    disk: str
    width: float
    origin: tuple
    angle: float
    transparency: float | None
    unit: str
    outside: bool
    origin_name: str = ""


@dataclass(frozen=True)
class PictureCheck:
    """Kernel read-back of a spec, or a plain refusal."""

    refusal: str = ""
    pixel_size: tuple = (0, 0)
    height: float = 0.0
    corners: tuple = ()


def _exact(value: float) -> str:
    """Round-trip float text; whole numbers stay short (``10``)."""
    value = float(value)
    if value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return repr(value)


def _g(value: float) -> str:
    text = f"{float(value):.10g}"
    return "0" if text in ("-0",) else text


def _call_unit(unit: str) -> str:
    if unit in ("in", "inch"):
        return "inch"
    if unit == "meter":
        return "meter"
    return unit or "mm"


def default_width(unit: str) -> float:
    return DEFAULT_WIDTH.get(unit or "mm", 100.0)


def parse_number(text, field: str) -> "tuple[float | None, str]":
    raw = normalize_numeric_text(text)
    hint = decimal_comma_hint("" if text is None else str(text))
    if hint is not None:
        return None, hint
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None, NEED_NUMBER.format(field=field)
    if not math.isfinite(value) or abs(value) >= _ABSURD:
        return None, NEED_NUMBER.format(field=field)
    return value, ""


def file_identity(disk) -> tuple:
    """``(path, mtime_ns, size)`` so a Width keystroke does not reread."""
    path = "" if disk is None else str(disk)
    try:
        st = os.stat(path)
        return (path, int(st.st_mtime_ns), int(st.st_size))
    except OSError:
        return (path, None, None)


def resolve_image_path(text, root) -> tuple:
    """``(stored, disk, outside, note)``. Empty / unsaved speak first."""
    raw = str(text or "").strip().strip('"').strip("'")
    raw = raw.replace("\\", "/")
    if not raw:
        return "", "", False, NEED_IMAGE
    if root is None:
        return raw, "", False, UNSAVED
    try:
        return _resolve_image_path(raw, Path(root).resolve())
    except (OSError, ValueError, RuntimeError):
        # NUL byte, a name past NAME_MAX, a symlink loop: plain copy, no
        # exception out of a textChanged slot (PyQt6 aborts on those).
        return raw, "", False, NOT_FOUND.format(path=raw.replace("\x00", ""))


def _resolve_image_path(raw: str, root: Path) -> tuple:
    given = Path(os.path.expanduser(raw))
    disk = given if given.is_absolute() or raw.startswith("/") else (root / given)
    try:
        disk = disk.resolve()
    except (OSError, RuntimeError, ValueError):
        return raw, "", False, NOT_FOUND.format(path=raw.replace("\x00", ""))
    try:
        if disk.is_dir():
            return "", "", False, NOT_A_FILE.format(path=raw)
        if not disk.is_file():
            return "", "", False, NOT_FOUND.format(path=raw)
    except (OSError, ValueError):
        return raw, "", False, NOT_FOUND.format(path=raw.replace("\x00", ""))
    if disk.suffix.lower() not in IMAGE_SUFFIXES:
        return "", "", False, NOT_IMAGE.format(name=disk.name)
    try:
        stored = disk.relative_to(root).as_posix()
        outside = False
    except ValueError:
        stored = disk.as_posix()
        outside = True
    return stored, str(disk), outside, ""


def validate_sketch_picture(
    image, width, angle, origin_x, origin_y, alpha, *, root, unit="mm", origin_name=""
) -> tuple:
    """``(spec, '')`` or ``(None, note)``. The first wrong field speaks."""
    stored, disk, outside, note = resolve_image_path(image, root)
    if note:
        return None, note
    w, note = parse_number(width, "Width")
    if w is None:
        return None, note
    if w <= 0.0:
        return None, WIDTH_POSITIVE
    if str(angle or "").strip() == "":
        ang = 0.0
    else:
        ang, note = parse_number(angle, "Angle")
        if ang is None:
            return None, note
    ox, note = parse_number(origin_x, "Origin X")
    if ox is None:
        return None, note
    oy, note = parse_number(origin_y, "Origin Y")
    if oy is None:
        return None, note
    if str(alpha or "").strip() == "":
        transparency = None
    else:
        pct, note = parse_number(alpha, "Transparency")
        if pct is None:
            return None, note
        if pct < 0.0 or pct > 100.0:
            return None, TRANSPARENCY_RANGE
        transparency = pct / 100.0
    return SketchPictureSpec(
        path=stored,
        disk=disk,
        width=float(w),
        origin=(float(ox), float(oy)),
        angle=float(ang),
        transparency=transparency,
        unit=unit,
        outside=outside,
        origin_name=origin_name or "",
    ), ""


def format_picture_call(spec: SketchPictureSpec, unit: str = None) -> str:
    """The one ``sk.picture(...)`` line OK writes."""
    unit = _call_unit(unit or spec.unit)
    ox, oy = spec.origin
    line = (
        f"sk.picture({spec.path!r}, ({_exact(ox)} * {unit}, "
        f"{_exact(oy)} * {unit}), {_exact(spec.width)} * {unit}"
    )
    extras = []
    if abs(float(spec.angle)) > 1e-15:
        extras.append(f"angle={_exact(spec.angle)}")
    if spec.transparency is not None:
        extras.append(f"transparency={_exact(spec.transparency)}")
    if extras:
        return line + ", " + ", ".join(extras) + ")"
    return line + ")"


def _plain_kernel(exc: BaseException, name: str, path: str) -> str:
    from kenforma.sketch import _entities_picture as P

    text = str(exc)
    if text.startswith(P.MSG_TOO_LARGE.split("{", 1)[0]):
        return TOO_LARGE.format(name=name)
    if text.startswith(P.MSG_TOO_MANY_PIXELS.split("{", 1)[0]):
        return TOO_MANY_PIXELS.format(name=name)
    if text.startswith(P.MSG_NOT_IMAGE.split("{", 1)[0]):
        return NOT_IMAGE.format(name=name)
    if text == P.MSG_WIDTH:
        return WIDTH_POSITIVE
    if text == P.MSG_TRANSPARENCY:
        return TRANSPARENCY_RANGE
    if text in (P.MSG_ANGLE, P.MSG_ANGLE_TYPE):
        return NEED_NUMBER.format(field="Angle")
    if "Permission" in type(exc).__name__ or isinstance(exc, PermissionError):
        return UNREADABLE.format(name=name)
    if isinstance(exc, OSError):
        return UNREADABLE.format(name=name)
    return UNREADABLE.format(name=name)


def inspect_image(disk, *, shown="") -> PictureCheck:
    """Size / pixels / permission / is-a-file, then the kernel header read.

    Placement (width, origin, angle) is not read here so a Width
    keystroke can reuse this result.
    """
    from kenforma.sketch import _entities_picture as P

    shown = shown or str(disk or "")
    name = Path(shown).name
    if not disk:
        return PictureCheck(refusal=NOT_FOUND.format(path=shown))
    path = Path(disk)
    try:
        if path.is_dir():
            return PictureCheck(refusal=NOT_A_FILE.format(path=shown))
        if not path.is_file():
            return PictureCheck(refusal=NOT_FOUND.format(path=shown))
        if not os.access(path, os.R_OK):
            return PictureCheck(refusal=UNREADABLE.format(name=name))
        if int(path.stat().st_size) > int(P.MAX_IMAGE_BYTES):
            return PictureCheck(refusal=TOO_LARGE.format(name=name))
        pw, ph = P.read_image_size(path)
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        return PictureCheck(refusal=_plain_kernel(exc, name, shown))
    return PictureCheck(pixel_size=(int(pw), int(ph)))


def place_picture(spec: SketchPictureSpec, pixel_size: tuple) -> PictureCheck:
    """Corners and aspect height from a cached pixel size (no file read)."""
    from kenforma.sketch._entities_picture import picture_corners_si

    pw, ph = pixel_size
    if int(pw) < 1 or int(ph) < 1:
        return PictureCheck(refusal=NOT_IMAGE.format(name=Path(spec.path).name))
    scale = si_per_unit(spec.unit)
    width_si = float(spec.width) * scale
    height = float(spec.width) * (float(ph) / float(pw))
    height_si = height * scale
    ox, oy = spec.origin
    origin_si = (float(ox) * scale, float(oy) * scale)
    angle_rad = math.radians(float(spec.angle))
    corners = picture_corners_si(origin_si, width_si, height_si, angle_rad)
    return PictureCheck(refusal="", pixel_size=(int(pw), int(ph)), height=height, corners=corners)


def check_picture(spec: SketchPictureSpec, root) -> PictureCheck:
    """Kernel image reader + corners in SI; refusal is plain copy."""
    info = inspect_image(spec.disk, shown=spec.path)
    if info.refusal:
        return info
    return place_picture(spec, info.pixel_size)


def readback(spec: SketchPictureSpec, check: PictureCheck) -> str:
    unit = unit_label(spec.unit)
    name = Path(spec.disk).name or Path(spec.path).name
    pw, ph = check.pixel_size
    w = _g(spec.width)
    h = _g(check.height)
    head = f"{name} ({pw} \u00d7 {ph} px): {w} \u00d7 {h} {unit}"
    if spec.origin_name:
        where = spec.origin_name
    else:
        ox, oy = spec.origin
        where = f"{_g(ox)}, {_g(oy)} {unit}"
    bits = [f"{head}, lower-left corner at {where}"]
    if abs(float(spec.angle)) > 1e-15:
        bits[0] += f", turned {_g(spec.angle)}\u00b0"
    if spec.transparency is not None:
        pct = _g(spec.transparency * 100.0)
        bits[0] += f", {pct}% transparent"
    bits[0] += "."
    return bits[0]


def ready_note(spec: SketchPictureSpec, check: PictureCheck, extra_picks: bool = False) -> str:
    lines = [readback(spec, check)]
    if spec.outside:
        lines.append(OUTSIDE)
    if extra_picks:
        lines.append(EXTRA_PICKS)
    return "\n".join(lines)


def refusal_strings() -> tuple:
    """Every note the form can show (for the note-clip pins)."""
    return (
        NO_SKETCH,
        ASSEMBLY_REFUSAL,
        UNSAVED,
        NOT_CHANGED,
        NEED_IMAGE,
        NOT_FOUND.format(path="references/front-view-photo.png"),
        NOT_A_FILE.format(path="references"),
        NOT_IMAGE.format(name="notes.txt"),
        TOO_LARGE.format(name="scan.png"),
        TOO_MANY_PIXELS.format(name="scan.png"),
        UNREADABLE.format(name="scan.png"),
        NEED_NUMBER.format(field="Width"),
        WIDTH_POSITIVE,
        TRANSPARENCY_RANGE,
        EXTRA_PICKS,
        OUTSIDE,
        decimal_comma_hint("1,5") or NEED_NUMBER.format(field="Origin X"),
        NEED_NUMBER.format(field="Angle"),
        NEED_NUMBER.format(field="Origin X"),
        NEED_NUMBER.format(field="Origin Y"),
        NEED_NUMBER.format(field="Transparency"),
    )


def design_root(window) -> "Path | None":
    path = getattr(window, "_file_path", None)
    if not path:
        return None
    try:
        return Path(path).resolve().parent
    except (OSError, RuntimeError, TypeError, ValueError):
        return None


def sketch_picture_disabled_reason(window) -> str:
    reason = _conic_disabled_reason(window)
    if reason == NO_SKETCH:
        return reason
    if reason:
        return ASSEMBLY_REFUSAL
    if design_root(window) is None:
        return UNSAVED
    return ""


def sketch_picture_command_enabled(window) -> bool:
    return sketch_picture_disabled_reason(window) == ""


def seed_origin(window) -> "tuple[SeedPoint | None, bool]":
    """First picked sketch point (real pick order), and whether more were."""
    from kenforma.ui.sketch_constraint import OverlayPoint

    viewport = getattr(window, "_viewport", None)
    picked = tuple(getattr(viewport, "selected_overlay_lines", ()) or ())
    points = [e for e in picked if isinstance(e, OverlayPoint)]
    if not points:
        return None, False
    first = points[0]
    name = str(getattr(first, "write_name", "") or getattr(first, "name", "") or "point")
    uv = tuple(float(v) for v in first.uv)
    return SeedPoint(name, uv), len(points) > 1


def window_unit(window) -> str:
    return length_unit(window)


def apply_sketch_picture(source: str, placed, spec: SketchPictureSpec, root) -> "object":
    """One ``sk.picture`` in the sitting sketch, or a Refusal."""
    from kenforma.ui._source_rewrite import canonical_unit_kind
    from kenforma.ui.sketch_emit import _shape_write

    check = check_picture(spec, root)
    if check.refusal:
        return Refusal(check.refusal, NOT_CHANGED)
    seen = {}

    def call(_refs, unit):
        seen["unit"] = unit
        return format_picture_call(spec, unit), "picture"

    edit = _shape_write(source, placed, (), call)
    if isinstance(edit, Refusal):
        return edit
    kind = canonical_unit_kind(seen.get("unit")) or seen.get("unit")
    want = canonical_unit_kind(spec.unit) or spec.unit
    if kind != want:
        return Refusal(NOT_CHANGED)
    return replace(edit, summary=edit.summary.replace("Drew a picture on", "Added a picture to", 1))


def apply_sketch_picture_to_window(window, spec) -> "object":
    reason = sketch_picture_disabled_reason(window)
    if reason:
        return Refusal(reason)
    placed = getattr(getattr(window, "_viewport", None), "sketch_plane", None)
    edit = apply_sketch_picture(current_source(window), placed, spec, design_root(window))
    if isinstance(edit, Refusal):
        return edit
    window._apply_text_source_edit(edit)
    if current_source(window) != edit.text:
        return Refusal(NOT_CHANGED)
    return edit


def bind_sketch_picture(window):
    def _run():
        from kenforma.ui.product_sketch_picture_dialog import (
            open_sketch_picture,
        )

        open_sketch_picture(window)

    return _run
