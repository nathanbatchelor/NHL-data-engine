"""
src/core/constants.py

Domain-specific static constants for the NHL Data Engine.
Contains immutable domain data such as API URLs, team mappings,
position classifications, and game types.
"""

# --- NHL Official API Endpoints ---
WEB_URL: str = "https://api-web.nhle.com/v1"

# --- Player Positions ---
GOALIE_POSITIONS: set[str] = {"G"}
SKATER_POSITIONS: set[str] = {"C", "L", "R", "D", "LW", "RW"}

# --- Game Types ---
REGULAR_SEASON_GAME_TYPE: int = 2
PLAYOFF_GAME_TYPE: int = 3

# --- Decision Codes ---
WIN_DECISION: str = "W"
LOSS_DECISION: str = "L"
OT_LOSS_DECISION: str = "O"

# --- NHL Teams (32 Active Franchises) ---
NHL_TEAMS: list[str] = [
    "ANA",
    "BOS",
    "BUF",
    "CGY",
    "CAR",
    "CHI",
    "COL",
    "CBJ",
    "DAL",
    "DET",
    "EDM",
    "FLA",
    "LAK",
    "MIN",
    "MTL",
    "NSH",
    "NJD",
    "NYI",
    "NYR",
    "OTT",
    "PHI",
    "PIT",
    "SJS",
    "SEA",
    "STL",
    "TBL",
    "TOR",
    "UTA",
    "VAN",
    "VGK",
    "WSH",
    "WPG",
]

# Team Abbreviation -> Full Franchise Name
TEAM_MAP: dict[str, str] = {
    "ANA": "Anaheim Ducks",
    "BOS": "Boston Bruins",
    "BUF": "Buffalo Sabres",
    "CGY": "Calgary Flames",
    "CAR": "Carolina Hurricanes",
    "CHI": "Chicago Blackhawks",
    "COL": "Colorado Avalanche",
    "CBJ": "Columbus Blue Jackets",
    "DAL": "Dallas Stars",
    "DET": "Detroit Red Wings",
    "EDM": "Edmonton Oilers",
    "FLA": "Florida Panthers",
    "LAK": "Los Angeles Kings",
    "MIN": "Minnesota Wild",
    "MTL": "Montréal Canadiens",
    "NSH": "Nashville Predators",
    "NJD": "New Jersey Devils",
    "NYI": "New York Islanders",
    "NYR": "New York Rangers",
    "OTT": "Ottawa Senators",
    "PHI": "Philadelphia Flyers",
    "PIT": "Pittsburgh Penguins",
    "SJS": "San Jose Sharks",
    "SEA": "Seattle Kraken",
    "STL": "St. Louis Blues",
    "TBL": "Tampa Bay Lightning",
    "TOR": "Toronto Maple Leafs",
    "UTA": "Utah Hockey Club",
    "VAN": "Vancouver Canucks",
    "VGK": "Vegas Golden Knights",
    "WSH": "Washington Capitals",
    "WPG": "Winnipeg Jets",
}

# Reverse mapping: Full Name -> Abbreviation
TEAM_MAP_REVERSE: dict[str, str] = {name: abbr for abbr, name in TEAM_MAP.items()}
