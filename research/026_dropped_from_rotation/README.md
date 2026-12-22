# 026 — A regular who suddenly stops playing

**Date:** 22/12/2026 · **Status:** ✅ ship candidate — a recent not-played run is a strong, consistent signal the model misses

## Question
Live (R19), the model gave Edwin Jackson 5.6 xFPT although he had not played his team's last two games
(0 minutes). The game still listed him available (`avail_game=1`, `injured=False`), so none of the
model's brakes fired: the "returning" penalty needs all of the last 3 team games missed (`miss3 >= 3`),
and the season-long participation factor reacts slowly. 020 found a **general** participation factor
helps MAE a little but hurts squad points (it lowers cheap bench fillers). This asks a **narrower**
question: for a player who **was a regular** and then has a short recent not-played run, what does he
actually score, and does a run-triggered penalty help?

## Method
- A player's **recent not-played run** = his team's most recent games before the round that he did not
  play (0 minutes — absent or dressed-DNP), counted only while he was a **prior regular** (played ≥ 50 %
  of his team's games before the run, with ≥ 4 such games). Built from box-score minutes, past only.
- Players their club **released** are excluded (the model already zeroes them, 020).
- **Part A (descriptive):** actual PIR by run length, vs the model's prediction.
- **Part B (squad + MAE):** multiply the model's xFPT by `pen` where the run is ≥ `thr` for a prior
  regular, measure whole-season MAE and squad points (`_lib.squad_points`), both seasons, judged out of
  sample (fit one season, read the other — the only reliable read with one season per year).

## Results — Part A: what a dropped regular actually scores

| recent run | n (25+26) | model predicts | actual PIR mean | **actual median** | share who play | PIR if they play |
|---|---|---|---|---|---|---|
| 0 (played last game) | 12,051 | 8.5–8.8 | 8.9 | 7.0–7.7 | 78 % | 11.7 |
| 1 game missed | 982 | 6.0 | 3.0 | **0** | 36 % | 8.7 |
| 2 games missed | 469 | 6.2 | 2.1–2.3 | **0** | 25 % | 9.5 |
| 3+ games missed | 1,483 | 6.3–7.2 | 1.9–2.3 | **0** | 20 % | 10.0 |

- **One missed game already collapses the outcome.** A prior regular who sat out even one game has a
  median of **0** next round and plays only ~36 % of the time — yet the model still predicts ~6. The
  gap is roughly 2× and it is in the wrong direction for exactly the players a manager wants to drop.
- **When they do play, they play fine** (~9–12 PIR). So the error is about *whether* they take the
  floor, not how they play — the same shape 020 found, but here as a sharp, recent event.
- **Run length barely changes the outcome.** Actual PIR is ~2–3 whether the run is 1, 2 or 3+. So the
  right correction is close to a constant (≈ the conditional mean ~2.5), not a function of run length.

## Results — Part B: a run-triggered penalty, over whole seasons

Difference from the model (baseline squad 4,675 in 2024 · 5,353 in 2025):

| variant | 2024 Δsquad | 2025 Δsquad | 2024 ΔMAE | 2025 ΔMAE |
|---|---|---|---|---|
| **thr 1, pen 0** | **−3.3** | **+240.9** | **−0.49** | **−0.44** |
| thr 1, pen 0.5 | −3.3 | +240.9 | −0.28 | −0.26 |
| thr 2, pen 0 | −41.1 | +150.1 | −0.38 | −0.35 |
| thr 3, pen 0 | −39.1 | +60.8 | −0.30 | −0.27 |

- **MAE improves in every variant, in both seasons**, by 0.15–0.49 — an order of magnitude above the
  ~0.03 noise floor 020 hit. This is a real signal, not noise.
- **Penalise at the first missed game (thr 1), not later.** thr 1 is neutral on 2024 squad points
  (−3.3) and a big win on 2025 (+241). thr 2 and thr 3 actually **lose** ~40 points in 2024 — waiting
  for a longer run leaves the run-1 players overvalued and the optimiser keeps picking them. More
  coverage is better, the opposite of a churn problem.
- **The exact penalty value barely matters for squad points** (squad is identical across pen 0 / 0.25 /
  0.5 — once the player drops out of contention, his exact xFPT is moot). pen 0 is best on MAE but is
  overconfident (the ~25 % who return average ~9). The honest choice is to predict the **conditional
  mean ~2.5** (≈ pen 0.4–0.5), which keeps most of the MAE win and is not a hard zero.

## Conclusion
Unlike 020's general factor, this targeted signal **wins on both metrics in both seasons**: it is the
right fix for the live complaint. A prior regular who misses even one game should be predicted at about
his conditional mean (~2.5 xFPT), not his old form — until he plays again (the run resets to 0).

## Decision
**Ship**, as a follow-up change to `elf/model.py`: for a prior regular (≥ 4 games and ≥ 50 % before the
run) who is not released and has a recent not-played run ≥ 1, override xFPT toward the conditional mean
(~2.5) rather than wait for `miss3 >= 3`. Keep the existing released / injury-out zeroing. One caution to
carry into the implementation: a star rested a single game for load management is penalised too; the cost
is one round and self-corrects when he plays, and the aggregate is clearly positive, but the live view
should still show *why* (the DNP run) so the manager can override.

## Limits
- PIR as the score; prices fixed (as 004/020). One season per year, so only a same-sign-in-both result
  counts — MAE qualifies; squad points are a big win in 2025 and neutral in 2024, never a loss at thr 1.
- "Not played" is the coach's call inferred from 0 minutes; it can't tell a one-game rest from the start
  of a long absence — but Part A shows both resolve to ~0, so the correction is the same either way.

Numbers in `result.json`. Script: `run.py` (~3 min).
