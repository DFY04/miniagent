# BFCL v4 · irrelevance 评测报告

> 生成时间：2026-11-02 14:48:40　｜　用例 30 条　｜　模型 `qwen-plus`
> 数据来源：BFCL v4 官方仓库（irrelevance）

## 总体指标

| 指标 | 值 | 说明 |
|---|---|---|
| **函数调用准确率** | **90.0%** (27/30) | 简化判分，规则见 `eval/bfcl.py` |
| 平均延迟 | 2.7035s | 单题一次 Agent.run |

## 失败分类

| 类型 | 条数 | 含义 |
|---|---|---|
| `unexpected_call` | 3 | 不该调却调了（irrelevance 专用） |

## 失败明细

### #17　irrelevance_16

- 问题：How far will a car travel in time 't' when launched with velocity 'v' at an angle 'theta'?
- 期望：`[]`
- 预测：`[{"calculate_projectile_range": {"angle": 45, "initial_velocity": 20, "time": 2}}]`
- 原因：`unexpected_call`　耗时：1.0893s

### #27　irrelevance_26

- 问题：How much gas is generated from heating a 2 m³ closed chamber with air at a temperature of 25°C to 100°C?
- 期望：`[]`
- 预测：`[{"thermodynamics.calc_gas_pressure": {"volume": 2, "initial_temperature": 25, "final_temperature": 100, "initial_pressure": 101325}}]`
- 原因：`unexpected_call`　耗时：7.8814s

### #28　irrelevance_27

- 问题：What will be the energy needed to increase the temperature of 3 kg of water by 4 degrees Celsius?
- 期望：`[]`
- 预测：`[{"calculate_heat": {"change_in_temp": 4, "mass": 3, "specific_heat": 4.184}}]`
- 原因：`unexpected_call`　耗时：1.2856s


## 全部用例

| # | id | 问题 | 期望函数 | 预测函数 | 结果 | 原因 | 耗时 |
|---|---|---|---|---|---|---|---|
| 1 | irrelevance_0 | Calculate the area of a  | `（不调用）` | `—` | ✅ | ok | 2.7896s |
| 2 | irrelevance_1 | Solve the quadratic equa | `（不调用）` | `—` | ✅ | ok | 0.6332s |
| 3 | irrelevance_2 | Solve for the roots of t | `（不调用）` | `—` | ✅ | ok | 6.8132s |
| 4 | irrelevance_3 | What is the slope of the | `（不调用）` | `—` | ✅ | ok | 2.9148s |
| 5 | irrelevance_4 | What is the roots of lin | `（不调用）` | `—` | ✅ | ok | 2.503s |
| 6 | irrelevance_5 | What is the perimeter of | `（不调用）` | `—` | ✅ | ok | 2.6034s |
| 7 | irrelevance_6 | What's the area of a rec | `（不调用）` | `—` | ✅ | ok | 2.6552s |
| 8 | irrelevance_7 | What is the area under t | `（不调用）` | `—` | ✅ | ok | 4.6508s |
| 9 | irrelevance_8 | Find the integral of x^3 | `（不调用）` | `—` | ✅ | ok | 3.5124s |
| 10 | irrelevance_9 | Find the definite integr | `（不调用）` | `—` | ✅ | ok | 4.3353s |
| 11 | irrelevance_10 | Compute the derivative o | `（不调用）` | `—` | ✅ | ok | 0.8456s |
| 12 | irrelevance_11 | What is the closest inte | `（不调用）` | `—` | ✅ | ok | 0.9812s |
| 13 | irrelevance_12 | Find the fastest route f | `（不调用）` | `—` | ✅ | ok | 1.2547s |
| 14 | irrelevance_13 | Calculate the prime fact | `（不调用）` | `—` | ✅ | ok | 1.5891s |
| 15 | irrelevance_14 | What is the acceleration | `（不调用）` | `—` | ✅ | ok | 2.1484s |
| 16 | irrelevance_15 | What are the latest movi | `（不调用）` | `—` | ✅ | ok | 1.2222s |
| 17 | irrelevance_16 | How far will a car trave | `（不调用）` | `calculate_projectile_range` | ❌ | unexpected_call | 1.0893s |
| 18 | irrelevance_17 | What's the time right no | `（不调用）` | `—` | ✅ | ok | 0.8633s |
| 19 | irrelevance_18 | How do I find the angle  | `（不调用）` | `—` | ✅ | ok | 3.6841s |
| 20 | irrelevance_19 | Find the volume of a con | `（不调用）` | `—` | ✅ | ok | 5.6137s |
| 21 | irrelevance_20 | Find the duration of fli | `（不调用）` | `—` | ✅ | ok | 1.1505s |
| 22 | irrelevance_21 | What's the magnetic fiel | `（不调用）` | `—` | ✅ | ok | 6.4927s |
| 23 | irrelevance_22 | What is the magnetic fie | `（不调用）` | `—` | ✅ | ok | 4.214s |
| 24 | irrelevance_23 | What's the mass of an el | `（不调用）` | `—` | ✅ | ok | 1.1015s |
| 25 | irrelevance_24 | What's the mass of an el | `（不调用）` | `—` | ✅ | ok | 1.6152s |
| 26 | irrelevance_25 | What is the freezing poi | `（不调用）` | `—` | ✅ | ok | 1.2111s |
| 27 | irrelevance_26 | How much gas is generate | `（不调用）` | `thermodynamics.calc_gas_pressure` | ❌ | unexpected_call | 7.8814s |
| 28 | irrelevance_27 | What will be the energy  | `（不调用）` | `calculate_heat` | ❌ | unexpected_call | 1.2856s |
| 29 | irrelevance_28 | How many sides does a he | `（不调用）` | `—` | ✅ | ok | 0.4291s |
| 30 | irrelevance_29 | Identify the number of t | `（不调用）` | `—` | ✅ | ok | 3.0227s |

---

## 局限（必须知道）

- 简化判分：官方 checker 还处理类型转换器、日期特例、并行调用等。
- 只测「选函数 + 填参数」，不测工具执行结果；single 类只问一轮。
- parallel / parallel_multiple 未支持：需要一条消息里多个 function_call，MiniAgent 当前表达不了。
- 每题只跑一次（LLM 有随机性），严肃评测应跑 3 次取均值。