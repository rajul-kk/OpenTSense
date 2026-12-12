# F46 bar details to settle before registration (28 Nov 2026)

Fixed by the owner (draft §8, items 2-3, 5, 8-10): dwr_pool primary, alpha = 0.10, OOF residuals over all 16
train+cal groups. The primary bar is coverage >= 0.90 - delta, where delta = sqrt(alpha(1-alpha)/K_test) + 3 x the
dry dwr_pool seed SD for the matching stack, floored at 0.75. It is gated on the unseen-workload tags only (5 new
Embench programs, K_test = 5, on g71 and s2). Each tag needs at least 4 groups. ctrl_median must fail on every
holdout tag, or the verdict is INCONCLUSIVE. Secondary bars (a)-(c) sit outside the verdict.

Dry v2 inputs (dry/probe-v2.json, 3 fold seeds):

| stack | dwr_pool coverage | seed SD | ctrl_median | E-R 5% (SD) | E-R 1% (SD) |
|---|---|---|---|---|---|
| g71 | 0.9479 | 0.0065 | 0.52 | 0.0052 (0.0178) | 0.0073 (0.0048) |
| s2 | 0.9385 | 0.0373 | 0.56 | 0.1698 (0.0213) | 0.151 (0.0154) |

Resulting bars:
- g71: delta = 0.134 + 0.020 = 0.154, so 0.746, floored to 0.75.
- s2: delta = 0.134 + 0.112 = 0.246, so 0.654, floored to 0.75.
- Both primary bars are therefore 0.75.

## Proposed details (my recommendation)

1. **Coverage statistic: the group mean.** For each test group, take the fraction of its cases with
   s_i <= q, then average over groups with equal weight. The group is the exchangeable unit that dwr_pool's guarantee
   is stated for. Pooled-over-cases coverage would let a long program dominate. In the dry run the two are equal
   because groups are balanced; both are reported.
2. **OOF seeds: the 3 dry fold seeds, pinned, with coverage averaged over them.** The verdict uses the mean coverage
   of 3 runs; each seed's value is reported. The dry SD measures one seed's spread, so the averaged statistic is
   conservative against the bar, not looser.
3. **Verdict logic.** PASS iff all of these hold:
   - dwr_pool >= its bar on both unseen-workload tags (g71 and s2);
   - ctrl_median < that tag's bar on every holdout tag (workload, ihp, cva6, hotspot), where CVA6 uses its own delta
     with K = 2 and is floored to 0.75;
   - every pre-test control holds.

   If ctrl_median passes on any tag, the verdict is INCONCLUSIVE. Otherwise any failure is FAIL. Any refusal or
   exception writes a FAIL record with failed_control.
4. **Secondary (c) tags: the two unseen-workload tags only (g71, s2), each judged on its own, at 1% and 5%.**
   - Only those stacks have a dry SD.
   - ihp, cva6 and hotspot report E - R without a bar.
   - Stated in advance: g71 at 5% almost surely fails "E - R >= 3 x dry SD" (3 x 0.0178 = 0.053 against a dry 0.005).
     That is an expected secondary result, not a defect.
5. **Hotspot `top` rectangle placement.** The centre is drawn uniformly over the block cells. The rectangle is
   clipped to fit inside the block, with sides drawn in [6, 12]. The bot rectangle is centred in its group's sub-zone,
   as in §8 item 10. This is already implemented in build_cases.py `rect`/`hotspot_powers`, with seed 4603.
6. **The draft §5 "improves worst-group coverage over pooled" clause is dropped from the verdict.** The owner's item 8
   superseded it. Worst-group coverage and pooled are reported.

Questions for the checks:
- Do you agree with 1-6?
- Is any choice biased toward PASS?
- Is anything missing that would make the run uninterpretable?
