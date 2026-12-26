# 功能与验证入口

|使用场景|实现入口|如何验证|
|---|---|---|
|对话开发、终端引导、双击启动、工具切换|[开工说明](../开始看这里.md) · [命令入口](../forge/cli.py)|运行列表、任务、状态、换工具|
|多产品、占位目录改名、独立台账和历史|[项目文件](../forge/project.py)|新建两个产品，检查材料和阶段互不影响|
|有草稿或从零访谈、设计参考、决策记录|[需求定义](discovery.md) · [访谈模板](brief.md)|导入 DOCX 或文字 PDF，按阶段 0 核对|
|按轮开发、回退、人工通过、本地与云端分支|[阶段检查](../forge/checks.py) · [流程测试](../tests/test_lifecycle.py)|复测非法跳转、重复修改及两种交付|
|六类自动检查、十项验收、证据与复验|[验证规则](verification.md) · [综合检查](../tools/smoke_local.py)|检查失败、修复、重验和无密钥场景|
|技术方案、接口契约、工具和模型选择|[方案指南](engineering.md) · [能力表](../plugins/product-engineering/skills/product-api/references/capabilities.md)|给出本轮能力与选用理由|
|设计拆解、响应式、流式交互、恢复与交接|[前端指南](interface.md) · [网页模板](../starters/frontend)|按状态矩阵逐屏操作|
|模型调用、结构约束、预算、会话、历史与隔离|[服务模板](../starters/backend) · [示例](starter.md)|运行 pytest 并测试两个用户|
|命令行和网页评审、配对样本、错例、报告、同步|[工作台说明](review.md) · [本地服务](../forge/desk.py)|对照示例报告，再同步非演示项目|
|本机存储、PostgreSQL、REST、前端转发与容器|[发布说明](cloud.md) · [数据层](../starters/backend/store.py)|检查数据库权限、身份、健康与重启|
|剪贴板写入、打包过滤、首次部署、更新变量、规格与轮询|[发布脚本](../forge/cloud.py)|先预检，再对授权环境做业务验证|
|开发工具扩展、两项技能、三个评测场景和 28 条评分标准|[插件](../plugins/product-engineering/README.md)|运行插件校验，按各 evals 文件独立评分|
|验收清单、回滚、续期、退出本机登录后复验|[交付复盘](handoff.md)|从全新环境复现核心用户路径|

[本机验收](operations.md)包含状态迁移、API 路线、Docker 部署、快照和恢复。[检索与调度](agent.md)包含只读工具与任务命令。

技术选型表列出可选架构能力。通用模板从任务提交、模型输出与保存读回开始。接入外部平台、模型或文件存储前，需要完成相应的配置与目标环境验收。
