from __future__ import annotations

import os
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


raw_database_url = os.environ.get("DATABASE_URL")
if not raw_database_url:
    raise RuntimeError("DATABASE_URL is required to run IrtyshDev CRM.")

if raw_database_url.startswith("postgres://"):
    database_url = raw_database_url.replace("postgres://", "postgresql+psycopg://", 1)
elif raw_database_url.startswith("postgresql://"):
    database_url = raw_database_url.replace("postgresql://", "postgresql+psycopg://", 1)
else:
    database_url = raw_database_url

engine = create_engine(
    database_url,
    pool_pre_ping=True,
    pool_recycle=300,
    connect_args={"connect_timeout": 8},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
