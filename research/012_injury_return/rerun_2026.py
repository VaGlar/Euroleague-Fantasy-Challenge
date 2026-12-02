"""R&D 012(c), mid-season recheck: the return correction on this season (2026, rounds played so far).

Same method as run.py (availability oracle for both, miss3 from the team's last 3 games). Judged:
the live factor (x0.8 at miss3 = 3 only) and the factors fitted on 2024 / 2025, against no correction.

python research/012_injury_return/rerun_2026.py -> result_2026.json
"""
import json

import run as R
from run import HERE, _lib, P, miss3, predict, diag, fit, metrics


def main():
    df = _lib.build(2026, P)
    df["miss3"] = miss3(2026, df)
    base = predict(df)
    live = {0: 1.0, 1: 1.0, 2: 1.0, 3: 0.8}
    out = {"rounds": sorted(int(r) for r in df["round"].unique()), "diag": diag(df, base),
           "fitted_2026": fit(df, base),
           "judged": {"baseline": metrics(df, base), "live_x0.8": metrics(df, predict(df, live))}}
    (HERE / "result_2026.json").write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
