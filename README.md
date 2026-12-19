# 基于 Docker、LangChain 与 Ollama 的运维故障问答系统

采用 Qwen3-Embedding-8B 嵌入、Qwen3-Reranker-8B 重排和 DeepSeek API 对话，并保留 Ollama 本地 `deepseek-r1:1.5b` 聊天入口的运维故障问答系统。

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
├── docs/results/          # 本次真实运行日志、服务巡检与九题评估 CSV
├── docs/screenshots/      # 2026-12-19 当前版本运行截图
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

## 实测结果

2026-12-19 在 CentOS 7.9、2 vCPU / 7.6 GiB、Docker 26.1.4 / Docker Compose v2.27.1 的虚拟机上实际执行。原始日志和 CSV 见 [docs/results/](docs/results/)，以下内容取自这些文件。

**服务巡检**（[完整输出](docs/results/check-services-20261219.txt)）：

```text
Open WebUI 健康检查通过
Open WebUI 网页知识库检索通过：01-docker-network.md
DeepSeek API 对话通过：deepseek-flash -> OK
Ollama DeepSeek-R1 本地生成通过：deepseek-r1:1.5b
Open WebUI 已发现 LangChain ops-rag 模型
Open WebUI → rag-api → LCEL → DeepSeek API 实际问答通过
Qwen3 Embedding 通过：维度 4096
Qwen3 Rerank 通过：最高分 0.9997614026069641
```

**自动化测试**：`test_rag.py` 通过 `8 lexical + 2 citation + 4 interface checks`；`test_chain.py` 运行 6 个 unittest，全部 OK。原始输出：[test_rag](docs/results/test-rag-20261219.txt)、[test_chain](docs/results/test-chain-20261219.txt)。

**九题评估**：`docker compose run --rm rag-cli evaluate.py` 生成 [evaluate-20261219.csv](docs/results/evaluate-20261219.csv)，9 题全部“符合”：

| # | 问题 | 实际结果 |
|---|---|---|
| 1 | Open WebUI 模型列表为空，日志提示域名解析失败 | 命中 `01-docker-network.md` |
| 2 | 浏览器登录报 Invalid request origin | 命中 `02-openwebui-access.md` |
| 3 | 上传文档报 halfvec HNSW 超过 4000 维 | 命中 `03-pgvector-embedding.md` |
| 4 | 如何确认知识库在强制重建后仍然保留 | 命中 `04-persistence-rebuild.md` |
| 5 | test:2c14dbc 有多少层？ | 命中 `05-acr.md`，回答含 13 层 |
| 6 | Pod 拉取私有镜像未授权 | 命中 `06-pull.md` |
| 7 | Jenkins 构建 #53 成功能证明应用已更新吗？ | 命中 `07-jenkins.md` |
| 8 | 生产集群有多少个节点？ | 资料不足（低相关拒答） |
| 9 | pgvector 2048 维 halfvec HNSW 占用多少磁盘空间？ | 资料不足（引文校验拒答） |

实际回答示例：

```text
Q1: 处理方式是：把 `/etc/firewalld/firewalld.conf` 的 `CleanupOnExit` 设为 `no`，再执行 `systemctl restart docker` 重建 Docker NAT 链，最后刷新 Open WebUI 的模型列表。 [01-docker-network.md]
Q5: 改用 Docker V2 manifest 重新推送后，测试镜像 test:2c14dbc 显示 543.716 MB，共 13 层。 [05-acr.md]
Q8: 资料不足
Q9: 资料不足
```

### 实际运行截图

以下截图来自 2026-12-19 在虚拟机上实际登录 Open WebUI 的操作，当前默认模型为 `ops-rag`：

![ops-rag 回答 test:2c14dbc 层数并附 05-acr.md](docs/screenshots/2026-12-19-opsrag-answer.png)

*图 1：`ops-rag` 返回「共 13 层」并附 `[05-acr.md]`。*

![ops-rag 对无依据问题返回资料不足](docs/screenshots/2026-12-19-opsrag-refusal.png)

*图 2：知识库没有依据时返回「资料不足」。*

![Open WebUI 模型列表包含 ops-rag 和 deepseek-r1:1.5b](docs/screenshots/2026-12-19-opsrag-models.png)

*图 3：模型列表同时显示 `ops-rag` 和 Ollama 本地模型 `deepseek-r1:1.5b`；活动栏显示两条 `ops-rag` 实际回复记录。*

**运行状态**：4 个常驻容器均 `healthy`，Ollama 中存在 `deepseek-r1:1.5b`（1.1 GB），见 [runtime-20261219.txt](docs/results/runtime-20261219.txt)。

**持久化**：执行 `docker compose up -d --force-recreate` 后，`models`、`knowledge`、`pgvector` 三个命名卷保留，知识库仍为 8 个文件，`check_services.py` 再次通过；详细记录见 [ACCEPTANCE.md](ACCEPTANCE.md)。

## 开源参考与设计借鉴

- [LangChain 官方 Runnable 实现](https://github.com/langchain-ai/langchain/blob/master/libs/core/langchain_core/runnables/passthrough.py)：参考 Runnable 状态传递与 LCEL 组合接口。
- [RagBase](https://github.com/curiousily/ragbase)：参考 Ingestor、Retriever、重排、QA Chain 分工；保留本项目 Qwen3、DeepSeek API 和运维文档。
- [private-rag-ollama](https://github.com/arpit57/private-rag-ollama)：参考两阶段检索、证据引用与评估设计；本项目采用自身的余弦/关键词混合召回，不引入其向量库或具体代码。
- [DeepSeek-R1 Ollama 模型](https://ollama.com/library/deepseek-r1)；[DeepSeek API 文档](https://api-docs.deepseek.com/)；[Open WebUI 环境变量](https://docs.openwebui.com/reference/env-configuration/)。

以上仅借鉴公开架构和接口用法，未复制第三方仓库源码。05–07 文档来自用户提供的运维问答实验包；01–04 是原项目运维记录，08 是新增的排障指引（不是实测日志）。
