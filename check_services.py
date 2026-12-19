"""Check Open WebUI, DeepSeek chat, Qwen3 embedding and Qwen3 rerank."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None or not value.strip():
        raise RuntimeError("缺少环境变量：" + name)
    return value.strip()


def check():
    ds_base = env("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
    sf_base = env("SILICONFLOW_BASE_URL", "https://api.siliconflow.cn/v1").rstrip("/")
    ds_headers = {
        "Authorization": "Bearer " + env("DEEPSEEK_API_KEY"),
        "Content-Type": "application/json",
    }
    sf_headers = {
        "Authorization": "Bearer " + env("SILICONFLOW_API_KEY"),
        "Content-Type": "application/json",
    }

    try:
        response = requests.get("http://127.0.0.1:3000/health", timeout=10)
        if response.status_code != 200:
            return 2, "Open WebUI 健康检查失败：" + str(response.status_code)
        print("Open WebUI 健康检查通过")

        response = requests.post(
            ds_base + "/chat/completions",
            headers=ds_headers,
            json={
                "model": env("DEEPSEEK_MODEL", "deepseek-chat"),
                "messages": [{"role": "user", "content": "只回答 OK"}],
                "temperature": 0,
                "max_tokens": 32,
            },
            timeout=90,
        )
        if response.status_code != 200:
            return 2, "DeepSeek 请求失败：" + str(response.status_code) + " " + response.text[:200]
        payload = response.json()
        try:
            answer = payload["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, TypeError):
            return 3, "DeepSeek 响应结构异常"
        if not answer:
            return 3, "DeepSeek 返回空内容"
        print("DeepSeek 对话通过：" + str(payload.get("model", "")) + " -> " + answer[:30])

        response = requests.post(
            sf_base + "/embeddings",
            headers=sf_headers,
            json={
                "model": env("EMBEDDING_MODEL", "Qwen/Qwen3-Embedding-8B"),
                "input": ["健康检查"],
                "encoding_format": "float",
            },
            timeout=120,
        )
        if response.status_code != 200:
            return 2, "Qwen3 Embedding 请求失败：" + str(response.status_code) + " " + response.text[:200]
        payload = response.json()
        try:
            dimension = len(payload["data"][0]["embedding"])
        except (KeyError, IndexError, TypeError):
            return 3, "Qwen3 Embedding 响应结构异常"
        if dimension < 1:
            return 3, "Qwen3 Embedding 返回空向量"
        print("Qwen3 Embedding 通过：维度 " + str(dimension))

        response = requests.post(
            sf_base + "/rerank",
            headers=sf_headers,
            json={
                "model": env("RERANK_MODEL", "Qwen/Qwen3-Reranker-8B"),
                "query": "test:2c14dbc 有多少层？",
                "documents": [
                    "测试镜像 test:2c14dbc 共 13 层。",
                    "Jenkins 构建成功的页面没有变化时检查部署步骤。",
                ],
                "top_n": 2,
                "return_documents": False,
            },
            timeout=120,
        )
        if response.status_code != 200:
            return 2, "Qwen3 Rerank 请求失败：" + str(response.status_code) + " " + response.text[:200]
        payload = response.json()
        try:
            top = payload["results"][0]
            float(top["relevance_score"])
        except (KeyError, IndexError, TypeError, ValueError):
            return 3, "Qwen3 Rerank 响应结构异常"
        print("Qwen3 Rerank 通过：最高分 " + str(top["relevance_score"]))
    except requests.RequestException as exc:
        return 2, "网络请求失败：" + str(exc)
    except (KeyError, ValueError, RuntimeError) as exc:
        return 3, "检查失败：" + str(exc)
    return 0, "Open WebUI、DeepSeek、Qwen3 Embedding、Qwen3 Rerank 均通过"


if __name__ == "__main__":
    status, message = check()
    print(message)
    sys.exit(status)
