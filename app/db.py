"""Database models and session helpers (SQLite via SQLModel)."""

import secrets
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import JSON, Column
from sqlmodel import Field, Session, SQLModel, create_engine

from app.config import get_settings


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_slug() -> str:
    return secrets.token_urlsafe(6).replace("-", "a").replace("_", "b")


class Task(SQLModel, table=True):
    """A browser task someone described; shared via /t/{slug}."""

    id: int | None = Field(default=None, primary_key=True)
    slug: str = Field(default_factory=new_slug, index=True, unique=True)
    title: str
    instructions: str
    start_url: str | None = None
    created_at: datetime = Field(default_factory=utcnow)
    # Replay cache: the agent's actions from the last successful run.
    replay_actions: list | None = Field(default=None, sa_column=Column(JSON))
    replay_run_id: int | None = None


class Run(SQLModel, table=True):
    """One execution of a task."""

    id: int | None = Field(default=None, primary_key=True)
    task_id: int = Field(foreign_key="task.id", index=True)
    # queued | running | waiting_for_user | succeeded | failed | cancelled
    status: str = "queued"
    mode: str = "agent"  # agent | replay
    model: str | None = None
    result: str | None = None
    error: str | None = None
    steps_taken: int = 0
    cost_usd: float | None = None
    created_at: datetime = Field(default_factory=utcnow)
    finished_at: datetime | None = None


class Step(SQLModel, table=True):
    """A human-readable log line for a run."""

    id: int | None = Field(default=None, primary_key=True)
    run_id: int = Field(foreign_key="run.id", index=True)
    index: int
    kind: str = "action"  # action | info | handoff | error | done
    text: str
    url: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


_engine = None


def get_engine():
    global _engine
    if _engine is None:
        url = get_settings().database_url
        if url.startswith("sqlite:///"):
            Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(url, connect_args={"check_same_thread": False})
    return _engine


def init_db() -> None:
    SQLModel.metadata.create_all(get_engine())


def get_session():
    with Session(get_engine()) as session:
        yield session
