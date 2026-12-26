# AI Product Kit · AI 产品全生命周期开发工具包

从一份需求出发，拆分技术方案，开发前后端，评估模型表现，在本机部署并演练回滚，也可按需选择云端发布。每个产品有自己的需求材料、决策记录、代码和验收证据。产品经理可以逐轮检查用户实际能完成什么，再决定是否进入下一阶段。

[下载工具包](https://github.com/zhangAlvin0304/ai-product-kit/archive/refs/heads/main.zip) · [快速开始](开始看这里.md) · [逐轮操作与本机部署](docs/operations.md) · [功能清单](docs/features.md) · [启动产品工程](docs/starter.md) · [产品评审](docs/review.md)

![工具包首页，从需求定义到交付复盘的七个工作环节](docs/lifecycle.png)

## 三种使用方式

- **浏览流程**　下载解压，双击 `index.html` 查看各阶段任务，用空白项目填写需求与评审。离线页面使用浏览器本地存储。
- **管理真实项目**　进入仓库目录运行 `bash kit.sh 工作台`，打开终端显示的本机网址。可以新建项目、生成任务、编辑需求并同步评审。文件留在本机。
- **与编码助手一起开发**　双击 macOS 的 `开工.command` 或运行 `bash kit.sh`。选择产品，按阶段实现、检查、验收。也可以直接使用下面的命令。

```bash
bash kit.sh 新建 资料助手
bash kit.sh 访谈 资料助手  # 每次最多五问，继续运行直到八项确认
bash kit.sh 任务 资料助手
bash kit.sh 方案 资料助手
bash kit.sh 状态 资料助手
```

流程管理使用 Bash 和 Python 3.9+，评审同步和前端开发使用 Node.js 22+。应用开发建议 Python 3.12。仅做离线评审无需安装依赖。模型实测和云上部署需自行配置服务，使用前核对费用。

## 从想法到交付

|环节|要解决的问题|主要输出|
|---|---|---|
|[需求定义](docs/discovery.md)|用户卡在哪一步，什么结果才算成功？|需求补全清单、决策台账|
|[技术方案](docs/engineering.md)|哪些步骤需要 AI，预算和权限如何限制？|技术适配声明、开发轮次|
|[后端迭代](docs/starter.md)|真实请求能否得到有效、可追溯的结果？|API、存储、测试、模型调用记录|
|[交互设计](docs/interface.md)|等待、断流、重试时用户能做什么？|交互方案、状态与接口约定|
|[前端迭代](docs/interface.md)|用户能否独立完成任务并回看结果？|界面、构建和多端验收记录|
|[发布评审](docs/review.md)|质量、风险、时延和成本是否允许试点？|单方案或配对样本、错例、发布条件|
|[部署上线](docs/operations.md)|如何控制访问、费用和回滚？|本机 Docker、版本回滚、发布记录|
|[交付复盘](docs/handoff.md)|接手人能否复现和恢复服务？|运行手册、验收结论、后续事项|

后端和前端都可以追加迭代。接口项目可从后端直接交付。阶段 4 默认使用本机 Docker，可选云端发布，跳过阶段 4 仍需完成阶段 5 的实测和交接。运行 `bash kit.sh 自检 产品名` 查看机器检查结果，人工确认后再用 `通过` 切换阶段。

## 从需求进入开发

`生成` 会按你的项目名称建立通用前后端工程。开发时把已确认的用户输入、期望输出和失败条件落实到三个位置。

|产品决定|实现位置|验收方法|
|---|---|---|
|输入字段、模型任务、输出结构和拒绝条件|`backend/product.py`|用脱敏的业务输入检查响应字段和失败边界|
|用户怎样提交任务、理解结果|`frontend/app/product.json` 与 `page.tsx`|实际操作、取消、刷新和回看|
|什么时候可以发布|产品目录内的 `docs/评审.json` 和每轮验收表|同步评审、复算门槛，核对本轮证据|

[生成与启动步骤](docs/starter.md) · [按项目拆轮](docs/engineering.md)

## 发布前的产品评审

打开 `review.html`，先定义需求，再录入同一方案的实际结果、耗时和成本。在发布评审中检查样本量、一致率、P95 和千次成本。需要比较新旧版本时勾选「与基线对比」。业务确实要求人工接管时，再开启风险检查。开放式输出可补充[四维评分](docs/review.md)。

通过本地工作台将评审同步到项目，或执行 `bash kit.sh 评审 资料助手 评审文件.json`。发布前会重新计算指标并核对人工确认。[评测口径](docs/measurement.md) · [数据格式](docs/data.md)

![从空白项目开始定义需求和评审范围](docs/workspace.png)

## 验收与交接

- [退回、归档和恢复](docs/operations.md)　进度读取、历史备份、源码归档和 SQLite 快照。
- [评审与四维评分](docs/review.md)　核对错例和人工评分，发布前复算。
- [验收范围](docs/release.md)　查看浏览器、双数据库、推理和容器的实测范围。

## 开发和验证

[编码助手协作规则](AGENTS.md) · [验收说明](docs/verification.md) · [按需扩展](docs/features.md#可选扩展)

```bash
python3 -m unittest discover -s tests
node --test tests/evaluation.test.js
node tools/evaluate.js projects/资料助手/docs/评审.json --json  # 先同步该项目
```

维护者 · [@zhangAlvin0304](https://github.com/zhangAlvin0304)
