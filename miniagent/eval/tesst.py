"""临时脚本：跑 3 条 simple_python，并把四个关键字段全部打印出来。

跑法（项目根目录）：
    .venv\\Scripts\\python.exe -X utf8 -m miniagent.eval.tesst
"""
import json

from miniagent.eval.bfcl_tool import BFCLEvaluationTool
from miniagent.core.mem_agent import Agent
from miniagent.llm import LLMClient, build_llm_cfg

llm = LLMClient(build_llm_cfg(provider="dashscope", model="qwen-plus"))

tool = BFCLEvaluationTool()
results = tool.run(agent_factory=lambda: Agent(llm=llm,system_message="返回信息里不允许调用工具 不允许出现函数名或者函数参数"),
                   category="simple_python", max_samples=20,
                   run_official_eval=False,
                   verbose=True)

print("\n" + "=" * 60)
print("四个关键字段")
print("=" * 60)

# ---- ① overall_accuracy ----
print("\n【① overall_accuracy】")
print(results["overall_accuracy"])

# ---- ② failures ----
print("\n【② failures】（全对时是空 dict）")
print(results["failures"])
if results["failures"]:
    from collections import Counter
    by_kind = Counter()
    for key, n in results["failures"].items():
        by_kind[key.split(":")[0]] += n
    print("按前缀归并：", dict(by_kind))

# ---- ③ avg_latency ----
print("\n【③ avg_latency】")
print(f'{results["avg_latency"]}s')

# ---- ④ detailed_results ----
print(f'\n【④ detailed_results】共 {len(results["detailed_results"])} 条')
for d in results["detailed_results"]:
    print("-" * 60)
    print(json.dumps({
        "index": d["index"],
        "id": d["id"],
        "question": d["question"],
        "ok": d["ok"],
        "reason": d["reason"],
        "latency": d["latency"],
        "calls": [c.name for c in d["calls"]],
        "args": d["args"],
        "expected": d["expected"],
    }, ensure_ascii=False, indent=2))

print("\n报告：", results["report_path"])
