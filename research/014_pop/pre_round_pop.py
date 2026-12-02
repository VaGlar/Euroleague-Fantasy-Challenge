"""014: the POP each round as it stood before its first tip-off (git history of data/public/prices.csv).

prices.csv keeps one row per player per matchday, overwritten on every run until the game moves to the next
matchday, which happens after the round is played. So the stored POP of matchday m can include managers'
moves after round m's games: a leak. Here POP[m] is read from the last commit before round m's first game.

python research/014_pop/pre_round_pop.py -> pop_pre_round.csv (matchday, person_id, pop_pre)
"""
import io
import subprocess
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from elf import history  # noqa: E402
from elf.config import CURRENT_SEASON  # noqa: E402


def git(*a):
    return subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True, check=True).stdout


def main():
    g = history.load("games", CURRENT_SEASON)
    g["utc"] = pd.to_datetime(g["utc"], utc=True)
    first = g.groupby("round")["utc"].min()
    out = []
    for m, t0 in first.items():
        sha = git("rev-list", "-1", f"--before={t0.isoformat()}", "origin/main", "--", "data/public/prices.csv").strip()
        if not sha:
            continue
        try:
            p = pd.read_csv(io.StringIO(git("show", f"{sha}:data/public/prices.csv")), dtype={"person_id": str})
        except subprocess.CalledProcessError:
            continue
        if "popularity" not in p or p["matchday"].max() < m:
            print(f"round {m}: the snapshot before tip-off has matchday {p['matchday'].max()} only")
            continue
        s = p[p["matchday"] == m][["person_id", "popularity"]].rename(columns={"popularity": "pop_pre"})
        out.append(s.assign(matchday=int(m), commit_time=git("show", "-s", "--format=%cI", sha).strip()))
        print(f"round {m}: first tip-off {t0:%d/%m %H:%M}, snapshot {out[-1]['commit_time'].iloc[0]}")
    pd.concat(out).to_csv(HERE / "pop_pre_round.csv", index=False)


if __name__ == "__main__":
    main()
