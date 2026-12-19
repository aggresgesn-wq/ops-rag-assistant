# DeepSeek API 主 RAG 与 Ollama 本地聊天的排障指引（设计手册）

此文为当前部署的排障指引，不是已经发生的故障或实测记录。

## 现象：网页选择 ops-rag 后问答失败

Open WebUI 中的 `ops-rag` 是自定义 LangChain 链：Open WebUI → 内部 `rag-api` → `run_rag()` → LCEL → DeepSeek API。它使用 DeepSeek API 生成、Qwen3 API 嵌入和重排，不依赖本地 Ollama 模型；本地模型缺失时应该只影响 Open WebUI 的普通本地聊天，不应让 `ops-rag` 调用失败。

先执行 `docker compose ps` 和 `docker compose logs --tail 80 rag-api open-webui`，区分进程、网络、鉴权和模型调用问题。`rag-api` 的 `/health` 只证明进程可达，不能证明 DeepSeek API 或 Qwen3 API 可用。

- 检查 `.env` 的 `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`，确认 DeepSeek 账号余额和网络。
- 检查 `SILICONFLOW_API_KEY`、嵌入和重排模型名，执行 `python check_services.py` 中的 DeepSeek API、Qwen3 Embedding 和 Qwen3 Rerank 检查。
- 在 Open WebUI 管理员设置 → Connections 中核对 OpenAI 兼容连接为 `http://rag-api:8000/v1`、令牌为 `.env` 的 `RAG_API_KEY`，默认模型为 `ops-rag`。
- 若 `rag-api` 返回 502 或日志出现上游异常，属于调用异常；不能把调用异常当成“资料不足”拒答。

## Ollama 本地聊天

Ollama 容器只用于 Open WebUI 直接选择 `deepseek-r1:1.5b` 的本地聊天；它不是 `ops-rag` 的生成模型。使用 `docker compose exec ollama ollama list` 检查模型；如果 Ollama 模型未下载，执行 `docker compose exec ollama ollama pull deepseek-r1:1.5b`（换成实际标签）。本地模型下载失败时，先检查 Docker 网络和模型 CDN；`ops-rag` 主链仍可单独通过 DeepSeek API 工作。

## 数据持久化

Ollama 的模型文件保存在 models 命名卷的 `/root/.ollama`，Open WebUI 数据在 knowledge 卷，原生网页向量数据库在 pgvector 卷。容器重建时不要删除数据卷。完成重建后分别用 `ollama list` 检查本地聊天模型、用 `ops-rag` 发起有来源问答，再核对原生知识库文件和问答。

来源 https://ollama.com/library/deepseek-r1
