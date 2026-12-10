"""
kenforma.collab
===============
Cross-repo part collaboration: pull a part from someone else's git
repository, pin the commit, verify what arrived, and refuse to cross an
export-control boundary quietly.

This is the README's collaboration claim — "assembly owners pull parts
from team git repos like kernel maintainers pull from subsystem trees,
with no central PLM database" — and the design is
``docs/phase-c1-collaboration-design.md``. Phases C1.a and C1.b are
here: the pin, the parser, the cache and ``kenforma pull``. Resolving a
pulled part at run time (``Assembly.insert``) is C1.c and lives in the
runner.

Using it
--------
A pin goes in the assembly file, where a diff can show it moving::

    from kenforma.collab import RemotePart

    bracket = RemotePart(
        url  = 'https://github.com/acme/brackets.git',
        path = 'parts/l_bracket.kenforma',
        ref  = 'release',          # required: state the intent
    )

Then::

    kenforma pull assembly.kenforma --update    # resolve and record
    kenforma pull assembly.kenforma             # fetch at the pin
    kenforma pull assembly.kenforma --status    # report, no network

Export control
--------------
Andrew's decisions of 2026-09-06, recorded in the design doc:

* Controlled parts have **no default cache location**. Set
  ``KENFORMA_CONTROLLED_CACHE_DIR``, or the pull is refused — a guessed
  default would put controlled data somewhere it does not belong, and
  do it silently.
* ``kenforma pull`` **refuses controlled parts when ``CI`` is set**,
  unless a human sets ``KENFORMA_ALLOW_CONTROLLED_IN_CI`` on that
  runner.
* A pin records the classification it pulled, and a later pull that
  finds a different one at the same commit is a hard error.
* ``file://`` is a first-class transport, checked exactly like any
  other.
"""

from kenforma.collab._errors import (
    ClassificationBoundaryError,
    CollabError,
    ControlledCacheRootError,
    ControlledCacheUnconfiguredError,
    ControlledPullRefusedError,
    GitCommandError,
    TransitivePullError,
    PinVerificationError,
    ProbeResidualError,
    RemotePartSpecError,
    RemotePartUnavailableError,
    StaleMirrorError,
)
from kenforma.collab._remote import (
    ALLOWED_SCHEMES,
    RemotePart,
    source_file_hash,
    validate_remote_part,
)
from kenforma.collab._pins import (
    PinRecord,
    WRITABLE_FIELDS,
    parse_pins,
    rewrite_pins,
)
from kenforma.collab._cache import (
    ALLOW_CONTROLLED_IN_CI_ENV,
    CACHE_DIR_ENV,
    CONTROLLED_CACHE_DIR_ENV,
    PROBE_DIR_ENV,
    cache_root,
    controlled_cache_root,
    is_controlled,
    mirror_dir,
    part_cache_path,
    resolve_write_root,
    running_in_ci,
)
from kenforma.collab._boundary import (
    check_classification_boundary,
)
from kenforma.collab._purge import (
    PurgeResult,
    controlled_mirrors_in_root,
    controlled_parts_on_disk,
    purge_controlled,
)
from kenforma.collab._pull import (
    MAX_PULL_DEPTH,
    GeometryPinRow,
    PullResult,
    add_pull_subparser,
    hash_pinned_part,
    observed_geometry_hashes,
    pull_assembly,
    pull_part,
    record_geometry_pins,
    resolve_cached_part,
    run_pull_subcommand,
    status_assembly,
    uncovered_nested_pins,
)

__all__ = [
    # Errors
    'CollabError',
    'RemotePartSpecError',
    'RemotePartUnavailableError',
    'PinVerificationError',
    'ControlledCacheRootError',
    'ControlledCacheUnconfiguredError',
    'ControlledPullRefusedError',
    'ClassificationBoundaryError',
    'GitCommandError',
    'ProbeResidualError',
    'StaleMirrorError',
    'TransitivePullError',
    # The pin
    'RemotePart',
    'ALLOWED_SCHEMES',
    'validate_remote_part',
    'source_file_hash',
    # Pins in a file
    'PinRecord',
    'parse_pins',
    'rewrite_pins',
    'WRITABLE_FIELDS',
    # Cache and policy
    'cache_root',
    'controlled_cache_root',
    'mirror_dir',
    'part_cache_path',
    'resolve_write_root',
    'is_controlled',
    'running_in_ci',
    'check_classification_boundary',
    'purge_controlled',
    'controlled_mirrors_in_root',
    'controlled_parts_on_disk',
    'PurgeResult',
    'CACHE_DIR_ENV',
    'CONTROLLED_CACHE_DIR_ENV',
    'PROBE_DIR_ENV',
    'ALLOW_CONTROLLED_IN_CI_ENV',
    # Pulling
    'PullResult',
    'pull_part',
    'pull_assembly',
    'resolve_cached_part',
    'status_assembly',
    'uncovered_nested_pins',
    'MAX_PULL_DEPTH',
    # Geometry pins
    'GeometryPinRow',
    'hash_pinned_part',
    'observed_geometry_hashes',
    'record_geometry_pins',
    'add_pull_subparser',
    'run_pull_subcommand',
]
