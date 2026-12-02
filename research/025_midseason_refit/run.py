"""R&D 025 (the 005 idea) — refit the context coefficients mid-season with this season's games.

The live coefficients come from last season (ridge, backtest.fit). Around round 17 a season has ~16 rounds of
its own: does adding them win out of sample?

  2025 (a whole season, the real test): fit on 2024 alone (what the live model did) vs 2024 + 2025 R1–16
       (×1, ×2, ×3), judged on 2025 R17–34.
  2026 (this season, few rounds): fit on 2025 alone vs 2025 + 2026 R1–9 (×1, ×2, ×3), judged on R10–14.

Judged on: error and order (backtest.metrics: MAE, Spearman, top-20 hit) and squad points with a budget
(_lib.squad_points: a fresh squad per round, real or estimated prices). Coefficients printed: are they stable?

python research/025_midseason_refit/run.py   -> result.json
"""
import copy
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import _lib  # noqa: E402
from elf import backtest as bt, model  # noqa: E402
from elf.config import MODEL  # noqa: E402

LIVE = json.loads((_lib.ROOT / "data/public/model_params.json").read_text())["params"]
P = {**MODEL, **{k: LIVE[k] for k in ("w_last3", "w_season", "w_prev")}}
CASES = {2025: 16, 2026: 9}      # season: last round used for the refit (judged on the later ones)


def wf(season: int) -> pd.DataFrame:
    d = bt.walk_forward(season, copy.deepcopy(P))
    return d.assign(base=model.blend(d, P)).dropna(subset=["base"])


def case(season: int, upto: int) -> dict:
    prev, cur = wf(season - 1), wf(season)
    built = _lib.build(season, P)
    test_wf = cur[cur["round"] > upto]
    test_b = built[built["round"] > upto]
    variants = {"prev_only": bt.fit(prev)}
    for w in (1, 2, 3):
        variants[f"prev+cur_x{w}"] = bt.fit(pd.concat([prev] + [cur[cur["round"] <= upto]] * w, ignore_index=True))
    out = {"test_rounds": [int(test_wf["round"].min()), int(test_wf["round"].max())],
           "n_test": int(len(test_wf))}
    for name, coef in variants.items():
        p = {**copy.deepcopy(P), "coef": coef}
        x = _lib.predict(test_b, p)
        sq = [_lib.squad_points(g, x.loc[g.index]) for _, g in test_b.groupby("round")]
        dr = test_b["dressed"]
        out[name] = {**bt.metrics(test_wf, model.xpir(test_wf, p)),
                     "fp_mae_dressed": round(float((test_b.loc[dr, "fpts"] - x[dr]).abs().mean()), 3),
                     "squad_per_round": round(float(np.nanmean(sq)), 1),
                     "coef": {k: round(v, 3) for k, v in coef.items()}}
    base = out["prev_only"]
    for name in variants:
        if name != "prev_only":
            out[name]["vs_prev_only"] = {"mae": round(out[name]["mae"] - base["mae"], 3),
                                         "spearman": round(out[name]["spearman"] - base["spearman"], 3),
                                         "squad_per_round": round(out[name]["squad_per_round"] - base["squad_per_round"], 1)}
    return out


if __name__ == "__main__":
    res = {str(s): case(s, u) for s, u in CASES.items()}
    (HERE / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    for s, r in res.items():
        print(s, "test rounds", r["test_rounds"], "n", r["n_test"])
        for k, v in r.items():
            if isinstance(v, dict) and "mae" in v:
                print(f"  {k:14} MAE {v['mae']:.3f} sp {v['spearman']:.3f} top20 {v['top20_hit']:.3f} "
                      f"squad {v['squad_per_round']:6.1f} {v.get('vs_prev_only', '')}")
                print("      coef", v["coef"])
