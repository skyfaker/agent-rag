from __future__ import annotations

import copy
import json
import time
from pathlib import Path
from threading import RLock
from typing import Any, Mapping

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..models import ModelConfig, PromptConfig
from ..observability import logger
from ..schemas import ModelConfigCreate, ModelConfigUpdate, PromptConfigCreate, PromptConfigUpdate
from ..utils import NotFoundError, ServiceError


DEFAULT_SYSTEM_PROMPT = """Behavioral guidelines to reduce common LLM coding mistakes. Merge with project-specific instructions as needed.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

## 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

## 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

## 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

## 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

---

**These guidelines are working if:** fewer unnecessary changes in diffs, fewer rewrites due to overcomplication, and clarifying questions come before implementation rather than after mistakes."""
DEFAULT_PROMPT_NAME = "default-system"
_settings_lock = RLock()
_runtime_cache: dict[str, Any] | None = None
_runtime_cache_from_database = False


def _settings_path() -> Path:
    return Path(settings.local_storage_dir).expanduser().parent / "runtime-settings.json"


def _read_overrides() -> dict[str, Any]:
    path = _settings_path()
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}
    return value if isinstance(value, dict) else {}


def _write_overrides(value: Mapping[str, Any]) -> None:
    path = _settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(".tmp")
    temporary_path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary_path.replace(path)


def _environment_settings() -> dict[str, Any]:
    return {
        "llm": {
            "base_url": settings.openai_base_url,
            "api_key": settings.openai_api_key,
            "model": settings.chat_model,
            "temperature": None,
            "max_tokens": None,
            "top_p": None,
        },
        "embedding": {
            "base_url": settings.embedding_base_url or settings.openai_base_url,
            "api_key": settings.embedding_api_key or settings.openai_api_key,
            "model": settings.embedding_model,
            "dimension": settings.embedding_dim,
            "api_format": settings.embedding_api_format,
            "query_input_type": settings.embedding_query_input_type,
            "document_input_type": settings.embedding_document_input_type,
            "timeout": settings.embedding_timeout,
        },
        "system_prompt": DEFAULT_SYSTEM_PROMPT,
    }


def _settings_from_overrides(overrides: Mapping[str, Any]) -> dict[str, Any]:
    result = _environment_settings()
    for section in ("llm", "embedding"):
        value = overrides.get(section)
        if isinstance(value, Mapping):
            result[section].update(value)
    system_prompt = overrides.get("system_prompt")
    if isinstance(system_prompt, str):
        result["system_prompt"] = system_prompt
    return result


def _set_runtime_cache(value: Mapping[str, Any]) -> dict[str, Any]:
    global _runtime_cache
    global _runtime_cache_from_database
    with _settings_lock:
        _runtime_cache = copy.deepcopy(dict(value))
        _runtime_cache_from_database = True
        return copy.deepcopy(_runtime_cache)


def get_runtime_settings() -> dict[str, Any]:
    """Return effective settings from the database-backed process cache."""
    global _runtime_cache
    with _settings_lock:
        if _runtime_cache_from_database and _runtime_cache is not None:
            return copy.deepcopy(_runtime_cache)
        # Before application startup, do not freeze environment values during
        # module import. This also keeps direct model-client tests isolated.
        return _settings_from_overrides(_read_overrides())


def clear_runtime_settings_cache() -> None:
    """Clear the process cache, primarily for tests and local reconfiguration."""
    global _runtime_cache
    global _runtime_cache_from_database
    with _settings_lock:
        _runtime_cache = None
        _runtime_cache_from_database = False


def _record_settings(record: ModelConfig) -> dict[str, Any]:
    value: dict[str, Any] = {
        "id": record.id,
        "name": record.name,
        "kind": record.kind,
        "base_url": record.base_url,
        "api_key": record.api_key,
        "model": record.model,
        "dimension": record.dimension,
        "enabled": record.enabled,
        "is_default": record.is_default,
    }
    value.update(record.config or {})
    return value


def _prompt_settings(prompt: PromptConfig) -> dict[str, Any]:
    return {
        "id": prompt.id,
        "name": prompt.name,
        "prompt_type": prompt.prompt_type,
        "content": prompt.content,
        "description": prompt.description,
        "variables": prompt.variables or [],
        "enabled": prompt.enabled,
        "is_default": prompt.is_default,
    }


def _pick_model(records: list[ModelConfig]) -> ModelConfig | None:
    enabled = [record for record in records if record.enabled]
    defaults = [record for record in enabled if record.is_default]
    return (defaults or enabled or records or [None])[0]


def _pick_prompt(records: list[PromptConfig]) -> PromptConfig | None:
    system_records = [record for record in records if record.prompt_type == "system"]
    enabled = [record for record in system_records if record.enabled]
    defaults = [record for record in enabled if record.is_default]
    return (defaults or enabled or system_records or [None])[0]


async def ensure_runtime_settings(db: AsyncSession) -> dict[str, Any]:
    """Load DB settings and seed missing records from env or legacy JSON."""
    rows = list(
        (
            await db.execute(
                select(ModelConfig).where(ModelConfig.kind.in_(["llm", "embedding"])).order_by(ModelConfig.id.asc())
            )
        )
        .scalars()
        .all()
    )
    prompt_rows = list((await db.execute(select(PromptConfig).order_by(PromptConfig.id.asc()))).scalars().all())
    fallback = _settings_from_overrides(_read_overrides())
    selected: dict[str, ModelConfig | None] = {
        "llm": _pick_model([row for row in rows if row.kind == "llm"]),
        "embedding": _pick_model([row for row in rows if row.kind == "embedding"]),
    }
    changed = False
    for kind in ("llm", "embedding"):
        if selected[kind] is not None:
            continue
        value = fallback[kind]
        record = ModelConfig(
            kind=kind,
            name=f"default-{kind}",
            base_url=str(value.get("base_url") or ""),
            api_key=str(value.get("api_key") or ""),
            model=str(value.get("model") or ""),
            dimension=int(value["dimension"]) if kind == "embedding" and value.get("dimension") else None,
            config={
                key: value[key]
                for key in (
                    "temperature",
                    "max_tokens",
                    "top_p",
                    "api_format",
                    "query_input_type",
                    "document_input_type",
                    "timeout",
                )
                if value.get(key) is not None
            },
            enabled=True,
            is_default=True,
        )
        db.add(record)
        await db.flush()
        selected[kind] = record
        changed = True

    prompt = _pick_prompt(prompt_rows)
    if prompt is None:
        prompt = PromptConfig(
            name=DEFAULT_PROMPT_NAME,
            prompt_type="system",
            content=fallback["system_prompt"],
            description="默认系统提示词",
            variables=[],
            enabled=True,
            is_default=True,
        )
        db.add(prompt)
        await db.flush()
        changed = True
    if changed:
        await db.commit()
        for record in selected.values():
            if record is not None:
                await db.refresh(record)
        await db.refresh(prompt)

    effective = {
        "llm": _record_settings(selected["llm"]) if selected["llm"] else fallback["llm"],
        "embedding": _record_settings(selected["embedding"]) if selected["embedding"] else fallback["embedding"],
        "prompt": _prompt_settings(prompt),
        "system_prompt": prompt.content if prompt.enabled else fallback["system_prompt"],
    }
    logger.info(
        "runtime settings loaded from database llm_id={} embedding_id={} prompt_id={}",
        selected["llm"].id if selected["llm"] else None,
        selected["embedding"].id if selected["embedding"] else None,
        prompt.id if prompt else None,
    )
    return _set_runtime_cache(effective)


def _apply_model_values(record: ModelConfig, value: Mapping[str, Any]) -> None:
    for key in ("name", "base_url", "api_key", "model", "dimension", "enabled"):
        if key in value:
            setattr(record, key, value[key])
    config = dict(record.config or {})
    nested = value.get("config")
    if isinstance(nested, Mapping):
        config.update(nested)
    option_keys = (
        "temperature",
        "max_tokens",
        "top_p",
        "api_format",
        "query_input_type",
        "document_input_type",
        "timeout",
    )
    config.update({key: value[key] for key in option_keys if key in value})
    record.config = config


def _apply_prompt_values(record: PromptConfig, value: Mapping[str, Any]) -> None:
    for key in ("name", "prompt_type", "content", "description", "variables", "enabled"):
        if key in value:
            setattr(record, key, value[key])


async def update_runtime_settings(db: AsyncSession, payload: Mapping[str, Any]) -> dict[str, Any]:
    """Upsert the default LLM, embedding and prompt records from the settings form."""
    await ensure_runtime_settings(db)
    for kind in ("llm", "embedding"):
        value = payload.get(kind)
        if not isinstance(value, Mapping):
            continue
        record = _pick_model(
            list(
                (
                    await db.execute(
                        select(ModelConfig)
                        .where(ModelConfig.kind == kind)
                        .order_by(ModelConfig.is_default.desc(), ModelConfig.id.asc())
                    )
                )
                .scalars()
                .all()
            )
        )
        if record is None:
            record = ModelConfig(kind=kind, name=f"default-{kind}", is_default=True)
            db.add(record)
        _apply_model_values(record, value)
        record.is_default = True
        await db.execute(
            update(ModelConfig)
            .where(ModelConfig.kind == kind, ModelConfig.id != record.id)
            .values(is_default=False)
        )

    prompt_value = payload.get("prompt")
    if not isinstance(prompt_value, Mapping) and isinstance(payload.get("system_prompt"), str):
        prompt_value = {"content": payload["system_prompt"]}
    if isinstance(prompt_value, Mapping):
        prompt = _pick_prompt(
            list((await db.execute(select(PromptConfig).order_by(PromptConfig.id.asc()))).scalars().all())
        )
        if prompt is None:
            prompt = PromptConfig(name=DEFAULT_PROMPT_NAME, prompt_type="system", content="", is_default=True)
            db.add(prompt)
        _apply_prompt_values(prompt, prompt_value)
        prompt.is_default = True
        await db.execute(
            update(PromptConfig)
            .where(PromptConfig.prompt_type == "system", PromptConfig.id != prompt.id)
            .values(is_default=False)
        )

    await db.commit()
    return await ensure_runtime_settings(db)


async def test_model_connection(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Test an unsaved model configuration and return a UI-friendly result."""
    from .model_client import OpenAICompatibleEmbeddingModel, OpenAICompatibleLLM

    kind = str(payload.get("kind") or "")
    model = str(payload.get("model") or "")
    started_at = time.perf_counter()
    try:
        config = payload.get("config")
        options = dict(config) if isinstance(config, Mapping) else {}
        if kind == "llm":
            llm = OpenAICompatibleLLM(
                str(payload.get("base_url") or ""),
                str(payload.get("api_key") or ""),
                model,
                **{key: options[key] for key in ("temperature", "max_tokens", "top_p") if options.get(key) is not None},
            )
            await llm.test_connection()
            message = "LLM 连接成功"
        elif kind == "embedding":
            embedding = OpenAICompatibleEmbeddingModel(
                str(payload.get("base_url") or ""),
                str(payload.get("api_key") or ""),
                model,
                dimension=int(payload["dimension"]) if payload.get("dimension") else None,
                timeout=float(options.get("timeout") or 60),
                api_format=str(options.get("api_format") or "openai"),
                query_input_type=str(options.get("query_input_type") or "query"),
                document_input_type=str(options.get("document_input_type") or "document"),
            )
            vector = await embedding.test_connection()
            message = f"Embedding 连接成功，向量维度 {len(vector)}"
        else:
            raise ValueError("kind 必须是 llm 或 embedding")
    except Exception as exc:
        elapsed_ms = (time.perf_counter() - started_at) * 1000
        logger.warning(
            "model connection test failed kind={} model={} elapsed_ms={:.2f} error={}",
            kind,
            model,
            elapsed_ms,
            str(exc),
        )
        return {
            "ok": False,
            "kind": kind,
            "model": model,
            "message": "模型连接失败",
            "latency_ms": round(elapsed_ms, 2),
            "error": str(exc),
        }
    elapsed_ms = (time.perf_counter() - started_at) * 1000
    logger.info(
        "model connection test completed kind={} model={} elapsed_ms={:.2f}",
        kind,
        model,
        elapsed_ms,
    )
    return {
        "ok": True,
        "kind": kind,
        "model": model,
        "message": message,
        "latency_ms": round(elapsed_ms, 2),
        "error": None,
    }


async def test_saved_model_connection(db: AsyncSession, model_id: int) -> dict[str, Any]:
    record = await get_model_config(db, model_id)
    return await test_model_connection(
        {
            "kind": record.kind,
            "base_url": record.base_url,
            "api_key": record.api_key,
            "model": record.model,
            "dimension": record.dimension,
            "config": record.config or {},
        }
    )


async def list_model_configs(db: AsyncSession, kind: str | None = None) -> list[ModelConfig]:
    statement = select(ModelConfig).order_by(ModelConfig.kind.asc(), ModelConfig.name.asc())
    if kind:
        statement = statement.where(ModelConfig.kind == kind)
    return list((await db.execute(statement)).scalars().all())


async def get_model_config(db: AsyncSession, model_id: int) -> ModelConfig:
    record = await db.get(ModelConfig, model_id)
    if not record:
        raise NotFoundError("模型配置不存在")
    return record


async def create_model_config(db: AsyncSession, payload: ModelConfigCreate) -> ModelConfig:
    existing = (
        await db.execute(select(ModelConfig).where(ModelConfig.kind == payload.kind, ModelConfig.name == payload.name))
    ).scalars().first()
    if existing:
        raise ServiceError("同类型模型配置名称已存在", status_code=409)
    records = await list_model_configs(db, payload.kind)
    values = payload.model_dump()
    if payload.is_default or not records:
        await db.execute(update(ModelConfig).where(ModelConfig.kind == payload.kind).values(is_default=False))
        values["is_default"] = True
    record = ModelConfig(**values)
    db.add(record)
    await db.commit()
    await db.refresh(record)
    await ensure_runtime_settings(db)
    logger.info("model config created model_config_id={} kind={} is_default={}", record.id, record.kind, record.is_default)
    return record


async def update_model_config(db: AsyncSession, model_id: int, payload: ModelConfigUpdate) -> ModelConfig:
    record = await get_model_config(db, model_id)
    values = payload.model_dump(exclude_unset=True)
    if "name" in values:
        duplicate = (
            await db.execute(
                select(ModelConfig).where(
                    ModelConfig.kind == record.kind,
                    ModelConfig.name == values["name"],
                    ModelConfig.id != record.id,
                )
            )
        ).scalars().first()
        if duplicate:
            raise ServiceError("同类型模型配置名称已存在", status_code=409)
    if values.pop("is_default", False):
        await db.execute(
            update(ModelConfig)
            .where(ModelConfig.kind == record.kind, ModelConfig.id != record.id)
            .values(is_default=False)
        )
    for key, value in values.items():
        setattr(record, key, value)
    if payload.is_default is True:
        record.is_default = True
    await db.commit()
    await db.refresh(record)
    await ensure_runtime_settings(db)
    logger.info("model config updated model_config_id={} kind={}", record.id, record.kind)
    return record


async def set_default_model_config(db: AsyncSession, model_id: int) -> ModelConfig:
    record = await get_model_config(db, model_id)
    if not record.enabled:
        raise ServiceError("不能将已禁用的模型配置设为默认")
    await db.execute(update(ModelConfig).where(ModelConfig.kind == record.kind).values(is_default=False))
    record.is_default = True
    await db.commit()
    await db.refresh(record)
    await ensure_runtime_settings(db)
    return record


async def delete_model_config(db: AsyncSession, model_id: int) -> None:
    record = await get_model_config(db, model_id)
    kind = record.kind
    was_default = record.is_default
    await db.delete(record)
    await db.flush()
    if was_default:
        replacement = (
            await db.execute(
                select(ModelConfig)
                .where(ModelConfig.kind == kind, ModelConfig.enabled)
                .order_by(ModelConfig.id.asc())
            )
        ).scalars().first()
        if replacement:
            replacement.is_default = True
    await db.commit()
    await ensure_runtime_settings(db)
    logger.info("model config deleted model_config_id={} kind={}", model_id, kind)


async def list_prompt_configs(db: AsyncSession, prompt_type: str | None = None) -> list[PromptConfig]:
    statement = select(PromptConfig).order_by(PromptConfig.name.asc())
    if prompt_type:
        statement = statement.where(PromptConfig.prompt_type == prompt_type)
    return list((await db.execute(statement)).scalars().all())


async def get_prompt_config(db: AsyncSession, prompt_id: int) -> PromptConfig:
    record = await db.get(PromptConfig, prompt_id)
    if not record:
        raise NotFoundError("Prompt 配置不存在")
    return record


async def create_prompt_config(db: AsyncSession, payload: PromptConfigCreate) -> PromptConfig:
    existing = (await db.execute(select(PromptConfig).where(PromptConfig.name == payload.name))).scalars().first()
    if existing:
        raise ServiceError("Prompt 配置名称已存在", status_code=409)
    records = await list_prompt_configs(db, payload.prompt_type)
    values = payload.model_dump()
    if payload.is_default or not records:
        await db.execute(
            update(PromptConfig).where(PromptConfig.prompt_type == payload.prompt_type).values(is_default=False)
        )
        values["is_default"] = True
    record = PromptConfig(**values)
    db.add(record)
    await db.commit()
    await db.refresh(record)
    await ensure_runtime_settings(db)
    logger.info("prompt config created prompt_config_id={} name={}", record.id, record.name)
    return record


async def update_prompt_config(db: AsyncSession, prompt_id: int, payload: PromptConfigUpdate) -> PromptConfig:
    record = await get_prompt_config(db, prompt_id)
    values = payload.model_dump(exclude_unset=True)
    if "name" in values:
        duplicate = (
            await db.execute(select(PromptConfig).where(PromptConfig.name == values["name"], PromptConfig.id != record.id))
        ).scalars().first()
        if duplicate:
            raise ServiceError("Prompt 配置名称已存在", status_code=409)
    if payload.is_default is True:
        prompt_type = values.get("prompt_type", record.prompt_type)
        await db.execute(
            update(PromptConfig)
            .where(PromptConfig.prompt_type == prompt_type, PromptConfig.id != record.id)
            .values(is_default=False)
        )
    for key, value in values.items():
        setattr(record, key, value)
    await db.commit()
    await db.refresh(record)
    await ensure_runtime_settings(db)
    logger.info("prompt config updated prompt_config_id={} name={}", record.id, record.name)
    return record


async def set_default_prompt_config(db: AsyncSession, prompt_id: int) -> PromptConfig:
    record = await get_prompt_config(db, prompt_id)
    if not record.enabled:
        raise ServiceError("不能将已禁用的 Prompt 配置设为默认")
    await db.execute(
        update(PromptConfig).where(PromptConfig.prompt_type == record.prompt_type).values(is_default=False)
    )
    record.is_default = True
    await db.commit()
    await db.refresh(record)
    await ensure_runtime_settings(db)
    return record


async def delete_prompt_config(db: AsyncSession, prompt_id: int) -> None:
    record = await get_prompt_config(db, prompt_id)
    was_default = record.is_default
    prompt_type = record.prompt_type
    name = record.name
    await db.delete(record)
    await db.flush()
    if was_default:
        replacement = (
            await db.execute(
                select(PromptConfig)
                .where(PromptConfig.prompt_type == prompt_type, PromptConfig.enabled)
                .order_by(PromptConfig.id.asc())
            )
        ).scalars().first()
        if replacement:
            replacement.is_default = True
    await db.commit()
    await ensure_runtime_settings(db)
    logger.info("prompt config deleted prompt_config_id={} name={}", prompt_id, name)


__all__ = [
    "DEFAULT_SYSTEM_PROMPT",
    "clear_runtime_settings_cache",
    "ensure_runtime_settings",
    "get_runtime_settings",
    "update_runtime_settings",
    "list_model_configs",
    "get_model_config",
    "create_model_config",
    "update_model_config",
    "set_default_model_config",
    "delete_model_config",
    "list_prompt_configs",
    "get_prompt_config",
    "create_prompt_config",
    "update_prompt_config",
    "set_default_prompt_config",
    "delete_prompt_config",
]
