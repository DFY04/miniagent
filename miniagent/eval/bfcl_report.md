# BFCL v4 · simple_python 评测报告

> 生成时间：2026-11-02 16:24:17　｜　用例 400 条　｜　模型 `qwen-plus`
> 数据来源：BFCL v4 官方仓库（simple_python）

## 总体指标

| 指标 | 值 | 说明 |
|---|---|---|
| **函数调用准确率** | **96.5%** (386/400) | 简化判分，规则见 `eval/bfcl.py` |
| 平均延迟 | 1.2561s | 单题一次 Agent.run |

## 失败分类

| 类型 | 条数 | 含义 |
|---|---|---|
| `wrong_arg:annual_interest_rate` | 2 | 参数值不在可接受范围 |
| `missing_arg:root_type` | 1 | 漏了必填参数 |
| `invalid_json` | 1 | function_call 的参数不是合法 JSON |
| `wrong_arg:annual_return` | 1 | 参数值不在可接受范围 |
| `wrong_arg:annual_growth_rate` | 1 | 参数值不在可接受范围 |
| `wrong_arg:interest_rate` | 1 | 参数值不在可接受范围 |
| `wrong_arg:energy_type` | 1 | 参数值不在可接受范围 |
| `no_call` | 1 | 模型没调工具 |
| `wrong_arg:include_people` | 1 | 参数值不在可接受范围 |
| `wrong_arg:location` | 1 | 参数值不在可接受范围 |
| `wrong_arg:pack_size` | 1 | 参数值不在可接受范围 |
| `wrong_arg:items` | 1 | 参数值不在可接受范围 |
| `wrong_arg:start_date` | 1 | 参数值不在可接受范围 |

## 失败明细

### #6　simple_python_5

- 问题：Find all the roots of a quadratic equation given coefficients a = 3, b = -11, and c = -4.
- 期望：`[{"solve_quadratic": {"a": [3], "b": [-11], "c": [-4], "root_type": ["all"]}}]`
- 预测：`[{"solve_quadratic": {"a": 3, "b": -11, "c": -4}}]`
- 原因：`missing_arg:root_type`　耗时：1.1519s

### #90　simple_python_89

- 问题：Fetch all records for students studying Science in 'Bluebird High School' from the StudentDB.
- 期望：`[{"db_fetch_records": {"database_name": ["StudentDB"], "table_name": ["students"], "conditions": [{"department": ["Science"], "school": ["Bluebird High School", "Bluebird HS"]}], "fetch_limit": ["", 0]}}]`
- 预测：`[{"db_fetch_records": {}}]`
- 原因：`invalid_json`　耗时：1.3457s

### #134　simple_python_133

- 问题：Predict the future value of a $5000 investment with an annual interest rate of 5% in 3 years with monthly compounding.
- 期望：`[{"finance.predict_future_value": {"present_value": [5000], "annual_interest_rate": [0.05], "compounding_periods_per_year": [12], "time_years": [3]}}]`
- 预测：`[{"finance.predict_future_value": {"present_value": 5000, "annual_interest_rate": 5, "time_years": 3, "compounding_periods_per_year": 12}}]`
- 原因：`wrong_arg:annual_interest_rate`　耗时：1.7037s

### #135　simple_python_134

- 问题：Predict the total expected profit of stocks XYZ in 5 years given I have invested $5000 and annual return rate is 7%.
- 期望：`[{"investment.predictProfit": {"investment_amount": [5000], "annual_return": [0.07], "years": [5]}}]`
- 预测：`[{"investment.predictProfit": {"annual_return": 7, "investment_amount": 5000, "years": 5}}]`
- 原因：`wrong_arg:annual_return`　耗时：1.6405s

### #138　simple_python_137

- 问题：Calculate the projected return on a $5000 investment in ABC company's stock, if the expected annual growth rate is 6% and the holding period is 5 years.
- 期望：`[{"calculate_stock_return": {"investment_amount": [5000], "annual_growth_rate": [0.06], "holding_period": [5], "dividends": ["", false]}}]`
- 预测：`[{"calculate_stock_return": {"investment_amount": 5000, "annual_growth_rate": 6, "holding_period": 5}}]`
- 原因：`wrong_arg:annual_growth_rate`　耗时：1.2326s

### #146　simple_python_145

- 问题：Calculate the compounded interest for an initial principal of $5000, annual interest rate of 5%, and compounding period of 10 years.
- 期望：`[{"calculate_compounded_interest": {"principal": [5000], "interest_rate": [0.05], "period": [10], "compounding_frequency": ["Annually", ""]}}]`
- 预测：`[{"calculate_compounded_interest": {"principal": 5000, "interest_rate": 5, "period": 10}}]`
- 原因：`wrong_arg:interest_rate`　耗时：1.2617s

### #151　simple_python_150

- 问题：Calculate the return of investment of a bank's savings account with a deposit of $1000, annual interest rate of 3% for 1 year.
- 期望：`[{"calculate_roi": {"deposit": [1000], "annual_interest_rate": [0.03], "years": [1]}}]`
- 预测：`[{"calculate_roi": {"annual_interest_rate": 3, "deposit": 1000, "years": 1}}]`
- 原因：`wrong_arg:annual_interest_rate`　耗时：1.2072s

### #203　simple_python_202

- 问题：How many greenhouse gas emissions would I save if I switched to renewable energy sources for 3 months in California?
- 期望：`[{"calculate_emission_savings": {"energy_type": ["renewable"], "usage_duration": [3], "region": ["California", "CA"]}}]`
- 预测：`[{"calculate_emission_savings": {"energy_type": "solar", "region": "California", "usage_duration": 3}}]`
- 原因：`wrong_arg:energy_type`　耗时：1.1734s

### #249　simple_python_248

- 问题：Who invented the theory of relativity and in which year?
- 期望：`[{"science_history.get_invention": {"invention_name": ["theory of relativity", "Theory of Relativity"], "want_year": [true]}}]`
- 预测：`"（没有调用工具）"`
- 原因：`no_call`　耗时：2.3694s

### #250　simple_python_249

- 问题：Tell me more about Christianity and its history till the 14th century
- 期望：`[{"religion.history_info": {"religion": ["Christianity"], "till_century": [14], "include_people": [false, ""]}}]`
- 预测：`[{"religion.history_info": {"religion": "Christianity", "till_century": 14, "include_people": true}}]`
- 原因：`wrong_arg:include_people`　耗时：1.2118s

### #268　simple_python_267

- 问题：Find the top rated modern sculpture exhibition happening in New York in the upcoming month.
- 期望：`[{"find_exhibition": {"location": ["New York City, NY"], "art_form": ["sculpture", "modern sculpture"], "month": [""], "user_ratings": ["high"]}}]`
- 预测：`[{"find_exhibition": {"art_form": "sculpture", "location": "New York, NY", "user_ratings": "high"}}]`
- 原因：`wrong_arg:location`　耗时：1.2793s

### #374　simple_python_373

- 问题：I want to buy apples, rice, and 12 pack of bottled water from a Walmart near San Jose. Show me the product information and stock availability.
- 期望：`[{"walmart.purchase": {"loc": ["San Jose", "San Jose, CA"], "product_list": [["apples", "rice", "bottled water"], ["apples", "rice", "water"]], "pack_size": [[1, 1, 12]]}}]`
- 预测：`[{"walmart.purchase": {"loc": "San Jose", "product_list": ["apples", "rice", "bottled water"], "pack_size": [null, null, 12]}}]`
- 原因：`wrong_arg:pack_size`　耗时：1.4774s

### #376　simple_python_375

- 问题：Check the total price for three pumpkins and two dozen eggs at Walmart.
- 期望：`[{"walmart.check_price": {"items": [["pumpkins", "eggs"], ["pumpkin", "dozen eggs"]], "quantities": [[3, 24], [3, 2]], "store_location": [""]}}]`
- 预测：`[{"walmart.check_price": {"items": ["pumpkin", "eggs"], "quantities": [3, 24]}}]`
- 原因：`wrong_arg:items`　耗时：1.1365s

### #383　simple_python_382

- 问题：Book a single room for two nights at the Hilton Hotel in Chicago, starting from 10th December 2022.
- 期望：`[{"book_hotel": {"hotel_name": ["Hilton Hotel", "Hilton"], "location": ["Chicago"], "room_type": ["single"], "start_date": ["2022-12-10", "10/12/2022", "Dec 10, 2022", "December 10, 2022"], "nights": [2]}}]`
- 预测：`[{"book_hotel": {"hotel_name": "Hilton Hotel", "location": "Chicago", "nights": 2, "room_type": "single", "start_date": "10th December 2022"}}]`
- 原因：`wrong_arg:start_date`　耗时：1.5507s


## 全部用例

| # | id | 问题 | 期望函数 | 预测函数 | 结果 | 原因 | 耗时 |
|---|---|---|---|---|---|---|---|
| 1 | simple_python_0 | Find the area of a trian | `calculate_triangle_area` | `calculate_triangle_area` | ✅ | ok | 1.0127s |
| 2 | simple_python_1 | Calculate the factorial  | `math.factorial` | `math.factorial` | ✅ | ok | 0.8017s |
| 3 | simple_python_2 | Calculate the hypotenuse | `math.hypot` | `math.hypot` | ✅ | ok | 0.9102s |
| 4 | simple_python_3 | Find the roots of a quad | `algebra.quadratic_roots` | `algebra.quadratic_roots` | ✅ | ok | 1.2116s |
| 5 | simple_python_4 | Solve a quadratic equati | `solve_quadratic_equation` | `solve_quadratic_equation` | ✅ | ok | 1.0664s |
| 6 | simple_python_5 | Find all the roots of a  | `solve_quadratic` | `solve_quadratic` | ❌ | missing_arg:root_type | 1.1519s |
| 7 | simple_python_6 | What are the roots of th | `solve_quadratic` | `solve_quadratic` | ✅ | ok | 1.066s |
| 8 | simple_python_7 | What is the circumferenc | `calculate_circumference` | `calculate_circumference` | ✅ | ok | 1.0725s |
| 9 | simple_python_8 | What's the area of a cir | `geometry.area_circle` | `geometry.area_circle` | ✅ | ok | 0.7655s |
| 10 | simple_python_9 | Calculate the area of a  | `geometry.calculate_area_circle` | `geometry.calculate_area_circle` | ✅ | ok | 0.8357s |
| 11 | simple_python_10 | Calculate the area of a  | `calculate_area` | `calculate_area` | ✅ | ok | 1.1481s |
| 12 | simple_python_11 | What is the area of a tr | `calculate_triangle_area` | `calculate_triangle_area` | ✅ | ok | 0.9825s |
| 13 | simple_python_12 | Calculate the circumfere | `geometry.circumference` | `geometry.circumference` | ✅ | ok | 0.8692s |
| 14 | simple_python_13 | Calculate the area under | `calculate_area_under_curve` | `calculate_area_under_curve` | ✅ | ok | 1.1009s |
| 15 | simple_python_14 | Calculate the derivative | `calculate_derivative` | `calculate_derivative` | ✅ | ok | 0.9488s |
| 16 | simple_python_15 | Calculate the area under | `integrate` | `integrate` | ✅ | ok | 1.2717s |
| 17 | simple_python_16 | Calculate the derivative | `calculus.derivative` | `calculus.derivative` | ✅ | ok | 1.1146s |
| 18 | simple_python_17 | Find the prime factors o | `get_prime_factors` | `get_prime_factors` | ✅ | ok | 0.9889s |
| 19 | simple_python_18 | Find the prime factors o | `number_analysis.prime_factors` | `number_analysis.prime_factors` | ✅ | ok | 1.0372s |
| 20 | simple_python_19 | Calculate the greatest c | `math.gcd` | `math.gcd` | ✅ | ok | 1.006s |
| 21 | simple_python_20 | Find the highest common  | `math.hcf` | `math.hcf` | ✅ | ok | 0.99s |
| 22 | simple_python_21 | Find the Greatest Common | `number_theory.gcd` | `number_theory.gcd` | ✅ | ok | 1.0369s |
| 23 | simple_python_22 | Calculate the greatest c | `math.gcd` | `math.gcd` | ✅ | ok | 1.0654s |
| 24 | simple_python_23 | What is the prime factor | `prime_factorize` | `prime_factorize` | ✅ | ok | 0.984s |
| 25 | simple_python_24 | Find the greatest common | `math.gcd` | `math.gcd` | ✅ | ok | 1.0483s |
| 26 | simple_python_25 | Calculate the final velo | `calculate_final_velocity` | `calculate_final_velocity` | ✅ | ok | 0.8234s |
| 27 | simple_python_26 | Calculate the velocity o | `calculate_velocity` | `calculate_velocity` | ✅ | ok | 0.9283s |
| 28 | simple_python_27 | Calculate the final velo | `final_velocity` | `final_velocity` | ✅ | ok | 1.0616s |
| 29 | simple_python_28 | Calculate the displaceme | `calculate_displacement` | `calculate_displacement` | ✅ | ok | 1.2091s |
| 30 | simple_python_29 | What is the final speed  | `calculate_final_speed` | `calculate_final_speed` | ✅ | ok | 0.8477s |
| 31 | simple_python_30 | What is the final veloci | `kinematics.final_velocity_from_distance` | `kinematics.final_velocity_from_distance` | ✅ | ok | 0.975s |
| 32 | simple_python_31 | Calculate the final velo | `calculate_final_velocity` | `calculate_final_velocity` | ✅ | ok | 1.2001s |
| 33 | simple_python_32 | Calculate the final spee | `calculate_final_speed` | `calculate_final_speed` | ✅ | ok | 1.0535s |
| 34 | simple_python_33 | Get directions from Sydn | `get_directions` | `get_directions` | ✅ | ok | 2.0207s |
| 35 | simple_python_34 | Create an itinerary for  | `travel_itinerary_generator` | `travel_itinerary_generator` | ✅ | ok | 1.3501s |
| 36 | simple_python_35 | Find an all vegan restau | `vegan_restaurant.find_nearby` | `vegan_restaurant.find_nearby` | ✅ | ok | 1.2123s |
| 37 | simple_python_36 | Find the shortest drivin | `get_shortest_driving_distance` | `get_shortest_driving_distance` | ✅ | ok | 1.1098s |
| 38 | simple_python_37 | Find the estimated trave | `route.estimate_time` | `route.estimate_time` | ✅ | ok | 1.3355s |
| 39 | simple_python_38 | What is the electrostati | `calculate_electrostatic_potential` | `calculate_electrostatic_potential` | ✅ | ok | 1.7866s |
| 40 | simple_python_39 | Calculate the electric f | `calculate_electric_field` | `calculate_electric_field` | ✅ | ok | 1.0632s |
| 41 | simple_python_40 | Calculate the magnetic f | `calculate_magnetic_field` | `calculate_magnetic_field` | ✅ | ok | 0.9043s |
| 42 | simple_python_41 | Calculate the electromag | `electromagnetic_force` | `electromagnetic_force` | ✅ | ok | 1.2337s |
| 43 | simple_python_42 | Calculate the resonant f | `calculate_resonant_frequency` | `calculate_resonant_frequency` | ✅ | ok | 1.3502s |
| 44 | simple_python_43 | Calculate the magnetic f | `calculate_magnetic_field_strength` | `calculate_magnetic_field_strength` | ✅ | ok | 1.1217s |
| 45 | simple_python_44 | Calculate the electric f | `calculate_electric_field_strength` | `calculate_electric_field_strength` | ✅ | ok | 0.9921s |
| 46 | simple_python_45 | Calculate the energy (in | `thermo.calculate_energy` | `thermo.calculate_energy` | ✅ | ok | 1.2939s |
| 47 | simple_python_46 | Calculate the final temp | `calculate_final_temperature` | `calculate_final_temperature` | ✅ | ok | 1.4322s |
| 48 | simple_python_47 | Find the boiling point a | `get_boiling_melting_points` | `get_boiling_melting_points` | ✅ | ok | 1.1356s |
| 49 | simple_python_48 | What is the density of a | `calculate_density` | `calculate_density` | ✅ | ok | 0.928s |
| 50 | simple_python_49 | Calculate the absolute p | `calc_absolute_pressure` | `calc_absolute_pressure` | ✅ | ok | 1.0025s |
| 51 | simple_python_50 | What is the change in en | `entropy_change.calculate` | `entropy_change.calculate` | ✅ | ok | 1.4263s |
| 52 | simple_python_51 | Calculate the entropy ch | `calculate_entropy_change` | `calculate_entropy_change` | ✅ | ok | 1.2586s |
| 53 | simple_python_52 | Calculate the heat capac | `calc_heat_capacity` | `calc_heat_capacity` | ✅ | ok | 1.1084s |
| 54 | simple_python_53 | Retrieve the sequence of | `fetch_DNA_sequence` | `fetch_DNA_sequence` | ✅ | ok | 0.9189s |
| 55 | simple_python_54 | Identify the protein seq | `get_protein_sequence` | `get_protein_sequence` | ✅ | ok | 0.8487s |
| 56 | simple_python_55 | Find me detailed informa | `biology.get_cell_info` | `biology.get_cell_info` | ✅ | ok | 1.0185s |
| 57 | simple_python_56 | What are the names of pr | `cellbio.get_proteins` | `cellbio.get_proteins` | ✅ | ok | 1.313s |
| 58 | simple_python_57 | Calculate the cell densi | `calculate_cell_density` | `calculate_cell_density` | ✅ | ok | 1.0773s |
| 59 | simple_python_58 | What is the function of  | `cell_biology.function_lookup` | `cell_biology.function_lookup` | ✅ | ok | 1.3092s |
| 60 | simple_python_59 | Calculate the molecular  | `calculate_molecular_weight` | `calculate_molecular_weight` | ✅ | ok | 1.3116s |
| 61 | simple_python_60 | Find the type of gene mu | `mutation_type.find` | `mutation_type.find` | ✅ | ok | 0.9873s |
| 62 | simple_python_61 | Predict whether a person | `diabetes_prediction` | `diabetes_prediction` | ✅ | ok | 1.4951s |
| 63 | simple_python_62 | Analyze the DNA sequence | `analyze_dna_sequence` | `analyze_dna_sequence` | ✅ | ok | 1.5467s |
| 64 | simple_python_63 | Find out how genetically | `genetics.calculate_similarity` | `genetics.calculate_similarity` | ✅ | ok | 1.1042s |
| 65 | simple_python_64 | What is the genotype fre | `calculate_genotype_frequency` | `calculate_genotype_frequency` | ✅ | ok | 1.2162s |
| 66 | simple_python_65 | Calculate the Population | `calculate_density` | `calculate_density` | ✅ | ok | 1.5721s |
| 67 | simple_python_66 | Get me data on average p | `ecology_data.precipitation_stats` | `ecology_data.precipitation_stats` | ✅ | ok | 1.4629s |
| 68 | simple_python_67 | Identify a small green b | `identify_bird` | `identify_bird` | ✅ | ok | 1.0575s |
| 69 | simple_python_68 | Predict the growth of fo | `forest_growth_forecast` | `forest_growth_forecast` | ✅ | ok | 1.2825s |
| 70 | simple_python_69 | Find out the population  | `ecology.get_turtle_population` | `ecology.get_turtle_population` | ✅ | ok | 1.2408s |
| 71 | simple_python_70 | What is the carbon footp | `calculate_vehicle_emission` | `calculate_vehicle_emission` | ✅ | ok | 1.0979s |
| 72 | simple_python_71 | Generate a DNA sequence  | `generate_DNA_sequence` | `generate_DNA_sequence` | ✅ | ok | 1.4123s |
| 73 | simple_python_72 | Calculate the expected e | `calculate_fitness` | `calculate_fitness` | ✅ | ok | 1.3552s |
| 74 | simple_python_73 | What's the projected pop | `population_projections` | `population_projections` | ✅ | ok | 1.6399s |
| 75 | simple_python_74 | Calculate the evolution  | `calculate_bacteria_evolution_rate` | `calculate_bacteria_evolution_rate` | ✅ | ok | 1.2407s |
| 76 | simple_python_75 | Estimate the population  | `elephant_population_estimate` | `elephant_population_estimate` | ✅ | ok | 1.2361s |
| 77 | simple_python_76 | Get me the predictions o | `prediction.evolution` | `prediction.evolution` | ✅ | ok | 1.1494s |
| 78 | simple_python_77 | Find a nearby restaurant | `restaurant.find_nearby` | `restaurant.find_nearby` | ✅ | ok | 1.1109s |
| 79 | simple_python_78 | Get the average temperat | `average_temperature` | `average_temperature` | ✅ | ok | 1.0103s |
| 80 | simple_python_79 | Create a histogram for s | `create_histogram` | `create_histogram` | ✅ | ok | 1.3808s |
| 81 | simple_python_80 | I want to find 5 restaur | `find_restaurants` | `find_restaurants` | ✅ | ok | 1.3309s |
| 82 | simple_python_81 | Find the fastest route f | `map_routing.fastest_route` | `map_routing.fastest_route` | ✅ | ok | 1.2236s |
| 83 | simple_python_82 | Calculate the average of | `calculate_average` | `calculate_average` | ✅ | ok | 1.3018s |
| 84 | simple_python_83 | Calculate the distance b | `calculate_distance` | `calculate_distance` | ✅ | ok | 1.6883s |
| 85 | simple_python_84 | Calculate the Body Mass  | `calculate_bmi` | `calculate_bmi` | ✅ | ok | 1.6473s |
| 86 | simple_python_85 | What's the approximate d | `geo_distance.calculate` | `geo_distance.calculate` | ✅ | ok | 1.2138s |
| 87 | simple_python_86 | Find the shortest distan | `city_distance.find_shortest` | `city_distance.find_shortest` | ✅ | ok | 1.2766s |
| 88 | simple_python_87 | Sort the list [5, 3, 4,  | `array_sort` | `array_sort` | ✅ | ok | 1.2531s |
| 89 | simple_python_88 | Calculate the BMI (Body  | `calculate_BMI` | `calculate_BMI` | ✅ | ok | 1.1864s |
| 90 | simple_python_89 | Fetch all records for st | `db_fetch_records` | `db_fetch_records` | ❌ | invalid_json | 1.3457s |
| 91 | simple_python_90 | Retrieve Personal Info a | `employee.fetch_data` | `employee.fetch_data` | ✅ | ok | 1.38s |
| 92 | simple_python_91 | Get the highest rated su | `get_restaurant` | `get_restaurant` | ✅ | ok | 1.2481s |
| 93 | simple_python_92 | Find all movies starring | `imdb.find_movies_by_actor` | `imdb.find_movies_by_actor` | ✅ | ok | 1.2005s |
| 94 | simple_python_93 | Fetch me the list of IMA | `get_theater_movie_releases` | `get_theater_movie_releases` | ✅ | ok | 1.1101s |
| 95 | simple_python_94 | Update my customer infor | `update_user_info` | `update_user_info` | ✅ | ok | 2.0325s |
| 96 | simple_python_95 | Calculate the area of a  | `calc_area_triangle` | `calc_area_triangle` | ✅ | ok | 0.9196s |
| 97 | simple_python_96 | Find records in database | `database.query` | `database.query` | ✅ | ok | 1.6559s |
| 98 | simple_python_97 | Calculate the factorial  | `math.factorial` | `math.factorial` | ✅ | ok | 0.7774s |
| 99 | simple_python_98 | What will be the angle b | `calculate_clock_angle` | `calculate_clock_angle` | ✅ | ok | 0.9785s |
| 100 | simple_python_99 | Plot a sine wave from 0  | `plot_sine_wave` | `plot_sine_wave` | ✅ | ok | 1.2566s |
| 101 | simple_python_100 | How much time will it ta | `light_travel_time` | `light_travel_time` | ✅ | ok | 1.0043s |
| 102 | simple_python_101 | Calculate the speed of a | `calculate_speed` | `calculate_speed` | ✅ | ok | 1.5484s |
| 103 | simple_python_102 | What's the distance in m | `calculate_distance` | `calculate_distance` | ✅ | ok | 1.1149s |
| 104 | simple_python_103 | Calculate the area under | `mathematics.calculate_area_under_curve` | `mathematics.calculate_area_under_curve` | ✅ | ok | 1.215s |
| 105 | simple_python_104 | Calculate the area of a  | `geometry.area_triangle` | `geometry.area_triangle` | ✅ | ok | 1.1224s |
| 106 | simple_python_105 | Calculate the power of 3 | `math.power` | `math.power` | ✅ | ok | 0.9171s |
| 107 | simple_python_106 | Train a random forest cl | `train_random_forest_classifier` | `train_random_forest_classifier` | ✅ | ok | 1.2711s |
| 108 | simple_python_107 | Calculate the Body Mass  | `calculate_bmi` | `calculate_bmi` | ✅ | ok | 0.945s |
| 109 | simple_python_108 | Run a linear regression  | `run_linear_regression` | `run_linear_regression` | ✅ | ok | 1.2238s |
| 110 | simple_python_109 | Generate a random forest | `random_forest.train` | `random_forest.train` | ✅ | ok | 1.3032s |
| 111 | simple_python_110 | Predict the price of the | `predict_house_price` | `predict_house_price` | ✅ | ok | 1.6013s |
| 112 | simple_python_111 | Generate a random number | `random.normalvariate` | `random.normalvariate` | ✅ | ok | 0.9729s |
| 113 | simple_python_112 | Calculate the probabilit | `calculate_probability` | `calculate_probability` | ✅ | ok | 1.0932s |
| 114 | simple_python_113 | What's the probability o | `probability.dice_roll` | `probability.dice_roll` | ✅ | ok | 1.0529s |
| 115 | simple_python_114 | Find the probability of  | `prob_dist.binomial` | `prob_dist.binomial` | ✅ | ok | 1.1661s |
| 116 | simple_python_115 | Calculate the probabilit | `calculate_binomial_probability` | `calculate_binomial_probability` | ✅ | ok | 1.362s |
| 117 | simple_python_116 | What's the probability o | `probabilities.calculate_single` | `probabilities.calculate_single` | ✅ | ok | 1.0052s |
| 118 | simple_python_117 | What are the odds of pul | `probability_of_event` | `probability_of_event` | ✅ | ok | 1.437s |
| 119 | simple_python_118 | Perform a two-sample t-t | `stats.t_test` | `stats.t_test` | ✅ | ok | 1.9175s |
| 120 | simple_python_119 | Perform a hypothesis tes | `hypothesis_testing.ttest_ind` | `hypothesis_testing.ttest_ind` | ✅ | ok | 2.0556s |
| 121 | simple_python_120 | Run a two sample T-test  | `run_two_sample_ttest` | `run_two_sample_ttest` | ✅ | ok | 1.6586s |
| 122 | simple_python_121 | Calculate the probabilit | `calc_binomial_prob` | `calc_binomial_prob` | ✅ | ok | 1.3122s |
| 123 | simple_python_122 | Perform a Chi-Squared te | `chi_squared_test` | `chi_squared_test` | ✅ | ok | 1.1561s |
| 124 | simple_python_123 | Perform a two-sample t-t | `hypothesis_testing.two_sample_t_test` | `hypothesis_testing.two_sample_t_test` | ✅ | ok | 2.2078s |
| 125 | simple_python_124 | Find the statistical sig | `t_test` | `t_test` | ✅ | ok | 1.4408s |
| 126 | simple_python_125 | Predict house price in S | `predict_house_price` | `predict_house_price` | ✅ | ok | 1.3522s |
| 127 | simple_python_126 | What is the coefficient  | `linear_regression.get_r_squared` | `linear_regression.get_r_squared` | ✅ | ok | 1.8468s |
| 128 | simple_python_127 | Find the Net Present Val | `calculate_NPV` | `calculate_NPV` | ✅ | ok | 1.718s |
| 129 | simple_python_128 | What's the quarterly div | `finance.calculate_quarterly_dividend_per_share` | `finance.calculate_quarterly_dividend_per_share` | ✅ | ok | 1.5457s |
| 130 | simple_python_129 | Calculate the discounted | `calculate_discounted_cash_flow` | `calculate_discounted_cash_flow` | ✅ | ok | 1.3687s |
| 131 | simple_python_130 | What's the NPV (Net Pres | `finance_calculator.npv` | `finance_calculator.npv` | ✅ | ok | 2.013s |
| 132 | simple_python_131 | Calculate the compound i | `calculate_compound_interest` | `calculate_compound_interest` | ✅ | ok | 1.4071s |
| 133 | simple_python_132 | Calculate the company's  | `calculate_return_on_equity` | `calculate_return_on_equity` | ✅ | ok | 1.6384s |
| 134 | simple_python_133 | Predict the future value | `finance.predict_future_value` | `finance.predict_future_value` | ❌ | wrong_arg:annual_interest_rate | 1.7037s |
| 135 | simple_python_134 | Predict the total expect | `investment.predictProfit` | `investment.predictProfit` | ❌ | wrong_arg:annual_return | 1.6405s |
| 136 | simple_python_135 | Calculate the return on  | `calculate_return_on_investment` | `calculate_return_on_investment` | ✅ | ok | 1.2926s |
| 137 | simple_python_136 | Find the compound intere | `compound_interest` | `compound_interest` | ✅ | ok | 1.38s |
| 138 | simple_python_137 | Calculate the projected  | `calculate_stock_return` | `calculate_stock_return` | ❌ | wrong_arg:annual_growth_rate | 1.2326s |
| 139 | simple_python_138 | Calculate the future val | `portfolio_future_value` | `portfolio_future_value` | ✅ | ok | 1.4637s |
| 140 | simple_python_139 | What is the estimated re | `estimate_mutual_fund_return` | `estimate_mutual_fund_return` | ✅ | ok | 1.6638s |
| 141 | simple_python_140 | Calculate the Compound A | `calculate_cagr` | `calculate_cagr` | ✅ | ok | 1.2453s |
| 142 | simple_python_141 | Get current Gold price p | `get_metal_price` | `get_metal_price` | ✅ | ok | 1.4398s |
| 143 | simple_python_142 | Find the NASDAQ stock pr | `get_stock_price` | `get_stock_price` | ✅ | ok | 1.1275s |
| 144 | simple_python_143 | 'Get stock price of Appl | `get_stock_price` | `get_stock_price` | ✅ | ok | 1.1628s |
| 145 | simple_python_144 | Find the market performa | `market_performance.get_data` | `market_performance.get_data` | ✅ | ok | 1.5935s |
| 146 | simple_python_145 | Calculate the compounded | `calculate_compounded_interest` | `calculate_compounded_interest` | ❌ | wrong_arg:interest_rate | 1.2617s |
| 147 | simple_python_146 | What's the price of Amaz | `stock_price` | `stock_price` | ✅ | ok | 0.8907s |
| 148 | simple_python_147 | Retrieve stock prices of | `get_stock_prices` | `get_stock_prices` | ✅ | ok | 1.1057s |
| 149 | simple_python_148 | Calculate the future val | `finance.calculate_future_value` | `finance.calculate_future_value` | ✅ | ok | 1.7072s |
| 150 | simple_python_149 | What's the current stock | `get_stock_price` | `get_stock_price` | ✅ | ok | 0.8944s |
| 151 | simple_python_150 | Calculate the return of  | `calculate_roi` | `calculate_roi` | ❌ | wrong_arg:annual_interest_rate | 1.2072s |
| 152 | simple_python_151 | Find the highest grossin | `highest_grossing_banks` | `highest_grossing_banks` | ✅ | ok | 1.4937s |
| 153 | simple_python_152 | Calculate the balance of | `calculate_mutual_fund_balance` | `calculate_mutual_fund_balance` | ✅ | ok | 1.3638s |
| 154 | simple_python_153 | Calculate the compounded | `calculate_compounded_interest` | `calculate_compounded_interest` | ✅ | ok | 1.3291s |
| 155 | simple_python_154 | Calculate the Future Val | `calculate_future_value` | `calculate_future_value` | ✅ | ok | 1.3254s |
| 156 | simple_python_155 | Calculate the future val | `calculate_future_value` | `calculate_future_value` | ✅ | ok | 1.287s |
| 157 | simple_python_156 | Look up details of a fel | `crime_record.get_record` | `crime_record.get_record` | ✅ | ok | 1.2414s |
| 158 | simple_python_157 | Find out if an individua | `criminal_history.check_felonies` | `criminal_history.check_felonies` | ✅ | ok | 1.4395s |
| 159 | simple_python_158 | Find the information of  | `get_criminal_records` | `get_criminal_records` | ✅ | ok | 1.9042s |
| 160 | simple_python_159 | Give me the details of C | `get_act_details` | `get_act_details` | ✅ | ok | 1.1111s |
| 161 | simple_python_160 | Who was the victim in th | `get_case_info` | `get_case_info` | ✅ | ok | 1.3169s |
| 162 | simple_python_161 | Find out the possible pu | `crime_statute_lookup` | `crime_statute_lookup` | ✅ | ok | 1.1579s |
| 163 | simple_python_162 | Generate a customized la | `generate_law_contract` | `generate_law_contract` | ✅ | ok | 1.4021s |
| 164 | simple_python_163 | Provide me with the prop | `property_records.get` | `property_records.get` | ✅ | ok | 1.5234s |
| 165 | simple_python_164 | Provide me the official  | `get_crime_rate` | `get_crime_rate` | ✅ | ok | 1.2903s |
| 166 | simple_python_165 | Retrieve cases from 2020 | `civil_cases.retrieve` | `civil_cases.retrieve` | ✅ | ok | 1.1801s |
| 167 | simple_python_166 | Find a lawyer specializi | `lawyer.find_nearby` | `lawyer.find_nearby` | ✅ | ok | 1.3755s |
| 168 | simple_python_167 | Retrieve the details of  | `law.civil.get_case_details` | `law.civil.get_case_details` | ✅ | ok | 1.1017s |
| 169 | simple_python_168 | Search for ongoing lawsu | `lawsuit_search` | `lawsuit_search` | ✅ | ok | 2.0685s |
| 170 | simple_python_169 | Find the details of the  | `court_case.search` | `court_case.search` | ✅ | ok | 1.4417s |
| 171 | simple_python_170 | Find a historical law ca | `law_case_search.find_historical` | `law_case_search.find_historical` | ✅ | ok | 1.3167s |
| 172 | simple_python_171 | Fetch details of a law c | `fetch_law_case_details` | `fetch_law_case_details` | ✅ | ok | 1.314s |
| 173 | simple_python_172 | How to obtain the detail | `legal_case.fetch` | `legal_case.fetch` | ✅ | ok | 1.056s |
| 174 | simple_python_173 | Find state law cases rel | `law_case_search` | `law_case_search` | ✅ | ok | 1.5722s |
| 175 | simple_python_174 | Get me the top 10 landma | `get_top_cases` | `get_top_cases` | ✅ | ok | 1.2953s |
| 176 | simple_python_175 | How many months of exper | `lawyer.get_experience` | `lawyer.get_experience` | ✅ | ok | 1.07s |
| 177 | simple_python_176 | Find details of patent l | `lawsuit_details.find` | `lawsuit_details.find` | ✅ | ok | 1.28s |
| 178 | simple_python_177 | Find all Patent lawsuit  | `get_lawsuit_cases` | `get_lawsuit_cases` | ✅ | ok | 1.2085s |
| 179 | simple_python_178 | Find details about lawsu | `get_lawsuit_details` | `get_lawsuit_details` | ✅ | ok | 1.2643s |
| 180 | simple_python_179 | Find the latest court ca | `find_latest_court_case` | `find_latest_court_case` | ✅ | ok | 1.7771s |
| 181 | simple_python_180 | Find the lawsuits filed  | `lawsuits_search` | `lawsuits_search` | ✅ | ok | 1.1484s |
| 182 | simple_python_181 | Get details of a lawsuit | `get_lawsuit_details` | `get_lawsuit_details` | ✅ | ok | 1.3224s |
| 183 | simple_python_182 | Retrieve all the lawsuit | `lawsuit_info` | `lawsuit_info` | ✅ | ok | 0.895s |
| 184 | simple_python_183 | Search for current lawsu | `lawsuit_search` | `lawsuit_search` | ✅ | ok | 1.231s |
| 185 | simple_python_184 | I need the details of th | `lawsuit.check_case` | `lawsuit.check_case` | ✅ | ok | 1.0881s |
| 186 | simple_python_185 | What will be the weather | `detailed_weather_forecast` | `detailed_weather_forecast` | ✅ | ok | 1.2056s |
| 187 | simple_python_186 | What is the temperature  | `current_weather_condition` | `current_weather_condition` | ✅ | ok | 1.104s |
| 188 | simple_python_187 | What's the current tempe | `get_current_weather` | `get_current_weather` | ✅ | ok | 1.1909s |
| 189 | simple_python_188 | What is the humidity lev | `weather.humidity_forecast` | `weather.humidity_forecast` | ✅ | ok | 1.1962s |
| 190 | simple_python_189 | Get weather information  | `weather_forecast_detailed` | `weather_forecast_detailed` | ✅ | ok | 1.1356s |
| 191 | simple_python_190 | What's the elevation and | `park_information` | `park_information` | ✅ | ok | 1.3822s |
| 192 | simple_python_191 | Find me the 5 tallest mo | `locate_tallest_mountains` | `locate_tallest_mountains` | ✅ | ok | 1.1548s |
| 193 | simple_python_192 | Calculate the slope grad | `calculate_slope_gradient` | `calculate_slope_gradient` | ✅ | ok | 2.6796s |
| 194 | simple_python_193 | Find the best local nurs | `local_nursery.find` | `local_nursery.find` | ✅ | ok | 1.0663s |
| 195 | simple_python_194 | What are the top three p | `get_plants_for_slope` | `get_plants_for_slope` | ✅ | ok | 1.0264s |
| 196 | simple_python_195 | Calculate the carbon foo | `calculate_carbon_footprint` | `calculate_carbon_footprint` | ✅ | ok | 1.5323s |
| 197 | simple_python_196 | What is the air quality  | `air_quality` | `air_quality` | ✅ | ok | 1.1512s |
| 198 | simple_python_197 | Find the air quality ind | `get_air_quality_index` | `get_air_quality_index` | ✅ | ok | 1.0328s |
| 199 | simple_python_198 | Calculate the required w | `calculate_daily_water_intake` | `calculate_daily_water_intake` | ✅ | ok | 1.0738s |
| 200 | simple_python_199 | Find air quality index i | `environmental_data.air_quality_index` | `environmental_data.air_quality_index` | ✅ | ok | 1.0272s |
| 201 | simple_python_200 | How much CO2 is produced | `calculate_emissions` | `calculate_emissions` | ✅ | ok | 1.2571s |
| 202 | simple_python_201 | Estimate the population  | `estimate_population` | `estimate_population` | ✅ | ok | 0.8744s |
| 203 | simple_python_202 | How many greenhouse gas  | `calculate_emission_savings` | `calculate_emission_savings` | ❌ | wrong_arg:energy_type | 1.1734s |
| 204 | simple_python_203 | Can you find me the late | `get_air_quality` | `get_air_quality` | ✅ | ok | 0.9369s |
| 205 | simple_python_204 | Find restaurants near me | `restaurant.find_nearby` | `restaurant.find_nearby` | ✅ | ok | 1.1456s |
| 206 | simple_python_205 | Find out the current tra | `get_traffic_info` | `get_traffic_info` | ✅ | ok | 1.1416s |
| 207 | simple_python_206 | Find the nearest park wi | `parks.find_nearby` | `parks.find_nearby` | ✅ | ok | 1.4184s |
| 208 | simple_python_207 | Get the shortest driving | `calculate_shortest_distance` | `calculate_shortest_distance` | ✅ | ok | 1.2501s |
| 209 | simple_python_208 | Get me the directions fr | `map_service.get_directions` | `map_service.get_directions` | ✅ | ok | 1.4701s |
| 210 | simple_python_209 | Locate the nearest publi | `public_library.find_nearby` | `public_library.find_nearby` | ✅ | ok | 1.1852s |
| 211 | simple_python_210 | Get 5 latest news on Bit | `get_news` | `get_news` | ✅ | ok | 0.9792s |
| 212 | simple_python_211 | Send an email to John Do | `send_email` | `send_email` | ✅ | ok | 1.3433s |
| 213 | simple_python_212 | Give me detail informati | `get_stock_info` | `get_stock_info` | ✅ | ok | 1.0442s |
| 214 | simple_python_213 | Book a direct flight fro | `flight.book` | `flight.book` | ✅ | ok | 1.6304s |
| 215 | simple_python_214 | Search for upcoming mont | `event_finder.find_upcoming` | `event_finder.find_upcoming` | ✅ | ok | 2.04s |
| 216 | simple_python_215 | Give me a brief on movie | `movie_details.brief` | `movie_details.brief` | ✅ | ok | 0.8367s |
| 217 | simple_python_216 | Analyze the sentiment of | `sentiment_analysis` | `sentiment_analysis` | ✅ | ok | 1.1747s |
| 218 | simple_python_217 | Analyze my fMRI data in  | `fMRI.analyze` | `fMRI.analyze` | ✅ | ok | 1.5982s |
| 219 | simple_python_218 | Given patient with id 54 | `patient.get_mri_report` | `patient.get_mri_report` | ✅ | ok | 1.2938s |
| 220 | simple_python_219 | What are the coordinates | `get_neuron_coordinates` | `get_neuron_coordinates` | ✅ | ok | 1.02s |
| 221 | simple_python_220 | Calculate the neuronal a | `calculate_neuronal_activity` | `calculate_neuronal_activity` | ✅ | ok | 1.3277s |
| 222 | simple_python_221 | What will be the populat | `population_growth_estimate` | `population_growth_estimate` | ✅ | ok | 0.9107s |
| 223 | simple_python_222 | Can you calculate my Bod | `calculate_bmi` | `calculate_bmi` | ✅ | ok | 0.9558s |
| 224 | simple_python_223 | Find social behaviors an | `group_dynamics.pattern` | `group_dynamics.pattern` | ✅ | ok | 1.4768s |
| 225 | simple_python_224 | Find the most followed p | `social_media_analytics.most_followed` | `social_media_analytics.most_followed` | ✅ | ok | 1.1724s |
| 226 | simple_python_225 | What is the percentage o | `psych_research.get_preference` | `psych_research.get_preference` | ✅ | ok | 1.1464s |
| 227 | simple_python_226 | Find the compatibility s | `get_zodiac_compatibility` | `get_zodiac_compatibility` | ✅ | ok | 1.3242s |
| 228 | simple_python_227 | Get me strength and weak | `get_personality_traits` | `get_personality_traits` | ✅ | ok | 1.2421s |
| 229 | simple_python_228 | Find three personality t | `get_personality_traits` | `get_personality_traits` | ✅ | ok | 1.0358s |
| 230 | simple_python_229 | What's my Big Five Perso | `get_bigfive_scores` | `get_bigfive_scores` | ✅ | ok | 1.2218s |
| 231 | simple_python_230 | Who was the King of Fran | `historic_leader_search` | `historic_leader_search` | ✅ | ok | 1.4542s |
| 232 | simple_python_231 | Provide key war events i | `history.get_key_events` | `history.get_key_events` | ✅ | ok | 1.4807s |
| 233 | simple_python_232 | What was the full name k | `monarch.getMonarchOfYear` | `monarch.getMonarchOfYear` | ✅ | ok | 1.2792s |
| 234 | simple_python_233 | When did the Treaty of T | `european_history.get_event_date` | `european_history.get_event_date` | ✅ | ok | 1.3327s |
| 235 | simple_python_234 | Find important Wars in E | `history_eu.fetch_events` | `history_eu.fetch_events` | ✅ | ok | 1.1131s |
| 236 | simple_python_235 | When was the signing of  | `get_event_date` | `get_event_date` | ✅ | ok | 0.9301s |
| 237 | simple_python_236 | Get start date on the Am | `us_history.get_event_info` | `us_history.get_event_info` | ✅ | ok | 1.1264s |
| 238 | simple_python_237 | Get historical GDP data  | `get_historical_GDP` | `get_historical_GDP` | ✅ | ok | 1.3356s |
| 239 | simple_python_238 | Who was the president of | `us_history.get_president` | `us_history.get_president` | ✅ | ok | 1.1051s |
| 240 | simple_python_239 | Who was the full name of | `US_president.in_year` | `US_president.in_year` | ✅ | ok | 0.9883s |
| 241 | simple_python_240 | Who was the President of | `history_api.get_president_by_year` | `history_api.get_president_by_year` | ✅ | ok | 1.0328s |
| 242 | simple_python_241 | Who was the U.S. preside | `US_President_During_Event` | `US_President_During_Event` | ✅ | ok | 0.8311s |
| 243 | simple_python_242 | Who is the scientist tha | `get_scientist_for_discovery` | `get_scientist_for_discovery` | ✅ | ok | 0.9338s |
| 244 | simple_python_243 | Who discovered the neutr | `get_discoverer` | `get_discoverer` | ✅ | ok | 1.0457s |
| 245 | simple_python_244 | What year was the law of | `publication_year.find` | `publication_year.find` | ✅ | ok | 1.0864s |
| 246 | simple_python_245 | Who discovered radium? | `discoverer.get` | `discoverer.get` | ✅ | ok | 0.8079s |
| 247 | simple_python_246 | Who discovered Gravity a | `science_history.get_discovery_details` | `science_history.get_discovery_details` | ✅ | ok | 0.8297s |
| 248 | simple_python_247 | What was Albert Einstein | `historical_contrib.get_contrib` | `historical_contrib.get_contrib` | ✅ | ok | 1.2148s |
| 249 | simple_python_248 | Who invented the theory  | `science_history.get_invention` | `—` | ❌ | no_call | 2.3694s |
| 250 | simple_python_249 | Tell me more about Chris | `religion.history_info` | `religion.history_info` | ❌ | wrong_arg:include_people | 1.2118s |
| 251 | simple_python_250 | What's the time differen | `get_time_difference` | `get_time_difference` | ✅ | ok | 1.0407s |
| 252 | simple_python_251 | What is the earliest ref | `get_earliest_reference` | `get_earliest_reference` | ✅ | ok | 0.9747s |
| 253 | simple_python_252 | Find ten major historica | `get_religion_history` | `get_religion_history` | ✅ | ok | 1.9483s |
| 254 | simple_python_253 | Retrieve the full histor | `retrieve_religion_info` | `retrieve_religion_info` | ✅ | ok | 1.0156s |
| 255 | simple_python_254 | Retrieve the historic da | `get_religion_history` | `get_religion_history` | ✅ | ok | 1.2378s |
| 256 | simple_python_255 | Get the biography and ma | `religious_history.get_papal_biography` | `religious_history.get_papal_biography` | ✅ | ok | 1.2282s |
| 257 | simple_python_256 | Generate an image of a c | `generate_circle_image` | `generate_circle_image` | ✅ | ok | 1.0023s |
| 258 | simple_python_257 | Can you help me identify | `identify_color_rgb` | `identify_color_rgb` | ✅ | ok | 0.7994s |
| 259 | simple_python_258 | Mix yellow and blue colo | `mix_paint_color` | `mix_paint_color` | ✅ | ok | 1.0672s |
| 260 | simple_python_259 | Calculate the total quan | `calculate_paint_needed` | `calculate_paint_needed` | ✅ | ok | 1.1306s |
| 261 | simple_python_260 | Calculate how many gallo | `paint_requirement.calculate` | `paint_requirement.calculate` | ✅ | ok | 1.5756s |
| 262 | simple_python_261 | Draw a rectangle with a  | `draw_rectangle` | `draw_rectangle` | ✅ | ok | 1.0495s |
| 263 | simple_python_262 | Change my painting's med | `modify_painting` | `modify_painting` | ✅ | ok | 1.1561s |
| 264 | simple_python_263 | Find me the most recent  | `get_sculpture_info` | `get_sculpture_info` | ✅ | ok | 0.9922s |
| 265 | simple_python_264 | Find the size of the scu | `sculpture.get_details` | `sculpture.get_details` | ✅ | ok | 1.1556s |
| 266 | simple_python_265 | Find me sculptures near  | `sculpture_search` | `sculpture_search` | ✅ | ok | 0.9922s |
| 267 | simple_python_266 | What is the value of the | `get_sculpture_value` | `get_sculpture_value` | ✅ | ok | 1.4876s |
| 268 | simple_python_267 | Find the top rated moder | `find_exhibition` | `find_exhibition` | ❌ | wrong_arg:location | 1.2793s |
| 269 | simple_python_268 | Find me the sculptures o | `sculpture_locator.find_by_artist` | `sculpture_locator.find_by_artist` | ✅ | ok | 1.2325s |
| 270 | simple_python_269 | Calculate the compound i | `calculate_compound_interest` | `calculate_compound_interest` | ✅ | ok | 1.4177s |
| 271 | simple_python_270 | Can you give me the heig | `building.get_dimensions` | `building.get_dimensions` | ✅ | ok | 1.0486s |
| 272 | simple_python_271 | What is the structural d | `analyze_structure` | `analyze_structure` | ✅ | ok | 1.4439s |
| 273 | simple_python_272 | Calculate the area and c | `calculate_circle_dimensions` | `calculate_circle_dimensions` | ✅ | ok | 0.7911s |
| 274 | simple_python_273 | Find out the open hours  | `museum.get_hours` | `museum.get_hours` | ✅ | ok | 0.9106s |
| 275 | simple_python_274 | Find information about t | `museum_info` | `museum_info` | ✅ | ok | 1.1471s |
| 276 | simple_python_275 | Get the list of top 5 po | `metropolitan_museum.get_top_artworks` | `metropolitan_museum.get_top_artworks` | ✅ | ok | 1.1053s |
| 277 | simple_python_276 | Get the working hours of | `museum_working_hours.get` | `museum_working_hours.get` | ✅ | ok | 4.9757s |
| 278 | simple_python_277 | Find the working hours a | `museum_info` | `museum_info` | ✅ | ok | 1.4387s |
| 279 | simple_python_278 | Find me the average pric | `get_instrument_details` | `get_instrument_details` | ✅ | ok | 1.1461s |
| 280 | simple_python_279 | What's the retail price  | `instrument_price.get` | `instrument_price.get` | ✅ | ok | 1.2574s |
| 281 | simple_python_280 | Find an acoustic instrum | `find_instrument` | `find_instrument` | ✅ | ok | 1.1621s |
| 282 | simple_python_281 | Find the details about t | `get_instrument_info` | `get_instrument_info` | ✅ | ok | 1.5285s |
| 283 | simple_python_282 | Find a Yamaha flute with | `find_flute` | `find_flute` | ✅ | ok | 1.1804s |
| 284 | simple_python_283 | Find the price of a used | `guitar_price.find` | `guitar_price.find` | ✅ | ok | 1.6136s |
| 285 | simple_python_284 | Get information about th | `concert_info.get` | `concert_info.get` | ✅ | ok | 1.3281s |
| 286 | simple_python_285 | Find me a Rock concert i | `find_concert` | `find_concert` | ✅ | ok | 1.5581s |
| 287 | simple_python_286 | Get concert details for  | `concert.get_details` | `concert.get_details` | ✅ | ok | 1.3591s |
| 288 | simple_python_287 | Find me a classical conc | `concert.search` | `concert.search` | ✅ | ok | 1.3057s |
| 289 | simple_python_288 | Get me two tickets for n | `concert_booking.book_ticket` | `concert_booking.book_ticket` | ✅ | ok | 1.2918s |
| 290 | simple_python_289 | Find concerts near me in | `concert.find_nearby` | `concert.find_nearby` | ✅ | ok | 0.9302s |
| 291 | simple_python_290 | What's the timing and lo | `concert.find_details` | `concert.find_details` | ✅ | ok | 0.8997s |
| 292 | simple_python_291 | Generate a melody in C m | `music_generator.generate_melody` | `music_generator.generate_melody` | ✅ | ok | 1.3622s |
| 293 | simple_python_292 | Compose a simple piano m | `compose_melody` | `compose_melody` | ✅ | ok | 1.2366s |
| 294 | simple_python_293 | Create a mix track using | `music_composer.create_mix` | `music_composer.create_mix` | ✅ | ok | 1.3767s |
| 295 | simple_python_294 | Generate a major chord p | `music_generation.create_chord_progression` | `music_generation.create_chord_progression` | ✅ | ok | 1.2056s |
| 296 | simple_python_295 | Find the lyrics to the s | `get_song_lyrics` | `get_song_lyrics` | ✅ | ok | 1.1702s |
| 297 | simple_python_296 | Generate a major C scale | `music_generator.generate_scale_progression` | `music_generator.generate_scale_progression` | ✅ | ok | 1.2332s |
| 298 | simple_python_297 | music.theory.chordProgre | `music.theory.chordProgression` | `music.theory.chordProgression` | ✅ | ok | 1.1092s |
| 299 | simple_python_298 | What key signature does  | `music_theory.key_signature` | `music_theory.key_signature` | ✅ | ok | 1.0195s |
| 300 | simple_python_299 | What is the musical scal | `musical_scale` | `musical_scale` | ✅ | ok | 1.0654s |
| 301 | simple_python_300 | Calculate the duration b | `music.calculate_note_duration` | `music.calculate_note_duration` | ✅ | ok | 1.28s |
| 302 | simple_python_301 | What is the third major  | `get_third_chord` | `get_third_chord` | ✅ | ok | 0.903s |
| 303 | simple_python_302 | Calculate the batting av | `calculate_batting_average` | `calculate_batting_average` | ✅ | ok | 1.3559s |
| 304 | simple_python_303 | Get the player stats of  | `soccer_stat.get_player_stats` | `soccer_stat.get_player_stats` | ✅ | ok | 1.3435s |
| 305 | simple_python_304 | Get point and rebound st | `player_stats.getLastGame` | `player_stats.getLastGame` | ✅ | ok | 1.2744s |
| 306 | simple_python_305 | Calculate the overall go | `sports_stats.get_performance` | `sports_stats.get_performance` | ✅ | ok | 2.2565s |
| 307 | simple_python_306 | Find average batting sco | `average_batting_score` | `average_batting_score` | ✅ | ok | 1.0817s |
| 308 | simple_python_307 | Who won the basketball g | `game_result.get_winner` | `game_result.get_winner` | ✅ | ok | 1.2992s |
| 309 | simple_python_308 | What are the next five m | `sports.match_schedule` | `sports.match_schedule` | ✅ | ok | 1.2658s |
| 310 | simple_python_309 | Find me the record of To | `nfl_data.player_record` | `nfl_data.player_record` | ✅ | ok | 1.0565s |
| 311 | simple_python_310 | What are the career stat | `get_career_stats` | `get_career_stats` | ✅ | ok | 0.8803s |
| 312 | simple_python_311 | Find me the detailed pro | `sports_db.find_athlete` | `sports_db.find_athlete` | ✅ | ok | 1.3629s |
| 313 | simple_python_312 | What are the statistics  | `player_statistic` | `player_statistic` | ✅ | ok | 1.0723s |
| 314 | simple_python_313 | What's the total worth i | `celebrity_net_worth.get` | `celebrity_net_worth.get` | ✅ | ok | 1.0192s |
| 315 | simple_python_314 | Find all the major achie | `sports_celebrity.get_major_achievements` | `sports_celebrity.get_major_achievements` | ✅ | ok | 1.1732s |
| 316 | simple_python_315 | Get the NBA team's ranki | `get_defense_ranking` | `get_defense_ranking` | ✅ | ok | 1.0582s |
| 317 | simple_python_316 | Find the current world r | `get_sport_ranking` | `get_sport_ranking` | ✅ | ok | 1.1235s |
| 318 | simple_python_317 | Find the ranking of LA L | `get_team_rank` | `get_team_rank` | ✅ | ok | 1.4527s |
| 319 | simple_python_318 | What is the FIFA ranking | `get_team_ranking` | `get_team_ranking` | ✅ | ok | 1.1296s |
| 320 | simple_python_319 | What is the ranking of M | `sports_ranking` | `sports_ranking` | ✅ | ok | 0.9907s |
| 321 | simple_python_320 | Fetch the basketball lea | `sports_ranking.get_team_position` | `sports_ranking.get_team_position` | ✅ | ok | 1.5046s |
| 322 | simple_python_321 | What's the ranking of Ba | `sports_ranking` | `sports_ranking` | ✅ | ok | 1.3318s |
| 323 | simple_python_322 | Get the current ranking  | `sports_ranking.get_current` | `sports_ranking.get_current` | ✅ | ok | 1.0275s |
| 324 | simple_python_323 | Who is ranked as the top | `sports_ranking.get_top_player` | `sports_ranking.get_top_player` | ✅ | ok | 1.0228s |
| 325 | simple_python_324 | Find the score of last g | `team_score.get_latest` | `team_score.get_latest` | ✅ | ok | 0.9896s |
| 326 | simple_python_325 | Who won the last match b | `sports.match_results` | `sports.match_results` | ✅ | ok | 1.2809s |
| 327 | simple_python_326 | Get the latest game scor | `get_team_score` | `get_team_score` | ✅ | ok | 1.0876s |
| 328 | simple_python_327 | Give me the schedule of  | `sports_team.get_schedule` | `sports_team.get_schedule` | ✅ | ok | 1.2381s |
| 329 | simple_python_328 | Find the rating and play | `boardgame.get_info` | `boardgame.get_info` | ✅ | ok | 1.0528s |
| 330 | simple_python_329 | Calculate the odds of ro | `monopoly_odds_calculator` | `monopoly_odds_calculator` | ✅ | ok | 0.9763s |
| 331 | simple_python_330 | What's the average revie | `board_game_info` | `board_game_info` | ✅ | ok | 1.0935s |
| 332 | simple_python_331 | Find the top chess playe | `board_game.chess.get_top_players` | `board_game.chess.get_top_players` | ✅ | ok | 1.1634s |
| 333 | simple_python_332 | What's the chess classic | `chess.rating` | `chess.rating` | ✅ | ok | 1.1711s |
| 334 | simple_python_333 | Find the high and low te | `detailed_weather_forecast` | `detailed_weather_forecast` | ✅ | ok | 1.3762s |
| 335 | simple_python_334 | Check who is the winner  | `blackjack.check_winner` | `blackjack.check_winner` | ✅ | ok | 1.4486s |
| 336 | simple_python_335 | Find a Card of rank 'Que | `find_card_in_deck` | `find_card_in_deck` | ✅ | ok | 0.992s |
| 337 | simple_python_336 | Shuffle a deck of cards, | `cards.shuffle_and_draw` | `cards.shuffle_and_draw` | ✅ | ok | 1.2797s |
| 338 | simple_python_337 | In a texas holdem game,  | `poker_game_winner` | `poker_game_winner` | ✅ | ok | 2.5723s |
| 339 | simple_python_338 | What is the probability  | `card_game_probability.calculate` | `card_game_probability.calculate` | ✅ | ok | 1.0715s |
| 340 | simple_python_339 | What is the probability  | `poker_probability.full_house` | `poker_probability.full_house` | ✅ | ok | 1.0775s |
| 341 | simple_python_340 | Determine the winner in  | `card_games.poker_determine_winner` | `card_games.poker_determine_winner` | ✅ | ok | 2.0859s |
| 342 | simple_python_341 | What are the odds of dra | `deck_of_cards.odds` | `deck_of_cards.odds` | ✅ | ok | 1.4432s |
| 343 | simple_python_342 | Find all multi-player ga | `game_list.get_games` | `game_list.get_games` | ✅ | ok | 1.1882s |
| 344 | simple_python_343 | Fetch player statistics  | `game_stats.fetch_player_statistics` | `game_stats.fetch_player_statistics` | ✅ | ok | 1.0885s |
| 345 | simple_python_344 | What's the power rating  | `get_game_item_stats` | `get_game_item_stats` | ✅ | ok | 1.5823s |
| 346 | simple_python_345 | Find the value of a vint | `game_valuation` | `game_valuation` | ✅ | ok | 1.2027s |
| 347 | simple_python_346 | Get all collectable item | `get_collectables_in_season` | `get_collectables_in_season` | ✅ | ok | 1.0989s |
| 348 | simple_python_347 | Get me the details of th | `soccer.get_last_match` | `soccer.get_last_match` | ✅ | ok | 1.0545s |
| 349 | simple_python_348 | Create a new player prof | `create_player_profile` | `create_player_profile` | ✅ | ok | 1.224s |
| 350 | simple_python_349 | Find the highest score a | `game_score.highest` | `game_score.highest` | ✅ | ok | 0.9661s |
| 351 | simple_python_350 | Get the highest scoring  | `get_highest_scoring_player` | `get_highest_scoring_player` | ✅ | ok | 1.1173s |
| 352 | simple_python_351 | Find me a multiplayer ga | `multiplayer_game_finder` | `multiplayer_game_finder` | ✅ | ok | 1.3629s |
| 353 | simple_python_352 | Get the average user sco | `gamespot.getAverageUserScore` | `gamespot.getAverageUserScore` | ✅ | ok | 1.5686s |
| 354 | simple_python_353 | What are some gluten-fre | `find_recipes` | `find_recipes` | ✅ | ok | 1.1569s |
| 355 | simple_python_354 | Find a vegan soup recipe | `get_vegan_recipe` | `get_vegan_recipe` | ✅ | ok | 1.0424s |
| 356 | simple_python_355 | How many calories in the | `recipe_info.get_calories` | `recipe_info.get_calories` | ✅ | ok | 1.0269s |
| 357 | simple_python_356 | Find me a recipe that se | `recipe_finder.find` | `recipe_finder.find` | ✅ | ok | 1.9064s |
| 358 | simple_python_357 | Get the recipe for vegan | `get_recipe` | `get_recipe` | ✅ | ok | 1.1528s |
| 359 | simple_python_358 | Find a gluten-free cooki | `recipe_search` | `recipe_search` | ✅ | ok | 1.1405s |
| 360 | simple_python_359 | Give me a recipe for a v | `recipe_search` | `recipe_search` | ✅ | ok | 1.2801s |
| 361 | simple_python_360 | Find a recipe for pasta  | `find_recipe` | `find_recipe` | ✅ | ok | 1.2002s |
| 362 | simple_python_361 | Find Italian restaurants | `restaurant_finder` | `restaurant_finder` | ✅ | ok | 1.0785s |
| 363 | simple_python_362 | What are the top five su | `get_best_sushi_places` | `get_best_sushi_places` | ✅ | ok | 1.1976s |
| 364 | simple_python_363 | Find the closest sushi r | `restaurant_search.find_closest` | `restaurant_search.find_closest` | ✅ | ok | 1.1534s |
| 365 | simple_python_364 | Can I find an Italian re | `find_restaurant` | `find_restaurant` | ✅ | ok | 1.0788s |
| 366 | simple_python_365 | How many ounces in 2 pou | `cooking_conversion.convert` | `cooking_conversion.convert` | ✅ | ok | 1.3828s |
| 367 | simple_python_366 | How many teaspoons are i | `recipe.unit_conversion` | `recipe.unit_conversion` | ✅ | ok | 1.1753s |
| 368 | simple_python_367 | Find me a vegan recipe f | `find_recipe` | `find_recipe` | ✅ | ok | 1.2876s |
| 369 | simple_python_368 | How much time will it ta | `calculate_cooking_time` | `calculate_cooking_time` | ✅ | ok | 0.8561s |
| 370 | simple_python_369 | Find a grocery store nea | `grocery_store.find_nearby` | `grocery_store.find_nearby` | ✅ | ok | 1.1894s |
| 371 | simple_python_370 | Order three bottles of o | `safeway.order` | `safeway.order` | ✅ | ok | 1.607s |
| 372 | simple_python_371 | Check the price of tomat | `whole_foods.check_price` | `whole_foods.check_price` | ✅ | ok | 1.2246s |
| 373 | simple_python_372 | Find the top five organi | `whole_foods.find_top_brands` | `whole_foods.find_top_brands` | ✅ | ok | 1.2617s |
| 374 | simple_python_373 | I want to buy apples, ri | `walmart.purchase` | `walmart.purchase` | ❌ | wrong_arg:pack_size | 1.4774s |
| 375 | simple_python_374 | Check the amount of prot | `grocery_info.nutritional_info` | `grocery_info.nutritional_info` | ✅ | ok | 1.4192s |
| 376 | simple_python_375 | Check the total price fo | `walmart.check_price` | `walmart.check_price` | ❌ | wrong_arg:items | 1.1365s |
| 377 | simple_python_376 | What time is it currentl | `time_zone_converter` | `time_zone_converter` | ✅ | ok | 1.1025s |
| 378 | simple_python_377 | What is the current time | `get_current_time` | `get_current_time` | ✅ | ok | 0.887s |
| 379 | simple_python_378 | Convert time 3pm from Ne | `timezone.convert` | `timezone.convert` | ✅ | ok | 1.1252s |
| 380 | simple_python_379 | What's the current time  | `get_current_time` | `get_current_time` | ✅ | ok | 0.8583s |
| 381 | simple_python_380 | Book a single room at a  | `hotel_booking` | `hotel_booking` | ✅ | ok | 1.7118s |
| 382 | simple_python_381 | Check if any Hilton Hote | `hilton_hotel.check_availability` | `hilton_hotel.check_availability` | ✅ | ok | 1.9143s |
| 383 | simple_python_382 | Book a single room for t | `book_hotel` | `book_hotel` | ❌ | wrong_arg:start_date | 1.5507s |
| 384 | simple_python_383 | I would like to book a s | `book_room` | `book_room` | ✅ | ok | 1.1795s |
| 385 | simple_python_384 | Book a hotel room for tw | `hotel_booking.book` | `hotel_booking.book` | ✅ | ok | 1.8113s |
| 386 | simple_python_385 | Book a hotel room with k | `hotel_bookings.book_room` | `hotel_bookings.book_room` | ✅ | ok | 1.6156s |
| 387 | simple_python_386 | Book a luxury room in Ho | `book_hotel` | `book_hotel` | ✅ | ok | 1.8913s |
| 388 | simple_python_387 | Book a hotel room at the | `hotel_booking` | `hotel_booking` | ✅ | ok | 1.8576s |
| 389 | simple_python_388 | How many Canadian dollar | `currency_exchange.convert` | `currency_exchange.convert` | ✅ | ok | 1.2729s |
| 390 | simple_python_389 | Calculate the current co | `currency_converter` | `currency_converter` | ✅ | ok | 1.044s |
| 391 | simple_python_390 | Convert 150 Euros to Can | `currency_conversion.convert` | `currency_conversion.convert` | ✅ | ok | 1.4224s |
| 392 | simple_python_391 | Get the exchange rate fr | `get_exchange_rate_with_fee` | `get_exchange_rate_with_fee` | ✅ | ok | 1.2334s |
| 393 | simple_python_392 | Get me the latest exchan | `latest_exchange_rate` | `latest_exchange_rate` | ✅ | ok | 0.9669s |
| 394 | simple_python_393 | How much will 20000 Japa | `convert_currency` | `convert_currency` | ✅ | ok | 1.1685s |
| 395 | simple_python_394 | Get me the travel distan | `maps.get_distance_duration` | `maps.get_distance_duration` | ✅ | ok | 1.1651s |
| 396 | simple_python_395 | Find the nearest parking | `parking_lot.find_nearest` | `parking_lot.find_nearest` | ✅ | ok | 1.0382s |
| 397 | simple_python_396 | Find a hospital within 5 | `hospital.locate` | `hospital.locate` | ✅ | ok | 1.1971s |
| 398 | simple_python_397 | Find the distance betwee | `distance_calculator.calculate` | `distance_calculator.calculate` | ✅ | ok | 1.052s |
| 399 | simple_python_398 | What are the opening hou | `get_museum_hours` | `get_museum_hours` | ✅ | ok | 1.1062s |
| 400 | simple_python_399 | Find me the best Italian | `restaurant_search` | `restaurant_search` | ✅ | ok | 1.372s |

---

## 局限（必须知道）

- 简化判分：官方 checker 还处理类型转换器、日期特例、并行调用等。
- 只测「选函数 + 填参数」，不测工具执行结果；single 类只问一轮。
- parallel 依赖模型在一条回复里给全所有调用；如果模型分多轮给，会判 too_few_calls。
- 每题只跑一次（LLM 有随机性），严肃评测应跑 3 次取均值。