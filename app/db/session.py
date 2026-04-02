from pathlib import Path

from sqlmodel import Session, SQLModel, create_engine

from app.db import models  # noqa: F401


BASE_DIR = Path(__file__).resolve().parents[2]
DB_PATH = BASE_DIR / "Data" / "price_history.db"
DATABASE_URL = f"sqlite:///{DB_PATH.as_posix()}"

engine = create_engine(DATABASE_URL, echo=False)


def create_db_and_tables() -> None:
    SQLModel.metadata.create_all(engine)


def get_session() -> Session:
    return Session(engine)
