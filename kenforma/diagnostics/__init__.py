"""Actionable JSON recovery hints for CAD agents.

Zero eager OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from kenforma.diagnostics.recovery_hints import (
    DiagnosticReport,
    RecoveryHint,
    diagnose_assembly_issues,
    diagnose_assembly_source,
    diagnose_boolean_failure,
    diagnose_part_source,
    diagnose_sketch_errors,
    probe_max_fillet_radius,
)

__all__ = [
    'DiagnosticReport',
    'RecoveryHint',
    'diagnose_assembly_issues',
    'diagnose_assembly_source',
    'diagnose_boolean_failure',
    'diagnose_part_source',
    'diagnose_sketch_errors',
    'probe_max_fillet_radius',
]
