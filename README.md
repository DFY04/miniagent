# MiniAgent

[![tests](https://github.com/DFY04/miniagent/actions/workflows/tests.yml/badge.svg)](https://github.com/DFY04/miniagent/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Tests](https://img.shields.io/badge/tests-528%20passed-brightgreen)
![Offline](https://img.shields.io/badge/tests-offline%20only-informational)
![License](https://img.shields.io/badge/license-MIT-green)

MiniAgent 是给开发者用的 Python Agent 运行框架。把读写文件、计算或 MCP 工具交给模型后，开发者需要限制它能执行多少次，知道它为何停止，并能撤销本轮已登记的文件修改。

**一个可复现的例子**　模型在同一步把配置从 V0 连改成 V1、V2，接着重复同一请求。执行器拦下循环，开启 `--rollback-on-abort` 后恢复 V0，并让模型下次看不到已经撤销的工具结果。回归测试同时核对终止原因、文件内容和对话历史。

```powershell
# 在项目根目录运行，使用脚本模型，不请求外部 API
python -X utf8 -m miniagent.cli eval

# 额外验证本地 MCP 服务，输出可复查的报告
python -X utf8 -m miniagent.cli eval --mcp --report work/checks.md --json work/checks.json
```

[开发者指南与配置示例](docs/reliability.md) · [离线场景](miniagent/eval/reliability.py) · [集成测试](miniagent/tests/test_p24_integration.py)

[项目实现手册](docs/manual/README.md) · [评测与优化](docs/manual/02-evaluation.md) · [测试结果](docs/manual/05-testing.md) · [待办与验收标准](docs/manual/TODO.md) · [源码索引](docs/manual/07-index.md)

本地 Windows / Python 3.12 离线测试 528 项通过，其中可靠性升级新增 104 项，评测复跑和下载入口新增 9 项。测试编写和执行由 AI 完成。脚本模型用于验证执行和恢复行为，真实任务效果需单独评测。回滚仅覆盖已登记的本地文件。沙箱适用于可信脚本。

## 模块概览与历史记录

以下体量数据来自此前的课程项目阶段。本轮可靠性升级有 AI 辅助，最新配置和限制见上方开发者指南。

| 模块 | 内容 | 体量 |
|---|---|---|
| **主循环** `core/` | think → act → observe 循环、两级工具注册表、事件总线、上下文截断与摘要、带记忆的主循环 | 9 文件 / 875 行 |
| **可靠性设施** `runtime/` | tracer（落盘 + 回放）、token 预算、重试与死循环检测、审批闸门、回滚 | 8 文件 / 783 行 |
| **多智能体** `multiagent/` | 串行 handoff 编排 + 并行 fan-out 编排（核心文件 806 行） | 6 文件 / 1,339 行 |
| **checkpoint** `checkpoint/` | 快照存档 + 「对话上下文 ↔ 磁盘文件」双世界回滚 | 7 文件 / 807 行 |
| **工具与沙箱** `tools/` | SQLite 查询、文件工具、轻量 Python 沙箱（515 行，三层防护） | 5 文件 / 628 行 |
| **MCP 接入** `mcp/` | stdio 客户端 + 适配器 + 测试用 server，接入后核心零改动 | 5 文件 / 482 行 |
| **记忆与检索** `memory/` | 短期记忆、embedding、内存向量库 | 4 文件 / 303 行 |
| **评测** `eval/` | 端到端 harness：准确率 / 步数 / token / p50·p95 / 失败分类 | 3 文件 / 473 行 |
| **流式 + 异步** `streaming/` | SSE 增量解析（半行/UTF-8/并行 tool_call 碎片）、流式客户端、httpx 异步客户端、流式 Agent | 6 文件 / 834 行 |
| **服务化** `server/` + `Dockerfile` | FastAPI + 手写 SSE（重放/keepalive/并发）+ 多会话 + 容器 | 5 文件 / 840 行 |
| **可观测** `observability/` | OpenTelemetry span 树 + 5 个指标 + 成本表 + EventBus 桥 | 6 文件 / 1,266 行 |
| **测试** `tests/` | 离线、确定性、不烧 API（新增 83 条） | 23 文件 / **415 条** |

### 课程阶段的来源说明

我不想让这个项目被高估，也不想被误判：

- ✅ **代码**：早期版本按模块推进，`git log` 40 次提交 / 13 天可查，能看到「写练习稿 → 失败 → 参考 → 再实现」的过程。
- ⚠️ **设计蓝图**：整体分层方式与各阶段的验收标准来自课程；`runtime/tracer.py` 直接采用了课程提供的参考实现（`tracer_reference.py` 与之内容一致）。
- **建议优先阅读的三块**：并行编排的写冲突检测、checkpoint 的双世界回滚、沙箱的执行限制。这三块可以对照代码和回归用例阅读。

> 课程设计、参考实现与后续 AI 辅助修改应分别说明。

---

## 🎯 三个最值得展开聊的技术点

如果你只有 10 分钟，读这三个，它们是这个项目里唯一不是「标准实现」的部分：

### 1. 并行编排：在派活**前**拦写冲突，在动手**前**拍快照

多 worker 并发最容易出的不是性能问题，是**两个 worker 改同一个文件**、以及**回滚时存成了改后版本**。这两件事在「跑起来之后再检查」时都已经晚了。做法见 [核心设计 §7](#7-多智能体两种编排策略是兄弟不是继承链)。

### 2. checkpoint：让「对话上下文」和「磁盘文件」回到同一个时刻

只回滚消息列表会留下改了一半的文件，只回滚文件会让模型以为自己还处在旧步骤。做法是把两个世界交给**同一个 step 号**驱动，工具通过 `declare_writes` 声明式声明自己要改哪些文件——工具不需要认识 Checkpoint，存档模块也不需要认识工具。见 [核心设计 §4](#4-checkpoint上下文--文件两个世界一起回滚)。

### 3. 本地 Python 工具如何处理长输出

工具先做语法与路径检查，再启动独立的 Python 子进程。父进程并行读取标准输出、错误输出，在读取期间实施限额。超时或输出超限会终止直接子进程。见 [沙箱和上下文](docs/reliability.md#沙箱和上下文)。

---

## 技术决策记录（为什么这么选、代价是什么）

面试里最常被追问「为什么不用 X」，这里先把答案写下来。**每一条都有取舍，没有一条是白拿的。**

| 决策 | 我选了 | 替代方案 | 为什么 | 代价 |
|---|---|---|---|---|
| 横切关注点挂载方式 | **事件总线订阅者** | 直接写进主循环 | 5 个特性 × 主循环 = 5 处修改，主循环很快变意大利面 | 多一层间接，读代码要跳一次 |
| 并行用线程还是协程 | **线程**（执行器可注入） | asyncio | LLM 调用是 I/O，GIL 会释放；线程池代码更直白，测试可注入同步执行器 | 并发上限要自己管，没有结构化并发 |
| 同一成员能否并发 | **默认不并发** | 全并发 | LLM client 未必线程安全，同一成员的连续调用需要顺序 | 牺牲一部分并行度 |
| 工具异常的处置 | **永不抛异常，包装成 observation** | 抛出去终止任务 | 单次工具失败不该杀死整个任务，模型可以换策略 | 模型可能反复调用同一个失败工具（补了 LoopDetector） |
| 工具如何声明写操作 | **工具自己 `declare_writes`** | Agent 解析参数猜 | 工具最清楚自己会写什么；解耦 checkpoint 与工具实现 | 工具作者可能漏声明 |
| trace 计时 | **`perf_counter`** | `time.time` | 单调时钟，不被系统对时跳变影响 | 无法直接和 wall clock 对齐 |
| 重复调用检测 | **参数 md5**（跨进程稳定） | 内置 `hash()` | `hash()` 每次进程启动都变，跨进程无法复现 | 先规范化 JSON 键顺序和空白，合法轮询仍可能误报 |
| MCP 的 async/sync 桥 | **后台线程常驻事件循环 + Future 桥接** | 全项目改 async | 核心 API 保持同步，接入第三方能力时 `agent.py` / `tool.py` 零改动 | 多一个线程，排错复杂 |
| 流式的重试边界 | **只在首增量前重试** | 断流后重连 | 已经 `yield` 过 token 再重连 = 用户看到重复输出 | 中途断流只能报错，长回答更脆 |
| SSE 实现 | **手写 `StreamingResponse`** | `sse-starlette` | 需要「晚连先重放 + 流内 error」，框架封装后反而难改；少一个版本耦合点 | 心跳/重连要自己写 |
| 检索评测口径 | **文档级去重** | chunk 级 | 同一文档多块会重复计分、recall 虚高，不同分块策略不可比 | 丢掉了「第几块命中」的信息 |
| 成本口径 | **固定汇率 + 元/千 token 价格表** | 实时汇率 / 厂商账单 | 可复现、可断言；可观测要的是量级不是财务精度 | 与真实账单有固定偏差 |
| OTel provider | **显式返回、不覆盖全局** | `set_tracer_provider` | 库里不该劫持宿主进程的全局 tracer | 调用方要自己传 provider |

---

## 核心设计（这几条可以往深里问）

### 1. 横切关注点用事件总线挂载，而不是写进主循环

跟踪、预算记账和审批订阅事件。主循环直接控制重试、工具次数和回滚步号。

- **为什么**：5 个特性 × 主循环 = 5 处修改，主循环很快变成意大利面
- **代价**：多一层间接（读代码要跳一次）
- **不这么做会怎样**：每加一个特性都要改核心循环，回归风险极高

### 2. 两级工具注册表

全局 `TOOL_REGISTRY` 存「类」，每个 Agent 的 `tool_map` 存「实例」。

- 类定义一次全局共享；实例在创建 Agent 时按需带 `cfg`，不同 Agent 之间互不影响
- 对应 qwen-agent 的 `TOOL_REGISTRY` + `function_map`，这里做了显式简化

### 3. 工具「永不抛异常」+ 凡 LLM 可控的数值都 clamp

- `BaseTool.call()` 永远返回字符串，失败也包装成 observation 回给模型 → 工具炸了不会炸掉主循环
- LLM 能传的参数一律在服务端夹到安全区间（超时上限、预算、重试次数）→ 否则模型传个 `timeout=99999` 就把保护拆了

### 4. checkpoint：上下文 + 文件，两个世界一起回滚

- 工具用 `declare_writes(params)` **声明**「我这次会改哪些文件」，Agent 在动手**前**存档
- 工具不需要认识 Checkpoint（解耦）；回滚时把消息列表截断 + 文件从影子目录恢复
- 步号由 Agent 的循环变量显式驱动（`begin_step`），保证「上下文第几步」和「文件第几步」永远对齐
- 一步内可以调多个工具：`tool_calls` 用 `(step, seq)` 复合主键，旧库文件会自动迁移

### 5. 轻量沙箱

独立临时目录、最小环境、超时和输出上限用于降低误操作影响。子进程仍以当前账户运行，没有操作系统级的文件、网络、内存或磁盘隔离。请仅运行可信代码。

### 6. 记忆与上下文：三种手段分清楚各自的职责

- **截断**：优先保留当前问题与最近完整的工具请求及返回，超长结果保留首尾
- **摘要**：把早期消息压成一段，省 token 但可能失真
- **短期记忆 + RAG**：需要「记得住又查得到」时用，成本最高

历史窗口使用本地估算。主循环计费预算优先读取供应商返回的用量，缺失时按消息文本估算。

### 7. 多智能体：两种编排策略是**兄弟**，不是继承链

`Orchestrator`（串行/共享上下文）与 `FanOutOrchestrator`（并行/上下文隔离）都继承 `MultiAgentHub`，但**互相不 import**，且有测试盯着这条约束。

| | 串行 `Orchestrator` | 并行 `FanOutOrchestrator` |
|---|---|---|
| 谁决定下一步 | LLM 每轮选人（handoff） | planner 一次拆完，执行器并发 |
| 上下文 | **共享**一条时间线 | **隔离**，每人只见自己的子任务 |
| 核心难题 | 身份转换：别人的话算 user 还是 assistant | 结果归位 / 并发上限 / 部分失败 / 写冲突 |
| 适合 | 辩论、评审、接力 | 批量处理、多路调研 |

两条路线的分水岭：**共享上下文换来「互相看见」，代价是「身份混乱」；隔离换来「简单干净」，代价是「看不见彼此」。**

并行侧额外做了三件「副作用」护栏：**派活前查写冲突**（跑起来再发现就晚了）、**动手前快照**（否则存的是改后版本）、**执行器可注入**（测试用同步执行器，不起线程、结果确定）。

### 8. MCP 接入：只加了一个适配器，核心零改动

`mcp/` 把任意 MCP server（stdio）的工具变成普通 `BaseTool`，`tools=mcp.tools` 就能挂：

| 要翻译的 | 怎么翻 |
|---|---|
| 工具名 | 净化成 `^[a-zA-Z0-9_-]{1,64}$`（可加 `prefix` 防多 server 重名） |
| `input_schema` | 只留 `type / properties / required` —— 丢掉 `$schema`、`title`，否则部分厂商 API 直接 400 |
| `CallToolResult` | 块列表 → 字符串；图片/资源只回报占位，不把 base64 塞进上下文 |

真正难的只有一处：**MCP SDK 是 async，`BaseTool.call()` 是 sync**。做法是后台线程跑一个常驻协程，主线程通过队列投递请求并同步等结果。注意不能「在主线程建连接、在后台线程用」——anyio 的 task group 进入与退出必须在同一个 task 里。

> **这一条本身就是「接口设计是否合格」的证明**：第三方能力接进来，`core/agent.py` 和 `core/tool.py` 一行没改。

---

## 技术栈补厚：从「一个库」到「一个系统」（2026-11）

> 起因：有人看完项目说「技术栈太薄」。复盘后的判断是——**薄的不是代码量，是横向层数**：
> 项目原来是一个「库 + 一个 CLI」，缺的是 2026 年业界认的系统形态。
> 所以补了三层。每层都满足三条硬标准：**自己写实现（不是装框架）、有离线测试、有不联网 demo**。
> 检索仍用原来的 `memory/vector_store.py`（DashScope embedding + Chroma 持久化），没有改动。

### 补了什么

| 层 | 目录 | 核心实现（不是 import 现成框架） | 验证 |
|---|---|---|---|
| **流式 + 异步** | `streaming/` | `parse_sse_lines()` 处理跨 chunk 半行 / CRLF / UTF-8 被切开 / 并行 `tool_call` 碎片；`StreamingLLMClient` 只在「还没吐出第一个增量」前重试（否则会重复输出）；`AsyncLLMClient`（httpx，可注入 transport）；`StreamingAgent` 与 `Agent.run` 同语义 | 36 条测试 + `python -m miniagent.streaming.demo` |
| **服务化** | `server/` + `Dockerfile` | FastAPI + **手写 SSE**（晚连上先重放缓冲、15s `keepalive`、断线重连不丢事件）；run 注册表 + 后台线程 + 条件变量；多会话历史可 JSONL 落盘 | 25 条测试（TestClient 全链路）+ `python -m miniagent.server` |
| **可观测** | `observability/` | 把既有 EventBus 事件桥成 OTel span 树 `agent.run > agent.step > llm.chat / tool.call`；GenAI 语义属性；token / latency / cost 五组指标；四模型价格表（未知模型 `known=False` 而不是静默 0） | 22 条测试（InMemory exporter 断言）+ `python -m miniagent.observability.demo` |

**数字**：332 → **415 条离线测试**（+83）；14,185 → **19,155 行**；87 → **142 个 Python 文件**。

### 为什么这不算「装几个框架充数」

1. **每层都有实现**：SSE 分帧、span 父子关系、成本折算都在本项目里；框架只是可选依赖。
2. **每层都有离线测试**：不联网、不烧 API。新增 83 条测试 2 秒左右跑完（`pytest miniagent/tests/test_p2[1-3]*`）。
3. **每层都有不联网 demo**：fake SSE server、假 LLM，`python -m` 直接看输出。
4. **每层都写了边界**：见文末「诚实的边界」——比如 metrics 没接 Prometheus、SSE 只解析单行 data。

### 两个可以往深里问的点

- **流式重试为什么只在首增量前**：一旦 `yield` 过 token，重连会把同一段输出重复给用户；宁可失败，也不给用户看重复答案。
- **SSE 为什么手写而不上 `sse-starlette`**：需要「新客户端先重放历史事件再跟实时流」和「未知 run_id 在流内发 error」，这两件事框架封起来反而难改；顺带避开 starlette 版本耦合。

### demo 的真实输出（可直接复现，不联网）

```text
# python -m miniagent.observability.demo
agent.run [model=qwen-plus, in=71, out=28, cost.usd=1.57e-05, reason=done]
  agent.step [agent.step=0]
    llm.chat [in=26, out=14, cost.usd=6.78e-06]
    tool.call [tool.name='echo']
  agent.step [agent.step=1]
    llm.chat [in=45, out=14, cost.usd=8.89e-06]
```

```text
# python -m miniagent.streaming.demo（本地 fake SSE server，不联网）
  <- step 0: assistant 请求工具 get_weather({"city": "杭州"})
  <- step 0: 工具 get_weather 返回 杭州：晴，25°C
杭州今天晴，气温25°C，适合出门。
  <- step 1: 最终回答（10 个 token 增量）
```

---

## 复盘：自己发现并修掉的 7 个洞

写完第一版之后按生产标准复盘，发现 7 处真问题。**这些不是设计时就想到的**，是回头读代码时才发现的——每一处都补了回归测试钉住：

| 洞 | 后果 | 修法 | 回归测试 |
|---|---|---|---|
| 沙箱只读 `open()` 可读任意绝对路径 | 模型能把 `.env` 的 API key 读进上下文 | 禁绝对路径 + 限定工作目录内，非字面量 fail closed | +7 |
| 预算只统计输出 token | 长上下文场景成本等于没管 | 订阅 `LLM_START` 记输入 prompt，输入 + 输出一起入账 | +2 |
| 上下文截断假设最后一条是 user | 实际常是 function，截断会切错位置 | 从后往前找真 user，工具调用尾巴整段保留 | +6 |
| `file_tools` 的 `root / 绝对路径` 吞掉 root | 模型能读写工作目录之外的文件 | resolve 后 `is_relative_to(root)` 校验 | +7 |
| checkpoint 用 `tool_calls.step` 单列主键 | 一步多工具时 IntegrityError | 改 `(step, seq)` 复合主键，旧库自动迁移 | +4 |
| 指数退避没有 jitter | 多 worker 会同步重试（惊群） | 加可注入 jitter，等待落在 `[wait, 2×wait)` | +3 |
| docstring 里残留备课痕迹 | 面试官翻到会觉得「这代码不是他写的」 | 清理 + 静态检查钉住 | +3 |

> 这 7 条比「我设计了一个完美系统」可信得多。**真实工程是写完发现漏了、补上、钉住。**

---

## 架构总览

```mermaid
flowchart TB
    subgraph 入口
        CLI[cli.py<br/>run / replay / eval]
        API[server/<br/>FastAPI + SSE]
        DOCKER[Dockerfile]
    end

    subgraph 核心
        LOOP[Agent 主循环<br/>think → act → observe]
        SLOOP[StreamingAgent<br/>流式主循环]
        REG[工具注册表<br/>TOOL_REGISTRY + tool_map]
    end

    subgraph 能力层
        LLM[LLM 适配器<br/>OpenAI 兼容直连]
        SLLM[StreamingLLMClient<br/>AsyncLLMClient]
        TOOLS[工具<br/>SQL / 文件 / 沙箱]
        MEM[记忆<br/>短期窗口 / RAG]
        MA[多智能体<br/>串行 · 并行]
    end

    subgraph 横切关注点（事件订阅者）
        TRACER[tracer]
        BUDGET[budget]
        RETRY[retry]
        APPROVAL[approval]
        ROLLBACK[rollback]
        OTEL[observability/<br/>OTel spans · metrics · 成本]
    end

    CLI --> LOOP
    API --> LOOP
    API --> SLOOP
    SLOOP --> SLLM
    SLLM --> LLM
    LOOP --> LLM
    LOOP --> TOOLS
    LOOP --> MEM
    CLI --> MA
    MA --> LOOP
    TRACER -.事件流.-> LOOP
    BUDGET -.事件流.-> LOOP
    RETRY -.事件流.-> LOOP
    APPROVAL -.事件流.-> LOOP
    ROLLBACK -.事件流.-> LOOP
    OTEL -.事件流.-> LOOP
    TRACER --> TRACE[(trace.jsonl<br/>可回放)]
    OTEL --> OTLP[(OTLP / Console<br/>span + metrics)]
```

**执行与观测**　主循环控制工具派发、重试和回滚。事件总线将运行过程传给跟踪、审批、预算和可观测组件。

---

## 快速开始

### 运行前提

**可以独立 clone 运行**，不依赖 `qwen_agent` 包。核心只需要 Python 3.10+ 和 `pytest`：

```bash
git clone https://github.com/DFY04/miniagent
cd miniagent
python -m venv .venv && .venv\Scripts\activate   # Windows
pip install -r requirements.txt
```

各模块可选依赖如下。
`mcp`（MCP 接入测试）、`matplotlib`（沙箱产图测试）、`chromadb` + `dashscope`（真实 RAG）、
`httpx`（异步客户端 / 服务化）、`fastapi` + `uvicorn`（服务化）、`opentelemetry-sdk`（可观测）。
也可以直接 `pip install -e ".[server,observe,rag,stream,dev]"`。

### 跑测试（不需要 API key、不联网）

```bash
python -m pytest miniagent -q
```

### 看离线 demo（全部不联网、不需要 key）

```bash
# 原有 3 个
python -m miniagent.multiagent.parallel_demo   # 并行编排：时间条会重叠，加速比 ≈3
python -m miniagent.tools.sandbox              # 沙箱：8 组真机输出（拒绝/超时/产图）
python -m miniagent.mcp.demo                   # MCP 接入：定义 → 挂载 → 调用（起本地子进程）

# 2026-11 补厚的 3 个（假 LLM / 本地 fake server / 内置语料）
python -m miniagent.streaming.demo             # 逐 token 流式 + tool_call 碎片拼接 + 异步客户端
python -m miniagent.observability.demo         # span 树 + OTel metrics + token/成本汇总
```

### 起 HTTP/SSE 服务

```bash
python -m miniagent.server                     # 默认 127.0.0.1:8000（MINIAGENT_HOST/PORT 可覆盖）

curl -s localhost:8000/health
curl -s -X POST localhost:8000/v1/runs \
     -H "Content-Type: application/json" \
     -d '{"question":"你好","session_id":"demo"}'
curl -N localhost:8000/v1/runs/<run_id>/events   # SSE：run_start → delta → message → run_end
```

```bash
# 容器（本机需先启动 Docker daemon；镜像内监听 0.0.0.0:8000）
docker build -t miniagent .
docker run --rm -p 8000:8000 -e DASHSCOPE_API_KEY=sk-xxx miniagent
```

### 跑真 Agent（需要 `.env` 里的 `DASHSCOPE_API_KEY`）

```bash
python -m miniagent.cli --help
python -m miniagent.cli run "你的问题"
python -m miniagent.cli run "文档该怎么切分" --rag miniagent/memory/asn.txt --trace trace.jsonl
python -m miniagent.cli replay trace.jsonl

# 打开 OTel 可观测：打印 span 树 + 本轮 token/成本汇总（需 pip install "miniagent[observe]"）
python -m miniagent.cli run "你的问题" --otel

# 换供应商（key 放 .env：DASHSCOPE_API_KEY / DEEPSEEK_API_KEY）
python -m miniagent.cli run "你的问题" --provider deepseek
```

> 换供应商只换一个 provider 参数，`llm.py` 内部把它展开成对应的 OpenAI 兼容端点（DeepSeek 走 `deepseek-chat`）。
> ⚠️ DeepSeek 必须用 `deepseek-chat`——`deepseek-reasoner`(R1) 不支持 function calling，而本项目的 Agent 靠它驱动工具。

---

## 离线测试

不调真实 LLM、不烧 API、不需要 key（用假 LLM + 假执行器；MCP 那组只起本地子进程）。`main` 分支的 CI 在 `ubuntu-latest` + Python 3.10/3.12 上跑全套。

| 测试文件 | 覆盖 | 条数 |
|---|---|---|
| `test_m1_offline.py` | 主循环 + 工具注册表 | 8 |
| `test_p01_hooks.py` | 事件总线 | 6 |
| `test_p02_context_truncate.py` | 上下文截断（最后一条是 tool/function 的边界） | 6 |
| `test_p05_tracer.py` | 事件落盘 + 回放 | 14 |
| `test_p06_budget.py` | 预算（输入 + 输出 token）与 off-by-one 边界 | 18 |
| `test_p07_retry.py` | 重试（含 jitter）+ 死循环检测 | 23 |
| `test_p09_approval.py` | 审批闸门 | 17 |
| `test_p10_checkpoint.py` | 存档 / 回滚 / 一步多工具 | 24 |
| `test_p10_file_tools.py` | 文件工具越界防护 | 7 |
| `test_p11_sandbox.py` | 沙箱三层防护（含绝对路径拦截） | 34 |
| `test_p14_orchestrator.py` | 串行编排（身份转换 / 分段合并） | 34 |
| `test_p15_parallel.py` | 并行编排（真并行 / 并发上限 / 部分失败） | 27 |
| `test_p16_parallel_writes.py` | 并行写安全（冲突须在执前拦 / 快照早于写入） | 20 |
| `test_p17_mcp.py` | MCP 接入（schema 清洗 / 挂载 / 端到端调用 / 生命周期） | 16 |
| `test_p18_llm_provider.py` | 供应商切换（cfg 形状 / key 来源 / 缺 key 早报错） | 11 |
| `test_p18_parallel_calls.py` | 一条回复里的并行 tool_calls 配对 | 7 |
| `test_p19_bfcl_tool.py` | BFCL 工具适配 | 3 |
| `test_p20_eval_benchmarks.py` | BFCL / GAIA 评测适配 | 8 |
| **`test_p21_streaming.py`** | **SSE 解析 / 流式客户端 / 异步客户端 / 流式 Agent** | **36** |
| **`test_p22_server.py`** | **FastAPI + SSE 全链路 / 会话 / 并发 / 错误事件** | **25** |
| **`test_p23_observability.py`** | **OTel span 树 / metrics / 成本 / 事件桥** | **22** |
| `test_vector_store.py` | RAG 原语（分块 / 余弦 / 内存向量库） | 14 |
| `test_docs_hygiene.py` | 文档卫生（禁止遗留备课痕迹） | 3 |
| `p02` `p03` `p04` `checkpoint` 内置 | 截断 / 摘要 / 记忆 / 存档 | 32 |
| `test_p24_*.py` | 运行时、快照、评测、沙箱、上下文、MCP 和服务状态回归 | 104 |
| `test_p25_regression.py` | 失败集复跑、基线保护、显式下载 | 9 |
| **合计** | | **528** |

其中几条是「看起来对但其实错」的回归测试，比如：

- **预算 off-by-one**：`max_steps=2` 必须正好跑 2 步，不能跑 3 步
- **快照必须早于写入**：断言影子目录里是**旧内容**（存成「改后」版本等于回滚失效）
- **真并行**：不写死毫秒数，而是同一份计划跑串行/并行两遍比墙钟（避免 flaky）
- **架构约束**：断言串行与并行两个模块**互相不 import**
- **MCP 挂载**：真起一个 MCP server 子进程，断言工具真的进了 `tool_map` 且被调通

---

## 评测：端到端 harness

| 层 | 状态 | 测什么 |
|---|---|---|
| 端到端 | ✅ 已实现（`eval/harness.py`） | 最后答案对不对：accuracy / 步数 / token / p50·p95 / 失败分类 |
| 开发者可靠性 | `eval/reliability.py` | 固定故障场景，核对真实副作用、结束原因和恢复情况 |
| 通用轨迹评测 | 规划中 | 工具选对没、参数对不对、顺序对不对、有没有多余调用；pass@k / pass^k |

为什么两层都要：端到端只告诉你「答错了」，轨迹层才告诉你「错在选工具、抽参数还是排序」。同一批任务过两层，才能把「碰巧答对」和「真的会用工具」分开。

**当前状态说明（不夸大）**：

- 端到端 harness 已实现：准确率、平均步数、平均 token、p50/p95 延迟、失败分类（`wrong_answer` / `empty_answer` / `exception`），并生成 markdown 报告。
- ⚠️ 仓库里的 `eval/report.md` 是**假 LLM demo 跑出来的示例**（`eval/demo.py` 内置的确定性假模型，用于验证 harness 本身），**不是任何真实模型的成绩**。
- 轨迹层**尚未接入真实模型**，也没有可复现的实验数据。

> 使用 `eval --live-cases` 可显式调用真实模型，传入的问题将发送给供应商，可能产生费用。

---

## 目录结构

```
miniagent/
  cli.py                统一入口（run / replay / eval）
  llm.py                LLM 适配器：OpenAI 兼容接口直连（urllib），含重试与 tool_call 解析
  core/
    message.py          Message / FunctionCall
    tool.py             ★ 两级注册表 + @tool + BaseTool
    agent.py            ★ 主循环 think → act → observe
    hooks.py            事件类型 + 控制流信号
    context.py          token 估算 + 上下文截断
    protocols.py        Protocol 类型（给 mypy）
    mem_agent.py        带记忆 + 存档的主循环
  streaming/            ★ 流式 + 异步：SSE 解析 / StreamingLLMClient / AsyncLLMClient / StreamingAgent
  server/               ★ 服务化：FastAPI + 手写 SSE + 多会话 + run 注册表
  observability/        ★ 可观测：OTel span 树 / metrics / 成本表 / EventBus 桥
  runtime/              事件订阅、重试与执行策略
    tracer.py  budget.py  retry.py  approval.py  rollback.py
  checkpoint/           快照存档 + 回滚 demo
  memory/               短期记忆 / embedding（离线玩具 + DashScope）/ 向量库
  tools/                SQLite 查询 / 文件 / 轻量沙箱
  multiagent/           成员名册基类 + 串行 handoff + 并行 fan-out
  mcp/                  MCP 接入（客户端 + 适配器 + 测试用 server）
  tests/                离线验收测试
Dockerfile              服务化镜像（python:3.12-slim）
TECH_STACK.md           2026-11 技术栈补厚方案（接口契约 / 写作用域 / 验收标准）
```

---

## 项目来源与边界

这个项目不是凭空设计的，也不是照抄的。把来源说清楚，是对读者的尊重，也避免高估它。

**来自课程/参考实现的部分**
- 整体架构蓝图（主循环 / 工具注册表 / 记忆 / 多智能体 / MCP 的分层方式）
- 各阶段的验收标准与测试用例设计
- 少量模块直接采用了课程提供的参考实现：`runtime/tracer.py` 与 `runtime/tracer_reference.py` 内容一致

**逐步实现和验证的部分**
- 除上述参考实现外，各模块代码均逐模块实现（git 历史 40 次提交 / 13 天，可见「写练习稿 → 失败 → 参考 → 再实现」的过程）
- 自己做的改造与踩坑：
  - **主循环**：显式 `max_steps` 参数化、工具异常转 observation 回灌模型
  - **并行编排**（`multiagent/parallel.py`，806 行）：写冲突在派活前检测、动手前快照，执行器可注入
  - **checkpoint**：对话上下文与磁盘文件用同一个 step 号同步回滚，`declare_writes` 声明式快照
  - **MCP 接入**：后台线程常驻事件循环 + Future 桥接 async SDK 与同步接口
  - **沙箱**：AST 静态检查 + 子进程超时 kill + 工作目录隔离三层防护
  - **技术栈补厚（2026-11）**：
    - `streaming/`：SSE 增量解析 + 流式重试边界（首增量前才重试）+ httpx 异步客户端 + 流式 Agent
    - `server/`：手写 SSE（晚连重放 / keepalive / 断线不丢）+ run 注册表 + 多会话
    - `observability/`：EventBus → OTel span 树 + 指标 + 成本表
- 踩过的坑与取舍记录在各模块的中文注释里

> 建议优先读 `multiagent/parallel.py`、`checkpoint/checkpoint.py`、`tools/sandbox.py`、`streaming/sse.py` 这几个改造最多的模块。

---

## 诚实的边界

这个项目有很多"没做"，写出来是为了不被追问时露怯：

- **沙箱不是真隔离**：静态检查拦不住 `__import__("o"+"s")` 这类运行时拼名字的绕过，防的是"手滑"不是"恶意"。
- **LLM 层是自写的简化版**：做 OpenAI 兼容的 chat / 流式 / 并行 tool_calls，但不处理各家方言差异
  （如 DashScope 原生 API 与兼容模式的差别），没有多模态、结构化输出（json_schema）、prompt caching。
- **流式只认单行 data**：OpenAI 兼容接口的实际形态；SSE 规范里多行 data 拼接不在契约内。
  且重试只发生在「还没吐出第一个增量」之前，中途断流直接失败（避免重复输出）。
- **服务层是单机玩具**：没有鉴权、限流、run TTL、多副本；run 记录在内存，进程重启即丢；
  同一 session 的并发 run 会交错写历史（建议客户端串行）；每个 run 一个线程，没有池化/背压。
- **可观测只到「能采」**：metrics 在测试里用 InMemory reader 断言，没接 Prometheus / OTLP 后端；
  模型用量缺失时使用本地估算。
- **评测只到「能测」**：端到端 harness 已实现并有失败分类，但**没有可复现的真实模型成绩**；轨迹层未接真模型。
  测试测确定性、评测测统计性，这两件事我分得清。
- **多智能体没接预算/追踪**：`budget.py`、`tracer.py` 尚未挂到 `multiagent/` 上，多轮/多并发的成本仍不受控。
- **并行收益有上限**：瓶颈在 API 延迟与限流；同一个成员默认不并发（防数据竞争）。
  离线 demo 的加速比是注入固定延迟测的，**不是真实 API 的加速比**。
- **没有真实用户**：这是个离线个人项目，没有上线、没有 QPS、没有灰度。缺的正好是生产流量这一课。

---

## 里程碑

沿 `M1 → M10` 一条线推进，每个里程碑都有独立验收测试：

| | 内容 | 状态 |
|---|---|---|
| M1 | 主循环 + 工具注册表 + LLM 适配器 | ✅ |
| M2 | 上下文截断 + 摘要压缩 + 短期记忆 + RAG | ✅ |
| M3 | Tracer（落盘 + 回放） | ✅ |
| M4 | 预算 / 重试 / 死循环检测 | ✅ |
| M5 | 审批闸门 + checkpoint/回滚 + 沙箱 | ✅ |
| M6 | 评测 harness | ✅（端到端已实现；轨迹层待接） |
| M7 | 多智能体编排（串行 + 并行） | ✅ |
| M8 | 技术栈补厚：流式/异步 + SSE 服务化 + OTel 可观测 | ✅（新增 83 条测试，总计 415） |
| M9 | 开发者可靠性升级与离线场景验收 | ✅（新增 104 项，本地共 519 项） |
| M10 | 评测复跑隔离、空集保护与安全下载入口 | ✅（新增 9 项，本地共 528 项） |

---

## 与 qwen-agent 的对应关系

| MiniAgent | qwen-agent |
|---|---|
| `core/tool.py` `TOOL_REGISTRY` / `@tool` | `tools/base.py` `TOOL_REGISTRY` / `register_tool` |
| `core/agent.py` `Agent.run()` | `agents/fncall_agent.py` `FnCallAgent._run` |
| `core/message.py` `Message` | `llm/schema.py` `Message` |
| `llm.py` `LLMClient` | `llm/base.py` `BaseChatModel`（本项目改为 OpenAI 兼容接口直连，不依赖 SDK） |
| `tools/sandbox.py` `PythonSandbox` | `tools/code_interpreter.py`（真容器） |
| `multiagent/hub.py` `MultiAgentHub` | `multi_agent_hub.py` `MultiAgentHub`（本项目把身份转换也提到了基类） |
