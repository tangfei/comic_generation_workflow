# LoRA 安装、管理与扩图

## 已配置的 Spark

ComfyUI 容器的 `/opt/ComfyUI/models` 对应宿主机 `~/comfyui_models`。权重安装到 `~/comfyui_models/loras`，不提交 Git。漫画系统在“系统设置 → LoRA管理”维护名称、相对文件名、兼容基模、用途、启停和组合；这些配置保存在 PostgreSQL，由 Alembic `0005_lora_catalog` 建表。

已下载官方 `qwen-image-2.1-outpaint-v2.safetensors`（159,436,576 字节），SHA256：

```text
3611a5ccae5f790405eeacf1dfb2c89285c1e4f2987b9abc88cd0161a60eca28
```

Spark 当前 ComfyUI 的 LoRA 映射接受拆开的 `img_mlp.gate_layer` / `img_mlp.proj`，原版文件含融合的 `img_mlp.gate_up`，直接加载会遗漏32层。系统附带格式转换工具，将 B 矩阵按行等分、A 矩阵复制到两支；不改变合成增量，不改写原始文件。登记时使用转换后的 `qwen-image-2.1-outpaint-v2-comfy-split.safetensors`。

## 手动下载

在 Spark 终端执行：

```bash
mkdir -p ~/comfyui_models/loras
cd ~/comfyui_models/loras
curl --proxy http://127.0.0.1:7897 -fL --retry 3 \
  --connect-timeout 20 --speed-time 60 --speed-limit 1024 \
  --continue-at - -o qwen-image-2.1-outpaint-v2.safetensors \
  'https://huggingface.co/f23gg/NSFW-LORA-Qwen-Image-2.1/resolve/main/NSFW%20Qwen%20Lora.safetensors'
echo '5d942ee2be81e9b7fab53502b105b2c70867b5b5dbc2f1cd45014dd7e6676b30  NSFW Qwen Lora.safetensors' | sha256sum --check
```

`7897` 是当前 Spark 桌面代理端口。桌面代理已经运行并不代表 SSH shell 自动使用代理，所以此处显式传入 `--proxy`。检查代理可用性：

```bash
curl --proxy http://127.0.0.1:7897 -I --connect-timeout 15 https://huggingface.co
```

下载中断后重新执行同一命令会续传。校验不通过时不要登记；将损坏文件改名留查，再重新下载。不要把 token 写入仓库或截图。

## 当前 ComfyUI 的格式兼容转换

```bash
cd ~/projects/comic_generation_workflow
docker cp scripts/tools/convert_qwen21_lora_fix.py comfyui:/tmp/convert_qwen21_lora_fix.py
docker exec comfyui /usr/bin/python /tmp/convert_qwen21_lora_fix.py \
  /opt/ComfyUI/models/loras/NSFW Qwen Lora.safetensors \
  /opt/ComfyUI/models/loras/NSFW Qwen Lora-split.safetensors
```

工具使用 ComfyUI 已有的 torch 和 safetensors，拒绝覆盖输入或已有输出。仅对含融合 `gate_up` 的 Qwen 2.1 LoRA 使用；未来 ComfyUI 若原生支持该格式，可直接测试原版，无需重复转换。不要仅因文件名含 Qwen 就判断兼容；以作者说明、基座版本和加载日志为准。H3、SDXL、FLUX 或其他 Qwen 版本的 LoRA 不能混用。

## 在系统内添加和多选

1. 打开“系统设置 → LoRA管理”，点击“刷新权重列表”。
2. 点击“登记LoRA”，选择已安装文件，填写名称、兼容基模和用途并启用。本扩图文件选“Qwen Image 2.1 / 扩图”。
3. “常规出图组合”用于 Qwen 角色、服装状态、分镜、独立创作；“扩图组合”只用于扩图，必须至少包含一个扩图 LoRA。
4. 勾选多个兼容 LoRA，分别设定强度，使用上移/下移调整叠加顺序，然后保存组合。建议先单个、强度1测试，再逐步叠加；可用范围 -2 至2不代表任意组合都有效。
5. 后续把新的 `.safetensors` 放入同一目录或其子目录，再刷新和登记即可。文件列表没有更新时确认容器挂载和权限，必要时重启 ComfyUI。

启用只表示可以使用，仍需在组合中勾选；停用或软删除立即从之后的默认组合中排除。已提交的任务使用执行时配置，不改写已有图片；扩图任务保存自己的 LoRA 快照。删除登记保留磁盘权重。更新权重请使用新文件名重新登记，避免 ComfyUI 按旧文件名缓存。

## 扩展现有图片

打开角色图、服装状态图、章节镜头或独立创作图片的放大预览，点击“扩图”。填写四边像素、扩展区域描述，并选择本次 LoRA 组合。目标画布对齐32像素，建议1–2MP；当前保护上限为单边4096像素、总面积4MP。

系统独立排队，使用灰色 `#808080` 补边、编码分辨率0、25步、CFG1、Euler/simple和完整去噪。生成后回贴原图：羽化0时原图区域逐像素不变，羽化大于0时只在边缘融合。原图文件保留，可下载新图或明确点击“采用到当前图片”。采用仅更新匹配的生成资产引用；真人参考上传文件和姿态上传文件不会被覆盖。参考上传、风格样图或不再被引用的图片可扩图下载，但无法直接替代作品生成资产。

关闭窗口不会取消后台任务，可到任务中心查看和重试。扩图不会自动改善原图中的肢体、服装或构图错误；这些问题仍须重新设计镜头、约束姿态并重新出图。

## 官方说明

- [Outpaint LoRA 模型卡与下载](https://huggingface.co/ausboss/Qwen-Image-2.1-Outpaint-LoRA)
- [ComfyUI Model-only LoRA 节点](https://docs.comfy.org/built-in-nodes/LoraLoaderModelOnly)
- [AusBoss 手工画布节点](https://github.com/ausboss/ComfyUI-AusBoss)：手动搭 ComfyUI 工作流时可选，漫画系统使用自己的补边和回贴实现，无需安装此扩展。

模型及 LoRA 许可按上游模型卡执行；本仓库只提交核心集成、转换工具和文档。
