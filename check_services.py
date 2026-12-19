"""Check Open WebUI, DeepSeek API, Ollama local chat, web knowledge retrieval, Qwen3 embedding and Qwen3 rerank."""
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
    sf_base = env("SILICONFLOW_BASE_URL", "https://api.siliconflow.cn/v1").rstrip("/")
    sf_headers = {
        "Authorization": "Bearer " + env("SILICONFLOW_API_KEY"),
        "Content-Type": "application/json",
    }
    ds_base = env("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
    ds_headers = {
        "Authorization": "Bearer " + env("DEEPSEEK_API_KEY"),
        "Content-Type": "application/json",
    }

    try:
        web_base = env("OPENWEBUI_URL", "http://localhost:3000").rstrip("/")
        response = requests.get(web_base + "/health", timeout=10)
        if response.status_code != 200:
            return 2, "Open WebUI 健康检查失败：" + str(response.status_code)
        print("Open WebUI 健康检查通过")

        response = requests.post(
            web_base + "/api/v1/auths/signin",
            json={
                "email": env("WEBUI_ADMIN_EMAIL"),
                "password": env("WEBUI_ADMIN_PASSWORD"),
            },
            timeout=30,
        )
        if response.status_code != 200:
            return 2, "Open WebUI 管理员登录失败：" + str(response.status_code)
        knowledge_headers = {"Authorization": "Bearer " + response.json()["token"]}

        response = requests.get(web_base + "/api/v1/knowledge/?page=1", headers=knowledge_headers, timeout=30)
        if response.status_code != 200:
            return 2, "Open WebUI 知识库列表读取失败：" + str(response.status_code)
        knowledge_bases = response.json().get("items", [])
        knowledge_base = next((item for item in knowledge_bases if item.get("name") == "运维排障"), None)
        if knowledge_base is None:
            return 2, "Open WebUI 网页知识库“运维排障”不存在，请先运行 python setup_knowledge_base.py"
        response = requests.post(
            web_base + "/api/v1/retrieval/query/collection",
            headers=knowledge_headers,
            json={
                "collection_names": [knowledge_base["id"]],
                "query": "Open WebUI 模型列表为空，日志提示域名解析失败，应该怎样处理？",
                "k": 1,
            },
            timeout=120,
        )
        if response.status_code != 200:
            return 2, "Open WebUI 知识库检索失败：" + str(response.status_code) + " " + response.text[:200]
        try:
            metadata = response.json()["metadatas"][0][0]
            top_name = metadata.get("name") or metadata.get("source")
        except (KeyError, IndexError, TypeError):
            return 3, "Open WebUI 知识库检索响应结构异常"
        if top_name != "01-docker-network.md":
            return 3, "Open WebUI 知识库检索命中错误：" + str(top_name)
        print("Open WebUI 网页知识库检索通过：" + str(top_name))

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
            return 2, "DeepSeek API 请求失败：" + str(response.status_code) + " " + response.text[:200]
        payload = response.json()
        try:
            ds_answer = payload["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, TypeError):
            return 3, "DeepSeek API 响应结构异常"
        if not ds_answer:
            return 3, "DeepSeek API 返回空内容"
        print("DeepSeek API 对话通过：" + str(payload.get("model", "")) + " -> " + ds_answer[:30])

        ollama = env("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
        model = env("OLLAMA_MODEL", "deepseek-r1:1.5b")
        response = requests.get(ollama + "/api/tags", timeout=15)
        response.raise_for_status()
        if model not in {item.get("name") for item in response.json().get("models", [])}:
            return 2, "Ollama 模型未下载：" + model
        response = requests.post(ollama + "/api/chat", json={
            "model": model, "messages": [{"role": "user", "content": "只回答 OK"}],
            "stream": False, "options": {"temperature": 0, "num_predict": 1024},
        }, timeout=300)
        response.raise_for_status()
        answer = response.json().get("message", {}).get("content", "").strip()
        if not answer:
            return 3, "Ollama DeepSeek-R1 返回空内容"
        print("Ollama DeepSeek-R1 本地生成通过：" + model)

        # Verify the same LangChain graph actually serves Open WebUI's ops-rag model.
        response = requests.get(web_base + "/api/models", headers=knowledge_headers, timeout=30)
        response.raise_for_status()
        if not any(item.get("id") == "ops-rag" for item in response.json().get("data", [])):
            return 2, "Open WebUI 未发现 ops-rag 模型；检查内部 rag-api 连接"
        print("Open WebUI 已发现 LangChain ops-rag 模型")
        response = requests.post(web_base + "/api/chat/completions", headers=knowledge_headers,
            json={"model": "ops-rag", "messages": [{"role": "user", "content": "test:2c14dbc 有多少层？"}], "stream": False}, timeout=360)
        response.raise_for_status()
        grounded = response.json()["choices"][0]["message"]["content"]
        if "13" not in grounded or "[05-acr.md]" not in grounded:
            return 3, "LangChain 网页端真实问答未通过来源与事实检查"
        print("Open WebUI → rag-api → LCEL → DeepSeek API 实际问答通过")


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
    return 0, "Open WebUI、DeepSeek API、Ollama 本地聊天、网页知识库、Qwen3 Embedding、Qwen3 Rerank 均通过"


if __name__ == "__main__":
    status, message = check()
    print(message)
    sys.exit(status)
