"""
src/ingestion/seeders.py

Database seeders for NHL master records:
- seed_pro_players: Master player list and current season totals
- seed_past_games: Historical game logs for the active season
- seed_historical_seasons: Prior seasons baseline stats and multi-season records
- seed_weekly_schedule: Weekly schedule breakdown and matchup density
- seed_active_rosters: Live 32-team active roster sync
"""

import time
from collections import defaultdict
from datetime import datetime

import pytz
from sqlmodel import Session, func, select, text

from src.api.nhl_api_utils import (
    fetch_all_team_rosters,
    get_schedule,
    get_schedule_for_season,
)
from src.api.player_stats_fetcher import PlayerStatsProcessor
from src.core.config import (
    HISTORICAL_SEASONS_TO_SEED,
    MAX_HISTORICAL_SEASONS,
    PRIOR_SEASON_ID,
    SEASON_ID,
    TIMEZONE,
    get_historical_season_ids,
)
from src.database.database import engine, init_db
from src.database.models import (
    GoalieGameStats,
    PlayerGameStats,
    ProPlayers,
    TeamSchedule,
)
from src.database.utils import bulk_insert_data, clear_table
from src.utils.date_utils import get_iso_week, get_week_dates

# --- 1. Pro Players Master Seeder ---


def get_latest_skater_info(session: Session) -> dict[int, dict]:
    latest_game_subquery = (
        select(
            PlayerGameStats.player_id,
            func.max(PlayerGameStats.game_date).label("latest_date"),
        )
        .where(PlayerGameStats.season.in_([SEASON_ID, PRIOR_SEASON_ID]))
        .group_by(PlayerGameStats.player_id)
        .subquery()
    )
    statement = (
        select(PlayerGameStats)
        .join(
            latest_game_subquery,
            (PlayerGameStats.player_id == latest_game_subquery.c.player_id)
            & (PlayerGameStats.game_date == latest_game_subquery.c.latest_date),
        )
        .where(PlayerGameStats.season.in_([SEASON_ID, PRIOR_SEASON_ID]))
    )
    results = session.exec(statement).all()
    return {
        stat.player_id: {
            "player_name": stat.player_name,
            "team_abbrev": stat.team_abbrev,
            "position": stat.position,
            "jersey_number": stat.jersey_number,
            "is_goalie": False,
        }
        for stat in results
    }


def get_latest_goalie_info(session: Session) -> dict[int, dict]:
    latest_game_subquery = (
        select(
            GoalieGameStats.player_id,
            func.max(GoalieGameStats.game_date).label("latest_date"),
        )
        .where(GoalieGameStats.season.in_([SEASON_ID, PRIOR_SEASON_ID]))
        .group_by(GoalieGameStats.player_id)
        .subquery()
    )
    statement = (
        select(GoalieGameStats)
        .join(
            latest_game_subquery,
            (GoalieGameStats.player_id == latest_game_subquery.c.player_id)
            & (GoalieGameStats.game_date == latest_game_subquery.c.latest_date),
        )
        .where(GoalieGameStats.season.in_([SEASON_ID, PRIOR_SEASON_ID]))
    )
    results = session.exec(statement).all()
    return {
        stat.player_id: {
            "player_name": stat.player_name,
            "team_abbrev": stat.team_abbrev,
            "position": "G",
            "jersey_number": stat.jersey_number,
            "is_goalie": True,
        }
        for stat in results
    }


def calculate_season_totals(session: Session, player_id: int, is_goalie: bool) -> dict:
    if is_goalie:
        statement = select(GoalieGameStats).where(
            GoalieGameStats.player_id == player_id, GoalieGameStats.season == SEASON_ID
        )
        games = session.exec(statement).all()
        return {
            "season_games_played": len(games),
            "season_total_fpts": sum(g.total_fpts for g in games),
            "season_wins": sum(g.wins for g in games),
            "season_shutouts": sum(g.shutouts for g in games),
            "season_ot_losses": sum(g.ot_losses for g in games),
            "season_saves": sum(g.saves for g in games),
            "season_goals_against": sum(g.goals_against for g in games),
        }
    else:
        statement = select(PlayerGameStats).where(
            PlayerGameStats.player_id == player_id, PlayerGameStats.season == SEASON_ID
        )
        games = session.exec(statement).all()
        return {
            "season_games_played": len(games),
            "season_total_fpts": sum(g.total_fpts for g in games),
            "season_goals": sum(g.goals for g in games),
            "season_assists": sum(g.assists for g in games),
            "season_pp_points": sum(g.pp_points for g in games),
            "season_sh_points": sum(g.sh_points for g in games),
            "season_shots": sum(g.shots for g in games),
            "season_blocked_shots": sum(g.blocked_shots for g in games),
            "season_hits": sum(g.hits for g in games),
            "season_pim": sum(g.pim for g in games),
        }


def seed_pro_players():
    """Populates or updates the master pro_players table."""
    init_db()
    with Session(engine) as session:
        skater_info = get_latest_skater_info(session)
        goalie_info = get_latest_goalie_info(session)
        all_players = {**skater_info, **goalie_info}

        created = 0
        updated = 0

        for player_id, info in all_players.items():
            existing = session.exec(
                select(ProPlayers).where(ProPlayers.player_id == player_id)
            ).first()
            totals = calculate_season_totals(session, player_id, info["is_goalie"])

            if existing:
                existing.player_name = info["player_name"]
                existing.team_abbrev = info["team_abbrev"]
                existing.position = info["position"]
                existing.jersey_number = info["jersey_number"]
                existing.is_active = True
                for k, v in totals.items():
                    setattr(existing, k, v)
                updated += 1
            else:
                new_player = ProPlayers(
                    player_id=player_id,
                    player_name=info["player_name"],
                    team_abbrev=info["team_abbrev"],
                    position=info["position"],
                    jersey_number=info["jersey_number"],
                    is_active=True,
                    **totals,
                )
                session.add(new_player)
                created += 1

            if (created + updated) % 100 == 0:
                session.commit()

        session.commit()
        print(
            f"✅ Pro players synced: {created} created, {updated} updated (total: {len(all_players)})."
        )


# --- 2. Past Games Seeder ---


async def seed_past_games():
    """Seeds historical games from the active season."""
    start_time = time.perf_counter()
    init_db()

    tz = pytz.timezone(TIMEZONE)
    today_local_date = datetime.now(tz).date()

    schedule_by_id = await get_schedule(force_refresh=True)
    if not schedule_by_id:
        print("❌ Error: No schedule data returned from NHL API.")
        return

    past_games_to_sort = []
    for game_id_str, game_data in schedule_by_id.items():
        try:
            game_utc = datetime.fromisoformat(game_data["date"].replace("Z", "+00:00"))
            game_local = game_utc.astimezone(tz).date()
            if game_local < today_local_date:
                past_games_to_sort.append((game_local, int(game_id_str)))
        except Exception:
            continue

    past_games_to_sort.sort(key=lambda x: x[0])
    past_game_ids = [gid for _, gid in past_games_to_sort]

    if past_game_ids:
        processor = PlayerStatsProcessor(
            use_cache=False, perform_incremental_update=False
        )
        await processor.process_games(game_ids_to_process=past_game_ids)

    seed_pro_players()
    print(f"✅ Past games seeded in {time.perf_counter() - start_time:.2f}s.")


# --- 3. Historical Seasons Seeder ---


async def seed_historical_seasons(seasons_count: int | None = None):
    """
    Seeds historical season stats to establish baseline data and deep historical records.
    `seasons_count` determines how many prior seasons to seed (1 to MAX_HISTORICAL_SEASONS).
    """
    start_time = time.perf_counter()
    init_db()

    count = seasons_count if seasons_count is not None else HISTORICAL_SEASONS_TO_SEED
    count = max(count, 1)
    if count > MAX_HISTORICAL_SEASONS:
        print(
            f"⚠️ Requested {count} seasons exceeds maximum ({MAX_HISTORICAL_SEASONS}). Capping at {MAX_HISTORICAL_SEASONS}."
        )
        count = MAX_HISTORICAL_SEASONS

    target_seasons = get_historical_season_ids(SEASON_ID, count)
    print(
        f"ℹ️ Seeding {len(target_seasons)} historical season(s): {', '.join(target_seasons)}"
    )

    for season_id in target_seasons:
        print(f"\n>>> Ingesting Season {season_id}...")
        schedule = await get_schedule_for_season(season_id)
        if not schedule:
            print(f"❌ Error: Could not fetch schedule for season {season_id}.")
            continue

        all_game_ids = [int(g["game_id"]) for g in schedule.values()]
        print(f"ℹ️ Found {len(all_game_ids)} games for season {season_id}.")

        cache_file = f"data/game_stats_cache_{season_id}.json"
        processor = PlayerStatsProcessor(
            use_cache=True,
            perform_incremental_update=False,
            season_id=season_id,
            cache_file=cache_file,
        )
        chunk_size = 100
        for i in range(0, len(all_game_ids), chunk_size):
            chunk = all_game_ids[i : i + chunk_size]
            await processor.process_games(chunk)

    seed_pro_players()

    # Calculate immediate prior season averages
    immediate_prior = target_seasons[0]
    with Session(engine) as session:
        # Skater averages
        sql_skaters = text(
            f"SELECT player_id, COUNT(game_id) as gp, AVG(total_fpts) as avg_fpts "
            f"FROM player_game_stats WHERE season = '{immediate_prior}' GROUP BY player_id"
        )
        for row in session.exec(sql_skaters).all():
            player = session.get(ProPlayers, row.player_id)
            if player:
                player.prior_season_games_played = row.gp
                player.prior_season_avg_fpts = row.avg_fpts
                session.add(player)

        # Goalie averages
        sql_goalies = text(
            f"SELECT player_id, COUNT(game_id) as gp, AVG(total_fpts) as avg_fpts "
            f"FROM goalie_game_stats WHERE season = '{immediate_prior}' GROUP BY player_id"
        )
        for row in session.exec(sql_goalies).all():
            player = session.get(ProPlayers, row.player_id)
            if player:
                player.prior_season_games_played = row.gp
                player.prior_season_avg_fpts = row.avg_fpts
                session.add(player)

        session.commit()

    print(
        f"\n✅ Historical season(s) ({', '.join(target_seasons)}) seeded in {time.perf_counter() - start_time:.2f}s."
    )


# Alias for backward compatibility
seed_prior_season = seed_historical_seasons


# --- 4. Weekly Schedule Seeder ---


async def seed_weekly_schedule(force_refresh: bool = False):
    """Parses full schedule into weekly matchup counts by team."""
    schedule = await get_schedule(force_refresh=force_refresh)
    if not schedule:
        print("Error: Could not get schedule.")
        return

    team_week_data = defaultdict(
        lambda: defaultdict(lambda: {"count": 0, "opponents": []})
    )
    for game_id, game_data in schedule.items():
        year, week = get_iso_week(game_data["date"])
        week_key = f"{year}-W{week:02d}"
        home = game_data["home_abbrev"]
        away = game_data["away_abbrev"]

        team_week_data[home][week_key]["count"] += 1
        team_week_data[home][week_key]["opponents"].append(f"vs {away}")
        team_week_data[away][week_key]["count"] += 1
        team_week_data[away][week_key]["opponents"].append(f"@ {home}")

    schedule_objects = []
    for team in sorted(team_week_data.keys()):
        for week_key, week_data in sorted(team_week_data[team].items()):
            year, week_num = week_key.split("-W")
            mon, sun = get_week_dates(int(year), int(week_num))
            opps = ", ".join(week_data["opponents"])
            schedule_objects.append(
                TeamSchedule(
                    team_abbrev=team,
                    week=week_key,
                    monday_date=mon,
                    sunday_date=sun,
                    game_count=week_data["count"],
                    opponents=opps,
                )
            )

    with Session(engine) as session:
        clear_table(session, TeamSchedule)
        bulk_insert_data(session, schedule_objects)

    print(f"✅ Weekly schedule saved ({len(schedule_objects)} entries).")


# --- 5. Active Team Rosters Seeder ---


async def seed_active_rosters():
    """
    Fetches and syncs active rosters for all 32 NHL teams directly from the NHL API.
    Updates each player's current team, position, jersey number, headshot URL, and active status
    without fetching any games.
    """
    start_time = time.perf_counter()
    init_db()
    print("Fetching active NHL team rosters...")

    roster_results = await fetch_all_team_rosters()

    with Session(engine) as session:
        created = 0
        updated = 0

        for result in roster_results:
            team_abbrev = result["team"]
            roster_data = result.get("data", {})

            categories = [
                ("forwards", False),
                ("defensemen", False),
                ("goalies", True),
            ]

            for category_name, is_goalie in categories:
                players_list = roster_data.get(category_name, [])
                for p in players_list:
                    player_id = p.get("id")
                    if not player_id:
                        continue

                    first_obj = p.get("firstName", {})
                    first_name = (
                        first_obj.get("default", "")
                        if isinstance(first_obj, dict)
                        else str(first_obj or "")
                    )

                    last_obj = p.get("lastName", {})
                    last_name = (
                        last_obj.get("default", "")
                        if isinstance(last_obj, dict)
                        else str(last_obj or "")
                    )

                    player_name = f"{first_name} {last_name}".strip()
                    headshot_url = p.get("headshot")
                    jersey_number = p.get("sweaterNumber")
                    pos_code = p.get("positionCode") or ("G" if is_goalie else "F")

                    existing = session.exec(
                        select(ProPlayers).where(ProPlayers.player_id == player_id)
                    ).first()

                    if existing:
                        if player_name:
                            existing.player_name = player_name
                        existing.team_abbrev = team_abbrev
                        existing.position = pos_code
                        if jersey_number is not None:
                            existing.jersey_number = jersey_number
                        if headshot_url:
                            existing.headshot_url = headshot_url
                        existing.is_active = True
                        existing.is_goalie = is_goalie
                        updated += 1
                    else:
                        new_player = ProPlayers(
                            player_id=player_id,
                            player_name=player_name or f"Player {player_id}",
                            team_abbrev=team_abbrev,
                            position=pos_code,
                            jersey_number=jersey_number,
                            headshot_url=headshot_url,
                            is_active=True,
                            is_goalie=is_goalie,
                        )
                        session.add(new_player)
                        created += 1

        session.commit()
        print(
            f"✅ Active rosters synced: {created} new players created, {updated} updated across 32 NHL teams ({time.perf_counter() - start_time:.2f}s)."
        )
