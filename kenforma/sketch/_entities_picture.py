"""SketchPicture — raster underlay for ``sk.picture``.

Reference only: not profile geometry, not exported to STEP, and not
a solver unknown. The save form is an asset reference: a POSIX path
plus a ``sha256:`` content hash. Relative paths resolve against the
design file's folder (``__kenforma_base__`` / the ``.kenforma``
``__file__``), never the working directory alone. An unsaved buffer
refuses with "save the design first". Absolute paths and paths
outside that folder are accepted with a warning. A missing file on
insert or reload places the picture with a warning; only bad
arguments raise. A hash mismatch draws a placeholder, never the
changed bytes.
"""

from __future__ import annotations

import hashlib
import inspect
import math
import struct
from pathlib import Path
from typing import Optional

import pint

from kenforma.color import ColorRegistry, EntityType
from kenforma.sketch._base import SketchEntity
from kenforma.units import meter, radian


MSG_MISSING = 'sk.picture() image file not found: {path}'
MSG_NOT_IMAGE = 'sk.picture() requires a PNG or JPEG image, got {path!r}.'
MSG_WIDTH = 'sk.picture(width=...) requires width > 0.'
MSG_PATH_TYPE = (
    'sk.picture() path requires a string or path, '
    'got {got}.'
)
MSG_ORIGIN = (
    'sk.picture(origin=...) requires a (x, y) pair of length '
    'Quantities (e.g. origin=(0 * mm, 0 * mm)).'
)
MSG_WIDTH_TYPE = (
    'sk.picture(width=...) requires a length Quantity '
    '(e.g. 40 * mm), got {got}.'
)
MSG_TRANSPARENCY = (
    'sk.picture(transparency=...) requires a number in [0, 1].'
)
MSG_ABS_PATH = (
    'sk.picture() path must be a string or path, got {path!r}.'
)
MSG_ESCAPE = (
    'sk.picture() path escapes the project root: {path!r}.'
)
MSG_UNSAVED = (
    'sk.picture() requires a saved design file (save the design first).'
)
MSG_FROM_DICT = (
    'Sketch.from_dict refuses unknown entity {kind!r}.'
)
MSG_PLANE = 'Sketch.from_dict: unknown plane {plane!r}.'
MSG_TOO_LARGE = (
    'sk.picture() image file exceeds the {limit} byte limit: {path}.'
)
MSG_TOO_MANY_PIXELS = (
    'sk.picture() image exceeds the {limit} pixel limit '
    '({w}×{h}): {path}.'
)
MSG_ANGLE = 'sk.picture(angle=...) requires a finite angle.'
MSG_ANGLE_TYPE = (
    'sk.picture(angle=...) requires a number of degrees or an '
    'angle Quantity (e.g. 0 * degree).'
)
MSG_HASH_MISSING = 'sk.picture() save is missing content_hash.'
MSG_PIXEL_SIZE = 'sk.picture() save is missing pixel_size.'
MSG_CONSTRAINT = (
    'sk.picture() is reference-only and cannot be constrained.'
)
WARN_MISSING = 'Sketch picture {name!r}: image file not found: {path}'
WARN_CHANGED = (
    'Sketch picture {name!r}: image file changed: {path} '
    '({stored} → {current}).'
)
WARN_HASH_MISSING = (
    'Sketch picture {name!r}: content hash is missing; '
    'the image is not drawn.'
)
WARN_OUTSIDE = (
    'Sketch picture {name!r}: path is outside the design folder: {path}'
)
WARN_UNREADABLE = (
    'Sketch picture {name!r}: image file is unreadable: {path}'
)
WARN_OVERSIZE = (
    'Sketch picture {name!r}: image file exceeds the size limit: {path}'
)

# Byte cap on the image file. Header dimensions are refused separately
# so a tiny PNG with a 2^32 IHDR cannot allocate.
MAX_IMAGE_BYTES = 32 * 1024 * 1024
MAX_IMAGE_PIXELS = 64 * 1024 * 1024
SKETCH_READER_VERSION = 1

_PNG_MAGIC = b'\x89PNG\r\n\x1a\n'
_JPEG_MAGIC = b'\xff\xd8\xff'
# SOF0–3 / 5–7 / 9–11 / 13–15. DHT (C4), JPG (C8), DAC (CC) are skipped.
_JPEG_SOF = frozenset((
    0xC0, 0xC1, 0xC2, 0xC3,
    0xC5, 0xC6, 0xC7,
    0xC9, 0xCA, 0xCB,
    0xCD, 0xCE, 0xCF,
))


def hash_image_bytes(data: bytes) -> str:
    """``sha256:<hex>`` of the image file bytes."""
    return f'sha256:{hashlib.sha256(data).hexdigest()}'


def hash_image_file(path) -> str:
    """Content hash of the file at ``path``."""
    return hash_image_bytes(_read_capped(path))


def read_image_size(path) -> tuple[int, int]:
    """Pixel ``(width, height)`` of a PNG or JPEG, or raise."""
    data = _read_capped(path)
    return _size_from_bytes(data, str(path))


def design_is_unsaved() -> bool:
    """True when the executing buffer has not been saved to disk.

    The runner injects ``__file__ = '<unsaved>'`` and
    ``__kenforma_base__ = '.'``. The ``'<unsaved>'`` token is the
    one that matches; a bare ``'.'`` is a valid saved-folder root
    (tests chdir there).
    """
    for frame_info in inspect.stack():
        file = frame_info.frame.f_globals.get('__file__')
        if file == '<unsaved>':
            return True
    return False


def picture_root(explicit=None) -> Path:
    """Directory relative picture paths resolve against.

    Prefer the executing ``.kenforma`` folder (``__kenforma_base__``
    or ``__file__`` ending in ``.kenforma``). Tests fall back to the
    working directory. An unsaved buffer is not a root — callers
    must refuse before resolving.
    """
    if explicit is not None:
        return Path(explicit).resolve()
    if design_is_unsaved():
        raise ValueError(MSG_UNSAVED)
    for frame_info in inspect.stack():
        globals_ = frame_info.frame.f_globals
        file = globals_.get('__file__')
        if file == '<unsaved>':
            raise ValueError(MSG_UNSAVED)
        base = globals_.get('__kenforma_base__')
        if base and base not in ('<unsaved>',):
            return Path(base).resolve()
        if file and str(file).endswith('.kenforma'):
            return Path(file).parent.resolve()
    return Path.cwd().resolve()


def resolve_picture_path(path, root=None) -> tuple[str, list[str]]:
    """Return ``(stored_posix, warnings)``.

    Relative paths that stay under ``root`` are stored normalised.
    Absolute paths and paths that leave ``root`` are stored as
    resolved POSIX paths and warned; they are not refused.
    """
    if not isinstance(path, (str, Path)):
        raise TypeError(MSG_PATH_TYPE.format(got=type(path).__name__))
    raw = Path(path)
    as_posix = (
        raw.as_posix() if isinstance(path, Path)
        else str(path).replace('\\', '/')
    )
    if as_posix.startswith('~'):
        raw = Path(as_posix).expanduser()
        as_posix = raw.as_posix()
    root = picture_root(root)
    warnings: list[str] = []
    if raw.is_absolute() or as_posix.startswith('/') or raw.anchor:
        stored = raw.resolve().as_posix() if raw.is_absolute() else as_posix
        try:
            stored = Path(as_posix).resolve().as_posix()
        except (OSError, RuntimeError):
            stored = as_posix
        warnings.append(WARN_OUTSIDE.format(name='', path=stored))
        return stored, warnings
    resolved = (root / as_posix).resolve()
    try:
        relative = resolved.relative_to(root)
    except ValueError:
        stored = resolved.as_posix()
        warnings.append(WARN_OUTSIDE.format(name='', path=stored))
        return stored, warnings
    stored = relative.as_posix()
    if stored.startswith('..') or '/../' in f'/{stored}/':
        stored = resolved.as_posix()
        warnings.append(WARN_OUTSIDE.format(name='', path=stored))
        return stored, warnings
    return stored, warnings


def disk_path_for(stored: str, root=None) -> Path:
    """Resolve a stored POSIX path. Absolute stored paths are used as-is."""
    raw = Path(str(stored))
    if raw.is_absolute() or str(stored).startswith('/'):
        return raw
    return (picture_root(root) / str(stored)).resolve()


def require_sketch_min_reader(payload) -> None:
    """Refuse a dump whose ``min_reader`` is newer than this reader."""
    if not isinstance(payload, dict):
        return
    raw = payload.get('min_reader')
    if raw is None:
        return
    try:
        needed = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f'min_reader {raw!r} is not an integer.') from exc
    if needed > SKETCH_READER_VERSION:
        raise ValueError(
            f'this reader is version {SKETCH_READER_VERSION}; '
            f'the file requires min_reader {needed}.'
        )


def _read_capped(path, *, limit=None) -> bytes:
    if limit is None:
        limit = MAX_IMAGE_BYTES
    raw_path = Path(path)
    try:
        with raw_path.open('rb') as handle:
            data = handle.read(limit + 1)
    except OSError:
        raise ValueError(MSG_MISSING.format(path=str(path))) from None
    if len(data) > limit:
        raise ValueError(MSG_TOO_LARGE.format(limit=limit, path=str(path)))
    return data


def _size_from_bytes(data: bytes, path: str) -> tuple[int, int]:
    if data.startswith(_PNG_MAGIC):
        return _png_size(data, path)
    if data.startswith(_JPEG_MAGIC):
        return _jpeg_size(data, path)
    raise ValueError(MSG_NOT_IMAGE.format(path=path))


def _png_size(data: bytes, path: str) -> tuple[int, int]:
    if len(data) < 24 or data[12:16] != b'IHDR':
        raise ValueError(MSG_NOT_IMAGE.format(path=path))
    width, height = struct.unpack('>II', data[16:24])
    if width < 1 or height < 1:
        raise ValueError(MSG_NOT_IMAGE.format(path=path))
    _refuse_pixel_count(width, height, path)
    return int(width), int(height)


def _jpeg_size(data: bytes, path: str) -> tuple[int, int]:
    i = 2
    n = len(data)
    while i < n - 8:
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in _JPEG_SOF:
            height, width = struct.unpack('>HH', data[i + 5:i + 9])
            if width < 1 or height < 1:
                raise ValueError(MSG_NOT_IMAGE.format(path=path))
            _refuse_pixel_count(width, height, path)
            return int(width), int(height)
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7 or marker == 0x01:
            i += 2
            continue
        if i + 4 > n:
            break
        seglen = struct.unpack('>H', data[i + 2:i + 4])[0]
        i += 2 + seglen
    raise ValueError(MSG_NOT_IMAGE.format(path=path))


def _refuse_pixel_count(width: int, height: int, path: str) -> None:
    if int(width) * int(height) > MAX_IMAGE_PIXELS:
        raise ValueError(MSG_TOO_MANY_PIXELS.format(
            limit=MAX_IMAGE_PIXELS, w=int(width), h=int(height), path=path,
        ))


def parse_picture_args(path, origin, width, angle, transparency, *, root=None):
    """Validate ``sk.picture`` arguments. Returns a params dict or raises.

    A missing image does not raise: the picture is still placed and
    ``missing`` is set so the drawer paints an outline labelled
    ``missing``. Absolute paths, escapes, non-positive width, and
    non-finite angle are bad arguments and raise.
    """
    stored, path_warnings = resolve_picture_path(path, root=root)
    origin_si = _origin_si(origin)
    width_si = _width_si(width)
    validate_picture_placement(
        origin_si, width_si, _angle_rad(angle),
        _transparency(transparency), pixel_size=(1, 1),
    )
    angle_rad = _angle_rad(angle)
    alpha = _transparency(transparency)
    disk = disk_path_for(stored, root=root)
    missing = not disk.is_file()
    warnings = list(path_warnings)
    if missing:
        pixel_w, pixel_h = 1, 1
        height_si = width_si
        digest = ''
        warnings.append(WARN_MISSING.format(name='', path=stored))
    else:
        data = _read_capped(disk)
        pixel_w, pixel_h = _size_from_bytes(data, stored)
        height_si = width_si * (float(pixel_h) / float(pixel_w))
        digest = hash_image_bytes(data)
    params = {
        'path': stored,
        'content_hash': digest,
        'origin_si': origin_si,
        'width_si': width_si,
        'height_si': height_si,
        'angle_rad': angle_rad,
        'pixel_size': (int(pixel_w), int(pixel_h)),
        'missing': missing,
        'warnings': warnings,
    }
    if alpha is not None:
        params['transparency'] = alpha
    return params


def validate_picture_placement(
    origin_si, width_si, angle_rad, transparency, pixel_size,
) -> None:
    """Refuse degenerate or non-finite placement. No silent defaults."""
    if pixel_size is None:
        raise ValueError(MSG_PIXEL_SIZE)
    try:
        pw, ph = int(pixel_size[0]), int(pixel_size[1])
    except (TypeError, ValueError, IndexError) as exc:
        raise ValueError(MSG_PIXEL_SIZE) from exc
    if pw < 1 or ph < 1:
        raise ValueError(MSG_PIXEL_SIZE)
    try:
        ox, oy = float(origin_si[0]), float(origin_si[1])
        width = float(width_si)
        angle = float(angle_rad)
    except (TypeError, ValueError, IndexError) as exc:
        raise ValueError(MSG_WIDTH) from exc
    if not math.isfinite(ox) or not math.isfinite(oy):
        raise ValueError(MSG_ORIGIN)
    if not math.isfinite(width) or width <= 0.0:
        raise ValueError(MSG_WIDTH)
    if not math.isfinite(angle):
        raise ValueError(MSG_ANGLE)
    if transparency is not None:
        _transparency(transparency)


def _origin_si(origin) -> tuple[float, float]:
    if not isinstance(origin, (tuple, list)) or len(origin) != 2:
        raise TypeError(MSG_ORIGIN)
    return (_length_si(origin[0], 'origin'), _length_si(origin[1], 'origin'))


def _width_si(width) -> float:
    if not isinstance(width, pint.Quantity):
        raise TypeError(MSG_WIDTH_TYPE.format(got=type(width).__name__))
    return _length_si(width, 'width')


def _length_si(val, name: str) -> float:
    if not isinstance(val, pint.Quantity):
        if name == 'width':
            raise TypeError(MSG_WIDTH_TYPE.format(got=type(val).__name__))
        raise TypeError(MSG_ORIGIN)
    try:
        ok = val.check('[length]')
    except (pint.DimensionalityError, ValueError):
        ok = False
    if not ok:
        if name == 'width':
            raise TypeError(
                MSG_WIDTH_TYPE.format(got=str(val.dimensionality))
            )
        raise TypeError(MSG_ORIGIN)
    value = float(val.to(meter).magnitude)
    if not math.isfinite(value):
        if name == 'width':
            raise ValueError(MSG_WIDTH)
        raise TypeError(MSG_ORIGIN)
    return value


def _angle_rad(angle) -> float:
    """Convert ``angle`` to radians. A bare number is degrees.

    Kenforma's unit registry treats ``degree`` as dimensionless, so a
    Quantity is accepted when it converts to ``radian``.
    """
    if isinstance(angle, pint.Quantity):
        try:
            value = float(angle.to(radian).magnitude)
        except (pint.DimensionalityError, ValueError) as exc:
            raise TypeError(MSG_ANGLE_TYPE) from exc
    else:
        try:
            value = float(angle) * math.pi / 180.0
        except (TypeError, ValueError) as exc:
            raise TypeError(MSG_ANGLE_TYPE) from exc
    if not math.isfinite(value):
        raise ValueError(MSG_ANGLE)
    return value


def _transparency(value):
    if value is None:
        return None
    try:
        alpha = float(value)
    except (TypeError, ValueError):
        raise TypeError(MSG_TRANSPARENCY) from None
    if not math.isfinite(alpha) or alpha < 0.0 or alpha > 1.0:
        raise ValueError(MSG_TRANSPARENCY)
    return alpha


def rotate_uv(u: float, v: float, angle_rad: float) -> tuple[float, float]:
    """Rotate sketch UV about the origin by ``angle_rad`` (CCW)."""
    c = math.cos(angle_rad)
    s = math.sin(angle_rad)
    return (u * c - v * s, u * s + v * c)


def picture_corners_si(
    origin_si: tuple[float, float],
    width_si: float,
    height_si: float,
    angle_rad: float,
) -> tuple[tuple[float, float], ...]:
    """BL, BR, TR, TL corners in sketch UV (SI metres).

    ``origin`` is the lower-left of the unrotated image. Rotation is
    about that origin, matching SolidWorks Sketch Picture placement.
    """
    ox, oy = float(origin_si[0]), float(origin_si[1])
    corners = (
        (0.0, 0.0),
        (float(width_si), 0.0),
        (float(width_si), float(height_si)),
        (0.0, float(height_si)),
    )
    out = []
    for u, v in corners:
        ru, rv = rotate_uv(u, v, float(angle_rad))
        out.append((ox + ru, oy + rv))
    return tuple(out)


def uv_to_world(frame, u: float, v: float) -> tuple[float, float, float]:
    """Lift sketch UV (SI metres) into world metres."""
    origin = frame.origin
    ax_x = frame.ax_x
    ax_y = frame.ax_y
    return (
        float(origin[0]) + float(u) * float(ax_x[0]) + float(v) * float(ax_y[0]),
        float(origin[1]) + float(u) * float(ax_x[1]) + float(v) * float(ax_y[1]),
        float(origin[2]) + float(u) * float(ax_x[2]) + float(v) * float(ax_y[2]),
    )


def picture_corners_world(corners_si, frame) -> tuple[tuple[float, float, float], ...]:
    """World-space metres of the four sketch-UV corners."""
    return tuple(uv_to_world(frame, u, v) for u, v in corners_si)


def is_sketch_picture(entity) -> bool:
    """True when ``entity`` is a reference-only picture underlay."""
    return isinstance(entity, SketchPicture)


class SketchPicture(SketchEntity):
    """Raster underlay on a sketch plane.

    Not a profile edge. ``degrees_of_freedom`` does not charge it.
    STEP export and the loop walker skip it. ``entity_type`` is
    :attr:`EntityType.REFERENCE` so a pick over the quad still hits
    the line underneath.
    """

    def __init__(
        self,
        path: str,
        origin_si: tuple[float, float],
        width_si: float,
        height_si: float,
        angle_rad: float,
        name: str,
        registry: ColorRegistry,
        units,
        content_hash: str,
        pixel_size: tuple[int, int],
        transparency: Optional[float] = None,
        *,
        root=None,
        placeholder: bool = False,
        warnings=None,
    ):
        super().__init__(name, registry, units)
        self._path = str(path)
        self._root = str(picture_root(root))
        self._origin_x, self._origin_y = float(origin_si[0]), float(origin_si[1])
        self._width_si = float(width_si)
        self._height_si = float(height_si)
        self._angle_rad = float(angle_rad)
        self._content_hash = str(content_hash)
        self._pixel_w = int(pixel_size[0])
        self._pixel_h = int(pixel_size[1])
        self._transparency = (
            None if transparency is None else float(transparency)
        )
        self._asset_warnings: list[str] = []
        for item in warnings or ():
            if 'image file not found' in item:
                self._asset_warnings.append(
                    WARN_MISSING.format(name=name, path=self._path),
                )
            elif 'outside the design folder' in item:
                self._asset_warnings.append(
                    WARN_OUTSIDE.format(name=name, path=self._path),
                )
            else:
                self._asset_warnings.append(item)
        if placeholder and not self._asset_warnings and not content_hash:
            self._asset_warnings.append(
                WARN_MISSING.format(name=name, path=self._path),
            )
        self._placeholder = bool(placeholder)

    @property
    def entity_type(self) -> EntityType:
        return EntityType.REFERENCE

    @property
    def path(self) -> str:
        return self._path

    @property
    def content_hash(self) -> str:
        return self._content_hash

    @property
    def origin_si(self) -> tuple[float, float]:
        return (self._origin_x, self._origin_y)

    @property
    def width_si(self) -> float:
        return self._width_si

    @property
    def height_si(self) -> float:
        return self._height_si

    @property
    def angle_rad(self) -> float:
        return self._angle_rad

    @property
    def pixel_size(self) -> tuple[int, int]:
        return (self._pixel_w, self._pixel_h)

    @property
    def transparency(self) -> Optional[float]:
        return self._transparency

    @property
    def opacity(self) -> float:
        """1.0 is opaque. ``transparency`` is see-through in ``[0, 1]``."""
        if self._transparency is None:
            return 1.0
        return 1.0 - float(self._transparency)

    @property
    def asset_warnings(self) -> list[str]:
        return list(self._asset_warnings)

    @property
    def placeholder(self) -> bool:
        """True when the drawer must not use the file bytes."""
        return bool(self._placeholder)

    def cache_key(self) -> tuple:
        """Identity for the decode / texture cache: path + hash + mtime."""
        disk = self._disk_path()
        mtime = 0
        if disk is not None:
            try:
                mtime = disk.stat().st_mtime_ns
            except OSError:
                mtime = 0
        return (self._path, self._content_hash, int(mtime))

    def corners_si(self) -> tuple[tuple[float, float], ...]:
        """BL, BR, TR, TL in sketch UV (SI metres)."""
        return picture_corners_si(
            self.origin_si, self._width_si, self._height_si, self._angle_rad,
        )

    def corners_world(self, plane=None, offset=None):
        """BL, BR, TR, TL in world metres on ``plane``."""
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        if offset is None:
            frame = sketch_plane_frame(plane)
        else:
            frame = sketch_plane_frame(plane, offset)
        if frame is None:
            raise ValueError(
                f"Sketch picture {self.name!r}: cannot place plane {plane!r}."
            )
        return picture_corners_world(self.corners_si(), frame)

    def _disk_path(self) -> Optional[Path]:
        try:
            disk = disk_path_for(self._path, root=self._root)
        except (TypeError, ValueError):
            return None
        if disk.is_file():
            return disk
        return None

    def verify_asset(self) -> list[str]:
        """Re-hash the file. Missing or changed is a warning, not a raise.

        A missing ``content_hash`` warns and draws a placeholder. A
        mismatch draws a placeholder; the changed bytes are never used.
        """
        found = []
        stored = self._content_hash
        disk = self._disk_path()
        if disk is None:
            found.append(WARN_MISSING.format(name=self.name, path=self._path))
            self._placeholder = True
            self._asset_warnings = found
            return list(found)
        if not stored:
            found.append(WARN_HASH_MISSING.format(name=self.name))
            self._placeholder = True
            self._asset_warnings = found
            return list(found)
        try:
            current = hash_image_file(disk)
        except (OSError, ValueError) as exc:
            text = str(exc)
            if 'exceeds the' in text and 'byte' in text:
                label = WARN_OVERSIZE
            elif 'exceeds the' in text and 'pixel' in text:
                label = WARN_OVERSIZE
            else:
                label = WARN_UNREADABLE
            found.append(label.format(name=self.name, path=self._path))
            self._placeholder = True
            self._asset_warnings = found
            return list(found)
        if stored != current:
            found.append(WARN_CHANGED.format(
                name=self.name, path=self._path,
                stored=stored, current=current,
            ))
            self._placeholder = True
        else:
            self._placeholder = False
        self._asset_warnings = found
        return list(found)

    def to_dict(self) -> dict:
        dumped = {
            'type': 'picture',
            'name': self.name,
            'path': self._path,
            'content_hash': self._content_hash,
            'origin_si': [self._origin_x, self._origin_y],
            'width_si': self._width_si,
            'height_si': self._height_si,
            'angle_rad': self._angle_rad,
            'pixel_size': [self._pixel_w, self._pixel_h],
            'min_reader': SKETCH_READER_VERSION,
        }
        if self._transparency is not None:
            dumped['transparency'] = self._transparency
        return dumped

    @classmethod
    def from_dict(cls, payload, registry: ColorRegistry, units, *, root=None):
        """Restore a saved picture. Missing/changed file warns, does not raise.

        Re-runs placement validation. Zero or negative width, NaN/inf
        angle or params, and a missing ``pixel_size`` or ``content_hash``
        key refuse. No silent defaults.
        """
        if not isinstance(payload, dict):
            raise TypeError('sk.picture() save must be a dict.')
        require_sketch_min_reader(payload)
        if 'content_hash' not in payload:
            raise ValueError(MSG_HASH_MISSING)
        if 'pixel_size' not in payload:
            raise ValueError(MSG_PIXEL_SIZE)
        if 'path' not in payload:
            raise ValueError(MSG_ABS_PATH.format(path=''))
        if 'width_si' not in payload:
            raise ValueError(MSG_WIDTH)
        if 'angle_rad' not in payload:
            raise ValueError(MSG_ANGLE)
        if 'origin_si' not in payload:
            raise TypeError(MSG_ORIGIN)
        stored, path_warnings = resolve_picture_path(payload['path'], root=root)
        origin = payload['origin_si']
        pixel = payload['pixel_size']
        width_si = payload['width_si']
        angle_rad = payload['angle_rad']
        transparency = payload.get('transparency')
        validate_picture_placement(
            origin, width_si, angle_rad, transparency, pixel,
        )
        height_si = payload.get('height_si')
        if height_si is None:
            pw, ph = int(pixel[0]), int(pixel[1])
            height_si = float(width_si) * (float(ph) / float(pw))
        elif not math.isfinite(float(height_si)) or float(height_si) <= 0.0:
            raise ValueError(MSG_WIDTH)
        digest = payload['content_hash']
        if digest is None:
            raise ValueError(MSG_HASH_MISSING)
        entity = cls(
            path=stored,
            origin_si=(float(origin[0]), float(origin[1])),
            width_si=float(width_si),
            height_si=float(height_si),
            angle_rad=float(angle_rad),
            name=str(payload.get('name') or 'PIC0'),
            registry=registry,
            units=units,
            content_hash=str(digest),
            pixel_size=(int(pixel[0]), int(pixel[1])),
            transparency=transparency,
            root=root,
            warnings=path_warnings,
        )
        entity.verify_asset()
        return entity

    def __repr__(self) -> str:
        return f"SketchPicture('{self.name}', {self._path!r})"


def check_sketch_picture_assets(sketch) -> list[str]:
    """Verify every picture on ``sketch``. Missing/changed is a warning."""
    found = []
    pictures = getattr(sketch, '_pictures', None) or {}
    for entity in pictures.values():
        verify = getattr(entity, 'verify_asset', None)
        if verify is None:
            continue
        for message in verify():
            if message not in found:
                found.append(message)
    return found
