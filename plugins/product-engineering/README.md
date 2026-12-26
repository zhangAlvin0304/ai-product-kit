# 可选开发参考

按当前任务直接阅读[后端接口](skills/product-api/SKILL.md)和[前端交互](skills/product-ui/SKILL.md)，核对本轮目标、证据和失败条件。阶段推进由验收人确认。

如使用 Claude Code，可在仓库根目录执行 `claude --plugin-dir ./plugins/product-engineering`，按任务调用 `/product-engineering:product-api` 或 `/product-engineering:product-ui`。也可选择从仓库安装。开发工具包可独立运行。

```text
/plugin install product-engineering --marketplace zhangAlvin0304/ai-product-kit
```

## Usage

Use product-api to review a service contract, define error handling and check which user owns each stored result. Use product-ui to check loading, cancellation, retry and recovery across screen sizes. Give the assistant the current project and its acceptance criteria. Ask for reproducible checks and unresolved risks. The reference files work without a plugin installation.
