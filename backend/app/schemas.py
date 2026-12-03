from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class WorkspaceCreate(BaseModel):
    name: str
    description: str = ""


class WorkspaceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None


class WorkspaceOut(WorkspaceCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime


class FolderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class FolderUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class FolderOut(FolderCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    workspace_id: int
    file_count: int = 0
    created_at: datetime
    updated_at: datetime


class FileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    workspace_id: int
    folder_id: int | None = None
    name: str
    mime_type: str
    size: int
    status: str
    source: str
    created_at: datetime
    updated_at: datetime


class AgentCreate(BaseModel):
    name: str
    description: str = ""
    system_prompt: str = ""
    model_profile: dict[str, Any] = Field(default_factory=dict)
    allowed_tools: list[str] = Field(default_factory=list)
    allowed_subagents: list[int] = Field(default_factory=list)
    workspace_policy: str = "workspace_write"
    max_steps: int = Field(default=8, ge=1, le=50)
    status: str = "draft"


class AgentUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    system_prompt: str | None = None
    model_profile: dict[str, Any] | None = None
    allowed_tools: list[str] | None = None
    allowed_subagents: list[int] | None = None
    workspace_policy: str | None = None
    max_steps: int | None = Field(default=None, ge=1, le=50)
    status: str | None = None


class AgentOut(AgentCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    version: int
    created_at: datetime


class ConversationCreate(BaseModel):
    title: str = "新对话"
    workspace_id: int | None = None
    workspace_ids: list[int] = Field(default_factory=list)


class ConversationUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    archived: bool | None = None
    pinned: bool | None = None


class ConversationOut(ConversationCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    archived: bool = False
    pinned: bool = False
    created_at: datetime
    updated_at: datetime


class MessageCreate(BaseModel):
    content: str = Field(min_length=1)
    agent_id: int | None = None
    workspace_ids: list[int] | None = None


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    conversation_id: int
    role: str
    content: str
    workspace_ids: list[int] | None = None
    metadata_json: dict[str, Any]
    created_at: datetime


class MemoryCreate(BaseModel):
    content: str
    scope: str = "user"
    source: str = "user"
    confidence: float = Field(default=1.0, ge=0, le=1)
    workspace_id: int | None = None
    conversation_id: int | None = None


class MemoryUpdate(BaseModel):
    content: str | None = None
    scope: str | None = None
    source: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    workspace_id: int | None = None
    conversation_id: int | None = None


class MemoryOut(MemoryCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime


class AgentRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    conversation_id: int | None
    agent_id: int | None
    trace_id: str | None
    question: str
    answer: str
    status: str
    evidence: list[dict[str, Any]]
    tool_trace: list[dict[str, Any]]
    error: str | None
    started_at: datetime
    completed_at: datetime | None


class ToolDefinitionCreate(BaseModel):
    name: str
    description: str | None = None
    enabled: bool = True
    config: dict[str, Any] = Field(default_factory=dict)


class ToolDefinitionOut(ToolDefinitionCreate):
    model_config = ConfigDict(from_attributes=True)
    created_at: datetime
    updated_at: datetime


class ToolDefinitionUpdate(BaseModel):
    description: str | None = None
    enabled: bool | None = None
    config: dict[str, Any] | None = None


ModelKind = Literal["llm", "embedding"]


class ModelConfigCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    kind: ModelKind
    base_url: str = Field(default="", max_length=1000)
    api_key: str = Field(default="", max_length=1000)
    model: str = Field(default="", max_length=300)
    dimension: int | None = Field(default=None, ge=1)
    config: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = True
    is_default: bool = False


class ModelConfigUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    base_url: str | None = Field(default=None, max_length=1000)
    api_key: str | None = Field(default=None, max_length=1000)
    model: str | None = Field(default=None, max_length=300)
    dimension: int | None = Field(default=None, ge=1)
    config: dict[str, Any] | None = None
    enabled: bool | None = None
    is_default: bool | None = None


class ModelConfigOut(ModelConfigCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    updated_at: datetime


class ModelConnectionTestRequest(BaseModel):
    kind: ModelKind
    base_url: str = Field(default="", max_length=1000)
    api_key: str = Field(default="", max_length=1000)
    model: str = Field(default="", max_length=300)
    dimension: int | None = Field(default=None, ge=1)
    config: dict[str, Any] = Field(default_factory=dict)


class ModelConnectionTestOut(BaseModel):
    ok: bool
    kind: ModelKind
    model: str
    message: str
    latency_ms: float | None = None
    error: str | None = None


PromptType = Literal["system", "query", "tool", "custom"]


class PromptConfigCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    prompt_type: PromptType = "system"
    content: str = Field(min_length=1)
    description: str = ""
    variables: list[str] = Field(default_factory=list)
    enabled: bool = True
    is_default: bool = False


class PromptConfigUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    prompt_type: PromptType | None = None
    content: str | None = Field(default=None, min_length=1)
    description: str | None = None
    variables: list[str] | None = None
    enabled: bool | None = None
    is_default: bool | None = None


class PromptConfigOut(PromptConfigCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    updated_at: datetime


class ToolExecuteRequest(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)
    workspace_id: int | None = None


class FileVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    file_id: int
    version: int
    content_hash: str
    size: int
    created_at: datetime


class ChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    chunk_key: str
    file_id: int
    file_version_id: int
    workspace_id: int
    text: str
    page_number: int | None
    section_title: str | None
    metadata_json: dict[str, Any]


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kind: str
    status: str
    progress: int
    message: str
    payload: dict[str, Any]
    error: str | None
    created_at: datetime
    updated_at: datetime


TodoStatus = Literal["pending", "in_progress", "completed", "cancelled"]


class TodoCreate(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    description: str = ""
    status: TodoStatus = "pending"
    priority: int = Field(default=0, ge=0, le=3)
    due_at: datetime | None = None
    position: int = Field(default=0, ge=0)
    workspace_id: int | None = None
    conversation_id: int | None = None


class TodoUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=500)
    description: str | None = None
    status: TodoStatus | None = None
    priority: int | None = Field(default=None, ge=0, le=3)
    due_at: datetime | None = None
    position: int | None = Field(default=None, ge=0)


class TodoOut(TodoCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class RetrievalSearchRequest(BaseModel):
    query: str = Field(min_length=1)
    workspace_id: int | None = None
    workspace_ids: list[int] | None = None
    limit: int = Field(default=8, ge=1, le=20)
    profile_id: str | None = None
    sources: list[Literal["elasticsearch", "milvus"]] | None = None


class FileWriteRequest(BaseModel):
    content: str
    confirm: bool = False


class FileMoveRequest(BaseModel):
    folder_id: int | None = None
