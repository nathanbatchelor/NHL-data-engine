"""
src/ingestion/sync.py

Incremental daily ETL synchronization module.
"""

import time
from datetime import datetime, timedelta

import pytz

from src.api.nhl_api_utils import get_schedule
from src.api.player_stats_fetcher import PlayerStatsProcessor
from src.core.config import TIMEZONE
from src.database.database import init_db
from src.utils.date_utils import get_schedule_by_date


async def run_sync_pipeline():
    """Finds games played yesterday and processes stats into the database."""
    start_time = time.perf_counter()
    init_db()

    tz = pytz.timezone(TIMEZONE)
    yesterday = datetime.now(tz) - timedelta(days=1)
    yesterday_str = yesterday.strftime("%Y-%m-%d")

    print("=" * 60)
    print(f"UPDATING STATS FOR: {yesterday_str}")
    print("=" * 60)

    schedule_by_id = await get_schedule()
    schedule_by_date = get_schedule_by_date(schedule_by_id)
    yesterdays_games = schedule_by_date.get(yesterday_str, [])

    if not yesterdays_games:
        print(f"No games found for {yesterday_str}. Everything up to date.")
        return

    print(f"Found {len(yesterdays_games)} game(s) to process:")
    yesterdays_game_ids = []
    for game in yesterdays_games:
        print(
            f"  - Game {game['game_id']}: {game['away_abbrev']} @ {game['home_abbrev']}"
        )
        yesterdays_game_ids.append(int(game["game_id"]))

    if yesterdays_game_ids:
        processor = PlayerStatsProcessor(use_cache=True)
        await processor.process_games(game_ids_to_process=yesterdays_game_ids)

    end_time = time.perf_counter()
    elapsed = end_time - start_time

    print("\n" + "=" * 60)
    print("✅ DAILY UPDATE COMPLETE!")
    print("=" * 60)
    print(f"Date updated: {yesterday_str}")
    print(f"Games processed: {len(yesterdays_games)}")
    print(f"Execution time: {elapsed:.2f} seconds")


# Alias for backward compatibility
sync_yesterday_games = run_sync_pipeline
