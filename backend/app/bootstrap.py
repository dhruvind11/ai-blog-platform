"""Prepares the database: `python -m app.bootstrap`. Safe to run repeatedly."""

from pathlib import Path

from alembic import command
from alembic.config import Config

from app.database.session import session_scope
from app.graph.checkpointer import close_checkpointer, get_checkpointer
from app.services import platform_catalog, provider_service


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    command.upgrade(config, "head")
    get_checkpointer().setup()  # LangGraph creates and migrates its own tables
    with session_scope() as db:
        platform_catalog.seed(db)
        provider_service.seed(db)
    close_checkpointer()
    print("Database is ready.")


if __name__ == "__main__":
    main()
