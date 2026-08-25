import asyncio
import time
from collections import defaultdict
from datetime import datetime
from typing import Any

import httpx
from sqlmodel import Session, select

from src.api.models import (
    FinalPlayerGameStats,
    GameBoxscoreResponse,
    GoalieStatsFromBoxscore,
    PlayerStatsFromBoxscore,
)
from src.core.config import (
    CONCURRENCY_LIMIT,
    GAME_STATS_CACHE,
    SEASON_ID,
)
from src.core.constants import GOALIE_POSITIONS, TEAM_MAP
from src.database.database import engine
from src.database.models import GoalieGameStats, PlayerGameStats, ProPlayers
from src.database.utils import bulk_merge_data
from src.utils.cache_utils import load_data_from_cache, save_data_to_cache

from .helpers import (
    calculate_points_goalie,
    calculate_points_skater,
    fetch_game_boxscore,
    fetch_player_log,
    get_opponent_abbrev,
    merge_goalie_stats,
    merge_skater_stats,
    toi_to_seconds,
)

# --- MAIN PROCESSOR CLASS ---


class PlayerStatsProcessor:
    """
    Orchestrates the fetching, processing, and caching of game stats,
    and updates the ProPlayers table incrementally.
    """

    def __init__(
        self,
        use_cache: bool,
        perform_incremental_update: bool = True,
        season_id: str | None = None,
        cache_file: str | None = None,
    ):
        self.use_cache = use_cache
        self.perform_incremental_update = perform_incremental_update
        self.season_id = season_id if season_id else SEASON_ID
        self.cache_file = cache_file if cache_file else GAME_STATS_CACHE

        self.game_cache_internal: defaultdict[int, dict[int, FinalPlayerGameStats]] = (
            defaultdict(dict)
        )
        self.boxscore_map: dict[int, GameBoxscoreResponse] = {}
        self.game_stats_cache_on_disk: dict[str, Any] = {}
        self.game_ids_to_fetch_fresh: list[int] = []
        self.game_ids_from_cache: list[int] = []

    async def process_games(self, game_ids_to_process: list[int]):
        """
        Main orchestrator to fetch, process, and cache game stats.
        This is the primary public method.
        """
        start_time = time.perf_counter()

        # --- 1. Load on-disk cache and partition games ---
        self._load_and_partition_games(game_ids_to_process)
        cached_count = len(self.game_ids_from_cache)
        fresh_count = len(self.game_ids_to_fetch_fresh)

        if fresh_count == 0:
            print(
                f"🔄 Processing {len(game_ids_to_process)} games ({cached_count} from cache)..."
            )
        else:
            print(
                f"🔄 Processing {len(game_ids_to_process)} games ({cached_count} from cache, {fresh_count} fetching fresh)..."
            )

        # --- 2. Fetch all fresh game data ---
        await self._fetch_fresh_game_data()

        # --- 3. Update on-disk cache ---
        self._update_on_disk_cache()

        # --- 4. Write all data (cached + fresh) to DB ---
        self._write_data_to_db()

        print(f"✅ Ingestion complete ({time.perf_counter() - start_time:.2f}s)")

    # --- Private Helper Methods ---

    def _load_and_partition_games(self, game_ids_to_process: list[int]):
        """
        Loads the on-disk cache (if not already loaded in memory) and partitions games into "fresh fetch" vs "load from cache".
        """
        self.game_ids_to_fetch_fresh = []
        self.game_ids_from_cache = []
        self.game_cache_internal = defaultdict(dict)
        self.boxscore_map = {}

        if not self.game_stats_cache_on_disk:
            cache_result = load_data_from_cache(self.cache_file)
            self.game_stats_cache_on_disk = (
                cache_result if isinstance(cache_result, dict) else {}
            )

        if self.use_cache:
            for game_id in game_ids_to_process:
                cached_game = self.game_stats_cache_on_disk.get(str(game_id))
                if cached_game and cached_game.get("status") == "final":
                    self.game_ids_from_cache.append(game_id)
                else:
                    self.game_ids_to_fetch_fresh.append(game_id)
        else:
            self.game_ids_to_fetch_fresh = list(game_ids_to_process)

        # --- Load Cached Games ---
        for game_id in self.game_ids_from_cache:
            cached_data = self.game_stats_cache_on_disk.get(str(game_id))
            if not cached_data:
                continue

            try:
                self.boxscore_map[game_id] = GameBoxscoreResponse(
                    **cached_data["boxscore_raw"]
                )
                for player_id_str, player_stats_dict in cached_data["players"].items():
                    self.game_cache_internal[game_id][int(player_id_str)] = (
                        FinalPlayerGameStats(**player_stats_dict)
                    )
            except Exception as e:
                print(f"⚠️ Cache for game {game_id} corrupted, re-fetching: {e}")
                self.game_ids_to_fetch_fresh.append(game_id)

    async def _fetch_fresh_game_data(self):
        """
        Async function to fetch fresh boxscores, player logs, and merge the data.
        """
        if not self.game_ids_to_fetch_fresh:
            return

        semaphore = asyncio.Semaphore(CONCURRENCY_LIMIT)
        async with httpx.AsyncClient() as client:
            # --- Fetch boxscores ---
            boxscore_tasks = [
                fetch_game_boxscore(client, semaphore, game_id)
                for game_id in self.game_ids_to_fetch_fresh
            ]
            boxscore_results = await asyncio.gather(
                *boxscore_tasks, return_exceptions=True
            )

            player_ids_to_fetch_log: set[int] = set()
            for i, result in enumerate(boxscore_results):
                if isinstance(result, Exception):
                    game_id = self.game_ids_to_fetch_fresh[i]
                    print(
                        f"Warning: Failed to fetch boxscore for game {game_id}: {result}"
                    )
                    continue
                if result is None:
                    continue

                assert isinstance(result, GameBoxscoreResponse)
                self.boxscore_map[result.id] = result

                all_players: list[PlayerStatsFromBoxscore | GoalieStatsFromBoxscore] = (
                    result.playerByGameStats.awayTeam.forwards
                    + result.playerByGameStats.awayTeam.defense
                    + result.playerByGameStats.awayTeam.goalies
                    + result.playerByGameStats.homeTeam.forwards
                    + result.playerByGameStats.homeTeam.defense
                    + result.playerByGameStats.homeTeam.goalies
                )
                for player_stats in all_players:
                    player_ids_to_fetch_log.add(player_stats.playerId)

            # --- PHASE 2: Fetch player logs ---
            player_log_tasks = [
                fetch_player_log(client, semaphore, player_id, season_id=self.season_id)
                for player_id in player_ids_to_fetch_log
            ]
            player_log_results = await asyncio.gather(
                *player_log_tasks, return_exceptions=True
            )

            for log_result in player_log_results:
                if isinstance(log_result, Exception):
                    continue
                if log_result is None:
                    continue

                player_id, log_response = log_result

                for entry in log_response.gameLog:
                    game_id = entry.gameId

                    if game_id in self.game_ids_to_fetch_fresh:
                        final_stats = FinalPlayerGameStats(
                            playerId=player_id,
                            gameId=game_id,
                            teamAbbrev=entry.teamAbbrev,
                            gameDate=entry.gameDate,
                            powerPlayPoints=entry.powerPlayPoints,
                            shorthandedPoints=entry.shorthandedPoints,
                            toi=entry.toi,
                            shifts=entry.shifts,
                            pim=entry.pim,
                        )
                        self.game_cache_internal[game_id][player_id] = final_stats

            # --- PHASE 3: Merge boxscore data ---
            merge_count = 0
            for game_id in self.game_ids_to_fetch_fresh:
                boxscore = self.boxscore_map.get(game_id)
                if not boxscore:
                    continue

                assert isinstance(boxscore, GameBoxscoreResponse)

                all_players_phase3: list[
                    PlayerStatsFromBoxscore | GoalieStatsFromBoxscore
                ] = (
                    boxscore.playerByGameStats.awayTeam.forwards
                    + boxscore.playerByGameStats.awayTeam.defense
                    + boxscore.playerByGameStats.awayTeam.goalies
                    + boxscore.playerByGameStats.homeTeam.forwards
                    + boxscore.playerByGameStats.homeTeam.defense
                    + boxscore.playerByGameStats.homeTeam.goalies
                )

                for player_stats in all_players_phase3:
                    player_id = player_stats.playerId
                    if player_id in self.game_cache_internal[game_id]:
                        entry_to_update = self.game_cache_internal[game_id][player_id]

                        if isinstance(player_stats, PlayerStatsFromBoxscore):
                            merge_skater_stats(entry_to_update, player_stats)
                            merge_count += 1
                        elif isinstance(player_stats, GoalieStatsFromBoxscore):
                            merge_goalie_stats(entry_to_update, player_stats)
                            merge_count += 1

    def _update_on_disk_cache(self):
        """
        Update the on-disk cache (e.g. data/game_stats_cache_<season>.json)
        """
        updated_count = 0
        for game_id in self.game_ids_to_fetch_fresh:
            boxscore = self.boxscore_map.get(game_id)
            if not boxscore:
                continue

            assert isinstance(boxscore, GameBoxscoreResponse)
            status = "final"

            players_dict = {
                str(pid): stats.model_dump()
                for pid, stats in self.game_cache_internal[game_id].items()
            }

            self.game_stats_cache_on_disk[str(game_id)] = {
                "cached_at": datetime.utcnow().isoformat() + "Z",
                "status": status,
                "boxscore_raw": boxscore.model_dump(),
                "players": players_dict,
            }
            updated_count += 1

        if updated_count > 0:
            save_data_to_cache(self.game_stats_cache_on_disk, self.cache_file)

    def _write_data_to_db(self):
        """
        Transform data and write game stats to DB.
        """

        skater_records_to_merge = []
        goalie_records_to_merge = []

        # Lists for *only* new stats
        skater_records_for_incremental_update = []
        goalie_records_for_incremental_update = []

        # --- 1. Transform Pydantic models to SQLModel objects ---
        for game_id, players in self.game_cache_internal.items():
            boxscore = self.boxscore_map.get(game_id)
            if not boxscore:
                print(
                    f"Warning: No boxscore found for game {game_id}. Skipping DB write for this game."
                )
                continue

            for player_id, stats in players.items():
                opponent_abbrev = get_opponent_abbrev(boxscore, stats.teamAbbrev)
                team_name = TEAM_MAP.get(stats.teamAbbrev) or "Unknown"
                opponent_name = TEAM_MAP.get(opponent_abbrev) or "Unknown"

                if stats.position in GOALIE_POSITIONS:
                    # Goalie Record
                    goalie_record = GoalieGameStats(
                        game_id=stats.gameId,
                        player_id=stats.playerId,
                        season=self.season_id,
                        game_date=stats.gameDate,
                        team_abbrev=stats.teamAbbrev,
                        team_name=team_name,
                        opponent_abbrev=opponent_abbrev,
                        opponent_name=opponent_name,
                        player_name=stats.name,
                        jersey_number=stats.sweaterNumber,
                        position="G",
                        saves=stats.saves or 0,
                        save_pct=stats.savePctg or 0.0,
                        goals_against=stats.goalsAgainst or 0,
                        decision=stats.decision,
                        wins=1 if stats.decision == "W" else 0,
                        shutouts=(
                            1
                            if (
                                stats.goalsAgainst == 0
                                and stats.saves
                                and stats.saves > 0
                            )
                            else 0
                        ),
                        ot_losses=1 if stats.decision == "O" else 0,
                        total_fpts=calculate_points_goalie(stats),
                    )
                    goalie_records_to_merge.append(goalie_record)

                    if game_id in self.game_ids_to_fetch_fresh:
                        goalie_records_for_incremental_update.append(goalie_record)
                else:
                    # Skater Record
                    shooting_pct = None
                    if stats.sog > 0:
                        shooting_pct = stats.goals / stats.sog

                    skater_record = PlayerGameStats(
                        game_id=stats.gameId,
                        player_id=stats.playerId,
                        season=self.season_id,
                        game_date=stats.gameDate,
                        team_abbrev=stats.teamAbbrev,
                        team_name=team_name,
                        opponent_abbrev=opponent_abbrev,
                        opponent_name=opponent_name,
                        player_name=stats.name,
                        jersey_number=stats.sweaterNumber,
                        position=stats.position,
                        goals=stats.goals,
                        assists=stats.assists,
                        pp_points=float(stats.powerPlayPoints),
                        sh_points=float(stats.shorthandedPoints),
                        shots=stats.sog,
                        shooting_pct=shooting_pct,
                        blocked_shots=stats.blockedShots,
                        hits=stats.hits,
                        pim=stats.pim,
                        total_fpts=calculate_points_skater(stats),
                        toi_seconds=toi_to_seconds(stats.toi),
                        shifts=stats.shifts,
                    )
                    skater_records_to_merge.append(skater_record)

                    if game_id in self.game_ids_to_fetch_fresh:
                        skater_records_for_incremental_update.append(skater_record)

        # --- 2. & 3. Write stats and update ProPlayers in one transaction ---
        with Session(engine) as session:
            try:
                bulk_merge_data(session, skater_records_to_merge)
                bulk_merge_data(session, goalie_records_to_merge)

                if self.perform_incremental_update:
                    self._update_pro_players_incrementally(
                        session,
                        skater_records_for_incremental_update,
                        goalie_records_for_incremental_update,
                    )

                session.commit()

            except Exception as e:
                print(f"❌ Database commit failed: {e}")
                session.rollback()
                raise

    def _update_pro_players_incrementally(
        self,
        session: Session,
        new_skater_stats: list[PlayerGameStats],
        new_goalie_stats: list[GoalieGameStats],
    ):
        """
        Incrementally updates the ProPlayers table based on new game stats.
        """
        player_ids = {s.player_id for s in new_skater_stats} | {
            g.player_id for g in new_goalie_stats
        }
        if not player_ids:
            return 0

        # Fetch all players to update in one query
        existing_players_list = session.exec(
            select(ProPlayers).where(ProPlayers.player_id.in_(player_ids))
        ).all()
        existing_players_map = {p.player_id: p for p in existing_players_list}

        updated_count = 0

        # Process skaters
        for stat in new_skater_stats:
            player = existing_players_map.get(stat.player_id)
            safe_player_name = stat.player_name or "Unknown"
            if not player:
                player = ProPlayers(
                    player_id=stat.player_id,
                    is_active=True,
                    is_goalie=False,
                    player_name=safe_player_name,
                )
                session.add(player)
                existing_players_map[stat.player_id] = player
                print(f"    - Created new player: {safe_player_name}")

            # Update player info
            player.player_name = safe_player_name
            player.team_abbrev = stat.team_abbrev
            player.position = stat.position
            player.jersey_number = stat.jersey_number

            # Increment seasonal stats
            player.season_games_played = (player.season_games_played or 0) + 1
            player.season_total_fpts = (player.season_total_fpts or 0) + stat.total_fpts
            player.season_goals = (player.season_goals or 0) + stat.goals
            player.season_assists = (player.season_assists or 0) + stat.assists
            player.season_pp_points = (player.season_pp_points or 0) + stat.pp_points
            player.season_sh_points = (player.season_sh_points or 0) + stat.sh_points
            player.season_shots = (player.season_shots or 0) + stat.shots
            player.season_blocked_shots = (
                player.season_blocked_shots or 0
            ) + stat.blocked_shots
            player.season_hits = (player.season_hits or 0) + stat.hits
            player.season_pim = (player.season_pim or 0) + stat.pim
            updated_count += 1

        # Process goalies
        for stat in new_goalie_stats:
            player = existing_players_map.get(stat.player_id)
            safe_player_name = stat.player_name or "Unknown"
            if not player:
                player = ProPlayers(
                    player_id=stat.player_id,
                    is_active=True,
                    is_goalie=True,
                    player_name=safe_player_name,
                )
                session.add(player)
                existing_players_map[stat.player_id] = player
                print(f"    - Created new player: {stat.player_name}")

            # Update player info
            player.team_abbrev = stat.team_abbrev
            player.position = stat.position
            player.jersey_number = stat.jersey_number
            player.is_goalie = True

            # Increment seasonal stats
            player.season_games_played = (player.season_games_played or 0) + 1
            player.season_total_fpts = (player.season_total_fpts or 0) + stat.total_fpts
            player.season_wins = (player.season_wins or 0) + stat.wins
            player.season_shutouts = (player.season_shutouts or 0) + stat.shutouts
            player.season_ot_losses = (player.season_ot_losses or 0) + stat.ot_losses
            player.season_saves = (player.season_saves or 0) + stat.saves
            player.season_goals_against = (
                player.season_goals_against or 0
            ) + stat.goals_against
            updated_count += 1

        print(f"    - Updated {updated_count} player records.")
        return updated_count
