# 03 记忆、检索与多智能体编排

## 为什么要把记忆分成三部分

假设用户先说“不要修改数据库”，模型随后拿到一张很长的表，又申请两个工具。下一轮需要保留用户的限制、工具请求和返回值，还要能在撤销时找到原始记录。这是三个不同的问题。

| 数据 | 存放位置 | 生命周期和用途 |
|---|---|---|
| 本次对话原始消息 | `miniagent/memory/short_term.py` 的 `ShortTermMemory.message` | 进程内列表。追加用户、助手和工具消息。Checkpoint 可以绑定这个列表并原地删除撤销的步骤 |
| 模型本轮看到的内容 | `miniagent/core/context.py` 生成的消息列表 | 可省略旧轮、裁剪长结果或补入摘要，保留原始历史 |
| 外部知识 | `miniagent/memory/vector_store.py` | 本地内存向量集合，或使用 DashScope 与 Chroma 的持久集合。按问题检索相关片段，补到模型输入 |

## 一条需要两个工具的回复如何压缩

```text
用户   比较北京与杭州的销售额
助手   请求 A 查北京，同时请求 B 查杭州
工具   A 返回很长的明细
工具   B 只返回一个数字
```

1. `mem_agent.Agent._history` 为系统指令和检索内容预留空间。`estimate_tokens` 按汉字每字约一单位、其他字符每四个一组向上取整。工具名、参数和正文计入估算，完整工具说明与传输开销未计入。
2. `_blocks` 将上面的助手请求、A 和 B 视作一组。按工具名、数量和顺序检查结果，省略孤立或不完整的调用组。同名并行调用仍依赖返回顺序。
3. `_current` 优先保留当前用户要求和最近动作。需要压缩时先满足较短结果，再给长结果分配剩余空间。长文本保留首尾并标记截断，尽量兼顾表头和末尾报错。不可拆分的内容过大时，估算可能高于目标。
4. `_build` 从最近的完整旧轮往前选。没有摘要模型时直接按轮裁剪。有模型且空间足够时尝试总结更早的轮次。摘要输入有长度限制，摘要为空、异常、过长或带工具请求时回退到裁剪。
5. 缓存只保留最近一个有效摘要输入及其结果。重复构建时可复用，历史变化后要重新判定。原始消息仍会增长。压缩模型输入无法解决长期进程的内存无限增长。

离线验收中构造出的长文本从估算 10029 缩到 128，同时留下两个工具结果。它能验证结构和估算长度，尚未验证真实业务中关键数字、约束和事实保留率。尤其要关注只出现在长文本中间的信息。

## 本地向量检索和真实 RAG

**RAG** 指先从资料中找出与问题相关的片段，再把片段交给模型回答。先试一个无需联网的版本。

```python
from miniagent.memory.embedders import HashEmbedder
from miniagent.memory.vector_store import VectorStore

store = VectorStore(HashEmbedder())
store.add_document("北京销售额")
store.add_document("杭州库存量")
results = store.search("北京销售额", k=1)
assert results[0][1] == "北京销售额"
```

`HashEmbedder` 用相邻字符的组合生成可复现的向量，默认 64 维，适合离线检查。`VectorStore.add_document` 每次把整段当一个单元，`search` 以余弦相似度降序返回 `(分数, 文本)`。独立的 `chunk_text` 支持固定长度和重叠，例如长度 4、重叠 2 时，`abcdef` 会得到 `abcd`、`cdef`、`ef`。这个切分函数没有自动套到所有存储实现上。

**使用真实资料**　下面命令会把资料交给嵌入服务，再把检索到的内容交给聊天模型。仅使用可外发文本。需要 `rag` 依赖组和对应凭据，先准备好文本文件。

```powershell
python -X utf8 -m miniagent.cli run "本月的发布条件有哪些" --rag work/policy.txt
```

- CLI 使用 `DashScopeChromaRAG`。按空行切分，以序号作为 ID 更新写入 `miniagent/memory/chroma_db` 的 `cli_<文件主名>` 集合。在默认参数下向量模型是 `text-embedding-v1`。另一个独立接口 `DashScopeEmbedder` 默认值是 `text-embedding-v3`，不要混用向量空间。
- 构造带 RAG 的 Agent 时会调用 `add_documents`。查询默认取两条，Python 接口支持 `where`。检索失败可发出带错误的 `RAG_END` 后继续回答。初始化时建库失败仍可能直接终止。
- 当前每次构造时重新提交所有段落，缺少大文档自动分批和增量索引。不同路径同名文件可能共用集合。缩短文档后，原来较大的旧编号可能残留。见 [TODO](TODO.md) 中的索引一致性任务。

## 串行交接

`miniagent/multiagent/hub.py` 的 `MultiAgentHub` 管理成员、名称和不同成员看到的消息。`orchestrator.py` 的 `Orchestrator` 使用路由 Agent 选择下一个成员。假设有“分析员”和“复核员”，一种可能的顺序为用户提出任务 → 分析员给出方案 → 复核员指出问题 → 路由返回 `[STOP]`。

- 每个成员以自己的身份看到历史，其他成员的连续消息会带来源标签合并为用户视角文本。
- 路由回复成员名才交棒。回复未知名字时回退到第一个成员。默认最多 3 轮。输出标注 `agent_name` 后进入共享历史。
- 这里的 `run` 同样需要迭代。入口见 `miniagent/multiagent/demo.py`。测试 `test_p14_orchestrator.py` 检查选人、早停和视角转换。此组件需在 Python 中显式创建。

## 并行拆分、写冲突和汇总

一个任务允许分头完成时，`miniagent/multiagent/parallel.py` 的 `FanOutOrchestrator` 先向规划器取计划。如下为可解析的计划示例，成员名需与实际注册一致。

```json
{"tasks":[{"id":"a","assignee":"analyst","task":"生成统计","writes":["stats.txt"]},{"id":"b","assignee":"reviewer","task":"整理风险","writes":["risks.txt"]}]}
```

| 阶段 | 实现 | 关键限制 |
|---|---|---|
| 拆分 | `parse_plan` 读取任务、成员与预期写入路径，默认限制 16 个子任务 | 规划错误会导致计划失败。只知道成员声明的写入范围 |
| 冲突检查 | 规范化路径。两人都写 `stats.txt` 时默认 `reject`，可选 `serialize` 将冲突任务分到不同批次 | 无法发现未声明的写入。分批无法自动推导任务依赖 |
| 执行 | 默认线程池最多 4 个工作线程。同一成员默认持锁串行。可注入 `SyncExecutor` 做确定性复现 | 线程数不代表可获得同等倍数加速 |
| 存档 | 有 Checkpoint 且声明写入时，在成员运行前加锁按 `checkpoint_step + index` 保存快照 | 并行编排里快照失败会填 `ckpt_error`，成员仍可能执行。写任务务必检查该字段 |
| 汇总 | 按计划索引归位。`on_error=collect` 收集失败，另可选 `raise`。可选综合者生成回答，否则逐条输出 | 检查每个成员输出和错误，不要把顺利返回文本直接当作业务成功 |

`last_report` 保存各任务耗时、错误、批次数量和实际墙钟时间。`speedup` 是各任务耗时之和除以并行区间总耗时，包含排队等因素。要比较整体成本或真实提速，还需与同一工作负载的串行实测对照。对应测试见 `test_p15_parallel.py`、`test_p16_parallel_writes.py`。

## 阅读与验证顺序

```powershell
# 检查消息配对、历史保留、估算与摘要异常
python -m pytest -q miniagent/tests/test_p24_context.py
# 检查内存检索和多成员协作。无需生产模型
python -m pytest -q miniagent/tests/test_vector_store.py miniagent/tests/test_p14_orchestrator.py miniagent/tests/test_p15_parallel.py miniagent/tests/test_p16_parallel_writes.py
```

`miniagent/examples/rag_probe.py` 会统计探针问题的 Top-1 和 Top-3 命中数量，需要本地资料和外部嵌入能力。`miniagent/examples/rag_quickstart.py` 和 `miniagent/multiagent/parallel_demo.py` 是进一步阅读入口。运行示例前先核对是否会访问服务或写文件。
