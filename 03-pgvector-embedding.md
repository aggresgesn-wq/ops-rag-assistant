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
