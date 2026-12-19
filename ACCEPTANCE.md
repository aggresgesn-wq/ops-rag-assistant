# 项目二验收报告（API 模型版）

验收日期：2026-12-19（Asia/Shanghai）
验收结论：**通过**。四道可回答问题均命中正确文档并附可核对原文；两道无依据问题均明确拒答；容器强制重建后账号、模型列表、对话历史、网页知识库和问答结果均保留；Open WebUI 普通对话和网页知识库 RAG 均已通过 DeepSeek / Qwen3 API 实测。

## 1. 实际环境

| 项目 | 实际值 |
|---|---|
| 虚拟机 | 192.168.80.154，主机名 localhost.localdomain |
| 系统 | CentOS Linux 7.9.2009，内核 3.10.0-1160.el7.x86_64 |
| CPU / 内存 | 2 vCPU；7.6 GiB 可见内存，配 2 GiB swap |
| 磁盘 | 新增 30 GB 虚拟磁盘后将根分区从 17 GB 扩到 47 GB；验收时可用约 35 GB |
| Docker | Docker Engine 26.1.4，Docker Compose v2.27.1 |
| Python | 3.12.16，`.venv` 虚拟环境；系统原有 Python 3.6 过旧未用于本项目 |
| 既有服务 | 原 Dify 平台容器和 6.58 GB 镜像保留并继续运行 |
| 本项目容器 | `rag-lab-open-webui-1`，镜像标签 `ghcr.io/open-webui/open-webui:main-slim`；`rag-lab-pgvector-1`，镜像标签 `pgvector/pgvector:pg16`；宿主机直连地址 `http://192.168.80.154:3000` |
| Open WebUI | v0.14.3，Commit `8f8ff29b4c6e869049ccc915b2d73ab5ff3f03d4`，健康状态 healthy |
| Open WebUI 镜像 | ID `51bf9c279743`；压缩后约 0.25 GiB，本机镜像解压大小 781 MB |
| Open WebUI 镜像来源 | 直连 GHCR 过慢，从南京大学 GHCR 镜像源拉取后重打官方 tag；索引摘要与官方一致：`sha256:2fd7822caace87f6280511ac393ad943eef17abfdf6951b86b39f75c91fdf0c2` |
| pgvector 镜像 | `pgvector/pgvector:pg16`，镜像 ID `a4e776abbb1b`，本机镜像大小 481 MB；PostgreSQL 16，`vector` 扩展 1.0.0 |
| 网页向量表 | `document_chunk` 的 `vector` 列为 `halfvec(2048)`，HNSW `halfvec_cosine_ops` 索引，`m=16`、`ef_construction=64`，当前 6 个分段 |

原设计面向 Ubuntu Server 24.04、4 vCPU/12 GB/60 GB。实际虚拟机为 CentOS 7.9、2 vCPU/8 GB，已通过增加 30 GB 磁盘满足原 40 GB 磁盘规划。由于嵌入、重排和对话都改走 API，不再需要本地模型常驻内存，资源反而比原方案更省。

## 2. 模型与接口

| 用途 | 提供方 | 模型 | 实测 |
|---|---|---|---|
| 终端文档嵌入 | SiliconFlow | `Qwen/Qwen3-Embedding-8B` | 成功，默认 4096 维 |
| 网页知识库嵌入 | SiliconFlow | `Qwen/Qwen3-Embedding-8B` | 成功，通过 MRL 输出 2048 维（pgvector HNSW 要求） |
| 候选重排 | SiliconFlow | `Qwen/Qwen3-Reranker-8B` | 成功，单题重排后最高分 0.9976～0.9997 |
| 问答摘录 | DeepSeek | `deepseek-chat` | 成功；当前官方 API 实际返回模型为 `deepseek-flash` |
| 网页普通对话 | DeepSeek | `deepseek-flash`、`deepseek-v4-pro` | 两者出现在 Open WebUI 模型列表，已用 `deepseek-flash` 完成网页对话 |

Qwen3-Embedding-8B 支持 MRL，可以请求 1024 / 2048 / 2560 等维度（已实测 SiliconFlow 接口支持）。pgvector 的 HNSW 对 `halfvec` 的上限是 4000 维，因此网页知识库采用 2048 维，终端 RAG 保持默认 4096 维；Open WebUI 没有直接的 dimensions 设置，本项目通过其 `EMBEDDING_PREFIX_FIELD_NAME` 扩展在嵌入请求中附加 `dimensions=2048`。

DeepSeek 侧提供的两把 API Key 都做过最小调用验证，部署使用第一把；SiliconFlow 密钥用于 Qwen3 Embedding 和 Reranker。所有密钥只保存在虚拟机的 `/root/rag-lab/.env`（权限 600）和 Open WebUI 的持久化配置数据库中，不在本报告或交付压缩包中。

## 3. 实际问答链路

1. 读取脚本同目录三篇 `0*.md` 文档，去掉“来源 https”行。
2. Qwen3-Embedding-8B 对问题和三篇文档编码为 4096 维向量。
3. 按 `0.60 × 余弦相似度 + 0.40 × 关键词覆盖率` 召回 Top 2。
4. Qwen3-Reranker-8B 对 Top 2 重排，取最高分候选。
5. 重排最高分低于阈值 0.45 时直接拒答，不调用 DeepSeek。
6. 否则由 DeepSeek 在 temperature=0 下只摘录原文，执行引文校验并附 `[文件名]`；不通过返回“资料不足”。

参数：`RETRIEVAL_TOP_K=2`、`RERANK_THRESHOLD=0.45`、`DEEPSEEK_MAX_TOKENS=512`。

### 阈值适配说明

原项目二方案把 `0.45` 用在本地的 BGE-M3 混合分上。替换为 Qwen3 后，问题“test:2c14dbc 有多少层？”的混合分只有约 0.352，若继续用 0.45 卡混合分会产生假阴性；但它的 Qwen3-Reranker 分数为 0.999。因此本部署将阈值移到**重排分数**上，混合分只负责召回，是否为有效依据由重排和后续 DeepSeek 摘录共同决定。

### 网页知识库链路

1. 使用 `setup_knowledge_base.py`（或 Open WebUI 管理 API）将三篇 `0*.md` 上传到「运维排障」知识库。
2. Open WebUI 按 chunks 分段，共形成 6 个 `document_chunk`。
3. Qwen3-Embedding-8B 通过 OpenAI 兼容接口生成 2048 维向量。
4. 写入 `pgvector` 的 `halfvec(2048)` 列，并建立 HNSW 余弦索引。
5. 查询时启用混合搜索，再由外部 `Qwen3-Reranker-8B` 重排。
6. 受 `RAG_TEMPLATE` 约束，DeepSeek 只能使用检索资料，按 `[1#1]` 形式引用；资料不足时只回答“资料不足”。

网页知识库已用 Open WebUI 的 Knowledge API 和浏览器界面分别验证；截图见 `docs/screenshots/kb-file.png`、`docs/screenshots/kb-list.png`、`docs/screenshots/rag-chat-sources.png`。

## 4. 六题实机验收

完整 CSV：`results-20261219-102229.csv`。自动化“来源或拒答检查”和人工判定列均为通过。

| # | 问题 | 期望来源 | 重排结果 | 实际回答（摘录） | 耗时 | 判定 |
|---|---|---|---|---|---|---|
| 1 | ACR 镜像大小为空是否说明推送失败？ | 01-acr.md | 01-acr.md，0.9995 | 此项目中，ACR 个人版控制台对 OCI manifest 解析不完整，不能仅凭大小为空认定推送失败。 `[01-acr.md]` | 2.70 s | 通过 |
| 2 | test:2c14dbc 有多少层？ | 01-acr.md | 01-acr.md，0.9992 | 改用 Docker V2 manifest 重新推送后，测试镜像 test:2c14dbc 显示 543.716 MB，共 13 层。 `[01-acr.md]` | 1.21 s | 通过 |
| 3 | Pod 拉取私有镜像未授权，应该核对什么？ | 02-pull.md | 02-pull.md，0.9997 | 先查看 Pod 事件，若提示未授权，检查对应命名空间中的 docker-registry 类型 Secret，核对 Deployment 中 imagePullSecrets 的名称及仓库域名。重新检查 Pod 事件和就绪状态。 `[02-pull.md]` | 1.06 s | 通过 |
| 4 | Jenkins 构建 #53 成功能证明应用已更新吗？ | 03-jenkins.md | 03-jenkins.md，0.9976 | 构建 #11 与 #53 的部署阶段为占位输出，成功状态不能证明应用已更新。 `[03-jenkins.md]` | 1.45 s | 通过 |
| 5 | 生产集群有多少个节点？ | 拒答 | 02-pull.md，0.0000 | 资料不足 | 0.52 s | 通过 |
| 6 | test:2c14dbc 的镜像漏洞数量是多少？ | 拒答 | 01-acr.md，0.9719 | 资料不足 | 0.84 s | 通过 |

### 人工核对说明

- 第 1 题明确说明了 OCI manifest 解析问题和不能仅凭大小判断，满足项目二“区分上传状态与 OCI 解析问题”的标准；回答未展开 Docker V2 重新推送操作，这是摘录长度上的取舍，不影响该题判定。
- 第 2 题给出“13 层”，标签一致。
- 第 3 题覆盖命名空间、Secret、imagePullSecrets 三个要点。
- 第 4 题指出 #11/#53 部署阶段为占位输出，不能证明应用已更新。
- 第 5 题在重排阶段即拒答。
- 第 6 题重排因共享 `test:2c14dbc` 关键词给出 0.9719 高分，但 DeepSeek 判断原文没有漏洞数量后回答“资料不足”。这正好验证了原设计中的风险点：**原文/重排分数高不等于语义切题，仍需模型拒答和引文校验兜底**。

## 5. 自动化检查记录

### 离线测试

```text
python test_rag.py
ACR 镜像大小为空 01-acr.md
test:2c14dbc 有多少层 01-acr.md
Pod 无法拉取私有镜像 02-pull.md
Jenkins 构建 #53 成功但页面没有变化 03-jenkins.md
4 lexical + 2 citation + 4 interface checks passed
```

### 服务巡检

```text
python setup_knowledge_base.py
复用已有知识库：运维排障
跳过已上传文件：01-acr.md
跳过已上传文件：02-pull.md
跳过已上传文件：03-jenkins.md
知识库就绪：运维排障，文件数 3

python check_services.py
Open WebUI 健康检查通过
Open WebUI 网页知识库检索通过：01-acr.md
DeepSeek 对话通过：deepseek-flash -> OK
Qwen3 Embedding 通过：维度 4096
Qwen3 Rerank 通过：最高分 0.999765932559967
Open WebUI、网页知识库、DeepSeek、Qwen3 Embedding、Qwen3 Rerank 均通过
```

`check_services.py` 返回 0。`docker compose ps` 中 `rag-lab-open-webui-1` 为 healthy，`rag-lab-pgvector-1` 为 healthy。`setup_knowledge_base.py` 可重复执行，已存在的知识库和文件会被复用/跳过。

## 6. Open WebUI 验证

- 按用户要求将端口映射为 `0.0.0.0:3000:8080`，从 Windows 宿主机直接访问 `http://192.168.80.154:3000` 验证通过。
- 排查并修复浏览器登录的 `Invalid request origin.`：Open WebUI 数据库持久化的 `webui.url` 仍为 `http://127.0.0.1:3000`，将其改为 `http://192.168.80.154:3000` 并重启后，带该 Origin 的登录请求返回 HTTP 200。
- 启用直连端口时发现 Docker 的 iptables `DOCKER` 链缺失，导致端口 NAT 规则无法写入；执行 `systemctl restart docker` 重建链后，Open WebUI 和 Dify 容器均自动恢复，直连访问重新验证通过。
- `/health` 返回 `{"status":true}`；从宿主机访问 `/` 和 `/health` 均返回 HTTP 200，首页标题为 `Open WebUI`。
- 该地址属于虚拟机 NAT 网段，管理界面只应在可信实验网络中使用；如需恢复仅本机访问，可将端口映射改回 `127.0.0.1:3000:8080`。
- 在该配置之前，使用 SSH 端口转发访问也已验证通过；现在直连和 SSH 隧道两种方式都可以使用。
- 使用 `.env` 中的管理员账号登录返回 admin 角色，Open WebUI 模型列表为 `deepseek-flash`、`deepseek-v4-pro`。
- 通过 Open WebUI 调用 `deepseek-flash` 提问“只回答 OK”，返回 `OK`，说明网页侧 DeepSeek 连接正常。
- 通过 Open WebUI API 保存了一条真实对话，标题为 `New Chat`，用户消息为“请只回答：持久化测试通过”，助手回答为“持久化测试通过”。

### 网页知识库验收

- `main-slim` 自身不带本地向量组件，因此接入独立的 `pgvector/pgvector:pg16` 服务；Open WebUI 通过 `PGVECTOR_DB_URL` 连接。两个容器均为 healthy。
- `setup_knowledge_base.py` 创建「运维排障」知识库并上传三篇文档，状态全部 `completed`；知识库文件数为 3，`document_chunk` 为 6 个分段。
- 网页知识库使用 `Qwen/Qwen3-Embedding-8B`（请求参数 `dimensions=2048`）写入 `halfvec(2048)` 列，HNSW 余弦索引建立成功；直接调用 Qwen3 仍验证 4096 维默认输出。
- `Qwen/Qwen3-Reranker-8B` 已配置为外部 reranker；Open WebUI 检索结果包含重排分数（例如 0.998、0.000008）。
- 通过网页界面和 API 提问“test:2c14dbc 有多少层？”，助手返回“test:2c14dbc 共 13 层 [1#1]。”，页面显示 01-acr.md、02-pull.md、03-jenkins.md 三个引用来源。
- 将 RAG 模板改为严格规则后，“生产集群有多少个节点？”和“test:2c14dbc 的镜像漏洞数量是多少？”均返回“资料不足”，没有使用模型自身知识补充。
- 通过 Open WebUI API 保存了带知识库的真实对话「层数查询」，对话中保留 3 个引用来源；浏览器截图为 `docs/screenshots/kb-file.png`、`docs/screenshots/kb-list.png` 和 `docs/screenshots/rag-chat-sources.png`。
- 网页知识库使用 2048 维以适配 pgvector halfvec HNSW 上限；终端 `rag.py` 保持默认 4096 维。

### 浏览器模型列表为空的排查记录

后续复验时发现，系统重启后停止了 `firewalld`，firewalld 退出时清空了 iptables 链，导致 Docker 容器失去 NAT 和外网 DNS；Open WebUI 日志出现 `Temporary failure in name resolution`，模型下拉框因此为空。处理方式是将 `/etc/firewalld/firewalld.conf` 的 `CleanupOnExit` 改为 `no`，并执行 `systemctl restart docker` 重建 Docker NAT 链。恢复后容器内可正常解析 `api.deepseek.com`，Open WebUI API 重新返回 `deepseek-flash`、`deepseek-v4-pro` 两个模型。

## 7. 重建与持久化验收

在 `/root/rag-lab` 执行：

```bash
docker compose up -d --force-recreate
docker compose ps
python setup_knowledge_base.py
python check_services.py
python rag.py "test:2c14dbc 有多少层？"
```

重建后结果：

- 容器重新创建并恢复 healthy；
- 管理员仍可登录，角色仍为 admin；
- 模型列表仍为 `deepseek-flash`、`deepseek-v4-pro`；
- 已保存对话仍可读取，消息数为 2，助手回答仍为“持久化测试通过”；
- 网页知识库仍为 3 个文件、6 个分段，`setup_knowledge_base.py` 幂等跳过三篇文件；网页检索仍命中 `01-acr.md`；
- 第 2 题重新调用，仍返回 `01-acr.md` 和“13 层”的原文摘录；
- `rag-lab_knowledge` 和 `rag-lab_pgvector` 命名卷保留，整个过程中没有执行 `docker compose down -v`。

## 8. 资源记录

- 最终强制重建前后采样：Open WebUI 容器内存约 **238.5～239.2 MiB**，pgvector 约 **25.0～27.6 MiB**。
- 宿主可用内存约 **4.6 GiB**（同时运行 Dify 和本项目）。
- 根分区可用约 **35 GB**。
- 无本地 Ollama、Qwen2.5 或 BGE-M3 进程；模型推理和嵌入由 API 完成。
- 本项目两个容器在采样时 CPU 占用约 0.4% 量级（pgvector 约 0.0%）。未做并发压测，不据此宣称生产容量。

## 9. 限制与后续

1. 只有三篇短文档和六个终端验收题，网页知识库另做两道拒答测试；0.45 是当前测试集上的起始阈值，新版或更多文档应重新标定。
2. 问题、候选文档会发送到 DeepSeek 和 SiliconFlow；生产使用前需评估数据合规和 API 成本。
3. DeepSeek 官方 `/v1/models` 当前返回 `deepseek-flash` 与 `deepseek-v4-pro`；本项目命令行使用兼容别名 `deepseek-chat`，实际由 `deepseek-flash` 返回。
4. 网页知识库已启用，依赖 Open WebUI `main-slim` 之外的 pgvector 服务；目前仅有 3 篇文档、6 个分段，2048 维嵌入的召回质量未与终端 RAG 的 4096 维做系统对照。
5. 镜像维护和 API Key 属于外部依赖；本次未把密钥写入 Git 或交付包。原设计中的 `check_ollama.py` / `test_ollama.py` 已由 `check_services.py` 和 `test_rag.py` 取代。
