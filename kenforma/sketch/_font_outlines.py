"""TrueType glyph outlines for ``sk.text``.

fontTools is already a runtime dependency (ezdxf). Outlines are closed
polygons in font units: one contour per loop, holes included. No new
package is added.

The default face is the bundled DejaVu Sans Regular. A named font
must resolve to exactly one file: Regular and Bold stay distinct,
and two different files that both match are refused as ambiguous.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont


_BUNDLED_DIR = Path(__file__).resolve().parent / 'fonts'
_DEFAULT_FONT = 'DejaVu Sans'
_REGULAR_STYLES = frozenset({'', 'regular', 'normal', 'book', 'roman'})

_FONT_DIRS = (
    '/usr/share/fonts',
    '/usr/local/share/fonts',
    '/usr/share/fonts/truetype',
    '/usr/share/fonts/TTF',
    '/Library/Fonts',
    'C:/Windows/Fonts',
)

# Cap-height fallback when OS/2.sCapHeight is missing: DejaVu's
# capitals are 1493 / 2048 em (729 on a 1000-em face).
_CAP_FALLBACK = 0.73

_BEZIER_STEPS = 10
_MIN_SEG = 1e-18


class UnknownFontError(ValueError):
    """``sk.text(font=...)`` could not resolve the face."""


class AmbiguousFontError(ValueError):
    """``sk.text(font=...)`` matched more than one distinct face."""


@dataclass(frozen=True)
class FontIdentity:
    """Resolved face: family, style, and sha256 of the file bytes."""

    path: str
    family: str
    style: str
    file_hash: str
    full_name: str = ''
    ps_name: str = ''


class _PolyPen(BasePen):
    """Flatten a glyph to closed polyline contours."""

    def __init__(self):
        super().__init__(glyphSet=None)
        self.contours: list[list[tuple[float, float]]] = []
        self._current: list[tuple[float, float]] = []

    def _moveTo(self, pt):
        self._close()
        self._current = [_as_xy(pt)]

    def _lineTo(self, pt):
        self._append(_as_xy(pt))

    def _curveToOne(self, p1, p2, p3):
        p0 = self._current[-1] if self._current else (0.0, 0.0)
        a, b, c = _as_xy(p1), _as_xy(p2), _as_xy(p3)
        for i in range(1, _BEZIER_STEPS + 1):
            t = i / _BEZIER_STEPS
            u = 1.0 - t
            x = (u * u * u * p0[0] + 3.0 * u * u * t * a[0]
                 + 3.0 * u * t * t * b[0] + t * t * t * c[0])
            y = (u * u * u * p0[1] + 3.0 * u * u * t * a[1]
                 + 3.0 * u * t * t * b[1] + t * t * t * c[1])
            self._append((x, y))

    def _qCurveToOne(self, p1, p2):
        p0 = self._current[-1] if self._current else (0.0, 0.0)
        a, b = _as_xy(p1), _as_xy(p2)
        for i in range(1, _BEZIER_STEPS + 1):
            t = i / _BEZIER_STEPS
            u = 1.0 - t
            x = u * u * p0[0] + 2.0 * u * t * a[0] + t * t * b[0]
            y = u * u * p0[1] + 2.0 * u * t * a[1] + t * t * b[1]
            self._append((x, y))

    def _closePath(self):
        self._close()

    def _endPath(self):
        self._close()

    def _append(self, pt):
        if self._current:
            ox, oy = self._current[-1]
            if abs(pt[0] - ox) < _MIN_SEG and abs(pt[1] - oy) < _MIN_SEG:
                return
        self._current.append(pt)

    def _close(self):
        pts = self._current
        self._current = []
        if len(pts) < 3:
            return
        if abs(pts[0][0] - pts[-1][0]) < _MIN_SEG and abs(
                pts[0][1] - pts[-1][1]) < _MIN_SEG:
            pts = pts[:-1]
        if len(pts) >= 3:
            self.contours.append(pts)


def _as_xy(pt) -> tuple[float, float]:
    return (float(pt[0]), float(pt[1]))


def resolve_font(name: str, catalog: tuple[FontIdentity, ...] | None = None
                 ) -> FontIdentity:
    """Return the unique face for ``name``, or raise.

    ``catalog`` is an explicit search list (tests). Otherwise bundled
    faces are tried first; the system catalog is used only when the
    bundled set has no match.
    """
    if not isinstance(name, str) or not name.strip():
        raise UnknownFontError(name)
    query = name.strip()
    if catalog is not None:
        hit = _unique_match(query, catalog)
        if hit is None:
            raise UnknownFontError(name)
        return hit
    hit = _unique_match(query, bundled_catalog())
    if hit is not None:
        return hit
    hit = _unique_match(query, system_catalog())
    if hit is None:
        raise UnknownFontError(name)
    return hit


@lru_cache(maxsize=32)
def load_font(name: str):
    """Parsed font, cmap, glyph set, advances, cap height, identity."""
    ident = resolve_font(name)
    font = TTFont(ident.path)
    cmap = font.getBestCmap() or {}
    glyph_set = font.getGlyphSet()
    head = font['head']
    upem = float(head.unitsPerEm)
    cap = _cap_height(font, cmap, glyph_set, upem)
    return {
        'path': ident.path,
        'identity': ident,
        'font': font,
        'cmap': cmap,
        'glyph_set': glyph_set,
        'upem': upem,
        'cap': cap,
        'hmtx': font['hmtx'].metrics,
        'advances': {},
    }


def glyph_advance(face, char: str) -> float:
    """Advance width in font units."""
    name = face['cmap'].get(ord(char))
    if name is None:
        return 0.0
    metrics = face['hmtx'].get(name)
    if metrics is None:
        return 0.0
    return float(metrics[0])


def glyph_contours(face, char: str) -> list[list[tuple[float, float]]]:
    """Closed contours of ``char`` in font units (Y-up)."""
    name = face['cmap'].get(ord(char))
    if name is None or name not in face['glyph_set']:
        return []
    pen = _PolyPen()
    face['glyph_set'][name].draw(pen)
    return [_nonzero_area(c) for c in pen.contours if _nonzero_area(c)]


def layout_text(text: str, font: str, height_si: float):
    """Place ``text`` on a baseline starting at the origin.

    Returns ``(loops, advances)`` where ``loops`` is a list of closed
    polygons in metres (Y-up, baseline at y=0, first pen at x=0) and
    ``advances`` is the list of per-glyph advances in metres.
    """
    face = load_font(font)
    scale = height_si / face['cap'] if face['cap'] else 0.0
    loops: list[list[tuple[float, float]]] = []
    advances: list[float] = []
    pen = 0.0
    for char in text:
        adv = glyph_advance(face, char) * scale
        for contour in glyph_contours(face, char):
            loops.append([
                (pen + x * scale, y * scale) for x, y in contour
            ])
        advances.append(adv)
        pen += adv
    return loops, advances


def bundled_catalog() -> tuple[FontIdentity, ...]:
    """In-repo Regular and Bold. Order is Regular first."""
    return (
        identity_from_path(_BUNDLED_DIR / 'DejaVuSans.ttf'),
        identity_from_path(_BUNDLED_DIR / 'DejaVuSans-Bold.ttf'),
    )


@lru_cache(maxsize=1)
def system_catalog() -> tuple[FontIdentity, ...]:
    """Installed faces, walked once per process (#3651 font scan cache).

    Tests that inject a catalog monkeypatch this function. Tests that
    need a fresh walk call ``system_catalog.cache_clear()`` and
    ``_system_font_files.cache_clear()``.
    """
    found = []
    seen = set()
    for path in _system_font_files():
        try:
            ident = identity_from_path(path)
        except Exception:
            continue
        if ident.file_hash in seen:
            continue
        seen.add(ident.file_hash)
        found.append(ident)
    return tuple(found)


@lru_cache(maxsize=256)
def identity_from_path(path) -> FontIdentity:
    path = str(path)
    data = Path(path).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    font = TTFont(path)
    table = font.get('name')
    family = ''
    style = ''
    full = ''
    ps_name = ''
    if table is not None:
        family = (table.getDebugName(16) or table.getDebugName(1) or '')
        style = (table.getDebugName(17) or table.getDebugName(2) or '')
        full = table.getDebugName(4) or ''
        ps_name = table.getDebugName(6) or ''
    return FontIdentity(
        path=path,
        family=family,
        style=style,
        file_hash=digest,
        full_name=full,
        ps_name=ps_name,
    )


def _unique_match(query: str, catalog: tuple[FontIdentity, ...]
                  ) -> FontIdentity | None:
    hits: list[FontIdentity] = []
    seen: set[str] = set()
    for ident in catalog:
        if not _matches(query, ident):
            continue
        if ident.file_hash in seen:
            continue
        seen.add(ident.file_hash)
        hits.append(ident)
    if len(hits) == 1:
        return hits[0]
    if len(hits) == 0:
        return None
    raise AmbiguousFontError(query)


def _matches(query: str, ident: FontIdentity) -> bool:
    q = _norm(query)
    fam = _norm(ident.family)
    sty = _norm(ident.style)
    full = _norm(ident.full_name) or _norm(f'{ident.family} {ident.style}')
    ps_name = _norm(ident.ps_name)
    stem = _norm(Path(ident.path).stem.replace('-', ' '))
    if q in {full, ps_name, stem}:
        return True
    if q == fam:
        return sty in _REGULAR_STYLES
    if q == f'{fam} {sty}' and sty:
        return True
    return False


def _norm(name: str) -> str:
    return ' '.join(name.lower().replace('_', ' ').replace('-', ' ').split())


@lru_cache(maxsize=1)
def _system_font_files() -> tuple[str, ...]:
    # #3651: walking the system font dirs and hashing each face is
    # not cheap. Cache the path list; system_catalog caches identities.
    found = []
    for root in _FONT_DIRS:
        if not os.path.isdir(root):
            continue
        for dirpath, _dirs, files in os.walk(root):
            for fname in files:
                if fname.lower().endswith(('.ttf', '.otf')):
                    found.append(os.path.join(dirpath, fname))
    return tuple(found)


def _cap_height(font, cmap, glyph_set, upem: float) -> float:
    os2 = font.get('OS/2')
    cap = float(getattr(os2, 'sCapHeight', 0) or 0) if os2 is not None else 0.0
    if cap > 0.0:
        return cap
    for letter in ('H', 'A', 'X'):
        name = cmap.get(ord(letter))
        if name is None or name not in glyph_set:
            continue
        pen = _PolyPen()
        glyph_set[name].draw(pen)
        ys = [y for contour in pen.contours for _x, y in contour]
        if ys:
            return max(ys)
    return upem * _CAP_FALLBACK


def _nonzero_area(pts):
    if len(pts) < 3:
        return []
    area = 0.0
    for i, (x0, y0) in enumerate(pts):
        x1, y1 = pts[(i + 1) % len(pts)]
        area += x0 * y1 - x1 * y0
    if abs(area) < 1e-9:
        return []
    return pts
