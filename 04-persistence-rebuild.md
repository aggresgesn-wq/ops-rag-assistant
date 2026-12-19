# 容器强制重建与 Open WebUI 知识库持久化

## 背景

使用 `docker compose up -d --force-recreate` 可以重新创建容器并加载新的环境变量或配置。这个操作只重建容器，不会删除命名卷；管理员、模型配置、对话历史、Open WebUI 知识库和 pgvector 向量数据都保存在命名卷中。

确认方法是：强制重建后执行 `docker compose ps`，登录 Open WebUI 检查「运维排障」知识库和带引用的问答仍然存在，并用 `docker volume ls` 确认 `rag-lab_knowledge`、`rag-lab_pgvector` 与 `rag-lab_models` 三个命名卷仍在。

## 持久化内容

本项目有三个关键命名卷：

- `rag-lab_knowledge`：挂载到 Open WebUI 的 `/app/backend/data`，保存 SQLite 数据库 `webui.db`、管理员和账号、模型配置、对话记录、知识库元数据、上传文件及 RAG 模板等。
- `rag-lab_pgvector`：挂载到 pgvector 的 `/var/lib/postgresql/data`，保存 PostgreSQL 数据库和向量索引。
- `rag-lab_models`：挂载到 Ollama 的 `/root/.ollama`，保存本地聊天模型 `deepseek-r1:1.5b`；主 RAG 链使用 DeepSeek API，不依赖该本地模型。

强制重建后，只要这些命名卷仍在，网页知识库、对话和本地聊天模型就应保留。执行 `docker compose down -v` 会删除全部命名卷，同时清空这些数据；一般不要使用 `-v`。

## 验证方法

1. 执行 `docker compose up -d --force-recreate`。
2. 等待容器启动，执行 `docker compose ps`，确认 Open WebUI、pgvector、Ollama 和 rag-api 均正常运行。
3. 重新登录 Open WebUI，确认管理员账号和模型列表仍可用。
4. 打开「工作空间 → 知识库」，确认「运维排障」和已有文件仍在。
5. 重新询问一条知识库问题，确认仍能返回带引用的答案。
6. 用 `docker volume ls` 确认 `rag-lab_knowledge`、`rag-lab_pgvector` 和 `rag-lab_models` 仍然存在。

可以在重建后重新执行 `python setup_knowledge_base.py`。这个脚本是幂等的：已有知识库和同名的已上传文件会被复用或跳过，不会重复创建。

## 备份建议

在修改知识库、升级镜像或改变向量维度前，先备份 Open WebUI 的 SQLite 数据库：

```bash
docker compose cp open-webui:/app/backend/data/webui.db ./webui.db.bak
```

如果要保留 pgvector 数据用于恢复，应在清理或重建 `rag-lab_pgvector` 卷之前另行备份 PostgreSQL 数据。不要用 `docker compose down -v` 作为常规重启方式。
