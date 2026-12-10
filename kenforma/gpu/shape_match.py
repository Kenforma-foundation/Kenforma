"""
kenforma.gpu.shape_match
========================
CAD instancing groundwork: group instances that can share one BLAS.

This is the Kenforma analog of Ivson / Celes (SIBGRAPI 2014) — shape
matching so a massive CAD scene becomes GPU instancing rather than N
copies of the same solid. It is **not** their matcher and it is **not**
a multi-draw path. Those come later. What this module owns is the
fingerprint and the grouping the renderer already does by accident
inside ``compile_assembly`` (Part identity, then compiled GLSL text),
so the host BLAS table in :mod:`kenforma.gpu.hybrid_bvh` can ask
"which instances share a bottom-level shape?"

Kenforma already instances at emit time under ``'shape'`` dispatch:
one ``sdf_partdef_k`` per distinct compiled body, transforms in a
texture. The missing half is *finding* those duplicates when they are
not the same ``Part`` object — two files, two pins, one solid — and
naming the update that an edit requires.

The update policy is stolen from Bauer / Li (SIGGRAPH 2026 Talks,
hybrid BVH): per edited instance, **reuse** / **refit** / **rebuild**.
Their film path tracer is not the product. The policy is.

    reuse    fingerprint unchanged, transform unchanged — keep the BLAS
             and the TLAS leaf
    refit    fingerprint unchanged, transform moved — keep the BLAS,
             refit the TLAS leaf AABB (``kenforma.bvh.refit_tlas``);
             ``GlslSdfCompiler.update_assembly`` skips GLSL emit and
             the viewport skips the shader rebuild. Spawn / delete /
             shrink with a stable shape set is this bucket too
             (TLAS grow / drop / SAH; same GLSL).
    rebuild  fingerprint changed — recompile that ``sdf_partdef`` and
             rebuild or refit the TLAS

See ``docs/performance-hybrid-bvh-instancing-2026-09-13.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Optional, Sequence

REUSE = 'reuse'
REFIT = 'refit'
REBUILD = 'rebuild'

UPDATE_KINDS = (REUSE, REFIT, REBUILD)


@dataclass(frozen=True)
class ShapeBucket:
    """Instances that can share one BLAS / ``sdf_partdef``.

    ``key`` is the fingerprint. ``instance_indices`` are slots in the
    assembly the caller passed, in first-seen order.
    """
    key: str
    instance_indices: tuple[int, ...]

    @property
    def instance_count(self) -> int:
        return len(self.instance_indices)

    @property
    def is_shared(self) -> bool:
        """True when at least two instances share this shape."""
        return len(self.instance_indices) > 1


@dataclass(frozen=True)
class ShapeMatchReport:
    """How much instancing a scene already has, before any renderer work."""
    instance_count: int
    unique_shapes: int
    buckets: tuple[ShapeBucket, ...]

    @property
    def shared_instance_count(self) -> int:
        """Instances that sit in a bucket of two or more."""
        return sum(b.instance_count for b in self.buckets if b.is_shared)

    @property
    def instance_ratio(self) -> float:
        """Instances per unique shape. 1.0 means no instancing at all."""
        if self.unique_shapes == 0:
            return 0.0
        return self.instance_count / self.unique_shapes


def instance_shape_key(part, compiled_text: Optional[str] = None) -> str:
    """Fingerprint for sharing a BLAS.

    Preference order matches what ``compile_assembly`` already does,
    plus the evaluated-geometry hash the collab pin already carries:

    1. Caller-supplied compiled GLSL — the text key ``defs_by_text``
       uses, which catches two ``Part`` objects that emit the same
       field.
    2. ``part.geometry_hash`` if it is already a non-empty string.
    3. :func:`kenforma.geometry.part_geometry_hash` on a real Part.
    4. ``id(part)`` — the identity key ``defs_by_part`` uses. Last
       because it cannot see two objects that are the same solid.

    A stub that guessed a geometric signature (moments, surface-type
    histograms, Ivson/Celes proper) would be a third matcher and would
    drift from the compiler. The compiler's key *is* the share.
    """
    if compiled_text:
        return f'text:{_digest(compiled_text)}'
    stored = getattr(part, 'geometry_hash', None)
    if isinstance(stored, str) and stored:
        return f'hash:{stored}'
    # A real Part has a feature list. Hashing a SimpleNamespace (or
    # anything else) silently produces the empty-tree digest, which
    # would collapse every stub object into one fake BLAS.
    if getattr(part, '_features', None) or getattr(part, 'features', None):
        try:
            from kenforma.geometry import part_geometry_hash
            return f'hash:{part_geometry_hash(part)}'
        except Exception:
            pass
    return f'id:{id(part)}'


def match_instance_shapes(
    instances: Sequence,
    compiled_texts: Optional[Mapping[int, str]] = None,
) -> ShapeMatchReport:
    """Group instance slots that can share one bottom-level shape.

    ``instances`` is anything with ``.part`` per slot — a real
    ``Assembly.instances`` list or the synthetic namespace the
    benchmark builds. A slot with ``part is None`` is skipped, the
    same way ``compile_assembly`` skips it.

    ``compiled_texts`` is optional compiled GLSL per slot, for the
    case where two different Part objects should still share a BLAS.
    """
    texts = compiled_texts or {}
    order: list[str] = []
    groups: dict[str, list[int]] = {}
    seen = 0
    for i, inst in enumerate(instances):
        part = getattr(inst, 'part', None)
        if part is None:
            continue
        seen += 1
        key = instance_shape_key(part, texts.get(i))
        if key not in groups:
            order.append(key)
            groups[key] = []
        groups[key].append(i)
    buckets = tuple(ShapeBucket(key=k, instance_indices=tuple(groups[k]))
                    for k in order)
    return ShapeMatchReport(
        instance_count=seen,
        unique_shapes=len(buckets),
        buckets=buckets,
    )


def classify_instance_edit(
    *,
    before_key: str,
    after_key: str,
    transform_changed: bool,
) -> str:
    """Bauer/Li update policy, applied to one Kenforma instance.

    Returns one of :data:`REUSE`, :data:`REFIT`, :data:`REBUILD`.
    :meth:`kenforma.ui.gl.compiler.GlslSdfCompiler.update_assembly`
    honours the scene-level roll-up (:func:`list_update_kind`):
    all-reuse / any-refit-and-no-rebuild skips GLSL emit; a
    one-part ``rebuild`` recompiles that ``sdf_partdef`` only;
    spawn / delete / shrink with a stable shape set is ``refit``.
    """
    if before_key != after_key:
        return REBUILD
    if transform_changed:
        return REFIT
    return REUSE


def classify_edits(
    before_keys: Iterable[str],
    after_keys: Iterable[str],
    transform_changed: Iterable[bool],
) -> tuple[str, ...]:
    """Per-slot update kinds, in slot order. Lengths must match."""
    before = list(before_keys)
    after = list(after_keys)
    moved = list(transform_changed)
    if not (len(before) == len(after) == len(moved)):
        raise ValueError(
            f'classify_edits length mismatch: '
            f'before={len(before)} after={len(after)} '
            f'transform_changed={len(moved)}')
    return tuple(
        classify_instance_edit(
            before_key=b, after_key=a, transform_changed=m)
        for b, a, m in zip(before, after, moved)
    )


def scene_update_kind(kinds: Iterable[str]) -> str:
    """Roll per-slot kinds up to one scene update.

    Any ``rebuild`` wins — a changed solid cannot keep *that*
    ``sdf_partdef`` (the others stay). Else any ``refit`` — a
    moved instance dirties the TLAS. Else ``reuse``.
    """
    seen = tuple(kinds)
    if REBUILD in seen:
        return REBUILD
    if REFIT in seen:
        return REFIT
    return REUSE


def shape_key_set(keys: Iterable[str]) -> frozenset:
    """Distinct fingerprints that still have a part."""
    return frozenset(k for k in keys if k != 'empty')


def list_update_kind(
    before_keys: Iterable[str],
    after_keys: Iterable[str],
    transform_changed: Iterable[bool] | None = None,
) -> str:
    """Scene kind for instance lists that may grow or shrink.

    Fingerprint buckets already name reuse / refit / rebuild per
    aligned slot. This fold extends that to spawn / delete / shrink:

    * a new fingerprint is ``rebuild`` (that BLAS);
    * the after shape set is a subset of the before set — more or
      fewer placements of solids we already compiled — is ``refit``;
    * same-length edits still go through :func:`classify_edits` so a
      one-part solid change stays ``rebuild``.

    :func:`plan_for_kind` does not grow a fourth kind: spawn / delete
    with a stable shape set is the existing ``refit`` plan (no GLSL
    emit, upload transforms + TLAS).
    """
    before = list(before_keys)
    after = list(after_keys)
    after_set = shape_key_set(after)
    before_set = shape_key_set(before)
    if after_set - before_set:
        return REBUILD
    if len(before) != len(after):
        return REFIT
    if any((a == 'empty') != (b == 'empty') for a, b in zip(after, before)):
        return REFIT
    if transform_changed is None:
        moved = [False] * len(after)
    else:
        moved = list(transform_changed)
        if len(moved) != len(after):
            raise ValueError(
                f'list_update_kind length mismatch: '
                f'keys={len(after)} transform_changed={len(moved)}')
    return scene_update_kind(classify_edits(before, after, moved))


@dataclass(frozen=True)
class GpuUploadPlan:
    """What the live compile / upload path should do for one update.

    The viewport reads this instead of inventing a second policy.
    ``emit_glsl`` and ``rebuild_shader`` are the same question under
    ``'shape'`` dispatch (the source *is* the program); they stay
    two flags so a later path that swaps only a texture can split
    them.
    """
    kind: str
    emit_glsl: bool
    rebuild_shader: bool
    upload_transforms: bool
    upload_bvh: bool


def plan_gpu_upload(kinds: Iterable[str]) -> GpuUploadPlan:
    """Classification → compile / shader / texture plan."""
    return plan_for_kind(scene_update_kind(kinds))


def plan_for_kind(kind: str) -> GpuUploadPlan:
    """Scene-level kind → compile / shader / texture plan.

    ``refit`` is transform-only *and* spawn / delete / shrink when
    :func:`list_update_kind` says the shape set is stable — same
    flags: skip GLSL emit and the shader rebuild, re-upload
    transforms and the TLAS.
    """
    if kind not in UPDATE_KINDS:
        raise ValueError(
            f'plan_for_kind: {kind!r} is not one of {UPDATE_KINDS}')
    if kind == REBUILD:
        return GpuUploadPlan(
            kind=REBUILD, emit_glsl=True, rebuild_shader=True,
            upload_transforms=True, upload_bvh=True)
    if kind == REFIT:
        return GpuUploadPlan(
            kind=REFIT, emit_glsl=False, rebuild_shader=False,
            upload_transforms=True, upload_bvh=True)
    return GpuUploadPlan(
        kind=REUSE, emit_glsl=False, rebuild_shader=False,
        upload_transforms=False, upload_bvh=False)


def _digest(text: str) -> str:
    import hashlib
    return hashlib.sha256(text.encode('utf-8')).hexdigest()
