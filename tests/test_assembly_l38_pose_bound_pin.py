"""
tests/test_assembly_l38_pose_bound_pin.py
=========================================
The ANGLE+MIDPLANE pose helper keeps its literal 1e-8 m Y/Z bound
(#4018 Kernel N1, #3991 N2 M4-equivalent).

``tests/test_assembly_midplane_orient_tilt.py::_assert_angle_pose_kept``
checks the solved Y=7 mm / Z=80 mm translation of b against a literal
1e-8 m. The solver lands within ~1e-12 m, so loosening that literal to
1e-3 leaves every solve test green on all four host x JAX
configurations. These pins feed the helper a pose that drifts by more
than 1e-8 m and require it to refuse, so any loosened bound fails here.
No solve; pure NumPy, no Qt.

Behaviour mutant table:

=====  ==================================================  ================================================
id     mutant (in the helper)                              pin
=====  ==================================================  ================================================
M4e    Y and Z bound 1e-8 -> 1e-3                          ``test_helper_refuses_drift_beyond_1e_8``
M4y    only the Y bound 1e-8 -> 1e-3                       ``test_helper_refuses_drift_beyond_1e_8[y-*]``
M4z    only the Z bound 1e-8 -> 1e-3                       ``test_helper_refuses_drift_beyond_1e_8[z-*]``
T1     bound tightened to 1e-12                            ``test_helper_accepts_drift_within_1e_8``
W1     ``warm_start is False`` guard removed               ``test_helper_refuses_a_warm_start``
N4     ``start == 'cold'`` guard removed                   ``test_helper_refuses_a_non_cold_start``
=====  ==================================================  ================================================
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from .test_assembly_midplane_orient_tilt import (
    _B_Y_M,
    _B_Z_M,
    _assert_angle_pose_kept,
)

_AXIS = {'y': 1, 'z': 2}


def _pose(dy: float = 0.0, dz: float = 0.0):
    transform = np.eye(4)
    transform[:3, 3] = (0.0, _B_Y_M + dy, _B_Z_M + dz)
    return SimpleNamespace(transform=transform)


def _cold():
    return SimpleNamespace(warm_start=False, start='cold')


def test_helper_accepts_the_exact_pose():
    _assert_angle_pose_kept(_pose(), _cold())


@pytest.mark.parametrize('axis', sorted(_AXIS))
@pytest.mark.parametrize('drift', [5e-9, -5e-9])
def test_helper_accepts_drift_within_1e_8(axis, drift):
    kw = {'d' + axis: drift}
    _assert_angle_pose_kept(_pose(**kw), _cold())


@pytest.mark.parametrize('axis', sorted(_AXIS))
@pytest.mark.parametrize('drift', [2e-8, -2e-8, 1e-6, 1e-4, -9e-4])
def test_helper_refuses_drift_beyond_1e_8(axis, drift):
    kw = {'d' + axis: drift}
    with pytest.raises(AssertionError):
        _assert_angle_pose_kept(_pose(**kw), _cold())


def test_helper_refuses_a_warm_start():
    with pytest.raises(AssertionError):
        _assert_angle_pose_kept(
            _pose(), SimpleNamespace(warm_start=True, start='cold'))


@pytest.mark.parametrize('start', ['flip', 'nudged'])
def test_helper_refuses_a_non_cold_start(start):
    """#4026 Kernel N4: a solve that landed from another start is refused.

    ``solver._start_candidates`` labels its starts 'warm', 'cold',
    'flip' and 'nudged'. ``warm_start`` stays False for 'flip' and
    'nudged', so only the ``start == 'cold'`` guard catches them.
    """
    with pytest.raises(AssertionError):
        _assert_angle_pose_kept(
            _pose(), SimpleNamespace(warm_start=False, start=start))
