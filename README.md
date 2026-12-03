# Knowledge Agent

面向私有化部署的文件知识库与多 Agent 应用 MVP。上传 PDF 后，系统异步解析和建立索引，通过关键词与向量混合检索为对话提供文档上下文。

> 当前项目处于 MVP 阶段，适合本地体验和开发验证。知识库目前仅支持 PDF；报告可生成 Markdown 或 HTML。

## 功能概览

- **文件知识库**：按工作区管理文件和文件夹，支持上传、目录导入、文件版本与重新索引。
- **文档检索**：使用 LiteParse 解析 PDF，结合 Elasticsearch 关键词检索与 Milvus 向量检索，并融合检索结果。
- **Agent 与对话**：支持 Agent、工具、对话、记忆、待办及运行记录，结合检索结果生成回答。
- **模型配置**：分别配置 OpenAI 兼容的对话模型与 Embedding 服务，也可在应用中管理模型及提示词配置。
- **异步任务**：使用 Celery 和 Redis 处理文件解析、分块与索引。

## 界面预览

### Agent 对话与引用

查看 Agent 的执行过程，以及回答所引用的文档片段。

![Agent 对话中的执行过程](data/doc/chat-thinking.png)

<details>
<summary>查看文档引用截图</summary>

![对话回答与文档引用片段](data/doc/chat-reference.png)

</details>

### 知识库与文件管理

按知识库组织资料，并查看文件夹、文件及索引状态。

![知识库总览](data/doc/KB.png)

<details>
<summary>查看文件管理截图</summary>

![知识库文件和文件夹管理](data/doc/KB-file.png)

</details>

文件分片结果
![知识库文件和文件夹管理](data/doc/KB-file-detail.png)


## 技术栈

| 部分 | 技术 |
| --- | --- |
| 前端 | React、TypeScript、Vite、Tailwind CSS |
| 后端 | Python 3.12、FastAPI、SQLAlchemy、Alembic |
| Agent 与解析 | LangGraph、LlamaIndex、LiteParse |
| 数据与检索 | PostgreSQL、MinIO、Elasticsearch、Milvus、etcd |
| 异步任务与部署 | Celery、Redis、Docker Compose、Nginx |

## 快速开始

### 环境要求

- Docker 和 Docker Compose 插件，并确保 Docker 服务已启动。
- 可访问项目依赖的容器镜像与构建依赖；首次构建和启动需要一些时间。
- 确保端口 `8080`、`15432`、`6379`、`9000`、`9001`、`9200`、`2379`、`19530` 未被占用。

### 1. 准备配置

在项目根目录执行：

```bash
cp backend/.env.example backend/.env
mkdir -p data/import
```

PowerShell 用户可以执行：

```powershell
Copy-Item backend/.env.example backend/.env
New-Item -ItemType Directory -Force data/import
```

编辑 `backend/.env`，根据实际服务设置对话模型和 Embedding 参数。示例文件中的模型名、地址和密钥是占位配置，需要替换；如果暂时不使用模型服务，应将 `OPENAI_BASE_URL`、`OPENAI_API_KEY`、`EMBEDDING_BASE_URL` 和 `EMBEDDING_API_KEY` 留空。`data/import` 是可选的本地导入目录，容器以只读方式挂载。

### 2. 启动服务

```bash
docker compose -f deploy/docker-compose.yml up -d --build
```

查看启动状态与日志：

```bash
docker compose -f deploy/docker-compose.yml ps
docker compose -f deploy/docker-compose.yml logs -f api worker
```

访问 [http://localhost:8080](http://localhost:8080)，首次进入会自动创建默认工作区。健康检查地址为 [http://localhost:8080/health](http://localhost:8080/health)，MinIO 控制台为 [http://localhost:9001](http://localhost:9001)。

API 容器没有直接映射到宿主机，当前 Nginx 配置也没有转发 `/docs`，因此完整 Compose 部署下不能通过 `http://localhost:8080/docs` 打开 Swagger UI。本地运行 API 时可访问 [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)；接口说明见 [后端 API 文档](backend/docs/api.md)。

### 3. 导入与检索

1. 在工作区上传 PDF，或将 PDF 放入 `data/import` 后使用目录导入功能。
2. 等待文件解析和索引任务完成；失败时查看任务状态及 Worker 日志。
3. 在对话中提问。配置可用的对话模型后可生成回答；配置可用的 Embedding 服务后可使用向量检索。

未配置模型服务时仍可解析文件、进行关键词检索并返回检索片段。示例中的地址如果填了但服务不可用，可能导致请求或索引失败；请清空未使用的配置或提供可访问的服务。

停止服务：

```bash
docker compose -f deploy/docker-compose.yml down
```

默认数据保存在 Docker 命名卷中，`down` 不会删除这些卷。日志写入 `data/logs`；请根据需要备份数据库、对象存储和其他持久化数据。

## 模型与环境配置

完整示例见 [`backend/.env.example`](backend/.env.example)，配置定义见 [`backend/app/config.py`](backend/app/config.py)。常用参数如下：

| 参数 | 说明 |
| --- | --- |
| `OPENAI_BASE_URL`、`OPENAI_API_KEY`、`CHAT_MODEL` | 对话模型的服务地址、密钥和模型名称。 |
| `EMBEDDING_BASE_URL`、`EMBEDDING_API_KEY`、`EMBEDDING_MODEL` | Embedding 服务地址、密钥和模型名称。 |
| `EMBEDDING_API_FORMAT`、`EMBEDDING_DIM` | 接口格式（`openai`、`cohere` 或 `vllm`）及向量维度；维度须与模型输出一致。 |
| `DATABASE_URL`、`REDIS_URL` | 数据库和任务队列连接地址。 |
| `MINIO_ENDPOINT`、`MINIO_ACCESS_KEY`、`MINIO_SECRET_KEY`、`MINIO_BUCKET` | 对象存储连接和 bucket。 |
| `ELASTICSEARCH_URL`、`MILVUS_URI` | 关键词与向量检索服务地址。 |
| `TASKS_MODE` | `celery` 使用异步 Worker；`inline` 在 API 进程中执行导入任务。 |
| `IMPORT_DIR`、`LITEPARSE_OCR_ENABLED` | 导入目录和 LiteParse OCR 开关。 |
| `LOG_LEVEL`、`LOG_DIR` | 日志级别与目录。 |

示例配置针对容器网络：服务名如 `postgres`、`redis` 和 `minio` 可在容器内使用，不能直接作为宿主机上的地址。容器访问宿主机模型服务时，示例使用 `host.docker.internal`；请确保该地址在你的 Docker 环境中可用。完整 Compose 的 `worker` 服务在 `environment` 中覆盖了数据库、中间件及 `OPENAI_BASE_URL`，修改这些地址时还需检查 [`deploy/docker-compose.yml`](deploy/docker-compose.yml)，并保证 API 与 Worker 都能访问相应服务。

模型和提示词默认配置在首次启动时从环境变量初始化并存入数据库。之后可在应用设置中修改；仅修改环境变量不一定覆盖已有数据库配置。更换 Embedding 模型或维度时，需确保索引配置一致，并按需重新建立索引。

## 本地开发

以下方式在本机运行前端和 API，通过 Docker 运行数据服务和 Worker。需要 Python **3.12**、[uv](https://docs.astral.sh/uv/)、Node.js 和 npm（前端构建镜像使用 Node.js 22）。以下命令均从项目根目录开始。

1. 启动中间件：

   ```bash
   docker compose -f deploy/docker-compose.middleware.yml up -d
   ```

2. 准备 `backend/.env` 和 `backend/.env.local`。如果 `.env.local` 不存在，可新建并设置宿主机连接地址，例如：

   ```dotenv
   DATABASE_URL=postgresql+asyncpg://agent:agent_password@127.0.0.1:15432/agentdb
   REDIS_URL=redis://127.0.0.1:6379/0
   MINIO_ENDPOINT=127.0.0.1:9000
   ELASTICSEARCH_URL=http://127.0.0.1:9200
   MILVUS_URI=http://127.0.0.1:19530
   IMPORT_DIR=../data/import
   ```

   本机 API 从 `backend` 目录读取 `.env` 和 `.env.local`，后者覆盖前者；环境变量也可覆盖文件配置。按实际情况配置本机可访问的模型地址。保留已有 `.env.local` 中的个人配置。

3. 使用 Celery 时，启动 Worker：

   ```bash
   docker compose -f deploy/docker-compose.yml up -d --build worker
   ```

   该命令会启动 Worker 依赖的服务；确保其配置与本机 API 指向同一组数据服务。也可将本机 `TASKS_MODE` 设为 `inline`，在 API 进程内执行任务。

4. 启动 API：

   ```bash
   cd backend
   uv sync
   uv run alembic upgrade head
   uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```

5. 另开终端启动前端：

   ```bash
   cd frontend
   npm install
   npm run dev
   ```

访问 [http://localhost:5173](http://localhost:5173)，Vite 会将 `/api` 和 `/health` 代理到本机 API。完整 Compose 的 `api`、`frontend` 和 `nginx` 无需同时启动。

## 开发检查

```bash
cd backend
uv sync
uv run pytest
```

```bash
cd frontend
npm install
npm run build
```

## 常见问题

- **服务未就绪或启动失败**：用 `docker compose -f deploy/docker-compose.yml ps` 查看状态，再检查对应服务日志；确认 Docker 资源充足、端口未被占用。
- **文件一直等待或索引失败**：确认 Worker、Redis、数据库和检索服务可用，再检查 Worker 日志及模型服务地址、密钥和 Embedding 维度。
- **对话没有生成回答或没有向量结果**：检查应用中的默认模型配置和服务连通性。模型配置在数据库初始化后会持久化；需要时在设置中更新。
- **访问不到本机模型**：检查 API 和 Worker 各自运行的位置及配置。`localhost` 在容器内指容器自身，不能直接代表宿主机。

## 项目结构

```text
.
├── backend/                 # FastAPI、Agent、RAG、Worker 与数据库迁移
│   ├── app/                 # 应用代码
│   ├── docs/api.md          # API 接口文档
│   └── tests/               # 后端测试
├── frontend/                # React 前端
├── deploy/                  # Compose 与 Nginx 配置
└── data/                    # 本地导入目录与日志等运行数据
```

## 部署注意事项

当前版本没有登录或权限认证。Compose 示例还包含默认凭据、对宿主机开放的中间件端口，以及关闭安全认证的 Elasticsearch。请仅在可信环境中使用；对外部署前需要自行配置认证、访问控制、凭据、网络隔离和备份。
