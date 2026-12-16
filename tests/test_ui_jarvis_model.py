"""
tests/test_ui_jarvis_model.py
=============================
JARVIS chrome adapter: named-tool invoke and look-loop fixture replay
without Qt, without a planner, without exec.

See ``docs/jarvis-tool-loop-2026-09-13.md`` §8.

Run with:
    pytest tests/test_ui_jarvis_model.py -v
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from kenforma.ai import cad_tool_registry
from kenforma.assembly import Assembly, PartInstance
from kenforma.part import Material, Part
from kenforma.runner import Classification
from kenforma.ui.jarvis_model import (
    DEFAULT_TOOL,
    OFFLINE_BANNER,
    FixtureRunResult,
    ToolInvokeResult,
    format_result,
    invented_constrain_after_centered,
    invoke_named_tool,
    listed_look_loop_fixtures,
    listed_named_tools,
    parse_tool_arguments,
    run_look_loop_fixture,
    sandbox_part,
)
from kenforma.units import UnitSystem, mm


MODEL_PATH = Path('kenforma/ui/jarvis_model.py')
PANEL_PATH = Path('kenforma/ui/jarvis_panel.py')


def _classified_part() -> Part:
    part = Part(
        units=UnitSystem('mm', 'degree'),
        name='classified_sandbox',
        material=Material.steel(),
    )
    part._classification = Classification.CLASSIFIED
    return part


class TestOfflineContract:

    def test_banner_refuses_to_claim_a_planner(self):
        assert 'No live LLM' in OFFLINE_BANNER
        assert 'No exec' in OFFLINE_BANNER
        assert 'Sandbox' in OFFLINE_BANNER

    def test_default_tool_is_inspect_only(self):
        info = {t.name: t for t in listed_named_tools()}
        assert DEFAULT_TOOL in info
        assert info[DEFAULT_TOOL].mutates is False

    def test_source_does_not_touch_policy_or_the_planner(self):
        source = MODEL_PATH.read_text(encoding='utf-8')
        assert 'from kenforma.ai._policy' not in source
        assert 'import kenforma.ai._policy' not in source
        assert 'from kenforma.ai._loop import' not in source
        assert 'from kenforma.ai._registry import' not in source
        assert 'get_provider(' not in source
        assert 'ToolLoop(' not in source
        assert 'ensure_tier_available(' not in source
        # A literal exec() call would be the thing this hook exists to
        # avoid. The word appears in the refuse-by-name path.
        assert 'exec(' not in source

    def test_panel_source_does_not_touch_policy_or_the_planner(self):
        source = PANEL_PATH.read_text(encoding='utf-8')
        assert 'from kenforma.ai._policy' not in source
        assert 'from kenforma.ai._loop import' not in source
        assert 'get_provider(' not in source
        assert 'ToolLoop(' not in source
        assert 'exec(' not in source


class TestLists:

    def test_named_tools_match_the_cad_registry(self):
        names = tuple(t.name for t in listed_named_tools())
        assert names == cad_tool_registry().names()
        assert 'list_features' in names
        assert 'mate_coincident' in names
        assert 'mate_coaxial' in names
        assert 'mate_perpendicular' in names
        assert 'mate_tangent' in names
        assert 'mate_fixed' in names
        assert 'mate_aligned' in names
        assert 'mate_hinge' in names
        assert 'mate_midplane' in names
        assert 'constrain_coincident' in names
        assert 'constrain_horizontal' in names
        assert 'constrain_vertical' in names
        assert 'constrain_parallel' in names
        assert 'constrain_perpendicular' in names
        assert 'constrain_equal' in names
        assert 'constrain_midpoint' in names
        assert 'constrain_concentric' in names
        assert 'constrain_distance' in names
        assert 'constrain_length' in names
        assert 'constrain_angle' in names
        assert 'constrain_radius' in names
        assert 'constrain_tangent' in names
        assert 'constrain_on_curve' in names
        assert 'constrain_horizontally_symmetric' in names
        assert 'constrain_vertically_symmetric' in names
        assert 'constrain_equal_angle' in names
        assert 'constrain_equal_point_line_distance' in names
        assert 'constrain_length_ratio' in names
        assert 'constrain_length_difference' in names
        assert 'constrain_fixed_point' in names
        assert 'constrain_above' in names
        assert 'constrain_left_of' in names
        assert 'constrain_taller' in names
        assert 'constrain_inside' in names
        assert 'constrain_centered' in names
        assert 'constrain_symmetric' in names
        assert 'suppress_feature' in names
        invented = invented_constrain_after_centered()
        assert invented
        assert not any(name in names for name in invented)
        assert 'exec' not in names
        assert 'create_kenforma_file' not in names

    def test_shipped_fixture_is_the_repair_story(self):
        fixtures = listed_look_loop_fixtures()
        # Same trio ``tests/test_ai_look_loop.py`` already pins: the
        # IterCAD part story, the #605 mates story, and coincident /
        # coaxial flush.
        assert [f.id for f in fixtures] == [
            'block_then_hole_repair',
            'stack_then_flush_repair',
            'stack_then_mates_repair',
        ]
        assert fixtures[0].n_edits >= 2
        assert fixtures[1].n_edits >= 2
        assert fixtures[2].n_edits >= 2


class TestParseArguments:

    def test_empty_is_an_object(self):
        assert parse_tool_arguments(None) == {}
        assert parse_tool_arguments('') == {}
        assert parse_tool_arguments('   ') == {}
        assert parse_tool_arguments('{}') == {}

    def test_dict_is_copied(self):
        raw = {'name': 'Block'}
        parsed = parse_tool_arguments(raw)
        assert parsed == raw
        parsed['name'] = 'other'
        assert raw['name'] == 'Block'

    def test_json_object(self):
        assert parse_tool_arguments('{"name": "Block"}') == {'name': 'Block'}

    def test_json_array_is_refused(self):
        try:
            parse_tool_arguments('[1]')
        except ValueError as exc:
            assert 'JSON object' in str(exc)
        else:
            raise AssertionError('expected ValueError')

    def test_broken_json_is_refused(self):
        try:
            parse_tool_arguments('{')
        except ValueError as exc:
            assert 'not JSON' in str(exc)
        else:
            raise AssertionError('expected ValueError')


class TestInvokeNamedTool:

    def test_list_features_on_a_sandbox(self):
        result = invoke_named_tool('list_features', {})
        assert isinstance(result, ToolInvokeResult)
        assert result.ok is True
        assert result.tool == 'list_features'
        assert result.output['n_features'] == 0
        assert result.inspect['n_features'] == 0
        assert result.error is None

    def test_exec_is_refused_by_name(self):
        result = invoke_named_tool('exec', {'code': '1 + 1'})
        assert result.ok is False
        assert 'exec is not a named CAD tool' in (result.error or '')
        assert result.output is None

    def test_unknown_tool_is_in_band(self):
        result = invoke_named_tool('no_such_tool', {})
        assert result.ok is False
        assert 'Unknown CAD tool' in (result.error or '')

    def test_broken_arguments_are_in_band(self):
        result = invoke_named_tool('list_features', '{')
        assert result.ok is False
        assert 'not JSON' in (result.error or '')

    def test_empty_tool_name_is_in_band(self):
        result = invoke_named_tool('', {})
        assert result.ok is False
        assert 'No named tool' in (result.error or '')

    def test_suppress_feature_toggles_the_inspect_flag(self):
        part = sandbox_part(name='suppress_sandbox')
        created = invoke_named_tool(
            'create_sketch',
            {'name': 'profile', 'plane': 'xy'},
            part=part,
        )
        assert created.ok is True
        result = invoke_named_tool(
            'suppress_feature',
            {'feature': 'profile'},
            part=part,
        )
        assert result.ok is True
        assert result.output['suppressed'] is True
        row = next(
            f for f in result.inspect['features'] if f['name'] == 'profile'
        )
        assert row['suppressed'] is True
        restored = invoke_named_tool(
            'suppress_feature',
            {'feature': 'profile', 'suppressed': False},
            part=part,
        )
        assert restored.ok is True
        assert restored.output['suppressed'] is False

    def test_mate_tangent_declares_on_an_injected_assembly(self):
        units = UnitSystem('mm', 'degree')
        assembly = Assembly(name='rest_sandbox', units=units)
        for name in ('plate', 'shaft'):
            assembly._instances.append(PartInstance(
                name=name,
                source_path=Path(f'{name}.kenforma'),
                part=None,
                units=units,
            ))
        shaft = next(i for i in assembly.instances if i.name == 'shaft')
        shaft.translate(0 * mm, 0 * mm, 8 * mm)
        result = invoke_named_tool(
            'mate_tangent',
            {
                'instance_a': 'plate',
                'face_a': '+Z',
                'instance_b': 'shaft',
                'axis_b': 'X',
                'radius': 8,
                'name': 'rest',
                'unit': 'mm',
            },
            part=assembly,
        )
        assert result.ok is True
        assert result.output['kind'] == 'tangent'
        assert result.output['radius_si'] == pytest.approx(0.008)
        assert result.output['residual'] == pytest.approx(0.0, abs=1e-12)
        assert result.inspect['n_mates'] == 1
        assert result.inspect['mates'][0]['kind'] == 'tangent'

    def test_mate_fixed_declares_on_an_injected_assembly(self):
        units = UnitSystem('mm', 'degree')
        assembly = Assembly(name='anchor_sandbox', units=units)
        for name in ('plate', 'shaft'):
            assembly._instances.append(PartInstance(
                name=name,
                source_path=Path(f'{name}.kenforma'),
                part=None,
                units=units,
            ))
        plate = next(i for i in assembly.instances if i.name == 'plate')
        plate.translate(10 * mm, 20 * mm, 30 * mm)
        result = invoke_named_tool(
            'mate_fixed',
            {'instance': 'plate', 'name': 'anchor'},
            part=assembly,
        )
        assert result.ok is True
        assert result.output['kind'] == 'fixed'
        assert result.output['instance'] == 'plate'
        assert result.output['residual'] == pytest.approx(0.0, abs=1e-12)
        assert result.inspect['n_mates'] == 1
        assert result.inspect['mates'][0]['kind'] == 'fixed'
        # Issue #89: mate_fixed preserves the instance's current pose by default
        assert float(plate.transform[0, 3]) == pytest.approx(0.01)
        assert float(plate.transform[2, 3]) == pytest.approx(0.03)

    def test_mate_aligned_declares_on_an_injected_assembly(self):
        units = UnitSystem('mm', 'degree')
        assembly = Assembly(name='along_sandbox', units=units)
        for name in ('fixed', 'free'):
            assembly._instances.append(PartInstance(
                name=name,
                source_path=Path(f'{name}.kenforma'),
                part=None,
                units=units,
            ))
        result = invoke_named_tool(
            'mate_aligned',
            {
                'instance_a': 'fixed',
                'axis_a': 'Z',
                'instance_b': 'free',
                'axis_b': 'Z',
                'name': 'along',
            },
            part=assembly,
        )
        assert result.ok is True
        assert result.output['kind'] == 'aligned'
        assert result.output['axis_a'] == 'Z'
        assert result.output['residual'] == pytest.approx(0.0, abs=1e-12)
        assert result.inspect['n_mates'] == 1
        assert result.inspect['mates'][0]['kind'] == 'aligned'

    def test_mate_hinge_declares_on_an_injected_assembly(self):
        units = UnitSystem('mm', 'degree')
        assembly = Assembly(name='nest_sandbox', units=units)
        for name in ('outer', 'inner'):
            assembly._instances.append(PartInstance(
                name=name,
                source_path=Path(f'{name}.kenforma'),
                part=None,
                units=units,
            ))
        result = invoke_named_tool(
            'mate_hinge',
            {
                'instance_a': 'outer',
                'face_a': '+Z',
                'instance_b': 'inner',
                'face_b': '+Z',
                'name': 'in',
            },
            part=assembly,
        )
        assert result.ok is True
        assert result.output['kind'] == 'hinge'
        assert result.output['face_a'] == '+Z'
        assert result.output['residual'] == pytest.approx(0.0, abs=1e-12)
        assert result.inspect['n_mates'] == 1
        assert result.inspect['mates'][0]['kind'] == 'hinge'

    def test_mate_midplane_declares_on_an_injected_assembly(self):
        units = UnitSystem('mm', 'degree')
        assembly = Assembly(name='center_sandbox', units=units)
        for name in ('plate', 'bracket'):
            assembly._instances.append(PartInstance(
                name=name,
                source_path=Path(f'{name}.kenforma'),
                part=None,
                units=units,
            ))
        result = invoke_named_tool(
            'mate_midplane',
            {
                'instance_a': 'plate',
                'face_a': '+X',
                'instance_b': 'bracket',
                'face_b': '+X',
                'name': 'cx',
            },
            part=assembly,
        )
        assert result.ok is True
        assert result.output['kind'] == 'midplane'
        assert result.output['face_a'] == '+X'
        assert result.output['residual'] == pytest.approx(0.0, abs=1e-12)
        assert result.inspect['n_mates'] == 1
        assert result.inspect['mates'][0]['kind'] == 'midplane'

    def test_constrain_coincident_declares_on_an_injected_part(self):
        part = sandbox_part(name='coincide_sandbox')
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'point',
                'name': 'a',
                'x': 0,
                'y': 0,
                'unit': 'mm',
            },
            part=part,
        )
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'point',
                'name': 'b',
                'x': 10,
                'y': 0,
                'unit': 'mm',
            },
            part=part,
        )
        result = invoke_named_tool(
            'constrain_coincident',
            {
                'sketch': 'profile',
                'entity_a': 'a',
                'entity_b': 'b',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'coincident'
        assert result.output['entity_a'] == 'a'
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'coincident'
        )

    def test_constrain_coincident_maps_origin_to_the_datum(self):
        """AI token ``origin`` is ``sk.origin``, not ``get_entity('origin')``.

        Fails on a head that routes the token through ``get_entity``
        (KR-A 5490977477): that path raises ORIGIN_BIND_REFUSAL.
        """
        part = sandbox_part(name='origin_coincide')
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'point',
                'name': 'A',
                'x': 10,
                'y': 4,
                'unit': 'mm',
            },
            part=part,
        )
        result = invoke_named_tool(
            'constrain_coincident',
            {
                'sketch': 'profile',
                'entity_a': 'A',
                'entity_b': 'origin',
            },
            part=part,
        )
        assert result.ok is True, result.error
        assert result.output['kind'] == 'coincident'
        assert result.output['entity_a'] == 'A'
        assert result.output['entity_b'] == 'origin'
        sketch = part.get_feature('profile').params['sketch']
        expr = sketch.constraints[0]
        assert expr.kind == 'coincident'
        assert expr.rhs is sketch.origin or expr.lhs is sketch.origin

    def test_constrain_horizontal_declares_on_an_injected_part(self):
        part = sandbox_part(name='horizontal_sandbox')
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'line',
                'name': 'edge',
                'x': 0,
                'y': 0,
                'x2': 10,
                'y2': 4,
                'unit': 'mm',
            },
            part=part,
        )
        result = invoke_named_tool(
            'constrain_horizontal',
            {
                'sketch': 'profile',
                'entity': 'edge',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'horizontal'
        assert result.output['entity'] == 'edge'
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'horizontal'
        )

    def test_constrain_vertical_declares_on_an_injected_part(self):
        part = sandbox_part(name='vertical_sandbox')
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'line',
                'name': 'edge',
                'x': 0,
                'y': 0,
                'x2': 4,
                'y2': 10,
                'unit': 'mm',
            },
            part=part,
        )
        result = invoke_named_tool(
            'constrain_vertical',
            {
                'sketch': 'profile',
                'entity': 'edge',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'vertical'
        assert result.output['entity'] == 'edge'
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'vertical'
        )

    def test_constrain_parallel_declares_on_an_injected_part(self):
        part = sandbox_part(name='parallel_sandbox')
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'line',
                'name': 'edge_a',
                'x': 0,
                'y': 0,
                'x2': 10,
                'y2': 4,
                'unit': 'mm',
            },
            part=part,
        )
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'line',
                'name': 'edge_b',
                'x': 0,
                'y': 8,
                'x2': 10,
                'y2': 14,
                'unit': 'mm',
            },
            part=part,
        )
        result = invoke_named_tool(
            'constrain_parallel',
            {
                'sketch': 'profile',
                'entity_a': 'edge_a',
                'entity_b': 'edge_b',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'parallel'
        assert result.output['entity_a'] == 'edge_a'
        assert result.output['entity_b'] == 'edge_b'
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'parallel'
        )

    def test_constrain_perpendicular_declares_on_an_injected_part(self):
        part = sandbox_part(name='perpendicular_sandbox')
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'line',
                'name': 'edge_a',
                'x': 0,
                'y': 0,
                'x2': 10,
                'y2': 0,
                'unit': 'mm',
            },
            part=part,
        )
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'line',
                'name': 'edge_b',
                'x': 0,
                'y': 0,
                'x2': 0,
                'y2': 10,
                'unit': 'mm',
            },
            part=part,
        )
        result = invoke_named_tool(
            'constrain_perpendicular',
            {
                'sketch': 'profile',
                'entity_a': 'edge_a',
                'entity_b': 'edge_b',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'perpendicular'
        assert result.output['entity_a'] == 'edge_a'
        assert result.output['entity_b'] == 'edge_b'
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'perpendicular'
        )

    def test_constrain_equal_declares_on_an_injected_part(self):
        part = sandbox_part(name='equal_sandbox')
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'line',
                'name': 'edge_a',
                'x': 0,
                'y': 0,
                'x2': 10,
                'y2': 0,
                'unit': 'mm',
            },
            part=part,
        )
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'line',
                'name': 'edge_b',
                'x': 0,
                'y': 0,
                'x2': 0,
                'y2': 6,
                'unit': 'mm',
            },
            part=part,
        )
        result = invoke_named_tool(
            'constrain_equal',
            {
                'sketch': 'profile',
                'entity_a': 'edge_a',
                'entity_b': 'edge_b',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'equal'
        assert result.output['entity_a'] == 'edge_a'
        assert result.output['entity_b'] == 'edge_b'
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'equal'
        )

    def test_constrain_midpoint_declares_on_an_injected_part(self):
        part = sandbox_part(name='midpoint_sandbox')
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'line',
                'name': 'edge',
                'x': 0,
                'y': 0,
                'x2': 10,
                'y2': 0,
                'unit': 'mm',
            },
            part=part,
        )
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'point',
                'name': 'mid',
                'x': 5,
                'y': 0,
                'unit': 'mm',
            },
            part=part,
        )
        result = invoke_named_tool(
            'constrain_midpoint',
            {
                'sketch': 'profile',
                'entity_a': 'mid',
                'entity_b': 'edge',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'midpoint'
        assert result.output['entity_a'] == 'mid'
        assert result.output['entity_b'] == 'edge'
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'midpoint'
        )

    def test_constrain_concentric_declares_on_an_injected_part(self):
        part = sandbox_part(name='concentric_sandbox')
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'circle',
                'name': 'inner',
                'cx': 0,
                'cy': 0,
                'radius': 4,
                'unit': 'mm',
            },
            part=part,
        )
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'circle',
                'name': 'outer',
                'cx': 2,
                'cy': 1,
                'radius': 8,
                'unit': 'mm',
            },
            part=part,
        )
        result = invoke_named_tool(
            'constrain_concentric',
            {
                'sketch': 'profile',
                'entity_a': 'inner',
                'entity_b': 'outer',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'concentric'
        assert result.output['entity_a'] == 'inner'
        assert result.output['entity_b'] == 'outer'
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'concentric'
        )

    def test_constrain_symmetric_declares_on_an_injected_part(self):
        part = sandbox_part(name='symmetric_sandbox')
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'point',
                'name': 'left',
                'x': -4,
                'y': 2,
                'unit': 'mm',
            },
            part=part,
        )
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'point',
                'name': 'right',
                'x': 4,
                'y': 2,
                'unit': 'mm',
            },
            part=part,
        )
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'line',
                'name': 'axis',
                'x': 0,
                'y': 0,
                'x2': 0,
                'y2': 10,
                'unit': 'mm',
            },
            part=part,
        )
        result = invoke_named_tool(
            'constrain_symmetric',
            {
                'sketch': 'profile',
                'entity_a': 'left',
                'entity_b': 'right',
                'about': 'axis',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'symmetric'
        assert result.output['entity_a'] == 'left'
        assert result.output['entity_b'] == 'right'
        assert result.output['about'] == 'axis'
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'symmetric'
        )

    def test_constrain_distance_declares_on_an_injected_part(self):
        part = sandbox_part(name='distance_sandbox')
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'point',
                'name': 'left',
                'x': 0,
                'y': 0,
                'unit': 'mm',
            },
            part=part,
        )
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'point',
                'name': 'right',
                'x': 8,
                'y': 0,
                'unit': 'mm',
            },
            part=part,
        )
        result = invoke_named_tool(
            'constrain_distance',
            {
                'sketch': 'profile',
                'entity_a': 'left',
                'entity_b': 'right',
                'distance': 8,
                'unit': 'mm',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'distance'
        assert result.output['entity_a'] == 'left'
        assert result.output['entity_b'] == 'right'
        assert result.output['distance_si'] == pytest.approx(0.008)
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'distance'
        )

    def test_constrain_length_declares_on_an_injected_part(self):
        part = sandbox_part(name='length_sandbox')
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'line',
                'name': 'edge',
                'x': 0,
                'y': 0,
                'x2': 8,
                'y2': 0,
                'unit': 'mm',
            },
            part=part,
        )
        result = invoke_named_tool(
            'constrain_length',
            {
                'sketch': 'profile',
                'entity': 'edge',
                'length': 8,
                'unit': 'mm',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'length'
        assert result.output['entity'] == 'edge'
        assert result.output['length_si'] == pytest.approx(0.008)
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'length'
        )

    def test_constrain_angle_declares_on_an_injected_part(self):
        part = sandbox_part(name='angle_sandbox')
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'line',
                'name': 'edge_a',
                'x': 0,
                'y': 0,
                'x2': 8,
                'y2': 0,
                'unit': 'mm',
            },
            part=part,
        )
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'line',
                'name': 'edge_b',
                'x': 0,
                'y': 0,
                'x2': 8,
                'y2': 8,
                'unit': 'mm',
            },
            part=part,
        )
        result = invoke_named_tool(
            'constrain_angle',
            {
                'sketch': 'profile',
                'entity_a': 'edge_a',
                'entity_b': 'edge_b',
                'angle': 45,
                'unit': 'degree',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'angle'
        assert result.output['entity_a'] == 'edge_a'
        assert result.output['entity_b'] == 'edge_b'
        assert result.output['angle_rad'] == pytest.approx(math.pi / 4)
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'angle'
        )

    def test_constrain_radius_declares_on_an_injected_part(self):
        part = sandbox_part(name='radius_sandbox')
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'circle',
                'name': 'hole',
                'cx': 4,
                'cy': 0,
                'radius': 2,
                'unit': 'mm',
            },
            part=part,
        )
        result = invoke_named_tool(
            'constrain_radius',
            {
                'sketch': 'profile',
                'entity': 'hole',
                'radius': 4,
                'unit': 'mm',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'radius'
        assert result.output['entity'] == 'hole'
        assert result.output['radius_si'] == pytest.approx(0.004)
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'radius'
        )

    def test_constrain_tangent_declares_on_an_injected_part(self):
        part = sandbox_part(name='tangent_sandbox')
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'line',
                'name': 'edge',
                'x': 0,
                'y': 0,
                'x2': 10,
                'y2': 0,
                'unit': 'mm',
            },
            part=part,
        )
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'circle',
                'name': 'hole',
                'cx': 4,
                'cy': 4,
                'radius': 2,
                'unit': 'mm',
            },
            part=part,
        )
        result = invoke_named_tool(
            'constrain_tangent',
            {
                'sketch': 'profile',
                'entity_a': 'hole',
                'entity_b': 'edge',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'tangent'
        assert result.output['entity_a'] == 'hole'
        assert result.output['entity_b'] == 'edge'
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'tangent'
        )

    def test_constrain_on_curve_declares_on_an_injected_part(self):
        part = sandbox_part(name='on_curve_sandbox')
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'line',
                'name': 'edge',
                'x': 0,
                'y': 0,
                'x2': 10,
                'y2': 0,
                'unit': 'mm',
            },
            part=part,
        )
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'point',
                'name': 'a',
                'x': 4,
                'y': 2,
                'unit': 'mm',
            },
            part=part,
        )
        result = invoke_named_tool(
            'constrain_on_curve',
            {
                'sketch': 'profile',
                'entity_a': 'a',
                'entity_b': 'edge',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'on_curve'
        assert result.output['entity_a'] == 'a'
        assert result.output['entity_b'] == 'edge'
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'on_curve'
        )

    def test_constrain_horizontally_symmetric_declares_on_an_injected_part(self):
        part = sandbox_part(name='horizontally_symmetric_sandbox')
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'point',
                'name': 'left',
                'x': -4,
                'y': 2,
                'unit': 'mm',
            },
            part=part,
        )
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'point',
                'name': 'right',
                'x': 4,
                'y': 2,
                'unit': 'mm',
            },
            part=part,
        )
        result = invoke_named_tool(
            'constrain_horizontally_symmetric',
            {
                'sketch': 'profile',
                'entity_a': 'left',
                'entity_b': 'right',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'horizontally_symmetric'
        assert result.output['entity_a'] == 'left'
        assert result.output['entity_b'] == 'right'
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'horizontally_symmetric'
        )

    def test_constrain_vertically_symmetric_declares_on_an_injected_part(self):
        part = sandbox_part(name='vertically_symmetric_sandbox')
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'point',
                'name': 'top',
                'x': 2,
                'y': 4,
                'unit': 'mm',
            },
            part=part,
        )
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'point',
                'name': 'bottom',
                'x': 2,
                'y': -4,
                'unit': 'mm',
            },
            part=part,
        )
        result = invoke_named_tool(
            'constrain_vertically_symmetric',
            {
                'sketch': 'profile',
                'entity_a': 'top',
                'entity_b': 'bottom',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'vertically_symmetric'
        assert result.output['entity_a'] == 'top'
        assert result.output['entity_b'] == 'bottom'
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'vertically_symmetric'
        )

    def test_constrain_equal_angle_declares_on_an_injected_part(self):
        part = sandbox_part(name='equal_angle_sandbox')
        for name, (x, y, x2, y2) in (
            ('a1', (0, 0, 8, 0)),
            ('b1', (0, 0, 8, 8)),
            ('a2', (20, 0, 28, 0)),
            ('b2', (20, 0, 28, 8)),
        ):
            invoke_named_tool(
                'create_sketch_entity',
                {
                    'sketch': 'profile',
                    'kind': 'line',
                    'name': name,
                    'x': x,
                    'y': y,
                    'x2': x2,
                    'y2': y2,
                    'unit': 'mm',
                },
                part=part,
            )
        result = invoke_named_tool(
            'constrain_equal_angle',
            {
                'sketch': 'profile',
                'entity_a1': 'a1',
                'entity_b1': 'b1',
                'entity_a2': 'a2',
                'entity_b2': 'b2',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'equal_angle'
        assert result.output['entity_a1'] == 'a1'
        assert result.output['entity_b1'] == 'b1'
        assert result.output['entity_a2'] == 'a2'
        assert result.output['entity_b2'] == 'b2'
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'equal_angle'
        )

    def test_constrain_equal_point_line_distance_declares_on_an_injected_part(self):
        part = sandbox_part(name='equal_pld_sandbox')
        for name, (x, y) in (
            ('pa', (0, 4)),
            ('pb', (20, 4)),
        ):
            invoke_named_tool(
                'create_sketch_entity',
                {
                    'sketch': 'profile',
                    'kind': 'point',
                    'name': name,
                    'x': x,
                    'y': y,
                    'unit': 'mm',
                },
                part=part,
            )
        for name, (x, y, x2, y2) in (
            ('la', (0, 0, 8, 0)),
            ('lb', (20, 0, 28, 0)),
        ):
            invoke_named_tool(
                'create_sketch_entity',
                {
                    'sketch': 'profile',
                    'kind': 'line',
                    'name': name,
                    'x': x,
                    'y': y,
                    'x2': x2,
                    'y2': y2,
                    'unit': 'mm',
                },
                part=part,
            )
        result = invoke_named_tool(
            'constrain_equal_point_line_distance',
            {
                'sketch': 'profile',
                'point_a': 'pa',
                'line_a': 'la',
                'point_b': 'pb',
                'line_b': 'lb',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'equal_point_line_distance'
        assert result.output['point_a'] == 'pa'
        assert result.output['line_a'] == 'la'
        assert result.output['point_b'] == 'pb'
        assert result.output['line_b'] == 'lb'
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'equal_point_line_distance'
        )

    def test_constrain_length_ratio_declares_on_an_injected_part(self):
        part = sandbox_part(name='length_ratio_sandbox')
        for name, (x, y, x2, y2) in (
            ('edge_a', (0, 0, 8, 0)),
            ('edge_b', (0, 0, 16, 0)),
        ):
            invoke_named_tool(
                'create_sketch_entity',
                {
                    'sketch': 'profile',
                    'kind': 'line',
                    'name': name,
                    'x': x,
                    'y': y,
                    'x2': x2,
                    'y2': y2,
                    'unit': 'mm',
                },
                part=part,
            )
        result = invoke_named_tool(
            'constrain_length_ratio',
            {
                'sketch': 'profile',
                'entity_a': 'edge_a',
                'entity_b': 'edge_b',
                'ratio': 2.0,
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'length_ratio'
        assert result.output['entity_a'] == 'edge_a'
        assert result.output['entity_b'] == 'edge_b'
        assert result.output['ratio'] == 2.0
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'length_ratio'
        )

    def test_constrain_length_difference_declares_on_an_injected_part(self):
        part = sandbox_part(name='length_difference_sandbox')
        for name, (x, y, x2, y2) in (
            ('edge_a', (0, 0, 16, 0)),
            ('edge_b', (0, 0, 8, 0)),
        ):
            invoke_named_tool(
                'create_sketch_entity',
                {
                    'sketch': 'profile',
                    'kind': 'line',
                    'name': name,
                    'x': x,
                    'y': y,
                    'x2': x2,
                    'y2': y2,
                    'unit': 'mm',
                },
                part=part,
            )
        result = invoke_named_tool(
            'constrain_length_difference',
            {
                'sketch': 'profile',
                'entity_a': 'edge_a',
                'entity_b': 'edge_b',
                'difference': 8,
                'unit': 'mm',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'length_difference'
        assert result.output['entity_a'] == 'edge_a'
        assert result.output['entity_b'] == 'edge_b'
        assert result.output['difference_si'] == pytest.approx(0.008)
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'length_difference'
        )

    def test_constrain_fixed_point_declares_on_an_injected_part(self):
        part = sandbox_part(name='fixed_point_sandbox')
        invoke_named_tool(
            'create_sketch_entity',
            {
                'sketch': 'profile',
                'kind': 'point',
                'name': 'anchor',
                'x': 4,
                'y': 2,
                'unit': 'mm',
            },
            part=part,
        )
        result = invoke_named_tool(
            'constrain_fixed_point',
            {
                'sketch': 'profile',
                'entity': 'anchor',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'fixed_point'
        assert result.output['entity'] == 'anchor'
        assert result.output['n_constraints'] == 1
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'fixed_point'
        )

    def test_constrain_above_declares_on_an_injected_part(self):
        part = sandbox_part(name='above_sandbox')
        for name, (x, y) in (
            ('high', (0, 10)),
            ('low', (0, 0)),
        ):
            invoke_named_tool(
                'create_sketch_entity',
                {
                    'sketch': 'profile',
                    'kind': 'point',
                    'name': name,
                    'x': x,
                    'y': y,
                    'unit': 'mm',
                },
                part=part,
            )
        result = invoke_named_tool(
            'constrain_above',
            {
                'sketch': 'profile',
                'entity_a': 'high',
                'entity_b': 'low',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'above'
        assert result.output['entity_a'] == 'high'
        assert result.output['entity_b'] == 'low'
        assert result.output['n_constraints'] == 1
        assert 'gap_si' not in result.output
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'above'
        )

    def test_constrain_left_of_declares_on_an_injected_part(self):
        part = sandbox_part(name='left_of_sandbox')
        for name, (x, y) in (
            ('left', (0, 0)),
            ('right', (10, 0)),
        ):
            invoke_named_tool(
                'create_sketch_entity',
                {
                    'sketch': 'profile',
                    'kind': 'point',
                    'name': name,
                    'x': x,
                    'y': y,
                    'unit': 'mm',
                },
                part=part,
            )
        result = invoke_named_tool(
            'constrain_left_of',
            {
                'sketch': 'profile',
                'entity_a': 'left',
                'entity_b': 'right',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'left_of'
        assert result.output['entity_a'] == 'left'
        assert result.output['entity_b'] == 'right'
        assert result.output['n_constraints'] == 1
        assert 'gap_si' not in result.output
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'left_of'
        )

    def test_constrain_taller_declares_on_an_injected_part(self):
        part = sandbox_part(name='taller_sandbox')
        for name, (x, y, x2, y2) in (
            ('tall', (0, 0, 0, 16)),
            ('short', (10, 0, 10, 8)),
        ):
            invoke_named_tool(
                'create_sketch_entity',
                {
                    'sketch': 'profile',
                    'kind': 'line',
                    'name': name,
                    'x': x,
                    'y': y,
                    'x2': x2,
                    'y2': y2,
                    'unit': 'mm',
                },
                part=part,
            )
        result = invoke_named_tool(
            'constrain_taller',
            {
                'sketch': 'profile',
                'entity_a': 'tall',
                'entity_b': 'short',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'taller'
        assert result.output['entity_a'] == 'tall'
        assert result.output['entity_b'] == 'short'
        assert result.output['n_constraints'] == 1
        assert 'delta_si' not in result.output
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'taller'
        )

    def test_constrain_inside_declares_on_an_injected_part(self):
        part = sandbox_part(name='inside_sandbox')
        for name, (cx, cy, radius) in (
            ('inner', (2, 0, 3)),
            ('outer', (0, 0, 10)),
        ):
            invoke_named_tool(
                'create_sketch_entity',
                {
                    'sketch': 'profile',
                    'kind': 'circle',
                    'name': name,
                    'cx': cx,
                    'cy': cy,
                    'radius': radius,
                    'unit': 'mm',
                },
                part=part,
            )
        result = invoke_named_tool(
            'constrain_inside',
            {
                'sketch': 'profile',
                'entity_a': 'inner',
                'entity_b': 'outer',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'inside'
        assert result.output['entity_a'] == 'inner'
        assert result.output['entity_b'] == 'outer'
        assert result.output['n_constraints'] == 1
        assert 'clearance_si' not in result.output
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'inside'
        )

    def test_constrain_centered_declares_on_an_injected_part(self):
        part = sandbox_part(name='centered_sandbox')
        for name, (cx, cy, radius) in (
            ('inner', (2, 1, 3)),
            ('outer', (0, 0, 10)),
        ):
            invoke_named_tool(
                'create_sketch_entity',
                {
                    'sketch': 'profile',
                    'kind': 'circle',
                    'name': name,
                    'cx': cx,
                    'cy': cy,
                    'radius': radius,
                    'unit': 'mm',
                },
                part=part,
            )
        result = invoke_named_tool(
            'constrain_centered',
            {
                'sketch': 'profile',
                'entity_a': 'inner',
                'entity_b': 'outer',
            },
            part=part,
        )
        assert result.ok is True
        assert result.output['kind'] == 'centered'
        assert result.output['entity_a'] == 'inner'
        assert result.output['entity_b'] == 'outer'
        assert result.output['n_constraints'] == 1
        assert 'size_si' not in result.output
        assert result.inspect['sketches'][0]['n_constraints'] == 1
        assert result.inspect['sketches'][0]['constraints'][0]['kind'] == (
            'centered'
        )

    def test_invented_constrain_after_centered_rejected(self):
        """Invented constrain_* names after centered stay unknown tools."""
        names = {info.name for info in listed_named_tools()}
        invented = invented_constrain_after_centered()
        assert 'constrain_centered' in names
        assert not any(name in names for name in invented)
        for name in sorted(invented):
            result = invoke_named_tool(
                name,
                {
                    'sketch': 'profile',
                    'entity_a': 'inner',
                    'entity_b': 'outer',
                },
            )
            assert result.ok is False
            assert name in (result.error or '')

    def test_create_sketch_mutates_only_the_injected_part(self):
        part = sandbox_part(name='inject')
        other = sandbox_part(name='untouched')
        result = invoke_named_tool(
            'create_sketch',
            {'name': 'profile', 'plane': 'xy'},
            part=part,
        )
        assert result.ok is True
        assert part.n_features == 1
        assert other.n_features == 0
        assert result.inspect['n_features'] == 1

    def test_classified_part_still_runs_a_named_tool(self):
        """The hook does not plan, so CLASSIFIED does not lock tools."""
        result = invoke_named_tool(
            'list_features', {}, part=_classified_part())
        assert result.ok is True

    def test_as_dict_is_json(self):
        blob = format_result(invoke_named_tool('list_features', '{}'))
        parsed = json.loads(blob)
        assert parsed['kind'] == 'named_tool'
        assert parsed['ok'] is True
        assert parsed['tool'] == 'list_features'
        # as_dict order, not alpha: the pane should lead with kind / ok.
        assert '"kind"' in blob.split('\n', 2)[1]


class TestLookLoopFixture:

    def test_shipped_fixture_passes_on_a_sandbox(self):
        result = run_look_loop_fixture('block_then_hole_repair')
        assert isinstance(result, FixtureRunResult)
        assert result.passed is True
        assert result.fixture_id == 'block_then_hole_repair'
        assert result.error is None
        assert result.inspect['n_features'] >= 4
        names = [c['name'] for c in result.score['checks']]
        assert 'no_exec' in names
        assert all(c['passed'] for c in result.score['checks'])

    def test_unknown_fixture_is_in_band(self):
        result = run_look_loop_fixture('no_such_fixture')
        assert result.passed is False
        assert 'not found' in (result.error or '')
        assert result.score is None

    def test_classified_part_still_replays(self):
        result = run_look_loop_fixture(
            'block_then_hole_repair', part=_classified_part())
        assert result.passed is True

    def test_as_dict_is_json(self):
        blob = format_result(run_look_loop_fixture('block_then_hole_repair'))
        parsed = json.loads(blob)
        assert parsed['kind'] == 'look_loop'
        assert parsed['passed'] is True
        assert parsed['fixture_id'] == 'block_then_hole_repair'
