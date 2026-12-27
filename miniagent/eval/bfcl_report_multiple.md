# BFCL v4 · multiple 评测报告

> 生成时间：2026-11-02 14:47:54　｜　用例 30 条　｜　模型 `qwen-plus`
> 数据来源：BFCL v4 官方仓库（multiple）

## 总体指标

| 指标 | 值 | 说明 |
|---|---|---|
| **函数调用准确率** | **93.3%** (28/30) | 简化判分，规则见 `eval/bfcl.py` |
| 平均延迟 | 1.5257s | 单题一次 Agent.run |

## 失败分类

| 类型 | 条数 | 含义 |
|---|---|---|
| `wrong_name` | 2 | 选错了函数 |

## 失败明细

### #11　multiple_10

- 问题：I need to delete some columns from my employees database on personal_data table. I want to remove their email addresses and social security numbers to respect privacy.
- 期望：`[{"database.modify_columns": {"db_name": ["employees"], "table": ["personal_data"], "operation": ["delete"], "columns": [["email", "ssn"], ["ssn", "email"], ["email", "social_security_number"], ["social_security_number", "email"], ["email", "social security number"], ["social security number", "email"]]}}]`
- 预测：`[{"database.create_backup": {"db_name": "employees", "backup_location": "/backups/employees_backup.sql"}}]`
- 原因：`wrong_name`　耗时：2.1857s

### #14　multiple_13

- 问题：How much revenue would company XYZ generate if we increase the sales units of product A by 10% while keeping the price the same?
- 期望：`[{"corporate_finance.revenue_forecast": {"company": ["XYZ"], "product": ["A", "Product A"], "sales_units_increase_percentage": [10]}}]`
- 预测：`[{"corporate_finance.product_price": {"company": "XYZ", "product": "A"}}]`
- 原因：`wrong_name`　耗时：1.87s


## 全部用例

| # | id | 问题 | 期望函数 | 预测函数 | 结果 | 原因 | 耗时 |
|---|---|---|---|---|---|---|---|
| 1 | multiple_0 | Can I find the dimension | `triangle_properties.get` | `triangle_properties.get` | ✅ | ok | 1.1633s |
| 2 | multiple_1 | Calculate the area of a  | `math.triangle_area_heron` | `math.triangle_area_heron` | ✅ | ok | 1.2408s |
| 3 | multiple_2 | What is the capital of B | `country_info.capital` | `country_info.capital` | ✅ | ok | 1.2602s |
| 4 | multiple_3 | Compute the Euclidean di | `EuclideanDistance.calculate` | `EuclideanDistance.calculate` | ✅ | ok | 1.0639s |
| 5 | multiple_4 | Can you calculate the di | `kinematics.calculate_displacement` | `kinematics.calculate_displacement` | ✅ | ok | 1.2314s |
| 6 | multiple_5 | What is the wind speed a | `weather.get_by_coordinates_date` | `weather.get_by_coordinates_date` | ✅ | ok | 1.5325s |
| 7 | multiple_6 | Calculate the capacitanc | `capacitance_calculator.calculate` | `capacitance_calculator.calculate` | ✅ | ok | 1.187s |
| 8 | multiple_7 | How to assess the popula | `wildlife_population.assess_growth` | `wildlife_population.assess_growth` | ✅ | ok | 2.2141s |
| 9 | multiple_8 | Find a 3 bedroom villa f | `realestate.find_properties` | `realestate.find_properties` | ✅ | ok | 2.3368s |
| 10 | multiple_9 | Calculate the average gr | `calculate_average` | `calculate_average` | ✅ | ok | 1.5663s |
| 11 | multiple_10 | I need to delete some co | `database.modify_columns` | `database.create_backup` | ❌ | wrong_name | 2.1857s |
| 12 | multiple_11 | Calculate the roots of a | `math_roots.quadratic` | `math_roots.quadratic` | ✅ | ok | 1.1422s |
| 13 | multiple_12 | What is the year over ye | `corporate_finance.calculate_YOY_growth_rate` | `corporate_finance.calculate_YOY_growth_rate` | ✅ | ok | 2.1275s |
| 14 | multiple_13 | How much revenue would c | `corporate_finance.revenue_forecast` | `corporate_finance.product_price` | ❌ | wrong_name | 1.87s |
| 15 | multiple_14 | Calculate the depreciate | `finance.property_depreciation` | `finance.property_depreciation` | ✅ | ok | 1.9753s |
| 16 | multiple_15 | How much is the potentia | `solarFarm.potential` | `solarFarm.potential` | ✅ | ok | 1.667s |
| 17 | multiple_16 | What's the required mini | `population_genetics.calculate_ne` | `population_genetics.calculate_ne` | ✅ | ok | 1.2848s |
| 18 | multiple_17 | Find the conversion rate | `currency_conversion.get_rate` | `currency_conversion.get_rate` | ✅ | ok | 1.2996s |
| 19 | multiple_18 | Who were the main partic | `european_history.battle_details` | `european_history.battle_details` | ✅ | ok | 1.0183s |
| 20 | multiple_19 | What are the three great | `religion_history.get_schisms` | `religion_history.get_schisms` | ✅ | ok | 1.0937s |
| 21 | multiple_20 | What is the price to com | `sculpture_price.calculate` | `sculpture_price.calculate` | ✅ | ok | 0.98s |
| 22 | multiple_21 | I want to generate a sou | `generate_sound_wave` | `generate_sound_wave` | ✅ | ok | 2.9261s |
| 23 | multiple_22 | What is the record for t | `sports_data.basketball.most_points_single_game` | `sports_data.basketball.most_points_single_game` | ✅ | ok | 1.1343s |
| 24 | multiple_23 | What are the current sta | `basketball.player_stats.get` | `basketball.player_stats.get` | ✅ | ok | 1.3376s |
| 25 | multiple_24 | What is the fastest rout | `route_planner.calculate_route` | `route_planner.calculate_route` | ✅ | ok | 2.2721s |
| 26 | multiple_25 | What is the cheapest sel | `video_games.store_price` | `video_games.store_price` | ✅ | ok | 1.2681s |
| 27 | multiple_26 | Find out the rewards for | `game_rewards.get` | `game_rewards.get` | ✅ | ok | 0.9467s |
| 28 | multiple_27 | What is the shortest pat | `maps.shortest_path` | `maps.shortest_path` | ✅ | ok | 2.0316s |
| 29 | multiple_28 | What's the root of quadr | `solve.quadratic_equation` | `solve.quadratic_equation` | ✅ | ok | 1.1338s |
| 30 | multiple_29 | Find the intersection po | `functions.intersect` | `functions.intersect` | ✅ | ok | 1.2801s |

---

## 局限（必须知道）

- 简化判分：官方 checker 还处理类型转换器、日期特例、并行调用等。
- 只测「选函数 + 填参数」，不测工具执行结果；single 类只问一轮。
- parallel / parallel_multiple 未支持：需要一条消息里多个 function_call，MiniAgent 当前表达不了。
- 每题只跑一次（LLM 有随机性），严肃评测应跑 3 次取均值。