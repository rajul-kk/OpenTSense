# F53 registration (written 30 Nov 2026, after the dry runs, before the gated run)

### F53: Does G106's ranking survive dynamic supply droop on core-supply ring oscillators? (RQ3) · REGISTERED

- **Why.** G106 put ASAP7 ring oscillators on the core supply with G97's static squeeze only and left dynamic droop
  out ("Not claimed"). The ring reads about 3.8-4.1 K hotter per mV of droop (`../g106/dry/derive.json`), so a
  droop that follows the local power could break the ranking. Draft: `draft.md`.
- **Model** (`run.py`). squeeze_mV = G106's core_g97 squeeze + A x 700 mV x eta x p at each sensor inside G71's
  active block (2 of G84's 16 sites, one per die; the others get 0, as in G106). eta ~ Uniform(0, 2 eta_bar) per
  reading and sensor, independent (ASSUMED). p = the sensor's bin power (G84's P) over its die's largest bin power
  in the train split (mean 0.63, max 0.98 over the test cases at the two sites). The ring's response is G106's
  linearised slope at 85 C, applied also to large droops (linear extrapolation, not large-signal SPICE).
- **eta_bar, frozen (an assumed scenario, not measured).** One first-droop event per counter gate window, the
  event's depth-time integral equal to 50 ns at the full peak A, and a 10 us gate window: eta_bar = 0.005. The
  model identifies only A x eta_bar; (b) is indexed by it. Harsher eta_bar 0.02 and 0.05 are reported.
- **Cases.** G84's case set rebuilt by `../g84/make_cases.py` (sha256 f5941ad7...), G84's sites, salt 153.
  **Gated chips: seeds 31 to 40**, none seen (dry runs used 1 to 5; G106 used 21 to 30).
- **Arms.** regulated (no squeeze); static (A = 0, = G106's core_g97); sweep eta_bar {0.005, 0.02, 0.05} x A {0.01,
  0.02, 0.05, 0.10, 0.20}, each with the told noise inflated (read_circuit's own: the estimator knows its supply is
  noisy) and fixed at the chip's regulated told noise; floor: the gated arm with a second droop seed.
  **Gated arm: A = 0.10, eta_bar = 0.005, inflated.** **Can-fail arm: A = 0.20, eta_bar = 0.05, inflated.**
- **Scoring.** As G106 (average and field model, fitted once on the train fields, test split, group-median RMSE,
  group bootstrap of field model - average, 10,000 resamples). Code: `run.py`, `evaluate.py`.
- **Pass if** (gated arm): **(a)** on both dies, in at least **9 of the 10 chips** the 95% interval of field model -
  average RMSE lies below 0; **and (b)** the mean over chips of the field model's RMSE is **at most 1.0 K** on
  each die.
- **Validity (INCONCLUSIVE).** Case set sha256 equals G84's; chips 31 to 40; salt 153; every arm present for every
  chip with 10,000 resamples and finite metrics; **parity:** the regulated profile on G106's chips 21-30 at salt 106
  gives G106's recorded mean field RMSE (0.27874 / 0.32095 K, `../g106/record/result.json`) within 1e-12 K;
  **control:** the can-fail arm has the field model below the average on at most 2 chips per die.
- **Reported, not gated.** Per arm: chips below the average, mean field RMSE and peak error, the average's RMSE, the
  field model's signed mean error per die (L130: the droop only adds, so it biases hot), the told noise, the droop
  statistics at the two sites, per corner; (b) the RMSE against A x eta_bar, both told-noise variants.
- **My prediction.** PASS: 10/10 on both dies, field RMSE about 0.6 K (dry 0.62 / 0.57).
- **A fail means.** At the assumed typical budget a core-supply ring with this ring's supply sensitivity is not good
  enough for the field model, at the stated accuracy, even with only one drooping sensor per die: regulate the
  sensor supply (G106's gated profile).
- **Who fixed the choices.** Bars by delegated review, not by the student. The student delegated bar-setting to
  two independent reviewers plus my triage (standing, 29 Nov) and said "ok do all these gates" (30 Nov). Proposals, given the same
  brief independently (`../../../cleanup/f53_bar_brief.md`, untracked):
  - reviewer 1: gated arm A 0.10 / eta_bar 0.005 inflated; pass >= 8 of 10 chips on both dies; control <= 4 wins
    per die.
  - reviewer 2: the same arm; pass >= 9 of 10 chips on both dies and mean field RMSE <= 1.0 K; control <= 2 wins.
  Rule: equal, else the stricter one. The arm agreed; the pass rule and the control are reviewer 2's (stricter).
  Design changes from the reviews, made before dry v2: p over the train-split maximum instead of each case's own
  (so a low-power case droops less); the parity run on G106's chips; the signed bias, interval and resample count
  kept per run; eta_bar's derivation frozen above. From the code review after dry v2 (scoring unchanged):
  validity "finite" covers every number the verdict and report read (both estimators' RMSE and peak error, the
  comparison interval, bias, told noise), so a NaN interval is INCONCLUSIVE, not a win or a loss; a "provenance"
  check (the run's recorded input hashes equal the files evaluated); the hash guard covers every loaded
  `opentsense` module (G106's `inputs`), not only G106's file list; a run directory takes one attempt (an
  `attempt` file created exclusively); `evaluate.py` loads `run.py` by path.
- **Disclosed from the dry runs (chips 1-5).** v1 (`dry/dry.py`, p over each case's own maximum,
  `dry/run/dry.json`): the gated arm 5/5, field RMSE 0.66 / 0.61 K; the can-fail arm 0/0; the tie near A x eta_bar
  0.005 (2/2). v2 (`run.py`, the registered model, `dry/run_v2/`, `evaluate.py dry/run_v2 --dry`): all validity
  checks hold, parity exact (0.2787421800606584 / 0.3209466191934078 K); gated arm 5/5, field RMSE 0.62 / 0.57 K,
  bias +0.48 / +0.40 K, told 1.19 K; can-fail 0/0 (3.82 / 3.63 K); floor arm 0.62 / 0.57 K (no change);
  regulated 0.38 / 0.42 K, static 0.47 / 0.48 K; field RMSE passes 1.0 K at A x eta_bar 0.002 (1.10 / 1.05 K).
  A first v2 launch stopped itself with no scores because `evaluate.py` was written during it (the hash guard).
- **Cost.** About 10 min for chips 1-5 (one light slot, 1 GB); the gated run about 20 min.

Amendments go below, dated, each with the reason. Never re-run until it passes.

- 30 Nov 2026, result (not an amendment): the single gated run gave **PASS** (`README.md`, `record/gated/`).
