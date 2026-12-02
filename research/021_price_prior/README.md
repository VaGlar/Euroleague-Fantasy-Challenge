
---

## Again at R14 (2/12/2026) · `grid_r14.py`
Rounds 2–14 instead of 2–3 (the live rule taken out of the logged predictions as before; R2: newcomers K=2, R3 on:
everyone 2·0.5^(g−1)). Mean absolute error of the played rows with 1+ games this season:

| rule | all | newcomers | the others |
|---|---|---|---|
| no price | 5.986 | 6.126 | 5.929 |
| live (K0 2, decay 0.5) | 5.846 | 5.757 | 5.883 |
| newcomers 6, others 2 (decay 0.5) | 5.823 | **5.675** | 5.883 |
| best overall (6, 0.75) | 5.815 | 5.647 | 5.884 |

**Decision (2/12):** shipped newcomers K0 = 6, the others 2, decay 0.5 (`elf/run.py` `price_prior_k`). The gain is the
newcomers' (−0.08), the others unchanged; a longer decay (0.75) adds −0.01 overall, within the noise, and keeps an old
price longer for everyone, so it stays 0.5.
