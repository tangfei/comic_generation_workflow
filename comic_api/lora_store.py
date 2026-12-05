"""LoRA metadata, ordered profiles, and ComfyUI file discovery."""

import math
import threading
import time
import uuid
from pathlib import PurePosixPath

import requests
from sqlalchemy import select

from comic_api import database as db
from comic_api.lora_compatibility import inspect as inspect_weights
from comic_pipeline import settings

LOCK = threading.RLock()
KEY = "lora_profiles"


def filename(value):
    value = str(value).replace("\\", "/").strip()
    path = PurePosixPath(value)
    if (
        not value
        or path.is_absolute()
        or ".." in path.parts
        or ":" in value
        or not value.lower().endswith(".safetensors")
    ):
        raise ValueError("LoRA须为ComfyUI模型目录中的safetensors相对文件名")
    return value


def installed():
    headers = {"Authorization": "Bearer " + settings.api_key()} if settings.api_key() else {}
    response = requests.get(
        settings.COMFY_API_HOST.rstrip("/") + "/object_info/LoraLoaderModelOnly",
        headers=headers,
        timeout=15,
    )
    response.raise_for_status()
    spec = (
        response.json()
        .get("LoraLoaderModelOnly", {})
        .get("input", {})
        .get("required", {})
        .get("lora_name", [])
    )
    return sorted(
        set(filename(name) for name in (spec[0] if spec and isinstance(spec[0], list) else []))
    )


def as_dict(row):
    return {
        key: getattr(row, key)
        for key in (
            "id",
            "name",
            "filename",
            "family",
            "purpose",
            "enabled",
            "notes",
            "deleted_at",
            "created_at",
            "updated_at",
        )
    }


def records():
    if not db.enabled():
        return []
    with LOCK, db.session() as session:
        return [
            {**as_dict(row), "compatibility": inspect_weights(row.filename)}
            for row in session.scalars(
                select(db.LoRARecord)
                .where(db.LoRARecord.deleted_at.is_(None))
                .order_by(db.LoRARecord.created_at.desc(), db.LoRARecord.id.desc())
            )
        ]


def profiles():
    value = db.get(KEY) or {}
    return {purpose: value.get(purpose, []) for purpose in ("generation", "outpaint")}


def save(payload):
    name = str(payload.get("name", "")).strip()
    file = filename(payload.get("filename", ""))
    family = str(payload.get("family", "qwen_image_2.1"))
    purpose = str(payload.get("purpose", "generation"))
    if (
        not name
        or len(name) > 160
        or family not in ("qwen_image_2.1", "other")
        or purpose not in ("generation", "outpaint")
    ):
        raise ValueError("请填写名称并选择兼容基模与用途")
    if family == "qwen_image_2.1" and "minimax_h3" in file.lower():
        raise ValueError("此文件是H3权重，不能登记为Qwen Image 2.1 LoRA")
    if payload.get("enabled", True) and file not in installed():
        raise ValueError("ComfyUI尚未发现该权重，请先下载到models/loras并刷新列表")
    compatibility = inspect_weights(file)
    if (
        payload.get("enabled", True)
        and family == "qwen_image_2.1"
        and compatibility["compatible"] is False
    ):
        raise ValueError(f"LoRA「{name}」不能用于当前模型：{compatibility['message']}")
    now = time.time()
    with LOCK, db.session() as session:
        supplied = str(payload.get("id", ""))
        row = (
            session.get(db.LoRARecord, supplied)
            if supplied
            else session.scalar(select(db.LoRARecord).where(db.LoRARecord.filename == file))
        )
        if supplied and (row is None or row.deleted_at):
            raise ValueError("LoRA记录不存在")
        if row is None:
            row = db.LoRARecord(id=uuid.uuid4().hex[:16], created_at=now)
            session.add(row)
        with session.no_autoflush:
            duplicate = session.scalar(
                select(db.LoRARecord).where(
                    db.LoRARecord.filename == file, db.LoRARecord.id != row.id
                )
            )
        if duplicate is not None:
            raise ValueError("该权重已登记，请编辑已有记录")
        row.name, row.filename, row.family, row.purpose = name, file, family, purpose
        row.enabled = bool(payload.get("enabled", True))
        row.notes = str(payload.get("notes", ""))[:4000]
        row.deleted_at, row.updated_at = None, now
        session.flush()
        return as_dict(row)


def resolve(purpose="generation", selection=None):
    if purpose not in ("generation", "outpaint"):
        raise ValueError("无效LoRA用途")
    if not db.enabled() and selection is None:
        return []
    choices = profiles()[purpose] if selection is None else selection
    if not isinstance(choices, list) or len(choices) > 12:
        raise ValueError("最多叠加12个LoRA")
    catalog = {r["id"]: r for r in records()}
    result, seen = [], set()
    for choice in choices:
        if not isinstance(choice, dict):
            raise ValueError("无效LoRA选择")
        identifier = str(choice.get("id", ""))
        row = catalog.get(identifier)
        if identifier in seen:
            raise ValueError("同一LoRA不能重复叠加")
        if not row or not row["enabled"] or row["family"] != "qwen_image_2.1":
            if selection is None:
                continue
            raise ValueError("所选LoRA已删除、停用或与Qwen Image 2.1不兼容")
        compatibility = row.get("compatibility", {})
        if compatibility.get("compatible") is False:
            if selection is None:
                continue
            raise ValueError(f"LoRA「{row['name']}」不兼容：{compatibility['message']}")
        if purpose == "generation" and row["purpose"] == "outpaint":
            raise ValueError("扩图LoRA只能用于扩图流程")
        try:
            strength = float(choice.get("strength", 1))
        except (TypeError, ValueError) as error:
            raise ValueError("LoRA强度须为数字") from error
        if not math.isfinite(strength) or not -2 <= strength <= 2:
            raise ValueError("LoRA强度须在-2至2之间")
        seen.add(identifier)
        if strength != 0:
            result.append(
                {
                    "id": identifier,
                    "name": row["name"],
                    "filename": row["filename"],
                    "strength": strength,
                    "purpose": row["purpose"],
                    "updated_at": row["updated_at"],
                }
            )
    if purpose == "outpaint" and not any(row["purpose"] == "outpaint" for row in result):
        raise ValueError("扩图流程至少选择一个已启用的扩图LoRA")
    return result


def save_profiles(payload):
    with LOCK:
        value = {}
        for purpose in ("generation", "outpaint"):
            selection = payload.get(purpose, [])
            if purpose == "outpaint" and not selection:
                value[purpose] = []
                continue
            resolved = resolve(purpose, selection)
            value[purpose] = [{"id": row["id"], "strength": row["strength"]} for row in resolved]
        db.save(KEY, value)
        return value


def delete(identifier):
    with LOCK:
        with db.session() as session:
            row = session.get(db.LoRARecord, identifier)
            if row is None or row.deleted_at:
                raise ValueError("LoRA记录不存在")
            row.deleted_at = row.updated_at = time.time()
            deleted_at = row.deleted_at
        value = profiles()
        for purpose in value:
            value[purpose] = [c for c in value[purpose] if c.get("id") != identifier]
        db.save(KEY, value)
        return deleted_at
