"""R&D 014 — POP (% of managers who own the player).

(1) Does the crowd know something the model doesn't? Residual (real points - our pre-round xFPT, pred_log.csv)
    by POP, at equal xFPT: OLS real ~ xFPT + log(1+POP), fitted on matchdays 2-8 and judged on 9-last (MAE),
    and the residual by POP band.
(2) Does the change in POP predict the price change beyond the round's points? OLS of the price change on
    the live formula's terms with/without dPOP (POP[m+1] - POP[m], i.e. the managers' moves around round m) and POP[m].
(1b) Squad test: the best squad under 93 credits each round with the real prices, by xFPT alone or by
    a + b*xFPT + c*price + d*log(1+POP), the coefficients fitted walk-forward on the earlier rounds; the POP is the one
    before the round's first tip-off (pre_round_pop.py: no leak). The coefficients fitted on all rounds so far are
    frozen in result.json ("frozen"), to be judged on later rounds without refitting (--judge-frozen).
(3) Differentials, descriptive: how much of the best expected squad is owned by few managers, and what a
    POP-aware pick (x * (1 - POP)) would change. Without other managers' teams a ranking simulation
    can't be validated, so only the size of the effect is measured.

python research/014_pop/run.py -> result.json
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import _lib  # noqa: E402,F401  (puts the repo on the path)
from elf import history, optimize, prices  # noqa: E402
from elf.config import CURRENT_SEASON, PUBLIC  # noqa: E402


def data() -> pd.DataFrame:
    p = pd.read_csv(PUBLIC / "prices.csv", dtype={"person_id": str})
    p = p[(p["position"] != "Head Coach") & p["person_id"].notna() & p["popularity"].notna()].sort_values("matchday")
    g = p.groupby("fantasy_id")
    p["next_price"] = g["price"].shift(-1)
    p["next_pop"] = g["popularity"].shift(-1)
    p["dp"] = (p["next_price"] - p["price"]).round(1)
    p["dpop"] = p["next_pop"] - p["popularity"]
    pts = prices.round_points().rename(columns={"round": "matchday"})
    p = p.merge(pts, on=["person_id", "matchday"], how="left")
    p["points"] = p["points"].fillna(0.0)
    log = pd.read_csv(PUBLIC / "pred_log.csv", dtype={"person_id": str})
    x = log.groupby(["round", "person_id"], as_index=False)["x_pred"].sum().rename(columns={"round": "matchday"})
    g = history.load("games", CURRENT_SEASON)
    done = g.groupby("round")["played"].all()            # completed rounds only (an unplayed one would score 0)
    return p.merge(x, on=["person_id", "matchday"], how="inner").query("matchday in @done[@done].index")


def ols(Xm, y):
    c, *_ = np.linalg.lstsq(Xm, y, rcond=None)
    return c


def crowd(d: pd.DataFrame) -> dict:
    d = d[d["x_pred"] > 0].copy()
    d["lpop"] = np.log1p(d["popularity"])
    tr, te = d[d["matchday"] <= 8], d[d["matchday"] > 8]
    out = {"n": int(len(d)), "rounds": [int(d["matchday"].min()), int(d["matchday"].max())]}
    for lab, cols in (("x_only", ["x_pred"]), ("x_and_pop", ["x_pred", "lpop"])):
        A = lambda s: np.column_stack([np.ones(len(s))] + [s[c] for c in cols])
        c = ols(A(tr), tr["points"].to_numpy())
        out[lab] = {"coef": [round(float(v), 3) for v in c],
                    "mae_test": round(float(np.abs(te["points"] - A(te) @ c).mean()), 3)}
    out["raw_x_mae_test"] = round(float((te["points"] - te["x_pred"]).abs().mean()), 3)
    bands = pd.cut(d["popularity"], [-0.01, 1, 3, 10, 100], labels=["<1%", "1-3%", "3-10%", ">10%"])
    out["by_pop"] = {str(b): {"n": int(len(g)), "x": round(float(g["x_pred"].mean()), 2),
                              "real": round(float(g["points"].mean()), 2),
                              "ratio": round(float(g["points"].sum() / g["x_pred"].sum()), 3)}
                     for b, g in d.groupby(bands, observed=True)}
    # at equal xFPT: high- vs low-POP among players with xFPT >= 10
    h = d[d["x_pred"] >= 10]
    hb = pd.cut(h["popularity"], [-0.01, 3, 10, 100], labels=["<3%", "3-10%", ">10%"])
    out["by_pop_x10"] = {str(b): {"n": int(len(g)), "x": round(float(g["x_pred"].mean()), 2),
                                  "real": round(float(g["points"].mean()), 2),
                                  "ratio": round(float(g["points"].sum() / g["x_pred"].sum()), 3)}
                         for b, g in h.groupby(hb, observed=True)}
    return out


def price_pop(d: pd.DataFrame) -> dict:
    d = d.dropna(subset=["dp", "dpop"])
    d = d[d["price"] > 0]
    base = [np.ones(len(d)), d["points"], d["price"], d["points"] / d["price"]]
    y = d["dp"].to_numpy()
    out = {"n": int(len(d))}
    for lab, extra in (("points_only", []), ("plus_pop", [d["popularity"]]), ("plus_dpop", [d["dpop"]]),
                       ("plus_both", [d["popularity"], d["dpop"]])):
        Xm = np.column_stack(base + extra)
        tr = (d["matchday"] <= 8).to_numpy()
        c = ols(Xm[tr], y[tr])
        res = y[~tr] - Xm[~tr] @ c
        out[lab] = {"mae_test": round(float(np.abs(res).mean()), 4), "coef_extra": [round(float(v), 4) for v in c[4:]]}
    out["corr_dpop_resid"] = None
    c = ols(np.column_stack(base), y)
    out["corr_dpop_resid"] = round(float(np.corrcoef(y - np.column_stack(base) @ c, d["dpop"])[0, 1]), 3)
    return out


def differentials(d: pd.DataFrame) -> dict:
    """In each round, the top 20 by xFPT: their POP, and how often a lower-POP player within 1 xFPT exists."""
    rows = []
    for m, g in d[d["x_pred"] > 0].groupby("matchday"):
        top = g.nlargest(20, "x_pred")
        rows.append({"m": int(m), "pop_mean_top20": float(top["popularity"].mean()),
                     "pop_median_top20": float(top["popularity"].median()),
                     "share_top20_under3": float((top["popularity"] < 3).mean())})
    r = pd.DataFrame(rows)
    return {k: round(float(r[k].mean()), 3) for k in ("pop_mean_top20", "pop_median_top20", "share_top20_under3")}


VARIANTS = {"x": [], "x+price": ["price"], "x+pop": ["lpop"], "x+price+pop": ["price", "lpop"]}


def _design(s: pd.DataFrame, cols: list) -> np.ndarray:
    return np.column_stack([np.ones(len(s)), s["x_pred"]] + [s[c] for c in cols])


def _squad(te: pd.DataFrame, val: pd.Series) -> float:
    pool = [{"id": i, "position": q.position, "price": q.price, "x_h": float(val[i]), "x_now": float(val[i])}
            for i, q in te.iterrows()]
    pool.append({"id": -1, "position": "Head Coach", "price": 0.0, "x_h": 0.0, "x_now": 0.0})
    s = optimize.best_squad(pool, budget=93.0)
    return sum(float(te.at[q["id"], "points"]) * (0.5 if q["role"] == "πάγκος" else 1.0) * (2.0 if q["captain"] else 1.0)
               for q in s["team"] if q["id"] != -1)


def pre_round(d: pd.DataFrame) -> pd.DataFrame:
    pre = pd.read_csv(HERE / "pop_pre_round.csv", dtype={"person_id": str})
    d = d.merge(pre[["person_id", "matchday", "pop_pre"]], on=["person_id", "matchday"])
    d = d.assign(popularity=d["pop_pre"])
    d = d[d["x_pred"] > 0].copy()
    d["lpop"] = np.log1p(d["popularity"])
    return d


def squad_test(d: pd.DataFrame, frozen: dict | None = None) -> dict:
    res = {k: [] for k in VARIANTS}
    rounds = []
    for m in sorted(d["matchday"].unique()):
        tr, te = d[d["matchday"] < m], d[d["matchday"] == m]
        if frozen is None and tr["matchday"].nunique() < 4:
            continue
        if frozen is not None and m <= frozen["last_round"]:
            continue
        rounds.append(int(m))
        for lab, cols in VARIANTS.items():
            if lab == "x":
                val = te["x_pred"]
            else:
                c = np.array(frozen[lab]) if frozen else ols(_design(tr, cols), tr["points"].to_numpy())
                val = pd.Series(_design(te, cols) @ c, index=te.index)
            res[lab].append(_squad(te, val))
    a = np.array(res["x"])
    out = {"rounds": rounds}
    for k in VARIANTS:
        dd = np.array(res[k]) - a
        out[k] = {"squad": round(float(np.mean(res[k])), 1), "vs_x": round(float(dd.mean()), 1),
                  "se": round(float(dd.std(ddof=1) / np.sqrt(len(dd))), 1) if len(dd) > 1 else None,
                  "won": int((dd > 0).sum()), "lost": int((dd < 0).sum())}
    return out


def main():
    d = data()
    p = pre_round(d)
    if "--judge-frozen" in sys.argv:
        frozen = json.loads((HERE / "result.json").read_text())["frozen"]
        print(json.dumps(squad_test(p, frozen), indent=1))
        return
    # the frozen coefficients are the pre-registered test: a re-run keeps them unless --refreeze
    prev = json.loads((HERE / "result.json").read_text()).get("frozen") if (HERE / "result.json").exists() else None
    frozen = prev if prev and "--refreeze" not in sys.argv else {"last_round": int(p["matchday"].max()),
              **{k: [round(float(v), 4) for v in ols(_design(p, c), p["points"].to_numpy())]
                 for k, c in VARIANTS.items() if c}}
    out = {"crowd": crowd(d), "squad": squad_test(p), "frozen": frozen, "price": price_pop(d),
           "differentials": differentials(d)}
    (HERE / "result.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
