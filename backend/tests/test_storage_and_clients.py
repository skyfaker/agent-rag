from pathlib import Path
from types import SimpleNamespace

import pytest

from app.config import settings
from app.service.model_client import OpenAICompatibleEmbeddingModel, OpenAICompatibleLLM
from app.storage import ObjectStorage


def test_local_storage_put_get_and_delete(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "storage_backend", "local")
    monkeypatch.setattr(settings, "local_storage_dir", str(tmp_path))
    storage = ObjectStorage()

    storage.put("workspace/file.txt", b"hello", "text/plain")
    assert storage.get("workspace/file.txt") == b"hello"
    storage.delete("workspace/file.txt")
    storage.delete("workspace/file.txt")
    assert not (tmp_path / "workspace/file.txt").exists()


def test_local_storage_rejects_path_escape(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "storage_backend", "local")
    monkeypatch.setattr(settings, "local_storage_dir", str(tmp_path))
    storage = ObjectStorage()

    with pytest.raises(ValueError):
        storage.put("../outside.txt", b"bad", "text/plain")


def test_llm_profile_and_unconfigured_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "openai_base_url", "")
    monkeypatch.setattr(settings, "openai_api_key", "")
    llm = OpenAICompatibleLLM.from_profile({"model": "test-model", "temperature": 0.2})
    assert llm.model == "test-model"
    assert llm.request_options == {"temperature": 0.2}
    assert not llm.configured


@pytest.mark.asyncio
async def test_unconfigured_embedding_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    model = OpenAICompatibleEmbeddingModel("", "", "model", dimension=3)
    assert not model.configured
    assert await model.embed("text") is None
    assert await model.embed_documents(["a", "b"]) == [None, None]


@pytest.mark.asyncio
async def test_openai_compatible_llm_parses_tool_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    import openai

    class Completions:
        async def create(self, **kwargs):
            assert kwargs["model"] == "test-model"
            assert kwargs["tools"][0]["function"]["name"] == "lookup"
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        finish_reason="tool_calls",
                        message=SimpleNamespace(
                            content=None,
                            tool_calls=[
                                SimpleNamespace(
                                    id="call-1",
                                    function=SimpleNamespace(name="lookup", arguments='{"q":"x"}'),
                                )
                            ],
                        ),
                    )
                ]
            )

    class FakeClient:
        def __init__(self, **kwargs):
            assert kwargs == {"api_key": "key", "base_url": "http://llm"}
            self.chat = SimpleNamespace(completions=Completions())

    monkeypatch.setattr(openai, "AsyncOpenAI", FakeClient)
    llm = OpenAICompatibleLLM("http://llm", "key", "test-model", temperature=0.1)
    result = await llm.chat(
        [{"role": "user", "content": "find"}],
        [{"type": "function", "function": {"name": "lookup"}}],
    )
    assert result["content"] == ""
    assert result["finish_reason"] == "tool_calls"
    assert result["tool_calls"] == [{"id": "call-1", "name": "lookup", "arguments": '{"q":"x"}'}]


@pytest.mark.asyncio
async def test_llm_connection_test_uses_models_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    import openai

    class Models:
        async def list(self):
            return SimpleNamespace(data=[SimpleNamespace(id="test-model")])

    class FakeClient:
        def __init__(self, **kwargs):
            assert kwargs == {"api_key": "key", "base_url": "http://llm"}
            self.models = Models()

    monkeypatch.setattr(openai, "AsyncOpenAI", FakeClient)
    await OpenAICompatibleLLM("http://llm", "key", "test-model").test_connection()


@pytest.mark.asyncio
async def test_openai_embedding_sorts_openai_response(monkeypatch: pytest.MonkeyPatch) -> None:
    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"data": [{"index": 1, "embedding": [0.2]}, {"index": 0, "embedding": [0.1]}]}

    class Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return False

        async def post(self, url, headers, json):
            assert url == "http://embedding/embeddings"
            assert json == {"model": "embed", "input": ["a", "b"]}
            return Response()

    monkeypatch.setattr("app.service.model_client.httpx.AsyncClient", lambda timeout: Client())
    model = OpenAICompatibleEmbeddingModel("http://embedding", "key", "embed")
    assert await model.embed_documents(["a", "b"]) == [[0.1], [0.2]]


@pytest.mark.asyncio
async def test_embedding_connection_test_validates_dimension(monkeypatch: pytest.MonkeyPatch) -> None:
    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"data": [{"index": 0, "embedding": [0.1, 0.2]}]}

    class Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return False

        async def post(self, url, headers, json):
            assert url == "http://embedding/embeddings"
            assert json == {"model": "embed", "input": ["connection test"]}
            return Response()

    monkeypatch.setattr("app.service.model_client.httpx.AsyncClient", lambda timeout: Client())
    model = OpenAICompatibleEmbeddingModel("http://embedding", "key", "embed", dimension=2)
    assert await model.test_connection() == [0.1, 0.2]
