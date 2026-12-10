# SPDX-License-Identifier: AGPL-3.0-only
"""Layout optimisation and checking for multi-sheet P&ID drawing sets.

Subpackages: ``scene`` (SVG reader), ``lrules`` (layout rules L1-L9),
``partopt`` (sheet partition solver), ``labels`` (label placement ILP).
Modules: ``context``, ``gates``, ``completeness``, ``partition``, ``svgedit``.
Nothing here imports shapely, fontTools or scipy at package import time.
"""
