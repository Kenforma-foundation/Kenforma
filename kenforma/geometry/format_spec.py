"""
format-spec v0.1 — starter STEP / .kenforma conformance.

Wave 218 OCC leftover (Decision 4′ 0.1 IN). Pins format identity
for features already on main. Does **not** invent unshipped
features. Offset-of-other nests are one depth-agnostic peel loop
in ``occ_attrs`` (SG3a-S6a). This slice does not add a per-depth
``offset_*_nested_offset_other_attrs`` definition. DualBrep / CADFS
stay parked. Decision 9 is superseded:
Union / Difference / Intersection already ship (#1373 / #1375)
and leftover identity composes with those kinds. Does **not**
redefine ``boolean_*_leftover_attrs`` (F811 — hotfix #1420).

This module is the conformance surface: a versioned catalog, a
leftover-identity helper that *calls* the shipped boolean leftover
attrs, and source/header checks the tests pin.
"""

from __future__ import annotations

import re
from pathlib import Path

from kenforma.export.step import (
    BOOLEAN_STEP_WARN_KINDS,
    FACE_NAME_ATTRIBUTE,
    FACE_NAME_SEPARATOR,
    StepScheme,
)
from kenforma.geometry._propagation import (
    BOOLEAN_BUILD_KINDS,
    UNBUILT_FEATURE_KINDS,
)
from kenforma.runner import Classification, detect_classification


#: Starter spec identity. Bump only when the catalog of *shipped*
#: format identity grows; do not invent features to justify a bump.
FORMAT_SPEC_VERSION = '0.1'

KENFORMA_SOURCE_SUFFIX = '.kenforma'

#: ISO 10303-21 exchange-structure magic. A dummy payload in the
#: S1 suite is ``ISO-10303-21;…``; a real export is the same token
#: plus a HEADER/DATA pair.
STEP_EXCHANGE_MAGIC = 'ISO-10303-21'

#: Default STEP scheme on main. ``pmi=True`` writes AP242DIS;
#: that path is already shipped and is named here, not invented.
STEP_DEFAULT_SCHEME = StepScheme.AP214.value
STEP_PMI_SCHEMA = 'AP242DIS'

#: Same leftover-other surfaces Wave 209 boolean leftover stamps.
FORMAT_SPEC_LEFTOVER_SURFACES = frozenset({'extrusion', 'revolution'})

#: Leftover remnant kind. Do not invent an analytic.
FORMAT_SPEC_LEFTOVER_KIND = 'other'

#: Nested Offset-of-other binds through one peel loop
#: (``_nested_offset_chain``), not a per-depth function.
#: Numbered leftover increments stay paused; do not add a
#: new ``def offset_<ordinal>_nested_offset_other_attrs``.
OFFSET_WRAP_SHIPPED_THROUGH = 'depth-agnostic-peel-loop'
OFFSET_WRAP_PAUSED = 'per-depth-nested-offset-def'

#: Parked indefinitely (2026-09-15). Comments may mention them;
#: a class, import, or call is a conformance fail.
PARKED_SYSTEMS = frozenset({'DualBrep', 'CADFS'})

#: Feature kinds FeatureEvaluator already builds (plus ``sketch``,
#: which is authoring identity, not a solid dispatch).
SHIPPED_FEATURE_KINDS = frozenset()


def _union_plugin_shipped_kinds(base: frozenset[str]) -> frozenset[str]:
    from kenforma.features.registry import discover_features

    return base | frozenset(
        spec.kind for spec in discover_features().values()
        if spec.format_spec_shipped
    )


SHIPPED_FEATURE_KINDS = _union_plugin_shipped_kinds(SHIPPED_FEATURE_KINDS)

#: Public boolean kinds that build a real solid. Decision 9
#: warn-and-write is revoked; leftover identity uses the same set.
BOOLEAN_FEATURE_KINDS = BOOLEAN_BUILD_KINDS

#: Still unbuilt. Not a boolean leftover. Not this spec.
REFUSED_FEATURE_KINDS = UNBUILT_FEATURE_KINDS

_BOOLEAN_LEFTOVER_DEFS = (
    'def boolean_leftover_attrs(',
    'def boolean_union_leftover_attrs(',
    'def boolean_difference_leftover_attrs(',
    'def boolean_intersection_leftover_attrs(',
)

# The peel loop is the one shipped Offset-of-other path. A new
# per-depth def is the paused leak, in occ_attrs.py or step.py,
# at column 0 or indented inside a class or function, including
# ``async def``. A comment that mentions a retired stem is not
# a definition.
#
# ``offset_nested_offset...`` is the depth-agnostic helper.
# ``offset_<ordinal>_nested_offset...`` is the paused per-depth
# leak (classify / canonicalize / solid / make in step.py, and
# the retired attrs / handle names).
_DEF_NAME = re.compile(
    r'^[ \t]*(?:async[ \t]+)?def[ \t]+([A-Za-z_][A-Za-z0-9_]*)[ \t]*\(',
    re.MULTILINE,
)
# ``offset_<ordinal>_nested_offset`` is a per-depth def.
# ``offset_nested_offset`` is the depth-agnostic helper.
_PER_DEPTH_NEST_NAME = re.compile(
    r'offset_(?!nested_offset)[A-Za-z0-9_]*nested_offset'
)
_DEPTH_AGNOSTIC_NEST_DEFS = (
    'offset_nested_offset_other_attrs',
    '_offset_nested_offset_other_handle_as_analytic',
)

_LEFTOVER_IDENTITY_KEYS = (
    'leftover', 'axis', 'axis_point', 'center', 'circle_axis', 'radius',
    'operation',
)

_OFFSET_EPS_MM = 1e-9

_REPO_ROOT = Path(__file__).resolve().parents[2]


def step_export_paths() -> list[Path]:
    """``step.py`` plus every module in ``kenforma/export/_step/``."""
    export = _REPO_ROOT / 'kenforma' / 'export'
    paths = [export / 'step.py']
    pkg = export / '_step'
    if pkg.is_dir():
        paths.extend(sorted(pkg.rglob('*.py')))
    return paths


def step_export_source() -> str:
    """Concatenated STEP export implementation (facade + ``_step``).

    Source-pin tests used to read ``kenforma/export/step.py`` alone.
    That file is now the public re-export; the bodies live beside it.
    """
    return '\n'.join(path.read_text(encoding='utf-8')
                     for path in step_export_paths())


def format_spec_identity() -> dict:
    """The v0.1 catalog: version, suffixes, schemes, shipped kinds."""
    return {
        'version': FORMAT_SPEC_VERSION,
        'kenforma_suffix': KENFORMA_SOURCE_SUFFIX,
        'step_magic': STEP_EXCHANGE_MAGIC,
        'step_default_scheme': STEP_DEFAULT_SCHEME,
        'step_pmi_schema': STEP_PMI_SCHEMA,
        'face_name_attribute': FACE_NAME_ATTRIBUTE,
        'face_name_separator': FACE_NAME_SEPARATOR,
        'shipped_feature_kinds': frozenset(SHIPPED_FEATURE_KINDS),
        'boolean_feature_kinds': frozenset(BOOLEAN_FEATURE_KINDS),
        'refused_feature_kinds': frozenset(REFUSED_FEATURE_KINDS),
        'leftover_kind': FORMAT_SPEC_LEFTOVER_KIND,
        'leftover_surfaces': frozenset(FORMAT_SPEC_LEFTOVER_SURFACES),
        'offset_wrap_shipped_through': OFFSET_WRAP_SHIPPED_THROUGH,
        'offset_wrap_paused': OFFSET_WRAP_PAUSED,
        'parked_systems': frozenset(PARKED_SYSTEMS),
        'boolean_step_warn_kinds': frozenset(BOOLEAN_STEP_WARN_KINDS),
    }


def is_shipped_feature_kind(kind) -> bool:
    """True when ``kind`` is a v0.1 shipped feature kind."""
    return str(kind or '') in SHIPPED_FEATURE_KINDS


def is_boolean_feature_kind(kind) -> bool:
    """True for Union / Difference / Intersection — not ``smooth_union``."""
    return str(kind or '').strip().lower() in BOOLEAN_FEATURE_KINDS


def format_spec_leftover_attrs(basis, bbox=None):
    """v0.1 leftover identity for a shipped leftover remnant.

    Kind stays ``other``. Leftover is extrusion or revolution.
    Optional ``operation`` is union / difference / intersection
    and is delegated to the shipped ``boolean_leftover_attrs``
    (Wave 209) — this function does **not** redefine those
    helpers. A non-zero leftover offset stays on the occ_attrs
    peel loop and returns ``None`` here (this helper does not
    invent a wrap). Named
    analytics, ``smooth_union``, DualBrep, and CADFS are
    honest refuses. Offset-0 is the authored leftover.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != FORMAT_SPEC_LEFTOVER_KIND:
        return None
    leftover = basis.get('leftover')
    if leftover not in FORMAT_SPEC_LEFTOVER_SURFACES:
        return None
    try:
        existing = float(basis.get('offset') or 0.0)
    except (TypeError, ValueError):
        existing = 0.0
    if abs(existing) > _OFFSET_EPS_MM:
        return None
    op = str(basis.get('operation') or '').strip().lower()
    if op:
        from kenforma.drawing.binding.occ_attrs import boolean_leftover_attrs
        return boolean_leftover_attrs(basis, op, bbox)
    out = {
        'kind': FORMAT_SPEC_LEFTOVER_KIND,
        'leftover': leftover,
    }
    for key in _LEFTOVER_IDENTITY_KEYS:
        if key in ('leftover', 'operation'):
            continue
        if basis.get(key) is not None:
            out[key] = basis[key]
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out


def kenforma_source_conformance(source: str, *, path=None) -> dict:
    """Identity a ``.kenforma`` source already carries on main.

    Classification is the header the runner reads. A missing
    marker is UNCONTROLLED — that default is shipped, not a
    new rule. ``path`` is optional; when given, the suffix
    must be ``.kenforma``.
    """
    classification = detect_classification(source)
    suffix_ok = True
    if path is not None:
        suffix_ok = Path(path).suffix == KENFORMA_SOURCE_SUFFIX
    return {
        'classification': classification,
        'classification_value': classification.value,
        'suffix_ok': suffix_ok,
        'known_classification': classification in (
            Classification.UNCONTROLLED,
            Classification.ITAR,
            Classification.CLASSIFIED,
        ),
    }


def step_payload_conformance(payload) -> dict:
    """Identity a STEP exchange structure already carries on main.

    Pins the ISO-10303-21 magic. Does not invent a second
    schema or a DualBrep payload.
    """
    if isinstance(payload, bytes):
        text = payload.decode('ascii', errors='replace')
    else:
        text = str(payload)
    stripped = text.lstrip()
    return {
        'has_exchange_magic': stripped.startswith(STEP_EXCHANGE_MAGIC),
        'default_scheme': STEP_DEFAULT_SCHEME,
        'face_name_attribute': FACE_NAME_ATTRIBUTE,
        'face_name_separator': FACE_NAME_SEPARATOR,
    }


def check_boolean_leftover_defs_unique(source: str) -> list[str]:
    """F811 pin: each boolean leftover helper is defined once."""
    findings = []
    for token in _BOOLEAN_LEFTOVER_DEFS:
        count = source.count(token)
        if count != 1:
            findings.append(f'{token!r} occurs {count} times (want 1)')
    return findings


def check_no_paused_offset_wrap(source: str) -> list[str]:
    """Refuse a per-depth Offset-of-other definition.

    The peel loop is the one shipped path. A new ``def`` is the
    leak, including an indented def inside a class or method and
    a per-depth helper in ``export/step.py`` (classify,
    canonicalize, solid-equivalent, or make). A comment that
    mentions an old stem is not a definition. Zero copies of the
    depth-agnostic helpers is fine here (step.py does not define
    the occ_attrs names); more than one copy is a leak.
    """
    findings = []
    counts: dict[str, int] = {}
    for name in _DEF_NAME.findall(source):
        counts[name] = counts.get(name, 0) + 1
        if _PER_DEPTH_NEST_NAME.search(name):
            findings.append(
                f'per-depth nested offset def leaked: def {name}(')
    # Count definitions only. A comment that quotes the stem
    # is not a second copy. ``async def`` is the same def.
    for token in _DEPTH_AGNOSTIC_NEST_DEFS:
        extra = counts.get(token, 0)
        if extra > 1:
            findings.append(f'{token!r} occurs {extra} times (want 1)')
    return findings


def check_parked_systems_unimplemented(source: str) -> list[str]:
    """DualBrep / CADFS stay comments, not a class / import / call."""
    findings = []
    for name in sorted(PARKED_SYSTEMS):
        for token in (
            f'class {name}',
            f'import {name}',
            f'from {name}',
            f'{name}(',
        ):
            if token in source:
                findings.append(f'parked system implemented: {token}')
    return findings


def check_format_spec_source_pins(text: str | None = None) -> list[str]:
    """Whole-tree pins for the v0.1 leftover (OCC + STEP + Kernel)."""
    if text is None:
        occ = (_REPO_ROOT / 'kenforma' / 'drawing' / 'binding'
               / 'occ_attrs.py').read_text(encoding='utf-8')
        step = step_export_source()
        prop = (_REPO_ROOT / 'kenforma' / 'geometry'
                / '_propagation.py').read_text(encoding='utf-8')
        text = occ + '\n' + step + '\n' + prop
    findings = []
    findings.extend(check_boolean_leftover_defs_unique(text))
    findings.extend(check_no_paused_offset_wrap(text))
    findings.extend(check_parked_systems_unimplemented(text))
    if BOOLEAN_FEATURE_KINDS != frozenset({
        'union', 'difference', 'intersection',
    }):
        findings.append(
            f'BOOLEAN_FEATURE_KINDS drifted: {BOOLEAN_FEATURE_KINDS!r}')
    if REFUSED_FEATURE_KINDS != frozenset({'smooth_union'}):
        findings.append(
            f'REFUSED_FEATURE_KINDS drifted: {REFUSED_FEATURE_KINDS!r}')
    if BOOLEAN_STEP_WARN_KINDS:
        findings.append(
            'BOOLEAN_STEP_WARN_KINDS is not empty '
            f'(Decision 9 revoked): {BOOLEAN_STEP_WARN_KINDS!r}')
    from kenforma.features import get_feature

    has_udi_plugins = all(
        (spec := get_feature(kind)) is not None and spec.occ_eval is not None
        for kind in ('union', 'difference', 'intersection')
    )
    if (
        not has_udi_plugins
        and "if ft in ('union', 'difference', 'intersection'):" not in text
    ):
        findings.append('FeatureEvaluator lost the U/D/I dispatch')
    if 'def _apply_boolean(' not in text:
        findings.append('FeatureEvaluator lost _apply_boolean')
    return findings
