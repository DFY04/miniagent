# MiniAgent 技术栈补厚方案 v1

> ⚠️ **2026-11-10 更新**：作者要求移除 L4（`miniagent/rag/` + `test_p24_rag.py`）——检索继续使用原有的
> `memory/vector_store.py`（DashScope embedding + Chroma 持久化），该文件全程未被修改。
> 下文所有 L4 相关条目仅作为当时的设计记录保留，对应代码已不在仓库里。

> 背景：有人评价「miniagent 技术栈太薄」。本文的判断是——**不薄在纵向代码量（14k 行 / 332 条测试），薄在横向层数**：
> 项目现在是「一个库 + 一个 CLI」，缺 2026 年业界认的系统形态（流式/异步、服务化、可观测、真实检索）。
>
> 原则：**不用「装框架」充数**。每补一层都必须是「自己写实现 + 离线测试 + 可跑 demo + 一个数字」。
> 这样既堵死「技术栈薄」的评价，又保住「从零实现、知道框架里发生了什么」的差异点。

---

## 0. 目标（可验收）

| # | 新增层 | 目录 | 一句话 | 离线可验收 |
|---|---|---|---|---|
| L1 | 流式 + 异步内核 | `miniagent/streaming/` | SSE 增量解析、token 级流式、asyncio 客户端、异步 Agent 循环 | demo 打印逐 token 流式 + 测试 |
| L2 | 服务化 | `miniagent/server/` + `Dockerfile` | FastAPI + SSE 端点 + 多会话 + 并发 + 错误事件 | TestClient 跑通全链路 |
| L3 | 可观测性 | `miniagent/observability/` | OpenTelemetry span/metrics，把现有 EventBus 事件桥成标准 trace + 成本记账 | InMemoryExporter 断言 span 树 |
| ~~L4~~ | ~~真实检索~~ | ~~`miniagent/rag/`~~ | **已按要求移除**（检索保持 `memory/vector_store.py` 的 Chroma 实现） | — |

**不改**：`core/`、`runtime/`、`checkpoint/`、`multiagent/`、`mcp/`、`tools/`、`eval/`、`evaluation/`、`docs/`、`memory/`。
**唯一允许 Lead 改的既有文件**：`pyproject.toml`（加可选依赖）、`README.md`（最后统一更新）。

---

## 1. 架构（新增层用 ★ 标出）

```mermaid
flowchart TB
    subgraph 交付面
        CLI[cli.py]
        API[★ FastAPI /v1 SSE<br/>miniagent/server]
        DOCKER[★ Dockerfile]
    end
    subgraph 运行时
        LOOP[Agent 主循环]
        ALOOP[★ AsyncAgent 主循环<br/>miniagent/streaming]
        BUS[EventBus]
    end
    subgraph 能力层
        LLM[LLMClient]
        SLLM[★ StreamingLLMClient / AsyncLLMClient]
        TOOLS[工具]
        MA[多智能体]
    end
    subgraph 横切
        TRACER[tracer JSONL]
        OTEL[★ OTel 桥<br/>miniagent/observability]
    end
    CLI --> LOOP
    API --> LOOP
    API --> ALOOP
    LOOP --> LLM
    ALOOP --> SLLM
    SLLM --> LLM
    LOOP --> BUS
    BUS --> TRACER
    BUS --> OTEL
```

---

## 2. 模块边界（写作用域，互不重叠）

| Lane | 归属目录 | 测试文件 | 备注 |
|---|---|---|---|
| L1 streaming | `miniagent/streaming/` | `miniagent/tests/test_p21_streaming.py` | 只新增；`StreamingLLMClient` 继承既有 `LLMClient` |
| L2 server | `miniagent/server/`、根目录 `Dockerfile`、`.dockerignore` | `miniagent/tests/test_p22_server.py` | 只新增；不依赖 L1 也能跑（有 fallback） |
| L3 observability | `miniagent/observability/` | `miniagent/tests/test_p23_observability.py` | 只新增；OTel 缺失时测试 skip |
| ~~L4 rag~~ | ~~`miniagent/rag/`~~ | ~~`miniagent/tests/test_p24_rag.py`~~ | **2026-11-10 已按要求移除** |

**禁止**：跨目录改动、修改既有测试、`git add/commit`、联网测试、在 import 时执行副作用（除工具注册外）。

---

## 3. 接口契约（跨 Lane 的唯一约定）

### 3.1 L1 → L2：流式客户端

```python
# miniagent/streaming/sse.py
@dataclass
class StreamDelta:
    kind: str                     # 'content' | 'tool_call' | 'usage' | 'finish'
    text: str = ''                # content 增量
    index: int = 0                # tool_call 的序号（并行工具调用）
    data: dict = field(default_factory=dict)  # usage / finish_reason / name / arguments 片段

def parse_sse_lines(lines: Iterable[bytes | str]) -> Iterator[StreamDelta]:
    """解析 OpenAI 兼容的 SSE 流。必须处理：data: 前缀、[DONE]、跨 chunk 的半行、空行、非 data 字段。"""
```

```python
# miniagent/streaming/client.py
class StreamingLLMClient(LLMClient):
    def chat_stream(self, messages, tools=None) -> Iterator[StreamDelta]: ...
    # 继承 chat()；chat() 默认仍走非流式（行为与老 LLMClient 完全一致）

# miniagent/streaming/agent.py
class StreamingAgent(Agent):
    """与 Agent 同签名、同 run() 语义（yield Message），额外支持：
       run(messages, on_delta=None) —— 每个 content 增量回调 on_delta(text)；
       结束时 yield 组装好的 assistant Message（function_calls 与并行工具调用不丢）。"""
```

验收：`python -m miniagent.streaming.demo`（离线 fake SSE server，逐 token 打印 + 工具调用流式拼接）。

### 3.2 L2：HTTP 契约

```
GET  /health                     -> {"status":"ok","version":...}
POST /v1/runs                    body: {"question": str, "session_id"?: str, "max_steps"?: int}
                                 -> {"run_id": str, "session_id": str}      # 202
GET  /v1/runs/{run_id}/events    -> text/event-stream
     event: run_start | delta | tool_call | tool_result | message | run_end | error
     data:  JSON（单行）；每 15s 发一次 : keepalive 注释
GET  /v1/runs/{run_id}           -> 运行状态与最终答案（非流式兜底）
```

`miniagent/server/runner.py` 定义：

```python
@dataclass
class RunEvent:
    event: str
    data: dict

class Runner(Protocol):
    def run(self, question: str, session_id: str, max_steps: int) -> Iterator[RunEvent]: ...
```

默认执行器 `DefaultRunner`：优先用 `miniagent.streaming.StreamingAgent`（`try/except ImportError`），否则退回 `core.agent.Agent`；LLM 由注入的 factory 提供，测试注入假 LLM。会话历史保存在 `SessionStore`（内存 + 可选 JSONL 落盘）。

验收：`TestClient` 起 app，假 LLM，断言 SSE 事件序列、会话第二轮能带上第一轮历史、未知 run_id 返回 404/事件 error、并发两个 run 互不串线。

### 3.3 L3：可观测性契约

```python
# miniagent/observability/__init__.py
def setup_tracing(service_name="miniagent", exporter=None) -> TracerProvider: ...
def attach(bus, provider=None, *, cost_table=None) -> Observability: ...
def shutdown() -> None: ...
def cost_of(model: str, input_tokens: int, output_tokens: int) -> float: ...
```

- span 名：`agent.run` / `agent.step` / `llm.chat` / `tool.call`；父子关系与 `step` 对齐；
- 属性用 OTel GenAI 语义约定：`gen_ai.operation.name`、`gen_ai.request.model`、
  `gen_ai.usage.input_tokens`、`gen_ai.usage.output_tokens`、`gen_ai.tool.name`、`cost.usd`；
- metrics：`miniagent.llm.tokens`（counter，model/type 维度）、`miniagent.llm.duration`（histogram）、
  `miniagent.tool.duration`、`miniagent.run.duration`、`miniagent.cost.usd`；
- 测试用 `InMemorySpanExporter` + `InMemoryMetricReader` 断言，不联网、不落盘。

验收：`python -m miniagent.observability.demo` 打印 span 树与成本汇总。

### 3.4 L4：检索契约（已移除）

> **2026-11-10：L4 已按要求移除**，`miniagent/rag/` 与 `test_p24_rag.py` 已从仓库删除（备份在
> `E:\agent-study\_backup\removed_rag_20261110\`）。检索回到 `memory/vector_store.py` 的
> `DashScopeChromaRAG`（Chroma 持久化 + DashScope embedding），本文件下方不再保留 L4 的接口描述。

---

## 4. 所有 Lane 的硬约束

1. **离线**：测试不联网（本地 `http.server` / `httpx.MockTransport` / fake 对象都行）。
2. **Python 3.10+**，Windows 可跑；`from __future__ import annotations` + 类型注解。
3. **可选依赖**：FastAPI / uvicorn / OTel SDK / rank_bm25 缺失时，对应测试 `pytest.importorskip`，核心 import 不得失败。
4. **不新增核心依赖**：`pyproject.toml` 的 dependencies 保持只有 `datasets` + `python-dotenv`；新层进 optional-dependencies（Lead 统一加）。
5. **demo 可离线跑**：不填 API key 也能看到输出（用 fake LLM / 内置语料）。
6. **注释/文档中文**，与仓库现有风格一致；docstring 讲「为什么」而不只是「做什么」。
7. 结束时：`.\.venv\Scripts\python.exe -m pytest miniagent -q` 必须全绿（自己 lane 的测试 + 原有 332 条）。

---

## 5. 交付口径（写进 README 的数字）

| 指标 | 补厚前 | 补厚后（实际，2026-11-10 移除 L4 后） |
|---|---|---|
| 离线测试 | 332 | **415**（+83：p21 36 / p22 25 / p23 22） |
| 代码量 | 87 文件 / 14,185 行 | **142 文件 / 19,155 行** |
| Python 模块层 | core/runtime/... 共 9 个 | + `streaming` `server` `observability` |
| 运行形态 | 只有 CLI | CLI + HTTP/SSE 服务 + Dockerfile |
| 可观测 | 自写 JSONL | JSONL + OTel span/metrics/cost |
| 检索 | Chroma + DashScope（原有，未改动） | 原样保留（L4 已移除） |

---

## 6. 交付结果（2026-11-02 验收）

| Lane | 目录 | 测试 | demo 命令 | 状态 |
|---|---|---|---|---|
| L1 流式+异步 | `miniagent/streaming/`（6 文件 834 行） | 36 | `python -m miniagent.streaming.demo` | ✅ |
| L2 服务化 | `miniagent/server/`（5 文件 840 行）+ `Dockerfile` | 25 | `python -m miniagent.server` | ✅（Docker build 未在本机验证：daemon 未启动） |
| L3 可观测 | `miniagent/observability/`（6 文件 1,266 行） | 22 | `python -m miniagent.observability.demo` | ✅ |
| ~~L4 检索~~ | ~~`miniagent/rag/`~~ | ~~48~~ | ~~`python -m miniagent.rag.demo`~~ | **2026-11-10 已移除** |

- 全量：`.\.venv\Scripts\python.exe -m pytest miniagent -o addopts="" -q` → **415 passed**（离线；移除 L4 后）
- 打包：补了 `[build-system]` + `[tool.setuptools.packages.find]`，`uv pip install -e .` 已验证可安装
- 可选依赖：`pyproject.toml` 新增 `stream` / `server` / `observe` 三组 extras；`rag` extra 恢复原样（chromadb + dashscope）
- 既有模块零改动：`git status` 里三层全是新增目录；唯一改动的既有文件是 `pyproject.toml`（extras + 打包配置）、`README.md`（本次）、`requirements.txt`（可选依赖注释）

### 已知边界（要在面试里主动说）

1. metrics 只在测试里用 `InMemoryMetricReader` 断言，未接 Prometheus / OTLP 后端；model 与真实 usage 需调用方注入。
2. 服务层无鉴权 / 限流 / TTL / 多副本；run 记录在内存；同 session 并发 run 会交错。
3. 流式只解析单行 `data:` 事件；重试只在首增量前，中途断流直接失败。
4. Dockerfile 已提供并做过静态审查，但本机 Docker daemon 未启动，**镜像构建未实测**。
