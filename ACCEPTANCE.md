# 新版 LCEL + DeepSeek API + Ollama 本地聊天验收记录

验收日期：2026-12-19（Asia/Shanghai）；结论：**通过**。旧版纯 API 报告仍保留在 [docs/archive/api-only-ACCEPTANCE.md](docs/archive/api-only-ACCEPTANCE.md)，不作为本次架构的通过证据。

## 1. 实际环境

| 项目 | 实际值 |
|---|---|
| 虚拟机 | CentOS Linux 7.9.2009，x86_64 |
| CPU / 内存 | 2 vCPU / 7.6 GiB（另配 2 GiB swap） |
| 磁盘 | 根分区 47 GB，部署前可用约 35 GB |
| GPU | 无 |
| Docker | Docker Engine 26.1.4 / Docker Compose v2.27.1 |
| Python | 3.12.16（虚拟机内 `.venv`） |
| 其他 | Dify 容器同时运行；项目本身不依赖 Dify |

## 2. 部署状态

| 服务 | 状态 |
|---|---|
| `rag-lab-open-webui-1` | Up，healthy；网页入口和原生 Knowledge |
| `rag-lab-rag-api-1` | Up，healthy；OpenAI 兼容 `ops-rag` 接口 |
| `rag-lab-ollama-1` | Up，healthy；本地聊天模型 `deepseek-r1:1.5b` |
| `rag-lab-pgvector-1` | Up，healthy；原生网页知识库向量库 |
| `rag-lab-rag-cli` | 按需运行；测试、终端问答和批量评测 |

Open WebUI 发布到 VM 的 `0.0.0.0:3000`，Ollama 发布到 `0.0.0.0:11434`，浏览器直接访问 `http://<VM_IP>:3000`；`rag-api` 不发布宿主机端口。VM 的 firewalld 已放行 `3000/tcp` 和 `11434/tcp`。

## 3. 模型与调用链

| 用途 | 实际实现 |
|---|---|
| 嵌入 | SiliconFlow `Qwen/Qwen3-Embedding-8B`，终端/网页主链使用 4096 维；网页原生知识库使用 2048 维 |
| 重排 | SiliconFlow `Qwen/Qwen3-Reranker-8B` |
| 主 RAG 生成 | DeepSeek API，`deepseek-chat`（接口本次实际返回 `deepseek-flash`） |
| 自定义网页模型 | `ops-rag`：Open WebUI → `rag-api` → `run_rag()` → LCEL → DeepSeek API |
| 本地聊天 | Ollama `deepseek-r1:1.5b`；Open WebUI 直接选择该模型，不参与 `ops-rag` 主链 |
| 原生知识库 | Open WebUI Knowledge「运维排障」，8 篇文档，pgvector `halfvec(2048)` + HNSW |

## 4. 验收结果

- `test_rag.py`：输出 `8 lexical + 2 citation + 4 interface checks passed`。
- `test_chain.py`：6 个 unittest 通过，验证真实 LangChain Runnable、证据门控、引文校验、内部 API 鉴权和流式响应。
- `evaluate.py`：九题全部“符合”；7 道可回答题命中正确文件并附来源，2 道无依据题返回“资料不足”。最终结果见 [docs/results/evaluate-20261219.csv](docs/results/evaluate-20261219.csv)。
- `check_services.py`：Open WebUI 网页知识库检索、DeepSeek API、Ollama 本地聊天、`ops-rag` 真实问答、Qwen3 Embedding、Qwen3 Rerank 全部通过。
- 强制重建：执行 `docker compose up -d --force-recreate` 后，Open WebUI、pgvector、Ollama、rag-api 重新创建；`ollama list` 仍显示 `deepseek-r1:1.5b`；知识库仍为 8 个文件；重建后 `check_services.py` 再次通过。
- 直连访问：宿主机访问 `http://<VM_IP>:3000/` 返回 HTTP 200；带浏览器 Origin 的登录请求返回 200；`http://<VM_IP>:11434/api/tags` 返回 200。
- 界面截图：当前版本的实际问答、拒答和模型列表截图见 [docs/screenshots/README.md](docs/screenshots/README.md)。截图中登录后的 `ops-rag` 问答已产生新的真实对话记录。
- 检索语义：Q1“Open WebUI 模型列表为空，日志提示域名解析失败，应该怎样处理？”最终返回“处理方式是：把 `/etc/firewalld/firewalld.conf` 的 `CleanupOnExit` 设为 `no`，再执行 `systemctl restart docker` 重建 Docker NAT 链，最后刷新 Open WebUI 的模型列表。”并附 `[01-docker-network.md]`。

## 5. 环境注意事项

- 本实验虚拟机的 DNS 返回 Fake-IP（模型 CDN 域名解析为 `198.18.x.x`），Ollama 曾报 `redirect target not allowed: ... resolves to non-public`。本次在 VM 上用 `compose.override.yaml` 为 Ollama 固定 `registry.ollama.ai` 和模型 CDN 的真实公网 IP 后拉取成功；该文件是环境特定配置，未提交到仓库。普通公网 DNS 环境不需要它。
- 本地 Ollama 模型只用于聊天对照；若未拉取模型，`ops-rag` 主链仍应通过 DeepSeek API 工作。`check_services.py` 会分别检查这两条路径。
- 本次未做并发压测；小样本评测不能代表生产准确率。DeepSeek 与 SiliconFlow 是付费外部 API，生产前需确认额度、合规和密钥管理。
