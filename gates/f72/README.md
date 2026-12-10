# F72: does posterior certainty rank base-die sensor layouts on a 12-die stack, on unseen programs?

**Verdict: INCONCLUSIVE** (4 Dec 2026; local CPU run of `run.py gated`, `record/gated/result.json`, sha256
`d9c65208...`). Every bar held: the field model's posterior certainty (`cert`) ranked layouts at pooled concordance
0.742 (bar 0.70), +0.066 over `hot_min` (bar +0.03), +0.102 over `hot_dist` and +0.185 over `cover` (bars +0.05), and
at least 0.699 at every k (bar 0.60). But the registered precondition failed: at k = 1 and k = 2 the random layouts'
errors spread by 0.046 K and 0.0499 K, under the 0.05 K floor (the relative spreads, 0.26 and 0.29, cleared 0.20). By
the registration that makes the run INCONCLUSIVE; it is not re-run. The registration expected INCONCLUSIVE or FAIL.

F72 was run for the record: the buried-die design-rule direction was dropped before registration. Registration:
[registration.md](registration.md) (F68's bars; wording edited 9 Dec, see "Wording edit"). Design and rehearsal:
[draft.md](draft.md).

## In plain terms

F72 is F68 on a deeper stack: S2 rebuilt with 11 DRAM dies over the base die (12 dies). For 100 random layouts of k
base-die sensors (k = 1, 2, 4, 8), the field model estimates the base die on 6 programs new to the benchmark; a
layout's error is the base-die peak error. A design rule should rank layouts by that error before any test data
exists. `cert` is the model's own predicted uncertainty for a layout; the rivals are geometric rules. Concordance is
the share of same-k layout pairs a score orders the same way as their errors (0.5 chance, 1.0 perfect). The
precondition asks whether layouts differ enough, in kelvin, for a ranking to matter.

## Gate (sealed, one run)

| Rule | Bar | Got | Holds |
|---|---|---|---|
| Precondition, k = 1 | rel >= 0.20, abs >= 0.05 K | rel 0.261, abs 0.046 K | **no** (abs) |
| Precondition, k = 2 | same | rel 0.289, abs 0.0499 K | **no** (abs) |
| Pooled `cert` | >= 0.70 | 0.742 | yes |
| `cert` - `hot_dist`, `cert` - `cover` | >= 0.05 each | +0.102, +0.185 | yes |
| `cert` - `hot_min` | >= 0.03 | +0.066 | yes |
| `cert` at every k | >= 0.60 | min 0.699 (k = 1) | yes |

Source: `result.json` `spread`, `pooled`, `per_k`, `bars`, `precondition`.

| k | `cert` | `hot_dist` | `hot_min` | `cover` | `random` |
|---|---|---|---|---|---|
| 1 | 0.699 | 0.611 | 0.611 | 0.560 | 0.484 |
| 2 | 0.732 | 0.601 | 0.670 | 0.569 | 0.425 |
| 4 | 0.751 | 0.685 | 0.740 | 0.595 | 0.563 |
| 8 | 0.787 | 0.665 | 0.685 | 0.506 | 0.463 |
| pooled | 0.742 | 0.640 | 0.676 | 0.557 | 0.484 |

Source: `result.json` `per_k`, `pooled`.

| Validity check | Result |
|---|---|
| `record/gated/started` created before any read; pins (676 files, `117ac7b8...`) at read and before recording | hold (`inputs_sha256`) |
| `s2_n(8)` equals G93's S2; G109's S2 rebuilt on the 9-die operator, readings within 1e-4 K | hold, max deviation 0.0 K (`g109_readings_dev_K`) |
| Plumbing <= 0.01 K on both stacks; 6 registered programs, disjoint from every spent set | hold |
| 100 distinct layouts per k, k distinct sites each; finite outputs | hold |
| Pooled `random` in [0.45, 0.55] | 0.484 |
| Median `cert` falls with k | 0.085 / 0.084 / 0.081 / 0.076 K (`diagnostics.median_cert_K`) |
| Field model at G109's 8 sites beats Average | 0.177 vs 2.259 K (`reference.g109_8`, `diagnostics.average_peak_err_K`) |

Cases sha256 `68b519c4...` (`cases_sha256`); fit set `72876914...`; layout seed 7273; run time 150 s (`wall_s`).

## Reported, outside the verdict

**Why the spread is small.** On 12 dies the 11 DRAM dies' sensors already pin the base die: with no base sensor the
peak error is 0.179 K, and G109's 8 sites give 0.177 K (`reference`). Random single sensors range 0.137-0.183 K
(p10-p90), so the best and worst ordinary layouts differ by under 0.05 K. Placement still matters at the edges: the
share of random layouts beating k = 0 rises 68 / 72 / 79 / 89% and the best layout reaches 0.102 / 0.108 / 0.086 /
0.063 K at k = 1 / 2 / 4 / 8.

**What ranking by `cert` would have bought.** Mean error of the 10 layouts each score ranks best, against all 100:

| k | `cert` top 10 (K) | `hot_min` top 10 (K) | `hot_dist` top 10 (K) | all 100 (K) |
|---|---|---|---|---|
| 1 | 0.133 | 0.146 | 0.146 | 0.169 |
| 2 | 0.124 | 0.147 | 0.159 | 0.164 |
| 4 | 0.116 | 0.131 | 0.145 | 0.156 |
| 8 | 0.093 | 0.119 | 0.103 | 0.136 |

Source: computed from `result.json` `rows` (stable sort on each score; `hot_min` equals `hot_dist` at k = 1).

| Program | k = 0 (K) | G109's 8 sites (K) |
|---|---|---|
| nettle-arcfour | 0.098 | 0.072 |
| duff | 0.106 | 0.123 |
| compress | 0.107 | 0.075 |
| mergesort | 0.170 | 0.192 |
| frac | 0.252 | 0.248 |
| dijkstra | 0.339 | 0.352 |

Source: `diagnostics.per_program_peak_err_K`.

**Against F68 and the rehearsal.** `cert` pooled: F68 (9 dies, its fresh programs) 0.684; rehearsal (12 dies, F68's
programs) 0.645; F72 (12 dies, fresh programs) 0.742. The two 12-die runs change programs, case seed and layout seed
together and differ by 0.10, so one program-and-seed draw can move the concordance by about that much; these runs
cannot say how much of it is the programs.

## Caveats

- One gate, six programs, one stack; layout pairs share programs and noise, so no p-value (registered).
- F68 and F72 change programs, seeds, depth and total power together; these runs cannot say how much of the gap between them is due to depth.
- The precondition missed by 0.004 K (k = 1) and under 0.0001 K (k = 2). The bar is registered and stands; the near-miss is
  reported, not rescued.
- The design-rule direction was dropped before the run; this result does not reopen it by itself.

## Files

| File | What |
|---|---|
| `run.py` | sealed runner (dry and gated modes; reuses `../f68/run.py` and `../f71/dry/depth.py`) |
| `pins.py`, `pins.json` | pin builder and the 676 pinned inputs |
| `record/gated/result.json`, `record/gated/started` | the gated record and the single-run marker |
| `capture/elig/`, `../f51/capture/runs/f72-v1/` | eligibility builds and the program capture (F51's pipeline) |

## Wording edit (9 Dec 2026, after the run)

Internal process notes were removed from the files below after the run. Bars, validity rules, seeds, data and code
logic are unchanged; only prose (in code, docstrings) changed. The pins and records hold the digests at the run, so
`check_pins.py` and pin checks now report these files as changed:

| File | sha256 at the run | sha256 now |
|---|---|---|
| `gates/f72/registration.md` | `d94bc4d24bb48aec2239d088eed5bb34d70129b092209db85a8a97651e254824` | `6122553ce3586007d5844ecd25e5512ee7bf018a7eab1dea7d258c1b14db6891` |
| `gates/f68/run.py` | `5c1bfc8804fbc4f051bd692a38451f6d5c03b6442f41d84a9f3667b8df66422b` | `db79d3e60f8e057d66419dd707c439b1a48f934d43d8ee35fee86d815d8188b8` |
| `gates/f68/dry/layout2.py` | `e62e623bf0907b301081fb7783e57d2b292cbf65b0fb28bb3c3b26d8f08e63a4` | `a631fdceeba5f0eae7b9bfad2644a3a1543881e0bf9ffc85ba4b7fb855621818` |
