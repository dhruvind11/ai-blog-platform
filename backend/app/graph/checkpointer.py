from functools import lru_cache

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.core.config import get_settings


@lru_cache
def get_checkpointer() -> PostgresSaver:
    pool = ConnectionPool(
        get_settings().psycopg_url,
        min_size=1,
        max_size=5,
        open=True,
        check=ConnectionPool.check_connection,
        kwargs={"autocommit": True, "prepare_threshold": None, "row_factory": dict_row},
    )
    return PostgresSaver(pool)


def close_checkpointer() -> None:
    if get_checkpointer.cache_info().currsize:
        get_checkpointer().conn.close()
        get_checkpointer.cache_clear()
