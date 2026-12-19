# Open WebUI 登录报 Invalid request origin

## 现象

浏览器在 Open WebUI 登录页提交账号密码时返回 `Invalid request origin.`。命令行直接调用 `/api/v1/auths/signin` 却可能正常，因为它们不一定携带浏览器的 Origin 请求头。

## 原因

Open WebUI 会校验浏览器请求的 Origin 与持久化配置 `webui.url` 是否一致。如果数据库中的 `webui.url` 仍是 `http://127.0.0.1:3000`，而浏览器通过 `http://<VM_IP>:3000` 访问，登录请求就会被拒绝。`webui.url` 属于持久化配置，单独修改 Compose 环境变量不会覆盖数据库中已有的值。

## 处理方法

登录报 Invalid request origin 时，应检查 `.env` 中的 `WEBUI_URL` 和 Open WebUI 数据库中的 `webui.url` 是否与浏览器实际访问地址一致；不一致时，两者都要改成浏览器地址栏中的协议、主机和端口，然后重建 Open WebUI 容器。

具体步骤：

1. 在 `.env` 中设置 `WEBUI_URL` 为实际访问地址，例如通过虚拟机 IP 访问时使用 `http://<VM_IP>:3000`。
2. 确认 Open WebUI 数据库 `config` 表中的 `webui.url` 也等于同一地址。仅修改 `.env` 不会更新已经存在的数据库配置。
3. 执行 `docker compose up -d --force-recreate open-webui`，让 Open WebUI 重新加载配置。
4. 用浏览器登录验证；带正确 Origin 的登录请求应返回成功，而不是 `Invalid request origin.`。

示例地址中必须包含协议、主机和端口，不能把 `127.0.0.1` 与虚拟机访问地址混用。

## 验证

- 浏览器从实际访问地址登录，账号密码校验成功。
- 使用实际地址作为 Origin 调用登录接口返回 HTTP 200。
- 切换回 `127.0.0.1` 或另一个端口时，应同步修改 `WEBUI_URL` 和 `webui.url`，否则该报错会再次出现。

## 与命令行 RAG 的关系

命令行 `rag.py` 直接调用外部 API，不经过 Open WebUI 的浏览器登录，也不经过知识库；因此它不会受到 `webui.url` 校验影响。
