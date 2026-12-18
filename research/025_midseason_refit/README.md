# 025 — Refit the context coefficients mid-season (the 005 idea)

**Date:** 2/12/2026 (2026 data through R14), rechecked 18/12/2026 (through R17) · **Status:** ❌ not shipped · revisit end of season (with 007)

## Question
The live context coefficients (calib, position matchup, pace, margin, blowout, home) are fitted on last season only.
Around round 17 a season has ~16 rounds of its own: does adding them win out of sample?

## Method (`run.py` → `result.json`, `paired.py` → `paired.json`)
- **2025, a whole season (the real test):** coefficients fitted on 2024 alone (what the live model did) vs 2024 + 2025
  R1–16 (this season's rows ×1, ×2, ×3), judged on 2025 R17–38.
- **2026, this season:** 2025 alone vs 2025 + 2026 R1–9, judged on R10–14 (5 rounds only).
- Same form weights (live). Judged on MAE/Spearman/top-20 (PIR, `backtest.metrics`) and squad points with a budget
  (`_lib.squad_points`, a fresh squad per round); `paired.py`: the per-round difference in squad points, its standard
  error and the rounds won/lost.

## Results

| | MAE (PIR) | Spearman | top-20 | squad points/round | paired: mean ± se (won/lost) |
|---|---|---|---|---|---|
| **2025 R17–38**, 2024 only | 5.320 | 0.541 | 0.291 | 144.5 | — |
| + 2025 R1–16 ×1 | 5.309 (−0.011) | 0.542 | 0.302 | 148.4 | **+3.9 ± 2.1** (6/2) |
| ×2 | 5.306 (−0.014) | 0.542 | 0.300 | 149.8 | +5.3 ± 3.3 (8/4) |
| ×3 | 5.304 (−0.016) | 0.541 | 0.302 | 149.8 | +5.3 ± 3.3 (8/4) |
| **2026 R10–14**, 2025 only | 5.533 | 0.446 | 0.270 | 134.2 | — |
| + 2026 R1–9 ×1 | 5.525 (−0.008) | 0.446 | 0.270 | 134.7 | +0.6 ± 7.2 (1/1) |
| ×2 | 5.521 (−0.012) | 0.446 | 0.270 | 135.5 | +1.3 ± 7.3 (2/1) |
| ×3 | 5.519 (−0.014) | 0.445 | 0.270 | 142.5 | +8.3 ± 11.3 (3/2) |

**Coefficients (pace):** 2025 case 0.99 → 0.58 / 0.44 / 0.37; 2026 case 0.50 → 1.09 / 1.53 / 1.87. The position matchup
rises in both (0.11 → 0.24–0.31; 0.49 → 0.51–0.53).

## Recheck at R17 (18/12/2026, 2026 played through R17 + a partial R18)

Same method, now that the season has its own R1–16. The real refit to ship (fit 2025 + 2026 R1–16 ×1, judged on the
later rounds) does **not** beat the live model on this season:

| | MAE (PIR) | Spearman | top-20 | squad/round | vs prev_only |
|---|---|---|---|---|---|
| **2026 R17–18** (fit 2025 + 2026 R1–16 ×1) | 5.445 | 0.591 | 0.400 | 133.0 | **squad −3.8**, MAE +0.001 |
| prev_only (live) | 5.444 | 0.592 | 0.400 | 136.8 | — |
| **2026 R10–18** (fit 2025 + 2026 R1–9 ×1, wider window) | 5.427 | 0.496 | 0.328 | 139.4 | **squad −1.8**, MAE −0.004 |
| prev_only (live) | 5.431 | 0.497 | 0.328 | 141.2 | — |
| 2025 R17–38 (anchor, re-run ×1) | 5.309 | 0.542 | 0.302 | 148.4 | squad +3.9, MAE −0.011 |

R17–18 is only ~1.4 test rounds (n=335), so it is noisy; but the wider R10–18 window (9 rounds, n=1999) is also flat to
negative on squad points, and the MAE gain stays below the ~0.03 noise level. The pace coefficient again moves the
opposite way from 2025 (0.50 → 1.09 this season vs 0.99 → 0.58 last), the instability seen in 001/023.

## Decision (final)
- **Not shipped.** The pre-registered rule was "ship ×1 at R17 if the squad points are not below the live model's." They
  are below (−3.8 on the real refit, −1.8 on the wider window), so the refit does not ship. The earlier "leaning ✅"
  rested on 2025 alone; this season, with enough rounds of its own, points the other way.
- **Revisit at end of season**, together with 007 (ML on three seasons): a full 2026 to test on, and whether a refit
  helps may itself depend on the season.

## Conclusions
- **A small gain, in the same direction in both seasons:** MAE −0.01 (below the ~0.03 noise level), squad points
  +3.9/round in 2025 over 22 rounds (about 2 standard errors; 6 rounds won, 2 lost, the rest the same squad). 2026 has
  only 5 test rounds: noise either way.
- **×1 is the safe weight:** ×2/×3 add little and move the unstable coefficients further (pace goes opposite ways in the
  two seasons, as in 001/023).
- The gain is in the choices (top-20 +0.011 in 2025), not in the level.

## Decision (proposed, 2/12 — superseded by the recheck above)
- **At R17 (after R16):** run `run.py` again with 2026 judged on the later rounds. If the squad points are not below the
  live model's, ship the refit with this season ×1. → Rechecked at R17: squad points came out below, so **not shipped**.
- **How it would have shipped without touching the workflows:** the pipeline refits once per round (this season's
  finished rounds ×1 + last season) from round 17 on and keeps the coefficients in `model_params.json` (with the round
  they were fitted at). Kept here for the end-of-season revisit.
