"""R&D 013 — is a price rise («$») worth chasing in trades?

(1) How well we forecast the price change. prices.csv holds the game's price before each matchday;
    the change after round m is price[m+1] - price[m]. Walk-forward, matchdays 3..last: the live model
    (elf/prices.py: dP ~ 1 + pts + price + pts/price) is fitted on the matchdays before m and
      a) fed the real points of round m (how much of the game's rule the formula captures),
      b) fed our pre-round xFPT from pred_log.csv (what the app's «$» actually sees).
    Scored against the real change: MAE, correlation, and the «$» flag (predicted >= +0.3).
(2) What a credit is worth. The best squad under the budget (the 004 setup, _lib.squad_points) with
    93 +- 1 / 2 credits for players: expected points (the optimizer's own objective) and the points it
    really scored, per round, in 2025 and 2026. Points per credit per round x rounds left x the rise a
    «$» player really brings = the points a trade could give up to buy him.

python research/013_price_value/run.py -> result.json
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import _lib  # noqa: E402
from elf import model, optimize, prices  # noqa: E402
from elf.config import PUBLIC  # noqa: E402

P = model.params()
FLAG = 0.3


def price_pairs() -> pd.DataFrame:
    p = pd.read_csv(PUBLIC / "prices.csv", dtype={"person_id": str})
    p = p[(p["position"] != "Head Coach") & p["person_id"].notna() & (p["price"] > 0)].sort_values("matchday")
    p["next_price"] = p.groupby("fantasy_id")["price"].shift(-1)
    p = p.dropna(subset=["next_price"])
    p["dp"] = (p["next_price"] - p["price"]).round(1)
    pts = prices.round_points().rename(columns={"round": "matchday"})
    p = p.merge(pts, on=["person_id", "matchday"], how="left")
    p["points"] = p["points"].fillna(0.0)
    log = pd.read_csv(PUBLIC / "pred_log.csv", dtype={"person_id": str})
    x = log.groupby(["round", "person_id"], as_index=False)["x_pred"].sum().rename(columns={"round": "matchday"})
    return p.merge(x, on=["person_id", "matchday"], how="left")


def X(d: pd.DataFrame, pts: str) -> np.ndarray:
    return np.column_stack([np.ones(len(d)), d[pts], d["price"], d[pts] / d["price"]])


def forecast(p: pd.DataFrame) -> dict:
    rows = []
    for m in sorted(p["matchday"].unique()):
        tr, te = p[p["matchday"] < m], p[(p["matchday"] == m)]
        if tr["matchday"].nunique() < 2:
            continue
        coef, *_ = np.linalg.lstsq(X(tr, "points"), tr["dp"].to_numpy(), rcond=None)
        te = te.assign(pred_real=X(te, "points") @ coef)
        tx = te[te["x_pred"].notna()]
        te.loc[tx.index, "pred_x"] = X(tx, "x_pred") @ coef
        rows.append(te)
    d = pd.concat(rows)
    out = {"matchdays": [int(d["matchday"].min()), int(d["matchday"].max())], "n": int(len(d)),
           "sd_change": round(float(d["dp"].std()), 3),
           "share_rise_0.3": round(float((d["dp"] >= FLAG).mean()), 3)}
    for lab, col in (("zero", None), ("real_points", "pred_real"), ("our_xfpt", "pred_x")):
        s = d if col is None else d[d[col].notna()]
        pr = 0.0 if col is None else s[col]
        r = {"n": int(len(s)), "mae": round(float((s["dp"] - pr).abs().mean()), 3)}
        if col:
            r["corr"] = round(float(np.corrcoef(s[col], s["dp"])[0, 1]), 3)
            f = s[col] >= FLAG
            r["flagged"] = int(f.sum())
            r["flag_rose"] = round(float((s.loc[f, "dp"] > 0).mean()), 3)          # the flag went up at all
            r["flag_rose_0.3"] = round(float((s.loc[f, "dp"] >= FLAG).mean()), 3)
            r["flag_mean_change"] = round(float(s.loc[f, "dp"].mean()), 3)
            r["unflagged_mean_change"] = round(float(s.loc[~f, "dp"].mean()), 3)
            r["recall_0.3"] = round(float((f & (s["dp"] >= FLAG)).sum() / max(1, (s["dp"] >= FLAG).sum())), 3)
        out[lab] = r
    # the cumulative gain of holding a «$» player: change over the next 1 / 3 rounds
    full = pd.read_csv(PUBLIC / "prices.csv", dtype={"person_id": str})
    piv = full.pivot_table(index="fantasy_id", columns="matchday", values="price")
    fx = d[d["pred_x"].notna() & (d["pred_x"] >= FLAG)]
    for k in (1, 3, 5):
        g = [piv.at[r.fantasy_id, r.matchday + k] - piv.at[r.fantasy_id, r.matchday]
             for r in fx.itertuples() if (r.matchday + k) in piv.columns and not np.isnan(piv.at[r.fantasy_id, r.matchday + k])]
        out[f"flag_gain_after_{k}"] = {"n": len(g), "mean": round(float(np.mean(g)), 3) if g else None}
    return out


def credit_value(season: int) -> dict:
    df = _lib.build(season, P)
    df = df[df["round"] >= _lib.MIN_ROUND]
    pred = _lib.predict(df, P)
    res = {}
    base = 100.0 - _lib.COACH_PRICE
    for db in (-2, -1, 0, 1, 2):
        exp_, real = [], []
        for _, rnd in df.groupby("round"):
            pool = [{"id": i, "position": r.position, "price": r.price, "x_h": float(pred[i]), "x_now": float(pred[i])}
                    for i, r in rnd.iterrows()]
            pool.append({"id": -1, "position": "Head Coach", "price": 0.0, "x_h": 0.0, "x_now": 0.0})
            s = optimize.best_squad(pool, budget=base + db)
            if not s:
                continue
            e = a = 0.0
            for q in s["team"]:
                if q["id"] == -1:
                    continue
                w = (0.5 if q["role"] == "πάγκος" else 1.0) * (2.0 if q["captain"] else 1.0)
                e += float(pred[q["id"]]) * w
                a += float(rnd.at[q["id"], "fpts"]) * w
            exp_.append(e); real.append(a)
        res[str(db)] = {"rounds": len(exp_), "expected": round(float(np.mean(exp_)), 2), "real": round(float(np.mean(real)), 2)}
    e = [res[str(k)]["expected"] for k in (-2, -1, 0, 1, 2)]
    r = [res[str(k)]["real"] for k in (-2, -1, 0, 1, 2)]
    res["per_credit_expected"] = round(float(np.polyfit(range(-2, 3), e, 1)[0]), 2)
    res["per_credit_real"] = round(float(np.polyfit(range(-2, 3), r, 1)[0]), 2)
    return res


def main():
    out = {"forecast": forecast(price_pairs()), "credit": {s: credit_value(s) for s in (2025, 2026)}}
    (HERE / "result.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
