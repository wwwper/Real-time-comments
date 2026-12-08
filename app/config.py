import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import URL

ROOT = Path(__file__).resolve().parent


def database_url():
    explicit = os.environ.get("DATABASE_URL")
    if explicit:
        return explicit
    return URL.create(
        "postgresql+psycopg",
        username=os.environ.get("WALL_DB_USER", "wall"),
        password=os.environ.get("WALL_DB_PASSWORD", "wall"),
        host=os.environ.get("WALL_DB_HOST", "127.0.0.1"),
        port=int(os.environ.get("WALL_DB_PORT", "5432")),
        database=os.environ.get("WALL_DB_NAME", "wall"),
    )


@dataclass(frozen=True)
class Settings:
    database_url: str | URL = field(default_factory=database_url)
    origin: str = os.environ.get("WALL_ORIGIN", "http://localhost:8000").rstrip("/")
    session_hours: int = int(os.environ.get("WALL_SESSION_HOURS", "12"))
    models: Path = Path(os.environ.get("WALL_MODELS", "models"))

    def __post_init__(self):
        origin = urlsplit(self.origin)
        if (
            origin.scheme not in {"http", "https"}
            or not origin.hostname
            or origin.port == 0
            or origin.username is not None
            or origin.path
            or origin.query
            or origin.fragment
            or not origin.hostname.replace(".", "").replace("-", "").replace(":", "").isalnum()
            or not self.origin.isascii()
        ):
            raise ValueError("WALL_ORIGIN must be an ASCII HTTP(S) origin, such as http://localhost:8000")
        if self.session_hours <= 0:
            raise ValueError("WALL_SESSION_HOURS must be positive")

    @property
    def secure(self):
        return self.origin.startswith("https://")

    @property
    def websocket_origin(self):
        return self.origin.replace("http", "ws", 1)


settings = Settings()
