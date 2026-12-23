"""Alembic environment. Always run through pipeline_demo.db.migrate, which passes the open connection."""
from alembic import context

from pipeline_demo.models import Base

context.configure(connection=context.config.attributes["connection"], target_metadata=Base.metadata)
with context.begin_transaction():
    context.run_migrations()
