"""Tests for Sketch Segments tool (lines, arcs & circles)."""

from __future__ import annotations

import json
import math

import pytest

from kenforma.sketch import Sketch
from kenforma.sketch.segments import sketch_segment
from kenforma.units import degree, mm


def test_divide_line_into_equal_segments_and_points() -> None:
    sk = Sketch("line_div")
    p0 = sk.point(0.0 * mm, 0.0 * mm)
    p1 = sk.point(100.0 * mm, 0.0 * mm)
    line = sk.line(p0, p1)

    res = sketch_segment(sk, line, count=4, mode="segments", add_equal_constraints=True)
    assert res.source_kind == "line"
    assert len(res.points) == 3
    assert len(res.segments) == 4
    assert res.equal_constraints_added == 3
    assert res.segment_length_mm == pytest.approx(25.0)
    assert float(res.points[1].x) * 1000.0 == pytest.approx(50.0)
    assert '"count": 4' in json.dumps(res.to_dict())

    res_pts = sketch_segment(sk, line, count=5, mode="points")
    assert len(res_pts.points) == 4
    assert len(res_pts.segments) == 0
    assert res_pts.equal_constraints_added == 0


def test_divide_arc_and_circle() -> None:
    sk = Sketch("curve_div")
    c = sk.point(10.0 * mm, 20.0 * mm)
    arc = sk.arc(c, 40.0 * mm, 0.0 * degree, 90.0 * degree)
    res_arc = sketch_segment(sk, arc, count=3, mode="segments")
    assert len(res_arc.points) == 2
    assert len(res_arc.segments) == 3
    assert res_arc.equal_constraints_added == 2
    assert res_arc.segment_length_mm == pytest.approx(40.0 * math.radians(30.0))

    circ = sk.circle(c, 30.0 * mm)
    res_circ = sketch_segment(sk, circ, count=6, mode="segments")
    assert len(res_circ.points) == 6
    assert len(res_circ.segments) == 6
    assert res_circ.equal_constraints_added == 5
    assert res_circ.segment_length_mm == pytest.approx(30.0 * math.radians(60.0))


def test_segment_validation() -> None:
    sk = Sketch("bad")
    p = sk.point(0.0 * mm, 0.0 * mm)
    line = sk.line(p, sk.point(10.0 * mm, 0.0 * mm))
    with pytest.raises(ValueError):
        sketch_segment(sk, line, count=1)
    with pytest.raises(ValueError):
        sketch_segment(sk, line, count=3, mode="invalid")
    with pytest.raises(TypeError):
        sketch_segment(sk, p, count=3)  # type: ignore[arg-type]
