from alembic import context

from comic_api.database import Base, engine

if context.is_offline_mode():
    raise RuntimeError("Use a live database connection for migrations")
with engine().connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
