FROM python:3.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /bin/uv

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /opt/wall
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY scripts/fetch_model.py scripts/fetch_model.py
RUN python scripts/fetch_model.py /opt/wall/models
COPY docs/model/ docs/model/
COPY app/ app/
COPY alembic.ini ./
COPY migrations/ migrations/

ENV WALL_MODELS=/opt/wall/models
USER 10001:10001
EXPOSE 8000
CMD [".venv/bin/python", "-m", "app.run"]
