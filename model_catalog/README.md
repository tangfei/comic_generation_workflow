# 模型清单

本目录只维护模型清单 `manifest.json`，不存放实际权重。当前 Spark 使用现有 Qwen 文本 API 与 ComfyUI 模型目录。

具体文件名在 `.env` 中配置：`QWEN_IMAGE_MODEL`、`QWEN_IMAGE_ENCODER`、`QWEN_IMAGE_VAE`、`QWEN_CONTROLNET_MODEL`。清单可能包含可选或备用工作流模型，不要求全部下载。

`scripts/download_models.py` 是按清单获取模型的可选工具；已有可工作的本地部署应优先复用。模型使用条件以对应权重来源为准，参见 [第三方说明](../docs/dependencies.md)。
