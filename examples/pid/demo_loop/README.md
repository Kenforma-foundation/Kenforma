# Demo water-cooling loop

A generic closed water-cooling loop used to exercise `python -m kenforma.pid`.
Every size, rating, and model is labelled TBD, ASSUMED, or ENGINEERING
ESTIMATE. There are no vendor part numbers.

Source of truth is YAML under `passes/<pass-id>/source/`. Lists, the
cause-and-effect matrix, the sheet PDF, CHANGES, and MD5SUMS are generated.
Do not hand-edit anything under `generated/`.

```bash
pip install -e '.[pid]'
cd examples/pid/demo_loop

python -m kenforma.pid build passes/pass-01
python -m kenforma.pid check passes/pass-01

python -m kenforma.pid new-pass \
  --from passes/pass-01 \
  --patch patches/pass-02.py \
  --to passes/pass-02-rebuild

python -m kenforma.pid build passes/pass-02
python -m kenforma.pid check passes/pass-02
python -m kenforma.pid diff passes/pass-01 passes/pass-02
python -m kenforma.pid freeze passes/pass-02
```

Pass 2 retires flow indicator `FI-1001` (that number is never reused for
prefix `FI`) and adds temperature indicator `TI-1002`. The changelog is
append-only. Graphviz (`dot`) and pyDEXPI are optional; the build skips
them with a printed message when they are absent. For DEXPI export,
install `pip install -e '.[pid,dexpi]'`.

The loop: tank → isolation valve → pump → isolation valve → flow element
→ heat exchanger → isolation valve → tank. Makeup water arrives off-sheet.
A pressure relief valve on the pump discharge ends at a vent. High
temperature (`TSHH-1001`) trips the pump.
