from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Awaitable, Callable, Mapping, Sequence

import httpx

from ..config import settings
from ..observability import compact_for_log, ensure_trace_id, logger


class LLMModel(ABC):
    """Model abstraction used by agents for text generation."""

    @abstractmethod
    async def generate(self, messages: Sequence[Mapping[str, Any]]) -> str:
        raise NotImplementedError


class EmbeddingModel(ABC):
    """Model abstraction used to convert text into vectors."""

    @property
    def model_name(self) -> str:
        return ""

    @property
    def dimension(self) -> int | None:
        return None

    @abstractmethod
    async def embed(self, text: str) -> list[float] | None:
        raise NotImplementedError

    async def embed_many(self, texts: Sequence[str]) -> list[list[float] | None]:
        return [await self.embed(text) for text in texts]

    async def embed_query(self, text: str) -> list[float] | None:
        return await self.embed(text)

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float] | None]:
        return await self.embed_many(texts)


class OpenAICompatibleLLM(LLMModel):
    def __init__(self, base_url: str, api_key: str, model: str, **request_options: Any) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.request_options = request_options

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.api_key and self.model)

    async def generate(self, messages: Sequence[Mapping[str, Any]]) -> str:
        response = await self.chat(messages)
        return response["content"]

    async def test_connection(self) -> None:
        """Verify the endpoint and credentials without consuming a chat request."""
        ensure_trace_id()
        if not self.configured:
            raise ValueError("LLM 的 base_url、api_key 和 model 不能为空")
        from openai import AsyncOpenAI

        logger.info("llm connection test started model={}", self.model)
        try:
            client = AsyncOpenAI(api_key=self.api_key, base_url=self.base_url)
            await client.models.list()
        except Exception:
            logger.exception("llm connection test failed model={}", self.model)
            raise
        logger.info("llm connection test completed model={}", self.model)

    async def chat(
        self,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]] | None = None,
    ) -> dict[str, Any]:
        ensure_trace_id()
        if not self.configured:
            logger.warning("llm request skipped because model is not configured model={}", self.model)
            return {"content": "", "tool_calls": []}
        from openai import AsyncOpenAI

        logger.info(
            "llm request started model={} message_count={} tool_count={}",
            self.model,
            len(messages),
            len(tools or []),
        )
        logger.debug(
            "[llm] [input] model={} messages={} tools={} request_options={}",
            self.model,
            compact_for_log(list(messages)),
            compact_for_log(list(tools or [])),
            compact_for_log(self.request_options),
        )
        try:
            client = AsyncOpenAI(api_key=self.api_key, base_url=self.base_url)
            options = dict(self.request_options)
            if tools:
                options["tools"] = list(tools)
            response = await client.chat.completions.create(model=self.model, messages=list(messages), **options)
            message = response.choices[0].message
            tool_calls = []
            for call in message.tool_calls or []:
                tool_calls.append(
                    {
                        "id": call.id,
                        "name": call.function.name,
                        "arguments": call.function.arguments or "{}",
                    }
                )
            result = {
                "content": message.content or "",
                "tool_calls": tool_calls,
                "finish_reason": response.choices[0].finish_reason,
            }
        except Exception:
            logger.exception("llm request failed model={}", self.model)
            raise
        logger.info(
            "llm request completed model={} tool_call_count={} answer_chars={}",
            self.model,
            len(result["tool_calls"]),
            len(result["content"]),
        )
        logger.debug(
            "[llm] [output] model={} response={}",
            self.model,
            compact_for_log(result),
        )
        return result

    async def chat_stream(
        self,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]] | None = None,
        token_callback: Callable[[str], Awaitable[None]] | None = None,
    ) -> dict[str, Any]:
        """Stream answer deltas while preserving the regular tool-call shape."""
        ensure_trace_id()
        if not self.configured:
            result = await self.chat(messages, tools)
            if token_callback and result.get("content"):
                await token_callback(result["content"])
            return result
        from openai import AsyncOpenAI

        logger.info(
            "llm streaming request started model={} message_count={} tool_count={}",
            self.model,
            len(messages),
            len(tools or []),
        )
        logger.debug(
            "[llm] [stream input] model={} messages={} tools={} request_options={}",
            self.model,
            compact_for_log(list(messages)),
            compact_for_log(list(tools or [])),
            compact_for_log(self.request_options),
        )
        try:
            client = AsyncOpenAI(api_key=self.api_key, base_url=self.base_url)
            options = dict(self.request_options)
            if tools:
                options["tools"] = list(tools)
            stream = await client.chat.completions.create(
                model=self.model,
                messages=list(messages),
                stream=True,
                **options,
            )
            content_parts: list[str] = []
            tool_calls_by_index: dict[int, dict[str, str]] = {}
            finish_reason = None
            async for chunk in stream:
                if not chunk.choices:
                    continue
                choice = chunk.choices[0]
                finish_reason = choice.finish_reason or finish_reason
                delta = choice.delta
                content = delta.content or ""
                if content:
                    content_parts.append(content)
                    if token_callback:
                        await token_callback(content)
                for tool_call in delta.tool_calls or []:
                    index = tool_call.index if tool_call.index is not None else len(tool_calls_by_index)
                    accumulated = tool_calls_by_index.setdefault(
                        index,
                        {"id": "", "name": "", "arguments": ""},
                    )
                    if tool_call.id:
                        accumulated["id"] = accumulated["id"] or tool_call.id
                    if tool_call.function:
                        accumulated["name"] += tool_call.function.name or ""
                        accumulated["arguments"] += tool_call.function.arguments or ""
            result = {
                "content": "".join(content_parts),
                "tool_calls": [call for call in tool_calls_by_index.values() if call["name"]],
                "finish_reason": finish_reason,
            }
        except Exception:
            logger.exception("llm streaming request failed model={}", self.model)
            raise
        logger.info(
            "llm streaming request completed model={} tool_call_count={} answer_chars={}",
            self.model,
            len(result["tool_calls"]),
            len(result["content"]),
        )
        logger.debug("[llm] [stream output] model={} response={}", self.model, compact_for_log(result))
        return result

    @classmethod
    def from_profile(cls, profile: Mapping[str, Any] | None = None) -> "OpenAICompatibleLLM":
        from .runtime_settings import get_runtime_settings

        if profile:
            # An explicit Agent profile keeps the legacy environment fallback
            # semantics. The settings page controls the default profile used
            # by the conversation UI, which passes an empty profile.
            effective = {
                "base_url": settings.openai_base_url,
                "api_key": settings.openai_api_key,
                "model": settings.chat_model,
                "temperature": None,
                "max_tokens": None,
                "top_p": None,
            }
            nested = profile.get("llm")
            if isinstance(nested, Mapping):
                effective.update(nested)
            effective.update({key: value for key, value in profile.items() if key != "llm"})
        else:
            effective = dict(get_runtime_settings()["llm"])
        return cls(
            base_url=str(effective.get("base_url") or settings.openai_base_url),
            api_key=str(effective.get("api_key") or settings.openai_api_key),
            model=str(effective.get("model") or effective.get("model_name") or settings.chat_model),
            **{key: effective[key] for key in ("temperature", "max_tokens", "top_p") if effective.get(key) is not None},
        )


class OpenAICompatibleEmbeddingModel(EmbeddingModel):
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        dimension: int | None = None,
        timeout: float = 60.0,
        api_format: str = "openai",
        query_input_type: str = "search_query",
        document_input_type: str = "search_document",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self._dimension = dimension
        self.timeout = timeout
        self.api_format = api_format.lower()
        self.query_input_type = query_input_type
        self.document_input_type = document_input_type

    @property
    def model_name(self) -> str:
        return self.model

    @property
    def dimension(self) -> int | None:
        return self._dimension

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.api_key and self.model)

    async def embed(self, text: str) -> list[float] | None:
        return await self.embed_query(text)

    async def embed_query(self, text: str) -> list[float] | None:
        vectors = await self._embed_many([text], self.query_input_type)
        return vectors[0] if vectors else None

    async def embed_many(self, texts: Sequence[str]) -> list[list[float] | None]:
        return await self.embed_documents(texts)

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float] | None]:
        return await self._embed_many(texts, self.document_input_type)

    async def test_connection(self) -> list[float]:
        """Send one small document and verify the configured vector dimension."""
        ensure_trace_id()
        if not self.configured:
            raise ValueError("Embedding 的 base_url、api_key 和 model 不能为空")
        logger.info("embedding connection test started model={}", self.model)
        vectors = await self.embed_documents(["connection test"])
        vector = vectors[0] if vectors else None
        if not vector:
            raise ValueError("Embedding 服务未返回向量")
        if self.dimension and len(vector) != self.dimension:
            raise ValueError(f"Embedding 返回维度为 {len(vector)}，配置维度为 {self.dimension}")
        logger.info("embedding connection test completed model={} dimension={}", self.model, len(vector))
        return vector

    async def _embed_many(self, texts: Sequence[str], input_type: str) -> list[list[float] | None]:
        ensure_trace_id()
        if not self.configured or not texts:
            logger.warning(
                "embedding request skipped configured={} text_count={}",
                self.configured,
                len(texts),
            )
            return [None for _ in texts]
        if self.api_format not in {"openai", "cohere", "vllm"}:
            raise ValueError(f"不支持的 embedding API 格式：{self.api_format}")
        is_cohere = self.api_format in {"cohere", "vllm"}
        url = f"{self.base_url}/v2/embed" if is_cohere else f"{self.base_url}/embeddings"
        payload = (
            {
                "model": self.model,
                "texts": list(texts),
                "input_type": input_type,
                "embedding_types": ["float"],
            }
            if is_cohere
            else {"model": self.model, "input": list(texts)}
        )
        logger.info(
            "embedding request started model={} input_type={} text_count={}",
            self.model,
            input_type,
            len(texts),
        )
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json=payload,
                )
                response.raise_for_status()
                body = response.json()
                if is_cohere:
                    vectors = body.get("embeddings", {}).get("float", [])
                else:
                    items = sorted(body["data"], key=lambda item: item.get("index", 0))
                    vectors = [item["embedding"] for item in items]
        except Exception:
            logger.exception("embedding request failed model={}", self.model)
            raise
        logger.info("embedding request completed vector_count={}", len(vectors))
        return vectors


def default_llm() -> OpenAICompatibleLLM:
    return OpenAICompatibleLLM.from_profile()


def default_embedding_model() -> OpenAICompatibleEmbeddingModel:
    from .runtime_settings import get_runtime_settings

    embedding = get_runtime_settings()["embedding"]
    return OpenAICompatibleEmbeddingModel(
        str(embedding.get("base_url") or settings.embedding_base_url or settings.openai_base_url),
        str(embedding.get("api_key") or settings.embedding_api_key or settings.openai_api_key),
        str(embedding.get("model") or settings.embedding_model),
        dimension=int(embedding.get("dimension") or settings.embedding_dim),
        timeout=float(embedding.get("timeout") or settings.embedding_timeout),
        api_format=str(embedding.get("api_format") or settings.embedding_api_format),
        query_input_type=str(embedding.get("query_input_type") or settings.embedding_query_input_type),
        document_input_type=str(embedding.get("document_input_type") or settings.embedding_document_input_type),
    )
