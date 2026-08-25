import asyncio
import time
from typing import Any

import httpx
from pydantic import ValidationError
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from src.core.config import API_TIMEOUT, CONCURRENCY_LIMIT, SCHEDULE_CACHE, SEASON_ID
from src.core.constants import NHL_TEAMS, WEB_URL
from src.utils.cache_utils import load_data_from_cache, save_data_to_cache

from .models import GamesResponse

# --- Schedule Fetching ---


async def get_schedule_for_season(
    season_id: str, force_refresh: bool = False
) -> dict[str, Any]:
    """
    Fetches the NHL schedule for a specific season.
    """
    print(f"  Fetching full schedule for season {season_id}...")

    async with httpx.AsyncClient() as client:
        unique_games = await get_all_unique_games(client, season_id=season_id)

    return unique_games


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10),
    retry=retry_if_exception_type(httpx.HTTPError),
)
async def fetch_team_schedule(
    client: httpx.AsyncClient,
    semaphore: asyncio.Semaphore,
    team_abbrev: str,
    season_id: str | None = None,
) -> dict[str, Any]:
    """
    Fetch schedule for a single team.

    Args:
        client: The async HTTP client
        semaphore: Concurrency limiter
        team_abbrev: The team abbreviation (e.g. 'TOR')
        season_id: Optional season ID (e.g. '20252026'). Defaults to current season.
    """
    target_season = season_id if season_id else SEASON_ID

    team_schedule_url = f"{WEB_URL}/club-schedule-season/{team_abbrev}/{target_season}"

    async with semaphore:
        try:
            resp = await client.get(team_schedule_url, timeout=API_TIMEOUT)
            resp.raise_for_status()
            data = resp.json()
            games_response = GamesResponse(**data)
            team_games = {}
            for game in games_response.games:
                if game.gameType == 2:  # Regular season only
                    team_games[game.id] = {
                        "game_id": str(game.id),  # Ensure string ID for consistency
                        "date": game.startTimeUTC,
                        "home_team": game.homeTeam.commonName.default,
                        "away_team": game.awayTeam.commonName.default,
                        "home_abbrev": game.homeTeam.abbrev,
                        "away_abbrev": game.awayTeam.abbrev,
                        "id": game.id,
                    }
            return team_games
        except (ValidationError, httpx.RequestError, Exception) as e:
            print(
                f"  Warning: Error fetching {team_abbrev} for season {target_season}: {e}"
            )
            return {}


async def get_all_unique_games(
    client: httpx.AsyncClient, season_id: str | None = None
) -> dict[str, Any]:
    """
    Get all unique regular season games using concurrent requests.
    Accepts an optional season_id.
    """
    unique_games = {}
    semaphore = asyncio.Semaphore(CONCURRENCY_LIMIT)
    tasks = []

    for team in NHL_TEAMS:
        tasks.append(fetch_team_schedule(client, semaphore, team, season_id=season_id))

    results = await asyncio.gather(*tasks)
    for team_games in results:
        unique_games.update(team_games)
    return unique_games


async def get_schedule(force_refresh: bool = False) -> dict[str, dict]:
    """
    Get schedule for the CURRENT season - from cache or API.
    """
    if not force_refresh:
        cached = load_data_from_cache(SCHEDULE_CACHE)
        if cached and isinstance(cached, dict):
            return cached

    print("Fetching fresh schedule from NHL API...")
    start_time = time.time()

    async with httpx.AsyncClient() as client:
        unique_games = await get_all_unique_games(client)

    end_time = time.time()
    print(
        f"Successfully Fetched {len(unique_games)} games in {end_time - start_time:.2f}s"
    )
    save_data_to_cache(unique_games, SCHEDULE_CACHE)
    return unique_games


# --- Active Team Roster Fetching ---


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10),
    retry=retry_if_exception_type(httpx.HTTPError),
)
async def fetch_team_roster(
    client: httpx.AsyncClient,
    semaphore: asyncio.Semaphore,
    team_abbrev: str,
) -> dict[str, Any]:
    """
    Fetch current active roster for a single NHL team.
    """
    url = f"{WEB_URL}/roster/{team_abbrev}/current"
    async with semaphore:
        try:
            resp = await client.get(url, timeout=API_TIMEOUT)
            resp.raise_for_status()
            return {"team": team_abbrev, "data": resp.json()}
        except Exception as e:
            print(f"  Warning: Error fetching roster for {team_abbrev}: {e}")
            return {"team": team_abbrev, "data": {}}


async def fetch_all_team_rosters() -> list[dict[str, Any]]:
    """
    Fetches current active rosters for all 32 NHL teams concurrently.
    """
    semaphore = asyncio.Semaphore(CONCURRENCY_LIMIT)
    async with httpx.AsyncClient(follow_redirects=True) as client:
        tasks = [
            fetch_team_roster(client, semaphore, team)
            for team in NHL_TEAMS
        ]
        return list(await asyncio.gather(*tasks))

