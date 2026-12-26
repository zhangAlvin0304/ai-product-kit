# 产品开发插件

在工具包根目录运行 `claude --plugin-dir ./plugins/product-engineering`，按任务调用 `/product-engineering:product-api` 或 `/product-engineering:product-ui`。也可把本地目录加入插件市场，再安装 `product-engineering@product-kit-local`。无需全局改配置即可直接让其他编码助手读取两个 SKILL.md。

插件可以单独审查已有项目。在工具包内遵循当前产品的阶段状态，不自行通过验收。每个 skills 子目录含独立的参考材料和评测案例。评测时给助手案例中的 task，人工按 criteria 核对每一项并引用输出位置。每满足一项记一分，缺少可验证证据记零。涉及隐私、凭据、外部写入与归属校验的失误必须修复后重测。

## 安装与回归

```text
/plugin install product-engineering --marketplace zhangAlvin0304/ai-product-kit
```

Run each evaluation in a clean project directory. Use the task as input and keep the criteria separate until the response is ready. Record a short quote or test result for each check. Compare revisions using the same inputs, the same model settings and the same review process.
## 可复现的评分

在工具包根目录运行以下命令。准备命令要求输出目录尚不存在。

```bash
python3 tools/grade.py prepare .local/评测一
python3 tools/grade.py score .local/评测一
```

准备后会得到 plan、audit、flow 三个目录。逐项只把任务文件交给待评助手，回复原样放入各目录的回答文件。再由评审者填写评分文件，每条给 0 或 1 分并写评语。给 1 分时需要引用回答中可定位的原文。第二条命令核对标准顺序、引文和缺项，按场景汇总 28 项。未填完、缺证据或未获满分时返回非零退出码。工具能检查引文存在，是否满足业务要求由评审者判断。
