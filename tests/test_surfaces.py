"""
tests/test_surfaces.py
======================
Part.surface_extrude / knit / replace_face register features, refuse
bad inputs, and survive undo / pickle / .kenforma load. B-rep volume
is ``tests/test_surfaces_occ.py``.
"""

from __future__ import annotations

import pickle
import textwrap

import pytest

from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
from kenforma.part import Material, Part
from kenforma.part.surfaces import (
    BODY_KIND_SOLID,
    BODY_KIND_SURFACE,
    DEFAULT_KNIT_TOLERANCE_SI,
    KNIT_MANY_SHELLS,
    KNIT_NOT_A_LIST,
    KNIT_OPEN_SOLID,
    KNIT_STRAY_FACES,
    KNIT_VIEWPORT_UNAVAILABLE,
    MASS_PROPERTIES_SURFACE_BODY,
    MASS_PROPERTIES_SURFACE_BODY_CODE,
    NO_SURFACES,
    NONPOSITIVE_DEPTH,
    REPLACE_FACE_VIEWPORT_UNAVAILABLE,
    REPLACE_MANY_KEEPERS,
    REPLACE_NO_ADJACENT,
    REPLACE_NO_SEPARATE,
    SURFACE_EXTRUDE_VIEWPORT_UNAVAILABLE,
)
from kenforma.units import UnitSystem, degree, execute_kenforma_source, mm


def _surface_line_part():
    part = Part(
        name='sheet',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='edge')
    def edge(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (10 * mm, 0 * mm)],
            closed=False,
            name='span',
        )
        return sk

    return part, edge


class TestTheUnbuiltKindsLeaveSurfacesOut:

    def test_the_three_kinds_are_not_in_it(self):
        assert 'surface_extrude' not in UNBUILT_FEATURE_KINDS
        assert 'knit' not in UNBUILT_FEATURE_KINDS
        assert 'replace_face' not in UNBUILT_FEATURE_KINDS

    def test_the_evaluator_handles_them_before_the_stub_branch(self):
        from kenforma.features import get_feature
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        assert 'plugin_spec.occ_eval' in source
        assert get_feature('surface_extrude').occ_eval == 'kenforma.export._step.surfaces:build_surface_extrude'
        assert get_feature('knit').occ_eval == 'kenforma.export._step.surfaces:build_knit'
        assert get_feature('replace_face').occ_eval == 'kenforma.export._step.surfaces:build_replace_face'
        assert 'def build_surface_extrude(' in source
        assert 'def build_knit(' in source
        assert 'def build_replace_face(' in source


class TestPartSurfaceExtrude:

    def test_it_registers_the_feature(self):
        part, edge = _surface_line_part()
        node = part.surface_extrude(edge, depth=10 * mm, name='Wall')
        assert node.kind == 'surface_extrude'
        assert node.params['sketch'] == 'edge'
        assert node.params['depth_si'] == pytest.approx(0.010)
        assert node.params['body_kind'] == BODY_KIND_SURFACE
        assert part.get_feature('Wall') is node

    def test_auto_name_is_surface1(self):
        part, edge = _surface_line_part()
        node = part.surface_extrude(edge, depth=10 * mm)
        assert node.name == 'Surface1'

    def test_a_bare_float_depth_is_refused(self):
        part, edge = _surface_line_part()
        with pytest.raises(TypeError, match='Quantity'):
            part.surface_extrude(edge, depth=10.0)

    def test_a_nonpositive_depth_is_refused(self):
        part, edge = _surface_line_part()
        with pytest.raises(ValueError) as exc:
            part.surface_extrude(edge, depth=0 * mm)
        assert str(exc.value) == NONPOSITIVE_DEPTH


class TestPartKnit:

    def test_it_registers_the_feature(self):
        part, edge = _surface_line_part()
        wall = part.surface_extrude(edge, depth=10 * mm, name='Wall')
        node = part.knit([wall], solid=True, name='Box')
        assert node.kind == 'knit'
        assert node.params['surfaces'] == ['Wall']
        assert node.params['solid'] is True
        assert node.params['body_kind'] == BODY_KIND_SOLID
        assert node.params['tolerance_si'] == pytest.approx(
            DEFAULT_KNIT_TOLERANCE_SI)
        assert part.get_feature('Box') is node

    def test_empty_list_is_refused(self):
        part, _edge = _surface_line_part()
        with pytest.raises(ValueError) as exc:
            part.knit([], solid=True)
        assert str(exc.value) == NO_SURFACES

    def test_a_bare_feature_is_refused(self):
        part, edge = _surface_line_part()
        wall = part.surface_extrude(edge, depth=10 * mm, name='Wall')
        with pytest.raises(TypeError) as exc:
            part.knit(wall)
        assert str(exc.value) == KNIT_NOT_A_LIST


class TestPartReplaceFace:

    def test_it_registers_the_feature(self):
        part = Part(
            name='block',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        part.extrude(outline, depth=10 * mm, name='Boss')

        @part.sketch(part.offset_plane(part.XY_plane, 8 * mm), name='cut')
        def cut(sk):
            sk.polyline(
                [(0 * mm, 0 * mm), (10 * mm, 0 * mm)],
                closed=False,
                name='span',
            )
            return sk

        cutter = part.surface_extrude(cut, depth=10 * mm, name='Cutter')
        node = part.replace_face('Boss.top', cutter, name='Trim')
        assert node.kind == 'replace_face'
        assert node.params['face'] == 'Boss.top'
        assert node.params['surface'] == 'Cutter'
        assert part.get_feature('Trim') is node


class TestSurfacesUndoAndRoundTrip:

    def test_undo_removes_the_features(self):
        part, edge = _surface_line_part()
        part.surface_extrude(edge, depth=10 * mm, name='Wall')
        part.knit(['Wall'], name='Sewn')
        assert part.get_feature('Sewn') is not None
        assert part.undo()
        assert part.get_feature('Sewn') is None
        assert part.get_feature('Wall') is not None
        assert part.undo()
        assert part.get_feature('Wall') is None

    def test_pickle_round_trip_keeps_params(self):
        part, edge = _surface_line_part()
        part.surface_extrude(edge, depth=10 * mm, name='Wall')
        part.knit(['Wall'], solid=False, name='Sewn')
        restored = pickle.loads(pickle.dumps(part))
        wall = restored.get_feature('Wall')
        assert wall.kind == 'surface_extrude'
        assert wall.params['body_kind'] == BODY_KIND_SURFACE
        sewn = restored.get_feature('Sewn')
        assert sewn.kind == 'knit'
        assert sewn.params['surfaces'] == ['Wall']

    def test_format_save_load_round_trip(self):
        source = textwrap.dedent('''\
            from kenforma.part import Material, Part
            from kenforma.units import UnitSystem, mm

            part = Part(
                name='sheet',
                units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(),
            )

            @part.sketch(part.XY_plane)
            def edge(sk):
                sk.polyline(
                    [(0 * mm, 0 * mm), (10 * mm, 0 * mm)],
                    closed=False,
                    name='span',
                )
                return sk

            part.surface_extrude(edge, depth=10 * mm, name='Wall')
            part.knit(['Wall'], solid=False, name='Sewn')
        ''')
        loaded = execute_kenforma_source(source)['part']
        node = loaded.get_feature('Sewn')
        assert node.kind == 'knit'
        assert node.params['surfaces'] == ['Wall']
        again = execute_kenforma_source(source)['part']
        assert again.get_feature('Sewn').params == node.params
        assert again.get_feature('Wall').params == (
            loaded.get_feature('Wall').params)


class TestSurfacesViewportAndPropagation:

    def test_viewport_leaves_them_undrawn(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        part, edge = _surface_line_part()
        part.surface_extrude(edge, depth=10 * mm, name='Wall')
        part.knit(['Wall'], name='Sewn')
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        assert 'Wall' in compiler._viewport_omissions
        assert 'Sewn' in compiler._viewport_omissions
        reasons = {
            item[0]: item[2] for item in compiler.last_undrawn
            if item[0] in ('Wall', 'Sewn')
        }
        assert reasons['Wall'] == SURFACE_EXTRUDE_VIEWPORT_UNAVAILABLE
        assert reasons['Sewn'] == KNIT_VIEWPORT_UNAVAILABLE

    def test_replace_face_viewport_sentence_is_published(self):
        assert REPLACE_FACE_VIEWPORT_UNAVAILABLE == (
            'Replace face built; viewport preview unavailable for this body')

    def test_mass_properties_sentence_is_published(self):
        assert MASS_PROPERTIES_SURFACE_BODY_CODE == 'surface_body'
        assert MASS_PROPERTIES_SURFACE_BODY == (
            'Mass properties need a solid body; this part is a surface body.'
        )

    def test_replace_face_separate_sentence_is_published(self):
        assert REPLACE_NO_SEPARATE == (
            "'{name}': replace_face {old!r} with {new!r} does not separate "
            "the old face. The replacement surface must cover it, not "
            "only touch or partially cross it."
        )

    def test_knit_many_shells_sentence_is_published(self):
        assert KNIT_MANY_SHELLS == (
            "'{name}': knit(solid=True) needs exactly one closed shell. "
            "The sewn surfaces formed {n} closed shells."
        )
        assert KNIT_OPEN_SOLID == (
            "'{name}': knit(solid=True) needs a closed shell. "
            "The sewn surfaces are open."
        )
        assert KNIT_STRAY_FACES == (
            "'{name}': knit(solid=True) needs exactly one closed shell. "
            "Loose faces or open sheets were left over."
        )

    def test_replace_face_adjacent_sentence_is_published(self):
        assert REPLACE_NO_ADJACENT == (
            "'{name}': replace_face {old!r} with {new!r} does not meet "
            "the old face's neighbouring sides. The cut must sit against "
            "that face, not a distant piece of the solid."
        )

    def test_replace_face_many_keepers_sentence_is_published(self):
        assert REPLACE_MANY_KEEPERS == (
            "'{name}': replace_face {old!r} with {new!r} leaves more than "
            "one solid piece. The cut must keep a single body."
        )

    def test_propagate_surface_extrude_names_side_0(self):
        from kenforma.geometry._propagation import propagate_all

        part, edge = _surface_line_part()
        part.surface_extrude(edge, depth=10 * mm, name='Wall')
        registry = propagate_all(part)
        assert registry.find('Wall.side_0') is not None
