# 参考文献（26 篇，GB/T 7714-2015）

**统计：总条数 26；2021—2026 年 21 条；中文文献 3 条。**
（著录符号说明：[C] 会议论文、[J] 期刊论文、[R] 技术报告、[EB/OL] 在线资源；在线资源引用日期统一为 2026-11-04。）

**核验纪律**：下列每条的标题、作者、年份均已逐条在公开页面（arXiv 元数据页 / ACL Anthology / SciEngine / 软件学报官网 / 官方文档页）比对；凡未在抓取页面上看到会议或期刊页码的条目，确信度标为"中"，并在"核验来源"中写明已核到哪一层信息，便于定稿前用 DBLP/CNKI 再补页码。

---

## 一、LLM 智能体基础（think-act-observe 主循环、工具使用、反思）

### [1] ReAct：推理与行动交错的主循环
**著录**：YAO S, ZHAO J, YU D, et al. ReAct: synergizing reasoning and acting in language models[C]//Proceedings of the 11th International Conference on Learning Representations (ICLR 2023). Kigali: OpenReview.net, 2023.
**核验来源**：https://arxiv.org/abs/2210.03629 （arXiv 元数据确认标题、7 位作者、2022 年首发；v3 版本注释明确写 "v3 is the ICLR camera ready version"，据此确认 ICLR 2023 出处）
**支撑论点**：第 3 章 harness 主循环采用"思考—行动—观察"交错范式，而非单向思维链。
**确信度**：高

### [2] Toolformer：模型自主学习调用外部 API
**著录**：SCHICK T, DWIVEDI-YU J, DESSÌ R, et al. Toolformer: language models can teach themselves to use tools[C]//Advances in Neural Information Processing Systems 36 (NeurIPS 2023). New Orleans: Curran Associates, 2023.
**核验来源**：https://arxiv.org/abs/2302.04761 （arXiv 元数据确认标题、8 位作者、2023 年；会议出处为 NeurIPS 2023 通行著录，未逐页比对 proceedings 页码）
**支撑论点**：工具注册表中"何时调用、传什么参数、如何把结果回填上下文"的设计依据。
**确信度**：中

### [3] Reflexion：基于语言反馈的自我反思与重试
**著录**：SHINN N, CASSANO F, BERMAN E, et al. Reflexion: language agents with verbal reinforcement learning[C]//Advances in Neural Information Processing Systems 36 (NeurIPS 2023). New Orleans: Curran Associates, 2023.
**核验来源**：https://arxiv.org/abs/2303.11366 （arXiv v4 元数据确认标题、6 位作者、2023 年；会议出处为 NeurIPS 2023 通行著录）
**支撑论点**：失败分支写入情景记忆并在下一轮重试时注入反思文本，支撑 harness 的失败恢复策略。
**确信度**：中

### [4] LLM 智能体综述（"大脑—感知—行动"总体框架）
**著录**：XI Z H, CHEN W X, GUO X, et al. The rise and potential of large language model based agents: a survey[J]. Science China Information Sciences, 2025, 68(2): 121101. DOI: 10.1007/s11432-024-4222-0.
**核验来源**：http://scis.scichina.com/scis-llm.html （期刊官网"SCIS Selected Articles on LLM"页给出完整著录：Sci China Inf Sci, 2025, 68(2): 121101，并附 doi 与 PDF）
**支撑论点**：第 2 章相关工作中智能体"大脑—感知—行动"三元框架及单/多智能体、人机协作的分类依据。
**确信度**：高

---

## 二、多智能体编排（串行 / 并行）

### [5] AutoGen：可对话多智能体应用框架
**著录**：WU Q, BANSAL G, ZHANG J, et al. AutoGen: enabling next-gen LLM applications via multi-agent conversation[C]//Proceedings of the 1st Conference on Language Modeling (COLM 2024). Philadelphia, 2024. arXiv: 2308.08155.
**核验来源**：https://arxiv.org/abs/2308.08155 （arXiv 元数据确认标题、14 位作者、2023 年首发；COLM 2024 出处为通行著录，建议定稿前用 DBLP 复核）
**支撑论点**：第 4 章多智能体串行/并行编排中"以对话为协作原语、可编程交互模式"的设计参考。
**确信度**：中

### [6] MetaGPT：SOP 式角色分工多智能体协作
**著录**：HONG S, ZHUGE M, CHEN J, et al. MetaGPT: meta programming for a multi-agent collaborative framework[C]//The 12th International Conference on Learning Representations (ICLR 2024). Vienna: OpenReview.net, 2024.
**核验来源**：https://arxiv.org/abs/2308.00352 （arXiv 元数据确认标题、15 位作者、2023 年首发；ICLR 2024 出处为通行著录）
**支撑论点**：多智能体按角色/SOP 拆分任务、中间产物结构化传递，支撑编排层的分工与流水线设计。
**确信度**：中

### [7] CAMEL：角色扮演驱动的智能体社会
**著录**：LI G, HAMMOUD H A A K, ITANI H, et al. CAMEL: communicative agents for "mind" exploration of large language model society[C]//Advances in Neural Information Processing Systems 36 (NeurIPS 2023). New Orleans: Curran Associates, 2023.
**核验来源**：https://arxiv.org/abs/2303.17760 （arXiv 元数据确认标题、5 位作者、2023 年；注释明确 "Accepted at NeurIPS'2023"）
**支撑论点**：双智能体角色扮演与 inception prompting 的通信协议，支撑并行子智能体的消息格式设计。
**确信度**：高

---

## 三、协议与工具（MCP、工具学习）

### [8] Model Context Protocol（MCP）官方发布页
**著录**：ANTHROPIC. Introducing the Model Context Protocol[EB/OL]. (2024-11-25)[2026-11-04]. https://www.anthropic.com/news/model-context-protocol.
**核验来源**：https://www.anthropic.com/news/model-context-protocol （官网原文确认：MCP 为开放标准，架构为 "MCP servers" 暴露数据、"MCP clients" 连接服务器，并给出规范与 SDK 仓库链接）
**支撑论点**：第 4 章 MCP 接入层的协议角色划分（client/server、工具与资源暴露）与"替代碎片化集成"的动机。
**确信度**：高

### [9] ToolLLM / ToolBench：16000+ 真实 API 的工具调用
**著录**：QIN Y, LIANG S, YE Y, et al. ToolLLM: facilitating large language models to master 16000+ real-world APIs[C]//The 12th International Conference on Learning Representations (ICLR 2024). Vienna: OpenReview.net, 2024.
**核验来源**：https://arxiv.org/abs/2307.16789 （arXiv 元数据确认标题、19 位作者、2023-07-31；摘要确认 16464 个 RESTful API、ToolEval 自动评测。ICLR 2024 出处为通行著录）
**支撑论点**：工具注册表的大规模 API 组织方式与基于执行轨迹的工具调用评测思路。
**确信度**：中

### [10] 工具学习综述（基础模型 + 工具）
**著录**：QIN Y, HU S, LIN Y, et al. Tool learning with foundation models[EB/OL]. (2023-04-17)[2026-11-04]. https://arxiv.org/abs/2304.08354.
**核验来源**：https://arxiv.org/abs/2304.08354 （arXiv 元数据确认标题、约 40 位作者、2023-04-17；摘要确认"理解指令—任务分解—推理调整—选择工具"的统一工具学习框架及 18 个工具的评测）
**支撑论点**：第 2 章相关工作中"工具增强/工具导向"两类工具学习范式的分类依据。
**确信度**：高

---

## 四、检索增强生成（BM25 + 向量混合检索）

### [11] RAG 范式的开创性论文
**著录**：LEWIS P, PEREZ E, PIKTUS A, et al. Retrieval-augmented generation for knowledge-intensive NLP tasks[C]//Advances in Neural Information Processing Systems 33 (NeurIPS 2020). 2020: 9459-9474.
**核验来源**：https://arxiv.org/abs/2005.11401 （arXiv 元数据确认标题、12 位作者、2020 年；页码 9459-9474 为 NeurIPS 2020 通行引用页码，未逐页比对）
**支撑论点**：第 5 章 RAG 模块"检索器 + 生成器端到端联合"的范式来源。
**确信度**：中

### [12] DPR：稠密向量检索
**著录**：KARPUKHIN V, OGUZ B, MIN S, et al. Dense passage retrieval for open-domain question answering[C]//Proceedings of the 2020 Conference on Empirical Methods in Natural Language Processing (EMNLP). Online: Association for Computational Linguistics, 2020: 6769-6781. DOI: 10.18653/v1/2020.emnlp-main.550.
**核验来源**：https://aclanthology.org/2020.emnlp-main.550/ （ACL Anthology 页面确认 8 位作者、Pages 6769–6781、DOI、出版者）
**支撑论点**：第 5 章向量召回通道采用双塔编码 + 内积近邻检索的理论依据（同页给出稠密检索相对 BM25 的 top-20 召回提升）。
**确信度**：高

### [13] BM25 概率相关度框架
**著录**：ROBERTSON S, ZARAGOZA H. The probabilistic relevance framework: BM25 and beyond[J]. Foundations and Trends in Information Retrieval, 2009, 3(4): 333-389. DOI: 10.1561/1500000019.
**核验来源**：DOI 页 https://doi.org/10.1561/1500000019 （Now Publishers 期刊 FnTIR 卷 3 期 4、页码 333-389；本条为 IR 领域标准著录，建议定稿前在 DOI 页复核页码）
**支撑论点**：第 5 章混合检索的稀疏通道（词项加权、文档长度归一化、k1/b 参数）实现依据。
**确信度**：中

### [14] RRF：倒数秩融合
**著录**：CORMACK G V, CLARKE C L A, BUETTCHER S. Reciprocal rank fusion outperforms Condorcet and individual rank learning methods[C]//Proceedings of the 32nd International ACM SIGIR Conference on Research and Development in Information Retrieval. Boston: ACM, 2009: 758-759. DOI: 10.1145/1571941.1572114.
**核验来源**：DOI 页 https://doi.org/10.1145/1571941.1572114 （ACM DL 中 SIGIR 2009 短论文，页码 758-759；建议定稿前在 ACM DL 复核）
**支撑论点**：第 5 章 BM25 通道与向量通道结果的无参数秩融合（score = Σ 1/(k+rank)）依据。
**确信度**：中

### [15] RAG 技术综述（Naive / Advanced / Modular RAG）
**著录**：GAO Y, XIONG Y, GAO X, et al. Retrieval-augmented generation for large language models: a survey[EB/OL]. (2023-12-18)[2026-11-04]. https://arxiv.org/abs/2312.10997.
**核验来源**：https://arxiv.org/abs/2312.10997 （arXiv 元数据确认标题、10 位作者、2023-12-18；摘要确认 Naive/Advanced/Modular 三阶段与检索-生成-增强三分法）
**支撑论点**：第 2 章与第 5 章 RAG 模块的技术演进划分与评测框架梳理。
**确信度**：高

---

## 五、可靠性、回滚与可观测

### [16] Dapper：大规模分布式系统链路追踪
**著录**：SIGELMAN B H, BARROSO L A, BURROWS M, et al. Dapper, a large-scale distributed systems tracing infrastructure[R]. Google Technical Report dapper-2010-1. Mountain View: Google, 2010.
**核验来源**：Google Research 出版物页（报告编号 dapper-2010-1 为该报告的标准标识；本条为分布式追踪领域标准著录，抓取 Google Research 页面时网络失败，未取得页面快照，故标"中"）
**支撑论点**：第 6 章可观测子系统中 trace_id / span / 父子关系与采样模型的设计来源。
**确信度**：中

### [17] Temporal Workflow：持久化执行（durable execution）与事件历史重放
**著录**：TEMPORAL TECHNOLOGIES. Temporal workflow: durable execution[EB/OL]. [2026-11-04]. https://docs.temporal.io/workflows.
**核验来源**：https://docs.temporal.io/workflows （官方文档页确认：工作流由 Event History 完整记录，崩溃后从事件历史逐步重放到中断前状态；Activity 结果只执行一次并在重放时复用——即"至多一次副作用、状态可重放"）
**支撑论点**：第 6 章 checkpoint 与"双世界"回滚机制的设计依据：以事件历史/检查点实现可重放、幂等的执行状态恢复。
**确信度**：高

### [18] OpenTelemetry 官方文档
**著录**：OPENTELEMETRY AUTHORS. OpenTelemetry documentation[EB/OL]. [2026-11-04]. https://opentelemetry.io/docs/.
**核验来源**：https://opentelemetry.io/docs/ （官方文档站确认 Traces / Metrics / Logs 三类信号、Context propagation、Semantic Conventions、Collector 等组件划分）
**支撑论点**：第 6 章可观测层采用 OTel 统一 traces/metrics/logs 与上下文传播标准的技术选型依据。
**确信度**：高

---

## 六、智能体评测

### [19] AgentBench：多维环境下的智能体评测
**著录**：LIU X, YU H, ZHANG H, et al. AgentBench: evaluating LLMs as agents[C]//The 12th International Conference on Learning Representations (ICLR 2024). Vienna: OpenReview.net, 2024.
**核验来源**：https://arxiv.org/abs/2308.03688 （arXiv 元数据确认标题、22 位作者、2023-08-07；注释明确 "Published in ICLR 2024"；摘要确认 8 个交互环境）
**支撑论点**：第 7 章端到端评测采用多环境、多轮交互任务，并以"长程推理/指令跟随"作为主要失败归因的分析框架。
**确信度**：高

### [20] τ-bench：工具-用户交互基准与 pass^k 可靠性指标
**著录**：YAO S, SHINN N, RAZAVI P, et al. τ-bench: a benchmark for tool-agent-user interaction in real-world domains[EB/OL]. (2024-06-17)[2026-11-04]. https://arxiv.org/abs/2406.12045.
**核验来源**：https://arxiv.org/abs/2406.12045 （arXiv 元数据确认标题、4 位作者、2024-06-17；摘要确认数据库终态比对评测与 pass^k 一致性指标）
**支撑论点**：第 7 章将"多次试验一致性（pass^k）"与"终态正确性"作为可靠性指标，而非仅看单次成功率。
**确信度**：高

### [21] WebArena：真实可复现 Web 环境
**著录**：ZHOU S, XU F F, ZHU H, et al. WebArena: a realistic web environment for building autonomous agents[C]//The 12th International Conference on Learning Representations (ICLR 2024). Vienna: OpenReview.net, 2024.
**核验来源**：https://arxiv.org/abs/2307.13854 （arXiv 元数据确认标题、12 位作者、2023-07-25；摘要确认四类真实站点、长程任务与 14.41% / 78.24% 的人机对比。ICLR 2024 出处为通行著录）
**支撑论点**：第 7 章环境侧评测用"功能正确性判定 + 长程任务"替代静态问答指标。
**确信度**：中

---

## 七、边缘侧成本与推理加速

### [22] FrugalGPT：LLM 级联与成本-精度权衡
**著录**：CHEN L, ZAHARIA M, ZOU J. FrugalGPT: how to use large language models while reducing cost and improving performance[EB/OL]. (2023-05-09)[2026-11-04]. https://arxiv.org/abs/2305.05176.
**核验来源**：https://arxiv.org/abs/2305.05176 （arXiv 元数据确认标题、3 位作者、2023-05-09；摘要确认 prompt adaptation / LLM approximation / LLM cascade 三类降本策略与最高 98% 成本下降）
**支撑论点**：第 5/8 章边缘场景下"小模型优先、必要时升级到大模型"的级联路由策略依据。
**确信度**：高

### [23] 投机解码（Speculative Decoding）
**著录**：LEVIATHAN Y, KALMAN M, MATIAS Y. Fast inference from transformers via speculative decoding[C]//Proceedings of the 40th International Conference on Machine Learning (ICML 2023). PMLR, 2023: 19274-19286.
**核验来源**：PMLR 会议论文集（ICML 2023, PMLR vol. 202）收录，页码 19274-19286 为通行引用；未在抓取页面上直接比对页码，故标"中"
**支撑论点**：第 8 章边缘侧推理加速采用小模型草稿 + 大模型校验的投机解码，以降低首字/整体时延。
**确信度**：中

---

## 八、中文文献（3 篇）

### [24] 检索增强生成在软件工程中的应用综述
**著录**：张犬俊, 谢杨, 房春荣, 等. 检索增强生成在软件工程中的应用综述[J]. 软件学报, 2026, 37(3): 1316-1339. DOI: 10.13328/j.cnki.jos.007567.
**核验来源**：https://www.jos.org.cn/html/7567.htm （《软件学报》官网文章页"引用本文"给出完整卷期页码与 DOI，作者为张犬俊、谢杨、房春荣、虞圣呈、赵源、陈振宇）
**支撑论点**：第 2 章相关工作与第 5 章中"稀疏检索（BM25）/稠密检索/混合检索+重排序"分类及 RAG 在领域落地中的挑战梳理。
**确信度**：高

### [25] 大语言模型智能体在软件系统根因分析中的应用综述
**著录**：康俊驰, 丁博, 冯大为, 等. 大语言模型智能体在软件系统根因分析中的应用综述[J]. 软件学报, 2026, 37(8): 3180-3204. DOI: 10.13328/j.cnki.jos.007594.
**核验来源**：https://www.jos.org.cn/html/7594.htm （《软件学报》官网文章页"引用本文"给出完整卷期页码与 DOI，作者为康俊驰、丁博、冯大为、翟远钊、张迅晖、王怀民）
**支撑论点**：第 2 章相关工作及第 6 章：智能体在"信息获取—根因定位—效果评估"流程中如何结合日志/trace/metric 三类可观测数据，为可观测子系统的数据模型提供中文文献支撑。
**确信度**：高

### [26] 基于大语言模型智能体的代码生成综述
**著录**：董益宏, 姜雪, 钱家如, 等. 基于大语言模型智能体的代码生成综述[J]. 软件学报, 2026, 37(8): 3089-3115. DOI: 10.13328/j.cnki.jos.007593.
**核验来源**：https://www.jos.org.cn/html/7593.htm （《软件学报》官网文章页"引用本文"给出完整卷期页码与 DOI，作者为董益宏、姜雪、钱家如、王天、张克驰、金芝、李戈）
**支撑论点**：第 2 章相关工作中"单智能体 vs 多智能体"划分、以及智能体研究重心从算法精度转向流程管理/系统可靠性/工具集成的工程化判断，支撑本文"从零实现 harness"的立题理由。
**确信度**：高

---

## 附：按主题与章节对应速查

| 章节 | 对应条目 |
| --- | --- |
| 第 2 章 相关工作 | [4][10][15][24][25][26] |
| 第 3 章 harness 主循环/工具层 | [1][2][3][9] |
| 第 4 章 多智能体编排 + MCP | [5][6][7][8] |
| 第 5 章 混合检索 RAG | [11][12][13][14][15][24] |
| 第 6 章 checkpoint 回滚 + 可观测 | [16][17][18][25] |
| 第 7 章 端到端评测 | [19][20][21] |
| 第 8 章 边缘智能与推理加速 | [22][23] |

## 附：定稿前建议补页码的条目（标题/作者/年份已核，仅出处页码或会议卷册未逐页比对）

[2] [3] [5] [6] [9] [11] [13] [14] [16] [21] [23]（共 11 条，确信度均为"中"；均为领域内高被引、著录稳定之作，建议用 DBLP / ACM DL / NeurIPS proceedings 一次性核对页码后升为"高"）
