# 基于 Docker、LangChain 与 Ollama 的运维故障问答系统

> 本地运维故障问答系统（API 模型版）<br>
> A verifiable DevOps troubleshooting RAG assistant powered by Qwen3 Embedding/Reranker and DeepSeek.
>
> 状态：已在目标虚拟机完成部署并通过六题验收；终端 RAG 与 Open WebUI 网页知识库均已实测，完整记录见 [ACCEPTANCE.md](ACCEPTANCE.md)。
>
> 保姆级复现教程：[TUTORIAL.md](TUTORIAL.md)

## 模型与用途

| 模型 | 用途 |
|---|---|
| `Qwen/Qwen3-Embedding-8B` | 文档与问题向量化；终端 RAG 使用默认 4096 维，网页知识库使用 2048 维以适配 pgvector HNSW |
| `Qwen/Qwen3-Reranker-8B` | 对召回候选重新评分、重排 |
| DeepSeek（终端 `deepseek-chat`，网页 `deepseek-flash`） | 终端问答摘录和 Open WebUI 网页对话 |

- **知识文档**：本项目自行准备的 4 篇运维文档，主题为 Docker 网络与 DNS、Open WebUI 访问、pgvector 索引和容器持久化；终端 RAG 与网页知识库共用
- **网页入口**：Open WebUI，支持普通 DeepSeek 对话与 Knowledge 知识库
- **网页知识库**：pgvector、Qwen3 Embedding、Qwen3 Reranker 与 DeepSeek 带引用回答
- **Docker**：Compose 启动 Open WebUI 与 pgvector 容器
- **Open WebUI 镜像**：`main-slim`（不含本地 ML 组件；本项目所有嵌入和重排都走 API）

## 真实结果截图

以下截图是 2026-12-19 在目标虚拟机上实际运行时的浏览器截图，不是设计稿：

![Open WebUI 知识库与原文预览](docs/screenshots/kb-file.png)

*运维排障知识库：4 篇 Markdown 文档和原文预览。*

![Open WebUI 知识库列表](docs/screenshots/kb-list.png)

*知识库列表：运维排障，4 个文件。*

![Open WebUI RAG 回答与引用](docs/screenshots/rag-chat-sources.png)

*网页 RAG 回答 Open WebUI 模型列表为空的排查方法，并展示 01-docker-network.md、02-openwebui-access.md、03-pgvector-embedding.md 三个引用来源。*

## 1. 数据流

### 1.1 终端 RAG（`rag.py`）

```text
用户问题
  -> Qwen3-Embedding-8B：对问题和四篇本地文档生成 4096 维向量
  -> 余弦相似度 + 关键词覆盖率：召回 Top 2 候选文档
  -> Qwen3-Reranker-8B：对候选文档重新打分，选最高分
  -> 重排最高分 < 阈值：直接回答“资料不足”
  -> DeepSeek：temperature=0，只逐字摘录原文中的一个连续片段
  -> 引文校验：去掉首尾空白后至少 8 个字符，且必须完整出现在候选文档中
     -> 通过：回答 + [文件名]
     -> 不通过：资料不足
```

检索使用混合分：

```text
hybrid = 0.60 * cosine_similarity + 0.40 * keyword_coverage
```

`hybrid` 仅用于选择重排前的 Top K 候选；最终是否回答由 `Qwen3-Reranker-8B` 的重排分数和 DeepSeek 摘录的引文校验共同决定。默认 `RETRIEVAL_TOP_K=2`、`RERANK_THRESHOLD=0.45`。

### 1.2 网页知识库（Open WebUI）

网页知识库参考 Dify 的“文档 → 分段 → 向量索引 → 召回 → 重排 → 引用回答”流程，使用同一批 `0*.md` 文档：

```text
Open WebUI Knowledge「运维排障」
  -> 上传 01-docker-network.md、02-openwebui-access.md、03-pgvector-embedding.md、04-persistence-rebuild.md 并分段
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
| `setup_knowledge_base.py` | 幂等地创建/更新网页知识库并上传文档；`--prune` 移除过期文件 |
| `01-docker-network.md`、`02-openwebui-access.md`、`03-pgvector-embedding.md`、`04-persistence-rebuild.md` | 四篇自准备运维文档 |
| `docs/screenshots/` | 本次实际运行的 Open WebUI 知识库与 RAG 截图 |
| `.env.example` | 环境变量模板，不含真实密钥 |
| `requirements.txt` / `requirements.lock` | 直接依赖与锁定依赖 |
| `results-20261219-145349.csv` | 六题验收原始记录（含人工判定） |
| `ACCEPTANCE.md` | 部署、资源、重建与限制说明 |
| `TUTORIAL.md` | 从零部署、网页知识库、验收与排障的保姆级教程 |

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

`.env` 中需要填写 DeepSeek 和 SiliconFlow 的 API Key、`WEBUI_ADMIN_EMAIL`、`WEBUI_ADMIN_PASSWORD`、`WEBUI_URL` 和 pgvector 的 `PGVECTOR_PASSWORD`；不要把 `.env` 上传到公开仓库。`WEBUI_URL` 必须与浏览器访问地址的协议、主机和端口一致；`PGVECTOR_PASSWORD` 只会作为 pgvector 容器与 Open WebUI 内部连接密码，pgvector 的 5432 端口未映射到宿主机。

## 4. 启动与巡检

```bash
cd ~/rag-lab
source .venv/bin/activate
docker compose config -q
docker compose pull
docker compose up -d
docker compose ps
python setup_knowledge_base.py --prune
python check_services.py
```

Open WebUI 端口按实际使用要求映射为 `0.0.0.0:3000:8080`，浏览器访问地址为 `http://<VM_IP>:3000`（与 `.env` 中的 `WEBUI_URL` 保持一致）。首次启动会根据 `.env` 中的 `WEBUI_ADMIN_EMAIL`、`WEBUI_ADMIN_PASSWORD`、`WEBUI_ADMIN_NAME` 自动创建管理员并关闭注册。

`main-slim` 镜像自身不带本地向量库，因此本方案新增了独立的 `pgvector` 服务。`docker compose up -d` 会等待 pgvector healthy 后再启动 Open WebUI；`compose.yaml` 通过 `PGVECTOR_DB_URL`、`EMBEDDING_*`、`RERANKING_*` 和 `RAG_TEMPLATE` 配置网页知识库。`setup_knowledge_base.py --prune` 会幂等地创建或更新「运维排障」知识库、上传四篇文档并清理过期文件（使用 `.env` 中的管理员账号，可重复执行）。如果数据库里已经保存了旧的 `rag.*` 配置，修改 Compose 环境变量不会覆盖数据库中的持久配置，需要在 Open WebUI 管理设置或数据库配置中同步调整；本次部署已完成配置。

浏览器打开 `http://<VM_IP>:3000`，使用 `.env` 中配置的管理员账号登录。普通对话可直接在模型列表中选择 DeepSeek；使用知识库时，进入「工作空间 → 知识库」可以看到「运维排障（4 个文件）」，新建对话后在输入框的 `+` 菜单中选择该知识库，再提问即可得到带引用来源的回答。终端 RAG 演示仍使用下面的命令，不依赖网页端。

如果需要把端口恢复为仅本机可访问，把 `compose.yaml` 的端口映射改回 `127.0.0.1:3000:8080` 后执行 `docker compose up -d` 即可。

## 5. 演示与验收

```bash
# 离线测试
python test_rag.py

# 单题演示
python rag.py "Open WebUI 模型列表为空，日志提示域名解析失败，应该怎样处理？"
python rag.py "生产集群有多少个节点？"

# 六题批量评测，生成 results-YYYYMMDD-HHMMSS.csv
python evaluate.py
```

验收范围为六题：前四题要求命中正确文件并给出可核对原文，后两题要求明确拒答。第五题的重排分为 0.0000，直接由重排阈值拒答；第六题的重排分为 0.9414，但文档没有提供磁盘占用信息，最终由 DeepSeek 拒答。

网页知识库另做以下验证：

```text
# 在 Open WebUI 中附加「运维排障」知识库后提问
Open WebUI 模型列表为空，日志提示域名解析失败，应该怎样处理？ -> 带引用回答，3 个引用来源
生产集群有多少个节点？                                       -> 资料不足
在 pgvector 中，Qwen3-Embedding-8B 的 2048 维 halfvec HNSW 索引占用多少磁盘空间？ -> 资料不足
```

`check_services.py` 也会登录 Open WebUI 并调用检索接口，检查「运维排障」知识库确实能通过 pgvector 命中 `01-docker-network.md`。

## 运行环境与最低要求

**项目实测环境**

| 项目 | 实测值 |
|---|---|
| 虚拟机/操作系统 | Linux x86_64 虚拟机，CentOS Linux 7.9.2009 |
| CPU / 内存 | 2 vCPU / 7.6 GiB（另配 2 GiB swap） |
| 磁盘 | 根分区 47 GB，验收时可用约 35 GB |
| GPU | 无 |
| Docker | Docker Engine 26.1.4 / Docker Compose v2.27.1 |
| Python | 3.12.16 |
| 浏览器 | Chrome / Edge |

**最低运行要求**

| 项目 | 最低要求 |
|---|---|
| 虚拟机 | Linux x86_64；推荐 Ubuntu 22.04/24.04，CentOS 7.9 已验证 |
| CPU | 2 vCPU |
| 内存 | 4 GB RAM（建议 8 GB） |
| 磁盘 | 20 GB 可用空间（建议 40 GB） |
| GPU | 不需要 |
| Docker | Docker Engine 24+、Docker Compose v2 |
| Python | 3.12 |
| 网络 | 能访问 `api.deepseek.com` 和 `api.siliconflow.cn`；对外提供 3000/tcp（或使用 SSH 隧道） |
| API | DeepSeek 与 SiliconFlow 的 API Key |
| 其他 | 不需要 Ollama、本地大模型、Dify 或 Kubernetes |

实测时这台 7.6 GiB 内存的虚拟机还同时运行了 Dify；本项目自身 Open WebUI 常驻约 237 MiB、pgvector 约 25 MiB，因此单独复现时 4 GB 内存的 Linux 虚拟机即可满足要求。无需 GPU，模型推理全部通过 API 完成。
