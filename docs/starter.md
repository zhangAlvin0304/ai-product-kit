# 从产品需求生成开发工程

`生成` 默认建立以项目名为标题的前端、后端与重启检查脚本。已有同名文件会保留。只需要接口时使用 backend，网页可以在后续轮次单独补齐。下文以“资料助手”为项目名，可替换成自己的名称。

## 把业务决定落到代码

1. 在 `backend/product.py` 修改输入 Inputs、提示 PROMPT、输出 Plan、校验条件、脱敏探针 PROBE_INPUTS 和无密钥返回值 DEMO。通用模板先提供处理结果 result 和可核对的依据 basis。按产品契约修改字段后，同步调整测试和页面。
2. 在 `frontend/app/product.json` 修改标题、提交按钮和结果字段。若业务流程需要表格、文件或多轮操作，按需求修改 page.tsx、接口和代理白名单。
3. 把 PRD 里的成功样例、失败反例和权限边界写进 backend/tests 与 frontend/tests。启动后用同一份输入复验，再按当前轮次走自检。

需求文件留在项目目录。模板不会自动上传 PRD，也不会替你决定任意产品的业务规则。无模型配置时可先验证提交和历史记录。真实模型验收需要单独配置。

## 生成项目

在工具包根目录执行。若项目已经创建，跳过第一行。也可以分开生成 backend 和 frontend，已有同名文件会保留。

```bash
bash kit.sh 新建 资料助手
bash kit.sh 生成 资料助手 all
```

## 终端一 · 服务

```bash
cd projects/资料助手/backend
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

## 终端二 · 网页

```bash
cd projects/资料助手/frontend
npm ci
npm run dev -- --hostname 127.0.0.1
```

打开 [本地网页](http://127.0.0.1:3000)。输入一条脱敏任务，提交后检查结果和依据。刷新页面，停止并重启服务，核对历史记录。端口或域名变化时，按 `frontend/.env.example` 在 `frontend/.env.local` 填写后端地址和网页的完整来源。配置变更后重启。不要同时在同一目录运行开发服务器和生产构建。

## 配置模型和隔离

复制 `backend/.env.example` 为 `backend/.env`，仅在本机编辑。`MODEL_BASE` 填写 HTTPS 接口前缀，程序追加 `/chat/completions`。服务需支持 JSON 对象输出、请求 ID 和 token 用量。配置 `MODEL_NAME` 和 `MODEL_API_KEY` 后，提交任务会产生真实请求。`INPUT_PER_MILLION`、`OUTPUT_PER_MILLION` 填同一币种单价，未知时保留空成本结论。默认单用户每日最多尝试 20 次，失败也占用尝试次数。提供方的重试可能另计费，请单独设置总预算。

`INVITES` 用英文逗号分隔随机邀请码，建议从首次启用就用 `ACCOUNT_IDS` 按相同顺序提供唯一且稳定的英文账号代号。轮换邀请码时保留相应代号，旧会话失效，账号仍可读原记录。未指定账号时沿用邀请码与会话密钥派生的归属，换码、改密钥或事后改为独立账号都需要迁移历史。仅本地受邀模式未设置 `SESSION_SECRET` 时会生成与数据库同目录的 .session.key 文件，备份时妥善保管。生产必须显式配置稳定密钥。`PROXY_SECRET` 在前端服务器和后端同时配置，可拒绝绕过前端的请求。不要使用 NEXT_PUBLIC 变量保存以上信息。未配置邀请码的本机模式共享一个本地身份，只适合个人开发。上线必须启用生产配置。

在项目进入代码阶段且已获费用授权后，从工具包根目录执行 `bash kit.sh 冒烟 资料助手`。脚本使用 product.py 里配置的脱敏输入，调用模型并验证结果能写入和读回。用独立的 probe 记录隔离测试结果。此检查只验证模型及存储，另需人工检查页面到结果的完整路径。

## 接口速查

|方法与路径|作用|
|---|---|
|GET /health|进程健康检查。新容器返回 ready=false 表示仍需配置|
|POST /api/login、/api/logout|验证码字段 code，写入或撤销一天有效的会话。退出提交空 JSON 对象|
|GET /api/me|登录状态、今日生成数、剩余尝试次数和存储探活|
|GET /api/contract|当前身份可用的表单字段与必填项|
|POST /api/jobs|inputs 对象（默认也支持单独传 text） 加 32 位小写十六进制 request_id。同一用户同号同输入返回原任务，输入不同返回 409|
|GET /api/jobs/{id}|查询本人任务状态和结果，浏览器在当前标签页保存编号以便刷新续接|
|POST /api/jobs/{id}/cancel|提交空对象，停止排队或本地推理子进程并阻止继续写入结果。若完成先于取消，则返回已完成结果|
|GET /api/history|当前用户最近 30 条记录|
|GET /api/history/{id}|仅查询本人记录，其他记录与不存在的记录同样返回 404|

页面使用任务接口。服务进程中断后，未写入结果的任务会显示 interrupted，核对历史后手动重试，避免自动重复计费。每次尝试含取消都消耗本地次数。外部供应商可能继续处理已发出的请求。SQLite 适合单机，云端使用 [PostgreSQL 配置](cloud.md)。

## 本机推理与业务扩展

本地兼容服务可设 `MODE=local`、`MODEL_BASE=http://127.0.0.1:18782/v1`、`MODEL_NAME` 为实际模型名、`MODEL_API_KEY=local`。需先启动能返回 OpenAI 兼容结构的模型服务。支持严格结构输出时可设 `MODEL_FORMAT=schema`。未设置价格时成本显示未知。缺少用量或请求号无法通过模型实测。默认校验拒绝空字段和完全重复的结果与依据。

新增业务时，先在 backend/main.py 定义路由、输入和身份，再改 backend/product.py 的输出结构与提示。前端在 app/contract.mjs 显式放行对应方法与路径，并在 app/page.tsx 接入。代理只处理列入白名单的接口，自定义业务需同时新增正向、错误输入、越权和重启用例。

## 按产品修改输入与结果

默认提交体形如 `{"request_id":"0123456789abcdef0123456789abcdef","inputs":{"text":"提取提交日期"}}`。客户端读取 `GET /api/contract`，按 `Inputs` 生成文本、多行文本、网址、数字或字符串选项。以下片段可替换 product.py 中的 Inputs 和 PROBE_INPUTS。修改后重启后端、刷新网页，并按新输入更新测试。

```python
from typing import Literal
from pydantic import HttpUrl

class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: HttpUrl = Field(title="资料链接")
    count: int = Field(title="返回条数", ge=1, le=5)
    language: Literal["中文", "英文"] = Field(title="输出语言")

PROBE_INPUTS = {"source":"https://example.org/guide","count":2,"language":"中文"}
```

多字段经校验后序列化为 JSON 作为模型输入。网址仅作字段传递。抓取链接、处理上传文件、图像或音频推理需按业务接入。返回结果以 Plan 校验，字段名在 `frontend/app/product.json` 的 fields 中映射为展示标题，数组和对象按 JSON 显示。修改输出时同步修改 PROMPT、DEMO、validate、review_hint 和业务测试，避开 id、text、created、demo 和 review_hint 等系统字段。

## 可选兼容接口

默认只通过 `/api/jobs` 提交任务。确有旧客户端时在后端和前端服务器同时设置 `EXTRA_APIS=generate` 或 `EXTRA_APIS=stream`，按需用英文逗号组合，重启服务。`POST /api/generate` 等待完整 JSON，`POST /api/stream` 返回 progress、done 或 error 事件。两者接收与任务相同的 inputs，省略 request_id。没有任务续接或取消能力，连接中断后应先查历史。
