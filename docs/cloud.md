# CloudBase 发布操作

示例按两个容器、一个 PostgreSQL 数据库设计。工具默认只检查发布包和参数。只有 `deploy`、`configure` 或 `traffic` 加上 `--apply` 才会调用云端。`secret` 只操作本地文件和系统剪贴板。命令从工具包根目录运行。

## 1　决定是否上线

写 `docs/阶段文档/上线方案摘要.md`。记录产品前缀、目标环境、地域、试点角色、所需服务、预计时间、实例和模型预算、数据保留、负责人及回滚版本。发布前必须同步同名非演示评审，先跑下列检查，确认没有漏转和其他阻断项。

```bash
node tools/evaluate.js projects/资料助手/docs/评审.json --check
```

使用者在云平台完成账号实名、权限确认和费用授权。独立确认是否已有可复用环境再开通云托管和数据库。命令行使用 npm 版 CloudBase CLI。运行 `tcb login` 后用 `tcb env list` 核对环境 ID，避免将测试服务发布到生产环境。每个产品分开配置表前缀、账号、访问凭据和服务名称。

## 2　准备存储和访问

在数据库管理界面检查 [CloudBase PostgreSQL 初始化说明](https://docs.cloudbase.net/database/postgresql/initialization)，在隔离环境运行 [建表脚本](../starters/backend/init.sql)。将 pilot 替换为选定的小写前缀并同步 TABLE_PREFIX。禁止匿名或客户端直接读取业务表。脚本开启行级安全，需单独确认后端角色的读写权限，并验证匿名查询失败。先备份再变更现有表。

后端 REST_BASE 指向 `https://<环境ID>.api.tcloudbasegateway.com/v1/rdb/rest`。REST_TOKEN 仅由服务端使用。历史列表、详情、每日额度、会话与撤销均按身份过滤。附件应放在私有对象存储，通过授权后签发短期访问地址，记录到期和删除策略。示例不包含对象存储上传服务。

在后端本地 .env 设定 MODE 为 production，并配置模型、REST、SESSION_SECRET、PROXY_SECRET 和 INVITES。两个 SECRET 分别使用独立随机值，至少 32 字符。每个邀请码至少 12 字符。设置长期稳定的会话密钥并妥善备份。不要直接将线上环境文件用于本地调试。

复制单个服务端凭据后，可在 macOS 或 Wayland 写入被忽略的文件。命令成功会清空系统剪贴板。

```bash
python3 -m forge.cloud secret --file projects/资料助手/backend/.env.production --key REST_TOKEN
```

## 3　先检查上传内容

```bash
python3 -m forge.cloud deploy --env-id example-env --service pilot-api --source projects/资料助手/backend --port 8000 --dry-run
python3 -m forge.cloud deploy --env-id example-env --service pilot-web --source projects/资料助手/frontend --port 3000 --dry-run
```

替换示例环境和服务名。工具在临时目录筛选源文件，应用常见 .dockerignore 路径、通配和例外规则，排除符号链接、依赖、本地数据、凭据和构建缓存。自定义复杂 Docker 规则时另行复查。`--secret-file` 可重复指定额外的本地 env 文件用来比对明文。核对授权与预算后，将 `--dry-run` 换为 `--project 资料助手 --apply`。初次和后续使用相同命令，CLI 等待服务发布结果。仅在连接建立前的特定网络错误时自动重试。

新后端容器未设定 MODE 时只提供 /health，ready=false 表示配置尚未完成。后端单独上线时保持受限访问，使用可信服务端客户端验收，禁止把代理密钥嵌入浏览器。前端单独上线时先确认已有后端地址、会话策略和跨服务密钥。

## 4　配置服务

```bash
python3 -m forge.cloud configure --env-id example-env --service pilot-api --port 8000 \
  --from-file projects/资料助手/backend/.env.production \
  --keys MODEL_NAME,MODEL_BASE,MODEL_API_KEY,SESSION_SECRET,PROXY_SECRET,INVITES,REST_BASE,REST_TOKEN \
  --set MODE=production --set TABLE_PREFIX=pilot --set DAILY_LIMIT=20 --min 0 --max 1
python3 -m forge.cloud configure --env-id example-env --service pilot-web --port 3000 \
  --from-file projects/资料助手/frontend/.env.production \
  --keys BACKEND_URL,PUBLIC_ORIGIN,PROXY_SECRET --cpu 0.5 --mem 1 --min 0 --max 1
```

前端 BACKEND_URL 和 PUBLIC_ORIGIN 填 HTTPS 服务源地址，不带尾部斜杠或路径。PROXY_SECRET 与后端一致。仅在网关会覆盖客户端伪造值时，才指定 TRUSTED_IP_HEADER。未指定时，代理来的登录请求共享限速。单进程内限制适合单实例试点，多实例需要原子共享配额和限速器。

上述命令默认只打印变量名。**实际应用会整组替换配置并全量发布**，请先备份并列出所有保留项。提供完整变量集合，核对最近镜像或用 `--image` 固定已知版本，再追加 `--project 资料助手 --apply`。程序通过标准输入向本机 Node CLI 传入配置，轮询发布任务。先在独立环境验证账号权限、网关与 CLI 兼容性。试点范围用邀请码控制，平台流量见下方命令。

## 5　访问与流量

实际变更会先核对阶段 4、评审、人工验收、自检版本、实测记录与运行版本是否一致和账号能否看到环境。发布目录必须是该产品的 backend 或 frontend。默认不强制设置访问策略。在 deploy 使用 `--access VPC` 指定内网，需要多项时重复参数，可选 OA、MINIAPP、VPC、PUBLIC。公开前必须验证身份与网关。部署前输出筛选后的文件字节数和大文件，`--warn-bytes` 可改总量预警线。实际命令完成后请求本期资源点汇总，达到 70% 提醒。无法读取时请人工核对。

先用 deploy 的 `--canary` 部署灰度版本，需另行确认构建完成。流量计划默认只打印命令。以下三条分别对应分配 10%、提升灰度版、取消灰度。请按实际情况选择，提升和回滚为不同处理分支。

```bash
python3 -m forge.cloud traffic --project 资料助手 --env-id example-env --service pilot-api --change 10
python3 -m forge.cloud traffic --project 资料助手 --env-id example-env --service pilot-api --change promote
python3 -m forge.cloud traffic --project 资料助手 --env-id example-env --service pilot-api --change rollback
```

已授权实际操作时才加 `--apply`。每个服务按实际身份、网络、版本、返回码和账单核验。脚本的发布记录仅代表命令返回成功，环境策略和业务健康由验收人复核。

## 6　上线验收与排错

1. 查看服务部署记录、实际实例规格及日志。/health 成功后继续检查登录和 /api/me 的存储状态。冷启动超时先检查容器端口、启动命令和内存。
2. 用两个独立身份各生成一条记录。退出后记录不可读，另一身份访问旧编号应返回 404。刷新、重启实例、核对结果与额度。未登录和伪造代理请求必须被拒绝。
3. 使用授权的低成本输入进行模型验证。403 检查页面来源、代理密钥和 Cookie。数据不可读时检查 REST_BASE、角色、表前缀与行级权限。流式结果一次性出现时检查代理缓冲和超时。429 先区分登录限速、每日额度和供应商限额。
4. 若误操作、超预算或数据隔离失效，先停止流量和外部写入。恢复上个服务镜像及其完整变量集合。数据迁移单独回滚，核对读写后再放量。不要通过删除线上资源来重置开发状态。
5. 按 [交接清单](handoff.md) 记录地址、试点对象、验收结果、续期责任人和退出本机登录后的复测。
