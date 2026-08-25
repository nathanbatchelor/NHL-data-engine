"""
NHL Data Engine - CLI Entrypoint
High-performance asynchronous data pipeline for official NHL stats, schedules, and rosters.
"""

import argparse
import asyncio
import sys

from rich.console import Console

from src.ingestion import seeders, sync

console = Console()


def cmd_sync(args: argparse.Namespace) -> None:
    """Incremental daily sync for yesterday's games."""
    print("\n>>> Running Incremental Daily Sync...")
    asyncio.run(sync.run_sync_pipeline())


def cmd_seed(args: argparse.Namespace) -> None:
    """Seed historical games, prior season stats, schedules, and active rosters."""
    seasons_count = getattr(args, "seasons", None)

    if args.target == "all":
        sequence = [
            (
                "Historical Season Baseline Stats",
                lambda: seeders.seed_historical_seasons(seasons_count=seasons_count),
                True,
            ),
            ("Past Game Logs (Current Season)", seeders.seed_past_games, True),
            ("Weekly Schedule & Density", seeders.seed_weekly_schedule, True),
            ("Current Active Team Rosters", seeders.seed_active_rosters, True),
        ]
        for label, func, is_async in sequence:
            print(f"\n>>> Seeding {label}...")
            asyncio.run(func()) if is_async else func()
    elif args.target in ("historical-seasons", "prior-season", "history", "seasons"):
        print("\n>>> Seeding Historical Season Baseline Stats...")
        asyncio.run(seeders.seed_historical_seasons(seasons_count=seasons_count))
    elif args.target == "schedule":
        print("\n>>> Seeding Weekly Schedule & Density...")
        asyncio.run(seeders.seed_weekly_schedule())
    elif args.target == "rosters":
        print("\n>>> Seeding Current Active Team Rosters...")
        asyncio.run(seeders.seed_active_rosters())


def cmd_db(args: argparse.Namespace) -> None:
    """Database maintenance utilities."""
    from src.database.database import reset_db

    if args.reset:
        if not args.yes:
            confirm = input(
                "⚠️ This will DROP and RECREATE all tables. All data will be lost! Continue? [y/N]: "
            )
            if confirm.strip().lower() not in ("y", "yes"):
                console.print("[yellow]Database reset aborted.[/yellow]")
                return
        reset_db()
        console.print("[green]✅ All database tables dropped and recreated cleanly.[/green]")
    else:
        console.print(
            "[yellow]No DB action specified. Use 'uv run python main.py db --reset' to recreate tables.[/yellow]"
        )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nhl-data-engine",
        description="NHL Data Engine - Automated ETL, async NHL API ingestion, and SQLite storage.",
    )
    subparsers = parser.add_subparsers(dest="command", help="Available subcommands")

    # --- sync ---
    parser_sync = subparsers.add_parser(
        "sync",
        help="Incremental daily sync for yesterday's games.",
        description="Fetch yesterday's completed NHL game boxscores and update player stats incrementally.",
    )
    parser_sync.set_defaults(func=cmd_sync)

    # --- seed ---
    parser_seed = subparsers.add_parser(
        "seed",
        help="Seed historical games, baseline stats, schedule & rosters.",
        description="Seed database tables (all, historical seasons, schedule, or active rosters).",
    )
    parser_seed.add_argument(
        "target",
        choices=[
            "all",
            "historical-seasons",
            "prior-season",
            "history",
            "seasons",
            "schedule",
            "rosters",
        ],
        default="all",
        nargs="?",
        help="Target data to seed: all, historical-seasons (or prior-season/history), schedule, rosters (default: all)",
    )
    parser_seed.add_argument(
        "-s",
        "--seasons",
        type=int,
        default=None,
        help="Number of historical seasons to seed back from current season (max: 5, default from config: 1).",
    )
    parser_seed.set_defaults(func=cmd_seed)

    # --- db ---
    parser_db = subparsers.add_parser(
        "db",
        help="Database maintenance utilities (drop / recreate).",
        description="Database maintenance utilities (e.g. drop and recreate all tables).",
    )
    parser_db.add_argument(
        "--reset",
        action="store_true",
        help="Drop and recreate all database tables.",
    )
    parser_db.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="Auto-confirm database reset.",
    )
    parser_db.set_defaults(func=cmd_db)

    return parser


def main() -> None:
    parser = build_parser()
    if len(sys.argv) == 1:
        parser.print_help()
        sys.exit(0)

    args = parser.parse_args()
    if hasattr(args, "func"):
        args.func(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
