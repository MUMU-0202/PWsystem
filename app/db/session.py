import sqlite3
from pathlib import Path

from sqlmodel import Session, SQLModel, create_engine

from app.db import models  # noqa: F401


BASE_DIR = Path(__file__).resolve().parents[2]
DB_PATH = BASE_DIR / "Data" / "price_history.db"
DATABASE_URL = f"sqlite:///{DB_PATH.as_posix()}"

engine = create_engine(DATABASE_URL, echo=False)


def _ensure_sqlite_columns() -> None:
    if not DB_PATH.exists():
        return

    required_columns = {
        "pw_snapshot": {
            "market_low_group": "TEXT",
            "low_group": "TEXT",
            "best_group": "TEXT",
            "top10_price_min": "REAL",
            "top10_price_max": "REAL",
        },
        "operation_tracking_record": {
            "source_type": "TEXT DEFAULT 'excel'",
        },
        "operation_tracking_link": {
            "source_type": "TEXT DEFAULT 'excel'",
        },
        "operation_tracking_raw_row": {
            "source_type": "TEXT DEFAULT 'excel'",
        }
    }

    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        for table_name, columns in required_columns.items():
            existing_columns = {
                row[1] for row in cursor.execute(f"PRAGMA table_info({table_name})").fetchall()
            }
            for column_name, column_type in columns.items():
                if column_name in existing_columns:
                    continue
                cursor.execute(
                    f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}"
                )
        conn.commit()


def create_db_and_tables() -> None:
    SQLModel.metadata.create_all(engine)
    _ensure_sqlite_columns()


def get_session() -> Session:
    return Session(engine)
