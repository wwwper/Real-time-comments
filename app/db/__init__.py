from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import settings

engine = create_async_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_timeout=3,
    connect_args={"connect_timeout": 3, "options": "-c timezone=UTC -c statement_timeout=5000"},
)
database = async_sessionmaker(engine, expire_on_commit=False)
