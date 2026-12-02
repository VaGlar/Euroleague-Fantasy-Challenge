# 014 — POP: does the crowd know something the model doesn't?

**Date:** 2/12/2026 · **Status:** 🔬 promising, **pre-registered test at Round 20** · no change yet

## Question
POP = % of managers who own the player (in `prices.csv` since Round 2).
1. Do high-POP players beat their xFPT, at equal xFPT?
2. Does the change in POP predict the price change (helps 013)?
3. Differentials: is a high-xFPT, low-POP player worth it for the ranking?

## Method (`run.py` → `result.json`)
- Our pre-round xFPT (`pred_log.csv`) against the real points, completed rounds 2–14 (3,800+ player-rounds).
- **No leak:** a row of `prices.csv` is overwritten until the game moves to the next matchday, i.e. after the round.
  `pre_round_pop.py` takes the POP from the last commit before each round's first tip-off. The two agree (r 0.998,
  mean difference 0.1 points), and every test below uses the pre-tip-off POP.
- **Squad test:** the best squad under 93 credits each round with the real prices, chosen by xFPT alone or by
  a + b·xFPT + c·price + d·log(1+POP). The coefficients are fitted walk-forward on the earlier rounds only (judged R6–14).

## Results
**(1) At equal xFPT the crowd is right more often than the model.** Players with xFPT ≥ 10:

| POP | Players | xFPT | Real | Real / xFPT |
|---|---|---|---|---|
| < 3% | 464 | 12.1 | 9.4 | 0.78 |
| 3–10% | 321 | 14.0 | 12.3 | 0.88 |
| > 10% | 195 | 17.2 | 17.0 | 0.99 |

The same holds inside narrow xFPT bands (11–14: 0.77 / 0.94 / 0.98; 14–18: 0.75 / 0.78 / 1.10), and in both halves of the season (R2–8: 0.81 / 0.83 / 0.96; R9–14: 0.77 / 0.88 / 1.06).
The model's high predictions that the crowd ignores are where the overestimate of 023 lives.

**Squad points per round (R6–14, 9 rounds), against xFPT alone:**

| Chosen by | Squad | Difference | Won / lost |
|---|---|---|---|
| xFPT | 122.0 | — | — |
| + price | 125.6 | +3.5 ± 4.5 | 2 / 2 |
| + POP | 132.6 | **+10.6 ± 4.5** | 7 / 2 |
| + price + POP | 142.6 | **+20.6 ± 5.1** | 7 / 2 |

- The MAE doesn't improve (5.60 raw vs 5.63 with POP): the gain is in **who** gets picked at the top, not in the average.
- **Caution:** one season, 9 rounds, four variants tried on the same rounds. Rule 3 asks for a clear win, and there is
  no second season with POP to confirm it.

**(2) POP and price changes:** no. With the round's points known, POP and ΔPOP add nothing (MAE 0.076 → 0.076).

**(3) Differentials:** the model's top 20 has a median POP of 10%, and only 9% of them are under 3%. Without other
managers' teams a ranking simulation can't be checked, so no differential mode. (1) argues against one: a low POP at
high xFPT is more often a model error than a hidden chance.

## Decision
- **No change now.** The coefficients fitted on R2–14 are **frozen** in `result.json` (`frozen`; a re-run keeps them
  unless `--refreeze`).
- **At Round 20:** `python research/014_pop/pre_round_pop.py` then `python research/014_pop/run.py --judge-frozen`
  judges them on R15–20 without refitting. If «+ price + POP» wins again (≥ 2 SE), ship it as a correction of the
  xFPT that the optimizer uses for picks (trades, lineup), with the frozen form, and show it on the card as an ⓘ.
