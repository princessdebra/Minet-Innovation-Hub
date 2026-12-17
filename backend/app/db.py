"""Database connection (PostgreSQL). Settings come from backend/.env (see .env.example)."""
import os
from urllib.parse import quote_plus

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

load_dotenv()


def _cfg() -> dict:
    return {
        "host": os.getenv("DB_HOST", "127.0.0.1"),
        "port": os.getenv("DB_PORT", "5432"),
        "user": os.getenv("DB_USER", "minet"),
        "password": os.getenv("DB_PASSWORD", ""),
        "name": os.getenv("DB_NAME", "innovation_hub"),
    }


def server_url() -> str:
    """The server itself (its maintenance database), for creating the application database."""
    c = _cfg()
    return f"postgresql+psycopg://{c['user']}:{quote_plus(c['password'])}@{c['host']}:{c['port']}/postgres"


def database_url() -> str:
    c = _cfg()
    return (
        f"postgresql+psycopg://{c['user']}:{quote_plus(c['password'])}"
        f"@{c['host']}:{c['port']}/{c['name']}"
    )


def database_name() -> str:
    return _cfg()["name"]


class Base(DeclarativeBase):
    pass


engine = create_engine(database_url(), pool_pre_ping=True, pool_recycle=1800)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
