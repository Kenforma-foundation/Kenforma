"""Stop JAX from preallocating the GPU before the backend starts.

JAX/XLA reads ``XLA_PYTHON_CLIENT_PREALLOCATE`` when its backend first
initialises, and the default is to grab about 75% of device memory.
Kenforma's OpenGL viewport shares that GPU, so product entry points call
:func:`disable_xla_preallocate` before any import that can load JAX.

``setdefault`` leaves a value the user or CI already chose. This module
does not set ``XLA_PYTHON_CLIENT_MEM_FRACTION``; that cap stays opt-in
(export it yourself) because the right fraction depends on what else is
using the card.
"""

from __future__ import annotations

import os
import sys

PREALLOCATE_VAR = 'XLA_PYTHON_CLIENT_PREALLOCATE'

#: Whether ``jax`` was already in ``sys.modules`` the first time
#: :func:`disable_xla_preallocate` ran. ``None`` until that call.
#: Tests read this from a fresh interpreter.
jax_was_imported: bool | None = None


def disable_xla_preallocate() -> None:
    """Set ``XLA_PYTHON_CLIENT_PREALLOCATE=false`` unless it is already set.

    The first call records whether JAX was already imported. A later call
    does not overwrite that record: the earliest call is the one that had
    to beat backend startup.
    """
    global jax_was_imported
    if jax_was_imported is None:
        jax_was_imported = 'jax' in sys.modules
    os.environ.setdefault(PREALLOCATE_VAR, 'false')
