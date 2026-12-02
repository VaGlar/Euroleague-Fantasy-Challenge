# 023 — The live predictions run high at the top: why, and should we correct?

**Date:** 14/10/2026 (R1–R4, R5 partly played) · **Status:** ❌ no model change · ⏳ again after R10–R12

## Question
The autopilot scores ~20 points/round under its own xFPT (R1 −20.5, R2 −23.8, R3 −20.9, R4 −8.4). The live log shows
why: overall the predictions are unbiased (−0.26), but the players predicted high bring less. 003 found no stable
overestimation of the top (+4% / −2%), but it measured the **second half** of past seasons. Also asked: with five rounds
played, is a light refit of the coefficients with this season worth it?

## Method (`run.py` → `result.json`)
- **A, the live log:** x_pred at tip-off vs real points, by level, and the plain average (naive) on the same rows.
- **B, the backtest model** (form × context, without the live extras: participation, price memory, return factor) on this
  season's rounds 3–5.
- **C, a correction:** linear, and «shrink the top» (above k only a share s counts), fitted on R1–R3, judged on R4–R5.
  Error, bias of the top 20, and squad points with the real prices of that round.
- **D, refit:** last season's coefficients, vs last season + this season's R≤3 (×1, ×3, ×5), judged on R4–R5.
- **E, how fast last season fades** (`prev_decay_k` 2–25), rounds ≤ 8 of three seasons.
- **F, an early-season shrink** (rounds ≤ 8 only), fitted on one past season and judged on the other with squad points.

## Results

**A: live, by predicted level (1,300 predictions, R1–R5)**

| xFPT | n | real − model | real − plain average (same players) |
|---|---|---|---|
| 0–5 | 357 | +0.6 | +0.9 |
| 5–10 | 369 | −0.3 | −0.4 |
| 10–15 | 193 | −2.3 | −3.2 |
| 15–20 | 85 | −2.0 | −3.8 |
| 20+ | 24 | −6.1 | −10.2 |

Each round's top 20 by the model: predicted 17.6, actual 15.0 (−15%); the plain average said 19.8 for them.

- **B:** the backtest model shows the same pattern on this season (15–20: −2.6, 20+: −4.5), so the live extras are not
  the cause.
- **E: the top 20 per round, rounds ≤ 8, three seasons:** −2.5 to −3.2 (2024), −2.6 to −3.2 (2025), −3.2 to −4.0
  (2026), with any `prev_decay_k`. The MAE barely moves (best k 4–10, as now: 5).
- **C (R4–R5 only):**
  - linear: MAE 4.52 → 4.75, worse;
  - shrink-top: MAE 4.46, but it overcorrects the top (+2.6);
  - squad points: equal in R4, +18 in R5 (only turn 1 played: noise).
- **F (squad points per round, rounds 3–8):**
  - fitted on 2024, judged on 2025: **−6.3** (k=15, s=0.6);
  - fitted on 2025, judged on 2024: **+11.2** (k=8, s=0.7);
  - the error improves by 0.002–0.03.
- **D:**
  - MAE on R4–R5: 5.355 (now) → 5.339 / 5.317 / 5.303 with this season ×1 / ×3 / ×5;
  - Spearman and top-20 the same;
  - the pace coefficient jumps 0.50 → 0.81 / 1.31 / 1.69.

## Conclusions
- **The top is overestimated early in every season (~15% in rounds ≤ 8), not only this one.** It is regression to the
  mean: a player who started hot is predicted high, and the plain average overestimates him even more (the model
  already pulls half the way back, through last season). 003 missed it because it looked at the second half.
- **The autopilot's −20/round is this effect:** the optimizer picks exactly the highest predictions, 11 players and a
  captain ×2.
- **A correction doesn't help the picks:** the two past seasons disagree (−6 / +11) and on k, s. It would change the
  numbers shown more than the choices.
- **The refit is within the noise** (−0.05 MAE) and its coefficients aren't stable (pace ×3.4). This agrees with 001
  (the context coefficients aren't stable) and 005 (refit around round 17).

## Decision
- **No model change.** The predictions stay as they are; their order (Spearman, top-20) is what the picks use.
- **Shown in the app:** the team's xFPT early in a season is ~15% optimistic at the top. Optional: an ⓘ note on the
  autopilot's xFPT.
- **Again after R10–R12:** does the top's overestimation fade as the season's games add up (as the second half of 003
  says)? If not, a correction fitted on two seasons' early rounds together. The refit waits for 005.

---

## Again after R14 (2/12/2026) · `rerun_r14.py` → `result_r14.json`

**Question:** does the top's overestimation fade after the early rounds, as the second half of 003 suggested?

**A2: live, each round's top 20 by the model**

| Rounds | n | predicted | actual | | plain average |
|---|---|---|---|---|---|
| R1–5 | 1,407 | 17.8 | 14.7 | **−18%** | 20.0 |
| R6–10 | 1,754 | 17.5 | 16.3 | **−7%** | 18.5 |
| R11–14 | 1,438 | 17.5 | 16.1 | **−8%** | 18.5 |

Overall bias −0.2 / −0.2 / −0.3: the level is right; the gap is in the top only (10–15: −1.5 to −2.0 in every block).

**E2: the backtest model, each round's top 20**

| Season | rounds ≤ 8 | rounds ≥ 9 |
|---|---|---|
| 2024 | −18.6% | −9.6% (26 rounds) |
| 2025 | −18.0% | −14.6% (30 rounds) |
| 2026 | −17.8% | −15.5% (6 rounds) |

**F2: «shrink the top» for rounds ≥ 9**, fitted on one season, judged on another:
- 2024 → 2025: the best fit is no shrink (s = 1.0), 0.0 squad points;
- 2025 → 2024: k 12, s 0.9, MAE +0.005, squad points +0.2/round;
- 2025 → 2026 (6 rounds): +4.1/round, MAE −0.004 (noise at 6 rounds).

### Conclusions
- **It halves after the early rounds but doesn't go away:** −7/−8% live after R5, −10/−15% in the backtest's second
  halves. It is selection («winner's curse»): the top 20 by any noisy estimate include those it overrates. The plain
  average does it more (18.5 for the same players).
- **No correction helps the picks:** shrinking the top changes the numbers, hardly the order; squad points 0.0 / +0.2,
  MAE ±0.005. Same as in the early rounds.

### Decision
- **No model change.**
- **The app says it all season:** the ⓘ next to the team's xFPT (and the autopilot's) now shows in every round, not only
  the first 8: «~15% in the first ~8 Rounds, ~8–10% after; a team of the best is ~10% optimistic».
- The refit is 005 (around round 17).
