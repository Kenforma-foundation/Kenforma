"""Clash pair pins.

Hull against each wing root, distance 0. #2607 removed the engine ×
wing overlaps. A cannon breech that only touches a wing along a line
(distance 0, no shared volume) is not a clash and is not in this set.
The thin probe must not add a cannon × wing pair, or an engine × wing
pair, beyond it.

The turbojet golden set is the empty set. Pair-outcome sequences are
compared same-run against main's clash path (the test-only switch in
``kenforma.assembly.clash``). The golden list records the main sha
the sequence is measured against and the fixture pin the 22 blobs
were copied from.
"""

from __future__ import annotations

import hashlib
import json


STARFIGHTER_CLASHES = frozenset({
    frozenset({'hull', 'wing_0'}),
    frozenset({'hull', 'wing_1'}),
    frozenset({'hull', 'wing_2'}),
    frozenset({'hull', 'wing_3'}),
})

#: Lead's target: ``find_clashes(micro_turbojet) == []``.
TURBOJET_CLASHES = frozenset()

#: ``origin/examples/micro-turbojet`` commit the original 22 blobs were
#: copied from (#2548 head ``9cf82e75``). #3026 rewrote five of those
#: blobs (assembly header + four blade rows); the other seventeen
#: still match that pin.
TURBOJET_FIXTURE_PIN = 'd64f4b775e95c9427c4e3dc9d6d4f1d5e5608b53'

#: ``origin/main`` whose clash path :func:`main_clash_path` restores
#: (re-recorded at ``e2e9ed59`` after the main merge). Outcome identity
#: is same-run against that path.
TURBOJET_OUTCOME_MAIN_SHA = 'e2e9ed59e56f4103e87dfec953792460839a340c'

#: Git blob ids of the 22 files under ``tests/fixtures/micro_turbojet/``.
#: #3026 rewrote the four blade-row files and the assembly header;
#: ``airfoils.py`` sits beside them and is not a 23rd blob. The
#: shipped example under ``examples/micro_turbojet/`` is a byte-for-
#: byte copy of those 22 files plus ``airfoils.py``; the assembly
#: header run-path was updated to that folder (comment only).
TURBOJET_BLOBS = {
    'micro_turbojet.kenforma': 'e3e38065b1f517ae93c2366a052efb30068491aa',
    'micro_turbojet_bearing.kenforma': 'e1ca5c89c4e21a48d2302c85bcbeb3f1be23ab04',
    'micro_turbojet_casing.kenforma': 'bf9b3cb6541421fc73094e6f97d84885aad69585',
    'micro_turbojet_combustor_head.kenforma': '19a6787fe33df483b4a2ab84be3f2de1ca7e3cdd',
    'micro_turbojet_compressor.kenforma': 'a650fab9a15a1af0a86eda7b94fe81d56d8dcb61',
    'micro_turbojet_diffuser.kenforma': 'd038528a94727f4c324ded9f0668d9efcc2c2fdb',
    'micro_turbojet_exhaust.kenforma': 'e7d60308888c66e32313a007507704e44af6d754',
    'micro_turbojet_fuel_manifold.kenforma': 'cae4cf4cd3aa240f5e012011597bb4c73ab16b1d',
    'micro_turbojet_housing_rear.kenforma': '2c3778fdb42e18e8fc208a7585000eda0a4d72aa',
    'micro_turbojet_intake.kenforma': '75bdc5ef56d6e79c9a5bc602c73df29a789a7462',
    'micro_turbojet_liner_inner.kenforma': '20c8a740c549d634391c458bb658e117787f0504',
    'micro_turbojet_liner_outer.kenforma': '9bff25e7be7652e24d785cc03fe1d0c7c7912340',
    'micro_turbojet_ngv.kenforma': '6cc6f0096414e8b3ad082d5a828daa9110ead989',
    'micro_turbojet_nut.kenforma': '1b3fdc832af2bec5b911872b778a908604af3de1',
    'micro_turbojet_nut_hot.kenforma': '886d04978fb9f36dafc35d6c5b7d099f1d4a338b',
    'micro_turbojet_screw.kenforma': '4f06e2446b0313f5dd8340d4b3b8816c473f6086',
    'micro_turbojet_shaft.kenforma': '73638e2873bc103c3fc61ef22d4a7c9e7893fb14',
    'micro_turbojet_sleeve_aft.kenforma': '5c1e82b4d3f42d7815de960cde38108f2d38c6fb',
    'micro_turbojet_sleeve_front.kenforma': '28c2b6855f6cc25a2cf5636f2340a8b1fa48bf1e',
    'micro_turbojet_tunnel.kenforma': '41de2772be6d3bb3b1e4b890a5fd5679af54d44e',
    'micro_turbojet_turbine.kenforma': '862f24acc8b7c444b8dff930b2b64d4648cfa03d',
    'micro_turbojet_vaporiser.kenforma': '3df7efa2d2488759c673f9e5b62b89e584f14918',
}


def outcome_sha256(rows) -> str:
    """Stable digest of a pair-outcome sequence."""
    payload = json.dumps(list(rows), separators=(',', ':'), ensure_ascii=True)
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()
