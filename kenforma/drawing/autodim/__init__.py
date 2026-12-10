"""
kenforma.drawing.autodim
========================
Auto-dimensioning for kenforma drawings.

The deterministic rule pipeline is what ships. The optional LLM polish
pass was removed before the public release (2026-09-26).

Currently shipped:
  - Feature catalog
  - Diametral, linear, baseline, and pattern-position rules
  - Layout and the ``kenforma autodim`` CLI

The catalog API is the substrate everything else builds on:

    from kenforma.drawing.autodim import build_feature_catalog
    catalog = build_feature_catalog(part)
    for cyl in catalog.cylinders:
        print(f'{cyl.count}× ⌀{2 * cyl.radius_mm:.3f} mm')
"""

from kenforma.drawing.autodim._catalog import (
    FeatureCatalog,
    CylindricalFeature,
    LinearEdgeFeature,
    HolePattern,
    HoleGrid,
    build_feature_catalog,
    RADIUS_TOLERANCE_MM,
    AXIS_PARALLEL_DOT,
    PATTERN_SPACING_TOLERANCE_MM,
    PATTERN_MIN_HOLES,
)
from kenforma.drawing.autodim._rules import (
    DimensionIntent,
    CatalogNote,
    diametral_rule,
    linear_rule,
    baseline_rule,
    pattern_position_rule,
)
from kenforma.drawing.autodim._layout import (
    autodim_drawing,
    format_autodim_output,
)
from kenforma.drawing.autodim._rubric import (
    default_rubric_path,
    load_rubric,
    rubric_template,
    write_rubric_template,
)

__all__ = [
    # Catalog (D4.2.a)
    'FeatureCatalog',
    'CylindricalFeature',
    'LinearEdgeFeature',
    'HolePattern',
    'HoleGrid',
    'build_feature_catalog',
    'RADIUS_TOLERANCE_MM',
    'AXIS_PARALLEL_DOT',
    'PATTERN_SPACING_TOLERANCE_MM',
    'PATTERN_MIN_HOLES',
    # Rules (D4.2.b–d, post-D4 pattern_position)
    'DimensionIntent',
    'CatalogNote',
    'diametral_rule',
    'linear_rule',
    'baseline_rule',
    'pattern_position_rule',
    # Layout + CLI entry point (D4.2.e)
    'autodim_drawing',
    'format_autodim_output',
    # House-conventions rubric scaffold (no model call)
    'load_rubric',
    'default_rubric_path',
    'rubric_template',
    'write_rubric_template',
]
