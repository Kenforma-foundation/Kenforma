"""STEP scheme, export config/result, and axis-string parsing."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from kenforma.config import organisation_name
from typing import Optional, TYPE_CHECKING


# ── Axis-string parsing ───────────────────────────────────────────────────────
#
# Implementation lives in ``geometry._propagation.parse_axis_string`` so
# the drawings binder and the feature BVH reuse the evaluator's helper
# rather than restating it.

def _parse_axis_string(s) -> tuple[float, float, float]:
    """Parse a kenforma direction or axis string into a unit vector."""
    from kenforma.geometry._propagation import parse_axis_string
    return parse_axis_string(s)


# ── Export configuration ──────────────────────────────────────────────────────

class StepScheme(Enum):
    AP203 = 'AP203'   # Config-controlled (conservative, widely supported)
    AP214 = 'AP214'   # Automotive/aerospace (color, layer support) — default


@dataclass
class StepExportConfig:
    """
    Configuration for STEP export.

    Parameters
    ----------
    scheme : StepScheme
        STEP protocol. AP214 is default for aerospace applications.
    author : str
        Author name written into STEP header.
    organization : str
        Organization name written into STEP header.
    precision : float
        Geometric precision in meters (default 1e-6 = 1 micron).
    write_normals : bool
        Write surface normals (increases file size, aids downstream tools).
    allow_itar : bool
        If True, allows export of ITAR-controlled parts. Use with caution.
    pmi : bool
        If True, write semantic geometric tolerances (and the datums
        they cite) into the CAF document under AP242. Default False:
        AP214/AP203 geometry plus per-face labels, no DimTol entities.
        D7 §5: this flag raises rather than emitting a partial PMI
        dataset when the toolchain cannot write ``XCAFDoc_GeomTolerance``.
    """
    scheme:        StepScheme = StepScheme.AP214
    author:        str        = 'Kenforma'
    # From kenforma.toml; see kenforma/config.py. Resolved in
    # ``__post_init__`` rather than through a ``default_factory``,
    # because a factory cannot say afterwards whether the value is the
    # caller's or the fallback's — and the exporter has to know, so it
    # can re-resolve the fallback against the part's own source file
    # instead of the working directory. Same shape as
    # ``DrawingMetadata.customer`` (PR #101).
    organization:  Optional[str] = None
    precision:     float      = 1e-6
    write_normals: bool       = True
    allow_itar:    bool       = False
    pmi:           bool       = False
    exploded:      bool       = False
    explode_view:  Optional[str] = None

    #: True when ``organization`` came from ``kenforma.toml`` (or its
    #: placeholder) rather than from the caller. An explicit value wins
    #: by construction, so a caller who happens to type the project's
    #: own name is still treated as having chosen it.
    organization_from_config: bool = field(default=False, repr=False)

    def __post_init__(self):
        if self.organization is None:
            self.organization = organisation_name()
            self.organization_from_config = True


@dataclass
class StepExportResult:
    """
    Result of a STEP export operation.

    Attributes
    ----------
    success : bool
        True if the file was written successfully.
    path : Path or None
        Output file path if successful.
    n_shapes : int
        Number of OCC shapes written.
    n_faces : int
        Distinct ``TopoDS_Face`` count on the written compound (0 if
        none was produced). Diagnostic scripts used to print ``?``
        because this field did not exist.
    file_size_bytes : int
        File size in bytes.
    warnings : list[str]
        Non-fatal issues (e.g. unsupported feature types). Each
        distinct message appears once.
    errors : list[str]
        Fatal issues that prevented export. A rebuild with no solid
        still starts with ``NoActiveSolid:`` so existing text checks
        keep working.
    error_kind : str or None
        ``'NoActiveSolid'`` when the rebuild has no solid. Callers
        branch on this field. The wording in ``errors`` is separate.
    """
    success:         bool
    path:            Optional[Path]      = None
    n_shapes:        int                 = 0
    n_faces:         int                 = 0
    file_size_bytes: int                 = 0
    warnings:        list[str]           = field(default_factory=list)
    errors:          list[str]           = field(default_factory=list)
    error_kind:      Optional[str]       = None
