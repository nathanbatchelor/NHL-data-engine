"""
API client, response models, and fetchers for the NHL public API.
"""

from src.api.models import (
    Game,
    GameBoxscoreResponse,
    GamesResponse,
    GoalieStatsFromBoxscore,
    LocalizedName,
    PlayerStatsByTeam,
    PlayerStatsFromBoxscore,
    Team,
    TeamInfoAPI,
    TeamStatsFromBoxscore,
)
from src.api.player_stats_fetcher import PlayerStatsProcessor

__all__ = [
    "Game",
    "GameBoxscoreResponse",
    "GamesResponse",
    "GoalieStatsFromBoxscore",
    "LocalizedName",
    "PlayerStatsByTeam",
    "PlayerStatsFromBoxscore",
    "PlayerStatsProcessor",
    "Team",
    "TeamInfoAPI",
    "TeamStatsFromBoxscore",
]
