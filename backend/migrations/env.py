from alembic import context

import app.models  # noqa: F401  (registers every table)
from app.database.base import Base
from app.database.session import get_engine


def include_name(name, type_, parent_names):
    """Leave LangGraph's checkpoint tables alone."""
    return type_ != "table" or name in Base.metadata.tables


with get_engine().connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, include_name=include_name)
    with context.begin_transaction():
        context.run_migrations()
