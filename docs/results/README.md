# 实测结果原始记录

采集日期：2026-12-19（Asia/Shanghai）。  
环境：CentOS 7.9、2 vCPU / 7.6 GiB、无 GPU、Docker 26.1.4 / Docker Compose v2.27.1。

这些文件由虚拟机中实际运行的命令生成，不是手工填写的示例：

| 文件 | 生成方式 |
|---|---|
| `check-services-20261219.txt` | `.venv/bin/python check_services.py` |
| `test-rag-20261219.txt` | `docker compose run --rm rag-cli test_rag.py` |
| `test-chain-20261219.txt` | `docker compose run --rm rag-cli test_chain.py` |
| `runtime-20261219.txt` | `docker compose ps` + `docker compose exec -T ollama ollama list` |
| `evaluate-20261219.csv` | `docker compose run --rm rag-cli evaluate.py`，复制自 `/reports/results-20261219-124304.csv` |

`evaluate-20261219.csv` 中“来源或拒答检查”均为“符合”：7 道有依据题命中期望文件并附来源，2 道无依据题返回“资料不足”。更完整的环境、强制重建和浏览器 Origin 验收见根目录 [ACCEPTANCE.md](../../ACCEPTANCE.md)。

本目录只保存验收记录；模型实际回答会随模型版本和检索结果变化，复现时应重新运行命令。
