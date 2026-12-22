"""Central configuration: paths, competition constants, model weights."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
HISTORY = DATA / "history"      # committed, compressed raw-ish public stats
PUBLIC = DATA / "public"         # derived JSON consumed by dashboard / bot

CURRENT_SEASON = 2026            # EuroLeague 2026-27 -> season code E2026
TIMEZONE = "Europe/Athens"

# Fantasy (Dunkest) game: https://euroleaguefantasy.euroleaguebasketball.net/10
FANTASY_API = "https://fantaking-api.dunkest.com/api/v1"
FANTASY_LEAGUE_ID = 10
SQUAD = {"G": 4, "F": 4, "C": 2}  # + 1 head coach
BUDGET = 100.0
CAPTAIN_MULTIPLIER = 2.0
BENCH_MULTIPLIER = 0.5             # starters (5) + sixth man get 100%
WIN_BONUS = 0.10                   # player score +10% when his team wins
# coach score by final margin (official rules, classic mode)
COACH_POINTS = [(-99, -20.5, -20), (-20.5, -10.5, -10), (-10.5, 0, -5),
                (0, 10.5, 10), (10.5, 20.5, 20), (20.5, 99, 25)]
MARGIN_SD = 11.7                   # sd of actual vs predicted margin (2025-26 walk-forward)

# Model priors. Context coefficients are overwritten by the backtest fit
# (data/public/model_params.json) once it has been run.
MODEL = {
    # form blend (renormalised when a component is missing)
    "w_last3": 0.5,
    "w_season": 0.3,
    "w_prev": 0.2,
    "prev_decay_k": 5,        # prev-season weight *= k / (k + games_this_season)
    # back after sitting out all of his team's last 3 games: he plays, but less (R&D 012c:
    # 25-30% below the form in 2024 and 2025; 0.8 sits between the two estimates, 0.72 / 0.82)
    "return_factor": 0.8,
    # a prior regular who has stopped playing (R&D 026): a player who played >= dropped_min_games and
    # >= dropped_min_rate of his team's games, then missed the most recent >= dropped_run, scores a
    # median of 0 next round (plays ~1 in 4) though his form still reads ~6. Bring it down from the
    # FIRST missed game, earlier and harder than return_factor, which this supersedes for him. 0.45
    # lands near the conditional mean (~2.5): MAE -0.44/-0.49 and squad +241 (2025) / neutral (2024).
    "dropped_run": 1,
    "dropped_factor": 0.45,
    "dropped_min_games": 4,
    "dropped_min_rate": 0.5,
    # team ratings
    "team_prev_regress": 0.67,  # keep 2/3 of last season's net rating (roster churn)
    "team_blend_k": 8,          # games before current season outweighs prior
    "hca_shrink_k": 20,         # games of evidence before trusting team-specific HCA
    "pos_shrink_k": 10,         # games before trusting position-allowed PIR
    # multiplicative context effects (elasticities)
    "coef": {
        "calib": 0.0,      # overall bias correction
        "pos": 0.4,        # opponent PIR allowed to this position vs league
        "pace": 0.3,       # expected game pace vs league
        "margin": 0.0,     # expected margin for player's team (per 10 pts)
        "blowout": 0.0,    # |expected margin| (per 10 pts), minutes loss
        "home": 0.04,      # playing at home
    },
}
