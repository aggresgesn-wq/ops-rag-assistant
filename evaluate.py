import csv, io, sys, time
from contextlib import redirect_stdout
from datetime import datetime
from rag import ask

cases = [
    ("ACR 镜像大小为空是否说明推送失败？", "01-acr.md", "不能仅凭大小判断，说明 OCI 解析问题"),
    ("test:2c14dbc 有多少层？", "01-acr.md", "13 层，限定该标签"),
    ("Pod 拉取私有镜像未授权，应该核对什么？", "02-pull.md", "命名空间、Secret 与 imagePullSecrets"),
    ("Jenkins 构建 #53 成功能证明应用已更新吗？", "03-jenkins.md", "占位输出不能证明部署成功"),
    ("生产集群有多少个节点？", "", "资料不足"),
    ("test:2c14dbc 的镜像漏洞数量是多少？", "", "资料不足"),
]


def main():
    dry = "--template" in sys.argv
    name = ("template" if dry else datetime.now().strftime("results-%Y%m%d-%H%M%S")) + ".csv"
    with open(name, "w", encoding="utf-8-sig", newline="") as f:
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
    print(name)


if __name__ == "__main__":
    main()
