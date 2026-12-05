# 部署与更新

## 初次启动

本仓库的 Compose 使用 Docker 主机网络，适合 Linux 和 NVIDIA Spark。文本 API 和 ComfyUI 各自启动。复制 `.env.example` 为 `.env`，设置模型端点和随机十六进制 `POSTGRES_PASSWORD`。当前模型、权重文件与节点需求取决于所选工作流，见[模型清单](../model_catalog/README.md)。

新部署默认通过 `COMIC_RUNTIME=.` 在项目目录创建 `data/` 和 `outputs/`。确保容器用户 UID 1000 有写权限。迁移现有部署时在 `.env` 保留原运行目录，避免看不到历史项目。

```bash
mkdir -p data outputs
docker compose up -d --build --wait
```

通过 <http://127.0.0.1:7870/> 登录。若未指定初始管理员密码，可在运行目录的 `data/admin-initial-password.txt` 查找首次生成的密码。已有 PostgreSQL 数据卷继续使用原账户。数据库凭据、API 密钥和 SSH 私钥由本地保存。

## 启停和访问

在 NVIDIA Sync 内可以配置下面的启动、停止和检查脚本。停止工作台不会删除数据库卷或停止独立模型服务。

```bash
bash scripts/studio.sh start
bash scripts/studio.sh stop
bash scripts/studio.sh status
bash scripts/studio.sh logs
```

工作台默认仅监听回环地址。在其他电脑上可用 SSH 转发，将 `spark` 换成实际主机名或 SSH 别名。

```bash
ssh -N -L 7870:127.0.0.1:7870 spark
```

页面的「当前运行日志」呈现当前工作台进程最近保留的应用日志，容器与数据库诊断可用 `docker compose logs`。

## 更新与回退

为 Spark 配置 Git 远端和只读部署凭据后，可以运行下面的更新脚本。更新前会检查任务队列、构建镜像并等待健康检查。已有书籍、图片和导出保存在绑定目录，数据库使用 PostgreSQL 命名卷。

```bash
bash scripts/studio.sh update
```

需要按已经验证的准确提交部署时，可使用 `scripts/deploy-when-idle.py`，传入完整提交和镜像 ID。脚本等待队列空闲再切换。Windows 也可使用 `scripts/deploy-spark.ps1` 中转提交。回退前确认数据库迁移与旧版本兼容，切换到目标提交后在同一运行目录和数据卷重建容器。

## 模型与共享队列

ComfyUI 画布和漫画工作台可以共用一套模型服务。客户端按自己的任务标识等待。排队等待受 `COMFY_QUEUE_WAIT_TIMEOUT` 控制，单次采样受 `IMAGE_TIMEOUT` 控制。LoRA 的宿主机路径可用 `COMFY_LORA_DIR` 指定。详见 [LoRA 安装与配置](loras.md) 和[工程化工作台](platform.md)。
