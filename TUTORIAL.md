# 基于 Docker、LangChain 与 Ollama 的运维故障问答系统 —— 保姆级复现教程

> 适用仓库：<https://github.com/aggresgesn-wq/ops-rag-assistant><br>
> 实测环境：CentOS Linux 7.9、2 vCPU、7.6 GiB 内存、Docker 26.1.4、Compose v2.27.1、Python 3.12<br>
> 推荐复现环境：Ubuntu Desktop 22.04/24.04 或带有桌面环境的 Linux 虚拟机<br>
> 预计操作时间：30～60 分钟，首次拉取镜像和建立知识库会更久

这份教程按仓库当前代码逐步执行。完成后你会得到一套本地运维故障问答系统：终端 RAG、Open WebUI 网页端、网页知识库、六题验收脚本和可重复执行的巡检脚本。

> **操作位置：全部在 Linux 虚拟机内部完成**<br>
> 本教程的 Docker 和 Python 命令都在 Linux 虚拟机终端执行；Python 脚本在虚拟机的 `.venv` 中运行，浏览器也在虚拟机内部打开 `http://<VM_IP>:3000`。

> **关于模型与 Ollama 的说明**<br>
> 仓库 About 简介写的是“基于 Docker、LangChain 与 Ollama，采用 Qwen3-Embedding-8B 嵌入、Qwen3-Reranker-8B 重排和 DeepSeek 对话的运维故障问答系统”。当前仓库实际运行的是 API 模型版：嵌入、重排由 SiliconFlow 的 Qwen3 模型完成，对话由 DeepSeek 完成。`compose.yaml` 中没有 Ollama 服务，且设置了 `ENABLE_OLLAMA_API: "false"`。按本教程复现**不需要安装 Ollama、BGE-M3 或 GPU**。如果你需要的是本地 Ollama 版本，需要另外修改模型接入代码，不能直接照搬本教程。

## 0. 你会得到什么

| 组件 | 实际实现 | 作用 |
|---|---|---|
| 终端 RAG | `rag.py` + LangChain + Qwen3 Embedding + Qwen3 Reranker + DeepSeek | 读取 `0*.md`，混合召回、重排、摘录原文、校验引文 |
| 网页入口 | Open WebUI | 普通 DeepSeek 对话和 Knowledge 知识库 |
| 网页向量库 | pgvector + `halfvec(2048)` + HNSW | 存储网页知识库的 4 篇文档分段 |
| 网页知识库 | Open WebUI Knowledge「运维排障」 | 上传文档、检索、重排、带引用回答 |
| 验收脚本 | `test_rag.py`、`evaluate.py`、`check_services.py` | 离线测试、六题验收、服务巡检 |
| 持久化 | Docker 命名卷 | 保存管理员、对话、知识库和 pgvector 数据 |

模型分工：

| 模型 | 用途 |
|---|---|
| `Qwen/Qwen3-Embedding-8B` | 文档与问题向量化；终端 RAG 用 4096 维，网页知识库用 2048 维 |
| `Qwen/Qwen3-Reranker-8B` | 对召回候选重排 |
| DeepSeek（终端 `deepseek-chat`，网页 `deepseek-flash`） | 终端原文摘录与网页对话 |

本项目使用 Dify 的知识库流程作为参考，但**不需要安装或启动 Dify**。

## 1. 准备资源

### 1.1 虚拟机

最低建议：

- Linux x86_64 虚拟机，2 vCPU、4 GB 内存、20 GB 磁盘可用空间。
- 本次实测为 2 vCPU、7.6 GiB 内存、约 40 GB 数据盘容量。
- 可以访问 `api.deepseek.com` 和 `api.siliconflow.cn`。
- 虚拟机内有桌面环境和浏览器，在虚拟机内访问 `http://<VM_IP>:3000`。
- 不需要 GPU；所有模型推理均由 API 完成。

完整的最低配置与实测环境对照表见文末。

下面以 **Ubuntu Desktop 24.04 LTS** 为例。如果使用现有的 CentOS 7.9 测试虚拟机，Docker 和 Python 通常已经安装，可以跳过安装步骤，直接执行第 2 步；CentOS 7 已停止维护，不建议作为新环境。

如果虚拟机只有命令行、没有桌面环境和浏览器，终端 RAG、知识库脚本和 API 巡检仍可全部运行，但网页界面无法在虚拟机内部打开。要在纯命令行系统里完整完成网页部分，需要先安装桌面环境和浏览器。

### 1.2 安装基础软件

在 Ubuntu 上先安装 Git、OpenSSL、Python 3 和 venv：

```bash
sudo apt update
sudo apt install -y git curl openssl nano python3 python3-venv python3-pip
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

### 1.3 准备两个 API Key

本项目使用两个模型服务，需要分别注册账号并创建 API Key：

1. **DeepSeek**：用于终端摘录和网页对话，模型为 `deepseek-chat`（真实接口可能返回 `deepseek-flash`）。
2. **SiliconFlow**：用于 Qwen3 Embedding 和 Qwen3 Reranker，模型为 `Qwen/Qwen3-Embedding-8B` 和 `Qwen/Qwen3-Reranker-8B`。

创建 Key 后不要把它贴到聊天、README 或 Git 中。教程后面会统一写入 `.env`。

> 公网 API 会把问题、候选文档和相关上下文发送给对应服务商。不要拿未脱敏的生产资料做实验；生产使用前先确认合规要求。

## 2. 获取项目

把仓库克隆到一个**名为 `rag-lab`** 的目录。目录名会影响 Docker Compose 的项目名和卷名，本项目现有的数据卷是 `rag-lab_knowledge` 和 `rag-lab_pgvector`：

```bash
cd ~
git clone https://github.com/aggresgesn-wq/ops-rag-assistant.git rag-lab
cd rag-lab
ls -1
```

你应该看到这些主要文件：

```text
rag.py
evaluate.py
test_rag.py
check_services.py
setup_knowledge_base.py
compose.yaml
README.md
ACCEPTANCE.md
.env.example
01-docker-network.md
02-openwebui-access.md
03-pgvector-embedding.md
04-persistence-rebuild.md
```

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
cp .env.example .env
chmod 600 .env
nano .env
```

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

# 首次启动创建的 Open WebUI 管理员
WEBUI_ADMIN_EMAIL=admin@example.com
WEBUI_ADMIN_PASSWORD=换成一个强密码
WEBUI_ADMIN_NAME=Admin
```

几个容易踩坑的点：

- `WEBUI_URL` 必须和虚拟机内浏览器地址栏的**协议、主机、端口**完全一致。本教程统一使用 `http://<VM_IP>:3000`。
- `WEBUI_ADMIN_EMAIL` 建议使用合法邮箱格式，`WEBUI_ADMIN_PASSWORD` 使用强密码。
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

本项目使用两个官方镜像，不需要自己编写 Dockerfile。Docker 相关文件和目录如下：

| 文件/对象 | 是否由 Docker 使用 | 说明 |
|---|---|---|
| `compose.yaml` | 是 | 定义 Open WebUI 和 pgvector 两个服务、端口、网络和命名卷 |
| `.env` | 是 | Compose 变量来源，保存 API Key、pgvector 密码、管理员账号和 `WEBUI_URL` |
| `.env.example` | 否 | `.env` 的模板，不含真实密钥 |
| `requirements.txt` | 否，Linux Python 使用 | 终端 RAG 和巡检脚本的 Python 依赖 |
| `Dockerfile` | 无 | 本项目没有自定义 Dockerfile；两个服务直接使用官方镜像 |
| `rag.py`、`evaluate.py`、`test_rag.py`、`check_services.py`、`setup_knowledge_base.py` | 否 | 在 Linux 虚拟机的 `.venv` 中执行，不在 Open WebUI 容器内执行 |
| `knowledge` 命名卷 | 是 | 运行时自动创建，挂载到 Open WebUI 的 `/app/backend/data` |
| `pgvector` 命名卷 | 是 | 运行时自动创建，挂载到 pgvector 的 `/var/lib/postgresql/data` |

Docker 容器内部的数据目录：

- Open WebUI 容器：`/app/backend/data`，保存 `webui.db`、管理员、对话、知识库元数据和 RAG 配置；对应 `rag-lab_knowledge` 卷。
- pgvector 容器：`/var/lib/postgresql/data`，保存 PostgreSQL 数据、`document_chunk` 表和 HNSW 索引；对应 `rag-lab_pgvector` 卷。

这些运行时文件由容器和 Docker 自动创建，不需要手工写入宿主机目录。

### 4.2 `compose.yaml` 完整内容

仓库中已有的 `compose.yaml` 内容如下。如果你从空目录手工重建 Docker 配置，可以把下面内容完整写入 `compose.yaml`；需要保留缩进和两处 `${...}` 变量引用：

```yaml
services:
  open-webui:
    image: ghcr.io/open-webui/open-webui:main-slim
    restart: unless-stopped
    depends_on:
      pgvector:
        condition: service_healthy
    environment:
      OPENAI_API_BASE_URL: ${DEEPSEEK_BASE_URL}/v1
      OPENAI_API_KEY: ${DEEPSEEK_API_KEY}
      OPENAI_API_BASE_URLS: ${DEEPSEEK_BASE_URL}/v1
      OPENAI_API_KEYS: ${DEEPSEEK_API_KEY}
      ENABLE_OPENAI_API: "true"
      ENABLE_OLLAMA_API: "false"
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
```

`compose.yaml` 中各个变量的值来自 `.env`，不要把 API Key 或真实密码直接写进 `compose.yaml`。`compose.yaml` 和 `.env` 必须放在同一个项目目录（本教程为 `~/rag-lab`）；`.env` 的完整字段和填写要求见第 3.2 节。

### 4.3 为什么没有 Dockerfile

本项目没有自定义 `Dockerfile`，因为：

- Open WebUI 使用官方镜像 `ghcr.io/open-webui/open-webui:main-slim`，镜像中包含 Python 后端和 Open WebUI 前端；
- pgvector 使用官方镜像 `pgvector/pgvector:pg16`，镜像中包含 PostgreSQL 16 和 `vector` 扩展；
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

预期会启动两个容器：

- `rag-lab-open-webui-1`：Open WebUI 网页端和 Knowledge；
- `rag-lab-pgvector-1`：pgvector 数据库。

等待 `docker compose ps` 中两个容器都显示 `healthy`。首次启动 Open WebUI 可能需要更长时间，这是正常的。

检查 Open WebUI 健康状态：

```bash
curl -fsS http://<VM_IP>:3000/health
docker compose logs --tail 50 open-webui
```

健康接口应返回：

```json
{"status":true}
```

如果日志显示正在创建管理员、加载数据库或连接向量库，稍等再查。`pgvector` 的 5432 端口只存在于 Docker 内部网络，不需要映射到宿主机。

## 5. 在 Linux 虚拟机中运行 Python

### 5.1 Python 在哪里执行

本项目的 Python 部分必须在 **Linux 虚拟机内部**执行，不是在 Windows 上执行，也不在 Open WebUI 容器里执行：

- `rag.py`：终端 RAG 问答；
- `evaluate.py`：六题验收；
- `test_rag.py`：离线测试；
- `check_services.py`：网页知识库、DeepSeek 和 Qwen3 巡检；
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

`check_services.py` 通过会用 DeepSeek、SiliconFlow 和网页知识库各做一次真实调用，预期输出类似：

```text
Open WebUI 健康检查通过
Open WebUI 网页知识库检索通过：01-docker-network.md
DeepSeek 对话通过：deepseek-flash -> OK
Qwen3 Embedding 通过：维度 4096
Qwen3 Rerank 通过：最高分 0.999...
Open WebUI、网页知识库、DeepSeek、Qwen3 Embedding、Qwen3 Rerank 均通过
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

## 8. 验证网页端知识库

在虚拟机内部打开浏览器，访问 `http://<VM_IP>:3000`，用 `.env` 中的管理员账号登录。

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
- Open WebUI 和 pgvector 两个命名卷。

在本项目的实测中，重建后 `setup_knowledge_base.py --prune` 会跳过全部四个文件，`check_services.py` 仍能检索命中 `01-docker-network.md`。

### 9.2 停止与彻底清理

```bash
# 停止服务，保留数据
docker compose stop

# 删除容器，保留命名卷
docker compose down

# 删除容器和所有持久化数据，谨慎
docker compose down -v
```

`docker compose down -v` 会删除知识库、对话、管理员和向量数据。除非已经有备份，否则不要执行。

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
- 本教程固定使用虚拟机内的 `http://<VM_IP>:3000`，无需向虚拟机外部开放端口。
- 知识文档中不要写入密码、API Key、kubeconfig、真实内网 IP 或其他敏感信息。
- 本项目会调用 DeepSeek 和 SiliconFlow 的付费 API；第一次运行前确认账号余额、免费额度和速率限制。
- 生产环境需要考虑数据合规、API 成本、备份、登录审计和反向代理。
- `resources` 内存占用不高，但本教程没有做并发压测，不能据此宣称生产容量。

## 13. 复现完成检查清单

- [ ] `docker compose ps` 显示 Open WebUI 和 pgvector 都是 healthy。
- [ ] `curl http://<VM_IP>:3000/health` 返回 `{"status":true}`。
- [ ] `python setup_knowledge_base.py --prune` 显示知识库文件数为 4。
- [ ] `python check_services.py` 返回 0，并输出“Open WebUI、网页知识库、DeepSeek、Qwen3 Embedding、Qwen3 Rerank 均通过”。
- [ ] `python test_rag.py` 输出 `4 lexical + 2 citation + 4 interface checks passed`。
- [ ] 网页端能打开「运维排障」知识库，看到 4 个文件。
- [ ] 网页端提问“Open WebUI 模型列表为空……”能返回带引用的回答。
- [ ] 网页端提问“生产集群有多少个节点？”返回“资料不足”。
- [ ] 容器强制重建后，知识库和对话仍然存在。

完成以上检查后，你就复现了仓库当前 API 模型版的完整运行环境。

## 附：版本与依赖说明

- 本教程验证时 Open WebUI 版本为 v0.14.3（`main-slim`）。
- 本教程验证时 pgvector 使用 `pgvector/pgvector:pg16`，PostgreSQL 16，`vector` 扩展 1.0.0。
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

### 最低运行要求

| 项目 | 最低要求 |
|---|---|
| 虚拟机 | Linux x86_64；推荐 Ubuntu Desktop 22.04/24.04 或带桌面环境的 Linux；CentOS 7.9 功能已验证 |
| CPU | 2 vCPU |
| 内存 | 4 GB RAM（建议 8 GB） |
| 磁盘 | 20 GB 可用空间（建议 40 GB） |
| GPU | 不需要 |
| 桌面和浏览器 | 虚拟机内有桌面环境和 Chrome/Edge/Firefox；纯命令行只能完成终端和脚本部分 |
| Docker | Docker Engine 24+、Docker Compose v2 |
| Python | 3.12 |
| 网络 | 能访问 `api.deepseek.com` 和 `api.siliconflow.cn`；虚拟机内使用 `http://<VM_IP>:3000` |
| API | DeepSeek 与 SiliconFlow 的 API Key |
| 其他 | 不需要 Ollama、本地大模型、Dify 或 Kubernetes |

实测时这台 7.6 GiB 内存的虚拟机还同时运行了 Dify；本项目自身 Open WebUI 常驻约 237 MiB、pgvector 约 25 MiB，因此单独复现时 4 GB 内存的 Linux 虚拟机即可满足要求。无需 GPU，模型推理全部通过 API 完成。
