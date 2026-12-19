# ACR 已收到镜像但大小与分层为空
先核对仓库名称及标签。此项目中，ACR 个人版控制台对 OCI manifest 解析不完整，不能仅凭大小为空认定推送失败。改用 Docker V2 manifest 重新推送后，测试镜像 test:2c14dbc 显示 543.716 MB，共 13 层。该数值只适用于此标签。

来源 https://github.com/aggresgesn-wq/jenkins-cicd-k8s-containerd