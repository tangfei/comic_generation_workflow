"""Persistent editable styles, independent of the optional handraw asset library."""

import copy
import json
import os
import threading
import time
import uuid
from pathlib import Path

from comic_pipeline import settings as config

_LOCK = threading.RLock()
_BUILTINS = copy.deepcopy(config.STYLE_PROMPT_MAP)
_GROUPS = {name: group["label"] for group in config.STYLE_PRESET_GROUPS for name in group["items"]}
CG = "写实3D数字人"


_UPSTREAM_CACHE = {}


def with_upstream(data):
    """Append pinned upstream entries, preserving every user's enable/edit/delete choice."""
    from . import stylelib

    root = Path(config.HANDRAW_REF_DIR) / "styles.json"
    if not root.is_file():
        return data
    signature = (str(root), root.stat().st_mtime_ns)
    if signature not in _UPSTREAM_CACHE:
        rows = []
        for entry in stylelib.style_entries():
            sid = str(entry["number"])
            meta = stylelib.style_meta(sid)
            image = stylelib.style_image_path(sid)
            rows.append(
                {
                    "id": sid,
                    "number": sid,
                    "name": stylelib.style_name_zh(meta) or str(entry["generation_name"]),
                    "name_en": str(entry.get("generation_name", "")),
                    "group": stylelib.style_group_zh(meta) or str(entry.get("group", "")),
                    "prompt": str(entry.get("generation_name", ""))
                    + "; "
                    + stylelib.positive_traits(str(entry.get("traits", "")), max_chars=4000),
                    "reference_image": str(image) if image else "",
                    "test_prompt": "成年人物在街边咖啡店前阅读，半身构图，简洁服装，自然光，无文字",
                    "enabled": True,
                    "builtin": True,
                    "source": "handraw-style",
                    "source_url": "https://github.com/yang0/handraw-style",
                    "author": "yang0",
                }
            )
        _UPSTREAM_CACHE.clear()
        _UPSTREAM_CACHE[signature] = rows
    output = copy.deepcopy(data)
    ids = {row["id"] for row in output["styles"]}
    output["styles"].extend(
        copy.deepcopy(row) for row in _UPSTREAM_CACHE[signature] if row["id"] not in ids
    )
    return output


def read(path=None):
    if path is None:
        from comic_api import database

        stored = database.get("style_catalog")
        if stored:
            return with_upstream(stored)
    path = Path(path) if path else Path(config.DATA_DIR) / "style_presets.json"
    if path.exists():
        return with_upstream(json.loads(path.read_text(encoding="utf-8")))
    return with_upstream(
        {
            "default": CG,
            "styles": [
                {
                    "id": name,
                    "name": "精致游戏 CG 3D角色" if name == CG else name,
                    "group": "CG与三维" if name == CG else _GROUPS.get(name, "自定义"),
                    "prompt": prompt,
                    "test_prompt": "成年人物站在街边咖啡店前，半身肖像，简洁服装，柔和自然光，细节清晰，无文字",
                    "enabled": True,
                    "builtin": True,
                }
                for name, prompt in _BUILTINS.items()
            ],
        }
    )


def sync(data):
    config.STYLE_PROMPT_MAP = {
        s["id"]: s["prompt"] for s in data["styles"] if not s.get("deleted_at")
    }
    active = [s for s in data["styles"] if s["enabled"] and not s.get("deleted_at")]
    config.STYLE_PRESETS = [s["id"] for s in active]
    config.STYLE_LABELS = {s["id"]: s["name"] for s in data["styles"]}
    config.STYLE_PRESET_GROUPS = [
        {"label": group, "items": [s["id"] for s in active if s["group"] == group]}
        for group in dict.fromkeys(s["group"] for s in active)
    ]
    config.DEFAULT_STYLE = data["default"]
    config.CG_STYLE_PROMPT = config.STYLE_PROMPT_MAP.get(CG, config.CG_STYLE_PROMPT)


def save(payload, path=None):
    target = Path(path) if path else Path(config.DATA_DIR) / "style_presets.json"
    with _LOCK:
        data = read(path)
        if "delete" in payload:
            sid = str(payload["delete"])
            row = next(
                (s for s in data["styles"] if s["id"] == sid and not s.get("deleted_at")), None
            )
            if row is None:
                raise ValueError("画风不存在")
            if row.get("builtin"):
                raise ValueError("内置画风可禁用，不能删除")
            if sid == data["default"]:
                raise ValueError("默认画风不能删除，请先更换默认画风")
            row["deleted_at"] = time.time()
        if "style" in payload:
            incoming = payload["style"]
            sid = str(incoming.get("id") or "custom-" + uuid.uuid4().hex[:12])
            old = next((s for s in data["styles"] if s["id"] == sid), None)
            if old and old.get("deleted_at"):
                raise ValueError("画风已删除")
            name = str(incoming.get("name", "")).strip()
            prompt = str(incoming.get("prompt", "")).strip()
            if not 1 <= len(name) <= 80 or not 1 <= len(prompt) <= 6000:
                raise ValueError("请输入画风名称和有效提示词（名称最多80字，提示词最多6000字）")
            if any(
                s["id"] != sid
                and not s.get("deleted_at")
                and s["name"].casefold() == name.casefold()
                for s in data["styles"]
            ):
                raise ValueError("画风名称重复")
            if not isinstance(incoming.get("enabled", True), bool):
                raise ValueError("启用状态必须为布尔值")
            reference = str(
                incoming.get("reference_image") or (old or {}).get("reference_image") or ""
            )
            if reference and reference != (old or {}).get("reference_image"):
                candidate = Path(reference).resolve()
                roots = [
                    Path(config.DATA_DIR).resolve() / "style_references",
                    Path(config.ASSETS_DIR).resolve() / "style-previews",
                ]
                if not candidate.is_file() or not any(
                    candidate.is_relative_to(root) for root in roots
                ):
                    raise ValueError("请通过参考图上传接口添加有效图片")
            row = {
                **(old or {}),
                "reference_image": reference,
                "id": sid,
                "name": name,
                "group": str(incoming.get("group") or "自定义")[:80],
                "prompt": prompt,
                "test_prompt": str(
                    incoming.get("test_prompt")
                    or (old or {}).get("test_prompt")
                    or "成年人物站在街边咖啡店前，半身肖像，简洁服装，柔和自然光，细节清晰，无文字"
                )[:3000],
                "enabled": incoming.get("enabled", True),
                "builtin": bool(old and old.get("builtin")),
            }
            data["styles"] = [row if s["id"] == sid else s for s in data["styles"]]
            if old is None:
                data["styles"].append(row)
        if "default" in payload:
            data["default"] = str(payload["default"])
        if not any(
            s["id"] == data["default"] and s["enabled"] and not s.get("deleted_at")
            for s in data["styles"]
        ):
            raise ValueError("默认画风必须启用；请先选择另一默认画风再禁用")
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(target.name + "." + uuid.uuid4().hex + ".tmp")
        try:
            temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temp, target)
        finally:
            temp.unlink(missing_ok=True)
        if path is None:
            from comic_api import database

            database.save("style_catalog", data)
            sync(data)
        return data
