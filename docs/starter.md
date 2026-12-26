# 运行示例应用 · 验证笔记

这个小应用接收一条反馈，给出实验动作和验证方式。开发模式默认写入本地 SQLite。无密钥时返回带“离线演示”标识的固定结果，适合检查用户操作和持久化。要开发自己的产品，替换业务结构、提示、页面和断言后再验收。

## 生成项目

在工具包根目录执行。若项目已经创建，跳过第一行。也可以分开生成 backend 和 frontend，已有同名文件会保留。

```bash
bash kit.sh 新建 反馈实验
bash kit.sh 生成 反馈实验 all
```

## 终端一 · 服务

```bash
cd projects/反馈实验/backend
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

## 终端二 · 网页

```bash
cd projects/反馈实验/frontend
npm ci
npm run dev -- --hostname 127.0.0.1
```

打开 [本地网页](http://127.0.0.1:3000)。输入“完成编辑后找不到导出按钮”，提交并确认结果有动作和验证方法。刷新页面，停止并重启服务，核对历史记录。端口或域名变化时，按 `frontend/.env.example` 在 `frontend/.env.local` 填写后端地址和网页的完整来源。配置变更后重启。不要同时在同一目录运行开发服务器和生产构建。

## 配置模型和隔离

复制 `backend/.env.example` 为 `backend/.env`，仅在本机编辑。`MODEL_BASE` 填写 HTTPS 接口前缀，程序追加 `/chat/completions`。服务需支持 JSON 对象输出、请求 ID 和 token 用量。配置 `MODEL_NAME` 和 `MODEL_API_KEY` 后，提交反馈会产生真实请求。`INPUT_PER_MILLION`、`OUTPUT_PER_MILLION` 填同一币种单价，未知时保留空成本结论。默认单用户每日最多尝试 20 次，失败也占用尝试次数。提供方的重试可能另计费，请单独设置总预算。

`INVITES` 用英文逗号分隔随机邀请码，建议从首次启用就用 `ACCOUNT_IDS` 按相同顺序提供唯一且稳定的英文账号代号。轮换邀请码时保留相应代号，旧会话失效，账号仍可读原记录。未指定账号时沿用邀请码与会话密钥派生的归属，换码、改密钥或事后改为独立账号都需要迁移历史。仅本地受邀模式未设置 `SESSION_SECRET` 时会生成与数据库同目录的 .session.key 文件，备份时妥善保管。生产必须显式配置稳定密钥。`PROXY_SECRET` 在前端服务器和后端同时配置，可拒绝绕过前端的请求。不要使用 NEXT_PUBLIC 变量保存以上信息。未配置邀请码的本机模式共享一个本地身份，只适合个人开发。上线必须启用生产配置。

在项目进入代码阶段且已获费用授权后，从工具包根目录执行 `bash kit.sh 冒烟 反馈实验`。脚本使用固定脱敏输入，调用模型并验证结果能写入和读回。用独立的 probe 记录隔离测试结果。此检查只验证模型及存储，另需人工检查页面到结果的完整路径。

## 接口速查

|方法与路径|作用|
|---|---|
|GET /health|进程健康检查。新容器返回 ready=false 表示仍需配置|
|POST /api/login、/api/logout|验证码字段 code，写入或撤销一天有效的会话。退出提交空 JSON 对象|
|GET /api/me|登录状态、今日生成数、剩余尝试次数和存储探活|
|POST /api/generate|JSON 字段 text，长度 1 到 2000，返回实验编号和结果|
|POST /api/stream|同一请求体，返回 progress、done 或 error 事件|
|POST /api/jobs|text 加 32 位小写十六进制 request_id。同一用户同号同输入返回原任务，输入不同返回 409|
|GET /api/jobs/{id}|查询本人任务状态和结果，浏览器在当前标签页保存编号以便刷新续接|
|POST /api/jobs/{id}/cancel|提交空对象，停止排队或本地推理子进程并阻止继续写入结果。若完成先于取消，则返回已完成结果|
|GET /api/history|当前用户最近 30 条记录|
|GET /api/history/{id}|仅查询本人记录，其他记录与不存在的记录同样返回 404|

页面使用任务接口。服务进程中断后，未写入结果的任务会显示 interrupted，核对历史后手动重试，避免自动重复计费。每次尝试含取消都消耗本地次数。外部供应商可能继续处理已发出的请求。兼容接口 /api/stream 用事件流传输任务进度和最终结果。浏览器停止接收后，已发出的模型请求仍可能完成。先刷新历史再重试。SQLite 适合单机，云端使用 [PostgreSQL 配置](cloud.md)。

## 本机推理与业务扩展

本地兼容服务可设 `MODE=local`、`MODEL_BASE=http://127.0.0.1:18782/v1`、`MODEL_NAME` 为实际模型名、`MODEL_API_KEY=local`。需先启动能返回 OpenAI 兼容结构的模型服务。支持严格结构输出时可设 `MODEL_FORMAT=schema`。未设置价格时成本显示未知。缺少用量或请求号无法通过模型实测。模型输出动作和验证方法完全相同时拒收。对过短动作或疑似缺少指标的结果显示复核提示，该提示仅为启发式检查。

新增业务时，先在 backend/main.py 定义路由、输入和身份，再改 backend/engine.py 的输出结构与提示。前端在 app/contract.mjs 显式放行对应方法与路径，并在 app/page.tsx 接入。代理只处理列入白名单的接口，自定义业务需同时新增正向、错误输入、越权和重启用例。
