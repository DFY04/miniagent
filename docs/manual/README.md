# MiniAgent 实现手册

面向给大模型接入工具的 Python 开发者。**你让模型修改一份本地配置，它连续写错两次，还在重复操作。怎么让它停下来，拿回原稿，下一次改代码后再检查一次？** 这份手册从这个问题讲起。

本文对应本地 Windows 工作树和 Python 3.12.13 环境，含未提交的源码。记录的是本次代码和测试快照。早期 README、课程章节与历史评测文件中的数字各有当时的条件。项目有课程参考实现。测试设计和执行由 AI 完成。

## 先跑一个不用付费的例子

在项目根目录的 PowerShell 执行。第一行是本机目录，换电脑后用自己的项目路径。

```powershell
Set-Location -LiteralPath 'E:\agent-study\miniagent'
# 只跑内置的十个行为场景，不调用真实模型
.\.venv\Scripts\python.exe -B -X utf8 -m miniagent.cli eval
# 多跑一个实际的本地 MCP 服务，并把结果保存成两种格式
.\.venv\Scripts\python.exe -B -X utf8 -m miniagent.cli eval --mcp --report work/checks.md --json work/checks.json
```

找到“重复写入后恢复原文件”。脚本让 Agent 在同一步写 V1、V2，下一步再写一次 V2，之后的重复请求被拦截。程序确实操作了临时文件和 SQLite。通过条件包括结束原因是 `loop`、磁盘内容回到 V0、对话里只剩用户原话。**如果程序只说“已经恢复”，文件实际还是 V1，这条就应该失败。**

本机复测 **528 项 pytest 通过**，其中本轮新增 9 项。离线验收 **11 / 11**，其中 1 项需要本地 MCP。两组测的是有重叠的程序行为，不能相加，也无法推算线上准确率。参见[本次运行记录](05-testing.md)与[原始场景报告](report.md)。

## 按你现在要做的事阅读

| 我想知道 | 去哪里 | 读完可以做什么 |
|---|---|---|
| 模型为何能动我的文件 | [01 主循环与工具](01-runtime.md) | 找到执行前的审批、快照、限额和报错位置 |
| 怎样知道改完真的变好了 | [02 评测与优化](02-evaluation.md) | 区分三类分数，复跑同一批失败题，识别取样错误 |
| 长任务如何保留重点，多人改同一文件怎么办 | [03 记忆与编排](03-coordination.md) | 看懂消息裁剪、检索、串行交接和并行写冲突 |
| 从哪里接 HTTP、流式输出与指标 | [04 服务与观测](04-service.md) | 分清服务器、命令行、独立前端练习的能力 |
| 第一次读测试 | [05 测试与验收](05-testing.md) | 用两条断言检查回滚，从失败信息找问题 |
| 还缺哪些能力 | [06 TODO 与验收标准](TODO.md) | 逐项确认做什么，拿什么结果验收 |
| 具体实现在哪个文件 | [07 源码索引](07-index.md) | 按路径定位公开类、方法、脚本和测试数 |

## 当前能用到哪一步

| 入口 | 已接入 | 使用前要知道 |
|---|---|---|
| `miniagent.cli run` | 同步 Agent、审批、重试、循环检测、上下文、工具调用限额 | 真实模型。文件、MCP、沙箱、检索、预算、跟踪和自动回滚要分别开启 |
| `miniagent.cli replay` | 按时间线读取事件文件 | 不会重放实际写操作，也不会恢复任务 |
| `miniagent.cli eval` | 10 个固定场景，可追加 MCP | 验收运行时行为。用固定模型回复，工具可以真执行 |
| `eval --live-cases` | 自定义题集、答案判分、失败类型、步数、耗时与文本估算 | 仅 now、add。真实调用会出网和计费，当前只做了模拟请求验证 |
| `miniagent.eval.*`、`miniagent.evaluation.benchmarks.*` | 独立的 BFCL、GAIA、判分、人工复核与版本对比模块 | 各自有输入格式和依赖，未串成自动调优链路 |
| Python 组件 | 内存向量检索、多智能体、独立工具、异步客户端、可观测性 | 按需实例化并注入，不能假定 CLI 或 HTTP 已经加载 |
| `miniagent.server` | FastAPI、会话、任务状态、SSE | 默认工具列表为空。未继承完整 CLI 保护。当前 Vue 工程是独立学生管理练习 |

## 安装和配置

已有可用 `.venv` 时跳过安装。新机器使用 Python 3.10 以上，从源码目录安装。下面安装会访问包源。仅运行离线检查时无需配置模型密钥。

```powershell
# 在新项目副本中创建环境并安装本地测试需要的依赖
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,mcp,server,stream,observe]" matplotlib
# 查看真正支持的入口和选项
.\.venv\Scripts\python.exe -m miniagent.cli --help
.\.venv\Scripts\python.exe -m miniagent.cli run --help
```

| 依赖或设置 | 用途 |
|---|---|
| `pyproject.toml` | 基础声明有 datasets 和 python-dotenv。`requirements.txt` 只列最小测试入口，注释中的可选包不会被安装 |
| `dev`、`mcp`、`server`、`stream`、`observe` | 分别对应 pytest、本地 MCP、HTTP 服务、异步客户端和 OpenTelemetry。缺少可选包时部分测试会跳过或入口不可用 |
| `rag`、`ddgs` | 前者是 Chroma 与 DashScope 依赖组。后者为独立网络搜索工具的额外包 |
| `DASHSCOPE_API_KEY`、`DEEPSEEK_API_KEY` | 通过运行进程环境或项目本地 `.env` 提供给相应的真实模型入口。不要把密钥写到源码、截图、命令示例或报告中 |
| `HF_TOKEN` | 仅显式运行 GAIA 数据下载脚本时使用，需已获访问权限。已有本地数据时无需下载 |

下文命令默认在项目根目录运行，简写 `python` 代表使用项目环境的 Python。使用未激活的 PowerShell 时，把开头的 `python` 换成 `.\.venv\Scripts\python.exe`。新环境安装、容器构建、真实模型和外部数据下载均未在这次验收中执行。

## 一张图看清依赖

```text
命令行 run
  ├─ 用户消息 → 检索与短期记忆 → 模型 → 一批工具请求
  │                                  └→ 无工具时返回回答
  ├─ 总量检查 → 逐个检测循环与审批 → 记录写前状态 → 调用工具
  │                                              └→ 结果写回记忆，再问模型
  └─ 正常结束 / 受控中止 / 异常 → 按配置恢复 → 报告结束原因

旁路记录      EventBus → 追踪文件、预算、可选 OpenTelemetry
测试与评测    pytest / 离线场景 / 真实题集 → 各自判断是否通过
独立服务      HTTP → RunRegistry → Runner → 同步或流式 Agent → SSE
```

**阅读规则**　“已验证”指本机实际执行过相应检查。“有入口”指可以在源码中定位，仍可能需要外部依赖或账号。“待办”表示代码缺口或证据不足，详情见 TODO。
