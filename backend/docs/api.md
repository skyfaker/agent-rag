# Knowledge Agent Backend 接口文档

> 文档版本：`0.1.0`  
> 更新时间：2026-09-03  
> 适用代码：`backend/app`

本文档根据当前 FastAPI 路由、Pydantic Schema 和服务层实现整理。接口的交互式文档仍由服务自动提供：

- Swagger UI：`GET /docs`
- ReDoc：`GET /redoc`
- OpenAPI JSON：`GET /openapi.json`

## 1. 基本约定

### 1.1 服务地址

本地开发默认地址：

```text
http://127.0.0.1:8000
```

Docker 部署时，通常通过前端或 Nginx 访问：

```text
http://localhost:8080
```

本文档中的 `{base_url}` 表示实际服务地址，`/api/v1` 是业务接口前缀。

### 1.2 鉴权与跨域

当前版本没有登录、Token、租户或权限认证机制。请求不需要 `Authorization` 请求头。

跨域来源由 `CORS_ORIGINS` 配置，默认允许：

```text
http://localhost:5173,http://localhost
```

### 1.3 请求与响应

- JSON 请求使用 `Content-Type: application/json`。
- 文件上传使用 `multipart/form-data`。
- 时间字段使用 ISO 8601 格式，例如 `2026-09-03T04:00:00Z`。
- 成功的删除接口返回 HTTP `204 No Content`，响应体为空。
- 接口当前没有统一的 envelope，业务响应直接返回对象、数组、二进制内容或 SSE 流。
- 文件和记忆列表的 `limit` 服务端实际限制在 `1..500`。

### 1.4 ID 约定

业务资源的数据库主键统一为 PostgreSQL/SQLite 自增整数 `id`，表内关联、API 路径/参数以及对外响应中的资源标识都直接使用该整数 ID。

Chunk 额外提供 `chunk_key`，作为跨重新解析/重新索引保持稳定的向量和检索文档标识；`chunk_key` 不对外作为主键暴露。

### 1.5 幂等请求

文件上传、文件删除、文件写入、文件重建索引、对话发送消息以及有副作用的工具执行支持可选的 `Idempotency-Key` 请求头。客户端应为一次业务操作生成唯一 key，并在超时或网络错误后使用同一个 key 重试：

```text
Idempotency-Key: 7f0f3b7e-0f2f-4be9-8c84-8a5e3e40d6d8
```

- 相同作用域和相同 key、请求参数相同：返回第一次操作的结果，不会重复创建文件版本、任务、消息或记忆。
- 相同作用域和相同 key、请求参数不同：返回 `409`。
- 第一次请求仍在处理中：返回 `409`，稍后使用相同 key 重试。
- key 可选；未携带时保持原有行为，因此不建议对会重试的写请求省略它。

幂等记录保存在 `idempotency_records` 表中，记录请求摘要、状态、trace_id 和关联资源。该表的主键为数据库自增整数，`resource_id` 保存关联资源的整数 ID。

### 1.6 错误格式

服务层预期错误返回：

```json
{
  "detail": "文件不存在"
}
```

常见状态码：

| 状态码 | 含义 |
| --- | --- |
| `200` | 请求成功 |
| `204` | 删除成功，无响应体 |
| `400` | 业务参数或业务状态不合法 |
| `404` | 资源不存在 |
| `422` | FastAPI/Pydantic 请求参数校验失败 |
| `500` | 未处理的服务或依赖异常 |

参数校验错误的默认格式：

```json
{
  "detail": [
    {
      "loc": ["body", "content"],
      "msg": "Field required",
      "type": "missing"
    }
  ]
}
```

## 2. 接口总览

| 模块 | 方法 | 路径 |
| --- | --- | --- |
| 健康检查 | GET | `/health` |
| 工作区 | GET | `/api/v1/workspaces` |
| 工作区 | POST | `/api/v1/workspaces` |
| 文件 | GET | `/api/v1/files` |
| 文件 | POST | `/api/v1/files/upload` |
| 文件 | POST | `/api/v1/files/import-directory` |
| 文件夹 | GET | `/api/v1/workspaces/{workspace_id}/folders` |
| 文件夹 | POST | `/api/v1/workspaces/{workspace_id}/folders` |
| 文件夹 | DELETE | `/api/v1/workspaces/{workspace_id}/folders/{folder_id}` |
| 文件 | GET | `/api/v1/files/{file_id}` |
| 文件 | DELETE | `/api/v1/files/{file_id}` |
| 文件 | PUT | `/api/v1/files/{file_id}/folder` |
| 文件 | GET | `/api/v1/files/{file_id}/content` |
| 文件 | PUT | `/api/v1/files/{file_id}/content` |
| 文件 | GET | `/api/v1/files/{file_id}/versions` |
| 文件 | GET | `/api/v1/files/{file_id}/versions/{version_number}/content` |
| 文件 | POST | `/api/v1/files/{file_id}/reindex` |
| Agent | GET | `/api/v1/agents` |
| Agent | POST | `/api/v1/agents` |
| Agent | GET | `/api/v1/agents/{agent_id}` |
| Agent | PATCH | `/api/v1/agents/{agent_id}` |
| Agent | DELETE | `/api/v1/agents/{agent_id}` |
| 设置 | GET | `/api/v1/settings` |
| 设置 | PUT | `/api/v1/settings` |
| 模型配置 | GET/POST | `/api/v1/settings/models` |
| 模型配置 | GET/PATCH/DELETE | `/api/v1/settings/models/{model_id}` |
| 模型连接测试 | POST | `/api/v1/settings/models/test-connection` |
| 模型连接测试 | POST | `/api/v1/settings/models/{model_id}/test-connection` |
| Prompt 配置 | GET/POST | `/api/v1/settings/prompts` |
| Prompt 配置 | GET/PATCH/DELETE | `/api/v1/settings/prompts/{prompt_id}` |
| 对话 | GET | `/api/v1/conversations` |
| 对话 | POST | `/api/v1/conversations` |
| 对话 | PATCH | `/api/v1/conversations/{conversation_id}` |
| 对话消息 | GET | `/api/v1/conversations/{conversation_id}/messages` |
| 对话消息 | POST | `/api/v1/conversations/{conversation_id}/messages` |
| 对话消息流 | POST | `/api/v1/conversations/{conversation_id}/messages/stream` |
| 任务 | GET | `/api/v1/tasks` |
| 任务 | GET | `/api/v1/tasks/{task_id}` |
| 工具 | GET | `/api/v1/tools` |
| 工具 | POST | `/api/v1/tools` |
| 工具 | PATCH | `/api/v1/tools/{name}` |
| 工具 | DELETE | `/api/v1/tools/{name}` |
| 工具执行 | POST | `/api/v1/tools/{name}/execute` |
| 记忆 | GET | `/api/v1/memories` |
| 记忆 | POST | `/api/v1/memories` |
| 记忆 | GET | `/api/v1/memories/{memory_id}` |
| 记忆 | PATCH | `/api/v1/memories/{memory_id}` |
| 记忆 | DELETE | `/api/v1/memories/{memory_id}` |
| Agent 运行 | GET | `/api/v1/runs` |
| Agent 运行 | GET | `/api/v1/runs/{run_id}` |
| Agent 运行事件 | GET | `/api/v1/runs/{run_id}/events` |

## 3. 健康检查

### GET `/health`

检查 API 进程是否正常运行。

响应 `200`：

```json
{
  "status": "ok",
  "service": "Knowledge Agent"
}
```

## 4. 工作区接口

### GET `/api/v1/workspaces`

获取工作区列表，按 `created_at` 倒序返回。

响应 `200`：`WorkspaceOut[]`

```json
[
  {
    "id": 1,
    "name": "默认工作区",
    "description": "个人知识库",
    "created_at": "2026-09-03T04:00:00Z"
  }
]
```

### POST `/api/v1/workspaces`

创建工作区。

请求体 `WorkspaceCreate`：

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `name` | string | 是 | - | 工作区名称；数据库要求唯一 |
| `description` | string | 否 | `""` | 工作区描述 |

请求示例：

```json
{
  "name": "研发资料",
  "description": "后端和架构相关文档"
}
```

响应 `200`：`WorkspaceOut`

资源不存在时返回 `404`；名称重复等数据库异常当前没有单独转换为业务错误。

## 5. 文件接口

文件属于某个工作区，并在上传或写入后创建索引任务。

文件状态通常按以下流程变化：

```text
uploading -> parsing -> vectorizing -> completed
                                      └-> failed
```

删除过程中可能依次处于 `deleting`、`deleting_index`、`deleting_storage`、`deleting_database` 状态。客户端可以并行轮询 `GET /api/v1/files/{file_id}` 展示删除阶段；删除完成后该接口返回 `404`。使用 Celery 时，上传或写入接口返回时任务可能尚未完成；客户端应通过文件状态和任务列表查询进度。

### 5.1 GET `/api/v1/files`

获取文件列表，按 `updated_at` 倒序返回。

查询参数：

| 参数 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `workspace_id` | integer | 否 | - | 按工作区过滤 |
| `status` | string | 否 | - | 按状态过滤，如 `completed`、`failed` |
| `source` | string | 否 | - | 按来源过滤：通常为 `upload` 或 `directory` |
| `folder_id` | integer | 否 | - | 按文件夹过滤；不传表示不限制文件夹，文件自身的 `folder_id` 为 `null` 表示知识库根目录 |
| `limit` | integer | 否 | `100` | 服务端限制在 `1..500` |
| `sort_by` | string | 否 | `updated_at` | `name`、`created_at`、`updated_at`、`size`、`mime_type` 或 `status` |
| `sort_order` | string | 否 | `desc` | `asc` 或 `desc` |

响应 `200`：`FileOut[]`

### 5.2 POST `/api/v1/files/upload`

上传 PDF 文件。

查询参数：

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `workspace_id` | integer | 是 | 目标工作区 ID |
| `folder_id` | integer | 否 | 目标文件夹 ID；不传则上传到知识库根目录 |

表单字段：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `upload` | file | 是 | 待上传文件；当前仅接受文件名后缀为 `.pdf` 的文件 |

请求示例：

```bash
curl -X POST "{base_url}/api/v1/files/upload?workspace_id=1" \
  -F "upload=@./manual.pdf"
```

响应 `200`：`FileOut`

上传成功后会创建第 1 个文件版本和一个 `ingest` 任务。服务端会检查内容前缀；扩展名为 `.pdf` 但内容实际为 HTML 页面时返回 `400`，不会创建文件记录。`tasks_mode=celery` 时，返回的 `status` 通常先为 `uploading`；`tasks_mode=inline` 时可能在返回前完成解析。

### 5.3 PUT `/api/v1/files/{file_id}/folder`

移动文件到知识库根目录或某个一级文件夹。文件夹不支持嵌套，因此目标只能是当前文件所属知识库的文件夹。

请求体：

```json
{
  "folder_id": 12
}
```

将文件移回根目录时传入：

```json
{
  "folder_id": null
}
```

响应 `200`：`FileOut`

### 5.4 文件夹接口

#### GET `/api/v1/workspaces/{workspace_id}/folders`

获取知识库下的一级文件夹，按名称排序。每个文件夹返回 `file_count` 文件数量。

响应 `200`：`FolderOut[]`

#### POST `/api/v1/workspaces/{workspace_id}/folders`

在知识库根目录创建一级文件夹。请求体：

```json
{
  "name": "年度报告"
}
```

文件夹名称不能包含 `/` 或 `\\`，同一知识库中名称不区分大小写且不能重复。文件夹下不能继续创建文件夹。

#### DELETE `/api/v1/workspaces/{workspace_id}/folders/{folder_id}`

删除知识库中的一级文件夹。默认仅删除文件夹，文件会移动回知识库根目录；传入 `delete_files=true` 时，同时删除文件夹中的全部文件及其索引、分块和存储对象。

查询参数：

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `delete_files` | boolean | 否 | 默认 `false`；为 `true` 时同时删除文件夹内的文件 |

### 5.5 检索接口

#### POST `/api/v1/retrieval/search`

执行 Elasticsearch、Milvus 的混合检索。请求体：

```json
{
  "query": "部署步骤",
  "workspace_id": 1,
  "workspace_ids": [1, 2],
  "limit": 8,
  "sources": ["elasticsearch", "milvus"]
}
```

`workspace_ids` 用于按一个或多个知识库过滤；传空数组表示不检索知识库。未传 `workspace_id` 和 `workspace_ids` 时，保持兼容行为，表示不限制知识库范围。

`sources` 可只选择 `elasticsearch` 或 `milvus`；省略时查询两者并使用 RRF 融合。单个后端不可用时会保留另一个后端的结果；两者均没有结果时使用 PostgreSQL 文本 fallback。

### 5.6 POST `/api/v1/files/import-directory`

导入后端配置的 `IMPORT_DIR` 目录及其子目录中的 PDF 文件。

查询参数：

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `workspace_id` | integer | 是 | 目标工作区 ID |

响应 `200`：

```json
{
  "imported": 3
}
```

只导入后缀为 `.pdf` 的文件；目录不存在时返回 `404`。

可能的业务错误：

- `404`：目标工作区或导入目录不存在。
- `400`：文件不是 PDF，返回 `当前仅支持 PDF 文件导入`。

### 5.6 GET `/api/v1/files/{file_id}`

获取文件元数据。

路径参数：

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `file_id` | string | 是 | 文件 ID |

响应 `200`：`FileOut`

文件不存在时返回 `404`。

### 5.7 GET `/api/v1/files/{file_id}/content`

读取文件当前版本的原始内容。

响应 `200`：二进制内容，响应头：

```text
Content-Type: <文件 MIME 类型>
Content-Disposition: inline; filename="<文件名>"
```

该接口不是 JSON 响应。文件不存在或对象存储中内容不可读时分别返回 `404` 或依赖异常。

### 5.8 PUT `/api/v1/files/{file_id}/content`

写入文本文件的新版本，并创建重新索引任务。

当前仅允许扩展名为 `.md`、`.txt`、`.html`、`.htm` 的文件。

请求体 `FileWriteRequest`：

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `content` | string | 是 | - | UTF-8 文本内容 |
| `confirm` | boolean | 否 | `false` | 是否确认写入；当前 HTTP 接口接受 `false`，该值会写入审计记录 |

请求示例：

```json
{
  "content": "# 新的知识库笔记\n\n正文内容。",
  "confirm": true
}
```

响应 `200`：`FileOut`。服务会创建递增版本号和 `ingest` 任务，并将当前文件状态重置为 `uploading`。

可能的业务错误：

- `404`：文件不存在。
- `400`：文件类型不可写，返回 `首期仅支持 Markdown、TXT 和 HTML 写入`。

### 5.9 GET `/api/v1/files/{file_id}/versions`

获取文件版本列表，按 `version` 倒序返回。

响应 `200`：`FileVersionOut[]`

```json
[
  {
    "id": 3,
    "file_id": 2,
    "version": 2,
    "content_hash": "sha256-hex",
    "size": 1280,
    "created_at": "2026-09-03T04:05:00Z"
  }
]
```

### 5.10 GET `/api/v1/files/{file_id}/versions/{version_number}/content`

读取指定版本的原始内容。

响应 `200`：二进制内容，除 `Content-Type` 和 `Content-Disposition` 外还返回：

```text
X-File-Version: <版本号>
```

文件或指定版本不存在时返回 `404`。

### 5.11 GET `/api/v1/files/{file_id}/chunks`

读取文件解析后持久化到数据库的 Chunk 列表。

查询参数：

| 参数 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `version_number` | integer | 否 | - | 只返回指定文件版本的 Chunk；版本不存在时返回 `404` |
| `page_number` | integer | 否 | - | 只返回指定页码的 Chunk |
| `offset` | integer | 否 | `0` | 跳过的记录数，小于 `0` 时按 `0` 处理 |
| `limit` | integer | 否 | `100` | 返回数量，服务端限制在 `1..500` |

响应 `200`：`ChunkOut[]`，按 `page_number`、`id` 升序返回。

```json
[
  {
    "id": 4,
    "file_id": 2,
    "file_version_id": 3,
    "workspace_id": 1,
    "text": "解析后的文本内容",
    "page_number": 1,
    "section_title": null,
    "metadata_json": {"file_name": "manual.pdf"}
  }
]
```

文件不存在时返回 `404`。

### 5.12 POST `/api/v1/files/{file_id}/reindex`

为已有文件创建重新解析和索引任务。

响应 `200`：`TaskOut`。文件状态会先设置为 `parsing`。

### 5.13 DELETE `/api/v1/files/{file_id}`

删除文件及其关联资源：

- 对象存储中的当前文件和历史版本；
- 数据库中的文件版本、文本块和导入任务；
- 索引中的文件数据；
- 文件删除审计记录。

响应 `204`，无响应体。文件不存在时返回 `404`。

## 6. Agent 接口

### 6.1 GET `/api/v1/agents`

获取 Agent 列表，按创建时间倒序返回。

响应 `200`：`AgentOut[]`

### 6.2 POST `/api/v1/agents`

创建 Agent。

请求体 `AgentCreate`：

| 字段 | 类型 | 必填 | 默认值 | 约束或说明 |
| --- | --- | --- | --- | --- |
| `name` | string | 是 | - | Agent 名称；数据库要求唯一 |
| `description` | string | 否 | `""` | 描述 |
| `system_prompt` | string | 否 | `""` | 系统提示词 |
| `model_profile` | object | 否 | `{}` | 模型配置；结构由模型客户端解释 |
| `allowed_tools` | string[] | 否 | `[]` | 允许使用的内置工具名 |
| `allowed_subagents` | string[] | 否 | `[]` | 允许委派的 Agent ID |
| `workspace_policy` | string | 否 | `workspace_write` | 工作区访问策略 |
| `max_steps` | integer | 否 | `8` | `1..50` |
| `status` | string | 否 | `draft` | Agent 状态；当前为普通字符串 |

当前已注册的内置工具：

```text
retrieve_knowledge
read_file
write_text_file
save_memory
delegate_to_agent
```

当 `allowed_tools` 传空数组时，服务会默认设置为 `retrieve_knowledge`。当配置了 `allowed_subagents` 但未配置 `delegate_to_agent` 时，服务会自动追加该工具。

响应 `200`：`AgentOut`。在请求字段基础上增加 `id`、`version` 和 `created_at`，例如：

```json
{
  "id": 5,
  "version": 1,
  "created_at": "2026-09-03T04:00:00Z"
}
```

工具名不存在时返回 `400`；子 Agent ID 不存在时返回 `400`。

### 6.3 GET `/api/v1/agents/{agent_id}`

获取 Agent 详情。响应 `200`：`AgentOut`；不存在时返回 `404`。

### 6.4 PATCH `/api/v1/agents/{agent_id}`

部分更新 Agent 配置。请求体 `AgentUpdate` 的所有字段均可选：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `name` | string \| null | 名称 |
| `description` | string \| null | 描述 |
| `system_prompt` | string \| null | 系统提示词 |
| `model_profile` | object \| null | 模型配置 |
| `allowed_tools` | string[] \| null | 允许使用的工具 |
| `allowed_subagents` | string[] \| null | 允许委派的 Agent ID |
| `workspace_policy` | string \| null | 工作区策略 |
| `max_steps` | integer \| null | `1..50` |
| `status` | string \| null | 状态 |

每次 PATCH 成功都会使 `version` 加 1。响应 `200`：更新后的 `AgentOut`。

### 6.5 DELETE `/api/v1/agents/{agent_id}`

删除 Agent。响应 `204`；不存在时返回 `404`。

### 6.6 运行设置

运行设置用于配置当前本机实例默认使用的 LLM、Embedding 模型和 Agent 系统提示词。设置保存到数据库中的默认模型配置和系统 Prompt 配置；如果数据库尚未初始化，会读取后端环境变量作为初始值。

#### GET `/api/v1/settings`

返回数据库默认配置；数据库尚未有配置时，会从环境变量和旧版本本地覆盖值初始化。响应字段包括：

```json
{
  "llm": {
    "id": 1,
    "name": "default-llm",
    "kind": "llm",
    "base_url": "https://api.openai.com/v1",
    "api_key": "",
    "model": "gpt-4o-mini",
    "temperature": null,
    "max_tokens": null,
    "top_p": null
  },
  "embedding": {
    "id": 2,
    "name": "default-embedding",
    "kind": "embedding",
    "base_url": "https://api.openai.com/v1",
    "api_key": "",
    "model": "text-embedding-3-small",
    "dimension": 1536,
    "api_format": "openai",
    "query_input_type": "query",
    "document_input_type": "document",
    "timeout": 60
  },
  "system_prompt": "..."
}
```

#### PUT `/api/v1/settings`

保存当前实例的运行配置。`llm`、`embedding`、`prompt` 和兼容字段 `system_prompt` 均可传；LLM 的 `temperature`、`max_tokens`、`top_p` 可传 `null` 以恢复为服务默认值。修改 Embedding 模型或维度后，需要重新解析已有文件。

模型配置的 `kind` 只能是 `llm` 或 `embedding`。模型配置通过 `POST/PATCH /api/v1/settings/models` 管理，`POST /api/v1/settings/models/{model_id}/default` 设置默认配置；Prompt 配置通过对应的 `/prompts` 路径管理，`prompt_type` 支持 `system`、`query`、`tool`、`custom`。每种模型类型和每种 Prompt 类型最多使用一个默认配置。

#### PUT `/api/v1/settings` 请求体

`llm`、`embedding`、`prompt` 和兼容字段 `system_prompt` 均为可选。`prompt` 用于更新默认系统 Prompt；只传 `system_prompt` 时会更新名为 `default-system` 的默认系统 Prompt。

```json
{
  "llm": {
    "base_url": "http://127.0.0.1:8000/v1",
    "api_key": "local-llm-key",
    "model": "Qwen/Qwen3-32B",
    "temperature": 0.2,
    "max_tokens": 4096,
    "top_p": 0.9
  },
  "embedding": {
    "base_url": "http://127.0.0.1:8001",
    "api_key": "local-embedding-key",
    "model": "Qwen/Qwen3-Embedding-0.6B",
    "dimension": 1024,
    "api_format": "vllm",
    "query_input_type": "query",
    "document_input_type": "document",
    "timeout": 60
  },
  "prompt": {
    "name": "default-system",
    "content": "优先使用知识库证据回答，并引用文件和页码。",
    "description": "知识库问答默认系统提示词",
    "variables": []
  }
}
```

#### 模型配置接口

模型配置请求体 `ModelConfigCreate`：

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `name` | string | 是 | - | 配置名称；同一 `kind` 下不能重复 |
| `kind` | `llm` \| `embedding` | 是 | - | 模型类型；创建后不可修改 |
| `base_url` | string | 否 | `""` | OpenAI-compatible 服务地址 |
| `api_key` | string | 否 | `""` | 服务密钥 |
| `model` | string | 否 | `""` | 服务端模型名称 |
| `dimension` | integer \| null | 否 | `null` | Embedding 向量维度；LLM 可不传 |
| `config` | object | 否 | `{}` | 额外参数 |
| `enabled` | boolean | 否 | `true` | 是否允许设为默认和被运行时使用 |
| `is_default` | boolean | 否 | `false` | 是否设为该类型默认配置 |

`config` 常用参数为：LLM 使用 `temperature`、`max_tokens`、`top_p`；Embedding 使用 `api_format`、`query_input_type`、`document_input_type`、`timeout`。也可以通过顶层 `PUT /api/v1/settings` 传入这些字段。

##### GET `/api/v1/settings/models`

查询模型配置。可选查询参数 `kind=llm` 或 `kind=embedding`。响应为 `ModelConfigOut[]`，示例：

```json
[
  {
    "id": 1,
    "name": "default-llm",
    "kind": "llm",
    "base_url": "http://127.0.0.1:8000/v1",
    "api_key": "local-llm-key",
    "model": "Qwen/Qwen3-32B",
    "dimension": null,
    "config": {"temperature": 0.2, "max_tokens": 4096, "top_p": 0.9},
    "enabled": true,
    "is_default": true,
    "created_at": "2026-09-04T10:00:00Z",
    "updated_at": "2026-09-04T10:00:00Z"
  }
]
```

##### POST `/api/v1/settings/models`

创建模型配置，响应 `200`：创建后的 `ModelConfigOut`。同一类型和名称已存在时返回 `409`。

##### GET `/api/v1/settings/models/{model_id}`

获取单个模型配置；不存在时返回 `404`。

##### PATCH `/api/v1/settings/models/{model_id}`

部分更新模型配置，请求体为 `ModelConfigUpdate`，字段与 `ModelConfigCreate` 相同但全部可选，`kind` 不可修改。响应 `200`：更新后的 `ModelConfigOut`。

##### POST `/api/v1/settings/models/{model_id}/default`

将模型配置设为默认。默认配置按 `kind` 隔离，设置 LLM 默认值不会影响 Embedding 默认值。禁用的配置不能设为默认，返回 `400`。

##### POST `/api/v1/settings/models/test-connection`

测试前端表单中的未保存模型配置。请求体使用 `ModelConnectionTestRequest`：

```json
{
  "kind": "embedding",
  "base_url": "http://127.0.0.1:8001",
  "api_key": "local-key",
  "model": "Qwen/Qwen3-Embedding-0.6B",
  "dimension": 1024,
  "config": {
    "api_format": "vllm",
    "query_input_type": "query",
    "document_input_type": "document",
    "timeout": 60
  }
}
```

LLM 会调用 OpenAI-compatible 服务的模型列表接口验证地址、密钥和服务可用性；Embedding 会发送一条最小测试文本，并校验返回向量和配置维度。该接口不会保存配置，也不会修改默认模型。

##### POST `/api/v1/settings/models/{model_id}/test-connection`

读取数据库中的模型配置并执行同样的连接测试，不需要请求体。适合测试已保存配置。配置不存在时返回 `404`。

两个测试接口均返回 `ModelConnectionTestOut`，连接失败也返回 `200`，由 `ok` 字段表示结果，便于前端直接展示：

```json
{
  "ok": true,
  "kind": "embedding",
  "model": "Qwen/Qwen3-Embedding-0.6B",
  "message": "Embedding 连接成功，向量维度 1024",
  "latency_ms": 138.42,
  "error": null
}
```

失败示例中的 `ok` 为 `false`，具体原因位于 `error` 字段；API Key 不会写入日志。

##### DELETE `/api/v1/settings/models/{model_id}`

删除模型配置，响应 `204`。如果删除的是默认配置，会自动选择同类型的第一个启用配置作为新的默认配置；不存在时返回 `404`。

#### Prompt 配置接口

Prompt 配置请求体 `PromptConfigCreate`：

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `name` | string | 是 | - | Prompt 名称，必须唯一 |
| `prompt_type` | `system` \| `query` \| `tool` \| `custom` | 否 | `system` | Prompt 类型 |
| `content` | string | 是 | - | Prompt 正文，不能为空 |
| `description` | string | 否 | `""` | 配置说明 |
| `variables` | string[] | 否 | `[]` | Prompt 使用的变量名 |
| `enabled` | boolean | 否 | `true` | 是否启用 |
| `is_default` | boolean | 否 | `false` | 是否设为该类型默认配置 |

##### GET `/api/v1/settings/prompts`

查询 Prompt 配置。可选查询参数 `prompt_type=system|query|tool|custom`。响应为 `PromptConfigOut[]`。

##### POST `/api/v1/settings/prompts`

创建 Prompt 配置，响应 `200`：创建后的 `PromptConfigOut`。名称重复时返回 `409`。

##### GET `/api/v1/settings/prompts/{prompt_id}`

获取单个 Prompt 配置；不存在时返回 `404`。

##### PATCH `/api/v1/settings/prompts/{prompt_id}`

部分更新 Prompt 配置，请求体为 `PromptConfigUpdate`，字段与 `PromptConfigCreate` 相同但全部可选。响应 `200`：更新后的 `PromptConfigOut`。

##### POST `/api/v1/settings/prompts/{prompt_id}/default`

将 Prompt 设为其 `prompt_type` 对应的默认配置。禁用的 Prompt 不能设为默认，返回 `400`。

##### DELETE `/api/v1/settings/prompts/{prompt_id}`

删除 Prompt 配置，响应 `204`。如果删除的是默认配置，会自动选择同类型的第一个启用配置作为新的默认配置；不存在时返回 `404`。

默认 `system` Prompt 会注入 Agent 的系统消息。`query`、`tool` 和 `custom` 类型目前由配置接口管理，后续可由具体 Agent 或工作流按名称读取。

## 7. 对话与消息接口

### 7.1 POST `/api/v1/conversations`

创建对话，可选绑定工作区。

请求体 `ConversationCreate`：

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `title` | string | 否 | `新对话` | 对话标题 |
| `workspace_id` | integer \| null | 否 | `null` | 兼容单知识库选择；传入时必须存在 |
| `workspace_ids` | integer[] | 否 | `[]` | 选择一个或多个知识库；传空数组表示不绑定知识库，所有 ID 必须存在 |

响应 `200`：

```json
{
  "id": 6,
  "title": "研发问答",
  "workspace_id": null,
  "workspace_ids": [1, 2]
}
```

### 7.2 GET `/api/v1/conversations`

获取对话列表，置顶对话优先，其余按 `updated_at` 倒序返回。归档状态通过 `archived` 字段返回，由客户端决定是否展示。

响应 `200`：当前对话模型对象数组：

```json
[
  {
    "id": 6,
    "title": "研发问答",
    "workspace_id": null,
    "workspace_ids": [1, 2],
    "archived": false,
    "pinned": true,
    "created_at": "2026-09-03T04:00:00Z",
    "updated_at": "2026-09-03T04:06:00Z"
  }
]
```

### 7.3 PATCH `/api/v1/conversations/{conversation_id}`

更新对话侧边栏状态。字段均可选，至少提供一个字段。

请求体 `ConversationUpdate`：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `title` | string \| null | 对话名称，去除首尾空白后不能为空，最长 300 个字符 |
| `archived` | boolean \| null | 是否归档 |
| `pinned` | boolean \| null | 是否置顶 |

响应 `200`：更新后的 `ConversationOut`。对话不存在时返回 `404`。

### 7.4 GET `/api/v1/conversations/{conversation_id}/messages`

获取对话消息，按创建时间正序返回。

响应 `200`：`MessageOut[]`

```json
[
  {
    "id": 7,
    "conversation_id": 6,
    "role": "user",
    "content": "项目支持哪些文件类型？",
    "workspace_ids": [1, 2],
    "metadata_json": {},
    "created_at": "2026-09-03T04:06:00Z"
  },
  {
    "id": 8,
    "conversation_id": 6,
    "role": "assistant",
    "content": "当前首期支持 PDF 导入……",
    "workspace_ids": [1, 2],
    "metadata_json": {
      "evidence": [],
      "tool_trace": [],
      "run_id": 9
    },
    "created_at": "2026-09-03T04:06:02Z"
  }
]
```

对话不存在时返回 `404`。

### 7.5 POST `/api/v1/conversations/{conversation_id}/messages`

向对话发送消息并同步返回 Agent 回答。

请求体 `MessageCreate`：

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `content` | string | 是 | - | 用户问题，最小长度为 1 |
| `agent_id` | string \| null | 否 | `null` | 指定 Agent；不传则使用默认运行配置 |
| `workspace_ids` | integer[] \| null | 否 | `null` | 本次消息使用的知识库范围；传空数组表示本次不检索知识库；不传则沿用对话创建时的范围。服务端会保存本次解析后的实际范围 |

请求示例：

```json
{
  "content": "总结研发资料中的部署步骤",
  "agent_id": 5,
  "workspace_ids": [1, 2]
}
```

`workspace_ids` 只对当前消息生效，不会修改对话绑定的知识库。这样可以在同一对话中切换是否使用知识库检索；传空数组时，Agent 本次不会检索知识库。消息列表中的 `workspace_ids` 返回本轮实际使用的范围，前端可以据此在打开历史对话时恢复最后一轮的知识库选择。

响应 `200`：

```json
{
  "answer": "……",
  "workspace_ids": [1, 2],
  "evidence": [
    {
      "file_id": 2,
      "file_name": "部署手册.pdf",
      "page_number": 3,
      "text": "……"
    }
  ],
  "tool_trace": [
    {
      "name": "retrieve_knowledge",
      "arguments": {"query": "总结研发资料中的部署步骤"},
      "result": "{\"ok\":true,\"items\":[]}",
      "status": "completed"
    }
  ],
  "run_id": 9
}
```

接口会持久化用户消息、Agent 运行记录和助手消息。助手消息的 `metadata_json` 中包含 `evidence`、`tool_trace` 和 `run_id`。

如果指定的 Agent 不存在，返回 `404`。Agent 运行或模型/检索依赖失败时，运行记录会标记为 `failed`，随后返回对应的服务异常。

### 7.6 POST `/api/v1/conversations/{conversation_id}/messages/stream`

以 Server-Sent Events（SSE）流式发送消息。请求体与 7.4 相同，接口会持续推送按发生顺序排列的事件，直到 `done` 或 `error`。

响应头：

```text
Content-Type: text/event-stream
Cache-Control: no-cache
```

每条 SSE 消息的 `data` 是 JSON，事件类型通过 `type` 区分：

```text
data: {"type":"tool_trace","tool_trace":[{"name":"retrieve_knowledge","status":"running"}]}

data: {"type":"answer_delta","delta":"当前资料显示"}

data: {"type":"done","answer":"当前资料显示……","evidence":[],"tool_trace":[],"run_id":9,"workspace_ids":[1]}
```

`tool_trace` 事件用于更新工具调用时间线，`answer_delta` 是模型生成的增量文本，`done` 表示本轮已完成并包含最终答案、引用和运行信息。失败时推送：

```text
data: {"type":"error","message":"……"}
```

## 8. 任务接口

文件导入、重新索引和文件写入都会产生任务记录。

### 8.1 GET `/api/v1/tasks`

获取最近 100 条任务，按 `created_at` 倒序返回。

响应 `200`：`TaskOut[]`

### 8.2 GET `/api/v1/tasks/{task_id}`

获取任务详情。

响应 `200`：`TaskOut`

```json
{
  "id": 10,
  "kind": "ingest",
  "status": "completed",
  "progress": 100,
  "message": "索引完成",
  "payload": {
    "file_id": 2,
    "profile_id": "default"
  },
  "error": null,
  "created_at": "2026-09-03T04:00:01Z",
  "updated_at": "2026-09-03T04:00:08Z"
}
```

常见 `status`：`queued`、`running`、`completed`、`failed`。

任务不存在时返回 `404`。

## 9. 记忆接口

记忆支持三种作用域：

| `scope` | 绑定要求 | 对话运行时是否自动加载 |
| --- | --- | --- |
| `user` | 不能绑定 `workspace_id` 或 `conversation_id` | 是，所有对话 |
| `workspace` | 必须绑定有效 `workspace_id`，不能绑定对话 | 是，工作区内对话 |
| `conversation` | 必须绑定有效 `conversation_id` | 是，指定对话 |

### 9.1 GET `/api/v1/memories`

查询记忆，按 `created_at` 倒序返回。

查询参数：

| 参数 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `scope` | string | 否 | - | 作用域过滤 |
| `query` | string | 否 | - | 对 `content` 做不区分大小写的包含匹配 |
| `workspace_id` | string | 否 | - | 工作区过滤 |
| `conversation_id` | string | 否 | - | 对话过滤 |
| `limit` | integer | 否 | `100` | 服务端限制在 `1..500` |

响应 `200`：`MemoryOut[]`

### 9.2 POST `/api/v1/memories`

创建记忆。

请求体 `MemoryCreate`：

| 字段 | 类型 | 必填 | 默认值 | 约束或说明 |
| --- | --- | --- | --- | --- |
| `content` | string | 是 | - | 记忆内容 |
| `scope` | string | 否 | `user` | `user`、`workspace` 或 `conversation` |
| `source` | string | 否 | `user` | 记忆来源 |
| `confidence` | number | 否 | `1.0` | `0..1` |
| `workspace_id` | string \| null | 否 | `null` | 工作区作用域时必填 |
| `conversation_id` | string \| null | 否 | `null` | 对话作用域时必填 |

请求示例：

```json
{
  "content": "用户偏好使用 Markdown 输出",
  "scope": "user",
  "source": "user",
  "confidence": 1.0
}
```

响应 `200`：`MemoryOut`

### 9.3 GET `/api/v1/memories/{memory_id}`

获取记忆详情。响应 `200`：`MemoryOut`；不存在时返回 `404`。

### 9.4 PATCH `/api/v1/memories/{memory_id}`

部分更新记忆。请求体 `MemoryUpdate`，所有字段可选：

```json
{
  "content": "用户偏好简洁的 Markdown 输出",
  "confidence": 0.8
}
```

`scope`、`workspace_id`、`conversation_id` 更新后仍会执行完整的作用域校验。响应 `200`：更新后的 `MemoryOut`。

### 9.5 DELETE `/api/v1/memories/{memory_id}`

删除记忆。响应 `204`；不存在时返回 `404`。

## 10. 工具接口

工具是后端注册并由服务端执行的内置能力，不支持通过 API 注入任意 Python、Shell 或其他未注册代码。

当前工具目录：

| 工具名 | 说明 |
| --- | --- |
| `retrieve_knowledge` | 检索当前工作区的关键词和向量知识库 |
| `read_file` | 读取当前工作区内的文件内容 |
| `write_text_file` | 生成文本文件的新版本，必须显式确认 |
| `glob` | 按文件模式查找当前工作区文件 |
| `grep` | 在当前工作区文件内容中查找文本或正则表达式 |
| `bash` | 执行受限虚拟命令，不执行宿主机 Shell |
| `manage_todos` | 管理当前工作区或对话的 TODO |
| `save_memory` | 保存长期记忆 |
| `delegate_to_agent` | 委派问题给授权的子 Agent |

### 10.1 GET `/api/v1/tools`

获取工具配置列表，按工具名升序返回。服务启动时会自动补齐内置工具配置。

响应 `200`：`ToolDefinitionOut[]`

```json
[
  {
    "name": "retrieve_knowledge",
    "description": "检索当前工作区的关键词和向量知识库",
    "enabled": true,
    "config": {},
    "created_at": "2026-09-03T04:00:00Z",
    "updated_at": "2026-09-03T04:00:00Z"
  }
]
```

### 10.2 POST `/api/v1/tools`

创建或更新一个已注册的内置工具配置。该接口不能注册新工具。

请求体 `ToolDefinitionCreate`：

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `name` | string | 是 | - | 必须是内置工具名 |
| `description` | string \| null | 否 | `null` | 自定义描述 |
| `enabled` | boolean | 否 | `true` | 是否启用 |
| `config` | object | 否 | `{}` | 工具配置 |

响应 `200`：`ToolDefinitionOut`。工具未注册时返回 `400`。

### 10.3 PATCH `/api/v1/tools/{name}`

更新工具描述、启用状态或配置。请求体 `ToolDefinitionUpdate`：

```json
{
  "enabled": false,
  "description": "暂时停用知识库检索"
}
```

响应 `200`：`ToolDefinitionOut`。工具不存在时返回 `404`。

### 10.4 DELETE `/api/v1/tools/{name}`

停用工具。该接口不会删除内置实现，只会将 `enabled` 设置为 `false`。

响应 `204`；工具不存在时返回 `404`。

### 10.5 POST `/api/v1/tools/{name}/execute`

手动执行一个已启用的内置工具。

请求体 `ToolExecuteRequest`：

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `arguments` | object | 否 | `{}` | 工具参数 |
| `workspace_id` | string \| null | 否 | `null` | 工具执行上下文 |

通用请求示例：

```json
{
  "arguments": {
    "query": "部署步骤",
    "limit": 5
  },
  "workspace_id": 1
}
```

各工具参数：

#### `retrieve_knowledge`

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `query` | string | 是 | 检索问题或关键词，不能为空 |
| `limit` | integer | 否 | 默认 `8`，实际限制在 `1..20` |
| `sources` | string[] | 否 | 两者 | 可选 `elasticsearch`、`milvus`；省略时执行混合检索 |

成功响应 `200`：

```json
{
  "ok": true,
  "items": [
    {
      "file_id": 2,
      "file_name": "部署手册.pdf",
      "page_number": 3,
      "text": "……"
    }
  ]
}
```

#### `read_file`

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `file_id` | string | 是 | 文件 ID |
| `workspace_id` | - | - | 必须在外层请求体提供 |

成功响应示例：

```json
{
  "ok": true,
  "file_id": 2,
  "name": "notes.md",
  "content": "# Notes\n……"
}
```

#### `write_text_file`

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `file_id` | string | 是 | 文件 ID |
| `content` | string | 是 | 新的文本内容 |
| `confirm` | boolean | 是 | 必须为 `true` |
| `workspace_id` | - | - | 必须在外层请求体提供 |

成功响应示例：

```json
{
  "ok": true,
  "file_id": 2,
  "status": "uploading"
}
```

#### `save_memory`

| 参数 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `content` | string | 是 | - | 记忆内容，不能为空 |
| `scope` | string | 否 | `user` | `user`、`workspace` 或 `conversation` |
| `source` | string | 否 | `agent` | 来源 |
| `confidence` | number | 否 | `1.0` | `0..1` |

成功响应示例：

```json
{
  "ok": true,
  "memory_id": 11
}
```

#### `delegate_to_agent`

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `agent_id` | string | 是 | 目标 Agent ID |
| `question` | string | 是 | 委派问题 |

Agent 内部调用该工具时，目标 Agent 必须位于当前 Agent 的 `allowed_subagents` 中，且委派深度不能超过 2。通过当前 HTTP 手动执行接口时，路由不会传入授权子 Agent 列表，因此直接执行通常会返回 `ok=false` 的授权错误。

工具执行的业务失败通常仍返回 HTTP `200`，通过响应中的 `ok` 和 `error` 判断：

```json
{
  "ok": false,
  "error": "query 不能为空"
}
```

但工具不存在返回 `404`，工具已停用返回 `400`。

#### `get_file_stats`

按数据库中的逻辑文件记录精确统计，不读取 MinIO，不按文件版本或 Chunk 重复计数，也不受 `glob` 的 100 条结果上限影响。默认 Agent 工具集中已启用；自定义 Agent 需将 `get_file_stats` 加入 `allowed_tools`。

Agent 参数可传 `{}`，统计本轮全部选中知识库，返回合计和各知识库名称、ID、统计值；可选 `workspace_id` 只能缩小到本轮已选中的某个知识库。未选择知识库时返回选择提示。

手动执行示例（将 `1` 替换为实际知识库 ID）：

```http
POST /api/v1/tools/get_file_stats/execute
Content-Type: application/json

{"workspace_id": 1, "arguments": {}}
```

响应包含 `ok`、`source: "database"`、`index_status_basis`、`total` 和 `workspaces`。`total` 和各知识库统计项包含：

| 字段 | 含义 |
| --- | --- |
| `total_files` | 数据库登记的文件总数，包含尚未删完的文件 |
| `pdf_files` | 扩展名为 `.pdf`（忽略大小写）或 MIME 为 `application/pdf` 的文件数量 |
| `completed_files` | `status=completed` 的处理流程完成数 |
| `not_indexed_files` | 非 `completed` 且非删除中的文件数，包含处理中、失败和其他未完成状态 |
| `processing_files` | 上传、排队、解析或建立索引中的文件数 |
| `failed_files` | `status=failed` 的文件数 |
| `deleting_files` | 状态以 `deleting` 开头的文件数 |
| `by_status` | 每个原始状态及其文件数量 |

`total_files = completed_files + not_indexed_files + deleting_files`。这些数据不核验 MinIO 对象和 Elasticsearch/Milvus 索引的实时存在性；当前流程在外部索引未配置、无向量或空文本等情况下也可能完成，因此不能将 `completed_files` 解读为两路索引均已验证存在。

#### `glob`

参数：`pattern` 必填，例如 `**/*.md`；可选 `limit`，范围 `1..100`。返回本轮选中知识库的文件路径、文件 ID、`workspace_id`、文件夹 ID、状态、类型和大小，数量上限应用于合并后的结果。

Agent 文件工具由服务端绑定本轮 `workspace_ids`，支持多选；未传该范围时兼容单个 `workspace_id`。显式空数组不会回退到旧工作区；未选择知识库时返回选择提示。`read_file` 和 `write_text_file` 也校验文件属于该范围。模型工具参数不需要增加 `workspace_id`；手动执行工具接口仍使用请求体顶层的 `workspace_id`。

#### `grep`

参数：`pattern` 必填；可选 `glob`、`ignore_case`、`max_results`。返回文件 ID、`workspace_id`、虚拟路径、行号和匹配行。PDF 会先提取文本后搜索。

#### `bash`

参数：`command` 必填。支持 `ls`、`cat`、`head`、`tail`、`wc`、`glob`、`grep`；只访问本轮选中的知识库文件，不支持任意 Shell、管道、重定向、命令拼接或宿主机文件系统。多个文件匹配同一路径或名称时返回候选项，并提示使用 `read_file` 按 `file_id` 读取。

#### `manage_todos`

`action` 支持 `list`、`create`、`update`、`complete`、`delete`；创建时使用 `title`、可选 `description`、`priority`、`status` 和 `scope`，更新/完成/删除时需要 `todo_id`。

## 10.6 TODO 接口

#### GET `/api/v1/todos`

按 `workspace_id`、`conversation_id`、`status` 过滤，`limit` 默认 100，最多 500。

#### POST `/api/v1/todos`

请求体字段：`title`（必填）、`description`、`status`、`priority`、`due_at`、`position`、`workspace_id`、`conversation_id`。如果同时提供对话和工作区，二者必须匹配。

#### GET/PATCH/DELETE `/api/v1/todos/{todo_id}`

分别读取、更新和删除 TODO。将状态更新为 `completed` 时自动写入 `completed_at`。

## 11. Agent 运行接口

### 11.1 GET `/api/v1/runs`

获取 Agent 运行记录，按 `started_at` 倒序，最多返回 100 条。

查询参数：

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `conversation_id` | string | 否 | 按对话过滤 |

响应 `200`：`AgentRunOut[]`

### 11.2 GET `/api/v1/runs/{run_id}`

获取单条 Agent 运行记录。

响应 `200`：`AgentRunOut`

```json
{
  "id": 9,
  "conversation_id": 6,
  "agent_id": 5,
  "question": "总结部署步骤",
  "answer": "……",
  "status": "completed",
  "evidence": [],
  "tool_trace": [],
  "error": null,
  "started_at": "2026-09-03T04:06:00Z",
  "completed_at": "2026-09-03T04:06:02Z"
}
```

`status` 常见值为 `running`、`completed`、`failed`。

### 11.3 GET `/api/v1/runs/{run_id}/events`

以 Server-Sent Events（SSE）格式返回运行状态。

响应头：

```text
Content-Type: text/event-stream
```

当前实现只发送一次快照，然后关闭连接，并不是持续推送流。

当 `{run_id}` 对应 Agent 运行记录时，事件内容为：

```text
data: {"status":"completed","answer":"……"}

```

当 `{run_id}` 不是运行记录但可能是任务 ID 时，事件内容为：

```text
data: {"status":"running"}

```

如果任务也不存在，状态为 `not_found`。当前事件接口不会返回完整的 `AgentRunOut`，也不会持续等待 Celery 或 Agent 状态变化。

## 12. 数据模型汇总

### 12.1 `WorkspaceOut`

| 字段 | 类型 |
| --- | --- |
| `id` | string |
| `name` | string |
| `description` | string |
| `created_at` | datetime |

### 12.2 `FileOut`

| 字段 | 类型 |
| --- | --- |
| `id` | string |
| `workspace_id` | string |
| `name` | string |
| `mime_type` | string |
| `size` | integer，字节数 |
| `status` | string |
| `source` | string |
| `created_at` | datetime |
| `updated_at` | datetime |

### 12.3 `FileVersionOut`

| 字段 | 类型 |
| --- | --- |
| `id` | string |
| `file_id` | string |
| `version` | integer |
| `content_hash` | string，SHA-256 十六进制摘要 |
| `size` | integer，字节数 |
| `created_at` | datetime |

### 12.4 `ChunkOut`

| 字段 | 类型 |
| --- | --- |
| `id` | string |
| `file_id` | string |
| `file_version_id` | string |
| `workspace_id` | string |
| `text` | string |
| `page_number` | integer \| null |
| `section_title` | string \| null |
| `metadata_json` | object |

### 12.5 `AgentOut`

包含 `AgentCreate` 的所有字段，以及：

| 字段 | 类型 |
| --- | --- |
| `id` | string |
| `version` | integer |
| `created_at` | datetime |

### 12.6 `MessageOut`

| 字段 | 类型 |
| --- | --- |
| `id` | string |
| `conversation_id` | string |
| `role` | string，通常为 `user` 或 `assistant` |
| `content` | string |
| `workspace_ids` | integer[] \| null，本轮实际使用的知识库范围；旧消息可能为 `null` |
| `metadata_json` | object |
| `created_at` | datetime |

### 12.7 `MemoryOut`

包含 `MemoryCreate` 的所有字段，以及：

| 字段 | 类型 |
| --- | --- |
| `id` | string |
| `created_at` | datetime |

### 12.8 `TaskOut`

| 字段 | 类型 |
| --- | --- |
| `id` | string |
| `kind` | string |
| `status` | string |
| `progress` | integer，通常为 `0..100` |
| `message` | string |
| `payload` | object |
| `error` | string \| null |
| `created_at` | datetime |
| `updated_at` | datetime |

### 12.9 `ToolDefinitionOut`

| 字段 | 类型 |
| --- | --- |
| `name` | string |
| `description` | string \| null |
| `enabled` | boolean |
| `config` | object |
| `created_at` | datetime |
| `updated_at` | datetime |

## 13. 推荐调用流程

### 13.1 上传并等待文件索引

```text
POST /api/v1/workspaces
        |
        v
POST /api/v1/files/upload?workspace_id=...
        |
        +--> GET /api/v1/files/{file_id}       查询文件状态
        |
        +--> GET /api/v1/tasks                  查询 ingest 任务进度
        |
        v
status=completed 后再进行知识库问答
```

### 13.2 创建 Agent 并发起问答

```bash
curl -X POST "{base_url}/api/v1/agents" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "研发助手",
    "system_prompt": "优先引用知识库证据回答。",
    "allowed_tools": ["retrieve_knowledge"],
    "workspace_policy": "read_only",
    "max_steps": 8
  }'
```

```bash
curl -X POST "{base_url}/api/v1/conversations/{conversation_id}/messages" \
  -H "Content-Type: application/json" \
  -d '{
    "content": "请总结部署步骤",
    "agent_id": 5
  }'
```

然后使用响应中的 `run_id` 查询运行详情或事件快照：

```text
GET /api/v1/runs/{run_id}
GET /api/v1/runs/{run_id}/events
```

## 14. 当前实现限制

- 当前没有认证和细粒度权限控制，部署到非可信网络前应在网关层增加访问控制。
- 文件导入只支持 PDF；写入只支持 Markdown、TXT 和 HTML。
- 上传接口返回 `FileOut`，不直接返回新建任务 ID；客户端需要结合文件状态或任务列表跟踪索引。
- SSE 接口当前是一次性状态快照，不是实时事件流。
- 对话创建接口与对话列表接口的响应字段目前不完全一致：创建接口返回 `id`、`title`、`workspace_id`，列表接口还包含 `created_at`、`updated_at`。
- 工具执行接口的工具业务错误通常以 HTTP `200` 和 `ok=false` 返回，调用方不能只依赖 HTTP 状态码判断执行成功。
- `/openapi.json` 是 FastAPI 根据代码生成的机器可读契约；如本说明与运行中的 OpenAPI 不一致，应以部署实例的 `/openapi.json` 和实际代码为准。
