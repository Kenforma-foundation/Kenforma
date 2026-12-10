"""``loft_reaches_final`` counts only active later features (#3394 FU (b)).

A suppressed later cut, or one past the rollback bar, is not in the
next rebuild, so it cannot edit the loft. Before this fix the viewport
fallback still took the edited-loft path for it (evaluate and cut each
copy, or mesh the evaluated part). Viewport only: no model geometry,
save format or cache changes.
"""

from __future__ import annotations

import math

import numpy as np

from kenforma.ui.gl import loft_fallback as lf
from kenforma.ui.gl.compiler import GlslSdfCompiler
from tests.test_gl_loft_fallback import (
    _bbox_center,
    hub_patterned_guided_blades,
)


def _bored():
    part = hub_patterned_guided_blades(bore=True)
    assert not lf.loft_reaches_final(part, 'Blade')
    return part


def test_suppressed_later_cut_does_not_stop_the_loft_reaching_final():
    part = _bored()
    part.suppress('Bore')
    assert lf.loft_reaches_final(part, 'Blade')


def test_unsuppressing_the_cut_restores_the_edited_path():
    part = _bored()
    part.suppress('Bore')
    part.unsuppress('Bore')
    assert not lf.loft_reaches_final(part, 'Blade')


def test_cut_past_the_rollback_bar_does_not_stop_the_loft():
    part = _bored()
    part.rollback_to('Copies')
    assert lf.loft_reaches_final(part, 'Blade')
    part.rollback_to(None)
    assert not lf.loft_reaches_final(part, 'Blade')


def test_suppressed_cut_skips_the_fused_evaluate():
    part = _bored()
    part.suppress('Bore')
    compiler = GlslSdfCompiler()
    compiler.compile(part)
    assert not lf._fallback_needs_evaluate(
        part, ['Blade'], compiler.last_undrawn)


def _quarters(meshes):
    out = set()
    for mesh in meshes.meshes:
        center = np.array(_bbox_center(mesh.bbox_si))
        ang = math.atan2(center[1], center[0]) % (2 * math.pi)
        out.add(int(round(ang / (0.5 * math.pi))) % 4)
    return out


def test_suppressed_cut_draws_the_same_four_copies_as_no_cut():
    plain = hub_patterned_guided_blades(bore=False)
    part = _bored()
    part.suppress('Bore')
    got = []
    for p in (plain, part):
        compiler = GlslSdfCompiler()
        compiler.compile(p)
        meshes = lf.collect_loft_fallback_meshes(p, compiler.last_undrawn)
        assert len(meshes.meshes) == 4
        assert _quarters(meshes) == {0, 1, 2, 3}
        assert meshes.cut_failures == []
        got.append(sorted(
            tuple(np.round(np.asarray(m.bbox_si).ravel(), 9))
            for m in meshes.meshes))
    assert np.allclose(np.array(got[0]), np.array(got[1]), atol=1e-9)
