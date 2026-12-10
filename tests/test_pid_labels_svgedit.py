# SPDX-License-Identifier: AGPL-3.0-only
"""svgedit: start-tag index and edits by (element name, nth)."""

from __future__ import annotations

import pytest

from kenforma.pid.layoutopt import svgedit

SVG = (
    '<?xml version="1.0"?>\n<!DOCTYPE svg>\n'
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
    '<!-- <text x="0">not an element</text> -->'
    '<style><![CDATA[ text { fill: black } <line/> ]]></style>'
    '<g data-view="1"><line x1="1" y1="2" x2="3" y2="4" data-note="a > b"/>'
    '<text x="10" y="20" data-role="label">A&gt;B<tspan x="10" y="30">C</tspan></text>'
    "<text x='5.5' y='6'>D</text>"
    '<polyline points="0,0 10,0 10,10"/></g></svg>'
)


def test_index_finds_every_start_tag_in_document_order():
    idx = svgedit.index(SVG)
    assert sorted(k for k in idx) == [
        ('g', 0), ('line', 0), ('polyline', 0), ('style', 0), ('svg', 0), ('text', 0), ('text', 1), ('tspan', 0),
    ]
    start, end = idx[('line', 0)]
    assert SVG[start:end].endswith('data-note="a > b"/>')
    start, end = idx[('text', 1)]
    assert SVG[start:end] == "<text x='5.5' y='6'>"
    assert svgedit.counts(SVG) == {'g': 1, 'line': 1, 'polyline': 1, 'style': 1, 'svg': 1, 'text': 2, 'tspan': 1}


def test_apply_round_trip_is_identity():
    edits = {key: (lambda tag: tag) for key in svgedit.index(SVG)}
    assert svgedit.apply(SVG, edits) == SVG
    assert svgedit.apply(SVG, {}) == SVG


def test_shift_edits_only_the_addressed_tags():
    out = svgedit.apply(SVG, {
        ('text', 0): svgedit.shift(2.0, -1.5),
        ('tspan', 0): svgedit.shift(2.0, -1.5),
        ('text', 1): svgedit.shift(0.25, 0.0),
        ('line', 0): svgedit.shift(1.0, 1.0, 'x2', 'y2'),
    })
    a, b = svgedit.index(SVG), svgedit.index(out)
    assert set(a) == set(b)
    changed = {k for k in a if SVG[slice(*a[k])] != out[slice(*b[k])]}
    assert changed == {('text', 0), ('tspan', 0), ('text', 1), ('line', 0)}
    assert '<text x="12" y="18.5" data-role="label">' in out
    assert '<tspan x="12" y="28.5">' in out
    assert 'x="5.75"' in out
    assert 'x2="4" y2="5"' in out
    # text between tags is untouched
    strip = __import__('re').compile(r'<[^!?][^>]*>')
    assert strip.sub('', SVG.replace('a > b', '')) == strip.sub('', out.replace('a > b', ''))


def test_helpers():
    tag = '<polyline points="0,0 10,0 10,10"/>'
    assert svgedit.shift_points(tag, 1, 2) == '<polyline points="1,2 11,2 11,12"/>'
    assert svgedit.set_attr('<text x="1">', 'data-x', 'q') == '<text x="1" data-x="q">'
    assert svgedit.set_attr('<line x1="1"/>', 'x1', '2') == '<line x1="2"/>'
    assert svgedit.get_attr("<text y='3'>", 'y') == '3'
    assert svgedit.shift_attr('<text>', 'x', 5) == '<text>'
    assert svgedit.fmt(-0.0001) == '0'
    assert svgedit.compose(svgedit.shift(1, 0), svgedit.shift(1, 0))('<text x="0" y="0">') == '<text x="2" y="0">'


def test_apply_refuses_edits_that_change_the_element():
    with pytest.raises(ValueError):
        svgedit.apply(SVG, {('line', 0): lambda tag: '<rect x="0"/>'})
    with pytest.raises(ValueError):
        svgedit.apply(SVG, {('text', 1): lambda tag: tag + '<text>'})
    with pytest.raises(KeyError):
        svgedit.apply(SVG, {('circle', 0): lambda tag: tag})
