# 如何验收

## 开发中的产品

先运行 `bash kit.sh 任务 产品名` 生成清单。进入当前产品的 `docs/evidence/<阶段>/` 填写是否表，保留编号和列。人工项填写“是”或“通过”，在依据列记录观察、截图路径和确认人。有任何未通过项都先修正，再运行自检。

|编号|检查人|要求|
|---|---|---|
|1|人|本轮承诺的操作均能完成，范围变化已记录|
|2|脚本|后端 pytest 退出成功，配置的场景均有实际通过的用例|
|3|脚本|与当前后端匹配的实测记录，含请求编号、用量、结构校验与存储读回|
|4|脚本|存在前端时运行测试、lint、类型检查和生产构建|
|5|脚本|检查仓库、凭据文件、常见密钥格式、本机配置值及浏览器产物|
|6|脚本|用随机请求号提交任务，服务重启后按编号逐字段比对结果|
|7|人|桌面和窄屏验证，写出设备、浏览器与结果|
|8|人|项目 README 的启动、验证和恢复命令可复现|
|9|人|项目状态反映本轮业务决定与遗留问题|
|10|脚本|前置阶段、材料、截图或接口记录、目录位置和适用的发布评审|

阶段 0、1、3-0 只执行第 5、10 项机器检查，人工确认第 1、9 项。代码轮还要确认第 8 项。第 7 项仅用于有界面的前端、发布和交付轮。填写本轮 `照着做清单.md`，写清入口、输入、实际结果与失败恢复。界面轮保存 PNG 或 JPEG 操作截图。后端轮和纯 API 项目也可以提交 JSON、TXT、MD 或 LOG 文件，至少包含接口路径和 HTTP 状态码或断言结果。机器检查基本格式，业务结论仍由人复验。

生成后端时会补齐项目的 `docs/验收规则.json`。按实际业务改写 pytest 用例，指定相对 backend 的测试编号，按需增加场景与人工判定。例如新增一项对导出内容的核对。

```json
{
  "场景": {
    "核心路径": "tests/test_api.py::test_job_success",
    "失败边界": "tests/test_api.py::test_job_invalid"
  },
  "人工项": ["导出中没有未授权字段"]
}
```

每个场景要指向不同的测试，跳过、缺失和失败都会中止。运行 `任务` 刷新当前表，保留编号与名称均未改变的行。旧表在 `.kit/sheets`。附加人工项从 11 开始，未确认会阻止通过和发布。规则变化后重新自检。

首次进入代码阶段时，核对费用后用 `bash kit.sh 冒烟 产品名` 实测。后续阶段会复核已验收轮次的记录摘要、后端代码、依赖、环境文件与相关进程配置。只改网页、需求或测试可复用记录。后端运行文件或配置变化要重测。外部模型或服务在原地址静默更新时，请主动重测。重启检查使用临时 SQLite 与离线输出，不消耗模型额度。

`bash kit.sh 自检 产品名` 写入 `verify-输出.txt` 和机器判定。退出码 0 表示适用的机器检查成功，1 表示尚未通过，2 表示命令或文件错误。`bash verify.sh 产品名 阶段名` 用于指定轮次复核。项目源码、配置、README 或材料变化后需重新自检。通过命令仍会核对人工项和分支。工具侧状态记录用于本机协作，不能替代独立审计。

## 工具包回归

在工具包根目录执行。下面的测试使用临时目录、固定响应和隔离进程。

```bash
python3 -m unittest discover -s tests -v
node --test tests/evaluation.test.js
python3.12 -m venv .venv
.venv/bin/python -m pip install -r starters/backend/requirements-dev.txt
.venv/bin/python tools/smoke_local.py
```

本地综合检查会复制模板，在临时目录安装前端依赖，运行后端用例、进程重启、前端测试与构建、凭据检查，并确认缺少模型配置时不能通过实测。已有相同锁文件的依赖可通过 KIT_DEPENDENCIES 指向 node_modules。插件可用 `claude plugin validate . --strict` 与 `claude plugin validate ./plugins/product-engineering --strict` 复核。

流程用例隔离外部服务，覆盖多轮、两条出口和回退。模型连接与云端任务使用可控的响应模拟。实际容器构建、目标账号权限、真实模型质量和真实流量需要在目标环境单独验收。
## 可重复运行的集成测试

在已安装 requirements-dev.txt 的 Python 环境下运行。以下命令从仓库根目录执行，前两条数据库命令可按需选择。浏览器测试需要 Node 22 以上，且 3000、8000 和 18791 端口空闲。

```bash
source .venv/bin/activate
python3 tools/database_check.py --sqlite-only
python3 tools/database_check.py
npm install --prefix .local/qa playwright
.local/qa/node_modules/.bin/playwright install chromium
PLAYWRIGHT_MODULE="$PWD/.local/qa/node_modules/playwright" node tools/browser.cjs
```

- 数据库脚本默认在本地 Docker 启动临时 PostgreSQL 和 PostgREST，并测试匿名拒绝、用户隔离、登录撤销、换码、额度、任务、取消和重启恢复。可追加 `--context colima`。脚本结束后清理本次临时容器。
- 浏览器脚本会在临时目录新建产品并启动三个回环服务。已有 Chrome 时可设置 CHROME_BIN 为浏览器可执行文件路径，省去安装 Chromium。默认执行 npm ci，已有匹配的依赖目录时可设置 KIT_DEPENDENCIES。脚本检查真实提交、刷新续接、窄屏布局、多字段表单与结构化结果、工作台读写、版本冲突、空目标拒绝和两次 400 条同步。
- `python3 -m unittest discover -s tests` 包含离线云命令回归，用只含本地测试程序和 Node 的 PATH 记录参数，环境与用量由测试程序返回。它不会验证云账号权限或真实流量。
- 每轮自检将命令、返回码、测试统计、可解析的失败用例、实测请求号及重启进程号写入证据，另存 .kit/checks。模型实测按阶段追加历史，当前引用最后一次有效记录。密钥排查覆盖项目源码、Git 文件、前端静态及服务端构建、backend/dist 和 backend/build。排除依赖、开发缓存和本地数据。不能识别所有未知凭据格式，发布前仍要审查文件清单。
