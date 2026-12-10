# Contributing to Kenforma

**Status:** Wave 220 leftover (Decision 4′ 0.1 IN / Foundation Decisions 1–2).
**STATUS.md:** left for Planner.

This is how a human or agent contributes to this tree. It is not a
foundation Technical Steering Committee, a CLA, or a redo of the
Wave 219 install path (#1459).

---

## License

Kenforma uses the Foundation-locked split in [`LICENSE`](LICENSE):

| Component | License | Text |
| --- | --- | --- |
| Geometry kernel, SDF renderer, drawings engine | AGPL-3.0 | [`LICENSE.kernel`](LICENSE.kernel) |
| Format spec, parser, CLI, conformance suite, desktop application | Apache-2.0 | [`LICENSE.desktop`](LICENSE.desktop) |

Locked 2026-09-20. See [`GOVERNANCE.md`](GOVERNANCE.md). Apache 2.0 for the
format spec, parser, CLI, conformance suite, and desktop application; AGPL 3.0 for
the geometry kernel, SDF renderer, and drawings engine. Do not invent a
file-by-file SPDX map in a drive-by PR.

Company products (hosted registry, controlled / ITAR tier, connectors)
are not contributed here. For commercial licensing or support, contact
hello@kenforma.org.

DualBrep / CADFS stay parked. `smooth_union` is still unbuilt.

---

## Developer Certificate of Origin

Contributions use a **Developer Certificate of Origin**, not a CLA. The
certificate is [`DCO.txt`](DCO.txt) (DCO 1.1).

Every commit must carry a sign-off:

```text
Signed-off-by: Your Name <you@example.com>
```

`git commit -s` adds that line. The sign-off is your certification of
DCO 1.1 (a)–(d). Do not sign off for someone else.

---

## Governance (now)

Andrew Duggleby is BDFL on `main`
([`GOVERNANCE.md`](GOVERNANCE.md)). There is **no sitting foundation
TSC** and this file does not invent one. Semver tags are Andrew's cuts.

---

## Bug reports & feature requests

Use [GitHub Issues](https://github.com/Kenforma-foundation/kenforma/issues/new/choose)
with the **Bug report** or **Feature request** template. That is the
intake for reporters outside this tree.

Do not open a pull request for discussion-only. A PR is for a change
you are ready to land.

When you contribute code, the DCO still applies: every commit must be
signed off (`git commit -s`). See [Developer Certificate of Origin](#developer-certificate-of-origin).

---

## What this leftover is not

* A redo of #1459 (`INSTALL.md`, `docs/first-hour.md`, Help → Hour path).
* A Planner fold of `docs/STATUS.md` — do not edit that file here.
* DualBrep / CADFS (parked).
* A license-header sweep of every source file.
