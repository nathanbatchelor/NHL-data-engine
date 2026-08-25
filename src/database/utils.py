from typing import Any, cast

from sqlalchemy import insert
from sqlmodel import Session, desc, select

# Import database models
from .models import (
    GoalieGameStats,
    PlayerGameStats,
    ProPlayers,
)

# --- Generic Utilities ---


def clear_table(session: Session, model_class: Any) -> int:
    """
    Deletes all rows from a given table. Returns the number of rows deleted.
    """
    statement = select(model_class)
    results = session.exec(statement).all()

    count = len(results)
    for row in results:
        session.delete(row)

    session.commit()
    return count


def bulk_insert_data(session: Session, data: list[Any]):
    """
    Inserts a list of SQLModel objects into the database in a single session.
    """
    session.add_all(data)
    session.commit()


def bulk_merge_data(session: Session, data: list[Any]) -> int:
    """
    Merges a list of SQLModel objects into the database session using fast SQLite bulk upsert.
    Falls back to individual merge if needed. Does NOT commit the session.
    """
    if not data:
        return 0
    try:
        model_class = data[0].__class__
        dict_records = []
        for item in data:
            d = (
                item.model_dump()
                if hasattr(item, "model_dump")
                else item.__dict__.copy()
            )
            d.pop("_sa_instance_state", None)
            dict_records.append(d)

        session.execute(insert(model_class).prefix_with("OR REPLACE"), dict_records)
        return len(data)
    except Exception:
        merged_count = 0
        for item in data:
            try:
                session.merge(item)
                merged_count += 1
            except Exception:
                pass
            return merged_count


# --- ProPlayers Utilities ---


def get_player_by_nhl_id(session: Session, player_id: int) -> ProPlayers | None:
    """
    Fetches a single player by their NHL ID (player_id).
    """
    statement = select(ProPlayers).where(ProPlayers.player_id == player_id)
    player = session.exec(statement).first()
    return player


def create_or_update_player(session: Session, player_id: int, **kwargs) -> ProPlayers:
    """
    Fetches a player by their NHL ID. If they exist, updates them with
    the provided data. If they don't exist, creates them.
    """
    player = get_player_by_nhl_id(session, player_id)

    if player:
        # Update existing player
        for key, value in kwargs.items():
            if hasattr(player, key):
                setattr(player, key, value)
    else:
        # Create new player
        player = ProPlayers(player_id=player_id, **kwargs)
        session.add(player)

    session.commit()
    session.refresh(player)
    return player


# --- GameStats Utilities ---


def get_player_game_log(session: Session, player_id: int) -> list[PlayerGameStats]:
    """
    Returns all game stats for a single skater, ordered by date.
    """
    statement = (
        select(PlayerGameStats)
        .where(PlayerGameStats.player_id == player_id)
        .order_by(desc(PlayerGameStats.game_date))
    )
    return list(session.exec(statement).all())


def get_goalie_game_log(session: Session, player_id: int) -> list[GoalieGameStats]:
    """
    Returns all game stats for a single goalie, ordered by date.
    """
    statement = (
        select(GoalieGameStats)
        .where(GoalieGameStats.player_id == player_id)
        .order_by(desc(GoalieGameStats.game_date))
    )
    return list(session.exec(statement).all())


def get_all_stats_for_date(
    session: Session, game_date: str
) -> dict[str, list[PlayerGameStats | GoalieGameStats]]:
    """
    Returns all skater and goalie stats for a specific date.
    """
    skater_statement = select(PlayerGameStats).where(
        PlayerGameStats.game_date == game_date
    )
    goalie_statement = select(GoalieGameStats).where(
        GoalieGameStats.game_date == game_date
    )

    skater_stats: list[PlayerGameStats | GoalieGameStats] = cast(
        list[PlayerGameStats | GoalieGameStats],
        list(session.exec(skater_statement).all()),
    )
    goalie_stats: list[PlayerGameStats | GoalieGameStats] = cast(
        list[PlayerGameStats | GoalieGameStats],
        list(session.exec(goalie_statement).all()),
    )

    return {"skaters": skater_stats, "goalies": goalie_stats}
