from sqlmodel import Session, SQLModel, create_engine, select

from src.api.helpers import (
    calculate_points_goalie,
    calculate_points_skater,
    toi_to_seconds,
)
from src.api.models import FinalPlayerGameStats
from src.core.config import (
    GOALIE_FPTS_WEIGHTS,
    SKATER_FPTS_WEIGHTS,
    get_historical_season_ids,
    get_prior_season_id,
)
from src.database.models import (
    GoalieGameStats,
    PlayerGameStats,
    ProPlayers,
    TeamSchedule,
)
from src.database.utils import (
    clear_table,
    get_all_stats_for_date,
    get_goalie_game_log,
    get_player_by_nhl_id,
    get_player_game_log,
)
from src.utils.date_utils import get_iso_week, get_week_dates


def test_season_id_helpers():
    assert get_prior_season_id("20262027") == "20252026"
    assert get_prior_season_id("20242025") == "20232024"

    history = get_historical_season_ids("20262027", 3)
    assert history == ["20252026", "20242025", "20232024"]


def test_toi_to_seconds():
    assert toi_to_seconds("21:30") == 21 * 60 + 30
    assert toi_to_seconds("00:45") == 45
    assert toi_to_seconds("invalid") == 0


def test_points_calculation_skater():
    stats = FinalPlayerGameStats(
        playerId=8478402,
        gameId=2026020001,
        teamAbbrev="EDM",
        gameDate="2026-10-10",
        goals=2,
        assists=1,
        powerPlayPoints=1,
        shorthandedPoints=0,
        sog=5,
        blockedShots=1,
        hits=2,
    )
    # 2*2.0 + 1*1.0 + 1*0.5 + 0 + 5*0.1 + 1*0.5 + 2*0.1 = 4.0 + 1.0 + 0.5 + 0.5 + 0.5 + 0.2 = 6.7
    pts = calculate_points_skater(stats)
    expected = round(
        2 * SKATER_FPTS_WEIGHTS["goals"]
        + 1 * SKATER_FPTS_WEIGHTS["assists"]
        + 1 * SKATER_FPTS_WEIGHTS["pp_points"]
        + 5 * SKATER_FPTS_WEIGHTS["shots"]
        + 1 * SKATER_FPTS_WEIGHTS["blocked_shots"]
        + 2 * SKATER_FPTS_WEIGHTS["hits"],
        2,
    )
    assert pts == expected


def test_points_calculation_goalie():
    stats = FinalPlayerGameStats(
        playerId=8476883,
        gameId=2026020002,
        teamAbbrev="TBL",
        gameDate="2026-10-10",
        saves=30,
        savePctg=0.968,
        goalsAgainst=1,
        decision="W",
    )
    pts = calculate_points_goalie(stats)
    expected = round(
        1 * GOALIE_FPTS_WEIGHTS["wins"]
        + 1 * GOALIE_FPTS_WEIGHTS["goals_against"]
        + 30 * GOALIE_FPTS_WEIGHTS["saves"],
        2,
    )
    assert pts == expected


def test_date_utils():
    year, week = get_iso_week("2026-10-14T23:00:00Z")
    assert year == 2026
    assert isinstance(week, int)

    mon, sun = get_week_dates(2026, 42)
    assert isinstance(mon, str)
    assert isinstance(sun, str)
    assert mon <= sun


def test_database_models_and_operations(tmp_path):
    test_db_file = tmp_path / "test_nhl.db"
    engine = create_engine(f"sqlite:///{test_db_file}")
    SQLModel.metadata.create_all(engine)

    with Session(engine) as session:
        # 1. Test ProPlayers
        player = ProPlayers(
            player_id=8478402,
            player_name="Connor McDavid",
            team_abbrev="EDM",
            position="C",
            jersey_number=97,
            is_active=True,
            is_goalie=False,
            season_goals=30,
            season_assists=70,
        )
        session.add(player)
        session.commit()

        fetched = get_player_by_nhl_id(session, 8478402)
        assert fetched is not None
        assert fetched.player_name == "Connor McDavid"
        assert fetched.team_abbrev == "EDM"

        # 2. Test PlayerGameStats
        skater_game = PlayerGameStats(
            game_id=2026020001,
            player_id=8478402,
            game_date="2026-10-10",
            season="20262027",
            team_abbrev="EDM",
            team_name="Edmonton Oilers",
            opponent_abbrev="CGY",
            opponent_name="Calgary Flames",
            player_name="Connor McDavid",
            goals=1,
            assists=2,
            shots=4,
            pim=2,
            total_fpts=5.4,
        )
        session.add(skater_game)
        session.commit()

        log = get_player_game_log(session, 8478402)
        assert len(log) == 1
        assert log[0].opponent_abbrev == "CGY"
        assert log[0].pim == 2

        # 3. Test GoalieGameStats
        goalie_game = GoalieGameStats(
            game_id=2026020002,
            player_id=8476883,
            game_date="2026-10-10",
            season="20262027",
            team_abbrev="TBL",
            team_name="Tampa Bay Lightning",
            opponent_abbrev="FLA",
            opponent_name="Florida Panthers",
            player_name="Andrei Vasilevskiy",
            saves=28,
            goals_against=2,
            decision="W",
            wins=1,
            total_fpts=5.6,
        )
        session.add(goalie_game)
        session.commit()

        goalie_log = get_goalie_game_log(session, 8476883)
        assert len(goalie_log) == 1
        assert goalie_log[0].wins == 1

        # 4. Test TeamSchedule
        sched = TeamSchedule(
            team_abbrev="TOR",
            week="2026-W41",
            monday_date="2026-10-05",
            sunday_date="2026-10-11",
            game_count=3,
            opponents="vs MTL, @ BOS, vs OTT",
        )
        session.add(sched)
        session.commit()

        # 5. Test get_all_stats_for_date
        all_stats = get_all_stats_for_date(session, "2026-10-10")
        assert len(all_stats["skaters"]) == 1
        assert len(all_stats["goalies"]) == 1

        # 6. Test clear_table
        deleted = clear_table(session, TeamSchedule)
        assert deleted == 1
        assert session.exec(select(TeamSchedule)).all() == []
