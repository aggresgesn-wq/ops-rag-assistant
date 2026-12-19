"""Local operations Q&A: Qwen3 embedding -> Qwen3 rerank -> DeepSeek excerpt.

Run with the project's Python 3.12 virtual environment:
    python rag.py "Open WebUI 模型列表为空，应该怎样处理？"
"""
from __future__ import annotations

import math
import os
import re
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _load_docs() -> dict[str, str]:
    docs = {
        path.name: path.read_text(encoding="utf-8-sig").split("来源 https")[0].strip()
        for path in sorted(BASE_DIR.glob("0*.md"))
    }
    if not docs:
        raise RuntimeError("No 0*.md knowledge documents found next to rag.py")
    return docs


DOCS = _load_docs()
SYSTEM_PROMPT = (
    "你是运维知识库的原文摘录器。只能逐字摘录用户提供原文中的一个连续片段，"
    "优先摘录直接回答问题的总结句或相邻句子；不得改写、总结、补充或解释，"
    "不要输出编号列表、标题、代码块、引号、省略号或文件名。"
    "若原文没有足够依据，只输出：资料不足。"
)


def _env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None or not value.strip():
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value.strip()


def terms(text: str) -> set[str]:
    text = text.lower()
    return set(
        re.findall(r"[a-z0-9_:#.-]+", text)
        + re.findall(r"(?=([\u4e00-\u9fff]{2}))", text)
    )


def lexical(query: str, text: str) -> float:
    query_terms = terms(query)
    return len(query_terms & terms(text)) / max(1, len(query_terms))


def cosine(left: list[float], right: list[float]) -> float:
    return sum(a * b for a, b in zip(left, right)) / max(
        1e-9,
        math.sqrt(sum(a * a for a in left) * sum(b * b for b in right)),
    )


def guard(text: str, selected: str) -> str:
    """Only allow a verbatim, sufficiently long excerpt from the selected file."""
    cleaned = text.strip()
    if len(cleaned) < 8 or cleaned not in DOCS[selected]:
        return "资料不足"
    return f"{cleaned} [{selected}]"


@lru_cache(maxsize=1)
def _embedding_client():
    from langchain_openai import OpenAIEmbeddings

    return OpenAIEmbeddings(
        model=_env("EMBEDDING_MODEL", "Qwen/Qwen3-Embedding-8B"),
        api_key=_env("SILICONFLOW_API_KEY"),
        base_url=_env("SILICONFLOW_BASE_URL", "https://api.siliconflow.cn/v1"),
        check_embedding_ctx_length=False,
        timeout=120,
        max_retries=1,
    )


@lru_cache(maxsize=1)
def _chat_client():
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=_env("DEEPSEEK_MODEL", "deepseek-chat"),
        api_key=_env("DEEPSEEK_API_KEY"),
        base_url=_env("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        temperature=0,
        max_tokens=int(_env("DEEPSEEK_MAX_TOKENS", "512")),
        timeout=120,
        max_retries=1,
    )


def retrieve(query: str, k: int | None = None) -> list[dict[str, Any]]:
    """Dense + keyword coarse retrieval over the local Markdown documents."""
    if not query.strip():
        raise ValueError("query must not be empty")
    names = list(DOCS)
    top_k = k if k is not None else int(_env("RETRIEVAL_TOP_K", "2"))
    top_k = max(1, min(top_k, len(names)))

    vectors = _embedding_client().embed_documents([query] + [DOCS[name] for name in names])
    query_vector, document_vectors = vectors[0], vectors[1:]
    rows = []
    for name, vector in zip(names, document_vectors):
        dense = cosine(query_vector, vector)
        keyword = lexical(query, DOCS[name])
        rows.append(
            {
                "name": name,
                "dense": dense,
                "lexical": keyword,
                "hybrid": 0.6 * dense + 0.4 * keyword,
            }
        )
    rows.sort(key=lambda row: row["hybrid"], reverse=True)
    return rows[:top_k]


def parse_rerank_response(payload: dict[str, Any], names: list[str]) -> list[dict[str, Any]]:
    """Validate a SiliconFlow rerank response and sort it by relevance."""
    raw = payload.get("results")
    if not isinstance(raw, list):
        raise ValueError("rerank response has no results list")
    rows = []
    seen: set[int] = set()
    for item in raw:
        index = item.get("index")
        score = item.get("relevance_score")
        if not isinstance(index, int) or index < 0 or index >= len(names) or index in seen:
            raise ValueError("rerank response contains an invalid index")
        if not isinstance(score, (int, float)):
            raise ValueError("rerank response contains an invalid score")
        seen.add(index)
        rows.append({"name": names[index], "score": float(score)})
    if not rows:
        raise ValueError("rerank response is empty")
    rows.sort(key=lambda row: row["score"], reverse=True)
    return rows


def rerank(query: str, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rerank coarse candidates with SiliconFlow's Qwen3-Reranker-8B."""
    if not candidates:
        raise ValueError("no candidates to rerank")
    names = [row["name"] for row in candidates]
    base_url = _env("SILICONFLOW_BASE_URL", "https://api.siliconflow.cn/v1").rstrip("/")
    response = requests.post(
        base_url + "/rerank",
        headers={
            "Authorization": "Bearer " + _env("SILICONFLOW_API_KEY"),
            "Content-Type": "application/json",
        },
        json={
            "model": _env("RERANK_MODEL", "Qwen/Qwen3-Reranker-8B"),
            "query": query,
            "documents": [DOCS[name] for name in names],
            "top_n": len(names),
            "return_documents": False,
        },
        timeout=120,
    )
    if response.status_code != 200:
        raise RuntimeError(
            f"rerank request failed: HTTP {response.status_code}: {response.text[:300]}"
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise ValueError("rerank response is not valid JSON") from exc
    return parse_rerank_response(payload, names)


def normalize_content(content: Any) -> str:
    """OpenAI/LangChain content can be a string or a list of content blocks."""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                parts.append(str(item.get("text", "")))
        return "".join(parts).strip()
    return str(content).strip()


def extract(query: str, document: str) -> str:
    from langchain_core.messages import HumanMessage, SystemMessage

    response = _chat_client().invoke(
        [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(
                content=f"问题：{query}\n\n原文：\n{document}\n\n"
                "只输出原文摘录或“资料不足”。"
            ),
        ]
    )
    return normalize_content(response.content)


def ask(query: str, k: int | None = None, threshold: float | None = None) -> str:
    threshold = (
        threshold
        if threshold is not None
        else float(_env("RERANK_THRESHOLD", "0.45"))
    )
    candidates = retrieve(query, k)
    ranked = rerank(query, candidates)
    best = ranked[0]
    best_hybrid = next(row["hybrid"] for row in candidates if row["name"] == best["name"])
    print(
        f"候选 {best['name']} rerank={best['score']:.4f} "
        f"hybrid={best_hybrid:.4f}"
    )
    if best["score"] < threshold:
        return "资料不足"
    return guard(extract(query, DOCS[best["name"]]), best["name"])


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit('用法：python rag.py "问题"')
    try:
        print(ask(" ".join(sys.argv[1:])))
    except Exception as exc:  # keep the CLI failure visible without a traceback
        print(f"调用异常：{type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
