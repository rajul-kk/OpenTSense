# Leakage(T) Liberty libraries (G92e)

Standard-cell Liberty (`.lib`) files whose leakage power is replaced by ngspice values at 25, 50, 75, 100 and 125 °C,
so static timing and power tools (OpenSTA) see leakage that changes with temperature. Built and checked by registered
experiment G92e (`gates/g92e/README.md`, verdict PASS on all three kits).

## Contents

| Folder | Kit and corner | Shipped Liberty source | SPICE netlists | Files | Licence |
|---|---|---|---|---|---|
| `ihp/` | IHP SG13G2, typical, 1.2 V | IHP-Open-PDK `5e6d592e` | IHP-Open-PDK `5e6d592e` | 1 library × 5 temperatures | Apache-2.0 |
| `asap7/` | ASAP7 7.5-track RVT, TT | ORFS image `openroad/orfs@sha256:55266bc72fd67238407fa0c60da5a7f83c25ea14123829df769437d0dd0649ed` (`platforms/asap7/lib/NLDM`) | asap7sc7p5t_28 `e5bd25da` (CDL) | 5 libraries × 5 temperatures | BSD-3-Clause |
| `asap7_lvt/` | ASAP7 7.5-track LVT, TT | as RVT | as RVT | 5 libraries × 5 temperatures | BSD-3-Clause |

Each folder also holds `leak_states.json.gz` (each planned state's shipped leakage and its SPICE leakage at the five
temperatures), `g92e_result.json` (the gate's verdict record) and `LICENSE.txt` (the source kit's licence).
`SHA256SUMS` covers every other file. The `.lib` and state files are gzipped; `gunzip` gives the text.

## How the values were made

- Each planned leakage state of each cell is simulated in ngspice with the kit's own device models. Captured
  states are settled by a transient and their supply current averaged over the last 10% of the stage;
  constant-input states are measured over the final window of a fixed-input transient.
- Only the leakage values change: `leakage_power` per state from ngspice, and `cell_leakage_power` rescaled from
  them; timing, internal power and
  pins are the shipped library's. The header's `nom_temperature` is unchanged: the file name gives the leakage
  temperature.
- Checks (G92e): every planned state solved, none kept at the shipped value; the cross-check against an independent
  reference simulation on selected states at 25–100 °C agrees within the 1% bar (max 0.23%); the OpenSTA plumbing
  check passes and the electrothermal loop converges in every case.

## Known limits

- Typical corners only; other corners are not built.
- Only the states the generator plans are covered (as registered in `gates/g92e/registration.md`).
- The shipped libraries overstate leakage at 25 °C (median shipped ÷ SPICE 1.17 IHP, 1.29 RVT, 1.43 LVT), so these
  files differ from the originals even at 25 °C.

## Licence

These files are modified versions of the source kits' Liberty files and are distributed under the source kit's
licence (each folder's `LICENSE.txt`); the source copyright headers are kept. Each `.lib` starts with a comment
stating the change: the `leakage_power` values and the `cell_leakage_power` rescaled from them, one file per
temperature.
