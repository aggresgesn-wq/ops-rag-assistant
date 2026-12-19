# Jenkins 成功但页面没有变化
检查发布阶段有无实际执行部署命令。构建 #11 与 #53 的部署阶段为占位输出，成功状态不能证明应用已更新。对比目标命名空间中 Deployment 的镜像标签与预期提交号，检查滚动更新状态，再访问服务验证。

来源 https://github.com/aggresgesn-wq/jenkins-cicd-k8s-containerd