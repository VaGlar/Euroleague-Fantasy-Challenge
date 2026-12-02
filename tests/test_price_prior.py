"""R&D 021 again at R14 (rounds 2-14): the price-based estimate counts as 6 games after a newcomer's 1st game
(no last season in the EuroLeague: the price is all we know), 2 for the others, halving per game after
(elf/run.py price_prior_k)."""
import pandas as pd

from elf import run


def test_a_newcomer_leans_on_his_price_longer():
    g = pd.Series([1.0, 2.0, 3.0, 1.0, 2.0])
    new = pd.Series([True, True, True, False, False])
    assert list(run.price_prior_k(g, new)) == [6.0, 3.0, 1.5, 2.0, 1.0]


def test_the_price_still_fades_as_his_own_games_add_up():
    g = pd.Series([float(n) for n in range(1, 13)])
    k = run.price_prior_k(g, pd.Series([True] * 12))
    share = k / (g + k)                                   # the price's share in the blend
    assert share.iloc[0] > 0.8 and share.iloc[4] < 0.1 and share.is_monotonic_decreasing


def test_unknown_history_counts_as_known():
    assert list(run.price_prior_k(pd.Series([1.0]), pd.Series([None]))) == [2.0]
