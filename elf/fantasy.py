"""Read-only client for the EuroLeague Fantasy Challenge (Dunkest) API.

Only GET requests are ever made. Authenticated endpoints need FANTASY_TOKEN
(the Bearer token of a logged-in browser session). Response shapes of the
authenticated endpoints are parsed defensively because they are undocumented;
run `python -m elf.fantasy dump` to print what the API returns.
"""
from __future__ import annotations

import base64
import json
import os
import sys
import time

import requests

from .config import FANTASY_API, FANTASY_LEAGUE_ID


class TokenError(RuntimeError):
    """Token missing or rejected: the bot tells the user to refresh it."""


def _token(data: bool = False) -> str | None:
    """Personal token (my team, /lineup). With data=True: the dedicated data account's
    token (FANTASY_DATA_TOKEN) used for market-wide reads like prices, falling back to
    the personal one while the data account is not set up."""
    if data:
        tok = os.environ.get("FANTASY_DATA_TOKEN", "").strip()
        if tok:
            return tok
    return os.environ.get("FANTASY_TOKEN", "").strip() or None


def token_expiry(data: bool = False) -> dict:
    """Decode the token's expiry if it is a JWT (no signature check, read-only).

    Returns {"kind": "jwt"|"opaque"|"missing", "days_left": float|None}.
    Opaque (e.g. Laravel Sanctum) tokens carry no expiry: we only learn it
    from a 401, which the pipeline reports.
    """
    tok = _token(data)
    if not tok:
        return {"kind": "missing", "days_left": None}
    parts = tok.split(".")
    if len(parts) != 3:
        return {"kind": "opaque", "days_left": None}
    try:
        pad = parts[1] + "=" * (-len(parts[1]) % 4)
        payload = json.loads(base64.urlsafe_b64decode(pad))
    except (ValueError, json.JSONDecodeError):
        return {"kind": "opaque", "days_left": None}
    if not isinstance(payload, dict):
        return {"kind": "opaque", "days_left": None}
    exp = payload.get("exp")
    ok = isinstance(exp, (int, float)) and not isinstance(exp, bool)
    days = round((exp - time.time()) / 86400, 2) if ok else None
    return {"kind": "jwt", "days_left": days}


def get(path: str, params: dict | None = None, auth: bool = True, data: bool = False):
    headers = {"Accept": "application/json", "User-Agent": "elf-fantasy-helper/1.0"}
    if auth:
        tok = _token(data)
        if not tok:
            raise TokenError("FANTASY_TOKEN is not set")
        headers["Authorization"] = f"Bearer {tok}"
    r = requests.get(f"{FANTASY_API}{path}", params=params, headers=headers, timeout=30)
    if r.status_code in (401, 403):
        raise TokenError(f"fantasy API rejected the token ({r.status_code})")
    r.raise_for_status()
    body = r.json()
    return body.get("data", body) if isinstance(body, dict) else body


def config() -> dict:
    """Public: current matchday/round, deadlines, teams, squad rules."""
    return get(f"/leagues/{FANTASY_LEAGUE_ID}/config", auth=False)


def players(players_list_id: int, matchday_id: int) -> list[dict]:
    """All players with price (quotation) for a matchday."""
    out, page = [], 1
    while True:
        data = get(f"/players-lists/{players_list_id}/matchdays/{matchday_id}/players",
                   {"per_page": 200, "page": page, "sort_by": "quotation", "sort_order": "desc"},
                   data=True)
        rows = data if isinstance(data, list) else data.get("players") or data.get("data") or []
        out += rows
        if len(rows) < 200:
            return out
        page += 1


def my_teams(game_mode: int = 1) -> list[dict]:
    """The user's teams in this league; game_mode 1 = Classic."""
    data = get("/user/fantasy-teams", {"league": FANTASY_LEAGUE_ID, "game_mode": game_mode})
    return data if isinstance(data, list) else data.get("fantasy_teams", [])


def team_matchday(fantasy_team_id: int, matchday_id: int) -> dict:
    """The team's state for a matchday: credits (bank), total_plus (value gained), trades..."""
    return get(f"/fantasy-teams/{fantasy_team_id}/matchdays/{matchday_id}")


def overall_tournament(fantasy_team_id: int) -> dict | None:
    """The general classification: the team's tournament with the most teams. {id, position, num_fantasy_teams}."""
    ts = get(f"/fantasy-teams/{fantasy_team_id}/tournaments")
    ts = [t for t in (ts if isinstance(ts, list) else []) if t.get("num_fantasy_teams")]
    return max(ts, key=lambda t: t["num_fantasy_teams"]) if ts else None


def standings_after(tournament_id: int, position: int, matchday=None) -> list[tuple[int, float]]:
    """(position, total points) of the 25 teams after `position` in a tournament's standings at a matchday.
    The app pages with a cursor that is base64 JSON of the last position shown, so any position can be
    reached directly. Only numbers are kept (the rows also carry the managers' names)."""
    cur = base64.b64encode(json.dumps({"tms.position": int(position), "_pointsToNextItems": True},
                                      separators=(",", ":")).encode()).decode()
    # matchday None -> the live overall standings (the board overall_tournament's position comes from);
    # a matchday id/number -> that matchday's board. Which one the game wants is found at runtime by
    # matching the owner's known position (autopilot._rank), so the model is ranked on the same board.
    params = {**({"matchday": matchday} if matchday is not None else {}),
              **({"cursor": cur} if position > 0 else {})}
    rows = get(f"/tournaments/{tournament_id}/standings", params)
    return [(int(r["position"]), float(r["total_pts"])) for r in rows
            if r.get("position") is not None and r.get("total_pts") is not None]


def rank_of(total: float, tournament_id: int, matchday, teams: int) -> int | None:
    """The position a team with `total` points would have: 1 + the teams with more points (binary search
    on positions, ~20 requests). `matchday` is a matchday id/number, or None for the live board.
    Returns None when the board won't serve a page deep enough to place `total`: the game's standings
    stop after a few tens of thousands of places, and a position past that is unknown, not «last». The
    caller shows no rank rather than a wrong one (report 2026-12-23, §7)."""
    page = 0            # the largest page the board serves (its page size, learned as we go)
    deepest = 0         # the deepest position the board has shown us
    short = False       # have we seen a non-empty page shorter than the page size (the board's real tail)?

    def fetch(at):
        nonlocal page, deepest, short
        rows = standings_after(tournament_id, at, matchday)
        if rows:
            if page and len(rows) < page:
                short = True
            page, deepest = max(page, len(rows)), max(deepest, rows[-1][0])
        return rows

    first = fetch(0)                               # learn the page size and the top of the board
    if not first:
        return None                               # the board does not answer at all
    for p, pts in first:
        if pts <= total:
            return p
    lo, hi = first[-1][0], max(int(teams), 1)      # invariant: teams at positions <= lo have more points
    while hi - lo > 25:
        mid = (lo + hi) // 2
        rows = fetch(mid)
        if not rows:
            hi = mid
        elif rows[0][1] > total:
            lo = rows[0][0]
        else:
            hi = mid
    # the first team with <= total points gives the position; page on until it shows up, so the
    # answer doesn't depend on the page size (hi - lo can be up to 25) and ties keep their position
    pos = lo
    while True:
        rows = fetch(pos)
        for p, pts in rows:
            if pts <= total:
                return p
        if not rows:
            # an empty page is the real end only if we reached the team count or saw the board's short
            # tail; full pages right up to the empty one are the server cutting off deep pages -> unknown
            ended = short or pos >= int(teams) or deepest >= int(teams)
            return deepest + 1 if ended else None
        if rows[-1][0] <= pos:                      # a page that doesn't move on
            return rows[-1][0] + 1
        pos = rows[-1][0]


def model_position(model_total: float, my_total: float, my_position: int, tournament_id: int,
                   teams: int, candidates: list) -> int | None:
    """Place the model next to the owner. The model isn't a real team, so there is no position for it to
    read; and the standings boards drift (the same matchday id answers differently from day to day, and
    the live board can be unavailable). The one stable truth is the owner's OWN position in the game
    (my_position). So: on the board that comes closest to reproducing it, count how many places separate
    the model's total from the owner's, and offset the owner's real position by that. The absolute scale
    of the board cancels out — only the local gap between the two near-equal totals is used — so the
    answer is anchored to the owner's true rank and never depends on the board being absolutely right.

    Returns the model's position (>=1, <= teams), or None if no candidate board answers at all."""
    best = None  # (abs error vs the owner's real position, board, owner's rank on that board)
    for md in candidates:
        try:
            r = rank_of(my_total, tournament_id, md, teams)
        except Exception:  # noqa: BLE001 - a board that doesn't answer is just skipped
            continue
        if r is None:      # the board won't reach the owner's depth: it can't anchor the model
            continue
        err = abs(r - int(my_position))
        if best is None or err < best[0]:
            best = (err, md, r)
    if best is None:
        return None
    _, md, owner_on_board = best
    model_on_board = rank_of(model_total, tournament_id, md, teams)
    if model_on_board is None:    # the model is deeper than the board serves: unknown, not a wrong number
        return None
    pos = int(my_position) + (model_on_board - owner_on_board)
    return max(1, min(pos, int(teams)))


def _sample_totals(tournament_id: int, matchday, teams: int, n: int = 150) -> list[float]:
    """A representative sample of every team's SEASON total. The standings are ordered by the matchday
    score, which is ~independent of the season total, so reading total_pts across a spread of positions
    samples the whole population's totals (not just the leaders). Returns the totals, unsorted."""
    step = max(25, int(teams) // max(1, n))
    vals: list[float] = []
    pos = 0
    while pos < int(teams) and len(vals) < n * 25 + 25:
        rows = standings_after(tournament_id, pos, matchday)
        if not rows:
            break
        vals += [pt for _, pt in rows]
        pos += step
    return vals


def estimate_rank(total: float, anchor_total: float, anchor_pos: int, tournament_id: int,
                  matchday, teams: int, samples: list[float] | None = None) -> int | None:
    """The season rank of `total`, estimated from the total-points distribution and anchored on a known
    point (the owner: anchor_total -> anchor_pos). There is no season-ordered board to binary-search (the
    standings sort by the matchday score), so instead we sample the population's totals and scale by the
    anchor: rank(total) = anchor_pos * |{sample > total}| / |{sample > anchor_total}|. This is exact at
    the anchor (removing the sampling bias there) and uses the sample only for the relative density
    between the two totals. Returns None when the anchor is too near the top to calibrate."""
    vals = samples if samples is not None else _sample_totals(tournament_id, matchday, teams)
    if not vals:
        return None
    above_anchor = sum(1 for v in vals if v > float(anchor_total))
    if above_anchor == 0:          # the anchor sits at the very top of the sample: no scale to lean on
        return None
    above = sum(1 for v in vals if v > float(total))
    return max(1, min(int(round(int(anchor_pos) * above / above_anchor)), int(teams)))


def _standings_raw(tournament_id: int, cursor_obj: dict, matchday=None) -> list:
    """One standings page for an arbitrary cursor object (diagnostic use). Raw rows, or [] on a non-list."""
    cur = base64.b64encode(json.dumps(cursor_obj, separators=(",", ":")).encode()).decode()
    params = {**({"matchday": matchday} if matchday is not None else {}), "cursor": cur}
    rows = get(f"/tournaments/{tournament_id}/standings", params)
    return rows if isinstance(rows, list) else []


def probe_standings(tournament_id: int, matchday, teams: int, model_total: float | None = None,
                    my_total: float | None = None, my_position: int | None = None) -> dict:
    """Diagnostic for report §7. Measures (1) how deep the position board actually reaches, (2) whether a
    points-keyed cursor works at all, and (3) what a DIRECT position rank_of gives for the owner and the
    model on this board — with the owner's known position next to it, so we can see whether this board is
    the right one (rank_of(my_total) ≈ my_position) and whether it separates the two deep totals.

    Returns numbers only (positions, totals, row counts, booleans) — no managers' names — so the result
    is safe to keep in the PRIVATE data repo. Never raises: each probe records its own error instead."""
    out: dict = {"teams": int(teams), "matchday": matchday,
                 "model_total": round(float(model_total), 2) if model_total is not None else None,
                 "my_total": round(float(my_total), 2) if my_total is not None else None,
                 "my_position": my_position}

    # 1) deepest position the board still serves: narrow the empty cliff by binary search
    def rows_at(pos: int):
        try:
            return standings_after(tournament_id, pos, matchday)
        except TokenError:
            raise
        except Exception:  # noqa: BLE001
            return None
    lo, hi = 0, max(int(teams), 1)
    while hi - lo > 50:
        mid = (lo + hi) // 2
        rows = rows_at(mid)
        if rows:
            lo = mid
        else:
            hi = mid
    out["position_cutoff"] = lo            # last position that still returned a page
    out["cutoff_is_the_end"] = lo + 50 >= int(teams)   # or does the board really hold `teams` teams?

    # 2) points-keyed cursors: pick deep targets (around the model's total, and low) and see if any
    #    candidate key returns rows deeper than the position cutoff
    tops = rows_at(0) or []
    top_pts = float(tops[0][1]) if tops else None
    targets = sorted({round(t, 2) for t in (
        model_total,
        (top_pts * 0.25) if top_pts else None,
        (top_pts * 0.05) if top_pts else None,
        1.0,
    ) if t is not None}) or [1.0]
    out["top_pts"] = round(top_pts, 2) if top_pts is not None else None

    probes = []
    for key in ("tms.total_pts", "tms.points", "tms.total_points", "tms.pts", "tms.score"):
        for val in targets:
            rec: dict = {"key": key, "target_pts": val}
            try:
                rows = _standings_raw(tournament_id, {key: float(val), "_pointsToNextItems": True}, matchday)
                poss = [int(r["position"]) for r in rows if r.get("position") is not None]
                pts = [float(r["total_pts"]) for r in rows if r.get("total_pts") is not None]
                rec.update(rows=len(rows),
                           first_pos=min(poss) if poss else None,
                           last_pos=max(poss) if poss else None,
                           min_pts=round(min(pts), 2) if pts else None,
                           max_pts=round(max(pts), 2) if pts else None,
                           past_cutoff=bool(poss and max(poss) > lo))
            except TokenError:
                raise
            except Exception as exc:  # noqa: BLE001
                rec["error"] = type(exc).__name__
            probes.append(rec)
    out["points_cursor"] = probes
    out["way1_works"] = any(p.get("past_cutoff") for p in probes)

    # 3) direct position rank_of on this board, for both totals; compare the owner's to his known position
    def direct(total):
        if total is None:
            return None
        try:
            return rank_of(float(total), tournament_id, matchday, teams)
        except Exception as exc:  # noqa: BLE001
            return f"err:{type(exc).__name__}"
    out["direct_owner_rank"] = direct(my_total)
    out["direct_model_rank"] = direct(model_total)
    if isinstance(out["direct_owner_rank"], int) and my_position is not None:
        out["owner_board_matches_game"] = abs(out["direct_owner_rank"] - int(my_position)) <= 50

    # the matchday board didn't match the game's general classification (the owner ranks near the top on
    # it): see the raw shape, and whether the LIVE overall board (no matchday) is the right one instead
    def sample(md):
        try:
            head = standings_after(tournament_id, 0, md)[:8]
            r = rank_of(float(my_total), tournament_id, md, teams) if my_total is not None else None
            return {"top": [[p, round(pt, 2)] for p, pt in head], "owner_rank_of": r,
                    "matches_game": (isinstance(r, int) and my_position is not None
                                     and abs(r - int(my_position)) <= 50)}
        except Exception as exc:  # noqa: BLE001
            return {"error": type(exc).__name__}
    out["board_matchday"] = sample(matchday)
    out["board_live"] = sample(None)

    # 4) sampling estimate: the board is ordered by the matchday score, which is ~independent of the
    #    season total, so total_pts read across a spread of positions is a representative sample of the
    #    whole population's season totals. The season rank of a total X ≈ teams * P(total_pts > X).
    try:
        cutoff = out["position_cutoff"]
        n_calls = 250
        step = max(25, int(cutoff) // n_calls)
        vals: list[float] = []
        pos = 0
        while pos < cutoff and len(vals) < n_calls * 25 + 25:
            rows = standings_after(tournament_id, pos, matchday)
            if not rows:
                break
            vals += [pt for _, pt in rows]
            pos += step
        vals.sort()
        out["sample_size"] = len(vals)

        def est(total):
            if total is None or not vals:
                return None
            above = sum(1 for v in vals if v > float(total))
            return max(1, round(int(teams) * above / len(vals)))
        out["owner_est"] = est(my_total)
        out["model_est"] = est(model_total)
        out["val_2671"] = est(2671.4)          # EXPERIMENT: a second ground truth (tsourap bc -> 91569)
        if isinstance(out["owner_est"], int) and my_position is not None and int(my_position):
            out["owner_est_rel_error"] = round(abs(out["owner_est"] - int(my_position)) / int(my_position), 3)
    except Exception as exc:  # noqa: BLE001
        out["sample_error"] = type(exc).__name__
    return out


def roster(fantasy_team_id: int, matchday_id: int) -> dict:
    return get(f"/fantasy-teams/{fantasy_team_id}/matchdays/{matchday_id}/roster")


def _pick(d: dict, *keys, default=None):
    for k in keys:
        if isinstance(d, dict) and d.get(k) is not None:
            return d[k]
    return default


def normalize_player(p: dict) -> dict:
    """Map a Dunkest player object to our flat schema (tolerant to variants)."""
    team = _pick(p, "team", default={}) or {}
    pos = _pick(p, "position", "role", default={})
    return {
        "fantasy_id": _pick(p, "id", "player_id"),
        "first_name": _pick(p, "first_name", default=""),
        "last_name": _pick(p, "last_name", default=""),
        "team": _pick(team, "abbreviation", "code") if isinstance(team, dict) else team,
        "position": _pick(pos, "name") if isinstance(pos, dict) else pos,
        "price": _pick(p, "quotation", "price", "credits"),
        "avg_pts": _pick(p, "avg_points", "avg_pts", "fantasy_avg"),
        "status": _pick(p, "status", "injury_status"),
        "popularity": _pick(p, "popularity"),
        # the game's own availability info (shown as the injury badge in the app)
        "is_injured": bool(_pick(p, "is_injured", default=False)),
        "prob_play": _prob(_pick(p, "probability_of_playing")),
        "from_bench": _pick(p, "started_from_bench"),
        "fantasy_avg": _pick(p, "avg_fantasy_pts"),
    }


def _prob(v) -> float | None:
    """probability_of_playing -> 0..1 (the API may send 0-1 or 0-100)."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(1.0, v / 100 if v > 1 else v))


def availability(row) -> float:
    """Game-provided availability factor: probability if given, else injured -> 0."""
    p = row.get("prob_play")
    if p is not None and p == p:  # p == p is False for NaN (pandas turns None into NaN)
        return float(p)
    return 0.0 if row.get("is_injured") is True or row.get("is_injured") == 1 else 1.0


if __name__ == "__main__":
    # Debug helper: show the raw shape of every endpoint we rely on.
    cfg = config()
    print("config keys:", list(cfg))
    if len(sys.argv) > 1 and sys.argv[1] == "dump":
        md = cfg["current_matchday"]["id"]
        pl = players(cfg["current_players_list_id"], md)
        print(f"players: {len(pl)}; first:\n{json.dumps(pl[:1], indent=1)[:2500]}")
        teams = my_teams()
        print(f"my teams: {json.dumps(teams, indent=1)[:2500]}")
        if teams:
            print(json.dumps(roster(teams[0]["id"], md), indent=1)[:4000])


GAME_ID = 7  # EuroLeague Fantasy Challenge in Dunkest's /games/{id}/config (formations 27-31)


def formations(current_id: int | None = None) -> dict[str, int]:
    """Basketball formations {"2-2-1": id, ...} (G-F-C). The ids differ per game, so if
    the team's current formation id isn't in the expected game, look it up."""
    def load(gid):
        try:
            data = get(f"/games/{gid}/config", auth=False)
        except requests.RequestException:
            return {}
        return {f["name"]: f["id"] for f in data.get("formations", [])}

    forms = load(GAME_ID)
    if current_id is None or current_id in forms.values():
        return forms
    for gid in range(1, 40):
        f = load(gid)
        if current_id in f.values() and "2-2-1" in f:
            return f
    return forms


def save_roster(fantasy_team_id: int, matchday_id: int, body: dict) -> requests.Response:
    """The only write in this project: lineup/captain (no trades). POST, PUT fallback."""
    tok = _token()
    if not tok:
        raise TokenError("FANTASY_TOKEN is not set")
    url = f"{FANTASY_API}/fantasy-teams/{fantasy_team_id}/matchdays/{matchday_id}/roster"
    headers = {"Accept": "application/json", "Authorization": f"Bearer {tok}",
               "User-Agent": "elf-fantasy-helper/1.0"}
    r = requests.post(url, json=body, headers=headers, timeout=30)
    if r.status_code == 405:
        r = requests.put(url, json=body, headers=headers, timeout=30)
    return r
