# 基于 Docker、LangChain 与 Ollama 的运维故障问答系统 —— 保姆级复现教程

> 适用仓库：<https://github.com/aggresgesn-wq/ops-rag-assistant><br>
> 实测环境：CentOS Linux 7.9、2 vCPU、7.6 GiB 内存、Docker 26.1.4、Compose v2.27.1、Python 3.12<br>
> 推荐复现环境：Ubuntu Desktop 22.04/24.04 或带有桌面环境的 Linux 虚拟机<br>
> 预计操作时间：45～90 分钟，首次拉取镜像和 Ollama 模型会更久

这份教程**不使用 `git clone`**。所有运行所需的 Docker 配置、环境变量、Python 源码和四篇知识文档都会在本教程中逐步给出，最终在 Linux 虚拟机内得到：终端 RAG、Open WebUI 网页端、网页知识库、Ollama 本地聊天、六题验收脚本和巡检脚本。

> **操作位置：全部在 Linux 虚拟机内部完成**<br>
> 本教程的 Docker 和 Python 命令都在 Linux 虚拟机终端执行；Python 脚本在虚拟机的 `.venv` 中运行，浏览器也在虚拟机内部打开 `http://<VM_IP>:3000`。

> **Ollama 在项目中的位置**<br>
> `compose.yaml` 包含独立的 `ollama` 容器，Open WebUI 通过 `http://ollama:11434` 连接它；拉取 `qwen2.5:3b` 后，网页端普通对话可在 DeepSeek 和本地 Ollama 之间切换。Qwen3 Embedding/Reranker 仍由 SiliconFlow API 提供，终端 RAG 和网页知识库的 RAG 问答仍使用 DeepSeek。本地 Ollama 是普通聊天模型，不参与终端 RAG 的嵌入、重排和知识库检索。

## 0. 你会得到什么

| 组件 | 实际实现 | 作用 |
|---|---|---|
| 终端 RAG | `rag.py` + LangChain + Qwen3 Embedding + Qwen3 Reranker + DeepSeek | 读取 `0*.md`，混合召回、重排、摘录原文、校验引文 |
| 网页入口 | Open WebUI | 普通 DeepSeek 对话、本地 Ollama 对话和 Knowledge 知识库 |
| 网页向量库 | pgvector + `halfvec(2048)` + HNSW | 存储网页知识库的 4 篇文档分段 |
| 网页知识库 | Open WebUI Knowledge「运维排障」 | 上传文档、检索、重排、带引用回答 |
| 本地聊天 | Ollama + `qwen2.5:3b` | 在 Open WebUI 模型列表中选择本地模型，不调用 DeepSeek API |
| 验收脚本 | `test_rag.py`、`evaluate.py`、`check_services.py` | 离线测试、六题验收、服务巡检 |
| 持久化 | Docker 命名卷 | 保存管理员、对话、知识库、pgvector 数据和 Ollama 模型 |

模型分工：

| 模型 | 用途 |
|---|---|
| `Qwen/Qwen3-Embedding-8B` | 文档与问题向量化；终端 RAG 用 4096 维，网页知识库用 2048 维 |
| `Qwen/Qwen3-Reranker-8B` | 对召回候选重排 |
| DeepSeek（终端 `deepseek-chat`，网页 `deepseek-flash`） | 终端原文摘录与网页 RAG 对话 |
| Ollama `qwen2.5:3b` | Open WebUI 普通本地聊天；CPU 可运行，首次加载较慢，不参与嵌入和重排 |

本项目使用 Dify 的知识库流程作为参考，但**不需要安装或启动 Dify**。

## 1. 准备资源

### 1.1 虚拟机

最低建议：

- Linux x86_64 虚拟机，2 vCPU、8 GB 内存、30 GB 磁盘可用空间；本地 Ollama 3B 模型建议 12 GB 内存、60 GB 磁盘。
- 本次 API 部分实测为 2 vCPU、7.6 GiB 内存、约 40 GB 数据盘容量；加入本地 `qwen2.5:3b` 后内存会更紧张，建议不要在同时运行 Dify。
- 可以访问 `api.deepseek.com`、`api.siliconflow.cn` 和拉取 Ollama 模型所需的网络。
- 虚拟机内有桌面环境和浏览器，在虚拟机内访问 `http://<VM_IP>:3000`。
- 不需要 GPU；本地 Ollama 使用 CPU 推理，速度取决于 vCPU 数量，首次加载模型较慢。

完整的最低配置与实测环境对照表见文末。

下面以 **Ubuntu Desktop 24.04 LTS** 为例。如果使用现有的 CentOS 7.9 测试虚拟机，Docker 和 Python 通常已经安装，可以跳过安装步骤，直接执行第 2 步；CentOS 7 已停止维护，不建议作为新环境。

如果虚拟机只有命令行、没有桌面环境和浏览器，终端 RAG、知识库脚本和 API 巡检仍可全部运行，但网页界面无法在虚拟机内部打开。要在纯命令行系统里完整完成网页部分，需要先安装桌面环境和浏览器。

### 1.2 安装基础软件

在 Ubuntu 上先安装 curl、OpenSSL、Python 3 和 venv：

```bash
sudo apt update
sudo apt install -y curl openssl nano python3 python3-venv python3-pip
```

安装 Docker Engine 和 Docker Compose 插件：

```bash
curl -fsSL https://get.docker.com -o /tmp/get-docker.sh
sudo sh /tmp/get-docker.sh
sudo systemctl enable --now docker
```

把当前用户加入 `docker` 组，然后**注销当前虚拟机会话并重新登录**（或重启虚拟机）：

```bash
sudo usermod -aG docker "$USER"
```

重新登录后验证：

```bash
docker version
docker compose version
```

预期 `docker compose version` 显示 v2.x。如果提示 `permission denied`，说明当前终端还没有拿到新的用户组权限，重新登录即可；临时也可以在 `docker` 命令前加 `sudo`。

### 1.3 准备模型账号与本地模型

本项目有两个云端 API 和一个本地 Ollama 模型：

1. **DeepSeek**：用于终端 RAG 和网页知识库 RAG 的问答生成，终端模型为 `deepseek-chat`（真实接口可能返回 `deepseek-flash`）。
2. **SiliconFlow**：用于 Qwen3 Embedding 和 Qwen3 Reranker，模型为 `Qwen/Qwen3-Embedding-8B` 和 `Qwen/Qwen3-Reranker-8B`。
3. **Ollama**：本地运行 `qwen2.5:3b`，供 Open WebUI 普通聊天选择；不需要 API Key，但需要下载约 1.9 GB 模型并在虚拟机内使用 CPU 推理。

创建 DeepSeek 和 SiliconFlow Key 后不要把它们贴到聊天、README 或 Git 中。教程后面会统一写入 `.env`。

> 公网 API 会把问题、候选文档和相关上下文发送给对应服务商。不要拿未脱敏的生产资料做实验；生产使用前先确认合规要求。使用本地 Ollama 聊天时，问题不会离开虚拟机，但检索和 RAG 仍使用上述 API。

## 2. 创建项目目录与文件

本教程不使用 `git clone`，也不要求下载仓库压缩包。所有运行文件都由本教程提供，请从一个空目录开始。目录名会影响 Docker Compose 的项目名和卷名，请使用 `rag-lab`：

```bash
mkdir -p ~/rag-lab
cd ~/rag-lab
pwd
```

最终需要创建的文件如下：

```text
rag-lab/
├── compose.yaml
├── .env
├── requirements.txt
├── rag.py
├── evaluate.py
├── test_rag.py
├── check_services.py
├── setup_knowledge_base.py
├── 01-docker-network.md
├── 02-openwebui-access.md
├── 03-pgvector-embedding.md
└── 04-persistence-rebuild.md
```

各文件内容的位置：

| 文件 | 完整内容位置 |
|---|---|
| `.env` | 第 3.2 节 |
| `compose.yaml` | 第 4.2 节 |
| `requirements.txt` | 第 5.2 节 |
| `rag.py`、`evaluate.py`、`test_rag.py`、`check_services.py`、`setup_knowledge_base.py` | 附录 A |
| 四篇 `0*.md` 知识文档 | 附录 A |

请按正文顺序创建文件；附录 A 集中给出 Python 源码和四篇知识文档，避免依赖任何仓库文件。

四篇知识文档都是本项目自己准备的运维记录，主题分别是 Docker 网络与 DNS、Open WebUI 访问地址、pgvector 嵌入维度、容器强制重建与持久化。

## 3. 配置环境变量

### 3.1 生成 pgvector 密码

生成一个随机十六进制密码，后面填进 `.env` 的 `PGVECTOR_PASSWORD`：

```bash
openssl rand -hex 24
```

使用十六进制可以避免密码中的特殊字符破坏数据库连接 URL。

### 3.2 创建 `.env`

```bash
nano .env
chmod 600 .env
```

把下面完整内容写入 `.env`，再把示例值替换成你的真实值。保存后确认权限为 `600`。

需要修改的变量如下。示例值要替换成你环境里的真实值：

```dotenv
# DeepSeek
DEEPSEEK_API_KEY=sk-你的DeepSeek密钥
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-chat
DEEPSEEK_MAX_TOKENS=512

# SiliconFlow
SILICONFLOW_API_KEY=sk-你的SiliconFlow密钥
SILICONFLOW_BASE_URL=https://api.siliconflow.cn/v1
EMBEDDING_MODEL=Qwen/Qwen3-Embedding-8B
RERANK_MODEL=Qwen/Qwen3-Reranker-8B

# 终端检索参数
RETRIEVAL_TOP_K=2
RERANK_THRESHOLD=0.45

# pgvector 密码：填上面 openssl rand -hex 24 的输出
PGVECTOR_PASSWORD=你的随机十六进制密码

# 在虚拟机内部访问 Open WebUI 的地址
WEBUI_URL=http://<VM_IP>:3000

# Open WebUI 本地 Ollama 聊天模型
OLLAMA_MODEL=qwen2.5:3b

# 首次启动创建的 Open WebUI 管理员
WEBUI_ADMIN_EMAIL=admin@example.com
WEBUI_ADMIN_PASSWORD=换成一个强密码
WEBUI_ADMIN_NAME=Admin
```

几个容易踩坑的点：

- `WEBUI_URL` 必须和虚拟机内浏览器地址栏的**协议、主机、端口**完全一致。本教程统一使用 `http://<VM_IP>:3000`。
- `WEBUI_ADMIN_EMAIL` 建议使用合法邮箱格式，`WEBUI_ADMIN_PASSWORD` 使用强密码。
- `OLLAMA_MODEL` 必须和第 4.5 节拉取的 Ollama 模型名一致，本教程统一为 `qwen2.5:3b`。
- 管理员账号和 Open WebUI 的 `webui.url` 只在首次启动时创建或初始化；以后只改 `.env` 不会覆盖数据库中已经存在的值。
- `.env` 已被 `.gitignore` 忽略，永远不要提交或打包它。

### 3.3 访问方式：在虚拟机内使用虚拟机 IP

所有命令在虚拟机终端执行，浏览器也在虚拟机内部打开；Web 地址使用虚拟机的实际 IP。把命令中的 `<VM_IP>` 换成这台虚拟机的 IPv4 地址：

```text
http://<VM_IP>:3000
```

`.env` 中对应配置为：

```dotenv
WEBUI_URL=http://<VM_IP>:3000
```

`WEBUI_URL` 必须和虚拟机内浏览器地址栏的**协议、主机、端口**完全一致。

> 如果这台虚拟机的数据卷之前已经用另一个地址初始化过，数据库里的 `webui.url` 不会因为修改 `.env` 而自动更新，改用新的虚拟机 IP 后登录可能报 `Invalid request origin.`。此时需要同步数据库，再重建 Open WebUI。全新安装的数据卷可以跳过下面这段。

```bash
docker compose exec -T open-webui python - <<'PY'
import json
import sqlite3

conn = sqlite3.connect('/app/backend/data/webui.db')
conn.execute(
    "UPDATE config SET value=? WHERE key='webui.url'",
    (json.dumps('http://<VM_IP>:3000'),),
)
conn.commit()
print('updated rows:', conn.total_changes)
PY
docker compose up -d --force-recreate open-webui
```

`docker compose exec` 需要 Open WebUI 容器已经在运行。若还没启动，请先按第 4 节执行 `docker compose up -d`，再用上面的命令更新旧数据卷的 `webui.url`。

## 4. Docker 文件与启动

### 4.1 Docker 相关文件清单

本项目使用三个官方镜像，不需要自己编写 Dockerfile。Docker 相关文件和目录如下：

| 文件/对象 | 是否由 Docker 使用 | 说明 |
|---|---|---|
| `compose.yaml` | 是 | 定义 Open WebUI、pgvector、Ollama 三个服务，以及端口、网络和命名卷 |
| `.env` | 是 | Compose 变量来源，保存 API Key、pgvector 密码、管理员账号、`WEBUI_URL` 和本地模型名 |
| `requirements.txt` | 否，Linux Python 使用 | 终端 RAG 和巡检脚本的 Python 依赖 |
| `Dockerfile` | 无 | 本项目没有自定义 Dockerfile；三个服务直接使用官方镜像 |
| `rag.py`、`evaluate.py`、`test_rag.py`、`check_services.py`、`setup_knowledge_base.py` | 否 | 在 Linux 虚拟机的 `.venv` 中执行，不在 Open WebUI 容器内执行 |
| `knowledge` 命名卷 | 是 | 运行时自动创建，挂载到 Open WebUI 的 `/app/backend/data` |
| `pgvector` 命名卷 | 是 | 运行时自动创建，挂载到 pgvector 的 `/var/lib/postgresql/data` |
| `ollama` 命名卷 | 是 | 运行时自动创建，挂载到 Ollama 的 `/root/.ollama`，保存本地模型文件 |

Docker 容器内部的数据目录：

- Open WebUI 容器：`/app/backend/data`，保存 `webui.db`、管理员、对话、知识库元数据和 RAG 配置；对应 `rag-lab_knowledge` 卷。
- pgvector 容器：`/var/lib/postgresql/data`，保存 PostgreSQL 数据、`document_chunk` 表和 HNSW 索引；对应 `rag-lab_pgvector` 卷。
- Ollama 容器：`/root/.ollama`，保存拉取的 `qwen2.5:3b` 模型；对应 `rag-lab_ollama` 卷。

这些运行时文件由容器和 Docker 自动创建，不需要手工写入宿主机目录。

### 4.2 `compose.yaml` 完整内容

本教程使用的 `compose.yaml` 内容如下。请把下面内容完整写入 `compose.yaml`；需要保留缩进和 `${...}` 变量引用：

```yaml
services:
  open-webui:
    image: ghcr.io/open-webui/open-webui:main-slim
    restart: unless-stopped
    depends_on:
      pgvector:
        condition: service_healthy
      ollama:
        condition: service_healthy
    environment:
      OPENAI_API_BASE_URL: ${DEEPSEEK_BASE_URL}/v1
      OPENAI_API_KEY: ${DEEPSEEK_API_KEY}
      OPENAI_API_BASE_URLS: ${DEEPSEEK_BASE_URL}/v1
      OPENAI_API_KEYS: ${DEEPSEEK_API_KEY}
      ENABLE_OPENAI_API: "true"
      ENABLE_OLLAMA_API: "true"
      OLLAMA_BASE_URL: http://ollama:11434
      OLLAMA_BASE_URLS: http://ollama:11434
      HF_ENDPOINT: https://hf-mirror.com
      WEBUI_URL: ${WEBUI_URL}
      WEBUI_ADMIN_EMAIL: ${WEBUI_ADMIN_EMAIL}
      WEBUI_ADMIN_PASSWORD: ${WEBUI_ADMIN_PASSWORD}
      WEBUI_ADMIN_NAME: ${WEBUI_ADMIN_NAME}
      PGVECTOR_DB_URL: postgresql+psycopg://openwebui:${PGVECTOR_PASSWORD}@pgvector:5432/openwebui
      # Qwen3-Embedding-8B 支持 MRL 降维；pgvector 的 halfvec HNSW 上限为 4000 维。
      # 通过 Open WebUI 的前缀字段扩展，为 OpenAI 兼容嵌入请求附加 dimensions=2048。
      PGVECTOR_INITIALIZE_MAX_VECTOR_LENGTH: "2048"
      PGVECTOR_USE_HALFVEC: "true"
      EMBEDDING_ENGINE: openai
      EMBEDDING_MODEL: Qwen/Qwen3-Embedding-8B
      EMBEDDING_OPENAI_API_BASE_URL: ${SILICONFLOW_BASE_URL}
      EMBEDDING_OPENAI_API_KEY: ${SILICONFLOW_API_KEY}
      EMBEDDING_PREFIX_FIELD_NAME: dimensions
      EMBEDDING_QUERY_PREFIX: "2048"
      EMBEDDING_CONTENT_PREFIX: "2048"
      RERANKING_ENGINE: external
      RERANKING_MODEL: Qwen/Qwen3-Reranker-8B
      EXTERNAL_RERANKER_URL: ${SILICONFLOW_BASE_URL}/rerank
      EXTERNAL_RERANKER_API_KEY: ${SILICONFLOW_API_KEY}
      EXTERNAL_RERANKER_TIMEOUT: "120"
      ENABLE_HYBRID_SEARCH: "true"
      RAG_TEMPLATE: |
        你是一个严谨的运维知识库助手。只能依据下方 <context> 中检索到的资料回答，禁止使用你自己的知识补充、猜测或编造。
        引用资料时使用系统标记：整篇资料用 [1] 这样的编号；具体段落用资料中的段落标记，如 [1#1] 或 [1#1][1#2]。
        如果 <context> 中的资料不足以回答问题，只输出：资料不足。不要输出其他解释、来源或推测。
        使用与用户问题相同的语言回答，不要复述 <context> 或 <source> 标签。

        <context>
        {{CONTEXT}}
        </context>
    ports:
      - "0.0.0.0:3000:8080"
    volumes:
      - knowledge:/app/backend/data
    networks: [ai]

  ollama:
    image: ollama/ollama:latest
    restart: unless-stopped
    volumes:
      - ollama:/root/.ollama
    networks: [ai]
    healthcheck:
      test: ["CMD", "ollama", "list"]
      interval: 10s
      timeout: 5s
      retries: 20
      start_period: 30s

  pgvector:
    image: pgvector/pgvector:pg16
    restart: unless-stopped
    environment:
      POSTGRES_DB: openwebui
      POSTGRES_USER: openwebui
      POSTGRES_PASSWORD: ${PGVECTOR_PASSWORD}
    volumes:
      - pgvector:/var/lib/postgresql/data
    networks: [ai]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U openwebui -d openwebui"]
      interval: 10s
      timeout: 5s
      retries: 10

networks:
  ai:
    driver: bridge
volumes:
  knowledge: {}
  pgvector: {}
  ollama: {}
```

`compose.yaml` 中各个变量的值来自 `.env`，不要把 API Key 或真实密码直接写进 `compose.yaml`。`compose.yaml` 和 `.env` 必须放在同一个项目目录（本教程为 `~/rag-lab`）；`.env` 的完整字段和填写要求见第 3.2 节。

### 4.3 为什么没有 Dockerfile

本项目没有自定义 `Dockerfile`，因为：

- Open WebUI 使用官方镜像 `ghcr.io/open-webui/open-webui:main-slim`，镜像中包含 Python 后端和 Open WebUI 前端；
- pgvector 使用官方镜像 `pgvector/pgvector:pg16`，镜像中包含 PostgreSQL 16 和 `vector` 扩展；
- Ollama 使用官方镜像 `ollama/ollama:latest`，镜像中包含 Ollama 运行时；
- `rag.py`、`evaluate.py` 等 Python 脚本不运行在容器里，而是在 Linux 虚拟机宿主机的 `.venv` 中执行。

因此 Docker 部分只需要 `compose.yaml` 和 `.env`，不需要自定义构建镜像。这样也方便调试 API Key、文档和终端 RAG。

### 4.4 启动与检查容器

确认 `.env` 已保存，然后启动：

```bash
cd ~/rag-lab
docker compose config -q
docker compose pull
docker compose up -d
docker compose ps
```

预期会启动三个容器：

- `rag-lab-open-webui-1`：Open WebUI 网页端、Knowledge 和本地/云端模型入口；
- `rag-lab-pgvector-1`：pgvector 数据库；
- `rag-lab-ollama-1`：本地 Ollama 推理服务，端口只在 Docker 内部网络提供。

等待 `docker compose ps` 中三个容器都显示 `healthy`。首次启动 Open WebUI 和 Ollama 可能需要更长时间，这是正常的。

检查 Open WebUI 健康状态：

```bash
curl -fsS http://<VM_IP>:3000/health
docker compose logs --tail 50 open-webui
```

健康接口应返回：

```json
{"status":true}
```

如果日志显示正在创建管理员、加载数据库或连接向量库，稍等再查。`pgvector` 的 5432 端口和 Ollama 的 11434 端口只存在于 Docker 内部网络，不需要映射到宿主机。

### 4.5 拉取 Ollama 本地模型

Ollama 容器启动后还没有模型。必须拉取 `qwen2.5:3b`，否则 Open WebUI 模型列表里只有 DeepSeek，`check_services.py` 也会提示缺少本地模型：

```bash
cd ~/rag-lab
docker compose exec -T ollama ollama pull qwen2.5:3b
docker compose exec -T ollama ollama list
```

第一次拉取约 1.9 GB，受网络速度影响可能需要几分钟到十几分钟。完成后 `ollama list` 应出现 `qwen2.5:3b`。

`OLLAMA_MODEL` 必须与这里拉取的模型名保持一致。Open WebUI 可能不会立即刷新模型列表；请刷新网页，必要时重启 `open-webui`：

```bash
docker compose restart open-webui
```

模型拉取后，Open WebUI 的模型下拉框应同时出现 DeepSeek 和 `qwen2.5:3b`。本教程用 `qwen2.5:3b` 做普通本地聊天；做知识库 RAG 时仍建议选择 DeepSeek。

> 如果这台虚拟机之前运行过本项目，Docker 会保留旧的 `rag-lab_knowledge`、`rag-lab_pgvector` 等命名卷。旧 Open WebUI 数据库中可能已经保存了 `ollama.enable=false` 和旧连接地址，Compose 环境变量只在首次初始化时写入数据库。要完全从零复现，请先备份旧数据并删除旧卷（`docker compose down -v`），或换一个项目目录/虚拟机；如果保留旧卷，需要在 Open WebUI 管理设置中启用 Ollama，并把连接地址设为 `http://ollama:11434`。

## 5. 在 Linux 虚拟机中运行 Python

### 5.1 Python 在哪里执行

本项目的 Python 部分必须在 **Linux 虚拟机内部**执行，不是在 Windows 上执行，也不在 Open WebUI 容器里执行：

- `rag.py`：终端 RAG 问答；
- `evaluate.py`：六题验收；
- `test_rag.py`：离线测试；
- `check_services.py`：Open WebUI 模型列表、本地 Ollama 模型、DeepSeek 和 Qwen3 巡检；
- `setup_knowledge_base.py`：创建并同步网页知识库。

请在虚拟机里打开 Linux 终端后执行下面的命令。Docker 命令用于启动网页服务；Python 命令用于运行终端 RAG 和测试，两者的环境不要混在一起。

### 5.2 Python 依赖文件

`requirements.txt` 的完整内容：

```text
langchain-openai==1.8.11
python-dotenv==1.2.4
requests==2.34.2
tiktoken==0.9.0
```

### 5.3 Ubuntu 24.04 环境

如果使用 Ubuntu Desktop 24.04，在虚拟机终端中执行：

```bash
cd ~/rag-lab
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python --version
```

预期看到 Python 3.12.x。本教程验证时使用 Python 3.12.16。

### 5.4 CentOS 7.9 实测环境

CentOS 7.9 的系统 `python3` 可能是 3.6，版本过旧，不能用于本项目。使用 `uv` 安装独立的 Python 3.12，再创建 `.venv`：

```bash
cd ~/rag-lab
export PATH="$HOME/.local/bin:$PATH"
which uv || curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
uv python install 3.12
uv venv --python 3.12 .venv
source .venv/bin/activate
python --version
uv pip install --python .venv/bin/python -r requirements.txt
```

如果 `uv` 已经安装，可以跳过 `curl` 安装命令。执行 `which python` 应指向 `~/rag-lab/.venv/bin/python`。

### 5.5 运行 Python 命令

之后本教程出现的 `python` 命令都假设虚拟环境已经激活，例如：

```bash
python rag.py "Open WebUI 模型列表为空，应该怎样处理？"
```

如果没有激活虚拟环境，使用：

```bash
.venv/bin/python rag.py "Open WebUI 模型列表为空，应该怎样处理？"
```

不要在 Windows PowerShell/CMD 里执行这些 Python 命令。终端 RAG 读取的是 Linux 虚拟机里 `~/rag-lab` 下的文档和 `.env`。

## 6. 创建网页知识库并巡检

先让脚本创建知识库并上传四篇文档，再运行服务检查。原因是 `check_services.py` 会验证网页知识库能否检索命中 `01-docker-network.md`：

```bash
python setup_knowledge_base.py --prune
python check_services.py
```

`setup_knowledge_base.py` 会：

1. 用 `.env` 中的管理员账号登录 Open WebUI；
2. 创建或复用「运维排障」知识库；
3. 上传 `01-docker-network.md` 到 `04-persistence-rebuild.md`；
4. 等待每篇文档处理完成；
5. 用 `--prune` 清理知识库中已经不在本地 `0*.md` 里的旧文件。

预期输出类似：

```text
已创建知识库：运维排障
已上传并建立索引：01-docker-network.md
已上传并建立索引：02-openwebui-access.md
已上传并建立索引：03-pgvector-embedding.md
已上传并建立索引：04-persistence-rebuild.md
知识库就绪：运维排障，文件数 4，ID ...
```

再次运行时，已有的知识库和文件会被跳过，输出类似：

```text
复用已有知识库：运维排障
跳过已上传文件：01-docker-network.md
...
知识库就绪：运维排障，文件数 4
```

`check_services.py` 通过会用 Open WebUI、Ollama、DeepSeek、SiliconFlow 和网页知识库各做一次真实调用，预期输出类似：

```text
Open WebUI 健康检查通过
Ollama 本地模型通过：qwen2.5:3b
Open WebUI 网页知识库检索通过：01-docker-network.md
DeepSeek 对话通过：deepseek-flash -> OK
Qwen3 Embedding 通过：维度 4096
Qwen3 Rerank 通过：最高分 0.999...
Open WebUI、Ollama 本地模型、网页知识库、DeepSeek、Qwen3 Embedding、Qwen3 Rerank 均通过
```

注意：这里的 “Qwen3 Embedding 通过：维度 4096” 是直接调用 SiliconFlow 接口验证默认输出；网页知识库为了适配 pgvector 的 HNSW 索引限制，实际请求了 2048 维，这两者不矛盾。

## 7. 验证终端 RAG

### 7.1 离线测试

```bash
python test_rag.py
```

预期输出：

```text
Open WebUI 模型列表为空 01-docker-network.md
Invalid request origin 02-openwebui-access.md
halfvec HNSW 超过 4000 维 03-pgvector-embedding.md
强制重建 命名卷 04-persistence-rebuild.md
4 lexical + 2 citation + 4 interface checks passed
```

### 7.2 单题问答

```bash
python rag.py "Open WebUI 模型列表为空，日志提示域名解析失败，应该怎样处理？"
python rag.py "生产集群有多少个节点？"
python rag.py "在 pgvector 中，Qwen3-Embedding-8B 的 2048 维 halfvec HNSW 索引占用多少磁盘空间？"
```

预期结果：

- 第一题命中 `01-docker-network.md`，回答会包含 `CleanupOnExit` 和 `systemctl restart docker` 的处理方法。
- 第二题：“生产集群有多少个节点？” → `资料不足`，由重排分数低于 0.45 直接拒答。
- 第三题：重排分可能较高，但知识文档没有磁盘占用信息，DeepSeek 最终输出 `资料不足`。

### 7.3 六题验收

```bash
python evaluate.py
```

脚本会在项目目录生成一个 `results-YYYYMMDD-HHMMSS.csv`。CSV 包含问题、期望来源、候选分、回答、耗时、自动检查和人工判定列。打开 CSV，人工核对回答并填写最后一列；本仓库最终提交的示例是：

[results-20261219-145349.csv](results-20261219-145349.csv)

终端问答链路是：

```text
四篇 0*.md
  -> 混合检索
  -> Qwen3-Reranker-8B 重排
  -> DeepSeek 只摘录一个连续片段
  -> 引文必须能在选中文档中逐字找到
  -> 通过后追加 [文件名]，否则“资料不足”
```

## 8. 验证网页端

### 8.1 验证本地 Ollama 聊天

1. 在虚拟机内部打开浏览器，访问 `http://<VM_IP>:3000`，用 `.env` 中的管理员账号登录；
2. 打开模型下拉框，应同时看到 DeepSeek 和本地模型 `qwen2.5:3b`；
3. 选择 `qwen2.5:3b`，问一个不需要知识库的问题，例如“只回答 OK”；
4. 第一次回答需要加载模型，CPU 推理可能等待几十秒，这是正常的；后续对话会快一些。

本地 Ollama 聊天不调用 DeepSeek API。Open WebUI 的普通对话可以选择 `qwen2.5:3b`；做下面的知识库 RAG 时，仍建议把生成模型选回 DeepSeek，确保 RAG 问答使用本教程验证过的链路。

Ollama 没有把 11434 端口映射到虚拟机外，只能通过 Open WebUI 或 `docker compose exec ollama ollama list` 查看模型。

### 8.2 网页知识库

先确保对话的生成模型选回 DeepSeek，再执行下面的步骤。

1. 左侧进入「工作空间 → 知识库」；
2. 确认存在「运维排障」，文件数是 4；
3. 点击 `01-docker-network.md`，应能看到文档原文；
4. 新建一个对话；
5. 点击输入框下方的 `+`，选择「运维排障」知识库；
6. 提问：

```text
Open WebUI 模型列表为空，日志提示域名解析失败，应该怎样处理？
```

预期结果：回答包含 `CleanupOnExit=no`、`systemctl restart docker` 等步骤，并显示引用来源 `01-docker-network.md`、`02-openwebui-access.md`、`03-pgvector-embedding.md`。

再提问：

```text
生产集群有多少个节点？
```

预期回答为“资料不足”，而不是让模型凭常识猜测。

实际效果可参考仓库截图：

![网页知识库 RAG 问答](docs/screenshots/rag-chat-sources.png)

网页知识库的链路是：

```text
Open WebUI Knowledge
  -> 四篇文档，共 37 个分段
  -> Qwen3-Embedding-8B（dimensions=2048）
  -> pgvector halfvec(2048) + HNSW
  -> Qwen3-Reranker-8B 外部重排
  -> DeepSeek + 严格 RAG_TEMPLATE
  -> 带引用回答或“资料不足”
```

网页端和终端使用同一批知识文档，但向量维度不同：终端是 4096 维，网页是 2048 维，因为 pgvector 的 `halfvec` HNSW 索引最多支持 4000 维。这个差异已经写进 `compose.yaml`，无需在网页端手动设置。

## 9. 持久化、重建与备份

### 9.1 强制重建容器

```bash
docker compose up -d --force-recreate
docker compose ps
python setup_knowledge_base.py --prune
python check_services.py
```

`--force-recreate` 只重建容器，不会删除命名卷。重建后应仍然保留：

- 管理员账号和模型配置；
- 已有对话；
- 「运维排障」知识库的 4 个文件和 37 个分段；
- Open WebUI、pgvector 和 Ollama 三个命名卷；
- 本地 `qwen2.5:3b` 模型文件。

强制重建后可以再执行一次：

```bash
docker compose exec -T ollama ollama list
```

应仍能列出 `qwen2.5:3b`。`setup_knowledge_base.py --prune` 会跳过已上传的四个文件，`check_services.py` 仍会检查本地模型和网页知识库。

### 9.2 停止与彻底清理

```bash
# 停止服务，保留数据
docker compose stop

# 删除容器，保留命名卷
docker compose down

# 删除容器和所有持久化数据，谨慎
docker compose down -v
```

`docker compose down -v` 会删除知识库、对话、管理员、向量数据和 Ollama 本地模型。除非已经知道后果或有备份，否则不要执行。

### 9.3 备份 Open WebUI 数据

修改镜像、知识库或向量维度之前，先备份 Open WebUI 的 SQLite 数据库：

```bash
docker compose cp open-webui:/app/backend/data/webui.db ./webui.db.bak
```

pgvector 数据也可以单独备份：

```bash
docker compose exec -T pgvector pg_dump -U openwebui -d openwebui > pgvector.sql
```

## 10. 新增或修改知识文档

终端 RAG 会自动读取项目根目录下的所有 `0*.md`。新增文档时：

```bash
cp 01-docker-network.md 05-new-topic.md
nano 05-new-topic.md
```

然后同步网页知识库：

```bash
python setup_knowledge_base.py --prune
```

`--prune` 会移除知识库中不再存在的旧文件，上传新文件。终端会自动读取新文档；网页端会自动分段、重新建立向量并参与检索。修改知识文档后，至少重新执行：

```bash
python test_rag.py
python check_services.py
```

如果新增或修改了验收题，还需要同步更新 `evaluate.py`、`check_services.py` 和验收报告。

## 11. 常见问题排查

| 现象 | 可能原因 | 处理方式 |
|---|---|---|
| Open WebUI 模型列表为空，日志出现 `Temporary failure in name resolution` | CentOS 7 停止 firewalld 时清空了 Docker NAT/DNS | 把 `/etc/firewalld/firewalld.conf` 的 `CleanupOnExit` 设为 `no`，执行 `systemctl restart docker`，刷新页面 |
| 模型列表只有 DeepSeek，没有 `qwen2.5:3b` | 尚未拉取模型，或 Open WebUI 模型列表未刷新 | 执行 `docker compose exec -T ollama ollama pull qwen2.5:3b` 和 `docker compose exec -T ollama ollama list`，再刷新页面或 `docker compose restart open-webui` |
| `check_services.py` 提示未发现本地 Ollama 模型 | 模型名与 `.env` 的 `OLLAMA_MODEL` 不一致，或模型没有拉取成功 | 对照第 4.5 节；执行 `docker compose exec -T ollama ollama list` 确认模型名，再重新运行巡检 |
| 本地 Ollama 首轮回答很慢、内存占用明显上升 | 使用 2 vCPU 做 CPU 推理，3B 模型首次加载 | 不使用 Dify 时测试；等待首轮加载，或增加 CPU/内存；GPU 不是必需项 |
| `iptables: No chain/target/match by that name` | Docker NAT 链缺失 | 执行 `systemctl restart docker`，再执行 `docker compose up -d` |
| 浏览器登录报 `Invalid request origin.` | 数据库中的 `webui.url` 和浏览器访问地址不一致 | 让 `.env` 的 `WEBUI_URL` 和数据库 `webui.url` 都等于 `http://<VM_IP>:3000`，再重建 Open WebUI；参考 `02-openwebui-access.md` 和第 3.3 节的数据库同步命令 |
| 上传文档失败，报 `halfvec column cannot have more than 4000 dimensions` | 嵌入维度与 pgvector 索引限制不匹配 | 保持 `compose.yaml` 中 `PGVECTOR_INITIALIZE_MAX_VECTOR_LENGTH=2048` 和 `dimensions` 前缀配置；参考 `03-pgvector-embedding.md` |
| `check_services.py` 报管理员登录失败 | `.env` 中的管理员账号和数据库中的管理员不一致 | 确认管理员是首次启动时创建的；必要时用 Open WebUI 登录页面验证账号密码 |
| 知识库页面看不到新文档 | 上传失败或尚未刷新 | 查看文件状态；重新执行 `python setup_knowledge_base.py --prune`，查看脚本输出中的 `failed` 或错误 |
| 虚拟机内浏览器无法访问 `http://<VM_IP>:3000` | 容器未启动、端口映射异常，或不在虚拟机内访问 | 在虚拟机终端执行 `docker compose ps`，确认 Open WebUI 为 healthy 且端口映射存在；确认浏览器地址是 `http://<VM_IP>:3000` |
| `docker compose` 提示命令不存在 | 只安装了 Docker 引擎，没有 Compose 插件 | 安装 `docker-compose-plugin`，或按 Docker 官方方式重新安装 Compose v2 |
| 终端查询结果总是“资料不足” | API Key 无效、余额不足、检索分数低于阈值或文档已修改 | 先运行 `python check_services.py`，再运行 `python test_rag.py`；查看单题输出中的候选文档和 rerank 分数 |

更详细的故障记录已经写在知识库自身：

- [01-docker-network.md](01-docker-network.md)
- [02-openwebui-access.md](02-openwebui-access.md)
- [03-pgvector-embedding.md](03-pgvector-embedding.md)
- [04-persistence-rebuild.md](04-persistence-rebuild.md)

## 12. 安全与费用提醒

- `.env` 不要提交到 Git，不要打包给他人；API Key 只放在本机或服务器。
- 本教程固定使用虚拟机内的 `http://<VM_IP>:3000`；Open WebUI 的 3000 端口只应在可信实验网络使用，不要对公网开放。
- Ollama 的 11434 端口只在 Docker 内部网络提供，没有映射到虚拟机端口；不要额外暴露它。
- 知识文档中不要写入密码、API Key、kubeconfig、真实内网 IP 或其他敏感信息。
- 本项目会调用 DeepSeek 和 SiliconFlow 的付费 API；第一次运行前确认账号余额、免费额度和速率限制。
- 本地 Ollama 使用 CPU 推理，模型文件会占用磁盘并增加内存占用；本教程没有做并发压测，不能据此宣称生产容量。
- 生产环境需要考虑数据合规、API 成本、备份、登录审计和反向代理。

## 13. 复现完成检查清单

- [ ] `docker compose ps` 显示 Open WebUI、pgvector 和 Ollama 都是 healthy。
- [ ] `curl http://<VM_IP>:3000/health` 返回 `{"status":true}`。
- [ ] `docker compose exec -T ollama ollama list` 显示 `qwen2.5:3b`。
- [ ] Open WebUI 模型下拉框同时显示 DeepSeek 和 `qwen2.5:3b`。
- [ ] 选择 `qwen2.5:3b` 能完成一次普通本地对话。
- [ ] `python setup_knowledge_base.py --prune` 显示知识库文件数为 4。
- [ ] `python check_services.py` 返回 0，并输出“Open WebUI、Ollama 本地模型、网页知识库、DeepSeek、Qwen3 Embedding、Qwen3 Rerank 均通过”。
- [ ] `python test_rag.py` 输出 `4 lexical + 2 citation + 4 interface checks passed`。
- [ ] 网页端能打开「运维排障」知识库，看到 4 个文件。
- [ ] 网页端提问“Open WebUI 模型列表为空……”能返回带引用的回答。
- [ ] 网页端提问“生产集群有多少个节点？”返回“资料不足”。
- [ ] 容器强制重建后，知识库、对话和 `qwen2.5:3b` 模型仍然存在。

完成以上检查后，你就复现了包含 Ollama 本地聊天的完整运行环境。

## 附：版本与依赖说明

- 本教程验证时 Open WebUI 版本为 v0.14.3（`main-slim`）。
- 本教程验证时 pgvector 使用 `pgvector/pgvector:pg16`，PostgreSQL 16，`vector` 扩展 1.0.0。
- Ollama 使用 `ollama/ollama:latest`，本地聊天模型为 `qwen2.5:3b`；`latest` 标签会随上游更新，离线环境可提前拉取固定 digest。
- `main-slim` 和 `pg16` 都是会随上游更新的 tag；如果需要长期锁定完全一致的镜像，可以在 `compose.yaml` 中改用具体版本或 digest。
- 当前项目中网页知识库有 4 个文档、37 个分段；更换 Open WebUI 版本后分段数量可能变化，以实际操作结果为准。

## 附：虚拟机类型与最低配置

### 本项目实测环境

| 项目 | 实测值 |
|---|---|
| 虚拟机/操作系统 | Linux x86_64 虚拟机，CentOS Linux 7.9.2009 |
| CPU / 内存 | 2 vCPU / 7.6 GiB（另配 2 GiB swap） |
| 磁盘 | 根分区 47 GB，验收时可用约 35 GB |
| GPU | 无 |
| Docker | Docker Engine 26.1.4 / Docker Compose v2.27.1 |
| Python | 3.12.16 |
| 浏览器 | Chrome / Edge |
| Ollama | 本教程接入；拉取 `qwen2.5:3b` 后按第 4.5/8.1 节验证，API 验收表未计入本地推理测试 |

### 最低运行要求

| 项目 | 最低要求 |
|---|---|
| 虚拟机 | Linux x86_64；推荐 Ubuntu Desktop 22.04/24.04 或带桌面环境的 Linux；CentOS 7.9 的 API 链路已验证 |
| CPU | 2 vCPU（本地 Ollama 建议 4 vCPU） |
| 内存 | 8 GB RAM（建议 12 GB） |
| 磁盘 | 30 GB 可用空间（建议 60 GB） |
| GPU | 不需要；Ollama 使用 CPU 推理，首轮较慢 |
| 桌面和浏览器 | 虚拟机内有桌面环境和 Chrome/Edge/Firefox；纯命令行只能完成终端和脚本部分 |
| Docker | Docker Engine 24+、Docker Compose v2 |
| Python | 3.12 |
| 网络 | 能访问 `api.deepseek.com`、`api.siliconflow.cn` 并拉取 Ollama 模型；虚拟机内使用 `http://<VM_IP>:3000` |
| API | DeepSeek 与 SiliconFlow 的 API Key；Ollama 不需要 Key |
| 其他 | 含 Ollama 本地聊天；不需要 Dify、Kubernetes 或 GPU |

实测时这台 7.6 GiB 内存的虚拟机还同时运行了 Dify；Open WebUI 常驻约 237 MiB、pgvector 约 25 MiB。加入本地 `qwen2.5:3b` 并拉取模型后会额外占用内存和磁盘，因此建议 8 GB 起步、12 GB 更稳；GPU 不是必需项，但 CPU 推理会明显更慢。上述实测值只覆盖 API 链路，本地 Ollama 部分需要按第 4.5 节和第 8.1 节自行验证。


## 附录 A：完整源码与知识文档

下面的文件全部在 `~/rag-lab` 目录下的 Linux 终端创建。每一段都是一个完整的 `cat` 写入命令：复制整段（从 `cat` 到 `__FILE_EOF__`）执行即可；如果同名文件已存在，会覆盖原内容。

本附录只给出运行所需的 Python 源码和四篇知识文档。`compose.yaml`、`.env`、`requirements.txt` 的完整内容已经分别在第 4.2、3.2、5.2 节。

### A.1 终端 RAG：`rag.py`

````bash
cat > rag.py <<'__FILE_EOF__'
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
__FILE_EOF__
````

### A.2 六题验收：`evaluate.py`

````bash
cat > evaluate.py <<'__FILE_EOF__'
import csv, io, sys, time
from contextlib import redirect_stdout
from datetime import datetime
from rag import ask

cases = [
    ("Open WebUI 模型列表为空，日志提示域名解析失败，应该怎样处理？", "01-docker-network.md", "CleanupOnExit=no，重启 Docker 并刷新模型列表"),
    ("浏览器登录 Open WebUI 报 Invalid request origin，应该检查哪个配置？", "02-openwebui-access.md", "WEBUI_URL 与 webui.url 必须和浏览器地址一致"),
    ("上传文档时报 halfvec HNSW 超过 4000 维，应该怎样解决？", "03-pgvector-embedding.md", "Qwen3 MRL 输出 2048 维，pgvector 最大长度同步为 2048"),
    ("如何确认 Open WebUI 知识库在强制重建后仍然保留？", "04-persistence-rebuild.md", "检查容器、知识库问答和两个命名卷"),
    ("生产集群有多少个节点？", "", "重排分数低于阈值，直接拒答"),
    ("在 pgvector 中，Qwen3-Embedding-8B 的 2048 维 halfvec HNSW 索引占用多少磁盘空间？", "", "重排分高但资料未提供磁盘占用，由模型拒答"),
]


def main():
    dry = "--template" in sys.argv
    name = ("template" if dry else datetime.now().strftime("results-%Y%m%d-%H%M%S")) + ".csv"
    with open(name, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["问题", "期望文件", "人工核对要点", "候选文档与得分", "回答", "耗时秒", "来源或拒答检查", "人工判定"])
        for q, ref, criteria in cases:
            captured = io.StringIO()
            ans = sec = status = ""
            if not dry:
                start = time.perf_counter()
                try:
                    with redirect_stdout(captured):
                        ans = ask(q)
                    good = ans.endswith("[" + ref + "]") if ref else ans == "资料不足"
                    status = "符合" if good else "需排查"
                except Exception as e:
                    ans = type(e).__name__ + " " + str(e)[:180]
                    status = "调用异常"
                sec = round(time.perf_counter() - start, 2)
            w.writerow([q, ref, criteria, captured.getvalue().strip(), ans, sec, status, ""])
            f.flush()
    print(name)


if __name__ == "__main__":
    main()
__FILE_EOF__
````

### A.3 离线测试：`test_rag.py`

````bash
cat > test_rag.py <<'__FILE_EOF__'
from rag import DOCS, guard, lexical, normalize_content, parse_rerank_response

# Four keyword-retrieval checks for the self-prepared operations documents.
for q, expected in [
    ("Open WebUI 模型列表为空", "01"),
    ("Invalid request origin", "02"),
    ("halfvec HNSW 超过 4000 维", "03"),
    ("强制重建 命名卷", "04"),
]:
    key = max(DOCS, key=lambda name: lexical(q, DOCS[name]))
    print(q, key)
    assert key.startswith(expected)

# Two citation-guard checks.
assert guard("生产集群有 999 个节点", "01-docker-network.md") == "资料不足"
assert guard(
    "处理方式是：把 `/etc/firewalld/firewalld.conf` 的 `CleanupOnExit` 设为 `no`，"
    "再执行 `systemctl restart docker` 重建 Docker NAT 链，最后刷新 Open WebUI 的模型列表。",
    "01-docker-network.md",
).endswith("[01-docker-network.md]")

# Four offline interface tests: rerank parsing (2) and chat content normalization (2).
assert parse_rerank_response(
    {"results": [{"index": 1, "relevance_score": 0.2}, {"index": 0, "relevance_score": 0.9}]},
    ["a.md", "b.md"],
) == [{"name": "a.md", "score": 0.9}, {"name": "b.md", "score": 0.2}]
assert parse_rerank_response(
    {"results": [{"index": 0, "relevance_score": 0.4}]}, ["a.md"]
)[0]["score"] == 0.4
assert normalize_content("  资料不足。 ") == "资料不足。"
assert normalize_content([{"text": "重启 Docker"}, {"text": "。"}]) == "重启 Docker。"

print("4 lexical + 2 citation + 4 interface checks passed")
__FILE_EOF__
````

### A.4 服务巡检：`check_services.py`

````bash
cat > check_services.py <<'__FILE_EOF__'
"""Check Open WebUI, Ollama local chat, web knowledge retrieval, DeepSeek chat, Qwen3 embedding and Qwen3 rerank."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None or not value.strip():
        raise RuntimeError("缺少环境变量：" + name)
    return value.strip()


def check():
    ds_base = env("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
    sf_base = env("SILICONFLOW_BASE_URL", "https://api.siliconflow.cn/v1").rstrip("/")
    ds_headers = {
        "Authorization": "Bearer " + env("DEEPSEEK_API_KEY"),
        "Content-Type": "application/json",
    }
    sf_headers = {
        "Authorization": "Bearer " + env("SILICONFLOW_API_KEY"),
        "Content-Type": "application/json",
    }

    try:
        web_base = os.environ.get("OPENWEBUI_URL", "").strip() or env("WEBUI_URL")
        web_base = web_base.rstrip("/")
        response = requests.get(web_base + "/health", timeout=10)
        if response.status_code != 200:
            return 2, "Open WebUI 健康检查失败：" + str(response.status_code)
        print("Open WebUI 健康检查通过")

        response = requests.post(
            web_base + "/api/v1/auths/signin",
            json={
                "email": env("WEBUI_ADMIN_EMAIL"),
                "password": env("WEBUI_ADMIN_PASSWORD"),
            },
            timeout=30,
        )
        if response.status_code != 200:
            return 2, "Open WebUI 管理员登录失败：" + str(response.status_code)
        knowledge_headers = {"Authorization": "Bearer " + response.json()["token"]}

        response = requests.get(web_base + "/api/models?refresh=true", headers=knowledge_headers, timeout=60)
        if response.status_code != 200:
            return 2, "Open WebUI 模型列表读取失败：" + str(response.status_code)
        models = response.json().get("data", [])
        local_model_name = env("OLLAMA_MODEL", "qwen2.5:3b")
        local_model = next(
            (model for model in models if local_model_name in str(model.get("id", ""))),
            None,
        )
        if local_model is None:
            current = ", ".join(str(model.get("id", "")) for model in models) or "空"
            return (
                2,
                "Open WebUI 未发现本地 Ollama 模型 "
                + local_model_name
                + "；请先执行 docker compose exec -T ollama ollama pull "
                + local_model_name
                + "。当前模型："
                + current,
            )
        print("Ollama 本地模型通过：" + str(local_model.get("id", "")))

        response = requests.get(web_base + "/api/v1/knowledge/?page=1", headers=knowledge_headers, timeout=30)
        if response.status_code != 200:
            return 2, "Open WebUI 知识库列表读取失败：" + str(response.status_code)
        knowledge_bases = response.json().get("items", [])
        knowledge_base = next((item for item in knowledge_bases if item.get("name") == "运维排障"), None)
        if knowledge_base is None:
            return 2, "Open WebUI 网页知识库“运维排障”不存在，请先运行 python setup_knowledge_base.py"
        response = requests.post(
            web_base + "/api/v1/retrieval/query/collection",
            headers=knowledge_headers,
            json={
                "collection_names": [knowledge_base["id"]],
                "query": "Open WebUI 模型列表为空，日志提示域名解析失败，应该怎样处理？",
                "k": 1,
            },
            timeout=120,
        )
        if response.status_code != 200:
            return 2, "Open WebUI 知识库检索失败：" + str(response.status_code) + " " + response.text[:200]
        try:
            metadata = response.json()["metadatas"][0][0]
            top_name = metadata.get("name") or metadata.get("source")
        except (KeyError, IndexError, TypeError):
            return 3, "Open WebUI 知识库检索响应结构异常"
        if top_name != "01-docker-network.md":
            return 3, "Open WebUI 知识库检索命中错误：" + str(top_name)
        print("Open WebUI 网页知识库检索通过：" + str(top_name))

        response = requests.post(
            ds_base + "/chat/completions",
            headers=ds_headers,
            json={
                "model": env("DEEPSEEK_MODEL", "deepseek-chat"),
                "messages": [{"role": "user", "content": "只回答 OK"}],
                "temperature": 0,
                "max_tokens": 32,
            },
            timeout=90,
        )
        if response.status_code != 200:
            return 2, "DeepSeek 请求失败：" + str(response.status_code) + " " + response.text[:200]
        payload = response.json()
        try:
            answer = payload["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, TypeError):
            return 3, "DeepSeek 响应结构异常"
        if not answer:
            return 3, "DeepSeek 返回空内容"
        print("DeepSeek 对话通过：" + str(payload.get("model", "")) + " -> " + answer[:30])

        response = requests.post(
            sf_base + "/embeddings",
            headers=sf_headers,
            json={
                "model": env("EMBEDDING_MODEL", "Qwen/Qwen3-Embedding-8B"),
                "input": ["健康检查"],
                "encoding_format": "float",
            },
            timeout=120,
        )
        if response.status_code != 200:
            return 2, "Qwen3 Embedding 请求失败：" + str(response.status_code) + " " + response.text[:200]
        payload = response.json()
        try:
            dimension = len(payload["data"][0]["embedding"])
        except (KeyError, IndexError, TypeError):
            return 3, "Qwen3 Embedding 响应结构异常"
        if dimension < 1:
            return 3, "Qwen3 Embedding 返回空向量"
        print("Qwen3 Embedding 通过：维度 " + str(dimension))

        response = requests.post(
            sf_base + "/rerank",
            headers=sf_headers,
            json={
                "model": env("RERANK_MODEL", "Qwen/Qwen3-Reranker-8B"),
                "query": "test:2c14dbc 有多少层？",
                "documents": [
                    "测试镜像 test:2c14dbc 共 13 层。",
                    "Jenkins 构建成功的页面没有变化时检查部署步骤。",
                ],
                "top_n": 2,
                "return_documents": False,
            },
            timeout=120,
        )
        if response.status_code != 200:
            return 2, "Qwen3 Rerank 请求失败：" + str(response.status_code) + " " + response.text[:200]
        payload = response.json()
        try:
            top = payload["results"][0]
            float(top["relevance_score"])
        except (KeyError, IndexError, TypeError, ValueError):
            return 3, "Qwen3 Rerank 响应结构异常"
        print("Qwen3 Rerank 通过：最高分 " + str(top["relevance_score"]))
    except requests.RequestException as exc:
        return 2, "网络请求失败：" + str(exc)
    except (KeyError, ValueError, RuntimeError) as exc:
        return 3, "检查失败：" + str(exc)
    return 0, "Open WebUI、Ollama 本地模型、网页知识库、DeepSeek、Qwen3 Embedding、Qwen3 Rerank 均通过"


if __name__ == "__main__":
    status, message = check()
    print(message)
    sys.exit(status)
__FILE_EOF__
````

### A.5 知识库脚本：`setup_knowledge_base.py`

````bash
cat > setup_knowledge_base.py <<'__FILE_EOF__'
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
    base = os.environ.get("OPENWEBUI_URL", "").strip() or env("WEBUI_URL")
    base = base.rstrip("/")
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
__FILE_EOF__
````

### A.6 知识文档：`01-docker-network.md`

````bash
cat > 01-docker-network.md <<'__FILE_EOF__'
# Open WebUI 模型列表为空：Docker DNS 与 NAT 故障

## 现象

Open WebUI 页面可以打开，但模型下拉列表为空，模型列表 API 也返回空数组。查看 Open WebUI 容器日志，可以看到域名解析失败和无法连接 DeepSeek 的报错：

```text
Temporary failure in name resolution
Cannot connect to host api.deepseek.com:443
```

## 原因

本机为 CentOS 7，原先启用了 firewalld。停止 firewalld 时，如果仍使用默认的退出清理行为，firewalld 会清空 iptables 规则，其中也包括 Docker 创建的 NAT 链。Docker 容器因此失去外网访问和 DNS 解析能力，Open WebUI 无法访问 DeepSeek，模型列表随之为空。执行 Docker 相关操作时还可能看到：

```text
iptables: No chain/target/match by that name
```

## 处理方法

处理方式是：把 `/etc/firewalld/firewalld.conf` 的 `CleanupOnExit` 设为 `no`，再执行 `systemctl restart docker` 重建 Docker NAT 链，最后刷新 Open WebUI 的模型列表。

具体步骤：

1. 编辑 `/etc/firewalld/firewalld.conf`，设置 `CleanupOnExit=no`，避免 firewalld 退出时清理 Docker 的规则。
2. 执行 `systemctl restart docker`，由 Docker 重新创建缺失的 NAT 链。
3. 执行 `docker compose ps`，确认 Open WebUI 和 pgvector 恢复 healthy。
4. 确认容器内可以解析 `api.deepseek.com`，再刷新 Open WebUI 模型列表或调用模型列表 API。

不要先删除聊天数据库或重建 Open WebUI 容器；这次故障点在 Docker 的网络与 DNS，而不是 Open WebUI 数据。

## 验证

- 容器日志中不再出现 `Temporary failure in name resolution`。
- 容器内可以解析 `api.deepseek.com`，DeepSeek API 调用成功。
- Open WebUI 模型列表重新包含 `deepseek-flash` 和 `deepseek-v4-pro`。
- 如果使用 `docker compose logs --tail 50 open-webui` 复查，应不再出现无法连接模型服务的异常。

## 预防

如果宿主机以后仍可能停止 firewalld，应提前把 `CleanupOnExit` 设为 `no`。如果已经停止 firewalld 并发现容器网络异常，可以重启 Docker 重建 NAT 链，再执行 `docker compose up -d` 恢复服务。
__FILE_EOF__
````

### A.7 知识文档：`02-openwebui-access.md`

````bash
cat > 02-openwebui-access.md <<'__FILE_EOF__'
# Open WebUI 登录报 Invalid request origin

## 现象

浏览器在 Open WebUI 登录页提交账号密码时返回 `Invalid request origin.`。命令行直接调用 `/api/v1/auths/signin` 却可能正常，因为它们不一定携带浏览器的 Origin 请求头。

## 原因

Open WebUI 会校验浏览器请求的 Origin 与持久化配置 `webui.url` 是否一致。如果数据库中的 `webui.url` 仍是本机回环地址，而浏览器通过 `http://<VM_IP>:3000` 访问，登录请求就会被拒绝。`webui.url` 属于持久化配置，单独修改 Compose 环境变量不会覆盖数据库中已有的值。

## 处理方法

登录报 Invalid request origin 时，应检查 `.env` 中的 `WEBUI_URL` 和 Open WebUI 数据库中的 `webui.url` 是否与浏览器实际访问地址一致；不一致时，两者都要改成浏览器地址栏中的协议、主机和端口，然后重建 Open WebUI 容器。

具体步骤：

1. 在 `.env` 中设置 `WEBUI_URL` 为实际访问地址，例如通过虚拟机 IP 访问时使用 `http://<VM_IP>:3000`。
2. 确认 Open WebUI 数据库 `config` 表中的 `webui.url` 也等于同一地址。仅修改 `.env` 不会更新已经存在的数据库配置。
3. 执行 `docker compose up -d --force-recreate open-webui`，让 Open WebUI 重新加载配置。
4. 用浏览器登录验证；带正确 Origin 的登录请求应返回成功，而不是 `Invalid request origin.`。

示例地址中必须包含协议、主机和端口，不能把回环地址与虚拟机访问地址混用。

## 验证

- 浏览器从实际访问地址登录，账号密码校验成功。
- 使用实际地址作为 Origin 调用登录接口返回 HTTP 200。
- 切换回回环地址或另一个端口时，应同步修改 `WEBUI_URL` 和 `webui.url`，否则该报错会再次出现。

## 与命令行 RAG 的关系

命令行 `rag.py` 直接调用外部 API，不经过 Open WebUI 的浏览器登录，也不经过知识库；因此它不会受到 `webui.url` 校验影响。
__FILE_EOF__
````

### A.8 知识文档：`03-pgvector-embedding.md`

````bash
cat > 03-pgvector-embedding.md <<'__FILE_EOF__'
# Qwen3 嵌入维度与 pgvector HNSW 限制

## 现象

向 Open WebUI 的 Knowledge 知识库上传 Markdown 文档时，文件处理状态变为 `failed`，接口返回类似错误：

```text
Unable to connect to configured vector database (pgvector)
halfvec column cannot have more than 4000 dimensions for hnsw index
```

文档内容本身已经提取成功，失败发生在写入 pgvector 并创建向量索引的阶段。

## 原因

Open WebUI 当前使用 `Qwen/Qwen3-Embedding-8B`，模型默认输出 4096 维向量。本项目的 pgvector 配置使用 `halfvec` 列和 HNSW 索引，而 pgvector 的 `halfvec` HNSW 索引最多支持 4000 维；普通 `vector` 的 HNSW 索引上限更低。Qwen3 支持 MRL，可以请求较低的向量维度；SiliconFlow 接口实测支持 1024、2048、2560 等维度，但 3072 和 4000 会被接口拒绝。

## 处理方法

上传文档报 halfvec HNSW 超过 4000 维时，应让嵌入模型输出不超过 4000 维的向量；本项目用 Qwen3-Embedding-8B 的 MRL 把网页知识库降到 2048 维，并同步把 pgvector 的最大向量长度设为 2048。

具体配置：

```yaml
PGVECTOR_INITIALIZE_MAX_VECTOR_LENGTH: "2048"
PGVECTOR_USE_HALFVEC: "true"
EMBEDDING_PREFIX_FIELD_NAME: dimensions
EMBEDDING_QUERY_PREFIX: "2048"
EMBEDDING_CONTENT_PREFIX: "2048"
```

Open WebUI 没有直接暴露 OpenAI 兼容嵌入接口的 `dimensions` 字段，因此本项目利用 `EMBEDDING_PREFIX_FIELD_NAME=dimensions`，把查询和文档的前缀字段值作为请求中的 `dimensions` 参数发送。这样网页知识库的嵌入向量为 2048 维，而终端 `rag.py` 不使用 pgvector，仍保持默认 4096 维。

## 验证

可以先查询实际列类型和索引：

```sql
SELECT format_type(atttypid, atttypmod)
FROM pg_attribute
WHERE attrelid = 'document_chunk'::regclass AND attname = 'vector';
```

期望列类型为 `halfvec(2048)`，并存在使用 `halfvec_cosine_ops` 的 HNSW 索引。随后重新上传文档，文件处理状态应变为 `completed`，Knowledge 中可以看到文件及其分段。

注意：向量维度配置和已有向量表要一致。只在已有 4096 维数据上改小配置而不重建索引，不能自动修复历史数据。
__FILE_EOF__
````

### A.9 知识文档：`04-persistence-rebuild.md`

````bash
cat > 04-persistence-rebuild.md <<'__FILE_EOF__'
# 容器强制重建与 Open WebUI 知识库持久化

## 背景

使用 `docker compose up -d --force-recreate` 可以重新创建容器并加载新的环境变量或配置。这个操作只重建容器，不会删除命名卷；管理员、模型配置、对话历史、Open WebUI 知识库和 pgvector 向量数据都保存在命名卷中。

确认方法是：强制重建后执行 `docker compose ps`，登录 Open WebUI 检查「运维排障」知识库和带引用的问答仍然存在，并用 `docker volume ls` 确认 `rag-lab_knowledge` 与 `rag-lab_pgvector` 两个命名卷仍在。

## 持久化内容

本项目有两个关键命名卷：

- `rag-lab_knowledge`：挂载到 Open WebUI 的 `/app/backend/data`，保存 SQLite 数据库 `webui.db`、管理员和账号、模型配置、对话记录、知识库元数据、上传文件及 RAG 模板等。
- `rag-lab_pgvector`：挂载到 pgvector 的 `/var/lib/postgresql/data`，保存 PostgreSQL 数据库和向量索引。

强制重建后，只要这两个命名卷仍在，网页知识库和对话就应该保留。执行 `docker compose down -v` 会删除命名卷，同时清空这些数据；一般不要使用 `-v`。

## 验证方法

1. 执行 `docker compose up -d --force-recreate`。
2. 等待容器启动，执行 `docker compose ps`，确认 `rag-lab-open-webui-1` 和 `rag-lab-pgvector-1` 都是 healthy。
3. 重新登录 Open WebUI，确认管理员账号和模型列表仍可用。
4. 打开「工作空间 → 知识库」，确认「运维排障」和已有文件仍在。
5. 重新询问一条知识库问题，确认仍能返回带引用的答案。
6. 用 `docker volume ls` 确认 `rag-lab_knowledge` 与 `rag-lab_pgvector` 仍然存在。

可以在重建后重新执行 `python setup_knowledge_base.py`。这个脚本是幂等的：已有知识库和同名的已上传文件会被复用或跳过，不会重复创建。

## 备份建议

在修改知识库、升级镜像或改变向量维度前，先备份 Open WebUI 的 SQLite 数据库：

```bash
docker compose cp open-webui:/app/backend/data/webui.db ./webui.db.bak
```

如果要保留 pgvector 数据用于恢复，应在清理或重建 `rag-lab_pgvector` 卷之前另行备份 PostgreSQL 数据。不要用 `docker compose down -v` 作为常规重启方式。
__FILE_EOF__
````
