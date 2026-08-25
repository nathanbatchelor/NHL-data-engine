"""
src/core/config.py

Application configuration loader for the NHL Data Engine.
Loads settings from `config.yaml` with environment variable overrides from `.env`.
"""

import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

# Base project directory
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
CONFIG_YAML_PATH = PROJECT_ROOT / "config.yaml"

# Load optional .env file for environment overrides/secrets
load_dotenv(PROJECT_ROOT / ".env")


def _load_yaml_config() -> dict[str, Any]:
    """Loads configuration from config.yaml if present, with safe defaults."""
    if CONFIG_YAML_PATH.is_file():
        try:
            with open(CONFIG_YAML_PATH, "r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        except Exception as e:
            print(f"Warning: Failed to read {CONFIG_YAML_PATH}: {e}")
    return {}


_raw_cfg = _load_yaml_config()
_league_cfg = _raw_cfg.get("league", {})
_storage_cfg = _raw_cfg.get("storage", {})
_network_cfg = _raw_cfg.get("network", {})
_scoring_cfg = _raw_cfg.get("scoring", {})


def get_prior_season_id(season_id: str) -> str:
    """Calculates prior season ID from an 8-character season string (e.g. '20262027' -> '20252026')."""
    start_year = int(season_id[:4])
    end_year = int(season_id[4:])
    return f"{start_year - 1}{end_year - 1}"


def get_historical_season_ids(current_season_id: str, count: int) -> list[str]:
    """Generates a list of previous season IDs going back `count` seasons from `current_season_id`."""
    start_year = int(current_season_id[:4])
    end_year = int(current_season_id[4:])
    return [f"{start_year - i}{end_year - i}" for i in range(1, count + 1)]


# --- Season & Pipeline Settings ---
SEASON_ID: str = os.getenv("SEASON_ID", str(_league_cfg.get("season_id", "20262027")))
PRIOR_SEASON_ID: str = os.getenv("PRIOR_SEASON_ID", get_prior_season_id(SEASON_ID))
HISTORICAL_SEASONS_TO_SEED: int = int(
    os.getenv(
        "HISTORICAL_SEASONS_TO_SEED",
        _league_cfg.get("historical_seasons_to_seed", 1),
    )
)
MAX_HISTORICAL_SEASONS: int = int(
    os.getenv(
        "MAX_HISTORICAL_SEASONS",
        _league_cfg.get("max_historical_seasons", 5),
    )
)
TIMEZONE: str = os.getenv(
    "TIMEZONE", _league_cfg.get("timezone", "US/Eastern")
)
# Compatibility alias
FANTASY_TIMEZONE: str = TIMEZONE

# --- Storage & Database Paths ---
DATABASE_FILE: str = os.getenv(
    "DATABASE_FILE", _storage_cfg.get("database_file", "data/nhl_stats.db")
)
DATABASE_PATH: Path = PROJECT_ROOT / DATABASE_FILE
DATA_DIR: Path = PROJECT_ROOT / "data"

# Cache Paths
SCHEDULE_CACHE: str = str(DATA_DIR / f"nhl_schedule_{SEASON_ID}.json")
GAME_STATS_CACHE: str = str(DATA_DIR / f"game_stats_cache_{SEASON_ID}.json")

# --- API & Network Settings ---
API_TIMEOUT: int = int(os.getenv("API_TIMEOUT", _network_cfg.get("api_timeout", 10)))
CONCURRENCY_LIMIT: int = int(
    os.getenv("CONCURRENCY_LIMIT", _network_cfg.get("concurrency_limit", 50))
)

# --- Point Scoring Weights (for weighted point calculations) ---
_default_skater_scoring: dict[str, float] = {
    "goals": 2.0,
    "assists": 1.0,
    "pp_points": 0.5,
    "sh_points": 0.5,
    "shots": 0.1,
    "blocked_shots": 0.5,
    "hits": 0.1,
}
_raw_skater_scoring = _scoring_cfg.get("skater", _default_skater_scoring)

# Provide both snake_case and camelCase lookup compatibility for fetcher helpers
SKATER_FPTS_WEIGHTS: dict[str, float] = {
    "goals": float(_raw_skater_scoring.get("goals", 2.0)),
    "assists": float(_raw_skater_scoring.get("assists", 1.0)),
    "pp_points": float(
        _raw_skater_scoring.get("pp_points", _raw_skater_scoring.get("ppPoints", 0.5))
    ),
    "ppPoints": float(
        _raw_skater_scoring.get("pp_points", _raw_skater_scoring.get("ppPoints", 0.5))
    ),
    "sh_points": float(
        _raw_skater_scoring.get("sh_points", _raw_skater_scoring.get("shPoints", 0.5))
    ),
    "shPoints": float(
        _raw_skater_scoring.get("sh_points", _raw_skater_scoring.get("shPoints", 0.5))
    ),
    "shots": float(_raw_skater_scoring.get("shots", 0.1)),
    "blocked_shots": float(
        _raw_skater_scoring.get(
            "blocked_shots", _raw_skater_scoring.get("blockedShots", 0.5)
        )
    ),
    "blockedShots": float(
        _raw_skater_scoring.get(
            "blocked_shots", _raw_skater_scoring.get("blockedShots", 0.5)
        )
    ),
    "hits": float(_raw_skater_scoring.get("hits", 0.1)),
}

_default_goalie_scoring: dict[str, float] = {
    "wins": 4.0,
    "goals_against": -2.0,
    "saves": 0.2,
    "shutouts": 3.0,
    "ot_losses": 1.0,
}
_raw_goalie_scoring = _scoring_cfg.get("goalie", _default_goalie_scoring)

GOALIE_FPTS_WEIGHTS: dict[str, float] = {
    "wins": float(_raw_goalie_scoring.get("wins", 4.0)),
    "goals_against": float(
        _raw_goalie_scoring.get(
            "goals_against", _raw_goalie_scoring.get("goalsAgainst", -2.0)
        )
    ),
    "goalsAgainst": float(
        _raw_goalie_scoring.get(
            "goals_against", _raw_goalie_scoring.get("goalsAgainst", -2.0)
        )
    ),
    "saves": float(_raw_goalie_scoring.get("saves", 0.2)),
    "shutouts": float(_raw_goalie_scoring.get("shutouts", 3.0)),
    "ot_losses": float(
        _raw_goalie_scoring.get("ot_losses", _raw_goalie_scoring.get("otLosses", 1.0))
    ),
    "otLosses": float(
        _raw_goalie_scoring.get("ot_losses", _raw_goalie_scoring.get("otLosses", 1.0))
    ),
}
