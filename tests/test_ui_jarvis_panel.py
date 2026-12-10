"""
tests/test_ui_jarvis_panel.py
=============================
Offscreen widget tests for the JARVIS dock.

The invoke / score logic is claimed in ``tests/test_ui_jarvis_model.py``
(no Qt). This file is the shell: the combos list the registry and the
shipped fixture, Run fixture replays it, Run tool invokes a named
tool, and neither path talks to a planner.

Everything here needs a Qt6 stack, so the whole file carries the
``display`` marker and the ``require_qt()`` guard.
"""

from __future__ import annotations

import json

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication                      # noqa: E402

from kenforma.ui.jarvis_model import (  # noqa: E402
    DEFAULT_TOOL,
    OFFLINE_BANNER,
    invented_constrain_after_centered,
)
from kenforma.ui.jarvis_panel import JarvisPanel              # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = JarvisPanel()
    yield p
    p.deleteLater()


class TestFreshPanel:

    def test_the_banner_is_the_offline_contract(self, panel):
        assert panel._banner.text() == OFFLINE_BANNER
        assert 'JARVIS' in panel._header.text()

    def test_the_fixture_combo_lists_the_shipped_repair(self, panel):
        ids = [panel._fixture_combo.itemData(i)
               for i in range(panel._fixture_combo.count())]
        assert ids == [
            'block_then_hole_repair',
            'stack_then_flush_repair',
            'stack_then_mates_repair',
        ]
        assert panel.selected_fixture_id() == 'block_then_hole_repair'

    def test_the_tool_combo_defaults_to_list_features(self, panel):
        names = [panel._tool_combo.itemData(i)
                 for i in range(panel._tool_combo.count())]
        assert DEFAULT_TOOL in names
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
        assert panel.selected_tool_name() == DEFAULT_TOOL

    def test_arguments_start_as_an_empty_object(self, panel):
        assert panel.arguments_text() == '{}'

    def test_the_result_pane_starts_empty(self, panel):
        assert panel.result_text() == ''
        assert panel.last_result() is None


class TestRunFixture:

    def test_run_fixture_replays_the_shipped_story(self, panel):
        heard = []
        panel.ran_fixture.connect(heard.append)
        panel.run_selected_fixture()
        assert heard == ['block_then_hole_repair']
        result = panel.last_result()
        assert result.passed is True
        assert result.fixture_id == 'block_then_hole_repair'
        parsed = json.loads(panel.result_text())
        assert parsed['kind'] == 'look_loop'
        assert parsed['passed'] is True
        names = {f['name'] for f in parsed['inspect']['features']}
        assert 'Hole' in names
        # Named-face ids live on the look steps, not inspect_part.
        assert any(
            'Hole.wall' in (step.get('named_faces') or [])
            for step in parsed['steps']
        )


class TestRunTool:

    def test_list_features_prints_an_empty_sandbox(self, panel):
        heard = []
        panel.ran_tool.connect(heard.append)
        panel.run_selected_tool()
        assert heard == ['list_features']
        result = panel.last_result()
        assert result.ok is True
        assert result.output['n_features'] == 0
        parsed = json.loads(panel.result_text())
        assert parsed['kind'] == 'named_tool'
        assert parsed['ok'] is True

    def test_exec_stays_off_the_combo_and_fails_if_forced(self, panel):
        assert panel.set_tool('exec') is False
        # The model still refuses the name if a caller bypasses the combo.
        from kenforma.ui.jarvis_model import invoke_named_tool
        forced = invoke_named_tool('exec', {})
        assert forced.ok is False

    def test_broken_json_arguments_are_shown_in_the_pane(self, panel):
        panel.set_arguments_text('{')
        panel.run_selected_tool()
        result = panel.last_result()
        assert result.ok is False
        assert 'not JSON' in panel.result_text()

    def test_status_mentions_the_tool(self, panel):
        messages = []
        panel.status_message.connect(messages.append)
        panel.run_selected_tool()
        assert messages
        assert 'list_features' in messages[-1]
        assert 'ok' in messages[-1]
