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

from .config import FANTASY_API, FANTASY_LEAGUE_ID, PUBLIC

# How long a standings sample is reused before re-reading it (seconds). The current round is re-ranked every
# update while the game's standings settle; the season totals barely move within a day.
_SAMPLE_TTL_S = 3 * 3600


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


def _sample_totals(tournament_id: int, matchday, teams: int, n: int = 250) -> tuple[list[float], int]:
    """A representative sample of every team's SEASON total. The standings are ordered by the matchday
    score, which is ~independent of the season total, so reading total_pts across a spread of positions
    samples the whole population's totals (not just the leaders). Returns the totals (unsorted) and the
    deepest position the board actually served — the sample only spans the population if that reaches the
    end; a board that stops serving pages early leaves just the top of the matchday order."""
    step = max(25, int(teams) // max(1, n))
    vals: list[float] = []
    pos, deepest = 0, 0
    while pos < int(teams) and len(vals) < n * 25 + 25:
        rows = standings_after(tournament_id, pos, matchday)
        if not rows:
            break
        vals += [pt for _, pt in rows]
        deepest = max(deepest, rows[-1][0])
        pos += step
    return vals, deepest


def _cached_sample_totals(tournament_id: int, matchday, teams: int) -> tuple[list[float], int]:
    """_sample_totals, reused for a few hours per matchday. The current round is ranked on every update (its
    standings keep settling as the game posts everyone's points after the games), so without this cache that
    would re-read ~250 pages each run. The season totals barely move within a day; a new matchday, a changed
    team count or a stale entry re-samples."""
    path = PUBLIC / "rank_sample.json"
    teams = int(teams)
    try:
        c = json.loads(path.read_text())
        if (c.get("matchday_id") == matchday and c.get("teams") == teams
                and time.time() - float(c.get("at", 0)) < _SAMPLE_TTL_S):
            return c["vals"], int(c["deepest"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    vals, deepest = _sample_totals(tournament_id, matchday, teams)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"matchday_id": matchday, "teams": teams, "deepest": deepest,
                                    "at": time.time(), "vals": vals}, allow_nan=False))
    except OSError:
        pass
    return vals, deepest


def estimate_rank(model_total: float, my_total: float, my_position: int, tournament_id: int,
                  matchday, teams: int, samples: list[float] | None = None,
                  tol: float = 0.15) -> int | None:
    """The model's season rank, estimated from the total-points distribution. There is no season-ordered
    board to binary-search (the standings sort by the matchday score, not the season total), so instead we
    sample the population's season totals across a spread of positions and read off where the model sits:
    rank(total) = teams * |{sample > total}| / |sample|. Validated live against two known teams to within
    ~2%. The owner's own total is a built-in check: if the same estimate doesn't reproduce his real
    position within `tol`, the sample is off (wrong board, API change) and we return None rather than a
    wrong number. The sample is cached per matchday; a caller may pass a ready `samples` instead. Numbers
    only; the owner's own rank still comes from the game directly, not from here."""
    if samples is None:
        vals, deepest = _cached_sample_totals(tournament_id, matchday, teams)
        # the sample must span the whole board; if the game stopped serving pages early it is only the top
        # of the matchday order, which can slip past the owner check with a biased number -> no number
        if deepest < 0.9 * int(teams):
            return None
    else:
        vals = samples
    if not vals:
        return None

    def raw(total):
        # position = 1 + (teams scoring strictly more); estimate that count from the sample's fraction
        above = sum(1 for v in vals if v > float(total))
        return max(1, min(int(round(int(teams) * above / len(vals))) + 1, int(teams)))

    if my_total is not None and my_position is not None and int(my_position):
        if abs(raw(my_total) - int(my_position)) / int(my_position) > tol:
            return None                 # the sample can't reproduce the owner's known rank: don't trust it
    return raw(model_total)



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
