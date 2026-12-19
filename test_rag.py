from rag import DOCS, guard, lexical, normalize_content, parse_rerank_response

# Eight keyword-retrieval checks for operations documents.
for q, expected in [
    ("Open WebUI 模型列表为空", "01"),
    ("Invalid request origin", "02"),
    ("halfvec HNSW 超过 4000 维", "03"),
    ("强制重建 命名卷", "04"),
    ("test:2c14dbc 有多少层", "05"),
    ("Pod 拉取私有镜像未授权", "06"),
    ("Jenkins 构建 #53 成功能证明应用已更新吗", "07"),
    ("Ollama 模型未下载如何检查", "08"),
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

print("8 lexical + 2 citation + 4 interface checks passed")
