# 013 — Is a price rise («$») worth chasing in trades?

**Date:** 2/12/2026 · **Status:** ❌ no optimizer weight · the «$» flag is almost never set

## Question
Should the trade optimizer prefer players with a predicted price rise, so the squad's value grows?

## Method (`run.py` → `result.json`)
1. **Forecast:** prices.csv, matchdays 3–14 (4,064 player-rounds). Walk-forward: the live model of `elf/prices.py`
   (ΔP ~ 1 + points + price + points/price) is fitted on the earlier matchdays and fed:
   a) the real points of the round (how well the formula captures the game's rule), or
   b) our pre-round xFPT from `pred_log.csv` (what the app's «$» sees).
2. **Value of a credit:** the best squad under the budget (004 setup) with 93 ± 1/2 credits for players, every round
   of 2025 (36) and 2026 (12): expected points (the optimizer's objective) and the points really scored.

## Results
**The rule is known, the outcome is not.**

| Fed with | MAE (cr) | Corr. | Flagged (≥ +0.3) | Of them rose ≥ +0.3 |
|---|---|---|---|---|
| No change (0) | 0.181 | — | — | — |
| The round's real points | 0.075 | 0.92 | 345 | 100% |
| Our xFPT (before the round) | 0.184 | 0.14 | 3 | 0% |

- The formula captures the game's rule (r 0.92). The change is decided by **one game's score**, which no forecast knows.
- On xFPT the forecast is no better than «no change». By decile of the forecast, the real change goes from −0.11 to
  **+0.03 cr** (top decile; 23% of them rose ≥ 0.3, vs 11% of everyone). The top 1%: +0.10 cr.
- The live «$» (≥ +0.3) fired 3 times in 12 rounds, and none rose. In today's predictions: 0 «$», 12 «↓».
- **A credit is worth ~0.9–1.0 expected points per round** (both seasons). On real points the slope is lost in the
  noise (+0.3 / −0.1).
- **Bound:** even the best forecast (+0.1 cr) × 1 point/credit/round × ~20 rounds left ≈ **2 points over the whole
  season**, less than the minimum gain (+2) of a single trade over two rounds. So the 008 simulation with moving prices
  isn't needed: the effect is below its noise (±85–170 points/season).

## Decision
- **No price weight in the optimizer.**
- The «$» flag stays as it is (it is honest: it almost never fires). Its ⓘ could say so; a product choice for the owner.
- A side finding: the expected change is small *on average* because rises come from one big game, so this question
  is closed unless a minutes signal (010) arrives.
