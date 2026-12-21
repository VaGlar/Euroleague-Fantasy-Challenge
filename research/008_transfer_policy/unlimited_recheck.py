"""R&D 008 recheck (21/12) — the unlimited-transfer windows on their own.

008's headline ("minimum gain 0-4 equivalent, use all trades") averaged every round
together, so the unlimited-transfer windows (after rounds 6, 13, 18, 23, 28, 34, when the
whole team can be rebuilt) were drowned out. A live bug made it sharp: in those windows the
11-trade MILP can stop at the solver's time limit on a sub-optimal squad and silently keep
dead weight (a player who stopped playing). The reliable fix is to go straight to the best
squad within budget (`rebuild_if_unlimited`). But that is a policy too — "take every upgrade"
vs "only upgrades above a gain threshold". This measures which scores more over whole seasons.

Method: every policy plays identical NORMAL rounds (4 trades, gain 2), so the only thing that
differs is what happens in the unlimited windows. Variants there:
  A_maxEV    go to the best squad within budget (every positive upgrade; the shipped fix)
  B_gain2    at most 11 trades, each must add >= 2.0 weighted points (the old gate)
  B_gain4    at most 11 trades, each must add >= 4.0 weighted points (stricter)
A second pass re-checks the normal rounds (gain 0/2/4, 4 trades) with the unlimited window
fixed at the pass-1 winner, to confirm 008's "0-4 equivalent" still holds with the new code.

python research/008_transfer_policy/unlimited_recheck.py   (~12 min) -> result_unlimited_r21.json
"""
import copy
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import _lib  # noqa: E402
from elf import optimize  # noqa: E402
from elf.config import MODEL  # noqa: E402

LIVE = json.loads((_lib.ROOT / "data/public/model_params.json").read_text())["params"]
P = {**copy.deepcopy(MODEL), **{k: LIVE[k] for k in ("w_last3", "w_season", "w_prev", "coef")}}
UNLIMITED_AFTER = {6, 13, 18, 23, 28, 34}
BUDGET = 100.0 - _lib.COACH_PRICE
COACH = {"id": "coach", "position": "Head Coach", "price": 0.0, "x_h": 0.0, "x_now": 0.0}
W = (1, .6, .35)


def weights(r):
    end = min((u for u in UNLIMITED_AFTER if u >= r), default=10 ** 6)
    return [x if r + k <= end else 0.0 for k, x in enumerate(W)]


def rows_at(h, r):
    d = h[h["dec_round"] == r]
    hw = weights(r)
    d = d.assign(k=d["round"] - r)
    d = d.assign(wx=d["pred"] * d["k"].map(lambda k: hw[k] if 0 <= k < len(hw) else 0.0))
    g = d.groupby("person_id").agg(position=("position", "first"), price=("price", "first"), x_h=("wx", "sum"))
    now = d[d["k"] == 0].set_index("person_id")
    g["x_now"] = now["pred"].reindex(g.index).fillna(0.0)
    g["fpts"] = now["fpts"].reindex(g.index).fillna(0.0)
    return g


def _pos(h, pid):
    return h.loc[h["person_id"] == pid, "position"].iloc[0]


def play(h, normal_gain, normal_trades, unlimited_mode, unlimited_gain):
    """unlimited_mode in the windows:
      'ship'   the shipped path: one solve with a keep bonus = unlimited_gain (0 = best squad = max EV)
      'thresh' the old trade-count loop, <= 11 trades, each must add unlimited_gain."""
    rounds = sorted(h["dec_round"].unique())
    squad, total, per_round, unl_trades = None, 0.0, {}, 0
    for r in rounds:
        g = rows_at(h, r)
        pool = [{"id": pid, "position": x.position, "price": float(x.price), "x_h": float(x.x_h), "x_now": float(x.x_now)}
                for pid, x in g.iterrows()]
        if squad is None:
            res = optimize.best_squad(pool + [COACH], budget=BUDGET)
            squad = [q["id"] for q in res["team"] if q["id"] != "coach"]
        else:
            unlimited = (r - 1) in UNLIMITED_AFTER
            mine = [q for q in pool if q["id"] in squad]
            missing = [pid for pid in squad if pid not in g.index]
            mine += [{"id": pid, "position": pos, "price": price, "x_h": 0.0, "x_now": 0.0}
                     for pid, pos, price in ((pid, _pos(h, pid), 0.0) for pid in missing)]
            bank = BUDGET - sum(q["price"] for q in mine)
            hw = weights(r)
            scale = sum(hw) / sum(W)
            if unlimited:
                if unlimited_mode == "ship":
                    tr = optimize.transfers(mine + [COACH], pool + [COACH], bank, max_trades=11,
                                            min_gain_per_trade=unlimited_gain * scale,
                                            rebuild_if_unlimited=True)
                else:
                    tr = optimize.transfers(mine + [COACH], pool + [COACH], bank, max_trades=11,
                                            min_gain_per_trade=unlimited_gain * scale,
                                            rebuild_if_unlimited=False)
            else:
                tr = optimize.transfers(mine + [COACH], pool + [COACH], bank, max_trades=normal_trades,
                                        min_gain_per_trade=normal_gain * scale, rebuild_if_unlimited=False)
            if tr and tr["in"]:
                out = {q["id"] for q in tr["out"]}
                squad = [pid for pid in squad if pid not in out] + [q["id"] for q in tr["in"] if q["id"] != "coach"]
                if unlimited:
                    unl_trades += len([q for q in tr["in"] if q["id"] != "coach"])
        mine = [q for q in pool if q["id"] in squad] + [
            {"id": pid, "position": _pos(h, pid), "price": 0.0, "x_h": 0.0, "x_now": 0.0}
            for pid in squad if pid not in g.index]
        lu = optimize.lineup(mine + [COACH], now="x_now")
        pts = 0.0
        for q in lu["team"]:
            if q["id"] == "coach":
                continue
            a = float(g["fpts"].get(q["id"], 0.0))
            pts += a * (0.5 if q["role"] == "πάγκος" else 1.0) * (2.0 if q["captain"] else 1.0)
        per_round[int(r)] = round(pts, 1)
        total += pts
    return {"total": round(total, 1), "per_round": per_round, "unlimited_trades": unl_trades}


# pass 1: vary the unlimited window, normal rounds fixed (4 trades, gain 2)
PASS1 = {
    "A_maxEV (best squad)": dict(normal_gain=2.0, normal_trades=4, unlimited_mode="ship", unlimited_gain=0.0),
    "ship_penalty_gain2": dict(normal_gain=2.0, normal_trades=4, unlimited_mode="ship", unlimited_gain=2.0),
    "kloop_gain2": dict(normal_gain=2.0, normal_trades=4, unlimited_mode="thresh", unlimited_gain=2.0),
    "kloop_gain4": dict(normal_gain=2.0, normal_trades=4, unlimited_mode="thresh", unlimited_gain=4.0),
}
# pass 2: vary the normal rounds, unlimited fixed at the shipped path (keep bonus, gain 2)
PASS2 = {
    "normal_gain0": dict(normal_gain=0.0, normal_trades=4, unlimited_mode="ship", unlimited_gain=2.0),
    "normal_gain2": dict(normal_gain=2.0, normal_trades=4, unlimited_mode="ship", unlimited_gain=2.0),
    "normal_gain4": dict(normal_gain=4.0, normal_trades=4, unlimited_mode="ship", unlimited_gain=2.0),
}


def summarise(res, ref_name):
    ref = res[ref_name]["per_round"]
    out = {}
    for name, r in res.items():
        d = np.array([r["per_round"][k] - ref[k] for k in ref])
        out[name] = {"total": r["total"], "unlimited_trades": r["unlimited_trades"],
                     "vs_ref": round(float(d.sum()), 1),
                     "vs_ref_se": round(float(d.std(ddof=1) * np.sqrt(len(d))), 1) if d.any() else 0.0}
    return out


out = {"ref": {"pass1": "kloop_gain2", "pass2": "normal_gain2"}}
for season in (2025, 2024):
    h = _lib.build_horizon(season, P)
    r1 = {name: play(h, **pol) for name, pol in PASS1.items()}
    r2 = {name: play(h, **pol) for name, pol in PASS2.items()}
    rng = r1["kloop_gain2"]["per_round"]
    out[season] = {"rounds": f"{min(rng)}-{max(rng)}",
                   "pass1_unlimited": summarise(r1, "kloop_gain2"),
                   "pass2_normal": summarise(r2, "normal_gain2")}
    print(season, json.dumps(out[season], indent=1), flush=True)
(HERE / "result_unlimited_r21.json").write_text(json.dumps(out, indent=1))
print("done")
