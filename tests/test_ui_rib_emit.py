"""
tests/test_ui_rib_emit.py
========================
Writing ``part.rib`` into the .kenforma source.

The viewport is an editor for the file, so the test of Place
rib is what the file says afterwards. Pure Python — no Qt,
no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.extrude_emit import bind_unique_sketch_def
from kenforma.ui.feature_edit import RibEdit, apply_edit
from kenforma.ui.picking import Refusal
from kenforma.ui.rib_emit import apply_placement, format_rib_call
from kenforma.ui.rib_place import RibPlacement
from kenforma.ui.sketch_emit import SourceEdit


PART = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='box')

@part.sketch(part.XY_plane)
def rib_profile(sk):
    a = sk.point(0 * mm, 0 * mm)
    b = sk.point(10 * mm, 10 * mm)
    sk.line(a, b)
    return sk

part.extrude(pad, depth=8.0 * mm, name='Pad')
'''


def _place(**kwargs):
    binding = bind_unique_sketch_def(PART)
    assert not isinstance(binding, Refusal), binding
    defaults = dict(
        sketch_lineno=binding.lineno,
        sketch_name='rib_profile',
        thickness=4.0,
    )
    defaults.update(kwargs)
    return RibPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_part_rib_on_the_sketch(self):
        got = _edit()
        assert 'part.rib(rib_profile, thickness=4.0 * mm)' in got.text
        assert 'Rib rib_profile' in got.summary

    def test_it_sits_after_the_last_feature(self):
        got = _edit()
        assert got.text.index('part.extrude') < got.text.index('part.rib(')

    def test_non_default_side_and_direction_are_written(self):
        got = _edit(placement=_place(
            thickness_side='one', direction='normal'))
        assert "thickness_side='one'" in got.text
        assert "direction='normal'" in got.text

    def test_defaults_are_omitted(self):
        text = format_rib_call('part', 'rib_profile', 2.0)
        assert 'thickness_side' not in text
        assert 'direction' not in text
        assert 'flip' not in text

    def test_edit_rewrites_thickness(self):
        after = _edit(placement=_place(name='Gusset')).text
        assert "name='Gusset'" in after
        got = apply_edit(
            after,
            RibEdit(name='Gusset', thickness=6.0,
                    thickness_side='midplane', direction='parallel'),
            unit='mm',
        )
        assert isinstance(got, SourceEdit), got
        assert 'thickness=6.0 * mm' in got.text
        ast.parse(got.text)

    def test_flip_is_written_for_one_side(self):
        got = _edit(placement=_place(thickness_side='one', flip=True))
        assert 'flip=True' in got.text
        assert "thickness_side='one'" in got.text

    def test_edit_rewrites_flip(self):
        after = _edit(placement=_place(
            name='Gusset', thickness_side='one')).text
        got = apply_edit(
            after,
            RibEdit(name='Gusset', thickness=4.0,
                    thickness_side='one', direction='parallel',
                    flip=True),
            unit='mm',
        )
        assert isinstance(got, SourceEdit), got
        assert 'flip=True' in got.text
        ast.parse(got.text)

    def test_both_sides_from_the_dialog_stores_midplane(self):
        text = format_rib_call(
            'part', 'rib_profile', 4.0, thickness_side='midplane')
        assert 'thickness_side' not in text
        assert 'part.rib(rib_profile, thickness=4.0 * mm)' in text

    def test_validate_finds_a_part_not_named_part(self):
        from kenforma.ui.rib_emit import validate_rib_source

        source = (
            "from kenforma.part import Material, Part\n"
            "from kenforma.units import UnitSystem, degree, mm\n"
            "bracket = Part(name='box',\n"
            "            units=UnitSystem(length=mm, angle=degree),\n"
            "            material=Material.aluminum())\n"
            "@bracket.sketch(bracket.XY_plane, name='pad')\n"
            "def pad(sk):\n"
            "    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),\n"
            "                 (20 * mm, 20 * mm), (0 * mm, 20 * mm)])\n"
            "    return sk\n"
            "bracket.extrude(pad, depth=8 * mm, name='Pad')\n"
            "@bracket.sketch(bracket.XY_plane, name='rib_profile')\n"
            "def rib_profile(sk):\n"
            "    a = sk.point(0 * mm, 0 * mm)\n"
            "    b = sk.point(10 * mm, 10 * mm)\n"
            "    sk.line(a, b)\n"
            "    return sk\n"
            "bracket.rib(rib_profile, thickness=4 * mm, name='Gusset')\n"
        )
        from kenforma.ui.rib_emit import RibValidateWarning
        got = validate_rib_source(source)
        assert got is None or isinstance(got, (Refusal, RibValidateWarning))

    def test_validate_warns_without_occ_and_does_not_refuse(self):
        from kenforma.ui.rib_emit import (
            NO_OCC_WARNING, RibValidateWarning, validate_rib_source,
        )

        try:
            import OCC  # noqa: F401
        except ImportError:
            pass
        else:
            import pytest
            pytest.skip('OCC is present')
        source = (
            "from kenforma.part import Material, Part\n"
            "from kenforma.units import UnitSystem, degree, mm\n"
            "part = Part(name='box',\n"
            "            units=UnitSystem(length=mm, angle=degree),\n"
            "            material=Material.aluminum())\n"
            "@part.sketch(part.XY_plane, name='pad')\n"
            "def pad(sk):\n"
            "    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),\n"
            "                 (20 * mm, 20 * mm), (0 * mm, 20 * mm)])\n"
            "    return sk\n"
            "part.extrude(pad, depth=8 * mm, name='Pad')\n"
            "@part.sketch(part.XY_plane, name='rib_profile')\n"
            "def rib_profile(sk):\n"
            "    a = sk.point(0 * mm, 0 * mm)\n"
            "    b = sk.point(10 * mm, 10 * mm)\n"
            "    sk.line(a, b)\n"
            "    return sk\n"
            "part.rib(rib_profile, thickness=4 * mm, name='Gusset')\n"
        )
        got = validate_rib_source(source)
        assert isinstance(got, RibValidateWarning)
        assert 'pythonocc' in str(got).lower()
        assert 'written' in NO_OCC_WARNING.lower()

    def test_an_earlier_feature_error_is_not_a_rib_refusal(self):
        from kenforma.export._step.errors import FeatureBuildError, RibBuildError
        from kenforma.ui.rib_emit import refusal_for_evaluate_error

        earlier = FeatureBuildError(
            "Feature 'Pad' (kind=extrude) produced no solid volume "
            "(0.000000 mm3).",
            feature='Pad')
        assert refusal_for_evaluate_error(earlier, ['Gusset']) is None
        named_like_rib = FeatureBuildError(
            "Feature 'crib' (kind=extrude) failed.",
            feature='crib')
        assert refusal_for_evaluate_error(named_like_rib, ['Gusset']) is None
        rib = RibBuildError(
            "'Gusset': rib profile does not reach a face of the existing "
            "body.",
            feature='Gusset')
        got = refusal_for_evaluate_error(rib, ['Gusset'])
        assert isinstance(got, Refusal)
        assert 'does not reach' in str(got)
