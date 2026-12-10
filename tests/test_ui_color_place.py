"""
tests/test_ui_color_place.py
============================
The Paint-this-face payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``ColorPlacement``;
``color_emit`` turns it into a ``part.named_face(...).set_color``
insertion. What is here is the record and its refusals — a named
face is required, and the colour is a 6-digit hex.
"""

from __future__ import annotations

import pytest

from kenforma.ui.color_place import (
    DEFAULT_HEX, ColorPlacement, normalize_hex, rgb_to_hex,
)


class TestTheRecord:

    def test_it_keeps_a_named_face_and_hex(self):
        got = ColorPlacement(face='Boss.top', hex='#cc3333')
        assert got.face == 'Boss.top'
        assert got.hex == '#cc3333'
        assert got.rgb == pytest.approx((204 / 255, 51 / 255, 51 / 255))

    def test_it_defaults_to_the_mid_blue(self):
        got = ColorPlacement(face='Box.top')
        assert got.hex == DEFAULT_HEX

    def test_it_accepts_hex_without_hash(self):
        got = ColorPlacement(face='Box.top', hex='00FF00')
        assert got.hex == '#00ff00'

    def test_it_accepts_an_rgb_triple(self):
        got = ColorPlacement(face='Box.top', hex=(1.0, 0.0, 0.0))
        assert got.hex == '#ff0000'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ColorPlacement(face='', hex='#3366cc')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ColorPlacement(face='   ')

    def test_bad_hex(self):
        with pytest.raises(ValueError, match='hex'):
            ColorPlacement(face='Box.top', hex='red')

    def test_short_hex(self):
        with pytest.raises(ValueError, match='hex'):
            ColorPlacement(face='Box.top', hex='#fff')


class TestNormalize:

    def test_hash_six(self):
        assert normalize_hex('#3366CC') == '#3366cc'

    def test_rgb_round_trip(self):
        assert normalize_hex((0.2, 0.4, 0.8)) == rgb_to_hex((0.2, 0.4, 0.8))
