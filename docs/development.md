# 开发指南

## 环境和依赖

安装 uv 后，在仓库根目录执行 `uv sync --frozen`。`.python-version` 选择 Python 3.12 系列，容器固定 3.12.16。开发组包含 Ruff 和接口测试工具；生产镜像使用 `uv sync --frozen --no-dev`。

唯一依赖声明入口是 `pyproject.toml`，解析结果提交到 `uv.lock`。增加依赖使用 `uv add 包名`，开发工具使用 `uv add --group dev 包名`，不要再维护 requirements 文本副本。

OpenCV 使用 `opencv-contrib-python` 单一发行包；它提供 `cv2`，也满足 MediaPipe 的依赖，避免同时安装两个覆盖同一命名空间的发行包。

复制 `.env.example` 为 `.env`，设置 Qwen 文本 API、ComfyUI 地址和模型文件名。`COMIC_CG_STYLE_PROMPT` 可覆盖默认 CG 视觉描述。密钥可以通过 `TEXT_API_KEY_FILE` 从本机文件读取。

启动：`uv run --frozen python -m comic_api`。Windows 可运行 `start.ps1` 或 `start.bat`；Linux 可运行 `bash start.sh`。

## 规范和检查

使用 UTF-8、LF、4 空格 Python 缩进。Ruff 配置集中在 `pyproject.toml`，编辑器规则在 `.editorconfig`。`integrations/` 保留第三方源代码与许可证，不批量改写其格式。

```bash
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen python -m unittest discover -s tests
uv run --frozen python tests/selftest.py
```

外部画风库只有启用后才执行其专项自检。真实模型诊断会消耗推理资源，应先查看对应工具的参数和项目数据要求。

## 维护工具

- `uv run python scripts/tools/extract_docx.py 小说.docx -o 小说.txt`：提取 Word 段落、制表符和换行。
- `uv run python scripts/tools/apply_rules.py <工程ID>`：预览规则应用；写回需要显式 `--apply`。
- `uv run python scripts/tools/export_prompts.py`：重新生成提示词文档。
- `uv run python scripts/tools/translate_styles.py`：为可选画风库生成中文名称缓存。
- `scripts/diagnostics/`：提示词、人数锁、姿态与参考图的诊断脚本。界面资源索引已指向该目录。

可复用函数放在 `comic_pipeline/`，命令行参数和进程入口放在 `scripts/`；导入模块不应隐式读取用户小说或执行生成任务。

## 画风管理

内容分析页提供独立画风管理列表。默认内置精致游戏 CG 3D角色，表现光滑皮肤、美化五官、立体发丝和衣料光泽。可新增、编辑、启用或禁用、设为默认，并应用到当前工程。生产画风保存在 PostgreSQL，data/style_presets.json 为兼容副本。外部 handraw-style 是可选素材，不影响本列表。默认项必须启用，禁用项不出现在新选择中，原有图片不会自动替换，修改后需重新生成。手动画风不会被小说分析自动覆盖。


## Vue 与 PostgreSQL 开发

`frontend/` 使用 Vue 3、TypeScript、Vite 与 Prettier。安装 Node 22 后执行 `npm ci`、`npm run format:check`、`npm run build`，开发预览 `npm run dev` 将 /api 转发到本地7870。构建输出 frontend/dist 不提交 Git。

设置 DATABASE_URL 后启动会先执行 Alembic 迁移并开启登录和持久任务队列；正式环境通过 Compose 提供该配置。迁移、初始账号、备份、队列与完整小说索引见 [工程化工作台](platform.md)。

## 界面语言与小说语言

右上角可切换简体中文或英文，选择保存在当前浏览器。Vue 组件通过 `frontend/src/i18n.ts` 查找界面文案，英文词表在 `frontend/src/locales/en.ts`。新增按钮、说明或错误摘要时同时更新词表。原文、用户填写字段、模型提示词及原始运行日志按原语言展示。

中文与英文小说使用同一套制作流程。分章识别常见的 `Chapter 1`、`Chapter IV`、`Prologue`、`Epilogue` 和中文章节标题；不规则标题按项目的配置由文本模型协助拆分。模型应能理解对应原文语言。
