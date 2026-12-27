# BFCL v4 · parallel_multiple 评测报告

> 生成时间：2026-11-02 14:57:28　｜　用例 20 条　｜　模型 `qwen-plus`
> 数据来源：BFCL v4 官方仓库（parallel_multiple）

## 总体指标

| 指标 | 值 | 说明 |
|---|---|---|
| **函数调用准确率** | **95.0%** (19/20) | 简化判分，规则见 `eval/bfcl.py` |
| 平均延迟 | 1.9094s | 单题一次 Agent.run |

## 失败分类

| 类型 | 条数 | 含义 |
|---|---|---|
| `wrong_arg:property` | 1 | 参数值不在可接受范围 |

## 失败明细

### #4　parallel_multiple_3

- 问题：What are the length and the width of a rectangle which has a perimeter of 14 and area of 15.
- 期望：`[{"get_rectangle_property": {"perimeter": [14], "area": [15], "property": ["width"], "tolerance": [""]}}, {"get_rectangle_property": {"perimeter": [14], "area": [15], "property": ["length"], "tolerance": ["", 0.1]}}]`
- 预测：`[{"get_rectangle_property": {"perimeter": 14, "area": 15, "property": "length"}}, {"get_rectangle_property": {"perimeter": 14, "area": 15, "property": "width"}}]`
- 原因：`wrong_arg:property`　耗时：1.8677s


## 全部用例

| # | id | 问题 | 期望函数 | 预测函数 | 结果 | 原因 | 耗时 |
|---|---|---|---|---|---|---|---|
| 1 | parallel_multiple_0 | Find the sum of all the  | `math_toolkit.sum_of_multiples` | `math_toolkit.sum_of_multiples,math_toolkit.product_of_primes` | ✅ | ok | 1.9426s |
| 2 | parallel_multiple_1 | Find the area of a recta | `area_rectangle.calculate` | `area_rectangle.calculate,area_circle.calculate` | ✅ | ok | 1.5194s |
| 3 | parallel_multiple_2 | Find the area and perime | `circle.calculate_area` | `circle.calculate_area,circle.calculate_circumference` | ✅ | ok | 1.3207s |
| 4 | parallel_multiple_3 | What are the length and  | `get_rectangle_property` | `get_rectangle_property,get_rectangle_property` | ❌ | wrong_arg:property | 1.8677s |
| 5 | parallel_multiple_4 | Calculate the area under | `integral` | `integral,derivative` | ✅ | ok | 1.6325s |
| 6 | parallel_multiple_5 | Calculate the Greatest C | `gcd` | `gcd,lcm` | ✅ | ok | 1.6073s |
| 7 | parallel_multiple_6 | Find all prime numbers b | `find_prime_numbers` | `find_prime_numbers,get_fibonacci_sequence` | ✅ | ok | 1.4816s |
| 8 | parallel_multiple_7 | Calculate the time requi | `kinematics.calculate_time` | `kinematics.calculate_time,kinematics.calculate_time` | ✅ | ok | 1.7282s |
| 9 | parallel_multiple_8 | Calculate the final velo | `kinematics.final_velocity` | `kinematics.final_velocity,kinematics.distance_traveled` | ✅ | ok | 2.2114s |
| 10 | parallel_multiple_9 | Book a flight from Seatt | `flight_book` | `flight_book,hotel_book` | ✅ | ok | 1.6657s |
| 11 | parallel_multiple_10 | Buy me a ticket to the M | `musical_ticket.buy` | `musical_ticket.buy,train_ticket.buy` | ✅ | ok | 2.1304s |
| 12 | parallel_multiple_11 | What is the Electric fie | `physics.electric_field` | `physics.electric_field,physics.magnetic_field` | ✅ | ok | 1.7736s |
| 13 | parallel_multiple_12 | Calculate the magnetic f | `calculate_magnetic_field` | `calculate_magnetic_field,calculate_voltage_difference` | ✅ | ok | 1.5277s |
| 14 | parallel_multiple_13 | 'Calculate the energy re | `energy_calculator.calculate` | `energy_calculator.calculate,energy_calculator.calculate` | ✅ | ok | 2.764s |
| 15 | parallel_multiple_14 | Give me the population s | `animal_population.get_history` | `animal_population.get_history,animal_population.get_history,animal_population.get_projection,animal_population.get_projection` | ✅ | ok | 3.5336s |
| 16 | parallel_multiple_15 | Find a Chinese restauran | `restaurant.search` | `restaurant.search,restaurant.search,flight.search` | ✅ | ok | 2.6884s |
| 17 | parallel_multiple_16 | Calculate the factorial  | `calculate_factorial` | `calculate_factorial,generate_prime` | ✅ | ok | 1.6225s |
| 18 | parallel_multiple_17 | How many steps do I need | `steps_calorie_calculation` | `steps_calorie_calculation,hydration_calculator` | ✅ | ok | 1.3364s |
| 19 | parallel_multiple_18 | I need to convert 10 dol | `currency_conversion` | `currency_conversion,banking_service` | ✅ | ok | 1.7631s |
| 20 | parallel_multiple_19 | Perform Gaussian integra | `math.gaussian_integral` | `math.gaussian_integral,math.definite_integral` | ✅ | ok | 2.0703s |

---

## 局限（必须知道）

- 简化判分：官方 checker 还处理类型转换器、日期特例、并行调用等。
- 只测「选函数 + 填参数」，不测工具执行结果；single 类只问一轮。
- parallel 依赖模型在一条回复里给全所有调用；如果模型分多轮给，会判 too_few_calls。
- 每题只跑一次（LLM 有随机性），严肃评测应跑 3 次取均值。