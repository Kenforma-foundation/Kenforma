"""Integration tests for Wave 1 drawing parallel HLR & visibility cache wiring.

Verifies that ``kenforma/drawing/document.py`` live-wires:
1. ``kenforma.drawing.parallel_hlr`` (concurrent multi-view HLR pre-projection when >=2 views)
2. ``kenforma.drawing.hlr_visibility_cache`` (view-direction + body content-hash caching)
3. Full backward compatibility on blank-sheet SVG export (zero OCC) and live OCC views.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.drawing import Drawing, DrawingMetadata, Sheet


@dataclass
class _StubView:
    name: str
    look_direction: tuple[float, float, float]
    part: object
    show_hidden: bool = True
    scale: str = '1:1'
    _source_hlr: object = None
    _hidden_line_data: object = None
    call_count: int = 0

    def hidden_line_data(self):
        if self._source_hlr is not None:
            return self._source_hlr
        self.call_count += 1
        data = SimpleNamespace(view=self.name, edges=((0.0, 0.0, 10.0, 0.0),))
        self._source_hlr = data
        self._hidden_line_data = data
        return data


def test_parallel_hlr_and_visibility_cache_hit_on_stub_views() -> None:
    Drawing.clear_hlr_cache()
    part_stub = SimpleNamespace(name='BracketPart', geometry_hash='abc123hash')

    d1 = Drawing(sheet=Sheet.A(scale='1:1'), metadata=DrawingMetadata(title='MultiView'))
    v_front = _StubView('Front', (0.0, -1.0, 0.0), part_stub)
    v_top = _StubView('Top', (0.0, 0.0, 1.0), part_stub)
    v_right = _StubView('Right', (1.0, 0.0, 0.0), part_stub)
    d1.views.extend([v_front, v_top, v_right])

    stats1 = d1.precompute_views_parallel(max_workers=2)
    assert stats1['views_total'] == 3
    assert stats1['used_parallel'] is True
    assert stats1['cache_misses'] == 3
    assert v_front.call_count == 1
    assert v_top.call_count == 1
    assert v_right.call_count == 1

    # Fresh Drawing with unprojected views for the exact same part/directions hits HlrVisibilityCache!
    d2 = Drawing(sheet=Sheet.A(scale='1:1'), metadata=DrawingMetadata(title='MultiView2'))
    v_front2 = _StubView('Front', (0.0, -1.0, 0.0), part_stub)
    v_top2 = _StubView('Top', (0.0, 0.0, 1.0), part_stub)
    v_right2 = _StubView('Right', (1.0, 0.0, 0.0), part_stub)
    d2.views.extend([v_front2, v_top2, v_right2])

    stats2 = d2.precompute_views_parallel(max_workers=2)
    assert stats2['views_total'] == 3
    assert stats2['cache_hits'] == 3
    assert stats2['cache_misses'] == 0
    assert v_front2.call_count == 0
    assert v_top2.call_count == 0
    assert v_right2.call_count == 0

    cstats = Drawing.hlr_cache_stats()
    assert cstats['hits'] >= 3
    assert cstats['entries'] >= 3


def test_blank_sheet_svg_export_works_without_occ(tmp_path: Path) -> None:
    d = Drawing(sheet=Sheet.A(scale='1:1'), metadata=DrawingMetadata(title='Blank'))
    out = d.export(tmp_path / 'blank.svg', backend='svg')
    assert out.exists() and out.stat().st_size > 200
    assert d._last_hlr_batch_stats['views_total'] == 0


@pytest.mark.occ
def test_live_occ_multiview_drawing_export_uses_parallel_hlr(tmp_path: Path) -> None:
    from kenforma.drawing import OrthographicView
    from kenforma.runner import KenformaRunner

    Drawing.clear_hlr_cache()
    res = KenformaRunner().run('examples/filleted_block.kenforma')
    assert res.success and res.part is not None

    d = Drawing(sheet=Sheet.A(scale='1:2'), metadata=DrawingMetadata(title='FilletedBlock'))
    d.view(OrthographicView(part=res.part, projection='front', pos=(80, 120)))
    d.view(OrthographicView(part=res.part, projection='top', pos=(80, 180)))
    out = d.export(tmp_path / 'block.svg', backend='svg')
    assert out.exists() and out.stat().st_size > 500
    assert d._last_hlr_batch_stats['views_total'] == 2
    assert d._last_hlr_batch_stats['used_parallel'] is True
