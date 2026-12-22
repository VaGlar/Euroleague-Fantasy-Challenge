"""Small pure functions across the pipeline."""
import base64
import json
import time

import numpy as np
import pandas as pd
import pytest

from elf import fantasy, model, news, prices, run


# ------------------------------------------------------------------ model

def test_win_prob_and_bonus():
    assert model.win_prob(0) == pytest.approx(0.5)
    assert model.win_prob(10) > model.win_prob(0) > model.win_prob(-10)
    x = model.fantasy_points(pd.Series([10.0, 10.0]), pd.Series([30.0, -30.0]))
    assert 10.9 < x[0] <= 11.0 and 10.0 <= x[1] < 10.1     # +10% only for a win


def test_coach_points_monotone_and_bounded():
    vals = [model.coach_points(m) for m in range(-40, 41, 5)]
    assert all(b >= a for a, b in zip(vals, vals[1:]))
    assert -20 <= min(vals) and max(vals) <= 25


# --------------------------------------------------------------- horizon

@pytest.mark.parametrize("rnd,expected", [
    (1, [1.0, 0.6, 0.35]), (4, [1.0, 0.6, 0.35]), (5, [1.0, 0.6, 0.0]),
    (6, [1.0, 0.0, 0.0]), (7, [1.0, 0.6, 0.35]), (12, [1.0, 0.6, 0.0]),
    (13, [1.0, 0.0, 0.0]), (34, [1.0, 0.0, 0.0])])
def test_horizon_weights(rnd, expected):
    assert run.horizon_weights(rnd) == expected


# ---------------------------------------------------------------- fantasy

def test_normalize_player():
    p = fantasy.normalize_player({"id": 7, "first_name": "A", "last_name": "B",
                                  "team": {"abbreviation": "PAN"}, "position": {"name": "Guard"},
                                  "quotation": 12.5, "is_injured": True,
                                  "probability_of_playing": 50})
    assert (p["fantasy_id"], p["team"], p["position"], p["price"]) == (7, "PAN", "Guard", 12.5)
    assert p["is_injured"] is True and p["prob_play"] == 0.5


@pytest.mark.parametrize("v,out", [(100, 1.0), (50, 0.5), (0.8, 0.8), (None, None),
                                   ("x", None), (250, 1.0)])
def test_prob(v, out):
    assert fantasy._prob(v) == out


def test_availability_handles_nan_from_pandas():
    assert fantasy.availability({"prob_play": np.nan, "is_injured": True}) == 0.0
    assert fantasy.availability({"prob_play": np.nan, "is_injured": False}) == 1.0
    assert fantasy.availability({"prob_play": 0.4, "is_injured": True}) == 0.4


def test_token_expiry(monkeypatch):
    monkeypatch.delenv("FANTASY_TOKEN", raising=False)
    assert fantasy.token_expiry()["kind"] == "missing"
    monkeypatch.setenv("FANTASY_TOKEN", "opaque-token")
    assert fantasy.token_expiry() == {"kind": "opaque", "days_left": None}
    body = base64.urlsafe_b64encode(json.dumps({"exp": time.time() + 2 * 86400}).encode())
    monkeypatch.setenv("FANTASY_TOKEN", f"h.{body.decode().rstrip('=')}.s")
    t = fantasy.token_expiry()
    assert t["kind"] == "jwt" and 1.9 < t["days_left"] <= 2.0


def test_formations_found_in_another_game(monkeypatch):
    games = {7: [{"name": "2-2-1", "id": 1}], 3: [{"name": "2-2-1", "id": 27},
                                                  {"name": "3-1-1", "id": 31}]}
    monkeypatch.setattr(fantasy, "get", lambda path, auth=True: {
        "formations": games.get(int(path.split("/")[2]), [])})
    assert fantasy.formations(27) == {"2-2-1": 27, "3-1-1": 31}
    assert fantasy.formations(None) == {"2-2-1": 1}


def test_fantasy_get_without_token_raises(monkeypatch):
    monkeypatch.delenv("FANTASY_TOKEN", raising=False)
    with pytest.raises(fantasy.TokenError):
        fantasy.get("/user/fantasy-teams")


# ------------------------------------------------------------------- news

def test_normalize_llm_output():
    d = news._normalize({"summary_el": ["- α", "β", ""], "availability": [
        {"player": "X", "status": "out"}, {"status": "out"}, "junk"], "expert": None})
    assert d["summary_el"] == "• α\n• β"
    assert d["availability"] == [{"player": "X", "status": "out"}]
    assert d["expert"] == []
    assert news._normalize(None) == {"summary_el": "", "availability": [], "expert": []}


def test_flash_models_skip_previews_and_interleave_lite(monkeypatch):
    names = ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-3-flash-preview",
             "gemini-2.0-flash", "gemini-2.0-flash-lite", "gemini-omni-flash", "gemini-2.5-pro"]

    class R:
        status_code = 200

        def json(self):
            return {"models": [{"name": f"models/{n}",
                                "supportedGenerationMethods": ["generateContent"]} for n in names]}
    monkeypatch.setattr(news.requests, "get", lambda *a, **k: R())
    assert news._flash_models("u", {}) == ["gemini-2.5-flash", "gemini-2.5-flash-lite",
                                           "gemini-2.0-flash", "gemini-2.0-flash-lite"]


# ------------------------------------------------------------------ prices

def test_price_rule_flags_by_pir(public):
    # the rule compares expected plain PIR (x_now with the win bonus removed) with the price:
    # rises at price + PRICE_HOLD, drops below price - PRICE_HOLD. No margin -> x_now is the PIR.
    t = pd.DataFrame({"price": [5.0, 5.0, 5.0, 16.0, 10.0],
                      "x_now": [14.0, 14.0, 14.0, 5.0, 10.5],
                      "position": ["Guard", "Guard", "Head Coach", "Guard", "Guard"],
                      "avail_game": [1.0, 0.0, 1.0, 1.0, 1.0], "no_data": False})
    out, info = prices.annotate(t)
    assert info["method"] == "rule"
    assert out.loc[0, "price_trend"] == "up"                       # 14 PIR, price 5 -> rises
    assert out.loc[0, "rise_at"] == 6.2 and out.loc[0, "fall_under"] == 3.8
    assert out.loc[0, "x_pir"] == 14.0
    assert out.loc[1, "price_trend"] != "up"                       # same but injured: no rise
    assert out.loc[2, "price_trend"] is None                       # coach: no price trend
    assert out.loc[3, "price_trend"] == "down"                     # 5 PIR, price 16 -> drops
    assert out.loc[4, "price_trend"] is None                       # 10.5 vs 10: inside the hold band


def test_price_model_needs_two_matchdays(public):
    pd.DataFrame({"fantasy_id": [1], "person_id": ["1"], "price": [5.0],
                  "matchday": [1]}).to_csv(public / "prices.csv", index=False)
    assert prices.fit_price_model() is None


# --------------------------------------------------------------------- run

def test_clean_and_write_never_emit_nan(public):
    obj = {"a": float("nan"), "b": [np.float64("inf"), np.int64(3), np.bool_(True)],
           "c": {"d": np.float32(1.5)}}
    run._write("x.json", obj)
    back = json.loads((public / "x.json").read_text(),
                      parse_constant=lambda c: pytest.fail(f"{c} in JSON"))
    assert back == {"a": None, "b": [None, 3, True], "c": {"d": 1.5}}


def test_key_strips_accents_and_case():
    assert run._key("Dončić, Luka") == run._key("DONCIC LUKA")


def test_parse_my_roster_and_actual_lineup():
    raw = {"formation_id": 27, "credits": 1.5, "players": [
        {"id": i, "court_position": i, "is_captain": i == 3, "last_name": f"P{i}",
         "position": {"name": "Head Coach" if i == 11 else "Guard"},
         "match_played": i == 1, "pts": 12 if i == 1 else 0, "round": {"number": 1 + (i > 5)}}
        for i in range(1, 12)]}
    ids, meta = run.parse_my_roster(raw)
    assert ids == list(range(1, 12)) and meta == {"bank": 1.5, "captain": 3}
    # after trades the payload also lists the players sold this round: only the squad counts
    sold = {**raw, "transfers": [{"player": {"id": 90 + i, "quotation": 5.0}, "is_captain": False} for i in range(3)]}
    assert run.parse_my_roster(sold)[0] == list(range(1, 12))
    lu = {r["fantasy_id"]: r for r in run.actual_lineup(raw)}
    assert [lu[i]["role"] for i in (1, 5, 6, 7, 11)] == ["5άδα", "5άδα", "6ος", "πάγκος", "coach"]
    assert lu[3]["captain"] and lu[1]["played"] and lu[6]["turn"] == 2


def test_expert_votes_and_capped_factor():
    dig = {"expert": [{"player": "Vezenkov (OLY)", "stance": "captain", "source": "A"},
                      {"player": "Vezenkov", "stance": "pick", "source": "B"},
                      {"player": "Vezenkov", "stance": "pick", "source": "C"},
                      {"player": "Nunn", "stance": "avoid", "source": "A"},
                      {"player": "X", "stance": "maybe", "source": "A"}]}
    v = run.expert_votes(dig)
    assert set(v) == {run._key("Vezenkov"), run._key("Nunn")}
    f_pick = run.expert_factor(v[run._key("Vezenkov")])
    f_avoid = run.expert_factor(v[run._key("Nunn")])
    lo, hi = run.EXPERT_CAP
    assert 1 < f_pick <= hi and lo <= f_avoid < 1
    assert run.expert_factor(None) == 1.0


def test_pair_trades_matches_positions():
    mk = lambda i, pos, price, x: {"id": i, "label": f"P{i}", "position": pos,  # noqa: E731
                                   "price": price, "x_h": x}
    tr = {"out": [mk(1, "Center", 5, 3), mk(2, "Guard", 6, 4)],
          "in": [mk(3, "Guard", 8, 10), mk(4, "Center", 4, 6)]}
    pairs = {(p["out"], p["in"]) for p in run._pair_trades(tr)}
    assert pairs == {("P2", "P3"), ("P1", "P4")}


def test_turns_split_by_athens_day():
    utc = pd.to_datetime(["2026-09-24 16:00", "2026-09-24 18:30", "2026-09-25 17:00"], utc=True)
    fx = pd.DataFrame({"round": 1, "utc": utc, "home": ["A", "C", "E"], "away": ["B", "D", "F"],
                       "played": [True, True, False]})
    t = run.turns(fx, 1)
    assert [x["turn"] for x in t] == [1, 2]
    assert t[0]["teams"] == ["A", "B", "C", "D"] and t[0]["done"] and not t[1]["done"]


def test_turn2_message_follows_the_game_rules():
    from conftest import squad_t1_t2
    sq = squad_t1_t2()
    pts = {1: 30, 2: 2, 5: 25, 6: 3, 7: 1, 9: 0}
    roles = {1: "5άδα", 2: "5άδα", 5: "5άδα", 6: "5άδα", 9: "5άδα", 4: "6ος",
             3: "πάγκος", 7: "πάγκος", 8: "πάγκος", 10: "πάγκος", 11: "coach"}
    players = [{"fantasy_id": p["id"], "position": p["position"], "name": f"P{p['id']}, X",
                "team": "T2" if p["turn"] == 2 else "T1", "x_now": p["x_now"]} for p in sq]
    actual = [{"fantasy_id": p["id"], "role": roles[p["id"]], "captain": p["id"] == 1,
               "played": p["id"] in pts, "pts": pts.get(p["id"]), "turn": p["turn"]} for p in sq]
    lines = run.turn_check({"turn": 2, "teams": ["T2"]}, pd.DataFrame(players),
                           {"players": players, "actual_lineup": actual})
    text = "\n".join(lines)
    swap = next(line for line in lines if "μπαίνει" in line)
    assert all(f"P{i} " in swap.split("βγαίνει")[0] for i in (3, 8, 10))   # T2 players in
    assert all(f"P{i} " in swap.split("βγαίνει")[1] for i in (2, 6, 9))    # T1 flops out
    assert "P7 " not in swap, "όποιος έπαιξε από τον πάγκο μένει εκεί"
    assert "👉" not in text, "ο αρχηγός έφερε 30: μένει"


def test_data_token_used_for_market_reads_only(monkeypatch):
    monkeypatch.setenv("FANTASY_TOKEN", "personal")
    monkeypatch.delenv("FANTASY_DATA_TOKEN", raising=False)
    assert fantasy._token() == "personal" and fantasy._token(data=True) == "personal"  # fallback
    monkeypatch.setenv("FANTASY_DATA_TOKEN", "data-account")
    assert fantasy._token() == "personal", "η ομάδα μου / το /lineup μένουν στον προσωπικό λογαριασμό"
    assert fantasy._token(data=True) == "data-account"
    seen = {}

    class R:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"data": []}
    monkeypatch.setattr(fantasy.requests, "get",
                        lambda url, params=None, headers=None, timeout=None: seen.update(h=headers) or R())
    fantasy.players(1, 2)
    assert seen["h"]["Authorization"] == "Bearer data-account"


def test_standings_wins_then_point_difference(monkeypatch):
    import pandas as pd
    from elf import run
    games = pd.DataFrame([
        {"phase": "RS", "played": True, "home": "A", "away": "B", "home_score": 90, "away_score": 70},
        {"phase": "RS", "played": True, "home": "C", "away": "D", "home_score": 80, "away_score": 78},
        {"phase": "RS", "played": True, "home": "B", "away": "C", "home_score": 85, "away_score": 60},
        {"phase": "RS", "played": False, "home": "A", "away": "C", "home_score": None, "away_score": None},
        {"phase": "PO", "played": True, "home": "D", "away": "A", "home_score": 99, "away_score": 50},
    ])
    monkeypatch.setattr(run.history, "load", lambda kind, season: games)
    table = run.standings(2026, ["A", "B", "C", "D", "E"])
    # A 1-0; B and C 1-1 split by difference (+5 vs -23); E 0-0 before D 0-1; play-offs and unplayed ignored
    assert [r["team"] for r in table] == ["A", "B", "C", "E", "D"]
    b = next(r for r in table if r["team"] == "B")
    assert (b["gp"], b["w"], b["l"], b["diff"]) == (2, 1, 1, 5)
    e = table[3]
    assert (e["team"], e["gp"], e["pos"]) == ("E", 0, 4)


def test_price_history_and_moves(tmp_path, monkeypatch):
    import pandas as pd
    from elf import run
    monkeypatch.setattr(run, "PUBLIC", tmp_path)
    pd.DataFrame([{"person_id": "A", "matchday": 1, "price": 10.0}, {"person_id": "A", "matchday": 2, "price": 10.4},
                  {"person_id": "A", "matchday": 3, "price": 10.2}, {"person_id": "B", "matchday": 1, "price": 5.0},
                  {"person_id": "A", "matchday": 3, "price": 10.3}]).to_csv(tmp_path / "prices.csv", index=False)
    h = run.price_history()
    assert h["A"] == [[1, 10.0], [2, 10.4], [3, 10.3]] and h["B"] == [[1, 5.0]]     # a re-run of a matchday wins
    t = run.price_moves(pd.DataFrame({"person_id": ["A", "B", "C"]}), h)
    assert t.loc[0, ["price_start", "price_chg", "price_last_chg"]].tolist() == [10.0, 0.3, -0.1]
    assert t.loc[1, "price_chg"] == 0.0 and pd.isna(t.loc[2, "price_start"])


def _box(rows):
    return pd.DataFrame([dict(gamecode=g, team="A", person_id=pid, min=m, pir=pir, player=pid)
                         for g, pid, m, pir in rows])


def test_back_after_three_missed_games_is_scaled_down():
    """R&D 012(c): a player who sat out all of his team's last 3 games plays less when he's back.
    Missing 1-2 of them changes nothing; fewer than 3 team games: no judgement yet."""
    cur = _box([(1, "S", 30, 20), (1, "R", 20, 10),            # S: star, out for games 2-4
                (2, "R", 20, 10), (3, "R", 20, 10), (3, "S", 0, 0), (4, "R", 20, 10),
                (3, "M", 12, 6), (4, "M", 0, 0)])               # M: missed 2 of the last 3
    p = model.params()
    b = model.player_base(cur, pd.DataFrame(), p)
    assert b.loc["S", "miss3"] == 3 and b.loc["S", "returning"]
    assert b.loc["S", "base"] == pytest.approx(model.blend(b, p)["S"] * p["return_factor"])
    assert b.loc["M", "miss3"] == 2 and not b.loc["M", "returning"]
    assert not b.loc["R", "returning"] and b.loc["R", "base"] == pytest.approx(10)
    early = model.player_base(_box([(1, "S", 30, 20), (2, "R", 20, 10)]), pd.DataFrame(), p)
    assert not early["returning"].any()                          # the team has played only 2
    assert 0.7 <= p["return_factor"] <= 0.85                     # between the two seasons' estimates


def test_dropped_regular_is_scaled_down_from_the_first_missed_game():
    """R&D 026: a prior regular (>= dropped_min_games, >= dropped_min_rate) who then misses his team's
    most recent game(s) scores ~0 next round. His form is scaled by dropped_factor from the FIRST miss,
    before `returning` (miss3 >= 3) would fire. A non-regular, or a player who played the last game, is
    untouched."""
    # team A plays games 1-6. D: regular (played 1-5), then absent game 6 -> run 1.
    # R: plays all 6 (control, run 0). N: only game 5, then absent -> run 1 but not a regular.
    rows = [(g, "D", 20, 10) for g in range(1, 6)] + [(g, "R", 20, 8) for g in range(1, 7)]
    rows += [(5, "N", 15, 7)]
    p = model.params()
    b = model.player_base(_box(rows), pd.DataFrame(), p)
    raw = model.blend(b, p)
    assert b.loc["D", "dnp_run"] == 1 and b.loc["D", "was_regular"] and b.loc["D", "dropped"]
    assert not b.loc["D", "returning"]                           # only 1 of the last 3 missed
    assert b.loc["D", "base"] == pytest.approx(raw["D"] * p["dropped_factor"])
    assert b.loc["N", "dnp_run"] == 1 and not b.loc["N", "was_regular"] and not b.loc["N", "dropped"]
    assert b.loc["N", "base"] == pytest.approx(raw["N"])          # not a prior regular: untouched
    assert b.loc["R", "dnp_run"] == 0 and not b.loc["R", "dropped"]
    assert b.loc["R", "base"] == pytest.approx(8)                 # played the last game: full form
    assert 0.0 <= p["dropped_factor"] <= 1.0 and p["dropped_run"] >= 1



def test_participation_counts_left_out_games_but_not_injuries():
    """R&D 020: the chance of being on the sheet. A run of >= 3 missed games is an injury (known live,
    not counted); a single miss is being left out; no evidence = ~on the sheet (p0 0.95, k 6)."""
    import pandas as pd
    codes = list(range(1, 9))
    games = pd.DataFrame({"gamecode": codes, "utc": pd.date_range("2026-10-01", periods=8, freq="7D", tz="UTC"),
                          "played": True, "home": "AAA", "away": [f"X{i}" for i in codes]})
    on = {"regular": codes, "injured": [1, 2, 6, 7, 8],        # 3-5 missed in a row: injury, not counted
          "benched": [1, 3, 5, 7]}                              # every other game: left out
    box = pd.DataFrame([{"gamecode": c, "person_id": pid, "team": "AAA", "pir": 5, "min": 10}
                        for pid, cs in on.items() for c in cs])
    team = pd.Series({"regular": "AAA", "injured": "AAA", "benched": "AAA", "never": "AAA"})
    p = model.participation(box, box.iloc[0:0], games, games.iloc[0:0], team,
                            {"part_streak": 3, "part_k": 6, "part_p0": 0.95})
    assert p["regular"] == pytest.approx((8 + 5.7) / 14)
    assert p["injured"] == pytest.approx((5 + 5.7) / 11)       # 8 games minus the 3-game injury
    assert p["benched"] == pytest.approx((4 + 5.7) / 14)       # 8 games, 4 single misses: left out
    assert p["benched"] < p["injured"] < 1 and p["never"] == pytest.approx(5.7 / 14)


def test_participation_leaves_out_an_absence_still_going_on_once_it_is_an_injury():
    """R&D 022: 2 games then 3 missed and not back yet. Counting the 3 as «left out» on top of the return
    factor (×0.8) gave ×0.54 where such players bring ×0.74-0.82: once the running absence is >= 3
    games it counts neither as played nor as available. Shorter ones, and a player who never appeared,
    still count as left out."""
    import pandas as pd
    codes = list(range(1, 6))
    games = pd.DataFrame({"gamecode": codes, "utc": pd.date_range("2026-10-01", periods=5, freq="7D", tz="UTC"),
                          "played": True, "home": "AAA", "away": [f"X{i}" for i in codes]})
    on = {"back": [1, 2], "two_out": [1, 2, 3]}                  # back: out for 3-5; two_out: out for 4-5
    box = pd.DataFrame([{"gamecode": c, "person_id": pid, "team": "AAA", "pir": 5, "min": 10}
                        for pid, cs in on.items() for c in cs])
    team = pd.Series({"back": "AAA", "two_out": "AAA", "never": "AAA"})
    p = model.participation(box, box.iloc[0:0], games, games.iloc[0:0], team,
                            {"part_streak": 3, "part_k": 6, "part_p0": 0.95})
    assert p["back"] == pytest.approx((2 + 5.7) / 8)             # 2 of 2: the 3-game run left out
    assert p["two_out"] == pytest.approx((3 + 5.7) / 11)         # a 2-game run: still «left out»
    assert p["never"] == pytest.approx(5.7 / 11)                 # never on a sheet: left out


def test_news_names_in_greek_back_to_the_roster():
    # the LLM wrote every name in Greek: the news' injuries and the columns' picks matched nobody
    roster = ["LESSORT, MATHIAS", "WILLIS, DEREK", "JOKUBAITIS, ROKAS", "BINGHAM, MARCUS", "SMITH JR, NICK",
              "PAPAGIANNIS, GEORGIOS", "HERNANGOMEZ, JUANCHO", "SHORTS, TJ"]
    d = {"availability": [{"player": "ΓΟΥΙΛΙΣ, ΝΤΕΡΕΚ", "status": "out"}],
         "expert": [{"player": p} for p in ["ΛΕΣΟΡ, ΜΑΘΙΑΣ", "ΓΟΚΟΥΜΠΑΙΤΙΣ, ΡΟΚΑΣ", "Marcus Bingham Jr.",
                                              "ΕΡΝΑΝΓΚΟΜΕΘ, ΧΟΥΑΝΤΣΟ", "ΣΟΡΤΣ, ΤΙ ΤΖΕΙ", "Lessort, Mathias (PAN)",
                                              "SMITH, JOHN", "ΠΑΠΑΔΟΠΟΥΛΟΣ, ΓΙΩΡΓΟΣ"]]}
    out = news.resolve_names(d, roster)
    assert out["availability"] == [{"player": "WILLIS, DEREK", "status": "out"}]
    assert [e["player"] for e in out["expert"]] == ["LESSORT, MATHIAS", "JOKUBAITIS, ROKAS", "BINGHAM, MARCUS",
                                                    "HERNANGOMEZ, JUANCHO", "SHORTS, TJ", "LESSORT, MATHIAS"]
    assert news.resolve_names(None, roster) is None


def test_popup_next_games_on_the_tables_terms():
    # 2 games played: a third of his xFPT is the price's estimate (17.0), as x_now has it (22.3 → 20.5)
    r = pd.Series({"avail_game": 1.0, "news_avail": 1.0, "prior_w": 1 / 3, "prior_est": 17.0})
    out = run.popup_next([{"round": 5, "x": 22.3}, {"round": 6, "x": 18.0}], r, 5)
    assert [g["x"] for g in out] == [20.5, 17.7]
    # doubtful in the game (×0.4): only this round's game; no price share: the model alone
    r = pd.Series({"avail_game": 0.4, "news_avail": 1.0, "prior_w": np.nan, "prior_est": np.nan})
    out = run.popup_next([{"round": 5, "x": 20.0}, {"round": 6, "x": 20.0}], r, 5)
    assert [g["x"] for g in out] == [8.0, 20.0]


def test_the_summary_names_written_in_greek_go_back_to_the_roster():
    """14/10: the AI summary wrote «Γιαν Μοντέρο» and «Ζοσέ Ρόμπινσον» (the roster's Justin Robinson, his
    first name wrong); a Greek word that is no roster player stays as it is."""
    from elf import news
    roster = ["MONTERO, JEAN", "ROBINSON, JUSTIN", "OJELEYE, SEMI", "VEZENKOV, SASHA"]
    text = "• Ο Γιαν Μοντέρο έφερε 26. Ο Ζοσέ Ρόμπινσον κέρδισε. Ο Σέμι Οτζέλεε. Ο Ολυμπιακός νίκησε τη Βαλένθια."
    out = news.latin_names(text, roster)
    assert "Jean Montero" in out and "Justin Robinson" in out and "Semi Ojeleye" in out
    assert "Ολυμπιακός" in out and "Βαλένθια" in out
    d = news.resolve_names({"summary_el": text, "availability": [], "expert": []}, roster)
    assert "Jean Montero" in d["summary_el"]
    # a wrong first name, a surname only one roster player has: «Μακί Μαντάρ» is Yam Madar (Μαντάρ: ντ = d)
    assert news.latin_names("Ο Μακί Μαντάρ συνεχίζει.", roster + ["MADAR, YAM"]) == "Ο Yam Madar συνεχίζει."
    # a surname several players share is never guessed
    two = roster + ["JAMES, MIKE", "JAMES, JUSTIN"]
    assert news.latin_names("Ο Μάκης Τζέιμς σκόραρε.", two) == "Ο Μάκης Τζέιμς σκόραρε."


def test_the_summary_clubs_written_in_greek_get_their_names():
    from elf import news
    teams = {"OLY": "Olympiacos", "RED": "Crvena Zvezda", "PAM": "Valencia", "MAD": "Real Madrid", "PRS": "Paris"}
    text = "Ο Ολυμπιακός νίκησε τη Βαλένθια· του Ερυθρού Αστέρα, η Ρεάλ Μαδρίτης, στο Παρί, οι Ολυμπιακοί Αγώνες."
    out = news.latin_names(text, [], teams)
    assert out == ("Ο Olympiacos νίκησε τη Valencia· του Crvena Zvezda, η Real Madrid, στο Paris, "
                   "οι Ολυμπιακοί Αγώνες.")
    assert news.latin_names(text, [], None) == text           # without the clubs' names: as written


def test_no_quotation_marks_around_names_in_the_summary():
    from elf import news
    out = news.latin_names('Ο «Jean Montero» του «Olympiacos» και ο "Yam Madar", «άλλο».',
                           ["MONTERO, JEAN", "MADAR, YAM"], {"OLY": "Olympiacos"})
    assert out == "Ο Jean Montero του Olympiacos και ο Yam Madar, «άλλο»."
