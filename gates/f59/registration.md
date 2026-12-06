# F59 registration (written 30 Nov 2026, after the dry run, before the gated run)

### F59: Does G107's buried-die sensor budget hold with backside power delivery? (RQ3; todo-gates F59) · REGISTERED

- **Why.** Every benchmark stack keeps the logic die's bulk silicon, which spreads heat sideways. Backside power
  delivery (BSPDN) thins it to about a micron and puts the power network under it. G60 (exploratory, one die) saw
  1.6 to 2.5x higher peaks and a much larger sensor need. Draft and dry run: `draft.md`.
- **Change** (`variant.py`, values ASSUMED and stated in `draft.md`). The logic die (G71 `bot`, S2 `base`) is thinned to
  1 um of silicon with its source in the top 0.5 um, turned frontside up (S2's BEOL moves above it; G71's stack has
  no BEOL), with a 3 um backside power layer (k 10 W/m K, isotropic) under it; its bulk silicon is removed, the 3D
  partner die being the carrier. **Gated arm: no carrier, k 10.** Reported arms: k 3, k 30, and a 50 um silicon
  carrier on a 1 um oxide bond.
- **Path.** `run.sh` (OpenTSense image sha256:bc6e5483...): PACT capture of every arm of both stacks
  (`variant.py`), 3D-ICE on the gated g71 capture (`dry/ice_check.py`). `run.py` (host): per arm, F59's case sets
  through G84's `make_cases` with F59's solvers (`cases.py`; v1-g71 as G107's, v2-g71 and v2-s2 as G110's), G107's
  budget (`../g107/dry/budget.py` `main`, unchanged) on v1-g71, and G110's full estimator set on v2-g71 / v2-s2.
  `evaluate.py` scores `scores.json` into `result.json`. Run: `bash gates/f59/run.sh gates/f59/runs/main` (heavy slot,
  2 GB, minutes), then `python gates/f59/run.py gates/f59/runs/main` (medium slot, 3 GB, about 40 min: the dry check
  took 2,241 s for four arms) and `python gates/f59/evaluate.py gates/f59/runs/main`.
- **Pins.** `run.py` hashes, before its attempt file and again at the end, its own and every called file, every arm's
  capture, the 3D-ICE record, every loaded repo module and every file the case builds read (`case_inputs.json`, 56
  paths: CPU timelines, TPU maps, parent operators); any missing file stops it before the attempt, any change stops it
  without a record. The 3D-ICE record must name this run's gated g71 capture (`ref_sha256`). Frontside parity is
  checked before any arm is built, and the gated v1-g71 case set must equal the dry record's before G107 scores.
- **Gated data: G107's budget on chips 31 to 40** (unseen: G107 gated 21-30, F59's dry run used 1-5), salt 107,
  `ring_osc`, independent offsets and G105's correlated offsets (share 0.8, length 3 mm), G107's ten site sets, the
  buried die's field-model RMSE, group median per chip, mean over the 10 chips.
- **D1, pass if all hold (does G107's two-sensor budget survive?):** `bot2/uniform` <= 0.65 K (independent) and
  <= 0.69 K (correlated); `bot2/uniform` minus `bot8/uniform` <= +0.25 K on both offset models.
- **D2, pass if all hold (does placement recover the budget?):** independent offsets: `bot2/greedy_a` minus
  `bot8/uniform` <= -0.25 K, `bot2/greedy_a` <= 0.75 K, and `bot2/uniform` minus `bot2/greedy_a` >= 0.25 K; both
  offset models: `bot4/greedy_a` minus `bot8/uniform` <= -0.25 K and `bot4/greedy_a` <= 0.65 K (independent) /
  0.69 K (correlated).
- **Validity (INCONCLUSIVE, not FAIL).**
  - Frontside parity: F59's frontside path (`cases.build` with no capture) rebuilds G84's v1 (f5941ad7...) and G110's
    v2-g71 (ad8dcd19...) and v2-s2 (f5e8caf0...) case sets bit for bit.
  - Plumbing: F59's solver against the arm's own PACT solve, every die of both stacks, gated arm, max <= 0.005 K.
  - 3D-ICE against PACT on the gated g71 variant at seed-0 power, buried die: max <= 0.50 K and <= 1.5% of the peak.
  - The change moved the field: logic-die nominal peak rise (BSPDN minus frontside) > 5 K and > 10% on g71, > 1 K
    and > 2% on s2. Control: the same rule applied to the frontside against itself must not pass.
  - G107 integrity: case set sha256, placed sites, buried die and placement noise equal the dry record's
    (`dry/score/g107_bspdn.json`, checked by `budget.main` before any chip is scored); chips 31-40; salt 107;
    `ring_osc`; both offset models; all 200 runs (2 offsets x 10 sets x 10 chips); every RMSE finite; `complete` and
    `inputs_unchanged`, with F59's files among the hashed inputs.
  - Sanity: on the gated arm the field model beats the average (CI below 0) for `bot8/uniform`, `bot2/greedy_a`,
    `bot4/greedy_a`, `joint12/greedy_a` and `joint16/greedy_a` on every chip and offset model; G110's two sanity
    controls hold on both BSPDN stacks (field model minus average peak error CI below 0; `ridge_map_a10000` minus
    `ridge_map` CI above 0).
  - All four arms present; plumbing and peak records for both stacks and every die; every G107 run carries both RMSE
    fields; `run.py`'s input sha256s equal at the start and the end; the 3D-ICE record is this run's capture. A
    record that cannot be read is INCONCLUSIVE.
- **Reported, not gated.** G110's full estimator set on the BSPDN v2-g71 and v2-s2 test splits (mean group median
  peak error, RMSE, pow_rel on the logic die) with contrasts 1a (ridge_map minus field_model, peak), 1b (ridge_map
  minus bayes_ref, pow_rel) and 2 (3-seed MLP minus ridge_map, peak) by paired group bootstrap (10,000 resamples,
  seed 0), with no holds / ties labels (G110's floors were measured on the frontside stacks). Every arm's peaks,
  plumbing, G107 means and G110 scores. `p_asap7_ring` (G110's second profile) is not run.
- **Disclosed from the dry run.** G110's harness is deterministic and the dry run scored its fixed test split, so
  the reported G110 numbers are already known (`draft.md`; g71 bot field_model peak error 0.13 -> 2.58 K,
  ridge_map 0.14 -> 2.81 K, from `dry/score_g109cpu/`); that is why G110 is reported, not gated. G107 on chips 1-5, buried die, mean field-model
  RMSE (independent / correlated): `bot8/uniform` 0.99 / 1.11 K, `bot2/uniform` 1.02 / 1.17 K, `bot2/greedy_a`
  0.60 / 0.84 K, `bot4/greedy_a` 0.43 / 0.68 K. The field model beat the average on all 5 chips for every listed set.
  Peak rise: g71 bot 50.5 -> 88.4 K, s2 base 40.7 -> 43.5 K; 3D-ICE 0.43 K; plumbing max 0.0050 K. The runner's
  dry check (chips 1-2, `dry/runsh_check/result.json`): every validity check true, including G110's two sanity
  controls on the gated arm (field model minus average, peak: g71 -7.32 K, CI -7.68 to -6.83; s2 -2.91, CI -5.80
  to -0.58; `ridge_map_a10000` minus `ridge_map`: g71 +4.76, CI 4.47 to 5.27; s2 +2.63, CI 0.71 to 5.26); D1 and
  D2 both fail there (2 chips; D2 fails only on `bot4/greedy_a` <= 0.69 K correlated, 0.77 K).
- **Prediction.** D1 fails (dry chips 1-5: `bot2/uniform` 1.02 / 1.17 K against 0.65 / 0.69 K); D2 is close, its
  tightest part `bot4/greedy_a` <= 0.69 K correlated (dry 0.68 K on chips 1-5, 0.77 K on chips 1-2).
- **A fail means.** D1: a registered D1 criterion is missed for G107's tested layouts on a bulk-free BSPDN logic
  die (the uniform two-sensor buried budget is above its absolute limit, or more than 0.25 K above `bot8/uniform`).
  D2: a registered D2 criterion is missed for the tested greedy layouts (two or four greedy buried sensors); it does
  not by itself give a minimum sensor count.
- **Not claimed.** Effective isotropic layers, assumed thicknesses and k, no carrier in the gated arm (with the 50 um carrier the g71
  buried-die peak ratio falls from x1.75 to x1.19), no PDN electrical model (IR drop is F60), only the logic die changes,
  steady state, one sensor class.
- **Who fixed the bars.** The student delegated the choice to two reviewers and the author's triage (29 Nov; 30 Nov:
  "ok do all these gates"). Two reviewers set bars independently from the same brief (`cleanup/f59_bar_brief.md`
  in the project notes); each part takes the stricter of the two:

  | Part | Reviewer 1 | Reviewer 2 | Registered |
  |---|---|---|---|
  | Data | G107 chips 31-40, both offset models; G110 reported | G107 chips 31-40; G110 reported | reviewer 1 |
  | D1 absolute | `bot2/uniform` <= 0.65 / 0.69 K | `bot2/uniform` <= 0.75 K | reviewer 1 |
  | D1 relative | <= +0.25 K vs `bot8` | <= +0.25 K vs `bot8` | equal |
  | D2 `bot2/greedy_a` | <= -0.25 K vs `bot8` (indep) | <= 0.75 K and >= 0.25 K below `bot2/uniform` (indep) | both |
  | D2 `bot4/greedy_a` | <= -0.25 K vs `bot8` and <= 0.65 / 0.69 K, both offsets | none | reviewer 1 |
  | Gated arm | no carrier | no carrier | equal |
  | Plumbing | <= 0.01 K | <= 0.005 K | reviewer 2 |
  | 3D-ICE | <= 1.0 K and <= 1.5% | <= 0.50 K | both |
  | Peak rise | > 5 K and 10% (g71), > 1 K and 2% (s2) | > 1 K, with a frontside control that must trip | both |
  | Sanity | field model beats average (5 sets, every chip); G110 controls | none | reviewer 1 |

  Design changes they asked for (capture folder and parameter check, frontside path, G107 run
  pinned to the dry record and chips 31-40, restore of G84's solvers, atomic and checked 3D-ICE record) were made
  before registration. The runner's own frontside parity check then found that `cases.py` built v2 from G84's
  default CPU run, not G109's (`g81b/runs/g109-ibex-tt`); fixed before registration (L135), and the dry G110 numbers
  above are from the rebuilt case sets. `run.sh` was run once into `dry/runsh_check/`: all eight captures equal the
  dry ones bit for bit and the 3D-ICE record has the same thermal numbers (it now also names its capture's
  `ref_sha256`); the runner was then dry-checked there on chips 1-2, not
  31-40.

Amendments go below, dated, each with the reason. Never re-run until it passes.
