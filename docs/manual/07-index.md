# 07 源码索引

对本机 `miniagent/` 目录进行了静态扫描，共 **151 个 Python 文件**。其中 92 个实现、适配或示例文件，23 个包入口，36 个 pytest 收集文件。此处的数量只描述文件，不能换算成测试覆盖率。

## 测试文件与实际执行数

本次完整测试收集 528 项，全部通过。下表按实测日志归组。路径从仓库根目录开始。

| 测试路径 | 通过项数 |
|---|---:|
| `miniagent/checkpoint/test_checkpoint.py` | 7 |
| `miniagent/p02/test_p02.py` | 9 |
| `miniagent/p03/test_p03.py` | 10 |
| `miniagent/p04/test_p04.py` | 6 |
| `miniagent/tests/test_docs_hygiene.py` | 3 |
| `miniagent/tests/test_m1_offline.py` | 8 |
| `miniagent/tests/test_p01_hooks.py` | 6 |
| `miniagent/tests/test_p02_context_truncate.py` | 6 |
| `miniagent/tests/test_p05_tracer.py` | 14 |
| `miniagent/tests/test_p06_budget.py` | 18 |
| `miniagent/tests/test_p07_retry.py` | 23 |
| `miniagent/tests/test_p09_approval.py` | 17 |
| `miniagent/tests/test_p10_checkpoint.py` | 24 |
| `miniagent/tests/test_p10_file_tools.py` | 7 |
| `miniagent/tests/test_p11_sandbox.py` | 34 |
| `miniagent/tests/test_p14_orchestrator.py` | 34 |
| `miniagent/tests/test_p15_parallel.py` | 27 |
| `miniagent/tests/test_p16_parallel_writes.py` | 20 |
| `miniagent/tests/test_p17_mcp.py` | 16 |
| `miniagent/tests/test_p18_llm_provider.py` | 11 |
| `miniagent/tests/test_p18_parallel_calls.py` | 7 |
| `miniagent/tests/test_p19_bfcl_tool.py` | 3 |
| `miniagent/tests/test_p20_eval_benchmarks.py` | 8 |
| `miniagent/tests/test_p21_streaming.py` | 36 |
| `miniagent/tests/test_p22_server.py` | 25 |
| `miniagent/tests/test_p23_observability.py` | 22 |
| `miniagent/tests/test_p24_checkpoint.py` | 11 |
| `miniagent/tests/test_p24_context.py` | 11 |
| `miniagent/tests/test_p24_eval.py` | 13 |
| `miniagent/tests/test_p24_integration.py` | 16 |
| `miniagent/tests/test_p24_limits.py` | 23 |
| `miniagent/tests/test_p24_mcp.py` | 12 |
| `miniagent/tests/test_p24_sandbox.py` | 12 |
| `miniagent/tests/test_p24_server.py` | 6 |
| `miniagent/tests/test_p25_regression.py` | 9 |
| `miniagent/tests/test_vector_store.py` | 14 |
| **合计** | **528** |

## 命令行与模型

| 文件 | 作用 | 公开类、函数或复用入口 |
|---|---|---|
| `miniagent/cli.py` | 命令行解析，装配 run、replay、eval | `build_parser`、`cmd_run`、`cmd_replay`、`cmd_eval`、`main` |
| `miniagent/demo.py` | 未完成的工具类练习，语法错误见 S06 | 历史草稿或脚本 |
| `miniagent/llm.py` | 模型配置、协议转换与同步请求 | `build_llm_cfg`、`LLMClient` |

## 主循环、消息和工具接口

| 文件 | 作用 | 公开类、函数或复用入口 |
|---|---|---|
| `miniagent/core/agent.py` | 基础工具执行循环 | `Agent` |
| `miniagent/core/context.py` | 对话分组、预算裁剪与摘要 | `estimate_tokens`、`message_tokens`、`history_tokens`、`summarize`、`truncate`、`compress` |
| `miniagent/core/hooks.py` | 事件总线与控制信号 | `EventType`、`Event`、`ControlFlowSignal`、`ApprovalRejected`、`EventBus` |
| `miniagent/core/hooks_agent.py` | 加入事件通知的执行循环 | `Agent` |
| `miniagent/core/mem_agent.py` | 命令行的主执行循环 | `CheckpointError`、`Agent` |
| `miniagent/core/message.py` | 消息类型与多调用表示 | `FunctionCall`、`Message` |
| `miniagent/core/protocols.py` | 模型和订阅者的接口约定 | `ChatModel`、`Subscriber` |
| `miniagent/core/tool.py` | 全局注册、工具基类与写入声明 | `ToolError`、`tool`、`BaseTool` |

## 事件订阅与执行控制

| 文件 | 作用 | 公开类、函数或复用入口 |
|---|---|---|
| `miniagent/runtime/approval.py` | 审批策略与拒绝 | `ApprovalGate` |
| `miniagent/runtime/budget.py` | 任务用量统计与限制 | `BudgetExceeded`、`Budget` |
| `miniagent/runtime/practice.py` | 跟踪器练习，非默认入口 | `Tracer` |
| `miniagent/runtime/retry.py` | 请求退避与循环检测 | `NonRetryableError`、`is_permanent_http_error`、`LoopDetected`、`with_retry`、`LoopDetector` |
| `miniagent/runtime/rollback.py` | 解析手动回滚决定并限定步号 | `parse_target`、`clamp_target`、`RollbackGate` |
| `miniagent/runtime/tracer.py` | 记录 JSONL 和回放 | `Tracer`、`read_records`、`replay` |
| `miniagent/runtime/tracer_reference.py` | 课程参考实现 | `Tracer`、`read_records`、`replay` |

## 文件、账本和撤销示例

| 文件 | 作用 | 公开类、函数或复用入口 |
|---|---|---|
| `miniagent/checkpoint/checkpoint.py` | 快照、调用账本、迁移和恢复 | `Checkpoint` |
| `miniagent/checkpoint/demo.py` | 演示存档与文件变更 | `FakeLLM`、`write_file`、`main` |
| `miniagent/checkpoint/rollback_demo.py` | 演示指定步骤撤销 | `FakeLLM`、`WriteFileTool`、`run_with_rollback`、`main` |
| `miniagent/checkpoint/self_heal_demo.py` | 演示纠错后再运行 | `main` |
| `miniagent/checkpoint/walkthrough.py` | 逐步检查对话、账本、影子目录和磁盘 | `show_context`、`show_db`、`show_shadow`、`show_disk`、`snapshot_state`、`main` |

## 评测、判分、人工复核与分析

| 文件 | 作用 | 公开类、函数或复用入口 |
|---|---|---|
| `miniagent/eval/bfcl.py` | 数据集、模拟工具、匹配、导出和自检 | `load_jsonl`、`load_cases`、`BFCLDataset`、`to_tool_schema`、`SchemaTool`、`build_tools`、`run_case`、`values_equal`、`param_matches`、`parse_arguments`、`match_once`、`check_case`、`export_official`、`BFCLResult`、`run_bfcl`、`write_report`、`selftest`、`FakeLLM`、`run_fake`、`main` |
| `miniagent/eval/bfcl_tool.py` | 单步评测、导出与可选官方评估 | `BFCLEvaluationTool` |
| `miniagent/eval/demo.py` | 销售数据演示 | `SalesTableTool`、`FakeLLM`、`agent_factory`、`main` |
| `miniagent/eval/gaia.py` | 综合问答、标准化与分级统计 | `load_gaia`、`statistics`、`GAIADataset`、`normalize_answer`、`quasi_exact_match`、`partial_match`、`extract_final_answer`、`GAIAResult`、`run_gaia`、`write_report`、`main`、`selftest` |
| `miniagent/eval/harness.py` | 自定义题集统一跑分 | `load_cases`、`score`、`run_eval`、`write_report` |
| `miniagent/eval/human_review.py` | 人工评分和备注 | `review_items`、`save_review`、`main` |
| `miniagent/eval/judge.py` | 模型绝对打分 | `build_prompt`、`extract_json`、`parse_scores`、`judge_answer`、`run_judge`、`write_report`、`main` |
| `miniagent/eval/reliability.py` | 内置离线场景 | `_Script`、`run_suite`、`render_report` |
| `miniagent/eval/tesst.py` | 历史实验，导入即可能产生费用，见 A02 | 历史草稿或脚本 |
| `miniagent/eval/triage.py` | 失败归因、复跑、差异对比 | `rows_to_json`、`rows_from_json`、`classify`、`loose_pass_risks`、`analyze`、`save_regression`、`load_regression_ids`、`diff_regression`、`build_agent_factory`、`main` |
| `miniagent/eval/win_rate.py` | 双向换位胜率 | `build_prompt`、`parse_choice`、`pairwise_judge`、`compare_pair`、`run_win_rate`、`write_report`、`main` |

## 评测数据准备

| 文件 | 作用 | 公开类、函数或复用入口 |
|---|---|---|
| `miniagent/eval/cases/teet.py` | 显式 GAIA 下载，需凭据 | `main` |

## 工具调用基准适配层

| 文件 | 作用 | 公开类、函数或复用入口 |
|---|---|---|
| `miniagent/evaluation/benchmarks/bfcl/ast_matcher.py` | 复用本地参数匹配规则 | `check_case`、`param_matches`、`values_equal` |
| `miniagent/evaluation/benchmarks/bfcl/dataset.py` | 载入题目或已有样本 | `CATEGORY_FILES`、`BFCLDataset`、`load_cases` |
| `miniagent/evaluation/benchmarks/bfcl/evaluator.py` | 评估器入口 | `BFCLEvaluator` |
| `miniagent/evaluation/benchmarks/bfcl/metrics.py` | 汇总指标 | `BFCLMetrics` |

## 综合问答适配层

| 文件 | 作用 | 公开类、函数或复用入口 |
|---|---|---|
| `miniagent/evaluation/benchmarks/gaia/dataset.py` | 载入题目或已有样本 | `GAIADataset`、`load_gaia`、`statistics` |
| `miniagent/evaluation/benchmarks/gaia/evaluator.py` | 评估器入口 | `GAIAResult`、`run_gaia` |
| `miniagent/evaluation/benchmarks/gaia/metrics.py` | 汇总指标 | `GAIAMetrics` |
| `miniagent/evaluation/benchmarks/gaia/quasi_exact_match.py` | 复用答案标准化和匹配 | `normalize_answer`、`partial_match`、`quasi_exact_match` |

## 已有样本读取与裁判接口

| 文件 | 作用 | 公开类、函数或复用入口 |
|---|---|---|
| `miniagent/evaluation/benchmarks/data_generation/dataset.py` | 载入题目或已有样本 | `load_generated` |
| `miniagent/evaluation/benchmarks/data_generation/llm_judge.py` | 复用裁判逻辑 | `judge_answer`、`run_judge` |
| `miniagent/evaluation/benchmarks/data_generation/win_rate.py` | 复用换位对比逻辑 | `compare_pair`、`run_win_rate` |

## 课程示例和检查脚本

| 文件 | 作用 | 公开类、函数或复用入口 |
|---|---|---|
| `miniagent/examples/agent_checkpoint_demo.py` | 脚本演示 Agent 和回滚门 | `FakeLLM`、`build_llm`、`ScriptedGate`、`main` |
| `miniagent/examples/agent_hook_demo.py` | 跟踪、预算、审批和错误订阅者 | `tracer_llm_start`、`tracer_llm_end`、`budget_llm_end`、`approval_tool_start`、`buggy_handler`、`main` |
| `miniagent/examples/agent_hooks_demo.py` | 查看模型、工具、检索与结束事件 | `on_llm_start`、`on_llm_end`、`on_tool_start`、`on_tool_end`、`on_rag_end`、`on_run_end`、`main` |
| `miniagent/examples/agent_hooks_demo_fixed.py` | 订阅者练习修订版 | `tracer`、`approval`、`main` |
| `miniagent/examples/m1_data_agent.py` | 基础数据工具练习 | `Interg`、`main` |
| `miniagent/examples/mem_agent_check.py` | 观察模型收到的消息 | `SpyLLM`、`main` |
| `miniagent/examples/rag_probe.py` | 真实检索的 Top-1 和 Top-3 检查 | `main` |
| `miniagent/examples/rag_quickstart.py` | 真实向量检索入门 | `main` |
| `miniagent/examples/tool_mount_demo.py` | 演示装配、参数和工具异常 | `hr`、`EchoTool`、`BoomTool`、`NotDecoratedTool`、`OneShotLLM`、`main` |
| `miniagent/examples/tool_mount_real.py` | 真实模型的工具装配示例 | `show_schemas`、`run_round`、`main` |

## 外部工具连接

| 文件 | 作用 | 公开类、函数或复用入口 |
|---|---|---|
| `miniagent/mcp/adapter.py` | 外部工具描述与结果转换 | `safe_function_name`、`clean_schema`、`result_to_text`、`MCPTool` |
| `miniagent/mcp/client.py` | stdio 客户端和同步桥 | `_Bridge`、`MCPClient` |
| `miniagent/mcp/demo.py` | 工具发现和调用示例 | `OneShotLLM`、`hr`、`main` |
| `miniagent/mcp/fake_server.py` | 本地回显、加法和错误服务 | `echo`、`add`、`boom` |

## 记忆与向量存储

| 文件 | 作用 | 公开类、函数或复用入口 |
|---|---|---|
| `miniagent/memory/embedders.py` | 离线哈希及远端嵌入 | `HashEmbedder`、`DashScopeEmbedder` |
| `miniagent/memory/short_term.py` | 原始消息与模型输入 | `ShortTermMemory` |
| `miniagent/memory/vector_store.py` | 内存相似度检索与持久集合 | `DashScopeChromaRAG`、`chunk_text`、`cosine`、`VectorStore` |

## 多个 Agent 协作

| 文件 | 作用 | 公开类、函数或复用入口 |
|---|---|---|
| `miniagent/multiagent/demo.py` | 串行演示 | `ScriptedLLM`、`FixedLLM`、`dump`、`hr`、`build`、`main` |
| `miniagent/multiagent/hub.py` | 成员管理和对话视角转换 | `MultiAgentHub` |
| `miniagent/multiagent/orchestrator.py` | 串行选人交接 | `Orchestrator` |
| `miniagent/multiagent/parallel.py` | 拆分任务、检查写冲突、分批执行与汇总 | `SubTask`、`TaskResult`、`ParallelReport`、`PlanError`、`TaskExecutor`、`SyncExecutor`、`ThreadExecutor`、`parse_plan`、`normalize_path`、`find_write_conflicts`、`FanOutOrchestrator` |
| `miniagent/multiagent/parallel_demo.py` | 并行任务时间线演示 | `PlannerLLM`、`WorkerLLM`、`SynthLLM`、`hr`、`gantt`、`print_report`、`run_round`、`main` |

## 追踪、指标、费用

| 文件 | 作用 | 公开类、函数或复用入口 |
|---|---|---|
| `miniagent/observability/bridge.py` | 总线挂载与生命周期 | `Observability`、`attach`、`shutdown` |
| `miniagent/observability/cost.py` | 单价、换算与未知模型标志 | `Cost`、`price_of`、`cost_of` |
| `miniagent/observability/demo.py` | 观测链路示例 | `EchoTool`、`FakeLLM`、`main` |
| `miniagent/observability/metrics.py` | 用量、耗时和成本仪表 | `Instruments`、`setup_metrics`、`build_instruments`、`Metrics` |
| `miniagent/observability/tracing.py` | 跟踪提供者与跨度树 | `setup_tracing`、`get_tracer`、`record_span_error`、`format_span_tree` |

## 上下文计算示例

| 文件 | 作用 | 公开类、函数或复用入口 |
|---|---|---|
| `miniagent/p02/token_demo.py` | 文本长度估算练习 | `main` |

## HTTP 服务

| 文件 | 作用 | 公开类、函数或复用入口 |
|---|---|---|
| `miniagent/server/__main__.py` | 本机服务启动 | `main` |
| `miniagent/server/app.py` | HTTP 路由和任务事件记录 | `RunRecord`、`RunRegistry`、`RunRequest`、`format_sse`、`create_app` |
| `miniagent/server/runner.py` | Agent 输出转换为服务事件 | `RunEvent`、`Runner`、`_AgentFailure`、`DefaultRunner` |
| `miniagent/server/sessions.py` | 内存会话和可选 JSONL 存储 | `SessionStore` |

## 流式与异步接口

| 文件 | 作用 | 公开类、函数或复用入口 |
|---|---|---|
| `miniagent/streaming/agent.py` | 聚合消息与增量回调 | `collect_message`、`StreamingAgent` |
| `miniagent/streaming/async_client.py` | 异步请求、异步流与清理 | `_RetryableStreamError`、`AsyncLLMClient`、`httpx_available` |
| `miniagent/streaming/client.py` | 同步流式请求 | `StreamingLLMClient` |
| `miniagent/streaming/demo.py` | 本地模拟数据流演示 | `_FakeSSEHandler`、`GetWeatherTool`、`main` |
| `miniagent/streaming/sse.py` | 跨块解析与工具参数分片 | `StreamDelta`、`parse_sse_lines` |

## 独立工具

| 文件 | 作用 | 公开类、函数或复用入口 |
|---|---|---|
| `miniagent/tools/data_tools.py` | 查看本地表结构与 SQL 查询 | `ListTables`、`SqlQuery` |
| `miniagent/tools/demo_tools.py` | 时间与加法 | `NowTool`、`AddTool` |
| `miniagent/tools/file_tools.py` | 限定工作目录的读写 | `_FileTool`、`ReadFileTool`、`WriteFileTool` |
| `miniagent/tools/sandbox.py` | Python 脚本检查与受限执行 | `SandboxRejected`、`check_source`、`run_code`、`PythonSandbox` |
| `miniagent/tools/web_tools.py` | 联网检索，依赖 ddgs | `WebSearch` |

## 评测封装

| 文件 | 作用 | 公开类、函数或复用入口 |
|---|---|---|
| `miniagent/tools/builtin/bfcl_evaluation_tool.py` | 工具基准入口 | `BFCLEvaluationTool` |
| `miniagent/tools/builtin/gaia_evaluation_tool.py` | 综合问答入口 | `GAIAEvaluationTool` |
| `miniagent/tools/builtin/llm_judge_tool.py` | 模型打分入口 | `LLMJudgeTool` |
| `miniagent/tools/builtin/win_rate_tool.py` | 两组答案胜率 | `WinRateTool` |

## 包入口

以下文件用于包初始化、导出接口或标识命名空间。子模块和命令的实际行为以对应正文为准。

- `miniagent/__init__.py`
- `miniagent/checkpoint/__init__.py`
- `miniagent/core/__init__.py`
- `miniagent/eval/__init__.py`
- `miniagent/evaluation/__init__.py`
- `miniagent/evaluation/benchmarks/__init__.py`
- `miniagent/evaluation/benchmarks/bfcl/__init__.py`
- `miniagent/evaluation/benchmarks/data_generation/__init__.py`
- `miniagent/evaluation/benchmarks/gaia/__init__.py`
- `miniagent/examples/__init__.py`
- `miniagent/mcp/__init__.py`
- `miniagent/memory/__init__.py`
- `miniagent/multiagent/__init__.py`
- `miniagent/observability/__init__.py`
- `miniagent/p02/__init__.py`
- `miniagent/p03/__init__.py`
- `miniagent/p04/__init__.py`
- `miniagent/runtime/__init__.py`
- `miniagent/server/__init__.py`
- `miniagent/streaming/__init__.py`
- `miniagent/tests/__init__.py`
- `miniagent/tools/__init__.py`
- `miniagent/tools/builtin/__init__.py`

## 包外及非代码资料

| 路径 | 用途 |
|---|---|
| `docs/reliability.md`、`docs/live-example.jsonl`、`docs/mcp.local.json` | 可靠性快速指南、两道算术题与本地 MCP 服务样例 |
| `miniagent/eval/cases/sales.jsonl`、`miniagent/memory/asn.txt` | 销售演示和检索示例输入 |
| `miniagent/datasets/bfcl/`、`data/gaia/` | 本地基准数据，可能未随仓库分发 |
| `evaluation_reports/`、`evaluation_results/`、`result/`、`score/` | 运行产生的报告与导出目录，需核对对应的模型和运行批次 |
| `pyproject.toml`、`uv.lock`、`requirements.txt` | 构建、版本与运行依赖 |
| `Dockerfile`、`.dockerignore`、`.github/workflows/tests.yml` | 容器与 CI 入口 |
| `fastapi-vue3-src/fastapi_vue3/` | 学生信息管理练习。详见第 04 章 |
| `README.md`、`TECH_STACK.md`、`miniagent/README.md` | 项目说明与较早阶段的技术记录，不能直接沿用其中的历史统计 |
