import asyncio

from alembic import context

from app.db import engine
from app.db.schema import metadata
from app.run import select_event_loop


def migrate(connection):
    context.configure(connection=connection, target_metadata=metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run():
    async with engine.connect() as connection:
        await connection.run_sync(migrate)
    await engine.dispose()


if context.is_offline_mode():
    raise RuntimeError("Run migrations against PostgreSQL.")
select_event_loop()
asyncio.run(run())
