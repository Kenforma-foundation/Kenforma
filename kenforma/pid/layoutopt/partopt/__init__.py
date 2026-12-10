# SPDX-License-Identifier: AGPL-3.0-only
"""Sheet partition solver (spectral bisection, FM refinement, exact ILP). Owner: KP-4.

Modules:

* :mod:`.graph`: plain partition graph (nodes = live tags, edges = connections).
* :mod:`.problem`: contracts the graph into supernodes and attaches pins,
  eligibility, capacities and cost arrays.
* :mod:`.crossing`: physical sheet-boundary crossings of each routed edge.
* :mod:`.state`: incremental objective for one assignment.
* :mod:`.search`: spectral recursive bisection, FM / swap / cluster refinement,
  capacity repair and a seeded iterated local search.
* :mod:`.ilp`: exact 0/1 ILP of the same objective (scipy HiGHS), the
  optimality reference for the heuristic.
* :mod:`.propose`: runs the heuristic and reports crossings.
* :mod:`.synth`: small synthetic graphs for tests.
"""
