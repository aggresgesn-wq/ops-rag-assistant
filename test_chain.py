"""Network-free tests of the real LangChain graph and web adapter (dependencies required)."""
import os
import unittest
from unittest.mock import patch

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from fastapi.testclient import TestClient
from rag import DOCS, build_chain
from rag_api import app

SOURCE = "05-acr.md"
QUOTE = "该数值只适用于此标签。"


class ChainTests(unittest.TestCase):
    def graph(self, score=0.95, output=QUOTE):
        self.visited = []

        def recall(question, k):
            self.visited.append("recall")
            return [{"name": SOURCE, "hybrid": 0.8}]

        def rerank(question, candidates):
            self.visited.append("rerank")
            return [{"name": SOURCE, "score": score}]

        def generate(prompt):
            self.visited.append("generate")
            assert DOCS[SOURCE] in prompt.to_string()
            return AIMessage(content=output)

        return build_chain(threshold=0.45, retriever=recall, reranker=rerank,
                           model=RunnableLambda(generate))

    def test_verified_excerpt(self):
        result = self.graph().invoke("Which tag does this apply to?")
        self.assertEqual(result["answer"], f"{QUOTE} [{SOURCE}]")
        self.assertEqual(result["source"], SOURCE)
        self.assertEqual(self.visited, ["recall", "rerank", "generate"])

    def test_low_score_skips_ollama(self):
        result = self.graph(score=0.1).invoke("Unknown question")
        self.assertEqual(result["reason"], "low_relevance")
        self.assertIsNone(result["source"])
        self.assertEqual(self.visited, ["recall", "rerank"])

    def test_hallucination_rejected(self):
        result = self.graph(output="There are 999 nodes in production.").invoke("Question")
        self.assertEqual(result["reason"], "no_verified_excerpt")
        self.assertIsNone(result["source"])

    def test_graph_inspectable(self):
        self.assertIn("graph", self.graph().get_graph().draw_mermaid())

    def test_api_uses_chain(self):
        client = TestClient(app)
        headers = {"Authorization": "Bearer test-key"}
        payload = {"model": "ops-rag", "messages": [{"role": "user", "content": "question"}]}
        with patch.dict(os.environ, {"RAG_API_KEY": "test-key"}), patch("rag_api.run_rag", return_value={"answer": "validated source"}) as run:
            self.assertEqual(client.get("/v1/models").status_code, 401)
            self.assertEqual(client.get("/v1/models", headers=headers).json()["data"][0]["id"], "ops-rag")
            self.assertEqual(client.post("/v1/chat/completions", headers=headers, json=payload).json()["choices"][0]["message"]["content"], "validated source")
            run.assert_called_with("question")
            payload["stream"] = True
            response = client.post("/v1/chat/completions", headers=headers, json=payload)
            self.assertIn("data: [DONE]", response.text)
            self.assertIn("validated source", response.text)

    def test_upstream_failure_is_not_refusal(self):
        with patch.dict(os.environ, {"RAG_API_KEY": "test-key"}), patch("rag_api.run_rag", side_effect=RuntimeError("upstream failed")):
            response = TestClient(app).post("/v1/chat/completions", headers={"Authorization": "Bearer test-key"}, json={"messages": [{"role": "user", "content": "question"}]})
            self.assertEqual(response.status_code, 502)


if __name__ == "__main__":
    unittest.main()
