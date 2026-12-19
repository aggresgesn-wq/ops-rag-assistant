"""OpenAI-compatible entry point for the same LangChain RAG graph as rag.py."""
from __future__ import annotations

import hmac
import json
import os
import time
import uuid
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from rag import run_rag

app = FastAPI(title="Operations RAG API", version="1.0")
MODEL = "ops-rag"


class Message(BaseModel):
    role: str
    content: str | list[dict[str, Any]]


class ChatRequest(BaseModel):
    model: str = MODEL
    messages: list[Message]
    stream: bool = False


def authorize(authorization: str | None) -> None:
    key = os.environ.get("RAG_API_KEY", "")
    if not key or not hmac.compare_digest(authorization or "", "Bearer " + key):
        raise HTTPException(401, "Invalid API key")


def question_from(messages: list[Message]) -> str:
    for message in reversed(messages):
        if message.role == "user":
            text = message.content if isinstance(message.content, str) else " ".join(
                str(part.get("text", "")) for part in message.content if part.get("type") == "text"
            )
            if text.strip():
                return text.strip()
    raise HTTPException(400, "A user question is required")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/v1/models")
def models(authorization: str | None = Header(default=None)):
    authorize(authorization)
    return {"object": "list", "data": [{"id": MODEL, "object": "model", "created": 0, "owned_by": "rag-lab"}]}


@app.post("/v1/chat/completions")
def complete(request: ChatRequest, authorization: str | None = Header(default=None)):
    authorize(authorization)
    if request.model != MODEL:
        raise HTTPException(404, "Unknown model")
    question = question_from(request.messages)
    try:
        result = run_rag(question)
    except Exception as exc:
        # Never treat upstream API or inference failure as evidence insufficiency.
        raise HTTPException(502, "RAG upstream failure: " + type(exc).__name__) from exc
    answer = result["answer"]
    identifier = "chatcmpl-" + uuid.uuid4().hex
    created = int(time.time())
    if request.stream:
        # One completed, source-validated answer; not token-level streaming.
        def events():
            base = {"id": identifier, "object": "chat.completion.chunk", "created": created, "model": MODEL}
            for delta, finish in [({"role": "assistant", "content": answer}, None), ({}, "stop")]:
                yield "data: " + json.dumps({**base, "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}, ensure_ascii=False) + "\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(events(), media_type="text/event-stream")
    return {"id": identifier, "object": "chat.completion", "created": created, "model": MODEL,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": answer}, "finish_reason": "stop"}]}
