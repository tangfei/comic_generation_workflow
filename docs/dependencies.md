# 第三方许可与出处 · Third-party licensing

项目核心沿用 Manhua Comic Studio 的 [Apache-2.0](../LICENSE)，原始版权声明及第三方署名见 [NOTICE](../NOTICE)。各组件的许可适用范围如下。

The core project uses [Apache-2.0](../LICENSE). See [NOTICE](../NOTICE) for attribution. Separately licensed components retain their upstream terms.

| 组件 / Component | 分发方式和许可 / Distribution and license |
| --- | --- |
| [yang0 / handraw-style](https://github.com/yang0/handraw-style) | 固定快照随仓库分发，UI 保留作者与链接。文件清单及修订见 [SOURCE.json](../assets/style-library/SOURCE.json)，原文为 [MIT with Attribution Requirement](../assets/style-library/LICENSE)。 Bundled with author credit and upstream terms. |
| [T8mars Qwen Image ControlNet adapter](https://github.com/T8mars/Comfyui-Qwen-Image-2.1-Fun-Controlnet-Union-T8) | 独立 ComfyUI 扩展。原适配代码为 [MIT](../integrations/qwen21-controlnet-t8/LICENSE)，内含来自 [ComfyUI #16519](https://github.com/Comfy-Org/ComfyUI/pull/16519) 的 [GPL-3.0](../integrations/qwen21-controlnet-t8/LICENSE_COMFYUI_GPL-3.0.txt) 兼容代码。 See the [upstream-provided integration notice](../integrations/qwen21-controlnet-t8/README.md) for the package and its checkpoint terms. |
| [ComfyUI](https://github.com/Comfy-Org/ComfyUI) | 独立 HTTP 服务，主程序单独安装。 External HTTP service. |
| [anhao / ai-pose-gallery-zh](https://github.com/anhao/ai-pose-gallery-zh) | 可选导入，图库原始数据与图像不随本仓库分发。上游代码和素材使用不同条件，详见[姿势库](pose-gallery.md)。Optional import with separate image and data terms. |
| Python 与 Vue 依赖 / Python and Vue dependencies | 依赖版本见 [uv.lock](../uv.lock) 和 [package-lock.json](../frontend/package-lock.json)。各依赖发行包携带自己的许可。 Retain the license notices provided with each dependency when redistributing it. |
| 模型权重 / Model weights | 用户自行安装，按准确的模型版本、来源与许可核对。[模型清单 / Model catalog](../model_catalog/README.md)。 |
