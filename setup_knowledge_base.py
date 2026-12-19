"""Create the Open WebUI knowledge base and upload the self-prepared knowledge documents.

Prerequisites:
- Open WebUI is running, and the admin credentials are present in .env.
- The pgvector and Qwen3 model settings from compose.yaml are active.

The script is idempotent: an existing knowledge base is reused and files that
are already attached to it are skipped. Pass `--prune` to remove files from the
knowledge base that no longer exist as `0*.md` in this directory.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))

KB_NAME = "运维排障"
KB_DESCRIPTION = "本项目实际部署与排障记录：Docker 网络、Open WebUI 访问、pgvector 索引与持久化"


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None or not value.strip():
        raise RuntimeError("缺少环境变量：" + name)
    return value.strip()


def main() -> None:
    base = env("OPENWEBUI_URL", "http://127.0.0.1:3000").rstrip("/")
    local_files = sorted(Path(__file__).parent.glob("0*.md"))
    local_names = {path.name for path in local_files}
    session = requests.Session()
    response = session.post(
        base + "/api/v1/auths/signin",
        json={
            "email": env("WEBUI_ADMIN_EMAIL"),
            "password": env("WEBUI_ADMIN_PASSWORD"),
        },
        timeout=30,
    )
    response.raise_for_status()
    headers = {"Authorization": "Bearer " + response.json()["token"]}

    response = session.get(base + "/api/v1/knowledge/?page=1", headers=headers, timeout=30)
    response.raise_for_status()
    knowledge_bases = response.json().get("items", [])
    knowledge_base = next((item for item in knowledge_bases if item.get("name") == KB_NAME), None)
    if knowledge_base is None:
        response = session.post(
            base + "/api/v1/knowledge/create",
            headers=headers,
            json={"name": KB_NAME, "description": KB_DESCRIPTION},
            timeout=30,
        )
        response.raise_for_status()
        knowledge_base = response.json()
        print("已创建知识库：" + KB_NAME)
    else:
        print("复用已有知识库：" + KB_NAME)
        if knowledge_base.get("description") != KB_DESCRIPTION:
            response = session.post(
                base + "/api/v1/knowledge/" + knowledge_base["id"] + "/update",
                headers=headers,
                json={"name": KB_NAME, "description": KB_DESCRIPTION},
                timeout=30,
            )
            response.raise_for_status()
            print("已更新知识库描述")
    knowledge_id = knowledge_base["id"]

    response = session.get(
        base + "/api/v1/knowledge/" + knowledge_id + "/files?page=1",
        headers=headers,
        timeout=30,
    )
    response.raise_for_status()
    knowledge_items = response.json().get("items", [])
    existing = {item["filename"] for item in knowledge_items}

    if "--prune" in sys.argv:
        for item in knowledge_items:
            if item["filename"] in local_names:
                continue
            response = session.post(
                base + "/api/v1/knowledge/" + knowledge_id + "/file/remove",
                headers=headers,
                params={"delete_file": "true"},
                json={"file_id": item["id"]},
                timeout=60,
            )
            response.raise_for_status()
            existing.discard(item["filename"])
            print("已移除过期文件：" + item["filename"])

    for path in local_files:
        if path.name in existing:
            print("跳过已上传文件：" + path.name)
            continue
        with path.open("rb") as handle:
            response = session.post(
                base + "/api/v1/files/?process_in_background=false",
                headers=headers,
                files={"file": (path.name, handle, "text/markdown")},
                data={"metadata": json.dumps({"knowledge_id": knowledge_id})},
                timeout=300,
            )
        response.raise_for_status()
        file_id = response.json()["id"]
        status = ""
        deadline = time.time() + 300
        while time.time() < deadline:
            status_response = session.get(
                base + "/api/v1/files/" + file_id + "/process/status",
                headers=headers,
                timeout=30,
            )
            if status_response.status_code == 200:
                status = status_response.json().get("status", "")
                if status in ("completed", "failed"):
                    break
            time.sleep(1)
        if status != "completed":
            raise RuntimeError("文件处理失败：" + path.name + " status=" + status)
        print("已上传并建立索引：" + path.name)

    response = session.get(
        base + "/api/v1/knowledge/" + knowledge_id + "/files?page=1",
        headers=headers,
        timeout=30,
    )
    response.raise_for_status()
    item_count = len(response.json().get("items", []))
    print("知识库就绪：" + KB_NAME + "，文件数 " + str(item_count) + "，ID " + knowledge_id)


if __name__ == "__main__":
    try:
        main()
    except requests.RequestException as exc:
        raise SystemExit("请求 Open WebUI 失败：" + str(exc)) from exc
    except (KeyError, ValueError, RuntimeError) as exc:
        raise SystemExit("初始化知识库失败：" + str(exc)) from exc
