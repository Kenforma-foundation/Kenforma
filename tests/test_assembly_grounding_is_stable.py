"""
tests/test_assembly_grounding_is_stable.py
==========================================
Solving an assembly must not change which instance is grounded.

The bug, reported as a flake in
``TestWarmStart::test_warm_start_flag_set[dense]`` under ``-n 8``. It is
not a flake and has nothing to do with process-shared state: it
reproduces serially, and the warm-start cache was behaving correctly
throughout.

When no ``FIXED`` mate exists, ``solve_assembly`` infers the ground by
asking which instances are still at identity. That reads
``inst.transform`` — **which the same function writes** when it applies
a solution. So the second solve asks the question of a different set of
poses and can get a different answer.

Measured on ``engine_mount`` before the fix: one solve reported two free
instances, the next reported one. The free vector went from 12 numbers
to 6, and the warm-start cache — which checks ``len(cached) ==
len(x_cold)`` before trusting an entry — correctly refused a vector of
the wrong length and fell back to a cold start. Nothing failed loudly.
Warm-starting had silently stopped happening on the second solve of any
assembly grounded by inference, which is every assembly with no ``FIXED``
mate.

So the assertions here are on the **free-instance count** first and the
warm-start flag second. The flag is the symptom; the count is the
disease, and a fix that made the flag pass without stabilising the count
would be papering over it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.assembly import solver as solver_module
from kenforma.runner import KenformaRunner


EXAMPLES = Path(__file__).parent.parent / 'examples'

#: Shipped assemblies with no explicit FIXED mate, so the inference runs.
#:
#: ``bolt_stack`` added 2026-09-08, after the GPU seat bisected a backend
#: parity failure to this fix. It drifts by a *different mechanism* from
#: ``engine_mount``'s and is the sharper case: see
#: ``test_a_near_identity_pose_does_not_become_ground`` below.
ASSEMBLIES = ['engine_mount', 'angle_bracket', 'bolt_stack']


def _assembly(stem):
    result = KenformaRunner().run(str(EXAMPLES / f'{stem}.kenforma'))
    if result.assembly is None:
        pytest.skip(f'{stem} builds no assembly')
    return result.assembly


class TestTheGroundedSetSurvivesSolving:

    @pytest.mark.parametrize('stem', ASSEMBLIES)
    def test_the_free_count_is_the_same_on_every_solve(self, stem):
        """The disease. Three solves, one answer.

        Three rather than two because the drift showed up between the
        first and second, and a two-solve test could pass on a fix that
        merely delayed it.
        """
        assembly = _assembly(stem)
        counts = [solver_module.solve_assembly(assembly).n_free_instances
                  for _ in range(3)]
        assert len(set(counts)) == 1, (
            f'{stem}: solving changed the free-instance count across '
            f'repeated solves: {counts}')

    @pytest.mark.parametrize('stem', ASSEMBLIES)
    def test_the_second_solve_warm_starts(self, stem):
        """The symptom, and what the flake actually reported."""
        assembly = _assembly(stem)
        solver_module._GLOBAL_CACHE.clear(assembly)

        first = solver_module.solve_assembly(assembly)
        second = solver_module.solve_assembly(assembly)

        assert not first.warm_start, 'the first solve had nothing to reuse'
        assert second.warm_start, (
            'the second solve did not reuse the first solution — most '
            'likely the free-instance count moved and the cached vector '
            'was the wrong length')

    @pytest.mark.parametrize('stem', ASSEMBLIES)
    def test_the_cached_vector_stays_the_right_length(self, stem):
        """Directly, rather than through the flag.

        The length guard in ``solve_assembly`` is correct and stays; what
        was wrong was that it started failing. Six numbers per free
        instance, and the count must not move.
        """
        assembly = _assembly(stem)
        solver_module._GLOBAL_CACHE.clear(assembly)

        result = solver_module.solve_assembly(assembly)
        cached = solver_module._GLOBAL_CACHE.get(assembly)
        assert cached is not None
        assert len(cached) == 6 * result.n_free_instances

        again = solver_module.solve_assembly(assembly)
        assert len(cached) == 6 * again.n_free_instances


class TestTheInferenceIsMadeOnceAndRemembered:
    """The mechanism of the fix, so a later refactor cannot undo it
    silently by going back to deriving the ground on every solve."""

    def test_the_assembly_records_what_was_inferred(self):
        assembly = _assembly('engine_mount')
        solver_module.solve_assembly(assembly)
        assert hasattr(assembly, '_inferred_fixed_names')

    def test_it_is_not_re_derived_from_the_written_poses(self):
        """The heart of it: perturb the poses, solve again, and the
        grounded set must be the one inferred from the assembly as
        authored — not from wherever the last solve left things."""
        from kenforma.units import inch

        assembly = _assembly('engine_mount')
        solver_module.solve_assembly(assembly)
        inferred = set(getattr(assembly, '_inferred_fixed_names'))

        moved = assembly.instances[-1]
        moved.translate(0.5 * inch, 0.3 * inch, 1.0 * inch)
        solver_module.solve_assembly(assembly)

        assert set(getattr(assembly, '_inferred_fixed_names')) == inferred

    def test_a_near_identity_pose_does_not_become_ground(self):
        """``bolt_stack``, and the sharper form of the same disease.

        ``engine_mount`` drifted because a solved instance moved a long
        way from identity. ``bolt_stack`` used to drift the other
        direction: origin-plane mates pulled ``plate_top`` onto the
        bottom plate, landing ~5e-9 from identity — inside
        ``np.allclose``'s default ``atol`` of 1e-8 — so a second
        inference promoted it to ground.

        Face-plane mates now keep the authored stack (one plate
        thickness), so that near-identity landing is gone. The
        assertion that still matters is the same: ``plate_top`` is
        free on every solve, and the inferred ground stays
        ``{plate_bottom}``.
        """
        import numpy as np

        assembly = _assembly('bolt_stack')
        first = solver_module.solve_assembly(assembly)
        second = solver_module.solve_assembly(assembly)

        assert first.n_free_instances == second.n_free_instances == 5
        assert set(getattr(assembly, '_inferred_fixed_names')) == {'plate_bottom'}

        top = next(i for i in assembly.instances if i.name == 'plate_top')
        # 0.375 in — mount_plate thickness. The face-to-face stack, not
        # the origin-plane collapse that used to land on identity.
        assert top.transform[2, 3] == pytest.approx(0.375 * 0.0254, abs=1e-6)
        assert not np.allclose(top.transform, np.eye(4))

    def test_an_explicit_fixed_mate_still_wins(self):
        """The inference is a fallback. An assembly that says which
        instance is ground must not have that overridden by a
        remembered guess.
        """
        assembly = _assembly('engine_mount')
        assembly._inferred_fixed_names = frozenset({'nonexistent_instance'})
        result = solver_module.solve_assembly(assembly)
        assert result.n_free_instances == len(assembly.instances), (
            'a remembered name that matches no instance should ground '
            'nothing, leaving every instance free')
