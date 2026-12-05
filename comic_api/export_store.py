"""Soft-delete export records while preserving actual output files."""

import hashlib
from pathlib import Path

from comic_api import database as db


def key(path):
    return "export-deleted:" + hashlib.sha256(str(Path(path).resolve()).encode()).hexdigest()


def visible(rows):
    return [row for row in rows if not (db.get(key(row["path"])) or {}).get("deleted_at")]


def delete(root, path):
    from comic_pipeline.export_results import scan

    root, target = Path(root).resolve(), Path(path).resolve()
    if not target.is_relative_to(root) or target == root:
        raise ValueError("无效导出文件路径")
    existing = db.get(key(target))
    if existing and existing.get("deleted_at"):
        return existing
    row = next((r for r in scan(root) if Path(r["path"]).resolve() == target), None)
    if row is None:
        raise ValueError("导出记录不存在")
    value = {**row, "deleted_at": db.archive("export", key(target), row)}
    db.save(key(target), value)
    return value
