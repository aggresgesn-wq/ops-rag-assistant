from rag import DOCS, guard, lexical, normalize_content, parse_rerank_response

# Four keyword-retrieval checks retained from the original experiment.
for q, expected in [
    ("ACR 镜像大小为空", "01"),
    ("test:2c14dbc 有多少层", "01"),
    ("Pod 无法拉取私有镜像", "02"),
    ("Jenkins 构建 #53 成功但页面没有变化", "03"),
]:
    key = max(DOCS, key=lambda name: lexical(q, DOCS[name]))
    print(q, key)
    assert key.startswith(expected)

# Two citation-guard checks.
assert guard("生产集群有 999 个节点", "03-jenkins.md") == "资料不足"
assert guard("该数值只适用于此标签。", "01-acr.md").endswith("[01-acr.md]")

# Four offline interface tests: rerank parsing (2) and chat content normalization (2).
assert parse_rerank_response(
    {"results": [{"index": 1, "relevance_score": 0.2}, {"index": 0, "relevance_score": 0.9}]},
    ["a.md", "b.md"],
) == [{"name": "a.md", "score": 0.9}, {"name": "b.md", "score": 0.2}]
assert parse_rerank_response(
    {"results": [{"index": 0, "relevance_score": 0.4}]}, ["a.md"]
)[0]["score"] == 0.4
assert normalize_content("  资料不足。 ") == "资料不足。"
assert normalize_content([{"text": "13 层"}, {"text": "。"}]) == "13 层。"

print("4 lexical + 2 citation + 4 interface checks passed")
