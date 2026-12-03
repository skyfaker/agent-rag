from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...db import get_db
from ...schemas import (
    ModelConfigCreate,
    ModelConfigOut,
    ModelConnectionTestOut,
    ModelConnectionTestRequest,
    ModelConfigUpdate,
    PromptConfigCreate,
    PromptConfigOut,
    PromptConfigUpdate,
)
from ...service.runtime_settings import (
    create_model_config,
    create_prompt_config,
    delete_model_config,
    delete_prompt_config,
    ensure_runtime_settings,
    get_model_config,
    get_prompt_config,
    list_model_configs,
    list_prompt_configs,
    set_default_model_config,
    set_default_prompt_config,
    test_model_connection,
    test_saved_model_connection,
    update_model_config,
    update_prompt_config,
    update_runtime_settings,
)


class LLMSettings(BaseModel):
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=1)
    top_p: float | None = Field(default=None, gt=0, le=1)


class EmbeddingSettings(BaseModel):
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    dimension: int = Field(default=1536, ge=1)
    api_format: str = "openai"
    query_input_type: str = "query"
    document_input_type: str = "document"
    timeout: float = Field(default=60, gt=0)


class PromptSettings(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    content: str | None = Field(default=None, min_length=1)
    description: str | None = None
    variables: list[str] | None = None


class RuntimeSettingsUpdate(BaseModel):
    llm: LLMSettings | None = None
    embedding: EmbeddingSettings | None = None
    prompt: PromptSettings | None = None
    system_prompt: str | None = None


router = APIRouter(prefix="/api/v1/settings", tags=["settings"])


@router.get("")
async def get_settings(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await ensure_runtime_settings(db)


@router.put("")
async def update_settings(
    payload: RuntimeSettingsUpdate,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    # Keep explicit nulls so the UI can clear optional LLM request options.
    values = payload.model_dump()
    if values.get("prompt") is None:
        values.pop("prompt", None)
    else:
        values["prompt"] = {key: value for key, value in values["prompt"].items() if value is not None}
    return await update_runtime_settings(db, values)


@router.get("/models", response_model=list[ModelConfigOut])
async def list_models(
    kind: Literal["llm", "embedding"] | None = None,
    db: AsyncSession = Depends(get_db),
):
    return await list_model_configs(db, kind)


@router.post("/models", response_model=ModelConfigOut)
async def create_model(payload: ModelConfigCreate, db: AsyncSession = Depends(get_db)):
    return await create_model_config(db, payload)


@router.post("/models/test-connection", response_model=ModelConnectionTestOut)
async def test_model(payload: ModelConnectionTestRequest):
    return await test_model_connection(payload.model_dump())


@router.get("/models/{model_id}", response_model=ModelConfigOut)
async def get_model(model_id: int, db: AsyncSession = Depends(get_db)):
    return await get_model_config(db, model_id)


@router.patch("/models/{model_id}", response_model=ModelConfigOut)
async def update_model(model_id: int, payload: ModelConfigUpdate, db: AsyncSession = Depends(get_db)):
    return await update_model_config(db, model_id, payload)


@router.post("/models/{model_id}/default", response_model=ModelConfigOut)
async def make_model_default(model_id: int, db: AsyncSession = Depends(get_db)):
    return await set_default_model_config(db, model_id)


@router.post("/models/{model_id}/test-connection", response_model=ModelConnectionTestOut)
async def test_saved_model(model_id: int, db: AsyncSession = Depends(get_db)):
    return await test_saved_model_connection(db, model_id)


@router.delete("/models/{model_id}", status_code=204)
async def remove_model(model_id: int, db: AsyncSession = Depends(get_db)):
    await delete_model_config(db, model_id)


@router.get("/prompts", response_model=list[PromptConfigOut])
async def list_prompts(
    prompt_type: Literal["system", "query", "tool", "custom"] | None = None,
    db: AsyncSession = Depends(get_db),
):
    return await list_prompt_configs(db, prompt_type)


@router.post("/prompts", response_model=PromptConfigOut)
async def create_prompt(payload: PromptConfigCreate, db: AsyncSession = Depends(get_db)):
    return await create_prompt_config(db, payload)


@router.get("/prompts/{prompt_id}", response_model=PromptConfigOut)
async def get_prompt(prompt_id: int, db: AsyncSession = Depends(get_db)):
    return await get_prompt_config(db, prompt_id)


@router.patch("/prompts/{prompt_id}", response_model=PromptConfigOut)
async def update_prompt(prompt_id: int, payload: PromptConfigUpdate, db: AsyncSession = Depends(get_db)):
    return await update_prompt_config(db, prompt_id, payload)


@router.post("/prompts/{prompt_id}/default", response_model=PromptConfigOut)
async def make_prompt_default(prompt_id: int, db: AsyncSession = Depends(get_db)):
    return await set_default_prompt_config(db, prompt_id)


@router.delete("/prompts/{prompt_id}", status_code=204)
async def remove_prompt(prompt_id: int, db: AsyncSession = Depends(get_db)):
    await delete_prompt_config(db, prompt_id)
