"""fantasy.estimate_rank: the model's season rank, estimated from the total-points distribution.

The game's standings sort by the matchday score, not the season total, so there is no season-ordered
board to binary-search the model's deep position on (rank_of collapses: both the owner and the model land
on the same place). Instead estimate_rank samples total_pts across the board — the matchday order is
~independent of the season total, so a spread of positions is a representative sample of the population —
and reads rank(X) = teams * P(total_pts > X). The owner's own known position is a built-in check.

Validated live by the developer (owner's run, 30/12) against two known teams, to within ~2%; the real
numbers stay out of this public file (report 2026-12-30). The board here is synthetic. Expected values come
from the game's own rule (fewer points -> a worse place) and the estimator's definition, not from what the
code returns now."""
import base64
import json

import pytest

from elf import fantasy
from tests.conftest import use_public


@pytest.fixture(autouse=True)
def _isolate_public(monkeypatch, tmp_path):
    # fresh data/public per test, so the cached rank sample (fantasy.rank_sample.json) can't leak between
    # tests: each estimate_rank call re-samples through the mocked endpoint instead of reading a stale board
    use_public(monkeypatch, tmp_path / "public")


TEAMS = 100000
TOP, SLOPE = 3000.0, 0.02                       # total points by position: TOP at #1, down ~2000 over the board


def total_at(pos):                              # pos is 1-based; monotonic, so #pos has this season total
    return TOP - (pos - 1) * SLOPE


def _board(monkeypatch):
    """A full season board: page `pos` returns the 25 teams after it, each with its season total."""
    def get(path, params=None, **k):
        pos = json.loads(base64.b64decode(params["cursor"]))["tms.position"] if params and "cursor" in params else 0
        return [{"position": i + 1, "total_pts": total_at(i + 1)} for i in range(pos, min(pos + 25, TEAMS))]
    monkeypatch.setattr(fantasy, "get", get)


def test_the_estimate_matches_the_real_position_on_a_known_board(monkeypatch):
    _board(monkeypatch)
    # owner at #30000, model well behind at the ~#90000 total: the estimate lands near the real place
    r = fantasy.estimate_rank(total_at(90000), total_at(30000), 30000, 7, 1546, TEAMS)
    assert r is not None and abs(r - 90000) < 1500         # within ~1.5% of the true position


def test_fewer_points_is_a_worse_place(monkeypatch):
    _board(monkeypatch)
    owner_total, owner_pos = total_at(30000), 30000
    behind = fantasy.estimate_rank(total_at(70000), owner_total, owner_pos, 7, 1546, TEAMS)
    ahead = fantasy.estimate_rank(total_at(10000), owner_total, owner_pos, 7, 1546, TEAMS)
    assert ahead < owner_pos < behind                      # the game's own rule, through the estimate


def test_the_sample_is_cached_per_matchday(monkeypatch):
    # the current round is ranked on every update, so the ~250-page board read is cached per matchday; a
    # second estimate on the same board reads no new pages, but a new matchday re-samples.
    pages = {"n": 0}

    def get(path, params=None, **k):
        pages["n"] += 1
        pos = json.loads(base64.b64decode(params["cursor"]))["tms.position"] if params and "cursor" in params else 0
        return [{"position": i + 1, "total_pts": total_at(i + 1)} for i in range(pos, min(pos + 25, TEAMS))]
    monkeypatch.setattr(fantasy, "get", get)

    r1 = fantasy.estimate_rank(total_at(50000), total_at(30000), 30000, 7, 1546, TEAMS)
    after_first = pages["n"]
    assert after_first > 1                                  # it read several pages to build the sample
    r2 = fantasy.estimate_rank(total_at(50000), total_at(30000), 30000, 7, 1546, TEAMS)
    assert r2 == r1 and pages["n"] == after_first           # same matchday: served from the cache
    fantasy.estimate_rank(total_at(50000), total_at(30000), 30000, 7, 1547, TEAMS)
    assert pages["n"] > after_first                        # a new matchday reads the board again


def test_it_refuses_when_the_sample_cannot_reproduce_the_owner(monkeypatch):
    _board(monkeypatch)
    # the owner's claimed position is nowhere near where his total actually sits -> the board is wrong,
    # so no number is better than a wrong one
    assert fantasy.estimate_rank(total_at(90000), total_at(30000), 5, 7, 1546, TEAMS) is None


def test_the_estimate_is_a_plain_int_inside_the_field(monkeypatch):
    _board(monkeypatch)
    r = fantasy.estimate_rank(total_at(50000), total_at(30000), 30000, 7, 1546, TEAMS)
    assert isinstance(r, int) and 1 <= r <= TEAMS


def test_no_sample_means_no_number(monkeypatch):
    monkeypatch.setattr(fantasy, "get", lambda *a, **k: [])
    assert fantasy.estimate_rank(2500.0, 2800.0, 30000, 7, 1546, TEAMS) is None


# ---------------------------------------------------------------- tester, report 2026-12-30

CAP = 19875                                     # the deepest cursor the game was seen to serve (report §7)


def test_a_sample_cut_short_by_the_page_limit_gives_no_number(monkeypatch):
    """The method needs the sample to span the whole board (_sample_totals: «across a spread of positions»).
    If the board stops serving pages at CAP, the loop breaks there and the sample is the top of the matchday order
    only (live: ~4% of the board). With an order unrelated to the season total, the owner check (15%) still
    passes, and the model gets a number from a few hundred values: in simulation up to ±7% off. A sample
    that didn't reach the end of the board must give no number. Fixed in PR for report §2: _sample_totals
    reports the deepest position served and estimate_rank returns None when it falls short of ~90% of teams."""
    import random
    rnd = random.Random(4)
    tot = [rnd.gauss(2200, 350) for _ in range(TEAMS)]          # matchday order unrelated to the total
    srt = sorted(tot, reverse=True)

    def get(path, params=None, **k):
        pos = json.loads(base64.b64decode(params["cursor"]))["tms.position"] if params and "cursor" in params else 0
        if pos >= CAP:
            return []
        return [{"position": i + 1, "total_pts": tot[i]} for i in range(pos, min(pos + 25, TEAMS))]
    monkeypatch.setattr(fantasy, "get", get)
    assert fantasy.estimate_rank(srt[59999], srt[29999], 30000, 7, 1546, TEAMS) is None
