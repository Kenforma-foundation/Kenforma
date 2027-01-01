"""Multi-threaded stress tests for kenforma.geometry.disk_cache write/sweep safety."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import threading
import warnings

from kenforma.geometry import disk_cache


def test_sweep_junk_preserves_active_temp_files_and_deletes_stale(tmp_path):
    """_sweep_junk skips in-flight _ActiveWriteGuard temps/stems but still cleans stale temps."""
    root = tmp_path / 'brep_cache'
    shard = root / 'd2'
    shard.mkdir(parents=True)
    kbc = shard / ('d2' + ('a' * 62) + '.kbc')
    sidecar = kbc.with_suffix('.json')
    tmp_kbc = disk_cache._temp_beside(kbc)
    tmp_json = disk_cache._temp_beside(sidecar)
    stale_tmp = shard / ('d2' + ('b' * 62) + '.kbc.tmp.1.2.stale')
    stale_tmp.write_bytes(b'stale')

    with disk_cache._ActiveWriteGuard(kbc, tmp_kbc, tmp_json):
        tmp_kbc.write_bytes(b'active-kbc')
        tmp_json.write_text('{"active": true}\n', encoding='utf-8')
        sidecar.write_text('{"committed_before_kbc": true}\n', encoding='utf-8')

        freed = disk_cache._sweep_junk(root)
        assert freed == len(b'stale')
        assert not stale_tmp.exists()
        assert tmp_kbc.is_file()
        assert tmp_json.is_file()
        assert sidecar.is_file()

    # Guard exit cleans up leftover unreplaced temps
    assert not tmp_kbc.exists()
    assert not tmp_json.exists()


def test_concurrent_same_key_writes_and_sweeps_emit_zero_warnings(tmp_path):
    """8 concurrent threads hammering the same cache key + _sweep_junk never race or warn."""
    root = tmp_path / 'brep_cache'
    shard = root / 'd2'
    key_hex = 'd2' + ('1' * 62)
    kbc = shard / f'{key_hex}.kbc'
    sidecar = shard / f'{key_hex}.json'
    barrier = threading.Barrier(8)
    errors: list[Exception] = []

    def worker(tid: int) -> None:
        try:
            barrier.wait(timeout=10.0)
            for step in range(12):
                tmp_kbc = disk_cache._temp_beside(kbc)
                tmp_json = disk_cache._temp_beside(sidecar)
                payload_bytes = f'brep-payload-{tid}-{step}'.encode('utf-8')
                with disk_cache._ActiveWriteGuard(kbc, tmp_kbc, tmp_json):
                    kbc.parent.mkdir(parents=True, exist_ok=True)
                    tmp_kbc.write_bytes(payload_bytes)
                    digest = disk_cache._sha256_file(tmp_kbc)
                    tmp_json.write_text(
                        json.dumps({'kbc_sha256': digest, 'tid': tid, 'step': step}) + '\n',
                        encoding='utf-8',
                    )
                    # Interleave sibling sweep while our temp files are active
                    disk_cache._sweep_junk(root)
                    disk_cache._atomic_replace(tmp_json, sidecar)
                    disk_cache._atomic_replace(tmp_kbc, kbc)
                disk_cache._sweep_junk(root)
        except Exception as exc:
            errors.append(exc)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        with ThreadPoolExecutor(max_workers=8) as pool:
            futs = [pool.submit(worker, i) for i in range(8)]
            for fut in futs:
                fut.result()

    assert errors == []
    cache_warns = [w for w in caught if 'cache write failed' in str(w.message).lower()]
    assert cache_warns == []
    assert kbc.is_file() and kbc.stat().st_size > 0
    assert sidecar.is_file()
    parsed = json.loads(sidecar.read_text(encoding='utf-8'))
    assert 'kbc_sha256' in parsed
    assert list(shard.glob('*.tmp.*')) == []
