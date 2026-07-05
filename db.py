"""Centralized database access module for PRF accident analysis."""
import os
from sqlalchemy import create_engine, text
import pandas as pd

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://prf_user:prf_password@localhost:5432/prf_db",
)

_engine = None


def get_engine():
    global _engine
    if _engine is None:
        _engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    return _engine


def run_query(sql: str) -> pd.DataFrame:
    with get_engine().connect() as conn:
        return pd.read_sql(text(sql), conn)


def execute_sql(sql: str):
    with get_engine().begin() as conn:
        conn.execute(text(sql))
