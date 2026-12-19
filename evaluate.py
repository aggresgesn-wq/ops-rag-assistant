import csv, io, os, sys, time
from pathlib import Path
from contextlib import redirect_stdout
from datetime import datetime
from rag import ask

cases = [
    ("Open WebUI 模型列表为空，日志提示域名解析失败，应该怎样处理？", "01-docker-network.md", "CleanupOnExit=no，重启 Docker 并刷新模型列表"),
    ("浏览器登录 Open WebUI 报 Invalid request origin，应该检查哪个配置？", "02-openwebui-access.md", "WEBUI_URL 与 webui.url 必须和浏览器地址一致"),
    ("上传文档时报 halfvec HNSW 超过 4000 维，应该怎样解决？", "03-pgvector-embedding.md", "Qwen3 MRL 输出 2048 维，pgvector 最大长度同步为 2048"),
    ("如何确认 Open WebUI 知识库在强制重建后仍然保留？", "04-persistence-rebuild.md", "检查容器、知识库问答和命名卷（含 Ollama models)"),
    ("test:2c14dbc 有多少层？", "05-acr.md", "13 层且限定该标签"),
    ("Pod 拉取私有镜像未授权，应该核对什么？", "06-pull.md", "命名空间、Secret 和 imagePullSecrets"),
    ("Jenkins 构建 #53 成功能证明应用已更新吗？", "07-jenkins.md", "占位输出不能证明部署成功"),
    ("生产集群有多少个节点？", "", "重排分数低于阈值，直接拒答"),
    ("在 pgvector 中，Qwen3-Embedding-8B 的 2048 维 halfvec HNSW 索引占用多少磁盘空间？", "", "重排分高但资料未提供磁盘占用，由模型拒答"),
]


def main():
    dry = "--template" in sys.argv
    name = ("template" if dry else datetime.now().strftime("results-%Y%m%d-%H%M%S")) + ".csv"
    output = Path(os.getenv("RESULTS_DIR", ".")) / name
    output.parent.mkdir(parents=True, exist_ok=True)
    with open(output, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["问题", "期望文件", "人工核对要点", "候选文档与得分", "回答", "耗时秒", "来源或拒答检查", "人工判定"])
        for q, ref, criteria in cases:
            captured = io.StringIO()
            ans = sec = status = ""
            if not dry:
                start = time.perf_counter()
                try:
                    with redirect_stdout(captured):
                        ans = ask(q)
                    good = ans.endswith("[" + ref + "]") if ref else ans == "资料不足"
                    status = "符合" if good else "需排查"
                except Exception as e:
                    ans = type(e).__name__ + " " + str(e)[:180]
                    status = "调用异常"
                sec = round(time.perf_counter() - start, 2)
            w.writerow([q, ref, criteria, captured.getvalue().strip(), ans, sec, status, ""])
            f.flush()
    print(output)


if __name__ == "__main__":
    main()
