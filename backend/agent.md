# Knowledge Agent Backend

本文档记录后端当前实现的架构、模块、数据模型、REST API、运行方式和扩展边界。文档以代码当前状态为准；“后续增强”部分不代表已经实现。

## 1. 项目定位

这是一个面向内网/本机使用的私有文件知识库 Agent 后端，首期目标是：

- 上传或导入 PDF 文件，并统一保存到对象存储。
- 解析 PDF、切分文本、写入 Elasticsearch 和 Milvus。
- 使用关键词检索与向量检索的混合结果回答问题。
- 返回带文件名、页码和章节信息的证据。
- 通过 LangGraph 编排 Agent 的检索、模型调用、工具调用和子 Agent 委派。
- 管理工作区、文件版本、对话、记忆、Agent、工具和异步任务。
- 对 Markdown、TXT、HTML 文件提供版本化写入能力。

当前部署假设为单用户、暂不登录鉴权。生产或内网部署时应由 Nginx、防火墙或反向代理限制访问范围。

## 2. 总体架构

```text
Vue 3 / 其他 Web 前端
          │ REST + SSE
          ▼
FastAPI app.main
          │
          ├── api/routers       HTTP 接口和参数校验
          ├── service/          业务编排和依赖组装
          ├── agents/           LangGraph Agent 运行时和工具
          ├── rag/              解析、索引、检索和索引契约
          ├── workers/           Celery 异步导入/索引任务
          ├── PostgreSQL        业务数据、上下文、记忆、任务、审计
          ├── MinIO              原始文件和文件版本
          ├── Elasticsearch      关键词/倒排检索
          ├── Milvus             向量检索
          ├── Redis              Celery broker/result backend
          └── OpenAI-compatible 模型服务 / vLLM
```

请求的主要调用关系如下：

```text
HTTP Router
  └─ Service
      ├─ SQLAlchemy AsyncSession → PostgreSQL/SQLite
      ├─ ObjectStorage → MinIO/本地存储
      ├─ RetrievalService → HybridRetriever → ES + Milvus
      ├─ ConversationService → LangGraph Agent Runtime → LLM + Tools
      └─ FileService → Celery ingest task
```

## 3. 技术栈

| 层次 | 技术 | 当前用途 |
| --- | --- | --- |
| Python 环境 | Python `>=3.12,<3.13`、uv | 依赖、虚拟环境和命令管理 |
| Web | FastAPI、Uvicorn | REST API、健康检查、SSE 事件接口 |
| 配置 | Pydantic Settings | `.env`、`.env.local` 配置加载 |
| 数据访问 | SQLAlchemy 2 Async | PostgreSQL 生产连接；SQLite 本地开发回退 |
| 对象存储 | MinIO；可选本地文件存储 | 原始文件、文件版本和报告文件 |
| 关键词检索 | Elasticsearch | PDF chunk 的全文/关键词检索 |
| 向量检索 | Milvus、PyMilvus | PDF chunk 的向量保存和相似度检索 |
| 异步任务 | Celery、Redis | 文件解析、切分、向量化和索引 |
| PDF 解析 | LiteParse；pypdf fallback | 按页提取 PDF 文本 |
| 文本切分 | LlamaIndex `SentenceSplitter` | chunk 切分；不可用时使用内置字符切分 |
| Agent 编排 | LangGraph | 检索、模型、工具循环和子 Agent 委派 |
| LLM/Embedding | OpenAI-compatible HTTP API | 聊天模型和向量模型可独立配置 |
| 测试 | pytest、pytest-asyncio | 单元测试和 API/组件契约测试 |

主要依赖版本见 `pyproject.toml`。依赖服务的 Docker Compose 配置位于项目根目录的 `deploy/docker-compose.yml`。

## 4. 目录结构

```text
backend/
├── app/
│   ├── main.py                 # FastAPI 应用组装；不放具体业务逻辑
│   ├── config.py               # Settings 和环境变量
│   ├── db.py                   # 异步数据库引擎、Session、初始化
│   ├── models.py               # SQLAlchemy 数据模型
│   ├── schemas.py              # Pydantic 请求/响应模型
│   ├── storage.py              # ObjectStorage 抽象和 MinIO/本地实现
│   ├── utils.py                # 通用错误、哈希、文件类型和对象 key 工具
│   ├── api/routers/            # 按功能拆分的 HTTP 路由
│   ├── service/                # 应用服务和基础设施适配器
│   ├── rag/                    # RAG 的解析、索引、检索抽象
│   ├── agents/                 # Agent 运行时和内置工具
│   └── workers/                # Celery 应用和任务
├── scripts/
│   └── test_vllm_embedding.py  # 独立测试本地 vLLM Embedding 服务
├── tests/                      # 单元测试和组件契约测试
├── pyproject.toml              # uv/项目依赖和 pytest 配置
├── .env.example                # 配置模板
├── .env.local                  # 本地配置，不应提交
└── agent.md                    # 本项目说明文档
```

`app/main.py` 只负责创建应用、配置 CORS、注册路由、初始化数据库和初始化内置工具。业务逻辑应放入 `service`、`rag`、`agents` 或 `workers`，避免路由层膨胀。

## 5. 核心模块

### 5.1 API 路由层：`app/api/routers/`

路由按业务功能拆分，每个路由只负责 HTTP 参数接收、依赖注入和调用 Service：

| 文件 | 路由前缀 | 负责内容 |
| --- | --- | --- |
| `health.py` | `/health` | 服务健康检查 |
| `workspaces.py` | `/api/v1/workspaces` | 工作区 |
| `files.py` | `/api/v1/files` | 文件上传、导入、读取、写入、版本、移动和删除 |
| `folders.py` | `/api/v1/workspaces/{workspace_id}/folders` | 一级文件夹创建和查询 |
| `agents.py` | `/api/v1/agents` | 动态 Agent 配置管理 |
| `settings.py` | `/api/v1/settings` | 本机默认 LLM、Embedding 和系统提示词配置 |
| `conversations.py` | `/api/v1/conversations` | 对话和消息 |
| `runs.py` | `/api/v1/runs` | Agent 运行记录和事件 |
| `tasks.py` | `/api/v1/tasks` | Celery/索引任务状态 |
| `memories.py` | `/api/v1/memories` | 长期记忆管理 |
| `tools.py` | `/api/v1/tools` | 内置工具配置和手动执行 |

服务错误通过 `ServiceError` 统一转换为 JSON 错误响应；资源不存在使用 404。

### 5.2 Service 层：`app/service/`

| 模块 | 主要职责 |
| --- | --- |
| `container.py` | 创建并绑定默认的 Profile、EmbeddingModel、VectorStore、Retriever、IndexSink 和 Service |
| `workspace_service.py` | 创建、查询工作区 |
| `file_service.py` | 文件生命周期、版本化存储、导入、读写、移动、删除和索引任务派发 |
| `folder_service.py` | 一级文件夹创建、查询、名称校验和工作区归属校验 |
| `indexing_service.py` | 使用同一个 `IndexProfile` 并行协调多个索引 Sink |
| `retrieval_service.py` | 选择索引 Profile，调用混合检索器并返回字典结果 |
| `model_client.py` | LLM/Embedding 接口和 OpenAI-compatible/vLLM HTTP 实现 |
| `vector_store.py` | 向量存储接口和 Milvus 实现 |
| `agent_service.py` | Agent 创建、更新、工具授权和子 Agent 校验 |
| `conversation_service.py` | 对话上下文、记忆装载、Agent 运行和消息持久化 |
| `run_service.py` | AgentRun 查询 |
| `task_service.py` | Task 查询和状态读取 |
| `memory_service.py` | user/workspace/conversation 三级记忆管理 |
| `tool_service.py` | 内置工具注册、启停、配置和授权 Schema |
| `todo_service.py` | TODO 的工作区/对话范围管理和完成状态维护 |

`container.py` 是当前默认依赖组装点。后续如果需要测试替身、多个模型或多个知识库，可以在这里替换实例，或进一步引入显式依赖注入容器。

### 5.3 模型抽象：`app/service/model_client.py`

#### LLM

`LLMModel` 定义文本生成能力。当前 `OpenAICompatibleLLM` 支持：

- `chat.completions` 风格的聊天请求。
- 普通文本回答。
- OpenAI function/tool calling。
- 从 Agent 的 `model_profile` 覆盖 `base_url`、`api_key`、`model`、`temperature`、`max_tokens` 和 `top_p`。

#### Embedding

`EmbeddingModel` 定义：

- `embed(text)`：兼容调用入口。
- `embed_query(text)`：查询向量。
- `embed_documents(texts)`：文档批量向量。
- `model_name` 和 `dimension`：用于 Profile 绑定校验。

`OpenAICompatibleEmbeddingModel` 目前支持两类 HTTP 格式：

- `openai`：调用 `{base_url}/embeddings`，请求字段为 `model`、`input`。
- `cohere`/`vllm`：调用 `{base_url}/v2/embed`，请求字段为 `model`、`texts`、`input_type`、`embedding_types=["float"]`。

Embedding 模型与聊天模型独立配置，因此可以让本地 vLLM 提供向量模型，让另一个 OpenAI-compatible 服务提供聊天模型。

### 5.4 RAG 模块：`app/rag/`

RAG 采用“解析器、索引 Sink、存储器、检索器、索引契约”分层设计。

#### 解析器：`parser.py`

- `DocumentParser`：解析器协议，包含 `name`、`version`、`supports()` 和 `parse()`。
- `PdfParser`：当前唯一注册的解析器。
- `ParserRegistry`：根据文件名/MIME 类型选择解析器。
- LiteParse 优先，LiteParse 不可用或失败时使用 pypdf 回退。
- 输出为按页组织的 `ParsedPage(text, page)`。
- `split_text()` 使用 LlamaIndex SentenceSplitter；异常时使用内置字符切分。

首期上传和导入仅允许 PDF；其他格式解析器可以通过 `DocumentParser` 协议注册，不需要改动索引和检索主流程。

#### 索引 Sink：`indexers.py`

`IndexSink` 是下游索引写入协议。当前有两个实现：

- `ElasticsearchIndexSink`：保存 chunk 文本、文件、工作区、页码、章节和 Profile 元数据。
- `VectorIndexSink`：调用绑定的 `EmbeddingModel` 生成文档向量，再调用绑定的 `VectorStore` 保存。

向量生成和向量保存已经解耦：`VectorIndexSink` 不直接依赖具体 Milvus API，只依赖 `EmbeddingModel` 和 `VectorStore` 实例。

#### 向量存储：`service/vector_store.py`

`VectorStore` 定义：

- `validate_profile(profile)`
- `delete_file(file_id, profile)`
- `upsert(records, profile)`
- `search(vector, workspace_id, limit, profile)`

当前实现是 `MilvusVectorStore`。当 Milvus 未配置或集合不存在时，向量检索返回空结果，混合检索仍可使用 Elasticsearch 或 PostgreSQL fallback。

#### 检索器：`retrievers.py`

- `ElasticsearchRetriever`：全文/关键词检索。
- `MilvusRetriever`：先使用查询 EmbeddingModel 生成 query vector，再检索 Milvus，并回 PostgreSQL 取 chunk 正文。
- `ResultFusion`：使用 Reciprocal Rank Fusion 合并异构结果。
- `HybridRetriever`：并行执行 Elasticsearch 和 Milvus，融合后无结果时使用 PostgreSQL `ILIKE` fallback。
- ES 新索引使用固定 mapping：`file_id`、`workspace_id`、`file_version_id` 和 `page_number` 为 integer，Profile/Chunk 标识为 keyword；检索兼容旧索引的 `.keyword` 字段。
- 单个检索源不可用时，`HybridRetriever` 会记录该源失败并继续使用另一源；两路均无结果时才进入 PostgreSQL fallback。

统一检索证据模型为 `Evidence`，字段包括 `chunk_id`、`file_id`、`workspace_id`、`text`、`score`、`source`、`file_name`、`page_number`、`section_title` 和 `metadata`。

#### 索引一致性：`profile.py`

`IndexProfile` 是索引和检索之间不可分割的契约，包含：

- embedding 模型名和维度。
- 归一化方式和 instruction 元数据。
- chunker 名称、版本、chunk size 和 overlap。
- 向量后端、collection 和距离度量。
- 关键词后端和 index 名称。
- schema 版本。

Profile 会派生：

- `embedding_space_id`：由模型、维度、归一化和 instruction 计算，用于标识向量空间。
- `fingerprint`：由整个 Profile 计算，用于识别完整索引配置。

索引和检索都必须带同一个 Profile。写入和查询前会校验模型名、向量维度、向量后端和集合配置，避免用不同模型生成的向量混用。当前默认 Profile ID 为 `default-pdf-qwen3-embedding`，Profile Registry 暂存在内存中。

### 5.5 Agent 运行时：`app/agents/`

#### 运行图

`runtime.py` 中的 LangGraph 流程为：

```text
START
  ↓
retrieve：先获取初始知识库证据并构造消息
  ↓
model：调用当前 Agent 的 LLM
  ├─ 无工具调用 → END
  └─ 有工具调用 → tools
                    ↓
                  model
```

工具循环受到 Agent `max_steps` 限制，服务端还会将范围限制在 1 到 50 步。子 Agent 委派深度不能超过 2 层。

#### 上下文和记忆

- 对话历史：从 `messages` 表读取最近 10 条消息。
- 长期记忆：按 user、workspace、conversation scope 装载最近记忆。
- 初始 Prompt：组合系统 Prompt、历史、记忆、当前问题和初始证据。
- AgentRun：保存问题、回答、证据、工具轨迹、状态和错误。

当前 LangGraph 图在每次 `run_agent()` 调用时创建；上下文和运行数据由 PostgreSQL/SQLite 中的 `Conversation`、`Message`、`Memory`、`AgentRun` 持久化。当前尚未接入 LangGraph Checkpointer，因此尚不支持基于 LangGraph checkpoint 的中断恢复和跨进程图状态恢复。

#### 内置工具

工具实现位于 `agents/tools.py`，由 `ToolService` 管理启停和授权：

| 工具 | 能力 |
| --- | --- |
| `retrieve_knowledge` | 检索当前工作区的 ES + Milvus 混合知识库 |
| `read_file` | 读取当前工作区文件；PDF 会按页提取文本 |
| `write_text_file` | 生成 Markdown、TXT 或 HTML 文件的新版本 |
| `glob` | 在当前工作区按 `*.pdf`、`**/*.md` 等模式查找文件 |
| `grep` | 在工作区文件文本中执行正则/文本搜索，可按 glob 过滤 |
| `bash` | 受限虚拟命令：`ls`、`cat`、`head`、`tail`、`wc`、`glob`、`grep`；不执行宿主机 Shell |
| `manage_todos` | 创建、列出、更新、完成和删除工作区/对话 TODO |
| `save_memory` | 保存 user/workspace/conversation 记忆 |
| `delegate_to_agent` | 将问题委派给已授权的子 Agent |

Agent 只能调用 `allowed_tools` 中且在数据库中启用的工具；子 Agent 必须位于 `allowed_subagents`。`workspace_policy` 可限制为只读、禁止写入或禁止所有工具。

### 5.6 异步任务：`app/workers/`

- `celery_app.py` 创建 Celery 应用，Redis 同时作为 broker 和 result backend。
- `tasks.py` 的 `ingest_file_task` 负责异步解析和索引 PDF。
- 任务开启 `autoretry_for`，最多重试 3 次，使用退避策略。
- 数据库 `Task` 表记录进度、阶段消息、错误和最终状态。
- `TASKS_MODE=celery` 时通过 Celery 派发；`TASKS_MODE=inline` 时在 API 进程内直接执行，便于本地调试和单元测试。

文件导入是当前 Celery 的主要使用场景。Agent 对话目前由 API 请求同步执行；后续可将报告生成、长对话和批量任务也迁移到 Celery。

## 6. 数据模型

数据库模型定义在 `app/models.py`。业务表统一使用“自增整数主键 `id`”，并直接对外暴露该整数 ID；Chunk 另有稳定 `chunk_key` 用于向量/检索索引。结构变更由 Alembic 管理，开发库的 `0001_integer_public_ids` 会重建旧版业务表，`0002_add_folders` 增加一级文件夹及文件归属关系，`0005_model_prompt_configs` 增加模型和 Prompt 配置表，`0006_message_workspace_ids` 保存每轮消息实际使用的知识库范围。

| 表 | 作用 | 关键字段 |
| --- | --- | --- |
| `workspaces` | 文件和对话隔离的工作区 | `id`、`name`、`description` |
| `folders` | 知识库一级文件夹 | `id`、`workspace_id`、`name`、`created_at`、`updated_at`；不含 `parent_id`，因此不支持嵌套 |
| `files` | 文件资产当前状态 | `id`、`workspace_id`、`folder_id`、`name`、`object_key`、`status`、`source` |
| `file_versions` | 文件版本和对象 key | `id`、`file_id`、`version`、`content_hash`、`object_key` |
| `chunks` | 解析后的文本块 | `id`、`chunk_key`、`file_id`、`file_version_id`、`workspace_id`、`text`、`page_number` |
| `agents` | 动态 Agent 配置 | `system_prompt`、`model_profile`、工具/子 Agent 授权、策略 |
| `conversations` | 对话容器 | `title`、`workspace_id`、`workspace_ids` |
| `messages` | 对话消息 | `conversation_id`、`role`、`content`、`workspace_ids`、`metadata_json` |
| `tasks` | 异步任务状态 | `kind`、`status`、`progress`、`payload`、`error` |
| `memories` | 长期记忆 | `scope`、工作区/对话关联、`content`、`confidence` |
| `agent_runs` | Agent 运行记录 | `question`、`answer`、`evidence`、`tool_trace`、`status` |
| `tool_definitions` | 内置工具运行时配置 | `name`、`enabled`、`config` |
| `model_configs` | LLM 和 Embedding 模型配置 | `kind`、`name`、`base_url`、`api_key`、`model`、`dimension`、`config`、`is_default` |
| `prompt_configs` | Prompt 模板和默认系统提示词 | `name`、`prompt_type`、`content`、`variables`、`is_default` |
| `todos` | Agent 和用户共同维护的待办事项 | `id`、`workspace_id`、`conversation_id`、`title`、`status`、`priority`、`due_at` |
| `audit_logs` | 文件写入和删除等审计记录 | `action`、`resource_type`、`resource_id`、`detail` |

### 文件状态

```text
uploading → parsing → vectorizing → completed
                         └────────→ failed
```

删除时会依次进入 `deleting`、`deleting_index`、`deleting_storage`、`deleting_database`，Worker 检测到所有 `deleting*` 状态后不再继续写入索引。前端会轮询文件详情并展示当前删除阶段。删除流程会清理数据库 chunk、文件版本、对象存储对象、ES 索引数据和 Milvus 向量。

## 7. 文件和 RAG 流程

### 7.1 上传/导入

```text
Web 在根目录或一级文件夹中上传，或本地目录导入
  ↓
FileService 校验 PDF
  ↓
校验 folder_id 属于当前工作区（未传则为根目录）
  ↓
写入 MinIO/local storage
  ↓
创建 FileAsset、FileVersion、Task
  ↓
Celery 或 inline 执行 ingest_file
  ↓
LiteParse → pypdf fallback → 按页文本
  ↓
SentenceSplitter → Chunk
  ↓
保存 PostgreSQL chunks
  ↓
删除旧索引
  ↓
ElasticsearchIndexSink + VectorIndexSink
  ↓
completed
```

本地目录通过 `IMPORT_DIR` 指定。建议在 Docker 中以只读 bind mount 挂载；系统导入后会复制到 MinIO 工作区，Agent 不直接修改宿主机目录。

### 7.2 查询

```text
问题
  ├─ ElasticsearchRetriever：关键词结果
  └─ MilvusRetriever：query embedding + 向量结果
              ↓
        ResultFusion / RRF
              ↓
       PostgreSQL fallback（必要时）
              ↓
        Evidence + LLM 回答
```

回答中的引用数据来自 `Evidence`。前端应优先展示 `file_name`、`page_number`、`section_title`、`score` 和 `source`。

### 7.3 文件写入

- 当前只有 Markdown、TXT、HTML/HTM 允许写入。
- 写入不会覆盖旧版本，而是创建新的 `FileVersion` 和对象 key。
- 新版本会重新进入解析和索引流程。
- Agent 的 `write_text_file` 工具要求 `confirm=true`，并执行工作区校验。
- API 的 `PUT /files/{file_id}/content` 当前直接调用 FileService；如果需要所有入口都强制审批，应把 `confirm` 校验上移到 FileService，避免只在 Agent 工具层校验。
- 每次写入记录 `file.write` 审计日志。

## 8. REST API

所有业务接口使用 `/api/v1` 前缀。请求和响应模型定义在 `app/schemas.py`。以下列出当前已实现的接口。

### 健康检查

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/health` | 返回 `{"status":"ok","service":"..."}` |

### 工作区

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/workspaces` | 工作区列表 |
| POST | `/api/v1/workspaces` | 创建工作区；body：`{"name":"...","description":"..."}` |
| PATCH | `/api/v1/workspaces/{workspace_id}` | 修改工作区名称或描述；body：`{"name":"...","description":"..."}` |
| DELETE | `/api/v1/workspaces/{workspace_id}` | 删除知识库及其中的文件；关联对话、记忆和 TODO 会解除工作区绑定并保留 |

### 文件

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/files` | 文件列表；支持 `workspace_id`、`status`、`source`、`limit`、`folder_id`、`sort_by`、`sort_order` |
| POST | `/api/v1/files/upload?workspace_id={id}[&folder_id={folder_id}]` | multipart 上传 PDF，字段名 `upload`；不传 `folder_id` 上传到根目录 |
| POST | `/api/v1/files/import-directory?workspace_id={id}` | 导入 `IMPORT_DIR` 下的 PDF |
| GET | `/api/v1/files/{file_id}` | 文件详情 |
| PUT | `/api/v1/files/{file_id}/folder` | 将文件移动到一级文件夹或根目录；body：`{"folder_id": 12}` 或 `{"folder_id": null}` |
| GET | `/api/v1/files/{file_id}/content` | 读取当前版本内容 |
| GET | `/api/v1/files/{file_id}/versions` | 文件版本列表 |
| GET | `/api/v1/files/{file_id}/versions/{version}/content` | 读取指定版本 |
| GET | `/api/v1/files/{file_id}/chunks` | 读取文件已持久化的 chunk；支持 `version_number`、`page_number`、`offset`、`limit` |
| PUT | `/api/v1/files/{file_id}/content` | 写入 Markdown/TXT/HTML 新版本；body：`content`、`confirm` |
| POST | `/api/v1/files/{file_id}/reindex` | 创建重新解析/索引任务；inline 模式失败时返回 `Task(status="failed")`，Celery 模式由任务状态记录失败 |
| DELETE | `/api/v1/files/{file_id}` | 删除文件和关联索引/版本 |

上传成功后，响应中的 `status` 可能先是 `uploading`；前端应使用返回的任务或文件状态查询接口轮询，而不是假设索引已同步完成。上传会同时检查内容前缀，带 `.pdf` 扩展名但实际是 HTML 登录页/错误页的内容会在入库前返回 `400`。`TASKS_MODE=inline` 时，如果解析或索引失败，文件上传本身仍会保留，响应返回 `FileOut(status="failed")`，具体原因可通过任务的 `error` 字段查看；对象存储或数据库写入失败仍会返回服务错误。对 `failed` 文件调用 `POST /files/{file_id}/reindex` 可以重新执行解析、切分和索引流程。

`FileOut` 包含 `folder_id`：为 `null` 时表示知识库根目录，否则表示所属一级文件夹。文件上传和移动时都会校验目标文件夹属于该文件所在工作区。

### 文件夹

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/workspaces/{workspace_id}/folders` | 查询工作区下的一级文件夹，并返回每个文件夹的 `file_count` |
| POST | `/api/v1/workspaces/{workspace_id}/folders` | 在工作区根目录创建一级文件夹；body：`{"name":"年度报告"}` |
| PATCH | `/api/v1/workspaces/{workspace_id}/folders/{folder_id}` | 修改一级文件夹名称；body：`{"name":"年度报告"}` |
| DELETE | `/api/v1/workspaces/{workspace_id}/folders/{folder_id}` | 删除文件夹；其中的文件保留并移回知识库根目录 |

文件夹名称会去除首尾空格，不能包含 `/`、`\\`、`.` 或 `..` 路径名称；同一工作区内名称不区分大小写且不能重复。接口没有父文件夹参数，文件夹下不能创建子文件夹。

### Agent

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/agents` | Agent 列表 |
| POST | `/api/v1/agents` | 创建 Agent |
| GET | `/api/v1/agents/{agent_id}` | Agent 详情 |
| PATCH | `/api/v1/agents/{agent_id}` | 更新配置并递增版本 |
| DELETE | `/api/v1/agents/{agent_id}` | 删除 Agent |

Agent 创建/更新字段包括 `name`、`description`、`system_prompt`、`model_profile`、`allowed_tools`、`allowed_subagents`、`workspace_policy`、`max_steps` 和 `status`。

### 运行设置

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/settings` | 返回当前生效的 LLM、Embedding 和系统提示词 |
| PUT | `/api/v1/settings` | 保存本机默认模型与提示词配置 |
| GET | `/api/v1/settings/models` | 查询模型配置；支持 `kind=llm` 或 `kind=embedding` |
| POST | `/api/v1/settings/models` | 新建模型配置 |
| POST | `/api/v1/settings/models/test-connection` | 测试前端尚未保存的模型连接 |
| GET/PATCH/DELETE | `/api/v1/settings/models/{model_id}` | 查询、修改或删除模型配置 |
| POST | `/api/v1/settings/models/{model_id}/default` | 将模型配置设为对应类型的默认配置 |
| POST | `/api/v1/settings/models/{model_id}/test-connection` | 测试已保存的模型连接 |
| GET | `/api/v1/settings/prompts` | 查询 Prompt 配置；支持 `prompt_type` 过滤 |
| POST | `/api/v1/settings/prompts` | 新建 Prompt 配置 |
| GET/PATCH/DELETE | `/api/v1/settings/prompts/{prompt_id}` | 查询、修改或删除 Prompt 配置 |
| POST | `/api/v1/settings/prompts/{prompt_id}/default` | 将 Prompt 设为对应类型的默认配置 |

设置持久化到数据库的 `model_configs` 和 `prompt_configs` 表，并由运行时缓存提供给 Agent、索引和检索服务。旧版本 `data/runtime-settings.json` 只用于首次初始化兼容，不再作为运行时主存储。修改 Embedding 模型或向量维度后，已有文件需要重新解析才能写入新的向量空间。

模型配置请求字段：`name`、`kind`、`base_url`、`api_key`、`model`、`dimension`、`config`、`enabled`、`is_default`。`kind` 为 `llm` 或 `embedding`；LLM 的额外参数放在 `config` 中的 `temperature`、`max_tokens`、`top_p`，Embedding 的额外参数包括 `api_format`、`query_input_type`、`document_input_type`、`timeout`。同一类型只能有一个默认模型。

模型连接测试使用 `POST /api/v1/settings/models/test-connection` 测试未保存配置，或使用 `POST /api/v1/settings/models/{model_id}/test-connection` 测试已保存配置。LLM 校验 OpenAI-compatible 模型服务，Embedding 发送测试文本并校验向量维度；响应通过 `ok`、`message`、`latency_ms` 和 `error` 供前端展示，测试不会保存配置。

Prompt 配置请求字段：`name`、`prompt_type`、`content`、`description`、`variables`、`enabled`、`is_default`。`prompt_type` 支持 `system`、`query`、`tool`、`custom`；默认 `system` Prompt 会被注入 Agent 系统消息。完整请求/响应字段和示例见 `docs/api.md` 的“运行设置”章节。

### 对话和运行

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/v1/conversations` | 创建对话；可通过 `workspace_ids` 绑定零个、一个或多个知识库 |
| GET | `/api/v1/conversations` | 对话列表 |
| GET | `/api/v1/conversations/{conversation_id}/messages` | 消息列表 |
| POST | `/api/v1/conversations/{conversation_id}/messages` | 发送消息；body：`content`、可选 `agent_id`、`workspace_ids`；每轮实际知识库范围会随消息保存 |
| POST | `/api/v1/conversations/{conversation_id}/messages/stream` | SSE 流式发送消息；按时间顺序推送思考状态、工具状态、回答增量和完成事件 |
| GET | `/api/v1/runs` | Agent 运行列表；可按 `conversation_id` 过滤 |
| GET | `/api/v1/runs/{run_id}` | 运行详情 |
| GET | `/api/v1/runs/{run_id}/events` | SSE 运行快照；当前返回一次状态/回答快照 |

发送消息响应包括 `answer`、`evidence`、`run_id` 和本轮实际使用的 `workspace_ids`。工具调用过程保存在对应 `AgentRun.tool_trace` 中，消息元数据和流式完成事件还会返回按时间顺序排列的 `process_trace`。需要流式对话时使用 `/messages/stream`，事件包括 `thinking`、`tool_trace`、`answer_delta`、`done` 和 `error`：`thinking` 表示当前阶段的安全进度提示，`tool_trace` 表示当前工具调用快照，前端应按事件到达顺序组合展示。消息列表会返回每条消息的 `workspace_ids`；旧消息没有该记录时为 `null`。

### 任务

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/tasks` | 最近任务列表 |
| GET | `/api/v1/tasks/{task_id}` | 任务详情、进度和错误 |

### 记忆

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/memories` | 支持 `scope`、`query`、`workspace_id`、`conversation_id`、`limit` |
| POST | `/api/v1/memories` | 创建记忆 |
| GET | `/api/v1/memories/{memory_id}` | 读取记忆 |
| PATCH | `/api/v1/memories/{memory_id}` | 更新记忆 |
| DELETE | `/api/v1/memories/{memory_id}` | 删除记忆 |

记忆 scope 为 `user`、`workspace` 或 `conversation`。对话运行时会自动装载适用 scope 的记忆。

### 工具

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/tools` | 查看内置工具及启用状态 |
| POST | `/api/v1/tools` | 创建/更新内置工具配置 |
| PATCH | `/api/v1/tools/{name}` | 更新工具描述、启用状态或配置 |
| DELETE | `/api/v1/tools/{name}` | 停用工具，不删除后端实现 |
| POST | `/api/v1/tools/{name}/execute` | 手动执行已启用工具；body：`arguments`、可选 `workspace_id` |

当前只允许管理后端已经注册的内置工具，不支持任意 Python 代码或 Shell 执行。

## 9. 配置

配置由 `app/config.py` 定义，加载顺序为 `.env` 和 `.env.local`。敏感值只放在本地配置或 Docker secrets 中，不要提交真实密钥。

常用配置如下：

| 变量 | 作用 | 当前开发关注点 |
| --- | --- | --- |
| `DATABASE_URL` | 数据库连接 | 本地可用 SQLite；Docker 使用 PostgreSQL |
| `TASKS_MODE` | 任务执行方式 | `inline` 便于调试；`celery` 使用 Redis Worker |
| `STORAGE_BACKEND` | 对象存储后端 | `minio` 或本地存储 |
| `MINIO_ENDPOINT` / `MINIO_ACCESS_KEY` / `MINIO_SECRET_KEY` | MinIO 连接 | 本地通常为 `127.0.0.1:9000` |
| `MINIO_BUCKET` | 文件 bucket | 业务文件 bucket |
| `IMPORT_DIR` | 本地导入目录 | 只读取 PDF |
| `ELASTICSEARCH_URL` / `ELASTICSEARCH_INDEX` | 关键词检索 | ES 地址和索引名 |
| `MILVUS_URI` / `MILVUS_COLLECTION` | 向量存储 | collection 必须与 Profile 一致 |
| `EMBEDDING_BASE_URL` | 向量模型服务地址 | 可与聊天模型地址不同 |
| `EMBEDDING_API_KEY` | 向量服务密钥 | vLLM 使用启动时设置的 key |
| `EMBEDDING_MODEL` | 向量模型名 | 必须与服务端 served model 一致 |
| `EMBEDDING_DIM` | 向量维度 | Qwen3-Embedding-0.6B 当前配置为 1024 |
| `EMBEDDING_API_FORMAT` | 向量 API 格式 | vLLM `/v2/embed` 使用 `vllm` |
| `EMBEDDING_QUERY_INPUT_TYPE` | 查询 input type | vLLM 使用 `query` |
| `EMBEDDING_DOCUMENT_INPUT_TYPE` | 文档 input type | vLLM 使用 `document` |
| `OPENAI_BASE_URL` / `OPENAI_API_KEY` / `CHAT_MODEL` | 聊天模型服务 | Agent 生成回答和工具调用 |
| `LITEPARSE_OCR_ENABLED` | LiteParse OCR 开关 | 首期默认关闭 |

本地 WSL vLLM 使用 Qwen3 Embedding 时，典型配置为：

```env
EMBEDDING_BASE_URL=http://127.0.0.1:8001
EMBEDDING_API_KEY=local-key
EMBEDDING_MODEL=Qwen/Qwen3-Embedding-0.6B
EMBEDDING_DIM=1024
EMBEDDING_API_FORMAT=vllm
EMBEDDING_QUERY_INPUT_TYPE=query
EMBEDDING_DOCUMENT_INPUT_TYPE=document
```

`EMBEDDING_API_FORMAT=vllm` 时，后端会请求 `/v2/embed`；如果使用 OpenAI 兼容的 `/v1/embeddings`，应改为 `openai` 并配置对应的 base URL。

## 10. 本地开发和调试

在 `backend` 目录执行：

```powershell
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

开发库的 `0001_integer_public_ids` 迁移会重建业务表；容器镜像启动 API 时也会自动执行 `alembic upgrade head`。生产环境不能直接复用这条会清空数据的开发迁移。

如果使用 Redis/Celery：

```powershell
uv run celery -A app.workers.celery_app:celery_app worker --loglevel=INFO --pool=solo
```

Windows 本地调试 Celery 推荐 `--pool=solo`；如果只想在 VS Code 中断点调试导入逻辑，可以将 `TASKS_MODE=inline`，上传文件后直接在 `app/workers/tasks.py` 的 `ingest_file()` 设置断点。

运行测试：

```powershell
uv run pytest -q
```

单独测试本地 vLLM Embedding：

```powershell
uv run python scripts/test_vllm_embedding.py
```

该脚本会检查健康状态、模型列表和实际 Embedding 请求，并校验返回向量维度。它需要后端配置中的 `EMBEDDING_*` 参数正确，且 vLLM 服务可从当前环境访问。

VS Code 调试后端时，使用模块启动方式可以避免工作目录差异：

```json
{
  "name": "FastAPI Debug",
  "type": "debugpy",
  "request": "launch",
  "module": "uvicorn",
  "args": ["app.main:app", "--host", "127.0.0.1", "--port", "8000"],
  "cwd": "${workspaceFolder}",
  "justMyCode": true
}
```

如果任务模式为 Celery，需要单独启动 Worker；API 进程不会执行 `.delay()` 派发后的任务。

## 11. 测试覆盖

当前测试位于 `tests/`：

- `test_parser.py`：文本切分和解析相关行为。
- `test_searcher.py`：动态 EmbeddingModel、VectorIndexSink 和 RRF 融合。
- `test_rag_components.py`：Profile、索引/检索组件契约。
- `test_storage_and_clients.py`：对象存储和模型客户端。
- `test_management.py`：工作区、文件、Agent、记忆和工具管理。
- `test_api_contracts.py`：API 路由契约。
- `test_folders.py`：一级文件夹创建、名称校验、工作区隔离和文件归档。
- `test_worker_tasks.py`：文件导入任务。
- `scripts/test_vllm_embedding.py`：真实 vLLM 服务连通性，不属于离线单元测试。

真实 ES、Milvus、MinIO、Redis 和 vLLM 联调属于集成测试，需要先启动对应服务。

## 12. 当前限制和已知问题

- 文件解析首期只支持 PDF；图片、音频、DOCX、XLSX、PPTX 尚未接入解析器。
- 写入只支持 Markdown、TXT 和 HTML；不支持 PDF/DOCX/XLSX/PPTX 写回。
- 当前没有独立的“报告生成” REST API；可以通过 Agent 对话生成 Markdown/HTML 内容，再使用写文件工具保存。
- 当前没有登录、多租户和复杂权限模型。
- Profile Registry 当前是内存对象，默认只有一个 Profile，尚未持久化到数据库或提供管理 API。
- `/runs/{run_id}/events` 仍是一次性运行快照；对话实时输出使用 `/conversations/{conversation_id}/messages/stream`，由 Agent 运行过程推送工具状态和模型回答增量。
- 开发库已接入 Alembic；当前 `0001_integer_public_ids` 会重建旧版业务表，生产环境需要先实施保留数据的 backfill 迁移。
- 当前没有 OCR 质量评测、RAG 评测集或 Agent 轨迹评测。
- 不允许任意代码生成/执行，也不允许 Agent 直接修改宿主机导入目录。

### vLLM/CUDA 注意事项

如果 vLLM 日志出现 `CUDA driver version is insufficient for CUDA runtime version`，通常不是 REST 请求格式问题，而是 vLLM 使用的 CUDA runtime/FlashAttention 版本高于当前驱动支持的版本。当前环境需要保持 NVIDIA Driver `576.52`、CUDA `12.9` 对应的软件栈，避免加载 CUDA 13 runtime 的 vLLM/FlashAttention 二进制。后端脚本可以确认接口和维度，但不能修复 vLLM 进程自身的 CUDA 运行时崩溃。

## 13. 扩展方式

### 增加文件解析器

实现 `DocumentParser`，在 `supports()` 中声明文件类型，在 `parse()` 中返回 `ParsedPage`，然后注册到 `parser_registry`。索引和检索模块只依赖标准化后的页面文本，不需要感知具体解析库。

### 增加索引后端

实现 `IndexSink`，接收相同的 `chunks` 和 `IndexProfile`。如果是向量后端，继续通过 `VectorStore` 接口隔离具体 SDK，并在 `validate_profile()` 中校验集合、维度和模型绑定。

### 增加检索后端

实现 `Retriever.search(db, RetrievalQuery)` 并返回 `Evidence`。然后在 `HybridRetriever` 中增加结果集或替换融合策略。

### 增加模型

实现 `LLMModel` 或 `EmbeddingModel`。Embedding 实例需要提供稳定的 `model_name` 和 `dimension`，并绑定到对应的 `IndexProfile`；不能仅凭配置字符串直接混用已有向量集合。

### 接入 LangGraph 持久化和审批

后续可以为 Agent 图增加 checkpointer、interrupt/resume 和人工审批节点，将工具调用审批、长任务恢复和实时事件统一纳入运行状态。当前 `AgentRun`、`Message` 和 `Memory` 已提供业务层持久化基础。

## 14. 本次新增接口和能力

### 14.1 文件排序

`GET /api/v1/files` 新增：

- `sort_by`：`name`、`created_at`、`updated_at`、`size`、`mime_type`、`status`。
- `sort_order`：`asc` 或 `desc`，默认 `desc`。

排序字段由服务端白名单控制，并以 `id` 作为稳定的第二排序字段。前端文件管理器同步提供名称、更新时间、创建时间、类别、大小和升降序选择。

### 14.2 直接检索

`POST /api/v1/retrieval/search` 请求体：

```json
{
  "query": "部署步骤",
  "workspace_id": 1,
  "workspace_ids": [1, 2],
  "limit": 8,
  "profile_id": "default-pdf-qwen3-embedding",
  "sources": ["elasticsearch", "milvus"]
}
```

`workspace_ids` 为空数组表示不检索知识库；未传该字段时保持原有 `workspace_id` 过滤行为。

`sources` 可只选择 `elasticsearch` 或 `milvus`；省略时同时执行两路并使用 RRF 融合。单路不可用不会阻断另一条检索链路，两路均无结果时使用 PostgreSQL 文本 fallback。

Agent 的 `retrieve_knowledge` 工具也接受可选 `sources` 数组，因此可以在需要时单独验证关键词检索或向量检索。

### 14.3 Agent 文件工具

`get_file_stats` 提供数据库文件统计，默认 Agent 可调用，自定义 Agent 需加入 `allowed_tools`。参数 `{}` 统计本轮全部选中知识库；可选 `workspace_id` 只能缩小已有范围。返回 `total` 和 `workspaces`，包含总文件数、PDF 数、流程完成数、未完成索引数、处理中/失败/删除中数量和 `by_status`。统计通过 SQL 聚合完成，不读取 MinIO，不按版本重复计数。`not_indexed_files` 按非 `completed` 且非删除中的状态统计；`completed` 仅表示流程完成，未核验 Elasticsearch/Milvus 的实时索引存在性。完整接口说明见 `docs/api.md`。

除 `read_file`、`write_text_file` 外，Agent 新增：

| 工具 | 参数 | 说明 |
| --- | --- | --- |
| `glob` | `pattern`、`limit` | 按虚拟路径模式查找当前工作区文件 |
| `grep` | `pattern`、`glob`、`ignore_case`、`max_results` | 搜索工作区文件内容，返回文件、路径、行号和文本 |
| `bash` | `command` | 受限虚拟命令：`ls`、`cat`、`head`、`tail`、`wc`、`glob`、`grep` |

文件工具使用服务端传入的本轮 `workspace_ids` 作为访问范围，支持多个知识库；未传时兼容单个 `workspace_id`。显式空数组表示未选择知识库，不会回退到旧范围或搜索所有文件；工具会提示先选择知识库。模型无需在工具参数中提供工作区 ID。查找结果包含 `workspace_id`；读写文件必须属于选中范围，写入仍需 `confirm=true`。虚拟命令遇到多个同名文件时，提示使用 `read_file` 按 `file_id` 读取。`bash` 不调用 `subprocess`，拒绝命令串、管道、重定向、环境变量和宿主机路径。Agent 配置仍须将工具加入 `allowed_tools`，并且在 `tool_definitions` 中启用。

### 14.4 TODO

新增 `todos` 表和 `TodoItem` 模型，主键为自增整数。接口如下：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/todos` | 按 `workspace_id`、`conversation_id`、`status` 查询 |
| POST | `/api/v1/todos` | 创建 TODO |
| GET | `/api/v1/todos/{todo_id}` | 获取 TODO |
| PATCH | `/api/v1/todos/{todo_id}` | 更新 TODO |
| DELETE | `/api/v1/todos/{todo_id}` | 删除 TODO |

TODO 状态为 `pending`、`in_progress`、`completed`、`cancelled`；完成时自动写入 `completed_at`。Agent 使用 `manage_todos` 管理当前对话或工作区 TODO，并校验范围归属。

数据库迁移当前为 `0006_message_workspace_ids`。开发数据库执行 `uv run alembic upgrade head` 即可补齐表结构；新增迁移对已由 `0001` 通过模型创建的空数据库也保持幂等。
