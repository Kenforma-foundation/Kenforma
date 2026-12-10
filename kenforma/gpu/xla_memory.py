"""
kenforma.gpu.xla_memory
=======================
One decision, in one place: how much of the GPU XLA is allowed to take.

The problem
-----------
JAX/XLA preallocates about 75% of device memory the first time a backend
is initialised, and holds it for the life of the process. That is the
right default for a batch job that owns the card. Kenforma is not one:
it *renders on the same GPU it solves on*, and it runs on a desktop where
a compositor, a browser and the user's other windows already hold VRAM.

On Andrew's laptop the render benchmark produced two dozen lines of

    Failed to allocate 5.65GiB (6063341568 bytes) of device memory:
    CUDA_ERROR_OUT_OF_MEMORY

halving on each retry down to 569 MiB, every one of them failing, before a
single frame was drawn — XLA trying to seize three quarters of the card
for a benchmark that never solves anything.

Two fixes, and both are needed
------------------------------
1. **Do not initialise XLA unless something needs a gradient.** That is
   the laziness in kenforma/solver/variational.py, kenforma/solver/pcg.py
   and kenforma/assembly/solver.py: importing them no longer imports JAX.
   This is the larger of the two, because it makes the *pure rendering*
   paths cost nothing at all.
2. **When XLA does start, do not let it preallocate.** Laziness alone is
   not enough: building a Part solves its sketches, and the sketch solver
   legitimately asks for JAX. Deferring the grab does not shrink it.

This module is (2). It sets XLA_PYTHON_CLIENT_PREALLOCATE=false, which
makes XLA allocate on demand instead of up front.

Why not MEM_FRACTION
--------------------
XLA_PYTHON_CLIENT_MEM_FRACTION caps the preallocation at a chosen share
rather than disabling it. That trades one arbitrary number for another,
and the number depends on what else the user has open — which nobody can
know at import. On-demand allocation has a small per-allocation cost and
can fragment on a long-lived process, and it is still the right default
for an interactive tool sharing a card with its own viewport. A batch
benchmark that wants the old behaviour can set the variable itself; this
module never overrides a value the caller already chose.
"""

from __future__ import annotations

import os
import sys

#: The knob. XLA reads it when the backend initialises, so it must be set
#: before the first `import jax` that leads to a device call.
PREALLOCATE_VAR = 'XLA_PYTHON_CLIENT_PREALLOCATE'

#: Harmless, and it looks alarming, so it is written down once here rather
#: than rediscovered by whoever reads the next log.
DRIVER_VERSION_NOISE = (
    "cuda_executor.cc: Could not get kernel mode driver version: "
    "(INVALID_ARGUMENT: Version does not match the format X.Y.Z)"
)


def configure_xla_for_shared_gpu(force: bool = False) -> str:
    """Ask XLA not to preallocate. Call before the first JAX import.

    Returns a short string saying what happened, suitable for printing:

      'set'        the variable was unset and is now 'false'
      'kept:<v>'   the caller had already set it; left alone
      'late'       JAX is already imported, so this can no longer take
                   effect — the backend may already have grabbed memory
      'forced'     `force=True` overrode an existing value

    Never raises: a memory-policy hint that crashes the program it is
    protecting is worse than the policy it sets.
    """
    existing = os.environ.get(PREALLOCATE_VAR)

    if existing is not None and not force:
        return f'kept:{existing}'

    # Setting the variable after JAX has initialised its backend does
    # nothing, and silently doing nothing is how a fix gets believed
    # without working. Say so instead.
    if 'jax' in sys.modules and existing is None:
        os.environ[PREALLOCATE_VAR] = 'false'
        return 'late'

    os.environ[PREALLOCATE_VAR] = 'false'
    return 'forced' if existing is not None else 'set'


def describe_driver_version_noise() -> str:
    """The 'Could not get kernel mode driver version' line, explained.

    XLA parses the NVIDIA kernel-module version string and expects
    X.Y.Z. Recent drivers report a two-component version, so the parse
    fails and XLA logs an error. It is a logging-level complaint about a
    *version string*, not about the device: CUDA initialises, JAX finds
    the GPU, and everything works. Andrew's laptop prints it on every run
    and it has never meant anything.
    """
    return (
        f"{DRIVER_VERSION_NOISE}\n"
        "  Harmless. XLA expects the NVIDIA kernel-module version as "
        "X.Y.Z; recent drivers report two components, so the parse fails "
        "and XLA logs it as an error. The device still initialises and "
        "JAX still finds the GPU. Nothing to chase."
    )
