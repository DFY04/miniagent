# 01 主循环与工具

## 从一次写配置的任务开始

目标是让模型把一份练习配置改成 `mode=test`，然后再读出来确认。以下 `run` 会把问题和后续工具结果发给所配置的模型，可能产生费用。用独立练习目录。此前没跑过项目时，先用首页的离线 `eval`。

```powershell
# 创建练习目录，同时确保追踪文件的父目录存在
New-Item -ItemType Directory -Force -Path work/demo | Out-Null
# 真实模型。确认审批中显示的目标和内容后再决定是否放行
python -X utf8 -m miniagent.cli run "把 config.txt 写为 mode=test，再读回来核对" --workdir work/demo --approve ask --rollback-on-abort --max-steps 6 --max-tool-calls 8 --trace work/demo.jsonl
# 只查事件记录
python -X utf8 -m miniagent.cli replay work/demo.jsonl
```

模型提出工具请求，Python 程序决定是否执行。读文件也可能把内容传给外部模型。工作目录只放可分享的练习数据，追踪和快照文件按敏感信息管理。

## 模型回复如何变成一次执行

| 顺序 | 实现与动作 | 排查时看什么 |
|---|---|---|
| 1. 装配 | `miniagent/cli.py` 的 `cmd_run` 校验参数，`_run` 创建模型、记忆、事件总线和工具。`ExitStack` 在退出时释放已注册的资源 | 文件工具需要 `--workdir`。注册了工具类还要把实例交给 Agent |
| 2. 组织输入 | `miniagent/core/mem_agent.py` 的 `Agent.run` 是生成器，开始迭代才执行。可选检索在本次任务开头进行，短期记忆构建模型输入 | 只生成一个迭代器不会发起请求。传入的原始历史与发给模型的压缩副本有区别 |
| 3. 请求模型 | 先检查预算，发出 `LLM_START`，调用模型，记录回复和步骤，再发出 `LLM_END` | 没有工具请求时本轮正常结束。工具请求已输出并不证明工具已执行 |
| 4. 决定是否放行 | 整批先检查额度，逐条检查循环，再发 `TOOL_START` 让审批决定是否放行 | 额度检查是整批的。后面一条被拒绝时前面的动作可能早已完成 |
| 5. 执行 | `_execute` 取得已注册工具，检查声明的写入范围，存档后调用 `call`，写入账本，返回工具消息 | 普通工具异常转为模型可读的错误，写前快照或记账失败可以触发中止 |
| 6. 继续或撤销 | 全批完成发出 `STEP_END`，可询问手动回滚。下一轮把工具结果发回模型 | 退回步骤不会返还已消耗的主循环次数和工具次数 |
| 7. 结束 | 正常结束或进入中止清理，发出 `RUN_END`。受控中止通过 `Message.extra['stop_reason']` 暴露原因 | 回答内容和结束原因分别检查。答非所问也可能是正常结束 |

### 消息和模型接口

`miniagent/core/message.py` 定义 `Message` 和 `FunctionCall`。常见角色是系统指令、用户、助手和函数结果。读取 `message.calls` 可兼容旧的单调用和多调用。`miniagent/llm.py` 调用兼容的聊天接口，按历史顺序生成调用 ID，再按顺序把函数结果放回对应的调用。单次回复可提出多个工具调用，当前同步主循环逐个执行。这与第 03 章中多个工作线程并行执行子任务是两种行为。

`core/agent.py` 保留基础执行版本，`core/hooks_agent.py` 是加入事件的版本，命令行使用 `core/mem_agent.py`。`core/protocols.py` 通过 `ChatModel`、`Subscriber` 描述模型和订阅者需要提供的接口。只提供 `chat` 方法的脚本对象也可以用于离线复现。`core/hooks.py` 提供事件总线，普通订阅者报错会被隔离，控制信号继续向外传递。审批靠这一点阻止工具执行。

## 参数和默认行为

下面均指 `miniagent.cli run`，直接构造 Python 对象的默认值可能不同。

| 参数 | 默认或选项 | 实现边界 |
|---|---|---|
| `--provider`、`--model` | 默认 dashscope 和 qwen-max，另有 deepseek 和 deepseek-chat | `--base-url` 覆盖目标地址，`--api-key-env` 指定从哪个环境变量读密钥。使用可信地址 |
| `--system`、`--tools` | 可替换系统提示词。默认工具 `now,add` | 逗号分隔。只有已导入注册的工具类才能按名称加载 |
| `--max-steps`、`--max-tool-calls` | 10 轮、32 次 | 分别限制主循环和本次任务的工具请求。剩 1 次却申请 2 次时整批执行 0 次 |
| `--loop-window`、`--loop-period` | 重复 3 次、最长周期 2 | 可识别 AAA、ABABAB。周期可选 1、2、3，窗口 0 关闭。合法轮询也可能被拦 |
| `--max-retries` | 2 次重试 | 同步 CLI 关闭内层重试。可重试错误最多发起 3 次尝试。设置 0 时只尝试一次 |
| `--context-tokens`、`--max-tokens` | 上下文估算 8000，任务用量预算默认关闭 | 前者决定一轮能送哪些消息，后者累计多轮用量，下一次调用前检查 |
| `--workdir`、`--rollback` | 默认不启用工作目录。手动策略 `never` 或 `ask` | 给工作目录后自动挂读写文件工具并建立检查点。手动回滚默认最多 3 次 |
| `--rollback-on-abort` | 默认关闭 | 需要工作目录。受控中止、异常、中断或显式关闭生成器时尝试恢复本轮 |
| `--approve` | `ask`、`auto` 或 `deny`，默认询问 | 按需要审批的动作生效。`deny` 不影响普通加法等无需审批的工具 |
| `--rag`、`--mcp-config` | 默认不加载 | 分别指向文本文件和可信服务配置 |
| `--verbose`、`--trace`、`--otel` | 默认关闭 | 终端事件、JSONL 跟踪和 OpenTelemetry。回放可以附加 `--trace-id` 筛选一次任务 |

### 保护机制如何计数

- `miniagent/runtime/retry.py` 将 JSON 对象按键排序并统一空白，保留数组顺序。解析失败时按原文比较。记录工具名与参数的指纹，命中重复模式时最后一次不派发。只针对模型请求做退避重试。大多数 4xx 直接失败，408、425、429 允许重试。
- `miniagent/runtime/budget.py` 收到开始事件重置统计。优先使用供应商用量，无用量时按消息估算。Token 与费用累计超过阈值才触发下一轮检查，最后一次调用可超过目标。额外摘要调用未纳入同一账本。Python API 还可设置步数和费用。
- `miniagent/runtime/approval.py` 对写文件、Python 沙箱、要求审批的 MCP 工具、匹配危险词的参数触发审批。交互输入 `y` 放行，拒绝或输入异常中止。关键词可能误拦或漏判。直接调用工具对象不会自动经过该订阅者。

## 工具目录与接入方式

| 名称 | 用途和输入 | 开启方式与局限 |
|---|---|---|
| `now`、`add` | 本机时间、两个数字 `a` 和 `b` 相加 | 默认加载。`miniagent/tools/demo_tools.py` |
| `read_file`、`write_file` | UTF-8 文本，参数 `path`、写入另需 `content` | `--workdir` 自动加载。写入会覆盖或新建文件。拒绝越出根目录和访问保留的 `.agent` |
| `list_tables`、`sql_query` | SQLite 表结构及 `query` | Python 中导入 `miniagent.tools.data_tools` 并配置 `db`。要求查询以 SELECT 开头，先取回结果再显示前 50 行。大结果仍占内存，应使用受限数据副本 |
| `web_search` | 搜索 `query`，默认 5 条，上限默认 10 条 | Python 中导入 `miniagent.tools.web_tools`，依赖 ddgs 和网络。每条返回标题、链接与摘要。搜索词会外发 |
| `python_sandbox` | `code`，可选 `timeout` | `--tools now,add,python_sandbox`。仅运行可信脚本 |
| 外部工具 | 服务声明的工具描述和参数 | `--mcp-config docs/mcp.local.json`。样例给模型开放 `local_add`、`local_echo` |
| 评测工具 | BFCL、GAIA、裁判与胜率 | `miniagent/tools/builtin/` 是独立 Python 调用入口，详见第 02 章 |

### 添加一个只读工具

`miniagent/core/tool.py` 的装饰器将名字映射到类，每个 Agent 自己保存工具实例。可以传工具名、含 `name` 的配置字典，或直接传 `BaseTool` 实例。下面可在项目根目录的 Python 里独立执行一次，无需模型。

```python
from miniagent.core.tool import BaseTool, tool

@tool("count_chars_demo")
class CountChars(BaseTool):
    description = "返回文本的字符数"
    parameters = {"type": "object", "properties": {"text": {"type": "string"}},
                  "required": ["text"]}

    def call(self, params, **kwargs):
        return str(len(self.parse_params(params)["text"]))

assert CountChars().call({"text": "原稿"}) == "2"
```

注册后通过 `tools=[CountChars()]` 交给 Python Agent。相同名称重复注册默认报错。工具自己校验参数与路径。若工具会写文件，还需声明 `declare_writes(params)` 的绝对路径列表并按需标记 `requires_approval = True`。漏掉声明的修改无法靠 Checkpoint 自动找回。若要在新 CLI 进程直接按名字使用，还要在装配阶段导入工具模块。

## Checkpoint 保留了哪些东西

`miniagent/checkpoint/checkpoint.py` 将 `.agent/checkpoints.db` 用作账本，将修改前的文件放在 `.agent/checkpoints/step-0000/` 等目录。`tool_calls` 按步骤和序号保留每次调用，`file_ops` 按步骤和文件保留首次写前状态。旧版工具表存在迁移逻辑。

| 时刻 | 当前文件 | 该步首次快照 | 该步工具记录数 |
|---|---|---|---|
| 开始 | V0 | 无 | 0 |
| 同一步第一次写 | V1 | V0 | 1 |
| 同一步第二次写 | V2 | V0 | 2 |
| 撤销整步 | V0 | 已清理 | 0 |

- `next_step` 结合账本确定下一步。主循环还考虑现有消息里最大的步号，避免跨任务误删。`rollback(0)` 表示撤销第 0 步及以后。直接调用时不能给负步号。
- 恢复会检查所需快照，从目标步骤起取每个路径最早的写前状态。原本不存在的文件删除，修改过的文件从副本复制回来。同步移除相应步骤的对话和账本记录。没有步号的用户问题保留。
- 丢失快照可在写回前拦住。多文件复制过程遇到磁盘错误仍可能只恢复一部分。保留现场并检查 `ckpt_error` 事件、`checkpoint_error` 结束原因和实际目录。不要共用工作目录或在恢复时手改同一文件。
- 工作目录里没有保存完整聊天会话。已发送的请求、外部数据库改动、MCP 远端写入和导出的图片不在文件回滚范围内。断电或进程被强制终止时也无法保证清理执行。

## Python 沙箱

`miniagent/tools/sandbox.py` 的 `check_source` 做语法树、导入、调用和路径检查。`run_code` 将允许的输入暂存到临时目录，使用 `-I -B -u` 启动独立解释器，精简子进程环境并分别读取标准输出和错误。`PythonSandbox.call` 将结果编码成字符串。正常结果含状态、说明、两路输出、图片和耗时。

| 项目 | 当前限制 |
|---|---|
| 代码和输入 | 代码最多 64 KiB，最多 16 个输入，输入合计 4 MiB |
| 运行 | 工具默认 10 秒，模型请求时默认限制在 1 至 30 秒。Python 直接调用的参数另看 `run_code` |
| 输出 | 标准输出与错误输出各 1 MiB，单路返回最多 4000 字符，超限终止直接子进程 |
| 图片等产物 | 最多 8 个，单个 4 MiB，合计 16 MiB。保留的产物由调用方清理 |
| 状态 | `ok` 成功、`rejected` 执行前拒绝、`timeout` 超时、`error` 运行或输出出错 |

Python API 的 `keep_dir` 或工具配置 `workdir` 用于输入和产物。CLI 文件工具的 `--workdir` 不会自动传给沙箱。此进程仍使用本机账户权限，缺乏操作系统级文件、网络、内存、磁盘和整个进程树的强制隔离。不要运行陌生来源的脚本。

## MCP 接入与超时

项目示例 `docs/mcp.local.json` 的内容如下。`{python}` 指当前解释器。配置本身可以启动程序，使用前要核对来源。

```json
{"command":"{python}","args":["-B","-m","miniagent.mcp.fake_server"],"allowed_tools":["add","echo"],"prefix":"local_","connect_timeout":30,"call_timeout":10}
```

1. `_mount_mcp` 只装配一个 stdio 服务，校验允许字段、非空工具清单和参数，可选 `cwd`。不写前缀时 CLI 默认 `mcp_`。
2. `miniagent/mcp/client.py` 通过后台事件循环把异步 SDK 接到同步调用。按远端原名过滤，未找到指定工具、规范化重名或与本地冲突时拒绝装配。Python API 可显式传额外环境，CLI 配置没有任意环境字段。
3. `miniagent/mcp/adapter.py` 转换名称、参数结构和文本结果，标记错误，限制结果文本到 16000 字符。CLI 工具调用前需要审批。启动服务发生在审批之前。
4. 连接与调用分别计时。样例连接 30 秒、调用 10 秒。排队也消耗调用时间，排队过期不再派发。已经派发的请求超时后，外部操作结果未知，先核对状态再考虑重试。退出时关闭桥和服务连接。

## 读懂一次失败

`done` 是正常结束。`budget`、`max_steps`、`tool_budget`、`rollback_budget` 分别代表预算、步数、工具和回滚上限。`loop` 表示重复模式，`rejected` 表示审批拒绝，`checkpoint_error` 表示存档或恢复错误。异常路径还会在事件中记录 `exception`。

命令行 `run` 正常返回 0，受控中止返回 2，常规错误返回 1，键盘中断返回 130。命令语法错误也可能由参数解析器返回 2，结合标准错误和跟踪判断。`eval` 有自己的验收规则，详见第 02 章。
