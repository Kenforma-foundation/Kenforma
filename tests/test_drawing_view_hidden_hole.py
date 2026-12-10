"""
tests/test_drawing_view_hidden_hole.py
======================================
QA1 F3 / #3471: a side-view through-hole must keep both hidden
generators.

OCC puts one cylinder generator on the seam (``HCompound``) and the
other on the hidden silhouette (``OutLineHCompound``). Production
already drew the seam as ``hidden_sharp``. This file pins that the
hidden silhouette uses that same style, so a broken or cropped front
view cannot drop the second edge. The OCC file checks the QA1 bar.
"""

from __future__ import annotations

from kenforma.drawing.view._hidden_line import (
    _OCC_CATEGORIES,
    _bin_polyline_to_face,
    _polylines_for_category,
)


def test_hidden_silhouettes_merge_into_hidden_sharp():
    """OutLineHCompound is a hidden line, not a dropped sixth category."""
    assert ('hidden_sharp', 'OutLineHCompound') in _OCC_CATEGORIES
    assert ('hidden_sharp', 'HCompound') in _OCC_CATEGORIES
    assert ('visible_outline', 'OutLineVCompound') in _OCC_CATEGORIES
    dests = [name for name, method in _OCC_CATEGORIES
             if method == 'OutLineHCompound']
    assert dests == ['hidden_sharp']
    assert 'hidden_outline' not in {name for name, _ in _OCC_CATEGORIES}


def test_hlr_still_drops_curves_and_isolines():
    methods = {method for _, method in _OCC_CATEGORIES}
    assert 'RgNLineVCompound' not in methods
    assert 'RgNLineHCompound' not in methods
    assert 'IsoLineVCompound' not in methods
    assert 'IsoLineHCompound' not in methods


class _BoomHlr:
    """HLRBRep_HLRToShape stand-in whose OutLineVCompound raises."""

    def OutLineVCompound(self):
        raise RuntimeError('simulated pythonocc API break')


class _MissingHlr:
    """No category methods at all."""


def test_polylines_for_category_logs_a_raised_category(caplog):
    """#3972: a category raise must not stay silent, and must not
    abort the drawing. The rest of the view is still usable."""
    with caplog.at_level('WARNING', logger='kenforma.drawing.view._hidden_line'):
        got = _polylines_for_category(_BoomHlr(), 'OutLineVCompound', 8)
    assert got == []
    assert 'OutLineVCompound' in caplog.text
    assert 'simulated pythonocc API break' in caplog.text


def test_polylines_for_category_logs_a_missing_category(caplog):
    with caplog.at_level('WARNING', logger='kenforma.drawing.view._hidden_line'):
        got = _polylines_for_category(_MissingHlr(), 'OutLineVCompound', 8)
    assert got == []
    assert 'OutLineVCompound' in caplog.text


class _NF:
    def __init__(self, identifier):
        self.identifier = identifier


def test_hidden_generators_prefer_the_hole_over_the_planar_face():
    """Andrew #3488 r4: both generators bind to ``.bore``, not Bar.side_2."""
    hole = _NF('Hole.bore')
    plane = _NF('Bar.side_2')
    silhouette = [(219.0, 0.0), (219.0, 10.0)]
    seam = [(231.0, 0.0), (231.0, 10.0)]
    rim = [(219.0, 0.0), (231.0, 0.0)]
    bboxes = [
        (plane, 0.0, 0.0, 250.0, 10.0, 125.0, 5.0, False),
        (hole, 219.0, 0.0, 231.0, 10.0, 225.0, 5.0, True, (0.0, 1.0)),
    ]
    for pl in (silhouette, seam):
        assert _bin_polyline_to_face(
            pl, bboxes, prefer_facing=False) is plane
        assert _bin_polyline_to_face(
            pl, bboxes, prefer_facing=False, prefer_hole_bore=True) is hole
    # A circular rim is elongated across the axis — keep the plane.
    assert _bin_polyline_to_face(
        rim, bboxes, prefer_facing=False, prefer_hole_bore=True) is plane
