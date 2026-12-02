"""R&D 025: is the refit's squad-points gain more than noise? Per-round paired differences vs prev_only
(mean, standard error, rounds won) for each variant; the same rounds and prices for both.

python research/025_midseason_refit/paired.py   -> paired.json
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run as r025  # noqa: E402

out = {}
for season, upto in r025.CASES.items():
    prev, cur = r025.wf(season - 1), r025.wf(season)
    built = r025._lib.build(season, r025.P)
    test_b = built[built["round"] > upto]
    coefs = {"prev_only": r025.bt.fit(prev)}
    for w in (1, 2, 3):
        coefs[f"x{w}"] = r025.bt.fit(pd.concat([prev] + [cur[cur["round"] <= upto]] * w, ignore_index=True))
    per = {}
    for name, c in coefs.items():
        x = r025._lib.predict(test_b, {**r025.P, "coef": c})
        per[name] = np.array([r025._lib.squad_points(g, x.loc[g.index]) for _, g in test_b.groupby("round")])
    res = {}
    for name in ("x1", "x2", "x3"):
        d = per[name] - per["prev_only"]
        d = d[~np.isnan(d)]
        res[name] = {"rounds": int(len(d)), "mean": round(float(d.mean()), 1),
                     "se": round(float(d.std(ddof=1) / np.sqrt(len(d))), 1),
                     "won": int((d > 0).sum()), "lost": int((d < 0).sum())}
    out[str(season)] = res
(HERE / "paired.json").write_text(json.dumps(out, indent=1))
print(json.dumps(out, indent=1))
