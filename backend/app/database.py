from collections.abc import Generator

from fastapi import HTTPException
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


database_url = get_settings().DATABASE_URL
database_url_value = (
    database_url.get_secret_value().strip()
    if database_url is not None
    else None
)
engine: Engine | None = (
    create_engine(database_url_value, pool_pre_ping=True)
    if database_url_value
    else None
)

SessionLocal = (
    sessionmaker(bind=engine, autoflush=False, autocommit=False)
    if engine is not None
    else None
)


def get_db() -> Generator[Session, None, None]:
    if SessionLocal is None:
        raise HTTPException(
            status_code=503,
            detail="The database is not configured.",
        )

    with SessionLocal() as session:
        yield session
