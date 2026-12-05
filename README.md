# Comic Generation Workflow

**简体中文** · [English](README.en.md)

使用本地文本模型与 ComfyUI，将中文或英文小说转换为角色资产、分镜和漫画成品。右上角可切换简体中文和英文界面，小说语言由原文和使用的模型决定。

## 快速开始

在支持 Docker 主机网络的 Linux 或 NVIDIA Spark 上运行。先准备可用的 OpenAI 兼容文本 API 和 ComfyUI，并在 ComfyUI 安装工作流所需的模型与节点。

```bash
cp .env.example .env
mkdir -p data outputs
# 编辑 .env 中的模型与服务配置，填写随机十六进制 POSTGRES_PASSWORD。
docker compose up -d --build --wait
```

打开 <http://127.0.0.1:7870/>。优先使用你在本地配置的初始管理员密码；未填写时，首次启动会生成密码并写入运行数据目录的 `admin-initial-password.txt`。Spark 和 NVIDIA Sync 的更新、停服与回退见[部署指南](docs/deployment.md)。

## 本地开发

需要 uv。Python 版本由 `.python-version` 固定为 3.12.16，依赖由 `pyproject.toml` 和 `uv.lock` 管理。

```bash
uv sync --frozen
# 首次运行：复制 .env.example 为 .env，并填写服务地址和密钥路径
uv run --frozen python -m comic_api
```

## 检查

```bash
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen python -m unittest discover -s tests
uv run --frozen python tests/selftest.py
```

最后一项使用模型桩验证离线分镜、排版和导出；不调用 GPU 模型。真实人物相似度、画风和分镜质量仍需实际生成审核。

## 代码与文档

| 目录 | 用途 |
|---|---|
| `comic_api/` | Web 应用入口、HTTP 接口和任务状态 |
| `comic_pipeline/` | 小说、角色、分镜、生图、排版、导出业务与配置 |
| `frontend/src/` | Vue 主界面、章节工作台与任务中心 |
| `frontend/src/components/` | Vue 分镜、气泡、角色、规则与工作流编辑组件 |
| `scripts/tools/` | 可手动运行的提取、规则和提示词维护工具 |
| `scripts/diagnostics/` | 诊断和回归工具；部分真实出图工具需要项目数据 |
| `tests/` | 单元回归与离线流水线自检 |
| `rules/`、`prompts/`、`comfyui_workflows/` | 运行规则、提示词说明和工作流模板 |
| `model_catalog/` | 模型文件清单与来源说明 |
| `migrations/` | Alembic 数据库迁移 |
| `integrations/` | 单独安装到 ComfyUI 的兼容扩展源码 |
| `docs/` | 当前开发、部署、架构和第三方说明 |

- [文档索引](docs/README.md)
- [开发指南](docs/development.md)
- [部署与更新](docs/deployment.md)
- [架构和资源约定](docs/architecture.md)
- [第三方内容与许可证](docs/dependencies.md)

## 开源许可与第三方资源

核心代码沿用 Manhua Comic Studio 的 [Apache-2.0 许可](LICENSE)，上游署名见 [NOTICE](NOTICE)。内置手绘风格资源来自 [yang0 / handraw-style](https://github.com/yang0/handraw-style)，ComfyUI 兼容扩展及可选姿势库分别遵循上游条件。各资源的适用范围见[第三方许可](docs/dependencies.md)。

`models/`、`data/`、`outputs/` 和本地密钥均由本地环境使用。仓库只记录模型清单，权重按 [model_catalog](model_catalog/) 中的来源自行安装。

## Vue、数据库与异步工作台

主界面使用 Vue 3 / TypeScript；PostgreSQL 独立容器与 Alembic 管理迁移，任务中心显示排队、进度、取消和重试。首次部署须设置 `.env` 的 `POSTGRES_PASSWORD`。登录与数据备份见 [工程化工作台](docs/platform.md)。

长篇小说支持全文分段、前文摘要、人物状态召回与断点继续，不再截断前20万字。配置与验证范围见 [长篇处理](docs/long-novel.md)。

整本小说按章节独立制作，角色在全书统一去重，故事板数量随章节情节决定，25格联系表只做预览。使用方式见 [全书与逐章制作](docs/chapters.md)。

- [LoRA 安装、多选组合与扩图](docs/loras.md)
