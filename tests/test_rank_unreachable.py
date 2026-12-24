"""The model's rank is wrong (owner, 23/12). Cause: the game's standings serve no page after a certain cursor
(a few tens of thousands of places), and rank_of() reads an empty page as «below everyone».

Evidence in data/public/autopilot.json (round 18, kept by the old probe of PR 84/88): on board 1545 the owner
comes out 19888th, far above his real position; the boards «18», «1546», «19» answer 1 (they are not the
season board). The model, well behind the owner in points, got exactly the owner's position. Both totals
fall past the last page, both get the same «last reachable» position, the offset of model_position() is 0,
and the model gets the owner's position.

This fake board (synthetic numbers) has 519467 teams and no page after cursor 19875. Against it, rank_of()
puts a deep team ~19890th and model_position() gives exactly the owner's position, as happened live.
Expected values: a team with fewer points is ranked below one with more (the game's own rule); an answer
that can't be read is unknown (None), not a number. Tester, report 2026-12-23, §7."""
import base64
import json

import pytest

from elf import fantasy

TEAMS, CAP = 519467, 19875
STEP = 0.0045                                  # points between two places: ~2340 points over the board


def total_at(pos):                             # pos is 1-based
    return 3000.0 - (pos - 1) * STEP


@pytest.fixture
def capped(monkeypatch):
    def get(path, params=None, **k):
        pos = json.loads(base64.b64decode(params["cursor"]))["tms.position"] if "cursor" in params else 0
        if pos >= CAP:
            return []                          # the game serves no page this deep
        return [{"position": i + 1, "total_pts": total_at(i + 1)} for i in range(pos, min(pos + 25, TEAMS))]
    monkeypatch.setattr(fantasy, "get", get)


def test_inside_the_reachable_pages_the_rank_is_exact(capped):
    assert fantasy.rank_of(total_at(5000), 7, 1545, TEAMS) == 5000


UNREACHABLE = pytest.mark.xfail(strict=True, reason="KNOWN BUG: rank_of() reads the end of the reachable pages "
                                "as the end of the board; the model's rank is wrong (report 2026-12-23, §7)")


@UNREACHABLE
def test_a_total_past_the_last_page_is_not_given_a_position_inside_it(capped):
    r = fantasy.rank_of(total_at(36000), 7, 1545, TEAMS)
    assert r is None or r == 36000


@UNREACHABLE
def test_a_model_behind_the_owner_is_ranked_below_him(capped):
    owner_pos, owner = 36000, total_at(36000)
    pos = fantasy.model_position(owner - 150, owner, owner_pos, 7, TEAMS, [1545])
    assert pos is None or pos > owner_pos


@UNREACHABLE
def test_a_model_ahead_of_the_owner_is_ranked_above_him(capped):
    owner_pos, owner = 36000, total_at(36000)
    pos = fantasy.model_position(owner + 40, owner, owner_pos, 7, TEAMS, [1545])
    assert pos is None or pos < owner_pos
