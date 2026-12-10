"""
Shared through-cut clearance for ``hole`` / ``thread_hole``.

A through flag has to overshoot the far face or the boolean can
leave a membrane. The helpers used to add a fixed half inch
(12.7 mm). That is not a safe default on millimetre-scale parts —
it bored through thin bosses and into neighboring solid (#1281,
#1366, #1496). Both the explicit-depth path and the
measured-through path now add this 1 mm clearance and nothing else.
"""

from __future__ import annotations

from kenforma.constants import THROUGH_CLEARANCE_SI
from kenforma.units import Q_


def through_clearance_amb(units) -> float:
    """``THROUGH_CLEARANCE_SI`` (1 mm) in the file's ambient length unit."""
    return float(Q_(THROUGH_CLEARANCE_SI, 'meter').to(units.length).magnitude)
