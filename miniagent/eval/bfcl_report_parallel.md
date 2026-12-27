# BFCL v4 · parallel 评测报告

> 生成时间：2026-11-02 14:56:40　｜　用例 20 条　｜　模型 `qwen-plus`
> 数据来源：BFCL v4 官方仓库（parallel）

## 总体指标

| 指标 | 值 | 说明 |
|---|---|---|
| **函数调用准确率** | **80.0%** (16/20) | 简化判分，规则见 `eval/bfcl.py` |
| 平均延迟 | 2.3654s | 单题一次 Agent.run |

## 失败分类

| 类型 | 条数 | 含义 |
|---|---|---|
| `wrong_arg:year` | 1 | 参数值不在可接受范围 |
| `too_few_calls` | 1 | 调用次数少于标准答案 |
| `wrong_arg:years` | 1 | 参数值不在可接受范围 |
| `wrong_arg:interest_rate` | 1 | 参数值不在可接受范围 |

## 失败明细

### #9　parallel_8

- 问题：Fetch the population of New York City, NY,  and Los Angeles, CA from US Census Database, and also get the population data for Alaska state and USA
- 期望：`[{"database_us_census.get_population": {"area": ["New York City", "NY", "New York City, NY", "NYC"], "type": ["city"], "year": ["", 2000]}}, {"database_us_census.get_population": {"area": ["Los Angeles", "Los Angeles, CA", "CA", "Los Angeles, CA"], "type": ["city"], "year": ["", 2000]}}, {"database_us_census.get_population": {"area": ["Alaska"], "type": ["state"], "year": ["", 2000]}}, {"database_us_census.get_population": {"area": ["USA", "United States", "United States of America"], "type": ["country"], "year": ["", 2000]}}]`
- 预测：`[{"database_us_census.get_population": {"area": "New York City", "type": "city", "year": 2020}}, {"database_us_census.get_population": {"area": "Los Angeles", "type": "city", "year": 2020}}, {"database_us_census.get_population": {"area": "Alaska", "type": "state", "year": 2020}}, {"database_us_census.get_population": {"area": "USA", "type": "country", "year": 2020}}]`
- 原因：`wrong_arg:year`　耗时：3.8207s

### #10　parallel_9

- 问题：Find two movie theatres near San Diego with availability for Tenet at 5 pm and No Time To Die at 7:30 pm.
- 期望：`[{"find_movie_showing": {"location": ["San Diego", "San Diego, CA", "CA"], "movie": [["Tenet"]], "time": [["5 pm"], ["17:00"]]}}, {"find_movie_showing": {"location": ["San Diego", "San Diego, CA", "CA"], "movie": [["No Time To Die"]], "time": [["7:30 pm"], ["19:30"]]}}]`
- 预测：`[{"find_movie_showing": {"location": "San Diego, CA", "movie": ["Tenet", "No Time To Die"], "time": ["5 pm", "7:30 pm"]}}]`
- 原因：`too_few_calls`　耗时：1.4418s

### #15　parallel_14

- 问题：Calculate the Present Value of an investment paying $1000 per year, with an interest rate of 5%, for 10, 20 and 30 years.
- 期望：`[{"calculate_present_value": {"payment_per_year": [1000], "interest_rate": [0.05], "years": [20]}}, {"calculate_present_value": {"payment_per_year": [1000], "interest_rate": [0.05], "years": [30]}}, {"calculate_present_value": {"payment_per_year": [1000], "interest_rate": [0.05], "years": [10]}}]`
- 预测：`[{"calculate_present_value": {"payment_per_year": 1000, "interest_rate": 0.05, "years": 10}}, {"calculate_present_value": {"payment_per_year": 1000, "interest_rate": 0.05, "years": 20}}, {"calculate_present_value": {"payment_per_year": 1000, "interest_rate": 0.05, "years": 30}}]`
- 原因：`wrong_arg:years`　耗时：3.4771s

### #20　parallel_19

- 问题：Calculate the monthly mortgage payment for a loan amount of $400,000, with an annual interest rate of 4% and a loan term of 15, 20 and 30 years.
- 期望：`[{"calculate_mortgage_payment": {"loan_amount": [400000], "interest_rate": [0.04], "loan_term": [15]}}, {"calculate_mortgage_payment": {"loan_amount": [400000], "interest_rate": [0.04], "loan_term": [20]}}, {"calculate_mortgage_payment": {"loan_amount": [400000], "interest_rate": [0.04], "loan_term": [30]}}]`
- 预测：`[{"calculate_mortgage_payment": {"loan_amount": 400000, "interest_rate": 4, "loan_term": 15}}, {"calculate_mortgage_payment": {"loan_amount": 400000, "interest_rate": 4, "loan_term": 20}}, {"calculate_mortgage_payment": {"loan_amount": 400000, "interest_rate": 4, "loan_term": 30}}]`
- 原因：`wrong_arg:interest_rate`　耗时：3.4234s


## 全部用例

| # | id | 问题 | 期望函数 | 预测函数 | 结果 | 原因 | 耗时 |
|---|---|---|---|---|---|---|---|
| 1 | parallel_0 | Play songs from the arti | `spotify.play` | `spotify.play,spotify.play` | ✅ | ok | 1.5641s |
| 2 | parallel_1 | Calculate the induced el | `calculate_em_force` | `calculate_em_force,calculate_em_force` | ✅ | ok | 1.822s |
| 3 | parallel_2 | Calculate the resistance | `calculate_resistance` | `calculate_resistance,calculate_resistance` | ✅ | ok | 2.063s |
| 4 | parallel_3 | Get the protein sequence | `protein_info.get_sequence_and_3D` | `protein_info.get_sequence_and_3D,protein_info.get_sequence_and_3D,protein_info.get_sequence_and_3D` | ✅ | ok | 2.8607s |
| 5 | parallel_4 | Calculate the body mass  | `calculate_bmi` | `calculate_bmi,calculate_bmi` | ✅ | ok | 1.5412s |
| 6 | parallel_5 | Find the list of TV show | `streaming_services.shows_list_and_ratings` | `streaming_services.shows_list_and_ratings,streaming_services.shows_list_and_ratings` | ✅ | ok | 2.1979s |
| 7 | parallel_6 | Calculate the amount of  | `calculate_sales_tax` | `calculate_sales_tax,calculate_sales_tax,calculate_sales_tax` | ✅ | ok | 2.8311s |
| 8 | parallel_7 | Find the factorial of 5, | `math.factorial` | `math.factorial,math.factorial,math.factorial` | ✅ | ok | 1.6745s |
| 9 | parallel_8 | Fetch the population of  | `database_us_census.get_population` | `database_us_census.get_population,database_us_census.get_population,database_us_census.get_population,database_us_census.get_population` | ❌ | wrong_arg:year | 3.8207s |
| 10 | parallel_9 | Find two movie theatres  | `find_movie_showing` | `find_movie_showing` | ❌ | too_few_calls | 1.4418s |
| 11 | parallel_10 | Compute the Pythagorean  | `math.pythagoras` | `math.pythagoras,math.pythagoras` | ✅ | ok | 1.5607s |
| 12 | parallel_11 | Predict house price for  | `ml.predict_house_price` | `ml.predict_house_price,ml.predict_house_price` | ✅ | ok | 1.7092s |
| 13 | parallel_12 | Build a decision tree cl | `model.DecisionTreeClassifier` | `model.DecisionTreeClassifier,model.DecisionTreeClassifier` | ✅ | ok | 1.9471s |
| 14 | parallel_13 | Can you give me 95% conf | `confidence_interval.calculate` | `confidence_interval.calculate,confidence_interval.calculate` | ✅ | ok | 2.6295s |
| 15 | parallel_14 | Calculate the Present Va | `calculate_present_value` | `calculate_present_value,calculate_present_value,calculate_present_value` | ❌ | wrong_arg:years | 3.4771s |
| 16 | parallel_15 | What will be the capital | `calculate_capital_gains_tax` | `calculate_capital_gains_tax,calculate_capital_gains_tax` | ✅ | ok | 2.4711s |
| 17 | parallel_16 | Calculate return on inve | `calculate_return_on_investment` | `calculate_return_on_investment,calculate_return_on_investment` | ✅ | ok | 1.9418s |
| 18 | parallel_17 | Get the latest closing p | `get_stock_data` | `get_stock_data,get_stock_data,get_stock_data` | ✅ | ok | 2.9853s |
| 19 | parallel_18 | Calculate the Future Val | `financials.calculate_future_value` | `financials.calculate_future_value,financials.calculate_future_value,financials.calculate_future_value` | ✅ | ok | 3.3458s |
| 20 | parallel_19 | Calculate the monthly mo | `calculate_mortgage_payment` | `calculate_mortgage_payment,calculate_mortgage_payment,calculate_mortgage_payment` | ❌ | wrong_arg:interest_rate | 3.4234s |

---

## 局限（必须知道）

- 简化判分：官方 checker 还处理类型转换器、日期特例、并行调用等。
- 只测「选函数 + 填参数」，不测工具执行结果；single 类只问一轮。
- parallel 依赖模型在一条回复里给全所有调用；如果模型分多轮给，会判 too_few_calls。
- 每题只跑一次（LLM 有随机性），严肃评测应跑 3 次取均值。