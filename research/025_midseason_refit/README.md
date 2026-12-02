# 025 — Refit the context coefficients mid-season (the 005 idea)

**Date:** 2/12/2026 (2026 data through R14) · **Status:** ⏳ decide at R17 · leaning ✅ (×1)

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

## Conclusions
- **A small gain, in the same direction in both seasons:** MAE −0.01 (below the ~0.03 noise level), squad points
  +3.9/round in 2025 over 22 rounds (about 2 standard errors; 6 rounds won, 2 lost, the rest the same squad). 2026 has
  only 5 test rounds: noise either way.
- **×1 is the safe weight:** ×2/×3 add little and move the unstable coefficients further (pace goes opposite ways in the
  two seasons, as in 001/023).
- The gain is in the choices (top-20 +0.011 in 2025), not in the level.

## Decision (proposed)
- **At R17 (after R16):** run `run.py` again with 2026 judged on R10–16. If the squad points are not below the live
  model's, ship the refit with this season ×1.
- **How to ship without touching the workflows:** the pipeline refits once per round (this season's finished rounds ×1 +
  last season) from round 17 on and keeps the coefficients in `model_params.json` (with the round they were fitted at).
