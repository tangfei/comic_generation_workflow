# 架构与目录约定

## 请求与生成链路

Vue 浏览器界面 → `comic_api/server.py` HTTP 接口 → `comic_api/task_queue.py` 持久化任务队列 → `comic_pipeline/pipeline.py` 编排 → 本地文本/图像客户端 → 人设、分镜与素材 → 排版与导出。

`comic_pipeline/settings.py` 是配置中心，`comic_pipeline/models.py` 是持久化模型。规则 JSON 位于 `rules/data/`，工作流模板位于 `comfyui_workflows/`，主前端位于 `frontend/`，所有编辑功能由 `frontend/src/components/` 中的 Vue 组件提供。

## 人物与画风

人物的 `face_source` 是用户上传的真人脸部参考；`main_visual` 和 `face_ref` 是生成资产，分别保存。主视图和姿态生成可使用上传脸部参考，后续分镜使用已确认的角色资产；人物相似度需人工确认。

服装由人设和造型管理。上传脸部参考不代表自动照搬原照片的服装或场景。CG 风格提示集中在 `CG_STYLE_PROMPT`，通过环境变量 `COMIC_CG_STYLE_PROMPT` 覆盖；风格目录、提示词正文与默认名称应保持一致。

## 外部模型

文本任务统一使用可配置的 OpenAI 兼容 Qwen API。图像任务通过 ComfyUI HTTP 调用；GGUF 主模型、编码器、VAE 和 ControlNet 文件名在 `.env` 中指定。Qwen2.1 ControlNet 的兼容扩展在 `integrations/`，安装到 ComfyUI 的 `custom_nodes/`。

## 目录边界

通用业务函数归 `comic_pipeline/`，Web 接口归 `comic_api/`，脚本入口归 `scripts/`，回归验证归 `tests/`。历史实验报告不作为当前操作说明。运行时注册的规则和诊断工具，移动后必须同时更新 `resource_studio.RESOURCES`。

本轮整理保留现有应用的接口和编排边界，没有把大型接口模块重写成另一套框架；后续拆分路由应单独做接口回归。

## 画风管理

内容分析页提供独立画风管理列表。默认内置精致游戏 CG 3D角色，表现光滑皮肤、美化五官、立体发丝和衣料光泽。可新增、编辑、启用或禁用、设为默认，并应用到当前工程。生产画风保存在 PostgreSQL，data/style_presets.json 为兼容副本。外部 handraw-style 是可选素材，不影响本列表。默认项必须启用，禁用项不出现在新选择中，原有图片不会自动替换，修改后需重新生成。手动画风不会被小说分析自动覆盖。

数据与迁移归 comic_api/database.py、migrations/；登录归 comic_api/auth.py；角色状态与连续性索引归 comic_api/library.py。可选图片节点采样进度由 comic_api/image_progress.py 采集。详细设计与边界见 [工程化工作台](platform.md)。
