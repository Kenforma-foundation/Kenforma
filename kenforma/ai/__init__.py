"""
kenforma.ai
===========
Offline CAD tools, inspect snapshots, and the look-loop / CADENA
fixtures the JARVIS panel replays.

The embedded editor AI panel, the hosted and local providers, and the
auto-dimension LLM polish were removed before the public release
(2026-09-26). What remains does not open a socket and does not read an
API key. ``cad_tool_registry`` mutates an in-memory ``Part`` or
``Assembly``. ``evaluate_look_loop`` and ``evaluate_cadena_gym`` replay
shipped fixtures. Neither imports a provider.
"""

from kenforma.ai._inspect import GeometryState, inspect_part
from kenforma.ai._look_loop import (
    EditRecord,
    LookFeedback,
    LookLoopFixture,
    LookLoopResult,
    LookLoopScore,
    decide_look,
    evaluate_look_loop,
    load_look_loop_fixture,
    run_look_loop,
    score_look_loop,
    shipped_look_loop_fixtures,
)
from kenforma.ai._cadena_gym import (
    CadenaGymResult,
    CadenaGymScore,
    CadenaGymStep,
    GeometryScore,
    decide_cadena_step,
    evaluate_cadena_gym,
    load_cadena_gym_fixture,
    run_cadena_gym,
    score_cadena_gym,
    score_geometry,
    shipped_cadena_gym_fixtures,
)
from kenforma.ai._tools import (
    INVENTED_CONSTRAIN_AFTER_CENTERED,
    ToolRegistry,
    ToolSpec,
    UnknownToolError,
    cad_tool_registry,
)
from kenforma.ai.mcp_eval_harness import (
    CADEvalCase,
    CADEvalScore,
    evaluate_candidate_source,
    evaluate_eval_suite,
)
from kenforma.ai.autonomous_loop_bench import (
    DEFAULT_AUTONOMOUS_TASKS,
    AutonomousBenchReport,
    AutonomousTaskResult,
    AutonomousTaskSpec,
    StageOutcome,
    run_autonomous_benchmark,
    run_autonomous_task,
)
__all__ = [
    # CAD tools, inspect, and offline look-loop fixtures
    'GeometryState',
    'inspect_part',
    'ToolSpec',
    'ToolRegistry',
    'UnknownToolError',
    'cad_tool_registry',
    'INVENTED_CONSTRAIN_AFTER_CENTERED',
    # Look-loop eval (IterCAD / AIDL fixture harness)
    'LookFeedback',
    'EditRecord',
    'LookLoopFixture',
    'LookLoopResult',
    'LookLoopScore',
    'load_look_loop_fixture',
    'shipped_look_loop_fixtures',
    'decide_look',
    'run_look_loop',
    'score_look_loop',
    'evaluate_look_loop',
    # CADENA gym stub (execute → score → accept/reject)
    'GeometryScore',
    'CadenaGymStep',
    'CadenaGymResult',
    'CadenaGymScore',
    'load_cadena_gym_fixture',
    'shipped_cadena_gym_fixtures',
    'score_geometry',
    'decide_cadena_step',
    'run_cadena_gym',
    'score_cadena_gym',
    'evaluate_cadena_gym',
    # Deterministic MCP / candidate-source eval harness
    'CADEvalCase',
    'CADEvalScore',
    'evaluate_candidate_source',
    'evaluate_eval_suite',
    # Autonomous 7-stage MCP closed-loop benchmark
    'DEFAULT_AUTONOMOUS_TASKS',
    'AutonomousBenchReport',
    'AutonomousTaskResult',
    'AutonomousTaskSpec',
    'StageOutcome',
    'run_autonomous_benchmark',
    'run_autonomous_task',
]
