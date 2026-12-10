# GPU memory sharing, and the log lines that look like failures

Seat 4 (GPU/rendering), 2026-09-07. Written after the first render
benchmark run on Andrew's laptop produced two dozen CUDA out-of-memory
errors before drawing a single frame.

## The short version

Kenforma renders on the same GPU it solves on. JAX/XLA's default is to
grab about 75% of device memory the moment its backend starts. Those two
facts are incompatible on a desktop, so:

- **Nothing that only builds or draws geometry imports JAX.** Detection in
  `kenforma/solver/variational.py`, `kenforma/solver/pcg.py` and
  `kenforma/assembly/solver.py` is deferred to first use.
- **When JAX does start, preallocation is off.** Both the GUI and the
  render benchmark call `kenforma.gpu.xla_memory.configure_xla_for_shared_gpu()`
  before the first JAX import.

An explicit `XLA_PYTHON_CLIENT_PREALLOCATE` in your environment is always
respected; neither call site overrides it.

The desktop app (`python -m kenforma.ui`) and the `kenforma` CLI
(`kenforma/runner.py`) also call `kenforma._jax_env.disable_xla_preallocate()`
at process start, before any import that can load JAX — from
`kenforma/ui/__main__.py`, the top of `kenforma/ui/app.py`, and the top of
`kenforma/runner.py` (before `import argparse`). That sets `XLA_PYTHON_CLIENT_PREALLOCATE` to `false`
with `setdefault`, so a value you already exported is left alone (export
`true` before launch to restore the old preallocation). XLA then allocates
GPU memory as the solver needs it instead of grabbing about 75% up front
and starving the OpenGL viewport, which is what produced the
`CUDA_ERROR_OUT_OF_MEMORY` lines while a part builds.
`XLA_PYTHON_CLIENT_MEM_FRACTION` is not set; export it yourself if you
want a cap. Importing `kenforma.runner` — `from kenforma.runner import
KenformaRunner` included — sets the variable as a side effect of the
import, before `main()` runs. A library user on a dedicated GPU can
export `XLA_PYTHON_CLIENT_PREALLOCATE=true` before that import;
`setdefault` leaves it.

## Two log lines worth recognising

### `Could not get kernel mode driver version` — harmless

```
E0906 21:03:53.924409 374772 cuda_executor.cc:1526] Could not get kernel mode
driver version: (INVALID_ARGUMENT: Version does not match the format X.Y.Z)
```

XLA parses the NVIDIA kernel-module version string and expects three
components. Recent drivers report two, so the parse fails and XLA logs it
at error level.

**It is a complaint about a version string, not about the device.** CUDA
initialises, JAX finds the GPU, and everything works. It appears on every
run on the laptop and has never meant anything. Do not chase it.

### `CUDA_ERROR_OUT_OF_MEMORY` at startup — this one was real

```
E0906 21:03:54.118979 374687 cuda_executor.cc:1206] [0] Failed to allocate
device memory: INTERNAL: [0] Failed to allocate 5.65GiB (6063341568 bytes)
of device memory: : CUDA_ERROR_OUT_OF_MEMORY: out of memory
```

...repeating, halving each time, down to 569 MiB and failing at every
size. That is XLA's preallocation failing because the desktop session
already holds VRAM. XLA carries on afterwards with what it can get, so it
is not fatal — which is exactly why it went unnoticed as a *design*
problem for as long as it did.

If you see this again after the changes above, the interesting question is
what started a JAX backend before the memory policy was applied. The
render benchmark prints which policy it used in its header, and
`configure_xla_for_shared_gpu()` returns `'late'` rather than lying when it
is called after JAX has already loaded.

## Why `PREALLOCATE=false` and not `MEM_FRACTION`

`XLA_PYTHON_CLIENT_MEM_FRACTION` caps the preallocation at a chosen share
instead of disabling it. That replaces one arbitrary number with another,
and the right number depends on what else the user has open — which cannot
be known at import time.

On-demand allocation costs a little per-allocation overhead and can
fragment in a long-lived process. For an interactive CAD tool sharing a
card with its own viewport, that is the better trade: a slightly slower
solve beats a viewport that cannot allocate a framebuffer. A batch job
that wants the old behaviour sets the variable itself.

## Related

- `kenforma/_jax_env.py` — `setdefault` of `XLA_PYTHON_CLIENT_PREALLOCATE`,
  called at the app and CLI entry points.
- `kenforma/gpu/xla_memory.py` — the policy and its rationale.
- `tests/test_gpu_xla_memory.py` — pins that the geometry and rendering
  import paths stay JAX-free, in subprocesses, since once anything in a
  pytest session has touched JAX the check would pass while measuring
  nothing.
- `scripts/run_render_benchmark.py` — reports the policy in its header.
