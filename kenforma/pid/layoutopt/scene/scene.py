# SPDX-License-Identifier: AGPL-3.0-only
"""Scene: one parsed sheet SVG in page pt. Owner: KP-3.

The parser lives in ``_impl`` and is imported on first construction, so
importing this module does not load shapely or fontTools.
"""

from __future__ import annotations

from typing import Any, Callable

Measure = Callable[[str, float, float, bool, str], tuple[float, float]]


def _impl():
    from kenforma.pid.layoutopt.scene import _impl as impl

    return impl


class Scene:
    """Parsed sheet. Attributes after construction: ``sheet``, ``page_w``, ``page_h``,
    ``texts``, ``strokes``, ``shapes``, ``fills`` (lists of dict records in paint order),
    ``views`` (data-view -> clip polygon); lazily ``flags``, ``symbols``;
    methods ``index(which)``, ``near(which, geom, dist=0)``, ``view_at(xy)``.

    ``measure(text, x, size, bold, anchor) -> (left, right)`` gives the ink x-range
    of a text in user units; the default uses the bundled DejaVu Sans metrics.
    Record keys are listed in ``kenforma.pid.layoutopt.scene._impl``.

    ``flags`` lists the off-sheet flag polygons: ``letter``, ``poly``, ``outline``,
    ``tip``, ``port`` (middle of the flat end, where the line attaches), ``dir``
    (unit vector port -> tip), ``line``, ``edge``, ``end``, ``mate``, ``order``,
    ``clip``, ``view``, ``port_view``, ``port_view_clip``, ``letter_text`` (text
    record or None), ``captions`` and ``shape``. ``symbols`` maps data-tag ->
    {``outline``: union of its closed shapes, ``parts``, ``order``}.
    """

    def __init__(self, svg_text: str, sheet: str = '', measure: Measure | None = None) -> None:
        impl = _impl()
        self.sheet = sheet
        self.svg = svg_text
        self.page_w, self.page_h = impl.viewbox_size(svg_text)
        from kenforma.pid.layoutopt.scene import textmetrics

        self.measure = measure or textmetrics.ink_box
        self.texts: list[dict[str, Any]] = []
        self.strokes: list[dict[str, Any]] = []
        self.fills: list[dict[str, Any]] = []
        self.shapes: list[dict[str, Any]] = []
        self.views: dict[str, Any] = {}  # view name -> clip geometry (page pt)
        self.view_M: dict[str, tuple] = {}  # view name -> CTM of its data-view group
        self._clipcache: dict = {}
        self._flags_cache = None
        self._sym_cache = None
        impl._build(self)

    @property
    def flags(self) -> list[dict[str, Any]]:
        return _impl().flags(self)

    @property
    def symbols(self) -> dict[str, dict[str, Any]]:
        return _impl().symbols(self)

    def index(self, which: str):
        """(STRtree or None, records) for which in texts (vis), strokes (ink, visible
        only), fills (poly) and shapes (poly)."""
        return _impl().index(self, which)

    def near(self, which: str, geom: Any, dist: float = 0.0) -> list[dict[str, Any]]:
        """Records of ``which`` whose geometry lies within ``dist`` pt of ``geom``, in paint order."""
        return _impl().near(self, which, geom, dist)

    def view_at(self, pt: tuple[float, float]) -> str:
        """Name of the view whose clip holds ``pt``, or ''."""
        return _impl().view_at(self, pt)

    def view_near(self, pt: tuple[float, float], r: float = 40.0) -> str:
        """View holding ``pt``, else the nearest view within ``r`` pt, else ''."""
        return _impl().view_near(self, pt, r)

    def clip_geom(self, rects):
        """Union polygon of page rects (x0, y0, x1, y1), or None."""
        return _impl().clip_geom(self, rects)

    def to_source(self, pt, view=None):
        """Page pt -> (x, y, view) in the source units of ``view``, or None outside every view."""
        return _impl().to_source(self, pt, view)

    def src_bbox(self, rec):
        """Bounding box of a record in its view's source units, or None."""
        return _impl().src_bbox(self, rec)
