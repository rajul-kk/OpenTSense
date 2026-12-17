# F47 (G91) Draft: clean release check

Draft, 17 Dec 2026. No bar and no run date are set; both are the owner's call. The gates plan dates the run to
Part 3 (March to 2 April 2027).

## Question

On a clean machine, does the documented install work with no manual steps, and does the installed code reproduce
one headline result per research question (RQ1-RQ3)? The plan also folds in the G90 rollup: one Holm-corrected
summary table across the reproduced results.

## What a clean checkout holds (dry screen, 17 Dec)

`dry/screen.py` exported commit `7316297` with `git archive` and looked up every file each gate record manifest
hashes (`dry/screen.txt`). That commit does not hold queued commits #662-#675. Manifest keys that are bare names
(case labels) are counted as unchecked; absolute paths are rebased into the export when they lie in the repository
and counted as external otherwise; a leading design folder (`ibex/`, `tpu/`) that the repository root lacks is
dropped. The hashed files include outputs as well as inputs, so "missing" means "not in
a clean checkout", not "a missing input".

| Count | What |
|---|---|
| 72 | record manifests (nested records included) |
| 34 | carry at least one path or name -> SHA-256 map |
| 24 | have at least one key the screen can look up in the export |
| 10 of 34 | were captured in Docker |
| 8 of 24 | have no hashed file missing: F54, F56, G86, G86b, G102, G104, G105, G107 |
| 0 of 24 | have every hashed file present with equal bytes |

Over all manifests, 598 hashed keys: 248 not found at the path the key names, 148 present with other bytes, 25 of
those 148 equal after a line-ending change. The other 123 differences are unresolved; the screen does not say
whether they are edits after the run or something else. Of the 248, 119 lie under `gates/*/runs/`, which
`.gitignore` excludes; most of the rest are keys relative to a run or tool folder (`trace/` 40, `stdcell/` 21,
`vcd/` 16, `ibex_hex/` 15, `layout/` 12, and smaller groups), which the screen cannot place, so some may exist
elsewhere in the export (`dry/screen.txt`, last line).

So "reproduce one pinned unit per RQ on the identical recorded inputs" (the gates plan) cannot be met from a clean
checkout as it stands.

## Candidates and what they need

No hashed-file list is a full input list (the G102 dry run below found an input its manifest does not hash), and no
candidate runs from a clean checkout:

| RQ | Unit | Inputs a clean checkout lacks | Verdict from |
|---|---|---|---|
| RQ1 (shortcuts) | none without Docker | every power and leakage record was made with the tool image (OpenSTA, ngspice) | - |
| RQ2 (recovery accuracy) | F54 | G71's `runs/main/3d/operator/pact.A.npz` and `runs/main/3d_fields.npz`, the G109 g71 parent, G96's window power reports (`gates/f54/run.py:own`) | `gates/f54/evaluate.py` |
| RQ2 | F56 | G96 / G100 `runs/.../power/*loc.csv` (`gates/f56/run.py`) | `gates/f56/evaluate.py` |
| RQ3 (limits) | G102 | through `gates/g84/make_cases.py` (spec v1): G71's operator and fields, G81b's `runs/main` timelines, G72's `runs/main/maps.npz` | `gates/g102/evaluate.py` |

Each runner writes scores; the verdict comes from the gate's evaluator, which then checks its own pins.

## Proposed method

1. `git archive` of the release commit into an empty folder, a new virtual environment, and the README quick start
   install and test lines exactly (`pip install -e .[dev]`, `pytest`). Its third line, `opentsense-score CASES.npz`,
   needs a case set the release does not ship; the dry run runs G102 in its place.
2. The missing inputs are supplied by one of: a data bundle shipped with the release, or documented rebuild steps
   (Docker for the tool outputs). This is the owner's choice (below).
3. Each unit runs its runner and then its evaluator in the export, writing beside the record.
4. A comparator (new, F47's own) checks the verdict and every number in the record's `result.json` against the new
   one, within a tolerance set above tool rounding (the plan names 0.005 K for PACT outputs). Evaluator pins that
   name files edited since the run are handled as in the F46/F76/F77 replays: recorded, not re-pinned.

## Questions for the owner

- RQ1 needs Docker, which is not running on this machine. Build the image for the dry run, or cover RQ1 by
  pointing at G70's clean rebuild?
- The run outputs every candidate needs are not in the repository. Ship them as a data bundle with the release
  (an outward-facing step), or document rebuild steps?
- Run timing: Part 3 as planned, or earlier?

## Lints checked

| Lint | What the design does about it |
|---|---|
| A34 | The quick start's install and test lines are run exactly as written in a fresh environment, every exit code checked; its scoring line waits on a shipped case set |
| A18 | Not offloaded; if an offload is used later, parity first |
| A2 | The screen looks up every hashed file in the export before any unit is chosen |
| A25 | Every count above cites `dry/screen.txt`; dependencies cite the runners |
| L91 | Units are compared by output on current code, not by re-pinning the live tree |

## Clean-install dry run (17 Dec)

`dry/clean_install.sh` on a `git archive 7316297` export, Python 3.10.0; output in `dry/clean_install.txt`.

| Run | Result |
|---|---|
| README install and test lines as written | install fails: bundled pip 21.2.3 cannot do an editable install from `pyproject.toml` |
| with `--upgrade-pip` (pip 26.3.1; a stated deviation) | install passes (78 s); pytest 9.2.0 stops with an INTERNALERROR; `gates/g102/run.py` fails on the missing G71 `pact.A.npz` |
| pytest 9.2.0 vs 9.0.2, one-test folder, same venv | 9.2.0 INTERNALERROR, 9.0.2 passes |
| full suite on pytest 9.0.2, collection errors allowed | 15 failed, 502 passed, 34 skipped, 18 errors |

Causes in the suite record:

- `psutil` (18 lines) is imported by gate scripts the tests import and is not declared in `pyproject.toml`.
- `sklearn` (4 lines): `power/meter.py` imports it at module level, but scikit-learn is only in the `learned` extra, which `.[dev]` leaves out.
- Gitignored or unshipped run files (G79 runs and traces, the G81b `crc32.txt`, `f50/dry/gating-v2.jsonl`; 9 lines), Docker not running (1) and one plain `assert False` (1).

Fixes this points to, each its own change with review: an upper bound on pytest in the dev extra, a pip note or minimum in the README, declaring psutil, a lazy scikit-learn import in `meter.py` or adding it to dev, and skips with a reason for tests that need gitignored or Docker inputs. The run outputs G102 needs wait on the owner's data-bundle choice (questions above).
