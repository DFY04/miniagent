# 04 服务、前端与可观测性

## 服务究竟提供了什么

MiniAgent 提供一个可以创建任务、查询状态和订阅事件的 FastAPI 应用。它与命令行共用部分模型和消息代码，默认使用独立执行器。最容易混淆的地方是 **HTTP 支持 SSE 事件流，模型默认仍可能一次返回整段文字**。

| 路径 | 用途 | 响应和例外 |
|---|---|---|
| `GET /health` | 进程存活检查 | 返回 `status` 和包版本，不调用模型，也不验证密钥有效性 |
| `POST /v1/runs` | 提交问题 | `question` 是必填非空字符串，可传 `session_id`，`max_steps` 为 1 到 50，默认 10。HTTP 202 返回 `run_id` 和 `session_id`，代表已接收 |
| `GET /v1/runs/{run_id}` | 查询任务快照 | 有状态、结束原因、最终回答、错误、事件数及时间等字段。找不到任务返回 404 |
| `GET /v1/runs/{run_id}/events` | 订阅 SSE 事件 | 先重放已有事件，再接收新事件。未知任务会在流中发送 `error` 事件 |

`miniagent/server/app.py` 的 `create_app` 支持注入 `runner`、`session_store`、`llm_factory` 和 `tools`。每个任务在后台线程中执行。`RunRegistry` 保存任务，`RunRecord` 保存事件与当前状态，条件变量用于等待新事件。`queued` 和 `running` 是中间态，`completed` 和 `error` 是终态。服务层能识别步数中止，不能仅凭 HTTP 202 判断任务完成。

## 本机调用

使用已有的 `server` 依赖组。先在第一个终端启动，然后在第二个终端调健康检查。服务默认监听 `127.0.0.1:8000`，可用 `MINIAGENT_HOST`、`MINIAGENT_PORT` 调整。以下均以项目根目录为起点。

```powershell
# 终端一，按 Ctrl+C 停止服务
python -X utf8 -m miniagent.server
```

```powershell
# 终端二，只有存活检查不会创建任务
$base = "http://127.0.0.1:8000"
Invoke-RestMethod "$base/health"
# 以下操作会尝试使用真实模型。请在服务进程启动前设置模型凭据
$body = @{ question = "用一句话解释回滚"; max_steps = 3 } | ConvertTo-Json
$run = Invoke-RestMethod -Method Post -Uri "$base/v1/runs" -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body))
# 观察整条事件流。任务结束后再取快照
curl.exe -N "$base/v1/runs/$($run.run_id)/events"
Invoke-RestMethod "$base/v1/runs/$($run.run_id)"
```

服务没有随附面向公网的身份校验、权限隔离和完整限流。仅在受信任的开发环境中使用。现场排错先检查任务快照的 `status`、`stop_reason` 与 `error`，再回到流里的最后一次工具和模型事件。

## 事件流与模型流

```text
服务发出 run_start
  → delta（显示用增量）
  → message（完整消息）
  → tool_call / tool_result（有工具时）
  → 后续消息或错误
  → run_end（检查状态与原因）
```

实际序列依回复而定，异常路径可以出现 `error`。每帧由事件名和一行 JSON 数据组成，以空行分隔。默认空闲约 15 秒会发心跳注释。客户端显示增量时不要把最后的完整消息再拼一次。重连会重放已存在的记录，需要处理重复显示。

| 模块 | 实际职责 |
|---|---|
| `miniagent/streaming/sse.py` | 接收分段字节或字符串，处理半行、跨块 UTF-8、结束标志，产出内容、工具片段、用量、结束等 `StreamDelta` |
| `miniagent/streaming/client.py` | `StreamingLLMClient.chat_stream` 用同步请求接收流。拿到第一块前有重试机会，开始接收后中途断流报错，避免重复输出 |
| `miniagent/streaming/async_client.py` | `AsyncLLMClient` 通过 httpx 提供 `achat`、`achat_stream`。异步上下文或 `aclose` 管理连接。需要调用方采用异步接口 |
| `miniagent/streaming/agent.py` | `collect_message` 合成消息，按索引拼接同一工具调用的片段。`StreamingAgent` 能通过回调发文字，工具请求完整后再执行 |
| `miniagent/server/runner.py` | `DefaultRunner` 发现客户端有 `chat_stream` 时使用流式 Agent。普通 `LLMClient` 没有此方法，回退到基础 Agent 并将完整回复包装成增量 |

### 会话能保留多久

`run_id` 标记一次执行，`session_id` 用来串起连续问题。`miniagent/server/sessions.py` 的 `SessionStore` 默认使用内存，可传路径用 JSONL 保存消息。启用会话存档只会保存消息，任务与事件仍驻留在进程。服务重启后旧任务 ID 不能用于继续订阅。

默认 HTTP 工具列表为空，命令行的审批、工具总额度、回滚、检索、MCP 和上下文策略没有整套复制到 HTTP。存储内部有锁，不能据此假定同一会话的并发任务有严格先后顺序。服务对接写操作前，先完成 [TODO](TODO.md) 的执行策略与租户隔离工作。

## 如何回看执行过程

| 方法 | 打开方式 | 回答的问题 |
|---|---|---|
| 控制台事件 | `run --verbose` | 现在执行到哪一步 |
| JSONL 跟踪 | `run --trace work/run.jsonl` 和 `replay work/run.jsonl` | 哪次模型请求触发哪个工具，发生了什么错误 |
| OpenTelemetry | `run --otel` 或 Python `miniagent.observability.attach` | 哪个步骤耗时、请求和工具调用规模、估算成本 |
| HTTP 事件 | `/v1/runs/{run_id}/events` | 某个在线任务当前的状态和输出 |

`miniagent/runtime/tracer.py` 负责事件落盘与时间线回放，源自课程参考实现。`miniagent/observability/bridge.py` 在事件总线上建立任务、步骤、模型、工具的跨度关系，处理重试和清理，提供 `summary`、`errors` 与 `shutdown`。`tracing.py` 管理跟踪提供者。`metrics.py` 定义下列五个指标。

| 指标 | 含义 |
|---|---|
| `miniagent.llm.tokens` | 按模型及输入、输出方向累计用量 |
| `miniagent.llm.duration` | 模型调用耗时分布，秒 |
| `miniagent.tool.duration` | 工具调用耗时分布，秒 |
| `miniagent.run.duration` | 按结束原因分组的任务耗时，秒 |
| `miniagent.cost.usd` | 按模型累计的估算费用 |

供应商提供的用量优先，其余按文本估算。`cost.py` 使用内置价格表和固定换算系数，未知模型会标记 `known=False`，值为零时不能据此判断免费。CLI 启用观测并不自动搭建远端采集器或监控页面。分享记录前应清除密钥、文件内容、用户问题和工具敏感参数。

## 前端、容器和持续集成

- **前端练习**　`fastapi-vue3-src/fastapi_vue3/vue3/src/App.vue` 是学生信息查询、分页、新增、编辑和删除页面。`fastapi-app/routers/student.py` 对应 `/student/selectAll`、`/student/selectPage`、`/student/add`、`/student/update`、`/student/delete/{stu_id}`。其 `main.py` 示例端口为 9090。该目录与 MiniAgent 的 `/v1/runs` 没有连接，不能用于演示 Agent 聊天、回滚或评测。
- **容器**　根目录 `Dockerfile` 基于 Python 3.12，安装 FastAPI、uvicorn 和当前包，容器内监听 8000，入口为 `miniagent.server.app:app`。构建前检查包含的源码、数据和忽略规则。此次未构建、推送或部署镜像。
- **CI**　`.github/workflows/tests.yml` 配置 Ubuntu、Python 3.10 和 3.12，针对 main 分支推送、指向 main 的拉取请求，也可手动触发。当前本地分支为 master，直接推到 master 不符合上述自动触发条件。工作流安装的可选依赖和本机有差异，不能把本机 528 项当成远端 CI 结果。

### 本机离线验证

```powershell
# 流式解析、HTTP 服务、观测和步数中止
python -m pytest -q miniagent/tests/test_p21_streaming.py miniagent/tests/test_p22_server.py miniagent/tests/test_p23_observability.py miniagent/tests/test_p24_server.py
```

这些检查使用测试客户端、模拟传输或可控模型。真实流的首字延迟、并发吞吐、长时间内存增长和线上监控均待测。
