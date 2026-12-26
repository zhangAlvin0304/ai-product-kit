# 可选的本地需求检索

`python3 -m forge.agent 资料助手 search 提取` 在本项目需求文件中按关键词匹配，返回至多四条原文片段及行号。只读操作，不调用模型。检索结果可能包含业务资料，接入外部客户端前检查授权。

对支持标准输入输出的 MCP 客户端，把工作目录设在仓库根目录，命令为 python3，参数为 `["-m","forge.agent","资料助手","mcp"]`。实现 initialize、ping、tools/list 和 tools/call，支持只读 search。手动验证可运行以下命令。

```bash
echo '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"search","arguments":{"query":"提取"}}}' | python3 -m forge.agent 资料助手 mcp
```
