"""Unit tests for double-buffered async artifact writer."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from kenforma.export.async_artifact_writer import AsyncArtifactWriter


def test_async_artifact_writer_atomic_rename_and_sha256(tmp_path: Path) -> None:
    payloads = [
        (tmp_path / "out_a.step", b"ISO-10303-21;\n" + b"A" * 150_000),
        (tmp_path / "sub" / "out_b.svg", b"<svg>" + b"B" * 90_000 + b"</svg>"),
        (tmp_path / "out_c.bin", b""),
    ]

    with AsyncArtifactWriter(max_buffered_jobs=2) as writer:
        ids = [writer.submit_bytes(p, data, chunk_size=16_384) for p, data in payloads]
        assert ids == [0, 1, 2]
        receipts = writer.wait_all()

    assert len(receipts) == 3
    for receipt, (path, data) in zip(receipts, payloads):
        assert receipt.target_path == path
        assert receipt.bytes_written == len(data)
        assert receipt.sha256_hex == hashlib.sha256(data).hexdigest()
        assert path.read_bytes() == data

    # Ensure zero leftover temp files in output dirs
    leftovers = list(tmp_path.rglob("*.tmp.*"))
    assert leftovers == []


def test_async_artifact_writer_chunk_streaming_and_errors(tmp_path: Path) -> None:
    target = tmp_path / "streamed.dat"
    chunks = [b"chunk-1-", b"chunk-2-", b"chunk-3"]
    with AsyncArtifactWriter(max_buffered_jobs=1) as writer:
        writer.submit_chunks(target, chunks)
        receipts = writer.close()

    assert len(receipts) == 1
    assert receipts[0].chunk_count == 3
    assert target.read_bytes() == b"chunk-1-chunk-2-chunk-3"

    with pytest.raises(RuntimeError):
        writer.submit_bytes(tmp_path / "late.dat", b"x")
    with pytest.raises(ValueError):
        AsyncArtifactWriter(max_buffered_jobs=0)
