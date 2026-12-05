"""Sampling defaults for standard and explicitly named Turbo checkpoints."""

import os


def resolve(requested=8, model=None):
    model = model or os.environ.get("QWEN_IMAGE_MODEL", "qwen-image-2.1-UC-Q4_K_M.gguf")
    configured = int(os.environ.get("QWEN_IMAGE_STEPS", "0"))
    if not 0 <= configured <= 100:
        raise ValueError("Qwen采样步数须为0至100；0表示自动")
    if configured:
        steps, source = configured, "configured"
    elif requested is not None and requested != 8:
        steps, source = int(requested), "workflow"
    else:
        steps, source = (8 if "turbo" in model.lower() else 40), "model-name"
    return {"model": model, "steps": steps, "source": source, "turbo": "turbo" in model.lower()}
