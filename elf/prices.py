"""Price-change forecast ($ = likely to rise / drop after this round).

The game's rule, found from the data (R&D 013, 2026-27 R1-14): after each round the
price moves by how far the player's **plain PIR** (no win bonus) was from his price,

    delta_price = round( PRICE_K * (PIR - price) , 0.1 )

so it holds while |PIR - price| < PRICE_HOLD and steps 0.1 cr every PRICE_STEP of PIR.
We don't forecast the change (one game decides it); we show, per player, the PIR he
needs to rise or to drop, and where this round's expected PIR falls between them.

The expected PIR is x_now with the win bonus taken back out (x_now = PIR x (1 + win
bonus); the price ignores the bonus). The slope is nearly flat across price, so a single
k is used; direction (rise / hold / drop) is ~essentially deterministic outside the band.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import history
from .config import CURRENT_SEASON, PUBLIC, WIN_BONUS
from .model import win_prob

PRICE_K = 0.0407     # cr per (PIR - price); plain PIR, no win bonus (fit on |PIR-price|>=3)
PRICE_HOLD = 1.2     # |PIR - price| below this: the price holds (0.05 / k, rounded)
PRICE_STEP = 2.5     # PIR per 0.1 cr step, for the bar's ticks (0.1 / k, rounded)


def round_points(season: int = CURRENT_SEASON) -> pd.DataFrame:
    """Fantasy points per player per round from the box scores (PIR, +10% on a win)."""
    games = history.load("games", season)
    box = history.load("players", season)
    if games.empty or box.empty:
        return pd.DataFrame(columns=["person_id", "round", "points"])
    g = games[games["played"]]
    win = {}
    for r in g.itertuples():
        win[(r.gamecode, r.home)] = r.home_score > r.away_score
        win[(r.gamecode, r.away)] = r.away_score > r.home_score
    box = box.merge(g[["gamecode", "round"]], on="gamecode")
    box["points"] = box["pir"] * (1 + WIN_BONUS * box.apply(
        lambda r: win.get((r["gamecode"], r["team"]), False), axis=1))
    return box.groupby(["person_id", "round"], as_index=False)["points"].sum()


def fit_price_model():
    """Coefficients of delta_price ~ [1, pts, price, pts/price], or None if too little data."""
    path = PUBLIC / "prices.csv"
    if not path.exists():
        return None
    p = pd.read_csv(path, dtype={"person_id": str})
    if p["matchday"].nunique() < 2:
        return None
    p = p.sort_values("matchday")
    p["next_price"] = p.groupby("fantasy_id")["price"].shift(-1)
    p = p.dropna(subset=["next_price", "person_id"])
    pts = round_points()
    # prices of matchday m are set before round m is played; round number == matchday
    d = p.merge(pts, left_on=["person_id", "matchday"], right_on=["person_id", "round"],
                how="left")
    d["points"] = d["points"].fillna(0)  # did not play -> 0
    d = d[d["price"] > 0]
    if len(d) < 60:
        return None
    X = np.column_stack([np.ones(len(d)), d["points"], d["price"], d["points"] / d["price"]])
    y = (d["next_price"] - d["price"]).to_numpy()
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ coef
    return {"coef": coef.tolist(), "n": int(len(d)), "rmse": float(np.sqrt(np.mean(resid ** 2)))}


def expected_pir(table: pd.DataFrame) -> pd.Series:
    """This round's expected plain PIR: x_now (which carries the +win% bonus) with the
    bonus taken back out, since the price rule ignores it. No margin known -> x_now as is."""
    margin = pd.to_numeric(table.get("margin", pd.Series(np.nan, index=table.index)),
                           errors="coerce")
    factor = 1 + WIN_BONUS * margin.map(win_prob)       # NaN where there is no game
    return table["x_now"] / factor.where(factor.notna(), 1.0)


def annotate(table: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Add the price thresholds and trend from the game's rule:
      x_pir       this round's expected plain PIR (where the marker sits),
      rise_at     the PIR at/above which the price rises (price + PRICE_HOLD),
      fall_under  the PIR at/below which it drops (price - PRICE_HOLD),
      price_delta the expected change in credits (one game decides it: a hint, not a promise),
      price_trend "up" / "down" / None.
    Returns (table, info with the rule's constants, so the page draws the same bar)."""
    t = table.copy()
    for c in ("x_pir", "rise_at", "fall_under", "price_delta"):
        t[c] = np.nan
    t["price_trend"] = None
    ok = t["price"].notna() & t["x_now"].notna() & (t["position"] != "Head Coach")
    healthy = t.get("avail_game", pd.Series(1.0, index=t.index)).fillna(1.0) >= 1
    t.loc[ok, "x_pir"] = expected_pir(t).loc[ok].clip(lower=0).round(1)
    t.loc[ok, "rise_at"] = (t.loc[ok, "price"] + PRICE_HOLD).round(1)
    t.loc[ok, "fall_under"] = (t.loc[ok, "price"] - PRICE_HOLD).round(1)
    d = ok & t["x_pir"].notna()
    t.loc[d, "price_delta"] = (PRICE_K * (t.loc[d, "x_pir"] - t.loc[d, "price"])).round(1)
    t.loc[d & (t["x_pir"] >= t["rise_at"]) & healthy, "price_trend"] = "up"
    t.loc[d & (t["x_pir"] <= t["fall_under"]), "price_trend"] = "down"
    return t, {"method": "rule", "k": PRICE_K, "hold": PRICE_HOLD, "step": PRICE_STEP}
