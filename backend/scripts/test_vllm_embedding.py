from __future__ import annotations

import argparse
import asyncio
from urllib.parse import urlsplit, urlunsplit

import httpx

from app.config import settings
from app.service.model_client import default_embedding_model


def _server_root(base_url: str) -> str:
    parts = urlsplit(base_url.rstrip("/"))
    path = parts.path.removesuffix("/v1")
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


async def run(text: str, timeout: float) -> int:
    model = default_embedding_model()
    if not model.configured:
        print("ERROR: embedding 配置不完整，请检查 EMBEDDING_BASE_URL、EMBEDDING_API_KEY 和 EMBEDDING_MODEL")
        return 1

    root = _server_root(model.base_url)
    headers = {"Authorization": f"Bearer {model.api_key}"}
    print(f"endpoint: {root}")
    print(f"api_format: {model.api_format}")
    print(f"model: {model.model_name}")

    async with httpx.AsyncClient(timeout=timeout) as client:
        try:
            health = await client.get(f"{root}/health")
            print(f"health: {health.status_code}")
            if health.status_code >= 400:
                print(health.text[:1000])
                return 1

            models = await client.get(f"{root}/v1/models", headers=headers)
            print(f"models: {models.status_code}")
            if models.status_code >= 400:
                print(models.text[:1000])
                return 1
            model_ids = [item.get("id") for item in models.json().get("data", [])]
            print(f"available_models: {model_ids}")
            if model.model_name not in model_ids:
                print(f"ERROR: vLLM 未暴露配置的模型：{model.model_name}")
                return 1
        except httpx.HTTPError as exc:
            print(f"ERROR: 无法连接 vLLM：{exc}")
            return 1

    try:
        vector = await model.embed_query(text)
    except httpx.HTTPStatusError as exc:
        print(f"embedding: {exc.response.status_code}")
        print(f"ERROR: vLLM embedding 请求失败：{exc.response.text[:2000]}")
        return 1
    except httpx.HTTPError as exc:
        print(f"ERROR: embedding 请求连接失败：{exc}")
        return 1
    except Exception as exc:
        print(f"ERROR: embedding 请求失败：{exc}")
        return 1

    if not vector:
        print("ERROR: vLLM 返回了空向量")
        return 1
    print(f"embedding: 200")
    print(f"vector_length: {len(vector)}")
    print(f"expected_dimension: {settings.embedding_dim}")
    if settings.embedding_dim and len(vector) != settings.embedding_dim:
        print("ERROR: 返回向量维度与 EMBEDDING_DIM 不一致")
        return 1
    print(f"vector_preview: {vector[:3]}")
    print("result: OK")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="测试配置中的本地 vLLM embedding 服务")
    parser.add_argument("--text", default="test", help="用于测试的文本")
    parser.add_argument("--timeout", type=float, default=settings.embedding_timeout, help="HTTP 超时时间（秒）")
    args = parser.parse_args()
    return asyncio.run(run(args.text, args.timeout))


if __name__ == "__main__":
    raise SystemExit(main())
