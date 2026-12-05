"""Transactional storage. JSON files remain portable asset manifests/backups."""

import os
import time
import uuid

from sqlalchemy import JSON, Boolean, Float, Integer, String, Text, create_engine, select, update
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


class Base(DeclarativeBase):
    pass


class Document(Base):
    __tablename__ = "documents"
    key: Mapped[str] = mapped_column(String(160), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)
    deleted_at: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)
    updated: Mapped[float] = mapped_column(Float, default=time.time)


class LoRARecord(Base):
    __tablename__ = "loras"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    filename: Mapped[str] = mapped_column(String(400), unique=True)
    family: Mapped[str] = mapped_column(String(40), default="qwen_image_2.1")
    purpose: Mapped[str] = mapped_column(String(30), default="generation")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    deleted_at: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    updated_at: Mapped[float] = mapped_column(Float, default=time.time)


class User(Base):
    __tablename__ = "users"
    name: Mapped[str] = mapped_column(String(80), primary_key=True)
    password: Mapped[str] = mapped_column(Text)


class LoginSession(Base):
    __tablename__ = "login_sessions"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    username: Mapped[str] = mapped_column(String(80))
    expires: Mapped[float] = mapped_column(Float, index=True)


class Task(Base):
    __tablename__ = "tasks"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(80), index=True)
    state: Mapped[str] = mapped_column(String(24), index=True)
    created: Mapped[float] = mapped_column(Float, index=True)
    body: Mapped[dict] = mapped_column(JSON)
    deleted_at: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)


class DeletedRecord(Base):
    __tablename__ = "deleted_records"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    kind: Mapped[str] = mapped_column(String(80), index=True)
    source_id: Mapped[str] = mapped_column(String(160), index=True)
    body: Mapped[dict] = mapped_column(JSON)
    deleted_at: Mapped[float] = mapped_column(Float, index=True)


class ChapterRecord(Base):
    __tablename__ = "chapters"
    deleted_at: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    book_id: Mapped[str] = mapped_column(String(80), index=True)
    project_id: Mapped[str] = mapped_column(String(80), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    source_hash: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    body: Mapped[dict] = mapped_column(JSON)


_engine = None
_sessions = None


def enabled():
    return bool(os.environ.get("DATABASE_URL"))


def engine():
    global _engine, _sessions
    if _engine is None:
        _engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
        _sessions = sessionmaker(_engine, expire_on_commit=False)
    return _engine


def session():
    engine()
    return _sessions.begin()


def get(key):
    if not enabled():
        return None
    with session() as s:
        row = s.get(Document, key)
        return row.value if row and row.deleted_at is None else None


def save(key, value):
    if enabled():
        with session() as s:
            s.merge(Document(key=key, value=value, updated=time.time()))


def task_save(value):
    with session() as s:
        s.merge(
            Task(
                id=value["id"],
                project_id=value["project_id"],
                state=value["state"],
                created=value["created"],
                body=value,
            )
        )


def task_delete(jid):
    with session() as s:
        row = s.get(Task, jid)
        if row is not None:
            row.deleted_at = time.time()
            row.body = {**row.body, "deleted_at": row.deleted_at}


def tasks():
    with session() as s:
        return [
            r.body
            for r in s.scalars(select(Task).where(Task.deleted_at.is_(None)).order_by(Task.created))
        ]


def save_chapters(book_id, rows):
    if not enabled():
        return
    with session() as s:
        s.execute(
            update(ChapterRecord).where(ChapterRecord.book_id == book_id).values(active=False)
        )
        for row in rows:
            s.merge(
                ChapterRecord(
                    id=row["id"],
                    book_id=book_id,
                    project_id=row["project_id"],
                    ordinal=row["number"],
                    source_hash=row["source_hash"],
                    title=row["title"],
                    active=not bool(row.get("deleted_at")),
                    deleted_at=row.get("deleted_at"),
                    body=row,
                )
            )


def get_many(keys):
    if not keys or not enabled():
        return {}
    with session() as s:
        return {
            row.key: row.value for row in s.scalars(select(Document).where(Document.key.in_(keys)))
        }


def archive(kind, source_id, body):
    """Soft-delete business records; referenced assets remain in place."""
    deleted_at = time.time()
    value = {"deleted_at": deleted_at, "record": body}
    if enabled():
        with session() as s:
            s.add(
                DeletedRecord(
                    id=uuid.uuid4().hex,
                    kind=kind,
                    source_id=source_id,
                    body=value,
                    deleted_at=deleted_at,
                )
            )
    else:
        import json
        from pathlib import Path

        from comic_pipeline import settings

        target = Path(settings.DATA_DIR) / "deleted_records"
        target.mkdir(parents=True, exist_ok=True)
        (target / (uuid.uuid4().hex + ".json")).write_text(
            json.dumps({"kind": kind, "source_id": source_id, **value}, ensure_ascii=False),
            encoding="utf-8",
        )
    return deleted_at


def delete_document(key):
    with session() as s:
        row = s.get(Document, key)
        if row is not None:
            row.deleted_at = time.time()
