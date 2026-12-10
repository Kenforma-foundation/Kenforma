"""Tests for pure-Python PDM/PLM local revision vault & lifecycle state machine."""

from __future__ import annotations

import subprocess
import sys

import pytest

from kenforma.plm.vault import (
    LifecycleState,
    LocalRevisionVault,
    VaultLockError,
    VaultStateError,
    next_revision_code,
)


def test_checkin_checkout_locks_and_lifecycle_transitions(tmp_path):
    vault_dir = tmp_path / 'vault'
    src = tmp_path / 'bracket.kenforma'
    src.write_text('# rev A v1\n', encoding='utf-8')

    vault = LocalRevisionVault(vault_dir)
    item = vault.create_or_checkin('BRK-100', src, user='alice', message='Initial draft')
    assert item.current_revision == 'A'
    assert item.latest.state is LifecycleState.WIP
    assert item.checked_out_by is None

    # Exclusive checkout lock contention
    vault.checkout('BRK-100', 'alice')
    with pytest.raises(VaultLockError, match='already checked out'):
        vault.checkout('BRK-100', 'bob')
    with pytest.raises(VaultLockError, match='checked out by'):
        vault.create_or_checkin('BRK-100', src, user='bob', message='Sneaky edit')
    with pytest.raises(VaultLockError, match='locked by'):
        vault.release_lock('BRK-100', 'bob')

    # Owner check-in updates WIP and releases lock
    src.write_text('# rev A v2\n', encoding='utf-8')
    item = vault.create_or_checkin('BRK-100', src, user='alice', message='Updated fillet')
    assert item.checked_out_by is None

    # Illegal direct WIP -> RELEASED jump refused
    with pytest.raises(VaultStateError, match='Illegal lifecycle transition'):
        vault.transition_state('BRK-100', LifecycleState.RELEASED, user='alice')

    # Legal WIP -> IN_REVIEW -> RELEASED
    vault.transition_state('BRK-100', LifecycleState.IN_REVIEW, user='alice')
    item = vault.transition_state('BRK-100', LifecycleState.RELEASED, user='lead')
    assert item.latest.state is LifecycleState.RELEASED

    # Immutable RELEASED revision refuses in-place check-in & checkout
    with pytest.raises(VaultStateError, match='only WIP'):
        vault.create_or_checkin('BRK-100', src, user='alice', message='Overwrite released')
    with pytest.raises(VaultStateError, match='immutable'):
        vault.checkout('BRK-100', 'alice')

    # Bump A -> B into WIP and check in new content
    item_b = vault.new_revision('BRK-100', user='alice')
    assert item_b.current_revision == 'B'
    assert item_b.latest.state is LifecycleState.WIP
    assert len(item_b.revisions) == 2

    src.write_text('# rev B v1\n', encoding='utf-8')
    vault.create_or_checkin('BRK-100', src, user='alice', message='Rev B wall thicken')

    # Persistence across fresh LocalRevisionVault reload
    reloaded = LocalRevisionVault(vault_dir)
    r_item = reloaded.get_item('BRK-100')
    assert r_item.current_revision == 'B'
    assert len(r_item.revisions) == 2
    assert r_item.revisions[0].state is LifecycleState.RELEASED
    assert r_item.revisions[1].state is LifecycleState.WIP

    # Integrity check passes before tampering, catches SHA-256 tamper after corruption
    ok_rep = reloaded.verify_integrity()
    assert ok_rep.ok is True
    assert ok_rep.checked_blobs == 2
    assert ok_rep.to_dict()['ok'] is True

    blob_file = vault_dir / r_item.latest.stored_relpath
    blob_file.write_bytes(b'CORRUPTED')
    bad_rep = reloaded.verify_integrity()
    assert bad_rep.ok is False
    assert any('SHA-256 mismatch' in err for err in bad_rep.errors)


def test_revision_code_increment():
    assert next_revision_code('A') == 'B'
    assert next_revision_code('Z') == 'AA'
    assert next_revision_code('AZ') == 'BA'


def test_zero_occ_qt_import_probe():
    code = (
        'import sys\n'
        'from kenforma.plm.vault import LifecycleState, LocalRevisionVault\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
