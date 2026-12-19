# 基于 Docker、LangChain 与 Ollama 的运维故障问答系统

采用 Qwen3-Embedding-8B 嵌入、Qwen3-Reranker-8B 重排、DeepSeek API 对话，并保留 Ollama 本地 DeepSeek-R1 聊天的运维故障问答系统。

本项目面向 Linux、Docker、Jenkins、ACR 等运维排障场景。以真实脱敏记录为知识来源，返回可核对的原文及文件名；资料不足时拒答，不自动执行任何运维命令。

**当前状态：已在实际 CentOS 7.9 虚拟机完成 Docker Compose 部署、DeepSeek API 与 Ollama 本地聊天接入、九题评估和强制重建持久化验证。** 旧版纯 API 实测报告仅作为历史证据，见 [docs/archive/](docs/archive/)。

## 系统架构

```mermaid
flowchart LR
    A[浏览器 Open WebUI] -->|ops-rag| B[内部 FastAPI]
    C[CLI rag.py] --> D[LangChain LCEL]
    B --> D
    D --> E[Markdown 短文档]
    D --> F[Qwen3-Embedding-8B]
    F --> G[语义 + 关键词混合召回]
    G --> H[Qwen3-Reranker-8B]
    H --> I{相关性阈值}
    I -->|不足| J[资料不足]
    I -->|通过| K[ChatPromptTemplate]
    K --> L[ChatOpenAI: DeepSeek API]
    L --> N[StrOutputParser + 引文校验]
    N --> O[带来源回答或拒答]
    A -. 本地聊天 .-> Q[Ollama: DeepSeek-R1]
    A -. 原生 Knowledge 对照 .-> P[(pgvector)]
```

| 技术 | 实际作用 |
|---|---|
| Docker Compose | 编排 Open WebUI、rag-api、Ollama、pgvector 和按需 rag-cli，共享 ai 桥接网络 |
| LangChain | `RunnableLambda`、`RunnablePassthrough.assign`、`RunnableBranch`、`ChatPromptTemplate`、`ChatOpenAI`、`StrOutputParser` 组织完整 RAG 链 |
| Qwen3-Embedding-8B | SiliconFlow API；向量召回，短文档向量在当前 Python 进程中缓存 |
| Qwen3-Reranker-8B | SiliconFlow API；对混合召回候选重新打分 |
| DeepSeek API | 主 RAG 链的生成模型，经 `ChatOpenAI` 调用 `deepseek-chat`；终端和网页 `ops-rag` 共用 |
| Ollama + DeepSeek-R1 | Open WebUI 普通本地聊天，默认 `deepseek-r1:1.5b`；不参与 `ops-rag` 主链生成 |
| FastAPI | 暴露内部 OpenAI 兼容模型 `ops-rag`；网页与命令行共用 `rag.build_chain()` |
| Open WebUI / pgvector | 浏览器界面以及独立的原生知识库对照实验；原生索引使用 2048 维 halfvec HNSW |

**这不是全离线系统。** 主 RAG 的生成调用 DeepSeek API，嵌入和重排调用 SiliconFlow 的 Qwen3 API；问题、候选文档将发送至对应服务，因此只导入脱敏内容。Ollama 仅提供 Open WebUI 的本地聊天入口，主链不依赖本地模型的输出质量。

## LangChain 链的实现

`rag.py` 中的 `build_chain()` 是核心，不是对 LLM 的简单包装：

1. `RunnableLambda` 校验输入；`RunnablePassthrough.assign` 添加混合检索结果。
2. Qwen3 文档嵌入 + 关键词覆盖率，`0.60 × cosine + 0.40 × lexical` 召回 Top 3；Qwen3-Reranker 重新评分。
3. `RunnableBranch` 在重排分低于 0.45 时直接返回资料不足，跳过生成模型。
4. 有证据时，`ChatPromptTemplate | ChatOpenAI(DeepSeek API) | StrOutputParser` 生成连续原文摘录；最后 `RunnableLambda` 验证摘录确实存在，并附来源。
5. `run_rag()` 返回回答、来源、候选、重排结果和拒答原因，支持调试与评测。

引文存在不必然代表语义正确，因此仍需人工验收。当前知识文档较短，以整篇作为检索单元；终端不使用持久向量库，不能把 pgvector 原生网页索引误称为 LCEL 核心检索索引。

## 项目结构

```text
rag-lab/
├── compose.yaml           # Docker 容器和网络、数据卷
├── Dockerfile             # LangChain Python 服务镜像
├── requirements.lock      # 本次实测镜像的依赖锁
├── rag.py                 # LCEL RAG 核心与 CLI
├── rag_api.py             # OpenAI 兼容接口，网页复用核心链
├── 01-*.md ... 08-*.md    # 运维知识资料
├── setup_knowledge_base.py # 可选 Open WebUI 原生知识库初始化
├── check_services.py      # 服务与端到端问答巡检
├── evaluate.py            # 九题评测 CSV
├── test_rag.py            # 基础离线测试
├── test_chain.py          # 真实 LCEL + API 模拟联调
├── .env.example           # 配置模板，无真实凭据
├── TUTORIAL.md            # 部署和复现方法（已在本机执行）
├── ACCEPTANCE.md          # 本次实际验收记录
└── docs/archive/          # 旧 API 版文档、依赖锁和历史测试结果
```

## 快速使用（仅为复现说明）

在 Linux Docker 主机中复制 `.env.example` 为 `.env`，填入 DeepSeek API Key、SiliconFlow API Key、数据库密码、管理员密码、内部 `RAG_API_KEY`，并配置 `WEBUI_URL=http://<VM_IP>:3000`、`OPENWEBUI_URL=http://<VM_IP>:3000`、`OLLAMA_BASE_URL=http://<VM_IP>:11434`、`WEBUI_BIND_ADDRESS=0.0.0.0`、`OLLAMA_BIND_ADDRESS=0.0.0.0`；将 `<VM_IP>` 替换为实际虚拟机 IP，并在防火墙放行 `3000/tcp` 和 `11434/tcp`。

```bash
cp .env.example .env
chmod 600 .env
docker compose config -q
docker compose up -d --build
docker compose exec ollama ollama pull deepseek-r1:1.5b
docker compose exec ollama ollama list
docker compose run --rm --build rag-cli rag.py "test:2c14dbc 有多少层？"
docker compose run --rm rag-cli rag.py --graph
docker compose run --rm rag-cli test_rag.py
docker compose run --rm rag-cli test_chain.py
docker compose run --rm rag-cli evaluate.py
```

浏览器直接访问 `http://<VM_IP>:3000`，选择 **ops-rag**，即调用 LCEL 自定义链；该链使用 DeepSeek API 生成，终端和网页共用同一实现。不要为 ops-rag 再挂载 Open WebUI 原生知识库，避免重复检索。直接选择 `deepseek-r1:1.5b` 模型只用于 Ollama 本地聊天或原生知识库对照，不能算作自定义 LangChain RAG 的实测。

详见 [部署教程](TUTORIAL.md) 和 [验收清单](ACCEPTANCE.md)。

本次虚拟机验收结果：`test_rag.py` 的 14 项检查通过；`test_chain.py` 的 6 个 unittest 通过；`evaluate.py` 九题全部“符合”（7 题有来源、2 题拒答）；`check_services.py` 的 DeepSeek API、Ollama 本地聊天、网页知识库和 Qwen3 检查全部通过；强制重建后模型、知识库与问答链路保持可用。

## 开源参考与设计借鉴

- [LangChain 官方 Runnable 实现](https://github.com/langchain-ai/langchain/blob/master/libs/core/langchain_core/runnables/passthrough.py)：参考 Runnable 状态传递与 LCEL 组合接口。
- [RagBase](https://github.com/curiousily/ragbase)：参考 Ingestor、Retriever、重排、QA Chain 分工；保留本项目 Qwen3、DeepSeek API 和运维文档。
- [private-rag-ollama](https://github.com/arpit57/private-rag-ollama)：参考两阶段检索、证据引用与评估设计；本项目采用自身的余弦/关键词混合召回，不引入其向量库或具体代码。
- [DeepSeek-R1 Ollama 模型](https://ollama.com/library/deepseek-r1)；[DeepSeek API 文档](https://api-docs.deepseek.com/)；[Open WebUI 环境变量](https://docs.openwebui.com/reference/env-configuration/)。

以上仅借鉴公开架构和接口用法，未复制第三方仓库源码。05–07 文档来自用户提供的运维问答实验包；01–04 是原项目运维记录，08 是新增的排障指引（不是实测日志）。
