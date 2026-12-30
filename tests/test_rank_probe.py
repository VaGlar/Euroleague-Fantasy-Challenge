"""fantasy.probe_standings: the report §7 «way 1» diagnostic. It measures where the position board stops
and tries cursors keyed by points; it must report numbers only and tell a working points cursor from a
rejected one. The real API needs a token, so the board is faked here."""
import base64
import json

from elf import fantasy

TEAMS = 519467
CUTOFF = 19875          # the position board serves nothing past here


def _board(monkeypatch, points_cursor_works: bool):
    """A standings board whose position cursor dies at CUTOFF; its points cursor (key tms.total_pts) either
    seeks deep (past the cutoff) or is rejected like every other non-position key."""
    def get(path, params=None, **k):
        cur = params.get("cursor") if params else None
        obj = json.loads(base64.b64decode(cur)) if cur else {"tms.position": 0}
        if "tms.total_pts" in obj:
            if not points_cursor_works:
                raise ValueError("unknown cursor key")
            start = 40000       # a page deep past the position cutoff
            return [{"position": start + i, "total_pts": obj["tms.total_pts"] - i, "name": "SECRET_MANAGER"}
                    for i in range(25)]
        if any(key.startswith("tms.") and key != "tms.position" for key in obj):
            raise ValueError("unknown cursor key")
        pos = int(obj.get("tms.position", 0))
        if pos >= CUTOFF:
            return []
        return [{"position": i + 1, "total_pts": 300.0 - i * 0.01, "name": "SECRET_MANAGER"}
                for i in range(pos, min(pos + 25, CUTOFF))]
    monkeypatch.setattr(fantasy, "get", get)


def test_the_probe_finds_the_position_cutoff_and_flags_a_working_points_cursor(monkeypatch):
    _board(monkeypatch, points_cursor_works=True)
    d = fantasy.probe_standings(7, 55, TEAMS, model_total=120.0)
    assert abs(d["position_cutoff"] - CUTOFF) <= 50      # found the cliff
    assert d["cutoff_is_the_end"] is False               # far short of the real team count
    assert d["way1_works"] is True
    hit = [p for p in d["points_cursor"] if p.get("past_cutoff")]
    assert hit and all(p["key"] == "tms.total_pts" for p in hit)
    assert all(p["last_pos"] > d["position_cutoff"] for p in hit)


def test_the_probe_reports_direct_position_ranks_and_whether_the_board_matches_the_game(monkeypatch):
    # a deep board (reaches well past CUTOFF via position) so direct rank_of places both totals
    def get(path, params=None, **k):
        cur = params.get("cursor") if params else None
        obj = json.loads(base64.b64decode(cur)) if cur else {"tms.position": 0}
        if any(key.startswith("tms.") and key != "tms.position" for key in obj):
            raise ValueError("unknown cursor key")
        pos = int(obj.get("tms.position", 0))
        total_teams = 60000
        if pos >= total_teams:
            return []
        # points fall 0.01 per position from 300 at position 1
        return [{"position": i + 1, "total_pts": 300.0 - i * 0.01, "name": "SECRET_MANAGER"}
                for i in range(pos, min(pos + 25, total_teams))]
    monkeypatch.setattr(fantasy, "get", get)
    d = fantasy.probe_standings(7, 55, 60000, model_total=100.0, my_total=150.0, my_position=15000)
    # my_total 150 -> 300-0.01*(p-1)=150 -> p≈15001; model_total 100 -> p≈20001: distinct, not collapsed
    assert isinstance(d["direct_owner_rank"], int) and isinstance(d["direct_model_rank"], int)
    assert d["direct_model_rank"] > d["direct_owner_rank"]        # lower total -> worse (deeper) rank
    assert d["owner_board_matches_game"] is True                 # rank_of(my_total) ≈ my_position


def test_the_probe_flags_when_no_points_cursor_reaches_past_the_cutoff(monkeypatch):
    _board(monkeypatch, points_cursor_works=False)
    d = fantasy.probe_standings(7, 55, TEAMS, model_total=120.0)
    assert d["way1_works"] is False
    assert all(not p.get("past_cutoff") for p in d["points_cursor"])
    assert any("error" in p for p in d["points_cursor"])   # rejected keys are recorded, not raised


def test_the_probe_keeps_no_names_only_numbers(monkeypatch):
    _board(monkeypatch, points_cursor_works=True)
    d = fantasy.probe_standings(7, 55, TEAMS, model_total=120.0)
    assert "SECRET_MANAGER" not in json.dumps(d)       # no manager names leak into the diagnostic
    json.dumps(d, allow_nan=False)                         # serialisable as the private file is written


def test_probe_rank_writes_once_per_round(monkeypatch, tmp_path):
    """autopilot._probe_rank writes the private rank_diag.json, and a frozen round's suspect rank never
    changes, so it must not re-run its ~25 requests on every update: once per round, then again for a new
    round."""
    from elf import autopilot
    monkeypatch.setattr(autopilot, "PUBLIC", tmp_path)
    calls = []
    monkeypatch.setattr(fantasy, "probe_standings",
                        lambda *a, **k: calls.append(1) or {"way1_works": False, "points_cursor": [],
                                                            "board_live": {"owner_rank_of": 29493}})
    overall = {"id": 7, "matchday_id": 55, "teams": TEAMS, "round": 19, "my_position": 32042}
    autopilot._probe_rank(overall, 2676.7)
    autopilot._probe_rank(overall, 2676.7)                 # same round: skipped
    assert len(calls) == 1
    assert json.loads((tmp_path / "rank_diag.json").read_text())["round"] == 19
    autopilot._probe_rank({**overall, "round": 20}, 2847.0)  # new round: runs again
    assert len(calls) == 2
