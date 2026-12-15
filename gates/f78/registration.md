# F78 registration: the own sparse thermal network against PACT at fixed conductivity

Written 15 Dec 2026, after the dry run and before the gated run. Task a10-upstream-cert (ambition a10). Draft:
`draft.md`.

- **Question.** Does the ported network (`opentsense/thermal/network.py`, open3d-thermal's cert-network network)
  reproduce OpenTSense's captured PACT tile operators at fixed conductivity?
- **The change.** `network.py` and `tests/test_network.py` (committed): one material per edge in PACT's resistor
  layout, rows in our order, a refusal for a second sink or a cold plate.
- **Comparison.** `dry/parity.py`, per stack: the response of each die's source plane to 1 W spread over each of
  G109's 10 x 10 bins (200 right-hand sides), from the network and from PACT's captured matrix through
  `native.solver`. Statistic: the largest relative difference |R_net - R_PACT| / |R_PACT| over all 200 x 2 x 60 x 60
  entries.

  | Stack | PACT matrix |
  |---|---|
  | g71_3d | `gates/g71/runs/main/3d/operator/pact.A.npz` |
  | f74_fresh | `gates/f74/runs/op-f74_fresh/pact.A.npz` |

- **Bar (owner, 14 Dec 2026: "do your recs", decision D19).** PASS when the statistic is at most 1e-6 on both
  stacks; FAIL otherwise.
- **Validity (INVALID, not FAIL).** Every pinned file's SHA-256 matches below before the run; the output records the
  stack and matrix digests and they match the pins; both stacks are present, with 118800 nodes each, and each records `htc_scale` 1.0 (the command carries no `--htc-scale`). An INVALID run
  may be replaced once.
- **Seen before registering.** The dry run computed this statistic on both stacks with the same code (except the
  control option): 3.69e-8 (g71_3d) and 3.67e-8 (f74_fresh), `dry/parity.json`. The control, a 1% wrong sink film
  on the network side (`--htc-scale 1.01`, g71_3d), gave 1.26e-2, `dry/control.json`, so the bar can fail. The
  smallest PACT entry is 1.63 K/W, so the relative difference needs no floor. The gated run is deterministic and is
  expected to reproduce the dry numbers; it confirms them from the pinned bytes.
- **Prediction.** PASS, with both statistics between 1e-8 and 1e-7.
- **What it does not show.** Both stacks are symmetric in y, so a row flip is invisible here (covered by
  `test_tiles_follow_the_material_map_rows`). Fixed conductivity only: k(T) and the supply loop are later a10 pieces.
  One sink film model (PACT's NoPackage film).
- **Run plan and cost.** `python gates/f78/dry/parity.py gates/f78/runs/gated/parity.json` through the slot queue
  (medium, 3 GB, about 10 min; the dry run took about 3 min of network time per stack). Verdict from
  `runs/gated/parity.json` (`<stack>.max_rel_diff`), written to `README.md`.

## Pins (SHA-256 of the committed LF bytes unless marked)

| File | SHA-256 |
|---|---|
| `opentsense/thermal/network.py` | 0650b501a7835318798ae2d1a752754086525db5702ace301a21c6db8842d5e2 |
| `opentsense/thermal/native.py` | 310a65988a2b824d82f9e8b87d1501a81f45c018e5eacc4ad3230b5a6afabb85 |
| `opentsense/stack/to_pact.py` | 1385b1434bf579dd4ac27f51d4cb7389b3c48dd8c05b558b3d9cf8869910578a |
| `opentsense/stack/model.py` | 99d9afbe84ccdea8d0375c593914341535d5907a4f5503327856797932f5a572 |
| `opentsense/manifest.py` | 01b2e21768af404d400b7332bda5acd49aad96bb0b8ce60919fd2974ecbfe7f4 |
| `gates/g84/make_cases.py` | 03defb21a0b6d5d8422a5ba5a5ba471ef7bedbe318d8f304e0d55499747f39b4 |
| `gates/f78/dry/parity.py` | b7f9ce3d6c8d1556caff481cdc45028b635640a505d6363915f280cc4defc25d |
| `configs/stacks/g71_3d.yaml` | 2ec9d132844bcb400620afe20913fd5aaa66d2d48f767fcfbe9d8ba79330ee45 |
| `configs/stacks/f74_fresh.yaml` (untracked, on-disk CRLF bytes as F74's build records them; LF form e5136c4d43b955ab17b5c43247125fe4d9030dd1bd6f0883d42c369ba2db4d4f) | 31581d1340930545d40837166c47b994a71013c3269a38ebdae6887b33289616 |
| `gates/g71/runs/main/3d/operator/pact.A.npz` (untracked, on-disk bytes) | 4c2f7a2218ee737c342b1e2c415964f8d48cc6db782512a878c7136b131f7ef8 |
| `gates/f74/runs/op-f74_fresh/pact.A.npz` (untracked, on-disk bytes) | 8e990125dc904e561b4e2dcd61e2d7f0d6f0e06f517319a6de1f62f8d6c387d3 |

Amendments go below, dated, each with its reason. A valid FAIL is never re-run.
