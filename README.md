# OpsRAG Assistant

> 本地运维故障问答系统（API 模型版）<br>
> A verifiable DevOps troubleshooting RAG assistant powered by Qwen3 Embedding/Reranker and DeepSeek.
>
> 状态：已在目标虚拟机完成部署并通过六题验收，完整记录见 [ACCEPTANCE.md](ACCEPTANCE.md)。

本项目在项目二原始设计的基础上，按实际要求调整为：

- **文档嵌入**：SiliconFlow 提供的 `Qwen/Qwen3-Embedding-8B`
- **重排**：SiliconFlow 提供的 `Qwen/Qwen3-Reranker-8B`
- **对话与摘录**：DeepSeek API（默认 `deepseek-chat`）
- **知识文档**：保留项目一的三篇脱敏 Markdown 文档，全部在本地读取
- **网页入口**：Open WebUI，通过 DeepSeek OpenAI 兼容接口进行普通对话
- **Docker**：Compose 只保留 Open WebUI 容器，不再下载本地 Ollama 和 BGE-M3 模型
- **Open WebUI 镜像**：`main-slim`（不含本地 ML 组件；本项目所有嵌入和重排都走 API）

## 1. 数据流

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

## 2. 文件

| 文件 | 作用 |
|---|---|
| `rag.py` | 嵌入召回、重排、DeepSeek 摘录、引文校验 |
| `evaluate.py` | 六题批量验收并写入 CSV |
| `test_rag.py` | 4 项关键词检索 + 2 项引文校验 + 4 项接口解析检查 |
| `check_services.py` | 检查 Open WebUI、DeepSeek、Qwen3 Embedding、Qwen3 Rerank |
| `compose.yaml` | Open WebUI 容器编排 |
| `01-acr.md`、`02-pull.md`、`03-jenkins.md` | 三篇脱敏知识文档 |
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

`.env` 中需要填写 DeepSeek 和 SiliconFlow 的 API Key，不要把 `.env` 上传到公开仓库。

## 4. 启动与巡检

```bash
cd ~/rag-lab
source .venv/bin/activate
docker compose config -q
docker compose pull
docker compose up -d
docker compose ps
python check_services.py
```

Open WebUI 端口按实际使用要求映射为 `0.0.0.0:3000:8080`，可以从宿主机通过虚拟机 IP 访问：`http://192.168.80.154:3000`。首次启动会根据 `.env` 中的 `WEBUI_ADMIN_EMAIL`、`WEBUI_ADMIN_PASSWORD`、`WEBUI_ADMIN_NAME` 自动创建管理员并关闭注册。`main-slim` 镜像不包含本地向量库，因此网页端只用于普通 DeepSeek 对话；知识检索由 `rag.py` 完成，若要在网页端使用知识库，需要另配 pgvector（超出当前方案范围）。

浏览器打开 `http://192.168.80.154:3000`，使用 `.env` 中配置的管理员账号登录，在模型列表中选择接口暴露的 DeepSeek 模型即可普通对话。核心 RAG 演示使用下面的终端命令，不依赖网页端。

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

## 6. 与原方案的差异

原始项目二方案使用 Ollama 本地模型 `qwen2.5:3b` 与 `bge-m3`。按本次实际要求，改为 SiliconFlow 的 Qwen3 Embedding/Reranker 和 DeepSeek 对话 API：

- 不需要在虚拟机下载本地大模型，节省了磁盘与 CPU 推理压力；
- 原始设计的 `check_ollama.py` / `test_ollama.py` 已不适用于本 API 架构，分别由 `check_services.py` 和 `test_rag.py` 取代；
- 原始设计的 `models` 卷不再需要，保留 `knowledge` 卷；
- 仍使用 LangChain 的 `langchain-openai` 集成，代码保留了关键词检索、原文摘录和引文校验，并增加 Qwen3 重排阶段。

实际测试与阈值选择见 `ACCEPTANCE.md`。

## 7. 注意事项

- 文档中的来源链接不参与向量、关键词或重排计算。
- 0.45 是本次六题测试集上的初始阈值，不代表对所有运维问题的通用最优值；对当前三篇文档的适用性需人工抽查。
- 原文匹配只能说明引文存在，不能保证语义一定切题；“同一镜像层数”和“镜像漏洞数量”必须先由模型识别没有依据，再由引文校验兜底。
- 不要将密码、API Key、kubeconfig 或其他未脱敏资料放入知识文档。
- 公网 API 会把问题和候选文档发送到 DeepSeek / SiliconFlow；生产使用前应评估数据合规要求。
- Open WebUI 首次启动时会把 `webui.url` 写入数据库（持久化配置）。如果之后把访问地址从 `127.0.0.1:3000` 改成虚拟机 IP，需要同时把数据库中的 `webui.url` 改为实际访问地址；否则浏览器登录时可能报 `Invalid request origin.`（命令行 API 不带浏览器 Origin，因此不一定复现）。
- 当前虚拟机 firewalld 未启用；如果以后启用防火墙，需要放行 `3000/tcp`。
- 不要直接停止正在运行的 firewalld 而不处理 Docker：CentOS 7 默认的 firewalld 退出时会清空 iptables 链，导致容器无法解析 DNS 和访问外网，Open WebUI 模型列表会变为空。本机已将 `/etc/firewalld/firewalld.conf` 的 `CleanupOnExit` 设为 `no`；如果模型列表再次为空，先查看 `docker compose logs --tail 50 open-webui` 是否有 `Temporary failure in name resolution`，必要时执行 `systemctl restart docker` 重建 Docker NAT 链。
- 如果 `docker compose up` 报 `iptables: No chain/target/match by that name`，说明 Docker 的 NAT 链缺失；执行 `systemctl restart docker` 重建后重试。本次直连端口时遇到过该问题，重启后恢复。
