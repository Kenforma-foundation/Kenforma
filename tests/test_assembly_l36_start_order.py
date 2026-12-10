"""
tests/test_assembly_l36_start_order.py
======================================
Start-candidate order for ``solve_assembly`` (#3991 Kernel N2 / QA2 N2).

The solver tries candidates in list order and stops at the first one
that converges, so the order is behaviour: a cold start that already
converges must win over the pi-flip. Mutant R9 (flip before cold)
survived #3991's suite; ``test_start_candidate_order_is_warm_cold_flip_nudged``
kills it.

Behaviour mutant table:

=====  ===========================================  ==========================================================
id     mutant                                       pin
=====  ===========================================  ==========================================================
R9     append ``flip`` before ``cold``              ``test_start_candidate_order_is_warm_cold_flip_nudged``
R9b    ``nudged`` before ``flip``                   ``test_start_candidate_order_is_warm_cold_flip_nudged``
R9c    keep a flip equal to the cold pose           ``test_flip_equal_to_cold_is_not_a_candidate``
=====  ===========================================  ==========================================================
"""

from __future__ import annotations

import math

import numpy as np

from kenforma.assembly.solver import _start_candidates

_X_COLD = np.array([0.015, 0.007, 0.080, 0.0, 0.0, 0.6981317008])


def _flip():
    x_flip = _X_COLD.copy()
    x_flip[3] += math.pi
    return x_flip


def test_start_candidate_order_is_warm_cold_flip_nudged():
    cached = _X_COLD + 0.001
    labels = [lab for lab, _ in _start_candidates(_X_COLD, cached, flip=_flip())]
    assert labels == ['warm', 'cold', 'flip', 'nudged']
    labels = [lab for lab, _ in _start_candidates(_X_COLD, None, flip=_flip())]
    assert labels == ['cold', 'flip', 'nudged']
    labels = [lab for lab, _ in _start_candidates(_X_COLD, None, flip=None)]
    assert labels == ['cold', 'nudged']


def test_start_candidate_vectors_match_their_labels():
    cached = _X_COLD + 0.001
    cands = dict(_start_candidates(_X_COLD, cached, flip=_flip()))
    np.testing.assert_array_equal(cands['warm'], cached)
    np.testing.assert_array_equal(cands['cold'], _X_COLD)
    np.testing.assert_array_equal(cands['flip'], _flip())
    nudged = _X_COLD.copy()
    nudged[3:6] += 1e-3
    np.testing.assert_array_equal(cands['nudged'], nudged)


def test_flip_equal_to_cold_is_not_a_candidate():
    labels = [lab for lab, _ in _start_candidates(_X_COLD, None, flip=_X_COLD.copy())]
    assert labels == ['cold', 'nudged']


def test_cached_of_other_length_is_not_warm():
    labels = [lab for lab, _ in _start_candidates(_X_COLD, np.zeros(12), flip=_flip())]
    assert labels == ['cold', 'flip', 'nudged']
