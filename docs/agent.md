# 本机资料检索与任务调度

在已有需求材料的产品上运行。检索按中英文片段匹配并返回文件、行号和原文，每次最多四段。run 选择产品接口或界面复核材料，记录版本、步骤、命中数和耗时。检索角色提供引用，复核角色检查引用和未决项。两者使用确定性代码，相关性由人判断。

```bash
python3 -m forge.agent 资料助手 search 提取
python3 -m forge.agent 资料助手 run 提取 --skill product-ui
python3 -m forge.agent 资料助手 remember 提取
python3 -m forge.agent 资料助手 run 材料
python3 -m forge.agent 资料助手 forget
python3 -m forge.agent 资料助手 schedule 提取 --at 2026-01-01T08:00:00+08:00
python3 -m forge.agent 资料助手 due
```

remember 在本项目 .kit/research 保存一天的备用查询词，未命中时最多再查一次。forget 删除偏好。定时任务按绝对时间、查询和技能去重，due 处理到期任务并在同目录写结果。可由本机定时器周期执行 due。重复执行不会重复生成已有结果。查询与结果仅适合受信任的单用户目录。

对支持标准输入输出的 MCP 客户端，把工作目录设在仓库根目录，命令为 python3，参数为 `["-m","forge.agent","资料助手","mcp"]`。实现 initialize、ping、tools/list 和 tools/call，支持只读 search。手动验证可运行以下命令。

```bash
echo '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"search","arguments":{"query":"提取"}}}' | python3 -m forge.agent 资料助手 mcp
```

[能力清单](../plugins/product-engineering/skills/product-api/references/capabilities.md)列出 17 个选型主题。上面的例子展示检索、角色分工、技能选择、限长、持久偏好和调用记录。后台任务在示例应用的 /api/jobs，身份和预算由后端控制。开发轮次、人工确认和回退由工具包负责。多租户调度、任意外部工具执行、多个独立模型和云端文件服务需按项目另行接入。
