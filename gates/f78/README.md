# F78: the own sparse thermal network against PACT at fixed conductivity

**Verdict: PASS.** Registration: `registration.md` (bar 1e-6, decision D19). Run 94c4d734, 15 Dec 2026, rc 0.

| Stack | Largest rel diff | Largest abs diff (K/W) | Bar | Result |
|---|---|---|---|---|
| g71_3d | 3.69e-8 | 2.18e-6 | <= 1e-6 | PASS |
| f74_fresh | 3.67e-8 | 2.38e-6 | <= 1e-6 | PASS |

Every number is from `record/parity.json` (`<stack>.max_rel_diff`, `<stack>.max_abs_diff_K_per_W`), a copy of
`runs/gated/parity.json`.

**Validity.** All 11 pinned files matched their SHA-256 before the run. The output's stack and matrix digests equal
the pins, both stacks have 118800 nodes, and `htc_scale` is 1.0 on both.

**Prediction.** PASS with both statistics between 1e-8 and 1e-7: held.

**Control (dry, not gated).** A 1% wrong sink film on the network side gives 1.26e-2 (`dry/control.json`), so the
bar can fail.

**Caveats.**
- The gated run repeats the dry run exactly, and the dry numbers were seen before registering. The run confirms them
  from the pinned bytes.
- Both stacks are symmetric in y, so a row flip is invisible here. `test_tiles_follow_the_material_map_rows` covers
  row order instead.
- Fixed conductivity only. k(T) and the supply loop are later a10 pieces.
- The registration was queued (#646), not yet committed, when the run started (the queue was in quiet hours). The
  queue holds the bytes as they were when queued.
- Peak RAM was 3.97 GB against the 3 GB reserved (the run's `end` event, `peak_gb`).
