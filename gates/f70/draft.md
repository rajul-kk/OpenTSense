# F70 draft: does a microchannel cold plate change buried-die reconstruction?

Written 3 Dec 2026 (owner: "yes do these gates"), before any F70 number is computed. F70 shares F69's design,
outcome classes, baseline and scripts: see `gates/f69/draft.md` (arm `plate`: `sens/coldplate.py`'s copper
microchannel plate at 1 L/min in place of the uniform cooler, k fixed at 358.15 K, 3D-ICE). Its result is recorded
there and summarised here.

**Result (4 Dec 2026, `gates/f69/draft.md` "F69b / F70 refit result"):** the plate is a **mismatch** for
`field_model` and `ridge_map` (peak err 0.618 / 0.579 K trained on the lid, 0.139 / 0.150 K retrained on the plate;
`base` 0.131 / 0.143) and for every power error. `bayes_ref`'s temperature needs the plate's own response matrix
before it can be classed (not run).
