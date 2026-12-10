"""python -m kenforma.ui  →  launch the Kenforma GUI."""

# ``python -m kenforma.ui`` imports kenforma/__init__.py and
# kenforma/ui/__init__.py before this file runs. Both stay JAX-free:
# package metadata only, and launch() imports the application lazily.
# XLA reads XLA_PYTHON_CLIENT_PREALLOCATE when the backend starts, so a
# JAX import in either __init__ would preallocate before the line below
# can set the variable.
from kenforma._jax_env import disable_xla_preallocate

disable_xla_preallocate()

import multiprocessing

multiprocessing.freeze_support()
from kenforma.ui import launch

# Importing this module must not start the event loop. ``python -m``
# still launches: that run sets __name__ to '__main__'.
if __name__ == '__main__':
    launch()
