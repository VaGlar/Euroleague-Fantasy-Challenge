"""R&D 023, again after R14 (2/12/2026): does the top's overestimation fade after the early rounds?

  A2  the live log by blocks of rounds (1–5, 6–10, 11–14): bias of each round's top 20
  E2  the backtest model, three seasons, rounds <= 8 vs >= 9: bias of each round's top 20
  F2  a correction for rounds >= 9 only («shrink the top»: above k a share s counts), fitted on one past
      season and judged on the other, on error and on squad points with a budget (as F)

python research/023_live_bias/rerun_r14.py   -> result_r14.json (prints a summary)
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import _lib  # noqa: E402
import run as r023  # noqa: E402

SEASON = r023.SEASON
LATE = 9


def a2() -> dict:
    d = r023.live()
    out = {}
    for lo, hi in ((1, 5), (6, 10), (11, 14)):
        s = d[d["round"].between(lo, hi)]
        top = pd.concat([g.nlargest(20, "x_pred") for _, g in s.groupby("round")])
        out[f"R{lo}-{hi}"] = {"n": int(len(s)), "bias_all": round(float((s["fp"] - s["x_pred"]).mean()), 2),
                              "top20_pred": round(float(top["x_pred"].mean()), 2),
                              "top20_actual": round(float(top["fp"].mean()), 2),
                              "top20_naive": round(float(top["naive"].mean()), 2),
                              "by_level": r023.by_level(s, "x_pred")}
    return out


def built() -> dict:
    data = {}
    for season in (SEASON - 2, SEASON - 1, SEASON):
        df = _lib.build(season)
        df["pred"] = _lib.predict(df, r023.P)
        data[season] = df
    return data


def e2(data) -> dict:
    out = {}
    for season, df in data.items():
        row = {}
        for name, part in (("early_r1_8", df[df["round"] < LATE]), ("late_r9_plus", df[df["round"] >= LATE])):
            if part.empty:
                continue
            top = pd.concat([g.nlargest(20, "pred") for _, g in part.groupby("round")])
            row[name] = {"rounds": int(part["round"].nunique()),
                         "top20_pred": round(float(top["pred"].mean()), 2),
                         "top20_actual": round(float(top["fpts"].mean()), 2),
                         "top20_bias_pct": round(float(top["fpts"].mean() / top["pred"].mean() - 1) * 100, 1)}
        out[season] = row
    return out


def f2(data) -> dict:
    grid = [(k, s) for k in (8, 10, 12, 15) for s in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0)]
    late = {s: d[d["round"] >= LATE] for s, d in data.items()}
    out = {}
    for fit_s, test_s in ((SEASON - 2, SEASON - 1), (SEASON - 1, SEASON - 2), (SEASON - 1, SEASON)):
        tr = late[fit_s][late[fit_s]["dressed"]]
        k, s = min(grid, key=lambda g: float(np.abs(tr["fpts"] - r023._shrink(tr["pred"], *g)).mean()))
        te = late[test_s]
        rows = {}
        for name, (kk, ss) in (("raw", (0, 1.0)), ("shrink", (k, s))):
            x = pd.Series(r023._shrink(te["pred"], kk, ss), index=te.index)
            sq = [_lib.squad_points(g, x.loc[g.index]) for _, g in te.groupby("round")]
            dr = te["dressed"]
            rows[name] = {"mae_dressed": round(float((te.loc[dr, "fpts"] - x[dr]).abs().mean()), 3),
                          "squad_per_round": round(float(np.nanmean(sq)), 1), "rounds": len(sq)}
        rows["squad_diff"] = round(rows["shrink"]["squad_per_round"] - rows["raw"]["squad_per_round"], 1)
        rows["mae_diff"] = round(rows["shrink"]["mae_dressed"] - rows["raw"]["mae_dressed"], 3)
        out[f"fit{fit_s}_test{test_s}"] = {"k": k, "s": s, **rows}
    return out


if __name__ == "__main__":
    data = built()
    res = {"A2_live_blocks": a2(), "E2_backtest_top20": e2(data), "F2_late_shrink": f2(data)}
    (HERE / "result_r14.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k != "A2_live_blocks"}, ensure_ascii=False, indent=1))
