# F68: does posterior certainty rank base-die sensor layouts on unseen programs?

**Verdict: FAIL** (4 Dec 2026; Kaggle CPU run of `run.py gated`, `record/gated/result.json`, sha256 `405f30a6...`).
The precondition held (layouts differ enough to rank), but the field model's posterior certainty (`cert`) ranked
layouts no better than distance to the train hotspot: pooled concordance 0.684 (bar 0.70), 0.002 above `hot_dist`
(bar +0.05) and 0.019 below `hot_min` (bar +0.03). Every validity check held. The registration disclosed INCONCLUSIVE or FAIL as
the expected outcomes from the rehearsal (pooled 0.660).

Registration: [registration.md](registration.md) (Amendment 1 before the run; wording edited 9 Dec, see "Wording edit").

## In plain terms

S2 is a 9-die stack whose bottom (`base`) die is buried under 8 DRAM dies. G109 placed 8 sensors on it; F68 asks how a
designer should choose fewer base-die sensors. For each of 100 random layouts per count k (1, 2, 4, 8), the field
model estimates the base die on 6 programs new to the benchmark, and the layout's error is the base-die peak error.
A good design rule ranks layouts by error before any test data exists. `cert` is the field model's own predicted
uncertainty for a layout; the rivals are simple geometric rules. Concordance is the share of layout pairs (same k)
that a score orders the same way as their errors: 0.5 is chance, 1.0 perfect.

## Gate (sealed, one run)

| Rule | Bar | Got | Holds |
|---|---|---|---|
| Precondition, k = 1 | rel >= 0.20, abs >= 0.05 K | rel 0.217, abs 0.082 K | yes |
| Precondition, k = 2 | same | rel 0.341, abs 0.128 K | yes |
| Pooled `cert` | >= 0.70 | 0.684 | **no** |
| `cert` - `hot_dist`, `cert` - `cover` | >= 0.05 each | +0.002, +0.128 | **no** |
| `cert` - `hot_min` | >= 0.03 | -0.019 | **no** |
| `cert` at every k | >= 0.60 | min 0.608 (k = 1) | yes |

Source: `result.json` `spread`, `pooled`, `per_k`, `bars`.

| k | `cert` | `hot_dist` | `hot_min` | `cover` | `random` |
|---|---|---|---|---|---|
| 1 | 0.608 | 0.683 | 0.683 | 0.621 | 0.514 |
| 2 | 0.691 | 0.662 | 0.679 | 0.569 | 0.501 |
| 4 | 0.716 | 0.690 | 0.693 | 0.529 | 0.488 |
| 8 | 0.719 | 0.692 | 0.757 | 0.502 | 0.548 |
| pooled | 0.684 | 0.682 | 0.703 | 0.555 | 0.513 |

Source: `result.json` `per_k`, `pooled`.

| Validity check | Result |
|---|---|
| Bundle files against `bundle.sha256.json`, `run.py` against `RUN_SHA` (5c1bfc88...), pins at read and before recording | hold (kernel log; `inputs_sha256`) |
| Dry rehearsal on Kaggle reproduces F46's `s2_workload` | holds, INCONCLUSIVE as locally (`record/gated/kaggle_dry.json`) |
| G109's S2 rebuilt: every key equal, readings within 1e-4 K | holds, max deviation 4e-14 K (`g109_readings_dev_K`) |
| 100 distinct layouts per k, k distinct sites each; finite outputs | hold |
| Pooled `random` in [0.45, 0.55] | 0.513 |
| Median `cert` falls with k | 0.091 / 0.089 / 0.085 / 0.079 K (`diagnostics.median_cert_K`) |
| Field model at G109's 8 sites beats Average | 0.432 vs 2.126 K (`reference.g109_8`, `diagnostics.average_peak_err_K`) |

Cases sha256 `3b0c71f3...` (`cases_sha256`); layout seed 6869; run time 75 s (`wall_s`).

## Reported, outside the verdict

**Base-die sensors barely help on these programs.** With no base sensor (k = 0, estimate from the DRAM dies' sensors)
the peak error is 0.378 K; G109's 8 sites give 0.432 K, worse (`reference`). Median layout error falls only from 0.377
(k = 1) to 0.316 K (k = 8), and 62-77% of random layouts beat k = 0 (computed from `rows`). The best layouts reach
0.10-0.18 K, so placement matters, but no score found them reliably.

| Program | k = 0 (K) | G109's 8 sites (K) |
|---|---|---|
| ctl-string | 0.072 | 0.080 |
| fasta | 0.085 | 0.256 |
| cnt | 0.387 | 0.520 |
| bubblesort | 0.430 | 0.402 |
| sqrt | 0.441 | 0.442 |
| levenshtein | 0.851 | 0.889 |

Source: `diagnostics.per_program_peak_err_K`. One program (levenshtein) carries about a third of the mean error.

## Caveats

- Six programs; layout pairs share programs and noise, so the concordances carry no p-value (registered).
- `cert` is readings-independent by design; it measures the model's prior geometry, which on this stack is close to
  "distance from the train hotspot" (`hot_dist` tracks it within 0.03 at every k > 1).
- Amendment 1 (readings tolerance, kernel /tmp copy) was made after a pre-gated Kaggle stop; bars, seeds and data
  were unchanged. The first push never reached `run.py gated`.

## Files

| File | What |
|---|---|
| `run.py` | sealed runner (dry and gated modes) |
| `pins.json` | 669 pinned inputs |
| `kaggle_bundle.py`, `kaggle_kernel.py` | Kaggle bundle staging and the kernel that checks and runs it |
| `dry/layout2.py` | evaluation (`evaluate`) shared by dry and gated |
| `record/gated/result.json`, `record/gated/kaggle_dry.json` | the gated record and the Kaggle dry rehearsal |
| `../../tests/test_f68_run.py` | verdict and validity fixtures |

## Wording edit (9 Dec 2026, after the run)

Internal process notes were removed from the files below after the run. Bars, validity rules, seeds, data and code
logic are unchanged; only prose (in code, docstrings) changed. The pins and records hold the digests at the run, so
`check_pins.py` and pin checks now report these files as changed:

| File | sha256 at the run | sha256 now |
|---|---|---|
| `gates/f68/registration.md` | `85b939cf239fccace7ae7026e4aedf83b2fdca995453320d073a946f068120ba` | `9fa63e2c0fa9ad0d43c7e68c062f3dfc2192879e6ed9381e1b252cbfefbeace8` |
| `gates/f68/run.py` | `5c1bfc8804fbc4f051bd692a38451f6d5c03b6442f41d84a9f3667b8df66422b` | `db79d3e60f8e057d66419dd707c439b1a48f934d43d8ee35fee86d815d8188b8` |
| `gates/f68/dry/layout2.py` | `e62e623bf0907b301081fb7783e57d2b292cbf65b0fb28bb3c3b26d8f08e63a4` | `a631fdceeba5f0eae7b9bfad2644a3a1543881e0bf9ffc85ba4b7fb855621818` |
