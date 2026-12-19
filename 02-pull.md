# Jenkins 能推送但 Pod 无法拉取私有镜像
Jenkins 的 acr-credentials 用于流水线登录和推送。集群拉取需要单独配置。先查看 Pod 事件，若提示未授权，检查对应命名空间中的 docker-registry 类型 Secret，核对 Deployment 中 imagePullSecrets 的名称及仓库域名。重新检查 Pod 事件和就绪状态。不要将密码写入知识库。

来源 https://github.com/aggresgesn-wq/jenkins-cicd-k8s-containerd