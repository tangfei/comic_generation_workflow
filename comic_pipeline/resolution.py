"""Project-scoped generation budgets; preserve panel aspect ratios."""

from . import settings as config

PRESETS = {"draft": 768, "standard": 1024, "high": 1536}
DEFAULT = {"preset": "standard", "long_edge": 1024, "width": 768, "height": 1024}


def validate(value):
    if not isinstance(value, dict):
        raise ValueError("尺寸配置必须是对象")
    preset = str(value.get("preset", "standard"))
    if preset not in (*PRESETS, "custom", "original"):
        raise ValueError("未知尺寸档位")
    result = {**DEFAULT, "preset": preset}
    for key in ("long_edge", "width", "height"):
        raw = value.get(key, result[key])
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise ValueError("尺寸必须为整数")
        if not 256 <= raw <= config.IMAGE_MAX_SIDE:
            raise ValueError(f"尺寸须在256至{config.IMAGE_MAX_SIDE}之间")
        result[key] = raw
    if preset in PRESETS:
        result["long_edge"] = PRESETS[preset]
    if preset == "custom":
        w, h = result["width"], result["height"]
        if (w, h) != config.normalize_image_size((w, h)):
            raise ValueError(f"宽高须按{config.IMAGE_DIMENSION_MULTIPLE}对齐并满足像素上限")
        result["long_edge"] = max(w, h)
    return result


def size_for(project, base, kind="shot", preserve_ratio=False):
    options = project.settings.get("generation_resolution", {})
    value = validate(options.get(kind, DEFAULT))
    if value["preset"] == "original":
        return config.normalize_image_size(base)
    if value["preset"] == "custom" and not preserve_ratio:
        return value["width"], value["height"]
    w, h = base
    scale = value["long_edge"] / max(w, h)
    return config.normalize_image_size((max(256, round(w * scale)), max(256, round(h * scale))))
