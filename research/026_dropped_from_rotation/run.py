"""R&D 026 — a regular who suddenly stops playing: should his xFPT drop toward 0?

Live gap (R19, Jackson): a player the game still lists as available (`avail_game=1`, `injured=False`),
who WAS a regular but has not played the last 1-2 games (0 minutes, coach's decision / silent drop),
keeps a high xFPT. The model only down-weights him when the "returning" penalty fires, and that needs
ALL of the last 3 team games missed (`miss3 >= 3`); the season-long participation factor reacts slowly.
So a 2-game not-played run leaves him near his old value. 020 showed a GENERAL participation factor
helps MAE a little but hurts squad points (it lowers cheap bench fillers). This asks a NARROWER question:
for a player who was a regular and then has a short recent not-played run, what does he actually score,
and does a run-triggered penalty help?

A player's "recent not-played run" = his team's most recent games before the round that he did not play
(0 minutes; absent or dressed-DNP), counted only while he was a prior regular (played >= 50% of his
team's games before the run, with >= 4 such games). "Not played" here is the coach's call, distinct from
the injury_out / released flags the model already predicts as 0 — those are excluded so we measure only
the silent drops.

Part A (descriptive): actual PIR by recent-run length, vs the player's own pre-run baseline.
Part B (squad points + MAE): multiply the model's xFPT by `pen` where the run is >= `thr`, and measure
    over whole seasons with the same harness as 020. Variants judged out of sample (fit one season, test
    the other), the only reliable read with one season per year.

python research/026_dropped_from_rotation/run.py   (~3 min) -> result.json
"""
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import _lib  # noqa: E402
from elf import history  # noqa: E402

spec = importlib.util.spec_from_file_location("r020", HERE.parent / "020_participation" / "run.py")
r020 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r020)
P = r020.P

PRIOR_MIN_GAMES = 4      # a "prior regular": at least this many games played before the run
PRIOR_MIN_RATE = 0.5     # and at least this share of his team's games before the run
THRS = (1, 2, 3)         # run length that triggers the penalty
PENS = (0.0, 0.25, 0.5)  # what to multiply the xFPT by when the run is >= thr


def played_timelines(season: int):
    """(person_id, team) -> [(utc, played)] over the team's games since his first appearance with it,
    in time order. played = he was on the floor (min > 0); a 0-minute game (absent or dressed-DNP) is
    not played. Also returns, per (person_id, team), his pre-run baseline PIR (mean when he played)."""
    games = history.load("games", season)
    games["utc"] = pd.to_datetime(games["utc"])
    g = games[games["played"]]
    tg = pd.concat([g[["gamecode", "utc", "home"]].rename(columns={"home": "team"}),
                    g[["gamecode", "utc", "away"]].rename(columns={"away": "team"})]).sort_values("utc")
    utc = tg.set_index(["gamecode", "team"])["utc"]
    box = history.load("players", season)
    box["person_id"] = box["person_id"].astype(str)
    pir = box.set_index(["person_id", "team", "gamecode"])["pir"]
    on_floor = {(str(r.person_id), r.team, r.gamecode) for r in box.itertuples() if (r.min or 0) > 0}
    out = {}
    for (pid, team), grp in box.groupby(["person_id", "team"]):
        appeared = set(grp["gamecode"])                         # on the sheet at all (dressed)
        codes = tg[tg["team"] == team]
        first = min((utc.get((c, team), pd.Timestamp.max) for c in appeared), default=pd.Timestamp.max)
        codes = codes[codes["utc"] >= first].sort_values("utc")
        tl = [(row.utc, (pid, team, row.gamecode) in on_floor) for row in codes.itertuples()]
        out[(pid, team)] = tl
    return games, out


def recent_run(tl, before) -> tuple[int, int, int]:
    """From the games strictly before `before`: (recent not-played run, games played before the run,
    total games before the run). The run is the tail of consecutive not-played games."""
    past = [p for (u, p) in tl if u < before]
    run = 0
    for p in reversed(past):
        if p:
            break
        run += 1
    before_run = past[:len(past) - run] if run else past
    return run, sum(1 for p in before_run if p), len(before_run)


def features(season: int) -> pd.DataFrame:
    """Per (person_id, round): recent not-played run and whether he was a prior regular."""
    games, tls = played_timelines(season)
    rs = games[(games["phase"] == "RS") & games["played"]]
    start = rs.groupby("round")["utc"].min()
    rows = []
    for (pid, team), tl in tls.items():
        for rnd, before in start.items():
            run, played_before, total_before = recent_run(tl, before)
            regular = played_before >= PRIOR_MIN_GAMES and (
                played_before / total_before if total_before else 0) >= PRIOR_MIN_RATE
            rows.append((pid, int(rnd), run, bool(regular)))
    return pd.DataFrame(rows, columns=["person_id", "round", "run", "regular"])


def prep(df: pd.DataFrame, base: pd.Series, feat: pd.DataFrame, season: int) -> pd.DataFrame:
    """df with the run feature joined, the baseline prediction, and a `released` flag. Reset index so
    positions line up with a fresh base Series."""
    d = df.reset_index(drop=True).copy()
    d["person_id"] = d["person_id"].astype(str)
    d["base"] = base.reset_index(drop=True).values
    d["released"] = r020.released(d, season).reset_index(drop=True).values
    d = d.merge(feat, on=["person_id", "round"], how="left")
    d["run"] = d["run"].fillna(0).astype(int)
    d["regular"] = d["regular"].fillna(False)
    return d


def describe(d: pd.DataFrame) -> dict:
    """Actual PIR vs the model's prediction, by recent-run length, for prior regulars (released excluded:
    the model already zeroes them)."""
    s0 = d[d["regular"] & ~d["released"]]
    out = {}
    for lo, hi, label in ((0, 0, "run0"), (1, 1, "run1"), (2, 2, "run2"), (3, 99, "run3+")):
        s = s0[(s0["run"] >= lo) & (s0["run"] <= hi)]
        if s.empty:
            continue
        played = s["fpts"] > 0
        out[label] = {
            "n": int(len(s)),
            "model_pred_mean": round(float(s["base"].mean()), 2),
            "actual_pir_mean": round(float(s["fpts"].mean()), 2),
            "actual_pir_median": round(float(s["fpts"].median()), 2),
            "share_played": round(float(played.mean()), 3),
            "actual_pir_if_played": round(float(s.loc[played, "fpts"].mean()), 2) if played.any() else None,
        }
    return out


def squad_and_mae(d: pd.DataFrame, thr: int, pen: float) -> dict:
    """Multiply the baseline xFPT by `pen` where the recent run is >= thr for a prior regular (not
    released), then measure season MAE and squad points. thr=99 -> no hits = the baseline."""
    hit = (d["run"] >= thr) & d["regular"] & ~d["released"]
    pred = d["base"].copy()
    pred[hit] = pred[hit] * pen
    err = (pred - d["fpts"]).abs()
    squad = sum(_lib.squad_points(g, pred.loc[g.index]) for _, g in d.groupby("round"))
    return {"n_hit": int(hit.sum()), "mae": round(float(err.mean()), 4), "squad": round(float(squad), 1)}


def main():
    res = {"params": {"prior_min_games": PRIOR_MIN_GAMES, "prior_min_rate": PRIOR_MIN_RATE},
           "descriptive": {}, "squad": {}}
    per_season = {}
    for season in (2024, 2025):
        df = _lib.build(season, P)
        df["person_id"] = df["person_id"].astype(str)
        base = _lib.predict(df, P)
        feat = features(season)
        d = prep(df, base, feat, season)
        res["descriptive"][season] = describe(d)
        r = {"baseline": squad_and_mae(d, thr=99, pen=1.0)}  # thr=99 -> no hits = baseline
        for thr in THRS:
            for pen in PENS:
                r[f"thr{thr}_pen{pen}"] = squad_and_mae(d, thr, pen)
        res["squad"][season] = r
        per_season[season] = r
        print(season, "descriptive:", json.dumps(res["descriptive"][season], indent=1))
        print(season, "squad:", json.dumps(r, indent=1))
    # out of sample: pick the variant with the best squad gain on one season, read it on the other
    res["out_of_sample"] = {}
    for train, test in ((2024, 2025), (2025, 2024)):
        tr, te = per_season[train], per_season[test]
        cand = {k: v for k, v in tr.items() if k != "baseline"}
        best = max(cand, key=lambda k: cand[k]["squad"] - tr["baseline"]["squad"])
        res["out_of_sample"][test] = {
            "chosen_on": train, "variant": best,
            "train_squad_gain": round(tr[best]["squad"] - tr["baseline"]["squad"], 1),
            "test_squad_gain": round(te[best]["squad"] - te["baseline"]["squad"], 1),
            "test_mae_delta": round(te[best]["mae"] - te["baseline"]["mae"], 4)}
    (HERE / "result.json").write_text(json.dumps(res, indent=1))
    print("out_of_sample:", json.dumps(res["out_of_sample"], indent=1))


if __name__ == "__main__":
    main()
