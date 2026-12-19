# OpsRAG Assistant

> 本地运维故障问答系统（API 模型版）<br>
> A verifiable DevOps troubleshooting RAG assistant powered by Qwen3 Embedding/Reranker and DeepSeek.
>
> 状态：已在目标虚拟机完成部署并通过六题验收；终端 RAG 与 Open WebUI 网页知识库均已实测，完整记录见 [ACCEPTANCE.md](ACCEPTANCE.md)。

本项目在项目二原始设计的基础上，按实际要求调整为：

- **文档嵌入**：SiliconFlow 提供的 `Qwen/Qwen3-Embedding-8B`
- **重排**：SiliconFlow 提供的 `Qwen/Qwen3-Reranker-8B`
- **对话与摘录**：DeepSeek API（默认 `deepseek-chat`）
- **知识文档**：保留项目一的三篇脱敏 Markdown 文档，终端 RAG 与网页知识库共用
- **网页入口**：Open WebUI，支持普通 DeepSeek 对话与 Knowledge 知识库
- **网页知识库**：pgvector + `Qwen/Qwen3-Embedding-8B`（MRL 2048 维）+ `Qwen/Qwen3-Reranker-8B`，DeepSeek 带引用回答
- **Docker**：Compose 启动 Open WebUI 与 pgvector 容器，不再下载本地 Ollama 和 BGE-M3 模型
- **Open WebUI 镜像**：`main-slim`（不含本地 ML 组件；本项目所有嵌入和重排都走 API）

## 真实结果截图

以下截图是 2026-12-19 在目标虚拟机上实际运行时的浏览器截图，不是设计稿：

![Open WebUI 知识库与原文预览](docs/screenshots/kb-file.png)

*运维排障知识库：3 篇 Markdown 文档和原文预览。*

![Open WebUI 知识库列表](docs/screenshots/kb-list.png)

*知识库列表：运维排障，3 个文件。*

![Open WebUI RAG 回答与引用](docs/screenshots/rag-chat-sources.png)

*网页 RAG 回答 `test:2c14dbc 共 13 层`，并展示 01-acr.md、02-pull.md、03-jenkins.md 三个引用来源。*

## 1. 数据流

### 1.1 终端 RAG（`rag.py`）

```text
用户问题
  -> Qwen3-Embedding-8B：对问题和三篇本地文档生成 4096 维向量
  -> 余弦相似度 + 关键词覆盖率：召回 Top 2 候选文档
  -> Qwen3-Reranker-8B：对候选文档重新打分，选最高分
  -> 重排最高分 < 阈值：直接回答“资料不足”
  -> DeepSeek：temperature=0，只逐字摘录原文中的连续句子
  -> 引文校验：去掉首尾空白后至少 8 个字符，且必须完整出现在候选文档中
     -> 通过：回答 + [文件名]
     -> 不通过：资料不足
```

检索公式沿用原方案的混合分：

```text
hybrid = 0.60 * cosine_similarity + 0.40 * keyword_coverage
```

`hybrid` 仅用于选择重排前的 Top K 候选；最终是否回答由 `Qwen3-Reranker-8B` 的重排分数和 DeepSeek 摘录的引文校验共同决定。默认 `RETRIEVAL_TOP_K=2`、`RERANK_THRESHOLD=0.45`。

### 1.2 网页知识库（Open WebUI）

网页知识库参考 Dify 的“文档 → 分段 → 向量索引 → 召回 → 重排 → 引用回答”流程，使用同一批 `0*.md` 文档：

```text
Open WebUI Knowledge「运维排障」
  -> 上传 01-acr.md、02-pull.md、03-jenkins.md 并分段
  -> Qwen3-Embedding-8B：通过 dimensions=2048 生成 2048 维向量
  -> pgvector halfvec(2048) + HNSW 索引
  -> 混合检索 + Qwen3-Reranker-8B 外部重排
  -> DeepSeek：只依据检索资料回答
     -> 输出 [1#1] 这类引用标记，Open WebUI 渲染引用来源
     -> 资料不足时只输出“资料不足”
```

Qwen3-Embedding-8B 默认输出 4096 维，但 pgvector 的 HNSW 索引对 `halfvec` 有 4000 维上限。Qwen3 支持 MRL 降维，因此网页知识库在嵌入请求中附加 `dimensions=2048`；终端 RAG 仍使用默认 4096 维。Open WebUI 没有直接暴露 `dimensions` 字段，本项目利用其 `EMBEDDING_PREFIX_FIELD_NAME` 扩展在 OpenAI 兼容请求中附加该字段，具体配置见 `compose.yaml`。网页知识库的 RAG 模板由 `RAG_TEMPLATE` 环境变量提供，和终端 RAG 一样执行“资料不足”的拒答规则。

## 2. 文件

| 文件 | 作用 |
|---|---|
| `rag.py` | 嵌入召回、重排、DeepSeek 摘录、引文校验 |
| `evaluate.py` | 六题批量验收并写入 CSV |
| `test_rag.py` | 4 项关键词检索 + 2 项引文校验 + 4 项接口解析检查 |
| `check_services.py` | 检查 Open WebUI、网页知识库检索、DeepSeek、Qwen3 Embedding、Qwen3 Rerank |
| `compose.yaml` | Open WebUI + pgvector 容器编排与 RAG 配置 |
| `setup_knowledge_base.py` | 幂等地创建网页知识库并上传三篇文档 |
| `01-acr.md`、`02-pull.md`、`03-jenkins.md` | 三篇脱敏知识文档 |
| `docs/screenshots/` | 本次实际运行的 Open WebUI 知识库与 RAG 截图 |
| `.env.example` | 环境变量模板，不含真实密钥 |
| `requirements.txt` / `requirements.lock` | 直接依赖与锁定依赖 |
| `results-20261219-102229.csv` | 六题验收原始记录（含人工判定） |
| `ACCEPTANCE.md` | 部署、资源、重建与限制说明 |

## 3. 环境准备

实际虚拟机为 CentOS Linux 7.9（2 vCPU / 8 GB 内存），已通过新增 30 GB 磁盘把根分区从 17 GB 扩到 47 GB。Docker 版本 26.1.4，Docker Compose v2.27.1。

宿主系统自带 Python 3.6，版本过旧。使用 `uv` 安装独立 Python 3.12，并在项目目录创建虚拟环境：

```bash
cd ~/rag-lab
export PATH="$HOME/.local/bin:$PATH"
python3.12 --version

# 本次部署使用 uv 创建 Python 3.12 虚拟环境
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
source .venv/bin/activate

# 如果改用 python3.12 -m venv，创建后可直接使用：
# python3.12 -m venv .venv && source .venv/bin/activate
# python -m pip install -r requirements.txt

cp .env.example .env
chmod 600 .env
```

运行时使用 `.venv/bin/python`，例如 `.venv/bin/python rag.py "..."`；本 README 后面的 `python` 命令均假定已经执行过 `source .venv/bin/activate`。

`.env` 中需要填写 DeepSeek 和 SiliconFlow 的 API Key，以及 `WEBUI_ADMIN_EMAIL`、`WEBUI_ADMIN_PASSWORD` 和 pgvector 的 `PGVECTOR_PASSWORD`；不要把 `.env` 上传到公开仓库。`PGVECTOR_PASSWORD` 只会作为 pgvector 容器与 Open WebUI 内部连接密码，pgvector 的 5432 端口未映射到宿主机。

## 4. 启动与巡检

```bash
cd ~/rag-lab
source .venv/bin/activate
docker compose config -q
docker compose pull
docker compose up -d
docker compose ps
python setup_knowledge_base.py
python check_services.py
```

Open WebUI 端口按实际使用要求映射为 `0.0.0.0:3000:8080`，可以从宿主机通过虚拟机 IP 访问：`http://192.168.80.154:3000`。首次启动会根据 `.env` 中的 `WEBUI_ADMIN_EMAIL`、`WEBUI_ADMIN_PASSWORD`、`WEBUI_ADMIN_NAME` 自动创建管理员并关闭注册。

`main-slim` 镜像自身不带本地向量库，因此本方案新增了独立的 `pgvector` 服务。`docker compose up -d` 会等待 pgvector healthy 后再启动 Open WebUI；`compose.yaml` 通过 `PGVECTOR_DB_URL`、`EMBEDDING_*`、`RERANKING_*` 和 `RAG_TEMPLATE` 配置网页知识库。`setup_knowledge_base.py` 会幂等地创建「运维排障」知识库并上传三篇文档（使用 `.env` 中的管理员账号，可重复执行）。如果数据库里已经保存了旧的 `rag.*` 配置，修改 Compose 环境变量不会覆盖数据库中的持久配置，需要在 Open WebUI 管理设置或数据库配置中同步调整；本次部署已完成配置。

浏览器打开 `http://192.168.80.154:3000`，使用 `.env` 中配置的管理员账号登录。普通对话可直接在模型列表中选择 DeepSeek；使用知识库时，进入「工作空间 → 知识库」可以看到「运维排障（3 个文件）」，新建对话后在输入框的 `+` 菜单中选择该知识库，再提问即可得到带引用来源的回答。原始终端 RAG 演示仍使用下面的命令，不依赖网页端。

如果需要把端口恢复为仅本机可访问，把 `compose.yaml` 的端口映射改回 `127.0.0.1:3000:8080` 后执行 `docker compose up -d` 即可。

## 5. 演示与验收

```bash
# 离线测试
python test_rag.py

# 单题演示
python rag.py "test:2c14dbc 有多少层？"
python rag.py "生产集群有多少个节点？"

# 六题批量评测，生成 results-YYYYMMDD-HHMMSS.csv
python evaluate.py
```

验收范围为六题：前四题要求命中正确文件并给出可核对原文，后两题要求明确拒答，其中第五题由重排分数直接触发拒答，第六题由 DeepSeek 判断原文没有漏洞数量后拒答。

网页知识库另做以下验证：

```text
# 在 Open WebUI 中附加「运维排障」知识库后提问
test:2c14dbc 有多少层？                 -> 13 层，带引用 [1#1]
生产集群有多少个节点？                  -> 资料不足
test:2c14dbc 的镜像漏洞数量是多少？     -> 资料不足
```

`check_services.py` 也会登录 Open WebUI 并调用检索接口，检查「运维排障」知识库确实能通过 pgvector 命中 `01-acr.md`。

## 6. 与原方案的差异

原始项目二方案使用 Ollama 本地模型 `qwen2.5:3b` 与 `bge-m3`。按本次实际要求，改为 SiliconFlow 的 Qwen3 Embedding/Reranker 和 DeepSeek 对话 API：

- 不需要在虚拟机下载本地大模型，节省了磁盘与 CPU 推理压力；
- 原始设计的 `check_ollama.py` / `test_ollama.py` 已不适用于本 API 架构，分别由 `check_services.py` 和 `test_rag.py` 取代；
- 原始设计的 `models` 卷不再需要，保留 `knowledge` 卷，并新增 `pgvector` 卷；
- 原方案的网页端只承担普通对话；本次参考 Dify 的知识库流程，为 Open WebUI 增加了 Knowledge、pgvector 向量索引、外部 Qwen3 嵌入/重排和带引用的网页 RAG；
- 仍使用 LangChain 的 `langchain-openai` 集成，终端 RAG 保留了关键词检索、原文摘录和引文校验，并增加 Qwen3 重排阶段。

实际测试与阈值选择见 `ACCEPTANCE.md`。

## 7. 注意事项

- 文档中的来源链接不参与向量、关键词或重排计算。
- 0.45 是本次六题测试集上的初始阈值，不代表对所有运维问题的通用最优值；对当前三篇文档的适用性需人工抽查。
- 原文匹配只能说明引文存在，不能保证语义一定切题；“同一镜像层数”和“镜像漏洞数量”必须先由模型识别没有依据，再由引文校验兜底。
- 不要将密码、API Key、kubeconfig 或其他未脱敏资料放入知识文档。
- 公网 API 会把问题和候选文档发送到 DeepSeek / SiliconFlow；生产使用前应评估数据合规要求。
- 网页知识库的 `dimensions=2048` 是为了适配 pgvector 的 `halfvec` HNSW 索引上限；终端 RAG 仍用默认 4096 维。两者使用同一嵌入模型，但向量维度和检索实现不同，不应把两边的分数直接横向比较。
- Open WebUI 首次启动时会把 `webui.url` 写入数据库（持久化配置）。如果之后把访问地址从 `127.0.0.1:3000` 改成虚拟机 IP，需要同时把数据库中的 `webui.url` 改为实际访问地址；否则浏览器登录时可能报 `Invalid request origin.`（命令行 API 不带浏览器 Origin，因此不一定复现）。
- 当前虚拟机 firewalld 未启用；如果以后启用防火墙，需要放行 `3000/tcp`。
- 不要直接停止正在运行的 firewalld 而不处理 Docker：CentOS 7 默认的 firewalld 退出时会清空 iptables 链，导致容器无法解析 DNS 和访问外网，Open WebUI 模型列表会变为空。本机已将 `/etc/firewalld/firewalld.conf` 的 `CleanupOnExit` 设为 `no`；如果模型列表再次为空，先查看 `docker compose logs --tail 50 open-webui` 是否有 `Temporary failure in name resolution`，必要时执行 `systemctl restart docker` 重建 Docker NAT 链。
- 如果 `docker compose up` 报 `iptables: No chain/target/match by that name`，说明 Docker 的 NAT 链缺失；执行 `systemctl restart docker` 重建后重试。本次直连端口时遇到过该问题，重启后恢复。
