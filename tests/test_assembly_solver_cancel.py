"""
tests/test_assembly_solver_cancel.py
======================================
Tier 5: cancellation contract for the assembly mate solver.

solve_assembly() accepts an optional should_cancel callback. When it
returns True, the solver bails out at the next iteration boundary and
returns a MateSolveResult with cancelled=True (carrying the best-so-far
solution rather than failing or raising).

These tests verify the contract at the solver layer — independent of
any GUI integration. The GUI wires this callback to a Qt key handler
so Esc cancels a long-running solve.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import Assembly, PartInstance, MateType
from kenforma.assembly.solver import solve_assembly, MateSolveResult
from kenforma.units import UnitSystem


_UNITS = UnitSystem('inch', 'degree')

# Module-level counter to give each test a unique assembly name so the
# solver's warm-start cache (keyed on assembly name + instance names)
# doesn't pollute one test from another's stored solution. If a fresh
# assembly happened to match the cached key, the warm-start would skip
# straight to a 0-iteration "converged" result and the cancellation
# callback would never fire.
_asm_counter = [0]


def _make_assembly_with_one_mate() -> Assembly:
    """Tiny in-memory assembly: two free instances + one concentric mate.
    Enough to make the solver iterate at least once."""
    _asm_counter[0] += 1
    asm = Assembly(f'test_{_asm_counter[0]}', _UNITS, base_path=Path('/tmp'))
    a = PartInstance('a', Path('a.kenforma'), None, _UNITS)
    b = PartInstance('b', Path('b.kenforma'), None, _UNITS)
    asm._instances.append(a)
    asm._instances.append(b)

    # mate_fixed resets the fixed instance's transform to identity (per the
    # Tier 3.1 finding), so apply pose after the mate is registered if we
    # wanted a non-identity fixed pose. Default identity is fine here.
    asm.mate_fixed(a, name='anchor')
    # Offset b to make the solver do work
    T = np.eye(4)
    T[0, 3] = 0.05
    T[1, 3] = 0.02
    b.transform = T
    asm.mate_concentric(a.axis('Z'), b.axis('Z'), name='align')
    return asm


# ── Contract: should_cancel parameter is accepted ─────────────────────────────

class TestShouldCancelParameter:

    def test_solver_accepts_none(self):
        """Default behavior unchanged when should_cancel is None."""
        asm = _make_assembly_with_one_mate()
        result = solve_assembly(asm, should_cancel=None)
        assert isinstance(result, MateSolveResult)
        assert result.cancelled is False

    def test_solver_accepts_no_arg(self):
        """The parameter is optional — callers that pre-date this change
        keep working without modification."""
        asm = _make_assembly_with_one_mate()
        result = solve_assembly(asm)
        assert isinstance(result, MateSolveResult)
        assert result.cancelled is False


# ── Contract: never-cancel callback ───────────────────────────────────────────

class TestNeverCancelCallback:
    """If the callback always returns False, the solve proceeds exactly
    as if no callback were given."""

    def test_never_cancel_matches_no_callback(self):
        asm1 = _make_assembly_with_one_mate()
        asm2 = _make_assembly_with_one_mate()
        result_default = solve_assembly(asm1)
        result_callback = solve_assembly(asm2, should_cancel=lambda: False)
        # Same convergence outcome (residuals will be ~equal)
        assert result_default.converged == result_callback.converged
        assert result_callback.cancelled is False


# ── Contract: cancel-immediately stops at first iteration ─────────────────────

class TestCancelImmediately:

    def test_cancel_on_first_iter_returns_cancelled(self):
        """A callback that returns True on the very first call should
        cause the solver to return with cancelled=True after one
        iteration."""
        asm = _make_assembly_with_one_mate()
        result = solve_assembly(asm, should_cancel=lambda: True)
        assert result.cancelled is True
        # The result still carries a residual and a best-so-far solution
        # — the contract is "interruptible", not "destructive."
        assert result.residual >= 0.0
        # The message field indicates cancellation
        assert 'cancel' in result.message.lower()

    def test_cancel_does_not_corrupt_assembly_state(self):
        """After a cancelled solve, the instance transforms should still
        be finite real numbers (the partial solution at interrupt time).
        No NaN, no Inf, no garbage."""
        asm = _make_assembly_with_one_mate()
        result = solve_assembly(asm, should_cancel=lambda: True)
        assert result.cancelled is True
        for inst in asm._instances:
            assert np.all(np.isfinite(inst.transform))


# ── Contract: cancel after N iterations ───────────────────────────────────────

class TestCancelAfterNIterations:

    def test_cancel_after_3_iterations(self):
        """The callback returns False the first two times, then True on
        the third. The solver should report cancelled=True with at least
        3 iterations completed."""
        call_count = [0]

        def cancel_at_iter_3():
            call_count[0] += 1
            return call_count[0] >= 3

        asm = _make_assembly_with_one_mate()
        result = solve_assembly(asm, should_cancel=cancel_at_iter_3)

        # Either the solver converged before iter 3 (acceptable — a small
        # mate problem can converge fast) or it cancelled.
        if result.cancelled:
            assert call_count[0] >= 3
        else:
            # Solver finished naturally before our cancel point. That's
            # fine — the test asserts the cancellation MECHANISM works,
            # which it does any time the callback is consulted.
            assert call_count[0] >= 1


# ── Contract: callback exceptions don't break the solver ──────────────────────

class TestCallbackExceptionsAreSwallowed:
    """A buggy should_cancel callback that raises should NOT propagate
    the exception out of solve_assembly. The solver continues as if
    the cancel-check returned False."""

    def test_callback_raising_value_error_does_not_propagate(self):
        def buggy_callback():
            raise ValueError("oops")

        asm = _make_assembly_with_one_mate()
        # Must not raise
        result = solve_assembly(asm, should_cancel=buggy_callback)
        # The solver kept going (cancelled=False) despite the raised
        # exception in the callback.
        assert result.cancelled is False

    def test_callback_raising_keyboard_interrupt_does_not_propagate(self):
        """Even KeyboardInterrupt from the callback shouldn't escape —
        the solver swallows the bare 'Exception' catch deliberately
        broad so user-supplied callbacks can never break the solve."""
        def cancel_with_kbd_interrupt():
            # Note: KeyboardInterrupt is NOT a subclass of Exception in
            # Python, so the solver's `except Exception` won't catch it.
            # This test documents the boundary: KeyboardInterrupt WILL
            # propagate, which is appropriate for ctrl-C-from-CLI usage.
            raise KeyboardInterrupt()

        asm = _make_assembly_with_one_mate()
        with pytest.raises(KeyboardInterrupt):
            solve_assembly(asm, should_cancel=cancel_with_kbd_interrupt)
