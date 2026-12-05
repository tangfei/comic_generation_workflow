"""Dedicated padded-canvas outpainting; source pixels are never overwritten."""

import hashlib
import random
import uuid
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from comic_pipeline import settings


def source_file(value):
    path = Path(str(value)).resolve()
    roots = [Path(settings.DATA_DIR).resolve(), Path(settings.OUTPUT_ROOT).resolve()]
    if not any(path.is_relative_to(root) for root in roots) or not path.is_file():
        raise ValueError("只支持项目生成或上传的图片")
    if path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
        raise ValueError("扩图只支持PNG、JPEG和WebP图片")
    return path


def source_info(value):
    path = source_file(value)
    with Image.open(path) as image:
        width, height = image.size
    stamp = hashlib.sha256(
        f"{path}|{path.stat().st_size}|{path.stat().st_mtime_ns}".encode()
    ).hexdigest()[:20]
    return {"source_path": str(path), "width": width, "height": height, "source_version": stamp}


def margins(info, payload):
    result = {}
    for key in ("left", "right", "top", "bottom"):
        value = payload.get(key, 0)
        if type(value) is not int or not 0 <= value <= 2048:
            raise ValueError("各方向扩展须为0至2048的整数像素")
        result[key] = value
    if not any(result.values()):
        raise ValueError("至少扩展一个方向")
    width = info["width"] + result["left"] + result["right"]
    height = info["height"] + result["top"] + result["bottom"]
    result["right"] += (-width) % 32
    result["bottom"] += (-height) % 32
    width = info["width"] + result["left"] + result["right"]
    height = info["height"] + result["top"] + result["bottom"]
    if max(width, height) > 4096 or width * height > 4194304:
        raise ValueError("目标画布过大，请减小扩展量；最大4096像素边长及4MP")
    return result, (width, height)


def stitch(rendered, original, pad, feather=0):
    canvas = rendered.convert("RGB").copy()
    original = original.convert("RGB")
    if feather:
        mask = Image.new("L", original.size, 0)
        draw = ImageDraw.Draw(mask)
        inset = min(feather, original.width // 4, original.height // 4)
        draw.rectangle(
            (inset, inset, original.width - inset - 1, original.height - inset - 1), fill=255
        )
        mask = mask.filter(ImageFilter.GaussianBlur(max(1, inset / 2)))
        canvas.paste(original, (pad["left"], pad["top"]), mask)
    else:
        canvas.paste(original, (pad["left"], pad["top"]))
    return canvas


def run(payload, project_id, loras, report=lambda *args: None):
    from .qwenedit import QwenEditClient

    info = source_info(payload.get("source_path", ""))
    if payload.get("source_version") and payload["source_version"] != info["source_version"]:
        raise ValueError("原图已更新，请重新打开图片后扩图")
    pad, size = margins(info, payload)
    scene = str(payload.get("scene", "")).strip()
    if len(scene) > 2000:
        raise ValueError("扩图描述最多2000字")
    feather = payload.get("feather", 0)
    if type(feather) is not int or not 0 <= feather <= 64:
        raise ValueError("接缝羽化须为0至64像素")
    raw_seed = payload.get("seed", -1)
    if type(raw_seed) is not int:
        raise ValueError("种子须为整数")
    seed = random.SystemRandom().randint(1, 2**31 - 1) if raw_seed < 0 else raw_seed or 888001
    identifier = uuid.uuid4().hex[:20]
    folder = Path(settings.DATA_DIR) / "outpaint" / project_id / identifier
    folder.mkdir(parents=True, exist_ok=True)
    with Image.open(info["source_path"]) as source:
        original = source.convert("RGBA")
        white = Image.new("RGBA", original.size, "white")
        original = Image.alpha_composite(white, original).convert("RGB")
    padded = Image.new("RGB", size, (128, 128, 128))
    padded.paste(original, (pad["left"], pad["top"]))
    input_path = folder / "padded.png"
    padded.save(input_path)
    report("扩展画布已准备，正在排队扩图", 0.1)
    prompt = "Outpaint the image: replace the solid gray areas with a seamless continuation of the scene, keeping the existing picture unchanged."
    if scene:
        prompt += " Scene: " + scene
    client = QwenEditClient(loras=loras, lora_purpose="outpaint")
    generated = client.generate(
        prompt, str(input_path), size=size, seed=seed, steps=25, denoise=1.0, preserve_canvas=True
    )
    report("正在回贴原图并保存新版本", 0.95)
    result = stitch(generated, original, pad, feather)
    output = folder / "expanded.png"
    result.save(output)
    return {
        "outpaint_id": identifier,
        "source_path": info["source_path"],
        "source_version": info["source_version"],
        "image_path": str(output),
        "width": result.width,
        "height": result.height,
        "margins": pad,
        "seed": seed,
        "loras": loras,
        "feather": feather,
        "project_id": project_id,
        "applied": False,
    }
