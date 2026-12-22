# 008 — Trade policy in a whole-season simulation

**Date:** 28/9/2026 · **Status:** ❌ no change needed for normal rounds · 🔧 **unlimited windows changed to max-EV (21/12,** see below)

## Question
The trade optimizer's settings were set by reasoning, not by data:
- horizon weights 1 / 0.6 / 0.35 for the current and the next two rounds,
- a minimum gain of +2 per trade,
- up to 4 trades per round.

Are they right?

## Method
- **Each policy plays a whole season**, from round 3 to the end.
- **Start:** the best squad with a budget of 93 credits (100 minus ~7 for the coach).
- **Each round:**
  - the trades the **same optimizer** as live operation would propose (`optimize.transfers`),
  - five, 6th man and captain (`optimize.lineup`),
  - the real fantasy points. A player who didn't play brings 0.
- **Rules:** unlimited changes after rounds 6, 13, 18, 23, 28, 34, as in the game.
- **Predictions** for the current and the next two rounds, only with what was known before each round (`_lib.build_horizon`).
- **Prices** estimated and fixed, as in 004. Two seasons.

## Results: season points total (difference from the current settings ± standard error)

| Policy | 2025–26 (rounds 3–38) | 2024–25 (rounds 3–34) | Trades |
|---|---|---|---|
| **Current** (1/.6/.35, gain 2, 4 trades) | **5,303** | **4,699** | 65 / 51 |
| Next round only | +35 ± 87 | +8 ± 167 | 59 / 59 |
| Flat horizon (1/1/1) | −165 ± 119 | −274 ± 139 | 72 / 72 |
| Longer horizon (1/.8/.6) | −178 ± 96 | −162 ± 118 | 67 / 71 |
| Minimum gain 0 | +59 ± 85 | −38 ± 118 | 81 / 93 |
| Minimum gain 4 | −68 ± 95 | −72 ± 183 | 39 / 40 |
| Minimum gain 6 | **−338 ± 151** | **−329 ± 189** | 27 / 16 |
| Up to 2 trades | **−313 ± 104** | **−268 ± 146** | 45 / 40 |
| No trades (only in the «windows») | **−489 ± 182** | **−590 ± 205** | 0 / 0 |

## Conclusions
- **Trades are worth a lot.** Without them you lose ~500–600 points a season (~10–12%), in both seasons.
- **Use all 4.** A limit of 2 costs ~270–310 points.
- **Strict thresholds cost.** With a minimum gain of 6 you lose ~330 points. Between 0 and 4 the differences are noise. 2 sits in the middle of the good range.
- **A long horizon hurts.** When the next rounds count almost as much as the current one, you lose ~160–270 points, with the same sign in both seasons. Predictions 2–3 weeks out are less reliable (form changes, injuries), and the horizon counts them as certain. The current 1/.6/.35 is statistically no different from «next round only».

## Limits
- Prices don't change. In the game, price changes add value to trading early, before a player rises.
- No turns, no coach, no knowledge of injuries or news: live operation knows them.
- The standard error is large, because the season is one. Only what comes out with the same sign in both seasons counts as reliable.

## Decision
The current settings stay. We don't lengthen the horizon. A slight reduction of the next rounds' weight could be tried this season with the tracking, but the data don't justify it yet.

## Recheck (21/12) — the unlimited-transfer windows on their own

The first run averaged every round together, so the unlimited-transfer windows (after rounds 6, 13, 18, 23, 28, 34, when the whole team can be rebuilt) were drowned out. A live bug made them worth isolating: in those windows the pipeline raises the trade cap to 11, which makes the per-k MILP barely prune (the `keep >= owned - max_trades` bound is almost free), so CBC can stop at its 30s time limit on a sub-optimal squad — once leaving a player who had stopped playing in the team when a clear upgrade existed.

`unlimited_recheck.py` plays whole seasons with identical **normal** rounds (4 trades, gain 2), so the only thing that differs is the unlimited windows. Variants there: **A** = go to the max-EV squad within budget (every positive upgrade); **B (gain 2 / gain 4)** = the minimum-gain gate, at most 11 trades; and a *keep bonus* equal to the gain threshold (one MILP, no trade-count loop — the first fix for the timeout).

| Unlimited-window policy | 2025 vs gate-2 | 2024 vs gate-2 | trades/season (2025 · 2024) |
|---|---|---|---|
| Keep bonus, gain 2 (first fix) | **0.0** | **0.0** | 14 · 15 |
| Trade-count loop, gain 2 | 0.0 (ref) | 0.0 (ref) | 14 · 15 |
| **A — max-EV squad (now shipped)** | −3.1 ± 70 | −27.1 ± 88 | 24 · 22 |
| Trade-count loop, gain 4 | −30.8 ± 82 | +11.1 ± 118 | 6 · 4 |

The first read of this table was «the keep-bonus solve is the gate exactly, A doesn't win, keep the gate». A live case (R19, 21/12) overturned that.

- **The season total can't choose between the gate and A.** A vs gate-2 is −3.1 ± 70 / −27.1 ± 88 — both inside one standard error of zero over a single season. That is not evidence the gate is better; it is evidence the season-long signal is too weak to tell them apart. «Ties on points» was the honest read of the numbers, no more.
- **The gate's cost is in-round, and it hides in that noise.** Live R19 shows it directly: the gate kept a benched owned forward who had stopped playing (Edwin Jackson, horizon xFPT 5.6) for its own keep-bonus, while a rebuild that sold him scored more — kept-Jackson squad 272.8 effective xFPT, max-EV squad 276.1, a **~3.3-point loss** that window. Over a season a handful of such losses are real but get buried under the ±70.
- **Churn is free here, so A is never worse in expectation.** A is by construction the budget-feasible squad with the most expected points. In a free window the only thing the gate buys is fewer moves — cosmetic for a tool that just displays the plan, and paid for by holding dead weight that makes the tool look broken. So the trade-off reverses **in the free window specifically**: the gate's churn-reduction is worth it only when a trade costs points (never, here) or when fewer moves matter to the manager more than expected points (they don't, for an advisory tool).
- **Normal rounds are unchanged.** The gate and the +2 threshold stay there, where trades are scarce: gain 4 is clearly worse in 2025 (−31) and noise in 2024; gain 0 ≈ gain 2 (pass 2 confirms the original finding). The change below is only for the unlimited windows.

**Decision (revised):** ship A (max-EV) in the unlimited windows; keep the gate and the +2 threshold in the normal rounds.

Numbers in `result_unlimited_r21.json`. The fix is in `elf/optimize.py` (`transfers`, the `rebuild_if_unlimited` branch now solves for the max-EV squad — the keep bonus is gone); `unlimited_recheck.py`'s `rebuild_if_unlimited=True` path is therefore policy A.
