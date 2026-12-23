"""R&D 026 (PR 92): a prior regular who stops playing is scaled down from the first missed game.
The developer's test covers one regular, one non-regular and one control. These pin the edges of the rule
as written in elf/config.py (dropped_min_games = 4, dropped_min_rate = 0.5, dropped_run = 1):
  - the boundaries of «regular» (exactly 4 games and exactly half of them);
  - a player who joined his team late is judged only on the games since his first appearance;
  - the factor replaces return_factor (it doesn't multiply it) for a regular out 3+ games.
Expected values come from the config comments and the rotation_status docstring."""
import pandas as pd
import pytest

from elf import model


def _box(rows, team="A"):
    return pd.DataFrame([dict(gamecode=g, team=team, person_id=pid, min=m, pir=pir, player=pid)
                         for g, pid, m, pir in rows])


def _team(n, extra):
    """Team A plays games 1..n (a control player R plays them all) plus the rows of the player under test."""
    return _box([(g, "R", 20, 8) for g in range(1, n + 1)] + extra)


@pytest.mark.parametrize("played, games_before, regular", [
    (4, 8, True),     # exactly 4 games and exactly half: a regular (>= on both)
    (3, 6, False),    # half, but only 3 games
    (4, 9, False),    # 4 games but 4/9 < 0.5
    (5, 5, True),
])
def test_regular_boundaries(played, games_before, regular):
    # X is dressed DNP in the first games and plays the last `played` of the team's first `games_before`
    # games, then misses the next one -> run 1, judged on those `games_before` games
    dnp = games_before - played
    rows = [(g, "X", 0 if g <= dnp else 20, 0 if g <= dnp else 10) for g in range(1, games_before + 1)]
    st = model.rotation_status(_team(games_before + 1, rows), model.params())
    assert st.loc["X", "dnp_run"] == 1
    assert bool(st.loc["X", "was_regular"]) is regular


def test_the_run_counts_absent_and_dressed_dnp_games_alike():
    # X: regular in games 1-5, dressed DNP (0 min) in 6, absent from the box score in 7 -> run 2
    rows = [(g, "X", 25, 12) for g in range(1, 6)] + [(6, "X", 0, 0)]
    st = model.rotation_status(_team(7, rows), model.params())
    assert st.loc["X", "dnp_run"] == 2 and st.loc["X", "was_regular"]


def test_a_late_arrival_is_judged_from_his_first_game():
    # the team played 1-6 without X; X arrives in game 7, plays 7-10, misses 11. Since his first appearance
    # he played 4 of 4: a regular. Counting the team's games before he came would make it 4/10.
    rows = [(g, "X", 22, 11) for g in range(7, 11)]
    st = model.rotation_status(_team(11, rows), model.params())
    assert st.loc["X", "dnp_run"] == 1 and st.loc["X", "was_regular"]


def test_dropped_replaces_return_factor_it_does_not_stack():
    # X: regular in 1-6, then out 7-9 -> run 3 (also «returning» by miss3). The config says dropped
    # «supersedes» return_factor for him: base = raw * dropped_factor, not raw * 0.8 * 0.45.
    rows = [(g, "X", 25, 12) for g in range(1, 7)]
    p = model.params()
    b = model.player_base(_team(9, rows), pd.DataFrame(), p)
    raw = model.blend(b, p)
    assert b.loc["X", "returning"] and b.loc["X", "dropped"]
    assert b.loc["X", "base"] == pytest.approx(raw["X"] * p["dropped_factor"])


def test_back_on_the_floor_ends_the_run():
    # X: regular, missed game 6, played again in 7 -> run 0, not dropped
    rows = [(g, "X", 25, 12) for g in range(1, 6)] + [(7, "X", 18, 9)]
    p = model.params()
    b = model.player_base(_team(7, rows), pd.DataFrame(), p)
    assert b.loc["X", "dnp_run"] == 0 and not b.loc["X", "dropped"]
