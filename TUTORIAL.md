# 运维故障问答系统复现教程（LCEL + DeepSeek API + Ollama 本地聊天版）

本教程已在当前 CentOS 7.9 虚拟机实际执行；旧版纯 API 方案仅归档用于历史追溯。

## 1. 环境与配置

建议 Linux x86_64、Docker Engine / Compose v2、至少 8 GB 内存与 30 GB 可用磁盘。主 RAG 链使用 DeepSeek API 生成、Qwen3 API 嵌入和重排；Ollama 的 `deepseek-r1:1.5b` 仅用于 Open WebUI 本地聊天，CPU 推理较慢。首次拉取镜像、模型及访问 API 时需要联网。无需安装 Jenkins 或 Kubernetes。

```bash
cp .env.example .env
chmod 600 .env
```

填写 `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`、`SILICONFLOW_API_KEY`、`PGVECTOR_PASSWORD`、`WEBUI_ADMIN_PASSWORD`、`RAG_API_KEY`。浏览器直连需要把 `WEBUI_URL` 和 `OPENWEBUI_URL` 设为 `http://<VM_IP>:3000`，`OLLAMA_BASE_URL` 设为 `http://<VM_IP>:11434`，并保持 `WEBUI_BIND_ADDRESS=0.0.0.0`、`OLLAMA_BIND_ADDRESS=0.0.0.0`；`<VM_IP>` 替换为实际虚拟机 IP。内部令牌和密码请使用不同强随机值；不提交 `.env`。`OLLAMA_MODEL` 默认为 `deepseek-r1:1.5b`。改用 7B 时同步拉取相同标签。DeepSeek、SiliconFlow 会接收问题及文档内容，知识库必须脱敏。

## 2. 拉取与启动

```bash
docker compose config -q
docker compose up -d --build
docker compose ps
docker compose exec ollama ollama pull deepseek-r1:1.5b
docker compose exec ollama ollama list
```

检查 `ollama`、`rag-api`、`open-webui`、`pgvector` 状态。`rag-api` 的 `/health` 只说明进程可达，不能证明 DeepSeek API、Qwen3 API 或本地模型可用。需执行第 5 节的真实问答和巡检；本地 Ollama 模型只用于 Open WebUI 普通聊天，不参与 `ops-rag` 的生成。

> 如果 `ollama pull` 报 `redirect target not allowed: ... resolves to non-public 198.18.x.x`，说明虚拟机 DNS 返回的是代理的 Fake-IP。需要让 Ollama 使用代理，或把模型 registry/CDN 解析到真实公网 IP；本实验虚拟机在环境特定的 `compose.override.yaml` 中固定了真实 IP，这个覆盖文件不应提交到公共仓库。普通公网 DNS 环境不需要该处理。

WebUI 和 Ollama 默认监听所有网卡，浏览器直接访问 `http://<VM_IP>:3000`；`<VM_IP>` 替换为实际虚拟机 IP。若系统启用了 firewalld，需要放行端口：

```bash
firewall-cmd --permanent --add-port=3000/tcp --add-port=11434/tcp
firewall-cmd --reload
```

若升级旧版 Open WebUI，原持久化设置可能覆盖环境变量：管理员设置 → Connections 中核对 Ollama 为 `http://ollama:11434`，OpenAI 兼容连接为 `http://rag-api:8000/v1`、令牌为 `RAG_API_KEY`，并确认数据库中 `webui.url` 与浏览器访问地址一致；移除旧版 Open WebUI 中直接连接 DeepSeek 云端 API 的条目（DeepSeek API 现在由 rag-api 内部调用）。不要删除数据卷。

## 3. 终端 LangChain 核心链

```bash
docker compose run --rm --build rag-cli rag.py "test:2c14dbc 有多少层？"
docker compose run --rm rag-cli rag.py "生产集群有多少个节点？"
docker compose run --rm rag-cli rag.py --graph
```

第一题预期含 `13 层 [05-acr.md]`（允许完整原句），第二题预期 `资料不足`。`--graph` 由真实 Runnable 对象生成 Mermaid 链图。检索分数和拒答原因写到终端；高分但无答案时由模型拒答或引文校验拦截。

## 4. 网页使用同一条链

选择 Open WebUI 中的 `ops-rag` 模型，不额外挂载知识库。浏览器 → Open WebUI → 内部 API → `run_rag()` → LCEL → DeepSeek API，回答附文件名。该模型当前是单轮问答，读取最后一条用户问题，流式协议在完成引文校验后一次性返回，不是真正逐 token 流式输出。

直接选择 `deepseek-r1:1.5b` 是 Ollama 本地聊天入口，与 `ops-rag` 主链相互独立；可选使用原生 Knowledge 测试 pgvector 的独立 RAG。不要将本地模型或原生 Knowledge 的结果混同主链验收。

在宿主 Python 3.12 虚拟环境中运行可选原生知识库初始化及全量巡检：

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python setup_knowledge_base.py
python check_services.py
```

本次已生成 `requirements.lock`，Docker 镜像通过该锁安装依赖；宿主 Python 环境仍使用 `requirements.txt`。旧锁位于归档，不适用于新版。

## 5. 测试与持久化

```bash
docker compose run --rm rag-cli test_rag.py
docker compose run --rm rag-cli test_chain.py
docker compose run --rm rag-cli evaluate.py
```

评测 CSV 保存到 `reports/`，逐项人工检查关键事实。`test_chain.py` 使用假检索、重排与生成组件运行真正的 LangChain Runnable 图和 FastAPI，不依赖外网；真实推理仍必须单独验证。

重建前确认 `models`（Ollama）、`knowledge`（WebUI）、`pgvector`（数据库）命名卷，备份重要数据。只在实验环境重建并复测模型、网页对话与知识库：

```bash
docker compose up -d --force-recreate
docker compose exec ollama ollama list
docker compose ps
```

勿执行 `docker compose down -v`，避免删除模型、账号和知识数据。知识文档修改后重新构建 rag-api / rag-cli，旧原生知识库同名文件需要手动重新上传与索引；`setup_knowledge_base.py` 跳过同名文档，不会自动更新文件内容。
