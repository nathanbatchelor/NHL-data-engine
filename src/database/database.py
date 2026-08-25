"""
This is the central file for all database models and connection logic.
"""

from sqlmodel import SQLModel, create_engine

import src.database.models  # noqa: F401
from src.core.config import DATABASE_PATH

# --- Database Setup ---

sqlite_url = f"sqlite:///{DATABASE_PATH}"
engine = create_engine(sqlite_url)


# --- Initialization Function ---


def init_db():
    """Creates the database file and all tables if they don't exist."""
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    SQLModel.metadata.create_all(engine)
    # Ensure newly added columns exist in existing SQLite databases
    with engine.connect() as conn:
        try:
            cursor = conn.exec_driver_sql("PRAGMA table_info(pro_players)")
            cols = [row[1] for row in cursor.fetchall()]
            if cols and "headshot_url" not in cols:
                conn.exec_driver_sql("ALTER TABLE pro_players ADD COLUMN headshot_url VARCHAR")
                conn.commit()
        except Exception:
            pass


def reset_db():
    """Drops and recreates all database tables."""
    SQLModel.metadata.drop_all(engine)
    init_db()
    print("✅ All database tables dropped and recreated cleanly.")


if __name__ == "__main__":
    init_db()
