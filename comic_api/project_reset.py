"""Explicit fresh generation: clear this project's derived records and unshared files."""

import copy
import shutil
from pathlib import Path

from sqlalchemy import delete, select

from comic_api import database as db
from comic_api import task_queue
from comic_pipeline import settings
from comic_pipeline.models import Project


def reset_generated(project):
    if project.book_id:
        raise ValueError("请打开整部作品后再清空重跑")
    ids = {project.id, *(row["project_id"] for row in project.chapters)}
    roots = [Path(settings.DATA_DIR).resolve(), Path(settings.OUTPUT_ROOT).resolve()]
    state_ids = set()
    candidates = set()
    protected = set()

    def collect(value, target, key=""):
        if key in ("face_source", "pose_source", "top_source", "source_filename", "novel_text"):
            return
        if isinstance(value, dict):
            for k, v in value.items():
                collect(v, target, k)
        elif isinstance(value, list):
            for v in value:
                collect(v, target, key)
        elif isinstance(value, str) and len(value) < 4096:
            for root in roots:
                if value.startswith(str(root)):
                    path = Path(value).resolve()
                    if path != root and path.is_relative_to(root):
                        target.add(path)

    with db.session() as session:
        documents = list(session.scalars(select(db.Document)))
        for record in documents:
            owner = record.key.split(":", 1)[-1]
            collect(record.value, candidates if owner in ids else protected)
            if owner in ids and record.key.startswith("library:"):
                for character in record.value.get("characters", {}).values():
                    for asset in character.get("states", []):
                        state_ids.add(asset["id"])
                        state_ids.update(asset.get("legacy_ids", []))
        # Manual input references are retained even if other generated fields point to them.
        for record in documents:
            if record.key.startswith("project:"):
                for character in record.value.get("characters", []):
                    for field in ("face_source", "pose_source", "top_source"):
                        value = character.get(field)
                        if value:
                            protected.add(Path(value).resolve())
        for pid in ids:
            if pid != project.id:
                session.execute(delete(db.Document).where(db.Document.key == "project:" + pid))
            session.execute(delete(db.Document).where(db.Document.key == "library:" + pid))
        session.execute(delete(db.ChapterRecord).where(db.ChapterRecord.book_id == project.id))
        session.execute(
            delete(db.DeletedRecord).where(db.DeletedRecord.source_id.in_(ids | state_ids))
        )
    with task_queue.LOCK:
        current = task_queue.CURRENT.get()
        obsolete = [
            jid
            for jid, item in task_queue.ITEMS.items()
            if jid != current
            and (item["project_id"] in ids or task_queue.group(item) == project.id)
            and not item["path"].startswith("/api/studio/")
        ]
        with db.session() as session:
            if obsolete:
                session.execute(delete(db.Task).where(db.Task.id.in_(obsolete)))
        for jid in obsolete:
            task_queue.ITEMS.pop(jid, None)

    def shared(path):
        return any(
            path == other or (other.is_dir() and path.is_relative_to(other)) for other in protected
        )

    # Remove known generated files only. Never recursively delete shared character-name directories.
    files = set()
    for path in candidates:
        if path.is_file():
            files.add(path)
        elif path.is_dir() and path.is_relative_to(roots[1]) and not shared(path):
            files.update(p.resolve() for p in path.rglob("*") if p.is_file())
    for path in files:
        if any(path.is_relative_to(root) for root in roots) and not shared(path):
            path.unlink(missing_ok=True)
    project_dir = Path(settings.PROJECT_DIR).resolve()
    for pid in ids:
        original_cache = project_dir / pid
        if original_cache.is_symlink():
            continue
        cache = original_cache.resolve()
        if cache.parent == project_dir and cache.name == pid and cache.is_dir():
            shutil.rmtree(cache)
        if pid != project.id:
            child = (project_dir / (pid + ".json")).resolve()
            if (
                child.parent == project_dir
                and child.name == pid + ".json"
                and not (project_dir / (pid + ".json")).is_symlink()
            ):
                child.unlink(missing_ok=True)
    fresh = Project(id=project.id, title=project.title, novel_text=project.novel_text)
    for field in (
        "author",
        "source_filename",
        "style",
        "style_detail",
        "style_id",
        "style_auto",
        "style_color_ids",
        "style_tone",
        "style_trigger",
        "render_mode",
        "prompt_overrides",
    ):
        if hasattr(project, field):
            setattr(fresh, field, copy.deepcopy(getattr(project, field)))
    fresh.settings = copy.deepcopy(project.settings)
    for key in list(fresh.settings):
        if key.startswith(("global_cast", "chapter_", "book_")):
            fresh.settings.pop(key, None)
    fresh.save()
    return fresh
