# Open WebUI 模型列表为空：Docker DNS 与 NAT 故障

## 现象

Open WebUI 页面可以打开，但模型下拉列表为空，模型列表 API 也返回空数组。查看 Open WebUI 容器日志，可以看到域名解析失败和无法连接 DeepSeek 的报错：

```text
Temporary failure in name resolution
Cannot connect to host api.deepseek.com:443
```

## 原因

本机为 CentOS 7，原先启用了 firewalld。停止 firewalld 时，如果仍使用默认的退出清理行为，firewalld 会清空 iptables 规则，其中也包括 Docker 创建的 NAT 链。Docker 容器因此失去外网访问和 DNS 解析能力，Open WebUI 无法访问 DeepSeek，模型列表随之为空。执行 Docker 相关操作时还可能看到：

```text
iptables: No chain/target/match by that name
```

## 处理方法

处理方式是：把 `/etc/firewalld/firewalld.conf` 的 `CleanupOnExit` 设为 `no`，再执行 `systemctl restart docker` 重建 Docker NAT 链，最后刷新 Open WebUI 的模型列表。

具体步骤：

1. 编辑 `/etc/firewalld/firewalld.conf`，设置 `CleanupOnExit=no`，避免 firewalld 退出时清理 Docker 的规则。
2. 执行 `systemctl restart docker`，由 Docker 重新创建缺失的 NAT 链。
3. 执行 `docker compose ps`，确认 Open WebUI 和 pgvector 恢复 healthy。
4. 确认容器内可以解析 `api.deepseek.com`，再刷新 Open WebUI 模型列表或调用模型列表 API。

不要先删除聊天数据库或重建 Open WebUI 容器；这次故障点在 Docker 的网络与 DNS，而不是 Open WebUI 数据。

## 验证

- 容器日志中不再出现 `Temporary failure in name resolution`。
- 容器内可以解析 `api.deepseek.com`，DeepSeek API 调用成功。
- Open WebUI 模型列表重新包含 `deepseek-flash` 和 `deepseek-v4-pro`。
- 如果使用 `docker compose logs --tail 50 open-webui` 复查，应不再出现无法连接模型服务的异常。

## 预防

如果宿主机以后仍可能停止 firewalld，应提前把 `CleanupOnExit` 设为 `no`。如果已经停止 firewalld 并发现容器网络异常，可以重启 Docker 重建 NAT 链，再执行 `docker compose up -d` 恢复服务。
