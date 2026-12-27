# 02 评测与优化

## 三个问题对应三种检查

| 你想验证什么 | 应选入口 | 判定方式 |
|---|---|---|
| 某段代码改坏了吗 | pytest | 给定输入，逐个检查函数、文件、消息和事件的状态 |
| 模型提出异常请求时，框架能否保护用户 | `miniagent.cli eval` | 用脚本控制模型行为，检查工具是否执行、停止原因和实际副作用。预期拒绝时，成功拦截算通过 |
| 模型真正完成用户任务了吗 | `eval --live-cases`、专用基准或人工复核 | 明确题目、标准答案及评分方式。自定义答案评测中，中止属于失败 |

例如题目问“有几个城市”，标准答案为 3。三步后代理中止，最后显示“已达到最大步数 3”。数字匹配本身可能把它判对。现在 `miniagent/eval/harness.py` 的 `_final_response` 先识别中止，之后才允许正常回答进入评分。**用来检验评分器的测试通过了，这道城市数量题仍然记错。**

## 内置离线验收

`miniagent/eval/reliability.py` 的 `run_suite` 由脚本安排模型的请求顺序，实际调用运行时、临时文件、SQLite 和本地解释器。附加 `--mcp` 时启动随项目提供的 stdio 子进程。`--report` 生成 Markdown，`--json` 保留结构化结果。报告会写到给定路径，需要留存不同版本时请用不同文件名。

| 组别 | 通过条件 | 这次观察到的值 |
|---|---|---|
| 重复与交替 | 拦下第三轮重复，JSON 键顺序改变不影响结果 | AAA 只执行 2 次，ABABAB 只执行 5 次 |
| 整批限额 | 剩 1 次却请求两项时都不执行 | 0 次，`tool_budget` |
| 同一步重复写、恢复新文件 | 分别恢复旧内容、恢复为不存在，撤销相应消息 | V0、文件消失，两种情况均只留 1 条用户历史 |
| 审批拒绝 | 没有写操作，原文件不变 | 0 次，V0 |
| 判分器 | 中止提示即使包含正确数字也不得分 | `max_steps` |
| 上下文 | 两个工具结果保留配对，超长文本缩短 | 构造输入的估算从 10029 到 128 |
| 沙箱计算、拒绝 | 正常程序产生规定结果，指定违规导入在执行前被拒绝 | 55、`rejected` |
| 可选 MCP | 白名单、正常求和和错误标志均符合预期 | 95.0，识别到工具错误 |

[逐项原始报告](report.md)记录了全部 11 个场景。退出码 0 需要题数非零且全部通过。程序失败或有未通过项会返回非零值。

## 自定义题集与真实模型

项目内 `docs/live-example.jsonl` 有两道算术题。每行一个 JSON 对象。下例要求只回答数字。

```json
{"input":"请计算 37 加 58，只输出最终数字。","expected":"95","scorer":"exact"}
```

```powershell
# 真实请求，需密钥，会将题目发给供应商并可能产生费用
python -X utf8 -m miniagent.cli eval --live-cases docs/live-example.jsonl --provider dashscope --report work/model-A.md --json work/model-A.json
```

`miniagent/cli.py` 的 `cmd_eval` 为每道题创建干净的 Agent，使用 `now`、`add`，上限 10 步、32 次工具，最多 2 次重试。可选 `--model`，不能与 `--mcp` 合用。没有开放 `run` 的全部工具和参数。通过算术题无法证明调用过加法工具，模型可能直接心算。要评工具行为需检查调用记录。

| scorer | 具体规则 | 容易误判的地方 |
|---|---|---|
| `exact` | 压缩空白后全文一致 | 多写解释也会失败。适合固定格式 |
| `contains` | 默认。答案包含非空目标文本 | “杭州第二，上海第一”也包含“杭州” |
| `numeric` | 任一提取到的数满足绝对误差 ≤ max(目标绝对值 × 1%, 0.01) | 多个数字会放宽结果，唯一答案可优先用 exact |
| `set_match` | 英文逗号分组，去重后比较集合。预期也可用列表 | 不约束顺序和重复次数 |

`load_cases` 读题，`run_eval` 逐题迭代，`score` 判分，`write_report` 汇总。异常、无最终助手回答、最后仍请求工具、受控中止都不能当成有效答案。详细行包括预期、回答、`stop_reason`、失败类别、异常、步数、估算文本 token 和耗时。JSON 更适合复查，Markdown 便于阅读。`miniagent/eval/demo.py` 与 `cases/sales.jsonl` 是销售数据脚本练习，运行前查看默认报告路径，避免覆盖历史文件。

| 指标 | 口径 |
|---|---|
| `accuracy` | 通过题数 ÷ 全部题数。必须同时报告样本数和任务类型 |
| `avg_steps` | 按产出的正常助手消息计数，保护机制提示不算模型轮次 |
| `avg_tokens` | 估算产出消息文本，含工具返回。与供应商给出的实际输入输出用量不同 |
| `latency_p50`、`latency_p95` | 单题耗时的第 50、95 百分位，单位秒。两道算术题无法代表线上长尾延迟 |
| `failures`、`rows` | 先看高频失败类型，再按题查看终止原因与回答。原始报告可能含用户输入 |

## BFCL 工具调用基准

**适合问的问题**　面对许多相似工具，模型能否选对名称、填对参数、同时提出多个调用，以及在无需调用时保持克制？

`miniagent/eval/bfcl.py` 从 `miniagent/datasets/bfcl` 读取问题和可能答案，构造只描述接口的工具，解析模型调用并与允许的答案匹配。支持 `simple_python`、`simple_java`、`simple_javascript`、`multiple`、`irrelevance`、`parallel`、`parallel_multiple`。题目文件形如 `BFCL_v4_simple_python.json`，配套文件名带 `_possible_answer`。无关问题组不要求答案文件。数据可能没有随仓库分发。

```powershell
# 需要本地 BFCL 数据，不调用模型。检查标准答案能否通过本地匹配器
python -X utf8 -m miniagent.eval.bfcl --selftest
# 真实模型，先用两题检查输出，再决定是否扩大
python -X utf8 -m miniagent.eval.bfcl --category simple_python --limit 2 --report work/bfcl-small.md
```

- `--fake` 使用脚本回答。`--data`、`--answer` 可指定文件。`--export-official` 导出对应格式，`--run-official` 还需要可运行的官方评估器及其依赖。本地规则通过不代表官方得分。
- `miniagent/eval/bfcl_tool.py` 的 `BFCLEvaluationTool.run` 支持现成 Agent 或工厂。每题换入题目工具并限制单步，检查提出的函数调用。复用对象时会恢复原工具与步数，建议每题创建新对象，减少记忆串题。
- Python 接口默认 `run_official_eval=True`。只评本地规则时显式传 `False`，仍会写报告和官方格式文件。传入 `case_ids` 时先筛选再限量。`None` 代表不限，空列表会拒绝执行。
- 本次自检用 7 类共 70 条标准答案验证自匹配，并检查错名、无效 JSON、漏调、误调四类情形。运行时出现包预导入的 `RuntimeWarning`，结果仍通过。未测真实模型或官方评分。

## 从失败样本到回归对比

`miniagent/eval/triage.py` 先统计失败，再按规则提出排查建议。`BUG` 提醒先查参数类型和解析，`PROMPT` 提醒检查工具说明与提示词，`NO_PROMPT` 提醒检查工具筛选或调用策略，`DATA` 提醒复核问题和标注。归因是排查线索，不能直接证明根因。它也会提示某些宽松类型匹配风险。

```powershell
# 已有逐题 JSON 时，只分析历史结果，不调用模型
python -X utf8 -m miniagent.eval.triage --category multiple --analyze evaluation_reports/triage_rows_multiple.json
# 以下两条调用实际模型。先生成基线，再仅对上次失败的题使用新提示
python -X utf8 -m miniagent.eval.triage --category multiple --limit 10
python -X utf8 -m miniagent.eval.triage --category multiple --replay --system-message "先检查函数名称和必填参数，再决定是否调用"
```

**最新修复怎样保护对照组**

1. 普通跑分把全量逐题记录和失败子集分别写到 `evaluation_reports/triage_rows_multiple.json` 与 `evaluation_reports/triage_regression_multiple.jsonl`。普通跑分再次执行仍会刷新同名基线，长期保存请先归档。
2. `--replay` 默认读取上面的子集，也接受指定路径。每次复跑将逐题结果、失败子集、BFCL 报告及导出写到新的 `evaluation_reports/replay_<唯一编号>/`，随后自动打印原始和本次失败类型的数量差异。
3. 若上一次错了两题，这次全部修复，新目录的失败集应为零行，原来的两题仍在。空输入不创建模型。重复或无效 ID、样本数超过本次上限时拒绝执行。默认上限 50，确认费用后才使用 `--limit 0`。若返回题号集合不一致则停止对比。
4. 对比已有的两份**失败集 JSONL** 可用 `python -m miniagent.eval.triage --diff before.jsonl after.jsonl`。该命令统计 `kind` 数量，不会自行核对完整实验条件。优先用本工具生成的含 `id` 和 `kind` 的文件。仅含题号的旧格式可复跑，缺失的失败类别标为 `unclassified`。`--no-save` 只关闭归因层的逐题记录和失败子集，底层 BFCL 仍有报告与导出。

**容易误读的结果**　如果第一轮跑了 100 题，错了 10 题，这次只复测这 10 题并修好 8 道，只能说“原失败集中修复 8 道”。要知道总正确率有没有提升，还要检查原来那 90 道有没有退步。这个数字例子是教学假设。

## GAIA 综合问答

`miniagent/eval/gaia.py` 按 `data/gaia/2023/<split>/` 查找 `metadata.jsonl` 或对应的 Parquet 文件，后者需要 pandas 及可用读取引擎。支持 validation、test 和 Level 1 至 3。先提取 `FINAL ANSWER` 后的回答，缺失时取最后一个非空行，再做标准化匹配。报告包含整体、分级结果和部分匹配。选有参考答案的样本才能解释正确率。

```powershell
# 纯本地，只测七条答案匹配规则
python -X utf8 -m miniagent.eval.gaia --selftest
# 可选下载，需授权、huggingface_hub 和进程环境中的 HF_TOKEN，可能下载大量数据
python -X utf8 -m miniagent.eval.cases.teet
# 真实模型和可能的外部搜索。需要本地已获准使用的数据
python -X utf8 -m miniagent.eval.gaia --split validation --level 1 --limit 2 --report work/gaia-small.md
```

默认使用 `web_search`，可调整 `--tools`、`--search-results`、`--max-steps`。`--timeout` 限制单个模型请求。当前题目执行逻辑主要递交问题文字，缺少完整附件处理和真实端到端验收。下载脚本已改为显式调用才下载，缺少令牌时返回 2。仅用模拟下载器验证，未访问外部数据源。

## 开放答案、模型裁判和人工复核

三种工具分别读取 JSONL，一行一道题。自定义题集中的 `input` 和 `expected` 不能直接替代下表字段。

| 模块 | 必填字段 | 结果和限制 |
|---|---|---|
| `miniagent.eval.judge` | `question`、`answer` | 可附 `reference`。模型对正确性、完整性、清晰度进行 1 至 5 分评分，需要复核解析失败和主观偏差 |
| `miniagent.eval.win_rate` | `question`、`answer_a`、`answer_b` | 可附 `reference`。每题交换位置再判一次，结论不一致按平局。A 胜率为 A 胜 ÷ 双方决出胜负的局数。全平时返回 0，要同时看平局率 |
| `miniagent.eval.human_review` | `question`、`answer` | 可附 `reference`。本地交互录入 1 至 5 分及备注，保存 JSONL 和报告 |

```powershell
# 自备同格式文件。人工复核不需要模型
python -m miniagent.eval.human_review --input work/answers.jsonl --limit 5
# 下面两条会把题目和候选答案发给模型
python -m miniagent.eval.judge --input work/answers.jsonl --report work/judge.md
python -m miniagent.eval.win_rate --input work/pairs.jsonl --report work/pairs.md
```

`miniagent/evaluation/benchmarks/` 提供 BFCL、GAIA 的数据、评估和指标接口，部分文件直接复用 `miniagent/eval/` 的实现。`data_generation` 目前读取已有数据并调用裁判和胜率工具。`miniagent/tools/builtin/` 为四种评估提供 Python 入口。历史 `miniagent/eval/tesst.py` 在导入时就会启动真实评测，代码实际设置 20 题，避免把它当普通测试模块导入。

## 哪些优化已经落地

| 发生过的问题 | 当前机制 | 可查证据 |
|---|---|---|
| 一个步骤反复改写覆盖原稿 | 每步每路径仅保存第一次状态 | `test_p24_checkpoint.py` |
| 修改参数顺序绕过重复检查，或 ABABAB 交替 | 规范化参数并检测短周期 | `test_p24_limits.py` |
| 主循环和客户端重复重试 | 同步 CLI 集中控制重试。持续超时且配置 2 次时共尝试 3 次 | `test_p24_limits.py` |
| 同一批多个工具结果被裁断 | 以请求和对应结果为整体，长结果保留首尾 | `test_p24_context.py` |
| 终止提示碰巧含正确数字 | 正常完成后才比较答案 | `test_p24_eval.py` |
| 原失败集被新结果覆盖 | 复跑目录独立，空集不触发模型，校验样本集合 | `test_p25_regression.py` |

当前能执行“测量、分析、手动修改、复测”。自动生成提示词候选、自动搜索参数、在保留集择优和自动发布回退均在 [TODO](TODO.md)。没有真实准确率提升、成本下降或线上效果数据。
