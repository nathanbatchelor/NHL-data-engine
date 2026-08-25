from typing import ClassVar

from sqlmodel import Field, Index, SQLModel


class TeamSchedule(SQLModel, table=True):
    """
    Stores weekly schedule data for each NHL team.
    """

    __tablename__: ClassVar[str] = "team_schedule"

    id: int | None = Field(default=None, primary_key=True)
    team_abbrev: str = Field(index=True)
    week: str = Field(index=True)  # e.g., '2026-W40'
    monday_date: str  # '2026-09-28'
    sunday_date: str  # '2026-10-04'
    game_count: int = 0
    opponents: str  # e.g., "@ DAL, @ VGK, vs WPG"

    __table_args__ = (Index("idx_team_week", "team_abbrev", "week"),)


# --- ProPlayers Table ---
class ProPlayers(SQLModel, table=True):
    """
    Master table for every unique pro player (NHL).
    Contains core player information and aggregated season totals.
    """

    __tablename__: ClassVar[str] = "pro_players"

    # --- Core Player Info ---
    player_id: int = Field(primary_key=True)  # NHL ID
    player_name: str = Field(index=True)
    team_abbrev: str | None = Field(default=None, index=True)  # Current NHL team
    position: str | None = Field(default=None, index=True)  # e.g., C, LW, RW, D, G
    jersey_number: int | None = None
    headshot_url: str | None = Field(default=None)
    is_active: bool = Field(default=True)
    is_goalie: bool = Field(default=False)

    # --- Accumulated Season Stats (for Skaters) ---
    season_games_played: int = Field(default=0)
    season_total_fpts: float = Field(default=0.0)
    season_goals: int = Field(default=0)
    season_assists: int = Field(default=0)
    season_pp_points: float = Field(default=0.0)
    season_sh_points: float = Field(default=0.0)
    season_shots: int = Field(default=0)
    season_blocked_shots: int = Field(default=0)
    season_hits: int = Field(default=0)
    season_pim: int = Field(default=0)

    # --- Accumulated Season Stats (for Goalies) ---
    season_wins: int = Field(default=0)
    season_shutouts: int = Field(default=0)
    season_ot_losses: int = Field(default=0)
    season_saves: int = Field(default=0)
    season_goals_against: int = Field(default=0)

    # --- Historical Baseline ---
    prior_season_avg_fpts: float = Field(default=0.0)
    prior_season_games_played: int = Field(default=0)


class PlayerGameStats(SQLModel, table=True):
    """Player statistics for individual games"""

    __tablename__: ClassVar[str] = "player_game_stats"

    # Composite primary key
    game_id: int = Field(primary_key=True)
    player_id: int = Field(primary_key=True)

    # Game context
    game_date: str  # ISO format: "2026-10-10"
    season: str = Field(index=True)
    team_abbrev: str  # Player's team
    team_name: str
    opponent_abbrev: str
    opponent_name: str

    # Player info
    player_name: str | None = None
    jersey_number: int | None = None
    position: str | None = Field(default=None, index=True)

    # Scoring stats
    goals: int = 0
    assists: int = 0
    pp_points: float = 0.0  # Power play points
    sh_points: float = 0.0  # Short-handed points

    # Other stats
    shots: int = 0
    shooting_pct: float | None = None
    blocked_shots: int = 0
    hits: int = 0
    pim: int = 0

    toi_seconds: int = 0
    shifts: int = 0

    # Calculated weighted points
    total_fpts: float = 0.0

    # Add indexes for common queries
    __table_args__ = (
        Index("idx_player_date", "player_id", "game_date"),
        Index("idx_game_date", "game_date"),
        Index("idx_team", "team_abbrev"),
        Index("idx_team_name", "team_name"),
        Index("idx_player_team", "player_id", "team_abbrev"),
    )


class GoalieGameStats(SQLModel, table=True):
    """Goalie statistics for individual games"""

    __tablename__: ClassVar[str] = "goalie_game_stats"

    # Composite primary key
    game_id: int = Field(primary_key=True)
    player_id: int = Field(primary_key=True)

    # Game context
    game_date: str
    season: str = Field(index=True)
    team_abbrev: str  # Goalie's team
    team_name: str  # Goalie's team full name
    opponent_abbrev: str
    opponent_name: str  # Opponent's team full name

    # Player info
    player_name: str | None = None
    jersey_number: int | None = None
    position: str | None = Field(default=None, index=True)

    # Goalie stats
    saves: int = 0
    save_pct: float = 0.0
    goals_against: int = 0
    decision: str | None = Field(default=None)  # W, L, or OT

    # Calculated stats for points
    wins: int = 0
    shutouts: int = 0
    ot_losses: int = 0

    # Calculated weighted points
    total_fpts: float = 0.0

    # Add indexes for common queries
    __table_args__ = (
        Index("idx_goalie_player_date", "player_id", "game_date"),
        Index("idx_goalie_game_date", "game_date"),
        Index("idx_goalie_team", "team_abbrev"),
        Index("idx_goalie_team_name", "team_name"),
        Index("idx_goalie_player_team", "player_id", "team_abbrev"),
    )
