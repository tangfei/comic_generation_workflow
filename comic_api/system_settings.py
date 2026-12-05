"""Validated database-backed defaults and model endpoints.

Environment values seed the UI. Explicit saved settings override them on startup.
Keys are write-only through this API; existing key-file configuration is preserved.
"""

import copy
import os
import threading
from urllib.parse import urlsplit

from fastapi import HTTPException

from comic_api import database as db
from comic_pipeline import settings as config
from comic_pipeline.resolution import DEFAULT, validate

KEY = "system_settings"
LOCK = threading.RLock()
FIELDS = {
    "TEXT_API_BASE": "url",
    "TEXT_MODEL": "text",
    "TEXT_TIMEOUT": "timeout",
    "TEXT_API_NEEDS_KEY": "bool",
    "TEXT_API_KEY_FILE": "path",
    "COMFY_API_HOST": "url",
    "IMAGE_FAMILY": "family",
    "IMAGE_TIMEOUT": "timeout",
    "QWEN_IMAGE_MODEL": "text",
    "QWEN_IMAGE_STEPS": "steps",
    "QWEN_IMAGE_ENCODER": "text",
    "QWEN_IMAGE_VAE": "text",
    "QWEN_CONTROLNET_MODEL": "text",
}
FALLBACKS = {
    "QWEN_IMAGE_MODEL": "qwen-image-2.1-UC-Q4_K_M.gguf",
    "QWEN_IMAGE_STEPS": 0,
    "QWEN_IMAGE_ENCODER": "qwen3vl_8b_int8_convrot.safetensors",
    "QWEN_IMAGE_VAE": "qwen_image_2.1_vae_bf16.safetensors",
    "QWEN_CONTROLNET_MODEL": "Qwen-Image-2.1-Fun-Controlnet-Union-int8.safetensors",
}
SECRETS = {"TEXT_API_KEY", "COMFY_API_KEY"}


def stored():
    return db.get(KEY) or {}


def models():
    values = {
        key: getattr(config, key, os.environ.get(key, FALLBACKS.get(key, "")))
        if key not in FALLBACKS
        else os.environ.get(key, FALLBACKS[key])
        for key in FIELDS
    }
    values["QWEN_IMAGE_STEPS"] = int(values["QWEN_IMAGE_STEPS"])
    return values


def generation():
    value = stored().get("generation", {})
    return {kind: validate(value.get(kind, DEFAULT)) for kind in ("shot", "character")}


def resolve_project(value=None):
    if value is not None and not isinstance(value, dict):
        raise ValueError("项目尺寸配置必须为对象")
    if any(not isinstance(v, dict) for v in (value or {}).values()):
        raise ValueError("尺寸档位配置必须为对象")
    defaults = generation()
    return {
        kind: copy.deepcopy(defaults[kind])
        if not (value or {}).get(kind) or (value or {})[kind].get("preset") == "default"
        else validate(value[kind])
        for kind in defaults
    }


def public():
    from comic_api import task_queue

    return {
        "models": models(),
        "generation": generation(),
        "has_text_key": bool(config.text_api_key()),
        "has_image_key": bool(config.api_key()),
        "busy": task_queue.busy(),
        "max_side": config.IMAGE_MAX_SIDE,
        "multiple": config.IMAGE_DIMENSION_MULTIPLE,
        "max_pixels": config.IMAGE_MAX_PIXELS,
    }


def apply(value=None):
    for key, value in (value if value is not None else stored().get("models", {})).items():
        if key not in FIELDS and key not in SECRETS:
            continue
        os.environ[key] = str(value).lower() if isinstance(value, bool) else str(value)
        if key not in FALLBACKS:
            setattr(config, key, value)
    config.TEXT_API_HOST = config.TEXT_API_BASE.removesuffix("/v1").rstrip("/")
    config.TEXT_MODEL_DISPLAY = config.TEXT_MODEL


def initialize():
    """Seed effective environment defaults once, retaining prior GUI settings."""
    import json
    from pathlib import Path

    data = stored()
    defaults = models()
    if "IMAGE_FAMILY" not in data.get("models", {}):
        try:
            old = json.loads((Path(config.DATA_DIR) / "settings.json").read_text(encoding="utf-8"))
            if old.get("image_family") in ("qwen", "zimage"):
                defaults["IMAGE_FAMILY"] = old["image_family"]
        except (OSError, ValueError):
            pass
    values = {**defaults, **data.get("models", {})}
    db.save(KEY, {**data, "version": 1, "models": values, "generation": generation()})
    apply(values)


def save_generation(payload):
    current = generation()
    values = {kind: validate(payload.get(kind, current[kind])) for kind in ("shot", "character")}
    with LOCK:
        db.save(KEY, {**stored(), "generation": values})
    return public()


def save_models(payload, state=None):
    from comic_api import task_queue

    if not isinstance(payload, dict) or any(k not in FIELDS and k not in SECRETS for k in payload):
        raise ValueError("无效的模型设置字段")
    values = {}
    for key, value in payload.items():
        if key in SECRETS:
            if (
                not isinstance(value, str)
                or len(value) > 4096
                or any(c in value for c in ("\r", "\n", "\x00"))
            ):
                raise ValueError("无效的密钥格式")
            if value:
                values[key] = value.strip()
            continue
        kind = FIELDS[key]
        if kind == "bool":
            if not isinstance(value, bool):
                raise ValueError("鉴权开关须为布尔值")
        elif kind == "steps":
            if type(value) is not int or not 0 <= value <= 100:
                raise ValueError("Qwen采样步数须为0至100的整数，0表示自动")
        elif kind == "timeout":
            if isinstance(value, bool) or not isinstance(value, int) or not 10 <= value <= 14400:
                raise ValueError("超时须为10至14400秒的整数")
        else:
            if (
                not isinstance(value, str)
                or len(value) > 2000
                or any(c in value for c in ("\n", "\r", "\x00"))
            ):
                raise ValueError("无效的设置值")
            value = value.strip().rstrip("/") if kind == "url" else value.strip()
            if kind == "url":
                parsed = urlsplit(value)
                _ = parsed.port
                if (
                    parsed.scheme not in ("http", "https")
                    or not parsed.hostname
                    or parsed.username
                    or parsed.password
                    or parsed.query
                    or parsed.fragment
                ):
                    raise ValueError("服务地址须为有效HTTP/HTTPS地址，不包含密钥或查询参数")
            if kind in ("url", "text") and not value:
                raise ValueError("模型名称和服务地址不能为空")
            if kind == "family" and value not in ("qwen", "zimage"):
                raise ValueError("未知图像模型类型")
        values[key] = value
    with task_queue.LOCK, LOCK:
        if task_queue.busy():
            raise HTTPException(409, "当前有模型任务，请完成或取消后再切换模型配置")
        data = stored()
        merged = {**data.get("models", {}), **values}
        db.save(KEY, {**data, "models": merged})
        apply(merged)
        if state is not None:
            state.pipe = None
    return public()


def install(app, state):
    @app.get("/api/system/status")
    def status(force: bool = False):
        from comic_api.service_status import probe

        return probe(force)

    @app.get("/api/system/settings")
    def get_settings():
        return public()

    @app.post("/api/system/generation")
    def update_generation(payload: dict):
        try:
            return save_generation(payload)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/system/models")
    def update_models(payload: dict):
        try:
            return save_models(payload, state)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
