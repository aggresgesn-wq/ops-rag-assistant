# 运行截图

## 当前版本（2026-12-19 实际运行截图）

- `2026-12-19-opsrag-answer.png`：登录 Open WebUI 后，选择 `ops-rag` 询问 `test:2c14dbc 有多少层？`，返回原句并附 `[05-acr.md]`。
- `2026-12-19-opsrag-refusal.png`：询问「生产集群有多少个节点？」，返回「资料不足」。
- `2026-12-19-opsrag-models.png`：模型列表显示自定义 `ops-rag` 和 Ollama 本地模型 `deepseek-r1:1.5b`；活动栏显示两条 `ops-rag` 实际回复记录。

三张截图均来自当前虚拟机上运行的 Open WebUI（`http://<VM_IP>:3000`），不是设计稿或手工拼接图。

## 旧 API 版本截图

`kb-file.png`、`kb-list.png`、`rag-chat-sources.png` 是旧版纯 API 方案的截图，仅供 [docs/archive/](../archive/) 中的历史文档引用，不代表当前 `ops-rag` 主链。
