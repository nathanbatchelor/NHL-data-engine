# NHL Data Engine 🏒

> High-performance asynchronous data pipeline, automated ETL, and SQLite storage for official NHL statistics, boxscores, schedules, and active rosters.

---

## 🚀 Quickstart Guide

Get up and running in under 2 minutes:

### 1. Prerequisites (Install `uv`)

Make sure you have [`uv`](https://docs.astral.sh/uv/) installed (Python 3.12+ will be automatically downloaded and managed by uv if not already installed):

#### macOS / Linux
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh

# Or on macOS via Homebrew:
brew install uv
```

#### Windows (PowerShell)
```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

# Or on Windows via winget / scoop:
winget install --id=astral-sh.uv -e
# or
scoop install uv
```

---

### 2. Clone & Install Dependencies

```bash
# 1. Clone this repository
git clone <YOUR_REPO_URL>
cd nhl-data-engine

# 2. Install all dependencies into an isolated virtual environment
uv sync
```

---

### 3. Create Configuration

Copy the example configuration file:

```bash
cp config.example.yaml config.yaml
```

Open `config.yaml` to customize any settings (e.g. active season ID, network speed, or custom point weights). Default values work out-of-the-box!

---

### 4. Seed the Database

Populate your database with complete historical stats, schedules, and team rosters:

```bash
# Ingest everything (active season, 1 historical baseline season, schedules, rosters)
uv run python main.py seed all

# Or seed multiple historical seasons (e.g., past 3 seasons)
uv run python main.py seed all -s 3
```

---

### 5. Keep Data Fresh with Daily Sync

Run the incremental sync every morning to fetch newly completed games without re-downloading past history:

```bash
uv run python main.py sync
```

---

## 🛠️ CLI Command Reference

All operations are managed through `main.py`:

| Command | Arguments | Description |
| :--- | :--- | :--- |
| `uv run python main.py seed all` | `[-s SEASONS]` | Seeds historical seasons, active season game logs, schedules, and rosters. |
| `uv run python main.py seed historical-seasons` | `[-s SEASONS]` | Ingests full boxscores and game logs for past seasons (default: 1, max: 5). |
| `uv run python main.py seed schedule` | — | Builds weekly schedule density matrix and opponent lists for all 32 teams. |
| `uv run python main.py seed rosters` | — | Syncs live 32-team active NHL rosters, positions, jersey numbers, and headshots. |
| `uv run python main.py sync` | — | Incremental daily ETL to pull yesterday's completed game boxscores and update season totals. |
| `uv run python main.py db --reset` | `[-y]` | Drops and recreates all database tables cleanly. |

---

## ⚙️ Configuration (`config.yaml`)

`config.yaml` allows you to customize how data is extracted and calculated:

```yaml
# Season & Extraction Settings
league:
  season_id: "20262027"          # Target 8-digit NHL season ID (e.g. "20262027")
  timezone: "US/Eastern"          # Timezone for game dates and week calculations
  historical_seasons_to_seed: 1   # Default past seasons to seed (1 to 5)
  max_historical_seasons: 5       # Max historical seasons limit

# Storage Settings
storage:
  database_file: "data/nhl_stats.db"

# API & Networking Settings
network:
  api_timeout: 10                 # Timeout in seconds for HTTP requests
  concurrency_limit: 50           # Max concurrent asynchronous requests

# Point Multipliers (Used for calculating weighted point totals in total_fpts)
scoring:
  skater:
    goals: 2.0
    assists: 1.0
    pp_points: 0.5
    sh_points: 0.5
    shots: 0.1
    blocked_shots: 0.5
    hits: 0.1
  goalie:
    wins: 4.0
    goals_against: -2.0
    saves: 0.2
    shutouts: 3.0
    ot_losses: 1.0
```

---

## 🗄️ Database Schema

The extracted data is stored in `data/nhl_stats.db` using **SQLModel** / **SQLite**.

```mermaid
erDiagram
    PRO_PLAYERS ||--o{ PLAYER_GAME_STATS : "player_id"
    PRO_PLAYERS ||--o{ GOALIE_GAME_STATS : "player_id"
    TEAM_SCHEDULE {
        int id PK
        string team_abbrev
        string week
        string monday_date
        string sunday_date
        int game_count
        string opponents
    }
    PRO_PLAYERS {
        int player_id PK
        string player_name
        string team_abbrev
        string position
        int jersey_number
        string headshot_url
        boolean is_active
        boolean is_goalie
        int season_games_played
        float season_total_fpts
        int season_goals
        int season_assists
        int season_shots
        int season_hits
        int season_blocked_shots
        int season_pim
        int season_wins
        int season_saves
        int season_goals_against
        int season_shutouts
        float prior_season_avg_fpts
        int prior_season_games_played
    }
    PLAYER_GAME_STATS {
        int game_id PK
        int player_id PK
        string game_date
        string season
        string team_abbrev
        string opponent_abbrev
        string player_name
        string position
        int goals
        int assists
        float pp_points
        float sh_points
        int shots
        float shooting_pct
        int blocked_shots
        int hits
        int pim
        int toi_seconds
        int shifts
        float total_fpts
    }
    GOALIE_GAME_STATS {
        int game_id PK
        int player_id PK
        string game_date
        string season
        string team_abbrev
        string opponent_abbrev
        string player_name
        int saves
        float save_pct
        int goals_against
        string decision
        int wins
        int shutouts
        int ot_losses
        float total_fpts
    }
```

---

## 💻 Querying the Extracted Data

You can easily query the SQLite database directly using Python, pandas, SQLModel, or any SQLite viewer (e.g., [DB Browser for SQLite](https://sqlitebrowser.org/)).

### Example 1: Loading Stats into Pandas

```python
import sqlite3
import pandas as pd

conn = sqlite3.connect("data/nhl_stats.db")

# Top 10 skaters by goals
df_skaters = pd.read_sql_query(
    """
    SELECT player_name, team_abbrev, position, season_games_played, season_goals, season_assists, season_total_fpts
    FROM pro_players
    WHERE is_goalie = 0
    ORDER BY season_goals DESC
    LIMIT 10
    """,
    conn,
)
print(df_skaters)

# Game log analysis for Connor McDavid
df_log = pd.read_sql_query(
    """
    SELECT game_date, opponent_abbrev, goals, assists, shots, toi_seconds / 60 as toi_min, total_fpts
    FROM player_game_stats
    WHERE player_name LIKE '%McDavid%'
    ORDER BY game_date DESC
    """,
    conn,
)
print(df_log.head(10))
```

### Example 2: Using the Built-In Python Models & Database Utils

```python
from sqlmodel import Session, select
from src.database.database import engine
from src.database.models import ProPlayers, PlayerGameStats
from src.database.utils import get_player_game_log

with Session(engine) as session:
    # Fetch active goalies
    goalies = session.exec(
        select(ProPlayers).where(ProPlayers.is_goalie == True, ProPlayers.is_active == True)
    ).all()
    
    for g in goalies[:5]:
        print(f"{g.player_name} ({g.team_abbrev}): {g.season_wins} Wins, {g.season_saves} Saves")
```

---

## 📁 Repository Structure

```
nhl-data-engine/
├── config.example.yaml        # Configuration template
├── config.yaml                # Active configuration (ignored by git)
├── data/                      # Local SQLite database & cache files (data/nhl_stats.db)
├── src/                       # Data pipeline source code
│   ├── api/                   # Async NHL API client, endpoints, and batch fetchers
│   ├── core/                  # Configuration loaders, scoring weights, team maps
│   ├── database/              # SQLModel schema definitions, database connection & utils
│   ├── ingestion/             # Historical seeders & daily incremental sync pipeline
│   └── utils/                 # Date helpers & console table formatters
├── tests/                     # Unit test suite
├── pyproject.toml             # Dependencies & packaging (managed with uv)
├── main.py                    # CLI entrypoint (seed, sync, db)
└── README.md                  # Project documentation
```

---

## 🧪 Testing

Run the automated test suite with pytest:

```bash
uv run pytest
```

Lint with Ruff:

```bash
uv run ruff check .
```

---

## 🤝 Contributing & License

Feel free to open issues or fork this repository to add custom stats, advanced NHL edge data, or scrapers. MIT License.
