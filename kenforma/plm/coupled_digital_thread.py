"""Live OCC B-Rep Merkle-hashed digital thread ledger for PLM provenance.

Links ``.kenforma`` source, OCC B-Rep geometry fingerprints, FEA/DFM verdicts,
STEP/SVG exports, and FAIR/BOM artifacts under a deterministic SHA-256 Merkle
root with inclusion proofs. OCC imports are strictly lazy.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

REQUIRED_THREAD_STAGES: tuple[str, ...] = (
    "source_kenforma",
    "brep_solid",
    "fea_dfm_verdict",
    "export_step",
    "drawing_svg",
    "fair_bom",
)


@dataclass(frozen=True)
class DigitalThreadArtifact:
    stage: str
    artifact_id: str
    media_type: str
    sha256_hex: str
    size_bytes: int
    metadata: tuple[tuple[str, str], ...] = ()

    def leaf_digest(self) -> str:
        canonical = json.dumps(
            {
                "stage": self.stage,
                "artifact_id": self.artifact_id,
                "media_type": self.media_type,
                "sha256_hex": self.sha256_hex,
                "size_bytes": self.size_bytes,
                "metadata": list(self.metadata),
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(b"\x00" + canonical).hexdigest()


@dataclass(frozen=True)
class MerkleProofStep:
    sibling_hex: str
    is_right: bool


@dataclass(frozen=True)
class MerkleInclusionProof:
    artifact_id: str
    leaf_hex: str
    root_hex: str
    steps: tuple[MerkleProofStep, ...]


@dataclass(frozen=True)
class BRepFingerprint:
    sha256_hex: str
    n_solids: int
    n_faces: int
    n_edges: int
    volume_mm3: float
    area_mm2: float
    bbox_mm: tuple[float, float, float, float, float, float]


@dataclass(frozen=True)
class DigitalThreadReport:
    part_id: str
    revision: str
    merkle_root_hex: str
    artifact_count: int
    stages: tuple[str, ...]
    artifacts: tuple[DigitalThreadArtifact, ...]
    chain_complete: bool
    missing_stages: tuple[str, ...]


def hash_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def hash_canonical_json(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _hash_node(left_hex: str, right_hex: str) -> str:
    data = b"\x01" + bytes.fromhex(left_hex) + bytes.fromhex(right_hex)
    return hashlib.sha256(data).hexdigest()


def compute_merkle_root(leaf_hashes: Sequence[str]) -> str:
    """Compute a deterministic domain-separated SHA-256 Merkle root."""
    if not leaf_hashes:
        return hashlib.sha256(b"").hexdigest()
    level = list(leaf_hashes)
    while len(level) > 1:
        if len(level) % 2 == 1:
            level.append(level[-1])
        next_level: list[str] = []
        for idx in range(0, len(level), 2):
            next_level.append(_hash_node(level[idx], level[idx + 1]))
        level = next_level
    return level[0]


def build_merkle_proof(
    leaf_hashes: Sequence[str],
    index: int,
) -> tuple[MerkleProofStep, ...]:
    """Build a sibling-hash inclusion proof for ``leaf_hashes[index]``."""
    if index < 0 or index >= len(leaf_hashes):
        raise IndexError(f"Leaf index {index} out of range (len={len(leaf_hashes)})")
    level = list(leaf_hashes)
    pos = index
    steps: list[MerkleProofStep] = []
    while len(level) > 1:
        if len(level) % 2 == 1:
            level.append(level[-1])
        if pos % 2 == 0:
            steps.append(MerkleProofStep(sibling_hex=level[pos + 1], is_right=True))
        else:
            steps.append(MerkleProofStep(sibling_hex=level[pos - 1], is_right=False))
        next_level: list[str] = []
        for idx in range(0, len(level), 2):
            next_level.append(_hash_node(level[idx], level[idx + 1]))
        level = next_level
        pos //= 2
    return tuple(steps)


def verify_merkle_proof(proof: MerkleInclusionProof) -> bool:
    """Verify that ``proof.leaf_hex`` hashes up to ``proof.root_hex``."""
    current = proof.leaf_hex
    for step in proof.steps:
        if step.is_right:
            current = _hash_node(current, step.sibling_hex)
        else:
            current = _hash_node(step.sibling_hex, current)
    return current == proof.root_hex


def fingerprint_occ_shape(shape: Any) -> BRepFingerprint:
    """Compute a deterministic topological & volumetric fingerprint of an OCC shape."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    def _count(top_type: Any) -> int:
        exp = TopExp_Explorer(shape, top_type)
        total = 0
        while exp.More():
            total += 1
            exp.Next()
        return total

    n_solids = _count(TopAbs_SOLID)
    n_faces = _count(TopAbs_FACE)
    n_edges = _count(TopAbs_EDGE)

    vprops = GProp_GProps()
    brepgprop.VolumeProperties(shape, vprops)
    volume_mm3 = float(vprops.Mass())

    sprops = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sprops)
    area_mm2 = float(sprops.Mass())

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    bbox_tuple = (
        round(float(xmin), 6),
        round(float(ymin), 6),
        round(float(zmin), 6),
        round(float(xmax), 6),
        round(float(ymax), 6),
        round(float(zmax), 6),
    )

    canonical = {
        "n_solids": n_solids,
        "n_faces": n_faces,
        "n_edges": n_edges,
        "volume_mm3": round(volume_mm3, 6),
        "area_mm2": round(area_mm2, 6),
        "bbox_mm": list(bbox_tuple),
    }
    return BRepFingerprint(
        sha256_hex=hash_canonical_json(canonical),
        n_solids=n_solids,
        n_faces=n_faces,
        n_edges=n_edges,
        volume_mm3=volume_mm3,
        area_mm2=area_mm2,
        bbox_mm=bbox_tuple,
    )


class DigitalThreadLedger:
    """Append-only Merkle-hashed digital thread ledger for a part revision."""

    def __init__(self, part_id: str, revision: str = "A") -> None:
        if not part_id.strip():
            raise ValueError("part_id must be non-empty")
        self.part_id = part_id
        self.revision = revision
        self._artifacts: list[DigitalThreadArtifact] = []
        self._by_id: dict[str, int] = {}

    def _normalize_meta(
        self,
        metadata: Mapping[str, str] | None,
    ) -> tuple[tuple[str, str], ...]:
        if not metadata:
            return ()
        return tuple(sorted((str(k), str(v)) for k, v in metadata.items()))

    def record_bytes(
        self,
        stage: str,
        artifact_id: str,
        payload: bytes,
        *,
        media_type: str = "application/octet-stream",
        metadata: Mapping[str, str] | None = None,
    ) -> DigitalThreadArtifact:
        if artifact_id in self._by_id:
            raise ValueError(f"Duplicate artifact_id: {artifact_id!r}")
        art = DigitalThreadArtifact(
            stage=stage,
            artifact_id=artifact_id,
            media_type=media_type,
            sha256_hex=hash_bytes(payload),
            size_bytes=len(payload),
            metadata=self._normalize_meta(metadata),
        )
        self._by_id[artifact_id] = len(self._artifacts)
        self._artifacts.append(art)
        return art

    def record_json(
        self,
        stage: str,
        artifact_id: str,
        payload: Any,
        *,
        media_type: str = "application/json",
        metadata: Mapping[str, str] | None = None,
    ) -> DigitalThreadArtifact:
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return self.record_bytes(
            stage=stage,
            artifact_id=artifact_id,
            payload=raw,
            media_type=media_type,
            metadata=metadata,
        )

    def record_occ_shape(
        self,
        artifact_id: str,
        shape: Any,
        *,
        metadata: Mapping[str, str] | None = None,
    ) -> tuple[DigitalThreadArtifact, BRepFingerprint]:
        fp = fingerprint_occ_shape(shape)
        meta = dict(metadata or {})
        meta.update(
            {
                "n_solids": str(fp.n_solids),
                "n_faces": str(fp.n_faces),
                "n_edges": str(fp.n_edges),
                "volume_mm3": f"{fp.volume_mm3:.6f}",
            }
        )
        payload = {
            "sha256_hex": fp.sha256_hex,
            "n_solids": fp.n_solids,
            "n_faces": fp.n_faces,
            "n_edges": fp.n_edges,
            "volume_mm3": round(fp.volume_mm3, 6),
            "area_mm2": round(fp.area_mm2, 6),
            "bbox_mm": list(fp.bbox_mm),
        }
        art = self.record_json(
            stage="brep_solid",
            artifact_id=artifact_id,
            payload=payload,
            media_type="application/vnd.kenforma.brep-fingerprint+json",
            metadata=meta,
        )
        return art, fp

    def _leaf_hashes(self) -> list[str]:
        return [art.leaf_digest() for art in self._artifacts]

    def merkle_root(self) -> str:
        return compute_merkle_root(self._leaf_hashes())

    def inclusion_proof(self, artifact_id: str) -> MerkleInclusionProof:
        if artifact_id not in self._by_id:
            raise KeyError(f"Unknown artifact_id: {artifact_id!r}")
        idx = self._by_id[artifact_id]
        leaves = self._leaf_hashes()
        return MerkleInclusionProof(
            artifact_id=artifact_id,
            leaf_hex=leaves[idx],
            root_hex=compute_merkle_root(leaves),
            steps=build_merkle_proof(leaves, idx),
        )

    def build_report(
        self,
        required_stages: Sequence[str] = REQUIRED_THREAD_STAGES,
    ) -> DigitalThreadReport:
        present = tuple(dict.fromkeys(art.stage for art in self._artifacts))
        present_set = set(present)
        missing = tuple(s for s in required_stages if s not in present_set)
        return DigitalThreadReport(
            part_id=self.part_id,
            revision=self.revision,
            merkle_root_hex=self.merkle_root(),
            artifact_count=len(self._artifacts),
            stages=present,
            artifacts=tuple(self._artifacts),
            chain_complete=len(missing) == 0,
            missing_stages=missing,
        )

    def to_manifest_dict(self) -> dict[str, Any]:
        report = self.build_report()
        return {
            "part_id": report.part_id,
            "revision": report.revision,
            "merkle_root_hex": report.merkle_root_hex,
            "chain_complete": report.chain_complete,
            "missing_stages": list(report.missing_stages),
            "artifacts": [
                {
                    "stage": art.stage,
                    "artifact_id": art.artifact_id,
                    "media_type": art.media_type,
                    "sha256_hex": art.sha256_hex,
                    "size_bytes": art.size_bytes,
                    "leaf_hex": art.leaf_digest(),
                    "metadata": dict(art.metadata),
                }
                for art in report.artifacts
            ],
        }
